from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QPoint, QTimer
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QLabel, QMenu

from src import __version__
from src.config import AppConfig
from src.sensors.models import GpuInfo, SystemSnapshot
from src.sensors.psutil_provider import PsutilSystemProvider
from src.themes import THEMES
from src.ui.cpu_widget import CpuSystemWidget
from src.ui.settings_dlg import SettingsDialog


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_settings_dialog_themes_disks_and_hardware_label() -> None:
    app = _ensure_qapp()
    cfg = AppConfig()
    cfg.save = lambda: None  # avoid writing to user config
    applied: list[bool] = []
    gpus = [GpuInfo(index=0, name="AMD GPU (card1)", vendor="amd", backend="sysfs")]
    disks = ["nvme0n1", "nvme1n1"]

    dlg = SettingsDialog(cfg, gpus, lambda: applied.append(True), disks=disks)
    dlg.tabs.setCurrentIndex(SettingsDialog.TAB_KEYS["about"])
    dlg.show()
    app.processEvents()

    # Hardware label in About tab should get full width and sufficient height
    hw_labels = [lbl for lbl in dlg.findChildren(QLabel) if "AMD GPU" in lbl.text()]
    assert len(hw_labels) == 1
    assert hw_labels[0].width() >= 400
    assert hw_labels[0].height() >= hw_labels[0].fontMetrics().height()

    # Theme preview and immediate apply
    assert all("FRITZ!Box" not in name for name in THEMES)
    idx_mono = dlg.cmb_theme.findText("Minimalist Monochrome (Weiß & Grau)")
    assert idx_mono >= 0
    dlg.cmb_theme.setCurrentIndex(idx_mono)
    dlg.cmb_theme.activated.emit(idx_mono)
    assert dlg.btn_col_primary.hex_color == "#FFFFFF"

    idx_amber = dlg.cmb_theme.findText("Amber Terminal (Bernstein & Graphit)")
    assert idx_amber >= 0
    dlg.cmb_theme.setCurrentIndex(idx_amber)
    with patch("src.ui.settings_dlg.set_autostart"):
        dlg._apply_preset_theme()
    assert cfg.primary_color == "#FFB300"
    assert len(applied) == 1

    # Manual color change switches dropdown to 'Benutzerdefiniert'
    dlg.btn_col_primary._on_color_chosen("#123456")
    assert dlg.cmb_theme.currentText() == "Benutzerdefiniert"

    # Disk selection saved to config
    assert dlg.cmb_disk.itemText(0) == "Alle Datenträger (Summe)"
    assert dlg.cmb_disk.count() == 3
    dlg.cmb_disk.setCurrentIndex(2)
    with patch("src.ui.settings_dlg.set_autostart"):
        dlg._save_to_config()
    assert cfg.cpu_disk_device == "nvme1n1"

    dlg.close()


def test_context_menu_matches_trafficbox_layout() -> None:
    from src.ui.clock_widget import ClockWidget
    from src.ui.gpu_widget import GpuWidget
    from src.ui.storage_widget import StorageWidget

    _ensure_qapp()
    cfg = AppConfig()
    w = CpuSystemWidget(cfg)
    captured: list[str] = []
    emitted_tabs: list[str] = []
    w.settings_requested.connect(emitted_tabs.append)

    def capture_and_close() -> None:
        for top in QApplication.topLevelWidgets():
            if isinstance(top, QMenu) and top.isVisible():
                for act in top.actions():
                    captured.append("---" if act.isSeparator() else act.text())
                top.actions()[0].trigger()
                top.actions()[-2].trigger()
                top.close()

    QTimer.singleShot(50, capture_and_close)
    ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(10, 10), QPoint(100, 100))
    w.contextMenuEvent(ev)
    assert captured == [
        "Einstellungen...",
        "---",
        "Immer im Vordergrund",
        "Position sperren",
        "Position zurücksetzen",
        "---",
        "Widget ausblenden",
        "---",
        "Über SystemBox...",
        "Beenden",
    ]
    assert emitted_tabs == ["cpu", "about"]
    w.close()

    # Verify gear/settings tab keys for all remaining widgets
    for cls, expected_key in (
        (ClockWidget, "clock"),
        (GpuWidget, "gpu"),
        (StorageWidget, "storage"),
    ):
        widget = cls(cfg)
        tabs: list[str] = []
        widget.settings_requested.connect(tabs.append)
        widget.settings_requested.emit(widget.widget_key)
        assert tabs == [expected_key]
        assert expected_key in SettingsDialog.TAB_KEYS
        widget.close()


def test_psutil_per_disk_io_selection_and_switch_reset() -> None:
    fake_all_1 = SimpleNamespace(read_bytes=1_000_000, write_bytes=500_000)
    fake_nvme0_1 = SimpleNamespace(read_bytes=200_000, write_bytes=100_000)
    fake_nvme0_2 = SimpleNamespace(read_bytes=200_000 + 10 * 1024 * 1024, write_bytes=100_000)

    with (
        patch("src.sensors.psutil_provider.psutil.disk_io_counters") as mock_io,
        patch("src.sensors.psutil_provider.psutil.cpu_percent", return_value=[10.0, 20.0]),
        patch("src.sensors.psutil_provider.psutil.virtual_memory") as mock_vm,
        patch("src.sensors.psutil_provider.psutil.swap_memory") as mock_sw,
    ):
        mock_vm.return_value = SimpleNamespace(used=4 * 1024**3, total=16 * 1024**3, percent=25.0)
        mock_sw.return_value = SimpleNamespace(used=0, total=0, percent=0.0)

        mock_io.return_value = fake_all_1
        prov = PsutilSystemProvider()

        # Switch to specific disk -> delta must reset to 0.0 (no cross-device spike)
        mock_io.side_effect = lambda perdisk=False: {"nvme0n1": fake_nvme0_1} if perdisk else fake_all_1
        s1 = prov.read_system(disk_device="nvme0n1")
        assert s1.disk_read_mb_s == 0.0

        # Second poll on same disk -> positive throughput
        mock_io.side_effect = lambda perdisk=False: {"nvme0n1": fake_nvme0_2} if perdisk else fake_all_1
        s2 = prov.read_system(disk_device="nvme0n1")
        assert s2.disk_read_mb_s > 0.0


def test_app_tray_menu_escaping_and_visibility() -> None:
    from src.app import SystemBoxApp

    app = _ensure_qapp()
    cfg = AppConfig()
    cfg.save = lambda: None
    with (
        patch("src.app.SensorManager") as mock_mgr_cls,
        patch("src.app.QSystemTrayIcon.show"),
    ):
        mock_mgr_cls.return_value.list_gpus.return_value = []
        mock_mgr_cls.return_value.list_disks.return_value = []
        mock_mgr_cls.return_value.poll.return_value = SystemSnapshot()
        controller = SystemBoxApp(app, cfg)
        labels = [act.text() for act in controller._tray_widget_actions.values()]
        assert "Uhrzeit && Datum" in labels
        assert "System" in labels
        tray_texts = [act.text() for act in controller._tray_menu.actions()]
        assert "Alle Positionen zurücksetzen" in tray_texts
        controller._poll_timer.stop()
        for w in controller._widgets.values():
            w.close()


def test_settings_dialog_compact_tabs_and_display_subpages() -> None:
    app = _ensure_qapp()
    cfg = AppConfig()
    cfg.save = lambda: None

    dlg = SettingsDialog(cfg, [], lambda: None)
    dlg.resize(720, 520)
    dlg.show()
    app.processEvents()

    tab_titles = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
    assert tab_titles == [
        "Allgemein",
        "Anzeige",
        "Uhrzeit",
        "GPU",
        "System",
        "Datenträger",
        "Über",
    ]
    if app.platformName() != "offscreen":
        assert dlg.tabs.tabBar().sizeHint().width() <= dlg.tabs.width()
    else:
        # Offscreen QPA falls back to wider generic fonts than native Segoe UI / Noto Sans
        assert dlg.tabs.tabBar().sizeHint().width() <= 780

    dlg.select_tab("theme")
    assert dlg.tabs.currentIndex() == 1
    assert dlg.display_stack.currentIndex() == 1
    assert dlg.btn_sub_theme.isChecked()

    dlg.select_tab("display")
    assert dlg.tabs.currentIndex() == 1
    assert dlg.display_stack.currentIndex() == 0
    assert dlg.btn_sub_display.isChecked()

    dlg.btn_sub_theme.click()
    assert dlg.display_stack.currentIndex() == 1
    dlg.btn_sub_display.click()
    assert dlg.display_stack.currentIndex() == 0

    for key, expected_idx in (
        ("general", 0),
        ("clock", 2),
        ("gpu", 3),
        ("cpu", 4),
        ("system", 4),
        ("storage", 5),
        ("about", 6),
    ):
        dlg.select_tab(key)
        assert dlg.tabs.currentIndex() == expected_idx

    general_tab = dlg.tabs.widget(0)
    assert dlg.spn_interval.parentWidget() is not None
    assert general_tab.isAncestorOf(dlg.spn_interval)
    assert general_tab.isAncestorOf(dlg.spn_history)

    dlg.close()


def test_settings_dialog_options_have_tooltips_and_concise_labels() -> None:
    from PySide6.QtWidgets import QCheckBox, QComboBox, QSlider, QSpinBox

    _ensure_qapp()
    cfg = AppConfig()
    cfg.save = lambda: None
    dlg = SettingsDialog(cfg, [], lambda: None)

    option_widgets = (
        dlg.findChildren(QCheckBox)
        + dlg.findChildren(QSpinBox)
        + dlg.findChildren(QSlider)
        + dlg.findChildren(QComboBox)
    )
    assert option_widgets
    for widget in option_widgets:
        assert widget.toolTip().strip(), f"Missing tooltip on {widget!r} ({getattr(widget, 'text', lambda: '')()})"

    for chk in dlg.findChildren(QCheckBox):
        assert len(chk.text()) <= 45, f"Checkbox label too long: {chk.text()!r}"

    dlg.close()


def test_settings_dialog_about_tab_grid_and_narrow_resize() -> None:
    from PySide6.QtWidgets import QGridLayout, QGroupBox, QPushButton

    _ensure_qapp()
    cfg = AppConfig()
    cfg.save = lambda: None
    dlg = SettingsDialog(cfg, [GpuInfo(index=0, name="Test GPU", vendor="nvidia", backend="nvml")], lambda: None)
    dlg.select_tab("about")
    dlg.resize(500, 420)
    assert dlg.minimumWidth() <= 500
    assert dlg.minimumHeight() <= 420
    assert dlg.width() == 500
    assert dlg.height() == 420

    about_tab = dlg.tabs.currentWidget()
    assert about_tab is not None
    assert dlg.lbl_about_version.text() == f"v{__version__}"
    assert "WhiteSephi" in dlg.lbl_about_author.text()

    grids = about_tab.findChildren(QGridLayout)
    btn_grids = [
        g for g in grids
        if g.rowCount() == 2 and g.columnCount() == 2 and g.count() == 4
        and isinstance(g.itemAtPosition(0, 0).widget(), QPushButton)
    ]
    assert len(btn_grids) == 1
    grid = btn_grids[0]
    for r in range(2):
        for c in range(2):
            item = grid.itemAtPosition(r, c)
            assert item is not None
            assert isinstance(item.widget(), QPushButton)

    diag_boxes = [box for box in about_tab.findChildren(QGroupBox) if "System-Diagnose" in box.title()]
    assert len(diag_boxes) == 1
    info_labels = [
        lbl
        for lbl in diag_boxes[0].findChildren(QLabel)
        if not lbl.text().endswith(":")
    ]
    assert len(info_labels) == 4
    assert all(lbl.wordWrap() for lbl in info_labels)

    dlg.close()


def test_settings_dialog_spontaneous_hide_does_not_overwrite_geometry() -> None:
    from unittest.mock import patch
    from PySide6.QtGui import QHideEvent

    class _SpontaneousHideEvent(QHideEvent):
        def spontaneous(self) -> bool:
            return True

    _ensure_qapp()
    cfg = AppConfig(settings_pos_x=120, settings_pos_y=140, settings_width=640, settings_height=520)
    cfg.save = lambda: None
    dlg = SettingsDialog(cfg, [], lambda: None)

    with patch.object(dlg, "_save_geometry_to_config") as mock_save:
        dlg.hideEvent(_SpontaneousHideEvent())
        mock_save.assert_not_called()

    normal_ev = QHideEvent()
    with patch.object(dlg, "isMinimized", return_value=True):
        with patch.object(dlg, "_save_geometry_to_config") as mock_save:
            dlg.hideEvent(normal_ev)
            mock_save.assert_not_called()

    dlg.close()


def test_open_settings_restores_minimized_dialog() -> None:
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from src.app import SystemBoxApp

    fake_dlg = MagicMock()
    fake_dlg.isVisible.return_value = True
    fake_dlg.isMinimized.return_value = True
    dummy_app = SimpleNamespace(_settings_dlg=fake_dlg)

    SystemBoxApp.open_settings(dummy_app, "about")

    fake_dlg.select_tab.assert_called_once_with("about")
    fake_dlg.showNormal.assert_called_once()
    fake_dlg.raise_.assert_called_once()
    fake_dlg.activateWindow.assert_called_once()
