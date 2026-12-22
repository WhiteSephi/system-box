"""CPU, RAM, PageFault & Disk I/O Live Telemetry Widget."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from src.config import AppConfig, CPU_VIZ_MODES, DISK_VIZ_MODES, PF_VIZ_MODES, RAM_VIZ_MODES
from src.sensors.models import SystemSnapshot
from src.ui.base_widget import BaseDesktopWidget
from src.ui.graph_canvas import MiniLiveGraphWidget
from src.ui.icons import create_header_icon
from src.ui.visualizers import (
    CoreBarsWidget,
    CoreHeatmapWidget,
    DualIoMeterWidget,
    MirrorGraphWidget,
    PageMatrixWidget,
    RamGridBoxWidget,
    RamSegmentedBarWidget,
)


class CpuSystemWidget(BaseDesktopWidget):
    """Frameless CPU, RAM & Disk I/O monitor with Telemetry Cards and live WRITE toggle."""

    def __init__(self, config: AppConfig) -> None:
        super().__init__("cpu", "System", config)
        self._build_ui()
        self.on_apply_config()

    def _make_card(self) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("telemetryCard")
        vbox = QVBoxLayout(card)
        vbox.setContentsMargins(8, 5, 8, 5)
        vbox.setSpacing(3)
        return card, vbox

    def _style_card(self, card: QFrame) -> None:
        b_col = QColor(self.config.border_color)
        card.setStyleSheet(
            f"QFrame#telemetryCard {{"
            f" background-color: rgba(255, 255, 255, 9);"
            f" border: 1px solid rgba({b_col.red()}, {b_col.green()}, {b_col.blue()}, 85);"
            f" border-radius: {self.sc(6)}px;"
            f"}}"
        )

    def _style_pill(self, lbl: QLabel, hex_color: str) -> None:
        col = QColor(hex_color)
        lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setFont(self.make_font(7.0, bold=True))
        lbl.setStyleSheet(
            f"color: {hex_color};"
            f" background-color: rgba({col.red()}, {col.green()}, {col.blue()}, 46);"
            f" border: 1px solid rgba({col.red()}, {col.green()}, {col.blue()}, 95);"
            f" border-radius: {self.sc(4)}px;"
            f" padding: 1px {self.sc(5)}px;"
        )

    def _build_ui(self) -> None:
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(10, 8, 10, 8)
        self._layout.setSpacing(5)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(6)
        self.lbl_hdr_icon = QLabel()
        self.lbl_hdr_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_title = QLabel("System")
        self.lbl_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_temp_pill = QLabel("")
        self.lbl_temp_pill.setVisible(False)
        self.btn_settings = self.create_gear_button()
        hdr.addWidget(self.lbl_hdr_icon)
        hdr.addWidget(self.lbl_title, 1)
        hdr.addWidget(self.lbl_temp_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        hdr.addWidget(self.btn_settings)
        self._layout.addLayout(hdr)

        # Card 1: CPU
        self._sec_cpu, self._v_cpu = self._make_card()
        r1 = QHBoxLayout()
        r1.setSpacing(6)
        self.lbl_pill_cpu = QLabel("CPU")
        self.lbl_cpu = QLabel("--%")
        self.lbl_cpu_clk = QLabel("-- MHz")
        self.lbl_cpu_clk.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        r1.addWidget(self.lbl_pill_cpu, 0, Qt.AlignmentFlag.AlignVCenter)
        r1.addWidget(self.lbl_cpu)
        r1.addStretch(1)
        r1.addWidget(self.lbl_cpu_clk)
        self.graph_cpu = MiniLiveGraphWidget(self.config.history_seconds, self.config.primary_color, self.config.grid_color, 100.0)
        self.viz_cpu_bars = CoreBarsWidget(self.config.primary_color, self.config.grid_color, self.config.temp_color)
        self.viz_cpu_heatmap = CoreHeatmapWidget(self.config.primary_color, self.config.grid_color, self.config.temp_color)
        self.stack_cpu = QStackedWidget()
        self.stack_cpu.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.stack_cpu.addWidget(self.graph_cpu)
        self.stack_cpu.addWidget(self.viz_cpu_bars)
        self.stack_cpu.addWidget(self.viz_cpu_heatmap)
        self.lbl_max_core = QLabel("Max-Kern --%")
        self._v_cpu.addLayout(r1)
        self._v_cpu.addWidget(self.stack_cpu, 1)
        self._v_cpu.addWidget(self.lbl_max_core)
        self._layout.addWidget(self._sec_cpu, 1)

        # Card 2: RAM
        self._sec_ram, self._v_ram = self._make_card()
        r2 = QHBoxLayout()
        r2.setSpacing(6)
        self.lbl_pill_ram = QLabel("RAM")
        self.lbl_ram = QLabel("-- GB")
        self.lbl_ram_pct = QLabel("--%")
        self.lbl_ram_pct.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        r2.addWidget(self.lbl_pill_ram, 0, Qt.AlignmentFlag.AlignVCenter)
        r2.addWidget(self.lbl_ram)
        r2.addStretch(1)
        r2.addWidget(self.lbl_ram_pct)
        self.graph_ram = MiniLiveGraphWidget(self.config.history_seconds, self.config.secondary_color, self.config.grid_color, 100.0)
        self.viz_ram_grid = RamGridBoxWidget(self.config.secondary_color, self.config.grid_color)
        self.viz_ram_bar = RamSegmentedBarWidget(self.config.secondary_color, self.config.grid_color, self.config.muted_color)
        self.stack_ram = QStackedWidget()
        self.stack_ram.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.stack_ram.addWidget(self.graph_ram)
        self.stack_ram.addWidget(self.viz_ram_grid)
        self.stack_ram.addWidget(self.viz_ram_bar)
        self._v_ram.addLayout(r2)
        self._v_ram.addWidget(self.stack_ram, 1)
        self._layout.addWidget(self._sec_ram, 1)

        # Card 3: Hard Page Faults / sec (optional)
        self._sec_pf, self._v_pf = self._make_card()
        r_pf = QHBoxLayout()
        r_pf.setSpacing(6)
        self.lbl_pill_pf = QLabel("PAGEFAULTS")
        self.lbl_pf = QLabel("0/s")
        self.lbl_pf_max = QLabel("Max 128")
        self.lbl_pf_max.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        r_pf.addWidget(self.lbl_pill_pf, 0, Qt.AlignmentFlag.AlignVCenter)
        r_pf.addWidget(self.lbl_pf)
        r_pf.addStretch(1)
        r_pf.addWidget(self.lbl_pf_max)
        self.graph_pf = MiniLiveGraphWidget(
            self.config.history_seconds,
            self.config.vram_color,
            self.config.grid_color,
            128.0,
            dynamic_scale=True,
            min_ceiling=128.0,
        )
        self.viz_pf_matrix = PageMatrixWidget(self.config.vram_color, self.config.grid_color, self.config.temp_color)
        self.stack_pf = QStackedWidget()
        self.stack_pf.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.stack_pf.addWidget(self.graph_pf)
        self.stack_pf.addWidget(self.viz_pf_matrix)
        self._v_pf.addLayout(r_pf)
        self._v_pf.addWidget(self.stack_pf, 1)
        self._layout.addWidget(self._sec_pf, 1)

        # Card 4: Disk I/O (READ left, mirrored WRITE with live toggle right)
        self._sec_disk, self._v_disk = self._make_card()
        r3 = QHBoxLayout()
        r3.setSpacing(6)
        self.lbl_pill_read = QLabel("READ")
        self.lbl_disk_r = QLabel("0.0 MB/s")
        self._disk_w_box = QWidget()
        self._disk_w_box.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._disk_w_layout = QHBoxLayout(self._disk_w_box)
        self._disk_w_layout.setContentsMargins(0, 0, 0, 0)
        self._disk_w_layout.setSpacing(5)
        self.lbl_disk_w = QLabel("0.0 MB/s")
        self.lbl_disk_w.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.btn_write_pill = QPushButton("WRITE")
        self.btn_write_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_write_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_write_pill.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_write_pill.setToolTip("Klicken: Write-Kurve live ein-/ausblenden")
        self.btn_write_pill.clicked.connect(self._toggle_write_curve)
        self._disk_w_layout.addWidget(self.lbl_disk_w)
        self._disk_w_layout.addWidget(self.btn_write_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        r3.addWidget(self.lbl_pill_read, 0, Qt.AlignmentFlag.AlignVCenter)
        r3.addWidget(self.lbl_disk_r)
        r3.addStretch(1)
        r3.addWidget(self._disk_w_box)

        self.graph_disk = MiniLiveGraphWidget(
            self.config.history_seconds,
            self.config.vram_color,
            self.config.grid_color,
            100.0,
            dynamic_scale=True,
        )
        self.viz_disk_meter = DualIoMeterWidget(self.config.vram_color, self.config.temp_color, self.config.grid_color)
        self.viz_disk_mirror = MirrorGraphWidget(
            self.config.history_seconds,
            self.config.vram_color,
            self.config.temp_color,
            self.config.grid_color,
        )
        self.stack_disk = QStackedWidget()
        self.stack_disk.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.stack_disk.addWidget(self.graph_disk)
        self.stack_disk.addWidget(self.viz_disk_meter)
        self.stack_disk.addWidget(self.viz_disk_mirror)
        self._v_disk.addLayout(r3)
        self._v_disk.addWidget(self.stack_disk, 1)
        self._layout.addWidget(self._sec_disk, 1)

    def _toggle_write_curve(self) -> None:
        """Toggle visibility of the Disk Write curve live and persist preference."""
        self.config.cpu_show_disk_write_curve = not self.config.cpu_show_disk_write_curve
        self.config.save()
        self._apply_write_curve_state()
        self.config_changed.emit()

    def _apply_write_curve_state(self) -> None:
        """Update WRITE pill, write label, and secondary graph visibility."""
        write_on = self.config.cpu_show_disk_write_curve
        self.graph_disk.set_secondary_visible(write_on)
        self.viz_disk_mirror.set_secondary_visible(write_on)

        self.btn_write_pill.setFont(self.make_font(7.0, bold=True))
        if write_on:
            col = QColor(self.config.temp_color)
            self.btn_write_pill.setStyleSheet(
                f"QPushButton {{"
                f" color: {self.config.temp_color};"
                f" background-color: rgba({col.red()}, {col.green()}, {col.blue()}, 46);"
                f" border: 1px solid rgba({col.red()}, {col.green()}, {col.blue()}, 110);"
                f" border-radius: {self.sc(4)}px;"
                f" padding: 1px {self.sc(5)}px;"
                f"}}"
                f"QPushButton:hover {{ background-color: rgba({col.red()}, {col.green()}, {col.blue()}, 75); }}"
            )
            self.lbl_disk_w.setStyleSheet(f"color: {self.config.temp_color};")
        else:
            m_col = QColor(self.config.muted_color)
            self.btn_write_pill.setStyleSheet(
                f"QPushButton {{"
                f" color: rgba({m_col.red()}, {m_col.green()}, {m_col.blue()}, 170);"
                f" background-color: transparent;"
                f" border: 1px dashed rgba({m_col.red()}, {m_col.green()}, {m_col.blue()}, 120);"
                f" border-radius: {self.sc(4)}px;"
                f" padding: 1px {self.sc(5)}px;"
                f"}}"
                f"QPushButton:hover {{ border-color: {self.config.temp_color}; color: {self.config.temp_color}; }}"
            )
            self.lbl_disk_w.setStyleSheet(f"color: rgba({m_col.red()}, {m_col.green()}, {m_col.blue()}, 145);")

    def on_apply_config(self) -> None:
        m = self.sc(9)
        self._layout.setContentsMargins(m, self.sc(7), m, self.sc(7))
        self._layout.setSpacing(self.sc(5))

        pad_x, pad_y = self.sc(8), self.sc(5)
        for card, vbox in (
            (self._sec_cpu, self._v_cpu),
            (self._sec_ram, self._v_ram),
            (self._sec_pf, self._v_pf),
            (self._sec_disk, self._v_disk),
        ):
            self._style_card(card)
            vbox.setContentsMargins(pad_x, pad_y, pad_x, pad_y)
            vbox.setSpacing(self.sc(3))

        icon_sz = self.sc(15)
        self.lbl_hdr_icon.setFixedSize(icon_sz, icon_sz)
        self.lbl_hdr_icon.setPixmap(
            create_header_icon("cpu", self.config.primary_color, self.config.vram_color, icon_sz)
        )
        self.lbl_title.setFont(self.make_font(9.5, bold=True))
        self.lbl_title.setStyleSheet(f"color: {self.config.title_color};")
        self.style_gear_button(self.btn_settings)

        self._style_pill(self.lbl_temp_pill, self.config.temp_color)
        self._style_pill(self.lbl_pill_cpu, self.config.primary_color)
        self._style_pill(self.lbl_pill_ram, self.config.secondary_color)
        self._style_pill(self.lbl_pill_pf, self.config.vram_color)
        self._style_pill(self.lbl_pill_read, self.config.vram_color)

        hero_font = self.make_font(13.5, bold=True)
        io_read_font = self.make_font(11.5, bold=True)
        io_write_font = self.make_font(10.5, bold=True)
        sub_font = self.make_font(8.0, bold=False)
        foot_font = self.make_font(7.5, bold=False)

        self.lbl_cpu.setFont(hero_font)
        self.lbl_cpu.setStyleSheet(f"color: {self.config.primary_color};")
        self.lbl_ram.setFont(hero_font)
        self.lbl_ram.setStyleSheet(f"color: {self.config.secondary_color};")
        self.lbl_pf.setFont(hero_font)
        self.lbl_pf.setStyleSheet(f"color: {self.config.vram_color};")
        self.lbl_disk_r.setFont(io_read_font)
        self.lbl_disk_r.setStyleSheet(f"color: {self.config.vram_color};")
        self.lbl_disk_w.setFont(io_write_font)

        for lbl in (self.lbl_cpu_clk, self.lbl_ram_pct, self.lbl_pf_max):
            lbl.setFont(sub_font)
            lbl.setStyleSheet(f"color: {self.config.muted_color};")
        self.lbl_max_core.setFont(foot_font)
        self.lbl_max_core.setStyleSheet(f"color: {self.config.muted_color};")
        self.lbl_max_core.setVisible(self.config.cpu_show_max_core)
        self._disk_w_layout.setSpacing(self.sc(5))

        self.graph_cpu.set_colors(self.config.primary_color, self.config.grid_color)
        self.viz_cpu_bars.set_colors(self.config.primary_color, self.config.grid_color, accent_color=self.config.temp_color)
        self.viz_cpu_heatmap.set_colors(self.config.primary_color, self.config.grid_color, accent_color=self.config.temp_color)

        self.graph_ram.set_colors(self.config.secondary_color, self.config.grid_color)
        self.viz_ram_grid.set_colors(self.config.secondary_color, self.config.grid_color)
        self.viz_ram_bar.set_colors(self.config.secondary_color, self.config.grid_color, muted_color=self.config.muted_color)

        self.graph_pf.set_colors(self.config.vram_color, self.config.grid_color)
        self.viz_pf_matrix.set_colors(self.config.vram_color, self.config.grid_color, accent_color=self.config.temp_color)

        self.graph_disk.set_colors(self.config.vram_color, self.config.grid_color, self.config.temp_color)
        self.viz_disk_meter.set_colors(self.config.vram_color, self.config.grid_color, secondary_color=self.config.temp_color)
        self.viz_disk_mirror.set_colors(self.config.vram_color, self.config.grid_color, secondary_color=self.config.temp_color)
        self._apply_write_curve_state()

        for g in (self.graph_cpu, self.graph_ram, self.graph_pf, self.graph_disk, self.viz_disk_mirror):
            g.set_history_length(self.config.history_seconds)

        for w in (
            self.graph_cpu,
            self.viz_cpu_bars,
            self.viz_cpu_heatmap,
            self.graph_ram,
            self.viz_ram_grid,
            self.viz_ram_bar,
            self.graph_pf,
            self.viz_pf_matrix,
            self.graph_disk,
            self.viz_disk_meter,
            self.viz_disk_mirror,
        ):
            w.set_ui_scale(self.ui_scale)

        self.stack_cpu.setCurrentIndex(CPU_VIZ_MODES.index(self.config.cpu_viz_mode) if self.config.cpu_viz_mode in CPU_VIZ_MODES else 0)
        self.stack_ram.setCurrentIndex(RAM_VIZ_MODES.index(self.config.ram_viz_mode) if self.config.ram_viz_mode in RAM_VIZ_MODES else 0)
        self.stack_pf.setCurrentIndex(PF_VIZ_MODES.index(self.config.pf_viz_mode) if self.config.pf_viz_mode in PF_VIZ_MODES else 0)
        self.stack_disk.setCurrentIndex(DISK_VIZ_MODES.index(self.config.disk_viz_mode) if self.config.disk_viz_mode in DISK_VIZ_MODES else 0)

        self._sec_pf.setVisible(self.config.cpu_show_page_faults)
        self._sec_disk.setVisible(self.config.cpu_show_disk_io)
        disk_label = self.config.cpu_disk_device or "Alle Datenträger (Summe)"
        self.lbl_disk_r.setToolTip(f"Überwachtes Laufwerk: {disk_label}")

        active_sections = 2 + int(self.config.cpu_show_page_faults) + int(self.config.cpu_show_disk_io)
        read_w = self.lbl_disk_r.fontMetrics().horizontalAdvance("99.9 MB/s")
        write_w = self.lbl_disk_w.fontMetrics().horizontalAdvance("99.9 MB/s")
        pill_r_w = self.lbl_pill_read.sizeHint().width()
        pill_w_w = self.btn_write_pill.sizeHint().width()
        min_disk_w = (
            pill_r_w
            + self.sc(6)
            + read_w
            + self.sc(10)
            + write_w
            + self.sc(5)
            + pill_w_w
            + 2 * (m + pad_x)
            + self.sc(8)
        )
        self.setMinimumSize(max(self.sc(245), min_disk_w), self.sc(42 + active_sections * 60))

    def update_snapshot(self, snapshot: SystemSnapshot) -> None:
        """Render the latest CPU, RAM and Disk I/O telemetry."""
        cpu = snapshot.cpu

        if cpu.cpu_temp_c is not None:
            self.lbl_temp_pill.setText(f"{cpu.cpu_temp_c:.0f} °C")
            self.lbl_temp_pill.setVisible(True)
        else:
            self.lbl_temp_pill.setVisible(False)

        self.lbl_cpu.setText(f"{cpu.cpu_percent:.1f}%")
        self.lbl_cpu_clk.setText(f"{cpu.cpu_freq_mhz:.0f} MHz" if cpu.cpu_freq_mhz else "")
        self.lbl_max_core.setText(f"Max-Kern {cpu.cpu_max_core_percent:.0f}%")
        self.lbl_max_core.setVisible(self.config.cpu_show_max_core)
        self.graph_cpu.push_value(cpu.cpu_percent, 100.0)
        self.viz_cpu_bars.push_cores(cpu.cpu_cores, cpu.cpu_percent)
        self.viz_cpu_heatmap.push_cores(cpu.cpu_cores, cpu.cpu_percent)

        self.lbl_ram.setText(f"{cpu.ram_used_gb:.1f} GB")
        self.lbl_ram_pct.setText(f"{cpu.ram_percent:.1f}% · {cpu.ram_total_gb:.1f} GB")
        self.graph_ram.push_value(cpu.ram_percent, 100.0)
        self.viz_ram_grid.push_memory(cpu.ram_percent, cpu.ram_total_gb)
        self.viz_ram_bar.push_memory(cpu.ram_percent, cpu.ram_total_gb)

        if self.config.cpu_show_page_faults:
            pf_val = cpu.page_faults_per_sec if cpu.page_faults_per_sec is not None else 0.0
            self.graph_pf.push_value(pf_val)
            self.viz_pf_matrix.push_value(pf_val)
            self.lbl_pf.setText(f"{pf_val:.0f}/s")
            active_pf = self.stack_pf.currentWidget()
            ceiling = active_pf.current_ceiling() if hasattr(active_pf, "current_ceiling") else self.graph_pf.current_ceiling()
            self.lbl_pf_max.setText(f"Max {ceiling:.0f}")

        if self.config.cpu_show_disk_io:
            self.lbl_disk_r.setText(f"{cpu.disk_read_mb_s:.1f} MB/s")
            self.lbl_disk_w.setText(f"{cpu.disk_write_mb_s:.1f} MB/s")
            self.graph_disk.push_value(cpu.disk_read_mb_s, secondary_value=cpu.disk_write_mb_s)
            self.viz_disk_meter.push_io(cpu.disk_read_mb_s, cpu.disk_write_mb_s)
            self.viz_disk_mirror.push_io(cpu.disk_read_mb_s, cpu.disk_write_mb_s)
