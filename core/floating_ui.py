"""core/floating_ui.py
FINAL APPROVED FLOATING UI — AURORA GLASS (Single Authoritative Controller)

Exact visual specification from approved reference media_1798008233070_04c718c6.png:
  - Compact horizontal floating capsule (~336 × 52 logical px, radius = h/2)
  - 110° frosted light Aurora Glass gradient:
        Left:   #E2F5FF
        Centre: #F2E7FF
        Right:  #E6FAF0
  - Crisp translucent white border + soft restrained neutral shadow
  - Layout: [Microphone toggle] [Dynamic status text] [Animated waveform] [Stop button]
  - Control surfaces: #FFFFFF (muted mic: #FADDE2 with #BD5867 crossed-out mic icon)
  - Primary waveform & icon accent: #8475BA
  - Primary text: #42465C (Segoe UI Variable Text / Segoe UI)

Expandable light Aurora Glass contextual cards appear ONLY when needed for:
  - Live transcription (TRANSCRIBING)
  - Generated text previews (WRITING)
  - Search results / contextual info (SEARCHING)
  - Automation progress (EXECUTING)
  - Action confirmations (CONFIRMATION)
  - Completion / Error / Cancellation notifications & ContextualToast stack.

Real audio amplitude drives the waveform during Listening/Speaking; idle/muted
states stop all animation timers (0 Hz). Refresh-rate-aware (e.g. 144 Hz -> ~7 ms)
only while actively animating or transitioning.
"""

from __future__ import annotations

import math
import time
from collections import deque
from enum import Enum
from typing import Callable, Deque, Dict, List, Optional, Tuple

from PyQt6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QTimer,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


# ---------------------------------------------------------------------------
# Exact Approved Aurora Glass Palette Tokens
# ---------------------------------------------------------------------------
AURORA_LEFT = QColor("#E2F5FF")
AURORA_CENTER = QColor("#F2E7FF")
AURORA_RIGHT = QColor("#E6FAF0")
CONTROL_WHITE = QColor("#FFFFFF")
ACCENT_LAVENDER = QColor("#8475BA")
ACCENT_LAVENDER_HEX = "#8475BA"
ACCENT_LAVENDER_DARK = "#6F60A6"
TEXT_PRIMARY = "#42465C"
TEXT_SECONDARY = "#676C84"
MUTED_BG = QColor("#FADDE2")
MUTED_BG_HEX = "#FADDE2"
MUTED_ICON = QColor("#BD5867")
MUTED_ICON_HEX = "#BD5867"
SUCCESS_HEX = "#2E9B6E"
ERROR_HEX = "#BD5867"

_SHADOW_PAD = 10
_CAPSULE_W = 336
_CAPSULE_H = 52
_FONT_FAMILY = "Segoe UI Variable Text"


class FloatingState(str, Enum):
    IDLE = "idle"
    READY = "ready"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    SEARCHING = "searching"
    WRITING = "writing"
    EXECUTING = "executing"
    CONFIRMATION = "confirmation"
    SPEAKING = "speaking"
    COMPLETED = "completed"
    ERROR = "error"
    CANCELLED = "cancelled"
    MUTED = "muted"


_AURORA_QSS = f"""
QLabel#AuroraStatus {{
    color: {TEXT_PRIMARY};
    font-family: "{_FONT_FAMILY}", "Segoe UI", sans-serif;
    font-size: 10pt;
    font-weight: 500;
    background: transparent;
}}
QLabel#AuroraTitle {{
    color: {TEXT_PRIMARY};
    font-family: "{_FONT_FAMILY}", "Segoe UI", sans-serif;
    font-size: 9.8pt;
    font-weight: 700;
    background: transparent;
}}
QLabel#AuroraSub {{
    color: {TEXT_SECONDARY};
    font-family: "{_FONT_FAMILY}", "Segoe UI", sans-serif;
    font-size: 8.7pt;
    background: transparent;
}}
QLabel#AuroraTranscript {{
    color: {TEXT_PRIMARY};
    font-family: "{_FONT_FAMILY}", "Segoe UI", sans-serif;
    font-size: 9.8pt;
    font-weight: 500;
    background: transparent;
}}
QLabel#AuroraBadge {{
    color: {ACCENT_LAVENDER_HEX};
    background-color: rgba(132, 117, 186, 26);
    border: 1px solid rgba(132, 117, 186, 56);
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 7.8pt;
    font-weight: 600;
}}
QFrame#AuroraInnerBox {{
    background-color: rgba(255, 255, 255, 198);
    border: 1px solid rgba(132, 117, 186, 42);
    border-radius: 12px;
}}
QLineEdit#AuroraEdit {{
    background-color: #FFFFFF;
    color: {TEXT_PRIMARY};
    border: 1px solid rgba(132, 117, 186, 65);
    border-radius: 10px;
    padding: 6px 10px;
    font-size: 9pt;
}}
QLineEdit#AuroraEdit:focus {{
    border: 1.5px solid {ACCENT_LAVENDER_HEX};
}}
QProgressBar#AuroraProgress {{
    background-color: rgba(132, 117, 186, 38);
    border: none;
    border-radius: 3px;
    max-height: 5px;
}}
QProgressBar#AuroraProgress::chunk {{
    background-color: {ACCENT_LAVENDER_HEX};
    border-radius: 3px;
}}
QPushButton#AuroraBtn {{
    background-color: #FFFFFF;
    color: {TEXT_PRIMARY};
    border: 1px solid rgba(66, 70, 92, 34);
    border-radius: 10px;
    padding: 5px 14px;
    font-size: 8.7pt;
    font-weight: 600;
}}
QPushButton#AuroraBtn:hover {{
    background-color: #F4F2FA;
    border-color: rgba(132, 117, 186, 95);
}}
QPushButton#AuroraPrimary {{
    background-color: {ACCENT_LAVENDER_HEX};
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 110);
    border-radius: 10px;
    padding: 5px 16px;
    font-size: 8.7pt;
    font-weight: 600;
}}
QPushButton#AuroraPrimary:hover {{
    background-color: {ACCENT_LAVENDER_DARK};
}}
QPushButton#AuroraIconBtn {{
    background-color: rgba(255, 255, 255, 210);
    color: {TEXT_SECONDARY};
    border: 1px solid rgba(66, 70, 92, 24);
    border-radius: 11px;
    min-width: 22px;
    max-width: 22px;
    min-height: 22px;
    max-height: 22px;
    font-size: 9.5pt;
    font-weight: 600;
    padding: 0px;
}}
QPushButton#AuroraIconBtn:hover {{
    background-color: #FFFFFF;
    color: {TEXT_PRIMARY};
}}
"""


def _detect_display_hz() -> int:
    app = QApplication.instance()
    if app is None:
        return 60
    scr = app.primaryScreen()
    if scr is None:
        return 60
    hz = float(scr.refreshRate() or 60.0)
    return max(30, min(240, int(round(hz))))


_PILL_DARK_MODE = False
DARK_SLATE_LEFT = QColor("#151A24")
DARK_SLATE_CENTER = QColor("#1B2230")
DARK_SLATE_RIGHT = QColor("#162326")
DARK_TEXT_PRIMARY = "#EDF2F7"
DARK_TEXT_SECONDARY = "#A0AEC0"


def _aurora_gradient(rect: QRectF, alpha: int = 242) -> QLinearGradient:
    """110-degree gradient: light Aurora Glass in Light mode, dark slate in Dark mode."""
    rad = math.radians(110.0)
    dx = math.sin(rad) * rect.width() * 0.55
    dy = -math.cos(rad) * rect.height() * 0.85
    cx, cy = rect.center().x(), rect.center().y()
    g = QLinearGradient(cx - dx, cy - dy, cx + dx, cy + dy)
    if _PILL_DARK_MODE:
        c0 = QColor(DARK_SLATE_LEFT); c0.setAlpha(alpha)
        c1 = QColor(DARK_SLATE_CENTER); c1.setAlpha(alpha)
        c2 = QColor(DARK_SLATE_RIGHT); c2.setAlpha(alpha)
    else:
        c0 = QColor(AURORA_LEFT); c0.setAlpha(alpha)
        c1 = QColor(AURORA_CENTER); c1.setAlpha(alpha)
        c2 = QColor(AURORA_RIGHT); c2.setAlpha(alpha)
    g.setColorAt(0.0, c0)
    g.setColorAt(0.5, c1)
    g.setColorAt(1.0, c2)
    return g


def _draw_soft_shadow(p: QPainter, rect: QRectF, radius: float, *, strength: int = 22, dy: float = 3.5) -> None:
    """Restrained neutral soft shadow (zero square DWM artifacts)."""
    for i in range(4, 0, -1):
        spread = float(i) * 1.9
        alpha = max(2, int(strength * (1.0 - (i - 1) / 4.4) ** 1.5))
        sr = rect.adjusted(-spread, -spread * 0.25 + dy * 0.5, spread, spread * 0.72 + dy * 0.65)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(38, 46, 68, alpha))
        p.drawRoundedRect(sr, radius + spread * 0.5, radius + spread * 0.5)


class _AuroraSurface(QFrame):
    """Frosted light Aurora Glass capsule or contextual card surface."""

    def __init__(self, *, is_capsule: bool = False, radius: float = 26.0, parent=None):
        super().__init__(parent)
        self._is_capsule = bool(is_capsule)
        self._radius = float(radius)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
        rad = r.height() / 2.0 if self._is_capsule else self._radius
        path = QPainterPath()
        path.addRoundedRect(r, rad, rad)
        # Soft translucent Aurora Glass gradient
        p.fillPath(path, _aurora_gradient(r, alpha=244 if self._is_capsule else 248))
        # Subtle white veil inside contextual cards for extra text clarity
        if not self._is_capsule:
            p.fillPath(path, QColor(255, 255, 255, 132))
        # Subtle top specular frosted edge
        p.setPen(QPen(QColor(255, 255, 255, 235), 1.25))
        p.drawPath(path)
        p.end()


class _MicToggleButton(QPushButton):
    """Circular 36px microphone toggle: white+lavender (unmuted) or #FADDE2+#BD5867 (muted)."""

    def __init__(self, size: int = 36, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._muted = False
        self._hovered = False
        self._sync_a11y()

    def set_muted(self, muted: bool) -> None:
        val = bool(muted)
        if val != self._muted:
            self._muted = val
            self._sync_a11y()
            self.update()

    def is_muted(self) -> bool:
        return self._muted

    def _sync_a11y(self) -> None:
        if self._muted:
            self.setToolTip("Mic muted — click to unmute")
            self.setAccessibleName("Unmute microphone")
        else:
            self.setToolTip("Mute microphone")
            self.setAccessibleName("Mute microphone")

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.8, 0.8, -0.8, -0.8)
        bg = MUTED_BG if self._muted else CONTROL_WHITE
        if self._hovered:
            bg = QColor("#F5CDD4") if self._muted else QColor("#F7F5FC")
        p.setPen(QPen(QColor(255, 255, 255, 230) if not self._muted else QColor(189, 88, 103, 55), 1.0))
        p.setBrush(bg)
        p.drawEllipse(r)

        ink = MUTED_ICON if self._muted else ACCENT_LAVENDER
        cx, cy = r.center().x(), r.center().y()
        p.setPen(QPen(ink, 1.85, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        # Clean rounded microphone capsule
        p.drawRoundedRect(QRectF(cx - 2.9, cy - 6.8, 5.8, 9.2), 2.9, 2.9)
        p.drawArc(QRectF(cx - 5.5, cy - 3.0, 11.0, 8.6), 180 * 16, 180 * 16)
        p.drawLine(QPointF(cx, cy + 5.6), QPointF(cx, cy + 7.9))
        p.drawLine(QPointF(cx - 2.8, cy + 7.9), QPointF(cx + 2.8, cy + 7.9))

        if self._muted:
            # Crisp diagonal mute slash
            p.setPen(QPen(MUTED_ICON, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx - 6.6, cy - 6.2), QPointF(cx + 6.6, cy + 6.6))
        p.end()


class _StopCircleButton(QPushButton):
    """Circular 32px white stop button with lavender rounded-square outline."""

    def __init__(self, size: int = 32, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Stop / Cancel active operation (Esc)")
        self.setAccessibleName("Stop active operation")
        self._hovered = False

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.8, 0.8, -0.8, -0.8)
        p.setPen(QPen(QColor(255, 255, 255, 230), 1.0))
        p.setBrush(QColor("#F7F5FC") if self._hovered else CONTROL_WHITE)
        p.drawEllipse(r)

        cx, cy = r.center().x(), r.center().y()
        p.setPen(QPen(ACCENT_LAVENDER, 1.85, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(cx - 4.4, cy - 4.4, 8.8, 8.8), 2.1, 2.1)
        p.end()


class _AuroraWaveform(QWidget):
    """11 crisp vertical rounded-cap lavender (#8475BA) waveform bars matching Aurora Glass ref."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(68, 22)
        self._levels: Deque[float] = deque([0.05] * 11, maxlen=11)
        self._phase: float = 0.0
        self._mode: str = "stationary"  # "stationary" | "audio" | "pulse"

    def push_level(self, level: float) -> None:
        val = max(0.05, min(1.0, float(level)))
        self._levels.append(val)
        self.update()

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        if mode in ("stationary", "muted"):
            self._levels = deque([0.05] * 11, maxlen=11)
        self.update()

    def set_thinking(self, active: bool) -> None:
        self.set_mode("pulse" if active else "stationary")

    def advance(self, dt: float) -> None:
        self._phase = (self._phase + dt * 4.6) % math.tau
        if self._mode == "pulse":
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        vals = list(self._levels)
        n = len(vals)
        mid = (n - 1) / 2.0
        cy = self.height() / 2.0
        step = (self.width() - 8.0) / max(1, n - 1)
        for i, v in enumerate(vals):
            dist = abs(i - mid) / max(1.0, mid)
            env = 1.0 - 0.56 * dist
            if self._mode == "pulse":
                wave = 0.5 + 0.5 * math.sin(self._phase - i * 0.55)
                amp = 1.3 + 4.8 * wave * env
                col = QColor(ACCENT_LAVENDER)
                col.setAlpha(125 + int(125 * wave))
            elif self._mode == "audio":
                amp = 1.25 if v <= 0.08 else max(1.6, 8.6 * v * env)
                col = QColor(ACCENT_LAVENDER)
                col.setAlpha(245 if v > 0.08 else 160)
            else:
                # Restrained stationary dots for Ready / Mic muted
                amp = 1.25 + (1.2 if dist < 0.35 else 0.0)
                col = QColor(MUTED_ICON if self._mode == "muted" else ACCENT_LAVENDER)
                col.setAlpha(115)
            p.setPen(QPen(col, 2.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            x = 4.0 + i * step
            p.drawLine(QPointF(x, cy - amp), QPointF(x, cy + amp))
        p.end()


class _StatusBadge(QWidget):
    """Compact vector badge for contextual Aurora Glass cards."""

    def __init__(self, size: int = 26, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._kind = "sparkle"
        self._bg = QColor(ACCENT_LAVENDER_HEX)

    def configure(self, kind: str, bg_hex: str) -> None:
        self._kind = str(kind or "sparkle")
        self._bg = QColor(bg_hex)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._bg)
        p.drawEllipse(r)
        cx, cy = r.center().x(), r.center().y()
        u = r.width() / 24.0
        p.setPen(QPen(QColor("#FFFFFF"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        k = self._kind
        if k == "check":
            p.drawLine(QPointF(cx - 4.5 * u, cy + 0.5 * u), QPointF(cx - 1.2 * u, cy + 3.8 * u))
            p.drawLine(QPointF(cx - 1.2 * u, cy + 3.8 * u), QPointF(cx + 4.8 * u, cy - 3.6 * u))
        elif k == "alert":
            p.drawLine(QPointF(cx, cy - 4.8 * u), QPointF(cx, cy + 1.2 * u))
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor("#FFFFFF"))
            p.drawEllipse(QPointF(cx, cy + 4.5 * u), 1.3 * u, 1.3 * u)
        elif k == "phone":
            path = QPainterPath()
            path.moveTo(cx - 4.2 * u, cy - 3.8 * u)
            path.cubicTo(cx - 5.0 * u, cy + 1.5 * u, cx - 1.2 * u, cy + 5.2 * u, cx + 4.2 * u, cy + 4.2 * u)
            p.drawPath(path)
        elif k == "pen":
            p.drawLine(QPointF(cx - 4.2 * u, cy + 4.2 * u), QPointF(cx + 4.0 * u, cy - 4.0 * u))
        elif k == "search":
            p.drawEllipse(QPointF(cx - 1.0 * u, cy - 1.0 * u), 3.6 * u, 3.6 * u)
            p.drawLine(QPointF(cx + 1.8 * u, cy + 1.8 * u), QPointF(cx + 4.8 * u, cy + 4.8 * u))
        elif k == "pause":
            p.drawLine(QPointF(cx - 2.4 * u, cy - 3.8 * u), QPointF(cx - 2.4 * u, cy + 3.8 * u))
            p.drawLine(QPointF(cx + 2.4 * u, cy - 3.8 * u), QPointF(cx + 2.4 * u, cy + 3.8 * u))
        elif k == "bolt":
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor("#FFFFFF"))
            p.drawPolygon(QPolygonF([
                QPointF(cx + 1.0 * u, cy - 5.8 * u), QPointF(cx - 4.0 * u, cy + 0.6 * u),
                QPointF(cx - 0.3 * u, cy + 0.6 * u), QPointF(cx - 1.2 * u, cy + 5.8 * u),
                QPointF(cx + 4.0 * u, cy - 0.6 * u), QPointF(cx + 0.3 * u, cy - 0.6 * u),
            ]))
        else:
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor("#FFFFFF"))
            p.drawEllipse(QPointF(cx, cy), 3.0 * u, 3.0 * u)
        p.end()


class _StepperRow(QWidget):
    """Minimal lavender stepper for multi-step execution progress."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(24)
        self._steps: List[str] = ["Open", "Verify", "Execute"]
        self._active_idx: int = 1

    def set_steps(self, steps: List[str], active_idx: int) -> None:
        self._steps = list(steps or ["Prepare", "Execute", "Verify"])[:4]
        self._active_idx = max(0, min(len(self._steps), int(active_idx)))
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        n = len(self._steps)
        if n == 0:
            p.end(); return
        cy = self.height() / 2.0
        col_w = self.width() / n
        f = p.font(); f.setPointSize(8); p.setFont(f)
        for i, label in enumerate(self._steps):
            x = i * col_w + 6.0
            done = i < self._active_idx
            curr = i == self._active_idx
            if done:
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(SUCCESS_HEX))
                p.drawEllipse(QPointF(x + 7, cy), 6.5, 6.5)
            elif curr:
                p.setPen(QPen(ACCENT_LAVENDER, 1.5)); p.setBrush(QColor(132, 117, 186, 48))
                p.drawEllipse(QPointF(x + 7, cy), 7.0, 7.0)
            else:
                p.setPen(QPen(QColor(103, 108, 132, 95), 1.2)); p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(x + 7, cy), 6.2, 6.2)
            p.setPen(QColor(TEXT_PRIMARY if (done or curr) else TEXT_SECONDARY))
            p.drawText(QRectF(x + 18, cy - 9, col_w - 22, 18), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
        p.end()


# ---------------------------------------------------------------------------
# Unified Aurora Glass Floating Controller (Single Authoritative Surface)
# ---------------------------------------------------------------------------
class FloatingVoicePill(QWidget):
    """Final approved Aurora Glass horizontal capsule + expandable light contextual card."""

    cancel_requested = pyqtSignal()
    pause_requested = pyqtSignal()
    mute_toggle_requested = pyqtSignal()
    confirm_requested = pyqtSignal(str)
    submit_requested = pyqtSignal(str)
    retry_requested = pyqtSignal()
    open_dashboard_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state: FloatingState = FloatingState.IDLE
        self._muted: bool = False
        self._reduced_motion: bool = False
        self._display_hz: int = _detect_display_hz()
        self._on_confirm: Optional[Callable[[str], None]] = None
        self._on_cancel: Optional[Callable[[], None]] = None
        self._last_tick_ts: float = 0.0
        self._drag_origin: Optional[QPointF] = None
        self._user_pos: Optional[Tuple[int, int]] = None

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(_SHADOW_PAD, 6, _SHADOW_PAD, _SHADOW_PAD)
        outer.setSpacing(8)
        outer.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        # ---- Primary Compact Aurora Glass Capsule (336 × 52) ----
        self.capsule = _AuroraSurface(is_capsule=True, radius=_CAPSULE_H / 2.0, parent=self)
        self.capsule.setStyleSheet(_AURORA_QSS)
        self.capsule.setFixedSize(_CAPSULE_W, _CAPSULE_H)
        cap_lay = QHBoxLayout(self.capsule)
        cap_lay.setContentsMargins(8, 0, 9, 0)
        cap_lay.setSpacing(10)

        self.mic_btn = _MicToggleButton(36, self.capsule)
        self.mic_btn.clicked.connect(lambda: self.mute_toggle_requested.emit())
        cap_lay.addWidget(self.mic_btn)

        self.status_lbl = QLabel("Ready")
        self.status_lbl.setObjectName("AuroraStatus")
        self.status_lbl.setTextFormat(Qt.TextFormat.PlainText)
        cap_lay.addWidget(self.status_lbl, 1)

        self.wave = _AuroraWaveform(self.capsule)
        cap_lay.addWidget(self.wave)

        self.stop_btn = _StopCircleButton(32, self.capsule)
        self.stop_btn.clicked.connect(self._handle_cancel)
        cap_lay.addWidget(self.stop_btn)
        outer.addWidget(self.capsule, 0, Qt.AlignmentFlag.AlignHCenter)

        # ---- Expandable Light Aurora Glass Contextual Card (hidden unless needed) ----
        self.card = _AuroraSurface(is_capsule=False, radius=18.0, parent=self)
        self.card.setStyleSheet(_AURORA_QSS)
        self.card.setFixedWidth(_CAPSULE_W + 24)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        self.badge_icon = _StatusBadge(24, self.card)
        hdr.addWidget(self.badge_icon)

        t_col = QVBoxLayout()
        t_col.setSpacing(1)
        self.title_lbl = QLabel("")
        self.title_lbl.setObjectName("AuroraTitle")
        self.title_lbl.setTextFormat(Qt.TextFormat.PlainText)
        t_col.addWidget(self.title_lbl)

        self.sub_inline_lbl = QLabel("")
        self.sub_inline_lbl.setObjectName("AuroraSub")
        self.sub_inline_lbl.setWordWrap(True)
        self.sub_inline_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.sub_inline_lbl.hide()
        t_col.addWidget(self.sub_inline_lbl)
        hdr.addLayout(t_col, 1)

        self.target_badge = QLabel("")
        self.target_badge.setObjectName("AuroraBadge")
        self.target_badge.hide()
        hdr.addWidget(self.target_badge)

        self.close_btn = QPushButton("×")
        self.close_btn.setObjectName("AuroraIconBtn")
        self.close_btn.setToolTip("Close / Cancel")
        self.close_btn.clicked.connect(self._handle_cancel)
        hdr.addWidget(self.close_btn)
        lay.addLayout(hdr)

        self.progress = QProgressBar()
        self.progress.setObjectName("AuroraProgress")
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 100)
        self.progress.hide()
        lay.addWidget(self.progress)

        self.inner_box = QFrame()
        self.inner_box.setObjectName("AuroraInnerBox")
        ib_lay = QVBoxLayout(self.inner_box)
        ib_lay.setContentsMargins(10, 8, 10, 8)
        ib_lay.setSpacing(4)
        self.sub_lbl = QLabel("")
        self.sub_lbl.setObjectName("AuroraSub")
        self.sub_lbl.setWordWrap(True)
        self.sub_lbl.setTextFormat(Qt.TextFormat.PlainText)
        ib_lay.addWidget(self.sub_lbl)
        self.inner_box.hide()
        lay.addWidget(self.inner_box)

        self.transcript_lbl = QLabel("")
        self.transcript_lbl.setObjectName("AuroraTranscript")
        self.transcript_lbl.setWordWrap(True)
        self.transcript_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.transcript_lbl.hide()
        lay.addWidget(self.transcript_lbl)

        self.stepper = _StepperRow(self.card)
        self.stepper.hide()
        lay.addWidget(self.stepper)

        self.param_edit = QLineEdit()
        self.param_edit.setObjectName("AuroraEdit")
        self.param_edit.returnPressed.connect(self._handle_confirm)
        self.param_edit.hide()
        lay.addWidget(self.param_edit)

        self.action_row_widget = QWidget(self.card)
        self.action_row = QHBoxLayout(self.action_row_widget)
        self.action_row.setContentsMargins(0, 2, 0, 0)
        self.action_row.setSpacing(8)
        self.action_row.addStretch(1)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("AuroraBtn")
        self.cancel_btn.setMinimumHeight(34)
        self.cancel_btn.clicked.connect(self._handle_cancel)
        self.confirm_btn = QPushButton("Confirm")
        self.confirm_btn.setObjectName("AuroraPrimary")
        self.confirm_btn.setMinimumHeight(34)
        self.confirm_btn.clicked.connect(self._handle_confirm)
        self.retry_btn = QPushButton("Try Again")
        self.retry_btn.setObjectName("AuroraPrimary")
        self.retry_btn.setMinimumHeight(34)
        self.retry_btn.clicked.connect(lambda: self.retry_requested.emit())
        self.view_btn = QPushButton("View")
        self.view_btn.setObjectName("AuroraPrimary")
        self.view_btn.setMinimumHeight(32)
        self.view_btn.clicked.connect(lambda: self.open_dashboard_requested.emit())
        self.action_row.addWidget(self.cancel_btn)
        self.action_row.addWidget(self.confirm_btn)
        self.action_row.addWidget(self.retry_btn)
        self.action_row.addWidget(self.view_btn)
        lay.addWidget(self.action_row_widget)
        self.action_row_widget.hide()

        outer.addWidget(self.card, 0, Qt.AlignmentFlag.AlignHCenter)
        self.card.hide()

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(max(6, int(round(1000.0 / self._display_hz))))
        self._anim_timer.timeout.connect(self._on_anim_tick)

        self._auto_collapse = QTimer(self)
        self._auto_collapse.setSingleShot(True)
        self._auto_collapse.timeout.connect(self._collapse_to_standby)

        self.setMinimumWidth(_CAPSULE_W + 2 * _SHADOW_PAD)
        self.adjustSize()
        self.hide()

    # ------------------------------------------------------------------
    # Soft neutral shadow + gentle drag support
    # ------------------------------------------------------------------
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self.capsule.isVisible():
            _draw_soft_shadow(p, QRectF(self.capsule.geometry()), _CAPSULE_H / 2.0, strength=24, dy=4.0)
        if self.card.isVisible():
            _draw_soft_shadow(p, QRectF(self.card.geometry()), 18.0, strength=22, dy=4.0)
        p.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition() - QPointF(self.pos())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_origin is not None:
            pt = (event.globalPosition() - self._drag_origin).toPoint()
            self.move(pt)
            self._user_pos = (pt.x(), pt.y())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_origin = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._handle_cancel()
            event.accept()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def current_state(self) -> FloatingState:
        return self._state

    def is_animating(self) -> bool:
        return self._anim_timer.isActive()

    def is_muted(self) -> bool:
        return self._muted

    def display_refresh_hz(self) -> int:
        return self._display_hz

    def set_display_refresh_rate(self, hz: int) -> None:
        self._display_hz = max(30, min(240, int(hz)))
        self._anim_timer.setInterval(max(6, int(round(1000.0 / self._display_hz))))

    def set_reduced_motion(self, reduced: bool) -> None:
        self._reduced_motion = bool(reduced)
        if self._reduced_motion:
            self._anim_timer.stop()

    def set_dark_mode(self, enabled: bool) -> None:
        """Switch floating pill between Light Aurora Glass v4 and Dark Slate theme."""
        global _PILL_DARK_MODE
        self._dark_mode = bool(enabled)
        _PILL_DARK_MODE = self._dark_mode
        fg = DARK_TEXT_PRIMARY if self._dark_mode else TEXT_PRIMARY
        sub = DARK_TEXT_SECONDARY if self._dark_mode else TEXT_SECONDARY
        for lbl_attr, col in (
            ("status_lbl", fg),
            ("title_lbl", fg),
            ("sub_inline_lbl", sub),
            ("sub_lbl", sub),
        ):
            lbl = getattr(self, lbl_attr, None)
            if lbl is not None:
                lbl.setStyleSheet(f"color: {col}; background: transparent;")
        self.capsule.update()
        self.card.update()
        self.update()

    def is_dark_mode(self) -> bool:
        return bool(getattr(self, "_dark_mode", False))

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        self.mic_btn.set_muted(self._muted)
        if self._muted:
            self._anim_timer.stop()
            self.wave.set_mode("muted")
            if self._state in (FloatingState.READY, FloatingState.LISTENING, FloatingState.TRANSCRIBING):
                self._state = FloatingState.MUTED
                self.status_lbl.setText("Mic muted")
                self.card.hide()
                self.adjustSize()
        else:
            if self._state == FloatingState.MUTED:
                self.set_state(FloatingState.READY)

    def push_audio_level(self, level: float) -> None:
        if self._muted and self._state != FloatingState.SPEAKING:
            return
        if self._state in (FloatingState.LISTENING, FloatingState.SPEAKING):
            self.wave.push_level(level)

    def _on_anim_tick(self) -> None:
        now = time.perf_counter()
        dt = min(0.05, max(0.004, now - self._last_tick_ts)) if self._last_tick_ts else (1.0 / self._display_hz)
        self._last_tick_ts = now
        if self._state in (FloatingState.THINKING, FloatingState.SEARCHING, FloatingState.EXECUTING):
            self.wave.advance(dt)
        else:
            self._anim_timer.stop()

    def _set_action_buttons(
        self,
        *,
        confirm: bool,
        cancel: bool,
        retry: bool,
        view: bool = False,
        split_full: bool = False,
    ) -> None:
        self.confirm_btn.setVisible(confirm)
        self.cancel_btn.setVisible(cancel)
        self.retry_btn.setVisible(retry)
        self.view_btn.setVisible(view)
        self.action_row_widget.setVisible(any((confirm, cancel, retry, view)))
        if split_full:
            self.action_row.setStretch(0, 0)
            self.action_row.setStretchFactor(self.cancel_btn, 1)
            self.action_row.setStretchFactor(self.confirm_btn, 1)
        else:
            self.action_row.setStretch(0, 1)
            self.action_row.setStretchFactor(self.cancel_btn, 0)
            self.action_row.setStretchFactor(self.confirm_btn, 0)

    def _position_capsule(self) -> None:
        app = QApplication.instance()
        screen = app.primaryScreen() if app is not None else None
        if screen is None:
            return
        geo = screen.availableGeometry()
        if self._user_pos is not None:
            ux, uy = self._user_pos
            x = max(geo.x(), min(geo.right() - self.width(), ux))
            y = max(geo.y(), min(geo.bottom() - self.height(), uy))
            self.move(x, y)
            return
        x = geo.x() + (geo.width() - self.width()) // 2
        y = geo.y() + 18
        self.move(x, y)

    def _collapse_to_standby(self) -> None:
        self.set_state(FloatingState.MUTED if self._muted else FloatingState.IDLE)

    def _animate_show(self, duration_ms: int = 180) -> None:
        self._fade_anim.stop()
        if not self._reduced_motion and not self.isVisible():
            self.setWindowOpacity(0.88)
            self.show()
            self._fade_anim.setDuration(duration_ms)
            self._fade_anim.setStartValue(0.88)
            self._fade_anim.setEndValue(1.0)
            self._fade_anim.start()
        else:
            self.setWindowOpacity(1.0)
            self.show()

    def set_state(
        self,
        state: FloatingState | str,
        *,
        title: str = "",
        detail: str = "",
        target_app: str = "",
        editable_text: Optional[str] = None,
        progress: Optional[int] = None,
        steps: Optional[List[str]] = None,
        active_step: int = 1,
        confirm_label: str = "Confirm",
        on_confirm: Optional[Callable[[str], None]] = None,
        on_cancel: Optional[Callable[[], None]] = None,
        auto_collapse_ms: Optional[int] = None,
    ) -> None:
        st = state if isinstance(state, FloatingState) else FloatingState(str(state).lower())
        # Never show Listening while the microphone is muted!
        if self._muted and st == FloatingState.LISTENING:
            st = FloatingState.MUTED
        self._state = st
        self._on_confirm = on_confirm
        self._on_cancel = on_cancel
        self._auto_collapse.stop()
        self._anim_timer.stop()
        self._last_tick_ts = 0.0

        # Reset contextual card widgets
        self.card.hide()
        self.inner_box.hide()
        self.transcript_lbl.hide()
        self.stepper.hide()
        self.progress.hide()
        self.param_edit.hide()
        self.sub_inline_lbl.hide()
        self.target_badge.hide()
        self._set_action_buttons(confirm=False, cancel=False, retry=False, view=False)

        if st == FloatingState.IDLE:
            self.wave.set_mode("stationary")
            self.status_lbl.setText("Ready")
            self._fade_anim.stop()
            self.hide()
            return

        if target_app:
            self.target_badge.setText(target_app)
            self.target_badge.show()
        self.confirm_btn.setText(confirm_label or "Confirm")

        if st == FloatingState.READY:
            self.status_lbl.setText(title or "Ready")
            self.wave.set_mode("stationary")
        elif st == FloatingState.MUTED:
            self.status_lbl.setText(title or "Mic muted")
            self.wave.set_mode("muted")
        elif st == FloatingState.LISTENING:
            self.status_lbl.setText(title or "Listening...")
            self.wave.set_mode("audio")
            if detail:
                self.transcript_lbl.setText(detail)
                self.transcript_lbl.show()
                self.title_lbl.setText("Live speech")
                self.badge_icon.configure("dot", ACCENT_LAVENDER_HEX)
                self.card.show()
            # Zero idle animation loop while quiet — updates strictly on push_audio_level
        elif st == FloatingState.SPEAKING:
            self.status_lbl.setText(title or "Speaking...")
            self.wave.set_mode("audio")
        elif st == FloatingState.THINKING:
            self.status_lbl.setText(title or "Thinking...")
            self.wave.set_mode("pulse")
            if not self._reduced_motion:
                self._last_tick_ts = time.perf_counter()
                self._anim_timer.start()
        elif st == FloatingState.SEARCHING:
            self.status_lbl.setText(title or "Searching...")
            self.wave.set_mode("pulse")
            if detail:
                self.badge_icon.configure("search", ACCENT_LAVENDER_HEX)
                self.title_lbl.setText(title or "Searching...")
                self.sub_inline_lbl.setText(detail)
                self.sub_inline_lbl.show()
                self.card.show()
            if not self._reduced_motion:
                self._last_tick_ts = time.perf_counter()
                self._anim_timer.start()
        elif st == FloatingState.TRANSCRIBING:
            self.status_lbl.setText("Transcribing...")
            self.wave.set_mode("audio")
            self.badge_icon.configure("pen", ACCENT_LAVENDER_HEX)
            self.title_lbl.setText(title or "Transcribing...")
            if detail:
                self.transcript_lbl.setText(detail)
                self.transcript_lbl.show()
            self._set_action_buttons(confirm=False, cancel=True, retry=False)
            self.card.show()
        elif st == FloatingState.WRITING:
            self.status_lbl.setText(title or "Preparing text...")
            self.wave.set_mode("pulse")
            self.badge_icon.configure("pen", ACCENT_LAVENDER_HEX)
            self.title_lbl.setText(title or "Writing...")
            if progress is not None:
                self.progress.setRange(0, 100)
                self.progress.setValue(max(0, min(100, int(progress))))
            else:
                self.progress.setRange(0, 0)  # honest indeterminate
            self.progress.show()
            if detail:
                self.sub_lbl.setText(detail)
                self.inner_box.show()
            if editable_text is not None:
                self.param_edit.setText(editable_text)
                self.param_edit.show()
            self.confirm_btn.setText(confirm_label if confirm_label != "Confirm" else "Insert")
            self._set_action_buttons(confirm=bool(on_confirm), cancel=True, retry=False)
            self.card.show()
        elif st == FloatingState.EXECUTING:
            self.status_lbl.setText(title or "Executing...")
            self.wave.set_mode("pulse")
            if detail or steps or progress is not None:
                self.badge_icon.configure("bolt", ACCENT_LAVENDER_HEX)
                self.title_lbl.setText(title or "Executing...")
                if detail:
                    self.sub_inline_lbl.setText(detail)
                    self.sub_inline_lbl.show()
                if steps:
                    self.stepper.set_steps(steps, active_step)
                    self.stepper.show()
                elif progress is not None:
                    self.progress.setRange(0, 100)
                    self.progress.setValue(max(0, min(100, int(progress))))
                    self.progress.show()
                self._set_action_buttons(confirm=False, cancel=True, retry=False)
                self.card.show()
            if not self._reduced_motion:
                self._last_tick_ts = time.perf_counter()
                self._anim_timer.start()
        elif st == FloatingState.CONFIRMATION:
            self.status_lbl.setText("Confirm action")
            self.wave.set_mode("stationary")
            is_call = "call" in (title + " " + detail).lower()
            self.badge_icon.configure("phone" if is_call else "alert", ACCENT_LAVENDER_HEX)
            self.title_lbl.setText(title or "Confirm action")
            if detail:
                self.sub_lbl.setText(detail)
                self.inner_box.show()
            if editable_text is not None:
                self.param_edit.setText(editable_text)
                self.param_edit.show()
            self.confirm_btn.setText(confirm_label or "Confirm")
            self._set_action_buttons(confirm=True, cancel=True, retry=False, split_full=True)
            self.card.show()
        elif st == FloatingState.COMPLETED:
            self.status_lbl.setText(title or "Completed")
            self.wave.set_mode("stationary")
            if detail:
                self.badge_icon.configure("check", SUCCESS_HEX)
                self.title_lbl.setText(title or "Completed")
                self.sub_inline_lbl.setText(detail)
                self.sub_inline_lbl.show()
                self._set_action_buttons(confirm=False, cancel=False, retry=False, view=True)
                self.card.show()
            self._auto_collapse.start(int(auto_collapse_ms or 2800))
        elif st == FloatingState.ERROR:
            self.status_lbl.setText(title or "Failed")
            self.wave.set_mode("muted")
            self.badge_icon.configure("alert", ERROR_HEX)
            self.title_lbl.setText(title or "Action failed")
            if detail:
                self.sub_inline_lbl.setText(detail)
                self.sub_inline_lbl.show()
            self._set_action_buttons(confirm=False, cancel=True, retry=True)
            self.card.show()
        elif st == FloatingState.CANCELLED:
            self.status_lbl.setText(title or "Cancelled")
            self.wave.set_mode("stationary")
            if detail:
                self.badge_icon.configure("pause", TEXT_SECONDARY)
                self.title_lbl.setText(title or "Cancelled")
                self.sub_inline_lbl.setText(detail)
                self.sub_inline_lbl.show()
                self.card.show()
            self._auto_collapse.start(int(auto_collapse_ms or 2000))

        self.setMinimumWidth((_CAPSULE_W + 24 if self.card.isVisible() else _CAPSULE_W) + 2 * _SHADOW_PAD)
        self.setMaximumWidth((_CAPSULE_W + 24 if self.card.isVisible() else _CAPSULE_W) + 2 * _SHADOW_PAD)
        self.adjustSize()
        self._position_capsule()
        self._animate_show(180)

    def _handle_confirm(self) -> None:
        val = self.param_edit.text() if self.param_edit.isVisible() else ""
        cb = self._on_confirm
        self._on_confirm = None
        self.confirm_requested.emit(val)
        self.submit_requested.emit(val)
        if cb is not None:
            cb(val)

    def _handle_cancel(self) -> None:
        cb = self._on_cancel
        self._on_cancel = None
        self.cancel_requested.emit()
        if cb is not None:
            cb()
        self.set_state(FloatingState.IDLE)


# ---------------------------------------------------------------------------
# Contextual Light Aurora Glass Notification Toast Stack
# ---------------------------------------------------------------------------
_CAT_STYLE: Dict[str, Tuple[str, str]] = {
    "listening": ("dot", ACCENT_LAVENDER_HEX),
    "writing": ("pen", ACCENT_LAVENDER_HEX),
    "searching": ("search", ACCENT_LAVENDER_HEX),
    "executing": ("bolt", ACCENT_LAVENDER_HEX),
    "confirmation": ("alert", ACCENT_LAVENDER_HEX),
    "completed": ("check", SUCCESS_HEX),
    "failed": ("alert", ERROR_HEX),
    "cancelled": ("pause", TEXT_SECONDARY),
}


class ContextualToast(QWidget):
    """Non-intrusive light Aurora Glass contextual toast (zero square corners)."""

    dismissed = pyqtSignal(object)

    def __init__(self, category: str, text: str, *, auto_hide_ms: int = 3200, parent=None):
        super().__init__(parent)
        self.category = (category or "executing").lower()
        self.text_value = str(text or "").strip()

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 8)
        self._card = _AuroraSurface(is_capsule=False, radius=16.0, parent=self)
        outer.addWidget(self._card)
        lay = QHBoxLayout(self._card)
        lay.setContentsMargins(12, 9, 10, 9)
        lay.setSpacing(9)

        glyph, bg_hex = _CAT_STYLE.get(self.category, _CAT_STYLE["executing"])
        badge = _StatusBadge(24, self._card)
        badge.configure(glyph, bg_hex)
        lay.addWidget(badge)

        lbl = QLabel(self.text_value)
        lbl.setStyleSheet(f"color:{TEXT_PRIMARY}; font-size:9pt; font-weight:600; background:transparent; border:none;")
        lbl.setTextFormat(Qt.TextFormat.PlainText)
        lbl.setWordWrap(True)
        lay.addWidget(lbl, 1)

        close_b = QPushButton("×")
        close_b.setStyleSheet(
            f"QPushButton {{ background:transparent; color:{TEXT_SECONDARY}; border:none; border-radius:10px; font-size:10pt; padding:0px; }}"
            f"QPushButton:hover {{ color:{TEXT_PRIMARY}; background:rgba(132,117,186,28); }}"
        )
        close_b.setFixedSize(20, 20)
        close_b.clicked.connect(self.dismiss)
        lay.addWidget(close_b)

        self.setFixedWidth(332)
        self.adjustSize()

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.dismiss)
        if auto_hide_ms > 0:
            self._hide_timer.start(int(auto_hide_ms))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        _draw_soft_shadow(p, QRectF(self._card.geometry()), 16.0, strength=22, dy=3.5)
        p.end()

    def dismiss(self) -> None:
        self._hide_timer.stop()
        self.hide()
        self.dismissed.emit(self)


class ContextualNotificationManager:
    """Deduplicating, bounded (max 2 visible) light Aurora Glass toast stack."""

    MAX_VISIBLE = 2

    def __init__(self, parent=None):
        self._parent = parent
        self._toasts: List[ContextualToast] = []
        self._last_key: str = ""
        self._last_ts: float = 0.0

    def active_count(self) -> int:
        return len(self._toasts)

    def push(self, category: str, text: str, *, auto_hide_ms: int = 3200) -> Optional[ContextualToast]:
        clean = str(text or "").strip()
        if not clean:
            return None
        key = f"{category.lower()}::{clean.casefold()}"
        now = time.monotonic()
        if key == self._last_key and (now - self._last_ts) < 2.0:
            return None
        self._last_key = key
        self._last_ts = now

        while len(self._toasts) >= self.MAX_VISIBLE:
            oldest = self._toasts.pop(0)
            oldest.dismiss()
            oldest.deleteLater()

        toast = ContextualToast(category, clean, auto_hide_ms=auto_hide_ms, parent=self._parent)
        toast.dismissed.connect(self._on_dismissed)
        self._toasts.append(toast)
        self._reposition()
        toast.show()
        return toast

    def clear_all(self) -> None:
        for t in list(self._toasts):
            t.dismiss()
            t.deleteLater()
        self._toasts.clear()

    def _on_dismissed(self, toast) -> None:
        if toast in self._toasts:
            self._toasts.remove(toast)
        toast.deleteLater()
        self._reposition()

    def _reposition(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        y = geo.bottom() - 18
        for toast in reversed(self._toasts):
            x = geo.right() - toast.width() - 16
            y -= toast.height()
            toast.move(x, y)
            y -= 6
