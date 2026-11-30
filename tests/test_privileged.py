import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import privileged


class PrivilegedInvocationTests(unittest.TestCase):
    def test_apply_invocation_runs_one_transaction(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            themes_path = Path(temporary_directory) / "themes"
            theme_file = themes_path / "breeze" / "breeze.plymouth"
            theme_file.parent.mkdir(parents=True)
            theme_file.write_text("[Plymouth Theme]\nName=Breeze\n", encoding="utf-8")
            output = io.StringIO()
            with (
                patch.object(privileged.os, "geteuid", return_value=0),
                patch.object(
                    privileged.sys,
                    "argv",
                    ["privileged.py", "--apply-settings", "plymouth", "breeze", "false"],
                ),
                patch.object(privileged.sys, "stdout", output),
                patch.object(privileged, "THEMES_PATH", themes_path),
                patch.object(privileged, "_update_grub", return_value="previous grub config"),
                patch.object(privileged, "_apply_theme") as apply_theme,
            ):
                result = privileged.main()

        self.assertEqual(result, 0)
        messages = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(
            messages,
            [
                {"progress": "Updating GRUB boot configuration…"},
                {"ok": True, "mode": "plymouth", "theme": "breeze", "use_bgrt": False},
            ],
        )
        apply_theme.assert_called_once_with("breeze")

    def test_apply_invocation_rejects_mismatched_bgrt_setting(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            themes_path = Path(temporary_directory) / "themes"
            theme_file = themes_path / "breeze" / "breeze.plymouth"
            theme_file.parent.mkdir(parents=True)
            theme_file.write_text("[Plymouth Theme]\nName=Breeze\n", encoding="utf-8")
            output = io.StringIO()
            with (
                patch.object(privileged.os, "geteuid", return_value=0),
                patch.object(
                    privileged.sys,
                    "argv",
                    ["privileged.py", "--apply-settings", "plymouth", "breeze", "true"],
                ),
                patch.object(privileged.sys, "stdout", output),
                patch.object(privileged, "THEMES_PATH", themes_path),
                patch.object(privileged, "_update_grub", return_value="previous grub config"),
                patch.object(privileged, "_restore_grub") as restore_grub,
                patch.object(privileged, "_apply_theme") as apply_theme,
            ):
                result = privileged.main()

        self.assertEqual(result, 1)
        messages = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(
            messages,
            [
                {"progress": "Updating GRUB boot configuration…"},
                {"ok": False, "error": "The selected BGRT setting does not match the theme."},
            ],
        )
        restore_grub.assert_called_once_with("previous grub config")
        apply_theme.assert_not_called()

    def test_apply_messages_mode_updates_grub_without_theme_change(self):
        output = io.StringIO()
        with (
            patch.object(privileged.os, "geteuid", return_value=0),
            patch.object(
                privileged.sys,
                "argv",
                ["privileged.py", "--apply-settings", "messages", "", "false"],
            ),
            patch.object(privileged.sys, "stdout", output),
            patch.object(
                privileged,
                "_update_grub",
                return_value="previous grub config",
            ) as update_grub,
            patch.object(privileged, "_apply_theme") as apply_theme,
        ):
            result = privileged.main()

        self.assertEqual(result, 0)
        messages = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(
            messages,
            [
                {"progress": "Updating GRUB boot configuration…"},
                {"ok": True, "mode": "messages", "theme": "", "use_bgrt": False},
            ],
        )
        update_grub.assert_called_once_with("messages")
        apply_theme.assert_not_called()


class PrivilegedApplyTests(unittest.TestCase):
    def _create_theme_tree(self, root: Path) -> tuple[Path, Path, Path]:
        themes_path = root / "themes"
        old_theme = themes_path / "old" / "old.plymouth"
        new_theme = themes_path / "breeze" / "breeze.plymouth"
        old_theme.parent.mkdir(parents=True)
        new_theme.parent.mkdir(parents=True)
        old_theme.write_text("[Plymouth Theme]\nName=Old\n", encoding="utf-8")
        new_theme.write_text(
            "[Plymouth Theme]\nName=Breeze\n\n[boot-up]\nUseFirmwareBackground=false\n",
            encoding="utf-8",
        )
        (themes_path / "default.plymouth").symlink_to(old_theme)
        config_path = root / "plymouthd.conf"
        config_path.write_text("[Daemon]\nTheme=old\nShowDelay=0\n", encoding="utf-8")
        return themes_path, config_path, new_theme

    def test_uses_redhat_theme_setter_when_alternative_is_not_registered(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            themes_path, _, new_theme = self._create_theme_tree(root)
            commands = {
                "update-alternatives": None,
                "alternatives": None,
                "plymouth-set-default-theme": "/usr/sbin/plymouth-set-default-theme",
            }
            with (
                patch.object(privileged, "THEMES_PATH", themes_path),
                patch.object(privileged.shutil, "which", side_effect=commands.get),
            ):
                command, arguments = privileged._select_theme(new_theme)

        self.assertEqual(command, "/usr/sbin/plymouth-set-default-theme")
        self.assertEqual(arguments, ["breeze"])

    def test_update_grub_writes_mode_and_regenerates_config(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            grub_config = Path(temporary_directory) / "grub"
            original_config = "GRUB_CMDLINE_LINUX_DEFAULT='quiet splash'\n"
            grub_config.write_text(original_config, encoding="utf-8")
            with (
                patch.object(privileged, "GRUB_DEFAULT_CONFIG", grub_config),
                patch.object(
                    privileged.shutil,
                    "which",
                    side_effect=lambda name: (
                        "/usr/sbin/update-grub" if name == "update-grub" else None
                    ),
                ),
                patch.object(privileged, "_run_checked") as run_checked,
            ):
                returned_config = privileged._update_grub("messages")
                updated_config = grub_config.read_text(encoding="utf-8")
                self.assertEqual(returned_config, original_config)
                self.assertIn("rd.plymouth=0", updated_config)
                self.assertNotIn("quiet", updated_config)
                run_checked.assert_called_once_with(["/usr/sbin/update-grub"])

    def test_update_grub_failure_restores_original_file(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            grub_config = Path(temporary_directory) / "grub"
            original_config = "GRUB_CMDLINE_LINUX_DEFAULT='quiet splash'\n"
            grub_config.write_text(original_config, encoding="utf-8")
            with (
                patch.object(privileged, "GRUB_DEFAULT_CONFIG", grub_config),
                patch.object(
                    privileged.shutil,
                    "which",
                    side_effect=lambda name: (
                        "/usr/sbin/update-grub" if name == "update-grub" else None
                    ),
                ),
                patch.object(
                    privileged,
                    "_run_checked",
                    side_effect=[RuntimeError("grub update failed"), None],
                ) as run_checked,
            ):
                with self.assertRaisesRegex(RuntimeError, "grub update failed"):
                    privileged._update_grub("messages")

                self.assertEqual(grub_config.read_text(encoding="utf-8"), original_config)
                self.assertEqual(run_checked.call_count, 2)

    def test_apply_updates_alternative_config_and_initramfs(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            themes_path, config_path, new_theme = self._create_theme_tree(root)
            with (
                patch.object(privileged, "THEMES_PATH", themes_path),
                patch.object(privileged, "PLYMOUTH_CONFIG", config_path),
                patch.object(
                    privileged,
                    "_select_theme",
                    return_value=("/usr/bin/update-alternatives", ["--set", "default.plymouth", str(new_theme)]),
                ),
                patch.object(privileged, "_run_checked") as run_checked,
                patch.object(privileged, "_regenerate_initramfs") as rebuild,
            ):
                privileged._apply_theme("breeze")

                self.assertEqual(
                    config_path.read_text(encoding="utf-8"),
                    "[Daemon]\nTheme=breeze\nShowDelay=0\n",
                )
                run_checked.assert_called_once_with(
                    ["/usr/bin/update-alternatives", "--set", "default.plymouth", str(new_theme)]
                )
                rebuild.assert_called_once_with()

    def test_failed_initramfs_restores_previous_theme_and_config(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            themes_path, config_path, new_theme = self._create_theme_tree(root)
            rebuild_results = [RuntimeError("test rebuild failure"), None]
            with (
                patch.object(privileged, "THEMES_PATH", themes_path),
                patch.object(privileged, "PLYMOUTH_CONFIG", config_path),
                patch.object(
                    privileged,
                    "_select_theme",
                    side_effect=lambda theme: (
                        "/usr/bin/update-alternatives",
                        ["--set", "default.plymouth", str(theme)],
                    ),
                ),
                patch.object(privileged, "_run_checked") as run_checked,
                patch.object(
                    privileged,
                    "_regenerate_initramfs",
                    side_effect=rebuild_results,
                ) as rebuild,
            ):
                with self.assertRaisesRegex(RuntimeError, "test rebuild failure"):
                    privileged._apply_theme("breeze")

                self.assertEqual(
                    config_path.read_text(encoding="utf-8"),
                    "[Daemon]\nTheme=old\nShowDelay=0\n",
                )
                self.assertEqual(run_checked.call_count, 2)
                self.assertEqual(
                    run_checked.call_args_list[1].args[0],
                    [
                        "/usr/bin/update-alternatives",
                        "--set",
                        "default.plymouth",
                        str(themes_path / "old" / "old.plymouth"),
                    ],
                )
                self.assertEqual(rebuild.call_count, 2)


if __name__ == "__main__":
    unittest.main()
