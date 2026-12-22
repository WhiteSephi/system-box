"""Vector-scaled real-time live graph widget using Qt6 QPainter."""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


class MiniLiveGraphWidget(QWidget):
    """Renders a crisp, HiDPI-scalable real-time area/line graph with background grid."""

    def __init__(
        self,
        history_len: int = 60,
        line_color: str = "#4A9EFF",
        grid_color: str = "#32383D",
        max_value: float = 100.0,
        dynamic_scale: bool = False,
        min_ceiling: float = 1.0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._history: deque[float] = deque([0.0] * max(15, history_len), maxlen=max(15, history_len))
        self._secondary_history: deque[float] = deque([0.0] * max(15, history_len), maxlen=max(15, history_len))
        self._has_secondary = False
        self._secondary_visible = True
        self._line_color = QColor(line_color)
        self._secondary_color = QColor("#FFEA00")
        self._grid_color = QColor(grid_color)
        self._max_value = max(1.0, max_value)
        self._dynamic_scale = dynamic_scale
        self._min_ceiling = max(1.0, min_ceiling)
        self._ui_scale = 1.0
        self.setMinimumHeight(34)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_colors(self, line_color: str, grid_color: str, secondary_color: str | None = None) -> None:
        """Update primary/secondary line and grid colors."""
        self._line_color = QColor(line_color)
        self._grid_color = QColor(grid_color)
        if secondary_color is not None:
            self._secondary_color = QColor(secondary_color)
        self.update()

    def set_ui_scale(self, scale: float) -> None:
        """Update UI scaling factor for stroke widths and minimum height."""
        self._ui_scale = max(0.7, min(3.0, scale))
        self.setMinimumHeight(max(24, int(round(36.0 * self._ui_scale))))
        self.update()

    def set_history_length(self, length: int) -> None:
        """Resize rolling sample buffers."""
        target = max(15, length)
        if self._history.maxlen != target:
            items = list(self._history)[-target:]
            pad = [0.0] * max(0, target - len(items))
            self._history = deque(pad + items, maxlen=target)

            sec_items = list(self._secondary_history)[-target:]
            sec_pad = [0.0] * max(0, target - len(sec_items))
            self._secondary_history = deque(sec_pad + sec_items, maxlen=target)
            self.update()

    def set_secondary_enabled(self, enabled: bool) -> None:
        """Enable or disable rendering of the secondary overlay line."""
        if not enabled:
            self._has_secondary = False
            self._secondary_history = deque([0.0] * self._history.maxlen, maxlen=self._history.maxlen)
        self.update()

    def set_secondary_visible(self, visible: bool) -> None:
        """Show or hide the secondary overlay curve without clearing its history buffer."""
        self._secondary_visible = bool(visible)
        self.update()

    def push_value(
        self,
        value: float,
        max_value: float | None = None,
        secondary_value: float | None = None,
    ) -> None:
        """Append a new sample value (and optional secondary overlay) and trigger a repaint."""
        if max_value is not None and max_value > 0:
            self._max_value = max_value
        self._history.append(max(0.0, float(value)))
        if secondary_value is not None:
            self._has_secondary = True
            self._secondary_history.append(max(0.0, float(secondary_value)))
        else:
            self._secondary_history.append(0.0)
        self.update()

    def current_ceiling(self) -> float:
        """Return the active Y-axis ceiling for the current history buffer."""
        if not self._dynamic_scale:
            return max(1.0, self._max_value)
        peak = max(self._history) if self._history else 0.0
        if self._has_secondary and self._secondary_visible and self._secondary_history:
            peak = max(peak, max(self._secondary_history))
        return max(self._min_ceiling, peak * 1.2)

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, max(1.0, self.width() - 1.0), max(1.0, self.height() - 1.0))

        # Subtle dark inner surface & frame
        radius = 4.0 * self._ui_scale
        painter.setBrush(QColor(0, 0, 0, 44))
        frame_col = QColor(self._grid_color)
        frame_col.setAlpha(215)
        painter.setPen(QPen(frame_col, max(0.8, 1.0 * self._ui_scale * 0.85)))
        painter.drawRoundedRect(rect, radius, radius)

        # Dashed 25% / 50% / 75% reference gridlines
        for frac, alpha in ((0.25, 110), (0.50, 175), (0.75, 110)):
            g_col = QColor(self._grid_color)
            g_col.setAlpha(alpha)
            g_pen = QPen(g_col, max(0.7, 0.85 * self._ui_scale), Qt.PenStyle.DashLine)
            painter.setPen(g_pen)
            gy = rect.top() + rect.height() * frac
            painter.drawLine(QPointF(rect.left() + 1, gy), QPointF(rect.right() - 1, gy))

        samples = list(self._history)
        if len(samples) < 2:
            painter.end()
            return

        ceiling = self.current_ceiling()

        painter.setClipRect(rect.adjusted(1, 1, -1, -1))
        n = len(samples)
        right_pad = max(2.0, 2.5 * self._ui_scale)
        w = max(1.0, rect.width() - right_pad)
        h = rect.height() - 2.0

        line_path = QPainterPath()
        area_path = QPainterPath()
        bottom_y = rect.bottom() - 1.0
        last_x = rect.left()
        last_y = bottom_y

        for i, val in enumerate(samples):
            x = rect.left() + (w * i / (n - 1))
            ratio = min(1.0, max(0.0, val / ceiling))
            y = bottom_y - (ratio * h)
            last_x, last_y = x, y
            if i == 0:
                line_path.moveTo(x, y)
                area_path.moveTo(x, bottom_y)
                area_path.lineTo(x, y)
            else:
                line_path.lineTo(x, y)
                area_path.lineTo(x, y)

        area_path.lineTo(last_x, bottom_y)
        area_path.closeSubpath()

        grad = QLinearGradient(0, rect.top(), 0, bottom_y)
        top_col = QColor(self._line_color)
        top_col.setAlpha(90)
        bot_col = QColor(self._line_color)
        bot_col.setAlpha(8)
        grad.setColorAt(0.0, top_col)
        grad.setColorAt(1.0, bot_col)
        painter.fillPath(area_path, grad)

        stroke_w = max(1.3, 1.8 * self._ui_scale)
        painter.setPen(QPen(self._line_color, stroke_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(line_path)

        if self._has_secondary and self._secondary_visible:
            sec_samples = list(self._secondary_history)
            if len(sec_samples) == n:
                sec_path = QPainterPath()
                sec_last_x, sec_last_y = rect.left(), bottom_y
                for i, val in enumerate(sec_samples):
                    x = rect.left() + (w * i / (n - 1))
                    ratio = min(1.0, max(0.0, val / ceiling))
                    y = bottom_y - (ratio * h)
                    sec_last_x, sec_last_y = x, y
                    if i == 0:
                        sec_path.moveTo(x, y)
                    else:
                        sec_path.lineTo(x, y)
                sec_w = max(1.1, 1.4 * self._ui_scale)
                painter.setPen(
                    QPen(
                        self._secondary_color,
                        sec_w,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                )
                painter.drawPath(sec_path)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._secondary_color)
                sec_r = max(1.6, 2.0 * self._ui_scale)
                painter.drawEllipse(QPointF(sec_last_x, sec_last_y), sec_r, sec_r)

        # Live endpoint glow + dot on primary curve
        painter.setPen(Qt.PenStyle.NoPen)
        halo_col = QColor(self._line_color)
        halo_col.setAlpha(65)
        painter.setBrush(halo_col)
        halo_r = max(3.5, 4.5 * self._ui_scale)
        painter.drawEllipse(QPointF(last_x, last_y), halo_r, halo_r)

        painter.setBrush(self._line_color)
        dot_r = max(1.8, 2.2 * self._ui_scale)
        painter.drawEllipse(QPointF(last_x, last_y), dot_r, dot_r)

        painter.end()
