"""core/floating_ui.py
VoiceOS-inspired compact floating interaction pill & dark charcoal contextual
popup notification cards (#202124) — independent of the main dashboard.

States:
  IDLE         -> minimal / hidden, 0 Hz idle animation
  LISTENING    -> compact pill (140-200 px), mic icon, audio waveform, live transcript, cancel
  THINKING     -> minimal 3-dot pulse pill
  WRITING      -> expanded card (300-420 px), target app badge, live preview & edit/review
  EXECUTING    -> concise current operation + immediate cancel
  CONFIRMATION -> expanded card (300-420 px), actual target/action, editable param, Confirm/Cancel
  COMPLETED    -> verified success only, auto-collapses
  ERROR        -> honest failure explanation + recovery button
"""

from __future__ import annotations

import math
import time
from collections import deque
from enum import Enum
from typing import Callable, Deque, Dict, List, Optional

from PyQt6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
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


_FLOATING_QSS = """
QFrame#FloatingPillCard {
    background-color: #202124;
    border: 1px solid #35373C;
    border-radius: 18px;
}
QLabel#FloatTitle {
    color: #F8F9FA;
    font-size: 9.5pt;
    font-weight: 600;
    background: transparent;
}
QLabel#FloatSub {
    color: #9AA0A6;
    font-size: 8.6pt;
    background: transparent;
}
QLabel#FloatBadge {
    color: #8AB4F8;
    background-color: rgba(66, 133, 244, 0.16);
    border-radius: 8px;
    padding: 2px 7px;
    font-size: 7.8pt;
    font-weight: 600;
}
QLineEdit#FloatEdit {
    background-color: #2D2F34;
    color: #F8F9FA;
    border: 1px solid #44474E;
    border-radius: 9px;
    padding: 5px 8px;
    font-size: 8.8pt;
}
QPushButton#FloatBtn {
    background-color: #303237;
    color: #F1F3F4;
    border: 1px solid #44474E;
    border-radius: 9px;
    padding: 4px 10px;
    font-size: 8.5pt;
    font-weight: 500;
}
QPushButton#FloatBtn:hover {
    background-color: #3C4043;
}
QPushButton#FloatPrimary {
    background-color: #4285F4;
    color: #FFFFFF;
    border: 1px solid #4285F4;
    border-radius: 9px;
    padding: 4px 12px;
    font-size: 8.5pt;
    font-weight: 600;
}
QPushButton#FloatPrimary:hover {
    background-color: #3367D6;
}
QPushButton#FloatIconBtn {
    background: transparent;
    color: #9AA0A6;
    border: none;
    border-radius: 10px;
    padding: 2px 6px;
    font-size: 10pt;
}
QPushButton#FloatIconBtn:hover {
    background-color: #303237;
    color: #F8F9FA;
}
"""


class _WaveformStrip(QWidget):
    """Minimal 7-bar audio waveform strip; animates only while active."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(44, 20)
        self._levels: Deque[float] = deque([0.08] * 7, maxlen=7)
        self._phase = 0.0
        self._thinking = False

    def push_level(self, level: float) -> None:
        self._levels.append(max(0.05, min(1.0, float(level))))
        self.update()

    def set_thinking(self, active: bool) -> None:
        self._thinking = bool(active)
        self.update()

    def advance(self, dt: float) -> None:
        self._phase = (self._phase + dt * 6.0) % math.tau
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._thinking:
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(3):
                a = 110 + int(145 * (0.5 + 0.5 * math.sin(self._phase - i * 0.9)))
                p.setBrush(QColor(138, 180, 248, a))
                p.drawEllipse(QPointF(10 + i * 12, 10), 3.0, 3.0)
        else:
            p.setPen(QPen(QColor("#4285F4"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            vals = list(self._levels)
            for i, v in enumerate(vals):
                x = 5 + i * 5.6
                h = 2.0 + 7.2 * v
                p.drawLine(QPointF(x, 10.0 - h), QPointF(x, 10.0 + h))
        p.end()


class FloatingVoicePill(QWidget):
    """Compact dynamic VoiceOS-inspired floating overlay independent of main window."""

    cancel_requested = pyqtSignal()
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
        outer.setContentsMargins(0, 0, 0, 0)
        self.card = QFrame(self)
        self.card.setObjectName("FloatingPillCard")
        self.card.setStyleSheet(_FLOATING_QSS)
        outer.addWidget(self.card)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(14, 9, 12, 9)
        lay.setSpacing(6)

        # Compact Top Row
        top = QHBoxLayout()
        top.setSpacing(8)
        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color:#4285F4; font-size:9pt; background:transparent;")
        top.addWidget(self.status_dot)

        self.wave = _WaveformStrip(self.card)
        top.addWidget(self.wave)

        self.title_lbl = QLabel("Ready")
        self.title_lbl.setObjectName("FloatTitle")
        self.title_lbl.setTextFormat(Qt.TextFormat.PlainText)
        top.addWidget(self.title_lbl, 1)

        self.target_badge = QLabel("")
        self.target_badge.setObjectName("FloatBadge")
        self.target_badge.hide()
        top.addWidget(self.target_badge)

        self.close_btn = QPushButton("×")
        self.close_btn.setObjectName("FloatIconBtn")
        self.close_btn.setToolTip("Cancel")
        self.close_btn.clicked.connect(self._handle_cancel)
        top.addWidget(self.close_btn)
        lay.addLayout(top)

        # Expandable Body (Writing / Confirmation / Error detail)
        self.sub_lbl = QLabel("")
        self.sub_lbl.setObjectName("FloatSub")
        self.sub_lbl.setWordWrap(True)
        self.sub_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.sub_lbl.hide()
        lay.addWidget(self.sub_lbl)

        self.param_edit = QLineEdit()
        self.param_edit.setObjectName("FloatEdit")
        self.param_edit.hide()
        lay.addWidget(self.param_edit)

        self.action_row = QHBoxLayout()
        self.action_row.setSpacing(6)
        self.action_row.addStretch(1)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("FloatBtn")
        self.cancel_btn.clicked.connect(self._handle_cancel)
        self.confirm_btn = QPushButton("Confirm")
        self.confirm_btn.setObjectName("FloatPrimary")
        self.confirm_btn.clicked.connect(self._handle_confirm)
        self.retry_btn = QPushButton("Retry")
        self.retry_btn.setObjectName("FloatPrimary")
        self.retry_btn.clicked.connect(lambda: self.retry_requested.emit())
        self.action_row.addWidget(self.cancel_btn)
        self.action_row.addWidget(self.confirm_btn)
        self.action_row.addWidget(self.retry_btn)
        lay.addLayout(self.action_row)
        self._set_action_buttons(confirm=False, cancel=False, retry=False)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(lambda: self.wave.advance(0.016))

        self._auto_collapse = QTimer(self)
        self._auto_collapse.setSingleShot(True)
        self._auto_collapse.timeout.connect(lambda: self.set_state(FloatingState.IDLE))

        self.setFixedWidth(168)
        self._set_size_animated(168)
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

    def _set_action_buttons(self, *, confirm: bool, cancel: bool, retry: bool) -> None:
        self.confirm_btn.setVisible(confirm)
        self.cancel_btn.setVisible(cancel)
        self.retry_btn.setVisible(retry)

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
            self.sub_lbl.hide()
            self.param_edit.hide()
            self.target_badge.hide()
            self._set_action_buttons(confirm=False, cancel=False, retry=False)
            self.hide()
            return

        # Default focus behavior: NEVER steal focus unless user clicks/activates confirmation
        color_map = {
            FloatingState.LISTENING: "#4285F4",
            FloatingState.THINKING: "#8AB4F8",
            FloatingState.WRITING: "#4285F4",
            FloatingState.EXECUTING: "#FBBC04",
            FloatingState.CONFIRMATION: "#F59E0B",
            FloatingState.COMPLETED: "#34A853",
            FloatingState.ERROR: "#EA4335",
        }
        self.status_dot.setStyleSheet(f"color:{color_map[st]}; font-size:9pt; background:transparent;")

        if target_app:
            self.target_badge.setText(target_app)
            self.target_badge.show()
        else:
            self.target_badge.hide()

        if st == FloatingState.LISTENING:
            self.wave.set_thinking(False)
            self.wave.show()
            self.title_lbl.setText(title or "Listening...")
            self.sub_lbl.setVisible(bool(detail))
            self.sub_lbl.setText(detail)
            self.param_edit.hide()
            self._set_action_buttons(confirm=False, cancel=False, retry=False)
            self._set_size_animated(196 if not detail else 320)
        elif st == FloatingState.THINKING:
            self.wave.set_thinking(True)
            self.wave.show()
            self.title_lbl.setText(title or "Thinking")
            self.sub_lbl.hide()
            self.param_edit.hide()
            self._set_action_buttons(confirm=False, cancel=False, retry=False)
            self._set_size_animated(188)
            if not self._reduced_motion:
                self._anim_timer.start()
        elif st == FloatingState.WRITING:
            self.wave.hide()
            self.title_lbl.setText(title or "Writing...")
            self.sub_lbl.setVisible(bool(detail))
            self.sub_lbl.setText(detail)
            self.param_edit.setVisible(editable_text is not None)
            if editable_text is not None:
                self.param_edit.setText(editable_text)
            self._set_action_buttons(confirm=bool(on_confirm), cancel=True, retry=False)
            self._set_size_animated(360)
        elif st == FloatingState.EXECUTING:
            self.wave.set_thinking(True)
            self.wave.show()
            self.title_lbl.setText(title or "Working...")
            self.sub_lbl.setVisible(bool(detail))
            self.sub_lbl.setText(detail)
            self.param_edit.hide()
            self._set_action_buttons(confirm=False, cancel=True, retry=False)
            self._set_size_animated(300 if detail else 220)
            if not self._reduced_motion:
                self._anim_timer.start()
        elif st == FloatingState.CONFIRMATION:
            self.wave.hide()
            self.title_lbl.setText(title or "Confirmation required")
            self.sub_lbl.setVisible(bool(detail))
            self.sub_lbl.setText(detail)
            self.param_edit.setVisible(editable_text is not None)
            if editable_text is not None:
                self.param_edit.setText(editable_text)
            self._set_action_buttons(confirm=True, cancel=True, retry=False)
            self._set_size_animated(380)
        elif st == FloatingState.COMPLETED:
            self.wave.hide()
            self.title_lbl.setText(title or "Done")
            self.sub_lbl.setVisible(bool(detail))
            self.sub_lbl.setText(detail)
            self.param_edit.hide()
            self._set_action_buttons(confirm=False, cancel=False, retry=False)
            self._set_size_animated(260 if detail else 184)
            self._auto_collapse.start(int(auto_collapse_ms or 2400))
        elif st == FloatingState.ERROR:
            self.wave.hide()
            self.title_lbl.setText(title or "Action failed")
            self.sub_lbl.setVisible(bool(detail))
            self.sub_lbl.setText(detail)
            self.param_edit.hide()
            self._set_action_buttons(confirm=False, cancel=True, retry=True)
            self._set_size_animated(340)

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
# Compact Contextual Notification Toast Stack (Dark Charcoal #202124)
# ---------------------------------------------------------------------------
_CAT_ICON: Dict[str, tuple[str, str]] = {
    "listening": ("●", "#4285F4"),
    "writing": ("✎", "#8AB4F8"),
    "searching": ("⌕", "#8AB4F8"),
    "executing": ("▸", "#FBBC04"),
    "confirmation": ("?", "#F59E0B"),
    "completed": ("✓", "#34A853"),
    "failed": ("!", "#EA4335"),
    "cancelled": ("×", "#9AA0A6"),
}


class ContextualToast(QWidget):
    """Single non-intrusive dark charcoal contextual notification toast."""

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
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame(self)
        card.setStyleSheet(
            "QFrame { background:#202124; border:1px solid #35373C; border-radius:14px; }"
            "QLabel { color:#F8F9FA; font-size:9pt; background:transparent; border:none; }"
        )
        outer.addWidget(card)
        lay = QHBoxLayout(card)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(8)
        glyph, col = _CAT_ICON.get(self.category, ("●", "#4285F4"))
        ic = QLabel(glyph)
        ic.setStyleSheet(f"color:{col}; font-weight:700; font-size:10pt;")
        lay.addWidget(ic)
        lbl = QLabel(self.text_value)
        lbl.setTextFormat(Qt.TextFormat.PlainText)
        lbl.setWordWrap(True)
        lay.addWidget(lbl, 1)

        self.setFixedWidth(310)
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
        # Deduplicate identical rapid notifications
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
