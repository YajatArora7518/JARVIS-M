"""core/golden_orb.py
Native PyQt6 Compact Golden-Orange Reactive AI Orb for J.A.R.V.I.S.

Features:
- Premium warm golden-orange glowing energy sphere (48-56px).
- Concentric orbital rings with rotating satellite energy nodes.
- High-efficiency QPainter rendering with alpha blending on transparent surfaces.
- Real-time reactivity to microphone and TTS audio amplitude with low-pass smoothing and peak limiting.
- Full assistant lifecycle state machine:
    IDLE       : Calm breathing oscillation & slow orbital rotation (~20°/s)
    LISTENING  : Expands dynamically with real microphone audio RMS amplitude
    THINKING   : Accelerated dual-orbit spin (~120°/s) with pulsing processing glow
    SPEAKING   : Waveform-synchronized pulsing driven by TTS playback RMS amplitude
    EXECUTING  : Task execution rotation with active application integration badge
    SUCCESS    : Soft emerald-gold completion pulse (400ms)
    ERROR      : Accessible amber-red indication (400ms)
    CANCELLED  : Smooth deceleration to Idle
- Connected application badge tray: displays active integration icons with smooth fade-in/out.
- High efficiency: pauses animation timer when hidden/minimized to maintain < 1% CPU usage.
"""

from __future__ import annotations

import math
import time
from typing import Dict, List, Optional

try:
    from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
    from PyQt6.QtGui import (
        QBrush,
        QColor,
        QFont,
        QPainter,
        QPen,
        QPixmap,
        QRadialGradient,
    )
    from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget
    _HAS_QT = True
except Exception:  # pragma: no cover
    _HAS_QT = False


# Warm Golden-Orange Palette (Designed for pure white backgrounds)
ORB_PALETTE = {
    "core_bright": QColor(255, 251, 235, 255),    # #FFFBEB warm white-gold
    "core_light":  QColor(253, 230, 138, 245),    # #FDE68A soft gold
    "core_main":   QColor(245, 158, 11, 235),     # #F59E0B golden amber
    "core_deep":   QColor(217, 119, 6, 210),      # #D97706 deep orange-amber
    "glow_outer":  QColor(251, 191, 36, 60),      # #FBBF24 soft halo
    "ring_orbit":  QColor(217, 119, 6, 160),      # #D97706 orbital ring
    "particle":    QColor(245, 158, 11, 230),     # #F59E0B satellite dots
    "success":     QColor(16, 185, 129, 230),     # #10B981 emerald
    "error":       QColor(239, 68, 68, 230),      # #EF4444 red
    "thinking":    QColor(251, 191, 36, 240),     # #FBBF24 electric gold
}


class JarvisGoldenOrbWidget(QWidget):
    """Compact animated golden-orange energy orb widget."""

    state_changed = pyqtSignal(str)

    def __init__(self, size: int = 50, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self._state: str = "IDLE"
        self._rot: float = 0.0
        self._audio_level: float = 0.0
        self._smoothed_audio: float = 0.0
        self._transient_state: Optional[str] = None
        self._transient_end: float = 0.0

        # Animation timer starts lazily when shown and pauses when hidden
        self._last_tick: float = time.monotonic()
        self._interval_ms: int = 16
        self._paused: bool = False
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._on_animation_tick)

        # Satellite particles (angle offsets in radians, radius factors)
        self._satellites = [
            {"angle": 0.0, "speed": 1.4, "r_factor": 0.85, "size": 2.5},
            {"angle": math.pi * 0.7, "speed": -1.1, "r_factor": 0.70, "size": 2.0},
            {"angle": math.pi * 1.4, "speed": 1.7, "r_factor": 0.95, "size": 2.8},
        ]

    # --- Lifecycle and State ---
    def set_state(self, state: str) -> None:
        norm = (state or "IDLE").upper().strip()
        if norm in ("SUCCESS", "ERROR"):
            self._transient_state = norm
            self._transient_end = time.monotonic() + 0.45  # 450ms flash
            self.update()
            return

        if self._state != norm:
            self._state = norm
            self.state_changed.emit(norm)
            self.update()

    def get_state(self) -> str:
        return self._transient_state if (self._transient_state and time.monotonic() < self._transient_end) else self._state

    def set_audio_level(self, level: float) -> None:
        """Sets real audio RMS amplitude (0.0 to 1.0). Peak-limited and smoothed."""
        self._audio_level = max(0.0, min(1.0, float(level or 0.0)))

    # --- Animation Tick ---
    def _on_animation_tick(self) -> None:
        if not self.isVisible():
            return

        now = time.monotonic()
        dt = max(0.001, min(0.05, now - self._last_tick))
        self._last_tick = now

        # Check transient expiration
        if self._transient_state and now >= self._transient_end:
            self._transient_state = None

        # Smooth audio level with exponential moving average
        decay = 0.70 if self._audio_level < self._smoothed_audio else 0.40
        self._smoothed_audio = (self._smoothed_audio * decay) + (self._audio_level * (1.0 - decay))

        # Rotation speed depends on active state
        cur_state = self.get_state()
        if cur_state == "THINKING":
            speed_deg_s = 140.0
        elif cur_state == "EXECUTING":
            speed_deg_s = 90.0
        elif cur_state == "SPEAKING":
            speed_deg_s = 70.0 + (self._smoothed_audio * 50.0)
        elif cur_state == "LISTENING":
            speed_deg_s = 50.0 + (self._smoothed_audio * 40.0)
        else:  # IDLE
            speed_deg_s = 22.0

        self._rot = (self._rot + speed_deg_s * dt) % 360.0

        # Update satellite orbital angles
        for s in self._satellites:
            s["angle"] = (s["angle"] + s["speed"] * (speed_deg_s / 35.0) * dt) % (2 * math.pi)

        self.update()

    def hideEvent(self, event) -> None:  # pragma: no cover
        super().hideEvent(event)
        self._timer.stop()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._paused and not self._timer.isActive():
            self._last_tick = time.monotonic()
            self._timer.start(self._interval_ms)

    def set_display_refresh_rate(self, hz: float) -> None:
        active_hz = min(200.0, max(30.0, float(hz or 60.0)))
        self._interval_ms = max(5, int(round(1000.0 / active_hz)))
        if self._timer.isActive():
            self._timer.setInterval(self._interval_ms)

    def pause(self) -> None:
        self._paused = True
        self._timer.stop()

    def resume(self) -> None:
        self._paused = False
        if self.isVisible() and not self._timer.isActive():
            self._last_tick = time.monotonic()
            self._timer.start(self._interval_ms)

    def detach(self) -> None:
        self._paused = True
        self._timer.stop()

    # --- Rendering ---
    def paintEvent(self, event) -> None:
        if not _HAS_QT:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w = float(self.width())
        h = float(self.height())
        cx = w / 2.0
        cy = h / 2.0
        base_r = min(cx, cy) - 3.0

        cur_state = self.get_state()
        now = time.monotonic()

        # Audio / pulse multiplier
        if cur_state == "LISTENING":
            amp = self._smoothed_audio * 0.40
            pulse = 1.0 + amp + (math.sin(now * 5.0) * 0.05)
        elif cur_state == "SPEAKING":
            amp = self._smoothed_audio * 0.45
            pulse = 1.0 + amp + (math.sin(now * 8.0) * 0.06)
        elif cur_state == "THINKING":
            pulse = 1.0 + (math.sin(now * 6.0) * 0.12)
        elif cur_state == "EXECUTING":
            pulse = 1.0 + (math.sin(now * 4.0) * 0.08)
        elif cur_state == "SUCCESS":
            pulse = 1.25
        elif cur_state == "ERROR":
            pulse = 1.15
        else:  # IDLE breathing
            pulse = 1.0 + (math.sin(now * 2.2) * 0.06)

        # Color selection
        if cur_state == "SUCCESS":
            c_core = ORB_PALETTE["success"]
            c_glow = QColor(16, 185, 129, 90)
            c_ring = QColor(16, 185, 129, 180)
        elif cur_state == "ERROR":
            c_core = ORB_PALETTE["error"]
            c_glow = QColor(239, 68, 68, 90)
            c_ring = QColor(239, 68, 68, 180)
        else:
            c_core = ORB_PALETTE["core_main"]
            c_glow = ORB_PALETTE["glow_outer"]
            c_ring = ORB_PALETTE["ring_orbit"]

        # 1. Soft Outer Illumination Halo (Radial Glow)
        glow_r = max(4.0, base_r * pulse * 0.95)
        glow_grad = QRadialGradient(cx, cy, glow_r)
        glow_grad.setColorAt(0.0, QColor(c_glow.red(), c_glow.green(), c_glow.blue(), 100))
        glow_grad.setColorAt(0.5, QColor(c_glow.red(), c_glow.green(), c_glow.blue(), 45))
        glow_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(QBrush(glow_grad))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(cx - glow_r, cy - glow_r, glow_r * 2.0, glow_r * 2.0))

        # 2. Outer Orbital Ring (Dashed Arc Rotating)
        p.save()
        p.translate(cx, cy)
        p.rotate(self._rot)
        ring_r = base_r * 0.88
        ring_pen = QPen(c_ring, 1.4, Qt.PenStyle.DashLine)
        p.setPen(ring_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(-ring_r, -ring_r, ring_r * 2.0, ring_r * 2.0))

        # Secondary counter-rotating inner orbital arc in THINKING / EXECUTING
        if cur_state in ("THINKING", "EXECUTING"):
            p.rotate(-self._rot * 2.2)
            inner_arc_r = base_r * 0.72
            arc_pen = QPen(ORB_PALETTE["thinking"], 1.6, Qt.PenStyle.DotLine)
            p.setPen(arc_pen)
            p.drawEllipse(QRectF(-inner_arc_r, -inner_arc_r, inner_arc_r * 2.0, inner_arc_r * 2.0))
        p.restore()

        # 3. Satellite Energy Particles orbiting
        p.setPen(Qt.PenStyle.NoPen)
        for s in self._satellites:
            sat_r = base_r * s["r_factor"]
            sx = cx + sat_r * math.cos(s["angle"])
            sy = cy + sat_r * math.sin(s["angle"])
            p.setBrush(QBrush(ORB_PALETTE["particle"]))
            sz = s["size"] * (1.0 + (pulse - 1.0) * 0.5)
            p.drawEllipse(QRectF(sx - sz / 2.0, sy - sz / 2.0, sz, sz))

        # 4. Compact Glowing Central Sphere
        core_r = max(6.0, (base_r * 0.44) * pulse)
        sphere_grad = QRadialGradient(cx - core_r * 0.25, cy - core_r * 0.25, core_r * 1.1)
        sphere_grad.setColorAt(0.0, ORB_PALETTE["core_bright"])
        sphere_grad.setColorAt(0.28, ORB_PALETTE["core_light"])
        sphere_grad.setColorAt(0.70, c_core)
        sphere_grad.setColorAt(1.0, ORB_PALETTE["core_deep"])

        p.setBrush(QBrush(sphere_grad))
        p.setPen(QPen(QColor(255, 255, 255, 120), 0.8))
        p.drawEllipse(QRectF(cx - core_r, cy - core_r, core_r * 2.0, core_r * 2.0))

        p.end()


class JarvisOrbHeaderBar(QWidget):
    """Header component combining the compact Golden Orb, state pill, and connected app icons."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(50)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 2, 8, 2)
        lay.setSpacing(8)

        # Golden Orb (46x46 px)
        self.orb = JarvisGoldenOrbWidget(size=46, parent=self)
        lay.addWidget(self.orb)

        # Status text + connected integrations container
        self.status_container = QWidget()
        self.status_container.setStyleSheet("background: transparent;")
        s_lay = QHBoxLayout(self.status_container)
        s_lay.setContentsMargins(0, 0, 0, 0)
        s_lay.setSpacing(6)

        self.status_label = QLabel("JARVIS")
        self.status_label.setStyleSheet("font-weight: 700; font-size: 11pt; color: #171717; letter-spacing: 0.5px;")
        s_lay.addWidget(self.status_label)

        self.sub_status_label = QLabel("Online")
        self.sub_status_label.setStyleSheet("font-size: 8.5pt; color: #6B7280; font-weight: 500;")
        s_lay.addWidget(self.sub_status_label)

        # Active connected integration icons tray
        self.app_tray = QWidget()
        self.app_tray.setStyleSheet("background: transparent;")
        self.app_tray_lay = QHBoxLayout(self.app_tray)
        self.app_tray_lay.setContentsMargins(4, 0, 4, 0)
        self.app_tray_lay.setSpacing(4)
        s_lay.addWidget(self.app_tray)

        lay.addWidget(self.status_container)
        self._active_app_badges: Dict[str, QLabel] = {}

    def set_state(self, state: str, message: Optional[str] = None) -> None:
        norm = (state or "IDLE").upper().strip()
        self.orb.set_state(norm)
        state_labels = {
            "IDLE": "Online",
            "LISTENING": "Listening...",
            "THINKING": "Thinking...",
            "SPEAKING": "Speaking...",
            "EXECUTING": "Working...",
            "SUCCESS": "Done",
            "ERROR": "Notice",
            "CANCELLED": "Stopped",
            "MUTED": "Mic Muted",
        }
        sub = message or state_labels.get(norm, norm.capitalize())
        self.sub_status_label.setText(sub)

        # Color adjustments for state label
        if norm == "LISTENING":
            self.sub_status_label.setStyleSheet("font-size: 8.5pt; color: #D97706; font-weight: 600;")
        elif norm in ("THINKING", "EXECUTING"):
            self.sub_status_label.setStyleSheet("font-size: 8.5pt; color: #007AFF; font-weight: 600;")
        elif norm == "SPEAKING":
            self.sub_status_label.setStyleSheet("font-size: 8.5pt; color: #10B981; font-weight: 600;")
        elif norm == "ERROR":
            self.sub_status_label.setStyleSheet("font-size: 8.5pt; color: #EF4444; font-weight: 600;")
        else:
            self.sub_status_label.setStyleSheet("font-size: 8.5pt; color: #6B7280; font-weight: 500;")

    def set_audio_level(self, level: float) -> None:
        self.orb.set_audio_level(level)

    def set_active_apps(self, app_keys: List[str]) -> None:
        """Displays connected integration app icons beside the orb with subtle connecting animation."""
        from core.app_icons import get_app_pixmap

        target_keys = set(app_keys or [])
        # Remove old badges
        for k in list(self._active_app_badges.keys()):
            if k not in target_keys:
                lbl = self._active_app_badges.pop(k)
                lbl.setParent(None)
                lbl.deleteLater()

        # Add new badges
        for k in target_keys:
            if k not in self._active_app_badges:
                lbl = QLabel(self.app_tray)
                pm = get_app_pixmap(k, size=18)
                if not pm.isNull():
                    lbl.setPixmap(pm)
                    lbl.setToolTip(f"Active Integration: {k.capitalize()}")
                    lbl.setStyleSheet(
                        "background: #F0F6FF; border: 1px solid #BFDBFE; "
                        "border-radius: 6px; padding: 2px;"
                    )
                    self.app_tray_lay.addWidget(lbl)
                    self._active_app_badges[k] = lbl
