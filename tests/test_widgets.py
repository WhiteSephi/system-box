"""Tests for SystemBox widgets, compact mode, HiDPI scaling and snapshot updates."""

from __future__ import annotations

import os

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from src.config import AppConfig
from src.sensors.models import CpuSystemSample, GpuSample, SystemSnapshot
from src.ui.clock_widget import ClockWidget, format_uptime
from src.ui.cpu_widget import CpuSystemWidget
from src.ui.gpu_widget import GpuWidget
from src.ui.graph_canvas import MiniLiveGraphWidget


def _ensure_qapp() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_format_uptime() -> None:
    assert format_uptime(45) == "0m"
    assert format_uptime(3660) == "1h 01m"
    assert format_uptime(90060) == "1d 1h 01m"


def test_widgets_update_scaling_and_compact_mode() -> None:
    _ensure_qapp()
    cfg = AppConfig()
    cfg.ui_scale_percent = 250

    snap = SystemSnapshot(
        cpu=CpuSystemSample(
            cpu_percent=18.2,
            cpu_max_core_percent=64.0,
            cpu_freq_mhz=4500.0,
            cpu_temp_c=None,
            ram_used_gb=12.4,
            ram_total_gb=32.0,
            ram_percent=38.8,
            disk_read_mb_s=12.3,
            disk_write_mb_s=4.5,
            uptime_seconds=7200,
        ),
        active_gpu=GpuSample(
            index=0,
            name="Generic Test GPU",
            vendor="nvidia",
            available=True,
            util_percent=73.0,
            clock_mhz=2100,
            temp_c=64.0,
            fan_rpm=1450,
            fan_percent=48,
            vram_used_mb=6144.0,
            vram_total_mb=16384.0,
            power_watts=195.0,
            power_limit_watts=300.0,
            throttle_reasons=["PowerCap"],
        ),
    )

    clock = ClockWidget(cfg)
    gpu = GpuWidget(cfg)
    cpu = CpuSystemWidget(cfg)

    for w in (clock, gpu, cpu):
        w.update_snapshot(snap)
        w.apply_config()

    assert "Generic Test GPU" in gpu.lbl_title.text()
    assert gpu.lbl_throttle.isVisibleTo(gpu)
    assert not cpu.lbl_temp_pill.isVisibleTo(cpu)

    clock.close()

    gpu.close()
    cpu.close()


def test_widget_edge_snapping() -> None:
    app = _ensure_qapp()
    cfg = AppConfig()
    clock = ClockWidget(cfg)
    screen = app.primaryScreen()
    if screen is not None:
        avail = screen.availableGeometry()
        snapped = clock._snap_position(QPoint(avail.x() + 8, avail.y() + 10), snap_dist=14)
        assert snapped.x() == avail.x()
        assert snapped.y() == avail.y()
    clock.close()



def test_graph_dynamic_min_ceiling() -> None:
    _ensure_qapp()
    graph = MiniLiveGraphWidget(history_len=15, max_value=128.0, dynamic_scale=True, min_ceiling=128.0)
    assert graph.current_ceiling() == 128.0

    graph.push_value(500.0)
    assert graph.current_ceiling() == 600.0

    # Subsequent zero samples must keep the peak ceiling until the spike scrolls out
    for _ in range(14):
        graph.push_value(0.0)
    assert graph.current_ceiling() == 600.0

    # One more zero pushes the spike out of the 15-sample window
    graph.push_value(0.0)
    assert graph.current_ceiling() == 128.0
    graph.close()


def test_widget_extreme_sizes_no_overlap_or_clipping() -> None:
    app = _ensure_qapp()
    cfg = AppConfig()
    snap = SystemSnapshot(
        cpu=CpuSystemSample(
            cpu_percent=42.5,
            cpu_max_core_percent=88.0,
            cpu_freq_mhz=4800.0,
            cpu_temp_c=61.0,
            ram_used_gb=14.2,
            ram_total_gb=32.0,
            ram_percent=44.4,
            page_faults_per_sec=250.0,
            disk_read_mb_s=15.4,
            disk_write_mb_s=8.2,
            uptime_seconds=3600,
        ),
        active_gpu=GpuSample(
            index=0,
            name="Generic Test GPU",
            vendor="nvidia",
            available=True,
            util_percent=65.0,
            clock_mhz=2100,
            temp_c=58.0,
            fan_rpm=1450,
            fan_percent=48,
            vram_used_mb=6144.0,
            vram_total_mb=16384.0,
            power_watts=195.0,
            power_limit_watts=300.0,
        ),
    )

    gpu = GpuWidget(cfg)
    cpu = CpuSystemWidget(cfg)
    clock = ClockWidget(cfg)

    for w in (gpu, cpu, clock):
        w.show()
        w.update_snapshot(snap)
        # Test extra-small (minimumSize) and extra-large sizes
        for target_size in (w.minimumSize(), w.minimumSize() * 2):
            w.resize(target_size)
            app.processEvents()
            for lbl in w.findChildren(type(gpu.lbl_title)):
                if not lbl.isVisibleTo(w) or not lbl.text():
                    continue
                pos = lbl.mapTo(w, QPoint(0, 0))
                assert pos.x() >= 0 and pos.y() >= 0
                assert pos.x() + lbl.width() <= w.width() + 1
                assert pos.y() + lbl.height() <= w.height() + 1

    # Verify GPU Card 2: no text clipping & no overlap at minimum size, full details at large size
    gpu.resize(gpu.minimumSize())
    app.processEvents()
    for lbl in (gpu.lbl_temp, gpu.lbl_power):
        assert lbl.fontMetrics().horizontalAdvance(lbl.text()) <= lbl.width() + 1
    if gpu.lbl_power_max.isVisibleTo(gpu) and gpu._fan_box.isVisibleTo(gpu):
        assert gpu._fan_box.mapTo(gpu, QPoint(gpu._fan_box.width(), 0)).x() < gpu.lbl_power_max.mapTo(gpu, QPoint(0, 0)).x()

    gpu.resize(640, 360)
    app.processEvents()
    assert gpu.lbl_power_max.isVisibleTo(gpu)
    assert "(48%)" in gpu.lbl_fan_pwr.text()
    assert gpu._fan_box.mapTo(gpu, QPoint(gpu._fan_box.width(), 0)).x() < gpu.lbl_power_max.mapTo(gpu, QPoint(0, 0)).x()
    assert gpu._temp_box.mapTo(gpu, QPoint(gpu._temp_box.width(), 0)).x() < gpu._pwr_box.mapTo(gpu, QPoint(0, 0)).x()

    gpu.close()
    cpu.close()
    clock.close()



def test_gpu_temp_warning_badge() -> None:
    app = _ensure_qapp()
    cfg = AppConfig()
    cfg.gpu_temp_warn_c = 80
    gpu = GpuWidget(cfg)
    gpu.show()

    cool_snap = SystemSnapshot(
        cpu=CpuSystemSample(0, 0, 0, None, 0, 0, 0, 0, 0, 0, 0),
        active_gpu=GpuSample(
            index=0, name="Generic Test GPU", vendor="nvidia", available=True,
            util_percent=30.0, clock_mhz=1800, temp_c=72.0,
        ),
    )
    gpu.update_snapshot(cool_snap)
    app.processEvents()
    assert not gpu.lbl_throttle.isVisibleTo(gpu)

    hot_snap = SystemSnapshot(
        cpu=CpuSystemSample(0, 0, 0, None, 0, 0, 0, 0, 0, 0, 0),
        active_gpu=GpuSample(
            index=0, name="Generic Test GPU", vendor="nvidia", available=True,
            util_percent=99.0, clock_mhz=2500, temp_c=84.0,
        ),
    )
    gpu.update_snapshot(hot_snap)
    app.processEvents()
    assert gpu.lbl_throttle.isVisibleTo(gpu)
    assert "TEMP 84°C" in gpu.lbl_throttle.text()
    gpu.close()


def test_gpu_optional_mem_clock_and_driver_version() -> None:
    app = _ensure_qapp()
    cfg = AppConfig()
    assert cfg.gpu_show_mem_clock is False
    assert cfg.gpu_show_driver_version is False

    gpu = GpuWidget(cfg)
    snap = SystemSnapshot(
        cpu=CpuSystemSample(0, 0, 0, None, 0, 0, 0, 0, 0, 0, 0),
        active_gpu=GpuSample(
            index=0,
            name="Generic Test GPU",
            vendor="nvidia",
            available=True,
            mem_clock_mhz=10501,
            vram_used_mb=4096.0,
            vram_total_mb=16384.0,
            driver_version="560.94",
        ),
    )
    gpu.update_snapshot(snap)
    app.processEvents()
    assert gpu.lbl_title.text() == "Generic Test GPU"
    assert gpu.lbl_vram_total.text() == "25% · 16.0 GB"
    assert not gpu.lbl_mem_clock.isVisibleTo(gpu)

    cfg.gpu_show_mem_clock = True
    cfg.gpu_show_driver_version = True
    gpu.update_snapshot(snap)
    app.processEvents()
    assert gpu.lbl_title.text() == "Generic Test GPU (v560.94)"
    assert gpu.lbl_vram_total.text() == "25% · 16.0 GB"
    assert gpu.lbl_mem_clock.text() == "10501 MHz"
    assert gpu.lbl_mem_clock.isVisibleTo(gpu)
    gpu.close()


def test_gpu_power_pill_live_toggle(tmp_path) -> None:
    app = _ensure_qapp()
    cfg = AppConfig()
    cfg.save = lambda path=None: AppConfig.save(cfg, tmp_path / "cfg.json")  # type: ignore[method-assign]
    gpu = GpuWidget(cfg)
    gpu.show()

    snap = SystemSnapshot(
        cpu=CpuSystemSample(0, 0, 0, None, 0, 0, 0, 0, 0, 0, 0),
        active_gpu=GpuSample(
            index=0,
            name="Generic Test GPU",
            vendor="nvidia",
            available=True,
            util_percent=50.0,
            temp_c=60.0,
            power_watts=180.0,
            power_limit_watts=300.0,
        ),
    )
    gpu.update_snapshot(snap)
    app.processEvents()

    assert gpu.btn_pwr_pill.text() == "POWER"
    assert cfg.gpu_show_power_curve is True
    assert gpu.graph_temp._secondary_visible is True
    assert max(gpu.graph_temp._secondary_history) > 0.0

    # Click POWER pill to hide secondary curve while keeping history buffer
    gpu.btn_pwr_pill.click()
    app.processEvents()
    assert cfg.gpu_show_power_curve is False
    assert gpu.graph_temp._secondary_visible is False
    assert max(gpu.graph_temp._secondary_history) > 0.0

    # Click again to restore curve with full history
    gpu.btn_pwr_pill.click()
    app.processEvents()
    assert cfg.gpu_show_power_curve is True
    assert gpu.graph_temp._secondary_visible is True
    assert max(gpu.graph_temp._secondary_history) > 0.0
    gpu.close()


def test_cpu_disk_write_pill_live_toggle(tmp_path) -> None:
    app = _ensure_qapp()
    cfg = AppConfig()
    cfg.cpu_show_page_faults = True
    cfg.save = lambda path=None: AppConfig.save(cfg, tmp_path / "cfg.json")  # type: ignore[method-assign]
    cpu = CpuSystemWidget(cfg)
    cpu.show()

    snap = SystemSnapshot(
        cpu=CpuSystemSample(
            cpu_percent=21.3,
            cpu_max_core_percent=48.0,
            cpu_freq_mhz=4700.0,
            cpu_temp_c=None,
            ram_used_gb=25.0,
            ram_total_gb=64.0,
            ram_percent=39.1,
            page_faults_per_sec=3.0,
            disk_read_mb_s=0.0,
            disk_write_mb_s=26.1,
            uptime_seconds=3600,
        ),
        active_gpu=GpuSample(index=0, name="Generic Test GPU", vendor="nvidia", available=False),
    )
    cpu.update_snapshot(snap)
    app.processEvents()

    assert cpu.btn_write_pill.text() == "WRITE"
    assert cpu.lbl_cpu.text() == "21.3%"
    assert cpu.lbl_max_core.text() == "Max-Kern 48%"
    assert cpu.lbl_pf.text() == "3/s"
    assert cfg.cpu_show_disk_write_curve is True
    assert cpu.graph_disk._secondary_visible is True
    assert cpu.viz_disk_mirror._secondary_visible is True
    assert max(cpu.viz_disk_mirror._write_hist) > 0.0

    cpu.btn_write_pill.click()
    app.processEvents()
    assert cfg.cpu_show_disk_write_curve is False
    assert cpu.graph_disk._secondary_visible is False
    assert cpu.viz_disk_mirror._secondary_visible is False
    assert max(cpu.viz_disk_mirror._write_hist) > 0.0

    cpu.btn_write_pill.click()
    app.processEvents()
    assert cfg.cpu_show_disk_write_curve is True
    assert cpu.graph_disk._secondary_visible is True
    assert cpu.viz_disk_mirror._secondary_visible is True
    assert max(cpu.viz_disk_mirror._write_hist) > 0.0
    cpu.close()


def test_x11_skip_taskbar_on_linux() -> None:
    from unittest.mock import patch

    app = _ensure_qapp()
    cfg = AppConfig()
    clock = ClockWidget(cfg)

    # Primary path: libX11 succeeds on xcb -> xprop fallback is not invoked
    with (
        patch("src.ui.base_widget.sys.platform", "linux"),
        patch.object(app, "platformName", return_value="xcb"),
        patch.object(clock, "winId", return_value=123456),
        patch.object(clock, "_set_x11_skip_taskbar_libx11", return_value=True) as mock_libx11,
        patch.object(clock, "_set_x11_skip_taskbar_xprop") as mock_xprop,
    ):
        clock._apply_x11_skip_taskbar()
        mock_libx11.assert_called_once_with(123456)
        mock_xprop.assert_not_called()

    # Fallback path: libX11 unavailable -> xprop is invoked
    with (
        patch("src.ui.base_widget.sys.platform", "linux"),
        patch.object(app, "platformName", return_value="xcb"),
        patch.object(clock, "winId", return_value=123456),
        patch.object(clock, "_set_x11_skip_taskbar_libx11", return_value=False),
        patch("src.ui.base_widget.shutil.which", return_value="/usr/bin/xprop"),
        patch("src.ui.base_widget.subprocess.run") as mock_run,
    ):
        clock._apply_x11_skip_taskbar()
        mock_run.assert_called_once()
        cmd = mock_run.call_args.args[0]
        assert cmd[:4] == ["/usr/bin/xprop", "-id", "123456", "-f"]
        assert "_NET_WM_STATE_SKIP_TASKBAR, _NET_WM_STATE_SKIP_PAGER" in cmd

    # Wayland & Windows: no X11 call
    for plat, qpa in (("linux", "wayland"), ("win32", "windows")):
        with (
            patch("src.ui.base_widget.sys.platform", plat),
            patch.object(app, "platformName", return_value=qpa),
            patch.object(clock, "_set_x11_skip_taskbar_libx11") as mock_libx11,
            patch("src.ui.base_widget.subprocess.run") as mock_run,
        ):
            clock._apply_x11_skip_taskbar()
            mock_libx11.assert_not_called()
            mock_run.assert_not_called()

    clock.close()


def test_pill_heights_stay_compact_when_widgets_resized_tall() -> None:
    from PySide6.QtCore import QSize

    app = _ensure_qapp()
    cfg = AppConfig()
    cfg.cpu_show_page_faults = True
    cfg.cpu_show_disk_io = True

    snap = SystemSnapshot(
        cpu=CpuSystemSample(
            cpu_percent=19.0,
            cpu_max_core_percent=35.0,
            cpu_freq_mhz=3239.0,
            cpu_temp_c=52.0,
            ram_used_gb=3.1,
            ram_total_gb=11.5,
            ram_percent=26.7,
            page_faults_per_sec=12.0,
            disk_read_mb_s=47.0,
            disk_write_mb_s=0.2,
            uptime_seconds=3600,
        ),
        active_gpu=GpuSample(
            index=0,
            name="Generic Test GPU",
            vendor="amd",
            available=True,
            util_percent=0.0,
            clock_mhz=400,
            temp_c=40.0,
            power_watts=26.0,
            power_limit_watts=150.0,
            vram_used_mb=409.6,
            vram_total_mb=4096.0,
        ),
    )

    gpu = GpuWidget(cfg)
    cpu = CpuSystemWidget(cfg)
    for w in (gpu, cpu):
        w.show()
        w.update_snapshot(snap)
        w.resize(QSize(340, 560))
    app.processEvents()

    for pill in (
        gpu.lbl_pill_gpu,
        gpu.lbl_pill_temp,
        gpu.lbl_pill_vram,
        cpu.lbl_pill_cpu,
        cpu.lbl_pill_ram,
        cpu.lbl_pill_pf,
        cpu.lbl_pill_read,
        cpu.lbl_temp_pill,
    ):
        assert pill.height() <= pill.sizeHint().height() + 2, f"{pill.text()}: {pill.height()} > {pill.sizeHint().height() + 2}"

    assert abs(gpu.lbl_pill_temp.height() - gpu.btn_pwr_pill.height()) <= 4
    assert abs(cpu.lbl_pill_read.height() - cpu.btn_write_pill.height()) <= 4

    assert gpu.graph_util.height() > gpu.graph_util.minimumHeight() + 20
    assert gpu.graph_temp.height() > gpu.graph_temp.minimumHeight() + 20
    assert gpu.graph_vram.height() > gpu.graph_vram.minimumHeight() + 20
    assert cpu.stack_cpu.height() > cpu.graph_cpu.minimumHeight() + 10
    assert cpu.stack_ram.height() > cpu.graph_ram.minimumHeight() + 10

    gpu.close()
    cpu.close()
