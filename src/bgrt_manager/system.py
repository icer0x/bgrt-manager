from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import shlex
import shutil
import subprocess


EFI_PATH = Path("/sys/firmware/efi")
BGRT_PATH = Path("/sys/firmware/acpi/bgrt")
THEMES_PATH = Path("/usr/share/plymouth/themes")
PLYMOUTH_CONFIG = Path("/etc/plymouth/plymouthd.conf")
DEFAULT_THEME_LINK = Path("/usr/share/plymouth/themes/default.plymouth")
GRUB_DEFAULT_CONFIG = Path("/etc/default/grub")


@dataclass(frozen=True)
class PlymouthTheme:
    directory: str
    title: str
    description: str
    file: Path
    uses_firmware_background: bool


@dataclass(frozen=True)
class SystemSnapshot:
    efi_available: bool
    bgrt_available: bool
    bgrt_metadata: dict[str, str]
    bgrt_image: Path | None
    themes: tuple[PlymouthTheme, ...]
    alternative_themes: tuple[PlymouthTheme, ...]
    current_theme: PlymouthTheme | None
    current_theme_name: str | None
    configured_theme_name: str | None
    plymouth_available: bool
    pkexec_path: str | None
    theme_manager_path: str | None
    theme_manager_kind: str | None
    initramfs_path: str | None
    initramfs_backend: str | None
    config_text: str
    errors: tuple[str, ...]
    boot_mode: str = "messages"
    grub_config_path: Path | None = None
    grub_update_path: str | None = None
    grub_generated_config: Path | None = None


def _boot_mode_from_cmdline(command_line: str) -> str:
    arguments = set(command_line.split())
    if "splash" in arguments or "rhgb" in arguments:
        return "plymouth"
    if "quiet" in arguments:
        return "bgrt_only"
    return "messages"


def _boot_mode_from_grub_config(config_text: str) -> str | None:
    arguments: list[str] = []
    for line in config_text.splitlines():
        match = re.match(r"^\s*GRUB_CMDLINE_LINUX(?:_DEFAULT)?\s*=\s*(.*)$", line)
        if not match:
            continue
        value = match.group(1).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        try:
            arguments.extend(shlex.split(value, comments=True, posix=True))
        except ValueError:
            return None
    return _boot_mode_from_cmdline(" ".join(arguments)) if arguments else None


def _grub_generated_config(update_command: str | None) -> Path | None:
    if update_command is None:
        return None
    if Path(update_command).name == "update-grub":
        return Path("/boot/grub/grub.cfg")
    for candidate in (Path("/boot/grub2/grub.cfg"), Path("/boot/grub/grub.cfg")):
        if candidate.exists():
            return candidate
    return None


def _read_theme_file(path: Path) -> PlymouthTheme:
    text = path.read_text(encoding="utf-8", errors="replace")
    values: dict[str, str] = {}
    section = ""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].lower()
        elif "=" in stripped and not stripped.startswith("#"):
            key, value = stripped.split("=", 1)
            if section == "plymouth theme":
                values[key.strip().lower()] = value.strip()

    firmware_background = any(
        re.match(r"^\s*UseFirmwareBackground\s*=\s*true\s*(?:#.*)?$", line, re.IGNORECASE)
        for line in text.splitlines()
    )
    return PlymouthTheme(
        directory=path.parent.name,
        title=values.get("name", path.parent.name),
        description=values.get("description", ""),
        file=path,
        uses_firmware_background=firmware_background,
    )


def list_themes(themes_path: Path = THEMES_PATH) -> tuple[PlymouthTheme, ...]:
    themes: list[PlymouthTheme] = []
    if not themes_path.is_dir():
        return ()
    for theme_file in sorted(themes_path.glob("*/*.plymouth")):
        if not theme_file.is_file():
            continue
        try:
            themes.append(_read_theme_file(theme_file))
        except OSError:
            continue
    return tuple(themes)


def _configured_theme_name(config_text: str) -> str | None:
    in_daemon_section = False
    for line in config_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_daemon_section = stripped[1:-1].strip().lower() == "daemon"
        elif in_daemon_section and "=" in stripped and not stripped.startswith("#"):
            key, value = stripped.split("=", 1)
            if key.strip().lower() == "theme":
                return value.strip() or None
    return None


def _parse_default_theme_alternatives(output: str) -> tuple[Path | None, tuple[Path, ...]]:
    selected: Path | None = None
    alternatives: list[Path] = []
    for line in output.splitlines():
        if line.startswith("Value: "):
            value = line.removeprefix("Value: ").strip()
            if value and value != "none":
                selected = Path(value)
        elif line.startswith("Alternative: "):
            value = line.removeprefix("Alternative: ").strip()
            if value:
                alternatives.append(Path(value))
    return selected, tuple(alternatives)


def _parse_redhat_alternatives(output: str) -> tuple[Path | None, tuple[Path, ...]]:
    selected: Path | None = None
    alternatives: list[Path] = []
    for line in output.splitlines():
        match = re.search(r"\blink currently points to\s+(\S+)", line)
        if match:
            selected = Path(match.group(1))
            continue
        match = re.match(r"^\s*(/usr/share/plymouth/themes/[^\s]+\.plymouth)\s+-\s+priority\b", line)
        if match:
            alternatives.append(Path(match.group(1)))
    return selected, tuple(alternatives)


def _theme_for_file(path: Path | None, themes: tuple[PlymouthTheme, ...]) -> PlymouthTheme | None:
    if path is None:
        return None
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return None
    for theme in themes:
        try:
            if theme.file.resolve(strict=True) == resolved:
                return theme
        except OSError:
            continue
    return None


def scan_system() -> SystemSnapshot:
    errors: list[str] = []
    try:
        command_line = Path("/proc/cmdline").read_text(encoding="utf-8")
    except OSError as exc:
        command_line = ""
        errors.append(f"Could not read /proc/cmdline: {exc}")
    try:
        config_text = PLYMOUTH_CONFIG.read_text(encoding="utf-8")
    except FileNotFoundError:
        config_text = ""
    except OSError as exc:
        config_text = ""
        errors.append(f"Could not read {PLYMOUTH_CONFIG}: {exc}")

    themes = list_themes(THEMES_PATH)
    configured_theme_name = _configured_theme_name(config_text)
    update_alternatives_path = shutil.which("update-alternatives")
    redhat_alternatives_path = shutil.which("alternatives") if not update_alternatives_path else None
    alternatives_path = update_alternatives_path or redhat_alternatives_path
    plymouth_theme_setter_path = shutil.which("plymouth-set-default-theme")
    theme_manager_path: str | None = None
    theme_manager_kind: str | None = None
    selected_theme_path: Path | None = None
    alternative_paths: tuple[Path, ...] = ()
    if alternatives_path:
        alternatives_command = Path(alternatives_path).name
        query_arguments = (
            ["--query", "default.plymouth"]
            if alternatives_command == "update-alternatives"
            else ["--display", "default.plymouth"]
        )
        try:
            result = subprocess.run(
                [alternatives_path, *query_arguments],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f"Could not inspect Plymouth theme alternatives: {exc}")
        else:
            if result.returncode == 0:
                if alternatives_command == "update-alternatives":
                    alternative_selected, alternative_paths = _parse_default_theme_alternatives(
                        result.stdout
                    )
                else:
                    alternative_selected, alternative_paths = _parse_redhat_alternatives(result.stdout)
                if alternative_paths:
                    theme_manager_path = alternatives_path
                    theme_manager_kind = "alternatives"
                    selected_theme_path = alternative_selected
            elif not plymouth_theme_setter_path:
                detail = result.stderr.strip() or f"exit status {result.returncode}"
                errors.append(f"Could not inspect Plymouth theme alternatives: {detail}")

    if theme_manager_kind is None and plymouth_theme_setter_path:
        try:
            result = subprocess.run(
                [plymouth_theme_setter_path, "--list"],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f"Could not inspect Plymouth themes: {exc}")
        else:
            if result.returncode == 0:
                theme_manager_path = plymouth_theme_setter_path
                theme_manager_kind = "plymouth-set-default-theme"
            else:
                detail = result.stderr.strip() or f"exit status {result.returncode}"
                errors.append(f"Could not inspect Plymouth themes: {detail}")

    if selected_theme_path is None:
        try:
            selected_theme_path = DEFAULT_THEME_LINK.resolve(strict=True)
        except OSError:
            pass

    current_theme = _theme_for_file(selected_theme_path, themes)
    if current_theme is None and configured_theme_name:
        current_theme = next(
            (theme for theme in themes if theme.directory == configured_theme_name),
            None,
        )
    current_theme_name = current_theme.directory if current_theme else configured_theme_name
    alternative_themes = (
        themes
        if theme_manager_kind == "plymouth-set-default-theme"
        else tuple(
            theme
            for theme in themes
            if any(_theme_for_file(path, (theme,)) is not None for path in alternative_paths)
        )
    )

    bgrt_metadata: dict[str, str] = {}
    for filename in ("version", "status", "type", "xoffset", "yoffset"):
        path = BGRT_PATH / filename
        if path.exists():
            try:
                bgrt_metadata[filename] = path.read_text(encoding="ascii").strip()
            except OSError as exc:
                errors.append(f"Could not read BGRT {filename}: {exc}")

    bgrt_image = BGRT_PATH / "image"
    if not bgrt_image.is_file():
        bgrt_image = None

    return SystemSnapshot(
        efi_available=EFI_PATH.is_dir(),
        bgrt_available=BGRT_PATH.is_dir(),
        bgrt_metadata=bgrt_metadata,
        bgrt_image=bgrt_image,
        themes=themes,
        alternative_themes=alternative_themes,
        current_theme=current_theme,
        current_theme_name=current_theme_name,
        configured_theme_name=configured_theme_name,
        plymouth_available=shutil.which("plymouth") is not None,
        pkexec_path=shutil.which("pkexec"),
        theme_manager_path=theme_manager_path,
        theme_manager_kind=theme_manager_kind,
        initramfs_path=shutil.which("update-initramfs") or shutil.which("dracut"),
        initramfs_backend=(
            "update-initramfs"
            if shutil.which("update-initramfs")
            else "dracut"
            if shutil.which("dracut")
            else None
        ),
        config_text=config_text,
        errors=tuple(errors),
        boot_mode=_boot_mode_from_grub_config(config_text) or _boot_mode_from_cmdline(command_line),
        grub_config_path=GRUB_DEFAULT_CONFIG if GRUB_DEFAULT_CONFIG.is_file() else None,
        grub_update_path=shutil.which("update-grub") or shutil.which("grub2-mkconfig"),
        grub_generated_config=_grub_generated_config(
            shutil.which("update-grub") or shutil.which("grub2-mkconfig")
        ),
    )


def config_with_theme(config_text: str, theme_name: str) -> str:
    lines = config_text.splitlines()
    output: list[str] = []
    in_daemon_section = False
    daemon_section_found = False
    theme_written = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_daemon_section and not theme_written:
                output.append(f"Theme={theme_name}")
                theme_written = True
            in_daemon_section = stripped[1:-1].strip().lower() == "daemon"
            daemon_section_found |= in_daemon_section
            output.append(line)
            continue

        if in_daemon_section and "=" in stripped and not stripped.startswith("#"):
            key, _ = stripped.split("=", 1)
            if key.strip().lower() == "theme":
                if not theme_written:
                    output.append(f"Theme={theme_name}")
                    theme_written = True
                continue
        output.append(line)

    if in_daemon_section and not theme_written:
        output.append(f"Theme={theme_name}")
        theme_written = True
    if not daemon_section_found:
        if output and output[-1].strip():
            output.append("")
        output.extend(("[Daemon]", f"Theme={theme_name}"))

    return "\n".join(output) + "\n"


def grub_config_with_mode(config_text: str, mode: str) -> str:
    if mode not in {"plymouth", "bgrt_only", "messages"}:
        raise ValueError(f"Unsupported boot mode: {mode}")

    lines = config_text.splitlines()
    assignments: dict[str, tuple[int, str, str]] = {}
    for index, line in enumerate(lines):
        match = re.match(r"^\s*(GRUB_CMDLINE_LINUX(?:_DEFAULT)?)\s*=(.*)$", line)
        if match:
            name, assignment_value = match.groups()
            if name in assignments:
                raise ValueError(f"GRUB configuration has duplicate {name} entries.")
            assignment_prefix = line.split("=", 1)[0]
            assignments[name] = (index, assignment_prefix, assignment_value)

    if "GRUB_CMDLINE_LINUX_DEFAULT" not in assignments:
        raise ValueError("GRUB_CMDLINE_LINUX_DEFAULT was not found in /etc/default/grub.")

    managed_arguments = {
        "quiet",
        "splash",
        "rhgb",
        "rd.plymouth=0",
        "systemd.show_status=0",
        "systemd.show_status=1",
        "rd.systemd.show_status=0",
        "rd.systemd.show_status=1",
    }

    def parse_arguments(name: str, assignment_value: str) -> tuple[str, ...]:
        value = assignment_value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if any(character in value for character in ("$", "`", ";", "&", "|", "<", ">")):
            raise ValueError(
                f"{name} contains shell expressions; refusing to rewrite it."
            )
        try:
            return tuple(shlex.split(value, comments=True, posix=True))
        except ValueError as exc:
            raise ValueError(f"Could not parse {name}: {exc}") from exc

    default_arguments: list[str] = []
    for name, (index, prefix, assignment_value) in assignments.items():
        arguments = [
            argument
            for argument in parse_arguments(name, assignment_value)
            if argument not in managed_arguments and not argument.startswith("loglevel=")
        ]
        if name == "GRUB_CMDLINE_LINUX_DEFAULT":
            default_arguments = arguments
        lines[index] = f"{prefix}={shlex.quote(' '.join(arguments))}"

    if mode == "plymouth":
        default_arguments.extend(("quiet", "splash", "rhgb"))
    elif mode == "bgrt_only":
        default_arguments.extend(
            ("quiet", "rd.plymouth=0", "systemd.show_status=0", "rd.systemd.show_status=0")
        )
    else:
        default_arguments.extend(
            (
                "rd.plymouth=0",
                "loglevel=7",
                "systemd.show_status=1",
                "rd.systemd.show_status=1",
            )
        )
    index, prefix, _ = assignments["GRUB_CMDLINE_LINUX_DEFAULT"]
    lines[index] = f"{prefix}={shlex.quote(' '.join(default_arguments))}"
    return "\n".join(lines) + "\n"
