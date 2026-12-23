"""core/floating_ui.py
Unified Premium Floating UI Controller for J.A.R.V.I.S.

Combines three approved visual styles in one authoritative, zero-duplication overlay:
  1. VoiceOS minimal near-black notch (#101012) — anchored flat at top-center with
     concave sweeping ear curves, rounded lower corners, crisp monochrome active-app
     icon, and centered white/grey rounded vertical bars driven by real mic amplitude.
     No permanent text, mic button, or pause/close chrome (controls reveal on hover).
  2. Classic macOS Siri expanded listening panel — translucent dark charcoal rounded
     glass rectangle, small circular grey × close button upper-left, centered crisp
     white "Go ahead, I'm listening...", and a thin horizontal flowing multicolour
     fluid/ribbon waveform driven strictly by real microphone amplitude.
  3. Deep translucent blue contextual action cards (#24466C primary, #355B82 secondary,
     #F5F7FA primary text, #BCCDDD secondary text, #34A873 success/send accent with
     crisp white paper-plane send icon) for Transcribing, Writing, Executing,
     Confirmation, Completed, Error, Cancelled, and compact ContextualToast stack.

All surfaces render via antialiased QPainter over WA_TranslucentBackground with
soft layered shadows so Windows 11 DWM never produces square corner artifacts.
Animation ticks use the real display refresh rate (e.g. 144 Hz -> ~7 ms) strictly
during active transitions or live audio, dropping to 0 Hz when idle or quiet.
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
    QRadialGradient,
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
# Color Tokens (matched to approved reference media_1798002420709_893dde4d.jpg)
# ---------------------------------------------------------------------------
NOTCH_BG = QColor("#101012")
SIRI_BG_TOP = QColor(39, 46, 56, 224)
SIRI_BG_BOT = QColor(28, 34, 43, 232)
BLUE_PRIMARY_TOP = QColor(36, 70, 108, 226)     # #24466C translucent glass
BLUE_PRIMARY_BOT = QColor(27, 55, 89, 234)
BLUE_SECONDARY = "rgba(53, 91, 130, 185)"       # #355B82 inset / composer
BLUE_SECONDARY_HOVER = "rgba(67, 110, 154, 215)"
TEXT_PRIMARY = "#F5F7FA"
TEXT_SECONDARY = "#BCCDDD"
SUCCESS_GREEN = "#34A873"
SUCCESS_GREEN_HOVER = "#2D9465"
ERROR_CORAL = "#DC524A"

_SHADOW_PAD = 12  # soft outer shadow margin so rounded edges never clip


class FloatingState(str, Enum):
    IDLE = "idle"
    COMPACT_LISTENING = "compact_listening"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    WRITING = "writing"
    EXECUTING = "executing"
    CONFIRMATION = "confirmation"
    COMPLETED = "completed"
    ERROR = "error"
    CANCELLED = "cancelled"


_BLUE_CARD_QSS = f"""
QLabel#FloatTitle {{
    color: {TEXT_PRIMARY};
    font-size: 9.8pt;
    font-weight: 700;
    background: transparent;
}}
QLabel#FloatSiriTitle {{
    color: {TEXT_PRIMARY};
    font-size: 12.2pt;
    font-weight: 500;
    background: transparent;
}}
QLabel#FloatSub {{
    color: {TEXT_SECONDARY};
    font-size: 8.6pt;
    background: transparent;
}}
QLabel#FloatTranscript {{
    color: {TEXT_PRIMARY};
    font-size: 10.1pt;
    font-weight: 500;
    background: transparent;
}}
QLabel#FloatMeta {{
    color: {TEXT_SECONDARY};
    font-size: 8.0pt;
    background: transparent;
}}
QLabel#FloatChip {{
    color: {TEXT_PRIMARY};
    background-color: {BLUE_SECONDARY};
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 7px;
    padding: 2px 7px;
    font-size: 7.7pt;
    font-weight: 600;
}}
QLabel#FloatBadge {{
    color: {TEXT_PRIMARY};
    background-color: {BLUE_SECONDARY};
    border: 1px solid rgba(255, 255, 255, 0.18);
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 7.8pt;
    font-weight: 600;
}}
QFrame#FloatInnerBox {{
    background-color: rgba(18, 37, 60, 115);
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 12px;
}}
QFrame#FloatComposerRow {{
    background-color: {BLUE_SECONDARY};
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 11px;
}}
QLineEdit#FloatEdit {{
    background: transparent;
    color: {TEXT_PRIMARY};
    border: none;
    padding: 5px 8px;
    font-size: 9.0pt;
}}
QLineEdit#FloatEdit::placeholder {{
    color: {TEXT_SECONDARY};
}}
QProgressBar#FloatProgress {{
    background-color: rgba(255, 255, 255, 0.14);
    border: none;
    border-radius: 3px;
    max-height: 5px;
}}
QProgressBar#FloatProgress::chunk {{
    background-color: {SUCCESS_GREEN};
    border-radius: 3px;
}}
QPushButton#FloatBtn {{
    background-color: {BLUE_SECONDARY};
    color: {TEXT_PRIMARY};
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 10px;
    padding: 5px 14px;
    font-size: 8.7pt;
    font-weight: 600;
}}
QPushButton#FloatBtn:hover {{
    background-color: {BLUE_SECONDARY_HOVER};
}}
QPushButton#FloatPrimary {{
    background-color: {SUCCESS_GREEN};
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 0.22);
    border-radius: 10px;
    padding: 5px 16px;
    font-size: 8.7pt;
    font-weight: 600;
}}
QPushButton#FloatPrimary:hover {{
    background-color: {SUCCESS_GREEN_HOVER};
}}
QPushButton#FloatIconBtn {{
    background-color: rgba(255, 255, 255, 0.12);
    color: {TEXT_PRIMARY};
    border: none;
    border-radius: 11px;
    min-width: 22px;
    max-width: 22px;
    min-height: 22px;
    max-height: 22px;
    font-size: 9.5pt;
    font-weight: 600;
    padding: 0px;
}}
QPushButton#FloatIconBtn:hover {{
    background-color: rgba(255, 255, 255, 0.24);
    color: #FFFFFF;
}}
"""


def _detect_display_hz() -> int:
    """Return actual monitor refresh rate clamped safely to 30..240 Hz."""
    app = QApplication.instance()
    if app is None:
        return 60
    scr = app.primaryScreen()
    if scr is None:
        return 60
    hz = float(scr.refreshRate() or 60.0)
    return max(30, min(240, int(round(hz))))


def _active_app_label_and_kind() -> Tuple[str, str]:
    """Read real foreground app via Win32 (zero hardcoded demo names)."""
    try:
        from core.companion_runtime import foreground
        _hwnd, _pid, _ct, exe = foreground()
        low = str(exe or "").lower()
    except Exception:
        return ("", "jarvis")
    mapping = {
        "chrome.exe": ("Chrome", "browser"),
        "msedge.exe": ("Edge", "browser"),
        "code.exe": ("VS Code", "code"),
        "notepad.exe": ("Notepad", "doc"),
        "winword.exe": ("Word", "doc"),
        "excel.exe": ("Excel", "doc"),
        "powerpnt.exe": ("PowerPoint", "doc"),
        "whatsapp.exe": ("WhatsApp", "chat"),
        "whatsapp.root.exe": ("WhatsApp", "chat"),
        "slack.exe": ("Slack", "chat"),
        "explorer.exe": ("Explorer", "folder"),
        "windowsterminal.exe": ("Terminal", "code"),
        "powershell.exe": ("PowerShell", "code"),
        "cmd.exe": ("Command Prompt", "code"),
        "jarvisprivate.exe": ("JARVIS", "jarvis"),
        "python.exe": ("JARVIS", "jarvis"),
    }
    if low in mapping:
        return mapping[low]
    clean = low.replace(".exe", "").strip()
    return (clean.title() if clean else "", "app")


def _infer_icon_kind(app_name: str, fallback: str = "jarvis") -> str:
    low = str(app_name or "").lower()
    if not low:
        return fallback
    if any(k in low for k in ("word", "notepad", "doc", "notes", "notion")):
        return "doc"
    if any(k in low for k in ("whatsapp", "slack", "chat", "message", "call")):
        return "chat"
    if any(k in low for k in ("chrome", "edge", "browser", "web", "firefox")):
        return "browser"
    if any(k in low for k in ("code", "terminal", "powershell", "cmd")):
        return "code"
    if any(k in low for k in ("explorer", "folder", "files")):
        return "folder"
    return fallback


# ---------------------------------------------------------------------------
# Glass Surfaces & Vector Icon Components
# ---------------------------------------------------------------------------
class _GlassSurface(QFrame):
    """Unified antialiased translucent surface: 'siri' | 'blue_card' | 'notch'."""

    def __init__(self, variant: str = "blue_card", radius: float = 16.0, parent=None):
        super().__init__(parent)
        self._variant = variant
        self._radius = float(radius)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def set_variant(self, variant: str, radius: float = 16.0) -> None:
        self._variant = variant
        self._radius = float(radius)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)

        path = QPainterPath()
        path.addRoundedRect(r, self._radius, self._radius)

        if self._variant == "siri":
            grad = QLinearGradient(0.0, 0.0, 0.0, r.height())
            grad.setColorAt(0.0, SIRI_BG_TOP)
            grad.setColorAt(1.0, SIRI_BG_BOT)
            p.fillPath(path, grad)
            # Crisp thin inner highlight rim (classic macOS frosted charcoal)
            p.setPen(QPen(QColor(255, 255, 255, 42), 1.0))
            p.drawPath(path)
            # Subtle top specular gleam
            p.setPen(QPen(QColor(255, 255, 255, 58), 0.9))
            p.drawLine(
                QPointF(r.left() + self._radius, r.top() + 0.8),
                QPointF(r.right() - self._radius, r.top() + 0.8),
            )
        elif self._variant == "blue_card":
            grad = QLinearGradient(0.0, 0.0, 0.0, r.height())
            grad.setColorAt(0.0, BLUE_PRIMARY_TOP)
            grad.setColorAt(1.0, BLUE_PRIMARY_BOT)
            p.fillPath(path, grad)
            # Soft header strip sheen mimicking the reference translucent glass card
            clip = QPainterPath()
            clip.addRoundedRect(r, self._radius, self._radius)
            p.save()
            p.setClipPath(clip)
            sheen = QLinearGradient(0.0, 0.0, 0.0, 40.0)
            sheen.setColorAt(0.0, QColor(255, 255, 255, 26))
            sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.fillRect(QRectF(r.left(), r.top(), r.width(), 40.0), sheen)
            p.restore()
            p.setPen(QPen(QColor(255, 255, 255, 48), 1.0))
            p.drawPath(path)
        else:
            p.fillPath(path, NOTCH_BG)
        p.end()


class _SoftShadowPainter:
    """Helper drawing soft multi-layer drop shadows inside WA_TranslucentBackground."""

    @staticmethod
    def draw_rounded_shadow(p: QPainter, body: QRectF, radius: float, *, strength: int = 38, dy: float = 5.0) -> None:
        layers = 5
        for i in range(layers, 0, -1):
            spread = float(i) * 2.1
            alpha = max(3, int(strength * (1.0 - (i - 1) / (layers + 0.6)) ** 1.6))
            sr = body.adjusted(-spread, -spread * 0.35 + dy * 0.6, spread, spread * 0.78 + dy * 0.6)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, alpha))
            p.drawRoundedRect(sr, radius + spread * 0.5, radius + spread * 0.5)


class _SiriCloseButton(QPushButton):
    """Exact small circular translucent grey × button seen upper-left on macOS Siri panel."""

    def __init__(self, size: int = 20, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Close / Cancel (Esc)")
        self.setAccessibleName("Close listening panel")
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
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(210, 216, 224, 215 if self._hovered else 155))
        p.drawEllipse(r)
        cx, cy = r.center().x(), r.center().y()
        d = r.width() * 0.21
        p.setPen(QPen(QColor(34, 39, 48, 240), 1.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
        p.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))
        p.end()


class _SendPlaneButton(QPushButton):
    """Exact rounded green (#34A873) send button with crisp white paper-plane vector icon."""

    def __init__(self, size: int = 30, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Send / Insert (Enter)")
        self.setAccessibleName("Send or insert text")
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
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(SUCCESS_GREEN_HOVER if self._hovered else SUCCESS_GREEN))
        p.drawRoundedRect(r, 7.5, 7.5)

        cx, cy = r.center().x(), r.center().y()
        s = r.width() * 0.25
        # Clean right-pointing paper plane
        plane = QPolygonF([
            QPointF(cx - s * 1.05, cy - s * 0.85),
            QPointF(cx + s * 1.15, cy),
            QPointF(cx - s * 1.05, cy + s * 0.85),
            QPointF(cx - s * 0.42, cy),
        ])
        p.setBrush(QColor("#FFFFFF"))
        p.drawPolygon(plane)
        p.setPen(QPen(QColor(SUCCESS_GREEN), 1.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx - s * 0.42, cy), QPointF(cx + s * 0.38, cy))
        p.end()


class _MonochromeAppBadge(QWidget):
    """Crisp white rounded-square monochrome app icon for the left side of the black notch."""

    def __init__(self, size: int = 18, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._kind = "jarvis"

    def set_kind(self, kind: str) -> None:
        self._kind = str(kind or "jarvis").lower()
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#F5F7FA"))
        p.drawRoundedRect(r, 4.2, 4.2)

        ink = QColor("#101012")
        cx, cy = r.center().x(), r.center().y()
        u = r.width() / 18.0
        k = self._kind
        p.setPen(QPen(ink, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if k == "doc":
            p.drawRect(QRectF(cx - 4.0 * u, cy - 4.6 * u, 8.0 * u, 9.2 * u))
            p.drawLine(QPointF(cx - 2.3 * u, cy - 1.6 * u), QPointF(cx + 2.3 * u, cy - 1.6 * u))
            p.drawLine(QPointF(cx - 2.3 * u, cy + 1.0 * u), QPointF(cx + 1.4 * u, cy + 1.0 * u))
        elif k == "code":
            p.drawLine(QPointF(cx - 1.8 * u, cy - 2.8 * u), QPointF(cx - 4.2 * u, cy))
            p.drawLine(QPointF(cx - 4.2 * u, cy), QPointF(cx - 1.8 * u, cy + 2.8 * u))
            p.drawLine(QPointF(cx + 1.8 * u, cy - 2.8 * u), QPointF(cx + 4.2 * u, cy))
            p.drawLine(QPointF(cx + 4.2 * u, cy), QPointF(cx + 1.8 * u, cy + 2.8 * u))
        elif k == "chat":
            p.drawRoundedRect(QRectF(cx - 4.2 * u, cy - 3.6 * u, 8.4 * u, 6.4 * u), 2.0 * u, 2.0 * u)
            p.drawLine(QPointF(cx - 1.8 * u, cy + 2.8 * u), QPointF(cx - 3.2 * u, cy + 4.6 * u))
        elif k == "browser":
            p.drawEllipse(QPointF(cx, cy), 4.2 * u, 4.2 * u)
            p.drawEllipse(QPointF(cx, cy), 1.6 * u, 1.6 * u)
        elif k == "folder":
            p.drawRoundedRect(QRectF(cx - 4.4 * u, cy - 2.8 * u, 8.8 * u, 6.4 * u), 1.2 * u, 1.2 * u)
            p.drawLine(QPointF(cx - 4.4 * u, cy - 2.8 * u), QPointF(cx - 1.0 * u, cy - 4.2 * u))
        else:
            # Clean minimal JARVIS ring monogram
            p.setPen(QPen(ink, 2.0, Qt.PenStyle.SolidLine))
            p.drawEllipse(QPointF(cx, cy), 4.0 * u, 4.0 * u)
        p.end()


class _GlowingStatusBadge(QWidget):
    """Crisp vector status/app badge for deep translucent blue contextual cards."""

    def __init__(self, size: int = 26, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._kind = "dot"
        self._bg = QColor("#355B82")
        self._glow = QColor(52, 168, 115, 0)
        self._rounded_square = True

    def configure(
        self,
        glyph: str,
        bg_hex: str,
        glow_rgba: Tuple[int, int, int, int],
        *,
        rounded_square: bool = True,
    ) -> None:
        self._kind = glyph
        self._bg = QColor(bg_hex)
        self._glow = QColor(*glow_rgba)
        self._rounded_square = rounded_square
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        if self._glow.alpha() > 0:
            rg = QRadialGradient(QPointF(cx, cy), w * 0.52)
            rg.setColorAt(0.0, self._glow)
            rg.setColorAt(1.0, QColor(self._glow.red(), self._glow.green(), self._glow.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(rg)
            p.drawEllipse(QPointF(cx, cy), w * 0.5, h * 0.5)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._bg)
        inner = QRectF(2.0, 2.0, w - 4.0, h - 4.0)
        if self._rounded_square:
            p.drawRoundedRect(inner, 7.0, 7.0)
        else:
            p.drawEllipse(inner)

        pen = QPen(QColor("#FFFFFF"), 1.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        u = (w - 4.0) / 24.0
        k = self._kind
        if k in ("🎤", "mic"):
            p.drawRoundedRect(QRectF(cx - 2.6 * u, cy - 5.8 * u, 5.2 * u, 8.2 * u), 2.6 * u, 2.6 * u)
            p.drawArc(QRectF(cx - 5.0 * u, cy - 2.5 * u, 10.0 * u, 7.8 * u), 180 * 16, 180 * 16)
            p.drawLine(QPointF(cx, cy + 5.3 * u), QPointF(cx, cy + 7.2 * u))
        elif k in ("✎", "pen"):
            p.drawLine(QPointF(cx - 4.4 * u, cy + 4.4 * u), QPointF(cx + 3.6 * u, cy - 3.6 * u))
            p.drawLine(QPointF(cx + 3.6 * u, cy - 3.6 * u), QPointF(cx + 5.2 * u, cy - 2.0 * u))
            p.drawLine(QPointF(cx + 5.2 * u, cy - 2.0 * u), QPointF(cx - 2.8 * u, cy + 6.0 * u))
            p.drawLine(QPointF(cx - 2.8 * u, cy + 6.0 * u), QPointF(cx - 5.2 * u, cy + 5.2 * u))
        elif k in ("✓", "check"):
            p.setPen(QPen(QColor("#FFFFFF"), 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawLine(QPointF(cx - 4.4 * u, cy + 0.4 * u), QPointF(cx - 1.2 * u, cy + 3.8 * u))
            p.drawLine(QPointF(cx - 1.2 * u, cy + 3.8 * u), QPointF(cx + 4.8 * u, cy - 3.6 * u))
        elif k in ("!", "alert"):
            p.setPen(QPen(QColor("#FFFFFF"), 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx, cy - 4.8 * u), QPointF(cx, cy + 1.2 * u))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FFFFFF"))
            p.drawEllipse(QPointF(cx, cy + 4.4 * u), 1.3 * u, 1.3 * u)
        elif k in ("‖", "pause"):
            p.setPen(QPen(QColor("#FFFFFF"), 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx - 2.5 * u, cy - 4.0 * u), QPointF(cx - 2.5 * u, cy + 4.0 * u))
            p.drawLine(QPointF(cx + 2.5 * u, cy - 4.0 * u), QPointF(cx + 2.5 * u, cy + 4.0 * u))
        elif k in ("⚡", "bolt"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FFFFFF"))
            p.drawPolygon(QPolygonF([
                QPointF(cx + 1.2 * u, cy - 6.0 * u),
                QPointF(cx - 4.2 * u, cy + 0.6 * u),
                QPointF(cx - 0.4 * u, cy + 0.6 * u),
                QPointF(cx - 1.4 * u, cy + 6.0 * u),
                QPointF(cx + 4.2 * u, cy - 0.6 * u),
                QPointF(cx + 0.4 * u, cy - 0.6 * u),
            ]))
        elif k in ("☎", "phone"):
            path = QPainterPath()
            path.moveTo(cx - 4.4 * u, cy - 4.0 * u)
            path.cubicTo(cx - 5.2 * u, cy + 1.6 * u, cx - 1.2 * u, cy + 5.4 * u, cx + 4.4 * u, cy + 4.4 * u)
            p.drawPath(path)
            p.drawEllipse(QPointF(cx - 4.0 * u, cy - 4.0 * u), 1.3 * u, 1.3 * u)
            p.drawEllipse(QPointF(cx + 4.0 * u, cy + 4.0 * u), 1.3 * u, 1.3 * u)
        elif k in ("⌕", "search"):
            p.drawEllipse(QPointF(cx - 1.2 * u, cy - 1.2 * u), 3.6 * u, 3.6 * u)
            p.drawLine(QPointF(cx + 1.5 * u, cy + 1.5 * u), QPointF(cx + 4.8 * u, cy + 4.8 * u))
        elif k in ("?", "confirm"):
            p.setPen(QColor("#FFFFFF"))
            f = QFont("Segoe UI", 10, QFont.Weight.Bold)
            p.setFont(f)
            p.drawText(inner, Qt.AlignmentFlag.AlignCenter, "?")
        elif k == "doc":
            p.drawRect(QRectF(cx - 4.0 * u, cy - 4.8 * u, 8.0 * u, 9.6 * u))
            p.drawLine(QPointF(cx - 2.3 * u, cy - 1.8 * u), QPointF(cx + 2.3 * u, cy - 1.8 * u))
            p.drawLine(QPointF(cx - 2.3 * u, cy + 1.0 * u), QPointF(cx + 1.4 * u, cy + 1.0 * u))
        elif k == "code":
            p.drawLine(QPointF(cx - 1.8 * u, cy - 2.8 * u), QPointF(cx - 4.2 * u, cy))
            p.drawLine(QPointF(cx - 4.2 * u, cy), QPointF(cx - 1.8 * u, cy + 2.8 * u))
            p.drawLine(QPointF(cx + 1.8 * u, cy - 2.8 * u), QPointF(cx + 4.2 * u, cy))
            p.drawLine(QPointF(cx + 4.2 * u, cy), QPointF(cx + 1.8 * u, cy + 2.8 * u))
        elif k == "chat":
            p.drawRoundedRect(QRectF(cx - 4.4 * u, cy - 3.6 * u, 8.8 * u, 6.4 * u), 2.0 * u, 2.0 * u)
            p.drawLine(QPointF(cx - 1.8 * u, cy + 2.8 * u), QPointF(cx - 3.3 * u, cy + 4.8 * u))
        elif k == "browser":
            p.drawEllipse(QPointF(cx, cy), 4.4 * u, 4.4 * u)
            p.drawEllipse(QPointF(cx, cy), 1.6 * u, 1.6 * u)
        elif k == "folder":
            p.drawRoundedRect(QRectF(cx - 4.6 * u, cy - 2.8 * u, 9.2 * u, 6.6 * u), 1.3 * u, 1.3 * u)
            p.drawLine(QPointF(cx - 4.6 * u, cy - 2.8 * u), QPointF(cx - 1.0 * u, cy - 4.4 * u))
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FFFFFF"))
            s_out, s_in = 5.6 * u, 1.8 * u
            p.drawPolygon(QPolygonF([
                QPointF(cx, cy - s_out), QPointF(cx + s_in, cy - s_in),
                QPointF(cx + s_out, cy), QPointF(cx + s_in, cy + s_in),
                QPointF(cx, cy + s_out), QPointF(cx - s_in, cy + s_in),
                QPointF(cx - s_out, cy), QPointF(cx - s_in, cy - s_in),
            ]))
        p.end()


# ---------------------------------------------------------------------------
# Waveforms: (1) Classic macOS Siri Fluid Ribbon, (2) VoiceOS Minimal Notch Bars
# ---------------------------------------------------------------------------
class _SiriFluidWaveform(QWidget):
    """Exact classic macOS Siri horizontal flowing multicolour fluid/ribbon waveform.

    Gradient: transparent white -> white hairline -> electric blue -> cyan ->
    violet/magenta -> soft pink -> bright white glowing core -> pale yellow ->
    mint green -> white hairline -> transparent white.

    Driven strictly by real microphone amplitude; stays a thin serene hairline
    when quiet (0 Hz idle animation loop).
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(44)
        self.setMinimumWidth(260)
        self._levels: Deque[float] = deque([0.05] * 21, maxlen=21)
        self._energy: float = 0.0
        self._target_energy: float = 0.0
        self._phase: float = 0.0

    def push_level(self, level: float) -> None:
        val = max(0.05, min(1.0, float(level)))
        self._levels.append(val)
        self._target_energy = 0.0 if val <= 0.08 else val
        self.update()

    def reset_quiet(self) -> None:
        self._levels = deque([0.05] * 21, maxlen=21)
        self._energy = 0.0
        self._target_energy = 0.0
        self.update()

    def is_active_motion(self) -> bool:
        return self._energy > 0.015 or self._target_energy > 0.015

    def advance(self, dt: float) -> None:
        # Smooth critically-damped energy chase + graceful wave phase drift
        alpha = 1.0 - math.exp(-dt * (18.0 if self._target_energy > self._energy else 7.5))
        self._energy += (self._target_energy - self._energy) * alpha
        self._target_energy *= math.exp(-dt * 4.2)
        if self._energy < 0.008 and self._target_energy < 0.008:
            self._energy = 0.0
            self._target_energy = 0.0
        self._phase = (self._phase + dt * (3.2 + 4.4 * self._energy)) % (math.tau * 4.0)
        self.update()

    def _ribbon_path(self, w: float, cy: float, amp_scale: float, freq: float, phase_off: float) -> QPainterPath:
        steps = 92
        upper: List[QPointF] = []
        lower: List[QPointF] = []
        for i in range(steps + 1):
            t = i / steps
            x = t * w
            # Tight symmetrical Gaussian taper matching classic macOS Siri hairline ends
            d = (t - 0.5) / 0.17
            env = math.exp(-0.5 * d * d)
            wave = 0.65 + 0.35 * math.sin((t * math.pi * freq) + self._phase + phase_off)
            # Thin baseline even when quiet; expands cleanly with real speech amplitude
            half_h = 0.45 + env * (0.9 + amp_scale * 19.5 * wave)
            upper.append(QPointF(x, cy - half_h))
            lower.append(QPointF(x, cy + half_h))
        path = QPainterPath()
        path.moveTo(upper[0])
        for pt in upper[1:]:
            path.lineTo(pt)
        for pt in reversed(lower):
            path.lineTo(pt)
        path.closeSubpath()
        return path

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        cy = float(self.height()) / 2.0

        # Subtle tapering white hairline baseline across the whole panel width
        base_grad = QLinearGradient(0.0, cy, w, cy)
        base_grad.setColorAt(0.00, QColor(255, 255, 255, 0))
        base_grad.setColorAt(0.14, QColor(255, 255, 255, 130))
        base_grad.setColorAt(0.50, QColor(255, 255, 255, 225))
        base_grad.setColorAt(0.86, QColor(255, 255, 255, 130))
        base_grad.setColorAt(1.00, QColor(255, 255, 255, 0))
        p.setPen(QPen(base_grad, 1.0))
        p.drawLine(QPointF(0.0, cy), QPointF(w, cy))

        # Horizontal Siri multicolour progression (rich jewel bands matching classic macOS Siri)
        siri_grad = QLinearGradient(0.0, cy, w, cy)
        siri_grad.setColorAt(0.00, QColor(255, 255, 255, 0))
        siri_grad.setColorAt(0.14, QColor(255, 255, 255, 65))
        siri_grad.setColorAt(0.27, QColor(29, 78, 255, 235))    # electric blue
        siri_grad.setColorAt(0.36, QColor(6, 182, 212, 230))    # crisp cyan
        siri_grad.setColorAt(0.47, QColor(192, 38, 211, 240))   # vibrant violet/magenta
        siri_grad.setColorAt(0.54, QColor(244, 63, 142, 245))   # rich pink
        siri_grad.setColorAt(0.64, QColor(250, 204, 21, 185))   # pale warm yellow
        siri_grad.setColorAt(0.73, QColor(52, 211, 153, 210))   # mint green
        siri_grad.setColorAt(0.86, QColor(255, 255, 255, 65))
        siri_grad.setColorAt(1.00, QColor(255, 255, 255, 0))

        # Use gentle visible resting ribbon (like screenshot) when panel is open quietly,
        # scaling smoothly up with real microphone amplitude during speech.
        level_amp = max(0.24, min(1.0, self._energy * 1.15)) if self._energy > 0.0 else 0.30

        p.save()
        p.setPen(Qt.PenStyle.NoPen)

        # Back cyan/blue translucent ribbon (normal blend preserves rich saturation)
        cyan_g = QLinearGradient(0.0, cy, w, cy)
        cyan_g.setColorAt(0.00, QColor(29, 78, 255, 0))
        cyan_g.setColorAt(0.28, QColor(34, 155, 255, 195))
        cyan_g.setColorAt(0.48, QColor(219, 39, 119, 210))
        cyan_g.setColorAt(0.70, QColor(52, 211, 153, 175))
        cyan_g.setColorAt(1.00, QColor(52, 211, 153, 0))
        p.setBrush(cyan_g)
        p.drawPath(self._ribbon_path(w, cy, level_amp * 0.96, 2.2, 0.9))

        # Primary multicolour fluid ribbon
        p.setBrush(siri_grad)
        p.drawPath(self._ribbon_path(w, cy, level_amp * 1.04, 1.8, 0.0))

        # Soft upper/lower pink-violet secondary wave (additive for subtle luminous silk)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        pink_g = QLinearGradient(0.0, cy, w, cy)
        pink_g.setColorAt(0.00, QColor(139, 92, 246, 0))
        pink_g.setColorAt(0.36, QColor(59, 130, 246, 115))
        pink_g.setColorAt(0.51, QColor(236, 72, 153, 145))
        pink_g.setColorAt(0.67, QColor(253, 224, 71, 80))
        pink_g.setColorAt(1.00, QColor(255, 255, 255, 0))
        p.setBrush(pink_g)
        p.drawPath(self._ribbon_path(w, cy, level_amp * 0.68, 2.8, 2.1))

        # Tight luminous white center hairline (never washes out the pink/blue bands)
        core_g = QLinearGradient(0.0, cy, w, cy)
        core_g.setColorAt(0.00, QColor(255, 255, 255, 0))
        core_g.setColorAt(0.30, QColor(255, 255, 255, 45))
        core_g.setColorAt(0.50, QColor(255, 255, 255, 195))
        core_g.setColorAt(0.70, QColor(255, 255, 255, 45))
        core_g.setColorAt(1.00, QColor(255, 255, 255, 0))
        p.setBrush(core_g)
        p.drawPath(self._ribbon_path(w, cy, level_amp * 0.22, 1.4, 0.4))
        p.restore()
        p.end()


class _NotchWaveformBars(QWidget):
    """Exact VoiceOS minimal white & grey rounded vertical bars for the black notch."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(86, 24)
        self._levels: Deque[float] = deque([0.05] * 11, maxlen=11)
        self._phase: float = 0.0
        self._thinking: bool = False

    def push_level(self, level: float) -> None:
        val = max(0.05, min(1.0, float(level)))
        self._levels.append(val)
        self.update()

    def set_thinking(self, active: bool) -> None:
        self._thinking = bool(active)
        self.update()

    def advance(self, dt: float) -> None:
        self._phase = (self._phase + dt * 5.0) % math.tau
        if self._thinking:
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
            envelope = 1.0 - 0.52 * dist
            # Center bars crisp white (#FFFFFF), outer bars softer grey (#8E95A0)
            tone = int(252 - 110 * dist)
            col = QColor(tone, tone, min(255, tone + 4))
            if self._thinking:
                pulse = 0.5 + 0.5 * math.sin(self._phase - i * 0.55)
                amp = 1.8 + 5.2 * pulse * envelope
                col.setAlpha(140 + int(115 * pulse))
            else:
                amp = 1.45 if v <= 0.08 else max(2.0, 9.8 * v * envelope)
            p.setPen(QPen(col, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            x = 4.0 + i * step
            p.drawLine(QPointF(x, cy - amp), QPointF(x, cy + amp))
        p.end()


class _NotchExpandButton(QPushButton):
    """Crisp vector diagonal expand button for hover reveal on VoiceOS notch."""

    def __init__(self, size: int = 18, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setToolTip("Expand listening panel (Alt + Space)")
        self.setAccessibleName("Expand Siri listening panel")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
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
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 66 if self._hovered else 34))
        p.drawEllipse(QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0))
        p.setPen(QPen(QColor("#F5F7FA"), 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        c = self.width() / 2.0
        p.drawLine(QPointF(c - 3.0, c + 3.0), QPointF(c + 3.0, c - 3.0))
        p.drawLine(QPointF(c + 0.5, c - 3.0), QPointF(c + 3.0, c - 3.0))
        p.drawLine(QPointF(c + 3.0, c - 3.0), QPointF(c + 3.0, c - 0.5))
        p.drawLine(QPointF(c - 3.0, c + 0.5), QPointF(c - 3.0, c + 3.0))
        p.drawLine(QPointF(c - 3.0, c + 3.0), QPointF(c - 0.5, c + 3.0))
        p.end()


class _VoiceOSNotchSurface(QWidget):
    """Exact pure-black (#101012) VoiceOS top-center notch with concave ear curves."""

    expand_clicked = pyqtSignal()
    close_clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self._hovered = False
        self._ear_w = 20.0
        self._body_h = 34.0
        self._core_w = 166.0
        self._shadow_b = 10.0

        self.app_badge = _MonochromeAppBadge(18, self)
        self.notch_wave = _NotchWaveformBars(self)

        self.expand_btn = _NotchExpandButton(18, self)
        self.expand_btn.clicked.connect(self.expand_clicked.emit)
        self.expand_btn.hide()

        self.close_btn = QPushButton("×", self)
        self.close_btn.setToolTip("Cancel / Hide (Esc)")
        self.close_btn.setAccessibleName("Cancel voice listening")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setStyleSheet(
            "QPushButton { background:rgba(255,255,255,0.14); color:#F5F7FA; border:none;"
            "border-radius:9px; font-size:9.5pt; padding:0px; }"
            "QPushButton:hover { background:rgba(255,255,255,0.28); }"
        )
        self.close_btn.setFixedSize(18, 18)
        self.close_btn.clicked.connect(self.close_clicked.emit)
        self.close_btn.hide()

        self._apply_dimensions()

    def _apply_dimensions(self) -> None:
        cw = 218.0 if self._hovered else 168.0
        self._core_w = cw
        total_w = int(round(cw + 2.0 * self._ear_w))
        total_h = int(round(self._body_h + self._shadow_b))
        self.setFixedSize(total_w, total_h)
        # Position children inside black notch body
        left_x = int(round(self._ear_w + 13.0))
        cy = int(round(self._body_h / 2.0))
        self.app_badge.move(left_x, cy - self.app_badge.height() // 2)
        if self._hovered:
            wave_x = left_x + self.app_badge.width() + 20
            self.notch_wave.move(wave_x, cy - self.notch_wave.height() // 2)
            self.expand_btn.move(int(round(self._ear_w + cw - 50)), cy - 9)
            self.close_btn.move(int(round(self._ear_w + cw - 28)), cy - 9)
            self.expand_btn.show()
            self.close_btn.show()
        else:
            wave_x = int(round(self._ear_w + cw * 0.57 - self.notch_wave.width() / 2.0))
            self.notch_wave.move(wave_x, cy - self.notch_wave.height() // 2)
            self.expand_btn.hide()
            self.close_btn.hide()
        self.update()

    def set_hovered(self, hovered: bool) -> None:
        val = bool(hovered)
        if val != self._hovered:
            self._hovered = val
            self._apply_dimensions()
            par = self.parentWidget()
            if par is not None and hasattr(par, "_resize_for_notch"):
                par._resize_for_notch()

    def enterEvent(self, event) -> None:
        self.set_hovered(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.set_hovered(False)
        super().leaveEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.expand_clicked.emit()
        super().mouseDoubleClickEvent(event)

    def _notch_path(self, ear: float, cw: float, h: float, r: float) -> QPainterPath:
        """Flat top edge at y=0 with smooth concave sweeping ears into rounded lower body."""
        x0 = 0.0
        x_body_l = ear
        x_body_r = ear + cw
        x_end = ear * 2.0 + cw
        path = QPainterPath()
        path.moveTo(x0, 0.0)
        path.lineTo(x_end, 0.0)
        # Right concave ear curving smoothly into vertical right edge
        path.cubicTo(x_body_r + ear * 0.35, 0.0, x_body_r, ear * 0.25, x_body_r, min(h - r, 13.0))
        path.lineTo(x_body_r, h - r)
        path.quadTo(x_body_r, h, x_body_r - r, h)
        # Bottom flat edge
        path.lineTo(x_body_l + r, h)
        path.quadTo(x_body_l, h, x_body_l, h - r)
        # Left vertical edge rising into concave ear curve
        path.lineTo(x_body_l, min(h - r, 13.0))
        path.cubicTo(x_body_l, ear * 0.25, x_body_l - ear * 0.35, 0.0, x0, 0.0)
        path.closeSubpath()
        return path

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        ear, cw, h = self._ear_w, self._core_w, self._body_h
        r = 13.5

        # Soft shadow directly beneath notch lower body
        body_r = QRectF(ear + 2.0, 4.0, cw - 4.0, h - 2.0)
        _SoftShadowPainter.draw_rounded_shadow(p, body_r, r, strength=44, dy=4.0)

        # Crisp pure-black notch silhouette
        path = self._notch_path(ear, cw, h, r)
        p.fillPath(path, NOTCH_BG)
        # Subtle delicate bottom edge highlight so notch feels machined like hardware
        p.setPen(QPen(QColor(255, 255, 255, 26), 0.75))
        p.drawLine(QPointF(ear + r, h - 0.6), QPointF(ear + cw - r, h - 0.6))
        p.end()


class _StepperRow(QWidget):
    """Clean 3-step execution progress stepper styled for translucent blue cards."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(26)
        self._steps: List[str] = ["Prepare", "Execute", "Verify"]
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
            p.end()
            return
        cy = self.height() / 2.0
        col_w = self.width() / n
        f = p.font()
        f.setPointSize(8)
        p.setFont(f)
        fm = p.fontMetrics()

        for i, label in enumerate(self._steps):
            x = i * col_w + 6.0
            done = i < self._active_idx
            curr = i == self._active_idx
            if done:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(SUCCESS_GREEN))
                p.drawEllipse(QPointF(x + 8, cy), 7.5, 7.5)
                p.setPen(QPen(QColor("#FFFFFF"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(x + 5.0, cy + 0.2), QPointF(x + 7.2, cy + 2.5))
                p.drawLine(QPointF(x + 7.2, cy + 2.5), QPointF(x + 11.2, cy - 2.3))
            elif curr:
                p.setPen(QPen(QColor("#F5F7FA"), 1.4))
                p.setBrush(QColor(255, 255, 255, 45))
                p.drawEllipse(QPointF(x + 8, cy), 7.8, 7.8)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#FFFFFF"))
                p.drawEllipse(QPointF(x + 8, cy), 2.8, 2.8)
            else:
                p.setPen(QPen(QColor(255, 255, 255, 75), 1.1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(x + 8, cy), 7.0, 7.0)

            p.setPen(QColor(TEXT_PRIMARY if (done or curr) else TEXT_SECONDARY))
            tx = x + 21.0
            p.drawText(QRectF(tx, cy - 10, col_w - 28.0, 20.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)

            if i < n - 1:
                tw = fm.horizontalAdvance(label)
                lx1 = min(tx + tw + 6.0, (i + 1) * col_w - 8.0)
                lx2 = (i + 1) * col_w + 1.0
                if lx2 > lx1 + 4:
                    p.setPen(QPen(QColor(SUCCESS_GREEN if done else "#6C88A6"), 1.2))
                    p.drawLine(QPointF(lx1, cy), QPointF(lx2, cy))
        p.end()


# ---------------------------------------------------------------------------
# Unified Floating UI Controller (All 11 Coordinated States)
# ---------------------------------------------------------------------------
class FloatingVoicePill(QWidget):
    """Single authoritative JARVIS floating UI combining VoiceOS notch,
    classic macOS Siri fluid waveform panel, and deep translucent blue cards."""

    cancel_requested = pyqtSignal()
    pause_requested = pyqtSignal()
    confirm_requested = pyqtSignal(str)
    submit_requested = pyqtSignal(str)
    retry_requested = pyqtSignal()
    expand_requested = pyqtSignal()
    open_dashboard_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state: FloatingState = FloatingState.IDLE
        self._reduced_motion: bool = False
        self._display_hz: int = _detect_display_hz()
        self._on_confirm: Optional[Callable[[str], None]] = None
        self._on_cancel: Optional[Callable[[], None]] = None
        self._last_tick_ts: float = 0.0

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)

        # Opacity fade animation (smooth OutCubic transitions, zero lag)
        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.finished.connect(self._on_fade_finished)
        self._pending_hide: bool = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(_SHADOW_PAD, 0, _SHADOW_PAD, _SHADOW_PAD)
        outer.setSpacing(0)
        outer.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        # ---- Surface A: VoiceOS Minimal Black Notch (COMPACT_LISTENING / THINKING) ----
        self.notch = _VoiceOSNotchSurface(self)
        self.notch.expand_clicked.connect(self._toggle_expand_from_notch)
        self.notch.close_clicked.connect(self._handle_cancel)
        outer.addWidget(self.notch, 0, Qt.AlignmentFlag.AlignHCenter)

        # ---- Surface B: Classic macOS Siri Expanded Listening Panel (LISTENING) ----
        self.siri_panel = _GlassSurface(variant="siri", radius=18.0, parent=self)
        self.siri_panel.setStyleSheet(_BLUE_CARD_QSS)
        siri_lay = QVBoxLayout(self.siri_panel)
        siri_lay.setContentsMargins(12, 10, 12, 10)
        siri_lay.setSpacing(4)

        siri_top = QHBoxLayout()
        siri_top.setContentsMargins(0, 0, 0, 0)
        self.siri_close_btn = _SiriCloseButton(20, self.siri_panel)
        self.siri_close_btn.clicked.connect(self._handle_cancel)
        siri_top.addWidget(self.siri_close_btn, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        self.siri_title_lbl = QLabel("Go ahead, I’m listening...")
        self.siri_title_lbl.setObjectName("FloatSiriTitle")
        self.siri_title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.siri_title_lbl.setTextFormat(Qt.TextFormat.PlainText)
        siri_top.addWidget(self.siri_title_lbl, 1)

        # Balance right side so title stays optically dead-center
        spacer_w = QWidget(self.siri_panel)
        spacer_w.setFixedWidth(20)
        siri_top.addWidget(spacer_w)
        siri_lay.addLayout(siri_top)

        self.wave = _SiriFluidWaveform(self.siri_panel)
        siri_lay.addWidget(self.wave)
        self.siri_panel.setFixedWidth(366)
        outer.addWidget(self.siri_panel, 0, Qt.AlignmentFlag.AlignHCenter)
        self.siri_panel.hide()

        # ---- Surface C: Deep Translucent Blue Contextual Action Card ----
        self.card = _GlassSurface(variant="blue_card", radius=16.0, parent=self)
        self.card.setStyleSheet(_BLUE_CARD_QSS)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(14, 11, 14, 12)
        lay.setSpacing(9)

        # Header row (small icon + status dot + title + active app chip + close ×)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.badge_icon = _GlowingStatusBadge(24, self.card)
        top.addWidget(self.badge_icon)

        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet(f"color:{SUCCESS_GREEN}; font-size:7pt; background:transparent;")
        self.status_dot.hide()
        top.addWidget(self.status_dot)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.title_lbl = QLabel("")
        self.title_lbl.setObjectName("FloatTitle")
        self.title_lbl.setTextFormat(Qt.TextFormat.PlainText)
        title_col.addWidget(self.title_lbl)

        self.sub_inline_lbl = QLabel("")
        self.sub_inline_lbl.setObjectName("FloatSub")
        self.sub_inline_lbl.setWordWrap(True)
        self.sub_inline_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.sub_inline_lbl.hide()
        title_col.addWidget(self.sub_inline_lbl)
        top.addLayout(title_col, 1)

        self.target_badge = QLabel("")
        self.target_badge.setObjectName("FloatBadge")
        self.target_badge.hide()
        top.addWidget(self.target_badge)

        self.close_btn = QPushButton("×")
        self.close_btn.setObjectName("FloatIconBtn")
        self.close_btn.setToolTip("Close / Cancel (Esc)")
        self.close_btn.clicked.connect(self._handle_cancel)
        top.addWidget(self.close_btn)
        lay.addLayout(top)

        # Progress bar (honest indeterminate when real % unavailable)
        self.progress = QProgressBar()
        self.progress.setObjectName("FloatProgress")
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 100)
        self.progress.hide()
        lay.addWidget(self.progress)

        # Inner message / preview block
        self.inner_box = QFrame()
        self.inner_box.setObjectName("FloatInnerBox")
        ib_lay = QVBoxLayout(self.inner_box)
        ib_lay.setContentsMargins(11, 9, 11, 9)
        ib_lay.setSpacing(4)
        self.sub_lbl = QLabel("")
        self.sub_lbl.setObjectName("FloatSub")
        self.sub_lbl.setWordWrap(True)
        self.sub_lbl.setTextFormat(Qt.TextFormat.PlainText)
        ib_lay.addWidget(self.sub_lbl)
        self.inner_box.hide()
        lay.addWidget(self.inner_box)

        # Live transcript display (for Transcribing state)
        self.transcript_lbl = QLabel("")
        self.transcript_lbl.setObjectName("FloatTranscript")
        self.transcript_lbl.setWordWrap(True)
        self.transcript_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.transcript_lbl.hide()
        lay.addWidget(self.transcript_lbl)

        # Stepper row (for Executing state)
        self.stepper = _StepperRow(self.card)
        self.stepper.hide()
        lay.addWidget(self.stepper)

        # Composer row (translucent #355B82 box + editable QLineEdit + green paper-plane send)
        self.composer_row = QFrame()
        self.composer_row.setObjectName("FloatComposerRow")
        cr_lay = QHBoxLayout(self.composer_row)
        cr_lay.setContentsMargins(6, 4, 5, 4)
        cr_lay.setSpacing(6)
        self.param_edit = QLineEdit()
        self.param_edit.setObjectName("FloatEdit")
        self.param_edit.setPlaceholderText("Edit text before sending…")
        self.param_edit.returnPressed.connect(self._handle_confirm)
        cr_lay.addWidget(self.param_edit, 1)
        self.send_plane_btn = _SendPlaneButton(28, self.composer_row)
        self.send_plane_btn.clicked.connect(self._handle_confirm)
        cr_lay.addWidget(self.send_plane_btn)
        self.composer_row.hide()
        lay.addWidget(self.composer_row)

        # Action button row (Confirmation / Error / Completed View) — wrapped so hidden row takes 0px height
        self.action_row_widget = QWidget(self.card)
        self.action_row = QHBoxLayout(self.action_row_widget)
        self.action_row.setContentsMargins(0, 0, 0, 0)
        self.action_row.setSpacing(8)
        self.action_stretch = self.action_row.addStretch(1)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("FloatBtn")
        self.cancel_btn.setMinimumHeight(34)
        self.cancel_btn.clicked.connect(self._handle_cancel)
        self.confirm_btn = QPushButton("Confirm")
        self.confirm_btn.setObjectName("FloatPrimary")
        self.confirm_btn.setMinimumHeight(34)
        self.confirm_btn.clicked.connect(self._handle_confirm)
        self.retry_btn = QPushButton("Try Again")
        self.retry_btn.setObjectName("FloatPrimary")
        self.retry_btn.setMinimumHeight(34)
        self.retry_btn.clicked.connect(lambda: self.retry_requested.emit())
        self.view_btn = QPushButton("View")
        self.view_btn.setObjectName("FloatPrimary")
        self.view_btn.setMinimumHeight(32)
        self.view_btn.clicked.connect(lambda: self.open_dashboard_requested.emit())
        self.action_row.addWidget(self.cancel_btn)
        self.action_row.addWidget(self.confirm_btn)
        self.action_row.addWidget(self.retry_btn)
        self.action_row.addWidget(self.view_btn)
        lay.addWidget(self.action_row_widget)
        self._set_action_buttons(confirm=False, cancel=False, retry=False, view=False)

        outer.addWidget(self.card, 0, Qt.AlignmentFlag.AlignHCenter)
        self.card.hide()

        # Refresh-rate-aware animation timer (144 Hz -> ~7 ms, stopped at 0 Hz when idle/quiet)
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(max(6, int(round(1000.0 / self._display_hz))))
        self._anim_timer.timeout.connect(self._on_anim_tick)

        self._auto_collapse = QTimer(self)
        self._auto_collapse.setSingleShot(True)
        self._auto_collapse.timeout.connect(lambda: self.set_state(FloatingState.IDLE))

        self.notch.hide()
        self.hide()

    # ------------------------------------------------------------------
    # Soft outer drop shadow for Siri panel & translucent blue cards
    # ------------------------------------------------------------------
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self.siri_panel.isVisible():
            geo = QRectF(self.siri_panel.geometry())
            _SoftShadowPainter.draw_rounded_shadow(p, geo, 18.0, strength=42, dy=6.0)
        elif self.card.isVisible():
            geo = QRectF(self.card.geometry())
            _SoftShadowPainter.draw_rounded_shadow(p, geo, 16.0, strength=40, dy=6.0)
        p.end()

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

    def display_refresh_hz(self) -> int:
        return self._display_hz

    def set_display_refresh_rate(self, hz: int) -> None:
        self._display_hz = max(30, min(240, int(hz)))
        self._anim_timer.setInterval(max(6, int(round(1000.0 / self._display_hz))))

    def set_reduced_motion(self, reduced: bool) -> None:
        self._reduced_motion = bool(reduced)
        if self._reduced_motion:
            self._anim_timer.stop()

    def set_active_app(self, app_name: str = "", icon_kind: str = "") -> None:
        if not app_name:
            app_name, detected_kind = _active_app_label_and_kind()
            kind = icon_kind or detected_kind
        else:
            kind = icon_kind or _infer_icon_kind(app_name)
        self.notch.app_badge.set_kind(kind)
        if app_name:
            self.notch.setToolTip(f"JARVIS listening ({app_name}) • Hover or Alt+Space to expand")
        else:
            self.notch.setToolTip("JARVIS listening • Hover or Alt+Space to expand")

    def toggle_listening_expand(self) -> None:
        """Alt+Space / notch click toggle: Compact notch <-> Expanded Siri panel."""
        if self._state == FloatingState.COMPACT_LISTENING:
            self.expand_requested.emit()
            self.set_state(FloatingState.LISTENING, title="Go ahead, I’m listening...")
        elif self._state == FloatingState.LISTENING:
            self.set_state(FloatingState.COMPACT_LISTENING)
        elif self._state == FloatingState.IDLE:
            self.set_state(FloatingState.LISTENING, title="Go ahead, I’m listening...")

    def push_audio_level(self, level: float) -> None:
        val = max(0.0, min(1.0, float(level)))
        if self._state == FloatingState.COMPACT_LISTENING:
            self.notch.notch_wave.push_level(val)
        elif self._state == FloatingState.LISTENING:
            self.wave.push_level(val)
            if val > 0.08 and not self._reduced_motion and not self._anim_timer.isActive():
                self._last_tick_ts = time.perf_counter()
                self._anim_timer.start()

    def _on_anim_tick(self) -> None:
        now = time.perf_counter()
        dt = min(0.05, max(0.004, now - self._last_tick_ts)) if self._last_tick_ts else (1.0 / self._display_hz)
        self._last_tick_ts = now
        if self._state == FloatingState.THINKING:
            self.notch.notch_wave.advance(dt)
        elif self._state == FloatingState.LISTENING:
            self.wave.advance(dt)
            if not self.wave.is_active_motion():
                self._anim_timer.stop()
        else:
            self._anim_timer.stop()

    def _on_fade_finished(self) -> None:
        if self._pending_hide:
            self._pending_hide = False
            self.hide()
            self.setWindowOpacity(1.0)

    def _animate_show(self, duration_ms: int = 180) -> None:
        self._pending_hide = False
        self._fade_anim.stop()
        if self._reduced_motion or not self.isVisible():
            self.setWindowOpacity(0.0 if (not self._reduced_motion and self.isVisible()) else 1.0)
            self.show()
            if not self._reduced_motion:
                self._fade_anim.setDuration(duration_ms)
                self._fade_anim.setStartValue(0.88)
                self._fade_anim.setEndValue(1.0)
                self._fade_anim.start()
        else:
            self.setWindowOpacity(1.0)
            self.show()

    def _toggle_expand_from_notch(self) -> None:
        self.expand_requested.emit()
        self.set_state(FloatingState.LISTENING, title="Go ahead, I’m listening...")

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
        any_visible = any((confirm, cancel, retry, view))
        self.action_row_widget.setVisible(any_visible)
        if split_full:
            self.action_row.setStretch(0, 0)
            self.action_row.setStretchFactor(self.cancel_btn, 1)
            self.action_row.setStretchFactor(self.confirm_btn, 1)
        else:
            self.action_row.setStretch(0, 1)
            self.action_row.setStretchFactor(self.cancel_btn, 0)
            self.action_row.setStretchFactor(self.confirm_btn, 0)

    def _resize_for_notch(self) -> None:
        if self._state in (FloatingState.COMPACT_LISTENING, FloatingState.THINKING):
            nw = self.notch.width()
            self.setMinimumWidth(nw)
            self.setMaximumWidth(nw)
            self.adjustSize()
            self._realign_active_surface()

    def _set_outer_width(self, inner_w: int) -> None:
        total_w = int(inner_w) + 2 * _SHADOW_PAD
        self.setMinimumWidth(total_w)
        self.setMaximumWidth(total_w)
        self.adjustSize()

    def _realign_active_surface(self) -> None:
        app = QApplication.instance()
        screen = app.primaryScreen() if app is not None else None
        if screen is None:
            return
        geo = screen.availableGeometry()
        full_geo = screen.geometry()
        if self._state in (FloatingState.COMPACT_LISTENING, FloatingState.THINKING):
            # True hardware notch: flat top edge flush with active screen top edge
            self.adjustSize()
            x = full_geo.x() + (full_geo.width() - self.width()) // 2
            y = full_geo.y()
            self.move(x, y)
        else:
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + 18
            self.move(x, y)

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
        icon_kind: str = "",
    ) -> None:
        st = state if isinstance(state, FloatingState) else FloatingState(str(state).lower())
        self._state = st
        self._on_confirm = on_confirm
        self._on_cancel = on_cancel
        self._auto_collapse.stop()
        self._anim_timer.stop()
        self._last_tick_ts = 0.0

        # Reset all three surfaces before presenting the active one
        self.notch.hide()
        self.siri_panel.hide()
        self.card.hide()
        self.inner_box.hide()
        self.transcript_lbl.hide()
        self.stepper.hide()
        self.progress.hide()
        self.composer_row.hide()
        self.sub_inline_lbl.hide()
        self.status_dot.hide()
        self.target_badge.hide()

        outer = self.layout()
        if st in (FloatingState.COMPACT_LISTENING, FloatingState.THINKING):
            outer.setContentsMargins(0, 0, 0, 0)
        else:
            outer.setContentsMargins(_SHADOW_PAD, 6, _SHADOW_PAD, _SHADOW_PAD)

        if st == FloatingState.IDLE:
            self.notch.notch_wave.set_thinking(False)
            self.wave.reset_quiet()
            self._set_action_buttons(confirm=False, cancel=False, retry=False, view=False)
            self._fade_anim.stop()
            self._pending_hide = False
            self.hide()
            return

        if st == FloatingState.COMPACT_LISTENING:
            self.set_active_app(target_app, icon_kind)
            self.notch.notch_wave.set_thinking(False)
            self.notch.show()
            self.setMinimumWidth(self.notch.width())
            self.setMaximumWidth(self.notch.width())
            self.adjustSize()
            self._realign_active_surface()
            self._animate_show(150)
            return

        if st == FloatingState.THINKING:
            self.set_active_app(target_app, icon_kind)
            self.notch.notch_wave.set_thinking(True)
            self.notch.show()
            self.setMinimumWidth(self.notch.width())
            self.setMaximumWidth(self.notch.width())
            self.adjustSize()
            self._realign_active_surface()
            self._animate_show(150)
            if not self._reduced_motion:
                self._last_tick_ts = time.perf_counter()
                self._anim_timer.start()
            return

        if st == FloatingState.LISTENING:
            self.wave.reset_quiet()
            # Keep crisp classic macOS Siri prompt copy
            prompt = title if (title and title.lower() != "listening...") else "Go ahead, I’m listening..."
            self.siri_title_lbl.setText(prompt)
            self.siri_panel.show()
            self._set_outer_width(self.siri_panel.width())
            self._realign_active_surface()
            self._animate_show(200)
            # Zero idle animation loop while quiet — wakes strictly on push_audio_level!
            return

        # ---- All remaining states use unified Deep Translucent Blue Glass Cards ----
        self.card.set_variant("blue_card", 16.0)
        self.card.show()

        if target_app:
            self.target_badge.setText(target_app)
            self.target_badge.show()

        self.confirm_btn.setText(confirm_label or "Confirm")
        card_w = 376

        if st == FloatingState.TRANSCRIBING:
            resolved_app = target_app or _active_app_label_and_kind()[0] or "Voice"
            self.badge_icon.configure(icon_kind or _infer_icon_kind(resolved_app, "mic"), "#355B82", (0, 0, 0, 0), rounded_square=True)
            self.status_dot.setStyleSheet(f"color:{SUCCESS_GREEN}; font-size:7pt; background:transparent;")
            self.status_dot.show()
            self.title_lbl.setText(title or resolved_app)
            self.target_badge.hide()
            if detail:
                self.transcript_lbl.setText(detail)
                self.transcript_lbl.show()
            if editable_text is not None:
                self.param_edit.setText(editable_text)
                self.param_edit.setPlaceholderText("Refine transcript or reply…")
                self.composer_row.show()
            self._set_action_buttons(confirm=False, cancel=True, retry=False)
            card_w = 384
        elif st == FloatingState.WRITING:
            self.badge_icon.configure("pen", "#355B82", (0, 0, 0, 0), rounded_square=True)
            self.title_lbl.setText(title or "Writing...")
            if progress is not None:
                self.progress.setRange(0, 100)
                self.progress.setValue(max(0, min(100, int(progress))))
            else:
                # Honest indeterminate progress bar when real % is unavailable
                self.progress.setRange(0, 0)
            self.progress.show()
            if detail:
                self.sub_lbl.setText(detail)
                self.inner_box.show()
            if editable_text is not None:
                self.param_edit.setText(editable_text)
                self.param_edit.setPlaceholderText("Edit text before inserting…")
                self.composer_row.show()
            self.confirm_btn.setText(confirm_label if confirm_label != "Confirm" else "↵ Insert")
            self._set_action_buttons(confirm=bool(on_confirm), cancel=True, retry=False)
            card_w = 396
        elif st == FloatingState.EXECUTING:
            self.badge_icon.configure("bolt", "#355B82", (0, 0, 0, 0), rounded_square=True)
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
            card_w = 368
        elif st == FloatingState.CONFIRMATION:
            is_call = "call" in title.lower()
            self.badge_icon.configure("phone" if is_call else "confirm", "#355B82", (0, 0, 0, 0), rounded_square=True)
            self.status_dot.setStyleSheet(f"color:{SUCCESS_GREEN}; font-size:7pt; background:transparent;")
            self.status_dot.show()
            self.title_lbl.setText(title or "Confirmation required")
            if detail:
                self.sub_lbl.setText(detail)
                self.inner_box.show()
            if editable_text is not None:
                self.param_edit.setText(editable_text)
                self.composer_row.show()
            self.confirm_btn.setText(confirm_label or "Confirm")
            self._set_action_buttons(confirm=True, cancel=True, retry=False, split_full=True)
            card_w = 404
        elif st == FloatingState.COMPLETED:
            self.badge_icon.configure("check", SUCCESS_GREEN, (52, 168, 115, 110), rounded_square=False)
            self.title_lbl.setText(title or "Completed")
            if detail:
                self.sub_inline_lbl.setText(detail)
                self.sub_inline_lbl.show()
            self._set_action_buttons(confirm=False, cancel=False, retry=False, view=bool(detail))
            card_w = 326 if detail else 232
            self._auto_collapse.start(int(auto_collapse_ms or 2800))
        elif st == FloatingState.ERROR:
            self.badge_icon.configure("alert", ERROR_CORAL, (220, 82, 74, 110), rounded_square=False)
            self.title_lbl.setText(title or "Action Failed")
            if detail:
                self.sub_inline_lbl.setText(detail)
                self.sub_inline_lbl.show()
            self._set_action_buttons(confirm=False, cancel=True, retry=True)
            card_w = 364
        elif st == FloatingState.CANCELLED:
            self.badge_icon.configure("pause", "#4B5D73", (0, 0, 0, 0), rounded_square=True)
            self.title_lbl.setText(title or "Action Cancelled")
            if detail:
                self.sub_inline_lbl.setText(detail)
                self.sub_inline_lbl.show()
            self._set_action_buttons(confirm=False, cancel=False, retry=False)
            card_w = 308 if detail else 236
            self._auto_collapse.start(int(auto_collapse_ms or 2200))

        self.card.setFixedWidth(card_w)
        self._set_outer_width(card_w)
        self._realign_active_surface()
        self._animate_show(190)

    def _handle_confirm(self) -> None:
        val = self.param_edit.text() if self.composer_row.isVisible() else ""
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
# Compact Contextual Notification Toast Stack (Deep Translucent Blue Glass)
# ---------------------------------------------------------------------------
_CAT_STYLE: Dict[str, Tuple[str, str, Tuple[int, int, int, int]]] = {
    "listening": ("mic", "#355B82", (0, 0, 0, 0)),
    "writing": ("pen", "#355B82", (0, 0, 0, 0)),
    "searching": ("search", "#355B82", (0, 0, 0, 0)),
    "executing": ("bolt", "#355B82", (0, 0, 0, 0)),
    "confirmation": ("confirm", "#355B82", (0, 0, 0, 0)),
    "completed": ("check", SUCCESS_GREEN, (52, 168, 115, 115)),
    "failed": ("alert", ERROR_CORAL, (220, 82, 74, 115)),
    "cancelled": ("pause", "#4B5D73", (0, 0, 0, 0)),
}


class ContextualToast(QWidget):
    """Non-intrusive deep translucent blue toast with soft shadow (zero square corners)."""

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
        self._card = _GlassSurface(variant="blue_card", radius=14.0, parent=self)
        outer.addWidget(self._card)
        lay = QHBoxLayout(self._card)
        lay.setContentsMargins(12, 9, 10, 9)
        lay.setSpacing(9)

        glyph, bg_hex, glow_rgba = _CAT_STYLE.get(self.category, _CAT_STYLE["executing"])
        badge = _GlowingStatusBadge(26, self._card)
        badge.configure(glyph, bg_hex, glow_rgba, rounded_square=(self.category not in ("completed", "failed")))
        lay.addWidget(badge)

        lbl = QLabel(self.text_value)
        lbl.setStyleSheet(f"color:{TEXT_PRIMARY}; font-size:9pt; font-weight:500; background:transparent; border:none;")
        lbl.setTextFormat(Qt.TextFormat.PlainText)
        lbl.setWordWrap(True)
        lay.addWidget(lbl, 1)

        close_b = QPushButton("×")
        close_b.setStyleSheet(
            f"QPushButton {{ background:transparent; color:{TEXT_SECONDARY}; border:none; border-radius:10px; font-size:10pt; padding:0px; }}"
            "QPushButton:hover { color:#FFFFFF; background:rgba(255,255,255,0.16); }"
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
        _SoftShadowPainter.draw_rounded_shadow(p, QRectF(self._card.geometry()), 14.0, strength=34, dy=4.0)
        p.end()

    def dismiss(self) -> None:
        self._hide_timer.stop()
        self.hide()
        self.dismissed.emit(self)


class ContextualNotificationManager:
    """Deduplicating, bounded (max 2 visible) translucent blue notification stack."""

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
