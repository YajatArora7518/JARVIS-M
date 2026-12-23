"""core/floating_ui.py
VoiceOS-inspired compact floating interaction pill, stacked live-transcript card,
dark charcoal WhatsApp call confirmation card, writing/insert preview card,
execution stepper cards, and contextual toast stack.

Every floating surface uses true QPainter antialiased rounded-rect rendering
over WA_TranslucentBackground so Windows 11 DWM shows ZERO square corner artifacts.
"""

from __future__ import annotations

import math
import time
from collections import deque
from enum import Enum
from typing import Callable, Deque, Dict, List, Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class FloatingState(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    WRITING = "writing"
    EXECUTING = "executing"
    CONFIRMATION = "confirmation"
    COMPLETED = "completed"
    ERROR = "error"
    CANCELLED = "cancelled"


_FLOATING_QSS = """
QLabel#FloatTitle {
    color: #F8FAFC;
    font-size: 10pt;
    font-weight: 700;
    background: transparent;
}
QLabel#FloatSub {
    color: #9CA3B2;
    font-size: 8.6pt;
    background: transparent;
}
QLabel#FloatTranscript {
    color: #F8FAFC;
    font-size: 11.2pt;
    font-weight: 500;
    background: transparent;
}
QLabel#FloatMeta {
    color: #94A3B8;
    font-size: 8.2pt;
    background: transparent;
}
QLabel#FloatChip {
    color: #CBD5E1;
    background-color: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 7.9pt;
    font-weight: 600;
}
QLabel#FloatBadge {
    color: #93C5FD;
    background-color: rgba(59, 130, 246, 0.18);
    border: 1px solid rgba(96, 165, 250, 0.25);
    border-radius: 10px;
    padding: 3px 9px;
    font-size: 7.9pt;
    font-weight: 600;
}
QFrame#FloatInnerBox {
    background-color: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 14px;
}
QLineEdit#FloatEdit {
    background-color: rgba(255, 255, 255, 0.07);
    color: #F8FAFC;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 11px;
    padding: 7px 10px;
    font-size: 9pt;
}
QLineEdit#FloatEdit:focus {
    border: 1.5px solid #3B82F6;
}
QProgressBar#FloatProgress {
    background-color: rgba(255, 255, 255, 0.10);
    border: none;
    border-radius: 3px;
    max-height: 6px;
}
QProgressBar#FloatProgress::chunk {
    background-color: #3B82F6;
    border-radius: 3px;
}
QPushButton#FloatBtn {
    background-color: rgba(255, 255, 255, 0.08);
    color: #F1F5F9;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 12px;
    padding: 6px 14px;
    font-size: 8.8pt;
    font-weight: 600;
}
QPushButton#FloatBtn:hover {
    background-color: rgba(255, 255, 255, 0.15);
}
QPushButton#FloatPrimary {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #3B82F6;
    border-radius: 12px;
    padding: 6px 16px;
    font-size: 8.8pt;
    font-weight: 600;
}
QPushButton#FloatPrimary:hover {
    background-color: #1D4ED8;
}
QPushButton#FloatIconBtn {
    background-color: rgba(255, 255, 255, 0.07);
    color: #CBD5E1;
    border: none;
    border-radius: 13px;
    min-width: 26px;
    max-width: 26px;
    min-height: 26px;
    max-height: 26px;
    font-size: 10pt;
    padding: 0px;
}
QPushButton#FloatIconBtn:hover {
    background-color: rgba(255, 255, 255, 0.16);
    color: #FFFFFF;
}
"""


class _RoundedDarkSurface(QFrame):
    """QPainter-backed dark charcoal rounded card (zero square window artifacts)."""

    def __init__(self, radius: float = 20.0, parent=None):
        super().__init__(parent)
        self._radius = float(radius)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def set_radius(self, radius: float) -> None:
        self._radius = float(radius)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.8, 0.8, -0.8, -0.8)
        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        grad = QLinearGradient(0.0, 0.0, 0.0, rect.height())
        grad.setColorAt(0.0, QColor(31, 36, 46, 246))
        grad.setColorAt(1.0, QColor(24, 27, 34, 248))
        p.fillPath(path, grad)
        p.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
        p.drawPath(path)
        p.end()


class _GlowingStatusBadge(QWidget):
    """Crisp QPainter vector icon badge (mic / pen / sparkle / phone / bolt / check / alert / pause)."""

    def __init__(self, size: int = 38, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._kind = "dot"
        self._bg = QColor("#2563EB")
        self._glow = QColor(59, 130, 246, 110)
        self._rounded_square = False

    def configure(self, glyph: str, bg_hex: str, glow_rgba: Tuple[int, int, int, int], *, rounded_square: bool = False) -> None:
        self._kind = glyph
        self._bg = QColor(bg_hex)
        self._glow = QColor(*glow_rgba)
        self._rounded_square = rounded_square
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        cx, cy = w / 2.0, h / 2.0
        rg = QRadialGradient(QPointF(cx, cy), w * 0.52)
        rg.setColorAt(0.0, self._glow)
        rg.setColorAt(1.0, QColor(self._glow.red(), self._glow.green(), self._glow.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rg)
        p.drawEllipse(QPointF(cx, cy), w * 0.5, h * 0.5)

        p.setBrush(self._bg)
        inner = QRectF(3.5, 3.5, w - 7.0, h - 7.0)
        if self._rounded_square:
            p.drawRoundedRect(inner, 10.0, 10.0)
        else:
            p.drawEllipse(inner)

        # Draw crisp white vector iconography (zero fuzzy system emojis!)
        pen = QPen(QColor("#FFFFFF"), 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        u = (w - 7.0) / 30.0
        k = self._kind
        if k in ("🎤", "mic"):
            p.drawRoundedRect(QRectF(cx - 3.2 * u, cy - 7.0 * u, 6.4 * u, 10.0 * u), 3.2 * u, 3.2 * u)
            p.drawArc(QRectF(cx - 6.0 * u, cy - 3.0 * u, 12.0 * u, 9.5 * u), 180 * 16, 180 * 16)
            p.drawLine(QPointF(cx, cy + 6.5 * u), QPointF(cx, cy + 8.8 * u))
        elif k in ("✎", "pen"):
            p.drawLine(QPointF(cx - 5.5 * u, cy + 5.5 * u), QPointF(cx + 4.5 * u, cy - 4.5 * u))
            p.drawLine(QPointF(cx + 4.5 * u, cy - 4.5 * u), QPointF(cx + 6.3 * u, cy - 2.7 * u))
            p.drawLine(QPointF(cx + 6.3 * u, cy - 2.7 * u), QPointF(cx - 3.7 * u, cy + 7.3 * u))
            p.drawLine(QPointF(cx - 3.7 * u, cy + 7.3 * u), QPointF(cx - 6.5 * u, cy + 6.5 * u))
        elif k in ("✓", "check"):
            p.setPen(QPen(QColor("#FFFFFF"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawLine(QPointF(cx - 5.5 * u, cy + 0.5 * u), QPointF(cx - 1.5 * u, cy + 4.8 * u))
            p.drawLine(QPointF(cx - 1.5 * u, cy + 4.8 * u), QPointF(cx + 6.0 * u, cy - 4.5 * u))
        elif k in ("!", "alert"):
            p.setPen(QPen(QColor("#FFFFFF"), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx, cy - 6.0 * u), QPointF(cx, cy + 1.5 * u))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FFFFFF"))
            p.drawEllipse(QPointF(cx, cy + 5.5 * u), 1.5 * u, 1.5 * u)
        elif k in ("‖", "pause"):
            p.setPen(QPen(QColor("#FFFFFF"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx - 3.2 * u, cy - 5.0 * u), QPointF(cx - 3.2 * u, cy + 5.0 * u))
            p.drawLine(QPointF(cx + 3.2 * u, cy - 5.0 * u), QPointF(cx + 3.2 * u, cy + 5.0 * u))
        elif k in ("⚡", "bolt"):
            from PyQt6.QtGui import QPolygonF
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FFFFFF"))
            poly = QPolygonF([
                QPointF(cx + 1.5 * u, cy - 7.5 * u),
                QPointF(cx - 5.2 * u, cy + 0.8 * u),
                QPointF(cx - 0.5 * u, cy + 0.8 * u),
                QPointF(cx - 1.8 * u, cy + 7.5 * u),
                QPointF(cx + 5.2 * u, cy - 0.8 * u),
                QPointF(cx + 0.5 * u, cy - 0.8 * u),
            ])
            p.drawPolygon(poly)
        elif k in ("☎", "phone"):
            from PyQt6.QtGui import QPolygonF
            p.setPen(QPen(QColor("#FFFFFF"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            path = QPainterPath()
            path.moveTo(cx - 5.5 * u, cy - 5.0 * u)
            path.cubicTo(cx - 6.5 * u, cy + 2.0 * u, cx - 1.5 * u, cy + 6.8 * u, cx + 5.5 * u, cy + 5.5 * u)
            p.drawPath(path)
            p.drawEllipse(QPointF(cx - 5.0 * u, cy - 5.0 * u), 1.6 * u, 1.6 * u)
            p.drawEllipse(QPointF(cx + 5.0 * u, cy + 5.0 * u), 1.6 * u, 1.6 * u)
        elif k in ("✦", "sparkle"):
            from PyQt6.QtGui import QPolygonF
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FFFFFF"))
            s_out = 7.2 * u
            s_in = 2.2 * u
            pts = [
                QPointF(cx, cy - s_out), QPointF(cx + s_in, cy - s_in),
                QPointF(cx + s_out, cy), QPointF(cx + s_in, cy + s_in),
                QPointF(cx, cy + s_out), QPointF(cx - s_in, cy + s_in),
                QPointF(cx - s_out, cy), QPointF(cx - s_in, cy - s_in),
            ]
            p.drawPolygon(QPolygonF(pts))
        else:
            p.drawText(inner, Qt.AlignmentFlag.AlignCenter, k)
        p.end()


class _WaveformStrip(QWidget):
    """Smooth VoiceOS blue dot/bar audio waveform strip; animates only while active."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(148, 26)
        self._levels: Deque[float] = deque([0.05] * 21, maxlen=21)
        self._phase = 0.0
        self._thinking = False

    def push_level(self, level: float) -> None:
        val = max(0.05, min(1.0, float(level)))
        self._levels.append(val)
        self.update()

    def set_thinking(self, active: bool) -> None:
        self._thinking = bool(active)
        self.update()

    def advance(self, dt: float) -> None:
        self._phase = (self._phase + dt * 5.2) % math.tau
        if self._thinking:
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        h_mid = self.height() / 2.0
        if self._thinking:
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(3):
                a = 100 + int(155 * (0.5 + 0.5 * math.sin(self._phase - i * 0.9)))
                p.setBrush(QColor(96, 165, 250, a))
                p.drawEllipse(QPointF(16 + i * 14, h_mid), 3.3, 3.3)
        else:
            # Real microphone amplitude only — flat minimal dots when quiet, zero fake animation!
            p.setPen(QPen(QColor("#4F93FF"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            vals = list(self._levels)
            n = len(vals)
            step = (self.width() - 10.0) / max(1, n - 1)
            for i, v in enumerate(vals):
                center_weight = 1.0 - 0.52 * abs((i - (n - 1) / 2.0) / ((n - 1) / 2.0))
                amp = 1.4 if v <= 0.08 else max(1.6, 10.5 * v * center_weight)
                x = 5.0 + i * step
                p.drawLine(QPointF(x, h_mid - amp), QPointF(x, h_mid + amp))
        p.end()


class _StepperRow(QWidget):
    """Compact 3-step execution progress stepper (e.g. Open App — Search — Call)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(28)
        self._steps: List[str] = ["Open App", "Search", "Call"]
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
        fm = p.fontMetrics()
        f = p.font()
        f.setPointSize(8)
        p.setFont(f)

        for i, label in enumerate(self._steps):
            x = i * col_w + 8.0
            done = i < self._active_idx
            curr = i == self._active_idx
            # Circle dot
            if done:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#3B82F6"))
                p.drawEllipse(QPointF(x + 8, cy), 8.0, 8.0)
                p.setPen(QColor("#FFFFFF"))
                p.drawText(QRectF(x, cy - 8, 16, 16), Qt.AlignmentFlag.AlignCenter, "✓")
            elif curr:
                p.setPen(QPen(QColor("#60A5FA"), 1.6))
                p.setBrush(QColor(59, 130, 246, 70))
                p.drawEllipse(QPointF(x + 8, cy), 8.5, 8.5)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#FFFFFF"))
                p.drawEllipse(QPointF(x + 8, cy), 3.0, 3.0)
            else:
                p.setPen(QPen(QColor(255, 255, 255, 55), 1.2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(x + 8, cy), 7.5, 7.5)

            p.setPen(QColor("#F1F5F9" if (done or curr) else "#94A3B8"))
            tx = x + 22.0
            p.drawText(QRectF(tx, cy - 10, col_w - 30.0, 20.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)

            if i < n - 1:
                tw = fm.horizontalAdvance(label)
                lx1 = min(tx + tw + 8.0, (i + 1) * col_w - 10.0)
                lx2 = (i + 1) * col_w + 2.0
                if lx2 > lx1 + 4:
                    p.setPen(QPen(QColor("#3B82F6" if done else "#475569"), 1.4))
                    p.drawLine(QPointF(lx1, cy), QPointF(lx2, cy))
        p.end()


class FloatingVoicePill(QWidget):
    """Dynamic VoiceOS-inspired rounded dark floating overlay (zero square corners)."""

    cancel_requested = pyqtSignal()
    pause_requested = pyqtSignal()
    confirm_requested = pyqtSignal(str)
    retry_requested = pyqtSignal()
    open_dashboard_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state: FloatingState = FloatingState.IDLE
        self._reduced_motion: bool = False
        self._on_confirm: Optional[Callable[[str], None]] = None
        self._on_cancel: Optional[Callable[[], None]] = None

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
        outer.setContentsMargins(6, 6, 6, 6)
        outer.setSpacing(6)

        # Top pill / primary card
        self.card = _RoundedDarkSurface(radius=24.0, parent=self)
        self.card.setStyleSheet(_FLOATING_QSS)
        outer.addWidget(self.card)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(8)

        # Header row
        top = QHBoxLayout()
        top.setSpacing(10)
        self.badge_icon = _GlowingStatusBadge(38, self.card)
        top.addWidget(self.badge_icon)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.title_lbl = QLabel("Listening...")
        self.title_lbl.setObjectName("FloatTitle")
        self.title_lbl.setTextFormat(Qt.TextFormat.PlainText)
        title_col.addWidget(self.title_lbl)

        self.sub_inline_lbl = QLabel("")
        self.sub_inline_lbl.setObjectName("FloatSub")
        self.sub_inline_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.sub_inline_lbl.hide()
        title_col.addWidget(self.sub_inline_lbl)

        self.wave = _WaveformStrip(self.card)
        title_col.addWidget(self.wave)
        top.addLayout(title_col, 1)

        self.target_badge = QLabel("")
        self.target_badge.setObjectName("FloatBadge")
        self.target_badge.hide()
        top.addWidget(self.target_badge)

        self.pause_btn = QPushButton("‖")
        self.pause_btn.setObjectName("FloatIconBtn")
        self.pause_btn.setToolTip("Pause")
        self.pause_btn.clicked.connect(lambda: self.pause_requested.emit())
        self.pause_btn.hide()
        top.addWidget(self.pause_btn)

        self.close_btn = QPushButton("×")
        self.close_btn.setObjectName("FloatIconBtn")
        self.close_btn.setToolTip("Close / Cancel")
        self.close_btn.clicked.connect(self._handle_cancel)
        top.addWidget(self.close_btn)
        lay.addLayout(top)

        # Progress bar (Writing / Searching)
        self.progress = QProgressBar()
        self.progress.setObjectName("FloatProgress")
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 100)
        self.progress.hide()
        lay.addWidget(self.progress)

        # Inner highlight box (for Confirmation contact tile / Writing preview)
        self.inner_box = QFrame()
        self.inner_box.setObjectName("FloatInnerBox")
        ib_lay = QVBoxLayout(self.inner_box)
        ib_lay.setContentsMargins(12, 10, 12, 10)
        ib_lay.setSpacing(4)
        self.sub_lbl = QLabel("")
        self.sub_lbl.setObjectName("FloatSub")
        self.sub_lbl.setWordWrap(True)
        self.sub_lbl.setTextFormat(Qt.TextFormat.PlainText)
        ib_lay.addWidget(self.sub_lbl)
        self.inner_box.hide()
        lay.addWidget(self.inner_box)

        # Stepper (Executing...)
        self.stepper = _StepperRow(self.card)
        self.stepper.hide()
        lay.addWidget(self.stepper)

        # Optional editable input (Writing / Confirmation param)
        self.param_edit = QLineEdit()
        self.param_edit.setObjectName("FloatEdit")
        self.param_edit.hide()
        lay.addWidget(self.param_edit)

        # Action buttons row
        self.action_row = QHBoxLayout()
        self.action_row.setSpacing(10)
        self.action_stretch = self.action_row.addStretch(1)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("FloatBtn")
        self.cancel_btn.setMinimumHeight(38)
        self.cancel_btn.clicked.connect(self._handle_cancel)
        self.confirm_btn = QPushButton("Confirm")
        self.confirm_btn.setObjectName("FloatPrimary")
        self.confirm_btn.setMinimumHeight(38)
        self.confirm_btn.clicked.connect(self._handle_confirm)
        self.retry_btn = QPushButton("Try Again")
        self.retry_btn.setObjectName("FloatPrimary")
        self.retry_btn.setMinimumHeight(38)
        self.retry_btn.clicked.connect(lambda: self.retry_requested.emit())
        self.view_btn = QPushButton("View")
        self.view_btn.setObjectName("FloatPrimary")
        self.view_btn.setMinimumHeight(36)
        self.view_btn.clicked.connect(lambda: self.open_dashboard_requested.emit())
        self.action_row.addWidget(self.cancel_btn)
        self.action_row.addWidget(self.confirm_btn)
        self.action_row.addWidget(self.retry_btn)
        self.action_row.addWidget(self.view_btn)
        lay.addLayout(self.action_row)
        self._set_action_buttons(confirm=False, cancel=False, retry=False, view=False)

        # Stacked live transcript card (VoiceOS stacked pill reference)
        self.transcript_card = _RoundedDarkSurface(radius=20.0, parent=self)
        self.transcript_card.setStyleSheet(_FLOATING_QSS)
        tc_lay = QVBoxLayout(self.transcript_card)
        tc_lay.setContentsMargins(18, 13, 16, 12)
        tc_lay.setSpacing(10)

        self.transcript_lbl = QLabel("")
        self.transcript_lbl.setObjectName("FloatTranscript")
        self.transcript_lbl.setWordWrap(True)
        self.transcript_lbl.setTextFormat(Qt.TextFormat.PlainText)
        tc_lay.addWidget(self.transcript_lbl)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)
        self.meta_lbl = QLabel("Voice   |   Act on desktop")
        self.meta_lbl.setObjectName("FloatMeta")
        meta_row.addWidget(self.meta_lbl)
        meta_row.addStretch(1)
        self.shortcut_chip = QLabel("Alt + Space")
        self.shortcut_chip.setObjectName("FloatChip")
        meta_row.addWidget(self.shortcut_chip)
        tc_lay.addLayout(meta_row)
        self.transcript_card.hide()
        outer.addWidget(self.transcript_card)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(lambda: self.wave.advance(0.016))

        self._auto_collapse = QTimer(self)
        self._auto_collapse.setSingleShot(True)
        self._auto_collapse.timeout.connect(lambda: self.set_state(FloatingState.IDLE))

        self._set_size_animated(224)
        self.hide()

    def current_state(self) -> FloatingState:
        return self._state

    def is_animating(self) -> bool:
        return self._anim_timer.isActive()

    def set_reduced_motion(self, reduced: bool) -> None:
        self._reduced_motion = bool(reduced)

    def push_audio_level(self, level: float) -> None:
        if self._state == FloatingState.LISTENING:
            self.wave.push_level(level)

    def _set_action_buttons(self, *, confirm: bool, cancel: bool, retry: bool, view: bool = False, split_full: bool = False) -> None:
        self.confirm_btn.setVisible(confirm)
        self.cancel_btn.setVisible(cancel)
        self.retry_btn.setVisible(retry)
        self.view_btn.setVisible(view)
        if split_full:
            self.action_row.setStretch(0, 0)
            self.action_row.setStretchFactor(self.cancel_btn, 1)
            self.action_row.setStretchFactor(self.confirm_btn, 1)
        else:
            self.action_row.setStretch(0, 1)
            self.action_row.setStretchFactor(self.cancel_btn, 0)
            self.action_row.setStretchFactor(self.confirm_btn, 0)

    def _set_size_animated(self, target_w: int) -> None:
        self.setMinimumWidth(target_w)
        self.setMaximumWidth(target_w)
        self.adjustSize()

    def _position_top_center(self) -> None:
        from PyQt6.QtWidgets import QApplication
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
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
    ) -> None:
        st = state if isinstance(state, FloatingState) else FloatingState(str(state).lower())
        self._state = st
        self._on_confirm = on_confirm
        self._on_cancel = on_cancel
        self._auto_collapse.stop()
        self._anim_timer.stop()

        if st == FloatingState.IDLE:
            self.wave.set_thinking(False)
            self.inner_box.hide()
            self.transcript_card.hide()
            self.stepper.hide()
            self.progress.hide()
            self.param_edit.hide()
            self.target_badge.hide()
            self.pause_btn.hide()
            self.sub_inline_lbl.hide()
            self._set_action_buttons(confirm=False, cancel=False, retry=False, view=False)
            self.hide()
            return

        # Reset optional widgets before configuring active state
        self.transcript_card.hide()
        self.inner_box.hide()
        self.stepper.hide()
        self.progress.hide()
        self.param_edit.hide()
        self.pause_btn.hide()
        self.sub_inline_lbl.hide()

        if target_app:
            self.target_badge.setText(target_app)
            self.target_badge.show()
        else:
            self.target_badge.hide()

        self.confirm_btn.setText(confirm_label or "Confirm")

        if st == FloatingState.LISTENING:
            self.card.set_radius(30.0)
            self.badge_icon.configure("🎤", "#2563EB", (59, 130, 246, 145), rounded_square=False)
            self.wave.set_thinking(False)
            self.wave.show()
            self.pause_btn.show()
            self.title_lbl.setText(title or "Listening...")
            self._set_action_buttons(confirm=False, cancel=False, retry=False)
            if detail:
                self.transcript_lbl.setText(detail)
                self.transcript_card.show()
                self._set_size_animated(392)
            else:
                self._set_size_animated(320)
            # Zero wasteful animation loop when quiet (updates strictly on push_audio_level)
        elif st == FloatingState.THINKING:
            self.card.set_radius(24.0)
            self.badge_icon.configure("✦", "#2563EB", (96, 165, 250, 125), rounded_square=False)
            self.wave.set_thinking(True)
            self.wave.show()
            self.title_lbl.setText(title or "Thinking")
            self._set_action_buttons(confirm=False, cancel=False, retry=False)
            self._set_size_animated(218)
            if not self._reduced_motion:
                self._anim_timer.start()
        elif st == FloatingState.WRITING:
            self.card.set_radius(20.0)
            self.badge_icon.configure("✎", "#2563EB", (59, 130, 246, 125), rounded_square=True)
            self.wave.hide()
            self.title_lbl.setText(title or "Writing...")
            if progress is not None:
                self.progress.setRange(0, 100)
                self.progress.setValue(max(0, min(100, int(progress))))
            else:
                self.progress.setRange(0, 0)  # honest indeterminate when real % unavailable
            self.progress.show()
            if detail:
                self.sub_lbl.setText(detail)
                self.inner_box.show()
            if editable_text is not None:
                self.param_edit.setText(editable_text)
                self.param_edit.show()
            self.confirm_btn.setText(confirm_label if confirm_label != "Confirm" else "↵ Insert (Enter)")
            self._set_action_buttons(confirm=bool(on_confirm), cancel=True, retry=False)
            self._set_size_animated(388)
        elif st == FloatingState.EXECUTING:
            self.card.set_radius(20.0)
            self.badge_icon.configure("⚡", "#2563EB", (59, 130, 246, 120), rounded_square=True)
            self.wave.hide()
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
            self._set_size_animated(360)
            if not self._reduced_motion:
                self._anim_timer.start()
        elif st == FloatingState.CONFIRMATION:
            self.card.set_radius(22.0)
            self.badge_icon.configure("☎" if "call" in title.lower() else "?", "#2563EB", (59, 130, 246, 145), rounded_square=True)
            self.wave.hide()
            self.title_lbl.setText(title or "Confirmation required")
            if detail:
                self.sub_lbl.setText(detail)
                self.inner_box.show()
            if editable_text is not None:
                self.param_edit.setText(editable_text)
                self.param_edit.show()
            self.confirm_btn.setText(confirm_label if confirm_label != "Confirm" else "Confirm")
            self._set_action_buttons(confirm=True, cancel=True, retry=False, split_full=True)
            self._set_size_animated(408)
        elif st == FloatingState.COMPLETED:
            self.card.set_radius(20.0)
            self.badge_icon.configure("✓", "#16A34A", (34, 197, 94, 120), rounded_square=True)
            self.wave.hide()
            self.title_lbl.setText(title or "Completed")
            if detail:
                self.sub_inline_lbl.setText(detail)
                self.sub_inline_lbl.show()
            self._set_action_buttons(confirm=False, cancel=False, retry=False, view=bool(detail))
            self._set_size_animated(332 if detail else 224)
            self._auto_collapse.start(int(auto_collapse_ms or 2800))
        elif st == FloatingState.ERROR:
            self.card.set_radius(20.0)
            self.badge_icon.configure("!", "#DC2626", (239, 68, 68, 125), rounded_square=False)
            self.wave.hide()
            self.title_lbl.setText(title or "Action Failed")
            if detail:
                self.sub_inline_lbl.setText(detail)
                self.sub_inline_lbl.show()
            self._set_action_buttons(confirm=False, cancel=True, retry=True)
            self._set_size_animated(360)
        elif st == FloatingState.CANCELLED:
            self.card.set_radius(20.0)
            self.badge_icon.configure("‖", "#4B5563", (148, 163, 184, 70), rounded_square=True)
            self.wave.hide()
            self.title_lbl.setText(title or "Action Cancelled")
            if detail:
                self.sub_inline_lbl.setText(detail)
                self.sub_inline_lbl.show()
            self._set_action_buttons(confirm=False, cancel=False, retry=False)
            self._set_size_animated(310 if detail else 228)
            self._auto_collapse.start(int(auto_collapse_ms or 2200))

        self._position_top_center()
        self.show()

    def _handle_confirm(self) -> None:
        val = self.param_edit.text() if self.param_edit.isVisible() else ""
        cb = self._on_confirm
        self._on_confirm = None
        self.confirm_requested.emit(val)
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
# Compact Contextual Notification Toast Stack (True Rounded Dark Charcoal)
# ---------------------------------------------------------------------------
_CAT_STYLE: Dict[str, Tuple[str, str, Tuple[int, int, int, int]]] = {
    "listening": ("🎤", "#2563EB", (59, 130, 246, 120)),
    "writing": ("✎", "#2563EB", (59, 130, 246, 120)),
    "searching": ("⌕", "#2563EB", (59, 130, 246, 120)),
    "executing": ("⚡", "#2563EB", (59, 130, 246, 115)),
    "confirmation": ("?", "#D97706", (245, 158, 11, 115)),
    "completed": ("✓", "#16A34A", (34, 197, 94, 115)),
    "failed": ("!", "#DC2626", (239, 68, 68, 120)),
    "cancelled": ("‖", "#4B5563", (148, 163, 184, 70)),
}


class ContextualToast(QWidget):
    """Single non-intrusive dark charcoal contextual toast with zero square corners."""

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
        outer.setContentsMargins(4, 4, 4, 4)
        card = _RoundedDarkSurface(radius=18.0, parent=self)
        outer.addWidget(card)
        lay = QHBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        glyph, bg_hex, glow_rgba = _CAT_STYLE.get(self.category, _CAT_STYLE["executing"])
        badge = _GlowingStatusBadge(32, card)
        badge.configure(glyph, bg_hex, glow_rgba, rounded_square=(self.category != "failed"))
        lay.addWidget(badge)

        lbl = QLabel(self.text_value)
        lbl.setStyleSheet("color:#F8FAFC; font-size:9pt; font-weight:500; background:transparent; border:none;")
        lbl.setTextFormat(Qt.TextFormat.PlainText)
        lbl.setWordWrap(True)
        lay.addWidget(lbl, 1)

        close_b = QPushButton("×")
        close_b.setStyleSheet(
            "QPushButton { background:transparent; color:#94A3B8; border:none; border-radius:10px; font-size:10pt; padding:0px; }"
            "QPushButton:hover { color:#FFFFFF; background:rgba(255,255,255,0.12); }"
        )
        close_b.setFixedSize(22, 22)
        close_b.clicked.connect(self.dismiss)
        lay.addWidget(close_b)

        self.setFixedWidth(328)
        self.adjustSize()

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.dismiss)
        if auto_hide_ms > 0:
            self._hide_timer.start(int(auto_hide_ms))

    def dismiss(self) -> None:
        self._hide_timer.stop()
        self.hide()
        self.dismissed.emit(self)


class ContextualNotificationManager:
    """Deduplicating, bounded (max 2 visible) dark-charcoal notification stack."""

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
        from PyQt6.QtWidgets import QApplication
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        y = geo.bottom() - 20
        for toast in reversed(self._toasts):
            x = geo.right() - toast.width() - 20
            y -= toast.height()
            toast.move(x, y)
            y -= 8
