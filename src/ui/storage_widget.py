"""Storage / Disk capacity live desktop widget (Windows 'This PC' style for Windows & Linux)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QMouseEvent, QPainter, QResizeEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from src.config import AppConfig
from src.sensors.disk_space import format_storage_size
from src.sensors.models import DiskSpaceInfo, SystemSnapshot
from src.ui.base_widget import BaseDesktopWidget
from src.ui.icons import create_header_icon


def _split_drive_pill_and_name(disk: DiskSpaceInfo) -> tuple[str, str]:
    """Extract compact drive/mount tag for the pill and clean volume name."""
    tag = disk.mountpoint.rstrip("\\/") or "/"
    raw = (disk.label or disk.mountpoint).strip()
    suffix = f" ({tag})"
    if raw.endswith(suffix):
        name = raw[: -len(suffix)].strip()
    elif raw == tag:
        name = ""
    else:
        name = raw
    return tag, name


class _DiskUsageBar(QWidget):
    """Slim rounded progress bar rendered with current theme colors."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._percent = 0.0
        self._fill_color = QColor("#4A9EFF")
        self._track_color = QColor("#32383D")
        self._radius = 3.0
        self.setFixedHeight(7)

    def set_bar_state(self, percent: float, fill_color: str, track_color: str, ui_scale: float) -> None:
        self._percent = max(0.0, min(100.0, percent))
        self._fill_color = QColor(fill_color)
        self._track_color = QColor(track_color)
        h = max(4, int(round(6.0 * ui_scale)))
        self._radius = h / 2.0
        self.setFixedHeight(h)
        self.update()

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)

        rect = QRectF(0.0, 0.0, float(self.width()), float(self.height()))
        track = QColor(self._track_color)
        track.setAlpha(180)
        painter.setBrush(track)
        painter.drawRoundedRect(rect, self._radius, self._radius)

        if self._percent > 0.0:
            fill_w = max(float(self.height()), rect.width() * (self._percent / 100.0))
            fill_w = min(rect.width(), fill_w)
            fill_rect = QRectF(0.0, 0.0, fill_w, rect.height())
            painter.setBrush(self._fill_color)
            painter.drawRoundedRect(fill_rect, self._radius, self._radius)


class _DiskRowWidget(QFrame):
    """Single drive/mountpoint Telemetry Card with high-contrast pill, bar, and optional footer."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._mountpoint = ""
        self._show_details = True
        self.setObjectName("telemetryCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(7, 4, 7, 4)
        self._lay.setSpacing(2)

        top = QHBoxLayout()
        top.setSpacing(5)
        self.lbl_pill = QLabel("")
        self.lbl_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.lbl_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_name = QLabel("")
        self.lbl_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_pct = QLabel("")
        self.lbl_pct.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.lbl_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.lbl_name, 1)
        top.addWidget(self.lbl_pct)
        self._lay.addLayout(top)

        self.bar = _DiskUsageBar(self)
        self._lay.addWidget(self.bar)

        self._foot_box = QWidget(self)
        self._foot_layout = QHBoxLayout(self._foot_box)
        self._foot_layout.setContentsMargins(0, 0, 0, 0)
        self._foot_layout.setSpacing(4)
        self.lbl_sub = QLabel("")
        self.lbl_sub.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_meta = QLabel("")
        self.lbl_meta.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._foot_layout.addWidget(self.lbl_sub, 1)
        self._foot_layout.addWidget(self.lbl_meta)
        self._lay.addWidget(self._foot_box)

    def update_item(
        self,
        disk: DiskSpaceInfo,
        config: AppConfig,
        ui_scale: float,
        pill_font: QFont,
        name_font: QFont,
        pct_font: QFont,
        sub_font: QFont,
        meta_font: QFont,
    ) -> None:
        sc = lambda px: max(1, int(round(px * ui_scale)))
        self._lay.setContentsMargins(sc(7), sc(4), sc(7), sc(4))
        self._lay.setSpacing(sc(2))
        self._foot_layout.setSpacing(sc(4))

        self._mountpoint = disk.mountpoint
        self._show_details = bool(config.storage_show_details)
        is_warn = disk.percent >= config.storage_warn_percent
        accent = config.temp_color if is_warn else config.primary_color
        accent_col = QColor(accent)
        border_col = QColor(config.temp_color if is_warn else config.border_color)
        border_alpha = 130 if is_warn else 85

        self.setStyleSheet(
            f"QFrame#telemetryCard {{"
            f" background-color: rgba(255, 255, 255, 9);"
            f" border: 1px solid rgba({border_col.red()}, {border_col.green()}, {border_col.blue()}, {border_alpha});"
            f" border-radius: {sc(6)}px;"
            f"}}"
            f"QFrame#telemetryCard:hover {{"
            f" background-color: rgba(255, 255, 255, 16);"
            f"}}"
        )

        tag, name = _split_drive_pill_and_name(disk)
        pill_fg = "#121212" if accent_col.lightness() > 180 else "#FFFFFF"
        self.lbl_pill.setFont(pill_font)
        self.lbl_pill.setStyleSheet(
            f"color: {pill_fg};"
            f" background-color: rgba({accent_col.red()}, {accent_col.green()}, {accent_col.blue()}, 110);"
            f" border: 1px solid {accent};"
            f" border-radius: {sc(4)}px;"
            f" padding: 1px {sc(6)}px;"
        )
        self.lbl_pill.setText(tag)

        self.lbl_name.setFont(name_font)
        self.lbl_name.setStyleSheet(f"color: {config.title_color};")
        self.lbl_name.setText(name)
        self.lbl_name.setVisible(bool(name))

        self.lbl_pct.setFont(pct_font)
        self.lbl_pct.setStyleSheet(f"color: {accent};")
        self.lbl_pct.setText(f"{disk.percent:.0f}%")

        self.bar.set_bar_state(disk.percent, accent, config.grid_color, ui_scale)

        t_col = QColor(config.title_color)
        self.lbl_sub.setFont(sub_font)
        self.lbl_sub.setStyleSheet(f"color: rgba({t_col.red()}, {t_col.green()}, {t_col.blue()}, 220);")
        total_txt = format_storage_size(disk.total_gb)
        if config.storage_show_free_first:
            free_txt = format_storage_size(disk.free_gb)
            cap_txt = f"{free_txt} frei"
            tip_cap = f"{free_txt} frei von {total_txt}"
        else:
            used_txt = format_storage_size(disk.used_gb)
            cap_txt = f"{used_txt} belegt"
            tip_cap = f"{used_txt} / {total_txt} belegt"
        self.lbl_sub.setText(cap_txt)

        self.lbl_meta.setFont(meta_font)
        self.lbl_meta.setStyleSheet(f"color: {config.muted_color};")
        self.lbl_meta.setText(f"{disk.fstype} · {total_txt}" if disk.fstype else f"von {total_txt}")

        self._foot_box.setVisible(self._show_details)
        self.update_footer_responsive()

        self.setToolTip(
            f"{disk.label}\n{tip_cap} ({disk.fstype or 'unbekannt'})\nGerät: {disk.device}\nKlick zum Öffnen"
        )

    def update_footer_responsive(self, avail_w: int | None = None) -> None:
        """Hide secondary metadata in footer when card width is very narrow."""
        if not self._show_details:
            self.lbl_meta.setVisible(False)
            return
        m = self._lay.contentsMargins()
        w = avail_w if avail_w is not None else max(1, self.width() - m.left() - m.right())
        sub_w = self.lbl_sub.fontMetrics().horizontalAdvance(self.lbl_sub.text())
        meta_w = self.lbl_meta.fontMetrics().horizontalAdvance(self.lbl_meta.text())
        self.lbl_meta.setVisible(sub_w + meta_w + self._foot_layout.spacing() + 4 <= w)


class StorageWidget(BaseDesktopWidget):
    """Frameless storage capacity widget showing drives as compact Telemetry Cards."""

    def __init__(self, config: AppConfig) -> None:
        super().__init__("storage", "Datenträger", config)
        self._rows: list[_DiskRowWidget] = []
        self._last_disks: list[DiskSpaceInfo] = []
        self._click_start_pos: QPoint | None = None
        self._click_row: _DiskRowWidget | None = None
        self._build_ui()
        self.on_apply_config()

    def _build_ui(self) -> None:
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(9, 7, 9, 7)
        self._layout.setSpacing(4)

        hdr = QHBoxLayout()
        hdr.setSpacing(6)
        self.lbl_hdr_icon = QLabel()
        self.lbl_hdr_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_title = QLabel("Datenträger")
        self.lbl_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.btn_settings = self.create_gear_button()
        hdr.addWidget(self.lbl_hdr_icon)
        hdr.addWidget(self.lbl_title, 1)
        hdr.addWidget(self.btn_settings)
        self._layout.addLayout(hdr)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")

        self._list_container = QWidget()
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(0, 1, 0, 1)
        self._list_layout.setSpacing(4)
        self._list_layout.addStretch(1)

        self._scroll.setWidget(self._list_container)
        self._layout.addWidget(self._scroll, 1)

        self.lbl_empty = QLabel("Keine Laufwerke erkannt")
        self.lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._list_layout.insertWidget(0, self.lbl_empty)

    def _find_disk_row_at(self, pos: QPoint) -> _DiskRowWidget | None:
        """Return the _DiskRowWidget under widget-local pos, if any."""
        w = self.childAt(pos)
        while w is not None and w is not self:
            if isinstance(w, _DiskRowWidget):
                return w
            w = w.parentWidget()
        return None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._click_start_pos = event.globalPosition().toPoint()
            self._click_row = self._find_disk_row_at(event.position().toPoint())
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._click_start_pos is not None:
            delta = (event.globalPosition().toPoint() - self._click_start_pos).manhattanLength()
            row = self._click_row
            self._click_start_pos = None
            self._click_row = None
            if delta < 4 and row is not None and row._mountpoint:
                QDesktopServices.openUrl(QUrl.fromLocalFile(row._mountpoint))
                event.accept()
                super().mouseReleaseEvent(event)
                return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._find_disk_row_at(event.position().toPoint()) is not None:
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        m = self._layout.contentsMargins()
        avail = max(1, self.width() - m.left() - m.right() - self.sc(16))
        for row in self._rows:
            if row.isVisible():
                row.update_footer_responsive(avail)

    def on_apply_config(self) -> None:
        m = self.sc(9)
        self._layout.setContentsMargins(m, self.sc(6), m, self.sc(6))
        self._layout.setSpacing(self.sc(4))
        self._list_layout.setSpacing(self.sc(4))

        icon_sz = self.sc(15)
        self.lbl_hdr_icon.setFixedSize(icon_sz, icon_sz)
        self.lbl_hdr_icon.setPixmap(
            create_header_icon("storage", self.config.primary_color, self.config.vram_color, icon_sz)
        )
        self.lbl_title.setFont(self.make_font(9.5, bold=True))
        self.lbl_title.setStyleSheet(f"color: {self.config.title_color};")
        self.style_gear_button(self.btn_settings)

        self.lbl_empty.setFont(self.make_font(8.5))
        self.lbl_empty.setStyleSheet(f"color: {self.config.muted_color};")

        self.setMinimumSize(self.sc(150), self.sc(85))
        self._render_disks(self._last_disks)

    def update_snapshot(self, snapshot: SystemSnapshot) -> None:
        """Update visible drive cards from the latest SystemSnapshot."""
        self._last_disks = list(snapshot.disks)
        self._render_disks(self._last_disks)

    def _render_disks(self, disks: list[DiskSpaceInfo]) -> None:
        hidden = set(self.config.storage_hidden_mountpoints)
        visible_disks = [d for d in disks if d.mountpoint not in hidden]
        self.lbl_empty.setVisible(len(visible_disks) == 0)

        while len(self._rows) < len(visible_disks):
            row = _DiskRowWidget(self._list_container)
            # Insert before the trailing stretch
            self._list_layout.insertWidget(self._list_layout.count() - 1, row)
            self._rows.append(row)

        pill_font = self.make_font(9.5, bold=True)
        name_font = self.make_font(9.0, bold=False)
        name_font.setWeight(QFont.Weight.DemiBold)
        pct_font = self.make_font(12.0, bold=True)
        sub_font = self.make_font(8.0, bold=False)
        meta_font = self.make_font(7.5, bold=False)

        for idx, row in enumerate(self._rows):
            if idx < len(visible_disks):
                row.setVisible(True)
                row.update_item(
                    visible_disks[idx],
                    self.config,
                    self.ui_scale,
                    pill_font,
                    name_font,
                    pct_font,
                    sub_font,
                    meta_font,
                )
            else:
                row.setVisible(False)
