#!/usr/bin/python3
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any


APPLICATION_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(APPLICATION_ROOT))

from bgrt_manager.system import (  # noqa: E402
    GRUB_DEFAULT_CONFIG,
    PLYMOUTH_CONFIG,
    THEMES_PATH,
    config_with_theme,
    grub_config_with_mode,
)


def _reply(**message: Any) -> None:
    sys.stdout.write(json.dumps(message, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _run(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(arguments, check=False, capture_output=True, text=True, timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"Could not run {arguments[0]}: {exc}") from exc


def _select_theme(theme_file: Path) -> tuple[str, list[str]]:
    update_alternatives = shutil.which("update-alternatives")
    if update_alternatives:
        result = _run([update_alternatives, "--query", "default.plymouth"])
        if result.returncode == 0 and str(theme_file) in result.stdout:
            return update_alternatives, ["--set", "default.plymouth", str(theme_file)]
    alternatives = shutil.which("alternatives")
    if alternatives:
        result = _run([alternatives, "--display", "default.plymouth"])
        if result.returncode == 0 and str(theme_file) in result.stdout:
            return alternatives, ["--set", "default.plymouth", str(theme_file)]
    plymouth_theme_setter = shutil.which("plymouth-set-default-theme")
    if plymouth_theme_setter:
        return plymouth_theme_setter, [theme_file.parent.name]
    raise RuntimeError(
        "No supported Plymouth theme manager is available "
        "(update-alternatives, alternatives, or plymouth-set-default-theme)."
    )


def _run_checked(arguments: list[str]) -> None:
    result = _run(arguments)
    if result.returncode:
        details = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(details or f"{arguments[0]} exited with status {result.returncode}.")


def _read_theme_option(theme_file: Path) -> bool:
    try:
        content = theme_file.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise RuntimeError(f"Could not read the selected Plymouth theme: {exc}") from exc
    return any(
        re.match(r"^\s*UseFirmwareBackground\s*=\s*true\s*(?:#.*)?$", line, re.IGNORECASE)
        for line in content.splitlines()
    )


def _atomic_write(path: Path, content: str, mode: int) -> None:
    descriptor, temporary_name = tempfile.mkstemp(prefix=".bgrt-manager-", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary_path, mode)
        os.replace(temporary_path, path)
    except OSError:
        try:
            temporary_path.unlink()
        except OSError:
            pass
        raise


def _regenerate_initramfs() -> None:
    update_initramfs = shutil.which("update-initramfs")
    if update_initramfs:
        _run_checked([update_initramfs, "-u"])
        return
    dracut = shutil.which("dracut")
    if dracut:
        _run_checked([dracut, "--force"])
        return
    raise RuntimeError("Neither update-initramfs nor dracut is installed.")


def _apply_theme(directory: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}", directory):
        raise RuntimeError("Invalid Plymouth theme name.")

    theme_file = THEMES_PATH / directory / f"{directory}.plymouth"
    try:
        resolved_theme_file = theme_file.resolve(strict=True)
        resolved_theme_file.relative_to(THEMES_PATH.resolve(strict=True))
    except (OSError, ValueError) as exc:
        raise RuntimeError("The selected Plymouth theme is not installed.") from exc
    if not resolved_theme_file.is_file():
        raise RuntimeError("The selected Plymouth theme file is missing.")

    theme_command, theme_arguments = _select_theme(resolved_theme_file)
    default_link = THEMES_PATH / "default.plymouth"
    previous_theme: Path | None
    try:
        previous_theme = default_link.resolve(strict=True)
        previous_theme.relative_to(THEMES_PATH.resolve(strict=True))
    except (OSError, ValueError):
        previous_theme = None

    config_existed = PLYMOUTH_CONFIG.exists()
    try:
        original_config = PLYMOUTH_CONFIG.read_text(encoding="utf-8")
        original_mode = PLYMOUTH_CONFIG.stat().st_mode & 0o777
    except FileNotFoundError:
        original_config = ""
        original_mode = 0o644
    except OSError as exc:
        raise RuntimeError(f"Could not read {PLYMOUTH_CONFIG}: {exc}") from exc

    previous_alternative_changed = False
    config_changed = False
    initramfs_started = False
    try:
        _reply(progress="Selecting Plymouth theme…")
        _run_checked([theme_command, *theme_arguments])
        previous_alternative_changed = True
        _atomic_write(
            PLYMOUTH_CONFIG,
            config_with_theme(original_config, directory),
            original_mode,
        )
        config_changed = True
        initramfs_started = True
        _reply(progress="Rebuilding initramfs…")
        _regenerate_initramfs()
    except Exception as exc:
        rollback_errors: list[str] = []
        if config_changed or PLYMOUTH_CONFIG.exists():
            try:
                if config_existed:
                    _atomic_write(PLYMOUTH_CONFIG, original_config, original_mode)
                else:
                    PLYMOUTH_CONFIG.unlink(missing_ok=True)
            except OSError as rollback_exc:
                rollback_errors.append(f"Could not restore Plymouth config: {rollback_exc}")
        if previous_alternative_changed and previous_theme:
            try:
                rollback_command, rollback_arguments = _select_theme(previous_theme)
                _run_checked([rollback_command, *rollback_arguments])
            except RuntimeError as rollback_exc:
                rollback_errors.append(f"Could not restore previous default theme: {rollback_exc}")
        if initramfs_started and not rollback_errors:
            try:
                _regenerate_initramfs()
            except RuntimeError as rollback_exc:
                rollback_errors.append(f"Could not rebuild initramfs with the previous theme: {rollback_exc}")
        if rollback_errors:
            raise RuntimeError(f"{exc} Rollback issues: {'; '.join(rollback_errors)}") from exc
        raise


def _update_grub(mode: str) -> str:
    if mode not in {"plymouth", "bgrt_only", "messages"}:
        raise RuntimeError("Unsupported boot display mode.")
    try:
        original_config = GRUB_DEFAULT_CONFIG.read_text(encoding="utf-8")
        original_mode = GRUB_DEFAULT_CONFIG.stat().st_mode & 0o777
    except OSError as exc:
        raise RuntimeError(f"Could not read {GRUB_DEFAULT_CONFIG}: {exc}") from exc

    try:
        updated_config = grub_config_with_mode(original_config, mode)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    if updated_config == original_config:
        return original_config

    update_grub = shutil.which("update-grub")
    grub2_mkconfig = shutil.which("grub2-mkconfig")
    try:
        if update_grub:
            updater = [update_grub]
        elif grub2_mkconfig:
            generated_config = next(
                (
                    candidate
                    for candidate in (Path("/boot/grub2/grub.cfg"), Path("/boot/grub/grub.cfg"))
                    if candidate.exists()
                ),
                None,
            )
            if generated_config is None:
                raise RuntimeError("Could not locate the generated GRUB configuration file.")
            updater = [grub2_mkconfig, "-o", str(generated_config)]
        else:
            raise RuntimeError("Neither update-grub nor grub2-mkconfig is installed.")
        _atomic_write(GRUB_DEFAULT_CONFIG, updated_config, original_mode)
        _run_checked(updater)
    except Exception as exc:
        rollback_errors: list[str] = []
        try:
            _atomic_write(GRUB_DEFAULT_CONFIG, original_config, original_mode)
            if "updater" in locals():
                _run_checked(updater)
        except (OSError, RuntimeError) as rollback_exc:
            rollback_errors.append(f"Could not restore the previous GRUB configuration: {rollback_exc}")
        if rollback_errors:
            raise RuntimeError(f"{exc} Rollback issues: {'; '.join(rollback_errors)}") from exc
        raise
    return original_config


def _restore_grub(original_config: str) -> None:
    try:
        mode = GRUB_DEFAULT_CONFIG.stat().st_mode & 0o777
        _atomic_write(GRUB_DEFAULT_CONFIG, original_config, mode)
        update_grub = shutil.which("update-grub")
        if update_grub:
            _run_checked([update_grub])
            return
        grub2_mkconfig = shutil.which("grub2-mkconfig")
        generated_config = next(
            (
                candidate
                for candidate in (Path("/boot/grub2/grub.cfg"), Path("/boot/grub/grub.cfg"))
                if candidate.exists()
            ),
            None,
        )
        if grub2_mkconfig and generated_config:
            _run_checked([grub2_mkconfig, "-o", str(generated_config)])
            return
        raise RuntimeError("Could not regenerate the GRUB configuration during rollback.")
    except OSError as exc:
        raise RuntimeError(f"Could not restore the previous GRUB configuration: {exc}") from exc


def _apply_request(mode: str, directory: str, expected_bgrt: str) -> int:
    try:
        if mode not in {"plymouth", "bgrt_only", "messages"}:
            raise RuntimeError("Unsupported boot display mode.")
        if mode != "plymouth" and (directory or expected_bgrt != "false"):
            raise RuntimeError("Unexpected Plymouth theme options for this boot mode.")
        _reply(progress="Updating GRUB boot configuration…")
        original_grub_config = _update_grub(mode)
        if mode == "plymouth":
            if expected_bgrt not in {"true", "false"}:
                raise RuntimeError("Invalid BGRT setting.")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}", directory):
                raise RuntimeError("Invalid Plymouth theme name.")
            theme_file = (THEMES_PATH / directory / f"{directory}.plymouth").resolve(strict=True)
            theme_file.relative_to(THEMES_PATH.resolve(strict=True))
            use_bgrt = _read_theme_option(theme_file)
            if expected_bgrt != str(use_bgrt).lower():
                raise RuntimeError("The selected BGRT setting does not match the theme.")
            _apply_theme(directory)
        else:
            use_bgrt = False
    except (OSError, RuntimeError, ValueError) as exc:
        if "original_grub_config" in locals():
            try:
                _restore_grub(original_grub_config)
            except RuntimeError as rollback_exc:
                exc = RuntimeError(f"{exc} GRUB rollback issue: {rollback_exc}")
        _reply(ok=False, error=str(exc))
        return 1

    _reply(ok=True, mode=mode, theme=directory, use_bgrt=use_bgrt)
    return 0


def main() -> int:
    if os.geteuid() != 0:
        print("BGRT Manager helper must be started by PolicyKit.", file=sys.stderr)
        return 1
    if len(sys.argv) != 5 or sys.argv[1] != "--apply-settings":
        print("Unsupported helper invocation.", file=sys.stderr)
        return 2
    return _apply_request(sys.argv[2], sys.argv[3], sys.argv[4])


if __name__ == "__main__":
    raise SystemExit(main())
