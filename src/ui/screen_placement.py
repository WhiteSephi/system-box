"""Screen identification, strict visibility checks, and monitor-memory placement helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Sequence

from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtGui import QScreen

if TYPE_CHECKING:
    from src.config import WidgetConfig

MIN_VISIBLE_WIDTH = 40
MIN_VISIBLE_HEIGHT = 40
HEADER_GRAB_HEIGHT = 36
WIDGET_SLOTS = {"clock": 0, "gpu": 1, "cpu": 2, "storage": 3}


@dataclass(frozen=True)
class PlacementResult:
    """Resolved target placement for a widget across active monitors."""

    pos: QPoint
    on_fallback_screen: bool
    screen: QScreen | None
    should_backfill_screen_memory: bool


def get_screen_id(screen: QScreen) -> str:
    """Return a stable monitor identifier from manufacturer|model|serialNumber or screen.name()."""
    parts: list[str] = []
    for getter_name in ("manufacturer", "model", "serialNumber"):
        getter = getattr(screen, getter_name, None)
        val = getter() if callable(getter) else ""
        parts.append(val.strip() if isinstance(val, str) else "")

    if any(parts):
        return "|".join(parts)

    name_getter = getattr(screen, "name", None)
    name = name_getter() if callable(name_getter) else ""
    return name.strip() if isinstance(name, str) else ""


def find_screen_by_id(screens: Sequence[QScreen], screen_id: str) -> QScreen | None:
    """Find an active QScreen matching screen_id (stable ID first, then name() fallback)."""
    target_id = screen_id.strip() if isinstance(screen_id, str) else ""
    if not target_id:
        return None

    for screen in screens:
        if get_screen_id(screen) == target_id:
            return screen

    for screen in screens:
        name_getter = getattr(screen, "name", None)
        name = name_getter() if callable(name_getter) else ""
        if isinstance(name, str) and name.strip() == target_id:
            return screen

    return None


def is_rect_visible_on_rect(rect: QRect, avail: QRect) -> bool:
    """Check whether rect has at least 40x40 px visible and a grabbable header inside avail."""
    if not rect.isValid() or not avail.isValid():
        return False

    inter = rect.intersected(avail)
    min_w = min(MIN_VISIBLE_WIDTH, max(1, rect.width()))
    min_h = min(MIN_VISIBLE_HEIGHT, max(1, rect.height()))
    if inter.width() < min_w or inter.height() < min_h:
        return False

    header_h = min(HEADER_GRAB_HEIGHT, max(1, rect.height()))
    header = QRect(rect.x(), rect.y(), rect.width(), header_h)
    h_inter = header.intersected(avail)
    return h_inter.width() >= min_w and h_inter.height() >= min(20, header.height())


def find_best_screen_for_rect(rect: QRect, screens: Sequence[QScreen]) -> QScreen | None:
    """Return the active screen where rect is strictly visible with the largest overlap area."""
    best_screen: QScreen | None = None
    best_area = -1
    for screen in screens:
        avail = screen.availableGeometry()
        if not is_rect_visible_on_rect(rect, avail):
            continue
        inter = rect.intersected(avail)
        area = inter.width() * inter.height()
        if area > best_area:
            best_area = area
            best_screen = screen
    return best_screen


def clamp_rect_to_available(x: int, y: int, width: int, height: int, avail: QRect) -> QPoint:
    """Clamp top-left (x, y) so a widget of (width, height) fits cleanly within avail."""
    max_x = max(avail.x(), avail.x() + avail.width() - width)
    max_y = max(avail.y(), avail.y() + avail.height() - height)
    clamped_x = max(avail.x(), min(x, max_x))
    clamped_y = max(avail.y(), min(y, max_y))
    return QPoint(clamped_x, clamped_y)


def compute_default_position(
    widget_key: str,
    size: QSize,
    avail: QRect,
    occupied_rects: Sequence[QRect] = (),
) -> QPoint:
    """Compute a staggered default/rescue position inside avail without stacking on occupied_rects."""
    w = max(1, size.width())
    h = max(1, size.height())
    slot = WIDGET_SLOTS.get(widget_key, 0)

    x = avail.right() - w - 28
    y = avail.top() + 28 + slot * (h + 16)
    if y + h > avail.bottom():
        y = avail.top() + 28 + (slot % 2) * 48
        x = max(avail.left() + 20, x - (slot // 2) * (w + 20))

    pos = clamp_rect_to_available(x, y, w, h, avail)
    for _ in range(12):
        collides = any(
            abs(occ.x() - pos.x()) < 24 and abs(occ.y() - pos.y()) < 24
            for occ in occupied_rects
        )
        if not collides:
            break
        pos = clamp_rect_to_available(pos.x() - 36, pos.y() + 36, w, h, avail)
    return pos


def resolve_target_placement(
    wc: WidgetConfig,
    widget_key: str,
    size: QSize,
    screens: Sequence[QScreen],
    primary_screen: QScreen | None,
    occupied_rects: Sequence[QRect] = (),
) -> PlacementResult:
    """Resolve target widget position using monitor memory, fallback rescue, or legacy migration."""
    fallback_screen = primary_screen or (screens[0] if screens else None)

    if wc.preferred_screen:
        target = find_screen_by_id(screens, wc.preferred_screen)
        if target is not None:
            avail = target.availableGeometry()
            if wc.screen_offset_x is not None and wc.screen_offset_y is not None:
                raw_x = avail.x() + wc.screen_offset_x
                raw_y = avail.y() + wc.screen_offset_y
            else:
                raw_x = wc.pos_x
                raw_y = wc.pos_y
            pos = clamp_rect_to_available(raw_x, raw_y, size.width(), size.height(), avail)
            return PlacementResult(
                pos=pos,
                on_fallback_screen=False,
                screen=target,
                should_backfill_screen_memory=False,
            )

        if fallback_screen is None:
            return PlacementResult(
                pos=QPoint(wc.pos_x, wc.pos_y),
                on_fallback_screen=True,
                screen=None,
                should_backfill_screen_memory=False,
            )

        pos = compute_default_position(
            widget_key,
            size,
            fallback_screen.availableGeometry(),
            occupied_rects,
        )
        return PlacementResult(
            pos=pos,
            on_fallback_screen=True,
            screen=fallback_screen,
            should_backfill_screen_memory=False,
        )

    has_saved = not (wc.pos_x == -1 and wc.pos_y == -1)
    if has_saved:
        saved_rect = QRect(wc.pos_x, wc.pos_y, max(1, size.width()), max(1, size.height()))
        visible_screen = find_best_screen_for_rect(saved_rect, screens)
        if visible_screen is not None:
            return PlacementResult(
                pos=QPoint(wc.pos_x, wc.pos_y),
                on_fallback_screen=False,
                screen=visible_screen,
                should_backfill_screen_memory=True,
            )

        if fallback_screen is None:
            return PlacementResult(
                pos=QPoint(0, 0),
                on_fallback_screen=False,
                screen=None,
                should_backfill_screen_memory=False,
            )

        pos = compute_default_position(
            widget_key,
            size,
            fallback_screen.availableGeometry(),
            occupied_rects,
        )
        return PlacementResult(
            pos=pos,
            on_fallback_screen=False,
            screen=fallback_screen,
            should_backfill_screen_memory=True,
        )

    if fallback_screen is None:
        return PlacementResult(
            pos=QPoint(0, 0),
            on_fallback_screen=False,
            screen=None,
            should_backfill_screen_memory=False,
        )

    pos = compute_default_position(
        widget_key,
        size,
        fallback_screen.availableGeometry(),
        occupied_rects,
    )
    return PlacementResult(
        pos=pos,
        on_fallback_screen=False,
        screen=fallback_screen,
        should_backfill_screen_memory=False,
    )
