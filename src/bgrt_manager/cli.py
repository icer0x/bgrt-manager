from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Callable, TextIO

from bgrt_manager.system import PlymouthTheme, SystemSnapshot, scan_system


PRIVILEGED_HELPER = Path(__file__).resolve().parents[1] / "privileged.py"
PRIVILEGED_PYTHON = Path("/usr/bin/python3")
BOOT_MODES = {
    "plymouth": "Plymouth splash",
    "bgrt_only": "BGRT only (quiet boot)",
    "messages": "Show boot messages",
}


def _bgrt_theme(snapshot: SystemSnapshot) -> PlymouthTheme | None:
    if (
        snapshot.current_theme
        and snapshot.current_theme.uses_firmware_background
        and snapshot.current_theme in snapshot.alternative_themes
    ):
        return snapshot.current_theme
    return next(
        (
            theme
            for theme in snapshot.alternative_themes
            if theme.uses_firmware_background and theme.directory == "bgrt"
        ),
        next(
            (theme for theme in snapshot.alternative_themes if theme.uses_firmware_background),
            None,
        ),
    )


def _non_bgrt_themes(snapshot: SystemSnapshot) -> tuple[PlymouthTheme, ...]:
    return tuple(
        theme
        for theme in snapshot.alternative_themes
        if not theme.uses_firmware_background
    )


def format_status(snapshot: SystemSnapshot) -> str:
    image = str(snapshot.bgrt_image) if snapshot.bgrt_image else "not exposed"
    theme = snapshot.current_theme.title if snapshot.current_theme else "Unknown"
    lines = [
        "BGRT Manager - system status",
        f"EFI boot: {'detected' if snapshot.efi_available else 'not detected'}",
        f"BGRT table: {'available' if snapshot.bgrt_available else 'not found'}",
        f"BGRT image: {image}",
        f"Boot display mode: {BOOT_MODES.get(snapshot.boot_mode, snapshot.boot_mode)}",
        f"Default Plymouth theme: {theme}",
        f"GRUB config: {snapshot.grub_config_path or 'not detected'}",
        f"GRUB updater: {snapshot.grub_update_path or 'not detected'}",
    ]
    if snapshot.bgrt_metadata:
        metadata = ", ".join(
            f"{key}={value}" for key, value in sorted(snapshot.bgrt_metadata.items())
        )
        lines.append(f"BGRT metadata: {metadata}")
    if snapshot.errors:
        lines.append("Warnings:")
        lines.extend(f"  - {error}" for error in snapshot.errors)
    return "\n".join(lines)


def format_themes(snapshot: SystemSnapshot) -> str:
    themes = sorted(
        snapshot.alternative_themes,
        key=lambda theme: (theme.uses_firmware_background, theme.title.casefold()),
    )
    if not themes:
        return "No registered Plymouth theme alternatives were found."
    lines = ["Registered Plymouth theme alternatives:"]
    for theme in themes:
        kind = "BGRT" if theme.uses_firmware_background else "Non-BGRT"
        current = " (current)" if theme.directory == snapshot.current_theme_name else ""
        lines.append(f"  {theme.directory}: {theme.title} [{kind}]{current}")
    return "\n".join(lines)


def _choose_theme(
    snapshot: SystemSnapshot,
    theme_name: str | None,
    use_bgrt: bool,
) -> PlymouthTheme:
    if theme_name and use_bgrt:
        raise ValueError("Choose either --theme or --use-bgrt, not both.")
    if use_bgrt:
        theme = _bgrt_theme(snapshot)
        if theme is None:
            raise ValueError("No registered Plymouth theme requests the firmware BGRT background.")
        return theme
    available = _non_bgrt_themes(snapshot)
    if theme_name:
        theme = next((item for item in available if item.directory == theme_name), None)
        if theme is None:
            raise ValueError(
                f"{theme_name!r} is not a registered non-BGRT theme. "
                "Use --list-themes to see supported choices."
            )
        return theme
    if snapshot.current_theme and not snapshot.current_theme.uses_firmware_background:
        return snapshot.current_theme
    if available:
        return available[0]
    raise ValueError("No registered non-BGRT Plymouth themes are available.")


def _confirmation_text(mode: str, theme: PlymouthTheme | None) -> str:
    if mode == "plymouth":
        return (
            f"Apply {BOOT_MODES[mode]} using theme {theme.title if theme else 'Unknown'}?"
        )
    if mode == "bgrt_only":
        return "Disable Plymouth, keep boot messages quiet, and attempt BGRT-only display?"
    return "Disable Plymouth and show kernel/systemd boot messages?"


def apply_settings(
    snapshot: SystemSnapshot,
    mode: str,
    theme: PlymouthTheme | None,
    *,
    assume_yes: bool = False,
    input_fn: Callable[[str], str] = input,
    output: TextIO = sys.stdout,
    error_output: TextIO = sys.stderr,
) -> int:
    if mode not in BOOT_MODES:
        print(f"Unsupported boot display mode: {mode}", file=error_output)
        return 2
    if not snapshot.pkexec_path:
        print("PolicyKit (pkexec) is required to apply boot settings.", file=error_output)
        return 1
    if not PRIVILEGED_PYTHON.is_file() or not PRIVILEGED_HELPER.is_file():
        print("The Python interpreter or privileged helper is missing.", file=error_output)
        return 1
    if mode == "plymouth":
        if theme is None:
            print("A Plymouth theme must be selected.", file=error_output)
            return 2
        if theme not in snapshot.alternative_themes:
            print("The selected theme is not registered as a system alternative.", file=error_output)
            return 2
        if not snapshot.theme_manager_path or not snapshot.initramfs_path:
            print("A supported Plymouth theme manager and initramfs tool are required.", file=error_output)
            return 1
    elif theme is not None:
        print("Themes can only be selected in Plymouth splash mode.", file=error_output)
        return 2
    if not snapshot.grub_config_path or not snapshot.grub_update_path:
        print("A supported GRUB configuration and GRUB updater are required.", file=error_output)
        return 1
    if (
        Path(snapshot.grub_update_path).name != "update-grub"
        and not snapshot.grub_generated_config
    ):
        print("Could not locate the generated GRUB configuration file.", file=error_output)
        return 1

    try:
        helper_stat = PRIVILEGED_HELPER.stat()
        package_dir_stat = PRIVILEGED_HELPER.parent.stat()
    except OSError:
        trusted_install = False
    else:
        trusted_install = (
            PRIVILEGED_HELPER.parent == Path("/usr/lib/bgrt-manager")
            and helper_stat.st_uid == 0
            and package_dir_stat.st_uid == 0
            and not helper_stat.st_mode & 0o022
            and not package_dir_stat.st_mode & 0o022
        )
    print(_confirmation_text(mode, theme), file=output)
    print(
        "Firmware controls whether a logo is drawn before Linux starts.",
        file=output,
    )
    if not trusted_install:
        print(
            "Warning: the project-folder helper will run with administrator privileges. "
            "Proceed only if you trust this source copy.",
            file=output,
        )
    if not assume_yes:
        try:
            answer = input_fn("Continue? [y/N] ").strip().lower()
        except EOFError:
            answer = ""
        if answer not in {"y", "yes"}:
            print("Cancelled.", file=output)
            return 1

    sudo_path = shutil.which("sudo")
    pkexec_path = shutil.which("pkexec") or snapshot.pkexec_path
    if sudo_path:
        command = [
            sudo_path,
            "--",
            str(PRIVILEGED_PYTHON),
            str(PRIVILEGED_HELPER),
            "--apply-settings",
        ]
    elif pkexec_path:
        command = [
            pkexec_path,
            str(PRIVILEGED_PYTHON),
            str(PRIVILEGED_HELPER),
            "--apply-settings",
        ]
    else:
        print("Neither sudo nor pkexec is available.", file=error_output)
        return 1
    command.extend(
        [
            mode,
            theme.directory if theme else "",
            str(theme.uses_firmware_background).lower() if theme else "false",
        ]
    )
    print("Starting administrator-authorized boot configuration update…", file=output, flush=True)

    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
    except OSError as exc:
        print(f"Could not start privileged operation: {exc}", file=error_output)
        return 1

    response: dict[str, object] | None = None
    if process.stdout is not None:
        for line in process.stdout:
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                print(line.rstrip(), file=error_output)
                continue
            if not isinstance(message, dict):
                continue
            progress = message.get("progress")
            if isinstance(progress, str):
                print(f"[working] {progress}", file=output, flush=True)
            elif "ok" in message:
                response = message
    exit_code = process.wait()
    if exit_code == 0 and response and response.get("ok") is True:
        print("Boot settings applied. Restart to use the new boot mode.", file=output)
        return 0
    details = response.get("error") if response else None
    if not details:
        details = f"Privileged operation exited with status {exit_code}."
    print(f"Could not apply boot settings: {details}", file=error_output)
    return 1


def _interactive_selection(
    snapshot: SystemSnapshot,
    input_fn: Callable[[str], str],
    output: TextIO,
) -> tuple[str, PlymouthTheme | None] | None:
    print("\nBoot display modes:", file=output)
    for index, (mode, title) in enumerate(BOOT_MODES.items(), start=1):
        print(f"  {index}. {title}", file=output)
    choice = input_fn("Select a mode (1-3, q to quit): ").strip().lower()
    if choice == "q":
        return "quit", None
    try:
        mode = tuple(BOOT_MODES)[int(choice) - 1]
    except (ValueError, IndexError):
        print("Invalid mode selection.", file=output)
        return None
    if mode != "plymouth":
        return mode, None

    themes = _non_bgrt_themes(snapshot)
    bg_theme = _bgrt_theme(snapshot)
    choices: list[PlymouthTheme | None] = list(themes)
    if bg_theme:
        choices.append(bg_theme)
    if not choices:
        print("No registered Plymouth theme alternatives are available.", file=output)
        return None
    print("\nPlymouth themes:", file=output)
    for index, theme in enumerate(choices, start=1):
        label = f"{theme.title} ({theme.directory})"
        if theme.uses_firmware_background:
            label += " [uses firmware BGRT]"
        if theme.directory == snapshot.current_theme_name:
            label += " [current]"
        print(f"  {index}. {label}", file=output)
    theme_choice = input_fn(f"Select a theme (1-{len(choices)}, q to quit): ").strip().lower()
    if theme_choice == "q":
        return "quit", None
    try:
        selected_theme = choices[int(theme_choice) - 1]
    except (ValueError, IndexError):
        print("Invalid theme selection.", file=output)
        return None
    return mode, selected_theme


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bgrt-manager",
        description="Inspect and configure Linux BGRT/Plymouth/GRUB boot appearance.",
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--terminal", action="store_true", help="open the interactive terminal menu")
    action.add_argument("--status", action="store_true", help="print detected EFI/BGRT/boot status")
    action.add_argument("--list-themes", action="store_true", help="list registered Plymouth theme choices")
    action.add_argument("--apply", action="store_true", help="apply the selected boot mode")
    parser.add_argument("--mode", choices=tuple(BOOT_MODES), help="mode to apply with --apply")
    parser.add_argument("--theme", help="registered non-BGRT Plymouth theme directory")
    parser.add_argument("--use-bgrt", action="store_true", help="select a registered BGRT Plymouth theme")
    parser.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.mode and not args.apply:
        parser.error("--mode requires --apply")
    if (args.theme or args.use_bgrt) and not args.apply:
        parser.error("--theme and --use-bgrt require --apply")
    if args.apply and not args.mode:
        parser.error("--apply requires --mode")
    if args.use_bgrt and args.theme:
        parser.error("--theme and --use-bgrt cannot be used together")
    if args.mode and args.mode != "plymouth" and (args.theme or args.use_bgrt):
        parser.error("--theme and --use-bgrt can only be used with --mode plymouth")

    snapshot = scan_system()
    if args.status:
        print(format_status(snapshot))
        return 0
    if args.list_themes:
        print(format_themes(snapshot))
        return 0
    if args.terminal:
        print(format_status(snapshot))
        selection = _interactive_selection(snapshot, input, sys.stdout)
        if selection is None:
            return 1
        mode, theme = selection
        if mode == "quit":
            return 0
        return apply_settings(
            snapshot,
            mode,
            theme,
            input_fn=input,
            output=sys.stdout,
            error_output=sys.stderr,
        )
    if args.apply:
        theme = None
        if args.mode == "plymouth":
            try:
                theme = _choose_theme(snapshot, args.theme, args.use_bgrt)
            except ValueError as exc:
                parser.error(str(exc))
        return apply_settings(
            snapshot,
            args.mode,
            theme,
            assume_yes=args.yes,
            output=sys.stdout,
            error_output=sys.stderr,
        )
    return 0
