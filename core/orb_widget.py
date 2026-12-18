"""core/orb_widget.py
Compact Golden-Orange Reactive J.A.R.V.I.S Orb & Connected App Activity Strip.

Design & performance rules:
- Pure-White compatible transparent surface (no dark box, no fullscreen orb).
- Compact 46x46 logical pixels with golden-orange central sphere, subtle crossing orbital
  rings, 3 tiny particles, and genuine audio-reactive micro-waveform bars.
- Zero active QTimers when IDLE, MUTED, hidden, minimized, or OS reduced-motion active.
- Repaints its own surface at a display-aware cadence during active states.
- ConnectedActivityStrip displays up to 4 crisp SVG icons for genuinely active tasks
  keyed by task_id so concurrent task completion never clobbers another active task.
"""

from __future__ import annotations

from collections import deque
import math
from typing import Any, Callable, Dict, List, Optional

from PyQt6 import sip
from PyQt6.QtCore import QElapsedTimer, QPointF, QRectF, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from core.app_icons import canonical_icon_key, get_app_pixmap
from core.design_tokens import ORB_PALETTE, PALETTE


ORB_STATES = (
    "IDLE",
    "LISTENING",
    "THINKING",
    "SPEAKING",
    "EXECUTING",
    "SUCCESS",
    "ERROR",
    "CANCELLED",
)


class GoldenOrbWidget(QWidget):
    """Lightweight native QPainter golden-orange reactive AI orb (46x46 logical px)."""

    clicked = pyqtSignal()
    _audio_level_signal = pyqtSignal(float)

    def __init__(self, parent: Optional[QWidget] = None, *, size: int = 46) -> None:
        super().__init__(parent)
        self._orb_size = max(40, min(60, int(size)))
        self.setFixedSize(self._orb_size, self._orb_size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("JARVIS Reactive Orb")
        self.setToolTip("J.A.R.V.I.S Orb · Idle (Click to Talk)")

        self._state: str = "IDLE"
        self._detail: str = ""
        self._audio_level: float = 0.0
        self._smoothed_level: float = 0.0
        self._phase: float = 0.0
        self._current_speed: float = 0.0
        self._hz: float = 60.0
        self._tick_clock = QElapsedTimer()
        self._frame_intervals_ms: deque[float] = deque(maxlen=180)
        self._dropped_frames: int = 0
        self._total_frames: int = 0
        self._paused: bool = False
        self._reduced_motion: bool = False
        self._destroyed_flag: bool = False
        self._glow_cache: Dict[tuple, QPixmap] = {}

        self._anim_timer = QTimer(self)
        self._anim_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._anim_timer.setInterval(33)  # ~30 Hz only while actively animating
        self._anim_timer.timeout.connect(self._on_tick)

        self._settle_timer = QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.timeout.connect(self._on_settle_timeout)

        self._audio_level_signal.connect(self._apply_audio_level, Qt.ConnectionType.QueuedConnection)
        self.destroyed.connect(self._mark_destroyed)

    def _mark_destroyed(self, _obj: Any = None) -> None:
        self._destroyed_flag = True

    def is_alive(self) -> bool:
        try:
            return not self._destroyed_flag and not sip.isdeleted(self)
        except Exception:
            return False

    def detach(self) -> None:
        """Stop timers and disconnect internal audio signals prior to widget teardown."""
        self._destroyed_flag = True
        if sip.isdeleted(self):
            return
        for tmr_name in ("_anim_timer", "_settle_timer"):
            tmr = getattr(self, tmr_name, None)
            if tmr is not None and not sip.isdeleted(tmr):
                try:
                    tmr.stop()
                except RuntimeError:
                    pass
        try:
            self._audio_level_signal.disconnect(self._apply_audio_level)
        except (TypeError, RuntimeError):
            pass

    def closeEvent(self, event) -> None:
        self.detach()
        super().closeEvent(event)

    def set_display_refresh_rate(self, hz: float) -> None:
        # Keep the existing elapsed-time phase and idle/minimized timer suspension.
        active_hz = min(200.0, max(30.0, hz))
        self._hz = active_hz
        self._anim_timer.setInterval(round(1000.0 / active_hz))

    def render_diagnostics(self) -> Dict[str, Any]:
        samples = sorted(self._frame_intervals_ms)
        budget = 1000.0 / max(30.0, self._hz)
        def _pct(p: float) -> float:
            if not samples:
                return 0.0
            idx = max(0, min(len(samples) - 1, int(p * (len(samples) - 1))))
            return round(samples[idx], 2)
        return {
            "hz_target": round(self._hz, 2),
            "frame_budget_ms": round(budget, 2),
            "total_frames": self._total_frames,
            "dropped_frames": self._dropped_frames,
            "p50_ms": _pct(0.50),
            "p95_ms": _pct(0.95),
            "p99_ms": _pct(0.99),
        }

    def state(self) -> str:
        return self._state

    def audio_level(self) -> float:
        return self._smoothed_level

    def is_animating(self) -> bool:
        return self._anim_timer.isActive()

    def set_reduced_motion(self, enabled: bool) -> None:
        self._reduced_motion = bool(enabled)
        self._sync_timer()
        self.update()

    def pause(self) -> None:
        self._paused = True
        if self._anim_timer.isActive():
            self._anim_timer.stop()

    def resume(self) -> None:
        self._paused = False
        self._sync_timer()
        self.update()

    def set_state(self, state: str, detail: str = "") -> None:
        if not self.is_alive():
            return
        norm = str(state or "IDLE").upper().strip()
        if norm == "MUTED":
            norm = "IDLE"
        if norm not in ORB_STATES:
            norm = "IDLE"
        prev = self._state
        self._state = norm
        if detail:
            self._detail = str(detail).strip()
        elif norm == "IDLE":
            self._detail = ""

        if norm in ("IDLE", "SUCCESS", "ERROR", "CANCELLED"):
            self._audio_level = 0.0
            self._smoothed_level = 0.0

        if norm in ("SUCCESS", "ERROR", "CANCELLED"):
            self._settle_timer.start(1000 if norm == "SUCCESS" else 1300)
        elif self._settle_timer.isActive():
            self._settle_timer.stop()

        tip_detail = f" — {self._detail}" if self._detail else ""
        self.setToolTip(f"J.A.R.V.I.S Orb · {norm.title()}{tip_detail}")
        self._sync_timer()
        if prev != norm or detail:
            self.update()

    def set_audio_level(self, level: float) -> None:
        """Thread-safe audio RMS feed from real mic capture or TTS PCM playback."""
        if not self.is_alive():
            return
        try:
            val = max(0.0, min(1.0, float(level)))
        except (TypeError, ValueError):
            val = 0.0
        try:
            app = QApplication.instance()
            on_gui_thread = app is not None and QThread.currentThread() == self.thread()
        except RuntimeError:
            return
        if on_gui_thread:
            if abs(val - self._audio_level) < 0.015 and val > 0.0:
                return
            self._apply_audio_level(val)
            return
        try:
            if self.is_alive():
                self._audio_level_signal.emit(val)
        except RuntimeError:
            # Widget destroyed concurrently between liveness check and queued signal emit.
            self._destroyed_flag = True

    def _apply_audio_level(self, val: float) -> None:
        if not self.is_alive():
            return
        self._audio_level = val
        # Smooth peak response without invented movement when silent
        alpha = 0.42 if val >= self._smoothed_level else 0.25
        self._smoothed_level = (1.0 - alpha) * self._smoothed_level + alpha * val
        if self._smoothed_level < 0.01 and val == 0.0:
            self._smoothed_level = 0.0
        if not self._anim_timer.isActive() and self._state in ("LISTENING", "SPEAKING"):
            self.update()

    def _sync_timer(self) -> None:
        should_run = (
            not self._paused
            and not self._reduced_motion
            and self.isVisible()
            and self._state in ("LISTENING", "THINKING", "SPEAKING", "EXECUTING")
        )
        if should_run:
            if not self._anim_timer.isActive():
                self._tick_clock.start()
                self._anim_timer.start()
        else:
            if self._anim_timer.isActive():
                self._anim_timer.stop()

    def _on_tick(self) -> None:
        if not self.is_alive() or self._paused or self._reduced_motion or not self.isVisible():
            if not sip.isdeleted(self) and not sip.isdeleted(self._anim_timer):
                self._anim_timer.stop()
            return
        raw_elapsed = self._tick_clock.nsecsElapsed() / 1_000_000.0
        self._tick_clock.restart()
        if raw_elapsed > 0.0:
            self._total_frames += 1
            self._frame_intervals_ms.append(raw_elapsed)
            budget = 1000.0 / max(30.0, self._hz)
            if raw_elapsed > max(20.0, budget * 1.55):
                self._dropped_frames += 1
        elapsed_ms = min(100.0, max(1.0, raw_elapsed))
        dt_s = elapsed_ms / 1000.0
        target_speed = {
            "LISTENING": 0.07 + 0.10 * self._smoothed_level,
            "THINKING": 0.13,
            "SPEAKING": 0.11 + 0.14 * self._smoothed_level,
            "EXECUTING": 0.16,
        }.get(self._state, 0.0)
        # Smooth acceleration & deceleration across velocity transitions independent of Hz
        speed_alpha = 1.0 - math.exp(-dt_s / 0.09)
        self._current_speed += (target_speed - self._current_speed) * speed_alpha
        ticks = elapsed_ms / 33.0
        self._phase = (self._phase + self._current_speed * ticks) % (2.0 * math.pi)
        # Continuous time-constant decay so 60Hz and 144Hz feel identical
        if self._state in ("LISTENING", "SPEAKING") and self._audio_level <= 0.005:
            self._smoothed_level *= math.exp(-dt_s / 0.14)
            if self._smoothed_level < 0.01:
                self._smoothed_level = 0.0
        self.update()

    def _on_settle_timeout(self) -> None:
        if not self.is_alive():
            return
        if self._state in ("SUCCESS", "ERROR", "CANCELLED"):
            self.set_state("IDLE")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.resume()

    def hideEvent(self, event) -> None:
        self.pause()
        super().hideEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def _sphere_colors(self) -> tuple[QColor, QColor, QColor, QColor]:
        state_key = {
            "ERROR": "error",
            "SUCCESS": "success",
            "CANCELLED": "cancelled",
            "SPEAKING": "speaking",
            "EXECUTING": "executing",
        }.get(self._state, "idle")
        highlight, main, edge, halo = ORB_PALETTE[state_key]
        halo_alpha = {
            "error": 72,
            "success": 78,
            "speaking": 105,
            "executing": 95,
            "cancelled": 50,
            "idle": 72,
        }[state_key]
        halo_color = QColor(halo)
        halo_color.setAlpha(halo_alpha)
        return (
            QColor(highlight),
            QColor(main),
            QColor(edge),
            halo_color,
        )

    def _get_glow_pixmap(self, dpr: float) -> QPixmap:
        key = (self._orb_size, round(dpr, 2), self._state)
        cached = self._glow_cache.get(key)
        if cached is not None and not cached.isNull():
            return cached
        px = max(1, int(round(self._orb_size * dpr)))
        pm = QPixmap(px, px)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.scale(dpr, dpr)
        c_hi, c_mid, c_edge, c_halo = self._sphere_colors()
        cx = self._orb_size / 2.0
        cy = self._orb_size / 2.0
        halo_r = self._orb_size * 0.47
        halo_grad = QRadialGradient(QPointF(cx, cy), halo_r)
        halo_grad.setColorAt(0.0, c_halo)
        halo_grad.setColorAt(0.68, QColor(c_halo.red(), c_halo.green(), c_halo.blue(), 26))
        halo_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo_grad)
        p.drawEllipse(QPointF(cx, cy), halo_r, halo_r)

        sphere_r = self._orb_size * 0.29
        sph_grad = QRadialGradient(QPointF(cx - sphere_r * 0.28, cy - sphere_r * 0.30), sphere_r * 1.35)
        sph_grad.setColorAt(0.0, c_hi)
        sph_grad.setColorAt(0.55, c_mid)
        sph_grad.setColorAt(1.0, c_edge)
        p.setBrush(sph_grad)
        p.drawEllipse(QPointF(cx, cy), sphere_r, sphere_r)
        p.end()
        pm.setDevicePixelRatio(dpr)
        if len(self._glow_cache) > 32:
            self._glow_cache.clear()
        self._glow_cache[key] = pm
        return pm

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        dpr = float(self.devicePixelRatioF() or 1.0)
        s = float(self._orb_size)
        cx = s / 2.0
        cy = s / 2.0

        # Audio-driven subtle scale pulse ONLY when actively listening/speaking with real RMS
        lvl = self._smoothed_level if self._state in ("LISTENING", "SPEAKING") else 0.0
        pulse = 1.0 + (0.10 * lvl)
        p.save()
        p.translate(cx, cy)
        p.scale(pulse, pulse)
        p.translate(-cx, -cy)
        pm = self._get_glow_pixmap(dpr)
        p.drawPixmap(0, 0, pm)
        p.restore()

        # Two crisp crossing orbital rings matching the visual reference
        _, c_mid, c_edge, _ = self._sphere_colors()
        ring_pen = QPen(QColor(c_edge.red(), c_edge.green(), c_edge.blue(), 175), 1.25)
        p.setPen(ring_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        rx = s * 0.41
        ry = s * 0.165
        base_deg = math.degrees(self._phase) if not self._reduced_motion else 0.0

        for idx, tilt in enumerate((26.0, -28.0)):
            p.save()
            p.translate(cx, cy)
            p.rotate(tilt + (base_deg * (0.45 if idx == 0 else -0.35)))
            p.drawEllipse(QPointF(0.0, 0.0), rx, ry)
            # Subtle particle dot orbiting ring during active states
            if self._state in ("LISTENING", "THINKING", "SPEAKING", "EXECUTING"):
                ang = self._phase * (1.4 if idx == 0 else -1.1) + idx * 1.9
                px = rx * math.cos(ang)
                py = ry * math.sin(ang)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c_mid)
                p.drawEllipse(QPointF(px, py), 1.9, 1.9)
                p.setPen(ring_pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
            p.restore()

        # Genuine audio waveform micro-bars inside lower sphere during LISTENING / SPEAKING
        if self._state in ("LISTENING", "SPEAKING"):
            bar_weights = (0.55, 0.85, 1.0, 0.85, 0.55)
            bar_w = 1.8
            gap = 1.6
            total_w = len(bar_weights) * bar_w + (len(bar_weights) - 1) * gap
            start_x = cx - total_w / 2.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 235))
            for idx, wgt in enumerate(bar_weights):
                mod = 0.78 + 0.22 * math.sin(self._phase * 2.2 + idx * 1.1)
                h = 2.0 + (8.5 * lvl * wgt * mod)
                bx = start_x + idx * (bar_w + gap)
                p.drawRoundedRect(QRectF(bx, cy - h / 2.0, bar_w, h), 0.9, 0.9)


class ConnectedActivityStrip(QFrame):
    """Compact Pure-White header strip showing genuine active app icons + task status."""

    cancel_requested = pyqtSignal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ConnectedActivityStrip")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(32)
        self.setStyleSheet(
            "QFrame#ConnectedActivityStrip { "
            f"background-color: {PALETTE['secondary_bg']}; "
            f"border: 1px solid {PALETTE['border']}; border-radius: 16px; }}"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 8, 2)
        lay.setSpacing(6)

        self._icons_host = QWidget(self)
        self._icons_lay = QHBoxLayout(self._icons_host)
        self._icons_lay.setContentsMargins(0, 0, 0, 0)
        self._icons_lay.setSpacing(4)
        lay.addWidget(self._icons_host)

        self._status_lbl = QLabel("")
        self._status_lbl.setStyleSheet(
            f"color: {PALETTE['text_primary']}; font-size: 8.5pt; font-weight: 500; "
            "border: none; background: transparent;"
        )
        self._status_lbl.setMaximumWidth(175)
        lay.addWidget(self._status_lbl)

        self._cancel_btn = QPushButton("×")
        self._cancel_btn.setObjectName("MiniGhostBtn")
        self._cancel_btn.setFixedSize(18, 18)
        self._cancel_btn.setToolTip("Cancel active task")
        self._cancel_btn.clicked.connect(self._on_cancel_clicked)
        lay.addWidget(self._cancel_btn)

        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._last_seq: int = 0
        self._cancel_cb: Optional[Callable[[], None]] = None
        self._stale_timer = QTimer(self)
        self._stale_timer.setSingleShot(True)
        self._stale_timer.timeout.connect(self._clear_stale_tasks)
        self.hide()

    def set_cancel_callback(self, cb: Optional[Callable[[], None]]) -> None:
        self._cancel_cb = cb
        self._cancel_btn.setVisible(cb is not None and bool(self._tasks))

    def _on_cancel_clicked(self) -> None:
        latest_tid = next(reversed(self._tasks), "")
        cancel_failed = False
        if self._cancel_cb is not None:
            try:
                self._cancel_cb()
            except Exception as exc:
                cancel_failed = True
                import logging as _lg
                _lg.getLogger("JARVIS.Orb").warning(
                    "operation=orb_cancel phase=callback outcome=error exception_class=%s",
                    type(exc).__name__,
                )
        if latest_tid:
            self.cancel_requested.emit(latest_tid)
        if cancel_failed:
            try:
                self._cancel_btn.setToolTip("Cancellation signal emitted, callback failed.")
            except Exception:
                pass

    def handle_activity_event(self, ev: Dict[str, Any]) -> None:
        seq = int(ev.get("seq") or 0)
        if seq and seq < self._last_seq and ev.get("task_id") not in self._tasks:
            return
        if seq > self._last_seq:
            self._last_seq = seq
        tid = str(ev.get("task_id") or "").strip()
        if not tid:
            return
        etype = str(ev.get("event_type") or "").upper()
        terminal = {"TASK_COMPLETED", "TASK_FAILED", "TASK_CANCELLED", "VOICE_FINISHED", "LISTENING_STOPPED"}
        if etype in terminal:
            self._tasks.pop(tid, None)
        elif etype not in {"LISTENING_STARTED", "VOICE_SPEAKING"}:
            self._tasks[tid] = {
                "app_key": canonical_icon_key(str(ev.get("app_key") or ev.get("source") or "frames")),
                "status_text": str(ev.get("status_text") or "").strip(),
                "ts": float(ev.get("timestamp") or 0.0),
            }
        self._render_strip()

    def _clear_stale_tasks(self) -> None:
        self._tasks.clear()
        self._render_strip()

    def active_app_keys(self) -> List[str]:
        seen: List[str] = []
        for info in self._tasks.values():
            k = info.get("app_key")
            if k and k not in seen:
                seen.append(k)
        return seen[:4]

    def _render_strip(self) -> None:
        while self._icons_lay.count():
            item = self._icons_lay.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        keys = self.active_app_keys()
        if not keys:
            self.hide()
            if self._stale_timer.isActive():
                self._stale_timer.stop()
            return

        for key in keys:
            lbl = QLabel()
            lbl.setFixedSize(18, 18)
            pm = get_app_pixmap(key, size=16)
            if not pm.isNull():
                lbl.setPixmap(pm)
            lbl.setToolTip(f"Active: {key.replace('_', ' ').title()}")
            self._icons_lay.addWidget(lbl)

        latest = next(reversed(self._tasks.values()))
        status = latest.get("status_text") or f"Running {', '.join(k.replace('_', ' ').title() for k in keys[:2])}..."
        self._status_lbl.setText(status[:34] + ("…" if len(status) > 34 else ""))
        self._cancel_btn.setVisible(self._cancel_cb is not None)
        self.show()
        self._stale_timer.start(15000)
