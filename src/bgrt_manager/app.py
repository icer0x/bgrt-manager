from __future__ import annotations

import json
from pathlib import Path
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import QByteArray, QProcess, QTimer, Qt
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from bgrt_manager.system import PlymouthTheme, scan_system


PRIVILEGED_HELPER = Path(__file__).resolve().parents[1] / "privileged.py"
PRIVILEGED_PYTHON = Path("/usr/bin/python3")


STYLESHEET = """
QWidget {
    background: #101311;
    color: #edf2ee;
    font-family: "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 13px;
}
QLabel { background: transparent; }
QFrame#card {
    background: #171b18;
    border: 1px solid #2a312c;
    border-radius: 12px;
}
QFrame#metric {
    background: #1b201d;
    border: 1px solid #2a312c;
    border-radius: 10px;
}
QLabel#muted { color: #9ba69e; font-size: 11px; }
QLabel#heading { font-size: 24px; font-weight: 700; }
QLabel#sectionHeading { font-size: 14px; font-weight: 700; }
QLabel#metricValue { font-size: 15px; font-weight: 650; }
QLabel#statusGood { color: #b7f36b; font-weight: 650; }
QLabel#statusWarn { color: #f1c879; font-weight: 650; }
QLabel#statusBad { color: #ff8e83; font-weight: 650; }
QLabel#imagePreview {
    background: #131815;
    border: 1px solid #303a32;
    border-radius: 10px;
}
QLabel#info {
    background: #24231b;
    color: #d3c497;
    border: 1px solid #403d2e;
    border-radius: 8px;
    padding: 10px;
}
QComboBox {
    background: #1c211e;
    border: 1px solid #39433b;
    border-radius: 7px;
    min-height: 34px;
    padding: 0 9px;
}
QComboBox:disabled { color: #849087; }
QComboBox QAbstractItemView {
    background: #1c211e;
    selection-background-color: #31402a;
}
QPushButton {
    background: #232a24;
    border: 1px solid #3c493e;
    border-radius: 7px;
    min-height: 36px;
    padding: 0 14px;
    font-weight: 650;
}
QPushButton:hover { background: #2b342c; border-color: #66745f; }
QPushButton:disabled { color: #829087; background: #191d1a; border-color: #2b312c; }
QPushButton#apply {
    background: #b7f36b;
    border-color: #b7f36b;
    color: #182012;
}
QPushButton#apply:hover { background: #c8fa8b; }
QPushButton#apply:disabled { background: #46513e; border-color: #46513e; color: #a7b49e; }
QLabel#author a { color: #b7f36b; text-decoration: none; }
QLabel#author a:hover { color: #c8fa8b; text-decoration: underline; }
QCheckBox { spacing: 10px; font-weight: 650; }
QCheckBox::indicator {
    width: 38px;
    height: 22px;
    border: 1px solid #485149;
    border-radius: 11px;
    background: #303732;
}
QCheckBox::indicator:checked { background: #80ae4c; border-color: #a7df62; }
QCheckBox::indicator:unchecked:hover { border-color: #74816f; }
QCheckBox::indicator:checked:hover { background: #91c55a; }
"""


def _metric_card(title: str, value: str, note: str, value_style: str = "metricValue") -> QFrame:
    card = QFrame()
    card.setObjectName("metric")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(14, 12, 14, 12)
    layout.setSpacing(5)
    title_label = QLabel(title)
    title_label.setObjectName("muted")
    value_label = QLabel(value)
    value_label.setObjectName(value_style)
    note_label = QLabel(note)
    note_label.setObjectName("muted")
    layout.addWidget(title_label)
    layout.addWidget(value_label)
    layout.addWidget(note_label)
    return card


def _trusted_helper_installed() -> bool:
    if PRIVILEGED_HELPER.parent != Path("/usr/lib/bgrt-manager"):
        return False
    try:
        helper_stat = PRIVILEGED_HELPER.stat()
        directory_stat = PRIVILEGED_HELPER.parent.stat()
        package_directory = PRIVILEGED_HELPER.parent / "bgrt_manager"
        package_directory_stat = package_directory.stat()
        package_stat = (package_directory / "system.py").stat()
        app_stat = (package_directory / "app.py").stat()
    except OSError:
        return False
    return all(
        item.st_uid == 0 and not item.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
        for item in (helper_stat, directory_stat, package_directory_stat, package_stat, app_stat)
    ) and bool(helper_stat.st_mode & 0o111)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("BGRT Manager")
        self.setMinimumSize(700, 610)
        self.resize(900, 730)
        self.snapshot = scan_system()
        self._process: QProcess | None = None
        self._pending_mode: str | None = None
        self._apply_output_buffer = bytearray()
        self._apply_response: dict[str, object] | None = None
        self._bgrt_theme: PlymouthTheme | None = None
        self._build_ui()
        self._populate_ui()

    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(18, 16, 18, 16)
        root_layout.setSpacing(12)

        title_row = QHBoxLayout()
        title_column = QVBoxLayout()
        title_column.setSpacing(5)
        heading = QLabel("Boot appearance")
        heading.setObjectName("heading")
        subtitle = QLabel("View firmware BGRT and configure the Linux splash screen.")
        subtitle.setObjectName("muted")
        title_column.addWidget(heading)
        title_column.addWidget(subtitle)
        title_row.addLayout(title_column)
        title_row.addStretch()
        self.efi_pill = QLabel()
        self.efi_pill.setObjectName("statusGood")
        title_row.addWidget(self.efi_pill, alignment=Qt.AlignmentFlag.AlignTop)
        root_layout.addLayout(title_row)

        metrics = QGridLayout()
        metrics.setSpacing(11)
        self.boot_metric = _metric_card("BOOT MODE", "—", "Detecting firmware")
        self.bgrt_metric = _metric_card("BGRT TABLE", "—", "Checking ACPI")
        self.usage_metric = _metric_card("DEFAULT PLYMOUTH", "—", "Checking theme selection")
        metrics.addWidget(self.boot_metric, 0, 0)
        metrics.addWidget(self.bgrt_metric, 0, 1)
        metrics.addWidget(self.usage_metric, 0, 2)
        root_layout.addLayout(metrics)

        columns = QGridLayout()
        columns.setSpacing(14)
        columns.setColumnStretch(0, 1)
        columns.setColumnStretch(1, 1)
        columns.addWidget(self._build_bgrt_card(), 0, 0)
        columns.addWidget(self._build_splash_card(), 0, 1)
        root_layout.addLayout(columns, stretch=1)

        self.error_label = QLabel()
        self.error_label.setObjectName("statusWarn")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        root_layout.addWidget(self.error_label)

        footer = QHBoxLayout()
        footer.setSpacing(12)
        footer_note = QLabel(
            "Theme status reflects the configured default; the boot image may differ until rebuilt."
        )
        footer_note.setObjectName("muted")
        footer_note.setWordWrap(True)
        footer.addWidget(footer_note, stretch=1)
        self.author_link = QLabel('by Blek - <a href="https://farhanperdana.com">farhanperdana.com</a>')
        self.author_link.setObjectName("author")
        self.author_link.setOpenExternalLinks(True)
        self.author_link.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        footer.addWidget(
            self.author_link,
            alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
        root_layout.addLayout(footer)
        self.setCentralWidget(root)
        self.setStyleSheet(STYLESHEET)

    def _build_bgrt_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(9)
        heading = QLabel("Firmware BGRT image")
        heading.setObjectName("sectionHeading")
        description = QLabel("Read-only image exposed by the Linux kernel.")
        description.setObjectName("muted")
        layout.addWidget(heading)
        layout.addWidget(description)

        self.image_preview = QLabel("BGRT image not available")
        self.image_preview.setObjectName("imagePreview")
        self.image_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_preview.setMinimumHeight(170)
        self.image_preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.image_preview, stretch=1)

        self.image_details = QLabel("No image metadata")
        self.image_details.setObjectName("muted")
        self.image_details.setWordWrap(True)
        layout.addWidget(self.image_details)

        self.readonly_note = QLabel("BGRT is supplied by UEFI firmware and cannot be changed here.")
        self.readonly_note.setObjectName("info")
        self.readonly_note.setWordWrap(True)
        layout.addWidget(self.readonly_note)
        return card

    def _build_splash_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(9)
        heading = QLabel("Linux splash screen")
        heading.setObjectName("sectionHeading")
        description = QLabel("Choose a splash, firmware background, or visible boot messages.")
        description.setObjectName("muted")
        layout.addWidget(heading)
        layout.addWidget(description)

        mode_label = QLabel("Boot display mode")
        mode_label.setObjectName("sectionHeading")
        layout.addWidget(mode_label)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Plymouth splash", "plymouth")
        self.mode_combo.addItem("BGRT only (quiet boot)", "bgrt_only")
        self.mode_combo.addItem("Show boot messages", "messages")
        layout.addWidget(self.mode_combo)
        self.mode_description = QLabel()
        self.mode_description.setObjectName("muted")
        self.mode_description.setWordWrap(True)
        layout.addWidget(self.mode_description)

        self.plymouth_options = QWidget()
        plymouth_layout = QVBoxLayout(self.plymouth_options)
        plymouth_layout.setContentsMargins(0, 0, 0, 0)
        plymouth_layout.setSpacing(9)
        self.use_bgrt = QCheckBox("Use firmware BGRT image")
        self.use_bgrt.setToolTip(
            "In Plymouth splash mode, select a theme that requests the firmware background."
        )
        plymouth_layout.addWidget(self.use_bgrt)
        self.bgrt_help = QLabel()
        self.bgrt_help.setObjectName("muted")
        self.bgrt_help.setWordWrap(True)
        plymouth_layout.addWidget(self.bgrt_help)

        theme_label = QLabel("Non-BGRT splash theme")
        theme_label.setObjectName("sectionHeading")
        plymouth_layout.addWidget(theme_label)
        self.theme_combo = QComboBox()
        self.theme_combo.setMinimumWidth(250)
        plymouth_layout.addWidget(self.theme_combo)
        self.theme_description = QLabel()
        self.theme_description.setObjectName("muted")
        self.theme_description.setWordWrap(True)
        plymouth_layout.addWidget(self.theme_description)
        self.theme_config_note = QLabel()
        self.theme_config_note.setObjectName("info")
        self.theme_config_note.setWordWrap(True)
        self.theme_config_note.hide()
        plymouth_layout.addWidget(self.theme_config_note)
        layout.addWidget(self.plymouth_options)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.apply_button = QPushButton("Apply changes")
        self.apply_button.setObjectName("apply")
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self._confirm_apply)
        action_row.addWidget(self.apply_button, stretch=1)
        layout.addLayout(action_row)
        self.apply_progress = QProgressBar()
        self.apply_progress.setRange(0, 0)
        self.apply_progress.setTextVisible(False)
        self.apply_progress.setFixedHeight(10)
        self.apply_progress.hide()
        layout.addWidget(self.apply_progress)
        self.apply_status = QLabel()
        self.apply_status.setObjectName("muted")
        self.apply_status.setWordWrap(True)
        layout.addWidget(self.apply_status)
        layout.addStretch()

        self.mode_combo.currentIndexChanged.connect(self._refresh_controls)
        self.use_bgrt.toggled.connect(self._refresh_controls)
        self.theme_combo.currentIndexChanged.connect(self._refresh_controls)
        return card

    def _populate_ui(self) -> None:
        snapshot = self.snapshot
        self.efi_pill.setText("EFI active" if snapshot.efi_available else "EFI not detected")
        if not snapshot.efi_available:
            self.efi_pill.setObjectName("statusWarn")
            self.efi_pill.style().unpolish(self.efi_pill)
            self.efi_pill.style().polish(self.efi_pill)

        boot_value = "UEFI" if snapshot.efi_available else "Legacy / unknown"
        boot_note = "EFI firmware detected" if snapshot.efi_available else "No /sys/firmware/efi"
        self._set_metric(self.boot_metric, boot_value, boot_note)

        bgrt_value = "Available" if snapshot.bgrt_available else "Not found"
        bgrt_note = "Kernel ACPI interface" if snapshot.bgrt_available else "No ACPI BGRT table"
        self._set_metric(self.bgrt_metric, bgrt_value, bgrt_note)

        theme_name = snapshot.current_theme.title if snapshot.current_theme else "Unknown"
        current_uses_bgrt = bool(
            snapshot.current_theme and snapshot.current_theme.uses_firmware_background
        )
        usage_value = theme_name
        if current_uses_bgrt:
            usage_note = "Selected theme requests the firmware background"
        elif snapshot.bgrt_available:
            usage_note = "Theme does not request BGRT; visibility is not inferred"
        else:
            usage_note = "No BGRT table detected"
        self._set_metric(self.usage_metric, usage_value, usage_note)

        bg = snapshot.bgrt_metadata
        if snapshot.bgrt_image:
            try:
                image_data = snapshot.bgrt_image.read_bytes()
                image = QImage.fromData(QByteArray(image_data))
            except OSError as exc:
                image = QImage()
                self.error_label.setText(f"Could not read BGRT image: {exc}")
                self.error_label.show()
            if not image.isNull():
                self._bgrt_pixmap = QPixmap.fromImage(image)
                self._refresh_image_preview()
                self.image_details.setText(
                    f"{image.width()} × {image.height()} px · "
                    f"ACPI version {bg.get('version', 'unknown')} · "
                    f"position {bg.get('xoffset', '?')}, {bg.get('yoffset', '?')}"
                )
            elif not self.error_label.isVisible():
                self.image_preview.setText("BGRT image could not be decoded")
                self.image_details.setText("The kernel exposed an image file in an unsupported format.")
        else:
            self.image_preview.setText("No BGRT image available")
            self.image_details.setText("The kernel does not expose /sys/firmware/acpi/bgrt/image.")

        available_themes = [
            theme for theme in snapshot.alternative_themes if not theme.uses_firmware_background
        ]
        for theme in available_themes:
            self.theme_combo.addItem(theme.title, theme.directory)

        bgrt_themes = [
            theme for theme in snapshot.alternative_themes if theme.uses_firmware_background
        ]
        self._bgrt_theme = (
            snapshot.current_theme
            if snapshot.current_theme and snapshot.current_theme.uses_firmware_background
            else next((theme for theme in bgrt_themes if theme.directory == "bgrt"), None)
        )

        if snapshot.current_theme and not snapshot.current_theme.uses_firmware_background:
            preferred_theme_name = snapshot.current_theme.directory
        else:
            preferred_theme_name = snapshot.configured_theme_name
        if not any(theme.directory == preferred_theme_name for theme in available_themes):
            preferred_theme_name = "breeze"
        preferred_index = self.theme_combo.findData(preferred_theme_name)
        if preferred_index < 0:
            preferred_index = self.theme_combo.findData("spinner")
        if preferred_index < 0:
            preferred_index = 0
        if self.theme_combo.count():
            self.theme_combo.setCurrentIndex(preferred_index)

        if (
            snapshot.current_theme
            and snapshot.configured_theme_name
            and snapshot.configured_theme_name != snapshot.current_theme.directory
        ):
            configured_theme = next(
                (
                    theme
                    for theme in snapshot.themes
                    if theme.directory == snapshot.configured_theme_name
                ),
                None,
            )
            configured_name = (
                configured_theme.title if configured_theme else snapshot.configured_theme_name
            )
            self.theme_config_note.setText(
                f"The Plymouth config requests {configured_name}, but the system default "
                f"theme selects {snapshot.current_theme.title}. The initramfs build normally "
                "packages the selected theme, so this mismatch can affect the "
                "boot splash. Applying a change updates both selections."
            )
            self.theme_config_note.show()
        else:
            self.theme_config_note.hide()

        self.use_bgrt.setChecked(current_uses_bgrt)
        self.use_bgrt.setEnabled(
            snapshot.bgrt_available
            and self._bgrt_theme is not None
            and snapshot.efi_available
            and bool(snapshot.theme_manager_path)
        )
        mode_index = self.mode_combo.findData(snapshot.boot_mode)
        if mode_index >= 0:
            self.mode_combo.setCurrentIndex(mode_index)
        if not snapshot.plymouth_available:
            self.error_label.setText("Plymouth was not detected. Theme changes are unavailable.")
            self.error_label.show()
        elif not available_themes:
            self.error_label.setText("No non-BGRT Plymouth themes were found.")
            self.error_label.show()

        if snapshot.errors:
            self.error_label.setText("\n".join(snapshot.errors))
            self.error_label.show()
        self._refresh_controls()
        QTimer.singleShot(0, self._refresh_image_preview)

    def _set_metric(self, card: QFrame, value: str, note: str) -> None:
        labels = card.findChildren(QLabel)
        labels[1].setText(value)
        labels[2].setText(note)

    def _refresh_image_preview(self) -> None:
        pixmap = getattr(self, "_bgrt_pixmap", None)
        if pixmap is not None and not pixmap.isNull():
            self.image_preview.setPixmap(
                pixmap.scaled(
                    self.image_preview.contentsRect().size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self._refresh_image_preview)

    def _selected_theme(self) -> PlymouthTheme | None:
        directory = self.theme_combo.currentData()
        return next(
            (theme for theme in self.snapshot.themes if theme.directory == directory),
            None,
        )

    def _desired_theme(self) -> PlymouthTheme | None:
        if self._desired_boot_mode() != "plymouth":
            return None
        if self.use_bgrt.isChecked():
            return self._bgrt_theme
        return self._selected_theme()

    def _desired_boot_mode(self) -> str:
        return str(self.mode_combo.currentData() or "messages")

    def _refresh_controls(self, *_args) -> None:
        mode = self._desired_boot_mode()
        busy = self._pending_mode is not None
        using_bgrt = self.use_bgrt.isChecked() and mode == "plymouth"
        self.mode_combo.setEnabled(not busy)
        self.plymouth_options.setVisible(mode == "plymouth")
        self.use_bgrt.setEnabled(
            mode == "plymouth"
            and self.snapshot.bgrt_available
            and self._bgrt_theme is not None
        )
        self.theme_combo.setEnabled(
            mode == "plymouth" and not using_bgrt and self.theme_combo.count() > 0
        )
        theme = self._desired_theme()
        if mode == "bgrt_only":
            self.mode_description.setText(
                "Plymouth is disabled and boot messages stay quiet. The firmware BGRT may "
                "remain visible, but firmware controls whether its logo is shown."
            )
        elif mode == "messages":
            self.mode_description.setText(
                "Plymouth is disabled and quiet/splash boot flags are removed so kernel and "
                "systemd messages can appear. Firmware may still draw its logo before Linux."
            )
        else:
            self.mode_description.setText(
                "Plymouth displays its splash. Choose whether its theme requests the firmware "
                "BGRT background."
            )
        if mode != "plymouth":
            self.bgrt_help.setText(
                "BGRT is supplied by firmware and is read-only. This mode changes Linux boot "
                "arguments; it cannot erase a logo drawn by firmware."
            )
        elif using_bgrt:
            self.bgrt_help.setText(
                f"The selected {theme.title} theme requests the firmware background. "
                "The splash remains enabled."
                if theme
                else "No firmware-background theme is available in Plymouth alternatives."
            )
        else:
            self.bgrt_help.setText(
                "The selected theme does not request BGRT. The splash stays enabled and uses "
                "that theme; a theme that preserves a transparent firmware framebuffer may "
                "still show the firmware image."
            )
        self.theme_description.setText(theme.description if theme else "")

        current_directory = self.snapshot.current_theme_name
        desired_directory = theme.directory if theme else None
        changed = mode != self.snapshot.boot_mode or (
            mode == "plymouth"
            and desired_directory is not None
            and desired_directory != current_directory
        )
        supported = bool(
            self.snapshot.pkexec_path
            and self.snapshot.grub_config_path
            and self.snapshot.grub_update_path
            and (
                Path(self.snapshot.grub_update_path).name == "update-grub"
                or self.snapshot.grub_generated_config
            )
            and (
                mode != "plymouth"
                or (
                    self.snapshot.plymouth_available
                    and self.snapshot.initramfs_path
                    and self.snapshot.theme_manager_path
                    and theme in self.snapshot.alternative_themes
                    and theme
                )
            )
            and PRIVILEGED_PYTHON.is_file()
            and PRIVILEGED_HELPER.is_file()
        )
        self.apply_button.setEnabled(supported and not busy)
        if not supported:
            self.apply_status.setText(
                "This mode requires PolicyKit, a supported GRUB configuration, and the trusted "
                "local helper. Plymouth mode also requires a theme and initramfs tool."
            )
        elif self._pending_mode is not None:
            self.apply_status.setText("Waiting for authorization and applying boot settings…")
        elif not changed:
            self.apply_status.setText(
                f"Current mode: {self.mode_combo.currentText()}. Choose another mode or theme "
                "to make a change."
            )
        elif mode != "plymouth":
            self.apply_status.setText("Applying updates GRUB and regenerates its boot configuration.")
        else:
            self.apply_status.setText(
                f"Will set {theme.title if theme else 'theme'} and rebuild initramfs."
            )

    def _confirm_apply(self) -> None:
        mode = self._desired_boot_mode()
        theme = self._desired_theme()
        if mode == "plymouth" and theme is None:
            QMessageBox.warning(self, "Theme unavailable", "The selected Plymouth theme is unavailable.")
            return
        local_helper_warning = ""
        if not _trusted_helper_installed():
            local_helper_warning = (
                "\n\nThe helper from this project folder will run with administrator "
                "privileges. Continue only if you trust this copy."
            )
        response = QMessageBox.question(
            self,
            "Apply boot settings",
            f"{self._confirmation_summary(mode, theme)}\n\n"
            "Administrator authorization will be requested once for this operation. The firmware "
            "BGRT table will not be modified. The firmware may still draw its logo before Linux."
            f"{local_helper_warning}",
            QMessageBox.StandardButton.Apply | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if response == QMessageBox.StandardButton.Apply:
            self._apply_settings(mode, theme)

    @staticmethod
    def _confirmation_summary(mode: str, theme: PlymouthTheme | None) -> str:
        if mode == "bgrt_only":
            return "Disable the Plymouth splash, keep boot quiet, and try to leave only firmware BGRT visible?"
        if mode == "messages":
            return "Disable the Plymouth splash and show kernel/systemd boot messages?"
        return f"Use the {theme.title if theme else 'selected'} Plymouth theme and rebuild initramfs?"

    def _apply_settings(self, mode: str, theme: PlymouthTheme | None) -> None:
        self._pending_mode = mode
        self._apply_output_buffer.clear()
        self._apply_response = None
        self._process = QProcess(self)
        self._process.setProgram(self.snapshot.pkexec_path)
        self._process.setArguments(
            [
                str(PRIVILEGED_PYTHON),
                str(PRIVILEGED_HELPER),
                "--apply-settings",
                mode,
                theme.directory if theme else "",
                str(theme.uses_firmware_background).lower() if theme else "false",
            ]
        )
        self._process.readyReadStandardOutput.connect(self._read_apply_output)
        self._process.finished.connect(self._apply_finished)
        self._process.errorOccurred.connect(self._apply_process_error)
        self.apply_progress.show()
        self.apply_status.setText("Waiting for administrator authorization…")
        self._refresh_controls()
        self._process.start()

    def _read_apply_output(self) -> None:
        if self._process is None:
            return
        self._apply_output_buffer.extend(bytes(self._process.readAllStandardOutput()))
        while b"\n" in self._apply_output_buffer:
            line, _, remainder = self._apply_output_buffer.partition(b"\n")
            self._apply_output_buffer = bytearray(remainder)
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict):
                continue
            if isinstance(message.get("progress"), str):
                self.apply_status.setText(message["progress"])
            elif "ok" in message:
                self._apply_response = message

    def _apply_finished(self, exit_code: int, exit_status) -> None:
        process = self._process
        if process is None:
            return
        self._read_apply_output()
        stderr = bytes(process.readAllStandardError()).decode(errors="replace").strip()
        process.deleteLater()
        self._process = None
        self._pending_mode = None
        self.apply_progress.hide()
        response = self._apply_response or {}

        if (
            exit_code == 0
            and exit_status == QProcess.ExitStatus.NormalExit
            and response.get("ok") is True
        ):
            self.snapshot = scan_system()
            self._refresh_after_apply()
            QMessageBox.information(
                self,
                "Changes applied",
                "Boot settings updated successfully. Restart to use the new boot mode.",
            )
        else:
            error = response.get("error")
            if not error:
                error = stderr or "Administrator authorization was cancelled or the operation failed."
            self.apply_status.setText(str(error))
            QMessageBox.critical(self, "Could not apply changes", str(error))
        self._refresh_controls()

    def _apply_process_error(self, _error) -> None:
        if self._process is None or self._process.state() != QProcess.ProcessState.NotRunning:
            return
        details = self._process.errorString()
        self._process.deleteLater()
        self._process = None
        self._pending_mode = None
        self.apply_progress.hide()
        self.apply_status.setText(f"Could not start administrator authorization: {details}")
        self._refresh_controls()

    def _refresh_after_apply(self) -> None:
        self.theme_combo.blockSignals(True)
        self.theme_combo.clear()
        self.use_bgrt.blockSignals(True)
        self._populate_ui()
        self.use_bgrt.blockSignals(False)
        self.theme_combo.blockSignals(False)

    def closeEvent(self, event) -> None:
        if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
            if self._pending_mode is not None:
                event.ignore()
                self.apply_status.setText("Wait for the boot settings update to finish before closing.")
                return
        super().closeEvent(event)


def main() -> int:
    if len(sys.argv) > 1:
        from bgrt_manager.cli import main as terminal_main

        return terminal_main(sys.argv[1:])
    if sys.stdin.isatty():
        from bgrt_manager.cli import main as terminal_main

        return terminal_main(["--terminal"])
    app = QApplication(sys.argv)
    app.setApplicationName("BGRT Manager")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
