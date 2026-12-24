"""core/technical_hud.py
ARGUS-inspired Technical Mode HUD overlay for JARVIS (Aurora Glass v4 cohesive styling).

Features:
  - Frameless, translucent, draggable, resizable, DPI-aware, multi-monitor safe.
  - Adjustable opacity slider, compact/fullscreen toggle, optional click-through toggle.
  - Operating Mode switcher pills: Normal | Technical | Study | Core (subtle red accent).
  - Live real-time System Intelligence panel (adaptive timer stops completely when hidden -> 0% idle CPU/GPU!).
  - Native QSvgWidget Visual Intelligence diagram viewer + step-by-step narration controls
    connected cleanly to real Charon TTS `on_complete` events (Pause/Resume/Repeat/Skip/Stop).
"""
from __future__ import annotations

import ctypes
import logging
from typing import Optional

from PyQt6.QtCore import QByteArray, QPoint, QPropertyAnimation, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizeGrip,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core.operating_modes import (
    MODE_CORE,
    MODE_NORMAL,
    MODE_STUDY,
    MODE_TECHNICAL,
    get_operating_mode_manager,
)
from core.system_intelligence import collect_snapshot
from core.visual_intelligence import VisualAnswer, generate_visual_answer

logger = logging.getLogger("JARVIS.TechnicalHUD")


class TechnicalHUDWindow(QWidget):
    """Lightweight event-driven Aurora Glass Technical Mode / Study / Core overlay."""

    mode_changed = pyqtSignal(str)
    _step_advance_sig = pyqtSignal(int)
    _telemetry_ready_sig = pyqtSignal(object)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("JARVIS — Technical Intelligence HUD")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(620, 440)
        self.resize(900, 620)

        self._drag_offset: Optional[QPoint] = None
        self._click_through = False
        self._is_fullscreen = False
        self._mode = MODE_TECHNICAL
        self._visual: Optional[VisualAnswer] = None
        self._step_idx = 0
        self._narration_paused = False
        self._narration_active = False
        self._narration_token = 0
        self._telemetry_busy = False
        self._closed = False

        self._fade_anim: Optional[QPropertyAnimation] = None
        self._telemetry_timer = QTimer(self)
        self._telemetry_timer.setInterval(2000)  # Adaptive: runs ONLY while visible!
        self._telemetry_timer.timeout.connect(self._refresh_telemetry)
        self._step_advance_sig.connect(self._on_voice_step_finished)
        self._telemetry_ready_sig.connect(self._apply_telemetry_snapshot)

        self._build_ui()
        self.apply_mode(MODE_TECHNICAL)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)

        self._card = QFrame(self)
        self._card.setObjectName("HudCard")
        outer.addWidget(self._card)

        root = QVBoxLayout(self._card)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        # Header + mode pills + controls
        hdr = QHBoxLayout()
        self._title_lbl = QLabel("JARVIS · Technical Mode")
        self._title_lbl.setFont(QFont("Segoe UI", 13, QFont.Weight.DemiBold))
        hdr.addWidget(self._title_lbl)
        hdr.addStretch(1)

        self._mode_btns = {}
        for mid, label in (
            (MODE_NORMAL, "Normal"),
            (MODE_TECHNICAL, "Technical"),
            (MODE_STUDY, "Study"),
            (MODE_CORE, "Core"),
        ):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c, m=mid: self._switch_mode_clicked(m))
            hdr.addWidget(btn)
            self._mode_btns[mid] = btn

        self._fs_btn = QPushButton("Expand")
        self._fs_btn.clicked.connect(self.toggle_fullscreen)
        hdr.addWidget(self._fs_btn)

        self._ct_btn = QPushButton("Click-Through")
        self._ct_btn.setCheckable(True)
        self._ct_btn.toggled.connect(self.set_click_through)
        hdr.addWidget(self._ct_btn)

        close_btn = QPushButton("Exit")
        close_btn.clicked.connect(self.close)
        hdr.addWidget(close_btn)
        root.addLayout(hdr)

        # Visual prompt bar
        bar = QHBoxLayout()
        self._prompt_in = QLineEdit()
        self._prompt_in.setPlaceholderText("Visualize a concept (e.g., binary search, recursion, stack vs heap, plot sin(x), cpu architecture)…")
        self._prompt_in.returnPressed.connect(self._on_visualize_clicked)
        bar.addWidget(self._prompt_in, 1)

        vis_btn = QPushButton("Visualize")
        vis_btn.clicked.connect(self._on_visualize_clicked)
        bar.addWidget(vis_btn)

        self._opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self._opacity_slider.setRange(55, 100)
        self._opacity_slider.setValue(96)
        self._opacity_slider.setFixedWidth(92)
        self._opacity_slider.setToolTip("HUD opacity")
        self._opacity_slider.valueChanged.connect(lambda v: self.setWindowOpacity(v / 100.0))
        bar.addWidget(self._opacity_slider)
        root.addLayout(bar)

        # Body: left = SVG diagram + narration steps, right = live hardware telemetry
        body = QHBoxLayout()
        body.setSpacing(12)

        left = QVBoxLayout()
        self._svg_widget = QSvgWidget()
        self._svg_widget.setMinimumHeight(250)
        left.addWidget(self._svg_widget, 1)

        self._step_lbl = QLabel("Ask for a technical diagram to render vector steps here.")
        self._step_lbl.setWordWrap(True)
        self._step_lbl.setStyleSheet("font-size: 10pt; color: #334155; padding: 6px 8px; background: rgba(255,255,255,0.75); border-radius: 10px;")
        left.addWidget(self._step_lbl)

        self._source_lbl = QLabel("")
        self._source_lbl.setStyleSheet("font-size: 8.5pt; color: #64748B;")
        left.addWidget(self._source_lbl)

        nav = QHBoxLayout()
        for text, fn in (
            ("Prev", self.prev_step),
            ("Narrate", self.start_voice_narration),
            ("Pause/Resume", self.toggle_pause_narration),
            ("Repeat", self.repeat_step),
            ("Next", self.next_step),
            ("Stop", self.stop_narration),
        ):
            b = QPushButton(text)
            b.clicked.connect(fn)
            nav.addWidget(b)
        left.addLayout(nav)
        body.addLayout(left, 3)

        right = QFrame()
        right.setObjectName("TelemetryCard")
        right.setMinimumWidth(245)
        rv = QVBoxLayout(right)
        rv.setContentsMargins(12, 10, 12, 10)
        rv.setSpacing(6)
        rtitle = QLabel("Live System Intelligence")
        rtitle.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
        rv.addWidget(rtitle)

        self._metrics_lbl = QLabel("Waiting for telemetry…")
        self._metrics_lbl.setWordWrap(True)
        self._metrics_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 8.8pt; color: #1E293B;")
        rv.addWidget(self._metrics_lbl)

        self._procs_lbl = QLabel("")
        self._procs_lbl.setWordWrap(True)
        self._procs_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 8pt; color: #475569;")
        rv.addWidget(self._procs_lbl, 1)
        body.addWidget(right, 1)
        root.addLayout(body, 1)

        # Corner resize grip
        grip_row = QHBoxLayout()
        self._status_lbl = QLabel("Read-only telemetry · Stops automatically when closed")
        self._status_lbl.setStyleSheet("font-size: 8pt; color: #64748B;")
        grip_row.addWidget(self._status_lbl)
        grip_row.addStretch(1)
        grip_row.addWidget(QSizeGrip(self))
        root.addLayout(grip_row)

    def apply_mode(self, mode_id: str) -> None:
        self._mode = mode_id
        spec = get_operating_mode_manager().spec(mode_id)
        accent = spec.accent_hex
        self._title_lbl.setText(f"JARVIS · {spec.label} Mode")
        if mode_id == MODE_CORE:
            bg_grad = "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 rgba(255,245,245,245), stop:1 rgba(254,226,226,242))"
            border = "rgba(220,38,38,110)"
        else:
            bg_grad = "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 rgba(226,245,255,244), stop:0.55 rgba(242,231,255,244), stop:1 rgba(230,250,240,244))"
            border = "rgba(132,117,186,105)"
        self._card.setStyleSheet(
            f"#HudCard {{ background: {bg_grad}; border: 1.5px solid {border}; border-radius: 18px; }}"
            f"#TelemetryCard {{ background: rgba(255,255,255,195); border: 1px solid rgba(148,163,184,90); border-radius: 14px; }}"
            f"QPushButton {{ background: rgba(255,255,255,220); color: #334155; border: 1px solid rgba(148,163,184,90); border-radius: 9px; padding: 5px 10px; font-weight: 600; }}"
            f"QPushButton:checked {{ background: {accent}; color: #FFFFFF; border-color: {accent}; }}"
            f"QLineEdit {{ background: rgba(255,255,255,235); border: 1px solid rgba(148,163,184,110); border-radius: 9px; padding: 6px 10px; color: #1E293B; }}"
        )
        for mid, btn in self._mode_btns.items():
            btn.setChecked(mid == mode_id)

    def _switch_mode_clicked(self, mode_id: str) -> None:
        get_operating_mode_manager().set_mode(mode_id)
        self.mode_changed.emit(mode_id)
        if mode_id == MODE_NORMAL:
            self.close()
        else:
            self.apply_mode(mode_id)

    def display_visual_answer(self, ans: VisualAnswer) -> None:
        self.stop_narration()
        self._visual = ans
        self._step_idx = 0
        if ans.svg_bytes:
            self._svg_widget.load(QByteArray(ans.svg_bytes))
        self._source_lbl.setText(f"Source: {ans.source_label}")
        self._render_current_step()

    def show_query(self, query: str) -> VisualAnswer:
        ans = generate_visual_answer(query)
        self._prompt_in.setText(query)
        self.display_visual_answer(ans)
        return ans

    def _on_visualize_clicked(self) -> None:
        q = self._prompt_in.text().strip()
        if q:
            self.show_query(q)

    def _render_current_step(self) -> None:
        if not self._visual:
            return
        if not self._visual.steps:
            self._step_lbl.setText(self._visual.explanation)
            return
        st = self._visual.steps[self._step_idx]
        self._step_lbl.setText(
            f"Step {self._step_idx + 1}/{len(self._visual.steps)} — {st.title}\n{st.narration}  [highlight: {st.highlight_id}]"
        )

    def prev_step(self) -> None:
        if self._visual and self._visual.steps:
            self._step_idx = max(0, self._step_idx - 1)
            self._render_current_step()

    def next_step(self) -> None:
        if self._visual and self._visual.steps:
            self._step_idx = min(len(self._visual.steps) - 1, self._step_idx + 1)
            self._render_current_step()

    def start_voice_narration(self) -> None:
        if not self._visual or not self._visual.steps:
            return
        self._narration_paused = False
        self._narration_active = True
        self._narration_token += 1
        self._speak_current_step(self._narration_token)

    def _speak_current_step(self, token: int) -> None:
        if not self._visual or not self._visual.steps or not self._narration_active or self._narration_paused:
            return
        st = self._visual.steps[self._step_idx]
        self._render_current_step()
        try:
            from core.tts_engine import get_tts_engine
            tts = get_tts_engine()
            tts.speak(
                st.narration,
                interrupt=True,
                source="technical_hud",
                on_complete=lambda ok, t=token: self._step_advance_sig.emit(t) if ok else None,
            )
        except Exception as exc:
            logger.debug("[TechnicalHUD] Narration unavailable: %s", type(exc).__name__)
            self._narration_active = False

    def _on_voice_step_finished(self, token: int) -> None:
        if token != self._narration_token or not self._narration_active or self._narration_paused:
            return
        if self._visual and self._step_idx + 1 < len(self._visual.steps):
            self._step_idx += 1
            self._speak_current_step(token)
        else:
            self._narration_active = False

    def toggle_pause_narration(self) -> None:
        if not self._narration_active:
            return
        self._narration_paused = not self._narration_paused
        if self._narration_paused:
            try:
                from core.tts_engine import get_tts_engine
                get_tts_engine().stop()
            except Exception:
                pass
        else:
            self._narration_token += 1
            self._speak_current_step(self._narration_token)

    def repeat_step(self) -> None:
        if self._visual and self._visual.steps:
            self._narration_active = True
            self._narration_paused = False
            self._narration_token += 1
            self._speak_current_step(self._narration_token)

    def stop_narration(self) -> None:
        self._narration_active = False
        self._narration_paused = False
        self._narration_token += 1
        try:
            from core.tts_engine import get_tts_engine
            get_tts_engine().stop()
        except Exception:
            pass

    def toggle_fullscreen(self) -> None:
        self._is_fullscreen = not self._is_fullscreen
        if self._is_fullscreen:
            self.showMaximized()
            self._fs_btn.setText("Compact")
        else:
            self.showNormal()
            self.resize(900, 620)
            self._fs_btn.setText("Expand")

    def set_click_through(self, enabled: bool) -> None:
        self._click_through = bool(enabled)
        try:
            hwnd = int(self.winId())
            GWL_EXSTYLE = -20
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_LAYERED = 0x00080000
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if self._click_through:
                style |= WS_EX_LAYERED | WS_EX_TRANSPARENT
            else:
                style &= ~WS_EX_TRANSPARENT
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        except Exception:
            pass

    def _refresh_telemetry(self) -> None:
        """Fetch live telemetry off the GUI thread so HUD opening never freezes UI."""
        if not self.isVisible() or self._closed or self._telemetry_busy:
            return
        self._telemetry_busy = True
        import threading

        def _worker():
            try:
                snap = collect_snapshot(include_processes=True, process_limit=5)
            except Exception as exc:
                snap = exc
            try:
                if not self._closed:
                    self._telemetry_ready_sig.emit(snap)
            except RuntimeError:
                pass  # Widget destroyed before background poll finished

        threading.Thread(target=_worker, daemon=True, name="TechnicalHUD_Telemetry").start()

    def _apply_telemetry_snapshot(self, snap: object) -> None:
        self._telemetry_busy = False
        if self._closed or not self.isVisible():
            return
        if isinstance(snap, Exception):
            self._metrics_lbl.setText(f"Telemetry unavailable ({type(snap).__name__})")
            return
        s = snap
        cpu_t = f"{s.cpu_temp_c}°C" if s.cpu_temp_c is not None else "Unavailable"
        gpu_t = f"{s.gpu_temp_c}°C" if s.gpu_temp_c is not None else "Unavailable"
        vram = f"{s.vram_used_mb}/{s.vram_total_mb} MB" if s.vram_total_mb is not None else "Unavailable"
        gpu_u = f"{s.gpu_util_percent}%" if s.gpu_util_percent is not None else "Unavailable"
        bat = f"{s.battery_percent}% {'AC' if s.battery_plugged else 'BAT'}" if s.battery_percent is not None else "Unavailable"
        self._metrics_lbl.setText(
            f"CPU     : {s.cpu_percent:5.1f}% ({s.cpu_count_logical}T)\n"
            f"CPU Temp: {cpu_t}\n"
            f"GPU     : {gpu_u} ({gpu_t})\n"
            f"VRAM    : {vram}\n"
            f"RAM     : {s.ram_used_gb:.1f}/{s.ram_total_gb:.1f} GB ({s.ram_percent:.0f}%)\n"
            f"Disk C: : {s.disk_used_gb:.0f}/{s.disk_total_gb:.0f} GB ({s.disk_percent:.0f}%)\n"
            f"Battery : {bat}\n"
            f"Net     : ↓{s.net_down_kbps:.0f} ↑{s.net_up_kbps:.0f} KB/s"
        )
        lines = ["Top RAM processes (read-only):"]
        for p in s.top_processes:
            lines.append(f"• {p['name'][:18]:<18} {p['ram_mb']:6.0f} MB")
        self._procs_lbl.setText("\n".join(lines))

    def showEvent(self, event) -> None:
        self._closed = False
        super().showEvent(event)
        self._metrics_lbl.setText("Reading live sensors…")
        self._refresh_telemetry()
        self._telemetry_timer.start()
        self._fade_anim = QPropertyAnimation(self, b"windowOpacity")
        self._fade_anim.setDuration(160)
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(self._opacity_slider.value() / 100.0)
        self._fade_anim.start()

    def hideEvent(self, event) -> None:
        self._telemetry_timer.stop()  # 0.0% idle CPU/GPU when closed!
        self.stop_narration()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self._closed = True
        self._telemetry_timer.stop()
        self.stop_narration()
        super().closeEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._is_fullscreen:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and not self._is_fullscreen:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)
