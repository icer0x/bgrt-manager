from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import bgrt_manager.system as system
from bgrt_manager.system import (
    _parse_redhat_alternatives,
    _read_theme_file,
    config_with_theme,
    grub_config_with_mode,
)


class ThemeParsingTests(unittest.TestCase):
    def test_reads_title_and_firmware_background_from_theme(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            theme_file = Path(temporary_directory) / "sample" / "sample.plymouth"
            theme_file.parent.mkdir()
            theme_file.write_text(
                "[Plymouth Theme]\n"
                "Name=Sample Theme\n"
                "Description=A test theme\n"
                "ModuleName=two-step\n"
                "\n[boot-up]\n"
                "UseFirmwareBackground=true\n",
                encoding="utf-8",
            )

            theme = _read_theme_file(theme_file)

        self.assertEqual(theme.directory, "sample")
        self.assertEqual(theme.title, "Sample Theme")
        self.assertTrue(theme.uses_firmware_background)

    def test_theme_without_firmware_background_is_not_bgrt_theme(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            theme_file = Path(temporary_directory) / "spinner" / "spinner.plymouth"
            theme_file.parent.mkdir()
            theme_file.write_text(
                "[Plymouth Theme]\nName=Spinner\nModuleName=two-step\n",
                encoding="utf-8",
            )

            theme = _read_theme_file(theme_file)

        self.assertFalse(theme.uses_firmware_background)


class DefaultThemeDetectionTests(unittest.TestCase):
    def test_selected_alternative_takes_precedence_over_unavailable_config_theme(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            themes_path = root / "themes"
            for directory, name, firmware in (
                ("kubuntu-logo", "Kubuntu Logo", True),
                ("breeze", "Breeze", False),
                ("bgrt", "BGRT", True),
            ):
                theme_directory = themes_path / directory
                theme_directory.mkdir(parents=True)
                theme_file = theme_directory / f"{directory}.plymouth"
                firmware_setting = (
                    "\n[boot-up]\nUseFirmwareBackground=true\n" if firmware else ""
                )
                theme_file.write_text(
                    f"[Plymouth Theme]\nName={name}\nModuleName=two-step\n{firmware_setting}",
                    encoding="utf-8",
                )

            efi_path = root / "efi"
            efi_path.mkdir()
            bgrt_path = root / "bgrt"
            bgrt_path.mkdir()
            config_path = root / "plymouthd.conf"
            config_path.write_text("[Daemon]\nTheme=breeze\n", encoding="utf-8")
            default_link = root / "default.plymouth"
            default_link.symlink_to(
                themes_path / "kubuntu-logo" / "kubuntu-logo.plymouth"
            )
            alternatives_output = (
                f"Name: default.plymouth\n"
                f"Link: {default_link}\n"
                "Status: manual\n"
                f"Best: {themes_path}/kubuntu-logo/kubuntu-logo.plymouth\n"
                f"Value: {themes_path}/kubuntu-logo/kubuntu-logo.plymouth\n\n"
                f"Alternative: {themes_path}/bgrt/bgrt.plymouth\n"
                "Priority: 110\n\n"
                f"Alternative: {themes_path}/breeze/breeze.plymouth\n"
                "Priority: 100\n\n"
                f"Alternative: {themes_path}/kubuntu-logo/kubuntu-logo.plymouth\n"
                "Priority: 150\n"
            )
            which_paths = {
                "plymouth": "/usr/bin/plymouth",
                "pkexec": "/usr/bin/pkexec",
                "install": "/usr/bin/install",
                "update-initramfs": "/usr/sbin/update-initramfs",
                "update-alternatives": "/usr/bin/update-alternatives",
            }
            with (
                patch.object(system, "EFI_PATH", efi_path),
                patch.object(system, "BGRT_PATH", bgrt_path),
                patch.object(system, "THEMES_PATH", themes_path),
                patch.object(system, "PLYMOUTH_CONFIG", config_path),
                patch.object(system, "DEFAULT_THEME_LINK", default_link),
                patch.object(
                    system.subprocess,
                    "run",
                    return_value=subprocess.CompletedProcess(
                        args=[],
                        returncode=0,
                        stdout=alternatives_output,
                        stderr="",
                    ),
                ),
                patch.object(system.shutil, "which", side_effect=which_paths.get),
            ):
                snapshot = system.scan_system()

        self.assertEqual(snapshot.configured_theme_name, "breeze")
        self.assertEqual(snapshot.current_theme_name, "kubuntu-logo")
        self.assertIsNotNone(snapshot.current_theme)
        self.assertTrue(snapshot.current_theme.uses_firmware_background)
        self.assertEqual(
            {theme.directory for theme in snapshot.alternative_themes},
            {"bgrt", "breeze", "kubuntu-logo"},
        )

    def test_reads_redhat_alternatives_display_output(self):
        selected, alternatives = _parse_redhat_alternatives(
            "default.plymouth - status is manual.\n"
            " link currently points to /usr/share/plymouth/themes/breeze/breeze.plymouth\n"
            "/usr/share/plymouth/themes/bgrt/bgrt.plymouth - priority 110\n"
            "/usr/share/plymouth/themes/breeze/breeze.plymouth - priority 100\n"
        )

        self.assertEqual(
            selected,
            Path("/usr/share/plymouth/themes/breeze/breeze.plymouth"),
        )
        self.assertEqual(
            alternatives,
            (
                Path("/usr/share/plymouth/themes/bgrt/bgrt.plymouth"),
                Path("/usr/share/plymouth/themes/breeze/breeze.plymouth"),
            ),
        )

    def test_uses_plymouth_set_default_theme_when_alternatives_are_unavailable(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            themes_path = root / "themes"
            theme_directory = themes_path / "breeze"
            theme_directory.mkdir(parents=True)
            theme_file = theme_directory / "breeze.plymouth"
            theme_file.write_text(
                "[Plymouth Theme]\nName=Breeze\nModuleName=two-step\n",
                encoding="utf-8",
            )
            config_path = root / "plymouthd.conf"
            config_path.write_text("[Daemon]\nTheme=breeze\n", encoding="utf-8")
            default_link = root / "default.plymouth"
            default_link.symlink_to(theme_file)
            which_paths = {
                "plymouth-set-default-theme": "/usr/sbin/plymouth-set-default-theme",
                "plymouth": "/usr/bin/plymouth",
                "pkexec": "/usr/bin/pkexec",
                "dracut": "/usr/bin/dracut",
            }
            with (
                patch.object(system, "EFI_PATH", root / "efi"),
                patch.object(system, "BGRT_PATH", root / "bgrt"),
                patch.object(system, "THEMES_PATH", themes_path),
                patch.object(system, "PLYMOUTH_CONFIG", config_path),
                patch.object(system, "DEFAULT_THEME_LINK", default_link),
                patch.object(
                    system.subprocess,
                    "run",
                    return_value=subprocess.CompletedProcess(
                        args=[],
                        returncode=0,
                        stdout="details\nbreeze\n",
                        stderr="",
                    ),
                ),
                patch.object(system.shutil, "which", side_effect=which_paths.get),
            ):
                snapshot = system.scan_system()

        self.assertEqual(snapshot.theme_manager_kind, "plymouth-set-default-theme")
        self.assertEqual(
            snapshot.theme_manager_path,
            "/usr/sbin/plymouth-set-default-theme",
        )
        self.assertEqual(snapshot.current_theme_name, "breeze")
        self.assertEqual(
            {theme.directory for theme in snapshot.alternative_themes},
            {"breeze"},
        )
        self.assertEqual(snapshot.initramfs_backend, "dracut")


class PlymouthConfigTests(unittest.TestCase):
    def test_replaces_theme_without_changing_other_options(self):
        original = "[Daemon]\nTheme=bgrt\nShowDelay=0\n"

        updated = config_with_theme(original, "spinner")

        self.assertEqual(updated, "[Daemon]\nTheme=spinner\nShowDelay=0\n")

    def test_adds_theme_to_existing_daemon_section(self):
        updated = config_with_theme("[Daemon]\nShowDelay=0\n", "spinner")

        self.assertEqual(updated, "[Daemon]\nShowDelay=0\nTheme=spinner\n")

    def test_creates_daemon_section_when_missing(self):
        updated = config_with_theme("[Other]\nValue=1\n", "spinner")

        self.assertEqual(updated, "[Other]\nValue=1\n\n[Daemon]\nTheme=spinner\n")

    def test_ignores_theme_values_outside_daemon_section(self):
        original = "[Other]\nTheme=untouched\n\n[Daemon]\nShowDelay=0\n"

        updated = config_with_theme(original, "spinner")

        self.assertEqual(
            updated,
            "[Other]\nTheme=untouched\n\n[Daemon]\nShowDelay=0\nTheme=spinner\n",
        )


class GrubConfigTests(unittest.TestCase):
    def test_plymouth_mode_adds_quiet_splash_and_preserves_other_options(self):
        updated = grub_config_with_mode(
            "GRUB_CMDLINE_LINUX_DEFAULT='quiet i8042.reset'\nGRUB_TIMEOUT=0\n",
            "plymouth",
        )

        self.assertIn("i8042.reset", updated)
        self.assertIn("quiet", updated)
        self.assertIn("splash", updated)
        self.assertIn("rhgb", updated)
        self.assertIn("GRUB_TIMEOUT=0", updated)

    def test_bgrt_only_mode_suppresses_plymouth_and_boot_messages(self):
        updated = grub_config_with_mode(
            'GRUB_CMDLINE_LINUX_DEFAULT="quiet splash rhgb i8042.reset"\n',
            "bgrt_only",
        )

        self.assertIn("quiet", updated)
        self.assertIn("rd.plymouth=0", updated)
        self.assertIn("systemd.show_status=0", updated)
        self.assertNotIn("splash", updated)
        self.assertNotIn("rhgb", updated)
        self.assertIn("i8042.reset", updated)

    def test_messages_mode_removes_quiet_and_splash_flags(self):
        updated = grub_config_with_mode(
            "GRUB_CMDLINE_LINUX_DEFAULT='quiet splash rhgb loglevel=3 systemd.show_status=0'\n"
            "GRUB_CMDLINE_LINUX='quiet loglevel=3'\n",
            "messages",
        )

        self.assertNotIn("quiet", updated)
        self.assertNotIn("splash", updated)
        self.assertNotIn("rhgb", updated)
        self.assertIn("rd.plymouth=0", updated)
        self.assertIn("loglevel=7", updated)
        self.assertIn("systemd.show_status=1", updated)
        self.assertIn("rd.systemd.show_status=1", updated)
        linux_line = next(
            line for line in updated.splitlines() if line.startswith("GRUB_CMDLINE_LINUX=")
        )
        self.assertNotIn("quiet", linux_line)
        self.assertNotIn("loglevel=3", linux_line)

    def test_generated_grub_config_is_valid_shell_and_keeps_arguments_together(self):
        updated = grub_config_with_mode(
            "GRUB_CMDLINE_LINUX_DEFAULT='quiet splash i8042.nomux=1'\n"
            'GRUB_CMDLINE_LINUX=""\n',
            "messages",
        )

        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "grub"
            config_path.write_text(updated, encoding="utf-8")
            result = subprocess.run(
                [
                    "/bin/sh",
                    "-c",
                    '. "$1"; printf "%s\\n%s\\n" "$GRUB_CMDLINE_LINUX_DEFAULT" "$GRUB_CMDLINE_LINUX"',
                    "test-grub-config",
                    str(config_path),
                ],
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.splitlines(),
            [
                "i8042.nomux=1 rd.plymouth=0 loglevel=7 "
                "systemd.show_status=1 rd.systemd.show_status=1",
                "",
            ],
        )

    def test_rejects_shell_expressions_and_duplicate_assignments(self):
        with self.assertRaisesRegex(ValueError, "shell expressions"):
            grub_config_with_mode(
                'GRUB_CMDLINE_LINUX_DEFAULT="$EXTRA quiet splash"\n',
                "messages",
            )
        with self.assertRaisesRegex(ValueError, "duplicate"):
            grub_config_with_mode(
                'GRUB_CMDLINE_LINUX_DEFAULT="quiet"\n'
                'GRUB_CMDLINE_LINUX_DEFAULT="splash"\n',
                "messages",
            )


if __name__ == "__main__":
    unittest.main()
