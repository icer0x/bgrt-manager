import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from bgrt_manager import cli
import bgrt_manager.app as app_module
from bgrt_manager.system import PlymouthTheme, SystemSnapshot


class TerminalCliTests(unittest.TestCase):
    def setUp(self):
        self.bgrt = PlymouthTheme(
            "bgrt", "BGRT", "Firmware background", Path("/themes/bgrt/bgrt.plymouth"), True
        )
        self.kubuntu_logo = PlymouthTheme(
            "kubuntu-logo",
            "Kubuntu Logo",
            "Logo with firmware background",
            Path("/themes/kubuntu-logo/kubuntu-logo.plymouth"),
            True,
        )
        self.breeze = PlymouthTheme(
            "breeze", "Breeze", "Breeze splash", Path("/themes/breeze/breeze.plymouth"), False
        )
        self.ubuntu_text = PlymouthTheme(
            "ubuntu-text",
            "Ubuntu Text",
            "Text splash",
            Path("/themes/ubuntu-text/ubuntu-text.plymouth"),
            False,
        )
        self.snapshot = SystemSnapshot(
            efi_available=True,
            bgrt_available=True,
            bgrt_metadata={"version": "1"},
            bgrt_image=Path("/sys/firmware/acpi/bgrt/image"),
            themes=(self.bgrt, self.kubuntu_logo, self.breeze, self.ubuntu_text),
            alternative_themes=(self.bgrt, self.kubuntu_logo, self.breeze, self.ubuntu_text),
            current_theme=self.breeze,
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

    def test_lists_only_registered_themes_and_marks_bgrt(self):
        text = cli.format_themes(self.snapshot)

        self.assertIn("breeze: Breeze [Non-BGRT] (current)", text)
        self.assertIn("kubuntu-logo: Kubuntu Logo [BGRT]", text)
        self.assertNotIn("spinner", text)

    def test_resolves_bgrt_and_non_bgrt_theme_choices(self):
        self.assertEqual(cli._choose_theme(self.snapshot, "ubuntu-text", False), self.ubuntu_text)
        self.assertEqual(cli._choose_theme(self.snapshot, None, True), self.bgrt)
        with self.assertRaisesRegex(ValueError, "registered non-BGRT"):
            cli._choose_theme(self.snapshot, "kubuntu-logo", False)

    def test_interactive_menu_selects_show_boot_messages(self):
        answers = iter(["3"])
        output = io.StringIO()

        selection = cli._interactive_selection(self.snapshot, lambda _prompt: next(answers), output)

        self.assertEqual(selection, ("messages", None))
        self.assertIn("Show boot messages", output.getvalue())

    def test_interactive_menu_quit_is_a_successful_exit(self):
        output = io.StringIO()
        selection = cli._interactive_selection(
            self.snapshot,
            lambda _prompt: "q",
            output,
        )

        self.assertEqual(selection, ("quit", None))

    def test_application_dispatches_cli_arguments_without_starting_gui(self):
        with (
            patch.object(app_module.sys, "argv", ["bgrt-manager", "--status"]),
            patch.object(cli, "main", return_value=0) as cli_main,
        ):
            result = app_module.main()

        self.assertEqual(result, 0)
        cli_main.assert_called_once_with(["--status"])

    def test_application_defaults_to_interactive_cli_when_stdin_is_a_tty(self):
        terminal_input = type("TerminalInput", (), {"isatty": lambda self: True})()
        with (
            patch.object(app_module.sys, "argv", ["bgrt-manager"]),
            patch.object(app_module.sys, "stdin", terminal_input),
            patch.object(cli, "main", return_value=0) as cli_main,
        ):
            result = app_module.main()

        self.assertEqual(result, 0)
        cli_main.assert_called_once_with(["--terminal"])

    def test_application_defaults_to_gui_when_stdin_is_not_a_tty(self):
        terminal_input = type("PipedInput", (), {"isatty": lambda self: False})()
        application = type(
            "Application",
            (),
            {
                "setApplicationName": lambda self, _name: None,
                "exec": lambda self: 0,
            },
        )()
        window = type("Window", (), {"show": lambda self: None})()
        with (
            patch.object(app_module.sys, "argv", ["bgrt-manager"]),
            patch.object(app_module.sys, "stdin", terminal_input),
            patch.object(app_module, "QApplication", return_value=application) as make_app,
            patch.object(app_module, "MainWindow", return_value=window) as make_window,
        ):
            result = app_module.main()

        self.assertEqual(result, 0)
        make_app.assert_called_once_with(["bgrt-manager"])
        make_window.assert_called_once_with()

    def test_apply_shows_progress_and_runs_one_sudo_transaction(self):
        process = type(
            "Process",
            (),
            {
                "stdout": io.StringIO(
                    json.dumps({"progress": "Updating GRUB boot configuration…"})
                    + "\n"
                    + json.dumps(
                        {
                            "ok": True,
                            "mode": "plymouth",
                            "theme": "breeze",
                            "use_bgrt": False,
                        }
                    )
                    + "\n"
                ),
                "wait": lambda self: 0,
            },
        )()
        output = io.StringIO()
        with (
            patch.object(cli, "PRIVILEGED_HELPER", Path(__file__).parents[1] / "src/privileged.py"),
            patch.object(cli, "PRIVILEGED_PYTHON", Path("/usr/bin/python3")),
            patch.object(cli.shutil, "which", side_effect=lambda command: "/usr/bin/sudo"),
            patch.object(cli.subprocess, "Popen", return_value=process) as popen,
        ):
            result = cli.apply_settings(
                self.snapshot,
                "plymouth",
                self.breeze,
                assume_yes=True,
                output=output,
                error_output=io.StringIO(),
            )

        self.assertEqual(result, 0)
        command = popen.call_args.args[0]
        self.assertEqual(command[:2], ["/usr/bin/sudo", "--"])
        self.assertEqual(command[-3:], ["plymouth", "breeze", "false"])
        self.assertIn("Updating GRUB boot configuration", output.getvalue())
        self.assertIn("Restart to use", output.getvalue())

    def test_apply_cancels_without_starting_privileged_command(self):
        output = io.StringIO()
        with (
            patch.object(cli, "PRIVILEGED_HELPER", Path(__file__).parents[1] / "src/privileged.py"),
            patch.object(cli, "PRIVILEGED_PYTHON", Path("/usr/bin/python3")),
            patch.object(cli.shutil, "which", side_effect=lambda command: "/usr/bin/sudo"),
            patch.object(cli.subprocess, "Popen") as popen,
        ):
            result = cli.apply_settings(
                self.snapshot,
                "messages",
                None,
                input_fn=lambda _prompt: "n",
                output=output,
                error_output=io.StringIO(),
            )

        self.assertEqual(result, 1)
        popen.assert_not_called()
        self.assertIn("Cancelled", output.getvalue())


if __name__ == "__main__":
    unittest.main()
