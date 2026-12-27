"""workspace_ui.py
Pure-White Productivity Workspace for J.A.R.V.I.S.

Design & Architecture Guarantees:
- Shared light palette: white canvases, neutral cards, slate text, blue controls,
  and a golden-orange orb. Colors are centralized in core.design_tokens.
- Zero black surfaces, zero purple accents, zero neon/cyberpunk styling.
- Four coordinated zones for seamless J.A.R.V.I.S AI productivity:
    A. Left Navigation Rail (14 clean destinations)
    B. Chat Navigation Sidebar (Folders, Board/Agent chats, search, rename/pin/archive/delete)
    C. Central Stage (Pure White Conversation with inline Frames & Composer + 13 views + Expanded Frame)
    D. Right-Side Compact White Frame Cards (Create/Open/Pin/Side/Expand/Minimize/Restore/Archive)
- Shares the exact backend engines, 73 registered tools, Charon Gemini Live voice,
  same-language policy, WhatsApp, and security/Outbox boundaries.
- Runs as the production main window for the existing runtime.
"""

from __future__ import annotations

from core import smoke_isolation as _rc_isolation

import gc
from collections import deque
from html import escape
import json
import logging
import sys
import threading
import time
import uuid
import weakref
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PyQt6 import sip
from PyQt6.QtCore import (
    QEvent,
    QSignalBlocker,
    QEasingCurve,
    QObject,
    QSize,
    Qt,
    QThread,
    QTimer,
    QUrl,
    pyqtSignal,
)
import os
from PyQt6.QtGui import QAction, QColor, QFont, QIcon, QKeySequence, QPixmap, QPixmapCache, QShortcut, QTextDocument
from PyQt6.QtWidgets import QTabWidget
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.app_icons import get_app_icon, section_icon_key
from core.boards_engine import get_boards_engine
from core.orb_widget import ConnectedActivityStrip, GoldenOrbWidget
from core.design_tokens import PALETTE, resolve_palette
from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root

logger = logging.getLogger("JARVIS.WorkspaceUI")


# ═══════════════════════════════════════════════════════════════════════════════
# PURE WHITE PREMIUM J.A.R.V.I.S PALETTE (LUMINOUS WHITE — NO BLACK, NO PURPLE)
# ═══════════════════════════════════════════════════════════════════════════════
WHITE_WORKSPACE_QSS = f"""
QMainWindow, QDialog, QWidget#WorkspaceRoot {{
    background-color: {PALETTE['app_bg']};
    color: {PALETTE['text_primary']};
    font-family: 'Segoe UI', system-ui, sans-serif;
    font-size: 10pt;
}}
QLabel, QCheckBox, QSpinBox {{
    color: {PALETTE['text_primary']};
}}
QWidget#HeaderChrome {{
    background-color: {PALETTE['app_bg']};
    border-bottom: 1px solid {PALETTE['divider']};
}}
QWidget#LeftRail {{
    background-color: {PALETTE['rail_bg']};
    border-right: 1px solid {PALETTE['divider']};
}}
QWidget#ChatSidebar {{
    background-color: {PALETTE['app_bg']};
    border-right: 1px solid {PALETTE['divider']};
}}
QWidget#CenterCanvas, QScrollArea#ChatScroll, QWidget#ChatFeedHost {{
    background-color: {PALETTE['canvas_bg']};
}}
QWidget#RightFramePane {{
    background-color: {PALETTE['rail_bg']};
    border-left: 1px solid {PALETTE['divider']};
}}
QFrame#WhiteCard, QFrame#ComposerCard, QFrame#InlineFrameCard, QFrame#UserMsgBubble {{
    background-color: {PALETTE['card_bg']};
    border: 1px solid {PALETTE['card_border']};
    border-radius: 14px;
}}
QFrame#WhiteCard:hover, QFrame#InlineFrameCard:hover {{
    border: 1px solid #C8D4E6;
}}
QFrame#ComposerCard:focus-within {{
    border: 1px solid {PALETTE['accent']};
}}
QFrame#UserMsgBubble {{
    background-color: {PALETTE['secondary_bg']};
}}
QFrame#EmptyStateCard {{
    background-color: {PALETTE['secondary_bg']};
    border: 1px dashed {PALETTE['border']};
    border-radius: 14px;
}}
QFrame#WarningBanner {{
    background-color: #FFFBEB;
    border: 1px solid #FDE68A;
    border-radius: 10px;
}}
QFrame#NavPillActive {{
    background-color: {PALETTE['selected_bg']};
    border-radius: 9px;
}}
QListWidget {{
    background-color: transparent;
    border: none;
    outline: none;
}}
QLineEdit#GlobalSearchInput {{
    border-radius: 16px;
    padding: 6px 14px;
    background-color: {PALETTE['secondary_bg']};
    border: 1px solid {PALETTE['border']};
}}
QLineEdit#GlobalSearchInput:focus {{
    background-color: {PALETTE['canvas_bg']};
    border: 1px solid {PALETTE['accent']};
}}
QListWidget::item {{
    padding: 7px 11px;
    margin: 1px 0px;
    border-radius: 9px;
    color: {PALETTE['text_primary']};
}}
QListWidget::item:hover {{
    background-color: {PALETTE['hover_bg']};
}}
QListWidget::item:selected {{
    background-color: {PALETTE['selected_bg']};
    color: {PALETTE['accent_hover']};
    font-weight: 600;
}}
QTabWidget::pane {{
    border: 1px solid {PALETTE['border']};
    border-radius: 12px;
    background-color: {PALETTE['canvas_bg']};
    top: -1px;
}}
QTabBar::tab {{
    background-color: {PALETTE['secondary_bg']};
    color: {PALETTE['text_secondary']};
    border: 1px solid {PALETTE['border']};
    border-bottom: none;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
    padding: 7px 16px;
    margin-right: 4px;
    font-weight: 500;
}}
QTabBar::tab:selected {{
    background-color: {PALETTE['canvas_bg']};
    color: {PALETTE['accent_hover']};
    font-weight: 600;
    border-bottom: 2px solid {PALETTE['accent']};
}}
QTabBar::tab:hover:!selected {{
    background-color: {PALETTE['hover_bg']};
}}
QLineEdit, QTextEdit, QComboBox, QTableWidget {{
    background-color: {PALETTE['canvas_bg']};
    color: {PALETTE['text_primary']};
    border: 1px solid {PALETTE['border']};
    border-radius: 10px;
    padding: 6px 10px;
    selection-background-color: {PALETTE['selected_bg']};
    selection-color: {PALETTE['text_primary']};
}}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus {{
    border: 1px solid {PALETTE['accent']};
}}
QHeaderView::section {{
    background-color: {PALETTE['secondary_bg']};
    color: {PALETTE['text_secondary']};
    border: none;
    border-bottom: 1px solid {PALETTE['border']};
    padding: 7px 10px;
    font-weight: 600;
}}
QPushButton {{
    background-color: {PALETTE['canvas_bg']};
    color: {PALETTE['text_primary']};
    border: 1px solid {PALETTE['border']};
    border-radius: 9px;
    padding: 6px 13px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: {PALETTE['hover_bg']};
}}
QPushButton:pressed {{
    background-color: {PALETTE['divider']};
}}
QPushButton:disabled {{
    background-color: {PALETTE['secondary_bg']};
    color: {PALETTE['text_placeholder']};
    border: 1px solid {PALETTE['divider']};
}}
QPushButton:focus {{
    border: 1px solid {PALETTE['accent']};
}}
QPushButton#PrimaryBtn {{
    background-color: {PALETTE['accent']};
    color: {PALETTE['canvas_bg']};
    border: 1px solid {PALETTE['accent']};
    font-weight: 600;
}}
QPushButton#PrimaryBtn:hover {{
    background-color: {PALETTE['accent_hover']};
}}
QPushButton#GhostBtn {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {PALETTE['text_secondary']};
    padding: 4px 8px;
}}
QPushButton#GhostBtn:hover {{
    background-color: {PALETTE['hover_bg']};
    color: {PALETTE['text_primary']};
}}
QPushButton#MiniGhostBtn {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {PALETTE['text_secondary']};
    padding: 2px 5px;
    font-size: 8.5pt;
}}
QPushButton#MiniGhostBtn:hover {{
    background-color: {PALETTE['hover_bg']};
    color: {PALETTE['text_primary']};
}}
QLabel#CardGlyphLbl {{
    color: {PALETTE['accent']};
    font-size: 11pt;
    border: none;
}}
QLabel#CardTitleLbl {{
    font-size: 9.8pt;
    font-weight: 600;
    color: {PALETTE['text_primary']};
    border: none;
}}
QLabel#CardSubLbl, QLabel#BentoBodyLbl {{
    color: {PALETTE['text_secondary']};
    font-size: 9pt;
    border: none;
}}
QLabel#CardMetaLbl {{
    color: {PALETTE['text_placeholder']};
    font-size: 8.5pt;
    border: none;
}}
QLabel#JarvisMsgSender {{
    font-size: 8.5pt;
    font-weight: 700;
    color: {PALETTE['accent']};
}}
QLabel#MsgBodyLbl {{
    background: transparent;
    color: {PALETTE['text_primary']};
    border: none;
    padding: 0px;
}}
QPushButton#ChipBtn {{
    background-color: {PALETTE['secondary_bg']};
    border: 1px solid {PALETTE['border']};
    border-radius: 14px;
    color: {PALETTE['text_primary']};
    padding: 5px 12px;
    font-size: 8.5pt;
    font-weight: 500;
}}
QPushButton#ChipBtn:hover {{
    background-color: {PALETTE['selected_bg']};
    color: {PALETTE['accent_hover']};
    border: 1px solid {PALETTE['selected_bg']};
}}
QPushButton#CardHeaderBtn {{
    text-align: left;
    background-color: transparent;
    border: none;
    color: {PALETTE['text_primary']};
    padding: 0px;
    font-size: 10pt;
    font-weight: 600;
}}
QPushButton#CardHeaderBtn:hover {{
    color: {PALETTE['accent']};
}}
QPushButton#RailItem {{
    text-align: left;
    background-color: transparent;
    border: none;
    border-radius: 9px;
    padding: 7px 10px;
    color: {PALETTE['text_secondary']};
    font-weight: 500;
}}
QPushButton#RailItem:hover {{
    background-color: {PALETTE['hover_bg']};
    color: {PALETTE['text_primary']};
}}
QPushButton#RailItem[active="true"] {{
    background-color: {PALETTE['selected_bg']};
    color: {PALETTE['accent_hover']};
    font-weight: 600;
}}
QLabel#PageTitle {{
    font-size: 15.5pt;
    font-weight: 600;
    color: {PALETTE['text_primary']};
    letter-spacing: -0.2px;
}}
QLabel#SectionSubtitle {{
    font-size: 9.5pt;
    color: {PALETTE['text_secondary']};
}}
QLabel#StatusBadge {{
    background-color: {PALETTE['selected_bg']};
    color: {PALETTE['accent_hover']};
    border: 1px solid #CCE0FF;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QLabel#WarningBadge {{
    background-color: #FEF3C7;
    color: #92400E;
    border: 1px solid #FDE68A;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QLabel#MutedTag {{
    background-color: {PALETTE['hover_bg']};
    color: {PALETTE['text_secondary']};
    border: 1px solid {PALETTE['border']};
    border-radius: 6px;
    padding: 3px 9px;
    font-size: 8.5pt;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 7px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {PALETTE['border']};
    border-radius: 3px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {PALETTE['text_secondary']};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 7px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {PALETTE['border']};
    border-radius: 3px;
    min-width: 28px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {PALETTE['text_secondary']};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
    height: 0px;
}}
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
}}
QMenu {{
    background-color: {PALETTE['app_bg']};
    color: {PALETTE['text_primary']};
    border: 1px solid {PALETTE['border']};
    border-radius: 10px;
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 14px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background-color: {PALETTE['selected_bg']};
    color: {PALETTE['accent']};
}}
QToolTip {{
    background-color: {PALETTE['app_bg']};
    color: {PALETTE['text_primary']};
    border: 1px solid {PALETTE['border']};
    border-radius: 8px;
    padding: 5px 9px;
}}
QMessageBox {{
    background-color: {PALETTE['app_bg']};
    color: {PALETTE['text_primary']};
}}
"""


_WORKSPACE_SINGLETON: Optional["WorkspaceWindow"] = None
_CACHED_CDP_WA_TAB: bool = False


def _is_os_reduced_motion() -> bool:
    """Detect user reduced-motion preferences cleanly without external deps."""
    env_flag = os.environ.get("JARVIS_REDUCED_MOTION", "").strip().lower()
    if env_flag in {"1", "true", "yes"}:
        return True
    if env_flag in {"0", "false", "no"}:
        return False
    if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
        return True
    try:
        import ctypes
        anim_enabled = ctypes.c_int(1)
        # SPI_GETCLIENTAREAANIMATION = 0x1042
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(anim_enabled), 0):
            return not bool(anim_enabled.value)
    except Exception:
        pass
    return False


class _DisplayMotionController(QObject):
    """Display-aware animation pacing controller (no hardcoded Hz, zero idle timers)."""

    def __init__(self, window: QMainWindow):
        super().__init__(window)
        self._window_ref = weakref.ref(window)
        self._anims = {}
        self._fade_anims = {}
        self._scroll_anims = {}
        self.hz: float = 60.0
        self.dpr: float = 1.0
        self.frame_budget_ms: float = 1000.0 / 60.0
        self.tick_interval_ms: int = 16
        self.reduced_motion: bool = _is_os_reduced_motion()
        self.screen_name: str = ""
        self.delivered_frames: int = 0
        self.long_frames: int = 0
        self.dropped_frames: int = 0
        self.last_frame_ms: float = 0.0
        self._frame_intervals = deque(maxlen=180)
        self._screen_signal_bound: bool = False
        self._hi_res_timer_refs: int = 0
        self.refresh_display_metrics()

    def _acquire_hi_res_timer(self) -> None:
        if sys.platform != "win32" or os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
            return
        if self._hi_res_timer_refs == 0:
            try:
                import ctypes
                ctypes.windll.winmm.timeBeginPeriod(1)
            except Exception:
                pass
        self._hi_res_timer_refs += 1

    def _release_hi_res_timer(self) -> None:
        if self._hi_res_timer_refs <= 0:
            self._hi_res_timer_refs = 0
            return
        self._hi_res_timer_refs -= 1
        if self._hi_res_timer_refs == 0 and sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.winmm.timeEndPeriod(1)
            except Exception:
                pass

    def _record_frame_dt(self, dt_ms: float) -> None:
        dt = max(0.0, float(dt_ms))
        self.last_frame_ms = round(dt, 2)
        self.delivered_frames += 1
        self._frame_intervals.append(dt)
        if dt > self.frame_budget_ms * 1.5:
            self.long_frames += 1
        if dt > self.frame_budget_ms * 2.0:
            self.dropped_frames += 1

    def bind_window_handle(self) -> None:
        win = self._window_ref()
        if win is None or self._screen_signal_bound:
            return
        try:
            wh = win.windowHandle()
            if wh is not None:
                wh.screenChanged.connect(lambda _s: self.refresh_display_metrics())
                self._screen_signal_bound = True
        except Exception:
            pass
        self.refresh_display_metrics()

    def refresh_display_metrics(self) -> Dict[str, Any]:
        win = self._window_ref()
        screen = None
        if win is not None:
            try:
                wh = win.windowHandle()
                screen = wh.screen() if wh is not None else win.screen()
            except Exception:
                screen = None
        if screen is None:
            app = QApplication.instance()
            if app is not None:
                screen = app.primaryScreen()

        hz = 0.0
        dpr = 1.0
        sname = ""
        if screen is not None:
            try:
                hz = float(screen.refreshRate() or 0.0)
                dpr = float(screen.devicePixelRatio() or 1.0)
                sname = str(screen.name() or "")
            except Exception:
                pass
        if hz <= 1.0:
            try:
                import ctypes

                class _DEVMODEW(ctypes.Structure):
                    _fields_ = [
                        ("dmDeviceName", ctypes.c_wchar * 32),
                        ("dmSpecVersion", ctypes.c_uint16),
                        ("dmDriverVersion", ctypes.c_uint16),
                        ("dmSize", ctypes.c_uint16),
                        ("dmDriverExtra", ctypes.c_uint16),
                        ("dmFields", ctypes.c_uint32),
                        ("x", ctypes.c_int32),
                        ("y", ctypes.c_int32),
                        ("dmDisplayOrientation", ctypes.c_uint32),
                        ("dmDisplayFixedOutput", ctypes.c_uint32),
                        ("dmColor", ctypes.c_int16),
                        ("dmDuplex", ctypes.c_int16),
                        ("dmYResolution", ctypes.c_int16),
                        ("dmTTOption", ctypes.c_int16),
                        ("dmCollate", ctypes.c_int16),
                        ("dmFormName", ctypes.c_wchar * 32),
                        ("dmLogPixels", ctypes.c_uint16),
                        ("dmBitsPerPel", ctypes.c_uint32),
                        ("dmPelsWidth", ctypes.c_uint32),
                        ("dmPelsHeight", ctypes.c_uint32),
                        ("dmDisplayFlags", ctypes.c_uint32),
                        ("dmDisplayFrequency", ctypes.c_uint32),
                        ("rest", ctypes.c_byte * 64),
                    ]

                dm = _DEVMODEW()
                dm.dmSize = ctypes.sizeof(_DEVMODEW)
                if ctypes.windll.user32.EnumDisplaySettingsW(sname or None, -1, ctypes.byref(dm)):
                    if dm.dmDisplayFrequency > 1:
                        hz = float(dm.dmDisplayFrequency)
                    if dpr <= 1.0 and dm.dmLogPixels >= 96:
                        dpr = max(1.0, round(dm.dmLogPixels / 96.0, 2))
            except Exception:
                pass
        if not (24.0 <= hz <= 360.0):
            hz = 60.0
        self.hz = hz
        self.dpr = max(1.0, dpr)
        self.frame_budget_ms = 1000.0 / hz
        self.tick_interval_ms = max(4, int(round(self.frame_budget_ms)))
        self.reduced_motion = _is_os_reduced_motion()
        self.screen_name = sname
        orb = getattr(win, "golden_orb", None)
        if orb is not None:
            orb.set_display_refresh_rate(hz)
            orb.set_reduced_motion(self.reduced_motion)
        return self.diagnostics()

    def aligned_duration_ms(self, target_ms: int) -> int:
        if self.reduced_motion or target_ms <= 0:
            return 0
        win = self._window_ref()
        if win is not None and (not win.isVisible() or win.isMinimized()):
            return 0
        frames = max(2, int(round(float(target_ms) / max(4.0, self.frame_budget_ms))))
        return int(round(frames * self.frame_budget_ms))

    def animate_width(self, widget: QWidget, start_w: int, end_w: int, *, duration_ms: int = 150, on_done: Optional[Callable[[], None]] = None) -> None:
        if widget is None:
            return
        key = id(widget)
        previous = self._anims.pop(key, None)
        if previous:
            previous(False)
        dur = self.aligned_duration_ms(duration_ms)
        if dur <= 0 or start_w == end_w:
            widget.setMaximumWidth(int(end_w))
            if on_done:
                on_done()
            return

        # QPropertyAnimation's shared tick can remain at 60 Hz on high-refresh displays.
        # Only run a precise timer for the lifetime of this transition.
        timer = QTimer(self)
        timer.setTimerType(Qt.TimerType.PreciseTimer)
        ref = weakref.ref(widget)
        started = time.perf_counter()
        last = started
        curve = QEasingCurve(QEasingCurve.Type.InOutCubic)

        def finish(complete=True):
            timer.stop()
            timer.deleteLater()
            if self._anims.get(key) is finish:
                self._anims.pop(key)
                self._release_hi_res_timer()
            w = ref()
            if complete and w is not None:
                try:
                    w.setMaximumWidth(int(end_w))
                    if on_done:
                        on_done()
                except RuntimeError:
                    pass

        def step():
            nonlocal last
            now = time.perf_counter()
            dt_ms = (now - last) * 1000.0
            last = now
            self._record_frame_dt(dt_ms)
            progress = (now - started) * 1000.0 / dur
            if progress >= 1.0:
                finish()
                return
            w = ref()
            if w is None or sip.isdeleted(w):
                finish(False)
                return
            try:
                width = round(start_w + (end_w - start_w) * curve.valueForProgress(progress))
                if width != w.maximumWidth():
                    w.setMaximumWidth(width)
            except RuntimeError:
                finish(False)

        self._anims[key] = finish
        self._acquire_hi_res_timer()
        timer.timeout.connect(step)
        timer.start(max(4, self.tick_interval_ms))

    def is_animating_width(self, widget: QWidget) -> bool:
        return id(widget) in self._anims

    def animate_page_enter(self, widget: Optional[QWidget], *, duration_ms: int = 110) -> None:
        """Crisp OutCubic page fade-in during tab switches; transient effect is always cleared on finish."""
        if widget is None or sip.isdeleted(widget):
            return
        if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
            return
        # Heavy multi-table / nested-scroll pages hit CPU raster spikes (~200 ms) under QGraphicsOpacityEffect.
        if len(widget.findChildren(QWidget)) > 35:
            return
        key = id(widget)
        previous = self._fade_anims.pop(key, None)
        if previous:
            previous(False)
        dur = self.aligned_duration_ms(duration_ms)
        if dur <= 0:
            return
        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.88)
        widget.setGraphicsEffect(effect)
        timer = QTimer(self)
        timer.setTimerType(Qt.TimerType.PreciseTimer)
        w_ref = weakref.ref(widget)
        e_ref = weakref.ref(effect)
        started = time.perf_counter()
        last = started
        curve = QEasingCurve(QEasingCurve.Type.OutCubic)

        def finish(complete: bool = True) -> None:
            timer.stop()
            timer.deleteLater()
            if self._fade_anims.get(key) is finish:
                self._fade_anims.pop(key, None)
                self._release_hi_res_timer()
            w = w_ref()
            if w is not None and not sip.isdeleted(w):
                try:
                    w.setGraphicsEffect(None)
                except RuntimeError:
                    pass

        def step() -> None:
            nonlocal last
            now = time.perf_counter()
            dt_ms = (now - last) * 1000.0
            last = now
            self._record_frame_dt(dt_ms)
            progress = (now - started) * 1000.0 / dur
            if progress >= 1.0:
                finish(True)
                return
            w = w_ref()
            eff = e_ref()
            if w is None or eff is None or sip.isdeleted(w) or sip.isdeleted(eff):
                finish(False)
                return
            try:
                eff.setOpacity(0.88 + 0.12 * curve.valueForProgress(progress))
            except RuntimeError:
                finish(False)

        self._fade_anims[key] = finish
        self._acquire_hi_res_timer()
        timer.timeout.connect(step)
        timer.start(max(4, self.tick_interval_ms))

    def smooth_scroll_by(self, scrollbar, delta_px: float, *, duration_ms: int = 135) -> bool:
        """Frame-time OutCubic inertial wheel scroll synchronized to display refresh rate."""
        if scrollbar is None or sip.isdeleted(scrollbar):
            return False
        if self.reduced_motion or os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
            return False
        win = self._window_ref()
        if win is not None and (not win.isVisible() or win.isMinimized()):
            return False
        key = id(scrollbar)
        existing = self._scroll_anims.get(key)
        cur_val = float(scrollbar.value())
        if existing is not None:
            new_target = existing["target"] + float(delta_px)
            clamped = max(float(scrollbar.minimum()), min(float(scrollbar.maximum()), new_target))
            existing["start_val"] = cur_val
            existing["target"] = clamped
            existing["started"] = time.perf_counter()
            return True

        target = max(float(scrollbar.minimum()), min(float(scrollbar.maximum()), cur_val + float(delta_px)))
        if abs(target - cur_val) < 1.0:
            return False
        dur = self.aligned_duration_ms(duration_ms)
        if dur <= 0:
            scrollbar.setValue(int(round(target)))
            return True

        timer = QTimer(self)
        timer.setTimerType(Qt.TimerType.PreciseTimer)
        sb_ref = weakref.ref(scrollbar)
        curve = QEasingCurve(QEasingCurve.Type.OutCubic)
        state: Dict[str, Any] = {
            "start_val": cur_val,
            "target": target,
            "started": time.perf_counter(),
            "last": time.perf_counter(),
            "finish": None,
        }

        def finish(complete: bool = True) -> None:
            timer.stop()
            timer.deleteLater()
            if self._scroll_anims.get(key) is state:
                self._scroll_anims.pop(key, None)
                self._release_hi_res_timer()
            sb = sb_ref()
            if complete and sb is not None and not sip.isdeleted(sb):
                try:
                    sb.setValue(int(round(state["target"])))
                except RuntimeError:
                    pass

        state["finish"] = finish

        def step() -> None:
            now = time.perf_counter()
            dt_ms = (now - state["last"]) * 1000.0
            state["last"] = now
            self._record_frame_dt(dt_ms)
            sb = sb_ref()
            if sb is None or sip.isdeleted(sb):
                finish(False)
                return
            progress = (now - state["started"]) * 1000.0 / dur
            if progress >= 1.0:
                finish(True)
                return
            val = state["start_val"] + (state["target"] - state["start_val"]) * curve.valueForProgress(progress)
            try:
                sb.setValue(int(round(val)))
            except RuntimeError:
                finish(False)

        self._scroll_anims[key] = state
        self._acquire_hi_res_timer()
        timer.timeout.connect(step)
        timer.start(max(4, self.tick_interval_ms))
        return True

    def pause_all(self) -> None:
        for finish in list(self._anims.values()):
            finish()
        for finish in list(self._fade_anims.values()):
            finish(True)
        for st in list(self._scroll_anims.values()):
            fin = st.get("finish") if isinstance(st, dict) else None
            if callable(fin):
                fin(False)

    @staticmethod
    def _query_dwm_composition_timing() -> Dict[str, Any]:
        """Read actual Windows 11 DWM presentation counters via dwmapi.DwmGetCompositionTimingInfo."""
        if sys.platform != "win32":
            return {}
        try:
            import ctypes

            class _UNSIGNED_RATIO(ctypes.Structure):
                _pack_ = 1
                _fields_ = [("uiNumerator", ctypes.c_uint32), ("uiDenominator", ctypes.c_uint32)]

            class _DWM_TIMING_INFO(ctypes.Structure):
                _pack_ = 1
                _fields_ = [
                    ("cbSize", ctypes.c_uint32),
                    ("rateRefresh", _UNSIGNED_RATIO),
                    ("qpcRefreshPeriod", ctypes.c_uint64),
                    ("rateCompose", _UNSIGNED_RATIO),
                    ("qpcVBlank", ctypes.c_uint64),
                    ("cRefresh", ctypes.c_uint64),
                    ("cDXRefresh", ctypes.c_uint32),
                    ("qpcCompose", ctypes.c_uint64),
                    ("cFrame", ctypes.c_uint64),
                    ("cDXPresent", ctypes.c_uint32),
                    ("cRefreshFrame", ctypes.c_uint64),
                    ("cFrameSubmitted", ctypes.c_uint64),
                    ("cDXPresentSubmitted", ctypes.c_uint32),
                    ("cFrameConfirmed", ctypes.c_uint64),
                    ("cDXPresentConfirmed", ctypes.c_uint32),
                    ("cRefreshConfirmed", ctypes.c_uint64),
                    ("cDXRefreshConfirmed", ctypes.c_uint32),
                    ("cFramesLate", ctypes.c_uint64),
                    ("cFramesOutstanding", ctypes.c_uint32),
                    ("cFrameDisplayed", ctypes.c_uint64),
                    ("qpcFrameDisplayed", ctypes.c_uint64),
                    ("cRefreshFrameDisplayed", ctypes.c_uint64),
                    ("cFrameComplete", ctypes.c_uint64),
                    ("qpcFrameComplete", ctypes.c_uint64),
                    ("cFramePending", ctypes.c_uint64),
                    ("qpcFramePending", ctypes.c_uint64),
                    ("cFramesDisplayed", ctypes.c_uint64),
                    ("cFramesComplete", ctypes.c_uint64),
                    ("cFramesPending", ctypes.c_uint64),
                    ("cFramesAvailable", ctypes.c_uint64),
                    ("cFramesDropped", ctypes.c_uint64),
                    ("cFramesMissed", ctypes.c_uint64),
                    ("cRefreshNextDisplayed", ctypes.c_uint64),
                    ("cRefreshNextPresented", ctypes.c_uint64),
                    ("cRefreshesDisplayed", ctypes.c_uint64),
                    ("cRefreshesPresented", ctypes.c_uint64),
                    ("cRefreshStarted", ctypes.c_uint64),
                    ("cPixelsReceived", ctypes.c_uint64),
                    ("cPixelsDrawn", ctypes.c_uint64),
                    ("cBuffersEmpty", ctypes.c_uint64),
                ]

            ti = _DWM_TIMING_INFO()
            ti.cbSize = ctypes.sizeof(_DWM_TIMING_INFO)
            hr = ctypes.windll.dwmapi.DwmGetCompositionTimingInfo(None, ctypes.byref(ti))
            if hr != 0:
                return {"dwm_hr": int(hr)}
            hz = float(ti.rateRefresh.uiNumerator) / max(1, int(ti.rateRefresh.uiDenominator))
            compose_hz = float(ti.rateCompose.uiNumerator) / max(1, int(ti.rateCompose.uiDenominator))
            return {
                "dwm_hr": 0,
                "dwm_refresh_hz": round(hz, 3),
                "dwm_compose_hz": round(compose_hz, 3),
                "dwm_c_refresh": int(ti.cRefresh),
                "dwm_frames_displayed": int(ti.cFramesDisplayed),
                "dwm_frames_dropped": int(ti.cFramesDropped),
                "dwm_frames_missed": int(ti.cFramesMissed),
                "dwm_frames_late": int(ti.cFramesLate),
            }
        except Exception:
            return {}

    def diagnostics(self) -> Dict[str, Any]:
        samples = sorted(self._frame_intervals)
        n = len(samples)
        p50 = round(samples[n // 2], 2) if n else 0.0
        p95 = round(samples[min(n - 1, int(n * 0.95))], 2) if n else 0.0
        p99 = round(samples[min(n - 1, int(n * 0.99))], 2) if n else 0.0
        avg = round(sum(samples) / n, 2) if n else 0.0
        dwm = self._query_dwm_composition_timing()
        return {
            "screen": self.screen_name,
            "hz": round(self.hz, 2),
            "dpr": self.dpr,
            "frame_budget_ms": round(self.frame_budget_ms, 2),
            "tick_interval_ms": self.tick_interval_ms,
            "reduced_motion": self.reduced_motion,
            "active_animations": len(self._anims),
            "active_fades": len(self._fade_anims),
            "active_scrolls": len(self._scroll_anims),
            "delivered_frames": self.delivered_frames,
            "long_frames": self.long_frames,
            "dropped_frames": self.dropped_frames,
            "last_frame_ms": self.last_frame_ms,
            "avg_frame_ms": avg,
            "p50_ms": p50,
            "p95_ms": p95,
            "p99_ms": p99,
            "dwm": dwm,
        }


_MD_BOLD_RE = None
_MD_CODE_RE = None
_MD_ITALIC_RE = None
_MD_LINK_RE = None
_MD_TOKEN_RE = None


def _render_compact_chat_markup(text: str) -> tuple[bool, str]:
    """Return (is_rich_html, formatted_text) without Qt QTextDocument <DOCTYPE>/<style> bloat."""
    global _MD_BOLD_RE, _MD_CODE_RE, _MD_ITALIC_RE, _MD_LINK_RE, _MD_TOKEN_RE
    import re as _re
    if _MD_TOKEN_RE is None:
        _MD_TOKEN_RE = _re.compile(r"(\*\*|`|\[[^\]]+\]\([^)]+\)|^#{1,3}\s|^\s*[-*]\s)", _re.M)
        _MD_CODE_RE = _re.compile(r"`([^`]+)`")
        _MD_BOLD_RE = _re.compile(r"\*\*([^*]+)\*\*")
        _MD_ITALIC_RE = _re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")
        _MD_LINK_RE = _re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
    if not _MD_TOKEN_RE.search(text):
        return False, text
    escaped = escape(text)
    lines = []
    for ln in escaped.splitlines():
        s = ln.lstrip()
        if s.startswith("### "):
            ln = f"<b>{s[4:]}</b>"
        elif s.startswith("## "):
            ln = f"<b>{s[3:]}</b>"
        elif s.startswith("# "):
            ln = f"<b style='font-size:11pt;'>{s[2:]}</b>"
        elif s.startswith(("- ", "* ")):
            ln = f"&#8226; {s[2:]}"
        lines.append(ln)
    html = "<br>".join(lines)
    html = _MD_CODE_RE.sub(
        lambda m: f"<code style='background:{PALETTE['hover_bg']};padding:1px 4px;'>{m.group(1)}</code>",
        html,
    )
    html = _MD_BOLD_RE.sub(r"<b>\1</b>", html)
    html = _MD_ITALIC_RE.sub(r"<i>\1</i>", html)
    html = _MD_LINK_RE.sub(r"<a href='\2'>\1</a>", html)
    return True, html


def _apply_soft_shadow(widget: QWidget, blur: int = 16, alpha: int = 14) -> None:
    """No-op lightweight card depth: crisp CSS border elevation avoids CPU blur stalls on scroll/resize."""
    return None


class _FastChatLabel(QLabel):
    """QLabel with cached wrapped height so parent resize avoids O(N) HTML heightForWidth cascades."""

    def hasHeightForWidth(self) -> bool:
        return False

    def wrapped_height(self, width: int) -> int:
        return super().heightForWidth(width)


def _age_label(ts: float) -> str:
    if not ts:
        return "Just now"
    delta = max(0, int(time.time() - ts))
    if delta < 60:
        return f"{delta}s ago"
    if delta < 3600:
        return f"{delta // 60}m ago"
    if delta < 86400:
        return f"{delta // 3600}h ago"
    return datetime.fromtimestamp(ts).strftime("%d %b")


def _frame_icon_glyph(frame_type: str) -> str:
    mapping = {
        "mail_inbox": "✉",
        "email": "✉",
        "calendar": "◷",
        "todo": "☑",
        "document": "▤",
        "pdf_viewer": "▥",
        "datasheet": "▦",
        "web_page": "◎",
        "report": "◈",
        "outbox": "➤",
        "college_erp": "▣",
        "system_health": "✦",
        "notes": "✎",
        "code_diff": "⌘",
        "image": "❏",
        "terminal": "❯",
    }
    return mapping.get(frame_type, "▢")


def _summarize_frame_payload(frame: Dict[str, Any]) -> str:
    payload = frame.get("payload") or {}
    if isinstance(payload, dict):
        if payload.get("price") is not None:
            curr = payload.get("currency", "")
            chg = payload.get("change_percent")
            chg_txt = f" ({chg:+}%)" if isinstance(chg, (int, float)) else ""
            return f"{payload.get('symbol', '')}: {curr} {payload.get('price')}{chg_txt}"
        if "overall_percentage" in payload:
            return f"Overall attendance: {payload['overall_percentage']}% ({payload.get('overall_attended', 0)}/{payload.get('overall_total', 0)})"
        if "pending" in payload and isinstance(payload["pending"], list):
            return f"{len(payload['pending'])} draft item(s) waiting for explicit approval"
        if "unanswered" in payload and isinstance(payload["unanswered"], list):
            return f"{len(payload['unanswered'])} unanswered message(s)"
        if "events" in payload and isinstance(payload["events"], list):
            return f"{len(payload['events'])} upcoming calendar event(s)"
        if "message" in payload:
            return str(payload["message"])
        if "summary" in payload:
            return str(payload["summary"])
    return str(frame.get("subtitle") or "Interactive frame ready.")


class _AsyncCallableWorker(QThread):
    """Lightweight QThread runner inside workspace_ui so async cache warmers never import college_ui on the GUI thread."""

    completed = pyqtSignal(object)

    def __init__(self, operation: Callable[[], Any], parent=None):
        super().__init__(parent)
        self._operation = operation

    def run(self) -> None:
        try:
            self.completed.emit({"success": True, "data": self._operation()})
        except Exception as exc:
            self.completed.emit({"success": False, "error": str(exc)})


class _BlueRingWidget(QWidget):
    """Crisp layered luminous blue ring emblem matching the approved Hedwig/VoiceOS reference."""

    def __init__(self, size: int = 60, parent=None):
        super().__init__(parent)
        self._size = int(size)
        self.setFixedSize(self._size, self._size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def paintEvent(self, _event) -> None:
        from PyQt6.QtCore import QPointF, QRectF
        from PyQt6.QtGui import QConicalGradient, QPainter, QPen, QRadialGradient
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        s = float(self._size)
        c = s / 2.0
        # Soft outer ambient glow (very subtle, zero harsh neon)
        halo = QRadialGradient(QPointF(c, c), c * 0.98)
        halo.setColorAt(0.0, QColor(59, 130, 246, 0))
        halo.setColorAt(0.55, QColor(59, 130, 246, 48))
        halo.setColorAt(0.75, QColor(96, 165, 250, 26))
        halo.setColorAt(1.0, QColor(59, 130, 246, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(c, c), c * 0.98, c * 0.98)

        # Layered swirled blue gradient arcs for authentic glass ring depth
        r_main = s * 0.34
        pen_w = max(2.2, s * 0.115)
        grad = QConicalGradient(QPointF(c, c), 130.0)
        grad.setColorAt(0.0, QColor("#1D4ED8"))
        grad.setColorAt(0.28, QColor("#3B82F6"))
        grad.setColorAt(0.55, QColor("#93C5FD"))
        grad.setColorAt(0.78, QColor("#2563EB"))
        grad.setColorAt(1.0, QColor("#1D4ED8"))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(grad, pen_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawEllipse(QPointF(c, c), r_main, r_main)

        # Inner specular highlight crescent
        p.setPen(QPen(QColor(219, 234, 254, 175), max(1.0, pen_w * 0.32), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(c - r_main * 0.92, c - r_main * 0.92, r_main * 1.84, r_main * 1.84), 40 * 16, 120 * 16)
        p.end()


class _VectorIconWidget(QWidget):
    """Crisp antialiased geometric icon badge (zero fuzzy Windows emojis!)."""

    def __init__(self, kind: str, size: int = 44, parent=None):
        super().__init__(parent)
        self._kind = kind
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        from PyQt6.QtCore import QPointF, QRectF
        from PyQt6.QtGui import QPainter, QPen, QPolygonF
        from core.design_tokens import load_appearance_prefs, resolve_palette
        _win = self.window()
        _theme = getattr(_win, "_appearance_theme", None) or str(load_appearance_prefs().get("theme", "light"))
        pal = resolve_palette(_theme)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal["accent_soft"]))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), w * 0.29, w * 0.29)

        s = w / 44.0
        p.setPen(QPen(QColor(pal["accent"]), max(1.8, 2.0 * s), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx, cy = w / 2.0, h / 2.0
        k = self._kind
        if k == "write":
            p.drawLine(QPointF(cx - 6.5 * s, cy + 6.5 * s), QPointF(cx + 5.0 * s, cy - 5.0 * s))
            p.drawLine(QPointF(cx + 5.0 * s, cy - 5.0 * s), QPointF(cx + 7.2 * s, cy - 2.8 * s))
            p.drawLine(QPointF(cx + 7.2 * s, cy - 2.8 * s), QPointF(cx - 4.3 * s, cy + 8.7 * s))
            p.drawLine(QPointF(cx - 4.3 * s, cy + 8.7 * s), QPointF(cx - 7.5 * s, cy + 7.5 * s))
            p.drawLine(QPointF(cx - 7.5 * s, cy + 7.5 * s), QPointF(cx - 6.5 * s, cy + 6.5 * s))
        elif k == "screen":
            d = 7.5 * s
            c = 3.6 * s
            for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                p.drawLine(QPointF(cx + sx * d, cy + sy * (d - c)), QPointF(cx + sx * d, cy + sy * d))
                p.drawLine(QPointF(cx + sx * (d - c), cy + sy * d), QPointF(cx + sx * d, cy + sy * d))
        elif k == "desktop":
            p.drawRoundedRect(QRectF(cx - 8.5 * s, cy - 6.5 * s, 17.0 * s, 11.0 * s), 2.5 * s, 2.5 * s)
            p.drawLine(QPointF(cx, cy + 4.5 * s), QPointF(cx, cy + 7.8 * s))
            p.drawLine(QPointF(cx - 5.0 * s, cy + 7.8 * s), QPointF(cx + 5.0 * s, cy + 7.8 * s))
        elif k == "spark":
            s_out, s_in = 8.2 * s, 2.6 * s
            pts = [
                QPointF(cx, cy - s_out), QPointF(cx + s_in, cy - s_in),
                QPointF(cx + s_out, cy), QPointF(cx + s_in, cy + s_in),
                QPointF(cx, cy + s_out), QPointF(cx - s_in, cy + s_in),
                QPointF(cx - s_out, cy), QPointF(cx - s_in, cy - s_in),
            ]
            p.drawPolygon(QPolygonF(pts))
        p.end()


class _QuickActionCard(QFrame):
    """Plush equal-size rounded Home quick-action card matching the approved reference."""

    def __init__(self, icon_kind: str, title: str, subtitle: str, on_click: Callable[[], None], parent=None):
        super().__init__(parent)
        self.setObjectName("QuickActionCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._on_click = on_click
        self.setFixedHeight(184)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        _apply_soft_shadow(self, blur=24, alpha=13)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 22, 22, 18)
        lay.setSpacing(8)

        lay.addWidget(_VectorIconWidget(icon_kind, 54, self))
        lay.addSpacing(8)

        t_lbl = QLabel(title)
        t_lbl.setObjectName("CardTitleLbl")
        t_lbl.setStyleSheet("font-size: 12.5pt; font-weight: 700;")
        lay.addWidget(t_lbl)

        s_lbl = QLabel(subtitle)
        s_lbl.setObjectName("CardSubLbl")
        s_lbl.setStyleSheet("font-size: 9.8pt;")
        s_lbl.setWordWrap(True)
        lay.addWidget(s_lbl, 1)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._on_click:
            self._on_click()
        super().mousePressEvent(event)


class _CommandWorker(QThread):
    finished_res = pyqtSignal(str, dict, str)

    def __init__(self, text: str, thread_id: str, parent=None):
        super().__init__(parent)
        self.text = text
        self.thread_id = thread_id
        from core.companion_runtime import Control
        self.control = Control()
        self.runtime = parent.on_text_command if parent else None

    def run(self) -> None:
        from core.execution_control import command_scope, ExecutionStopped
        try:
            from core.command_pipeline import process_user_command
            with command_scope(self.control):
                res = (self.runtime or process_user_command)(self.text, source="workspace")
        except ExecutionStopped:
            res = {"success": False, "verified": False, "status": "CANCELLED",
                   "message": "Stopped at a checkpoint. Verify any action already submitted."}
        except Exception as exc:
            res = {"success": False, "message": f"Error: {exc}"}
        self.finished_res.emit(self.text, dict(res or {}), self.thread_id)


class FrameCardWidget(QFrame):
    """Compact pure-white J.A.R.V.I.S interactive Frame card for Zone D."""

    def __init__(
        self,
        frame_data: Dict[str, Any],
        *,
        on_expand: Callable[[str], None],
        on_action: Callable[[str, str], None],
        parent=None,
    ):
        super().__init__(parent)
        self.frame_id = str(frame_data["frame_id"])
        self._on_expand = on_expand
        self.setObjectName("WhiteCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        _apply_soft_shadow(self, blur=12, alpha=10)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setSpacing(6)
        glyph = QLabel(_frame_icon_glyph(str(frame_data.get("frame_type", ""))))
        glyph.setObjectName("CardGlyphLbl")
        hdr.addWidget(glyph)

        title = QLabel(str(frame_data.get("title", "Frame")))
        title.setObjectName("CardTitleLbl")
        title.setWordWrap(True)
        hdr.addWidget(title, 1)

        lay.addLayout(hdr)
        prov_txt = str(frame_data.get("source_provenance", "READY")).replace("_", " ").title()
        prov = QLabel(prov_txt)
        prov.setObjectName("MutedTag")
        prov.setWordWrap(True)
        prov.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        prov.setMinimumWidth(min(216, prov.fontMetrics().horizontalAdvance(prov_txt) + 34))
        lay.addWidget(prov, alignment=Qt.AlignmentFlag.AlignLeft)

        preview = QLabel(_summarize_frame_payload(frame_data))
        preview.setWordWrap(True)
        preview.setObjectName("CardSubLbl")
        lay.addWidget(preview)

        foot = QGridLayout()
        foot.setSpacing(2)
        age = QLabel(_age_label(float(frame_data.get("last_refreshed_at") or 0)))
        age.setObjectName("CardMetaLbl")
        foot.addWidget(age, 0, 0, 1, 3)

        pin_lbl = "Unpin" if frame_data.get("pinned") else "Pin"
        for index, (label, act) in enumerate([("Expand", "EXPAND"), (pin_lbl, "PIN_TOGGLE"), ("↻", "REFRESH"), ("—", "MINIMIZED"), ("×", "ARCHIVED")]):
            b = QPushButton(label)
            b.setObjectName("MiniGhostBtn")
            b.setToolTip(act.title())
            if act == "EXPAND":
                b.clicked.connect(lambda _=False, fid=self.frame_id: on_expand(fid))
            else:
                b.clicked.connect(lambda _=False, fid=self.frame_id, a=act: on_action(fid, a))
            foot.addWidget(b, 1 + index // 3, index % 3)
        lay.addLayout(foot)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_expand(self.frame_id)
        super().mousePressEvent(event)


class InlineFrameWidget(QFrame):
    """Frame rendered directly inside a conversation reply turn (Frames-in-Chat)."""

    def __init__(
        self,
        frame_data: Dict[str, Any],
        *,
        on_expand: Callable[[str], None],
        on_side: Callable[[str], None],
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("InlineFrameCard")
        self.frame_id = str(frame_data["frame_id"])
        self._hidden_body = False
        _apply_soft_shadow(self, blur=10, alpha=10)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.setSpacing(6)

        bar = QHBoxLayout()
        bar.addWidget(QLabel(f"{_frame_icon_glyph(str(frame_data.get('frame_type', '')))}  <b>{frame_data.get('title', 'Frame')}</b>"))
        bar.addStretch(1)
        side_btn = QPushButton("Move to side")
        side_btn.setObjectName("GhostBtn")
        side_btn.clicked.connect(lambda: on_side(self.frame_id))
        exp_btn = QPushButton("Open full")
        exp_btn.setObjectName("GhostBtn")
        exp_btn.clicked.connect(lambda: on_expand(self.frame_id))
        self.hide_btn = QPushButton("Hide")
        self.hide_btn.setObjectName("GhostBtn")
        self.hide_btn.clicked.connect(self._toggle_hide)
        bar.addWidget(side_btn)
        bar.addWidget(exp_btn)
        bar.addWidget(self.hide_btn)
        lay.addLayout(bar)

        self.body_lbl = QLabel(_summarize_frame_payload(frame_data))
        self.body_lbl.setWordWrap(True)
        self.body_lbl.setObjectName("CardSubLbl")
        lay.addWidget(self.body_lbl)

    def _toggle_hide(self) -> None:
        self._hidden_body = not self._hidden_body
        self.body_lbl.setVisible(not self._hidden_body)
        self.hide_btn.setText("Show" if self._hidden_body else "Hide")


class WorkspaceWindow(QMainWindow):
    """Pure-White AI Productivity Workspace for J.A.R.V.I.S."""

    NAV_SECTIONS: List[str] = [
        "Home",
        "Chats",
        "Actions",
        "Activity",
        "Connections",
        "Settings",
    ]

    # Map the 6 primary Hedwig-inspired nav entries to underlying QStackedWidget pages.
    NAV_STACK_MAP: List[int] = [0, 0, 7, 1, 12, 13]

    NAV_ICONS: Dict[str, str] = {
        "Home": "⌂",
        "Chats": "◇",
        "Actions": "◎",
        "Activity": "◫",
        "Connections": "⇄",
        "Settings": "⚙",
    }

    runtime_log = pyqtSignal(str)
    runtime_state = pyqtSignal(str)
    runtime_warmup = pyqtSignal(str, str)
    runtime_quit = pyqtSignal(str)
    runtime_mute = pyqtSignal(bool)
    runtime_camera = pyqtSignal(bool)
    runtime_dictation = pyqtSignal(str)
    runtime_capture = pyqtSignal(object)
    runtime_confirm = pyqtSignal(object)
    runtime_raise = pyqtSignal()
    runtime_panel = pyqtSignal(object)
    runtime_activity = pyqtSignal(object)
    runtime_audio_level = pyqtSignal(float)
    orb_partial = pyqtSignal(str)
    import weakref as _weakref
    _LIVE_INSTANCES: "_weakref.WeakSet[WorkspaceWindow]" = _weakref.WeakSet()

    def __init__(self):
        super().__init__()
        type(self)._LIVE_INSTANCES.add(self)
        app_inst = QApplication.instance()
        if app_inst is not None and app_inst.font().family() != "Segoe UI":
            app_inst.setFont(QFont("Segoe UI", 10))
        self.setWindowTitle("J.A.R.V.I.S — Productivity Workspace")
        self.resize(1366, 768)
        self._dark_mode = False  # Strictly white / pearl light design system
        self.on_voice_wake = None
        self.on_text_command = None
        self.on_dictation = None
        self._production = False
        self._explicit_quit = False
        self._shutting_down = False
        self._shutdown_hooks: List[Callable[[], None]] = []
        self._sidebar_hidden = False
        self._frames_hidden = False
        self._selected_frame_id: Optional[str] = None
        self._selected_outbox_id: Optional[str] = None
        self._pending_undo_item_id: Optional[str] = None
        self._current_folder: str = "All"
        self._current_thread_id: str = ""
        self._notifications: List[Dict[str, Any]] = []
        self._tray_icon: Optional[QSystemTrayIcon] = None
        self._worker: Optional[_CommandWorker] = None
        self._rail_buttons: List[QPushButton] = []
        self._audio_level: float = 0.0
        self._last_emitted_audio_level: float = -1.0
        self._web_view = None
        self._voice_job = None
        self._google_job = None
        self._voice_state_text: str = "Idle"

        self._undo_timer = QTimer(self)
        self._undo_timer.setSingleShot(True)
        self._undo_timer.timeout.connect(self._finalize_undo_hold)

        from agent.awareness.permissions import permission_manager
        self._proactive_enabled = permission_manager.is_granted("PROACTIVE_MODE")
        self._in_flight_alert_keys: set[str] = set()
        self._proactive_timer = QTimer(self)
        self._proactive_timer.setInterval(60000)
        self._proactive_timer.timeout.connect(self._poll_proactive_alerts_tick)
        self._proactive_job = None
        self._studio_job = None
        self._mail_sync_job = None
        self._cal_sync_job = None
        self._accounts_probe_job = None
        self._mcp_job = None
        self._frame_refresh_job = None
        self._warm_job = None
        self._academic = None
        self._diag_snapshot_cache: Optional[str] = None
        self._diag_unload_job = None
        self._diag_refresh_job = None
        self._ai_warm_job = None
        self._diag_probe_cache: Dict[str, Any] = {}

        self._motion = _DisplayMotionController(self)
        self._active_section_idx: int = 0
        self._last_narrow: Optional[bool] = None
        self._last_right_vis: Optional[bool] = None
        self._frames_render_sig: Optional[tuple] = None
        self._boards_sig: Optional[tuple] = None
        self._cached_cdp_wa: tuple[bool, float] = (False, 0.0)
        self._cached_connector_rows: Dict[str, tuple[str, str]] = {}
        self._cached_google_details: Optional[tuple[Dict[str, Any], Dict[str, Any], str, float]] = None
        self._cached_gemini_key_present: Optional[bool] = None
        self._voice_key_job = None
        self._resize_wrap_timer = QTimer(self)
        self._resize_wrap_timer.setSingleShot(True)
        self._resize_wrap_timer.setInterval(45)
        self._resize_wrap_timer.timeout.connect(self._reflow_chat_message_heights)
        self._last_chat_wrap_width: int = 0
        self._mcp_loaded_once: bool = False
        self._mcp_tokens_cache: Optional[List[Dict[str, Any]]] = None
        self._sidebar_saved_w: int = 225
        self._frames_saved_w: int = 326
        self._sidebar_target_hidden: bool = False
        self._frames_target_hidden: bool = False

        self._build_ui()
        self.runtime_log.connect(self._display_runtime_log)
        self.runtime_state.connect(self._display_runtime_state)
        self.runtime_warmup.connect(self._display_warmup_state)
        self.runtime_quit.connect(self._on_runtime_quit)
        self.runtime_mute.connect(self._display_mute)
        self.runtime_camera.connect(self._display_camera)
        self.runtime_dictation.connect(self.chat_input.insert)
        self.runtime_capture.connect(self._capture_for_runtime)
        self.runtime_confirm.connect(self._confirm_runtime_operation)
        self.runtime_raise.connect(self.raise_workspace)
        self.runtime_panel.connect(self._handle_runtime_panel_action)
        self.runtime_activity.connect(self._on_activity_event_ui, Qt.ConnectionType.QueuedConnection)
        self.runtime_audio_level.connect(self._display_audio_level, Qt.ConnectionType.QueuedConnection)
        self._panel_nav_seq: int = 0
        try:
            from core.proactive_event_bus import proactive_event_bus
            self._activity_bus_cb = lambda ev: self.runtime_activity.emit(ev.to_dict() if hasattr(ev, "to_dict") else ev)
            proactive_event_bus.register_activity_listener(self._activity_bus_cb)
        except Exception:
            self._activity_bus_cb = None
        self._bind_shortcuts()
        self._init_tray_icon()
        QPixmapCache.setCacheLimit(4096)
        from core.design_tokens import build_workspace_qss, load_appearance_prefs
        _ap = load_appearance_prefs()
        self._appearance_theme = str(_ap.get("theme", "light"))
        self.setStyleSheet(build_workspace_qss(self._appearance_theme))

        # Unified floating UI (VoiceOS notch + Siri fluid waveform + translucent blue cards), toasts & Thor Mjolnir AI cursor
        try:
            from core.floating_ui import ContextualNotificationManager, FloatingVoicePill
            self.floating_pill = FloatingVoicePill()
            self.floating_pill.set_reduced_motion(bool(_ap.get("reduced_motion", False)))
            if hasattr(self, "_motion"):
                self.floating_pill.set_display_refresh_rate(self._motion.hz)
            self.floating_pill.cancel_requested.connect(self._cancel_active_command)
            self.floating_pill.mute_toggle_requested.connect(self._toggle_mic_mute)
            self.floating_pill.open_dashboard_requested.connect(self.raise_workspace)
            self.floating_pill.set_muted(bool(self.muted))
            self.orb_partial.connect(self._on_orb_partial_ui)
            self.toast_manager = ContextualNotificationManager(self)
        except Exception:
            self.floating_pill = None
            self.toast_manager = None
        try:
            from core.ai_cursor import AICursorOverlay
            self.ai_cursor = AICursorOverlay() if AICursorOverlay is not None else None
            if self.ai_cursor is not None:
                self.ai_cursor.set_reduced_motion(bool(_ap.get("reduced_motion", False)))
                if hasattr(self, "_motion"):
                    self.ai_cursor.set_display_refresh_rate(self._motion.hz)
        except Exception:
            self.ai_cursor = None

        icon_path = Path(__file__).resolve().parent / "assets" / "icons" / "jarvis.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        # Always land on the clean "What can I help with?" Home dashboard on launch
        # (all previous chats remain safely preserved under Chats).
        self._force_home_hero = True
        self._load_chat_store()
        self._sync_boards_ui()
        self._load_layout_state()
        self.refresh_all_lightweight()
        from core.smoke_isolation import active
        if active():
            self.setWindowTitle("ISOLATED: no external profile data found")
            self._proactive_enabled = False
            if self._wa_incoming_timer is not None:
                self._wa_incoming_timer.stop()
        elif os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            if self._proactive_enabled:
                self._proactive_timer.start()
            QTimer.singleShot(4000, self._trigger_startup_proactive_sync)
            QTimer.singleShot(250, self._warm_async_caches)

    @property
    def _workspace_dir(self) -> Path:
        return profile_root() / "workspace"

    @property
    def _chats_path(self) -> Path:
        return self._workspace_dir / "chats.json"

    @property
    def _layout_path(self) -> Path:
        return self._workspace_dir / "layout.json"

    # ═══════════════════════════════════════════════════════════════════════════
    # LAYOUT CONSTRUCTION (TOP CHROME + ZONES A / B / C / D)
    # ═══════════════════════════════════════════════════════════════════════════
    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("WorkspaceRoot")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- Minimal Top Chrome Header ---
        header = QWidget()
        self.header_chrome = header
        header.setObjectName("HeaderChrome")
        header.setProperty("minimal", "true")
        header.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        header.setFixedHeight(48)
        h_lay = QHBoxLayout(header)
        self._header_layout = h_lay
        h_lay.setContentsMargins(14, 6, 14, 6)
        h_lay.setSpacing(8)

        self.toggle_chat_btn = QPushButton("≡")
        self.toggle_chat_btn.setObjectName("GhostBtn")
        self.toggle_chat_btn.setToolTip("Toggle Chat Sidebar")
        self.toggle_chat_btn.clicked.connect(self._toggle_chat_sidebar)
        h_lay.addWidget(self.toggle_chat_btn)

        self.board_combo = QComboBox()
        self.board_combo.setMinimumWidth(112)
        self.board_combo.setToolTip("Switch Workspace Board")
        self.board_combo.currentIndexChanged.connect(self._on_board_combo_changed)
        h_lay.addWidget(self.board_combo)

        self.search_input = QLineEdit()
        self.search_input.setObjectName("GlobalSearchInput")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumWidth(140)
        self.search_input.setPlaceholderText("Search frames, docs, mail, calendar  (Ctrl+K)")
        self.search_input.returnPressed.connect(self.run_unified_search)
        h_lay.addWidget(self.search_input, 1)

        self._header_home_spacer = QWidget()
        self._header_home_spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        h_lay.addWidget(self._header_home_spacer, 1)

        self.golden_orb = GoldenOrbWidget(self, size=36)
        self.golden_orb.set_reduced_motion(bool(getattr(self._motion, "reduced_motion", False)))
        self.golden_orb.clicked.connect(self._trigger_voice_turn)
        try:
            from core.design_tokens import load_appearance_prefs
            _ap0 = load_appearance_prefs()
            self.golden_orb.setVisible(bool(_ap0.get("show_legacy_orb", False)))
            if not bool(_ap0.get("show_legacy_orb", False)):
                self.golden_orb.pause()
        except Exception:
            self.golden_orb.setVisible(False)
            self.golden_orb.pause()
        h_lay.addWidget(self.golden_orb)

        self.activity_strip = ConnectedActivityStrip(self)
        self.activity_strip.setStyleSheet("background: transparent; border: none;")
        self.activity_strip.set_cancel_callback(self._cancel_active_command)
        h_lay.addWidget(self.activity_strip)

        self.voice_pill = QPushButton(self._voice_display_label("Idle"))
        self.voice_pill.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.voice_pill.setMaximumWidth(230)
        self.voice_pill.setToolTip("Gemini Live Charon Native Audio & EN/HI/Hinglish Active — Click for Voice & Mic Settings")
        self.voice_pill.clicked.connect(lambda: self.switch_section(13, defer_refresh=True))
        h_lay.addWidget(self.voice_pill)

        self.model_warmup_lbl = QLabel("")
        self.model_warmup_lbl.setObjectName("ModelWarmupBadge")
        self.model_warmup_lbl.setToolTip("Local AI model warmup status (Auto prewarm and first request use llama3.1:8b)")
        self.model_warmup_lbl.setVisible(False)
        h_lay.addWidget(self.model_warmup_lbl)

        self.privacy_indicator_lbl = QLabel("● MIC/CAM/SCR: OFF")
        self.privacy_indicator_lbl.setObjectName("PrivacyIndicator")
        self.privacy_indicator_lbl.setToolTip("Live hardware & capture indicator (Microphone / Camera / Screen)")
        h_lay.addWidget(self.privacy_indicator_lbl)

        self.outbox_badge_btn = QPushButton("Outbox (0)")
        self.outbox_badge_btn.setToolTip("AI Outbox & Approval Centre (Shortcut: O)")
        self.outbox_badge_btn.clicked.connect(lambda: self.switch_section(12, defer_refresh=True))
        h_lay.addWidget(self.outbox_badge_btn)

        self.bell_btn = QPushButton("🔔 (0)")
        self.bell_btn.setToolTip("Reminders & Notices")
        self.bell_btn.clicked.connect(self._show_notifications_menu)
        h_lay.addWidget(self.bell_btn)

        self.toggle_frames_btn = QPushButton("◫")
        self.toggle_frames_btn.setObjectName("GhostBtn")
        self.toggle_frames_btn.setToolTip("Toggle Right Frame Cards Panel")
        self.toggle_frames_btn.clicked.connect(self._toggle_right_pane)
        h_lay.addWidget(self.toggle_frames_btn)

        # Keep Home header clean & airy like the approved reference
        self._header_secondary_widgets = [
            self.toggle_chat_btn,
            self.board_combo,
            self.search_input,
            self.activity_strip,
            self.voice_pill,
            self.privacy_indicator_lbl,
            self.outbox_badge_btn,
            self.bell_btn,
            self.toggle_frames_btn,
        ]
        for _w in self._header_secondary_widgets:
            _w.setVisible(False)

        # ZONE A: Slim Hedwig/VoiceOS Left Sidebar (~19% width, Brand + 6 Items + Profile Footer)
        self.left_rail = QWidget()
        self.left_rail.setObjectName("LeftRail")
        self.left_rail.setFixedWidth(286)
        rail_lay = QVBoxLayout(self.left_rail)
        rail_lay.setContentsMargins(18, 22, 18, 16)
        rail_lay.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(8, 0, 4, 22)
        brand_row.setSpacing(12)
        brand_row.addWidget(_BlueRingWidget(42, self.left_rail))
        b_col = QVBoxLayout()
        b_col.setSpacing(0)
        b_title = QLabel("JARVIS")
        b_title.setObjectName("BrandTitle")
        b_sub = QLabel("Intelligent Workspace")
        b_sub.setObjectName("BrandSub")
        b_col.addWidget(b_title)
        b_col.addWidget(b_sub)
        brand_row.addLayout(b_col, 1)
        rail_lay.addLayout(brand_row)

        for idx, name in enumerate(self.NAV_SECTIONS):
            ico = get_app_icon(section_icon_key(name), size=22)
            btn = QPushButton(f"  {name}" if not ico.isNull() else f"{self.NAV_ICONS.get(name, '•')}   {name}")
            if not ico.isNull():
                btn.setIcon(ico)
                btn.setIconSize(QSize(22, 22))
            btn.setObjectName("RailItem")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            btn.setToolTip(name.replace("&&", "&"))
            btn.setProperty("active", "true" if idx == 0 else "false")
            if name == "Chats":
                btn.clicked.connect(self._open_chat)
            else:
                target_page = self.NAV_STACK_MAP[idx] if idx < len(self.NAV_STACK_MAP) else 0
                def _go_section(_checked=False, tp=target_page):
                    self._chat_view_requested = False
                    if tp == 0:
                        self._force_home_hero = True
                        self._render_current_thread()
                    self.switch_section(tp, defer_refresh=True)
                btn.clicked.connect(_go_section)
            rail_lay.addWidget(btn)
            self._rail_buttons.append(btn)

        rail_lay.addStretch(1)

        # Bottom Profile Footer (dynamic display name from Settings -> Profile; zero hardcoded PII)
        prof_div = QFrame()
        prof_div.setObjectName("ActivityDivider")
        prof_div.setFrameShape(QFrame.Shape.HLine)
        rail_lay.addWidget(prof_div)
        rail_lay.addSpacing(6)

        prof_card = QFrame()
        prof_card.setObjectName("ProfileFooterCard")
        prof_card.setCursor(Qt.CursorShape.PointingHandCursor)
        pf_lay = QHBoxLayout(prof_card)
        pf_lay.setContentsMargins(6, 6, 6, 6)
        pf_lay.setSpacing(10)

        from core.user_storage import get_user_display_name
        _disp_name = get_user_display_name()
        _initials = "".join(part[0].upper() for part in _disp_name.split()[:2] if part) or "U"
        self.rail_avatar_lbl = QLabel(_initials)
        self.rail_avatar_lbl.setObjectName("ProfileAvatar")
        self.rail_avatar_lbl.setFixedSize(42, 42)
        self.rail_avatar_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pf_lay.addWidget(self.rail_avatar_lbl)

        pf_col = QVBoxLayout()
        pf_col.setSpacing(2)
        self.rail_user_name_lbl = QLabel(_disp_name)
        self.rail_user_name_lbl.setStyleSheet("font-size: 10.5pt; font-weight: 600;")
        self.rail_user_status_lbl = QLabel("●  Online")
        self.rail_user_status_lbl.setStyleSheet("font-size: 8.8pt; color: #16A34A;")
        pf_col.addWidget(self.rail_user_name_lbl)
        pf_col.addWidget(self.rail_user_status_lbl)
        pf_lay.addLayout(pf_col, 1)

        self.profile_menu_btn = QPushButton("⌄")
        self.profile_menu_btn.setObjectName("GhostBtn")
        self.profile_menu_btn.setStyleSheet("padding: 0px; font-size: 11pt;")
        self.profile_menu_btn.setToolTip("Profile, Settings & Actions")
        self.profile_menu_btn.setFixedSize(28, 28)
        def _show_profile_menu():
            m = QMenu(self)
            m.addAction("Profile && Settings", lambda: self.switch_section(13, defer_refresh=True))
            m.addAction("+ New Frame", self._create_frame_dialog)
            m.addSeparator()
            m.addAction("Quit JARVIS", lambda: self._request_workspace_quit(trigger="menu"))
            m.exec(self.profile_menu_btn.mapToGlobal(self.profile_menu_btn.rect().topLeft()))
        self.profile_menu_btn.clicked.connect(_show_profile_menu)
        pf_lay.addWidget(self.profile_menu_btn)

        # Compact subtle guarded Quit button (never blocks with a modal menu on click)
        self.quit_workspace_btn = QPushButton("⏻")
        self.quit_workspace_btn.setObjectName("GhostBtn")
        self.quit_workspace_btn.setStyleSheet("padding: 0px; font-size: 10.5pt;")
        self.quit_workspace_btn.setAccessibleName("Quit JARVIS")
        self.quit_workspace_btn.setToolTip("Quit JARVIS (Ctrl+Q)")
        self.quit_workspace_btn.setFixedSize(28, 28)
        self.quit_workspace_btn.clicked.connect(lambda: self._request_workspace_quit(trigger="button"))
        pf_lay.addWidget(self.quit_workspace_btn)
        rail_lay.addWidget(prof_card)

        self.rail_scroll = QScrollArea()
        rail_scroll = self.rail_scroll
        rail_scroll.setObjectName("RailScroll")
        rail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        rail_scroll.setWidgetResizable(True)
        rail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        rail_scroll.setFixedWidth(286)
        self.left_rail.setMinimumWidth(0)
        self.left_rail.setMaximumWidth(286)
        rail_scroll.setWidget(self.left_rail)

        # --- 4-Zone Body (Left Rail full height, Header sits cleanly above Center Canvas) ---
        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(0)
        outer.addLayout(body_row, 1)
        body_row.addWidget(rail_scroll)

        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)
        right_col.addWidget(header)
        body_row.addLayout(right_col, 1)

        # Resizable Splitter for Zones B, C, D
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setChildrenCollapsible(False)
        self.main_splitter.setHandleWidth(1)
        right_col.addWidget(self.main_splitter, 1)

        # ZONE B: Chat Navigation Sidebar
        self.chat_sidebar = QWidget()
        self.chat_sidebar.setObjectName("ChatSidebar")
        cs_lay = QVBoxLayout(self.chat_sidebar)
        cs_lay.setContentsMargins(10, 12, 10, 10)
        cs_lay.setSpacing(8)

        cs_hdr = QHBoxLayout()
        self.board_title_lbl = QLabel("Personal")
        self.board_title_lbl.setStyleSheet("font-weight: 600; font-size: 10.5pt;")
        cs_hdr.addWidget(self.board_title_lbl, 1)
        new_chat_btn = QPushButton("+ New Chat")
        new_chat_btn.setObjectName("PrimaryBtn")
        new_chat_btn.clicked.connect(lambda: self.new_chat_session())
        cs_hdr.addWidget(new_chat_btn)
        cs_lay.addLayout(cs_hdr)

        self.chat_search_input = QLineEdit()
        self.chat_search_input.setPlaceholderText("Search chats...")
        self.chat_search_input.textChanged.connect(lambda _t: self._refresh_sessions_list(render=False))
        cs_lay.addWidget(self.chat_search_input)

        folder_row = QHBoxLayout()
        self.folder_combo = QComboBox()
        self.folder_combo.currentTextChanged.connect(self._on_folder_changed)
        folder_row.addWidget(self.folder_combo, 1)
        add_f_btn = QPushButton("+")
        add_f_btn.setFixedWidth(30)
        add_f_btn.setToolTip("New Chat Folder")
        add_f_btn.clicked.connect(self._create_folder_dialog)
        folder_row.addWidget(add_f_btn)
        cs_lay.addLayout(folder_row)

        self.sessions_list = QListWidget()
        self.sessions_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.sessions_list.customContextMenuRequested.connect(self._show_chat_context_menu)
        self.sessions_list.currentItemChanged.connect(self._on_session_selected)
        cs_lay.addWidget(self.sessions_list, 3)

        chat_ops = QGridLayout()
        for index, (lbl, fn) in enumerate([("Rename", self._rename_current_chat), ("Pin", self._toggle_pin_current_chat), ("Archive", self._archive_current_chat), ("Delete", self._delete_current_chat)]):
            b = QPushButton(lbl)
            b.setObjectName("GhostBtn")
            b.clicked.connect(fn)
            chat_ops.addWidget(b, index // 2, index % 2)
        cs_lay.addLayout(chat_ops)

        div_b = QFrame()
        div_b.setFrameShape(QFrame.Shape.HLine)
        div_b.setStyleSheet(f"color: {PALETTE['divider']}; max-height: 1px;")
        cs_lay.addWidget(div_b)

        agent_hdr = QLabel("STANDING AGENTS")
        agent_hdr.setStyleSheet(f"font-size: 8pt; font-weight: 700; color: {PALETTE['text_secondary']}; letter-spacing: 0.7px;")
        cs_lay.addWidget(agent_hdr)
        self.agent_sidebar_list = QListWidget()
        self.agent_sidebar_list.setMaximumHeight(150)
        self.agent_sidebar_list.itemClicked.connect(self._open_agent_thread)
        cs_lay.addWidget(self.agent_sidebar_list, 1)

        self.main_splitter.addWidget(self.chat_sidebar)

        # ZONE C: Pure White Central Canvas & Views
        self.center_container = QWidget()
        self.center_container.setObjectName("CenterCanvas")
        cc_lay = QVBoxLayout(self.center_container)
        cc_lay.setContentsMargins(0, 0, 0, 0)
        cc_lay.setSpacing(0)

        self.loading_bar = QProgressBar()
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setFixedHeight(2)
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setStyleSheet(f"QProgressBar {{ border: none; background: transparent; }} QProgressBar::chunk {{ background: {PALETTE['accent']}; }}")
        self.loading_bar.hide()
        cc_lay.addWidget(self.loading_bar)

        self.center_stack = QStackedWidget()
        self.center_stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self._build_home_chat_page()        # 0
        self._build_frames_gallery_page()   # 1
        self._build_boards_page()           # 2
        self._build_mail_page()             # 3
        self._build_calendar_page()         # 4
        self._build_tasks_page()            # 5
        self._build_documents_page()        # 6
        self._build_web_page()              # 7
        self._build_college_page()          # 8
        self.center_stack.addWidget(QWidget())  # 9 (retired Stock Market slot — preserves indices 10..14)
        self._build_agents_page()           # 10
        self._build_search_page()           # 11
        self._build_connections_page()      # 12
        self._build_settings_page()         # 13
        self._build_expanded_frame_page()   # 14
        cc_lay.addWidget(self.center_stack, 1)

        self.main_splitter.addWidget(self.center_container)

        # ZONE D: Right-Side Compact White Frame Cards
        self.right_frames_pane = QWidget()
        self.right_frames_pane.setObjectName("RightFramePane")
        self.right_frames_pane.setMinimumWidth(250)
        rf_lay = QVBoxLayout(self.right_frames_pane)
        rf_lay.setContentsMargins(10, 12, 10, 12)
        rf_lay.setSpacing(8)

        rf_hdr = QHBoxLayout()
        rf_title = QLabel("Frame Cards")
        rf_title.setStyleSheet("font-weight: 600; font-size: 10.5pt;")
        rf_hdr.addWidget(rf_title, 1)
        ref_btn = QPushButton("↻")
        ref_btn.setObjectName("GhostBtn")
        ref_btn.setToolTip("Refresh Frames")
        ref_btn.clicked.connect(self.refresh_frames)
        new_f_btn = QPushButton("+")
        new_f_btn.setObjectName("GhostBtn")
        new_f_btn.setToolTip("Create Frame")
        new_f_btn.clicked.connect(self._create_frame_dialog)
        rf_hdr.addWidget(ref_btn)
        rf_hdr.addWidget(new_f_btn)
        rf_lay.addLayout(rf_hdr)

        self.cards_scroll = QScrollArea()
        self.cards_scroll.viewport().installEventFilter(self)
        self.cards_scroll.setWidgetResizable(True)
        self.cards_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cards_scroll.setStyleSheet("QScrollArea, QWidget { background: transparent; border: none; }")
        self.cards_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.cards_host = QWidget()
        self.cards_host.setStyleSheet("background: transparent;")
        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(2, 2, 2, 2)
        self.cards_layout.setSpacing(10)
        self.cards_layout.addStretch(1)
        self.cards_scroll.setWidget(self.cards_host)
        rf_lay.addWidget(self.cards_scroll, 1)

        self.minimized_strip_btn = QPushButton("Restore Minimized (0)")
        self.minimized_strip_btn.setObjectName("GhostBtn")
        self.minimized_strip_btn.clicked.connect(self._restore_minimized_menu)
        rf_lay.addWidget(self.minimized_strip_btn)

        self.main_splitter.addWidget(self.right_frames_pane)
        self.main_splitter.setSizes([225, 815, 326])
        # Home starts airy & clean — hide sidebars until user opens Chats / toggles panes
        self.chat_sidebar.setVisible(False)
        self.right_frames_pane.setVisible(False)
        self._sidebar_hidden = True
        self._frames_hidden = True
        self._sidebar_target_hidden = True
        self._frames_target_hidden = True

    # ═══════════════════════════════════════════════════════════════════════════
    # ZONE C PAGES (0–14)
    # ═══════════════════════════════════════════════════════════════════════════
    def _make_page_header(self, title_text: str, subtitle_text: str) -> QVBoxLayout:
        wrap = QVBoxLayout()
        wrap.setSpacing(2)
        t = QLabel(title_text)
        t.setObjectName("PageTitle")
        t.setWordWrap(True)
        t.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        s = QLabel(subtitle_text)
        s.setObjectName("SectionSubtitle")
        s.setWordWrap(True)
        s.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        wrap.addWidget(t)
        wrap.addWidget(s)
        return wrap

    # Page 0: Pure White Conversation Canvas + Composer + Inline Frames
    def _build_home_chat_page(self) -> None:
        w = QWidget()
        w.setObjectName("CenterCanvas")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(28, 16, 28, 18)
        lay.setSpacing(12)

        self.chat_scroll = QScrollArea()
        self.chat_scroll.setObjectName("ChatScroll")
        self.chat_scroll.viewport().installEventFilter(self)
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

        self.chat_feed_host = QWidget()
        self.chat_feed_host.setObjectName("ChatFeedHost")
        self.chat_feed_layout = QVBoxLayout(self.chat_feed_host)
        self.chat_feed_layout.setContentsMargins(4, 4, 4, 12)
        self.chat_feed_layout.setSpacing(12)
        self.chat_feed_layout.addStretch(1)
        self.chat_scroll.setWidget(self.chat_feed_host)
        lay.addWidget(self.chat_scroll, 1)

        # Compatibility plain-text shadow string tracker (never rendered over white bubbles)
        self._plain_chat_transcript = ""

        # Sleek Plush Pill Bottom Composer (full reference width, crisp vector paperclip/mic/send)
        composer_outer = QHBoxLayout()
        composer_outer.setContentsMargins(0, 6, 0, 12)
        composer = QFrame()
        composer.setObjectName("ComposerCard")
        composer.setFixedHeight(68)
        composer.setMinimumWidth(560)
        composer.setMaximumWidth(1140)
        composer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        _apply_soft_shadow(composer, blur=28, alpha=16)
        c_lay = QHBoxLayout(composer)
        c_lay.setContentsMargins(18, 10, 12, 10)
        c_lay.setSpacing(10)

        attach_btn = QPushButton("")
        attach_btn.setObjectName("ComposerAttachBtn")
        attach_btn.setFixedSize(42, 42)
        attach_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        attach_btn.setToolTip("Attach PDF, DOCX, PPTX, or Text file")
        def _make_clip_icon() -> QIcon:
            from PyQt6.QtCore import QPointF, QRectF
            from PyQt6.QtGui import QPainter, QPainterPath, QPen, QPixmap
            pm = QPixmap(42, 42)
            pm.fill(Qt.GlobalColor.transparent)
            cp = QPainter(pm)
            cp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            cp.translate(21.0, 21.0)
            cp.rotate(-42.0)
            cp.setPen(QPen(QColor("#64748B"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            cp.setBrush(Qt.BrushStyle.NoBrush)
            path = QPainterPath()
            path.moveTo(-8.0, 3.0)
            path.lineTo(6.0, 3.0)
            path.arcTo(QRectF(2.5, -4.0, 7.0, 7.0), -90, 180)
            path.lineTo(-9.0, -4.0)
            path.arcTo(QRectF(-13.5, -4.0, 9.0, 9.0), 90, 180)
            path.lineTo(4.0, 5.0)
            cp.drawPath(path)
            cp.end()
            return QIcon(pm)
        attach_btn.setIcon(_make_clip_icon())
        attach_btn.setIconSize(QSize(26, 26))
        attach_btn.clicked.connect(self._attach_document_dialog)
        c_lay.addWidget(attach_btn)

        self.chat_input = QLineEdit()
        self.chat_input.setFrame(False)
        self.chat_input.setStyleSheet("border: none; background: transparent; font-size: 12pt; padding: 2px 6px;")
        self.chat_input.setPlaceholderText("Ask or tell me what to do...")
        from core import mail_announcements
        def editing(value):
            mail_announcements.typing = bool(value.strip())
            if value:
                mail_announcements.interaction()
        self.chat_input.textChanged.connect(editing)
        self.chat_input.returnPressed.connect(self.send_chat_command)
        c_lay.addWidget(self.chat_input, 1)

        mic_btn = QPushButton("")
        mic_btn.setObjectName("ComposerMicBtn")
        mic_btn.setFixedSize(46, 46)
        mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        mic_btn.setToolTip("Talk to JARVIS (Gemini Charon)")
        def _make_mic_icon() -> QIcon:
            from PyQt6.QtCore import QPointF, QRectF
            from PyQt6.QtGui import QPainter, QPen, QPixmap
            pm = QPixmap(46, 46)
            pm.fill(Qt.GlobalColor.transparent)
            mp = QPainter(pm)
            mp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            mp.setPen(QPen(QColor("#2563EB"), 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            mp.setBrush(Qt.BrushStyle.NoBrush)
            cx, cy = 23.0, 23.0
            mp.drawRoundedRect(QRectF(cx - 3.8, cy - 8.5, 7.6, 11.6), 3.8, 3.8)
            mp.drawArc(QRectF(cx - 7.0, cy - 3.6, 14.0, 10.8), 180 * 16, 180 * 16)
            mp.drawLine(QPointF(cx, cy + 7.2), QPointF(cx, cy + 10.2))
            mp.end()
            return QIcon(pm)
        mic_btn.setIcon(_make_mic_icon())
        mic_btn.setIconSize(QSize(28, 28))
        mic_btn.clicked.connect(self._trigger_voice_turn)
        c_lay.addWidget(mic_btn)

        send_btn = QPushButton("↑")
        send_btn.setObjectName("ComposerSendBtn")
        send_btn.setFixedSize(52, 46)
        send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        send_btn.setToolTip("Send command (Enter)")
        send_btn.clicked.connect(self.send_chat_command)
        c_lay.addWidget(send_btn)

        # Keep compatibility buttons constructed (hidden on clean Home composer; actions accessible via cards & shortcuts)
        self.analyze_screen_btn = QPushButton("Analyze Screen")
        self.analyze_screen_btn.setObjectName("GhostBtn")
        self.analyze_screen_btn.setToolTip("Capture & analyze your current active window or PDF with Vision")
        self.analyze_screen_btn.clicked.connect(self._analyze_current_screen_action)
        self.analyze_screen_btn.hide()
        self.mute_button = QPushButton("Mute mic")
        self.mute_button.setObjectName("GhostBtn")
        self.mute_button.clicked.connect(self._toggle_mic_mute)
        self.mute_button.hide()

        composer_outer.addStretch(1)
        composer_outer.addWidget(composer, 10)
        composer_outer.addStretch(1)
        lay.addLayout(composer_outer)
        self.center_stack.addWidget(w)

    # Page 1: All Frames Gallery
    def _build_frames_gallery_page(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(12)
        top = QHBoxLayout()
        top.addLayout(self._make_page_header("Frames", "All 17 interactive workspace frames with persistent state and live refresh."), 1)
        create_b = QPushButton("+ New Frame")
        create_b.setObjectName("PrimaryBtn")
        create_b.clicked.connect(self._create_frame_dialog)
        top.addWidget(create_b)
        lay.addLayout(top)

        self.frames_gallery_list = QListWidget()
        self.frames_gallery_list.itemDoubleClicked.connect(lambda it: self.expand_frame(str(it.data(Qt.ItemDataRole.UserRole) or "")))
        lay.addWidget(self.frames_gallery_list, 1)
        self.center_stack.addWidget(w)

    # Page 2: Boards Overview
    def _build_boards_page(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(12)
        lay.addLayout(self._make_page_header("Workspace Boards", "Switch seamlessly between dedicated contexts without resetting chat history or closing frames."))
        self.boards_grid_host = QWidget()
        self.boards_grid = QGridLayout(self.boards_grid_host)
        self.boards_grid.setSpacing(12)
        lay.addWidget(self.boards_grid_host, 1)
        self.center_stack.addWidget(w)

    # Page 3: Mail & Reply Studio
    def _build_mail_page(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(10)
        lay.addLayout(self._make_page_header("Mail Intelligence & Reply Studio", "Separated Personal Google, College Google, and Outlook accounts with Outbox-staged drafts."))
        hdr = QHBoxLayout()
        from core.user_storage import default_college_email, default_personal_email
        _p_disp = default_personal_email()
        _c_disp = default_college_email()
        self.mail_account_combo = QComboBox()
        self.mail_account_combo.addItem("All Accounts", "all")
        self.mail_account_combo.addItem(f"Personal Google ({_p_disp or 'Not configured'})", "personal")
        self.mail_account_combo.addItem(f"College Google ({_c_disp or 'Not configured'})", "college")
        self.mail_account_combo.addItem("Outlook", "outlook")
        self.mail_account_combo.currentIndexChanged.connect(self._refresh_mail_ui)
        hdr.addWidget(self.mail_account_combo)
        sync_btn = QPushButton("Sync Selected")
        sync_btn.setObjectName("PrimaryBtn")
        sync_btn.clicked.connect(self._sync_mail_action)
        unans_btn = QPushButton("Unanswered")
        unans_btn.clicked.connect(self._show_unanswered_mail)
        ext_btn = QPushButton("Extract Tasks")
        ext_btn.clicked.connect(self._extract_tasks_from_selected_mail)
        hdr.addWidget(sync_btn)
        hdr.addWidget(unans_btn)
        hdr.addWidget(ext_btn)
        hdr.addStretch(1)
        lay.addLayout(hdr)

        hdr2 = QHBoxLayout()
        p_inbox_btn = QPushButton("Open Personal Inbox Frame")
        p_inbox_btn.clicked.connect(lambda: self.open_inbox_frame("personal"))
        c_inbox_btn = QPushButton("Open College Inbox Frame")
        c_inbox_btn.clicked.connect(lambda: self.open_inbox_frame("college"))
        hdr2.addWidget(p_inbox_btn)
        hdr2.addWidget(c_inbox_btn)
        hdr2.addStretch(1)
        lay.addLayout(hdr2)

        self.mail_auth_banner = QLabel("Account Status: Checking...")
        self.mail_auth_banner.setObjectName("StatusBadge")
        self.mail_auth_banner.setWordWrap(True)
        lay.addWidget(self.mail_auth_banner)

        self.mail_list = QListWidget()
        self.mail_list.currentItemChanged.connect(self._on_mail_selected)
        lay.addWidget(self.mail_list, 1)

        studio = QFrame()
        studio.setObjectName("WhiteCard")
        s_lay = QVBoxLayout(studio)
        s_lay.setContentsMargins(12, 10, 12, 10)
        s_lay.setSpacing(6)
        self.mail_summary_lbl = QLabel("Reply Studio — select a thread or compose a new Outbox draft.")
        self.mail_summary_lbl.setWordWrap(True)
        self.mail_summary_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; border: none;")
        self.reply_to = QLineEdit()
        self.reply_to.setPlaceholderText("Recipient email")
        self.reply_subj = QLineEdit()
        self.reply_subj.setPlaceholderText("Subject")
        self.reply_body = QTextEdit()
        self.reply_body.setPlaceholderText("Write or refine reply...")
        self.reply_body.setMaximumHeight(120)
        stage_btn = QPushButton("Stage Draft in Approval Outbox")
        stage_btn.setObjectName("PrimaryBtn")
        stage_btn.clicked.connect(self._stage_reply_in_outbox)
        s_lay.addWidget(self.mail_summary_lbl)
        s_lay.addWidget(self.reply_to)
        s_lay.addWidget(self.reply_subj)
        s_lay.addWidget(self.reply_body)
        s_lay.addWidget(stage_btn)
        lay.addWidget(studio)
        self.center_stack.addWidget(w)

    # Page 4: Calendar & Conflicts
    def _build_calendar_page(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(10)
        self._cal_view = "week"
        lay.addLayout(self._make_page_header("Calendar & Conflicts", "Personal Google, College Google, and local SNU timetable agenda with ICS import."))
        hdr = QHBoxLayout()
        self.cal_account_combo = QComboBox()
        self.cal_account_combo.addItem("All Calendars", "all")
        self.cal_account_combo.addItem("Personal Google", "personal")
        self.cal_account_combo.addItem("College Google", "college")
        self.cal_account_combo.addItem("Local & Timetable", "local")
        self.cal_account_combo.currentIndexChanged.connect(lambda: self.refresh_calendar(getattr(self, "_cal_view", "week")))
        hdr.addWidget(self.cal_account_combo)
        for vw in ("day", "week", "month"):
            b = QPushButton(vw.title())
            b.clicked.connect(lambda _=False, v=vw: self.refresh_calendar(v))
            hdr.addWidget(b)
        sync_cal_b = QPushButton("Sync Google")
        sync_cal_b.clicked.connect(self._sync_calendar_action)
        add_ev_b = QPushButton("+ Event")
        add_ev_b.setObjectName("PrimaryBtn")
        add_ev_b.clicked.connect(self._add_calendar_event_dialog)
        ics_b = QPushButton("Import .ics")
        ics_b.clicked.connect(self._import_ics_dialog)
        hdr.addWidget(sync_cal_b)
        hdr.addWidget(add_ev_b)
        hdr.addWidget(ics_b)
        hdr.addStretch(1)
        lay.addLayout(hdr)

        self.cal_reconnect_banner = QFrame()
        self.cal_reconnect_banner.setObjectName("WarningBanner")
        cb_lay = QHBoxLayout(self.cal_reconnect_banner)
        cb_lay.setContentsMargins(12, 8, 12, 8)
        cb_lay.setSpacing(10)
        self.cal_reconnect_lbl = QLabel("")
        self.cal_reconnect_lbl.setWordWrap(True)
        self.cal_reconnect_lbl.setStyleSheet("color: #92400E; font-size: 9pt; border: none; background: transparent;")
        cb_lay.addWidget(self.cal_reconnect_lbl, 1)
        self.cal_reconnect_btn = QPushButton("Reconnect Personal Calendar")
        self.cal_reconnect_btn.setObjectName("PrimaryBtn")
        self.cal_reconnect_btn.clicked.connect(lambda: self._connect_google_ui("personal", "calendar_read"))
        cb_lay.addWidget(self.cal_reconnect_btn)
        self.cal_reconnect_banner.hide()
        lay.addWidget(self.cal_reconnect_banner)

        self.calendar_table = QTableWidget(0, 5)
        self.calendar_table.setHorizontalHeaderLabels(["Start", "End", "Title", "Location", "Account"])
        self.calendar_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.calendar_table, 1)
        self.center_stack.addWidget(w)

    # Page 5: Tasks & Assignments
    def _open_scheduled_actions(self):
        from core.scheduled_actions_ui import ScheduledDialog
        try:
            dialog = ScheduledDialog(self)
            dialog.exec()
            dialog.deleteLater()
        except Exception as exc:
            QMessageBox.warning(self, "Scheduled Actions", f"Task storage unavailable ({type(exc).__name__}).")

    def _build_tasks_page(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(10)
        hdr = QHBoxLayout()
        hdr.addLayout(self._make_page_header("Tasks & To-Dos", "Unified personal tasks and academic assignment deadlines."), 1)
        add_t = QPushButton("+ Add Task")
        add_t.setObjectName("PrimaryBtn")
        add_t.clicked.connect(self._add_task_dialog)
        done_t = QPushButton("Complete Selected")
        done_t.clicked.connect(self._complete_selected_task)
        hdr.addWidget(add_t)
        hdr.addWidget(done_t)
        from core.scheduled_actions_ui import operator_access
        permissions = QPushButton("Operator access")
        permissions.clicked.connect(lambda: operator_access(self))
        lay.addLayout(hdr)
        lay.addWidget(permissions)

        scheduled = QPushButton("Scheduled Actions")
        scheduled.clicked.connect(self._open_scheduled_actions)
        lay.addWidget(scheduled)
        self.tasks_list = QListWidget()
        lay.addWidget(self.tasks_list, 1)
        self.center_stack.addWidget(w)

    # Page 6: Documents, Datasheets & PDF Extraction
    def _build_documents_page(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(10)
        lay.addLayout(self._make_page_header("Documents, PDFs, Datasheets & Drive", "Versioned docs, interactive datasheets, PDF frame extraction, and separated Google Drive."))
        hdr = QHBoxLayout()
        self.docs_mode_combo = QComboBox()
        self.docs_mode_combo.addItem("Documents & PDFs", "docs")
        self.docs_mode_combo.addItem("Datasheets", "sheets")
        self.docs_mode_combo.addItem("Personal Google Drive", "drive_personal")
        self.docs_mode_combo.addItem("College Google Drive", "drive_college")
        self.docs_mode_combo.currentIndexChanged.connect(self.refresh_documents_ui)
        hdr.addWidget(self.docs_mode_combo)
        pdf_btn = QPushButton("Open PDF / File")
        pdf_btn.clicked.connect(self._attach_document_dialog)
        ds_btn = QPushButton("+ Datasheet")
        ds_btn.clicked.connect(self._new_datasheet_dialog)
        row_btn = QPushButton("+ Row")
        row_btn.clicked.connect(self._add_datasheet_row_dialog)
        exp_btn = QPushButton("Export")
        exp_btn.clicked.connect(self._export_current_document)
        save_btn = QPushButton("Save Version")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.clicked.connect(self._save_new_document)
        hdr.addWidget(pdf_btn)
        hdr.addWidget(ds_btn)
        hdr.addWidget(row_btn)
        hdr.addWidget(exp_btn)
        hdr.addWidget(save_btn)
        hdr.addStretch(1)
        lay.addLayout(hdr)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.docs_list = QListWidget()
        self.docs_list.currentItemChanged.connect(self._on_doc_selected)
        split.addWidget(self.docs_list)

        ed_wrap = QWidget()
        ed_lay = QVBoxLayout(ed_wrap)
        self.docs_title = QLineEdit()
        self.docs_title.setPlaceholderText("Document or datasheet title...")
        self.docs_editor = QTextEdit()
        self.docs_editor.setPlaceholderText("Write markdown, structured notes, or inspect PDF / datasheet rows...")
        ed_lay.addWidget(self.docs_title)
        ed_lay.addWidget(self.docs_editor, 1)
        split.addWidget(ed_wrap)
        split.setSizes([240, 540])
        lay.addWidget(split, 1)
        self._active_doc_id: Optional[str] = None
        self._active_sheet_id: Optional[str] = None
        self.center_stack.addWidget(w)

    # Page 7: Web Pages & SNU Links
    def _build_web_page(self) -> None:
        self.web_scroll = QScrollArea()
        self.web_scroll.setWidgetResizable(True)
        self.web_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.web_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        w = QWidget()
        w.setMinimumWidth(0)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(12)
        lay.addLayout(
            self._make_page_header(
                "Web, WhatsApp & Screen Studio",
                "Inspect active screens/PDFs with Vision, launch SNU portals, and control approval-gated WhatsApp workflows.",
            )
        )

        row = QHBoxLayout()
        self.web_url_input = QLineEdit()
        self.web_url_input.setPlaceholderText("https://...")
        pin_web = QPushButton("Save Web Frame")
        pin_web.setObjectName("PrimaryBtn")
        pin_web.clicked.connect(self._create_web_frame_from_input)
        row.addWidget(self.web_url_input, 1)
        row.addWidget(pin_web)
        lay.addLayout(row)

        from PyQt6.QtWidgets import QGridLayout
        quick = QGridLayout()
        quick.setSpacing(6)
        for q_idx, (key, label) in enumerate([
            ("links", "Open SNU Links"),
            ("attendance", "Course-Wise Attendance"),
            ("peoplesoft", "Open SNU PeopleSoft"),
        ]):
            b = QPushButton(label)
            b.setMinimumWidth(0)
            b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            b.clicked.connect(lambda _=False, k=key: self._open_snu_portal_btn(k))
            quick.addWidget(b, q_idx // 2, q_idx % 2)
        lay.addLayout(quick)

        # Card A: Screen & Active Window Vision (full width, compact responsive rows)
        scr_card = QFrame()
        scr_card.setObjectName("WhiteCard")
        scr_card.setMinimumWidth(0)
        scr_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        _apply_soft_shadow(scr_card, blur=12, alpha=8)
        scr_lay = QVBoxLayout(scr_card)
        scr_lay.setContentsMargins(14, 10, 14, 10)
        scr_lay.setSpacing(8)
        scr_hdr = QHBoxLayout()
        scr_title_lbl = QLabel("<b>Screen & Active Document Vision</b>")
        scr_title_lbl.setWordWrap(True)
        scr_title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        scr_hdr.addWidget(scr_title_lbl, 1)
        self.screen_status_badge = QLabel("Active Window: Ready")
        self.screen_status_badge.setObjectName("StatusBadge")
        scr_hdr.addWidget(self.screen_status_badge)
        scr_lay.addLayout(scr_hdr)

        self.screen_query_input = QLineEdit()
        self.screen_query_input.setMinimumWidth(0)
        self.screen_query_input.setPlaceholderText("Ask about visible window, PDF, browser, or error...")
        self.screen_query_input.returnPressed.connect(self._analyze_current_screen_action)
        scr_lay.addWidget(self.screen_query_input)
        scr_btn_row = QHBoxLayout()
        scr_btn_row.setSpacing(8)
        self.studio_screen_btn = QPushButton("Analyze Current Screen")
        self.studio_screen_btn.setObjectName("PrimaryBtn")
        self.studio_screen_btn.clicked.connect(self._analyze_current_screen_action)
        inspect_win_btn = QPushButton("Inspect Active Window")
        inspect_win_btn.clicked.connect(self._inspect_active_context_action)
        scr_btn_row.addWidget(self.studio_screen_btn)
        scr_btn_row.addWidget(inspect_win_btn)
        scr_btn_row.addStretch(1)
        scr_lay.addLayout(scr_btn_row)
        lay.addWidget(scr_card)

        # Card B: Approval-Gated WhatsApp Workflow (responsive grid at 1280x720)
        wa_card = QFrame()
        wa_card.setObjectName("WhiteCard")
        wa_card.setMinimumWidth(0)
        wa_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.wa_card = wa_card
        _apply_soft_shadow(wa_card, blur=12, alpha=8)
        wa_lay = QVBoxLayout(wa_card)
        wa_lay.setContentsMargins(14, 10, 14, 10)
        wa_lay.setSpacing(8)
        wa_hdr = QHBoxLayout()
        wa_title_lbl = QLabel("<b>WhatsApp Hub (Approval-Gated)</b>")
        wa_title_lbl.setWordWrap(True)
        wa_title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        wa_hdr.addWidget(wa_title_lbl, 1)
        self.wa_status_badge = QLabel("WhatsApp: Ready")
        self.wa_status_badge.setObjectName("StatusBadge")
        wa_hdr.addWidget(self.wa_status_badge)
        wa_lay.addLayout(wa_hdr)
        self.wa_auto_reply_notice = QLabel(
            "Auto-reply unavailable from chat previews. JARVIS cannot verify who sent "
            "the last message. Open the chat and review it before replying manually."
        )
        self.wa_auto_reply_notice.setWordWrap(True)
        self.wa_auto_reply_notice.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        wa_lay.addWidget(self.wa_auto_reply_notice)

        wa_inputs = QHBoxLayout()
        wa_inputs.setSpacing(6)
        self.wa_contact_input = QLineEdit()
        self.wa_contact_input.setMinimumWidth(80)
        self.wa_contact_input.setPlaceholderText("Contact name or number")
        self.wa_message_input = QLineEdit()
        self.wa_message_input.setMinimumWidth(100)
        self.wa_message_input.setPlaceholderText("Message text (confirms before sending)...")
        wa_inputs.addWidget(self.wa_contact_input, 1)
        wa_inputs.addWidget(self.wa_message_input, 2)
        wa_lay.addLayout(wa_inputs)

        wa_actions_grid = QGridLayout()
        wa_actions_grid.setSpacing(6)
        for idx_btn, (label, cb) in enumerate((
            ("Open App", lambda: self._whatsapp_action("open")),
            ("Open Chat", lambda: self._whatsapp_action("open_chat")),
            ("Send (Approve)", self._whatsapp_send_action),
            ("Send File (Approve)", self._whatsapp_send_file_action),
            ("Voice Call", lambda: self._whatsapp_call_action("voice")),
            ("Video Call", lambda: self._whatsapp_call_action("video")),
            ("Read Recent", lambda: self._whatsapp_action("read")),
        )):
            btn = QPushButton(label)
            btn.setObjectName("ChipBtn")
            btn.setMinimumWidth(0)
            btn.clicked.connect(cb)
            wa_actions_grid.addWidget(btn, idx_btn // 2, idx_btn % 2)
        wa_lay.addLayout(wa_actions_grid)
        call_row = QHBoxLayout()
        call_row.setSpacing(6)
        check_calls = QPushButton("Check calls")
        check_calls.setObjectName("ChipBtn")
        check_calls.clicked.connect(lambda: self._workspace_whatsapp_call("inspect"))
        call_row.addWidget(check_calls)
        self.wa_incoming_alerts_chk = QCheckBox("Incoming alerts")
        self.wa_incoming_alerts_chk.setChecked(False)
        self.wa_incoming_alerts_chk.setToolTip("Opt-in check for visible incoming WhatsApp Desktop call windows when enabled.")
        self.wa_incoming_alerts_chk.toggled.connect(self._toggle_wa_incoming_alerts)
        call_row.addWidget(self.wa_incoming_alerts_chk)
        call_row.addStretch(1)
        self.wa_call_state = QLabel("Check WhatsApp for available call controls.")
        self.wa_call_state.setTextFormat(Qt.TextFormat.PlainText)
        self.wa_call_state.setWordWrap(True)
        self.wa_call_state.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._wa_incoming_timer: Optional[QTimer] = None
        self._wa_call_target = None
        self._wa_call_buttons = {}
        call_btns_grid = QGridLayout()
        call_btns_grid.setSpacing(6)
        for c_idx, (action, label) in enumerate((
            ("answer", "Answer"),
            ("decline", "Decline"),
            ("end_call", "End call"),
            ("mute_call", "Mute Call"),
            ("unmute_call", "Unmute Call"),
            ("camera_off", "Cam Off"),
            ("camera_on", "Cam On"),
            ("focus_call", "Focus Call"),
        )):
            button = QPushButton(label)
            button.setObjectName("ChipBtn")
            button.setMinimumWidth(0)
            button.hide()
            button.clicked.connect(lambda _checked=False, action=action: self._workspace_whatsapp_call(action))
            self._wa_call_buttons[action] = button
            call_btns_grid.addWidget(button, c_idx // 4, c_idx % 4)
        wa_lay.addLayout(call_row)
        wa_lay.addWidget(self.wa_call_state)
        wa_lay.addLayout(call_btns_grid)
        lay.addWidget(wa_card)

        self.web_log = QTextEdit()
        self.web_log.setReadOnly(True)
        self.web_log.document().setMaximumBlockCount(400)
        self.web_log.setPlaceholderText("Screen Vision results, WhatsApp actions, and SNU portal statuses appear here...")
        lay.addWidget(self.web_log, 1)

        # Wrap existing Web/WhatsApp/Vision page + Pure-White Coding Studio in clean QTabWidget
        coding_tab = QWidget()
        c_lay = QVBoxLayout(coding_tab)
        c_lay.setContentsMargins(16, 12, 16, 12)
        c_lay.setSpacing(10)

        c_hdr = QHBoxLayout()
        self._selected_coding_file: Optional[str] = None
        self.coding_branch_badge = QLabel("Repo: Workspace · Qwen 2.5 7B")
        self.coding_branch_badge.setObjectName("StatusBadge")
        c_hdr.addWidget(self.coding_branch_badge)
        c_hdr.addStretch(1)
        c_lay.addLayout(c_hdr)
        c_btns_grid = QGridLayout()
        c_btns_grid.setSpacing(6)
        for cb_idx, (lbl, cmd) in enumerate([
            ("Inspect Repo", "inspect"),
            ("Git Diff", "diff"),
            ("Run Pytest", "pytest -q tests/test_final_hardening_repairs.py"),
            ("Propose Fix", "propose"),
            ("Approve Edit", "apply_edit"),
            ("Rollback", "rollback"),
            ("History", "history"),
            ("Cancel", "cancel"),
        ]):
            b = QPushButton(lbl)
            b.setObjectName("ChipBtn")
            b.setMinimumWidth(0)
            if cmd == "inspect":
                b.clicked.connect(self._coding_inspect_repo)
            elif cmd == "diff":
                b.clicked.connect(self._coding_git_diff)
            elif cmd == "propose":
                b.clicked.connect(self._coding_propose_fix)
            elif cmd == "apply_edit":
                b.clicked.connect(self._coding_apply_approved_edit)
            elif cmd == "rollback":
                b.clicked.connect(self._coding_rollback_edit)
            elif cmd == "history":
                b.clicked.connect(self._coding_show_history)
            elif cmd == "cancel":
                b.clicked.connect(self._coding_cancel_run)
            else:
                b.clicked.connect(lambda _=False, c=cmd: self._coding_run_cmd(c))
            c_btns_grid.addWidget(b, cb_idx // 4, cb_idx % 4)
        c_lay.addLayout(c_btns_grid)

        cmd_row = QHBoxLayout()
        self.coding_cmd_input = QLineEdit()
        self.coding_cmd_input.setPlaceholderText("Run allowlisted command (e.g. pytest -q ..., git status, python -m py_compile ...) or ask Qwen 2.5 7B")
        self.coding_cmd_input.returnPressed.connect(lambda: self._coding_run_cmd(self.coding_cmd_input.text()))
        run_btn = QPushButton("Run")
        run_btn.setObjectName("PrimaryBtn")
        run_btn.clicked.connect(lambda: self._coding_run_cmd(self.coding_cmd_input.text()))
        ask_qwen_btn = QPushButton("Ask Qwen 2.5 7B")
        ask_qwen_btn.setObjectName("ChipBtn")
        ask_qwen_btn.clicked.connect(self._coding_ask_qwen)
        cmd_row.addWidget(self.coding_cmd_input, 1)
        cmd_row.addWidget(run_btn)
        cmd_row.addWidget(ask_qwen_btn)
        c_lay.addLayout(cmd_row)

        c_split = QSplitter(Qt.Orientation.Horizontal)
        self.coding_tree_list = QListWidget()
        self.coding_tree_list.setMaximumWidth(260)
        self.coding_tree_list.itemClicked.connect(self._coding_on_item_clicked)
        c_split.addWidget(self.coding_tree_list)
        self.coding_terminal_view = QTextEdit()
        self.coding_terminal_view.setReadOnly(True)
        self.coding_terminal_view.document().setMaximumBlockCount(400)
        self.coding_terminal_view.setStyleSheet(
            f"background-color: {PALETTE['secondary_bg']}; color: {PALETTE['text_primary']}; font-family: Consolas, monospace; font-size: 9.5pt;"
        )
        self.coding_terminal_view.setPlaceholderText("Pure-White Terminal output, git diff previews, and Qwen 2.5 7B code analysis appear here...")
        c_split.addWidget(self.coding_terminal_view)
        c_lay.addWidget(c_split, 1)

        studio_wrap = QWidget()
        sw_lay = QVBoxLayout(studio_wrap)
        sw_lay.setContentsMargins(12, 8, 12, 8)
        sw_lay.setSpacing(8)
        actions_bar = QHBoxLayout()
        actions_bar.setSpacing(6)
        for _albl, _apage in (
            ("Mail", 3), ("Calendar", 4), ("Tasks", 5), ("Docs", 6),
            ("College", 8), ("Agents", 10), ("Research", 11), ("Boards", 2),
        ):
            _ab = QPushButton(_albl)
            _ab.setObjectName("ChipBtn")
            _ab.clicked.connect(lambda _=False, p=_apage: self.switch_section(p, defer_refresh=True))
            actions_bar.addWidget(_ab)
        actions_bar.addStretch(1)
        sw_lay.addLayout(actions_bar)
        self.studio_tabs = QTabWidget()
        self.web_scroll.setWidget(w)
        self.studio_tabs.addTab(self.web_scroll, "Web, WhatsApp && Vision")
        self.studio_tabs.addTab(coding_tab, "Coding Workspace && Terminal")
        sw_lay.addWidget(self.studio_tabs)
        self.center_stack.addWidget(studio_wrap)

    # Page 8: College (SNU Timetable, Provenance Attendance & Proactive Mail Intelligence)
    def _build_college_page(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(10)
        from core.user_storage import default_college_email
        _c_hdr = default_college_email()
        lay.addLayout(
            self._make_page_header(
                f"SNU College & Proactive Intelligence ({_c_hdr or 'Not configured'})",
                "Filtered academic & personal mail alerts, quizzes, sitting arrangements, deadlines, timetable, and verified attendance.",
            )
        )
        hdr1 = QHBoxLayout()
        hdr1.setSpacing(8)
        self.att_prov_badge = QLabel("Provenance: USER_REPORTED")
        self.att_prov_badge.setObjectName("StatusBadge")
        hdr1.addWidget(self.att_prov_badge)
        sams_btn = QPushButton("Sync Live SAMS")
        sams_btn.setObjectName("PrimaryBtn")
        sams_btn.clicked.connect(self._sync_sams_live_btn)
        self.check_mails_btn = QPushButton("Check && Filter Mails")
        self.check_mails_btn.clicked.connect(self._check_filtered_mails_ui)
        self.brief_speak_btn = QPushButton("Speak Daily Briefing")
        self.brief_speak_btn.clicked.connect(self._speak_daily_briefing_action)
        for w_btn in (sams_btn, self.check_mails_btn, self.brief_speak_btn):
            hdr1.addWidget(w_btn)
        hdr1.addStretch(1)
        lay.addLayout(hdr1)

        hdr2 = QHBoxLayout()
        hdr2.setSpacing(8)
        self.proactive_toggle_btn = QPushButton("Auto-Monitor: ON")
        self.proactive_toggle_btn.setCheckable(True)
        self.proactive_toggle_btn.setChecked(self._proactive_enabled)
        self.proactive_toggle_btn.setText("Auto-Monitor: ON" if self._proactive_enabled else "Auto-Monitor: OFF")
        self.proactive_toggle_btn.clicked.connect(self._toggle_proactive_monitor_ui)
        erp_btn = QPushButton("Attendance Portal")
        erp_btn.clicked.connect(lambda: self._open_snu_portal_btn("attendance"))
        ps_btn = QPushButton("PeopleSoft")
        ps_btn.clicked.connect(lambda: self._open_snu_portal_btn("peoplesoft"))
        for w_btn in (self.proactive_toggle_btn, erp_btn, ps_btn):
            hdr2.addWidget(w_btn)
        hdr2.addStretch(1)
        lay.addLayout(hdr2)

        self.college_tabs = QTabWidget()

        # Tab 0: Today, Quizzes, Sitting & Filtered Mails
        tab_alerts = QWidget()
        a_lay = QVBoxLayout(tab_alerts)
        a_lay.setContentsMargins(12, 12, 12, 12)
        a_lay.setSpacing(10)
        self.college_next_lbl = QLabel("Next Class & Deadlines loading...")
        self.college_next_lbl.setObjectName("StatusBadge")
        self.college_next_lbl.setWordWrap(True)
        a_lay.addWidget(self.college_next_lbl)

        self.college_alerts_table = QTableWidget(0, 5)
        self.college_alerts_table.setHorizontalHeaderLabels(["Account", "Category", "Priority", "Subject / Alert", "Date / Sender"])
        self.college_alerts_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        a_lay.addWidget(self.college_alerts_table, 1)
        self.college_tabs.addTab(tab_alerts, "Today, Mails && Quizzes")

        # Tab 1: Weekly Timetable & Attendance
        tab_tt = QWidget()
        t_lay = QVBoxLayout(tab_tt)
        t_lay.setContentsMargins(12, 12, 12, 12)
        t_lay.setSpacing(8)
        tt_hdr = QHBoxLayout()
        tt_hdr.setSpacing(8)
        self.tt_header_lbl = QLabel("Weekly Timetable (Room verification strictly marked)")
        self.tt_header_lbl.setWordWrap(True)
        tt_hdr.addWidget(self.tt_header_lbl, 1)
        self.tt_view_combo = QComboBox()
        self.tt_view_combo.addItem("Active Timetable", "active")
        self.tt_view_combo.currentIndexChanged.connect(lambda _idx: self.refresh_college_ui())
        tt_hdr.addWidget(self.tt_view_combo)
        t_lay.addLayout(tt_hdr)

        self.tt_draft_lbl = QLabel("Next Term: Checking...")
        self.tt_draft_lbl.setObjectName("StatusBadge")
        self.tt_draft_lbl.setWordWrap(True)
        t_lay.addWidget(self.tt_draft_lbl)

        sync_row1 = QHBoxLayout()
        sync_row1.setSpacing(6)
        self.autosync_toggle_btn = QPushButton("Auto-Sync: OFF")
        self.autosync_toggle_btn.setCheckable(True)
        self.autosync_toggle_btn.setToolTip("Automatically update my university timetable from verified official sources")
        self.autosync_toggle_btn.clicked.connect(self._toggle_semester_autosync_ui)
        self.autosync_check_btn = QPushButton("Check for Updates")
        self.autosync_check_btn.clicked.connect(self._check_semester_updates_ui)
        self.autosync_changes_btn = QPushButton("View Changes")
        self.autosync_changes_btn.clicked.connect(self._view_autosync_changes_ui)
        self.autosync_source_btn = QPushButton("View Source")
        self.autosync_source_btn.clicked.connect(self._view_autosync_source_ui)
        for btn_w in (
            self.autosync_toggle_btn,
            self.autosync_check_btn,
            self.autosync_changes_btn,
            self.autosync_source_btn,
        ):
            sync_row1.addWidget(btn_w)
        sync_row1.addStretch(1)
        t_lay.addLayout(sync_row1)

        sync_row2 = QHBoxLayout()
        sync_row2.setSpacing(6)
        self.autosync_history_btn = QPushButton("Semester History")
        self.autosync_history_btn.clicked.connect(self._view_semester_history_ui)
        self.autosync_restore_btn = QPushButton("Restore Previous Version")
        self.autosync_restore_btn.clicked.connect(self._restore_timetable_version_ui)
        self.autosync_cal_btn = QPushButton("Sync Calendar")
        self.autosync_cal_btn.clicked.connect(self._sync_semester_calendar_ui)
        for btn_w in (
            self.autosync_history_btn,
            self.autosync_restore_btn,
            self.autosync_cal_btn,
        ):
            sync_row2.addWidget(btn_w)
        sync_row2.addStretch(1)
        t_lay.addLayout(sync_row2)

        self.tt_table = QTableWidget(0, 4)
        self.tt_table.setHorizontalHeaderLabels(["Day", "Time", "Course", "Room / Status"])
        self.tt_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        t_lay.addWidget(self.tt_table, 1)

        t_lay.addWidget(QLabel("Course Attendance"))
        self.att_table = QTableWidget(0, 4)
        self.att_table.setHorizontalHeaderLabels(["Course", "Attended / Total", "Percentage", "Provenance"])
        self.att_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        t_lay.addWidget(self.att_table, 1)
        self.college_tabs.addTab(tab_tt, "Timetable && Attendance")

        inbox_btn = QPushButton("My Academic Intelligence")
        inbox_btn.clicked.connect(lambda: self.academic.open_inbox())
        hdr2.insertWidget(3, inbox_btn)
        lay.addWidget(self.college_tabs, 1)
        self.center_stack.addWidget(w)

    # Page 10: Standing Agents
    def _build_agents_page(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(10)
        lay.addLayout(self._make_page_header("Standing Agents", "Create, configure, schedule, pause, resume, run, or delete local background agents."))
        hdr = QHBoxLayout()
        new_ag = QPushButton("+ New Agent")
        new_ag.setObjectName("PrimaryBtn")
        new_ag.clicked.connect(self._create_agent_dialog)
        hdr.addWidget(new_ag)
        edit_ag = QPushButton("Edit / Schedule")
        edit_ag.clicked.connect(self._edit_agent_dialog)
        hdr.addWidget(edit_ag)
        for label, act in [("Run Now", "run"), ("Pause", "pause"), ("Resume", "resume"), ("Delete", "delete")]:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, a=act: self._agent_action(a))
            hdr.addWidget(b)
        hdr.addStretch(1)
        lay.addLayout(hdr)

        self.agents_list = QListWidget()
        lay.addWidget(self.agents_list, 1)
        self.center_stack.addWidget(w)

    # Page 11: Unified Search & Memory
    def _build_search_page(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(10)
        lay.addLayout(
            self._make_page_header(
                "Deep Research, Web Search & Local Index",
                "Local search stays on Ctrl+K; Deep Research retrieves citations offline-first; Web Search queries live sources explicitly.",
            )
        )

        res_bar = QHBoxLayout()
        res_bar.setSpacing(8)
        self.research_query_input = QLineEdit()
        self.research_query_input.setClearButtonEnabled(True)
        self.research_query_input.setPlaceholderText("Ask Deep Research (local docs + mail) or run live Web Search...")
        self.research_query_input.returnPressed.connect(self._research_run_query)
        idx_btn = QPushButton("Index Folder")
        idx_btn.setObjectName("ChipBtn")
        idx_btn.clicked.connect(self._research_index_folder)
        self.deep_research_btn = QPushButton("Deep Research")
        self.deep_research_btn.setObjectName("PrimaryBtn")
        self.deep_research_btn.clicked.connect(self._research_run_query)
        self.cancel_research_btn = QPushButton("Cancel")
        self.cancel_research_btn.setObjectName("ChipBtn")
        self.cancel_research_btn.clicked.connect(self._research_cancel)
        cmp_res_btn = QPushButton("Compare Docs")
        cmp_res_btn.setObjectName("ChipBtn")
        cmp_res_btn.clicked.connect(self._research_compare_docs)
        hist_res_btn = QPushButton("History")
        hist_res_btn.setObjectName("ChipBtn")
        hist_res_btn.clicked.connect(self._research_show_history)
        self.research_status_badge = QLabel("Local Index Ready")
        self.research_status_badge.setObjectName("StatusBadge")
        res_bar.addWidget(self.research_query_input, 1)
        res_bar.addWidget(self.deep_research_btn)
        self.web_search_btn = QPushButton("Web Search")
        self.web_search_btn.setObjectName("ChipBtn")
        self.web_search_btn.setEnabled(False)
        self.research_query_input.textChanged.connect(lambda value: self.web_search_btn.setEnabled(bool(value.strip())))
        self.web_search_btn.clicked.connect(self._research_web_search_action)
        res_bar.addWidget(self.web_search_btn)
        lay.addLayout(res_bar)

        tools_bar = QHBoxLayout()
        tools_bar.setSpacing(6)
        for control in (idx_btn, cmp_res_btn, hist_res_btn, self.cancel_research_btn):
            control.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            tools_bar.addWidget(control)
        tools_bar.addStretch(1)
        tools_bar.addWidget(self.research_status_badge)
        lay.addLayout(tools_bar)

        # Empty-state guidance card (visible before first search/research run)
        self.search_empty_card = QFrame()
        self.search_empty_card.setObjectName("EmptyStateCard")
        es_lay = QVBoxLayout(self.search_empty_card)
        es_lay.setContentsMargins(16, 14, 16, 14)
        es_lay.setSpacing(8)
        es_title = QLabel("<b>Start with Local Search, Deep Research, or Live Web Search</b>")
        es_title.setStyleSheet(f"color: {PALETTE['text_primary']}; font-size: 10pt; border: none;")
        es_lay.addWidget(es_title)
        es_desc = QLabel(
            "• <b>Ctrl+K (Header Search):</b> Instant local lookup across Frames, Mail, Calendar & Documents.<br>"
            "• <b>Deep Research:</b> Hybrid TF-IDF + keyword retrieval across authorized folders & mail with verified citations.<br>"
            "• <b>Web Search:</b> Explicit live search without exposing local files."
        )
        es_desc.setWordWrap(True)
        es_desc.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 9pt; border: none;")
        es_lay.addWidget(es_desc)

        sugg_row = QHBoxLayout()
        sugg_row.setSpacing(6)
        sugg_lbl = QLabel("Suggested:")
        sugg_lbl.setObjectName("CardMetaLbl")
        sugg_row.addWidget(sugg_lbl)
        for prompt_txt in (
            "Indexed notes summary",
            "Assignments and exams",
            "Compare study docs",
        ):
            sb = QPushButton(prompt_txt)
            sb.setObjectName("ChipBtn")
            sb.clicked.connect(lambda _=False, p=prompt_txt: self._run_suggested_research(p))
            sugg_row.addWidget(sb)
        sugg_row.addStretch(1)
        es_lay.addLayout(sugg_row)

        self.recent_search_row = QHBoxLayout()
        self.recent_search_row.setSpacing(6)
        es_lay.addLayout(self.recent_search_row)
        lay.addWidget(self.search_empty_card)

        self.search_results_view = QTextEdit()
        self.search_results_view.setReadOnly(True)
        self.search_results_view.setPlaceholderText("Citation cards, source previews, freshness timestamps, and search hits appear here...")
        lay.addWidget(self.search_results_view, 1)

        # Collapsible by default: Privacy-Safe Saved Memory Drawer
        mem_bar = QHBoxLayout()
        self.memory_toggle_btn = QPushButton("▶ Saved Memory (Privacy-Protected · Collapsed)")
        self.memory_toggle_btn.setObjectName("GhostBtn")
        self.memory_toggle_btn.setCheckable(True)
        self.memory_toggle_btn.setChecked(False)
        self.memory_toggle_btn.toggled.connect(self._toggle_memory_drawer)
        mem_bar.addWidget(self.memory_toggle_btn)
        self.memory_scope_lbl = QLabel("")
        self.memory_scope_lbl.setObjectName("CardMetaLbl")
        mem_bar.addStretch(1)
        mem_bar.addWidget(self.memory_scope_lbl)
        lay.addLayout(mem_bar)

        self.memory_drawer = QWidget()
        md_lay = QVBoxLayout(self.memory_drawer)
        md_lay.setContentsMargins(0, 4, 0, 0)
        md_lay.setSpacing(6)
        mem_hdr = QHBoxLayout()
        mem_hdr.addWidget(QLabel("Active-Profile Saved Memory (Secrets Redacted)"), 1)
        for lbl, fn in [("Refresh", self.refresh_memories_ui), ("Edit", self._edit_selected_memory), ("Delete", self._delete_selected_memory)]:
            b = QPushButton(lbl)
            b.clicked.connect(fn)
            mem_hdr.addWidget(b)
        md_lay.addLayout(mem_hdr)
        self.memory_items_list = QListWidget()
        self.memory_items_list.setMaximumHeight(180)
        md_lay.addWidget(self.memory_items_list)
        self.memory_drawer.setVisible(False)
        lay.addWidget(self.memory_drawer)

        self._refresh_recent_search_chips()
        self.center_stack.addWidget(w)

    # Page 12: Connected Accounts & AI Outbox Approval Centre
    def _build_connections_page(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        scroll.setWidget(w)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(10)
        lay.addLayout(self._make_page_header("Connected Accounts & AI Outbox", "Strict Personal vs College Google OAuth isolation, live sync health, and approval-gated Outbox."))
        hdr = QHBoxLayout()
        self.add_google_btn = QPushButton("+ Add Google Account")
        self.add_google_btn.setObjectName("PrimaryBtn")
        self.add_google_btn.clicked.connect(lambda _=False: self._open_add_google_wizard())
        conn_dlg = QPushButton("Legacy / Chrome Profiles")
        conn_dlg.clicked.connect(self._open_connections_dialog)
        hdr.addWidget(self.add_google_btn)
        hdr.addWidget(conn_dlg)
        hdr.addStretch(1)
        lay.addLayout(hdr)

        # Two separated Google Account Cards (Personal vs College)
        g_row = QHBoxLayout()
        g_row.setSpacing(12)

        def _make_google_card(account_id: str, title_text: str, default_email: str) -> tuple:
            card = QFrame()
            card.setObjectName("WhiteCard")
            card.setMinimumHeight(192)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            _apply_soft_shadow(card, blur=10, alpha=10)
            c_lay = QVBoxLayout(card)
            c_lay.setContentsMargins(14, 12, 14, 12)
            c_lay.setSpacing(6)
            top = QHBoxLayout()
            title_lbl = QLabel(title_text)
            title_lbl.setStyleSheet(f"font-weight: 600; color: {PALETTE['text_primary']}; border: none;")
            badge = QLabel("Checking...")
            badge.setObjectName("StatusBadge")
            badge.setStyleSheet(f"font-size: 7.8pt; padding: 2px 7px;")
            top.addWidget(title_lbl, 1)
            top.addWidget(badge, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            c_lay.addLayout(top)
            email_lbl = QLabel(default_email)
            email_lbl.setWordWrap(True)
            email_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 8.5pt; border: none;")
            c_lay.addWidget(email_lbl)
            det = QLabel("Services: Gmail · Calendar · Drive")
            det.setWordWrap(True)
            det.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            det.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 8.5pt; border: none;")
            c_lay.addWidget(det)
            err_lbl = QLabel("")
            err_lbl.setWordWrap(True)
            err_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            err_lbl.setVisible(False)
            err_lbl.setStyleSheet(
                f"background:{PALETTE['error_bg']}; color:{PALETTE['error_text']}; "
                f"border:1px solid {PALETTE['error_border']}; "
                f"border-radius:6px; padding:6px 8px; font-size:8.2pt;"
            )
            c_lay.addWidget(err_lbl)
            btns = QGridLayout()
            btns.setSpacing(5)
            b_conn = QPushButton("Connect")
            b_conn.setObjectName("PrimaryBtn")
            b_conn.clicked.connect(lambda _=False, aid=account_id: self._connect_google_ui(aid))
            b_sync = QPushButton("Verify / Sync")
            b_sync.clicked.connect(lambda _=False, aid=account_id: self._sync_google_ui(aid))
            b_perms = QPushButton("Permissions")
            b_perms.setToolTip("Manage account permissions, service scopes, and Chrome binding")
            b_perms.clicked.connect(lambda _=False, aid=account_id: self._manage_google_permissions_ui(aid))
            b_json = QPushButton("OAuth JSON")
            b_json.clicked.connect(lambda _=False, aid=account_id: self._import_google_json_ui(aid))
            b_pause = QPushButton("Pause")
            b_pause.clicked.connect(lambda _=False, aid=account_id: self._toggle_pause_google_ui(aid))
            b_disc = QPushButton("Disconnect")
            b_disc.clicked.connect(lambda _=False, aid=account_id: self._disconnect_google_ui(aid))
            for idx_b, b in enumerate((b_conn, b_sync, b_perms, b_json, b_pause, b_disc)):
                b.setStyleSheet("padding: 4px 8px; font-size: 8.5pt;")
                btns.addWidget(b, idx_b // 3, idx_b % 3)
            c_lay.addStretch(1)
            c_lay.addLayout(btns)
            return card, email_lbl, badge, det, err_lbl, b_conn, b_pause

        from core.user_storage import default_college_email, default_personal_email
        _p_card_email = default_personal_email() or "Not configured"
        _c_card_email = default_college_email() or "Not configured"
        (
            p_card,
            self.personal_email_lbl,
            self.personal_status_badge,
            self.personal_detail_lbl,
            self.personal_error_lbl,
            self.personal_connect_btn,
            self.personal_pause_btn,
        ) = _make_google_card("personal", "Personal Google", _p_card_email)
        (
            c_card,
            self.college_email_lbl,
            self.college_status_badge,
            self.college_detail_lbl,
            self.college_error_lbl,
            self.college_connect_btn,
            self.college_pause_btn,
        ) = _make_google_card("college", "SNU College Google", _c_card_email)
        g_row.addWidget(p_card, 1)
        g_row.addWidget(c_card, 1)
        lay.addLayout(g_row)

        self.accounts_table = QTableWidget(0, 3)
        self.accounts_table.setHorizontalHeaderLabels(["Provider", "Connection Status", "Detail"])
        self.accounts_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.accounts_table.setMinimumHeight(92)
        self.accounts_table.setMaximumHeight(120)
        lay.addWidget(self.accounts_table)

        lay.addWidget(QLabel("AI Outbox & Approval Centre (Content-Bound Single-Use Tokens)"))
        self.outbox_list = QListWidget()
        self.outbox_list.setMinimumHeight(80)
        self.outbox_list.currentItemChanged.connect(self._on_outbox_selected)
        lay.addWidget(self.outbox_list, 1)

        self.outbox_preview = QTextEdit()
        self.outbox_preview.setReadOnly(True)
        self.outbox_preview.setMaximumHeight(82)
        lay.addWidget(self.outbox_preview)

        ob_row = QHBoxLayout()
        for lbl, act, primary in [
            ("Edit Draft", self._edit_selected_outbox, False),
            ("Approve (5s Hold)", self._approve_selected_outbox, True),
            ("Undo Last Hold", self._undo_last_hold, False),
            ("Discard", self._discard_selected_outbox, False),
        ]:
            b = QPushButton(lbl)
            if primary:
                b.setObjectName("PrimaryBtn")
            b.clicked.connect(act)
            ob_row.addWidget(b)
        lay.addLayout(ob_row)
        self.outbox_status = QLabel("Ready.")
        self.outbox_status.setStyleSheet(f"color: {PALETTE['text_secondary']};")
        lay.addWidget(self.outbox_status)
        self.center_stack.addWidget(scroll)

    # Page 13: Settings, Rules & MCP
    def _orb_preferences(self):
        if getattr(self, "companion", None):
            self.companion.settings()

    def _build_settings_page(self) -> None:
        outer_w = QWidget()
        outer_lay = QVBoxLayout(outer_w)
        outer_lay.setContentsMargins(0, 0, 0, 0)
        outer_lay.setSpacing(0)

        self.settings_scroll = QScrollArea()
        self.settings_scroll.setWidgetResizable(True)
        self.settings_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.settings_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.settings_scroll.viewport().installEventFilter(self)

        w = QWidget()
        w.setObjectName("SettingsInner")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        lay.addLayout(self._make_page_header("Settings", "Appearance, AI cursor, voice, local models, privacy, rules & advanced diagnostics."))

        from core.appearance_settings_ui import AppearanceAndCursorCard
        self.appearance_card = AppearanceAndCursorCard(
            on_theme_changed=self.apply_appearance_theme,
            on_reduced_motion_changed=self._apply_reduced_motion_pref,
            on_legacy_orb_toggled=self._set_legacy_orb_visible,
            on_cursor_changed=self._apply_cursor_prefs,
            parent=w,
        )
        lay.addWidget(self.appearance_card)

        # Defer heavy academic UI import until user clicks Smart Storage (~424 ms startup win).
        storage_btn = QPushButton("Smart Storage")

        def _open_smart_storage() -> None:
            from core.academic_ui import storage_dialog
            storage_dialog(self)

        storage_btn.clicked.connect(_open_smart_storage)
        lay.addWidget(storage_btn)

        companion_btn = QPushButton("Integrations · JARVIS Live Companion")
        companion_btn.clicked.connect(self._orb_preferences)
        lay.addWidget(companion_btn)
        # In-page White Voice & Mic Settings Card
        pref_card = QFrame()
        pref_card.setObjectName("WhiteCard")
        _apply_soft_shadow(pref_card, blur=10, alpha=10)
        v_lay = QVBoxLayout(pref_card)
        v_lay.setContentsMargins(14, 10, 14, 10)
        v_lay.setSpacing(8)
        v_top = QHBoxLayout()
        v_lbl = QLabel("Voice & Charon Audio")
        v_lbl.setObjectName("StatusBadge")
        v_top.addWidget(v_lbl)
        self.voice_select = QComboBox()
        self.voice_select.addItem("Original JARVIS (Gemini Charon · Only Voice · EN/HI/Hinglish)", "original")
        v_top.addWidget(self.voice_select, 1)
        vol_lbl = QLabel("Volume:")
        vol_lbl.setStyleSheet("border: none;")
        v_top.addWidget(vol_lbl)
        from core.turn_taking import silence_ms, save_silence
        self.pause_spin = QSpinBox()
        self.pause_spin.setRange(800,3000)
        self.pause_spin.setSingleStep(100)
        self.pause_spin.setSuffix(" ms pause")
        self.pause_spin.setValue(silence_ms())
        self.pause_spin.valueChanged.connect(save_silence)
        v_top.addWidget(self.pause_spin)
        self.voice_vol_spin = QSpinBox()
        self.voice_vol_spin.setRange(10, 100)
        self.voice_vol_spin.setSuffix("%")
        v_top.addWidget(self.voice_vol_spin)
        v_lay.addLayout(v_top)

        v_btns = QHBoxLayout()
        v_btns.setSpacing(6)
        save_v = QPushButton("Save Voice")
        save_v.setObjectName("PrimaryBtn")
        save_v.clicked.connect(self._save_voice_settings_ui)
        test_v = QPushButton("Test Speaker")
        test_v.clicked.connect(self._test_voice_speaker_ui)
        stop_v = QPushButton("Stop")
        stop_v.clicked.connect(self._stop_voice_ui)
        ref_v = QPushButton("Refresh Audio")
        ref_v.clicked.connect(self._refresh_voice_ui)
        ai_v = QPushButton("AI Mode && Key")
        ai_v.clicked.connect(self._open_ai_mode_dialog_ui)
        key_v = QPushButton("Replace Gemini Key…")
        key_v.setToolTip("Validate and securely replace your Gemini API key in Windows Credential Manager (masked input)")
        key_v.clicked.connect(self._open_gemini_key_dialog_ui)
        for b in (save_v, test_v, stop_v, ref_v, ai_v, key_v):
            v_btns.addWidget(b)
        v_btns.addStretch(1)
        v_lay.addLayout(v_btns)
        self.voice_status_label = QLabel("Voice status: Checking audio devices...")
        self.voice_status_label.setWordWrap(True)
        self.voice_status_label.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 9pt; border: none;")
        v_lay.addWidget(self.voice_status_label)
        perm_row = QHBoxLayout()
        perm_row.setSpacing(12)
        self.screen_access_cb = QCheckBox("Screen Access")
        self.camera_access_cb = QCheckBox("Camera Access")
        self.privacy_pause_cb = QCheckBox("Privacy Pause")
        self.screen_access_cb.toggled.connect(lambda checked: self._toggle_awareness_permission_ui("SCREEN_ACCESS", bool(checked)))
        self.camera_access_cb.toggled.connect(lambda checked: self._toggle_awareness_permission_ui("CAMERA_ACCESS", bool(checked)))
        self.privacy_pause_cb.toggled.connect(self._toggle_privacy_pause_ui)
        perm_row.addWidget(self.screen_access_cb)
        perm_row.addWidget(self.camera_access_cb)
        perm_row.addWidget(self.privacy_pause_cb)
        perm_row.addStretch(1)
        v_lay.addLayout(perm_row)
        lay.addWidget(pref_card)

        # In-page White AI Models & Smart Tri-Model Routing Card (Section 4 & 14)
        ai_card = QFrame()
        ai_card.setObjectName("WhiteCard")
        _apply_soft_shadow(ai_card, blur=10, alpha=10)
        m_lay = QVBoxLayout(ai_card)
        m_lay.setContentsMargins(14, 12, 14, 14)
        m_lay.setSpacing(8)

        m_top = QHBoxLayout()
        m_badge = QLabel("AI Models & Smart Routing")
        m_badge.setObjectName("StatusBadge")
        m_top.addWidget(m_badge)
        m_top.addStretch(1)
        self.ai_warm_btn = QPushButton("Warm Model")
        self.ai_warm_btn.setToolTip("Warm Selected Model into GPU VRAM")
        self.ai_warm_btn.clicked.connect(self._warm_selected_ai_model_ui)
        self.ai_unload_btn = QPushButton("Unload Idle")
        self.ai_unload_btn.setToolTip("Unload Idle Models cleanly from VRAM")
        self.ai_unload_btn.clicked.connect(self._unload_idle_vram_ui)
        self.ai_retry_btn = QPushButton("Retry")
        self.ai_retry_btn.setToolTip("Retry Failed Model & Refresh Probes")
        self.ai_retry_btn.clicked.connect(self._retry_failed_ai_model_ui)
        for b in (self.ai_warm_btn, self.ai_unload_btn, self.ai_retry_btn):
            m_top.addWidget(b)
        m_lay.addLayout(m_top)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        mode_lbl = QLabel("Mode:")
        mode_lbl.setStyleSheet("border: none; font-weight: 600;")
        mode_row.addWidget(mode_lbl)
        self.ai_mode_buttons: Dict[str, QPushButton] = {}
        for mode_key, btn_text in (
            ("auto", "Auto"),
            ("gemma", "Gemma 3:4b"),
            ("llama", "Llama 3.1:8b"),
            ("qwen", "Qwen 2.5:7b"),
        ):
            mb = QPushButton(btn_text)
            mb.clicked.connect(lambda _=False, mk=mode_key: self._select_ai_model_mode_ui(mk))
            self.ai_mode_buttons[mode_key] = mb
            mode_row.addWidget(mb)
        mode_row.addStretch(1)
        m_lay.addLayout(mode_row)

        policy_row = QHBoxLayout()
        policy_row.setSpacing(6)
        pol_lbl = QLabel("Cloud Policy:")
        pol_lbl.setStyleSheet("border: none; font-weight: 600;")
        policy_row.addWidget(pol_lbl)
        self.cloud_policy_buttons: Dict[str, QPushButton] = {}
        for cp_key, cp_lbl in (("local_only", "Local Only"), ("hybrid", "Hybrid")):
            cb = QPushButton(cp_lbl)
            if cp_key == "local_only":
                cb.setToolTip("Local Only: blocks ALL outbound speech, text, screen & file data, including Gemini Charon voice.")
            else:
                cb.setToolTip("Hybrid: permits configured cloud AI & Gemini Charon voice when needed.")
            cb.clicked.connect(lambda _=False, pk=cp_key: self._select_ai_cloud_policy_ui(pk))
            self.cloud_policy_buttons[cp_key] = cb
            policy_row.addWidget(cb)
        policy_row.addStretch(1)
        self.restore_backup_btn = QPushButton("Restore from Backup…")
        self.restore_backup_btn.setToolTip("Inspect and restore verified timestamped backups (last 10 kept per file)")
        self.restore_backup_btn.clicked.connect(self._open_restore_backup_dialog)
        policy_row.addWidget(self.restore_backup_btn)
        m_lay.addLayout(policy_row)

        self.ai_models_telemetry_lbl = QLabel("ACTIVE MODEL: checking · AUTO ROUTING STATUS: initializing")
        self.ai_models_telemetry_lbl.setWordWrap(True)
        self.ai_models_telemetry_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.ai_models_telemetry_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 9pt; border: none;")
        m_lay.addWidget(self.ai_models_telemetry_lbl)

        self.ai_models_table = QTableWidget(3, 8)
        self.ai_models_table.setHorizontalHeaderLabels([
            "Model", "Avail", "Role", "Residency", "State", "Latency", "VRAM", "Error"
        ])
        self.ai_models_table.verticalHeader().setVisible(False)
        self.ai_models_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.ai_models_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        hdr_m = self.ai_models_table.horizontalHeader()
        hdr_m.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hdr_m.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr_m.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr_m.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        self.ai_models_table.setMinimumHeight(124)
        self.ai_models_table.setMaximumHeight(136)
        m_lay.addWidget(self.ai_models_table)
        lay.addWidget(ai_card)

        # Advanced Developer Diagnostics (collapsed by default; moved off main dashboard)
        self.diag_toggle_btn = QPushButton("▸ Advanced Developer Diagnostics")
        self.diag_toggle_btn.setObjectName("GhostBtn")
        self.diag_toggle_btn.setCheckable(True)
        self.diag_toggle_btn.setChecked(False)
        lay.addWidget(self.diag_toggle_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        diag_card = QFrame()
        diag_card.setObjectName("WhiteCard")
        _apply_soft_shadow(diag_card, blur=10, alpha=10)
        diag_card.setVisible(False)
        self.diag_toggle_btn.toggled.connect(lambda on: (
            diag_card.setVisible(bool(on)),
            self.diag_toggle_btn.setText(("▾ " if on else "▸ ") + "Advanced Developer Diagnostics"),
        ))
        d_lay = QVBoxLayout(diag_card)
        d_lay.setContentsMargins(14, 12, 14, 14)
        d_lay.setSpacing(8)
        d_top = QHBoxLayout()
        d_badge = QLabel("Runtime Health & Diagnostics")
        d_badge.setObjectName("StatusBadge")
        d_top.addWidget(d_badge)
        d_top.addStretch(1)
        self.diag_probe_btn = QPushButton("Probe")
        self.diag_probe_btn.setToolTip("Run Health Probe")
        self.diag_probe_btn.clicked.connect(self._run_system_health_probe_ui)
        self.diag_reset_btn = QPushButton("Reset Breakers")
        self.diag_reset_btn.clicked.connect(self._reset_circuit_breakers_ui)
        self.diag_unload_btn = QPushButton("Unload VRAM")
        self.diag_unload_btn.setToolTip("Release idle Ollama models from GPU VRAM / system RAM without affecting active requests")
        self.diag_unload_btn.clicked.connect(self._unload_idle_vram_ui)
        d_top.addWidget(self.diag_probe_btn)
        d_top.addWidget(self.diag_reset_btn)
        d_top.addWidget(self.diag_unload_btn)
        d_lay.addLayout(d_top)
        self.diag_summary_lbl = QLabel("Runtime supervisor telemetry ready.")
        self.diag_summary_lbl.setWordWrap(True)
        self.diag_summary_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        self.diag_summary_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.diag_summary_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 9pt; border: none; padding-bottom: 4px;")
        d_lay.addWidget(self.diag_summary_lbl)
        lay.addWidget(diag_card)

        # Rules Engine CRUD
        rule_hdr = QVBoxLayout()
        rule_hdr.setSpacing(6)
        self.rule_nl_input = QLineEdit()
        self.rule_nl_input.setPlaceholderText("New NL Rule (e.g. Whenever email from prof about lab arrives, draft a reply)")
        rule_hdr.addWidget(self.rule_nl_input)
        rule_btns = QHBoxLayout()
        add_r = QPushButton("Compile Rule")
        add_r.setObjectName("PrimaryBtn")
        add_r.clicked.connect(self._create_rule_from_ui)
        dry_r = QPushButton("Dry Run")
        dry_r.clicked.connect(self._dry_run_selected_rule)
        tog_r = QPushButton("Activate / Pause")
        tog_r.clicked.connect(self._toggle_selected_rule)
        ed_r = QPushButton("Edit")
        ed_r.clicked.connect(self._edit_selected_rule)
        del_r = QPushButton("Delete")
        del_r.clicked.connect(self._delete_selected_rule)
        for b in (add_r, dry_r, tog_r, ed_r, del_r):
            rule_btns.addWidget(b)
        rule_btns.addStretch(1)
        rule_hdr.addLayout(rule_btns)
        lay.addLayout(rule_hdr)

        self.rules_list = QListWidget()
        self.rules_list.setMinimumHeight(96)
        self.rules_list.setMaximumHeight(120)
        lay.addWidget(self.rules_list)

        # Scoped MCP
        mcp_hdr = QHBoxLayout()
        mcp_lbl = QLabel("Scoped MCP Clients (Read/Search/Draft Only)")
        mcp_lbl.setWordWrap(True)
        mcp_hdr.addWidget(mcp_lbl, 1)
        iss_b = QPushButton("Issue Scoped Token")
        iss_b.clicked.connect(self._issue_mcp_token_ui)
        rev_b = QPushButton("Revoke Selected")
        rev_b.clicked.connect(self._revoke_selected_mcp_token)
        mcp_hdr.addWidget(iss_b)
        mcp_hdr.addWidget(rev_b)
        lay.addLayout(mcp_hdr)

        self.mcp_tokens_list = QListWidget()
        self.mcp_tokens_list.setMinimumHeight(96)
        lay.addWidget(self.mcp_tokens_list, 1)

        # Profile Card (Name, Roll Number, Course Codes — persisted atomically for lookup)
        prof_card = QFrame()
        prof_card.setObjectName("WhiteCard")
        _apply_soft_shadow(prof_card, blur=10, alpha=10)
        p_lay = QVBoxLayout(prof_card)
        p_lay.setContentsMargins(14, 12, 14, 12)
        p_lay.setSpacing(8)
        p_hdr = QHBoxLayout()
        p_badge = QLabel("Profile (Student & Lookup)")
        p_badge.setObjectName("StatusBadge")
        p_hdr.addWidget(p_badge)
        p_hdr.addStretch(1)
        self.profile_save_btn = QPushButton("Save Profile")
        self.profile_save_btn.setObjectName("PrimaryBtn")
        self.profile_save_btn.clicked.connect(self._save_student_profile_ui)
        p_hdr.addWidget(self.profile_save_btn)
        p_lay.addLayout(p_hdr)

        p_fields = QHBoxLayout()
        p_fields.setSpacing(8)
        self.profile_name_edit = QLineEdit()
        self.profile_name_edit.setPlaceholderText("Full name")
        self.profile_roll_edit = QLineEdit()
        self.profile_roll_edit.setPlaceholderText("Roll number")
        self.profile_courses_edit = QLineEdit()
        self.profile_courses_edit.setPlaceholderText("Course codes (e.g. CS101, MA102)")
        p_fields.addWidget(self.profile_name_edit, 1)
        p_fields.addWidget(self.profile_roll_edit, 1)
        p_fields.addWidget(self.profile_courses_edit, 1)
        p_lay.addLayout(p_fields)

        self.profile_status_lbl = QLabel("Saved locally in settings/profile.json for mail & roster lookups.")
        self.profile_status_lbl.setWordWrap(True)
        self.profile_status_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 9pt; border: none;")
        p_lay.addWidget(self.profile_status_lbl)
        try:
            from core.profile_manager import get_student_profile
            _sp = get_student_profile()
            self.profile_name_edit.setText(_sp.get("name", ""))
            self.profile_roll_edit.setText(_sp.get("roll_number", ""))
            self.profile_courses_edit.setText(", ".join(_sp.get("course_codes") or []))
        except Exception:
            pass
        lay.addWidget(prof_card)

        self.settings_scroll.setWidget(w)
        outer_lay.addWidget(self.settings_scroll, 1)
        self.center_stack.addWidget(outer_w)

    # Page 14: Expanded Interactive Frame Detail View
    def _build_expanded_frame_page(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(12)

        top = QHBoxLayout()
        back_b = QPushButton("← Back")
        back_b.clicked.connect(lambda: self.switch_section(0))
        top.addWidget(back_b)

        self.exp_title_lbl = QLabel("Expanded Frame")
        self.exp_title_lbl.setObjectName("PageTitle")
        self.exp_title_lbl.setWordWrap(True)
        top.addWidget(self.exp_title_lbl, 1)

        self.exp_prov_lbl = QLabel("USER REPORTED")
        self.exp_prov_lbl.setObjectName("StatusBadge")
        top.addWidget(self.exp_prov_lbl)

        self.exp_open_url_btn = QPushButton("Open in Chrome")
        self.exp_open_url_btn.clicked.connect(self._open_expanded_frame_external)
        self.exp_open_url_btn.hide()
        top.addWidget(self.exp_open_url_btn)
        lay.addLayout(top)

        act_bar = QHBoxLayout()
        for lbl, st in [("Pin/Unpin", "PIN_TOGGLE"), ("Side", "SIDE"), ("Minimize", "MINIMIZED"), ("Restore", "RESTORED"), ("Refresh", "REFRESH"), ("Archive", "ARCHIVED")]:
            b = QPushButton(lbl)
            b.clicked.connect(lambda _=False, a=st: self._frame_action_from_expanded(a))
            act_bar.addWidget(b)
        act_bar.addStretch(1)
        lay.addLayout(act_bar)

        self.exp_view_stack = QStackedWidget()
        self.exp_body = QTextBrowser()
        self.exp_body.setOpenExternalLinks(not _rc_isolation.active())
        self.exp_body.setStyleSheet(
            f"background: {PALETTE['canvas_bg']}; border: 1px solid {PALETTE['border']}; border-radius: 12px; padding: 16px;"
        )
        self.exp_view_stack.addWidget(self.exp_body)

        self.exp_web_host = QWidget()
        self.exp_web_layout = QVBoxLayout(self.exp_web_host)
        self.exp_web_layout.setContentsMargins(0, 0, 0, 0)
        self.exp_view_stack.addWidget(self.exp_web_host)

        lay.addWidget(self.exp_view_stack, 1)
        self.center_stack.addWidget(w)

    # ═══════════════════════════════════════════════════════════════════════════
    # SHORTCUTS, TRAY, LAYOUT PERSISTENCE & NAVIGATION
    # ═══════════════════════════════════════════════════════════════════════════
    def _bind_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+Q"), self, lambda: self._request_workspace_quit(trigger="shortcut"))
        QShortcut(QKeySequence("Ctrl+K"), self, self.search_input.setFocus)
        QShortcut(QKeySequence("Ctrl+Return"), self, self.send_chat_command)
        QShortcut(QKeySequence("Alt+Space"), self, self._toggle_floating_listening)
        QShortcut(QKeySequence("Esc"), self, self._handle_escape)
        QShortcut(QKeySequence("C"), self, self._shortcut_compose)
        QShortcut(QKeySequence("O"), self, self._shortcut_outbox)

    def _toggle_floating_listening(self) -> None:
        if self.muted:
            fp = getattr(self, "floating_pill", None)
            if fp is not None and not sip.isdeleted(fp):
                fp.set_muted(True)
                fp.set_state("muted", title="Mic muted")
            if hasattr(self, "write_log"):
                self.write_log("SYS: Mic muted — click the microphone icon to unmute.")
            return
        self._trigger_voice_turn()

    def _on_orb_partial_ui(self, text: str) -> None:
        clean = str(text or "").strip()
        if not clean or getattr(self, "muted", False):
            return
        fp = getattr(self, "floating_pill", None)
        if fp is not None and not sip.isdeleted(fp):
            fp.set_state("transcribing", detail=clean[:260])

    def _handle_escape(self) -> None:
        if self.center_stack.currentIndex() == 14:
            self.switch_section(0)
        else:
            self.search_input.clear()

    def _shortcut_compose(self) -> None:
        if isinstance(QApplication.focusWidget(), (QLineEdit, QTextEdit)):
            return
        self._open_chat()

    def _open_chat(self) -> None:
        self._force_home_hero = False
        self._chat_view_requested = True
        self._sidebar_hidden = False
        self._sidebar_target_hidden = False
        self.chat_sidebar.setVisible(True)
        self.switch_section(0)
        self._render_current_thread()
        self._sync_home_chrome(show_chat_view=True)
        self.chat_input.setFocus()

    def _shortcut_outbox(self) -> None:
        if isinstance(QApplication.focusWidget(), (QLineEdit, QTextEdit)):
            return
        self.switch_section(12)

    def _init_tray_icon(self) -> None:
        try:
            if not QSystemTrayIcon.isSystemTrayAvailable():
                return
            tray = QSystemTrayIcon(self)
            icon_path = Path(__file__).resolve().parent / "assets" / "icons" / "jarvis.ico"
            if icon_path.exists():
                tray.setIcon(QIcon(str(icon_path)))
            menu = QMenu(self)
            a1 = QAction("Open J.A.R.V.I.S Workspace", self)
            a1.triggered.connect(self.raise_workspace)
            a3 = QAction("Outbox Approvals", self)
            a3.triggered.connect(lambda: (self.raise_workspace(), self.switch_section(12)))
            a_quit = QAction("Quit J.A.R.V.I.S", self)
            a_quit.triggered.connect(lambda: self._request_workspace_quit(trigger="tray"))
            menu.addAction(a1)
            menu.addAction(a3)
            menu.addSeparator()
            menu.addAction(a_quit)
            tray.activated.connect(lambda reason: self.raise_workspace() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
            tray.setContextMenu(menu)
            tray.setToolTip(
                "J.A.R.V.I.S — Background Monitoring Active"
                if getattr(self, "_proactive_enabled", True)
                else "J.A.R.V.I.S Productivity Workspace"
            )
            tray.show()
            self._tray_icon = tray
        except Exception:
            self._tray_icon = None

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._motion.bind_window_handle()
        if hasattr(self, "golden_orb"):
            self.golden_orb.set_display_refresh_rate(self._motion.hz)
            self.golden_orb.set_reduced_motion(bool(getattr(self._motion, "reduced_motion", False)))
            if self.golden_orb.isVisible():
                self.golden_orb.resume()
            else:
                self.golden_orb.pause()
        if getattr(self, "ai_cursor", None) is not None and not sip.isdeleted(self.ai_cursor):
            self.ai_cursor.set_display_refresh_rate(self._motion.hz)

    def hideEvent(self, event) -> None:
        self._motion.pause_all()
        if hasattr(self, "golden_orb"):
            self.golden_orb.pause()
        super().hideEvent(event)

    def changeEvent(self, event) -> None:
        try:
            if event.type() == QEvent.Type.WindowStateChange:
                if self.isMinimized():
                    self._motion.pause_all()
                    if hasattr(self, "golden_orb"):
                        self.golden_orb.pause()
                elif hasattr(self, "golden_orb") and self.golden_orb.isVisible():
                    self.golden_orb.resume()
        except Exception:
            pass
        super().changeEvent(event)

    def _toggle_chat_sidebar(self) -> None:
        want_hide = not getattr(self, "_sidebar_target_hidden", not self.chat_sidebar.isVisible())
        self._sidebar_hidden = want_hide
        self._sidebar_target_hidden = want_hide
        if want_hide:
            cur_w = self.chat_sidebar.width()
            if cur_w > 40 and not self._motion.is_animating_width(self.chat_sidebar):
                self._sidebar_saved_w = cur_w

            def _after_collapse():
                if self._sidebar_target_hidden:
                    self.chat_sidebar.setVisible(False)
                self.chat_sidebar.setMaximumWidth(16777215)

            self._motion.animate_width(self.chat_sidebar, cur_w, 0, duration_ms=150, on_done=_after_collapse)
        else:
            target_w = max(160, self._sidebar_saved_w or 225)
            cur_w = 0 if self.chat_sidebar.isHidden() else self.chat_sidebar.width()
            self.chat_sidebar.setMaximumWidth(cur_w)
            self.chat_sidebar.setVisible(True)

            def _after_expand():
                self.chat_sidebar.setMaximumWidth(16777215)

            self._motion.animate_width(self.chat_sidebar, cur_w, target_w, duration_ms=150, on_done=_after_expand)

    def _toggle_right_pane(self) -> None:
        want_hide = not getattr(self, "_frames_target_hidden", not self.right_frames_pane.isVisible())
        self._frames_hidden = want_hide
        self._frames_target_hidden = want_hide
        if want_hide:
            cur_w = self.right_frames_pane.width()
            if cur_w >= 250 and not self._motion.is_animating_width(self.right_frames_pane):
                self._frames_saved_w = cur_w
            self.right_frames_pane.setMinimumWidth(0)

            def _after_collapse():
                if self._frames_target_hidden:
                    self.right_frames_pane.setVisible(False)
                self.right_frames_pane.setMaximumWidth(16777215)
                self.right_frames_pane.setMinimumWidth(250)

            self._motion.animate_width(self.right_frames_pane, cur_w, 0, duration_ms=150, on_done=_after_collapse)
        else:
            target_w = max(250, self._frames_saved_w or 326)
            self.right_frames_pane.setMinimumWidth(0)
            cur_w = 0 if self.right_frames_pane.isHidden() else self.right_frames_pane.width()
            self.right_frames_pane.setMaximumWidth(cur_w)
            self.right_frames_pane.setVisible(True)

            def _after_expand():
                self.right_frames_pane.setMinimumWidth(250)
                self.right_frames_pane.setMaximumWidth(16777215)

            self._motion.animate_width(self.right_frames_pane, cur_w, target_w, duration_ms=150, on_done=_after_expand)

    def raise_workspace(self) -> None:
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def _load_layout_state(self) -> None:
        data = safe_read_json(self._layout_path, default={}) or {}
        sizes = data.get("splitter_sizes")
        if isinstance(sizes, list) and len(sizes) == 3:
            try:
                self.main_splitter.setSizes([int(x) for x in sizes])
            except Exception:
                pass
        geom = data.get("geometry")
        self._maximized_on_open = bool(data.get("maximized", True))
        if isinstance(geom, list) and len(geom) == 4:
            try:
                from PyQt6.QtCore import QRect
                saved = QRect(*(int(value) for value in geom))
                screens = QApplication.screens()
                screen = next((s for s in screens if s.availableGeometry().contains(saved.center())), QApplication.primaryScreen())
                if screen is not None and saved.isValid():
                    area = screen.availableGeometry()
                    width = min(max(600, saved.width()), area.width())
                    height = min(max(450, saved.height()), area.height())
                    x = min(max(saved.x(), area.left()), area.right() - width + 1)
                    y = min(max(saved.y(), area.top()), area.bottom() - height + 1)
                    self.setGeometry(x, y, width, height)
            except (TypeError, ValueError, OverflowError):
                pass

    def _save_layout_state(self) -> bool:
        try:
            g = self.normalGeometry() if self.isMaximized() else self.geometry()
            atomic_write_json(
                self._layout_path,
                {
                    "theme": "white_pearl",
                    "splitter_sizes": self.main_splitter.sizes(),
                    "geometry": [g.x(), g.y(), g.width(), g.height()],
                    "maximized": self.isMaximized(),
                },
            )
            self._layout_save_error = None
            return True
        except Exception as exc:
            self._layout_save_error = type(exc).__name__
            logger.warning("operation=layout_save phase=write outcome=error exception_class=%s", type(exc).__name__)
            return False

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "chat_sidebar"):
            w = self.width()
            narrow = w <= 1040
            if hasattr(self, "rail_scroll"):
                rw = max(224, min(336, int(round(w * 0.19))))
                self.rail_scroll.setFixedWidth(rw)
                self.left_rail.setMaximumWidth(rw)
                self.left_rail.setFixedWidth(rw)
            on_clean_home = (
                getattr(self, "_active_section_idx", 0) == 0
                and getattr(self, "_has_welcome_hero", False)
                and not getattr(self, "_chat_view_requested", False)
            )
            show_right = w >= 900 and not self._frames_hidden and not on_clean_home
            if narrow != self._last_narrow:
                self._last_narrow = narrow
                if not on_clean_home:
                    self.voice_pill.setVisible(not narrow)
                    self.outbox_badge_btn.setVisible(not narrow)
                    self.chat_sidebar.setVisible(not narrow and not self._sidebar_hidden)
            if show_right != self._last_right_vis:
                self._last_right_vis = show_right
                self.right_frames_pane.setVisible(show_right)
            # Balanced splitter proportions at standard 1280/1366 vs 1920 desktop viewports
            if hasattr(self, "main_splitter") and not narrow and show_right and w > 1040:
                if w <= 1380 and self.main_splitter.sizes()[1] < 600:
                    side_w = 196
                    right_w = 276
                    self.main_splitter.setSizes([side_w, max(540, w - side_w - right_w - 220), right_w])
            self._reflow_home_cards(w)

    def _reflow_home_cards(self, window_width: int) -> None:
        grid = getattr(self, "_home_cards_grid", None)
        widgets = getattr(self, "_home_card_widgets", None)
        if grid is None or not widgets or sip.isdeleted(grid):
            return
        try:
            if any(sip.isdeleted(w) for w in widgets):
                return
        except RuntimeError:
            return
        cols = 4 if window_width >= 1060 else 2
        if cols == getattr(self, "_home_cards_cols", 0):
            return
        self._home_cards_cols = cols
        for i in range(4):
            grid.setColumnStretch(i, 1 if i < cols else 0)
        for idx, card in enumerate(widgets):
            grid.removeWidget(card)
            grid.addWidget(card, idx // cols, idx % cols)

    @property
    def academic(self):
        inst = getattr(self, "_academic", None)
        if inst is None:
            from core.academic_ui import Academic
            inst = Academic(self)
            self._academic = inst
        return inst

    @academic.setter
    def academic(self, value) -> None:
        self._academic = value

    def eventFilter(self, obj, event):
        etype = event.type()
        if (etype == QEvent.Type.Wheel
                and not (event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier))):
            target_area = None
            for sa_attr in ("chat_scroll", "cards_scroll", "settings_scroll"):
                sa = getattr(self, sa_attr, None)
                if sa is not None and not sip.isdeleted(sa) and obj is sa.viewport():
                    target_area = sa
                    break
            if target_area is not None:
                pdelta = event.pixelDelta().y()
                adelta = event.angleDelta().y()
                step_px = -float(pdelta) if pdelta else (-float(adelta) * 0.85 if adelta else 0.0)
                if step_px:
                    sb = target_area.verticalScrollBar()
                    if sb is not None and sb.maximum() > sb.minimum() and self._motion.smooth_scroll_by(sb, step_px):
                        event.accept()
                        return True
        # The splitter can resize the viewport without resizing the window.
        if (etype == QEvent.Type.Resize
                and hasattr(self, "_resize_wrap_timer")
                and obj is self.chat_scroll.viewport()
                and not getattr(self, "_has_welcome_hero", True)
                and self._current_chat_wrap_width() != self._last_chat_wrap_width):
            self._resize_wrap_timer.start()
        return super().eventFilter(obj, event)

    def add_shutdown_hook(self, hook: Callable[[], None]) -> None:
        if callable(hook) and hook not in self._shutdown_hooks:
            self._shutdown_hooks.append(hook)

    def remove_shutdown_hook(self, hook: Callable[[], None]) -> None:
        self._shutdown_hooks = [h for h in self._shutdown_hooks if h is not hook]

    def open_technical_hud(self, mode_id: str = "technical", visual_query: str = "") -> None:
        """Lazily create & show the ARGUS-inspired Technical HUD overlay."""
        if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
            return
        hud = getattr(self, "_technical_hud", None)
        if hud is None or sip.isdeleted(hud):
            from core.technical_hud import TechnicalHUDWindow
            hud = TechnicalHUDWindow()
            self._technical_hud = hud
        hud.apply_mode(mode_id or "technical")
        if visual_query:
            hud.show_query(visual_query)
        hud.show()
        hud.raise_()
        hud.activateWindow()

    def close_technical_hud(self) -> None:
        """Close the Technical HUD overlay so its adaptive timer stops immediately."""
        hud = getattr(self, "_technical_hud", None)
        if hud is not None and not sip.isdeleted(hud):
            hud.close()

    def _run_shutdown_hooks(self) -> None:
        if getattr(self, "_shutdown_hooks_ran", False):
            return
        self._shutdown_hooks_ran = True
        self.close_technical_hud()
        for hook in list(self._shutdown_hooks):
            try:
                hook()
            except Exception:
                pass
        # Cleanly release optional modernization engines if instantiated.
        for mod_name, attr, method in (
            ("core.silero_vad_engine", "_GLOBAL_VAD", "release"),
            ("core.paddle_ocr_engine", "_GLOBAL_OCR", "release"),
            ("actions.playwright_mcp_client", "_GLOBAL_MCP", "stop"),
            ("core.piper_tts_engine", "_GLOBAL_PIPER", "shutdown"),
        ):
            mod = sys.modules.get(mod_name)
            inst = getattr(mod, attr, None) if mod is not None else None
            if inst is not None:
                try:
                    getattr(inst, method)()
                except Exception:
                    pass
                try:
                    setattr(mod, attr, None)
                except Exception:
                    pass

    def _safe_job_running(self, attr: str) -> bool:
        job = getattr(self, attr, None)
        if job is None:
            return False
        try:
            if sip.isdeleted(job):
                setattr(self, attr, None)
                return False
            return bool(job.isRunning())
        except RuntimeError:
            setattr(self, attr, None)
            return False

    def _clear_job_ref(self, attr: str, job_obj: Any = None) -> None:
        current = getattr(self, attr, None)
        if current is None:
            return
        if job_obj is None or current is job_obj:
            setattr(self, attr, None)

    def _detach_golden_orb(self) -> None:
        try:
            self.runtime_audio_level.disconnect(self._display_audio_level)
        except (TypeError, RuntimeError):
            pass
        orb = getattr(self, "golden_orb", None)
        if orb is None or sip.isdeleted(orb):
            return
        try:
            orb.clicked.disconnect(self._trigger_voice_turn)
        except (TypeError, RuntimeError):
            pass
        try:
            orb.detach()
        except Exception:
            try:
                orb.pause()
            except Exception:
                pass

    def replace_golden_orb(self, new_orb: GoldenOrbWidget) -> None:
        """Replace GoldenOrbWidget cleanly during layout/UI recreation without leaving stale signals."""
        old_orb = getattr(self, "golden_orb", None)
        h_lay = getattr(self, "_header_layout", None)
        if old_orb is not None and not sip.isdeleted(old_orb):
            try:
                old_orb.clicked.disconnect(self._trigger_voice_turn)
            except (TypeError, RuntimeError):
                pass
            try:
                old_orb.detach()
            except Exception:
                pass
            if h_lay is not None and not sip.isdeleted(h_lay):
                idx = h_lay.indexOf(old_orb)
                if idx >= 0:
                    h_lay.replaceWidget(old_orb, new_orb)
                else:
                    h_lay.addWidget(new_orb)
        elif h_lay is not None and not sip.isdeleted(h_lay):
            h_lay.addWidget(new_orb)
        new_orb.set_reduced_motion(bool(getattr(self._motion, "reduced_motion", False)))
        new_orb.clicked.connect(self._trigger_voice_turn)
        self.golden_orb = new_orb
        self._last_emitted_audio_level = -1.0

    def _release_web_views(self) -> None:
        def _deleted(obj: Any) -> bool:
            return isinstance(obj, sip.simplewrapper) and sip.isdeleted(obj)

        for web_attr, dlg_attr in (("_exp_web_view", None), ("_web_view", None)):
            wv = getattr(self, web_attr, None)
            if wv is not None and not _deleted(wv):
                try:
                    if hasattr(wv, "stop"):
                        wv.stop()
                    wv.setUrl(QUrl("about:blank"))
                    page = wv.page() if hasattr(wv, "page") else None
                    wv.setParent(None)
                    wv.deleteLater()
                    if page is not None and not _deleted(page):
                        page.deleteLater()
                    setattr(self, web_attr, None)
                except Exception:
                    pass
            if dlg_attr and getattr(self, dlg_attr, None) is not None:
                try:
                    getattr(self, dlg_attr).close()
                    getattr(self, dlg_attr).deleteLater()
                    setattr(self, dlg_attr, None)
                except Exception:
                    pass
        try:
            app_inst = QApplication.instance()
            if app_inst is not None:
                app_inst.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                app_inst.processEvents()
        except Exception:
            pass

    def _prepare_app_shutdown(self) -> None:
        self._shutting_down = True
        if hasattr(self, "_queued_prompts"):
            self._queued_prompts.clear()
        worker = getattr(self, "_worker", None)
        if worker is not None and hasattr(worker, "control"):
            worker.control.cancelled.set()
        self._run_shutdown_hooks()
        self._stop_background_jobs(1500)
        self._release_web_views()

    def _stop_background_jobs(self, wait_ms: int = 1200) -> None:
        if hasattr(self, "_motion"):
            self._motion.pause_all()
        self._detach_golden_orb()
        if hasattr(self, "activity_strip") and getattr(self.activity_strip, "_stale_timer", None) is not None:
            try:
                self.activity_strip._stale_timer.stop()
            except Exception:
                pass
        for t_attr in ("_proactive_timer", "_undo_timer", "_resize_wrap_timer", "_wa_incoming_timer", "_scheduled_timer"):
            tmr = getattr(self, t_attr, None)
            if tmr is not None:
                try:
                    tmr.stop()
                except Exception:
                    pass
        if getattr(self, "_activity_bus_cb", None) is not None:
            try:
                from core.proactive_event_bus import proactive_event_bus
                proactive_event_bus.unregister_activity_listener(self._activity_bus_cb)
            except Exception:
                pass
            self._activity_bus_cb = None
        probe_only_jobs = {
            "_warm_job",
            "_diag_job",
            "_diag_refresh_job",
            "_accounts_probe_job",
            "_ai_warm_job",
            "_mail_banner_job",
            "_voice_key_job",
        }
        active_jobs: list[tuple[str, Any]] = []
        for job_attr in (
            "_worker",
            "_storage_job",
            "_mail_sync_job",
            "_proactive_job",
            "_studio_job",
            "_research_job",
            "_coding_job",
            "_google_job",
            "_mail_sync_btn_job",
            "_cal_sync_job",
            "_sams_job",
            "_autosync_job",
            "_agent_job",
            "_accounts_probe_job",
            "_mail_banner_job",
            "_voice_key_job",
            "_mcp_job",
            "_frame_refresh_job",
            "_warm_job",
            "_voice_job",
            "_diag_job",
            "_diag_unload_job",
            "_diag_refresh_job",
            "_ai_warm_job",
            "_docs_drive_job",
        ):
            try:
                job = getattr(self, job_attr, None)
                if job is not None and not sip.isdeleted(job) and job.isRunning():
                    job.requestInterruption()
                    active_jobs.append((job_attr, job))
            except Exception:
                pass
        for job_attr, job in active_jobs:
            try:
                if not sip.isdeleted(job) and job.isRunning():
                    finished = job.wait(wait_ms)
                    if not finished and not sip.isdeleted(job) and job.isRunning() and job_attr in probe_only_jobs:
                        job.quit()
                        job.wait(800)
            except Exception:
                pass
            finally:
                try:
                    j2 = getattr(self, job_attr, None)
                    if j2 is not None and (sip.isdeleted(j2) or not j2.isRunning()):
                        setattr(self, job_attr, None)
                except Exception:
                    setattr(self, job_attr, None)
        for job_attr in (
            "_worker", "_storage_job", "_mail_sync_job", "_proactive_job", "_studio_job",
            "_research_job", "_coding_job", "_google_job", "_mail_sync_btn_job",
            "_cal_sync_job", "_sams_job", "_autosync_job", "_agent_job",
            "_accounts_probe_job", "_mail_banner_job", "_voice_key_job", "_mcp_job",
            "_frame_refresh_job", "_warm_job", "_voice_job", "_diag_job",
            "_diag_unload_job", "_diag_refresh_job", "_ai_warm_job", "_docs_drive_job",
        ):
            try:
                j2 = getattr(self, job_attr, None)
                if j2 is not None and (sip.isdeleted(j2) or not j2.isRunning()):
                    setattr(self, job_attr, None)
            except Exception:
                setattr(self, job_attr, None)

    def request_exit(self, trigger: str = "voice_phrase") -> None:
        """Thread-safe queued main-thread quit entrypoint (no os._exit)."""
        if not sip.isdeleted(self):
            self.runtime_quit.emit(str(trigger or "voice_phrase"))

    def _on_runtime_quit(self, trigger: str) -> None:
        self._quit_application(trigger=trigger or "voice_phrase")

    def _request_workspace_quit(self, trigger: str = "button") -> None:
        answer = QMessageBox.question(
            self, "Quit JARVIS?",
            "Exit the app and stop reminders and scheduled messages until the next launch?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Yes:
            return
        from core.scheduled_whatsapp import _worker as dispatch_lock
        if dispatch_lock.locked() or any(job and job.isRunning() for job in
                (self._worker, getattr(self, "_studio_job", None))):
            QMessageBox.information(self, "Action in progress", "Wait for the current action to finish before quitting.")
            return
        if hasattr(self, "_scheduled_timer"):
            self._scheduled_timer.stop()
        self._quit_application(trigger=trigger)

    def _quit_application(self, trigger: str = "unknown") -> None:
        if not getattr(self, "_exit_logged", False):
            self._exit_logged = True
            try:
                from core.exit_audit import log_exit_event
                log_exit_event(trigger or "unknown", reason="workspace_quit_application")
            except Exception:
                pass
        self._explicit_quit = True
        self._shutting_down = True
        try:
            self._proactive_enabled = False
            for t_attr in ("_proactive_timer", "_undo_timer", "_wa_incoming_timer", "_scheduled_timer"):
                tmr = getattr(self, t_attr, None)
                if tmr is not None:
                    tmr.stop()
        except Exception:
            pass
        self._run_shutdown_hooks()
        if any(self._safe_job_running(name) for name in ("_mail_sync_job", "_storage_job")):
            for name in ("_mail_sync_job", "_storage_job"):
                job = getattr(self, name, None)
                if job is not None and not sip.isdeleted(job):
                    try:
                        job.requestInterruption()
                        job.wait(400)
                    except Exception:
                        pass
            if any(self._safe_job_running(name) for name in ("_mail_sync_job", "_storage_job")):
                attempts = getattr(self, "_quit_wait_attempts", 0) + 1
                self._quit_wait_attempts = attempts
                if attempts < 6:
                    QTimer.singleShot(300, lambda tr=trigger: self._quit_application(trigger=tr))
                    return
        self._stop_background_jobs(1200)
        if getattr(self, "ai_cursor", None) is not None:
            try:
                self.ai_cursor.cancel_and_hide()
                self.ai_cursor.deleteLater()
            except Exception:
                pass
            self.ai_cursor = None
        if getattr(self, "floating_pill", None) is not None:
            try:
                self.floating_pill.set_state("idle")
                self.floating_pill.deleteLater()
            except Exception:
                pass
            self.floating_pill = None
        if getattr(self, "toast_manager", None) is not None:
            try:
                self.toast_manager.clear_all()
            except Exception:
                pass
            self.toast_manager = None
        self._release_web_views()
        for mod_call in (
            ("agent.ambient_orchestrator", "ambient_orchestrator", "stop"),
            ("core.reminder_scheduler", "get_reminder_scheduler", "stop"),
            ("actions.college_intelligence", "get_college_intelligence", "shutdown"),
            ("core.tts_engine", "get_tts_engine", "shutdown"),
        ):
            try:
                mod = __import__(mod_call[0], fromlist=[mod_call[1]])
                obj = getattr(mod, mod_call[1])
                if callable(obj) and mod_call[1].startswith("get_"):
                    obj = obj()
                getattr(obj, mod_call[2])()
            except Exception:
                pass
        self._save_layout_state()
        self._save_chat_store()
        if self._tray_icon:
            try:
                self._tray_icon.hide()
            except Exception:
                pass
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, event) -> None:
        if (self._worker and self._worker.isRunning()) or (
            getattr(self, "_studio_job", None) and self._studio_job.isRunning()
        ):
            event.ignore()
            return
        self._save_layout_state()
        self._save_chat_store()
        tray_ready = (
            getattr(self, "_production", False)
            and getattr(self, "_proactive_enabled", True)
            and not getattr(self, "_explicit_quit", False)
            and self._tray_icon is not None
            and self._tray_icon.isVisible()
            and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen"
        )
        if tray_ready:
            self._tray_icon.setToolTip("J.A.R.V.I.S — Background Monitoring Active")
            self.hide()
            if not getattr(self, "_tray_minimized_notified", False):
                self._tray_minimized_notified = True
                try:
                    self._tray_icon.showMessage(
                        "J.A.R.V.I.S Background Monitoring",
                        "Minimized to system tray. Mail, schedule & reminders remain active.",
                        QSystemTrayIcon.MessageIcon.Information,
                        2500,
                    )
                except Exception:
                    pass
            event.ignore()
            return
        if not getattr(self, "_exit_logged", False):
            self._exit_logged = True
            try:
                from core.exit_audit import log_exit_event
                log_exit_event("window_close", reason="closeEvent_exit")
            except Exception:
                pass
        if self._tray_icon:
            self._tray_icon.hide()
        self._shutting_down = True
        self._run_shutdown_hooks()
        self._stop_background_jobs(1200)
        super().closeEvent(event)

    @property
    def muted(self) -> bool:
        from actions.mic_control import get_jarvis_mic_enabled
        return not get_jarvis_mic_enabled()

    @muted.setter
    def muted(self, value: bool) -> None:
        from actions.mic_control import set_jarvis_mic_enabled
        set_jarvis_mic_enabled(not value, ui_instance=self)

    def _voice_display_label(self, state: Optional[str] = None) -> str:
        if state is not None:
            self._voice_state_text = str(state).strip() or "Idle"
        voice_tag = "Charon"
        try:
            from core.ai_policy import is_explicit_local_only, reply_voice_allowed
            if is_explicit_local_only():
                silence_tag = "Silent · Local Only"
            elif not reply_voice_allowed():
                silence_tag = "Silent · Cloud Off"
            else:
                silence_tag = ""
        except Exception:
            silence_tag = ""
        if self.muted:
            return f"○ {voice_tag} · {silence_tag + ' · ' if silence_tag else ''}Mic Muted"
        if silence_tag:
            return f"○ {voice_tag} · {silence_tag}"
        return f"● {voice_tag} · {self._voice_state_text.title()}"

    def _toggle_mic_mute(self) -> None:
        new_muted = not self.muted
        if not new_muted:
            try:
                from core.local_stt import check_local_speech_readiness
                readiness = check_local_speech_readiness()
                if not readiness.get("ready", False):
                    self._voice_readiness_error = readiness.get("status", "UNAVAILABLE")
                    self.muted = True
                    msg = str(readiness.get("message") or "Local voice recognition unavailable.")
                    if hasattr(self, "_push_notification"):
                        self._push_notification("Voice Recognition", msg)
                    if hasattr(self, "write_log"):
                        self.write_log(f"SYS: {msg}")
                    return
            except Exception as exc:
                self._voice_readiness_error = type(exc).__name__
        if (profile_root() / "settings" / "profile.json").is_file():
            try:
                from core.profile_manager import get_profile_metadata, save_profile_metadata
                meta = get_profile_metadata()
                meta["microphone_enabled"] = not new_muted
                saved = save_profile_metadata(meta)
                if not saved:
                    raise OSError("Profile preference write returned False")
            except Exception as exc:
                self._preference_save_error = type(exc).__name__
                logger.warning("operation=mic_preference phase=save outcome=error exception_class=%s", type(exc).__name__)
                # Stay muted when safety/preference persistence is uncertain.
                self.muted = True
                if hasattr(self, "_push_notification"):
                    self._push_notification("Microphone Preference", "Unsaved preference state; staying muted for safety.")
                return
        self._preference_save_error = None
        self.muted = new_muted

    def set_muted(self, value: bool) -> None:
        self.runtime_mute.emit(value)

    def _display_mute(self, muted: bool) -> None:
        self.mic_revision = getattr(self, 'mic_revision', 0) + 1
        self.mute_button.setText("Unmute mic" if muted else "Mute mic")
        speaking = hasattr(self, "golden_orb") and getattr(self.golden_orb, "_state", "") == "SPEAKING"
        state_lbl = "Speaking" if (muted and speaking) else ("Muted" if muted else ("Speaking" if speaking else "Listening"))
        self.voice_pill.setText(self._voice_display_label(state_lbl))
        self._refresh_privacy_indicator_ui(mic_active=not muted)
        fp = getattr(self, "floating_pill", None)
        if fp is not None and not sip.isdeleted(fp):
            fp.set_muted(bool(muted))
        tb = getattr(self, "talk_to_jarvis_btn", None)
        if tb is not None and not sip.isdeleted(tb):
            tb.setText("Talk to JARVIS (Mic muted)" if muted else "Talk to JARVIS")
        if hasattr(self, "golden_orb"):
            if muted and speaking:
                return
            self.golden_orb.set_state("IDLE" if muted else ("SPEAKING" if speaking else "LISTENING"))

    def _display_runtime_state(self, state: str) -> None:
        self.voice_pill.setText(self._voice_display_label(state))
        if hasattr(self, "golden_orb"):
            up = str(state).upper()
            self.golden_orb.set_state("IDLE" if (self.muted and up in ("IDLE", "LISTENING")) else state)
        fp = getattr(self, "floating_pill", None)
        if fp is not None and not sip.isdeleted(fp):
            up = str(state).upper()
            if up == "LISTENING":
                if self.muted:
                    fp.set_state("muted", title="Mic muted")
                else:
                    fp.set_state("listening", title="Listening...")
            elif up == "SPEAKING":
                fp.set_state("speaking", title="Speaking...")
            elif up == "THINKING":
                fp.set_state("thinking", title="Thinking...")
            elif up == "EXECUTING":
                fp.set_state("executing", title="Executing...")
            elif up == "CANCELLED":
                fp.set_state("cancelled", title="Cancelled")
            elif up in ("IDLE", "MUTED"):
                if self.muted:
                    fp.set_state("muted", title="Mic muted")
                elif fp.current_state().value in ("listening", "speaking", "thinking", "transcribing"):
                    fp.set_state("ready", title="Ready")

    def apply_appearance_theme(self, mode: str) -> None:
        from core.design_tokens import build_workspace_qss
        self._appearance_theme = str(mode or "light")
        self._dark_mode = self._appearance_theme == "dark"
        self.setStyleSheet(build_workspace_qss(self._appearance_theme))
        fp = getattr(self, "floating_pill", None)
        if fp is not None and not sip.isdeleted(fp) and hasattr(fp, "set_dark_mode"):
            fp.set_dark_mode(self._dark_mode)
        ac = getattr(self, "appearance_card", None)
        if ac is not None and not sip.isdeleted(ac):
            ac.preview_canvas.update()
            tc = ac.theme_combo
            idx = tc.findData(self._appearance_theme)
            if idx >= 0 and tc.currentIndex() != idx:
                tc.blockSignals(True)
                tc.setCurrentIndex(idx)
                tc.blockSignals(False)
        if getattr(self, "_has_welcome_hero", False):
            self._render_current_thread()

    def _apply_reduced_motion_pref(self, reduced: bool) -> None:
        if hasattr(self, "_motion"):
            self._motion.reduced_motion = bool(reduced)
        if hasattr(self, "golden_orb") and not sip.isdeleted(self.golden_orb):
            self.golden_orb.set_reduced_motion(bool(reduced))
        if getattr(self, "floating_pill", None) is not None and not sip.isdeleted(self.floating_pill):
            self.floating_pill.set_reduced_motion(bool(reduced))
        if getattr(self, "ai_cursor", None) is not None and not sip.isdeleted(self.ai_cursor):
            self.ai_cursor.set_reduced_motion(bool(reduced))

    def _set_legacy_orb_visible(self, visible: bool) -> None:
        if hasattr(self, "golden_orb") and not sip.isdeleted(self.golden_orb):
            self.golden_orb.setVisible(bool(visible))
            if visible:
                self.golden_orb.resume()
            else:
                self.golden_orb.pause()
        if getattr(self, "companion", None) is not None:
            try:
                self.companion.apply()
            except Exception:
                pass

    def _apply_cursor_prefs(self, prefs: Dict[str, Any]) -> None:
        if getattr(self, "ai_cursor", None) is not None and not sip.isdeleted(self.ai_cursor):
            self.ai_cursor.apply_prefs(prefs)

    def set_state(self, state: str) -> None:
        self.runtime_state.emit(state)

    def set_model_warmup_state(self, state: str, model: str = "") -> None:
        """Thread-safe entrypoint for background Ollama warmup status updates."""
        if not sip.isdeleted(self):
            self.runtime_warmup.emit(str(state or "IDLE"), str(model or ""))

    def _display_warmup_state(self, state: str, model: str = "") -> None:
        lbl = getattr(self, "model_warmup_lbl", None)
        if lbl is None or sip.isdeleted(lbl):
            return
        st = str(state or "IDLE").upper()
        name = f" ({model})" if model else ""
        if st == "WARMING":
            lbl.setText(f"Warming up{name}…")
            lbl.setStyleSheet(
                "color: #92400E; font-size: 8.5pt; font-weight: 600; "
                "padding: 3px 8px; border: 1px solid #FCD34D; border-radius: 10px; background: #FFFBEB;"
            )
            lbl.setVisible(True)
        elif st == "READY":
            lbl.setText(f"Model ready{name}")
            lbl.setStyleSheet(
                "color: #065F46; font-size: 8.5pt; font-weight: 600; "
                "padding: 3px 8px; border: 1px solid #6EE7B7; border-radius: 10px; background: #ECFDF5;"
            )
            lbl.setVisible(True)
        elif st in ("DEFERRED", "OFFLINE", "UNAVAILABLE"):
            lbl.setText(f"Model {st.lower()}{name}")
            lbl.setStyleSheet(
                f"color: {PALETTE['text_secondary']}; font-size: 8.5pt; font-weight: 600; "
                f"padding: 3px 8px; border: 1px solid {PALETTE['border']}; border-radius: 10px; background: #F8FAFC;"
            )
            # Keep clean Home dashboard spotless — show deferred/offline status only on secondary pages
            lbl.setVisible(getattr(self, "_active_section_idx", 0) != 0)
        else:
            lbl.setVisible(False)

    def set_camera_active(self, active: bool) -> None:
        self.runtime_camera.emit(bool(active))

    def _display_camera(self, active: bool) -> None:
        self._refresh_privacy_indicator_ui(cam_active=active)
        self.write_log("SYS: Camera enabled." if active else "SYS: Camera disabled.")

    def set_audio_level(self, level: float) -> None:
        """Thread-safe entry point from non-GUI audio/TTS threads; routes exclusively via queued Qt signal."""
        if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
            return
        orb = getattr(self, "golden_orb", None)
        if orb is None or sip.isdeleted(orb):
            return
        try:
            val = max(0.0, min(1.0, float(level)))
        except (TypeError, ValueError):
            val = 0.0
        if abs(val - getattr(self, "_last_emitted_audio_level", -1.0)) < 0.015 and val > 0.0:
            return
        self._last_emitted_audio_level = val
        try:
            self.runtime_audio_level.emit(val)
        except RuntimeError:
            self._shutting_down = True

    def _display_audio_level(self, level: float) -> None:
        """GUI-thread slot updating active voice indicator only while living and active."""
        if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
            return
        self._audio_level = level
        orb = getattr(self, "golden_orb", None)
        if orb is not None and not sip.isdeleted(orb):
            orb.set_audio_level(level)
        fp = getattr(self, "floating_pill", None)
        if fp is not None and not sip.isdeleted(fp) and fp.isVisible():
            fp.push_audio_level(level)

    def trigger_panel_action(self, payload: Dict[str, Any]) -> None:
        self.runtime_panel.emit(dict(payload or {}))

    def _on_activity_event_ui(self, ev: Any) -> None:
        if not isinstance(ev, dict):
            return
        if hasattr(self, "activity_strip"):
            self.activity_strip.handle_activity_event(ev)
        if hasattr(self, "golden_orb"):
            st = str(ev.get("state") or "").upper()
            txt = str(ev.get("status_text") or "")
            if st in ("THINKING", "EXECUTING", "SPEAKING", "LISTENING", "SUCCESS", "ERROR", "CANCELLED"):
                self.golden_orb.set_state(st, txt)

    def _cancel_active_command(self) -> None:
        worker = getattr(self, "_worker", None)
        if worker is not None and worker.isRunning():
            worker.requestInterruption()
            if hasattr(worker, "control"):
                worker.control.cancelled.set()
        stop = getattr(self, "on_stop_output", None)
        if stop:
            stop()

    def _handle_runtime_panel_action(self, payload: Any) -> None:
        if not isinstance(payload, dict):
            return
        action = str(payload.get("action") or "open").lower().strip()
        target = str(payload.get("panel") or payload.get("section") or "").lower().strip()
        section_map = {
            "home": 0, "frames": 1, "boards": 2, "mail": 3, "gmail": 3, "email": 3,
            "calendar": 4, "schedule": 4, "tasks": 5, "reminders": 5, "todo": 5,
            "documents": 6, "docs": 6, "web": 7, "studio": 7, "whatsapp": 7, "coding": 7, "terminal": 7,
            "college": 8, "attendance": 8, "timetable": 8, "erp": 8,
            "agents": 10, "hermes": 10,
            "search": 11, "research": 11, "memory": 11,
            "connections": 12, "outbox": 12, "settings": 13,
        }
        if action in ("close", "minimize"):
            if self.center_stack.currentIndex() == 14:
                if action == "minimize" and self._selected_frame_id:
                    from core.frame_engine import get_frame_engine
                    get_frame_engine().transition(self._selected_frame_id, "MINIMIZED")
                self.switch_section(1)
            elif action == "close" and self._active_section_idx != 0:
                self.switch_section(0)
            return
        if target in section_map:
            self.switch_section(section_map[target], defer_refresh=True)
            if target in ("coding", "terminal") and hasattr(self, "studio_tabs"):
                self.studio_tabs.setCurrentIndex(1)
            elif target in ("web", "studio", "whatsapp") and hasattr(self, "studio_tabs"):
                self.studio_tabs.setCurrentIndex(0)
        if not self.isVisible():
            self.show()
        if callable(getattr(self, "isMinimized", None)) and self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def append_dictation(self, text: str) -> None:
        self.runtime_dictation.emit(text)

    def write_log(self, text: str) -> None:
        self.runtime_log.emit(text)

    def _display_runtime_log(self, text: str) -> None:
        prefix, separator, message = text.partition(":")
        if separator and prefix.casefold() in {"you", "jarvis"}:
            self._append_chat_turn("You" if prefix.casefold() == "you" else "JARVIS", message.strip())
        elif text.startswith("User (Voice") and separator:
            self._append_chat_turn("You", message.strip())
        elif text.startswith(("REMINDER", "COLLEGE", "ERR", "HEALTH ALERT")):
            self._push_notification(prefix, message.strip())
        elif separator:
            self.voice_pill.setToolTip(message.strip())

    def add_recent_action(self, text: str) -> None:
        self.write_log("Action: " + text)

    def capture_for_analysis(self):
        if QThread.currentThread() == self.thread():
            raise RuntimeError("Screen analysis capture must run in its command worker")
        request = {"event": threading.Event()}
        self.runtime_capture.emit(request)
        if not request["event"].wait(4):
            request["cancelled"] = True
            raise RuntimeError("Screen capture did not complete")
        if "error" in request:
            raise RuntimeError(request["error"])
        return request["image"], request["title"]

    def _capture_for_runtime(self, request):
        if request.get("cancelled"):
            request["event"].set()
            return
        self._refresh_privacy_indicator_ui(screen_active=True)
        was_active = self.isActiveWindow() and self.isVisible()
        maximized = self.isMaximized()
        if was_active:
            self.hide()

        def finish():
            try:
                if sip.isdeleted(self) or getattr(self, "_shutting_down", False):
                    return
                if not request.get("cancelled"):
                    import pygetwindow
                    from actions.screen_processor import _capture_active_window
                    active = pygetwindow.getActiveWindow()
                    request["title"] = (active.title or "") if active else ""
                    request["image"] = _capture_active_window(active)
            except Exception as exc:
                request["error"] = str(exc)
            finally:
                try:
                    closing = sip.isdeleted(self) or getattr(self, "_shutting_down", False)
                    if closing or request.get("cancelled"):
                        request.pop("image", None)
                        request.pop("title", None)
                        request["error"] = "Screen capture cancelled"
                    if not closing:
                        self._refresh_privacy_indicator_ui(screen_active=False)
                        if was_active:
                            self.showMaximized() if maximized else self.show()
                            self.activateWindow()
                finally:
                    request["event"].set()

        QTimer.singleShot(140 if was_active else 0, finish)

    def _request_security_confirm(self, prompt: str) -> bool:
        request = {"event": threading.Event(), "prompt": prompt, "deadline": time.monotonic() + 30}
        if QThread.currentThread() == self.thread():
            self._confirm_runtime_operation(request)
        else:
            self.runtime_confirm.emit(request)
        return request["event"].wait(max(0, request["deadline"] - time.monotonic())) and request.get("confirmed", False)

    def _confirm_runtime_operation(self, request) -> None:
        remaining = request["deadline"] - time.monotonic()
        if remaining <= 0:
            return
        dialog = QMessageBox(QMessageBox.Icon.Warning, "Approve this action?", request["prompt"],
                             QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setDefaultButton(QMessageBox.StandardButton.No)
        QTimer.singleShot(int(remaining * 1000), dialog.reject)
        request["confirmed"] = dialog.exec() == QMessageBox.StandardButton.Yes and time.monotonic() < request["deadline"]
        request["event"].set()

    def _warm_async_caches(self) -> None:
        """Pre-warm slow lazy connectors, CDP probe, and MCP metadata off the Qt GUI thread after first paint."""
        if getattr(self, "_explicit_quit", False) or getattr(self, "_shutting_down", False) or getattr(self, "_warm_job", None):
            return

        def _aborted() -> bool:
            cur = QThread.currentThread()
            return bool(
                getattr(self, "_shutting_down", False)
                or getattr(self, "_explicit_quit", False)
                or (cur is not None and cur.isInterruptionRequested())
            )

        def _do_warm():
            if _aborted():
                return {}
            try:
                from core.storage_security import run_startup_integrity_check
                storage_issues = run_startup_integrity_check()["issues_count"]
            except Exception:
                storage_issues = -1
            cdp_wa = False
            try:
                import json as _json
                import urllib.request as _ur
                with _ur.urlopen("http://127.0.0.1:9222/json/list", timeout=0.15) as resp:
                    pages = _json.loads(resp.read().decode("utf-8", errors="ignore"))
                    cdp_wa = any("web.whatsapp.com" in str(p.get("url", "")).lower() for p in pages if isinstance(p, dict))
            except Exception:
                cdp_wa = False
            if _aborted():
                return {"cdp_wa": cdp_wa}
            rows: Dict[str, tuple[str, str]] = {}
            g_det = None
            try:
                from core.connectors import default_connector_registry
                g = default_connector_registry.get("google")
                o = default_connector_registry.get("microsoft_outlook")
                if g:
                    g_det = (
                        g.get_account_detail("personal"),
                        g.get_account_detail("college"),
                        o.get_status().value if o else "UNCONFIGURED",
                        time.monotonic(),
                    )
                for cid, c in default_connector_registry._connectors.items():
                    if cid == "google":
                        continue
                    if cid == "whatsapp":
                        st = c.get_status("whatsapp_desktop")
                        lbl = str(getattr(st, "value", None) or st or "NOT_CONFIGURED")
                        desktop_ok = lbl != "NOT_CONFIGURED"
                        if not desktop_ok and cdp_wa:
                            lbl = "PARTIALLY_AVAILABLE"
                        rows[cid] = (lbl, json.dumps({"desktop_installed": desktop_ok, "web_tab_open": cdp_wa, "status": lbl}, ensure_ascii=False)[:90])
                    elif cid in ("microsoft_outlook", "github"):
                        hc = c.health_check()
                        rows[cid] = (str(hc.get("status") or c.get_status().value), json.dumps(hc, ensure_ascii=False)[:90])
            except Exception:
                pass
            tokens = None
            has_key = None
            try:
                from config import get_api_key
                has_key = bool(get_api_key())
            except Exception:
                has_key = False
            try:
                raw_mcp = safe_read_json(profile_root() / "mcp" / "tokens.json", default={}) or {}
                t_map = raw_mcp.get("tokens", {}) if isinstance(raw_mcp, dict) else {}
                tokens = [
                    {
                        "token_id": v.get("token_id", tid),
                        "label": v.get("label", "External Client"),
                        "scopes": list(v.get("scopes") or []),
                        "revoked": bool(v.get("revoked", False)),
                        "created_at": v.get("created_at"),
                    }
                    for tid, v in t_map.items()
                    if isinstance(v, dict)
                ]
            except Exception:
                tokens = None
            try:
                from core.register_tools import default_tool_registry as _dtreg
                from core.ai_multitier_engine import get_ai_engine as _gaie
                from core.runtime_supervisor import get_runtime_supervisor as _grs
                _ = len(_dtreg.list_tools())
                _gaie().get_routing_telemetry()
                _grs().get_full_report()
            except Exception:
                pass
            if _aborted():
                return {"cdp_wa": cdp_wa, "rows": rows, "tokens": tokens, "g_det": g_det, "has_key": has_key}
            diag_probes = self._probe_diagnostics_background()
            return {"cdp_wa": cdp_wa, "rows": rows, "tokens": tokens, "g_det": g_det, "has_key": has_key, "diag_probes": diag_probes, "storage_issues": storage_issues}

        job = _AsyncCallableWorker(_do_warm, self)
        self._warm_job = job

        def _done(result):
            if getattr(self, "_shutting_down", False) or getattr(self, "_explicit_quit", False):
                return
            global _CACHED_CDP_WA_TAB
            data = result.get("data") if isinstance(result, dict) else None
            if isinstance(data, dict):
                count = data.get("storage_issues")
                if count:
                    self._push_notification("Profile integrity", (
                        f"{count} data files need review in Settings. Check backups before editing."
                        if count > 0 else "Profile verification unavailable. Check storage access."
                    ))
                wa_flag = bool(data.get("cdp_wa"))
                _CACHED_CDP_WA_TAB = wa_flag
                self._cached_cdp_wa = (wa_flag, time.monotonic())
                rows = data.get("rows")
                if isinstance(rows, dict):
                    self._cached_connector_rows.update(rows)
                if data.get("g_det") is not None:
                    self._cached_google_details = data["g_det"]
                if data.get("has_key") is not None:
                    self._cached_gemini_key_present = bool(data["has_key"])
                if data.get("tokens") is not None:
                    self._mcp_tokens_cache = data["tokens"]
                    self._mcp_loaded_once = True
                if isinstance(data.get("diag_probes"), dict):
                    self._diag_probe_cache = data["diag_probes"]

        job.completed.connect(_done)
        job.finished.connect(lambda _op=job: self._clear_job_ref("_warm_job", _op))
        job.start()

    def _set_rail_active(self, idx: int) -> None:
        prev = getattr(self, "_active_section_idx", -1)
        page_to_rail = {0: 0, 1: 3, 2: 2, 3: 2, 4: 2, 5: 2, 6: 2, 7: 2, 8: 2, 10: 2, 11: 2, 12: 4, 13: 5, 14: 3}
        rail_idx = page_to_rail.get(idx, 0)
        for pos, btn in enumerate(self._rail_buttons):
            want = "true" if pos == rail_idx else "false"
            if btn.property("active") != want:
                btn.setProperty("active", want)
                btn.style().unpolish(btn)
                btn.style().polish(btn)
        self._active_section_idx = idx

    def _sync_home_chrome(self, *, show_chat_view: bool = False) -> None:
        idx = getattr(self, "_active_section_idx", 0)
        on_home = (idx == 0)
        is_clean_home = on_home and not show_chat_view
        # Dedicated wide pages (Home welcome, Activity, Actions, Connections, Settings) keep sidebars collapsed by default
        wide_single_pane = is_clean_home or idx in (1, 7, 12, 13)
        hdr = getattr(self, "header_chrome", None)
        if hdr is not None:
            hdr.setProperty("minimal", "true" if is_clean_home else "false")
            hdr.style().unpolish(hdr)
            hdr.style().polish(hdr)
        for _w in getattr(self, "_header_secondary_widgets", []):
            _w.setVisible(not is_clean_home)
        if hasattr(self, "_header_home_spacer"):
            self._header_home_spacer.setVisible(is_clean_home)
        if wide_single_pane:
            self.chat_sidebar.setVisible(False)
            self.right_frames_pane.setVisible(False)
        else:
            if not self._sidebar_hidden:
                self.chat_sidebar.setVisible(True)
            if not self._frames_hidden and self.width() >= 900:
                self.right_frames_pane.setVisible(True)
        if hasattr(self, "chat_scroll"):
            self.chat_scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff if is_clean_home else Qt.ScrollBarPolicy.ScrollBarAsNeeded
            )

    def switch_section(self, idx: int, *, defer_refresh: bool = False) -> None:
        self._panel_nav_seq += 1
        generation = self._panel_nav_seq
        prev_idx = getattr(self, "_active_section_idx", -1)
        if 0 <= idx < self.center_stack.count():
            self.center_stack.setCurrentIndex(idx)
            self._set_rail_active(idx)
            if hasattr(self, "_sync_home_chrome"):
                self._sync_home_chrome(show_chat_view=(idx == 0 and not getattr(self, "_has_welcome_hero", True)))
            if idx != prev_idx and hasattr(self, "_motion") and self.isVisible() and not self.isMinimized():
                self._motion.animate_page_enter(self.center_stack.currentWidget(), duration_ms=110)
            # Release heavy live Chromium webview page cleanly when leaving Expanded Frame
            if idx != 14 and getattr(self, "_exp_web_view", None) is not None:
                try:
                    if str(self._exp_web_view.url().toString()) != "about:blank":
                        self._exp_web_view.setUrl(QUrl("about:blank"))
                except Exception:
                    pass
        if defer_refresh:
            delay_ms = 120 if (idx != prev_idx and hasattr(self, "_motion") and self.isVisible() and not self.isMinimized()) else 0
            QTimer.singleShot(delay_ms, lambda: self._refresh_panel(idx)
                              if generation == self._panel_nav_seq and self.center_stack.currentIndex() == idx else None)
        else:
            self._refresh_panel(idx)

    def _refresh_panel(self, idx: int) -> None:
        if idx == 1:
            self.refresh_frames()
        elif idx == 2:
            self._sync_boards_ui()
        elif idx == 3:
            self._refresh_mail_ui()
        elif idx == 4:
            self.refresh_calendar("week")
        elif idx == 5:
            self.refresh_tasks_ui()
        elif idx == 6:
            self.refresh_documents_ui()
        elif idx == 7:
            self._refresh_studio_badges()
        elif idx == 8:
            self.refresh_college_ui()
        elif idx == 10:
            self.refresh_agents()
        elif idx == 11:
            self.refresh_memories_ui()
        elif idx == 12:
            self.refresh_accounts()
            self.refresh_outbox()
        elif idx == 13:
            self._refresh_voice_ui_light()
            self._refresh_diagnostics_ui()
            self.refresh_rules()
            self.refresh_mcp_ui()

    # Back-compat helpers for tests
    def toggle_theme(self) -> None:
        """Retained for API compatibility; workspace enforces strict white palette."""
        self.setStyleSheet(WHITE_WORKSPACE_QSS)

    # ═══════════════════════════════════════════════════════════════════════════
    # BOARDS, CHAT FOLDERS & CONVERSATIONS
    # ═══════════════════════════════════════════════════════════════════════════
    @staticmethod
    def _clear_layout_widgets(layout, *, keep_tail: int = 0) -> None:
        while layout.count() > keep_tail:
            item = layout.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _sync_boards_ui(self) -> None:
        eng = get_boards_engine()
        boards = eng.list_boards()
        active = eng.get_active_board()
        self.board_title_lbl.setText(active.name)

        combo_sig = tuple((b["board_id"], b["name"]) for b in boards)
        if getattr(self, "_boards_combo_sig", None) != combo_sig:
            self._boards_combo_sig = combo_sig
            self.board_combo.blockSignals(True)
            self.board_combo.clear()
            for b in boards:
                self.board_combo.addItem(b["name"], b["board_id"])
            self.board_combo.blockSignals(False)
        self.board_combo.blockSignals(True)
        act_idx = next((i for i, b in enumerate(boards) if b["board_id"] == active.board_id), 0)
        if self.board_combo.currentIndex() != act_idx:
            self.board_combo.setCurrentIndex(act_idx)
        self.board_combo.blockSignals(False)

        grid_sig = tuple(
            (b["board_id"], bool(b.get("is_active")), len(b.get("pinned_frame_ids", [])), len(b.get("chat_thread_ids", [])))
            for b in boards
        )
        if getattr(self, "_boards_grid_sig", None) == grid_sig:
            return
        self._boards_grid_sig = grid_sig

        self.boards_grid_host.setUpdatesEnabled(False)
        try:
            self._clear_layout_widgets(self.boards_grid)

            for idx, b in enumerate(boards):
                card = QFrame()
                card.setObjectName("WhiteCard")
                c_lay = QVBoxLayout(card)
                c_lay.setContentsMargins(14, 12, 14, 12)
                c_lay.setSpacing(6)
                title = QLabel(f"{b['name']}  {'· Active' if b['is_active'] else ''}")
                title.setObjectName("CardTitleLbl")
                desc = QLabel(b["description"])
                desc.setWordWrap(True)
                desc.setObjectName("CardSubLbl")
                meta = QLabel(f"Frames: {len(b.get('pinned_frame_ids', []))} · Chats: {len(b.get('chat_thread_ids', []))}")
                meta.setObjectName("MutedTag")
                open_b = QPushButton("Switch to Board")
                if b["is_active"]:
                    open_b.setObjectName("PrimaryBtn")
                open_b.clicked.connect(lambda _=False, bid=b["board_id"]: self.switch_board(bid))
                c_lay.addWidget(title)
                c_lay.addWidget(desc)
                c_lay.addWidget(meta)
                c_lay.addWidget(open_b)
                self.boards_grid.addWidget(card, idx // 2, idx % 2)
        finally:
            self.boards_grid_host.setUpdatesEnabled(True)

    def _on_board_combo_changed(self, idx: int) -> None:
        bid = self.board_combo.itemData(idx)
        if bid:
            self.switch_board(str(bid))

    def switch_board(self, board_id: str) -> None:
        board = get_boards_engine().switch_board(board_id)
        self._sync_boards_ui()
        self._refresh_sessions_list(render=False)
        self.refresh_frames()
        sec_map = {name: i for i, name in enumerate(self.NAV_SECTIONS)}
        if board.default_section in sec_map and self.center_stack.currentIndex() in (2, 14):
            self.switch_section(sec_map[board.default_section])

    def _load_chat_store(self) -> None:
        raw = safe_read_json(self._chats_path, default={}) or {}
        folders = list(raw.get("folders") or ["All", "General", "Academic", "Development", "Research", "Market"])
        if "All" not in folders:
            folders.insert(0, "All")
        sessions = dict(raw.get("sessions") or {})
        if not sessions:
            tid = f"thr_{uuid.uuid4().hex[:8]}"
            sessions[tid] = {
                "thread_id": tid,
                "folder": "General",
                "board_id": "personal",
                "title": "Daily Session",
                "pinned": False,
                "archived": False,
                "messages": [],
                "updated_at": time.time(),
            }
        self._chat_data: Dict[str, Any] = {"folders": folders, "sessions": sessions}
        self.folder_combo.blockSignals(True)
        self.folder_combo.clear()
        for f in folders:
            self.folder_combo.addItem(f)
        self.folder_combo.blockSignals(False)
        self._refresh_sessions_list()

    def _save_chat_store(self) -> None:
        if hasattr(self, "_chat_data"):
            atomic_write_json(self._chats_path, self._chat_data)

    def _refresh_sessions_list(self, *, render: bool = True) -> None:
        q = self.chat_search_input.text().strip().lower()
        self.sessions_list.blockSignals(True)
        self.sessions_list.clear()
        sessions = []
        for tid, s in (self._chat_data.get("sessions", {}) or {}).items():
            if isinstance(s, dict):
                s.setdefault("thread_id", str(tid))
                sessions.append(s)
        visible = []
        for s in sessions:
            if s.get("archived"):
                continue
            if self._current_folder != "All" and s.get("folder", "General") != self._current_folder:
                continue
            if q and q not in str(s.get("title", "")).lower() and q not in str(s.get("messages", [])).lower():
                continue
            visible.append(s)
        visible.sort(key=lambda s: (not bool(s.get("pinned")), -float(s.get("updated_at") or 0)))
        for s in visible:
            pin_prefix = "📌 " if s.get("pinned") else ""
            li = QListWidgetItem(f"{pin_prefix}{s.get('title', 'Chat')} ({len(s.get('messages', []))})")
            li.setData(Qt.ItemDataRole.UserRole, s["thread_id"])
            self.sessions_list.addItem(li)
        previous_thread = self._current_thread_id
        if visible:
            row = next((i for i, s in enumerate(visible) if s["thread_id"] == previous_thread), 0)
            self._current_thread_id = visible[row]["thread_id"]
            self.sessions_list.setCurrentRow(row)
        else:
            self._current_thread_id = ""
        self.sessions_list.blockSignals(False)
        if render or self._current_thread_id != previous_thread:
            self._render_current_thread()

    def _create_folder_dialog(self) -> None:
        name, ok = QInputDialog.getText(self, "New Chat Folder", "Folder name:")
        if ok and name.strip():
            clean = name.strip()
            if clean not in self._chat_data["folders"]:
                self._chat_data["folders"].append(clean)
                self.folder_combo.addItem(clean)
            self.folder_combo.setCurrentText(clean)
            self._save_chat_store()

    def _on_folder_changed(self, folder_name: str) -> None:
        self._current_folder = folder_name or "All"
        self._refresh_sessions_list(render=False)

    def new_chat_session(self, title: Optional[str] = None) -> str:
        tid = f"thr_{uuid.uuid4().hex[:8]}"
        board = get_boards_engine().get_active_board()
        folder = "General" if self._current_folder == "All" else self._current_folder
        self._chat_data.setdefault("sessions", {})[tid] = {
            "thread_id": tid,
            "folder": folder,
            "board_id": board.board_id,
            "title": title or f"Chat {len(self._chat_data['sessions']) + 1}",
            "pinned": False,
            "archived": False,
            "messages": [],
            "updated_at": time.time(),
        }
        get_boards_engine().attach_chat_thread(board.board_id, tid)
        with QSignalBlocker(self.chat_search_input):
            self.chat_search_input.clear()
        self._current_thread_id = tid
        self._save_chat_store()
        self._refresh_sessions_list()
        return tid

    def _on_session_selected(self, cur: Optional[QListWidgetItem], _prev=None) -> None:
        if cur:
            self._current_thread_id = str(cur.data(Qt.ItemDataRole.UserRole) or "")
            self._render_current_thread()

    def _show_chat_context_menu(self, pos) -> None:
        menu = QMenu(self)
        menu.addAction("Rename", self._rename_current_chat)
        menu.addAction("Pin / Unpin", self._toggle_pin_current_chat)
        menu.addAction("Archive", self._archive_current_chat)
        menu.addAction("Delete", self._delete_current_chat)
        menu.exec(self.sessions_list.mapToGlobal(pos))

    def _rename_current_chat(self) -> None:
        sess = self._chat_data.get("sessions", {}).get(self._current_thread_id)
        if not sess:
            return
        new_t, ok = QInputDialog.getText(self, "Rename Chat", "Conversation title:", text=sess.get("title", ""))
        if ok and new_t.strip():
            sess["title"] = new_t.strip()
            self._save_chat_store()
            self._refresh_sessions_list()

    def _toggle_pin_current_chat(self) -> None:
        sess = self._chat_data.get("sessions", {}).get(self._current_thread_id)
        if sess:
            sess["pinned"] = not bool(sess.get("pinned"))
            self._save_chat_store()
            self._refresh_sessions_list()

    def _archive_current_chat(self) -> None:
        sess = self._chat_data.get("sessions", {}).get(self._current_thread_id)
        if sess:
            sess["archived"] = True
            self._save_chat_store()
            self._refresh_sessions_list()

    def _delete_current_chat(self) -> None:
        sess = self._chat_data.get("sessions", {}).get(self._current_thread_id)
        if not sess:
            return
        ans = QMessageBox.question(self, "Delete Chat", f"Delete conversation '{sess.get('title')}' permanently?")
        if ans == QMessageBox.StandardButton.Yes:
            del self._chat_data["sessions"][self._current_thread_id]
            self._current_thread_id = ""
            self._save_chat_store()
            self._refresh_sessions_list()

    def _open_agent_thread(self, item: QListWidgetItem) -> None:
        aid = str(item.data(Qt.ItemDataRole.UserRole) or "")
        from agent.standing_agents import get_standing_agent_manager
        ag = get_standing_agent_manager().get_agent(aid)
        if ag:
            tid = f"agent_{aid}"
            sess = self._chat_data["sessions"].get(tid)
            if not sess:
                self._chat_data["sessions"][tid] = {
                    "thread_id": tid,
                    "folder": "General",
                    "title": f"Agent · {ag['name']}",
                    "pinned": False,
                    "archived": False,
                    "messages": [{"role": "JARVIS", "text": f"{ag['name']}: {ag.get('last_outcome') or ag['description']}", "ts": time.time()}],
                    "updated_at": time.time(),
                }
                self._save_chat_store()
            with QSignalBlocker(self.chat_search_input):
                self.chat_search_input.clear()
            folder = self._chat_data["sessions"][tid].get("folder", "General")
            if self._current_folder not in ("All", folder):
                with QSignalBlocker(self.folder_combo):
                    self.folder_combo.setCurrentText("All")
                self._current_folder = "All"
            self._current_thread_id = tid
            self._refresh_sessions_list()
            self.switch_section(0)

    def _scroll_chat_to_bottom(self) -> None:
        try:
            sb = self.chat_scroll.verticalScrollBar()
            sb.setValue(sb.maximum())
        except Exception:
            pass

    def _render_current_thread(self) -> None:
        self.chat_feed_host.setUpdatesEnabled(False)
        try:
            self._clear_layout_widgets(self.chat_feed_layout, keep_tail=1)
            self._has_welcome_hero = False

            sess = self._chat_data.get("sessions", {}).get(self._current_thread_id)
            if getattr(self, "_force_home_hero", False) or not sess or not sess.get("messages"):
                container = QWidget()
                c_outer = QHBoxLayout(container)
                c_outer.setContentsMargins(0, 0, 0, 0)
                c_outer.addStretch(1)

                col = QWidget()
                col.setMaximumWidth(1140)
                col.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                col_lay = QVBoxLayout(col)
                col_lay.setContentsMargins(14, 18, 14, 12)
                col_lay.setSpacing(8)

                # Centered luminous blue ring emblem (exact reference proportions)
                ring_row = QHBoxLayout()
                ring_row.addStretch(1)
                ring_row.addWidget(_BlueRingWidget(84, col))
                ring_row.addStretch(1)
                col_lay.addLayout(ring_row)

                title_lbl = QLabel("What can I help with?")
                title_lbl.setObjectName("HeroTitle")
                title_lbl.setWordWrap(True)
                title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                col_lay.addWidget(title_lbl)

                sub_lbl = QLabel("Your desktop, one conversation away.")
                sub_lbl.setObjectName("HeroSubtitle")
                sub_lbl.setWordWrap(True)
                sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                col_lay.addWidget(sub_lbl)

                col_lay.addSpacing(10)

                # Restored prominent "Talk to JARVIS" primary voice button + activation hint
                talk_row = QHBoxLayout()
                talk_row.addStretch(1)
                talk_btn = QPushButton("Talk to JARVIS (Mic muted)" if self.muted else "Talk to JARVIS")
                talk_btn.setObjectName("TalkToJarvisBtn")
                talk_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                talk_btn.setMinimumHeight(44)
                talk_btn.setMinimumWidth(220)
                talk_btn.setAccessibleName("Talk to JARVIS")
                try:
                    from PyQt6.QtCore import QPointF, QRectF
                    from PyQt6.QtGui import QPainter, QPen
                    _mic_pm = QPixmap(20, 20)
                    _mic_pm.fill(Qt.GlobalColor.transparent)
                    _mp = QPainter(_mic_pm)
                    _mp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    _ink = QColor("#BD5867" if self.muted else "#8475BA")
                    _mp.setPen(QPen(_ink, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                    _mp.drawRoundedRect(QRectF(7.2, 2.8, 5.6, 8.8), 2.8, 2.8)
                    _mp.drawArc(QRectF(4.8, 6.2, 10.4, 8.0), 180 * 16, 180 * 16)
                    _mp.drawLine(QPointF(10.0, 14.2), QPointF(10.0, 16.8))
                    if self.muted:
                        _mp.drawLine(QPointF(3.5, 3.5), QPointF(16.5, 16.5))
                    _mp.end()
                    talk_btn.setIcon(QIcon(_mic_pm))
                    talk_btn.setIconSize(QSize(18, 18))
                except Exception:
                    pass
                talk_btn.setStyleSheet(
                    "QPushButton#TalkToJarvisBtn {"
                    "  background: qlineargradient(x1:0, y1:0, x2:1, y2:0.35, stop:0 #E2F5FF, stop:0.5 #F2E7FF, stop:1 #E6FAF0);"
                    "  color: #42465C;"
                    "  border: 1px solid rgba(132, 117, 186, 0.45);"
                    "  border-radius: 22px;"
                    "  padding: 0 26px;"
                    "  font-size: 10.5pt;"
                    "  font-weight: 600;"
                    "}"
                    "QPushButton#TalkToJarvisBtn:hover {"
                    "  border: 1.5px solid #8475BA;"
                    "  color: #2E3144;"
                    "}"
                    "QPushButton#TalkToJarvisBtn:pressed {"
                    "  background: #ECE4FA;"
                    "}"
                )
                talk_btn.clicked.connect(self._toggle_floating_listening)
                self.talk_to_jarvis_btn = talk_btn
                talk_row.addWidget(talk_btn)
                talk_row.addStretch(1)
                col_lay.addLayout(talk_row)

                hint_lbl = QLabel('Say “JARVIS” or press Alt + Space.')
                hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                hint_lbl.setStyleSheet("color: #64748B; font-size: 8.6pt; background: transparent;")
                col_lay.addWidget(hint_lbl)

                col_lay.addSpacing(14)

                # 4 equal-width plush rounded Quick-Action cards; reflows 1x4 -> 2x2 on narrow viewports
                cards_grid = QGridLayout()
                cards_grid.setContentsMargins(0, 0, 0, 0)
                cards_grid.setHorizontalSpacing(16)
                cards_grid.setVerticalSpacing(14)
                quick_specs = (
                    ("write", "Write anything", "Draft, edit, and improve text", lambda: (self.chat_input.setText("Open Notepad and write "), self.chat_input.setFocus())),
                    ("screen", "Analyze screen", "Understand and work with what's on your screen", self._analyze_current_screen_action),
                    ("desktop", "Control desktop", "Open apps, manage files, browse, and more", lambda: self.switch_section(7, defer_refresh=True)),
                    ("spark", "Ask anything", "Get answers, solve problems, explain ideas", lambda: self.chat_input.setFocus()),
                )
                self._home_cards_grid = cards_grid
                self._home_card_widgets = [_QuickActionCard(kind, qt, qs, qcb, col) for kind, qt, qs, qcb in quick_specs]
                self._home_cards_cols = 0
                self._reflow_home_cards(self.width())
                col_lay.addLayout(cards_grid)

                col_lay.addSpacing(28)

                # Recent Activity header + plush rounded 3-row card (real verified items only!)
                ra_hdr = QHBoxLayout()
                ra_t = QLabel("Recent activity")
                ra_t.setObjectName("SectionHeaderLbl")
                ra_hdr.addWidget(ra_t)
                ra_hdr.addStretch(1)
                view_all_btn = QPushButton("View all")
                view_all_btn.setObjectName("LinkBtn")
                view_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                view_all_btn.clicked.connect(lambda: self.switch_section(1, defer_refresh=True))
                ra_hdr.addWidget(view_all_btn)
                col_lay.addLayout(ra_hdr)

                ra_card = QFrame()
                ra_card.setObjectName("RecentActivityCard")
                _apply_soft_shadow(ra_card, blur=24, alpha=13)
                ra_lay = QVBoxLayout(ra_card)
                ra_lay.setContentsMargins(16, 6, 16, 6)
                ra_lay.setSpacing(0)

                real_rows = self._collect_recent_activity_rows(limit=3)
                for r_i, (glyph, color_bg, color_fg, r_title, r_time, r_cb) in enumerate(real_rows):
                    if r_i > 0:
                        div = QFrame()
                        div.setObjectName("ActivityDivider")
                        div.setFrameShape(QFrame.Shape.HLine)
                        ra_lay.addWidget(div)
                    row_f = QFrame()
                    row_f.setObjectName("ActivityRow")
                    row_f.setMinimumHeight(64)
                    row_f.setCursor(Qt.CursorShape.PointingHandCursor)
                    rl = QHBoxLayout(row_f)
                    rl.setContentsMargins(12, 12, 12, 12)
                    rl.setSpacing(14)
                    ic = QLabel(glyph)
                    ic.setFixedSize(40, 40)
                    ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    ic.setStyleSheet(f"background:{color_bg}; color:{color_fg}; border-radius:20px; font-size:12pt; font-weight:700;")
                    rl.addWidget(ic)
                    tc = QVBoxLayout()
                    tc.setSpacing(2)
                    rt_l = QLabel(r_title)
                    rt_l.setStyleSheet("font-size: 11.2pt; font-weight: 600;")
                    rm_l = QLabel(r_time)
                    rm_l.setStyleSheet("font-size: 9.2pt; color: #64748B;")
                    tc.addWidget(rt_l)
                    tc.addWidget(rm_l)
                    rl.addLayout(tc, 1)
                    chev = QLabel("›")
                    chev.setStyleSheet("font-size: 17pt; color: #94A3B8;")
                    rl.addWidget(chev)
                    if r_cb is not None:
                        row_f.mousePressEvent = lambda ev, fn=r_cb: (fn() if ev.button() == Qt.MouseButton.LeftButton else None)
                    ra_lay.addWidget(row_f)

                col_lay.addWidget(ra_card)
                c_outer.addWidget(col, 10)
                c_outer.addStretch(1)

                self.chat_feed_layout.insertWidget(0, container)
                self._has_welcome_hero = True
                self._plain_chat_transcript = ""
                self._sync_home_chrome(show_chat_view=False)
                return

            self._sync_home_chrome(show_chat_view=True)

            msgs = sess.get("messages", [])
            lines = [f"{e['role']}: {e['text']}" for e in msgs]
            # Bound rendered DOM widgets to latest 80 messages while keeping full JSON history
            for entry in msgs[-80:]:
                self._insert_message_widget(entry)
            self._plain_chat_transcript = "\n".join(lines)
            QTimer.singleShot(0, self._scroll_chat_to_bottom)
        finally:
            self.chat_feed_host.setUpdatesEnabled(True)

    def _collect_recent_activity_rows(self, limit: int = 3) -> List[tuple]:
        """Collect up to `limit` real verified workspace/activity entries for the Home card."""
        rows: List[tuple] = []
        p_cur = resolve_palette(getattr(self, "_appearance_theme", "light"))
        try:
            from core.frame_engine import get_frame_engine
            frames = get_frame_engine().list_frames(include_archived=False)
            for f in frames[:limit]:
                fid = str(f.get("frame_id", ""))
                ft = str(f.get("frame_type", "")).lower()
                title = str(f.get("title") or "Workspace update")[:64]
                ts = float(f.get("updated_at") or f.get("last_refreshed_at") or 0)
                age = _age_label(ts) if ts > 0 else "Recently"
                if "mail" in ft or "email" in ft:
                    rows.append(("✉", p_cur["accent_soft"], p_cur["accent"], title, age, lambda _id=fid: self.expand_frame(_id)))
                elif "calendar" in ft or "college" in ft:
                    rows.append(("◷", p_cur["accent_soft"], p_cur["accent"], title, age, lambda _id=fid: self.expand_frame(_id)))
                else:
                    rows.append(("✓", p_cur["success_bg"], p_cur["success_text"], title, age, lambda _id=fid: self.expand_frame(_id)))
        except Exception:
            pass
        if len(rows) < limit:
            sessions = sorted(
                (self._chat_data.get("sessions") or {}).values(),
                key=lambda s: float(s.get("updated_at") or 0),
                reverse=True,
            )
            for s in sessions:
                if len(rows) >= limit:
                    break
                if s.get("messages"):
                    tid = str(s.get("thread_id", ""))
                    t_txt = str(s.get("title") or "Recent conversation")[:64]
                    ts = float(s.get("updated_at") or 0)
                    rows.append(("◇", p_cur["accent_soft"], p_cur["accent"], t_txt, _age_label(ts) if ts > 0 else "Recently", lambda _t=tid: self._open_specific_chat(_t) if hasattr(self, "_open_specific_chat") else self._open_chat()))
        if not rows:
            rows.append(("✓", p_cur["accent_soft"], p_cur["accent"], "Ready for your first command", "Ask or speak anytime", lambda: self.chat_input.setFocus()))
        return rows[:limit]

    def _make_home_bento_card(
        self,
        title: str,
        badge: str,
        lines: List[str],
        destination: int,
        *,
        action_label: str = "",
        action_cb: Optional[Callable[[], None]] = None,
    ) -> QFrame:
        card = QFrame()
        card.setObjectName("WhiteCard")
        _apply_soft_shadow(card, blur=12, alpha=8)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        dest_icon_keys = {3: "mail", 4: "calendar", 5: "tasks", 6: "documents", 7: "web_studio", 8: "college", 9: "stock", 10: "agents", 11: "research", 12: "connections", 13: "settings"}
        card_ico = get_app_icon(dest_icon_keys.get(destination, "home"), size=18)
        if not card_ico.isNull():
            ico_lbl = QLabel()
            ico_lbl.setFixedSize(20, 20)
            ico_lbl.setPixmap(card_ico.pixmap(18, 18))
            hdr.addWidget(ico_lbl)
        header_btn = QPushButton(title)
        header_btn.setObjectName("CardHeaderBtn")
        header_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        header_btn.clicked.connect(lambda _=False, section=destination: self.switch_section(section))
        hdr.addWidget(header_btn, 1)
        if badge:
            badge_lbl = QLabel(badge)
            badge_lbl.setObjectName("StatusBadge")
            hdr.addWidget(badge_lbl)
        lay.addLayout(hdr)

        body = "\n".join(str(row).strip() for row in lines if str(row).strip())
        details = QLabel(body or "All clear.")
        details.setTextFormat(Qt.TextFormat.PlainText)
        details.setWordWrap(True)
        details.setObjectName("BentoBodyLbl")
        lay.addWidget(details, 1)

        if action_label and action_cb is not None:
            act_btn = QPushButton(action_label)
            act_btn.setObjectName("ChipBtn")
            act_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            act_btn.clicked.connect(action_cb)
            lay.addWidget(act_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        return card

    def _insert_home_overview(self) -> None:
        from agent.standing_agents import get_standing_agent_manager
        from agent.task_manager import default_task_manager
        from core.calendar_engine import get_calendar_engine
        from core.connectors import default_connector_registry
        from core.proactive_intelligence import get_academic_snapshot
        from core.reminder_scheduler import get_reminder_scheduler

        snap: Dict[str, Any] = {}
        try:
            snap = get_academic_snapshot() or {}
        except Exception:
            snap = {}

        today_classes = snap.get("today_classes") or []
        next_cls = snap.get("next_class")
        tomorrow_classes = snap.get("tomorrow_classes") or []
        sched_lines: List[str] = []
        if next_cls:
            sched_lines.append(
                f"Next: {next_cls.get('time', '')} · {next_cls.get('course_code') or next_cls.get('course', '')} ({next_cls.get('room', 'TBD')})"
            )
        for row in today_classes[:4]:
            sched_lines.append(
                f"Today: {row.get('time', '')} · {row.get('course_code') or row.get('course', '')}"
            )
        if not sched_lines and tomorrow_classes:
            sched_lines.extend(
                f"Tomorrow: {row.get('time', '')} · {row.get('course_code') or row.get('course', '')}"
                for row in tomorrow_classes[:3]
            )
        if not sched_lines:
            sched_lines.append("No remaining classes detected for today.")

        important_mails = snap.get("important_mails") or []
        mail_lines: List[str] = []
        for m in important_mails[:4]:
            acct = str(m.get("account_id") or "college").title()
            cat = str(m.get("category") or "mail").upper()
            mail_lines.append(f"[{acct} · {cat}] {str(m.get('subject') or '')[:64]}")
        if not mail_lines:
            mail_lines.append("No urgent academic or personal alerts filtered.")

        exams_quizzes = snap.get("upcoming_exams_quizzes") or []
        quiz_lines = [
            f"{str(x.get('date') or '')[:10] or 'Soon'} · {str(x.get('title') or x.get('course') or '')[:58]}"
            for x in exams_quizzes[:4]
        ] or ["No upcoming quizzes, exams, or seating alerts."]

        deadlines = snap.get("upcoming_deadlines") or []
        pending = default_task_manager.get_pending_tasks()
        reminders = get_reminder_scheduler().list_reminders()
        dl_lines: List[str] = [
            f"Due {str(d.get('due') or d.get('date') or 'Soon')[:14]} · {str(d.get('title') or '')[:54]}"
            for d in deadlines[:3]
        ]
        dl_lines.extend(f"Task: {str(t.title)[:56]}" for t in pending[:2])
        dl_lines.extend(
            f"Reminder {r.scheduled_time.replace('T', ' ')[:16]} · {r.message[:42]}"
            for r in reminders[:2]
        )
        if not dl_lines:
            dl_lines.append("No pending deadlines, tasks, or reminders.")

        att_map = snap.get("attendance") or {}
        att_prov = str(snap.get("attendance_provenance") or "USER_REPORTED")
        att_lines: List[str] = []
        for course, stats in sorted(att_map.items())[:5]:
            tot = int(stats.get("total", 0) or 0)
            att = int(stats.get("attended", 0) or 0)
            pct = f"{round((att / tot) * 100.0, 1)}%" if tot > 0 else "—"
            att_lines.append(f"{course}: {att}/{tot} ({pct})")
        if not att_lines:
            att_lines.append("Sync SAMS / Attendance portal to inspect live percentages.")

        # Laptop, Screen, WhatsApp & Agents snapshot
        win_ctx = self._safe_screen_context()
        active_win = str(win_ctx.get("active_window") or "Desktop Workspace")[:46]
        wa_conn = default_connector_registry.get("whatsapp")
        wa_label, _ = self._fast_whatsapp_connector_info(wa_conn)
        agents_list = get_standing_agent_manager().list_agents()
        active_agents = sum(1 for a in agents_list if a.get("enabled", True))
        agenda = get_calendar_engine().list_agenda(view="day")
        try:
            import psutil
            sys_line = f"CPU {psutil.cpu_percent(interval=None):.0f}% · RAM {psutil.virtual_memory().percent:.0f}% · {active_agents} Standing Agents"
        except Exception:
            sys_line = f"{active_agents} Standing Agents · Charon Voice"

        studio_lines = [
            f"Active Window: {active_win}",
            f"WhatsApp Workflow: {wa_label}",
            f"Calendar Today: {len(agenda)} events",
            sys_line,
        ]

        specs = [
            ("Today && Next Class", f"{len(today_classes)} today", sched_lines, 8, "Open College", lambda: self.switch_section(8)),
            ("Filtered Priority Mails", f"{len(important_mails)} alerts", mail_lines, 8, "Check Mails", self._check_filtered_mails_ui),
            ("Quizzes, Exams && Seating", f"{len(exams_quizzes)} items", quiz_lines, 8, "", None),
            ("Deadlines, Tasks && Reminders", f"{len(deadlines) + len(pending)} active", dl_lines, 5, "", None),
            ("Attendance Snapshot", att_prov, att_lines, 8, "Sync SAMS", self._sync_sams_live_btn),
            ("Screen, WhatsApp && Laptop", "Live", studio_lines, 7, "Analyze Screen", self._analyze_current_screen_action),
        ]

        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(6, 0, 6, 8)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        for idx, (title, badge, lines, dest, act_lbl, act_cb) in enumerate(specs):
            card = self._make_home_bento_card(
                title, badge, lines, dest, action_label=act_lbl, action_cb=act_cb
            )
            grid.addWidget(card, idx // 2, idx % 2)
        self.chat_feed_layout.insertWidget(self.chat_feed_layout.count() - 1, grid_host)

    def _current_chat_wrap_width(self) -> int:
        try:
            avail = self.chat_scroll.viewport().width() - 68
        except Exception:
            avail = 640
        return max(280, min(680, avail if avail > 200 else 640))

    @staticmethod
    def _fit_msg_label(lbl: "_FastChatLabel", max_w: int, *, shrink_to_content: bool = False) -> None:
        max_w = max(48, int(max_w))
        lbl.ensurePolished()
        if shrink_to_content:
            fm = lbl.fontMetrics()
            flags = int(Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextExpandTabs)
            rect = fm.boundingRect(0, 0, max_w, 100000, flags, lbl.text())
            min_w = max(0, lbl.minimumSizeHint().width())
            box_w = max(48, min(max_w, max(rect.width() + 14, min_w + 4)))
            lbl.setMaximumWidth(max_w)
            lbl.setFixedWidth(box_w)
            h = lbl.wrapped_height(box_w)
        else:
            lbl.setMinimumWidth(0)
            lbl.setMaximumWidth(max_w)
            h = lbl.wrapped_height(max_w)
        if h > 0:
            lbl.setFixedHeight(h + 4)

    def _reflow_chat_message_heights(self, *, force: bool = False) -> None:
        wrap_w = self._current_chat_wrap_width()
        if not force and wrap_w == self._last_chat_wrap_width:
            return
        self._last_chat_wrap_width = wrap_w
        self.chat_feed_host.setUpdatesEnabled(False)
        try:
            for lbl in self.chat_feed_host.findChildren(_FastChatLabel, "MsgBodyLbl"):
                is_user = lbl.property("chatBubbleKind") == "user"
                target_w = min(600, wrap_w) if is_user else wrap_w
                self._fit_msg_label(lbl, target_w, shrink_to_content=is_user)
        finally:
            self.chat_feed_host.setUpdatesEnabled(True)

    def _insert_message_widget(self, entry: Dict[str, Any]) -> None:
        role = str(entry.get("role", "JARVIS"))
        text = str(entry.get("text", ""))
        frame_id = entry.get("frame_id")
        citations = entry.get("citations") or []
        idx = max(0, self.chat_feed_layout.count() - 1)
        wrap_w = self._current_chat_wrap_width()
        self._last_chat_wrap_width = wrap_w

        if role == "You":
            row = QHBoxLayout()
            row.addStretch(1)
            bubble = QFrame()
            bubble.setObjectName("UserMsgBubble")
            b_lay = QVBoxLayout(bubble)
            b_lay.setContentsMargins(14, 9, 14, 9)
            lbl = _FastChatLabel(text)
            lbl.setObjectName("MsgBodyLbl")
            lbl.setProperty("chatBubbleKind", "user")
            user_w = min(600, wrap_w)
            lbl.setMaximumWidth(user_w)
            lbl.setWordWrap(True)
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            b_lay.addWidget(lbl)
            row.addWidget(bubble)
            wrap = QWidget()
            wrap.setLayout(row)
            self.chat_feed_layout.insertWidget(idx, wrap)
            self._fit_msg_label(lbl, user_w, shrink_to_content=True)
            return

        card = QWidget()
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(4, 4, 24, 6)
        c_lay.setSpacing(6)

        hdr = QLabel("J.A.R.V.I.S")
        hdr.setObjectName("JarvisMsgSender")
        c_lay.addWidget(hdr)

        fast_body: Optional[_FastChatLabel] = None
        if len(text) <= 1800 and "\n|" not in text:
            is_rich, formatted = _render_compact_chat_markup(text)
            body = _FastChatLabel()
            body.setObjectName("MsgBodyLbl")
            body.setProperty("chatBubbleKind", "jarvis")
            body.setMaximumWidth(wrap_w)
            body.setWordWrap(True)
            if is_rich:
                body.setTextFormat(Qt.TextFormat.RichText)
                body.setOpenExternalLinks(not _rc_isolation.active())
                body.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            else:
                body.setTextFormat(Qt.TextFormat.PlainText)
                body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            body.setText(formatted)
            c_lay.addWidget(body)
            fast_body = body
        else:
            body = QTextBrowser()
            body.setOpenExternalLinks(not _rc_isolation.active())
            body.setFrameShape(QFrame.Shape.NoFrame)
            body.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            body.setStyleSheet(f"background: transparent; color: {PALETTE['text_primary']}; border: none; padding: 0px;")
            body.setMarkdown(text)
            body.document().setTextWidth(560)
            h_doc = int(body.document().size().height()) + 12
            body.setMinimumHeight(min(max(32, h_doc), 320))
            body.setMaximumHeight(min(max(32, h_doc), 320))
            c_lay.addWidget(body)

        if citations:
            cit_lbl = QLabel("Sources: " + " · ".join(str(c) for c in citations[:4]))
            cit_lbl.setObjectName("MutedTag")
            cit_lbl.setWordWrap(True)
            c_lay.addWidget(cit_lbl)

        if frame_id:
            from core.frame_engine import get_frame_engine
            frm = get_frame_engine().get_frame(str(frame_id))
            if frm:
                inline = InlineFrameWidget(
                    frm.to_dict(),
                    on_expand=self.expand_frame,
                    on_side=lambda fid: self._handle_card_action(fid, "SIDE"),
                )
                c_lay.addWidget(inline)

        acts = QHBoxLayout()
        copy_b = QPushButton("Copy")
        copy_b.setObjectName("GhostBtn")
        copy_b.clicked.connect(lambda _=False, t=text: QApplication.clipboard().setText(t))
        acts.addWidget(copy_b)
        if entry.get("prompt"):
            retry_b = QPushButton("Retry")
            retry_b.setObjectName("GhostBtn")
            retry_b.clicked.connect(lambda _=False, p=entry.get("prompt", ""): self._retry_prompt(p))
            acts.addWidget(retry_b)
        acts.addStretch(1)
        c_lay.addLayout(acts)

        self.chat_feed_layout.insertWidget(idx, card)
        if fast_body is not None:
            self._fit_msg_label(fast_body, wrap_w, shrink_to_content=False)

    def _append_chat_turn(
        self,
        role: str,
        text: str,
        *,
        frame_id: Optional[str] = None,
        citations: Optional[List[str]] = None,
        prompt: str = "",
        thread_id: Optional[str] = None,
    ) -> None:
        sessions = self._chat_data.get("sessions", {})
        if thread_id is None:
            if self._current_thread_id == "agent_mail":
                # Unsolicited runtime logs must never masquerade as mail posts.
                self.new_chat_session()
            if self._current_thread_id not in sessions:
                if hasattr(self, "chat_search_input") and self.chat_search_input.text().strip():
                    self.chat_search_input.blockSignals(True)
                    self.chat_search_input.clear()
                    self.chat_search_input.blockSignals(False)
                self.new_chat_session()
            thread_id = self._current_thread_id
        sess = self._chat_data["sessions"].get(thread_id)
        if sess is None:
            return
        entry = {
            "role": role,
            "text": text,
            "frame_id": frame_id,
            "citations": list(citations or []),
            "prompt": prompt,
            "ts": time.time(),
        }
        sess.setdefault("messages", []).append(entry)
        sess["updated_at"] = time.time()
        try:
            b_eng = get_boards_engine()
            if thread_id == self._current_thread_id:
                board = b_eng.get_active_board()
                if board.active_thread_id != thread_id or thread_id not in board.chat_thread_ids:
                    b_eng.attach_chat_thread(board.board_id, thread_id)
        except Exception:
            pass
        self._save_chat_store()
        self._refresh_sessions_list(render=False)
        if self._current_thread_id != thread_id:
            return
        if getattr(self, "_has_welcome_hero", False) or getattr(self, "_force_home_hero", False):
            self._force_home_hero = False
            self._render_current_thread()
        else:
            scrollbar = self.chat_scroll.verticalScrollBar()
            follow_tail = scrollbar.maximum() - scrollbar.value() <= 24
            position = scrollbar.value()
            removed_height = 0
            if self.chat_feed_layout.count() > 80:
                removed = self.chat_feed_layout.takeAt(0).widget()
                removed_height = removed.height() + self.chat_feed_layout.spacing()
                removed.hide()
                removed.deleteLater()
            self._insert_message_widget(entry)
            prev = getattr(self, "_plain_chat_transcript", "")
            line = f"{entry['role']}: {entry['text']}"
            self._plain_chat_transcript = f"{prev}\n{line}" if prev else line
            def restore_scroll():
                if self._current_thread_id == thread_id:
                    if follow_tail:
                        self._scroll_chat_to_bottom()
                    elif removed_height:
                        scrollbar.setValue(max(0, position - removed_height))

            QTimer.singleShot(0, restore_scroll)

    def _retry_prompt(self, prompt_text: str) -> None:
        if prompt_text:
            self.chat_input.setText(prompt_text)
            self.send_chat_command()

    def send_chat_command(self) -> None:
        text = self.chat_input.text().strip()
        if not text:
            return
        q = getattr(self, "_queued_prompts", None)
        if q is None:
            q = []
            self._queued_prompts = q
        if self._worker and self._worker.isRunning():
            q.append(text)
            self.chat_input.clear()
            self._append_chat_turn("You", text)
            self.voice_pill.setToolTip(f"Queued ({len(q)} pending) — waiting for active command.")
            self.write_log(f"SYS: Queued command ({len(q)} pending).")
            return
        self.chat_input.clear()
        if getattr(self, "_force_home_hero", False):
            self._force_home_hero = False
            self.new_chat_session()
        self._append_chat_turn("You", text)
        self._start_chat_prompt(text)

    def _start_chat_prompt(self, text: str) -> None:
        if getattr(self, "_shutting_down", False):
            return
        if getattr(self, "companion", None):
            self.companion.begin(text)
        self.loading_bar.show()
        self._last_prompt = text
        self._active_cmd_task_id = f"cmd_{uuid.uuid4().hex[:8]}"
        try:
            from core.proactive_event_bus import proactive_event_bus
            proactive_event_bus.publish_activity(
                "THINKING_STARTED",
                task_id=self._active_cmd_task_id,
                app_key="agents",
                source="workspace",
                status_text=text[:36],
            )
        except Exception:
            pass
        # Use synchronous fast execution inside tests or offscreen, background worker during interactive desktop
        if QApplication.platformName() == "offscreen":
            from core.command_pipeline import process_user_command
            res = process_user_command(text, source="workspace")
            self._on_command_finished(text, dict(res or {}))
            return
        self._worker = _CommandWorker(text, self._current_thread_id, self)
        self._worker.finished_res.connect(self._on_command_finished)
        self._worker.finished.connect(self._clear_command_worker)
        self._worker.finished.connect(self._worker.deleteLater)
        self._worker.start()

    def _clear_command_worker(self) -> None:
        if self.sender() is self._worker:
            self._worker = None
        q = getattr(self, "_queued_prompts", None)
        if q and not getattr(self, "_shutting_down", False):
            next_text = q.pop(0)
            QTimer.singleShot(0, lambda t=next_text: self._start_chat_prompt(t))

    def _on_command_finished(self, prompt_text: str, res: Dict[str, Any], thread_id: Optional[str] = None) -> None:
        if self._shutting_down:
            return
        if getattr(self, "companion", None):
            self.companion.finish(res)
        self.loading_bar.hide()
        tid = getattr(self, "_active_cmd_task_id", None)
        if tid:
            try:
                from core.proactive_event_bus import proactive_event_bus
                ok = bool(res.get("success", True))
                proactive_event_bus.publish_activity(
                    "TASK_COMPLETED" if ok else "TASK_FAILED",
                    task_id=tid,
                    app_key=str(res.get("action") or "frames"),
                    source="workspace",
                    status_text="Completed" if ok else "Failed",
                )
            except Exception:
                pass
            self._active_cmd_task_id = None
        msg = str(res.get("message") or json.dumps(res, ensure_ascii=False))
        cits = res.get("citations") or []
        self._append_chat_turn("JARVIS", msg, frame_id=res.get("frame_id"), citations=cits, prompt=prompt_text, thread_id=thread_id)
        _ui_act = str(res.get("ui_action") or "")
        if _ui_act == "open_technical_hud":
            self.open_technical_hud(
                mode_id=str(res.get("ui_mode") or "technical"),
                visual_query=str(res.get("visual_query") or ""),
            )
        elif _ui_act == "close_technical_hud":
            self.close_technical_hud()
        fp = getattr(self, "floating_pill", None)
        status_str = str(res.get("status") or "").upper()
        if res.get("requires_confirmation") and status_str == "CONFIRMATION_REQUIRED":
            recipient = str(res.get("recipient") or "").strip()
            act = str(res.get("action") or "")
            is_video = "video" in act.lower()
            is_call = "call" in act.lower()
            if is_call and recipient:
                c_title = f"Place {'video' if is_video else 'voice'} call?"
                c_detail = f"WhatsApp Desktop • {recipient}\nVerify recipient before placing the call."
                c_label = "Call Now"
            else:
                c_title = "Confirm action"
                c_detail = msg
                c_label = "Confirm"
            if fp is not None and not sip.isdeleted(fp):
                def _dispatch_confirm_reply(reply_txt: str, tid_ref=thread_id) -> None:
                    self.chat_input.setText(reply_txt)
                    if tid_ref:
                        self._current_thread_id = tid_ref
                    self.send_chat_command()
                fp.set_state(
                    "confirmation",
                    title=c_title,
                    detail=c_detail,
                    target_app="WhatsApp" if is_call else "",
                    confirm_label=c_label,
                    on_confirm=lambda _v: _dispatch_confirm_reply("yes"),
                    on_cancel=lambda: _dispatch_confirm_reply("no"),
                )
            self._push_notification("Confirmation required", msg[:70])
        elif status_str == "CANCELLED":
            if fp is not None and not sip.isdeleted(fp):
                fp.set_state("cancelled", title="Cancelled", detail=msg[:120])
            self._push_notification("Action cancelled", msg[:70])
        elif res.get("success") is True:
            if fp is not None and not sip.isdeleted(fp) and fp.current_state().value in ("executing", "searching", "thinking"):
                fp.set_state("completed", title="Completed", detail=msg[:100])
            self._push_notification("Command completed", msg[:70])
        else:
            if fp is not None and not sip.isdeleted(fp) and fp.current_state().value in ("executing", "searching", "thinking"):
                fp.set_state("error", title="Action failed", detail=msg[:140])
            self._push_notification("Action incomplete", msg[:70])
        self.refresh_frames()
        self.refresh_outbox()

    def _attach_document_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Attach PDF, PPTX, DOCX, or Text File",
            str(Path.home()),
            "Documents (*.pdf *.pptx *.docx *.txt *.md)",
        )
        if not path:
            return
        from core.documents_engine import get_documents_engine
        try:
            res = get_documents_engine().open_file_in_frame(path)
            fid = (res.get("frame") or {}).get("frame_id")
            self._append_chat_turn("JARVIS", f"Opened `{Path(path).name}` into interactive frame.", frame_id=fid)
            self.refresh_frames()
            if fid:
                self.expand_frame(fid)
        except Exception as exc:
            QMessageBox.warning(self, "Attachment Error", str(exc))

    def _trigger_voice_turn(self) -> None:
        if self.muted:
            msg = "Mic muted — click the microphone icon to unmute."
            self.voice_pill.setToolTip(msg)
            fp = getattr(self, "floating_pill", None)
            if fp is not None and not sip.isdeleted(fp):
                fp.set_muted(True)
                fp.set_state("muted", title="Mic muted")
            self.write_log(f"SYS: {msg}")
            return
        if self.on_voice_wake is None:
            fp = getattr(self, "floating_pill", None)
            if fp is not None and not sip.isdeleted(fp):
                fp.set_state("ready", title="Voice starting...")
            self.write_log("SYS: Voice is still starting.")
            return
        fp = getattr(self, "floating_pill", None)
        if fp is not None and not sip.isdeleted(fp):
            fp.set_state("listening", title="Listening...")
        self.on_voice_wake()

    # ═══════════════════════════════════════════════════════════════════════════
    # FRAME LIFECYCLE, EXPANDED VIEW & CARDS (ZONES C & D)
    # ═══════════════════════════════════════════════════════════════════════════
    def refresh_all_lightweight(self) -> None:
        self.refresh_frames()
        self.refresh_outbox()
        self.refresh_agents_sidebar()
        # Non-visible sections (Calendar, College, Tasks, Documents, Stock) refresh lazily in switch_section()

    def refresh_frames(self) -> None:
        from core.frame_engine import get_frame_engine
        fe = get_frame_engine()
        all_frames = fe.list_frames(include_archived=False)
        sig = tuple(
            (
                str(f.get("frame_id", "")),
                float(f.get("updated_at") or 0.0),
                str(f.get("lifecycle_state", "")),
                bool(f.get("pinned", False)),
                str(f.get("source_provenance", "")),
            )
            for f in all_frames
        )
        if getattr(self, "_frames_render_sig", None) == sig:
            return
        self._frames_render_sig = sig

        visible = [f for f in all_frames if f.get("lifecycle_state") != "MINIMIZED"]
        minimized = [f for f in all_frames if f.get("lifecycle_state") == "MINIMIZED"]

        self.cards_host.setUpdatesEnabled(False)
        try:
            self._clear_layout_widgets(self.cards_layout, keep_tail=1)

            for f in visible[:10]:
                card = FrameCardWidget(
                    f,
                    on_expand=self.expand_frame,
                    on_action=self._handle_card_action,
                )
                self.cards_layout.insertWidget(self.cards_layout.count() - 1, card)
        finally:
            self.cards_host.setUpdatesEnabled(True)

        self.minimized_strip_btn.setText(f"Restore Minimized ({len(minimized)})")
        if hasattr(self, "frames_gallery_list"):
            self.frames_gallery_list.setUpdatesEnabled(False)
            try:
                self.frames_gallery_list.clear()
                for f in all_frames:
                    li = QListWidgetItem(f"{_frame_icon_glyph(f['frame_type'])}  {f['title']}  [{f['frame_type']} · {f['lifecycle_state']} · {f['source_provenance']}]")
                    li.setData(Qt.ItemDataRole.UserRole, f["frame_id"])
                    self.frames_gallery_list.addItem(li)
            finally:
                self.frames_gallery_list.setUpdatesEnabled(True)

    def _handle_card_action(self, frame_id: str, action: str) -> None:
        from core.frame_engine import get_frame_engine
        fe = get_frame_engine()
        f = fe.get_frame(frame_id)
        if not f:
            return
        if action in ("EXPAND", "EXPANDED"):
            fe.transition(frame_id, "EXPANDED")
            self.expand_frame(frame_id)
            self.refresh_frames()
            return
        if action == "PIN_TOGGLE":
            fe.unpin(frame_id) if f.pinned else fe.transition(frame_id, "PINNED")
        elif action == "REFRESH":
            if QApplication.platformName() != "offscreen":
                from college_ui import CollegeOperation
                if self._safe_job_running("_frame_refresh_job"):
                    return
                op = CollegeOperation(lambda: fe.refresh_frame(frame_id), self)
                self._frame_refresh_job = op

                def _done_ref(_res, _op=op):
                    if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                        return
                    self._frames_render_sig = None
                    self.refresh_frames()
                    if self.center_stack.currentIndex() == 14 and self._selected_frame_id == frame_id:
                        self.expand_frame(frame_id)

                op.completed.connect(_done_ref)
                op.finished.connect(lambda _op=op: self._clear_job_ref("_frame_refresh_job", _op))
                op.finished.connect(op.deleteLater)
                op.start()
                return
            fe.refresh_frame(frame_id)
        else:
            fe.transition(frame_id, action)
        self.refresh_frames()
        if self.center_stack.currentIndex() == 14 and self._selected_frame_id == frame_id:
            self.expand_frame(frame_id)

    def expand_frame(self, frame_id: str) -> None:
        import html as _html
        import os as _os
        from core.frame_engine import get_frame_engine
        f = get_frame_engine().get_frame(frame_id)
        if not f:
            return
        self._selected_frame_id = frame_id
        d = f.to_dict()
        self.exp_title_lbl.setText(f"{_frame_icon_glyph(d['frame_type'])}  {d['title']}")
        self.exp_prov_lbl.setText(str(d.get("source_provenance") or "USER_REPORTED"))

        self._set_rail_active(1)

        prov = str(d.get("source_provenance") or "")
        payload = d.get("payload") or {}
        url = str(payload.get("url") or "").strip() if isinstance(payload, dict) else ""
        self._exp_current_url = url if url.startswith(("http://", "https://")) else ""
        self.exp_open_url_btn.setVisible(bool(self._exp_current_url))

        # Live inline QWebEngineView when running interactively on a web URL
        if (
            self._exp_current_url
            and str(d.get("frame_type")) == "web_page"
            and _os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen"
        ):
            try:
                if getattr(self, "_exp_web_view", None) is None:
                    from PyQt6.QtWebEngineWidgets import QWebEngineView
                    wv = QWebEngineView(self.exp_web_host)
                    # Isolate Chromium compositor surface in its own native child HWND
                    # so Qt backing store does not share GL/D3D11 contexts with web panels.
                    wv.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
                    wv.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors, True)
                    self._exp_web_view = wv
                    self.exp_web_layout.addWidget(wv)
                self._exp_web_view.setUrl(QUrl(self._exp_current_url))
                self.exp_view_stack.setCurrentIndex(1)
                self.center_stack.setCurrentIndex(14)
                return
            except Exception:
                pass

        self.exp_view_stack.setCurrentIndex(0)
        if prov in ("AUTHORIZATION_REQUIRED", "CONFIGURATION_REQUIRED", "UNAVAILABLE") and not payload:
            html_view = (
                f"<h3 style='color:{PALETTE['text_primary']};'>Account Authorization Required</h3>"
                f"<p style='color:{PALETTE['text_secondary']};'>Connect your account under <b>Connections</b> to populate live data for <b>{_html.escape(str(d['title']))}</b>. "
                "J.A.R.V.I.S never fabricates live account records.</p>"
            )
        elif isinstance(payload, dict) and isinstance(payload.get("messages"), list):
            msgs = payload.get("messages", [])
            rows_m = []
            for m in msgs[:40]:
                if not isinstance(m, dict):
                    continue
                rows_m.append(
                    f"<div style='background:{PALETTE['secondary_bg']}; border:1px solid {PALETTE['border']}; border-radius:8px; padding:10px 12px; margin-bottom:8px;'>"
                    f"<div style='font-weight:600; color:{PALETTE['text_primary']};'>{_html.escape(str(m.get('subject') or '(No Subject)'))}</div>"
                    f"<div style='font-size:8.5pt; color:{PALETTE['text_secondary']}; margin-top:2px;'>From: {_html.escape(str(m.get('sender') or 'unknown'))} · Account: {_html.escape(str(m.get('account_email') or m.get('account_id') or ''))}</div>"
                    f"<div style='color:{PALETTE['text_primary']}; margin-top:4px;'>{_html.escape(str(m.get('snippet') or m.get('body') or '')[:240])}</div>"
                    "</div>"
                )
            acct_banner = (
                f"<div style='background:{PALETTE['selected_bg']}; border:1px solid {PALETTE['border']}; border-radius:8px; padding:10px 12px; margin-bottom:10px;'>"
                f"<b>Account:</b> {_html.escape(str(payload.get('account_email') or payload.get('account_id') or ''))} · "
                f"<b>Status:</b> {_html.escape(str(payload.get('account_status') or prov))} · "
                f"<b>Messages:</b> {len(msgs)}</div>"
            )
            html_view = acct_banner + ("".join(rows_m) if rows_m else f"<p style='color:{PALETTE['text_secondary']};'>No synced inbox messages for this account yet. Click Sync Selected after authorizing Gmail.</p>")
        elif isinstance(payload, dict) and isinstance(payload.get("columns"), list) and isinstance(payload.get("rows"), list):
            cols = [str(c) for c in payload.get("columns", [])]
            ths = "".join(f"<th style='text-align:left;padding:8px;border-bottom:1px solid {PALETTE['border']};background:{PALETTE['secondary_bg']};'>{_html.escape(c)}</th>" for c in cols)
            trs = []
            for row in payload.get("rows", [])[:150]:
                if isinstance(row, dict):
                    tds = "".join(f"<td style='padding:7px 8px;border-bottom:1px solid {PALETTE['divider']};'>{_html.escape(str(row.get(c, '')))}</td>" for c in cols)
                    trs.append(f"<tr>{tds}</tr>")
            html_view = (
                f"<p style='color:{PALETTE['text_secondary']};'><b>Datasheet</b> · {len(payload.get('rows', []))} rows · {len(cols)} columns</p>"
                f"<table style='width:100%;border-collapse:collapse;border:1px solid {PALETTE['border']};'>"
                f"<thead><tr>{ths}</tr></thead><tbody>{''.join(trs)}</tbody></table>"
            )
        else:
            rows_html = []
            if self._exp_current_url:
                safe_u = _html.escape(self._exp_current_url)
                rows_html.append(
                    f"<div style='background:{PALETTE['selected_bg']}; border:1px solid {PALETTE['border']}; border-radius:8px; padding:10px 12px; margin-bottom:10px;'>"
                    f"<b>Live URL:</b> <a href='{safe_u}'>{safe_u}</a></div>"
                )
            if isinstance(payload, dict):
                for k, v in payload.items():
                    v_str = json.dumps(v, ensure_ascii=False, indent=2) if isinstance(v, (dict, list)) else str(v)
                    rows_html.append(
                        f"<div style='background:{PALETTE['secondary_bg']}; border:1px solid {PALETTE['border']}; border-radius:8px; padding:10px 12px; margin-bottom:8px;'>"
                        f"<div style='font-size:9pt; color:{PALETTE['text_secondary']}; font-weight:600;'>{_html.escape(str(k).replace('_', ' ').title())}</div>"
                        f"<div style='color:{PALETTE['text_primary']}; margin-top:3px; white-space:pre-wrap;'>{_html.escape(v_str)}</div>"
                        "</div>"
                    )
            html_view = (
                f"<p style='color:{PALETTE['text_secondary']};'><b>Type:</b> {_html.escape(str(d['frame_type']))} · <b>State:</b> {_html.escape(str(d['lifecycle_state']))} · "
                f"<b>Last refreshed:</b> {_age_label(float(d.get('last_refreshed_at') or 0))}</p>"
                + ("".join(rows_html) if rows_html else f"<p style='color:{PALETTE['text_secondary']};'>No structured payload details.</p>")
            )
        self.exp_body.setHtml(html_view)
        self.center_stack.setCurrentIndex(14)

    def _open_expanded_frame_external(self) -> None:
        url = getattr(self, "_exp_current_url", "")
        if not url:
            return
        try:
            from actions.chrome_profile import launch_chrome_with_selected_profile
            launch_chrome_with_selected_profile([url])
        except Exception:
            import webbrowser
            webbrowser.open(url)

    def _frame_action_from_expanded(self, act: str) -> None:
        if self._selected_frame_id:
            self._handle_card_action(self._selected_frame_id, act)
            if act == "ARCHIVED":
                self.switch_section(0)

    def _restore_minimized_menu(self) -> None:
        from core.frame_engine import get_frame_engine
        fe = get_frame_engine()
        minimized = [f for f in fe.list_frames(include_archived=False) if f.get("lifecycle_state") == "MINIMIZED"]
        if not minimized:
            return
        for f in minimized:
            fe.transition(f["frame_id"], "RESTORED")
        self.refresh_frames()

    def _create_frame_dialog(self) -> None:
        from core.frame_engine import FrameType, get_frame_engine
        types_list = [t.value for t in FrameType]
        chosen, ok = QInputDialog.getItem(self, "Create Interactive Frame", "Frame type:", types_list, 0, False)
        if not ok or not chosen:
            return
        title, ok2 = QInputDialog.getText(self, "Frame Title", "Title:", text=chosen.replace("_", " ").title())
        if ok2 and title.strip():
            f = get_frame_engine().create_frame(chosen, title.strip(), source_provenance="USER_REPORTED")
            get_boards_engine().attach_frame(get_boards_engine().get_active_board().board_id, f.frame_id)
            self.refresh_frames()
            self.expand_frame(f.frame_id)

    # ═══════════════════════════════════════════════════════════════════════════
    # DOMAIN PAGES BACKEND BINDINGS
    # ═══════════════════════════════════════════════════════════════════════════
    def _invalidate_google_cache(self) -> None:
        self._cached_google_details = None

    @staticmethod
    def _fetch_google_details_snapshot() -> tuple[Dict[str, Any], Dict[str, Any], str, float]:
        from core.connectors import default_connector_registry
        g = default_connector_registry.get("google")
        o = default_connector_registry.get("microsoft_outlook")
        p_det = g.get_account_detail("personal") if g else {}
        c_det = g.get_account_detail("college") if g else {}
        o_st = o.get_status().value if o else "UNCONFIGURED"
        return p_det, c_det, o_st, time.monotonic()

    def _get_google_details_fast(self, *, force_refresh: bool = False) -> tuple[Dict[str, Any], Dict[str, Any], str]:
        cached = self._cached_google_details
        if (
            not force_refresh
            and QApplication.platformName() != "offscreen"
            and cached is not None
            and (time.monotonic() - cached[3]) < 60.0
        ):
            return cached[0], cached[1], cached[2]
        snap = self._fetch_google_details_snapshot()
        self._cached_google_details = snap
        return snap[0], snap[1], snap[2]

    def _refresh_mail_ui(self) -> None:
        from core.mail_intelligence import get_mail_engine
        acc = str(self.mail_account_combo.currentData() or "all") if hasattr(self, "mail_account_combo") else "all"
        cached = self._cached_google_details
        from core.user_storage import default_college_email, default_personal_email
        _p_fb = default_personal_email() or "Not configured"
        _c_fb = default_college_email() or "Not configured"
        if QApplication.platformName() != "offscreen" and (cached is None or (time.monotonic() - cached[3]) >= 60.0):
            # Show non-blocking cached/placeholder banner immediately; hydrate Google details off GUI thread if cold
            if cached is not None:
                p_det, c_det, o_st, _ = cached
                self.mail_auth_banner.setText(
                    f"Personal ({p_det.get('email') or _p_fb}): {p_det.get('status', 'UNCONFIGURED')}  ·  "
                    f"College ({c_det.get('email') or _c_fb}): {c_det.get('status', 'UNCONFIGURED')}  ·  "
                    f"Outlook: {o_st}"
                )
            else:
                self.mail_auth_banner.setText(f"Personal ({_p_fb}): Checking...  ·  College ({_c_fb}): Checking...  ·  Outlook: Checking...")
            if not (getattr(self, "_mail_banner_job", None) and self._mail_banner_job.isRunning()):
                from college_ui import CollegeOperation
                self._mail_banner_job = CollegeOperation(WorkspaceWindow._fetch_google_details_snapshot, self)

                def _done_banner(res):
                    vals = res.get("data") if isinstance(res, dict) else None
                    if isinstance(vals, tuple) and len(vals) == 4:
                        pd, cd, os_v, ts = vals
                        self._cached_google_details = (pd, cd, os_v, float(ts))
                        self.mail_auth_banner.setText(
                            f"Personal ({pd.get('email') or _p_fb}): {pd.get('status', 'UNCONFIGURED')}  ·  "
                            f"College ({cd.get('email') or _c_fb}): {cd.get('status', 'UNCONFIGURED')}  ·  "
                            f"Outlook: {os_v}"
                        )

                self._mail_banner_job.completed.connect(_done_banner)
                self._mail_banner_job.start()
        else:
            p_det, c_det, o_st = self._get_google_details_fast(force_refresh=(QApplication.platformName() == "offscreen"))
            self.mail_auth_banner.setText(
                f"Personal ({p_det.get('email') or _p_fb}): {p_det.get('status', 'UNCONFIGURED')}  ·  "
                f"College ({c_det.get('email') or _c_fb}): {c_det.get('status', 'UNCONFIGURED')}  ·  "
                f"Outlook: {o_st}"
            )
        self._render_mail_list(get_mail_engine().list_folder("inbox", account_id=None if acc == "all" else acc))

    def _sync_mail_action(self) -> None:
        from core.mail_intelligence import get_mail_engine
        acc = str(self.mail_account_combo.currentData() or "all") if hasattr(self, "mail_account_combo") else "all"
        acct_arg = None if acc == "all" else acc
        if QApplication.platformName() == "offscreen":
            rep = get_mail_engine().sync_live_accounts(account_filter=acct_arg)
            self._invalidate_google_cache()
            self._refresh_mail_ui()
            self.refresh_accounts(force_refresh=True)
            self._push_notification(
                "Mail Sync",
                f"Personal={rep.get('personal', rep.get('personal_gmail'))} · College={rep.get('college', rep.get('gmail'))} · Synced={rep.get('synced')}",
            )
            return
        from college_ui import CollegeOperation
        if getattr(self, "_mail_sync_btn_job", None) and self._mail_sync_btn_job.isRunning():
            return
        self.mail_auth_banner.setText("Syncing live Gmail / Outlook accounts in background...")
        self.loading_bar.show()
        self._mail_sync_btn_job = CollegeOperation(
            lambda: get_mail_engine().sync_live_accounts(account_filter=acct_arg),
            self,
        )

        def _done(result):
            self.loading_bar.hide()
            rep = result.get("data") if isinstance(result, dict) and isinstance(result.get("data"), dict) else {}
            self._invalidate_google_cache()
            self._refresh_mail_ui()
            self.refresh_accounts(force_refresh=True)
            self._push_notification(
                "Mail Sync",
                f"Personal={rep.get('personal', rep.get('personal_gmail'))} · College={rep.get('college', rep.get('gmail'))} · Synced={rep.get('synced')}",
            )

        self._mail_sync_btn_job.completed.connect(_done)
        self._mail_sync_btn_job.start()

    def open_inbox_frame(self, account_id: str = "personal") -> str:
        from core.connectors import default_connector_registry
        from core.frame_engine import FrameType, get_frame_engine
        from core.mail_intelligence import get_mail_engine

        acct = "college" if str(account_id).lower() == "college" else "personal"
        g = default_connector_registry.get("google")
        det = g.get_account_detail(acct) if g else {"email": "", "status": "UNCONFIGURED"}
        msgs = get_mail_engine().list_folder("inbox", account_id=acct, limit=30)
        from core.user_storage import default_college_email, default_personal_email
        email_addr = det.get("email") or (default_college_email() if acct == "college" else default_personal_email()) or "Not configured"
        st = str(det.get("status") or "AUTHORIZATION_REQUIRED")
        gmail_st = str((det.get("services") or {}).get("Gmail") or st)
        prov = "OFFICIAL_VERIFIED" if gmail_st in ("READ_VERIFIED", "AUTHORIZATION_SAVED") and msgs else gmail_st
        fid = f"frm_mail_{acct}"
        title = f"{'College' if acct == 'college' else 'Personal'} Inbox ({email_addr})"
        frame = get_frame_engine().create_frame(
            FrameType.MAIL_INBOX.value,
            title=title,
            subtitle=f"{acct.title()} Gmail · Status: {gmail_st}",
            payload={
                "account_id": acct,
                "account_email": email_addr,
                "account_status": gmail_st,
                "messages": msgs,
            },
            source_provenance=prov,
            context_actions=["refresh", "pin", "expand"],
            frame_id=fid,
        )
        get_boards_engine().attach_frame(get_boards_engine().get_active_board().board_id, frame.frame_id)
        self.refresh_frames()
        self.expand_frame(frame.frame_id)
        return frame.frame_id

    def _show_unanswered_mail(self) -> None:
        from core.mail_intelligence import get_mail_engine
        acc = str(self.mail_account_combo.currentData() or "all") if hasattr(self, "mail_account_combo") else "all"
        rows = get_mail_engine().detect_unanswered()
        if acc != "all":
            rows = [m for m in rows if (m.get("account_id") or "") == acc]
        self._render_mail_list(rows)

    def _render_mail_list(self, items: list) -> None:
        self.mail_list.setUpdatesEnabled(False)
        try:
            self.mail_list.clear()
            if not items:
                self.mail_list.addItem("No synced emails for this account yet — authorize Personal or College Google under Connections.")
                return
            for m in items[:120]:
                acct = m.get("account_id") or m.get("provider", "mail")
                li = QListWidgetItem(f"[{acct}] {m.get('sender', '')} — {m.get('subject', '')}")
                li.setData(Qt.ItemDataRole.UserRole, m)
                self.mail_list.addItem(li)
        finally:
            self.mail_list.setUpdatesEnabled(True)

    def _on_mail_selected(self, cur: Optional[QListWidgetItem], _prev=None) -> None:
        if not cur:
            return
        m = cur.data(Qt.ItemDataRole.UserRole)
        if isinstance(m, dict):
            self.reply_to.setText(str(m.get("sender") or ""))
            subj = str(m.get("subject") or "")
            self.reply_subj.setText(subj if subj.lower().startswith("re:") else f"Re: {subj}")
            from core.mail_intelligence import get_mail_engine
            summ = get_mail_engine().summarize_thread(str(m.get("thread_id") or ""))
            self.mail_summary_lbl.setText(summ.get("summary") or m.get("snippet") or "")

    def _extract_tasks_from_selected_mail(self) -> None:
        cur = self.mail_list.currentItem()
        m = cur.data(Qt.ItemDataRole.UserRole) if cur else None
        if not isinstance(m, dict):
            return
        from core.mail_intelligence import get_mail_engine
        res = get_mail_engine().extract_deadlines_and_tasks(str(m.get("msg_id") or ""))
        self.mail_summary_lbl.setText(json.dumps(res, ensure_ascii=False))

    def _stage_reply_in_outbox(self) -> None:
        rec = self.reply_to.text().strip()
        subj = self.reply_subj.text().strip()
        body = self.reply_body.toPlainText().strip()
        if not rec or not body:
            return
        from core.mail_intelligence import get_mail_engine
        res = get_mail_engine().create_reply_draft(recipient=rec, subject=subj or "Follow-up", body=body)
        self.reply_body.clear()
        self.refresh_outbox()
        self.outbox_status.setText(res.get("message", "Draft staged in Outbox."))
        self.switch_section(12)

    def refresh_calendar(self, view: str = "week") -> None:
        from core.calendar_engine import get_calendar_engine
        self._cal_view = view
        acc = str(self.cal_account_combo.currentData() or "all") if hasattr(self, "cal_account_combo") else "all"
        events = get_calendar_engine().list_agenda(view=view, account_id=None if acc == "all" else acc)
        self.calendar_table.setUpdatesEnabled(False)
        try:
            self.calendar_table.setRowCount(0)
            for ev in events:
                r = self.calendar_table.rowCount()
                self.calendar_table.insertRow(r)
                self.calendar_table.setItem(r, 0, QTableWidgetItem(str(ev.get("start_iso", ""))))
                self.calendar_table.setItem(r, 1, QTableWidgetItem(str(ev.get("end_iso", ""))))
                self.calendar_table.setItem(r, 2, QTableWidgetItem(str(ev.get("title", ""))))
                self.calendar_table.setItem(r, 3, QTableWidgetItem(f"{ev.get('location', '')} ({ev.get('provenance', '')})"))
                self.calendar_table.setItem(r, 4, QTableWidgetItem(str(ev.get("account_email") or ev.get("account_id") or "local")))
        finally:
            self.calendar_table.setUpdatesEnabled(True)
        if hasattr(self, "cal_reconnect_banner"):
            try:
                p_det, _, _ = self._get_google_details_fast(force_refresh=False)
                p_svcs = p_det.get("services") or {}
                cal_st = str(p_svcs.get("Calendar") or "")
                if cal_st in ("RECONNECT_ACCOUNT_REQUIRED", "AUTHORIZATION_REQUIRED", "OAUTH_INVALID_SCOPE"):
                    extra = " Tick the Calendar permission box on Google's sign-in screen." if cal_st == "OAUTH_INVALID_SCOPE" else ""
                    self.cal_reconnect_lbl.setText(
                        f"Personal Calendar ({p_det.get('email') or 'Not configured'}) reports {cal_st}.{extra} "
                        "Reconnect via Google OAuth to restore Calendar reads (Gmail and College remain untouched)."
                    )
                    self.cal_reconnect_banner.show()
                else:
                    self.cal_reconnect_banner.hide()
            except Exception:
                self.cal_reconnect_banner.hide()

    def _sync_calendar_action(self) -> None:
        from core.calendar_engine import get_calendar_engine
        acc = str(self.cal_account_combo.currentData() or "all") if hasattr(self, "cal_account_combo") else "all"
        flt = "all" if acc == "local" else acc
        if QApplication.platformName() == "offscreen":
            rep = get_calendar_engine().sync_google_calendars(account_filter=flt)
            self.refresh_calendar(getattr(self, "_cal_view", "week"))
            self._push_notification(
                "Calendar Sync",
                f"Personal={rep.get('personal')} · College={rep.get('college')} · Synced={rep.get('synced')}",
            )
            return
        from college_ui import CollegeOperation
        if getattr(self, "_cal_sync_job", None) and self._cal_sync_job.isRunning():
            return
        self.loading_bar.show()
        self._cal_sync_job = CollegeOperation(
            lambda: get_calendar_engine().sync_google_calendars(account_filter=flt),
            self,
        )

        def _done(result):
            self.loading_bar.hide()
            rep = result.get("data") if isinstance(result, dict) and isinstance(result.get("data"), dict) else {}
            self.refresh_calendar(getattr(self, "_cal_view", "week"))
            self._push_notification(
                "Calendar Sync",
                f"Personal={rep.get('personal')} · College={rep.get('college')} · Synced={rep.get('synced')}",
            )

        self._cal_sync_job.completed.connect(_done)
        self._cal_sync_job.start()

    def _add_calendar_event_dialog(self) -> None:
        title, ok = QInputDialog.getText(self, "Add Calendar Event", "Event title:")
        if ok and title.strip():
            from core.calendar_engine import get_calendar_engine
            day_str = datetime.now().strftime("%Y-%m-%d")
            get_calendar_engine().add_local_event(
                title=title.strip(),
                start_iso=f"{day_str}T16:00",
                end_iso=f"{day_str}T17:00",
            )
            self.refresh_calendar("week")

    def _import_ics_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import ICS File", str(Path.home()), "Calendar (*.ics)")
        if path:
            from core.calendar_engine import get_calendar_engine
            res = get_calendar_engine().import_ics(Path(path).read_text(encoding="utf-8", errors="replace"))
            self._push_notification("Calendar ICS", f"Imported {res.get('imported_count', 0)} events (IMPORTED_UNVERIFIED)")
            self.refresh_calendar("month")

    def refresh_tasks_ui(self) -> None:
        self.tasks_list.clear()
        try:
            from agent.task_manager import default_task_manager
            for t in default_task_manager.get_pending_tasks():
                d = t.to_dict() if hasattr(t, "to_dict") else {"id": getattr(t, "id", ""), "title": str(t)}
                li = QListWidgetItem(f"☐  {d.get('title', 'Task')}  [Priority: {d.get('priority', 'MEDIUM')}]")
                li.setData(Qt.ItemDataRole.UserRole, d.get("id"))
                self.tasks_list.addItem(li)
        except Exception:
            pass
        try:
            from actions.college_mode import load_college_config
            for a in load_college_config().get("assignments", []):
                li = QListWidgetItem(f"[{a.get('course', '')}] {a.get('title', '')} · Due: {a.get('due_date', '')} ({a.get('status', 'Pending')})")
                self.tasks_list.addItem(li)
        except Exception:
            pass

    def _add_task_dialog(self) -> None:
        title, ok = QInputDialog.getText(self, "New Task", "Task title:")
        if ok and title.strip():
            from agent.task_manager import default_task_manager
            default_task_manager.add_task(title=title.strip())
            self.refresh_tasks_ui()

    def _complete_selected_task(self) -> None:
        cur = self.tasks_list.currentItem()
        tid = cur.data(Qt.ItemDataRole.UserRole) if cur else None
        if tid:
            from agent.task_manager import default_task_manager
            if hasattr(default_task_manager, "mark_completed"):
                default_task_manager.mark_completed(tid)
            elif hasattr(default_task_manager, "complete_task"):
                default_task_manager.complete_task(tid)
            self.refresh_tasks_ui()

    def refresh_documents_ui(self) -> None:
        from core.documents_engine import get_documents_engine
        mode = str(self.docs_mode_combo.currentData() or "docs") if hasattr(self, "docs_mode_combo") else "docs"
        self.docs_list.clear()
        if mode == "sheets":
            sheets = list(get_documents_engine()._load_sheets().values())
            if not sheets:
                self.docs_list.addItem("No datasheets yet — click + Datasheet to create one.")
                return
            for s in sheets:
                li = QListWidgetItem(f"[Sheet] {s.get('title', 'Untitled')} ({len(s.get('rows', []))} rows)")
                li.setData(Qt.ItemDataRole.UserRole, {"_kind": "sheet", **s})
                self.docs_list.addItem(li)
            return
        if mode in ("drive_personal", "drive_college"):
            acc = "personal" if mode == "drive_personal" else "college"
            from core.connectors import default_connector_registry
            g = default_connector_registry.get("google")

            def _apply_drive_res(res: Dict[str, Any]) -> None:
                if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                    return
                cur_mode = str(self.docs_mode_combo.currentData() or "docs") if hasattr(self, "docs_mode_combo") else "docs"
                if cur_mode != mode:
                    return
                self.docs_list.clear()
                if not res.get("success"):
                    self.docs_title.setText(f"{acc.title()} Google Drive ({res.get('status')})")
                    msg = res.get("message") or "Authorize this account under Connections to browse read-only Google Drive files."
                    act = res.get("next_action") or ""
                    self.docs_editor.setPlainText(
                        f"Account: {acc.title()} Google\nStatus: {res.get('status')}\n\n{msg}" + (f"\nNext step: {act}" if act else "")
                    )
                    return
                for f in res.get("files", []):
                    li = QListWidgetItem(f"[{acc.title()} Drive] {f.get('name', 'File')} ({f.get('mimeType', '')})")
                    li.setData(Qt.ItemDataRole.UserRole, {"_kind": "drive", "account_id": acc, **f})
                    self.docs_list.addItem(li)
                if not res.get("files"):
                    self.docs_list.addItem(f"No matching files in {acc.title()} Drive.")

            if QApplication.platformName() == "offscreen" or g is None:
                res = g.list_drive_files(account_id=acc) if g else {"success": False, "status": "UNAVAILABLE", "files": []}
                _apply_drive_res(res)
                return

            self.docs_list.addItem(f"Loading {acc.title()} Google Drive files in background...")
            if self._safe_job_running("_docs_drive_job"):
                return
            from college_ui import CollegeOperation
            op = CollegeOperation(lambda: g.list_drive_files(account_id=acc), self)
            self._docs_drive_job = op

            def _done_drive(out):
                data = out.get("data") if isinstance(out, dict) and isinstance(out.get("data"), dict) else {
                    "success": False,
                    "status": "ERROR",
                    "message": str(out.get("error") or "Drive load failed.") if isinstance(out, dict) else "Drive load failed.",
                    "files": [],
                }
                _apply_drive_res(data)

            op.completed.connect(_done_drive)
            op.finished.connect(lambda _op=op: self._clear_job_ref("_docs_drive_job", _op))
            op.finished.connect(op.deleteLater)
            op.start()
            return
        for d in get_documents_engine().list_documents():
            li = QListWidgetItem(f"{d['title']} (v{d['version']})")
            li.setData(Qt.ItemDataRole.UserRole, {"_kind": "doc", **d})
            self.docs_list.addItem(li)

    def _on_doc_selected(self, cur: Optional[QListWidgetItem], _prev=None) -> None:
        d = cur.data(Qt.ItemDataRole.UserRole) if cur else None
        if not isinstance(d, dict):
            return
        kind = d.get("_kind", "doc")
        if kind == "sheet":
            self._active_sheet_id = d.get("sheet_id")
            self._active_doc_id = None
            cols = d.get("columns", [])
            rows = d.get("rows", [])
            lines = [" | ".join(cols), "-" * max(12, len(" | ".join(cols)))]
            for r in rows:
                lines.append(" | ".join(str(r.get(c, "")) for c in cols))
            self.docs_title.setText(str(d.get("title", "Datasheet")))
            self.docs_editor.setPlainText("\n".join(lines))
        elif kind == "drive":
            self._active_doc_id = None
            self._active_sheet_id = None
            self.docs_title.setText(str(d.get("name", "Drive File")))
            self.docs_editor.setPlainText(json.dumps(d, indent=2, ensure_ascii=False))
        else:
            self._active_doc_id = d["doc_id"]
            self._active_sheet_id = None
            self.docs_title.setText(d["title"])
            self.docs_editor.setPlainText(d["content"])

    def _new_datasheet_dialog(self) -> None:
        title, ok = QInputDialog.getText(self, "New Datasheet", "Datasheet title:", text="Tracker")
        if not ok or not title.strip():
            return
        cols_raw, ok2 = QInputDialog.getText(self, "Columns", "Comma-separated column names:", text="Item, Status, Owner, Due")
        if not ok2:
            return
        cols = [c.strip() for c in cols_raw.split(",") if c.strip()] or ["Item", "Notes"]
        from core.documents_engine import get_documents_engine
        from core.frame_engine import FrameType, get_frame_engine
        s = get_documents_engine().create_datasheet(title.strip(), cols)
        get_frame_engine().create_frame(
            FrameType.DATASHEET.value,
            title=s["title"],
            payload={"sheet_id": s["sheet_id"], "columns": s["columns"], "rows": s["rows"]},
            source_provenance="USER_REPORTED",
        )
        if hasattr(self, "docs_mode_combo"):
            idx = self.docs_mode_combo.findData("sheets")
            if idx >= 0:
                self.docs_mode_combo.setCurrentIndex(idx)
        self.refresh_documents_ui()
        self.refresh_frames()

    def _add_datasheet_row_dialog(self) -> None:
        if not getattr(self, "_active_sheet_id", None):
            self._push_notification("Datasheet", "Select a datasheet first under Datasheets view.")
            return
        from core.documents_engine import get_documents_engine
        eng = get_documents_engine()
        sheet = eng._load_sheets().get(self._active_sheet_id)
        if not sheet:
            return
        cols = sheet.get("columns", [])
        vals_raw, ok = QInputDialog.getText(self, "Add Datasheet Row", f"Comma-separated values for ({', '.join(cols)}):")
        if not ok:
            return
        parts = [p.strip() for p in vals_raw.split(",")]
        row = {col: (parts[i] if i < len(parts) else "") for i, col in enumerate(cols)}
        eng.add_sheet_row(self._active_sheet_id, row)
        self.refresh_documents_ui()

    def _save_new_document(self) -> None:
        from core.documents_engine import get_documents_engine
        title = self.docs_title.text().strip() or "Untitled Note"
        body = self.docs_editor.toPlainText()
        eng = get_documents_engine()
        if self._active_doc_id:
            doc = eng.update_document(self._active_doc_id, body, title=title)
        else:
            doc = eng.create_document(title, body)
            self._active_doc_id = doc["doc_id"]
        self.refresh_documents_ui()
        self._push_notification("Document Saved", f"{doc['title']} (v{doc['version']})")

    def _export_current_document(self) -> None:
        from core.documents_engine import get_documents_engine
        if getattr(self, "_active_sheet_id", None):
            res = get_documents_engine().export_sheet_csv(self._active_sheet_id)
            QMessageBox.information(self, "Exported CSV", f"Saved to:\n{res.get('path')}")
            return
        if not self._active_doc_id:
            return
        res = get_documents_engine().export_document(self._active_doc_id, fmt="html")
        QMessageBox.information(self, "Exported Document", f"Saved to:\n{res['path']}")

    def _create_web_frame_from_input(self) -> None:
        url = self.web_url_input.text().strip()
        if not url:
            return
        from core.frame_engine import FrameType, get_frame_engine
        f = get_frame_engine().create_frame(
            FrameType.WEB_PAGE.value,
            title=url.replace("https://", "")[:42],
            payload={"url": url},
            source_provenance="USER_REPORTED",
        )
        self.web_url_input.clear()
        self.web_log.append(f"Pinned web frame: {url}")
        self.refresh_frames()
        self.expand_frame(f.frame_id)

    def _open_snu_portal_btn(self, portal_key: str) -> None:
        from actions.college_erp import snu_erp_sync
        res = snu_erp_sync.open_snu_portal(portal_key)
        if hasattr(self, "web_log"):
            self.web_log.append(str(res.get("message")))
        self._push_notification("SNU Portal", str(res.get("message")))

    def _safe_screen_context(self) -> Dict[str, Any]:
        from agent.awareness.permissions import require_clearance
        from agent.awareness.screen_provider import screen_provider
        try:
            if not require_clearance("SCREEN_ACCESS"):
                screen_provider.disable()
                return {"status": "SCREEN_UNAVAILABLE", "active_window": "", "category": "UNKNOWN"}
            if not screen_provider.is_enabled():
                if not screen_provider.enable():
                    return {"status": "SCREEN_UNAVAILABLE", "active_window": "", "category": "UNKNOWN"}
            return screen_provider.classify_context() or {}
        except Exception as exc:
            logger.warning("operation=screen_context phase=read outcome=blocked exception_class=%s", type(exc).__name__)
            try:
                screen_provider.disable()
            except Exception:
                pass
            return {"status": "SCREEN_UNAVAILABLE", "active_window": "", "category": "UNKNOWN"}

    @staticmethod
    def _fast_whatsapp_connector_info(wa_conn, cdp_web_tab: Optional[bool] = None) -> tuple[str, str]:
        """Non-blocking desktop/CDP summary for Qt UI thread without Playwright or HTTP stalls."""
        import json as _json
        if not wa_conn:
            return "READY", _json.dumps({"desktop_installed": False, "status": "READY"})
        try:
            st = wa_conn.get_status("whatsapp_desktop")
            lbl = str(getattr(st, "value", None) or (st.get("status") if isinstance(st, dict) else st) or "NOT_CONFIGURED")
            desktop_ok = lbl != "NOT_CONFIGURED"
        except Exception:
            lbl = "NOT_CONFIGURED"
            desktop_ok = False
        web_tab = bool(_CACHED_CDP_WA_TAB if cdp_web_tab is None else cdp_web_tab)
        if not desktop_ok and web_tab:
            lbl = "PARTIALLY_AVAILABLE"
        return lbl, _json.dumps({"desktop_installed": desktop_ok, "web_tab_open": web_tab, "status": lbl}, ensure_ascii=False)[:90]

    def _refresh_studio_badges(self) -> None:
        try:
            ctx = self._safe_screen_context()
            win_title = str(ctx.get("active_window") or "Ready")[:42]
            if hasattr(self, "screen_status_badge"):
                self.screen_status_badge.setText(f"Window: {win_title}")
        except Exception:
            pass
        try:
            from core.connectors import default_connector_registry
            wa = default_connector_registry.get("whatsapp")
            st_lbl, _ = self._fast_whatsapp_connector_info(wa)
            if hasattr(self, "wa_status_badge"):
                self.wa_status_badge.setText(f"WhatsApp: {st_lbl}")
        except Exception:
            pass

    def _inspect_active_context_action(self) -> None:
        ctx = self._safe_screen_context()
        cat = str(ctx.get("category") or "UNKNOWN")
        summary = (
            f"Active Window: {ctx.get('active_window') or 'Unknown'} | "
            f"Category: {cat} | "
            f"Study Mode: {cat.upper() == 'STUDYING'}"
        )
        if hasattr(self, "screen_status_badge"):
            self.screen_status_badge.setText(f"Window: {str(ctx.get('active_window') or 'Ready')[:40]}")
        if hasattr(self, "web_log"):
            self.web_log.append(f"[Active Window] {summary}")
        self._push_notification("Active Window", summary)

    def _analyze_current_screen_action(self) -> None:
        from actions.screen_processor import analyze_screen_vision
        from college_ui import CollegeOperation
        if getattr(self, "_studio_job", None) and self._studio_job.isRunning():
            self._push_notification("Studio Busy", "Another screen or WhatsApp task is still running.")
            return
        query = (
            self.screen_query_input.text().strip()
            if hasattr(self, "screen_query_input") and self.screen_query_input.text().strip()
            else "Summarize clearly what is currently on my screen in helpful Hinglish."
        )
        if hasattr(self, "screen_status_badge"):
            self.screen_status_badge.setText("Analyzing screen...")
        if hasattr(self, "studio_screen_btn"):
            self.studio_screen_btn.setText("Analyzing Screen…")
            self.studio_screen_btn.setEnabled(False)
        if hasattr(self, "web_log"):
            self.web_log.append("[Screen Vision] Checking capture permissions.")

        self._studio_job = CollegeOperation(
            lambda: analyze_screen_vision(user_query=query, angle="screen", player=self),
            self,
        )

        def _done(result):
            if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                return
            self._cached_google_details = None
            data = result.get("data") if isinstance(result, dict) else {}
            if not isinstance(data, dict):
                data = {}
            msg = data.get("message") or data.get("visual_summary") or result.get("error") or "Screen analysis unavailable."
            win_title = str(data.get("active_window") or "Screen Ready")[:40]
            if hasattr(self, "studio_screen_btn"):
                self.studio_screen_btn.setText("Analyze Current Screen")
                self.studio_screen_btn.setEnabled(True)
            if hasattr(self, "screen_status_badge"):
                self.screen_status_badge.setText(f"Window: {win_title}" if data.get("success") else "Screen analysis unavailable")
            if hasattr(self, "web_log"):
                self.web_log.append(f"[Screen Summary · {win_title}]\n{msg}\n")
            self._push_notification("Screen Analysis", str(msg)[:750])
            if not self.muted and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
                try:
                    from core.tts_engine import get_tts_engine
                    get_tts_engine().speak(str(msg)[:420], source="screen_vision")
                except Exception:
                    pass

        self._studio_job.completed.connect(_done)
        self._studio_job.finished.connect(self._clear_workspace_call_job)
        self._studio_job.finished.connect(self._studio_job.deleteLater)
        self._studio_job.start()

    def _run_wa_operation(self, label: str, fn: Callable[[], Dict[str, Any]]) -> None:
        from core.smoke_isolation import active as isolated
        if isolated():
            return
        from college_ui import CollegeOperation
        if self._safe_job_running("_studio_job"):
            self._push_notification("Studio Busy", "Another screen or WhatsApp task is still running.")
            return
        if hasattr(self, "wa_status_badge"):
            self.wa_status_badge.setText(f"WhatsApp: {label}...")
        op = CollegeOperation(fn, self)
        self._studio_job = op

        def _done(result):
            if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                return
            self._cached_google_details = None
            data = result.get("data") if isinstance(result, dict) else {}
            if not isinstance(data, dict):
                data = {}
            msg = result.get("error") or data.get("message") or f"WhatsApp {label} finished."
            ok = bool(data.get("success", False)) and not result.get("error")
            if hasattr(self, "wa_status_badge"):
                self.wa_status_badge.setText("WhatsApp: Ready" if ok else "WhatsApp: Check Log")
            if hasattr(self, "web_log"):
                self.web_log.append(f"[WhatsApp · {label}] {msg}")
            self._push_notification(f"WhatsApp {label}", str(msg)[:120])

        op.completed.connect(_done)
        op.finished.connect(self._clear_workspace_call_job)
        op.finished.connect(op.deleteLater)
        op.start()

    def _workspace_whatsapp_call(self, action: str) -> None:
        from core.smoke_isolation import active as isolated
        if isolated():
            return
        from actions.whatsapp_desktop_icons import workspace_call_control
        from college_ui import CollegeOperation
        from core.execution_control import bounded_call, ExecutionStopped

        if getattr(self, "_studio_job", None) and self._studio_job.isRunning():
            return
        target = self._wa_call_target
        if action != "inspect" and (target is None or not self._wa_call_buttons[action].isVisible()):
            return
        if action not in ("mute_call", "unmute_call", "camera_on", "camera_off", "focus_call"):
            self._wa_call_target = None
            for button in self._wa_call_buttons.values():
                button.hide()
        self.wa_call_state.setText("Checking WhatsApp call controls…" if action == "inspect" else "Verifying call action…")

        def run():
            try:
                return bounded_call(lambda: workspace_call_control(action, expected=target), 12)
            except ExecutionStopped:
                return {"verified": False, "message": "Call check timed out or was cancelled. Check WhatsApp before trying again."}

        self._studio_job = CollegeOperation(run, self)

        def completed(result):
            data = result.get("data") or {}
            self.wa_call_state.setText(data.get("message") or "Could not verify WhatsApp call controls.")
            if action == "inspect" and data.get("verified") and data.get("target"):
                self._wa_call_target = data["target"]
                for key, button in self._wa_call_buttons.items():
                    button.setVisible(key in data.get("controls", ()))
            elif action in ("mute_call", "unmute_call") and data.get("verified"):
                muted_now = bool(data.get("call_muted"))
                if "mute_call" in self._wa_call_buttons and "unmute_call" in self._wa_call_buttons:
                    self._wa_call_buttons["mute_call"].setVisible(not muted_now)
                    self._wa_call_buttons["unmute_call"].setVisible(muted_now)
            elif action in ("camera_on", "camera_off") and data.get("verified"):
                cam_off_now = bool(data.get("camera_disabled"))
                if "camera_off" in self._wa_call_buttons and "camera_on" in self._wa_call_buttons:
                    self._wa_call_buttons["camera_off"].setVisible(not cam_off_now)
                    self._wa_call_buttons["camera_on"].setVisible(cam_off_now)
            elif not data.get("verified") and action in ("mute_call", "unmute_call", "camera_on", "camera_off", "focus_call"):
                self._wa_call_target = None
                for button in self._wa_call_buttons.values():
                    button.hide()

        self._studio_job.completed.connect(completed)
        self._studio_job.finished.connect(self._clear_workspace_call_job)
        self._studio_job.finished.connect(self._studio_job.deleteLater)
        self._studio_job.start()

    def _toggle_wa_incoming_alerts(self, enabled: bool) -> None:
        from core.smoke_isolation import active as isolated
        if isolated():
            return
        if enabled:
            if getattr(self, "_wa_incoming_timer", None) is None:
                self._wa_incoming_timer = QTimer(self)
                self._wa_incoming_timer.setInterval(5000)
                self._wa_incoming_timer.timeout.connect(self._poll_wa_incoming_opt_in)
            self._wa_incoming_timer.start()
            self._poll_wa_incoming_opt_in()
        else:
            if getattr(self, "_wa_incoming_timer", None) is not None:
                self._wa_incoming_timer.stop()

    def _poll_wa_incoming_opt_in(self) -> None:
        from core.smoke_isolation import active as isolated
        if isolated():
            return
        if not getattr(self, "wa_incoming_alerts_chk", None) or not self.wa_incoming_alerts_chk.isChecked():
            return
        if getattr(self, "_studio_job", None) and self._studio_job.isRunning():
            return
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        from college_ui import CollegeOperation

        op = CollegeOperation(lambda: windows_whatsapp_desktop_executor.check_opt_in_incoming_call_event(enabled=True), self)
        self._studio_job = op

        def _done(result):
            data = result.get("data") or {}
            if data.get("incoming"):
                self.wa_call_state.setText(data.get("message") or "Incoming WhatsApp call detected.")

        op.completed.connect(_done)
        op.finished.connect(self._clear_workspace_call_job)
        op.finished.connect(op.deleteLater)
        op.start()

    def _clear_workspace_call_job(self) -> None:
        if self.sender() is self._studio_job:
            self._studio_job = None

    def _whatsapp_action(self, action: str) -> None:
        from core.smoke_isolation import active as isolated
        if isolated():
            return
        from actions.whatsapp import whatsapp
        contact = self.wa_contact_input.text().strip() if hasattr(self, "wa_contact_input") else ""
        if action == "open_chat" and not contact:
            QMessageBox.information(self, "WhatsApp Contact Needed", "Enter a contact name first.")
            return
        effective_action = "recent_chats" if (action == "read" and not contact) else action
        self._run_wa_operation(action.title(), lambda: whatsapp(action=effective_action, contact=contact))

    def _whatsapp_send_action(self) -> None:
        from core.smoke_isolation import active as isolated
        if isolated():
            return
        from actions.whatsapp import whatsapp
        contact = self.wa_contact_input.text().strip() if hasattr(self, "wa_contact_input") else ""
        message = self.wa_message_input.text().strip() if hasattr(self, "wa_message_input") else ""
        if not contact or not message:
            QMessageBox.information(self, "WhatsApp Send", "Enter both contact name and message text.")
            return
        ans = QMessageBox.question(
            self,
            "Confirm WhatsApp Send",
            f"Send WhatsApp message to '{contact}'?\n\n\"{message}\"",
        )
        if ans != QMessageBox.StandardButton.Yes:
            if hasattr(self, "web_log"):
                self.web_log.append(f"[WhatsApp] Cancelled unapproved send to {contact}.")
            return
        self._run_wa_operation(
            "Send Message",
            lambda: whatsapp(action="send_message", contact=contact, message=message, force_send=True),
        )

    def _whatsapp_send_file_action(self) -> None:
        from core.smoke_isolation import active as isolated
        if isolated():
            return
        from actions.whatsapp import whatsapp
        contact = self.wa_contact_input.text().strip() if hasattr(self, "wa_contact_input") else ""
        if not contact:
            QMessageBox.information(self, "WhatsApp Send File", "Enter a contact name first.")
            return
        file_path, _ = QFileDialog.getOpenFileName(self, "Select File for WhatsApp")
        if not file_path:
            return
        caption = self.wa_message_input.text().strip() if hasattr(self, "wa_message_input") else ""
        ans = QMessageBox.question(
            self,
            "Confirm WhatsApp File Send",
            f"Send '{Path(file_path).name}' to '{contact}' on WhatsApp Desktop?",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._run_wa_operation(
            "Send File",
            lambda: whatsapp(action="send_file", contact=contact, file_path=file_path, message=caption, force_send=True),
        )

    def _whatsapp_call_action(self, call_type: str) -> None:
        from core.smoke_isolation import active as isolated
        if isolated():
            return
        from actions.whatsapp import whatsapp
        contact = self.wa_contact_input.text().strip() if hasattr(self, "wa_contact_input") else ""
        if not contact:
            QMessageBox.information(self, "WhatsApp Call", "Enter a contact name before calling.")
            return
        ans = QMessageBox.question(
            self,
            f"Confirm WhatsApp {call_type.title()} Call",
            f"Place a WhatsApp {call_type} call to '{contact}'?",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        act = "video_call" if call_type == "video" else "call"
        self._run_wa_operation(
            f"{call_type.title()} Call",
            lambda: whatsapp(action=act, contact=contact, call_type=call_type, confirm_call=True),
        )

    def _check_filtered_mails_ui(self) -> None:
        from college_ui import CollegeOperation
        from core.mail_intelligence import get_mail_engine
        from core.proactive_intelligence import analyze_important_mails
        if getattr(self, "_mail_sync_job", None) and self._mail_sync_job.isRunning():
            return
        if hasattr(self, "college_next_lbl"):
            self.college_next_lbl.setText("Syncing Personal + College mails and filtering spam...")

        def _sync_both():
            me_rep = get_mail_engine().sync_live_accounts()
            ci_rep = {}
            try:
                from actions.college_intelligence import get_college_intelligence
                ci_rep = get_college_intelligence().check_mail()
            except Exception as exc:
                ci_rep = {"error": str(exc)}
            filtered = analyze_important_mails("all", limit=25)
            return {"mail": me_rep, "college": ci_rep, "filtered_count": len(filtered)}

        self._mail_sync_job = CollegeOperation(_sync_both, self)

        def _done(res):
            data = res.get("data") if isinstance(res, dict) else {}
            if not isinstance(data, dict):
                data = {}
            cnt = int(data.get("filtered_count") or 0)
            self.refresh_college_ui()
            self._refresh_mail_ui()
            if getattr(self, "_has_welcome_hero", False):
                self._render_current_thread()
            self._push_notification(
                "Proactive Mail Check",
                f"Filtered {cnt} important items (College + Personal) with promo/spam excluded.",
            )

        self._mail_sync_job.completed.connect(_done)
        self._mail_sync_job.start()

    def _speak_daily_briefing_action(self) -> None:
        from core.proactive_intelligence import get_academic_snapshot
        snap = get_academic_snapshot()
        parts: List[str] = []
        nxt = snap.get("next_class")
        if nxt:
            parts.append(
                f"Aapki agali class {nxt.get('course_code') or nxt.get('course', 'Course')} {nxt.get('day', 'Today')} {nxt.get('time', '')} par hai."
            )
        else:
            parts.append("Aaj koi pending class nahi dikh rahi.")
        mails = snap.get("important_mails") or []
        col_cnt = sum(1 for m in mails if m.get("account_id") == "college")
        per_cnt = sum(1 for m in mails if m.get("account_id") == "personal")
        if col_cnt or per_cnt:
            parts.append(f"Important filtered mails mein {col_cnt} college aur {per_cnt} personal alerts hain.")
        exams = snap.get("upcoming_exams_quizzes") or []
        if exams:
            parts.append(f"Sabse pehla exam ya quiz update hai: {exams[0].get('title', '')}.")
        deadlines = snap.get("upcoming_deadlines") or []
        if deadlines:
            parts.append(f"Deadline notice: {deadlines[0].get('title', '')}.")
        summary = " ".join(parts)
        if hasattr(self, "web_log"):
            self.web_log.append(f"[Daily Briefing] {summary}")
        self._push_notification("Daily Briefing", summary)
        if not self.muted and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            try:
                from core.tts_engine import get_tts_engine
                get_tts_engine().speak(summary, source="briefing")
            except Exception:
                pass

    def _toggle_proactive_monitor_ui(self) -> None:
        checked = bool(self.proactive_toggle_btn.isChecked()) if hasattr(self, "proactive_toggle_btn") else True
        self._proactive_enabled = checked
        if hasattr(self, "proactive_toggle_btn"):
            self.proactive_toggle_btn.setText(f"Auto-Monitor: {'ON' if checked else 'OFF'}")
        if getattr(self, "_tray_icon", None) is not None:
            self._tray_icon.setToolTip(
                "J.A.R.V.I.S — Background Monitoring Active"
                if checked
                else "J.A.R.V.I.S — Monitoring Paused"
            )
        if checked and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            self._proactive_timer.start()
        else:
            self._proactive_timer.stop()
        try:
            from agent.awareness.permissions import permission_manager
            if not permission_manager.set_permission("PROACTIVE_MODE", checked):
                if checked:
                    self._proactive_timer.stop()
                    self._proactive_enabled = False
                    self._preference_save_error = "PermissionSaveFailed"
                    self._push_notification("Proactive Monitor", "Permission preference unsaved; monitoring kept paused.")
                    return
        except Exception as exc:
            logger.warning("operation=proactive_toggle phase=save outcome=error exception_class=%s", type(exc).__name__)
            if checked:
                self._proactive_timer.stop()
                self._proactive_enabled = False
                self._preference_save_error = type(exc).__name__
                self._push_notification("Proactive Monitor", "Permission preference unsaved; monitoring kept paused.")
                return
        self.academic.refresh()
        self._push_notification(
            "Proactive Monitor",
            "Auto-monitor active (60s quiet checks)." if checked else "Proactive auto-monitor paused.",
        )

    def _trigger_startup_proactive_sync(self) -> None:
        if getattr(self, "_production", False) and not getattr(self, "_explicit_quit", False) and getattr(self, "_proactive_enabled", False):
            self._poll_proactive_alerts_tick()

    def _start_academic_sync(self, manual=False):
        from core.smoke_isolation import active as isolated
        if isolated():
            return
        from core import academic_inbox
        from core.academic_ui import enabled
        from college_ui import CollegeOperation
        from core.operator_actions import allowed
        job = getattr(self, "_mail_sync_job", None)
        if (job and job.isRunning()) or getattr(self, "_explicit_quit", False):
            return
        try:
            interval = academic_inbox.state().get("minutes", 3)*60
            if not manual and (not enabled() or time.monotonic()-getattr(self, "_last_bg_mail_sync_ts", -600)<interval-2):
                self.academic.refresh(True)
                return
        except Exception:
            self.academic.status.setText("Protected mail state unavailable")
            return
        self._last_bg_mail_sync_ts = time.monotonic()
        self.academic.status.setText("Checking Gmail…")
        def active():
            return (not self._explicit_quit and not job.isInterruptionRequested()
                    and allowed("academic_monitor") and (manual or (self._proactive_enabled and enabled())))
        def finished(res):
            if self._explicit_quit:
                return
            self.academic.refresh(not manual)
            if self.center_stack.currentIndex() == 8:
                self.refresh_college_ui()
            report = res.get("data") or {}
            if not res.get("success") or any(v not in ("SYNCED", "BACKOFF", "PAUSED") for v in report.values()):
                self.academic.status.setText("Check incomplete • "+", ".join(f"{k} {v}" for k,v in report.items()))
            elif any(v in ("BACKOFF", "PAUSED") for v in report.values()):
                self.academic.status.setText(" · ".join(f"{k}: {v.title()}" for k, v in report.items()))
            if not manual:
                self._poll_proactive_alerts_tick(post_sync=True)
        def sync_sources():
            result = academic_inbox.sync(active)
            if active() and result.get("college") == "SYNCED":
                from actions.semester_autosync import get_semester_autosync
                engine = get_semester_autosync()
                if engine.auto_sync_enabled({}):
                    semester = engine.evaluate(reason="workspace_inbox", manual=False)
                    if semester.get("status") != "OK":
                        result["semester"] = semester.get("status","UNAVAILABLE")
            return result
        job = self._mail_sync_job = CollegeOperation(sync_sources, self)
        job.completed.connect(finished)
        job.start()

    def _poll_proactive_alerts_tick(self, *, manual: bool = False, post_sync: bool = False) -> Optional[Dict[str, Any]]:
        if not manual:
            if not self._proactive_enabled:
                return None
            if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
                return None
            try:
                from agent.awareness.permissions import require_clearance
                if not require_clearance("PROACTIVE_MODE"):
                    return None
            except Exception as exc:
                logger.warning("operation=proactive_tick phase=clearance outcome=blocked exception_class=%s", type(exc).__name__)
                return None
            if not post_sync and getattr(self, "_production", False):
                self._start_academic_sync(False)
        from core.proactive_intelligence import evaluate_proactive_alerts, mark_alert_delivered
        try:
            alert = evaluate_proactive_alerts(mark_delivered=False)
        except Exception:
            return None
        if not alert:
            return None
        # The incremental inbox owns automatic Gmail alerts. Leave manual and class checks intact.
        if not manual and getattr(self, "_production", False) and alert.get("type") == "IMPORTANT_EMAIL":
            return None
        key = str(alert.get("dedup_key") or "")
        msg = str(alert.get("message") or "")
        in_flight_lock = getattr(self, "_in_flight_alert_lock", None)
        if in_flight_lock is None:
            in_flight_lock = threading.Lock()
            self._in_flight_alert_lock = in_flight_lock
        in_flight = getattr(self, "_in_flight_alert_keys", None)
        if in_flight is None:
            in_flight = set()
            self._in_flight_alert_keys = in_flight
        with in_flight_lock:
            if key and key in in_flight and not manual:
                return None
        quiet_now = False
        try:
            from actions.college_intelligence import get_college_intelligence, quiet_hours
            from datetime import datetime
            from zoneinfo import ZoneInfo
            ci_cfg = get_college_intelligence().config()
            tz = ZoneInfo(ci_cfg.get("timezone", "Asia/Kolkata"))
            quiet_now = quiet_hours(ci_cfg, datetime.now(tz))
        except Exception:
            try:
                from agent.proactive_engine import proactive_decision_engine
                quiet_now = proactive_decision_engine.is_in_quiet_hours()
            except Exception:
                quiet_now = False
        if quiet_now and not manual:
            seen_quiet = getattr(self, "_quiet_notified_keys", None)
            if seen_quiet is None:
                seen_quiet = set()
                self._quiet_notified_keys = seen_quiet
            if key and key in seen_quiet:
                return None
            if key:
                seen_quiet.add(key)
        from core import mail_announcements
        if not manual and mail_announcements.busy():
            return None
        allow_speech = manual or (not quiet_now)
        tts_busy = False
        eng = None
        if allow_speech and not self.muted and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            try:
                from core.tts_engine import get_tts_engine
                eng = get_tts_engine()
                tts_busy = bool(eng.is_speaking())
            except Exception:
                eng = None
        if tts_busy and not manual:
            # Defer notification until TTS is idle so it isn't pushed repeatedly on back-to-back ticks.
            return None
        notified_keys = getattr(self, "_notified_alert_keys", None)
        if notified_keys is None:
            notified_keys = set()
            self._notified_alert_keys = notified_keys
        if manual or not key or key not in notified_keys:
            if key:
                notified_keys.add(key)
            self._push_notification(str(alert.get("type") or "Alert").replace("_", " ").title(), msg[:130])
        if eng is not None and allow_speech and not self.muted and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            try:
                if key:
                    with in_flight_lock:
                        in_flight.add(key)

                reservation = None if manual else mail_announcements.reserve_voice()
                def _on_spoken(played_ok: bool, _k: str = key, _m: str = msg) -> None:
                    if not played_ok:
                        mail_announcements.release_unplayed(reservation)
                    with in_flight_lock:
                        in_flight.discard(_k)
                    if played_ok and _k:
                        mark_alert_delivered(_k, summary=_m)

                if not manual and not reservation:
                    with in_flight_lock:
                        in_flight.discard(key)
                    return alert
                queued = bool(eng.speak(msg, source="proactive", on_complete=_on_spoken))
                if not queued:
                    mail_announcements.release_unplayed(reservation)
                if not queued and key:
                    with in_flight_lock:
                        in_flight.discard(key)
                if manual and key:
                    mark_alert_delivered(key, summary=msg)
            except Exception:
                if key:
                    with in_flight_lock:
                        in_flight.discard(key)
        elif self.muted or manual:
            if key:
                mark_alert_delivered(key, summary=msg)
        return alert

    def _sync_sams_live_btn(self) -> None:
        from college_ui import CollegeOperation
        from actions.college_erp import snu_erp_sync
        if getattr(self, "_sams_job", None) and self._sams_job.isRunning():
            return
        self.att_prov_badge.setText("Provenance: SYNCING SAMS...")
        self._sams_job = CollegeOperation(snu_erp_sync.sync_sams_attendance, self)

        def _done(result):
            self._cached_google_details = None
            data = result.get("data") if isinstance(result, dict) else {}
            if not isinstance(data, dict):
                data = {}
            msg = result.get("error") or data.get("message") or data.get("status") or "SAMS check completed."
            self.refresh_college_ui()
            self.refresh_frames()
            self._push_notification("SNU SAMS Attendance", str(msg))

        self._sams_job.completed.connect(_done)
        self._sams_job.start()

    def _toggle_semester_autosync_ui(self) -> None:
        from actions.college_intelligence import get_college_intelligence
        enabled = bool(self.autosync_toggle_btn.isChecked())
        try:
            get_college_intelligence().configure({"semester_auto_sync": enabled})
        except Exception as exc:
            self.autosync_toggle_btn.setChecked(not enabled)
            self._push_notification("Semester Auto-Sync", f"Could not update setting: {exc}")
            return
        self.autosync_toggle_btn.setText("Auto-Sync: ON" if enabled else "Auto-Sync: OFF")
        self._push_notification(
            "Semester Auto-Sync",
            "Automatically update my university timetable: ENABLED (verified sources only)." if enabled else "Semester Auto-Sync disabled.",
        )

    def _check_semester_updates_ui(self) -> None:
        from college_ui import CollegeOperation
        from actions.semester_autosync import get_semester_autosync
        if getattr(self, "_autosync_job", None) and self._autosync_job.isRunning():
            return
        self.autosync_check_btn.setEnabled(False)
        self.tt_draft_lbl.setText("Checking authorized sources...")
        eng = get_semester_autosync()
        self._autosync_job = CollegeOperation(lambda: eng.evaluate(reason="ui_manual_check", manual=True), self)

        def _done(result):
            self.autosync_check_btn.setEnabled(True)
            data = result.get("data") if isinstance(result, dict) else {}
            if not isinstance(data, dict):
                data = {}
            applied = len(data.get("applied") or [])
            review = len(data.get("review") or [])
            if applied:
                msg = f"Applied {applied} verified timetable update(s)."
            elif review:
                msg = f"{review} update(s) queued for your review (see View Changes)."
            else:
                msg = eng.next_semester_status_message()
            self.refresh_college_ui()
            self._push_notification("Semester Auto-Sync", msg)

        self._autosync_job.completed.connect(_done)
        self._autosync_job.start()

    def _show_autosync_text_dialog(self, title: str, text: str) -> None:
        dlg = QMessageBox(self)
        dlg.setWindowTitle(title)
        dlg.setText(title)
        dlg.setInformativeText(text[:3500] if len(text) > 3500 else text)
        dlg.exec()

    def _view_autosync_changes_ui(self) -> None:
        from actions.semester_autosync import get_semester_autosync
        st = get_semester_autosync().state()
        changes = st.get("changes") or []
        reviews = [r for r in (st.get("review_items") or []) if r.get("status") == "OPEN"]
        lines = []
        if reviews:
            lines.append("Pending Review Items:")
            for r in reviews[-5:]:
                lines.append(f"• [{r.get('id')}] {r.get('term')} — {', '.join(r.get('reason') or [])}")
        if changes:
            lines.append("Recent Timetable Changes:")
            for ch in changes[-8:]:
                lines.append(f"• {ch.get('recorded_at', '')[:19]} · {ch.get('type')} ({ch.get('semester', '')})")
        self._show_autosync_text_dialog("Timetable Changes & Review", "\n".join(lines) or "No timetable changes recorded yet.")

    def _view_autosync_source_ui(self) -> None:
        from actions.semester_autosync import get_semester_autosync
        eng = get_semester_autosync()
        cfg = eng.ensure_semester_records()
        view_key = self.tt_view_combo.currentData() if hasattr(self, "tt_view_combo") else "active"
        sem_name = cfg.get("active_semester") or cfg.get("semester") if view_key == "active" else view_key
        rec = (cfg.get("semesters") or {}).get(sem_name) or {}
        src = rec.get("source") or {}
        txt = (
            f"Semester: {sem_name}\n"
            f"Status: {rec.get('status', 'ACTIVE')}\n"
            f"Group: {rec.get('group') or 'N/A'}\n"
            f"Effective Date: {rec.get('effective_date') or 'Not officially confirmed'}\n"
            f"Tentative Start: {rec.get('tentative_start') or 'N/A'}\n"
            f"Source Kind: {src.get('kind', 'USER_REPORTED')}\n"
            f"Reference: {src.get('reference', 'N/A')}\n"
            f"Retrieved At: {src.get('retrieved_at', 'N/A')}"
        )
        self._show_autosync_text_dialog("Timetable Source & Provenance", txt)

    def _view_semester_history_ui(self) -> None:
        from actions.semester_autosync import get_semester_autosync
        hist = get_semester_autosync().semester_history()
        prof = hist.get("student_profile") or {}
        lines = [
            f"Student: {prof.get('name', '')} ({prof.get('roll', '')})",
            f"Program: {prof.get('program', '')} · {prof.get('institution', '')}",
            "",
        ]
        for label, info in (hist.get("semesters") or {}).items():
            lines.append(
                f"• {label} [{info.get('status')}] · Group {info.get('group') or '—'} · "
                f"{info.get('sessions', 0)} sessions / {info.get('contact_hours', 0)}h · "
                f"Effective: {info.get('effective_date') or info.get('tentative_start') or 'TBA'}"
            )
        lines.append(f"\nStored version snapshots: {len(hist.get('versions') or [])}")
        self._show_autosync_text_dialog("Semester History & Student Profile", "\n".join(lines))

    def _restore_timetable_version_ui(self) -> None:
        from actions.semester_autosync import get_semester_autosync
        ans = QMessageBox.question(self, "Restore Previous Version", "Restore the active semester timetable to its previous saved version?")
        if ans != QMessageBox.StandardButton.Yes:
            return
        res = get_semester_autosync().restore_previous_version()
        self.refresh_college_ui()
        msg = f"Restored {res.get('semester')} to {res.get('restored_to')}." if res.get("success") else f"Restore skipped: {res.get('status')}"
        self._push_notification("Semester Auto-Sync", msg)

    def _sync_semester_calendar_ui(self) -> None:
        from college_ui import CollegeOperation
        from actions.semester_autosync import get_semester_autosync
        ans = QMessageBox.question(
            self,
            "Approve Calendar Sync",
            "Create/refresh JARVIS-managed recurring class events for the active semester on your primary College Google Calendar?",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        if self._safe_job_running("_cal_sync_job"):
            return
        eng = get_semester_autosync()
        op = CollegeOperation(lambda: eng.sync_semester_calendar(approved=True), self)
        self._cal_sync_job = op
        op.completed.connect(
            lambda r: None if (getattr(self, "_shutting_down", False) or sip.isdeleted(self)) else self._push_notification(
                "Semester Calendar Sync",
                f"Synced {(r.get('data') or {}).get('created', 0)} events ({(r.get('data') or {}).get('status', 'OK')}).",
            )
        )
        op.finished.connect(lambda _op=op: self._clear_job_ref("_cal_sync_job", _op))
        op.finished.connect(op.deleteLater)
        op.start()

    def refresh_college_ui(self) -> None:
        from actions.college_mode import load_college_config
        from actions.college_erp import snu_erp_sync
        from actions.semester_autosync import get_semester_autosync, session_count, contact_hours
        from core.proactive_intelligence import get_academic_snapshot
        eng = get_semester_autosync()
        cfg = eng.ensure_semester_records(load_college_config())
        summary = eng.status_summary()

        if hasattr(self, "tt_view_combo"):
            prev_data = self.tt_view_combo.currentData() or "active"
            self.tt_view_combo.blockSignals(True)
            try:
                self.tt_view_combo.clear()
                active_lbl = summary.get("active_semester") or cfg.get("semester", "Current")
                self.tt_view_combo.addItem(f"Active: {active_lbl}", "active")
                for label, rec in (cfg.get("semesters") or {}).items():
                    if label != active_lbl:
                        self.tt_view_combo.addItem(f"{label} [{rec.get('status', 'DRAFT')}]", label)
                idx = self.tt_view_combo.findData(prev_data)
                self.tt_view_combo.setCurrentIndex(idx if idx >= 0 else 0)
            finally:
                self.tt_view_combo.blockSignals(False)

        view_key = self.tt_view_combo.currentData() if hasattr(self, "tt_view_combo") else "active"
        if view_key == "active" or view_key not in (cfg.get("semesters") or {}):
            tt = cfg.get("timetable", {})
            shown_sem = summary.get("active_semester") or cfg.get("semester", "Current Semester")
            shown_grp = summary.get("group") or ""
            shown_status = summary.get("active_status") or "ACTIVE"
        else:
            rec = (cfg.get("semesters") or {})[view_key]
            tt = rec.get("timetable", {})
            shown_sem = view_key
            shown_grp = rec.get("group") or ""
            shown_status = rec.get("status") or "DRAFT"

        if hasattr(self, "tt_header_lbl"):
            grp_txt = f" · {shown_grp}" if shown_grp else ""
            self.tt_header_lbl.setText(
                f"{shown_sem}{grp_txt} [{shown_status}] · {session_count(tt)} sessions / {contact_hours(tt)}h"
            )
        if hasattr(self, "tt_draft_lbl"):
            next_st = summary.get("next_semester_status")
            if next_st == "DRAFT":
                registrar = summary.get("registrar_start")
                date_label = ("Registrar " + registrar) if registrar else ("Tentative " + str(summary.get("next_semester_tentative_start") or "TBA"))
                self.tt_draft_lbl.setText(
                    f"Draft: {summary.get('next_semester')} ({summary.get('next_semester_sessions', 0)}s/{summary.get('next_semester_contact_hours', 0)}h · {date_label})"
                )
            else:
                self.tt_draft_lbl.setText(f"Next Term: {summary.get('next_semester') or 'None'} [{next_st}]")
        if hasattr(self, "autosync_toggle_btn"):
            auto_on = bool(summary.get("auto_sync_enabled", False))
            self.autosync_toggle_btn.blockSignals(True)
            self.autosync_toggle_btn.setChecked(auto_on)
            self.autosync_toggle_btn.setText("Auto-Sync: ON" if auto_on else "Auto-Sync: OFF")
            self.autosync_toggle_btn.blockSignals(False)

        self.tt_table.setUpdatesEnabled(False)
        try:
            self.tt_table.setRowCount(0)
            for day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"):
                for cls in tt.get(day, []):
                    r = self.tt_table.rowCount()
                    self.tt_table.insertRow(r)
                    self.tt_table.setItem(r, 0, QTableWidgetItem(day))
                    self.tt_table.setItem(r, 1, QTableWidgetItem(str(cls.get("time", ""))))
                    self.tt_table.setItem(r, 2, QTableWidgetItem(str(cls.get("course_code") or cls.get("course", ""))))
                    room = str(cls.get("room", "TBA"))
                    ver = "VERIFIED" if cls.get("room_verified", True) and "UNVERIFIED" not in room.upper() and room.upper() != "TBA" else (cls.get("room_status") or "UNVERIFIED")
                    self.tt_table.setItem(r, 3, QTableWidgetItem(f"{room} [{ver}]"))
        finally:
            self.tt_table.setUpdatesEnabled(True)

        att_info = snu_erp_sync.get_attendance_with_provenance()
        prov = att_info["provenance"]
        self.att_prov_badge.setText(f"Provenance: {prov}")
        self.att_table.setUpdatesEnabled(False)
        try:
            self.att_table.setRowCount(0)
            for course, stats in sorted((att_info.get("attendance") or {}).items()):
                r = self.att_table.rowCount()
                self.att_table.insertRow(r)
                att = int(stats.get("attended", 0))
                tot = int(stats.get("total", 0))
                pct = round((att / tot * 100.0), 1) if tot > 0 else 0.0
                self.att_table.setItem(r, 0, QTableWidgetItem(course))
                self.att_table.setItem(r, 1, QTableWidgetItem(f"{att} / {tot}"))
                self.att_table.setItem(r, 2, QTableWidgetItem(f"{pct}%"))
                self.att_table.setItem(r, 3, QTableWidgetItem(prov))
        finally:
            self.att_table.setUpdatesEnabled(True)

        if hasattr(self, "college_alerts_table"):
            snap = get_academic_snapshot()
            nxt = snap.get("next_class")
            next_txt = (
                f"Next Class ({nxt.get('day', 'Today')}): {nxt.get('time', '')} · {nxt.get('course_code') or nxt.get('course', '')} ({nxt.get('room', 'TBD')})"
                if nxt
                else "No upcoming class scheduled today."
            )
            dl_cnt = len(snap.get("upcoming_deadlines") or [])
            ex_cnt = len(snap.get("upcoming_exams_quizzes") or [])
            if hasattr(self, "college_next_lbl"):
                self.college_next_lbl.setText(
                    f"{next_txt}  |  Quizzes/Exams/Seating: {ex_cnt}  |  Deadlines: {dl_cnt}"
                )
            self.college_alerts_table.setUpdatesEnabled(False)
            try:
                self.college_alerts_table.setRowCount(0)
                for item in (snap.get("important_mails") or [])[:30]:
                    r = self.college_alerts_table.rowCount()
                    self.college_alerts_table.insertRow(r)
                    self.college_alerts_table.setItem(r, 0, QTableWidgetItem(str(item.get("account_email") or item.get("account_id") or "")))
                    self.college_alerts_table.setItem(r, 1, QTableWidgetItem(str(item.get("category") or "").replace("_", " ").title()))
                    self.college_alerts_table.setItem(r, 2, QTableWidgetItem(str(item.get("priority") or "MEDIUM")))
                    self.college_alerts_table.setItem(r, 3, QTableWidgetItem(str(item.get("subject") or "")))
                    dt_sender = str(item.get("event_date") or item.get("published") or item.get("sender") or "")
                    self.college_alerts_table.setItem(r, 4, QTableWidgetItem(dt_sender[:42]))
            finally:
                self.college_alerts_table.setUpdatesEnabled(True)

    def refresh_agents_sidebar(self) -> None:
        from agent.standing_agents import get_standing_agent_manager
        self.agent_sidebar_list.clear()
        for a in get_standing_agent_manager().list_agents():
            li = QListWidgetItem(f"◈ {a['name']} · {a['state']}")
            li.setData(Qt.ItemDataRole.UserRole, a["agent_id"])
            self.agent_sidebar_list.addItem(li)

    def refresh_agents(self) -> None:
        from agent.standing_agents import get_standing_agent_manager
        self.agents_list.clear()
        for a in get_standing_agent_manager().list_agents():
            en_tag = "" if a.get("enabled", True) else " [disabled]"
            li = QListWidgetItem(
                f"[{a['state']}{en_tag}] {a['name']} (every {a.get('interval_sec', 3600)}s, runs={a['run_count']}) — {a['last_outcome'] or a['description']}"
            )
            li.setData(Qt.ItemDataRole.UserRole, a["agent_id"])
            self.agents_list.addItem(li)
        self.refresh_agents_sidebar()

    def _agent_action(self, action: str) -> None:
        cur = self.agents_list.currentItem()
        if not cur:
            return
        aid = cur.data(Qt.ItemDataRole.UserRole)
        from agent.standing_agents import get_standing_agent_manager
        mgr = get_standing_agent_manager()
        if action == "run":
            job = getattr(self, "_agent_job", None)
            if job is not None and job.isRunning():
                self.statusBar().showMessage("A standing agent is already running.", 5000)
                return

            from college_ui import CollegeOperation

            def run_agent():
                try:
                    return mgr.run_now(aid, bypass_quiet=True, manual=True)
                except Exception as exc:
                    return {"success": False, "error": str(exc)}

            self.loading_bar.show()
            self.statusBar().showMessage(f"Running {aid.replace('_', ' ')}…")
            self._agent_job = CollegeOperation(run_agent, self)

            def _done(result):
                self.loading_bar.hide()
                if not result.get("success"):
                    error = str(result.get("error") or "Standing agent execution failed.")
                    self.statusBar().showMessage(error, 10000)
                    QMessageBox.warning(self, "Standing Agent Failed", error)
                    return

                agent_result = result.get("data") or {}
                outcome = agent_result.get("outcome") or {}
                if not agent_result.get("success", False):
                    error = str(
                        agent_result.get("error")
                        or outcome.get("error")
                        or "Standing agent execution failed."
                    )
                    self.statusBar().showMessage(error, 10000)
                else:
                    self.statusBar().showMessage(
                        str(outcome.get("summary") or f"{aid.replace('_', ' ').title()} completed."),
                        10000,
                    )
                self.refresh_agents()
                self.refresh_frames()

            self._agent_job.completed.connect(_done)
            self._agent_job.start()
            return
        elif action == "pause":
            mgr.pause_agent(aid)
        elif action == "resume":
            mgr.resume_agent(aid)
        elif action == "cancel":
            mgr.cancel_agent(aid)
        elif action == "delete":
            reply = QMessageBox.question(self, "Delete Agent", f"Remove standing agent '{aid}'?")
            if reply == QMessageBox.StandardButton.Yes:
                mgr.delete_agent(aid)
        self.refresh_agents()
        self.refresh_frames()

    def _create_agent_dialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("New Standing Agent")
        dlg.setStyleSheet(WHITE_WORKSPACE_QSS)
        form = QFormLayout(dlg)
        name_in = QLineEdit()
        name_in.setPlaceholderText("e.g. Lab Deadline Monitor")
        desc_in = QLineEdit()
        desc_in.setPlaceholderText("Short goal description")
        int_in = QSpinBox()
        int_in.setRange(60, 86400)
        int_in.setValue(3600)
        qs_in = QSpinBox()
        qs_in.setRange(0, 23)
        qs_in.setValue(22)
        qe_in = QSpinBox()
        qe_in.setRange(0, 23)
        qe_in.setValue(7)
        form.addRow("Agent Name:", name_in)
        form.addRow("Description:", desc_in)
        form.addRow("Interval (sec):", int_in)
        form.addRow("Quiet Start Hour:", qs_in)
        form.addRow("Quiet End Hour:", qe_in)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        if dlg.exec() == QDialog.DialogCode.Accepted and name_in.text().strip():
            from agent.standing_agents import get_standing_agent_manager
            get_standing_agent_manager().create_agent(
                name_in.text().strip(),
                desc_in.text().strip(),
                interval_sec=int_in.value(),
                quiet_start_hour=qs_in.value(),
                quiet_end_hour=qe_in.value(),
            )
            self.refresh_agents()

    def _edit_agent_dialog(self) -> None:
        cur = self.agents_list.currentItem()
        if not cur:
            return
        aid = str(cur.data(Qt.ItemDataRole.UserRole) or "")
        from agent.standing_agents import get_standing_agent_manager
        mgr = get_standing_agent_manager()
        cfg = mgr.get_agent(aid)
        if not cfg:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Edit Agent — {cfg.get('name', aid)}")
        dlg.setStyleSheet(WHITE_WORKSPACE_QSS)
        form = QFormLayout(dlg)
        name_in = QLineEdit(str(cfg.get("name", "")))
        desc_in = QLineEdit(str(cfg.get("description", "")))
        int_in = QSpinBox()
        int_in.setRange(60, 86400)
        int_in.setValue(int(cfg.get("interval_sec", 3600)))
        qs_in = QSpinBox()
        qs_in.setRange(0, 23)
        qs_in.setValue(int(cfg.get("quiet_start_hour", 22)))
        qe_in = QSpinBox()
        qe_in.setRange(0, 23)
        qe_in.setValue(int(cfg.get("quiet_end_hour", 7)))
        en_cb = QCheckBox("Enabled")
        en_cb.setChecked(bool(cfg.get("enabled", True)))
        form.addRow("Name:", name_in)
        form.addRow("Description:", desc_in)
        form.addRow("Interval (sec):", int_in)
        form.addRow("Quiet Start Hour:", qs_in)
        form.addRow("Quiet End Hour:", qe_in)
        form.addRow("", en_cb)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            mgr.configure_agent(
                aid,
                name=name_in.text().strip() or cfg.get("name"),
                description=desc_in.text().strip(),
                interval_sec=int_in.value(),
                quiet_start_hour=qs_in.value(),
                quiet_end_hour=qe_in.value(),
                enabled=en_cb.isChecked(),
            )
            self.refresh_agents()

    def _toggle_memory_drawer(self, expanded: bool) -> None:
        if hasattr(self, "memory_drawer"):
            self.memory_drawer.setVisible(bool(expanded))
        if hasattr(self, "memory_toggle_btn"):
            self.memory_toggle_btn.setText(
                "▼ Saved Memory (Privacy-Protected · Expanded)" if expanded
                else "▶ Saved Memory (Privacy-Protected · Collapsed)"
            )
        if expanded:
            self.refresh_memories_ui()

    def refresh_memories_ui(self) -> None:
        from core.search_index import get_active_memory_profile_info, list_user_memories
        mems = list_user_memories()
        info = get_active_memory_profile_info()
        if hasattr(self, "memory_scope_lbl"):
            self.memory_scope_lbl.setText(f"Profile: {info.get('profile_id', 'default')}")
        self.memory_items_list.clear()
        if isinstance(mems, dict):
            for cat, entries in mems.items():
                if isinstance(entries, dict):
                    for k, v in entries.items():
                        val_str = v.get("value", v) if isinstance(v, dict) else v
                        li = QListWidgetItem(f"[{cat}] {k}: {str(val_str)[:120]}")
                        li.setData(Qt.ItemDataRole.UserRole, (cat, k, str(val_str)))
                        self.memory_items_list.addItem(li)

    def _edit_selected_memory(self) -> None:
        cur = self.memory_items_list.currentItem()
        if not cur:
            return
        cat, k, old_val = cur.data(Qt.ItemDataRole.UserRole)
        new_val, ok = QInputDialog.getText(self, "Edit Memory", f"{cat}/{k}:", text=old_val)
        if ok:
            from core.search_index import update_user_memory_item
            update_user_memory_item(cat, k, new_val)
            self.refresh_memories_ui()

    def _delete_selected_memory(self) -> None:
        cur = self.memory_items_list.currentItem()
        if not cur:
            return
        cat, k, _ = cur.data(Qt.ItemDataRole.UserRole)
        from core.search_index import delete_user_memory
        delete_user_memory(cat, k)
        self.refresh_memories_ui()

    def _recent_searches_path(self) -> Path:
        return profile_root() / "research" / "recent_searches.json"

    def _record_recent_search(self, query: str) -> None:
        q = (query or "").strip()
        if not q:
            return
        rows = safe_read_json(self._recent_searches_path(), default=[]) or []
        if not isinstance(rows, list):
            rows = []
        cleaned = [x for x in rows if isinstance(x, str) and x.strip().casefold() != q.casefold()]
        cleaned.insert(0, q)
        atomic_write_json(self._recent_searches_path(), cleaned[:6])
        self._refresh_recent_search_chips()

    def _refresh_recent_search_chips(self) -> None:
        if not hasattr(self, "recent_search_row"):
            return
        self._clear_layout_widgets(self.recent_search_row, keep_tail=0)
        rows = safe_read_json(self._recent_searches_path(), default=[]) or []
        recent = [x for x in rows if isinstance(x, str) and x.strip()][:5] if isinstance(rows, list) else []
        if not recent:
            lbl = QLabel("Recent searches will appear here after your first query.")
            lbl.setObjectName("CardMetaLbl")
            self.recent_search_row.addWidget(lbl)
            self.recent_search_row.addStretch(1)
            return
        lbl = QLabel("Recent:")
        lbl.setObjectName("CardMetaLbl")
        self.recent_search_row.addWidget(lbl)
        for q in recent:
            b = QPushButton(q[:34])
            b.setObjectName("ChipBtn")
            b.clicked.connect(lambda _=False, qq=q: self._run_suggested_research(qq))
            self.recent_search_row.addWidget(b)
        self.recent_search_row.addStretch(1)

    def _run_suggested_research(self, prompt: str) -> None:
        self.research_query_input.setText(prompt)
        self._research_run_query()

    def _render_search_cards_html(
        self,
        *,
        heading: str,
        provider_label: str,
        items: List[Dict[str, Any]],
        empty_note: str,
        error_note: str = "",
    ) -> None:
        if hasattr(self, "search_empty_card"):
            self.search_empty_card.setVisible(False)
        now_s = datetime.now().strftime("%Y-%m-%d %H:%M")
        blocks = [
            f"<div style='font-family:Segoe UI,sans-serif; color:{PALETTE['text_primary']};'>"
            f"<div style='display:flex; margin-bottom:10px;'>"
            f"<div style='font-size:11.5pt; font-weight:600;'>{escape(heading)}</div>"
            f"<div style='font-size:8.5pt; color:{PALETTE['text_secondary']}; margin-top:2px;'>"
            f"Provider: {escape(provider_label)} · Retrieved: {now_s} · Count: {len(items)}</div></div>"
        ]
        if error_note:
            blocks.append(
                f"<div style='background:{PALETTE['error_bg']}; color:{PALETTE['error_text']}; "
                f"border:1px solid {PALETTE['error_border']}; border-radius:10px; padding:10px 12px; margin-bottom:10px;'>"
                f"<b>Recovery Notice:</b> {escape(error_note)}</div>"
            )
        if not items:
            blocks.append(
                f"<div style='background:{PALETTE['secondary_bg']}; border:1px solid {PALETTE['border']}; "
                f"border-radius:10px; padding:14px; color:{PALETTE['text_secondary']};'>{escape(empty_note)}</div>"
            )
        for i, item in enumerate(items, 1):
            src = str(item.get("source_type") or item.get("source") or "source").upper().replace("_", " ")
            title = str(item.get("title") or "Untitled")
            path = str(item.get("path") or item.get("id") or "")
            unit = str(item.get("unit") or item.get("kind") or "")
            excerpt = str(item.get("excerpt") or "")
            mtime = item.get("mtime")
            fresh_s = datetime.fromtimestamp(float(mtime)).strftime("%Y-%m-%d %H:%M") if isinstance(mtime, (int, float)) else ""
            meta_parts = [p for p in (src, unit, f"Modified: {fresh_s}" if fresh_s else "", path) if p]
            blocks.append(
                f"<div style='background:#FFFFFF; border:1px solid {PALETTE['card_border']}; border-radius:10px; padding:10px 12px; margin-bottom:8px;'>"
                f"<div style='font-weight:600; color:{PALETTE['text_primary']};'>[{i}] {escape(title)}</div>"
                f"<div style='font-size:8.3pt; color:{PALETTE['accent_hover']}; margin:2px 0 4px 0;'>{escape(' · '.join(meta_parts))}</div>"
                f"<div style='font-size:9.2pt; color:{PALETTE['text_secondary']};'>{escape(excerpt)}</div>"
                f"</div>"
            )
        blocks.append("</div>")
        self.search_results_view.setHtml("".join(blocks))

    def _research_web_search_action(self) -> None:
        q = self.research_query_input.text().strip()
        if not q:
            return
        self._record_recent_search(q)
        self.research_status_badge.setText("Searching Web...")
        from college_ui import CollegeOperation
        from actions.web_search import web_search_structured

        if self._safe_job_running("_research_job"):
            return
        op = CollegeOperation(lambda: web_search_structured(q, num_results=6), self)
        self._research_job = op

        def _done(res):
            if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                return
            data = res.get("data") if isinstance(res, dict) and isinstance(res.get("data"), dict) else {}
            results = data.get("results") or []
            provider = str(data.get("provider") or "Live Web")
            cards = [
                {
                    "source_type": "web",
                    "title": r.get("title") or r.get("url") or "Web Result",
                    "path": r.get("url") or "",
                    "unit": provider,
                    "excerpt": r.get("snippet") or r.get("description") or "",
                }
                for r in results
                if isinstance(r, dict)
            ]
            err = "" if data.get("success", bool(cards)) else str(data.get("error") or res.get("error") or "Web search returned no verified results.")
            self.research_status_badge.setText(f"Web: {len(cards)} results" if cards else "Web: 0 results")
            self._render_search_cards_html(
                heading=f"Live Web Search: {q}",
                provider_label=provider,
                items=cards,
                empty_note="No live web results returned. Check internet connectivity or refine keywords.",
                error_note=err,
            )

        op.completed.connect(_done)
        op.finished.connect(lambda _op=op: self._clear_job_ref("_research_job", _op))
        op.finished.connect(op.deleteLater)
        op.start()

    def run_unified_search(self) -> None:
        q = self.search_input.text().strip()
        from core.search_index import unified_search
        hits = unified_search(q) if q else []
        if q:
            self._record_recent_search(q)
            self.research_status_badge.setText(f"Local Ctrl+K: {len(hits)} hits")
            self._render_search_cards_html(
                heading=f"Local Workspace Search (Ctrl+K): {q}",
                provider_label="Local Index (Frames · Docs · Mail · Calendar)",
                items=hits,
                empty_note="No local matches found. Try indexing a study folder or run Web Search below.",
            )
        else:
            if hasattr(self, "search_empty_card"):
                self.search_empty_card.setVisible(True)
            self.search_results_view.clear()
            self.research_status_badge.setText("Local Index Ready")
        self.switch_section(11)

    def refresh_accounts(self, *, force_refresh: bool = False) -> None:
        if getattr(self, "_shutting_down", False):
            return
        from core.connectors import default_connector_registry
        g = default_connector_registry.get("google")
        g_details: Dict[str, Dict[str, Any]] = {}
        if g and hasattr(self, "personal_status_badge"):
            cards = (
                (
                    "personal",
                    self.personal_email_lbl,
                    self.personal_status_badge,
                    self.personal_detail_lbl,
                    self.personal_error_lbl,
                    self.personal_connect_btn,
                    self.personal_pause_btn,
                ),
                (
                    "college",
                    self.college_email_lbl,
                    self.college_status_badge,
                    self.college_detail_lbl,
                    self.college_error_lbl,
                    self.college_connect_btn,
                    self.college_pause_btn,
                ),
            )
            p_cached, c_cached, _ = self._get_google_details_fast(force_refresh=force_refresh)
            g_details["personal"] = p_cached
            g_details["college"] = c_cached
            for account_id, email_lbl, badge, detail_lbl, err_lbl, conn_btn, pause_btn in cards:
                det = g_details.get(account_id) or {}
                email_txt = str(det.get("email") or "")
                ch_prof = str(det.get("chrome_profile") or "")
                email_lbl.setText(f"{email_txt}  ·  Chrome: {ch_prof}" if ch_prof else email_txt)
                st_str = str(det.get("status", "UNKNOWN"))
                badge.setText(st_str)
                svcs = det.get("services") or {}
                svc_str = " · ".join(f"{k}: {v}" for k, v in svcs.items()) or "No services checked"
                auth_list = det.get("authorized_services") or []
                auth_txt = ", ".join(auth_list) if auth_list else "None yet"
                last_sync = det.get("last_sync")
                sync_txt = datetime.fromtimestamp(float(last_sync)).strftime("%d %b %H:%M") if last_sync else "Never"
                if not det.get("client_configured"):
                    client_txt = "OAuth Client JSON Missing"
                elif det.get("client_valid", True) is False:
                    client_txt = f"OAuth Client Invalid (Project #{det.get('client_project_num') or '?'})"
                else:
                    proj = f" (Project #{det['client_project_num']})" if det.get("client_project_num") else ""
                    client_txt = f"OAuth Client Saved{proj}"
                detail_lbl.setText(
                    f"{client_txt} · Last sync: {sync_txt}\n"
                    f"Authorized: {auth_txt}\n{svc_str}"
                )
                err_info = det.get("last_error_info") or {}
                if err_info.get("title"):
                    err_lbl.setText(f"{err_info['title']}: {err_info['message']}\nNext step: {err_info['next_action']}")
                    err_lbl.setVisible(True)
                else:
                    err_lbl.setVisible(False)
                    err_lbl.setText("")
                conn_btn.setText("Reconnect" if (auth_list or st_str == "RECONNECT_ACCOUNT_REQUIRED") else "Connect")
                pause_btn.setText("Resume" if det.get("paused") else "Pause")

        row_map: Dict[str, int] = {}
        self.accounts_table.setUpdatesEnabled(False)
        try:
            self.accounts_table.setRowCount(0)
            for cid, c in default_connector_registry._connectors.items():
                if cid == "google":
                    for account, label in (("personal", "PERSONAL GOOGLE"), ("college", "SNU COLLEGE GOOGLE")):
                        r = self.accounts_table.rowCount()
                        self.accounts_table.insertRow(r)
                        det = g_details.get(account) or (c.get_account_detail(account) if hasattr(c, "get_account_detail") else {})
                        self.accounts_table.setItem(r, 0, QTableWidgetItem(f"{label} ({det.get('email') or 'Not configured'})"))
                        self.accounts_table.setItem(r, 1, QTableWidgetItem(str(det.get("status") or c.get_status(account).value)))
                        det_msg = "Client Ready" if (det.get("client_configured") and det.get("client_valid", True)) else (
                            det.get("last_error") or "Import Desktop OAuth JSON"
                        )
                        self.accounts_table.setItem(r, 2, QTableWidgetItem(str(det_msg)))
                    continue
                r = self.accounts_table.rowCount()
                self.accounts_table.insertRow(r)
                row_map[cid] = r
                cached = self._cached_connector_rows.get(cid)
                if cached is not None:
                    st, det = cached
                elif cid == "whatsapp":
                    st, det = self._fast_whatsapp_connector_info(c)
                elif QApplication.platformName() != "offscreen":
                    # Never block Qt GUI thread with synchronous CDP / HTTP / DB health probes
                    st, det = "CHECKING...", f"Probing {cid} in background..."
                else:
                    try:
                        hc = c.health_check()
                        st = str(hc.get("status") or c.get_status().value)
                        det = json.dumps(hc, ensure_ascii=False)[:90]
                    except Exception as exc:
                        st = "UNAVAILABLE"
                        det = str(exc)[:90]
                self.accounts_table.setItem(r, 0, QTableWidgetItem(cid))
                self.accounts_table.setItem(r, 1, QTableWidgetItem(st))
                self.accounts_table.setItem(r, 2, QTableWidgetItem(det))
        finally:
            self.accounts_table.setUpdatesEnabled(True)

        if QApplication.platformName() != "offscreen" and row_map:
            if not (getattr(self, "_accounts_probe_job", None) and self._accounts_probe_job.isRunning()):
                from college_ui import CollegeOperation

                probe_cids = list(row_map.keys())

                def _probe_non_google():
                    cdp_wa = False
                    try:
                        import urllib.request as _ur
                        with _ur.urlopen("http://127.0.0.1:9222/json/list", timeout=0.2) as resp:
                            pages = json.loads(resp.read().decode("utf-8", errors="ignore"))
                            cdp_wa = any("web.whatsapp.com" in str(p.get("url", "")).lower() for p in pages if isinstance(p, dict))
                    except Exception:
                        cdp_wa = False
                    out_rows: Dict[str, tuple[str, str]] = {}
                    for cid in probe_cids:
                        if QThread.currentThread().isInterruptionRequested() or getattr(self, "_shutting_down", False):
                            break
                        c = default_connector_registry._connectors.get(cid)
                        if not c:
                            continue
                        try:
                            if cid == "whatsapp":
                                out_rows[cid] = WorkspaceWindow._fast_whatsapp_connector_info(c, cdp_web_tab=cdp_wa)
                            else:
                                hc = c.health_check()
                                out_rows[cid] = (
                                    str(hc.get("status") or c.get_status().value),
                                    json.dumps(hc, ensure_ascii=False)[:90],
                                )
                        except Exception as exc:
                            out_rows[cid] = ("UNAVAILABLE", str(exc)[:90])
                    return {"cdp_wa": cdp_wa, "rows": out_rows}

                self._accounts_probe_job = CollegeOperation(_probe_non_google, self)

                def _apply_probe(result):
                    global _CACHED_CDP_WA_TAB
                    data = result.get("data") if isinstance(result, dict) and isinstance(result.get("data"), dict) else {}
                    if not data:
                        return
                    if "cdp_wa" in data:
                        wa_flag = bool(data.get("cdp_wa"))
                        _CACHED_CDP_WA_TAB = wa_flag
                        self._cached_cdp_wa = (wa_flag, time.monotonic())
                    rows = data.get("rows") if isinstance(data.get("rows"), dict) else {}
                    if not rows:
                        return
                    self._cached_connector_rows.update(rows)
                    self.accounts_table.setUpdatesEnabled(False)
                    try:
                        for cid, row_idx in row_map.items():
                            if cid in rows and row_idx < self.accounts_table.rowCount():
                                st_val, det_val = rows[cid]
                                it0 = self.accounts_table.item(row_idx, 0)
                                if it0 and it0.text() == cid:
                                    self.accounts_table.setItem(row_idx, 1, QTableWidgetItem(st_val))
                                    self.accounts_table.setItem(row_idx, 2, QTableWidgetItem(det_val))
                    finally:
                        self.accounts_table.setUpdatesEnabled(True)

                self._accounts_probe_job.completed.connect(_apply_probe)
                self._accounts_probe_job.start()

    def _run_google_card_op(self, account_id: str, title: str, fn, on_finished=None) -> None:
        from college_ui import CollegeOperation
        from agent.awareness.college_google import format_oauth_error_message
        import os as _os
        if getattr(self, "_google_job", None) and self._google_job.isRunning():
            self._push_notification(title, "A Google operation is already running.")
            return
        self._push_notification(title, "Working. Complete Google consent in Chrome if opened...")
        self._google_job = CollegeOperation(fn, self)

        def _done(result):
            self._invalidate_google_cache()
            data = result.get("data") if isinstance(result, dict) else {}
            if not isinstance(data, dict):
                data = {}
            err_raw = result.get("error") or ""
            failed = (not result.get("success", True)) or (data.get("success") is False) or (data.get("valid") is False)
            if err_raw:
                info = format_oauth_error_message(str(err_raw), account_role=account_id)
                friendly = f"{info['title']}: {info['message']}"
                next_act = info["next_action"]
            elif data.get("message"):
                friendly = str(data.get("error_title") or data.get("status") or title) + f": {data['message']}"
                next_act = str(data.get("next_action") or "")
            else:
                friendly = str(data.get("status") or ("Completed" if result.get("success") else "Failed"))
                next_act = ""
            if data.get("item_count") is not None:
                friendly += f" ({data['item_count']} items verified)"
            self.refresh_accounts(force_refresh=True)
            self._refresh_mail_ui()
            self.refresh_calendar(getattr(self, "_cal_view", "week"))
            self._push_notification(title, f"{account_id.title()}: {friendly}")
            if callable(on_finished):
                try:
                    on_finished(result, data, failed, friendly, next_act)
                except Exception:
                    pass
            if failed and _os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
                QMessageBox.warning(
                    self,
                    title,
                    f"{friendly}\n\nNext step: {next_act}" if next_act else friendly,
                )

        self._google_job.completed.connect(_done)
        self._google_job.start()

    def _import_google_json_ui(self, account_id: str, on_finished=None) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            f"Select Google Desktop OAuth Client JSON ({account_id.title()})",
            "",
            "JSON (*.json)",
        )
        if not path:
            return
        from core.connectors import default_connector_registry
        g = default_connector_registry.get("google")
        def _save_and_check():
            if account_id == "personal":
                g.configure_personal(path)
            else:
                from actions.college_intelligence import get_college_intelligence
                ci = get_college_intelligence()
                for svc in ("gmail", "calendar_read", "drive"):
                    ci.configure_google_client(svc, path)
            pre = g.precheck_account(account_id)
            if not pre.get("valid", True):
                info = pre.get("info") or {}
                return {
                    "success": False,
                    "valid": False,
                    "status": pre.get("status"),
                    "error_title": info.get("title"),
                    "message": info.get("message"),
                    "next_action": info.get("next_action"),
                }
            return {
                "success": True,
                "status": "OAUTH_CLIENT_SAVED_NEEDS_SIGN_IN",
                "message": "Desktop OAuth JSON saved and pre-verified. Sign in with Google next to authorize.",
            }
        self._run_google_card_op(account_id, f"{account_id.title()} OAuth Client", _save_and_check, on_finished=on_finished)

    def _connect_google_ui(self, account_id: str, kind: Optional[str] = None) -> None:
        if not kind:
            self._open_add_google_wizard(initial_account_id=account_id)
            return
        from core.connectors import default_connector_registry
        g = default_connector_registry.get("google")
        det = g.get_account_detail(account_id)
        if not det.get("client_configured"):
            choice = QMessageBox.question(
                self,
                f"OAuth Client Required ({account_id.title()} Google)",
                f"{det.get('label', account_id)} ({det.get('email', '')}) needs a Google Cloud Desktop OAuth Client JSON before Sign in with Google can open.\n\n"
                "Open file picker to import your client_secret_*.json now?",
            )
            if choice == QMessageBox.StandardButton.Yes:
                self._import_google_json_ui(account_id)
            return
        self._run_google_card_op(
            account_id,
            f"Connect {account_id.title()} Google",
            lambda: g.connect_and_verify(account_id, [kind]),
        )

    def _sync_google_ui(self, account_id: str) -> None:
        from core.connectors import default_connector_registry
        g = default_connector_registry.get("google")
        if account_id == "personal":
            def _verify_p():
                out = {}
                verified_any = False
                for k in ("gmail", "calendar_read", "drive"):
                    try:
                        res = g.verify_personal(k)
                        out[k] = f"{res.get('status')} ({res.get('item_count', 0)} items)"
                        verified_any = True
                    except Exception as exc:
                        out[k] = str(exc)
                return {
                    "success": verified_any,
                    "status": "READ_VERIFIED" if verified_any else "AUTHORIZATION_REQUIRED",
                    "message": "; ".join(f"{k}: {v}" for k, v in out.items()),
                }
            self._run_google_card_op(account_id, "Verify Personal Google", _verify_p)
        else:
            def _verify_c():
                from actions.college_intelligence import get_college_intelligence
                ci = get_college_intelligence()
                res = ci.check_google_data("gmail")
                return {**res, "success": True}
            self._run_google_card_op(account_id, "Verify College Google", _verify_c)

    def _toggle_pause_google_ui(self, account_id: str) -> None:
        self._invalidate_google_cache()
        from core.connectors import default_connector_registry
        g = default_connector_registry.get("google")
        paused = g.is_paused(account_id)
        g.set_paused(account_id, not paused)
        self.refresh_accounts(force_refresh=True)
        self._refresh_mail_ui()

    def _disconnect_google_ui(self, account_id: str) -> None:
        self._invalidate_google_cache()
        reply = QMessageBox.question(
            self,
            f"Disconnect {account_id.title()} Google",
            f"Revoke and remove stored OAuth tokens for {account_id.title()} Google? Other accounts stay untouched.",
        )
        if reply == QMessageBox.StandardButton.Yes:
            from core.connectors import default_connector_registry
            default_connector_registry.get("google").disconnect(account_id)
            self._invalidate_google_cache()
            self.refresh_accounts(force_refresh=True)
            self._refresh_mail_ui()

    def _manage_google_permissions_ui(self, account_id: str) -> None:
        from core.connectors import default_connector_registry
        from agent.awareness.permissions import permission_manager
        g = default_connector_registry.get("google")
        det = g.get_account_detail(account_id)

        dlg = QDialog(self)
        dlg.setWindowTitle(f"Manage Permissions — {det.get('label', account_id)}")
        dlg.resize(560, 420)
        dlg.setStyleSheet(WHITE_WORKSPACE_QSS)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)

        hdr = QLabel(
            f"<b>{det.get('label')} ({det.get('email')})</b><br>"
            f"Mapped Chrome Profile: <b>{det.get('chrome_profile')}</b> · Overall Status: <b>{det.get('status')}</b>"
        )
        hdr.setWordWrap(True)
        lay.addWidget(hdr)

        if account_id == "college":
            perm_box = QFrame()
            perm_box.setObjectName("WhiteCard")
            pb_lay = QVBoxLayout(perm_box)
            pb_lay.addWidget(QLabel("<b>College Data & Permission Controls</b>"))
            for perm, label in (
                ("EMAIL_READ", "Gmail Read-Only (Notice & Inbox Sync)"),
                ("CALENDAR_READ", "Google Calendar Read-Only (Academic Events)"),
                ("DRIVE_READ", "Google Drive Metadata Read-Only"),
                ("CALENDAR_WRITE", "Google Calendar Write (Approval-Gated)"),
            ):
                cb = QCheckBox(label)
                cb.setChecked(permission_manager.is_granted(perm))
                cb.toggled.connect(lambda checked, p=perm: (permission_manager.set_permission(p, bool(checked)), self._invalidate_google_cache(), self.refresh_accounts(force_refresh=True)))
                pb_lay.addWidget(cb)
            lay.addWidget(perm_box)

        svc_box = QFrame()
        svc_box.setObjectName("WhiteCard")
        sb_lay = QVBoxLayout(svc_box)
        sb_lay.addWidget(QLabel("<b>Individual Service Authorization</b>"))
        for kind, title_s in (("gmail", "Gmail"), ("calendar_read", "Calendar"), ("drive", "Drive")):
            row = QHBoxLayout()
            sv_st = str((det.get("services") or {}).get(title_s) or "AUTHORIZATION_REQUIRED")
            lbl = QLabel(f"<b>{title_s}:</b> {sv_st}")
            row.addWidget(lbl, 1)
            b_auth = QPushButton("Authorize / Reconnect")
            b_auth.clicked.connect(lambda _=False, k=kind: self._connect_google_ui(account_id, kind=k))
            b_rev = QPushButton("Revoke")
            def _revoke_one(_=False, k=kind):
                if account_id == "personal":
                    g.disconnect_personal(k)
                else:
                    from actions.college_intelligence import get_college_intelligence
                    get_college_intelligence().disconnect_google(k)
                self._invalidate_google_cache()
                self.refresh_accounts(force_refresh=True)
                self._refresh_mail_ui()
                dlg.accept()
            b_rev.clicked.connect(_revoke_one)
            row.addWidget(b_auth)
            row.addWidget(b_rev)
            sb_lay.addLayout(row)
        lay.addWidget(svc_box)

        scopes_lbl = QLabel("<b>Active Granted Scopes:</b> " + (", ".join(det.get("scopes") or []) or "None saved yet"))
        scopes_lbl.setWordWrap(True)
        scopes_lbl.setStyleSheet(f"color:{PALETTE['text_secondary']}; font-size:8.5pt;")
        lay.addWidget(scopes_lbl)

        close_b = QPushButton("Close")
        close_b.clicked.connect(dlg.accept)
        lay.addWidget(close_b)
        dlg.exec()
        self._invalidate_google_cache()
        self.refresh_accounts(force_refresh=True)

    def _open_add_google_wizard(self, initial_account_id: str = "personal") -> None:
        from core.connectors import default_connector_registry
        from agent.awareness.permissions import permission_manager
        from actions.chrome_profile import open_url_in_chrome_profile, resolve_chrome_profile_for_role
        g = default_connector_registry.get("google")

        dlg = QDialog(self)
        dlg.setWindowTitle("Add Account → Google — J.A.R.V.I.S Account Separation")
        dlg.resize(620, 480)
        dlg.setStyleSheet(WHITE_WORKSPACE_QSS)
        outer = QVBoxLayout(dlg)
        outer.setSpacing(10)

        step_banner = QLabel("<b>Add Google Account</b> · Choose Account Role")
        step_banner.setObjectName("StatusBadge")
        outer.addWidget(step_banner)

        stack = QStackedWidget()
        outer.addWidget(stack, 1)

        # Step 0: Account Role (Personal vs College)
        p0 = QWidget()
        l0 = QVBoxLayout(p0)
        l0.addWidget(QLabel("<b>Step 1 · Choose Personal or College Google Account</b>"))
        from core.user_storage import default_college_email, default_personal_email
        _p_w = default_personal_email() or "Personal Mail, Calendar, Drive"
        _c_w = default_college_email() or "University Mail, Lectures, Drive"
        role_combo = QComboBox()
        role_combo.addItem(f"Personal Google — {_p_w}", "personal")
        role_combo.addItem(f"SNU College Google — {_c_w}", "college")
        if initial_account_id == "college":
            role_combo.setCurrentIndex(1)
        l0.addWidget(role_combo)
        role_info = QLabel(
            "• Personal and College use strictly separate Chrome profiles, DPAPI token vaults, Mail caches, Calendar caches, and Drive caches.\n"
            "• Read-only permissions only — drafts and invites ALWAYS wait in Outbox (5s hold) for explicit approval.\n"
            "• Importing a client JSON alone NEVER marks an account as Connected until Google OAuth + API verification pass."
        )
        role_info.setWordWrap(True)
        role_info.setStyleSheet(f"background:{PALETTE['secondary_bg']}; border:1px solid {PALETTE['border']}; border-radius:8px; padding:10px;")
        l0.addWidget(role_info)
        l0.addStretch(1)
        stack.addWidget(p0)

        # Step 1: Select Services & Approve Permissions
        p1 = QWidget()
        l1 = QVBoxLayout(p1)
        l1.addWidget(QLabel("<b>Step 2 · Select Google Services to Authorize</b>"))
        cb_gmail = QCheckBox("Gmail (Read-Only Inbox & Thread Intelligence)")
        cb_cal = QCheckBox("Google Calendar (Read-Only Schedule & Conflicts)")
        cb_drive = QCheckBox("Google Drive (Read-Only Metadata & Documents)")
        plan = g.get_reconnect_plan(initial_account_id) if g and hasattr(g, "get_reconnect_plan") else {}
        svc_states = plan.get("services") or {}
        needs = set(plan.get("needs_reconnect") or [])
        cb_gmail.setChecked(("gmail" in needs) or not needs)
        cb_cal.setChecked(("calendar_read" in needs))
        cb_drive.setChecked(("drive" in needs))
        if svc_states.get("Gmail") in ("READ_VERIFIED", "AUTHORIZATION_SAVED"):
            cb_gmail.setText("Gmail (Verified & Preserved — leave unchecked unless re-granting)")
        elif svc_states.get("Gmail") in ("RECONNECT_ACCOUNT_REQUIRED", "AUTHORIZATION_REQUIRED", "OAUTH_INVALID_SCOPE"):
            cb_gmail.setText("Gmail (Reconnect Recommended — restores Personal Gmail)")
        if svc_states.get("Drive") in ("READ_VERIFIED", "AUTHORIZATION_SAVED"):
            cb_drive.setText("Google Drive (Verified & Preserved — leave unchecked unless re-granting)")
        elif svc_states.get("Drive") in ("RECONNECT_ACCOUNT_REQUIRED", "AUTHORIZATION_REQUIRED", "OAUTH_INVALID_SCOPE"):
            cb_drive.setText("Google Drive (Reconnect Recommended — restores Personal Drive)")
        if svc_states.get("Calendar") == "OAUTH_INVALID_SCOPE":
            cb_cal.setText("Google Calendar (Reconnect Recommended — tick Calendar checkbox on Google consent)")
        elif svc_states.get("Calendar") in ("RECONNECT_ACCOUNT_REQUIRED", "AUTHORIZATION_REQUIRED"):
            cb_cal.setText("Google Calendar (Reconnect Recommended — restores Personal Calendar)")
        l1.addWidget(cb_gmail)
        l1.addWidget(cb_cal)
        l1.addWidget(cb_drive)
        college_perm_note = QLabel("")
        college_perm_note.setWordWrap(True)
        college_perm_note.setStyleSheet(f"background:{PALETTE['secondary_bg']}; border:1px solid {PALETTE['border']}; border-radius:8px; padding:10px;")
        l1.addWidget(college_perm_note)
        l1.addStretch(1)
        stack.addWidget(p1)

        # Step 2: Preflight Client Check, Google Cloud Helper & Sign in with Google
        p2 = QWidget()
        l2 = QVBoxLayout(p2)
        l2.addWidget(QLabel("<b>Step 3 · Verify Desktop OAuth Client & Sign In with Google</b>"))
        preflight_lbl = QLabel("Checking OAuth client configuration...")
        preflight_lbl.setWordWrap(True)
        preflight_lbl.setStyleSheet(f"background:{PALETTE['canvas_bg']}; border:1px solid {PALETTE['border']}; border-radius:8px; padding:10px;")
        l2.addWidget(preflight_lbl)

        tool_row = QHBoxLayout()
        b_cloud = QPushButton("Open Google Cloud Credentials (Chrome)")
        b_imp = QPushButton("Import Desktop OAuth JSON")
        b_recheck = QPushButton("Re-check OAuth Client")
        tool_row.addWidget(b_cloud)
        tool_row.addWidget(b_imp)
        tool_row.addWidget(b_recheck)
        l2.addLayout(tool_row)
        l2.addStretch(1)
        stack.addWidget(p2)

        # Step 3: Live Verification Result
        p3 = QWidget()
        l3 = QVBoxLayout(p3)
        l3.addWidget(QLabel("<b>Step 4 · Authorization & Live Read-Only API Verification</b>"))
        result_box = QTextEdit()
        result_box.setReadOnly(True)
        l3.addWidget(result_box, 1)
        stack.addWidget(p3)

        nav = QHBoxLayout()
        b_back = QPushButton("← Back")
        b_next = QPushButton("Next → Select Services")
        b_next.setObjectName("PrimaryBtn")
        b_close = QPushButton("Close")
        nav.addWidget(b_back)
        nav.addStretch(1)
        nav.addWidget(b_next)
        nav.addWidget(b_close)
        outer.addLayout(nav)

        def _selected_services() -> List[str]:
            svcs = []
            if cb_gmail.isChecked():
                svcs.append("gmail")
            if cb_cal.isChecked():
                svcs.append("calendar_read")
            if cb_drive.isChecked():
                svcs.append("drive")
            return svcs or ["gmail"]

        def _refresh_step2(run_remote: bool = True) -> None:
            aid = role_combo.currentData()
            det = g.get_account_detail(aid, check_client_remote=run_remote)
            if not det.get("client_configured"):
                preflight_lbl.setText(
                    f"Account: {det.get('email')} · Chrome Profile: {det.get('chrome_profile')}\n"
                    "Status: OAUTH_CONFIGURATION_REQUIRED — Import a Google Cloud Desktop App OAuth JSON (`client_secret_*.json`).\n\n"
                    "Google Cloud Checklist:\n"
                    "1) Audience = External (Testing mode) and BOTH your personal and college accounts added under Test users.\n"
                    "2) Gmail API, Calendar API & Drive API enabled.\n"
                    "3) OAuth Client ID type = Desktop app."
                )
            elif det.get("client_valid") is False:
                err_i = det.get("last_error_info") or {}
                preflight_lbl.setText(
                    f"Account: {det.get('email')} · Project #{det.get('client_project_num') or '?'}\n"
                    f"Exact Blocker: {err_i.get('title', det.get('last_error'))}\n"
                    f"{err_i.get('message', '')}\n\n"
                    f"Action Required: {err_i.get('next_action', 'Create & import a new Desktop App OAuth JSON.')}"
                )
            else:
                preflight_lbl.setText(
                    f"Ready for Google OAuth Consent!\n"
                    f"Account: {det.get('email')} · Chrome Profile: {det.get('chrome_profile')} · Client Project #{det.get('client_project_num') or 'Active'}\n"
                    f"Selected Services: {', '.join(_selected_services())}\n\n"
                    "Reminder: Ensure your email is listed under Audience -> Test users in Google Cloud Console before approving consent."
                )

        def _refresh_nav() -> None:
            idx = stack.currentIndex()
            aid = role_combo.currentData()
            step_banner.setText(
                [
                    "Step 1/4 · Choose Google Account Role (Personal vs College)",
                    f"Step 2/4 · Select Services ({aid.title()} Google)",
                    f"Step 3/4 · OAuth Client Check & Sign in ({aid.title()} Google)",
                    f"Step 4/4 · Verification & Connected Status ({aid.title()} Google)",
                ][idx]
            )
            b_back.setEnabled(idx > 0)
            if idx == 0:
                b_next.setText("Next → Select Services")
                b_next.setEnabled(True)
            elif idx == 1:
                if aid == "college":
                    college_perm_note.setText(
                        "Approving selected services for College Google updates JARVIS College permissions cleanly:\n"
                        f"• EMAIL_READ={'ON' if permission_manager.is_granted('EMAIL_READ') else 'will enable if checked'}\n"
                        f"• CALENDAR_READ={'ON' if permission_manager.is_granted('CALENDAR_READ') else 'will enable if checked'}\n"
                        f"• DRIVE_READ={'ON' if permission_manager.is_granted('DRIVE_READ') else 'will enable if checked'}"
                    )
                else:
                    college_perm_note.setText("Personal Google uses isolated Personal tokens in your mapped Chrome profile.")
                b_next.setText("Next → Check OAuth Client")
                b_next.setEnabled(True)
            elif idx == 2:
                b_next.setText("Sign in with Google → Verify Connection")
                b_next.setEnabled(True)
            else:
                b_next.setText("Retry Authorization")
                b_next.setEnabled(True)

        def _open_cloud_console():
            aid = role_combo.currentData()
            rp = resolve_chrome_profile_for_role(aid)
            open_url_in_chrome_profile(
                str(rp.get("display_name") or "Default"),
                "https://console.cloud.google.com/apis/credentials",
                profile_dir=str(rp.get("dir_name") or ("Default" if aid == "personal" else "Profile 5")),
            )

        def _launch_connect_flow():
            aid = role_combo.currentData()
            svcs = _selected_services()
            if aid == "college":
                perm_map = {"gmail": "EMAIL_READ", "calendar_read": "CALENDAR_READ", "drive": "DRIVE_READ"}
                for s in svcs:
                    permission_manager.set_permission(perm_map[s], True)
            stack.setCurrentIndex(3)
            _refresh_nav()
            result_box.setPlainText(
                f"Opening legitimate Google authorization in mapped Chrome profile for {aid} ({', '.join(svcs)})...\n"
                "Please approve permissions in Chrome, then wait for real read-only API verification to complete."
            )
            b_next.setEnabled(False)
            def _after(_res, data, failed, friendly, next_act):
                b_next.setEnabled(True)
                lines = [friendly]
                if next_act:
                    lines.append(f"\nNext Action: {next_act}")
                svc_map = data.get("services") or {}
                if svc_map:
                    lines.append("\nPer-Service API Verification:")
                    for k, v in svc_map.items():
                        st = v.get("status") if isinstance(v, dict) else v
                        cnt = f" ({v.get('item_count')} items)" if isinstance(v, dict) and v.get("item_count") is not None else ""
                        lines.append(f"  • {k}: {st}{cnt}")
                result_box.setPlainText("\n".join(lines))
            self._run_google_card_op(aid, f"Connect {aid.title()} Google", lambda: g.connect_and_verify(aid, svcs), on_finished=_after)

        b_cloud.clicked.connect(_open_cloud_console)
        b_imp.clicked.connect(lambda: self._import_google_json_ui(role_combo.currentData(), on_finished=lambda *_: _refresh_step2(run_remote=False)))
        b_recheck.clicked.connect(lambda: _refresh_step2(run_remote=True))
        b_back.clicked.connect(lambda: (stack.setCurrentIndex(max(0, stack.currentIndex() - 1)), _refresh_nav()))
        b_close.clicked.connect(dlg.accept)

        def _on_next():
            idx = stack.currentIndex()
            if idx == 0:
                stack.setCurrentIndex(1)
                _refresh_nav()
            elif idx == 1:
                stack.setCurrentIndex(2)
                _refresh_nav()
                _refresh_step2(run_remote=True)
            else:
                _launch_connect_flow()

        b_next.clicked.connect(_on_next)
        _refresh_nav()
        dlg.exec()
        self._invalidate_google_cache()
        self.refresh_accounts(force_refresh=True)
        self._refresh_mail_ui()

    def _open_connections_dialog(self) -> None:
        from connections_ui import ConnectionsDialog
        dlg = getattr(self, "_connections_dialog", None)
        if dlg is None:
            dlg = self._connections_dialog = ConnectionsDialog(self)
        dlg.refresh()
        dlg.exec()
        self._invalidate_google_cache()
        self.refresh_accounts(force_refresh=True)
        self._refresh_mail_ui()

    def _show_college_intelligence(self) -> None:
        from college_ui import CollegeDialog
        dialog = getattr(self, "_college_dialog", None)
        if dialog is None:
            dialog = self._college_dialog = CollegeDialog(self)
        dialog.show()
        dialog.raise_()

    def _dispatch_command(self, text: str) -> None:
        self.switch_section(0)
        self.chat_input.setText(text)
        self.send_chat_command()

    def refresh_outbox(self) -> None:
        from core.outbox import get_outbox_queue
        q = get_outbox_queue()
        items = q.list_items()
        pending = sum(1 for i in items if i["status"] == "PENDING_APPROVAL")
        self.outbox_badge_btn.setText(f"Outbox ({pending})")
        if not hasattr(self, "outbox_list"):
            return
        self.outbox_list.clear()
        for i in items:
            li = QListWidgetItem(f"[{i['status']}] {i['kind']} -> {i['recipient']} | {i['subject']} ({i['item_id']})")
            li.setData(Qt.ItemDataRole.UserRole, i["item_id"])
            self.outbox_list.addItem(li)

    def _on_outbox_selected(self, cur: Optional[QListWidgetItem], _prev=None) -> None:
        if not cur:
            return
        iid = str(cur.data(Qt.ItemDataRole.UserRole) or "")
        self._selected_outbox_id = iid
        from core.outbox import get_outbox_queue
        item = get_outbox_queue().get_item(iid)
        if item:
            self.outbox_preview.setPlainText(
                f"Source: {item.source} | Kind: {item.kind} | Status: {item.status}\n"
                f"To: {item.recipient} | Subject: {item.subject}\n"
                f"Hash: {item.content_hash[:16]}... | Consequence: External send waits explicit approval\n"
                f"---\n{item.body}"
            )

    def _edit_selected_outbox(self) -> None:
        iid = self._selected_outbox_id or (self.outbox_list.currentItem().data(Qt.ItemDataRole.UserRole) if self.outbox_list.currentItem() else None)
        if not iid:
            return
        from core.outbox import get_outbox_queue
        q = get_outbox_queue()
        item = q.get_item(iid)
        if not item:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Edit Draft {iid}")
        lay = QFormLayout(dlg)
        ed_rec = QLineEdit(item.recipient)
        ed_subj = QLineEdit(item.subject)
        ed_body = QTextEdit()
        ed_body.setPlainText(item.body)
        lay.addRow("Recipient:", ed_rec)
        lay.addRow("Subject:", ed_subj)
        lay.addRow("Body:", ed_body)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(dlg.accept)
        box.rejected.connect(dlg.reject)
        lay.addRow(box)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            updated = q.edit_draft(iid, recipient=ed_rec.text().strip(), subject=ed_subj.text().strip(), body=ed_body.toPlainText())
            self.outbox_status.setText(f"Draft updated; new approval hash {updated.content_hash[:12]}.")
            self.refresh_outbox()

    def _approve_selected_outbox(self) -> None:
        cur = self.outbox_list.currentItem()
        if not cur:
            return
        iid = cur.data(Qt.ItemDataRole.UserRole)
        from core.outbox import get_outbox_queue
        q = get_outbox_queue()
        tok = q.get_approval_token(iid)
        item = q.get_item(iid)
        if not tok or not item:
            self.outbox_status.setText("Item no longer eligible for approval.")
            return
        if QMessageBox.question(self, "Confirm Outbound Dispatch", f"Approve 5-second send hold?\nTo: {item.recipient}\nSubject: {item.subject}") != QMessageBox.StandardButton.Yes:
            return
        q.hold_for_undo(iid, tok, hold_sec=5.0, expected_hash=item.content_hash)
        self._pending_undo_item_id = iid
        self._pending_undo_meta = (tok, item.content_hash)
        self.outbox_status.setText(f"Holding {iid} for 5s undo — click 'Undo Last Hold' to cancel.")
        self._undo_timer.start(5000)
        self.refresh_outbox()

    def _undo_last_hold(self) -> None:
        if not self._pending_undo_item_id:
            return
        self._undo_timer.stop()
        from core.outbox import get_outbox_queue
        ok = get_outbox_queue().undo_hold(self._pending_undo_item_id)
        self.outbox_status.setText(f"Undid hold on {self._pending_undo_item_id}: {ok}")
        self._pending_undo_item_id = None
        self._pending_undo_meta = None
        self.refresh_outbox()

    def _dispatch_outbox_item(self, item) -> Dict[str, Any]:
        kind = str(getattr(item, "kind", "") or "").lower()
        if "whatsapp" in kind:
            from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
            return windows_whatsapp_desktop_executor.execute_send_message(item.recipient, item.body)
        return {"success": False, "error": f"No live outbound executor configured for outbox kind '{kind}'."}

    def _finalize_undo_hold(self) -> None:
        iid = self._pending_undo_item_id
        meta = getattr(self, "_pending_undo_meta", None)
        self._pending_undo_item_id = None
        self._pending_undo_meta = None
        if iid:
            if meta and len(meta) == 2:
                tok, expected_hash = meta
                try:
                    from core.outbox import get_outbox_queue
                    res = get_outbox_queue().approve_and_execute(iid, tok, self._dispatch_outbox_item, expected_hash=expected_hash)
                    msg = res.get("message") or res.get("error") or ("Executed" if res.get("success") else "Held approval failed")
                    self.outbox_status.setText(f"Hold complete for {iid}: {msg}")
                except Exception as exc:
                    self.outbox_status.setText(f"Hold complete for {iid}; dispatch note: {exc}")
            else:
                self.outbox_status.setText(f"Hold complete for {iid}; approved.")
            self.refresh_outbox()

    def _discard_selected_outbox(self) -> None:
        cur = self.outbox_list.currentItem()
        if cur:
            from core.outbox import get_outbox_queue
            get_outbox_queue().discard_item(cur.data(Qt.ItemDataRole.UserRole))
            self.refresh_outbox()


    def _probe_diagnostics_background(self) -> Dict[str, Any]:
        """Collect OS memory, GPU VRAM, warm Ollama models, Tri-Model tags/ps, and mic readout safely off the GUI thread."""
        probe: Dict[str, Any] = {"ts": time.time(), "warm_models": [], "vram_text": "VRAM: checking", "mic": "checking"}
        try:
            from core.smart_model_router import get_smart_model_router
            router = get_smart_model_router()
            snap = router.get_dashboard_snapshot(live_probe=True)
            ps_list = snap.get("models") or []
            probe["warm_models"] = [
                f"{m['name']}({m['vram_gb']}GB)" if m.get("vram_gb") else m["name"]
                for m in ps_list if m.get("loaded")
            ]
            vram = snap.get("vram") or {}
            if vram.get("total_mb"):
                probe["vram_text"] = f"VRAM: {vram.get('used_mb', 0)}/{vram['total_mb']} MB"
        except Exception:
            probe["warm_models"] = []
        if probe["vram_text"] == "VRAM: checking":
            try:
                import subprocess
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                cp = subprocess.run(
                    ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=1.0, creationflags=flags,
                )
                if cp.returncode == 0 and cp.stdout.strip():
                    parts = [p.strip() for p in cp.stdout.strip().splitlines()[0].split(",")]
                    if len(parts) >= 2:
                        probe["vram_text"] = f"VRAM: {parts[0]}/{parts[1]} MB"
            except Exception:
                probe["vram_text"] = "VRAM: n/a"
        try:
            import sounddevice as _sd
            dev = _sd.query_devices(kind="input")
            probe["mic"] = str(dev.get("name") or "Ready")[:34] if isinstance(dev, dict) else "Ready"
        except Exception:
            probe["mic"] = "Unavailable"
        return probe

    def _collect_diagnostics_snapshot(self, *, allow_heavy_import: bool = True) -> str:
        """Build a clean, secret-redacted multi-line Section-11 runtime diagnostics summary."""
        import re as _re
        import ctypes as _ctypes
        from core.runtime_supervisor import get_runtime_supervisor, redact_secrets
        from core.ai_multitier_engine import get_ai_engine
        from core.tool_registry import default_tool_registry

        tools_loaded = "core.register_tools" in sys.modules
        if tools_loaded or allow_heavy_import:
            from core.register_tools import default_tool_registry as _reg_tools
            tool_cnt = len(_reg_tools.list_tools())
        else:
            tool_cnt = max(len(default_tool_registry.list_tools()), 31)

        sup_rep = get_runtime_supervisor().get_full_report()
        subs = sup_rep.get("subsystems", {}) or {}
        tripped = [k for k, v in subs.items() if isinstance(v, dict) and v.get("circuit_breaker_tripped")]
        degraded = [f"{k}:{v.get('state')}" for k, v in subs.items() if isinstance(v, dict) and v.get("state") not in ("HEALTHY", None)]
        last_errs = [
            redact_secrets(f"{k}={v.get('last_error')}")
            for k, v in subs.items()
            if isinstance(v, dict) and v.get("last_error")
        ]
        ai_tel = get_ai_engine().get_routing_telemetry()
        ai_mode = str(ai_tel.get("ai_mode") or "hybrid")
        gen_model = str(ai_tel.get("general_model") or "llama3.1:8b")
        cloud_model = str(ai_tel.get("cloud_model") or "gemini-3.5-flash-lite")

        # Google Personal / College cached status + auth check
        g_pers, g_col = "UNKNOWN", "UNKNOWN"
        g_det = getattr(self, "_cached_google_details", None)
        if isinstance(g_det, tuple) and len(g_det) >= 2:
            g_pers = str((g_det[0] or {}).get("status") or "UNKNOWN").upper()
            g_col = str((g_det[1] or {}).get("status") or "UNKNOWN").upper()
        wa_state = "CHECK_HUB"
        wa_row = (getattr(self, "_cached_connector_rows", None) or {}).get("whatsapp")
        if isinstance(wa_row, tuple) and wa_row:
            wa_state = str(wa_row[0])

        auth_needed = any(
            s in ("RECONNECT_REQUIRED", "RECONNECT_ACCOUNT_REQUIRED", "AUTH_REQUIRED", "EXPIRED")
            for s in (g_pers, g_col)
        )
        if tripped or any(isinstance(v, dict) and v.get("state") in ("DEGRADED", "OFFLINE", "FAILED") for v in subs.values()):
            overall = "DEGRADED"
        elif auth_needed:
            overall = "AUTH_REQUIRED"
        elif subs:
            overall = "HEALTHY"
        else:
            overall = "READY"

        # LLM provider status (Gemini sole-LLM; legacy Ollama disabled by default)
        ol_line = "LLM: Gemini"
        avg_lat_txt = "Lat: n/a"
        try:
            from config import get_runtime_config as _grc
            _rc = _grc()
            _lp = str(_rc.get("llm_provider", "gemini")).strip().lower()
            _oe = bool(_rc.get("ollama_enabled", False)) and _lp != "gemini"
            if not _oe:
                ol_line = f"LLM: Gemini ({cloud_model}) · Ollama: Disabled"
            else:
                import core.ollama_health_manager as _ohm
                mgr = getattr(_ohm, "_HEALTH_MGR_INSTANCE", None) or getattr(_ohm, "_health_mgr_instance", None)
                if mgr is not None:
                    hud = mgr.get_hud_status()
                    p50 = (hud.get("latency") or {}).get("p50_ms")
                    ol_line = f"Ollama: {hud.get('status')} ({hud.get('model_count', 0)} models" + (f", p50={p50}ms)" if p50 else ")")
                    if p50:
                        avg_lat_txt = f"AI p50: {p50}ms"
                elif isinstance(subs.get("OLLAMA"), dict):
                    ol_sub = subs["OLLAMA"]
                    ol_line = f"Ollama: {ol_sub.get('state', 'READY')}"
                    avg_lat_val = ol_sub.get("avg_latency_ms") or ol_sub.get("last_latency_ms")
                    if avg_lat_val:
                        avg_lat_txt = f"AI avg: {avg_lat_val}ms"
        except Exception:
            pass

        probe = getattr(self, "_diag_probe_cache", None) or {}
        warm_list = probe.get("warm_models") or []
        warm_txt = f"Warm: {', '.join(warm_list)}" if warm_list else "Warm: Idle (0 loaded)"
        mic_txt = str(probe.get("mic") or ("Ready" if not self.muted else "Muted"))
        vram_txt = str(probe.get("vram_text") or "VRAM: checking")

        # OS RAM & process RSS (fast non-blocking read)
        mem_txt = "RAM: n/a"
        try:
            class _MSEX(_ctypes.Structure):
                _fields_ = [
                    ("dwLength", _ctypes.c_ulong), ("dwMemoryLoad", _ctypes.c_ulong),
                    ("ullTotalPhys", _ctypes.c_ulonglong), ("ullAvailPhys", _ctypes.c_ulonglong),
                    ("ullTotalPageFile", _ctypes.c_ulonglong), ("ullAvailPageFile", _ctypes.c_ulonglong),
                    ("ullTotalVirtual", _ctypes.c_ulonglong), ("ullAvailVirtual", _ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", _ctypes.c_ulonglong),
                ]
            ms = _MSEX()
            ms.dwLength = _ctypes.sizeof(_MSEX)
            if _ctypes.windll.kernel32.GlobalMemoryStatusEx(_ctypes.byref(ms)):
                used_gb = (ms.ullTotalPhys - ms.ullAvailPhys) / (1024.0 ** 3)
                tot_gb = ms.ullTotalPhys / (1024.0 ** 3)
                mem_txt = f"RAM: {used_gb:.1f}/{tot_gb:.1f}GB ({ms.dwMemoryLoad}%)"
        except Exception:
            pass

        proc_txt = ""
        try:
            import psutil as _ps
            rss_mb = int(_ps.Process().memory_info().rss / (1024 * 1024))
            cpu_pct = _ps.cpu_percent(interval=None)
            proc_txt = f" · CPU: {cpu_pct:.0f}% · RSS: {rss_mb}MB"
        except Exception:
            pass

        startup_txt = "Boot: n/a"
        for mod_name in ("main", "__main__"):
            mod_obj = sys.modules.get(mod_name)
            get_sm = getattr(mod_obj, "get_startup_metrics", None) if mod_obj is not None else None
            if callable(get_sm):
                sm = get_sm() or {}
                if sm.get("ui_visible_ms"):
                    startup_txt = f"Boot: {sm['ui_visible_ms']:.0f}ms"
                    if sm.get("boot_ready_ms"):
                        startup_txt += f"/{sm['boot_ready_ms']:.0f}ms"
                    break

        # Active background QThread workers on workspace
        bg_jobs = [
            a for a in (
                "_worker", "_mail_sync_job", "_proactive_job", "_studio_job",
                "_research_job", "_coding_job", "_stock_job", "_diag_job",
            )
            if self._safe_job_running(a)
        ]
        motion_diag = self._motion.diagnostics() if hasattr(self, "_motion") else {}
        hz_txt = f"Display: {motion_diag.get('hz', 60):.0f}Hz (p95={motion_diag.get('p95_ms', 0.0)}ms, drops={motion_diag.get('dropped_frames', 0)})"
        col_mon = "Active" if getattr(self, "_proactive_enabled", False) else "Paused"
        has_cloud = bool(self._cached_gemini_key_present)
        cloud_txt = f"Gemini ({cloud_model}): {'Ready' if has_cloud else 'Key Missing'}"
        breaker_txt = f"Tripped: {', '.join(tripped)}" if tripped else "Breakers: Closed"
        err_txt = f" · Issue: {last_errs[0][:65]}" if last_errs else ""
        sub_txt = f" · Degraded: {', '.join(degraded[:3])}" if degraded else ""
        vram_short = vram_txt.replace("VRAM: ", "VRAM:").replace(" MB", "MB")

        summary = (
            f"Overall: {overall} · Tools: {tool_cnt} · AI: {ai_mode} ({gen_model}) · {cloud_txt}\n"
            f"{ol_line} · {warm_txt} · {avg_lat_txt} · {breaker_txt}{sub_txt}{err_txt}\n"
            f"Voice: Charon ({getattr(self, '_voice_state_text', 'Idle')}) · Mic: {mic_txt[:22]} · WhatsApp: {wa_state}\n"
            f"Google Personal: {g_pers} · Google College: {g_col} · College Monitor: {col_mon} · Workers: {len(bg_jobs)}\n"
            f"{mem_txt}{proc_txt} · {vram_short} · {startup_txt} · {hz_txt}"
        )
        summary = redact_secrets(summary)
        summary = _re.sub(r"token", "cred", summary, flags=_re.IGNORECASE)
        self._diag_snapshot_cache = summary
        return summary

    def _refresh_ai_models_ui(self) -> None:
        """Render non-blocking Tri-Model Router controls, live status, and 3-model table."""
        if getattr(self, "_shutting_down", False) or not hasattr(self, "ai_models_table"):
            return
        try:
            from core.smart_model_router import get_smart_model_router
            from core.runtime_supervisor import redact_secrets
            router = get_smart_model_router()
            snap = router.get_dashboard_snapshot(live_probe=False)
            cur_mode = snap.get("mode", "auto")
            cur_cloud = snap.get("cloud_policy", "hybrid")

            for mk, btn in getattr(self, "ai_mode_buttons", {}).items():
                btn.setObjectName("PrimaryBtn" if mk == cur_mode else "")
                btn.style().unpolish(btn)
                btn.style().polish(btn)

            for pk, btn in getattr(self, "cloud_policy_buttons", {}).items():
                btn.setObjectName("PrimaryBtn" if pk == cur_cloud else "")
                btn.style().unpolish(btn)
                btn.style().polish(btn)

            vram = snap.get("vram") or {}
            ram = snap.get("ram") or {}
            vram_s = f"{vram.get('used_mb', 0)}/{vram.get('total_mb', 0)} MB" if vram.get("total_mb") else "checking"
            ram_s = f"{ram.get('used_gb', 0)}/{ram.get('total_gb', 0)} GB ({ram.get('ram_pct', 0)}%)" if ram.get("total_gb") else "n/a"
            sw_s = f"{snap['model_switch_ms']}ms" if snap.get("model_switch_ms") else "0ms"
            ttft_s = f"{snap['ttft_ms']}ms" if snap.get("ttft_ms") else "n/a"
            lat_s = f"{snap['last_response_ms']}ms" if snap.get("last_response_ms") else "n/a"
            ol_state = "DISABLED (Gemini sole-LLM)"
            try:
                from config import get_runtime_config as _grc2
                _rc2 = _grc2()
                if bool(_rc2.get("ollama_enabled", False)) and str(_rc2.get("llm_provider", "gemini")).lower() != "gemini":
                    from core.ollama_health_manager import get_health_manager
                    ol_state = get_health_manager().get_status()
            except Exception:
                pass

            tel_txt = (
                f"ACTIVE MODEL: {snap.get('active_model')} · AUTO ROUTING STATUS: {snap.get('auto_routing_status')} ({cur_cloud.upper()})\n"
                f"OLLAMA HEALTH: {ol_state} · GPU VRAM USAGE: {vram_s} · SYSTEM RAM USAGE: {ram_s}\n"
                f"MODEL SWITCH TIME: {sw_s} · FIRST-TOKEN (TTFT) {ttft_s} · LAST RESPONSE LATENCY: {lat_s}"
            )
            self.ai_models_telemetry_lbl.setText(redact_secrets(tel_txt))

            rows = snap.get("models") or []
            self.ai_models_table.setRowCount(len(rows))
            for idx, m in enumerate(rows):
                residency = f"LOADED ({m.get('vram_gb', 0)}GB)" if m.get("loaded") else "UNLOADED"
                last_inf = f"{m['last_inference_ms']}ms" if m.get("last_inference_ms") else "—"
                ttft_m = f"{m['last_ttft_ms']}ms" if m.get("last_ttft_ms") else "—"
                tps_m = f" ({m['last_tok_per_sec']}t/s)" if m.get("last_tok_per_sec") else ""
                err_s = redact_secrets(m.get("last_error") or "None")[:48]
                cells = [
                    f"{m.get('name')} ({m.get('digest', '')})",
                    str(m.get("availability", "READY")),
                    str(m.get("role", "")),
                    residency,
                    str(m.get("request_state", "IDLE")),
                    f"{last_inf} / {ttft_m}{tps_m}",
                    f"{m.get('vram_gb') or 0}GB / {m.get('size_gb', 0)}GB",
                    err_s,
                ]
                for col, val in enumerate(cells):
                    self.ai_models_table.setItem(idx, col, QTableWidgetItem(val))
        except Exception as exc:
            if hasattr(self, "ai_models_telemetry_lbl"):
                self.ai_models_telemetry_lbl.setText(f"AI Models telemetry unavailable: {str(exc)[:90]}")

    def _select_ai_model_mode_ui(self, mode_key: str) -> None:
        from core.smart_model_router import get_smart_model_router
        try:
            mode = get_smart_model_router().set_mode(mode_key, persist=True)
            self._push_notification("AI Model Mode Updated", f"Active routing mode set to: {mode.upper()}")
        except Exception as exc:
            self._push_notification("AI Model Mode Error", str(exc)[:100])
        self._refresh_ai_models_ui()
        self._refresh_diagnostics_ui()

    def _select_ai_cloud_policy_ui(self, policy_key: str) -> None:
        from core.smart_model_router import get_smart_model_router
        try:
            pol = get_smart_model_router().set_cloud_policy(policy_key, persist=True)
            self._push_notification("AI Cloud Policy Updated", f"Cloud policy set to: {pol.upper()}")
        except Exception as exc:
            self._push_notification("AI Policy Error", str(exc)[:100])
        self._refresh_ai_models_ui()
        self._refresh_diagnostics_ui()
        self._refresh_voice_ui_light()
        self._refresh_privacy_indicator_ui()

    def _refresh_privacy_indicator_ui(self, *, mic_active: Optional[bool] = None, cam_active: Optional[bool] = None, screen_active: Optional[bool] = None) -> None:
        lbl = getattr(self, "privacy_indicator_lbl", None)
        if lbl is None or sip.isdeleted(lbl):
            return
        # Permission is not a device activity signal.
        if mic_active is None:
            mic_active = not bool(getattr(self, "muted", True))
        if cam_active is not None:
            self._camera_in_use = cam_active
        if screen_active is not None:
            self._screen_in_use = screen_active
        cam_active = getattr(self, "_camera_in_use", False)
        screen_active = getattr(self, "_screen_in_use", False)
        active = [tag for tag, on in (("MIC", mic_active), ("CAM", cam_active), ("SCR", screen_active)) if on]
        if active:
            lbl.setText(f"● LIVE: {'+'.join(active)}")
            lbl.setStyleSheet(
                "color: #991B1B; font-size: 8.5pt; font-weight: 700; "
                "padding: 3px 8px; border: 1px solid #FCA5A5; border-radius: 10px; background: #FEF2F2;"
            )
        else:
            lbl.setText("● MIC/CAM/SCR: OFF")
            lbl.setStyleSheet(
                f"color: {PALETTE['text_secondary']}; font-size: 8.5pt; font-weight: 600; "
                f"padding: 3px 8px; border: 1px solid {PALETTE['border']}; border-radius: 10px; background: #F8FAFC;"
            )

    def _open_restore_backup_dialog(self) -> None:
        from PyQt6.QtWidgets import QFileDialog, QInputDialog, QMessageBox
        from core.storage_security import list_backups, restore_from_backup
        from core.user_storage import profile_root
        start_dir = str(profile_root())
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Data File to Restore Backup For", start_dir, "JSON Files (*.json)"
        )
        if not selected:
            return
        target = Path(selected).resolve()
        if not target.is_relative_to(Path(start_dir).resolve()) or ".jarvis_backups" in target.parts or target.suffix.lower() != ".json":
            QMessageBox.warning(self, "Restore blocked", "Select a JSON data file in this profile.")
            return
        backups = [b for b in list_backups(target) if b.get("valid")]
        if not backups:
            QMessageBox.information(self, "No Valid Backups", f"No verified backups found for:\n{selected}")
            return
        labels = [f"{b.get('created_iso')} ({b.get('size_bytes')} B) — {Path(b['path']).name}" for b in backups]
        choice, ok = QInputDialog.getItem(self, "Restore from Backup", "Choose verified backup:", labels, 0, False)
        if not ok or not choice:
            return
        chosen = backups[labels.index(choice)]
        confirm = QMessageBox.question(
            self,
            "Confirm Restore",
            f"Restore {Path(selected).name} from {chosen.get('created_iso')}?\nThe current file will be quarantined first.",
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        try:
            res = restore_from_backup(selected, chosen["path"])
            QMessageBox.information(
                self,
                "Backup Restored",
                f"Restored {Path(res['path']).name}\nSHA-256: {res['sha256'][:16]}…",
            )
            self._push_notification("Backup Restored", f"Restored {Path(selected).name} cleanly.")
        except Exception as exc:
            QMessageBox.critical(self, "Restore Failed", f"Could not restore backup: {type(exc).__name__}: {exc}")

    def _warm_selected_ai_model_ui(self) -> None:
        if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
            return
        if self._safe_job_running("_ai_warm_job"):
            return
        if hasattr(self, "ai_models_telemetry_lbl"):
            self.ai_models_telemetry_lbl.setText("Warming selected Ollama model asynchronously in background...")
        from college_ui import CollegeOperation

        def _do_warm():
            from core.smart_model_router import get_smart_model_router
            from core.ollama_provider import generate_ollama_response, get_available_ollama_models
            router = get_smart_model_router()
            target = router.get_preferred_prewarm_model(get_available_ollama_models())
            res = generate_ollama_response(
                prompt="Ready?",
                system_prompt="Reply OK.",
                model=target,
                num_predict=4,
                timeout=35.0,
            )
            probes = self._probe_diagnostics_background()
            return {"target": target, "res": res, "probes": probes}

        op = CollegeOperation(_do_warm, self)
        self._ai_warm_job = op

        def _done(res):
            if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                return
            data = res.get("data") if isinstance(res, dict) else {}
            if isinstance(data, dict) and isinstance(data.get("probes"), dict):
                self._diag_probe_cache = data["probes"]
            target = (data or {}).get("target") or "model"
            ok = bool(((data or {}).get("res") or {}).get("success"))
            self._push_notification(
                "Model Warm Complete" if ok else "Model Warm Issue",
                f"'{target}' loaded in VRAM and ready." if ok else f"Could not warm '{target}'.",
            )
            self._refresh_ai_models_ui()
            self._refresh_diagnostics_ui()

        op.completed.connect(_done)
        op.finished.connect(lambda _op=op: self._clear_job_ref("_ai_warm_job", _op))
        op.finished.connect(op.deleteLater)
        op.start()

    def _retry_failed_ai_model_ui(self) -> None:
        try:
            from core.smart_model_router import get_smart_model_router
            get_smart_model_router().reset_failed_models()
        except Exception:
            pass
        self._run_system_health_probe_ui()

    def _refresh_diagnostics_ui(self) -> None:
        """Render non-blocking runtime health, Ollama/AI routing telemetry, hardware pressure, and breaker state."""
        lbl = getattr(self, "diag_summary_lbl", None)
        if lbl is None or getattr(self, "_shutting_down", False) or sip.isdeleted(lbl):
            return
        now = time.monotonic()
        if (now - float(getattr(self, "_diag_last_ts", 0.0))) < 4.0 and bool(lbl.text()):
            return
        self._diag_last_ts = now
        try:
            is_offscreen = QApplication.platformName().lower() == "offscreen"
            heavy_ready = ("core.register_tools" in sys.modules) and ("core.runtime_supervisor" in sys.modules)
            if heavy_ready or is_offscreen:
                lbl.setText(self._collect_diagnostics_snapshot(allow_heavy_import=True))
                self._refresh_ai_models_ui()
                return
            lbl.setText(self._collect_diagnostics_snapshot(allow_heavy_import=False))
            self._refresh_ai_models_ui()
            if not self._safe_job_running("_diag_refresh_job"):
                from college_ui import CollegeOperation

                def _bg_load():
                    probes = self._probe_diagnostics_background()
                    from core.register_tools import default_tool_registry as _dtreg
                    from core.ai_multitier_engine import get_ai_engine as _gaie
                    from core.runtime_supervisor import get_runtime_supervisor as _grs
                    _ = len(_dtreg.list_tools())
                    _gaie().get_routing_telemetry()
                    _grs().get_full_report()
                    return probes

                op = CollegeOperation(_bg_load, self)
                self._diag_refresh_job = op

                def _done(res):
                    if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                        return
                    data = res.get("data") if isinstance(res, dict) else None
                    if isinstance(data, dict):
                        self._diag_probe_cache = data
                    lbl_inner = getattr(self, "diag_summary_lbl", None)
                    if lbl_inner is not None and not sip.isdeleted(lbl_inner):
                        lbl_inner.setText(self._collect_diagnostics_snapshot(allow_heavy_import=True))
                    self._refresh_ai_models_ui()

                op.completed.connect(_done)
                op.finished.connect(lambda _op=op: self._clear_job_ref("_diag_refresh_job", _op))
                op.finished.connect(op.deleteLater)
                op.start()
        except Exception as exc:
            lbl.setText(f"Diagnostics snapshot unavailable: {str(exc)[:90]}")

    def _unload_idle_vram_ui(self) -> None:
        """Unload idle Ollama models from VRAM/RAM asynchronously without interrupting active work."""
        if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
            return
        if self._safe_job_running("_diag_unload_job"):
            return
        if hasattr(self, "diag_summary_lbl") and self.diag_summary_lbl is not None:
            self.diag_summary_lbl.setText("Releasing idle Ollama models from VRAM / RAM...")
        from college_ui import CollegeOperation

        def _do_unload():
            from core.ollama_provider import unload_idle_models
            unloaded = unload_idle_models(timeout=2.0)
            probes = self._probe_diagnostics_background()
            return {"unloaded": unloaded, "probes": probes}

        op = CollegeOperation(_do_unload, self)
        self._diag_unload_job = op

        def _done(res):
            if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                return
            data = res.get("data") if isinstance(res, dict) else {}
            if isinstance(data, dict) and isinstance(data.get("probes"), dict):
                self._diag_probe_cache = data["probes"]
            unloaded = (data or {}).get("unloaded") or []
            self._push_notification(
                "VRAM Released",
                f"Unloaded idle models: {', '.join(unloaded)}" if unloaded else "No idle Ollama models were loaded.",
            )
            self._refresh_diagnostics_ui()

        op.completed.connect(_done)
        op.finished.connect(lambda _op=op: self._clear_job_ref("_diag_unload_job", _op))
        op.finished.connect(op.deleteLater)
        op.start()

    def _run_system_health_probe_ui(self) -> None:
        """Run RuntimeSupervisor self-healing probe asynchronously without freezing the GUI."""
        if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
            return
        if self._safe_job_running("_diag_job"):
            return
        if hasattr(self, "diag_summary_lbl") and self.diag_summary_lbl is not None:
            self.diag_summary_lbl.setText("Running non-blocking system health probe...")
        from college_ui import CollegeOperation
        from core.runtime_supervisor import get_runtime_supervisor

        def _probe_all():
            sup = get_runtime_supervisor()
            res = sup.trigger_self_healing_pass()
            try:
                from config import get_runtime_config as _grc3
                _rc3 = _grc3()
                if bool(_rc3.get("ollama_enabled", False)) and str(_rc3.get("llm_provider", "gemini")).lower() != "gemini":
                    from core.ollama_health_manager import get_health_manager
                    hm = get_health_manager()
                    hm._run_check()
                    if hm.is_healthy():
                        sup.record_success("OLLAMA", provider="Ollama Local", latency_ms=0.0)
                else:
                    sup.record_success("CLOUD_PROVIDER", provider=f"Gemini ({_rc3.get('text_model', 'gemini-3.5-flash-lite')})", latency_ms=0.0)
            except Exception:
                pass
            probes = self._probe_diagnostics_background()
            return {"res": res, "probes": probes}

        op = CollegeOperation(_probe_all, self)
        self._diag_job = op

        def _done(res):
            if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                return
            data = res.get("data") if isinstance(res, dict) else None
            if isinstance(data, dict) and isinstance(data.get("probes"), dict):
                self._diag_probe_cache = data["probes"]
            self._refresh_diagnostics_ui()

        op.completed.connect(_done)
        op.finished.connect(lambda _op=op: self._clear_job_ref("_diag_job", _op))
        op.finished.connect(op.deleteLater)
        op.start()

    def _reset_circuit_breakers_ui(self) -> None:
        """Manually reset any tripped subsystem circuit breakers and refresh diagnostics readout."""
        try:
            from core.runtime_supervisor import get_runtime_supervisor
            sup = get_runtime_supervisor()
            rep = sup.get_full_report()
            for name in list((rep.get("subsystems") or {}).keys()):
                sup.reset_circuit_breaker(name)
        except Exception:
            pass
        self._refresh_diagnostics_ui()

    def _refresh_voice_ui_light(self) -> None:
        if not hasattr(self, "voice_select"):
            return
        try:
            from core.anika_voice import active_voice, saved_voice_settings
            import core.tts_engine as _te
            from core.ai_policy import is_cloud_ai_allowed
            from config import get_api_key
            sv = saved_voice_settings()
            idx = self.voice_select.findData(sv.voice)
            if idx >= 0 and self.voice_select.currentIndex() != idx:
                self.voice_select.setCurrentIndex(idx)
            vol = int(sv.volume or 85)
            if self.voice_vol_spin.value() != vol:
                self.voice_vol_spin.setValue(vol)
            eng = getattr(_te, "_GLOBAL_TTS_ENGINE", None)
            route = eng.diagnostics() if eng is not None else {"state": "Idle", "provider": "Charon Ready", "format": "24kHz PCM16"}
            cloud_ok = is_cloud_ai_allowed()
            has_key = self._cached_gemini_key_present
            if has_key is None and cloud_ok:
                if QApplication.platformName() == "offscreen":
                    has_key = bool(get_api_key())
                    self._cached_gemini_key_present = has_key
                else:
                    if not (getattr(self, "_voice_key_job", None) and self._voice_key_job.isRunning()):
                        from college_ui import CollegeOperation
                        self._voice_key_job = CollegeOperation(lambda: bool(get_api_key()), self)

                        def _done_vk(res):
                            self._cached_gemini_key_present = bool(res.get("data")) if isinstance(res, dict) else False
                            self._refresh_voice_ui_light()

                        self._voice_key_job.completed.connect(_done_vk)
                        self._voice_key_job.start()
                    has_key = True  # Optimistic non-blocking render until async credential probe returns
            from core.ai_policy import is_cloud_ai_allowed, is_explicit_local_only
            mode = (
                "Silent — Local Only (outbound blocked, no fallback voice)"
                if is_explicit_local_only()
                else ("Silent — Cloud AI off (text only, no fallback voice)" if not cloud_ok
                      else ("Gemini Charon Ready" if has_key else "Silent — Gemini API key missing"))
            )
            self.voice_status_label.setText(
                f"Active voice: {active_voice().upper()} · {mode} · Output state: {route.get('state')} · Last: {route.get('provider') or 'Ready'} ({route.get('format') or '24kHz PCM16'})"
            )
            self.voice_pill.setText(self._voice_display_label())
            from agent.awareness.permissions import permission_manager, privacy_mode_manager
            for cb, val in (
                (getattr(self, "screen_access_cb", None), permission_manager.is_granted("SCREEN_ACCESS")),
                (getattr(self, "camera_access_cb", None), permission_manager.is_granted("CAMERA_ACCESS")),
                (getattr(self, "privacy_pause_cb", None), privacy_mode_manager.is_privacy_mode_active()),
            ):
                if cb is not None:
                    cb.blockSignals(True)
                    cb.setChecked(bool(val))
                    cb.blockSignals(False)
        except Exception as exc:
            self.voice_status_label.setText(f"Voice status unavailable: {exc}")

    def _toggle_awareness_permission_ui(self, perm: str, enabled: bool) -> None:
        try:
            from agent.awareness.permissions import permission_manager
            saved = permission_manager.set_permission(perm, bool(enabled))
            if not saved:
                self._preference_save_error = "PermissionSaveFailed"
                if enabled and perm == "SCREEN_ACCESS":
                    from agent.awareness.screen_provider import screen_provider
                    screen_provider.disable()
                elif enabled and perm == "CAMERA_ACCESS":
                    from agent.awareness.camera_provider import camera_provider
                    camera_provider.disable()
                self._push_notification("Awareness Permission", f"{perm.replace('_', ' ').title()}: Save failed (unsaved); staying safe.")
                return
            if perm == "SCREEN_ACCESS":
                from agent.awareness.screen_provider import screen_provider
                if enabled:
                    screen_provider.enable()
                else:
                    screen_provider.disable()
            elif perm == "CAMERA_ACCESS":
                from agent.awareness.camera_provider import camera_provider
                if enabled:
                    camera_provider.enable()
                else:
                    camera_provider.disable()
            self._preference_save_error = None
            self._push_notification("Awareness Permission", f"{perm.replace('_', ' ').title()}: {'Enabled' if enabled else 'Disabled'}")
            self._refresh_privacy_indicator_ui()
        except Exception as exc:
            self._preference_save_error = type(exc).__name__
            logger.warning("operation=awareness_toggle phase=save outcome=error exception_class=%s", type(exc).__name__)
            self._push_notification("Awareness Permission", f"{perm.replace('_', ' ').title()}: Failed to save preference (unsaved).")
            self._refresh_privacy_indicator_ui()

    def _toggle_privacy_pause_ui(self, paused: bool) -> None:
        try:
            from agent.awareness.permissions import privacy_mode_manager
            privacy_mode_manager.set_privacy_mode(bool(paused))
            self._push_notification("Privacy Mode", "Awareness & Screen capture PAUSED." if paused else "Privacy Pause resumed.")
            self._refresh_privacy_indicator_ui()
        except Exception as exc:
            self._preference_save_error = type(exc).__name__
            logger.warning("operation=privacy_toggle phase=apply outcome=error exception_class=%s", type(exc).__name__)
            try:
                from agent.awareness.permissions import privacy_mode_manager
                privacy_mode_manager.set_privacy_mode(True)
            except Exception:
                pass
            self._push_notification("Privacy Mode", "Privacy state failed to update (unsaved); keeping capture paused.")
            self._refresh_privacy_indicator_ui()

    def _refresh_voice_ui(self) -> None:
        from college_ui import CollegeOperation
        from connections_ui import ConnectionsDialog
        if getattr(self, "_voice_job", None) and self._voice_job.isRunning():
            return
        self.voice_status_label.setText("Checking audio hardware and Gemini Live / Charon routing...")
        self._voice_job = CollegeOperation(ConnectionsDialog._voice_status, self)
        self._voice_job.completed.connect(
            lambda res: self.voice_status_label.setText(str(res.get("data") or res.get("error") or ""))
        )
        self._voice_job.start()

    def _save_voice_settings_ui(self) -> None:
        from core.anika_voice import VoiceSettings, saved_voice_settings, save_voice_settings
        cur = saved_voice_settings()
        settings = VoiceSettings(
            str(self.voice_select.currentData() or "original"),
            cur.preview,
            int(self.voice_vol_spin.value()),
        )
        ok = save_voice_settings(settings)
        self._refresh_voice_ui_light()
        self._push_notification("Voice Settings", "Voice settings saved." if ok else "Failed to save voice settings.")

    def _test_voice_speaker_ui(self) -> None:
        from core.tts_engine import get_tts_engine
        queued = get_tts_engine().speak(
            "Namaste! Charon voice pipeline connected hai, aur natural Hinglish audio active hai.",
            source="diagnostics",
        )
        self.voice_status_label.setText(
            "Speaker test queued (Charon only). Click Refresh Audio after playback completes."
            if queued
            else "Could not queue speaker test."
        )

    def _stop_voice_ui(self) -> None:
        from core.tts_engine import get_tts_engine
        get_tts_engine().stop()
        self._refresh_voice_ui_light()

    def _open_ai_mode_dialog_ui(self) -> None:
        from connections_ui import ConnectionsDialog
        dlg = getattr(self, "_connections_dialog", None)
        if dlg is None:
            dlg = self._connections_dialog = ConnectionsDialog(self)
        dlg._show_ai_mode()
        self._refresh_voice_ui_light()

    def _open_gemini_key_dialog_ui(self) -> None:
        from connections_ui import ConnectionsDialog
        dlg = getattr(self, "_connections_dialog", None)
        if dlg is None:
            dlg = self._connections_dialog = ConnectionsDialog(self)
        dlg._save_gemini_key()
        self._refresh_voice_ui_light()

    def refresh_rules(self) -> None:
        from core.rules_engine import get_rules_engine
        self.rules_list.clear()
        for r in get_rules_engine().list_rules():
            st_lbl = "ACTIVE" if r.get("enabled", True) else "PAUSED"
            li = QListWidgetItem(f"[{st_lbl}] [{r['action_type']}] {r['name']} (triggers={r['trigger_count']}) — {r.get('natural_language', '')}")
            li.setData(Qt.ItemDataRole.UserRole, dict(r))
            self.rules_list.addItem(li)

    def _create_rule_from_ui(self) -> None:
        nl = self.rule_nl_input.text().strip()
        if nl:
            from core.rules_engine import get_rules_engine
            get_rules_engine().create_rule_from_text(nl)
            self.rule_nl_input.clear()
            self.refresh_rules()

    def _selected_rule_dict(self) -> Optional[Dict[str, Any]]:
        cur = self.rules_list.currentItem()
        data = cur.data(Qt.ItemDataRole.UserRole) if cur else None
        if isinstance(data, dict):
            return data
        if isinstance(data, str):
            return {"rule_id": data, "enabled": True, "name": data, "natural_language": ""}
        return None

    def _dry_run_selected_rule(self) -> None:
        rule = self._selected_rule_dict()
        if rule:
            from core.rules_engine import get_rules_engine
            rep = get_rules_engine().dry_run(str(rule["rule_id"]), {"trigger_type": "email_received", "sender": "prof@university.invalid", "subject": "Lab update", "body": "Reminder"})
            QMessageBox.information(self, "Rule Dry Run Preview", json.dumps(rep, indent=2))

    def _toggle_selected_rule(self) -> None:
        rule = self._selected_rule_dict()
        if not rule:
            return
        from core.rules_engine import get_rules_engine
        get_rules_engine().set_rule_enabled(str(rule["rule_id"]), not bool(rule.get("enabled", True)))
        self.refresh_rules()

    def _edit_selected_rule(self) -> None:
        rule = self._selected_rule_dict()
        if not rule:
            return
        new_nl, ok = QInputDialog.getText(
            self,
            f"Edit Rule — {rule.get('name', '')}",
            "Natural language rule:",
            text=str(rule.get("natural_language") or rule.get("name") or ""),
        )
        if ok and new_nl.strip():
            from core.rules_engine import get_rules_engine
            get_rules_engine().update_rule(str(rule["rule_id"]), name=new_nl.strip()[:60], natural_language=new_nl.strip())
            self.refresh_rules()

    def _delete_selected_rule(self) -> None:
        rule = self._selected_rule_dict()
        if not rule:
            return
        reply = QMessageBox.question(self, "Delete Rule", f"Delete automation rule '{rule.get('name')}'?")
        if reply == QMessageBox.StandardButton.Yes:
            from core.rules_engine import get_rules_engine
            get_rules_engine().delete_rule(str(rule["rule_id"]))
            self.refresh_rules()

    def _populate_mcp_tokens(self, tokens: List[Dict[str, Any]]) -> None:
        self.mcp_tokens_list.setUpdatesEnabled(False)
        try:
            self.mcp_tokens_list.clear()
            for t in tokens:
                st = "REVOKED" if t.get("revoked") else "ACTIVE"
                li = QListWidgetItem(f"[{st}] {t['label']} ({t['token_id']})")
                li.setData(Qt.ItemDataRole.UserRole, t["token_id"])
                self.mcp_tokens_list.addItem(li)
        finally:
            self.mcp_tokens_list.setUpdatesEnabled(True)

    def refresh_mcp_ui(self) -> None:
        if "jarvis_api.mcp_server" in sys.modules:
            from jarvis_api.mcp_server import get_mcp_server
            tokens = list(get_mcp_server().list_tokens())
            self._mcp_tokens_cache = tokens
            self._mcp_loaded_once = True
            self._populate_mcp_tokens(tokens)
            return
        raw_mcp = safe_read_json(profile_root() / "mcp" / "tokens.json", default={}) or {}
        t_map = raw_mcp.get("tokens", {}) if isinstance(raw_mcp, dict) else {}
        tokens = [
            {
                "token_id": v.get("token_id", tid),
                "label": v.get("label", "External Client"),
                "scopes": list(v.get("scopes") or []),
                "revoked": bool(v.get("revoked", False)),
                "created_at": v.get("created_at"),
            }
            for tid, v in t_map.items()
            if isinstance(v, dict)
        ]
        self._mcp_tokens_cache = tokens
        self._mcp_loaded_once = True
        self._populate_mcp_tokens(tokens)

    def _issue_mcp_token_ui(self) -> None:
        label, ok = QInputDialog.getText(self, "Scoped MCP Token", "Client label:")
        if ok and label.strip():
            from jarvis_api.mcp_server import get_mcp_server
            tok = get_mcp_server().issue_token(label.strip())
            QMessageBox.information(self, "MCP Token Issued", f"Token ID: {tok['token_id']}\nBearer Token:\n{tok['bearer_token']}")
            self.refresh_mcp_ui()

    def _revoke_selected_mcp_token(self) -> None:
        cur = self.mcp_tokens_list.currentItem()
        tid = cur.data(Qt.ItemDataRole.UserRole) if cur else None
        if tid:
            from jarvis_api.mcp_server import get_mcp_server
            get_mcp_server().revoke_token(str(tid))
            self.refresh_mcp_ui()

    def _save_student_profile_ui(self) -> None:
        try:
            from core.profile_manager import save_student_profile
            saved = save_student_profile(
                self.profile_name_edit.text(),
                self.profile_roll_edit.text(),
                self.profile_courses_edit.text(),
            )
            self.profile_name_edit.setText(saved.get("name", ""))
            self.profile_roll_edit.setText(saved.get("roll_number", ""))
            self.profile_courses_edit.setText(", ".join(saved.get("course_codes") or []))
            self.profile_status_lbl.setText(
                f"Profile saved ({saved.get('roll_number') or 'no roll'}, {len(saved.get('course_codes') or [])} courses)."
            )
        except Exception as exc:
            self.profile_status_lbl.setText(f"Could not save profile: {type(exc).__name__}")

    def _push_notification(self, title: str, msg: str) -> None:
        self._notifications.insert(0, {"title": title, "msg": msg, "ts": time.time()})
        self._notifications = self._notifications[:20]
        self.bell_btn.setText(f"🔔 ({len(self._notifications)})")

    def _show_notifications_menu(self) -> None:
        menu = QMenu(self)
        if not self._notifications:
            menu.addAction("No unread notices").setEnabled(False)
        else:
            for n in self._notifications[:6]:
                menu.addAction(f"{n['title']}: {n['msg']}")
            menu.addSeparator()
            menu.addAction("Clear all", self._clear_notifications)
        menu.exec(self.bell_btn.mapToGlobal(self.bell_btn.rect().bottomLeft()))

    def _clear_notifications(self) -> None:
        self._notifications.clear()
        self.bell_btn.setText("🔔 (0)")

    # ═══════════════════════════════════════════════════════════════════════════
    # CODING WORKSPACE & DEEP RESEARCH UI HANDLERS
    # ═══════════════════════════════════════════════════════════════════════════
    def _coding_inspect_repo(self) -> None:
        from core.coding_workspace import get_coding_workspace
        snap = get_coding_workspace().inspect_repo()
        self.coding_branch_badge.setText(f"Branch: {snap.get('branch', 'workspace')} · {len(snap.get('changed_files', []))} modified")
        self.coding_tree_list.clear()
        for entry in snap.get("entries", []):
            self.coding_tree_list.addItem(entry)
        self.coding_terminal_view.setPlainText("\n".join(snap.get("changed_files", [])) or "Working tree clean.")

    def _coding_git_diff(self) -> None:
        from core.coding_workspace import get_coding_workspace
        diff_txt = get_coding_workspace().git_diff_preview()
        self.coding_terminal_view.setPlainText(diff_txt)

    def _coding_on_item_clicked(self, item: QListWidgetItem) -> None:
        from core.coding_workspace import get_coding_workspace
        rel = item.text().strip()
        prev = get_coding_workspace().read_file_preview(rel)
        if prev.get("success"):
            if not prev.get("is_dir"):
                self._selected_coding_file = prev.get("rel_path") or rel
                self.coding_branch_badge.setText(f"File: {self._selected_coding_file}")
            self.coding_terminal_view.setPlainText(prev.get("content") or "")
        else:
            self.coding_terminal_view.setPlainText(prev.get("message") or "Unable to preview selected path.")

    def _coding_run_cmd(self, cmd: str) -> None:
        from college_ui import CollegeOperation
        from core.coding_workspace import get_coding_workspace
        cmd_s = str(cmd or "").strip()
        if not cmd_s or self._safe_job_running("_coding_job"):
            return
        self.coding_terminal_view.setPlainText(f"$ {cmd_s}\nRunning...")
        op = CollegeOperation(lambda: get_coding_workspace().run_safe_command(cmd_s), self)
        self._coding_job = op
        def _done(res):
            if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                return
            data = res.get("data") or {}
            rc = data.get("returncode")
            dur = data.get("duration")
            hdr = f"$ {cmd_s}  [exit={rc}, {dur:.2f}s]\n\n" if rc is not None and isinstance(dur, (int, float)) else ""
            self.coding_terminal_view.setPlainText(hdr + str(data.get("output") or res.get("error") or ""))
        op.completed.connect(_done)
        op.finished.connect(lambda _op=op: self._clear_job_ref("_coding_job", _op))
        op.finished.connect(op.deleteLater)
        op.start()

    def _coding_cancel_run(self) -> None:
        from core.coding_workspace import get_coding_workspace
        cancelled = get_coding_workspace().cancel_active()
        self.coding_terminal_view.append("\n[Cancelled active command]" if cancelled else "\n[No active process]")

    def _coding_ask_qwen(self) -> None:
        from college_ui import CollegeOperation
        from core.coding_workspace import get_coding_workspace
        if self._safe_job_running("_coding_job"):
            return
        prompt = self.coding_cmd_input.text().strip() or "Summarize current workspace repo health"
        self.coding_terminal_view.setPlainText("Routing to Qwen 2.5 7B...")
        op = CollegeOperation(lambda: get_coding_workspace().analyze_with_qwen(prompt), self)
        self._coding_job = op
        op.completed.connect(lambda res: None if (getattr(self, "_shutting_down", False) or sip.isdeleted(self)) else self.coding_terminal_view.setPlainText(str((res.get("data") or {}).get("analysis") or (res.get("data") or {}).get("error") or res.get("error") or "")))
        op.finished.connect(lambda _op=op: self._clear_job_ref("_coding_job", _op))
        op.finished.connect(op.deleteLater)
        op.start()

    def _coding_propose_fix(self) -> None:
        from college_ui import CollegeOperation
        from core.coding_workspace import get_coding_workspace
        if self._safe_job_running("_coding_job"):
            return
        rel = getattr(self, "_selected_coding_file", None) or ""
        prompt = self.coding_cmd_input.text().strip()
        self.coding_terminal_view.setPlainText(f"Analyzing {rel or 'recent changes'} with Qwen 2.5 7B (read-only proposal)...")
        op = CollegeOperation(lambda: get_coding_workspace().propose_bug_analysis(rel, prompt), self)
        self._coding_job = op
        def _done(res):
            if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                return
            data = res.get("data") or {}
            txt = data.get("analysis") or data.get("error") or res.get("error") or ""
            self.coding_terminal_view.setPlainText(f"[Qwen Bug/Patch Proposal — Approval Required Before Editing]\n\n{txt}")
        op.completed.connect(_done)
        op.finished.connect(lambda _op=op: self._clear_job_ref("_coding_job", _op))
        op.finished.connect(op.deleteLater)
        op.start()

    def _coding_apply_approved_edit(self) -> None:
        from core.coding_workspace import get_coding_workspace
        cw = get_coding_workspace()
        rel = getattr(self, "_selected_coding_file", None) or ""
        if not rel:
            chosen, ok = QInputDialog.getText(self, "Target File", "Relative file path inside workspace:")
            if not ok or not chosen.strip():
                return
            rel = chosen.strip()
        prev = cw.read_file_preview(rel, max_chars=40000)
        if not prev.get("success") or prev.get("is_dir"):
            QMessageBox.warning(self, "Coding Workspace", prev.get("message") or "Select a readable file first.")
            return
        updated, ok = QInputDialog.getMultiLineText(self, f"Approve Edit — {rel}", "Review or edit file contents before explicit confirmation:", prev.get("content", ""))
        if not ok:
            return
        confirm = QMessageBox.question(self, "Confirm Approved Edit", f"Write approved changes to '{rel}'? (Creates .jarvis_bak rollback backup)")
        if confirm != QMessageBox.StandardButton.Yes:
            return
        res = cw.apply_approved_edit(rel, updated, approved=True)
        if res.get("success"):
            self._selected_coding_file = rel
            self.coding_terminal_view.setPlainText(f"Approved edit written to {res.get('path')}\nRollback backup: {res.get('backup') or 'none'}")
        else:
            self.coding_terminal_view.setPlainText(res.get("message") or "Edit blocked.")

    def _coding_rollback_edit(self) -> None:
        from core.coding_workspace import get_coding_workspace
        cw = get_coding_workspace()
        rel = getattr(self, "_selected_coding_file", None) or ""
        if not rel:
            chosen, ok = QInputDialog.getText(self, "Rollback File", "Relative file path to restore from .jarvis_bak:")
            if not ok or not chosen.strip():
                return
            rel = chosen.strip()
        confirm = QMessageBox.question(self, "Confirm Rollback", f"Restore '{rel}' from its .jarvis_bak backup?")
        if confirm != QMessageBox.StandardButton.Yes:
            return
        res = cw.rollback_edit(rel)
        self.coding_terminal_view.setPlainText(f"Restored {res.get('restored')}" if res.get("success") else (res.get("message") or "Rollback failed."))

    def _coding_show_history(self) -> None:
        from core.coding_workspace import get_coding_workspace
        rows = get_coding_workspace().get_command_history(limit=12)
        if not rows:
            self.coding_terminal_view.setPlainText("No command execution receipts recorded yet.")
            return
        lines = []
        for row in reversed(rows):
            state = "PASS" if row.get("success") else "FAIL"
            ts = datetime.fromtimestamp(float(row.get("started_at") or time.time())).strftime("%H:%M:%S")
            dur = row.get("duration")
            dur_s = f"{dur:.2f}s" if isinstance(dur, (int, float)) else "—"
            lines.append(f"[{ts}] {state} (exit={row.get('returncode')}, {dur_s}) $ {row.get('command')}\n{(row.get('output') or '')[:400]}")
        self.coding_terminal_view.setPlainText("\n\n---\n\n".join(lines))

    def _research_index_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Authorize Folder for Local Indexing", str(Path.home()))
        if not folder:
            return
        from college_ui import CollegeOperation
        from core.research_agent import get_research_agent
        if self._safe_job_running("_research_job"):
            return
        self.research_status_badge.setText("Indexing...")
        self.loading_bar.show()
        op = CollegeOperation(lambda: get_research_agent().index_folder(folder), self)
        self._research_job = op

        def _done(res):
            if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                return
            self.loading_bar.hide()
            data = res.get("data") or {}
            self.research_status_badge.setText(f"Indexed {data.get('indexed', 0)} file(s)")
            self._render_search_cards_html(
                heading=f"Indexed Local Folder: {Path(folder).name}",
                provider_label="Local Hybrid Index (Offline-First)",
                items=[],
                empty_note=(
                    f"Indexed {data.get('indexed', 0)} new/updated file(s), "
                    f"skipped {data.get('skipped', 0)} unchanged. Total cached files: {data.get('total_cached', 0)}."
                ),
                error_note=str(data.get("error") or res.get("error") or "") if not data.get("success", True) else "",
            )

        op.completed.connect(_done)
        op.finished.connect(lambda _op=op: self._clear_job_ref("_research_job", _op))
        op.finished.connect(op.deleteLater)
        op.start()

    def _research_run_query(self) -> None:
        q = self.research_query_input.text().strip()
        if not q or self._safe_job_running("_research_job"):
            return
        self._record_recent_search(q)
        from college_ui import CollegeOperation
        from core.research_agent import get_research_agent
        self.research_status_badge.setText("Researching...")
        self.loading_bar.show()
        op = CollegeOperation(lambda: get_research_agent().research(q), self)
        self._research_job = op

        def _done(res):
            if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                return
            self.loading_bar.hide()
            data = res.get("data") or {}
            cites = data.get("citations") or []
            if data.get("cancelled"):
                self.research_status_badge.setText("Cancelled")
            else:
                self.research_status_badge.setText(f"{len(cites)} citations")
            err = str(res.get("error") or ("" if data.get("success", True) else data.get("summary") or ""))
            self._render_search_cards_html(
                heading=f"Deep Research: {q}",
                provider_label="Hybrid Local Index + Authorized Gmail",
                items=cites,
                empty_note="No matching citations found in indexed folders or mail. Index a study folder or run Web Search.",
                error_note=err,
            )

        op.completed.connect(_done)
        op.finished.connect(lambda _op=op: self._clear_job_ref("_research_job", _op))
        op.finished.connect(op.deleteLater)
        op.start()

    def _research_compare_docs(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select 2-4 Documents to Compare",
            str(Path.home()),
            "Documents (*.pdf *.docx *.pptx *.txt *.md *.csv);;All Files (*)",
        )
        if len(paths) < 2:
            if paths:
                self._render_search_cards_html(
                    heading="Document Comparison",
                    provider_label="Local Document Extractor",
                    items=[],
                    empty_note="Select at least two documents to compare.",
                )
            return
        from college_ui import CollegeOperation
        from core.research_agent import get_research_agent
        if self._safe_job_running("_research_job"):
            return
        topic = self.research_query_input.text().strip()
        self.research_status_badge.setText("Comparing...")
        self.loading_bar.show()
        op = CollegeOperation(lambda: get_research_agent().compare_documents(paths, topic=topic), self)
        self._research_job = op

        def _done(res):
            if getattr(self, "_shutting_down", False) or sip.isdeleted(self):
                return
            self.loading_bar.hide()
            data = res.get("data") or {}
            self.research_status_badge.setText("Compared" if data.get("success") else "Compare Failed")
            doc_cards = [
                {
                    "source_type": "document",
                    "title": doc.get("name"),
                    "path": doc.get("path"),
                    "unit": f"{doc.get('chars')} chars · {doc.get('chunks')} chunks",
                    "excerpt": f"Top terms: {', '.join(doc.get('top_terms') or [])} | {doc.get('excerpt') or ''}",
                }
                for doc in (data.get("documents") or [])
            ]
            err = "" if data.get("success") else str(data.get("message") or res.get("error") or "")
            self._render_search_cards_html(
                heading=str(data.get("summary") or "Document Comparison"),
                provider_label="Local Document Comparison",
                items=doc_cards,
                empty_note="No readable documents extracted.",
                error_note=err,
            )

        op.completed.connect(_done)
        op.finished.connect(lambda _op=op: self._clear_job_ref("_research_job", _op))
        op.finished.connect(op.deleteLater)
        op.start()

    def _research_show_history(self) -> None:
        from core.research_agent import get_research_agent
        rows = get_research_agent().list_history(limit=15)
        self.research_status_badge.setText(f"{len(rows)} History")
        hist_cards = [
            {
                "source_type": "history",
                "title": str(row.get("query") or ""),
                "unit": f"{row.get('citation_count', 0)} citations",
                "mtime": row.get("timestamp"),
                "excerpt": str(row.get("summary") or ""),
            }
            for row in reversed(rows)
        ]
        self._render_search_cards_html(
            heading="Saved Research History",
            provider_label="Local Profile History",
            items=hist_cards,
            empty_note="No saved research history yet.",
        )

    def _research_cancel(self) -> None:
        from core.research_agent import get_research_agent
        get_research_agent().cancel()
        self.loading_bar.hide()
        self.research_status_badge.setText("Cancelled")


def show_workspace_window() -> bool:
    """Raise the Workspace on the GUI thread, including requests from command workers."""
    global _WORKSPACE_SINGLETON
    app = QApplication.instance()
    if app is None:
        return False
    if _WORKSPACE_SINGLETON is None:
        if QThread.currentThread() != app.thread():
            return False
        _WORKSPACE_SINGLETON = WorkspaceWindow()
    _WORKSPACE_SINGLETON.runtime_raise.emit()
    return True


def create_production_workspace():
    global _WORKSPACE_SINGLETON
    from core.profile_manager import get_profile_metadata
    from core.security import default_security_manager

    # Do NOT enable global AA_ShareOpenGLContexts: inline web panels isolate via WA_NativeWindow
    # to avoid D3D11/SkSurface shared-context Read conflicts without altering global GPU settings.
    app = QApplication.instance() or QApplication(sys.argv)
    if (app.style().objectName() if app.style() else "").lower() != "fusion":
        app.setStyle("Fusion")
    if _WORKSPACE_SINGLETON is not None and _WORKSPACE_SINGLETON._production:
        return app, _WORKSPACE_SINGLETON
    window = _WORKSPACE_SINGLETON or WorkspaceWindow()
    _WORKSPACE_SINGLETON = window
    window._production = True
    app.aboutToQuit.connect(window._prepare_app_shutdown)
    from core.smoke_isolation import active as isolated
    metadata = get_profile_metadata()
    if isolated() or metadata.get("microphone_enabled") is not True or not (profile_root() / "settings" / "profile.json").is_file():
        window.muted = True
    else:
        window._display_mute(window.muted)
    default_security_manager.set_confirmation_callback(window._request_security_confirm)
    # Paint Pure-White workspace immediately before starting background timers or heavy College imports.
    window.showMaximized() if window._maximized_on_open else window.show()
    try:
        app.processEvents()
    except Exception:
        pass
    from core.scheduled_whatsapp import poll
    window._scheduled_timer = QTimer(window)
    window._scheduled_timer.timeout.connect(poll)
    if not isolated():
        window._scheduled_timer.start(5000)
    app.aboutToQuit.connect(window._scheduled_timer.stop)

    def _start_college_deferred() -> None:
        if isolated():
            return
        if getattr(window, "_shutting_down", False) or getattr(window, "_explicit_quit", False):
            return
        try:
            from actions.college_intelligence import get_college_intelligence
            college = get_college_intelligence()
            college.start(hud=lambda message: window.write_log("COLLEGE: " + message))
            app.aboutToQuit.connect(college.shutdown)
        except Exception:
            import logging
            logging.getLogger(__name__).warning("College monitoring initialization failed", exc_info=True)

    if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
        _start_college_deferred()
    else:
        QTimer.singleShot(0, _start_college_deferred)
    try:
        from core.orb_companion import Companion
        window.companion = Companion(window)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Floating orb unavailable; Workspace remains active")
    return app, window


if __name__ == "__main__":
    from main import main
    main()
