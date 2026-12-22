"""GPU Live Telemetry Widget (Utilization, Clocks, Temp/Fan/Power, VRAM & Throttle status)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from src.config import AppConfig
from src.sensors.models import GpuSample, SystemSnapshot
from src.ui.base_widget import BaseDesktopWidget
from src.ui.graph_canvas import MiniLiveGraphWidget
from src.ui.icons import create_header_icon


class FanIconWidget(QWidget):
    """Crisp vector-drawn 3-blade fan icon scaled to widget font size."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = QColor("#9AA0A6")
        self.setFixedSize(12, 12)

    def set_color(self, hex_color: str) -> None:
        self._color = QColor(hex_color)
        self.update()

    def set_icon_size(self, px: int) -> None:
        size = max(10, px)
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        r = min(self.width(), self.height()) * 0.46

        blade = QPainterPath()
        blade.moveTo(0.0, -r * 0.16)
        blade.cubicTo(r * 0.58, -r * 0.28, r * 0.56, -r * 0.88, 0.0, -r)
        blade.cubicTo(-r * 0.34, -r * 0.84, -r * 0.28, -r * 0.36, 0.0, -r * 0.16)

        for angle in (0, 120, 240):
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(angle)
            painter.drawPath(blade)
            painter.restore()

        hub_r = max(1.3, r * 0.22)
        painter.drawEllipse(QPointF(cx, cy), hub_r, hub_r)


class GpuWidget(BaseDesktopWidget):
    """Frameless GPU monitor with Telemetry Cards, live POWER curve toggle and graphs."""

    def __init__(self, config: AppConfig) -> None:
        super().__init__("gpu", "GPU-Monitor", config)
        self._last_gpu = GpuSample()
        self._observed_max_power_w = 0.0
        self._build_ui()
        self.on_apply_config()

    def _make_card(self) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("telemetryCard")
        vbox = QVBoxLayout(card)
        vbox.setContentsMargins(8, 6, 8, 6)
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
        self._layout.setSpacing(6)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(6)
        self.lbl_hdr_icon = QLabel()
        self.lbl_hdr_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_title = QLabel("GPU")
        self.lbl_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_throttle = QLabel("")
        self.lbl_throttle.setVisible(False)
        self.btn_settings = self.create_gear_button()
        hdr.addWidget(self.lbl_hdr_icon)
        hdr.addWidget(self.lbl_title, 1)
        hdr.addWidget(self.lbl_throttle, 0, Qt.AlignmentFlag.AlignVCenter)
        hdr.addWidget(self.btn_settings)
        self._layout.addLayout(hdr)

        # Card 1: Utilization & Clock
        self._sec_util, self._v1 = self._make_card()
        r1 = QHBoxLayout()
        r1.setSpacing(self.sc(6))
        self.lbl_pill_gpu = QLabel("GPU")
        self.lbl_util = QLabel("--%")
        self.lbl_clock = QLabel("-- MHz")
        self.lbl_clock.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        r1.addWidget(self.lbl_pill_gpu, 0, Qt.AlignmentFlag.AlignVCenter)
        r1.addWidget(self.lbl_util)
        r1.addStretch(1)
        r1.addWidget(self.lbl_clock)
        self.graph_util = MiniLiveGraphWidget(self.config.history_seconds, self.config.primary_color, self.config.grid_color, 100.0)
        self._v1.addLayout(r1)
        self._v1.addWidget(self.graph_util, 1)
        self._layout.addWidget(self._sec_util, 1)

        # Card 2: Temperature, Power (with live toggle pill) & Fan
        self._sec_temp, self._v2 = self._make_card()
        self._r2 = QHBoxLayout()
        self._r2.setSpacing(6)

        self._temp_box = QWidget()
        self._temp_box.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        l_temp = QHBoxLayout(self._temp_box)
        l_temp.setContentsMargins(0, 0, 0, 0)
        l_temp.setSpacing(6)
        self.lbl_pill_temp = QLabel("TEMP")
        self.lbl_temp = QLabel("-- °C")
        l_temp.addWidget(self.lbl_pill_temp, 0, Qt.AlignmentFlag.AlignVCenter)
        l_temp.addWidget(self.lbl_temp)

        self._pwr_box = QWidget()
        self._pwr_box.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._pwr_layout = QHBoxLayout(self._pwr_box)
        self._pwr_layout.setContentsMargins(0, 0, 0, 0)
        self._pwr_layout.setSpacing(5)
        self.lbl_power = QLabel("")
        self.lbl_power.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.btn_pwr_pill = QPushButton("POWER")
        self.btn_pwr_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_pwr_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pwr_pill.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_pwr_pill.setToolTip("Klicken: Leistungskurve live ein-/ausblenden")
        self.btn_pwr_pill.clicked.connect(self._toggle_power_curve)
        self._pwr_layout.addWidget(self.lbl_power)
        self._pwr_layout.addWidget(self.btn_pwr_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        self._r2.addWidget(self._temp_box)
        self._r2.addStretch(1)
        self._r2.addWidget(self._pwr_box)

        self.graph_temp = MiniLiveGraphWidget(self.config.history_seconds, self.config.temp_color, self.config.grid_color, 100.0)

        self._temp_footer = QWidget()
        self._temp_footer_layout = QHBoxLayout(self._temp_footer)
        self._temp_footer_layout.setContentsMargins(0, 0, 0, 0)
        self._temp_footer_layout.setSpacing(6)

        self._fan_box = QWidget()
        self._fan_box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self._fan_layout = QHBoxLayout(self._fan_box)
        self._fan_layout.setContentsMargins(0, 0, 0, 0)
        self._fan_layout.setSpacing(4)
        self.fan_icon = FanIconWidget(self._fan_box)
        self.lbl_fan_pwr = QLabel("")
        self._fan_layout.addWidget(self.fan_icon)
        self._fan_layout.addWidget(self.lbl_fan_pwr)

        self.lbl_power_max = QLabel("")
        self.lbl_power_max.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self._temp_footer_layout.addWidget(self._fan_box)
        self._temp_footer_layout.addStretch(1)
        self._temp_footer_layout.addWidget(self.lbl_power_max)

        self._v2.addLayout(self._r2)
        self._v2.addWidget(self.graph_temp, 1)
        self._v2.addWidget(self._temp_footer)
        self._layout.addWidget(self._sec_temp, 1)

        # Card 3: VRAM
        self._sec_vram, self._v3 = self._make_card()
        r3 = QHBoxLayout()
        r3.setSpacing(6)
        self.lbl_pill_vram = QLabel("VRAM")
        self.lbl_vram_used = QLabel("--")
        self.lbl_vram_total = QLabel("")
        self.lbl_vram_total.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        r3.addWidget(self.lbl_pill_vram, 0, Qt.AlignmentFlag.AlignVCenter)
        r3.addWidget(self.lbl_vram_used)
        r3.addStretch(1)
        r3.addWidget(self.lbl_vram_total)
        self.graph_vram = MiniLiveGraphWidget(self.config.history_seconds, self.config.vram_color, self.config.grid_color, 100.0)
        self.lbl_mem_clock = QLabel("")
        self.lbl_mem_clock.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_mem_clock.setVisible(False)
        self._v3.addLayout(r3)
        self._v3.addWidget(self.graph_vram, 1)
        self._v3.addWidget(self.lbl_mem_clock)
        self._layout.addWidget(self._sec_vram, 1)

    def _toggle_power_curve(self) -> None:
        """Toggle visibility of the secondary power curve live and persist preference."""
        self.config.gpu_show_power_curve = not self.config.gpu_show_power_curve
        self.config.save()
        self._apply_power_curve_state()
        self._apply_row2_responsive()
        self.config_changed.emit()

    def _apply_power_curve_state(self) -> None:
        """Update POWER pill, power label, and secondary graph visibility."""
        curve_on = self.config.gpu_show_power_fan and self.config.gpu_show_power_curve
        self.graph_temp.set_secondary_visible(curve_on)

        self.btn_pwr_pill.setFont(self.make_font(7.0, bold=True))
        if curve_on:
            col = QColor(self.config.secondary_color)
            self.btn_pwr_pill.setStyleSheet(
                f"QPushButton {{"
                f" color: {self.config.secondary_color};"
                f" background-color: rgba({col.red()}, {col.green()}, {col.blue()}, 46);"
                f" border: 1px solid rgba({col.red()}, {col.green()}, {col.blue()}, 110);"
                f" border-radius: {self.sc(4)}px;"
                f" padding: 1px {self.sc(5)}px;"
                f"}}"
                f"QPushButton:hover {{ background-color: rgba({col.red()}, {col.green()}, {col.blue()}, 75); }}"
            )
            self.lbl_power.setStyleSheet(f"color: {self.config.secondary_color};")
        else:
            m_col = QColor(self.config.muted_color)
            self.btn_pwr_pill.setStyleSheet(
                f"QPushButton {{"
                f" color: rgba({m_col.red()}, {m_col.green()}, {m_col.blue()}, 170);"
                f" background-color: transparent;"
                f" border: 1px dashed rgba({m_col.red()}, {m_col.green()}, {m_col.blue()}, 120);"
                f" border-radius: {self.sc(4)}px;"
                f" padding: 1px {self.sc(5)}px;"
                f"}}"
                f"QPushButton:hover {{ border-color: {self.config.secondary_color}; color: {self.config.secondary_color}; }}"
            )
            self.lbl_power.setStyleSheet(f"color: rgba({m_col.red()}, {m_col.green()}, {m_col.blue()}, 145);")

    def on_apply_config(self) -> None:
        m = self.sc(9)
        self._layout.setContentsMargins(m, self.sc(7), m, self.sc(7))
        self._layout.setSpacing(self.sc(5))

        pad_x, pad_y = self.sc(8), self.sc(5)
        for card, vbox in ((self._sec_util, self._v1), (self._sec_temp, self._v2), (self._sec_vram, self._v3)):
            self._style_card(card)
            vbox.setContentsMargins(pad_x, pad_y, pad_x, pad_y)
            vbox.setSpacing(self.sc(3))

        icon_sz = self.sc(15)
        self.lbl_hdr_icon.setFixedSize(icon_sz, icon_sz)
        self.lbl_hdr_icon.setPixmap(
            create_header_icon("gpu", self.config.primary_color, self.config.secondary_color, icon_sz)
        )
        self.lbl_title.setFont(self.make_font(9.5, bold=True))
        self.lbl_title.setStyleSheet(f"color: {self.config.title_color};")
        self.style_gear_button(self.btn_settings)

        self.lbl_throttle.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.lbl_throttle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_throttle.setFont(self.make_font(7.5, bold=True))
        self.lbl_throttle.setStyleSheet(
            f"color: #FFFFFF; background-color: {self.config.temp_color}; border-radius: {self.sc(3)}px; padding: 1px {self.sc(4)}px;"
        )

        self._style_pill(self.lbl_pill_gpu, self.config.primary_color)
        self._style_pill(self.lbl_pill_temp, self.config.temp_color)
        self._style_pill(self.lbl_pill_vram, self.config.vram_color)

        hero_font = self.make_font(13.5, bold=True)
        pwr_font = self.make_font(11.5, bold=True)
        sub_font = self.make_font(8.0, bold=False)
        foot_font = self.make_font(7.5, bold=False)

        self.lbl_util.setFont(hero_font)
        self.lbl_util.setStyleSheet(f"color: {self.config.primary_color};")
        self.lbl_temp.setFont(hero_font)
        self.lbl_temp.setStyleSheet(f"color: {self.config.temp_color};")
        self.lbl_vram_used.setFont(hero_font)
        self.lbl_vram_used.setStyleSheet(f"color: {self.config.vram_color};")
        self.lbl_power.setFont(pwr_font)

        for lbl in (self.lbl_clock, self.lbl_vram_total):
            lbl.setFont(sub_font)
            lbl.setStyleSheet(f"color: {self.config.muted_color};")
        for lbl in (self.lbl_fan_pwr, self.lbl_power_max, self.lbl_mem_clock):
            lbl.setFont(foot_font)
            lbl.setStyleSheet(f"color: {self.config.muted_color};")

        self.fan_icon.set_color(self.config.muted_color)
        self.fan_icon.set_icon_size(self.sc(10))
        self._fan_layout.setSpacing(self.sc(4))
        self._pwr_layout.setSpacing(self.sc(5))

        self.graph_util.set_colors(self.config.primary_color, self.config.grid_color)
        self.graph_temp.set_colors(self.config.temp_color, self.config.grid_color, self.config.secondary_color)
        if not self.config.gpu_show_power_fan:
            self.graph_temp.set_secondary_enabled(False)
            self._pwr_box.setVisible(False)
        else:
            self._apply_power_curve_state()
        self.graph_vram.set_colors(self.config.vram_color, self.config.grid_color)

        for g in (self.graph_util, self.graph_temp, self.graph_vram):
            g.set_ui_scale(self.ui_scale)
            g.set_history_length(self.config.history_seconds)

        temp_w = self.lbl_temp.fontMetrics().horizontalAdvance("99 °C")
        pwr_w = self.lbl_power.fontMetrics().horizontalAdvance("999 W")
        pill_temp_w = self.lbl_pill_temp.sizeHint().width()
        pill_pwr_w = self.btn_pwr_pill.sizeHint().width()
        min_card2_w = (
            pill_temp_w
            + self.sc(6)
            + temp_w
            + self.sc(10)
            + pwr_w
            + self.sc(5)
            + pill_pwr_w
            + 2 * (m + pad_x)
            + self.sc(8)
        )
        self.setMinimumSize(max(self.sc(240), min_card2_w), self.sc(215))
        self._apply_row2_responsive()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_row2_responsive()

    def _apply_row2_responsive(self) -> None:
        """Progressively trim optional Card 2 footer details when widget width is narrow."""
        gpu = self._last_gpu
        if not gpu.available or not self.config.gpu_show_power_fan:
            self.lbl_power_max.setVisible(False)
            self._fan_box.setVisible(False)
            self._temp_footer.setVisible(False)
            return

        has_pwr = gpu.power_watts is not None
        has_limit = has_pwr and bool(gpu.power_limit_watts and gpu.power_limit_watts > 0)
        pwr_max_full = f"max {gpu.power_limit_watts:.0f} W" if has_limit else ""

        fan_full = ""
        fan_rpm_only = ""
        fan_pct_only = ""
        if gpu.fan_rpm is not None:
            fan_rpm_only = f"{gpu.fan_rpm} RPM"
            fan_full = f"{fan_rpm_only} ({gpu.fan_percent}%)" if gpu.fan_percent is not None else fan_rpm_only
            if gpu.fan_percent is not None:
                fan_pct_only = f"{gpu.fan_percent}%"
        elif gpu.fan_percent is not None:
            fan_full = fan_pct_only = f"{gpu.fan_percent}%"

        candidates = [
            (fan_full, pwr_max_full),
            (fan_rpm_only or fan_full, pwr_max_full),
            (fan_rpm_only or fan_full, ""),
            (fan_pct_only, ""),
            ("", ""),
        ]

        outer_m = self._layout.contentsMargins()
        card_m = self._v2.contentsMargins()
        row_w = max(1, self.width() - outer_m.left() - outer_m.right() - card_m.left() - card_m.right() - 4)

        fm_foot = self.lbl_fan_pwr.fontMetrics()
        chosen_fan, chosen_max = candidates[-1]
        for cand_fan, cand_max in candidates:
            fan_w = (self.fan_icon.width() + self._fan_layout.spacing() + fm_foot.horizontalAdvance(cand_fan)) if cand_fan else 0
            max_w = fm_foot.horizontalAdvance(cand_max) if cand_max else 0
            gap = self._temp_footer_layout.spacing() if (cand_fan and cand_max) else 0
            if fan_w + gap + max_w <= row_w:
                chosen_fan, chosen_max = cand_fan, cand_max
                break

        self.lbl_fan_pwr.setText(chosen_fan)
        self._fan_box.setVisible(bool(chosen_fan))
        self.lbl_power_max.setText(chosen_max)
        self.lbl_power_max.setVisible(bool(chosen_max))
        self._temp_footer.setVisible(bool(chosen_fan or chosen_max))
        self._fan_box.updateGeometry()
        self._temp_footer_layout.invalidate()

    def update_snapshot(self, snapshot: SystemSnapshot) -> None:
        """Render the latest GPU telemetry sample."""
        gpu = snapshot.active_gpu
        self._last_gpu = gpu
        if self.config.gpu_show_driver_version and gpu.driver_version:
            self.lbl_title.setText(f"{gpu.name} (v{gpu.driver_version})")
            self.lbl_title.setToolTip(f"{gpu.name} · Treiber {gpu.driver_version}")
        else:
            self.lbl_title.setText(gpu.name)
            self.lbl_title.setToolTip("")

        if not gpu.available:
            self.lbl_util.setText("n/v")
            self.lbl_clock.setText("")
            self.lbl_temp.setText("-- °C")
            self.lbl_fan_pwr.setText("")
            self._fan_box.setVisible(False)
            self.lbl_power_max.setText("")
            self.lbl_power_max.setVisible(False)
            self._temp_footer.setVisible(False)
            self.lbl_power.setText("")
            self._pwr_box.setVisible(False)
            self.lbl_vram_used.setText("--")
            self.lbl_vram_total.setText("")
            self.lbl_mem_clock.setText("")
            self.lbl_mem_clock.setVisible(False)
            self.lbl_throttle.setVisible(False)
            return

        warnings: list[str] = []
        tooltips: list[str] = []
        if gpu.temp_c is not None and gpu.temp_c >= self.config.gpu_temp_warn_c:
            warnings.append(f"TEMP {gpu.temp_c:.0f}°C")
            tooltips.append(f"Temperatur-Warnschwelle ({self.config.gpu_temp_warn_c} °C) erreicht")
        if gpu.throttle_reasons:
            warnings.extend(gpu.throttle_reasons)
            tooltips.append("Drosselung: " + ", ".join(gpu.throttle_reasons))

        if warnings:
            self.lbl_throttle.setText(" / ".join(warnings))
            self.lbl_throttle.setToolTip("\n".join(tooltips))
            self.lbl_throttle.setVisible(True)
        else:
            self.lbl_throttle.setToolTip("")
            self.lbl_throttle.setVisible(False)

        util_txt = f"{gpu.util_percent:.0f}%" if gpu.util_percent is not None else "--%"
        clk_txt = f"{gpu.clock_mhz} MHz" if gpu.clock_mhz is not None else ""
        self.lbl_util.setText(util_txt)
        self.lbl_clock.setText(clk_txt)
        if gpu.util_percent is not None:
            self.graph_util.push_value(gpu.util_percent, 100.0)

        temp_txt = f"{gpu.temp_c:.0f} °C" if gpu.temp_c is not None else "-- °C"
        self.lbl_temp.setText(temp_txt)

        pwr_pct: float | None = None
        if self.config.gpu_show_power_fan and gpu.power_watts is not None:
            self.lbl_power.setText(f"{gpu.power_watts:.0f} W")
            self._pwr_box.setVisible(True)
            self._apply_power_curve_state()
            if gpu.power_limit_watts and gpu.power_limit_watts > 0:
                pwr_pct = min(100.0, (gpu.power_watts / gpu.power_limit_watts) * 100.0)
            else:
                self._observed_max_power_w = max(self._observed_max_power_w, gpu.power_watts)
                fallback_limit = max(30.0, self._observed_max_power_w * 1.2)
                pwr_pct = min(100.0, (gpu.power_watts / fallback_limit) * 100.0)
        else:
            self.lbl_power.setText("")
            self._pwr_box.setVisible(False)
            self.graph_temp.set_secondary_enabled(False)

        if gpu.temp_c is not None:
            self.graph_temp.push_value(gpu.temp_c, 100.0, secondary_value=pwr_pct)

        self._apply_row2_responsive()

        mem_clk_txt = f"{gpu.mem_clock_mhz} MHz" if (self.config.gpu_show_mem_clock and gpu.mem_clock_mhz is not None) else ""
        self.lbl_mem_clock.setText(mem_clk_txt)
        self.lbl_mem_clock.setVisible(bool(mem_clk_txt))

        if gpu.vram_used_mb is not None and gpu.vram_total_mb:
            vram_pct = (gpu.vram_used_mb / gpu.vram_total_mb) * 100.0
            self.lbl_vram_used.setText(f"{gpu.vram_used_mb / 1024.0:.1f} GB")
            self.lbl_vram_total.setText(f"{vram_pct:.0f}% · {gpu.vram_total_mb / 1024.0:.1f} GB")
            self.graph_vram.set_colors(self.config.vram_color, self.config.grid_color)
            self.graph_vram.push_value(vram_pct, 100.0)
        elif gpu.vram_used_mb is not None:
            self.lbl_vram_used.setText(f"{gpu.vram_used_mb:.0f} MB")
            self.lbl_vram_total.setText("")
        else:
            self.lbl_vram_used.setText("--")
            self.lbl_vram_total.setText("")
