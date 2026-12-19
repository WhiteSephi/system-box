"""Tests for per-widget monitor memory, strict visibility checks, and off-screen rescue."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from src.app import SystemBoxApp
from src.config import AppConfig, WidgetConfig
from src.sensors.models import SystemSnapshot
from src.ui.clock_widget import ClockWidget
from src.ui.screen_placement import (
    compute_default_position,
    find_best_screen_for_rect,
    find_screen_by_id,
    get_screen_id,
    is_rect_visible_on_rect,
    resolve_target_placement,
)


def _ensure_qapp() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


class _FakeScreen:
    """Lightweight QScreen stand-in using generic dummy hardware identifiers."""

    def __init__(
        self,
        avail: QRect,
        name: str = "DP-1",
        manufacturer: str = "GenericDisplay",
        model: str = "Monitor-27",
        serial: str = "SN-0001",
    ) -> None:
        self._avail = avail
        self._name = name
        self._manufacturer = manufacturer
        self._model = model
        self._serial = serial

    def availableGeometry(self) -> QRect:
        return self._avail

    def name(self) -> str:
        return self._name

    def manufacturer(self) -> str:
        return self._manufacturer

    def model(self) -> str:
        return self._model

    def serialNumber(self) -> str:
        return self._serial


def test_screen_id_and_matching_with_fallback() -> None:
    s1 = _FakeScreen(QRect(0, 0, 1920, 1080), name="DP-1", manufacturer="VendorA", model="ModelX", serial="111")
    s2 = _FakeScreen(QRect(-1920, 0, 1920, 1080), name="HDMI-1", manufacturer="", model="", serial="")

    assert get_screen_id(s1) == "VendorA|ModelX|111"  # type: ignore[arg-type]
    assert get_screen_id(s2) == "HDMI-1"  # type: ignore[arg-type]
    assert find_screen_by_id([s1, s2], "VendorA|ModelX|111") is s1  # type: ignore[list-item]
    assert find_screen_by_id([s1, s2], "HDMI-1") is s2  # type: ignore[list-item]
    assert find_screen_by_id([s1, s2], "DP-1") is s1  # type: ignore[list-item]
    assert find_screen_by_id([s1, s2], "Missing|Monitor|999") is None  # type: ignore[list-item]


def test_strict_visibility_and_negative_coordinates() -> None:
    primary_avail = QRect(0, 0, 1920, 1040)
    left_avail = QRect(-1920, 0, 1920, 1040)
    top_avail = QRect(0, -1080, 1920, 1040)

    # 1px or 15px intersection must be rejected
    barely_1px = QRect(1919, 100, 300, 200)
    barely_15px = QRect(1905, 100, 300, 200)
    assert not is_rect_visible_on_rect(barely_1px, primary_avail)
    assert not is_rect_visible_on_rect(barely_15px, primary_avail)

    # Header completely above screen (even if bottom >40px is visible) must be rejected
    hidden_header = QRect(100, -100, 300, 200)
    assert not is_rect_visible_on_rect(hidden_header, primary_avail)

    # >=40x40 visible with grabbable header is accepted
    visible_edge = QRect(1860, 100, 300, 200)
    assert is_rect_visible_on_rect(visible_edge, primary_avail)

    # Negative coordinates on left/top monitors are valid
    left_widget = QRect(-1800, 120, 320, 240)
    top_widget = QRect(200, -900, 320, 240)
    assert is_rect_visible_on_rect(left_widget, left_avail)
    assert is_rect_visible_on_rect(top_widget, top_avail)

    s_primary = _FakeScreen(primary_avail, name="DP-1", serial="001")
    s_left = _FakeScreen(left_avail, name="DP-2", serial="002")
    assert find_best_screen_for_rect(left_widget, [s_primary, s_left]) is s_left  # type: ignore[list-item]
    assert find_best_screen_for_rect(QRect(5000, 5000, 320, 240), [s_primary, s_left]) is None  # type: ignore[list-item]


def test_offscreen_rescue_staggered_and_preserves_negative_coords() -> None:
    primary = _FakeScreen(QRect(0, 0, 1920, 1040), name="DP-1", serial="001")
    left = _FakeScreen(QRect(-1920, 0, 1920, 1040), name="DP-2", serial="002")

    # Legacy negative coordinates on active left monitor must be preserved and backfilled
    wc_left = WidgetConfig(pos_x=-1500, pos_y=120, width=300, height=200)
    res_left = resolve_target_placement(
        wc_left,
        "clock",
        QSize(300, 200),
        [primary, left],  # type: ignore[list-item]
        primary,  # type: ignore[arg-type]
    )
    assert res_left.pos == QPoint(-1500, 120)
    assert res_left.screen is left
    assert res_left.should_backfill_screen_memory is True

    # Multiple off-screen widgets rescued simultaneously must not stack on identical coordinates
    occupied: list[QRect] = []
    rescued_positions: list[QPoint] = []
    for key in ("clock", "gpu", "cpu", "storage"):
        wc_off = WidgetConfig(pos_x=3943, pos_y=2160, width=300, height=220)
        res = resolve_target_placement(
            wc_off,
            key,
            QSize(300, 220),
            [primary],  # type: ignore[list-item]
            primary,  # type: ignore[arg-type]
            occupied_rects=occupied,
        )
        assert is_rect_visible_on_rect(QRect(res.pos, QSize(300, 220)), primary.availableGeometry())
        assert res.pos not in rescued_positions
        rescued_positions.append(res.pos)
        occupied.append(QRect(res.pos, QSize(300, 220)))


def test_fallback_does_not_overwrite_memory_and_returns_on_screen_added() -> None:
    app = _ensure_qapp()
    primary = _FakeScreen(QRect(0, 0, 1920, 1040), name="DP-1", manufacturer="VendorA", model="Main", serial="001")
    secondary = _FakeScreen(QRect(1920, 0, 2560, 1400), name="DP-2", manufacturer="VendorB", model="Side", serial="002")
    sec_id = get_screen_id(secondary)  # type: ignore[arg-type]

    cfg = AppConfig()
    cfg.save = lambda path=None: True  # type: ignore[method-assign]
    wc = cfg.get_widget("clock")
    wc.pos_x = 2220
    wc.pos_y = 200
    wc.preferred_screen = sec_id
    wc.screen_offset_x = 300
    wc.screen_offset_y = 200

    # Start with only primary connected -> fallback mode
    with (
        patch.object(QApplication, "screens", return_value=[primary]),
        patch.object(QApplication, "primaryScreen", return_value=primary),
    ):
        w = ClockWidget(cfg)
        assert w._on_fallback_screen is True
        assert is_rect_visible_on_rect(w.frameGeometry(), primary.availableGeometry())

        # Persisting geometry (e.g. on quit or resize) while on fallback must NOT clobber memory
        w._persist_geometry()
        assert wc.preferred_screen == sec_id
        assert wc.screen_offset_x == 300
        assert wc.screen_offset_y == 200
        assert wc.pos_x == 2220
        assert wc.pos_y == 200

    # Reconnect secondary monitor with shifted origin/resolution -> widget returns & clamps
    secondary_shifted = _FakeScreen(
        QRect(-2560, 100, 2560, 1400),
        name="DP-2",
        manufacturer="VendorB",
        model="Side",
        serial="002",
    )
    with (
        patch.object(QApplication, "screens", return_value=[primary, secondary_shifted]),
        patch.object(QApplication, "primaryScreen", return_value=primary),
    ):
        w.reconcile_screen_placement()
        assert w._on_fallback_screen is False
        assert w.pos() == QPoint(-2560 + 300, 100 + 200)

    w.close()
    app.processEvents()


def test_manual_drag_in_fallback_updates_preferred_screen() -> None:
    app = _ensure_qapp()
    primary = _FakeScreen(QRect(0, 0, 1920, 1040), name="DP-1", manufacturer="VendorA", model="Main", serial="001")
    cfg = AppConfig()
    cfg.save = lambda path=None: True  # type: ignore[method-assign]
    wc = cfg.get_widget("clock")
    wc.preferred_screen = "VendorB|Side|002"
    wc.screen_offset_x = 400
    wc.screen_offset_y = 300

    with (
        patch.object(QApplication, "screens", return_value=[primary]),
        patch.object(QApplication, "primaryScreen", return_value=primary),
    ):
        w = ClockWidget(cfg)
        assert w._on_fallback_screen is True

        # Simulate active user drag & drop on primary screen
        w._user_dragging = True
        w._on_fallback_screen = False
        w.move(120, 140)
        rel_ev = QMouseEvent(
            QMouseEvent.Type.MouseButtonRelease,
            QPoint(10, 10),
            QPoint(130, 150),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        w.mouseReleaseEvent(rel_ev)

        assert w._on_fallback_screen is False
        assert wc.preferred_screen == "VendorA|Main|001"
        assert wc.screen_offset_x == 120
        assert wc.screen_offset_y == 140
        assert wc.pos_x == 120
        assert wc.pos_y == 140

    w.close()
    app.processEvents()


def test_reset_position_and_app_reset_all_positions() -> None:
    app = _ensure_qapp()
    primary = _FakeScreen(QRect(0, 0, 1920, 1040), name="DP-1", manufacturer="VendorA", model="Main", serial="001")
    cfg = AppConfig()
    cfg.save = lambda path=None: True  # type: ignore[method-assign]
    for key in ("clock", "gpu", "cpu", "storage"):
        wc = cfg.get_widget(key)
        wc.pos_x = 4500
        wc.pos_y = 3200
        wc.preferred_screen = "VendorB|Missing|999"
        wc.screen_offset_x = 200
        wc.screen_offset_y = 200

    with (
        patch("src.app.SensorManager") as mock_mgr_cls,
        patch("src.app.QSystemTrayIcon.show"),
        patch.object(QApplication, "screens", return_value=[primary]),
        patch.object(QApplication, "primaryScreen", return_value=primary),
    ):
        mock_mgr_cls.return_value.list_gpus.return_value = []
        mock_mgr_cls.return_value.list_disks.return_value = []
        mock_mgr_cls.return_value.poll.return_value = SystemSnapshot()
        controller = SystemBoxApp(app, cfg)

        # Initially on fallback because preferred_screen is missing
        assert all(w._on_fallback_screen for w in controller._widgets.values())

        # Reset all positions onto primary
        controller.reset_all_positions()
        positions: list[QPoint] = []
        for key, widget in controller._widgets.items():
            wc = cfg.get_widget(key)
            assert widget._on_fallback_screen is False
            assert wc.preferred_screen == "VendorA|Main|001"
            assert is_rect_visible_on_rect(widget.frameGeometry(), primary.availableGeometry())
            assert widget.pos() not in positions
            positions.append(widget.pos())

        controller._poll_timer.stop()
        controller._screen_change_timer.stop()
        for w in controller._widgets.values():
            w.close()


def test_config_roundtrip_with_screen_memory_and_negative_coords(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.json"
    cfg = AppConfig()
    wc = cfg.get_widget("cpu")
    wc.pos_x = -1200
    wc.pos_y = -400
    wc.preferred_screen = "VendorA|Monitor-27|SN-0001"
    wc.screen_offset_x = 200
    wc.screen_offset_y = 100
    cfg.save(cfg_file)

    loaded = AppConfig.load(cfg_file)
    loaded_wc = loaded.get_widget("cpu")
    assert loaded_wc.pos_x == -1200
    assert loaded_wc.pos_y == -400
    assert loaded_wc.preferred_screen == "VendorA|Monitor-27|SN-0001"
    assert loaded_wc.screen_offset_x == 200
    assert loaded_wc.screen_offset_y == 100
    assert compute_default_position("clock", QSize(250, 185), QRect(0, 0, 1920, 1040)).x() >= 0
