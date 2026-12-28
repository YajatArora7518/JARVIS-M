"""core/ai_cursor.py
Realistic Thor Mjolnir AI Automation Cursor, 7 customizable cursor designs,
persistent cursor settings, Smart Selective Visibility classifier, and
non-hijacking DPI-aware click-through overlay widget.

Changing the AI cursor NEVER alters the user's normal Windows mouse cursor.
"""

from __future__ import annotations

import json
import logging
import math
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root

logger = logging.getLogger("JARVIS.AICursor")

DEFAULT_CURSOR_DESIGN = "thor_mjolnir"
DEFAULT_CURSOR_SIZE = 46
MIN_CURSOR_SIZE = 28
MAX_CURSOR_SIZE = 56


@dataclass(frozen=True)
class CursorDesign:
    cursor_id: str
    display_name: str
    description: str
    hotspot_norm: Tuple[float, float]
    is_raster: bool = False


CURSOR_DESIGNS: Tuple[CursorDesign, ...] = (
    CursorDesign(
        cursor_id="thor_mjolnir",
        display_name="Thor Mjolnir (Default)",
        description="Silver Thor hammer with a brown leather handle pointing upper-right.",
        hotspot_norm=(0.0664, 0.6289),
        is_raster=True,
    ),
    CursorDesign(
        cursor_id="pure_white_rounded_arrow",
        display_name="Pure White Rounded Arrow",
        description="Smooth rounded white pointer with crisp subtle shadow.",
        hotspot_norm=(0.12, 0.10),
    ),
    CursorDesign(
        cursor_id="classic_arrow",
        display_name="Classic Arrow",
        description="Sharp dark-filled classic desktop arrow with white border.",
        hotspot_norm=(0.12, 0.10),
    ),
    CursorDesign(
        cursor_id="liquid_silver_arrow",
        display_name="Liquid Silver Arrow",
        description="Brushed metallic silver pointer with refined edge specular.",
        hotspot_norm=(0.12, 0.10),
    ),
    CursorDesign(
        cursor_id="frosted_white_pointer",
        display_name="Frosted White Pointer",
        description="Translucent frosted-glass white pointer with crisp outline.",
        hotspot_norm=(0.12, 0.10),
    ),
    CursorDesign(
        cursor_id="minimal_pointer",
        display_name="Minimal Pointer",
        description="Sleek geometric chevron pointer for minimal distraction.",
        hotspot_norm=(0.15, 0.12),
    ),
    CursorDesign(
        cursor_id="hollow_pointer",
        display_name="Hollow Pointer",
        description="Lightweight outlined arrow leaving target UI pixels visible inside.",
        hotspot_norm=(0.12, 0.10),
    ),
)

DESIGN_BY_ID: Dict[str, CursorDesign] = {d.cursor_id: d for d in CURSOR_DESIGNS}

# Smart Selective Automation Visibility policy
VISIBLE_OPERATIONS = frozenset({
    "open_app",
    "open_application",
    "search_contact",
    "select_result",
    "click_button",
    "click_element",
    "select_element",
    "type_document",
    "notepad_write",
    "enter_search",
    "switch_window",
    "focus_window",
    "open_chat",
    "whatsapp_call_button",
})

INVISIBLE_OPERATIONS = frozenset({
    "ai_processing",
    "llm_inference",
    "api_request",
    "background_calc",
    "database_query",
    "db_query",
    "tool_selection",
    "background_schedule",
    "scheduler_tick",
    "health_probe",
    "cache_read",
    "nonvisual_op",
})


def should_show_cursor(operation: str, *, smart_visibility: bool = True, cursor_visible: bool = True) -> bool:
    """Return True only when the AI cursor overlay should visibly annotate an operation."""
    if not cursor_visible:
        return False
    op = (operation or "").strip().lower()
    if not smart_visibility:
        return bool(op) and op not in INVISIBLE_OPERATIONS
    if op in INVISIBLE_OPERATIONS:
        return False
    return op in VISIBLE_OPERATIONS


def _cursor_prefs_path() -> Path:
    return profile_root() / "settings" / "cursor_prefs.json"


def _cursor_assets_dir() -> Path:
    candidates = [Path(__file__).resolve().parent.parent / "assets" / "cursors"]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / "cursors")
    for cand in candidates:
        if cand.is_dir():
            return cand
    return candidates[0]


def get_mjolnir_asset_path() -> Path:
    return _cursor_assets_dir() / "thor_mjolnir.png"


def get_hotspot_for_design(design_id: str, logical_size: int = DEFAULT_CURSOR_SIZE) -> Tuple[float, float]:
    d = DESIGN_BY_ID.get(design_id, DESIGN_BY_ID[DEFAULT_CURSOR_DESIGN])
    sz = max(MIN_CURSOR_SIZE, min(MAX_CURSOR_SIZE, int(logical_size)))
    return (round(d.hotspot_norm[0] * sz, 2), round(d.hotspot_norm[1] * sz, 2))


def default_cursor_prefs() -> Dict[str, object]:
    return {
        "design": DEFAULT_CURSOR_DESIGN,
        "size_px": DEFAULT_CURSOR_SIZE,
        "visible": True,
        "smart_visibility": True,
    }


def load_cursor_prefs() -> Dict[str, object]:
    prefs = default_cursor_prefs()
    raw = safe_read_json(_cursor_prefs_path(), default={})
    if isinstance(raw, dict):
        did = str(raw.get("design") or DEFAULT_CURSOR_DESIGN).strip().lower()
        if did in DESIGN_BY_ID:
            prefs["design"] = did
        if "size_px" in raw:
            try:
                prefs["size_px"] = max(MIN_CURSOR_SIZE, min(MAX_CURSOR_SIZE, int(raw["size_px"])))
            except (TypeError, ValueError):
                pass
        if "visible" in raw:
            prefs["visible"] = bool(raw["visible"])
        if "smart_visibility" in raw:
            prefs["smart_visibility"] = bool(raw["smart_visibility"])
    return prefs


def save_cursor_prefs(updates: Dict[str, object]) -> Dict[str, object]:
    prefs = load_cursor_prefs()
    if "design" in updates:
        did = str(updates["design"]).strip().lower()
        if did in DESIGN_BY_ID:
            prefs["design"] = did
    if "size_px" in updates:
        try:
            prefs["size_px"] = max(MIN_CURSOR_SIZE, min(MAX_CURSOR_SIZE, int(updates["size_px"])))
        except (TypeError, ValueError):
            pass
    if "visible" in updates:
        prefs["visible"] = bool(updates["visible"])
    if "smart_visibility" in updates:
        prefs["smart_visibility"] = bool(updates["smart_visibility"])
    path = _cursor_prefs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, prefs)
    return prefs


def reset_cursor_prefs() -> Dict[str, object]:
    prefs = default_cursor_prefs()
    path = _cursor_prefs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, prefs)
    return prefs


# ---------------------------------------------------------------------------
# Rendering Engine (shared by overlay & Settings -> Appearance → AI Cursor)
# ---------------------------------------------------------------------------
_MJOLNIR_CACHE = None
_RENDER_CACHE: Dict[Tuple[str, int, int], object] = {}


def _load_mjolnir_qimage():
    global _MJOLNIR_CACHE
    from PyQt6.QtGui import QImage
    if _MJOLNIR_CACHE is not None and not _MJOLNIR_CACHE.isNull():
        return _MJOLNIR_CACHE
    p = get_mjolnir_asset_path()
    if p.exists():
        img = QImage(str(p))
        if not img.isNull():
            _MJOLNIR_CACHE = img
            return img
    return None


def render_cursor_pixmap(
    design_id: str = DEFAULT_CURSOR_DESIGN,
    logical_size: int = DEFAULT_CURSOR_SIZE,
    dpr: float = 1.0,
    tilt_deg: float = 0.0,
):
    """Render any of the 7 AI cursor designs as a crisp DPI-aware transparent QPixmap."""
    from PyQt6.QtCore import QPointF, Qt
    from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

    did = design_id if design_id in DESIGN_BY_ID else DEFAULT_CURSOR_DESIGN
    sz = max(MIN_CURSOR_SIZE, min(MAX_CURSOR_SIZE, int(logical_size)))
    scale = max(1.0, float(dpr or 1.0))
    px = max(16, int(round(sz * scale)))
    use_cache = abs(tilt_deg) <= 0.01
    cache_key = (did, sz, px)
    if use_cache:
        cached = _RENDER_CACHE.get(cache_key)
        if cached is not None:
            return cached
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(scale)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    if abs(tilt_deg) > 0.01:
        hx, hy = get_hotspot_for_design(did, sz)
        p.translate(hx, hy)
        p.rotate(tilt_deg)
        p.translate(-hx, -hy)

    if did == "thor_mjolnir":
        img = _load_mjolnir_qimage()
        if img is not None:
            from PyQt6.QtCore import QRectF
            p.drawImage(QRectF(0.0, 0.0, float(sz), float(sz)), img)
            p.end()
            if use_cache:
                _RENDER_CACHE[cache_key] = pm
            return pm

    # Normalized vector arrow coordinates (0..1 space)
    def _arrow_path(rounded: bool = False, minimal: bool = False) -> QPainterPath:
        path = QPainterPath()
        if minimal:
            path.moveTo(0.15 * sz, 0.12 * sz)
            path.lineTo(0.76 * sz, 0.42 * sz)
            path.lineTo(0.46 * sz, 0.50 * sz)
            path.lineTo(0.36 * sz, 0.78 * sz)
            path.closeSubpath()
            return path
        pts = [
            QPointF(0.12 * sz, 0.10 * sz),
            QPointF(0.12 * sz, 0.80 * sz),
            QPointF(0.30 * sz, 0.64 * sz),
            QPointF(0.44 * sz, 0.89 * sz),
            QPointF(0.54 * sz, 0.84 * sz),
            QPointF(0.40 * sz, 0.59 * sz),
            QPointF(0.65 * sz, 0.59 * sz),
        ]
        path.moveTo(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        path.closeSubpath()
        return path

    if did == "pure_white_rounded_arrow":
        path = _arrow_path(rounded=True)
        # Soft drop shadow
        p.save()
        p.translate(1.2, 1.5)
        p.fillPath(path, QColor(0, 0, 0, 45))
        p.restore()
        p.setBrush(QColor("#FFFFFF"))
        p.setPen(QPen(QColor("#202124"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
    elif did == "classic_arrow":
        path = _arrow_path()
        p.setBrush(QColor("#16181D"))
        p.setPen(QPen(QColor("#FFFFFF"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap, Qt.PenJoinStyle.MiterJoin))
        p.drawPath(path)
    elif did == "liquid_silver_arrow":
        path = _arrow_path()
        grad = QLinearGradient(0.1 * sz, 0.1 * sz, 0.65 * sz, 0.88 * sz)
        grad.setColorAt(0.0, QColor("#F8FAFC"))
        grad.setColorAt(0.45, QColor("#CBD5E1"))
        grad.setColorAt(0.75, QColor("#94A3B8"))
        grad.setColorAt(1.0, QColor("#E2E8F0"))
        p.save()
        p.translate(1.0, 1.4)
        p.fillPath(path, QColor(0, 0, 0, 50))
        p.restore()
        p.setBrush(grad)
        p.setPen(QPen(QColor("#475569"), 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
    elif did == "frosted_white_pointer":
        path = _arrow_path(rounded=True)
        p.save()
        p.translate(1.0, 1.3)
        p.fillPath(path, QColor(0, 0, 0, 35))
        p.restore()
        p.setBrush(QColor(255, 255, 255, 205))
        p.setPen(QPen(QColor(66, 133, 244, 190), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
    elif did == "minimal_pointer":
        path = _arrow_path(minimal=True)
        p.setBrush(QColor("#202124"))
        p.setPen(QPen(QColor("#FFFFFF"), 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
    elif did == "hollow_pointer":
        path = _arrow_path()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#FFFFFF"), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
        p.setPen(QPen(QColor("#16181D"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)

    p.end()
    if use_cache:
        _RENDER_CACHE[cache_key] = pm
    return pm


# ---------------------------------------------------------------------------
# Independent Transparent Click-Through Overlay Widget (0 Hz When Idle)
# ---------------------------------------------------------------------------
try:
    from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, QTimer, Qt, pyqtSignal, pyqtSlot
    from PyQt6.QtGui import QColor, QPainter, QPen
    from PyQt6.QtWidgets import QWidget

    class AICursorOverlay(QWidget):
        """Independent transparent overlay displaying the AI cursor during visible operations."""

        action_point = pyqtSignal(float, float, bool)

        @pyqtSlot(float, float, bool)
        def _on_action_point(self, x, y, click):
            if not self._visible_pref:
                return
            try:
                if sys.platform == "win32":
                    import win32api
                    from PyQt6.QtGui import QGuiApplication
                    monitor = win32api.GetMonitorInfo(win32api.MonitorFromPoint((round(x), round(y))))
                    left, top = monitor["Monitor"][:2]
                    for screen in QGuiApplication.screens():
                        if screen.name().casefold() == monitor["Device"].casefold() or (
                                screen.geometry().x(), screen.geometry().y()) == (left, top):
                            x = screen.geometry().x() + (x-left)/screen.devicePixelRatio()
                            y = screen.geometry().y() + (y-top)/screen.devicePixelRatio()
                            break
                self.setWindowOpacity(1.0)
                glide_ms = 95 if (self.isVisible() and not self._reduced_motion) else 0
                if self.move_to_target(x, y, duration_ms=glide_ms, auto_hide_ms=900):
                    self.raise_()
                    if click:
                        self.trigger_click(auto_hide_ms=900)
                        self.raise_()
                    if sys.platform == "win32" and not getattr(self, "_capture_guard", False):
                        # Exclude only this annotation from the automation's OCR frames.
                        import ctypes
                        self._capture_guard = bool(ctypes.windll.user32.SetWindowDisplayAffinity(
                            ctypes.c_void_p(int(self.winId())), 0x11))
            except Exception:
                logger.debug("Cursor annotation unavailable", exc_info=True)

        def __init__(self, parent=None):
            super().__init__(parent)
            self.setWindowFlags(
                Qt.WindowType.Tool
                | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.WindowTransparentForInput
                | Qt.WindowType.WindowDoesNotAcceptFocus
            )
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)

            prefs = load_cursor_prefs()
            self._design_id: str = str(prefs["design"])
            self._logical_size: int = int(prefs["size_px"])
            self._visible_pref: bool = bool(prefs["visible"])
            self._smart_visibility: bool = bool(prefs["smart_visibility"])
            self._reduced_motion: bool = False

            # Canvas padding allows subtle ripple without clipping
            self._pad = 26
            self._sync_window_size()
            self._prewarm_cache()

            self._cur_x = 0.0
            self._cur_y = 0.0
            self._start_x = 0.0
            self._start_y = 0.0
            self._target_x = 0.0
            self._target_y = 0.0
            self._move_t0 = 0.0
            self._move_dur = 0.16

            self._click_t0 = 0.0
            self._click_dur = 0.22
            self._clicking = False
            self._moving = False
            self._fade_t0 = 0.0
            self._fade_dur = 0.22
            self._fading = False
            self._opacity = 1.0

            self._timer = QTimer(self)
            self._timer.setInterval(7)  # Adaptive ~144 Hz tick ONLY while actively animating
            self._timer.timeout.connect(self._tick)

            self._hide_timer = QTimer(self)
            self._hide_timer.setSingleShot(True)
            self._hide_timer.timeout.connect(self._begin_fade_out)
            self.action_point.connect(self._on_action_point, Qt.ConnectionType.QueuedConnection)

        def _prewarm_cache(self) -> None:
            try:
                dpr = self.devicePixelRatioF() or 1.0
                render_cursor_pixmap(self._design_id, self._logical_size, dpr, tilt_deg=0.0)
            except Exception:
                pass

        def _sync_window_size(self) -> None:
            side = self._logical_size + self._pad * 2
            self.setFixedSize(side, side)

        def apply_prefs(self, prefs: Optional[Dict[str, object]] = None) -> None:
            p = prefs or load_cursor_prefs()
            self._design_id = str(p.get("design", DEFAULT_CURSOR_DESIGN))
            self._logical_size = max(MIN_CURSOR_SIZE, min(MAX_CURSOR_SIZE, int(p.get("size_px", DEFAULT_CURSOR_SIZE))))
            self._visible_pref = bool(p.get("visible", True))
            self._smart_visibility = bool(p.get("smart_visibility", True))
            self._sync_window_size()
            self._prewarm_cache()
            if not self._visible_pref:
                self.cancel_and_hide()
            else:
                self.update()

        def set_reduced_motion(self, reduced: bool) -> None:
            self._reduced_motion = bool(reduced)

        def set_display_refresh_rate(self, hz: float) -> None:
            interval = max(5, min(33, int(round(1000.0 / max(30.0, min(200.0, float(hz or 60.0)))))))
            self._timer.setInterval(interval)

        def _place_for_hotspot(self, gx: float, gy: float) -> None:
            hx, hy = get_hotspot_for_design(self._design_id, self._logical_size)
            self.move(int(round(gx - hx - self._pad)), int(round(gy - hy - self._pad)))

        def move_to_target(
            self,
            gx: float,
            gy: float,
            *,
            operation: str = "click_element",
            duration_ms: int = 160,
            auto_hide_ms: int = 1800,
        ) -> bool:
            if not should_show_cursor(operation, smart_visibility=self._smart_visibility, cursor_visible=self._visible_pref):
                return False
            self._hide_timer.stop()
            self._fading = False
            self._opacity = 1.0
            self.setWindowOpacity(1.0)
            if not self.isVisible():
                self._cur_x, self._cur_y = float(gx), float(gy)
                self._place_for_hotspot(gx, gy)
                self.show()
                self._moving = False
            elif self._reduced_motion or duration_ms <= 0:
                self._cur_x, self._cur_y = float(gx), float(gy)
                self._place_for_hotspot(gx, gy)
                self._moving = False
            else:
                self._start_x, self._start_y = self._cur_x, self._cur_y
                self._target_x, self._target_y = float(gx), float(gy)
                self._move_t0 = time.perf_counter()
                self._move_dur = max(0.08, min(0.26, duration_ms / 1000.0))
                self._moving = True
                if not self._timer.isActive():
                    self._timer.start()
            if auto_hide_ms > 0:
                # Start fade-out slightly before total visibility window expires.
                fade_lead_ms = 220 if not self._reduced_motion else 0
                self._hide_timer.start(max(60, int(auto_hide_ms) - fade_lead_ms))
            self.update()
            return True

        def trigger_click(self, operation: str = "click_element", auto_hide_ms: int = 900) -> bool:
            if not should_show_cursor(operation, smart_visibility=self._smart_visibility, cursor_visible=self._visible_pref):
                return False
            self._fading = False
            self._opacity = 1.0
            self.setWindowOpacity(1.0)
            self._clicking = True
            self._click_t0 = time.perf_counter()
            self._click_dur = 0.05 if self._reduced_motion else 0.22
            if not self.isVisible():
                self.show()
            if not self._timer.isActive():
                self._timer.start()
            self._hide_timer.stop()
            if auto_hide_ms > 0:
                fade_lead_ms = 220 if not self._reduced_motion else 0
                self._hide_timer.start(max(60, int(auto_hide_ms) - fade_lead_ms))
            self.update()
            return True

        def _begin_fade_out(self) -> None:
            if self._reduced_motion or not self.isVisible():
                self.cancel_and_hide()
                return
            self._fading = True
            self._fade_t0 = time.perf_counter()
            if not self._timer.isActive():
                self._timer.start()

        def cancel_and_hide(self) -> None:
            self._moving = False
            self._clicking = False
            self._fading = False
            self._opacity = 1.0
            self.setWindowOpacity(1.0)
            self._timer.stop()
            self._hide_timer.stop()
            self.hide()

        def is_animating(self) -> bool:
            return self._timer.isActive()

        def _tick(self) -> None:
            now = time.perf_counter()
            if self._moving:
                u = min(1.0, (now - self._move_t0) / self._move_dur)
                # Ease-out cubic (macOS-like smooth deceleration, zero excessive bounce)
                ease = 1.0 - (1.0 - u) ** 3
                self._cur_x = self._start_x + (self._target_x - self._start_x) * ease
                self._cur_y = self._start_y + (self._target_y - self._start_y) * ease
                self._place_for_hotspot(self._cur_x, self._cur_y)
                if u >= 1.0:
                    self._moving = False
            if self._clicking:
                uc = (now - self._click_t0) / self._click_dur
                if uc >= 1.0:
                    self._clicking = False
            if self._fading:
                uf = min(1.0, (now - self._fade_t0) / max(0.05, self._fade_dur))
                self._opacity = max(0.0, 1.0 - uf)
                self.setWindowOpacity(self._opacity)
                if uf >= 1.0:
                    self.cancel_and_hide()
                    return
            if not self._moving and not self._clicking and not self._fading:
                self._timer.stop()
            self.update()

        def paintEvent(self, _event) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

            hx, hy = get_hotspot_for_design(self._design_id, self._logical_size)
            cx = self._pad + hx
            cy = self._pad + hy

            tilt = 0.0
            if self._clicking and not self._reduced_motion:
                u = min(1.0, (time.perf_counter() - self._click_t0) / self._click_dur)
                # Controlled hammer strike tilt (-13 deg down, smooth return)
                tilt = -13.0 * math.sin(u * math.pi)
                # Subtle neutral white/silver circular ripple at exact hotspot (zero square/box artifacts)
                rad = 4.0 + 18.0 * (1.0 - (1.0 - u) ** 2)
                alpha_outer = int(round(115 * (1.0 - u)))
                alpha_inner = int(round(165 * (1.0 - u)))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(180, 188, 200, alpha_outer), 2.4))
                p.drawEllipse(QPointF(cx, cy), rad + 1.0, rad + 1.0)
                p.setPen(QPen(QColor(255, 255, 255, alpha_inner), 1.4))
                p.drawEllipse(QPointF(cx, cy), rad, rad)

            dpr = self.devicePixelRatioF() or 1.0
            if tilt:
                p.translate(cx, cy)
                p.rotate(tilt)
                p.translate(-cx, -cy)
            pm = render_cursor_pixmap(self._design_id, self._logical_size, dpr)
            p.drawPixmap(self._pad, self._pad, pm)
            p.end()

except Exception:  # pragma: no cover - headless import safety
    AICursorOverlay = None  # type: ignore
