import os
from pathlib import Path
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtCore import QProcess

import bgrt_manager.app as app_module
from bgrt_manager.system import PlymouthTheme, SystemSnapshot


class ApplyButtonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def _snapshot(self):
        bgrt_theme = PlymouthTheme(
            "bgrt",
            "BGRT",
            "Firmware background",
            Path("/themes/bgrt/bgrt.plymouth"),
            True,
        )
        current_theme = PlymouthTheme(
            "breeze",
            "Breeze",
            "Breeze splash",
            Path("/themes/breeze/breeze.plymouth"),
            False,
        )
        return SystemSnapshot(
            efi_available=True,
            bgrt_available=True,
            bgrt_metadata={},
            bgrt_image=None,
            themes=(bgrt_theme, current_theme),
            alternative_themes=(bgrt_theme, current_theme),
            current_theme=current_theme,
            current_theme_name="breeze",
            configured_theme_name="breeze",
            plymouth_available=True,
            pkexec_path="/usr/bin/pkexec",
            theme_manager_path="/usr/bin/update-alternatives",
            theme_manager_kind="alternatives",
            initramfs_path="/usr/sbin/update-initramfs",
            initramfs_backend="update-initramfs",
            config_text="[Daemon]\nTheme=breeze\n",
            errors=(),
            boot_mode="plymouth",
            grub_config_path=Path("/etc/default/grub"),
            grub_update_path="/usr/sbin/update-grub",
            grub_generated_config=Path("/boot/grub/grub.cfg"),
        )

    def test_apply_is_available_without_installed_helper_and_with_no_theme_change(self):
        with (
            patch.object(app_module, "scan_system", return_value=self._snapshot()),
            patch.object(app_module, "_trusted_helper_installed", return_value=False),
        ):
            window = app_module.MainWindow()
            window.mode_combo.setCurrentIndex(window.mode_combo.findData("messages"))

        self.assertTrue(window.apply_button.isEnabled())
        self.assertIn("updates GRUB", window.apply_status.text())
        window.close()

    def test_apply_starts_one_policykit_transaction(self):
        with (
            patch.object(app_module, "scan_system", return_value=self._snapshot()),
            patch.object(app_module, "_trusted_helper_installed", return_value=False),
        ):
            window = app_module.MainWindow()
            with (
                patch.object(
                    QMessageBox,
                    "question",
                    return_value=QMessageBox.StandardButton.Apply,
                ),
                patch.object(QProcess, "start") as start_process,
            ):
                window._confirm_apply()

        self.assertEqual(window._process.program(), "/usr/bin/pkexec")
        self.assertEqual(
            window._process.arguments(),
            [
                "/usr/bin/python3",
                str(app_module.PRIVILEGED_HELPER),
                "--apply-settings",
                "plymouth",
                "breeze",
                "false",
            ],
        )
        self.assertFalse(window.apply_progress.isHidden())
        self.assertFalse(window.mode_combo.isEnabled())
        start_process.assert_called_once_with()
        window._process.deleteLater()
        window._process = None
        window.close()

    def test_selecting_boot_messages_requests_grub_mode_without_theme(self):
        with (
            patch.object(app_module, "scan_system", return_value=self._snapshot()),
            patch.object(app_module, "_trusted_helper_installed", return_value=False),
        ):
            window = app_module.MainWindow()
            window.mode_combo.setCurrentIndex(window.mode_combo.findData("messages"))
            self.assertTrue(window.apply_button.isEnabled())
            with (
                patch.object(
                    QMessageBox,
                    "question",
                    return_value=QMessageBox.StandardButton.Apply,
                ),
                patch.object(QProcess, "start"),
            ):
                window._confirm_apply()

        self.assertEqual(
            window._process.arguments()[-3:],
            ["messages", "", "false"],
        )
        window._process.deleteLater()
        window._process = None
        window.close()


if __name__ == "__main__":
    unittest.main()
