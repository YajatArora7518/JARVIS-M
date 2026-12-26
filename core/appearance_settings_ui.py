"""core/appearance_settings_ui.py
Modular Settings -> Appearance -> AI Cursor customization widget for J.A.R.V.I.S.

Provides:
  - Appearance theme selector (Light / Dark / System)
  - Reduced Motion & Optional Legacy Golden Orb toggles
  - Smart Selective Visibility toggle
  - Live AI Cursor preview with click animation preview (tilt + ripple)
  - 7 cursor design options (Thor Mjolnir default)
  - Size slider (28-56 logical px), visibility checkbox, Reset to Default
"""

from __future__ import annotations

import math
import time
from typing import Callable, Optional

from PyQt6.QtCore import QPointF, QTimer, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.ai_cursor import (
    CURSOR_DESIGNS,
    DEFAULT_CURSOR_DESIGN,
    DEFAULT_CURSOR_SIZE,
    MAX_CURSOR_SIZE,
    MIN_CURSOR_SIZE,
    get_hotspot_for_design,
    load_cursor_prefs,
    render_cursor_pixmap,
    reset_cursor_prefs,
    save_cursor_prefs,
)
from core.design_tokens import (
    APPEARANCE_DARK,
    APPEARANCE_LIGHT,
    APPEARANCE_SYSTEM,
    load_appearance_prefs,
    save_appearance_prefs,
)


class CursorPreviewCanvas(QWidget):
    """Live crisp preview canvas showing the selected AI cursor & click animation."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(112, 84)
        self._design_id = DEFAULT_CURSOR_DESIGN
        self._size_px = DEFAULT_CURSOR_SIZE
        self._click_t0 = 0.0
        self._clicking = False
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def set_cursor_preview(self, design_id: str, size_px: int) -> None:
        self._design_id = design_id
        self._size_px = size_px
        self.update()

    def play_click_preview(self) -> None:
        self._clicking = True
        self._click_t0 = time.perf_counter()
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def _tick(self) -> None:
        if (time.perf_counter() - self._click_t0) >= 0.28:
            self._clicking = False
            self._timer.stop()
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # Clean subtle theme-aware card backdrop (zero square contrast box in dark mode)
        from core.design_tokens import load_appearance_prefs, resolve_palette
        _theme = getattr(self.window(), "_appearance_theme", None) or str(load_appearance_prefs().get("theme", "light"))
        _pal = resolve_palette(_theme)
        p.setBrush(QColor(_pal["secondary_bg"]))
        p.setPen(QPen(QColor(_pal["card_border"]), 1.0))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 14, 14)

        disp_sz = min(56, max(28, self._size_px))
        ox = (self.width() - disp_sz) / 2.0
        oy = (self.height() - disp_sz) / 2.0
        hx, hy = get_hotspot_for_design(self._design_id, disp_sz)

        tilt = 0.0
        if self._clicking:
            u = min(1.0, (time.perf_counter() - self._click_t0) / 0.26)
            tilt = -13.0 * math.sin(u * math.pi)
            rad = 4.0 + 18.0 * (1.0 - (1.0 - u) ** 2)
            alpha = int(round(160 * (1.0 - u)))
            p.setPen(QPen(QColor(66, 133, 244, alpha), 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(ox + hx, oy + hy), rad, rad)

        dpr = self.devicePixelRatioF() or 1.0
        pm = render_cursor_pixmap(self._design_id, disp_sz, dpr, tilt_deg=tilt)
        p.drawPixmap(int(round(ox)), int(round(oy)), pm)
        p.end()


class AppearanceAndCursorCard(QFrame):
    """Settings -> Appearance -> AI Cursor unified card."""

    def __init__(
        self,
        *,
        on_theme_changed: Optional[Callable[[str], None]] = None,
        on_reduced_motion_changed: Optional[Callable[[bool], None]] = None,
        on_legacy_orb_toggled: Optional[Callable[[bool], None]] = None,
        on_cursor_changed: Optional[Callable[[dict], None]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("WhiteCard")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._on_theme_changed = on_theme_changed
        self._on_reduced_motion_changed = on_reduced_motion_changed
        self._on_legacy_orb_toggled = on_legacy_orb_toggled
        self._on_cursor_changed = on_cursor_changed

        ap = load_appearance_prefs()
        cp = load_cursor_prefs()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        hdr = QHBoxLayout()
        badge = QLabel("Appearance & AI Cursor")
        badge.setObjectName("StatusBadge")
        hdr.addWidget(badge)
        hdr.addStretch(1)
        self.reset_btn = QPushButton("Reset to Default")
        self.reset_btn.clicked.connect(self._reset_cursor)
        hdr.addWidget(self.reset_btn)
        lay.addLayout(hdr)

        # Appearance row (Light / Dark / System)
        theme_row = QHBoxLayout()
        theme_row.setSpacing(8)
        theme_row.addWidget(QLabel("Theme:"))
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Light", APPEARANCE_LIGHT)
        self.theme_combo.addItem("Dark", APPEARANCE_DARK)
        self.theme_combo.addItem("System", APPEARANCE_SYSTEM)
        idx_t = max(0, self.theme_combo.findData(ap["theme"]))
        self.theme_combo.setCurrentIndex(idx_t)
        self.theme_combo.currentIndexChanged.connect(self._handle_theme_change)
        theme_row.addWidget(self.theme_combo)

        self.reduced_motion_cb = QCheckBox("Reduced Motion")
        self.reduced_motion_cb.setChecked(bool(ap["reduced_motion"]))
        self.reduced_motion_cb.toggled.connect(self._handle_reduced_motion)
        theme_row.addWidget(self.reduced_motion_cb)

        self.legacy_orb_cb = QCheckBox("Show Legacy Golden Orb")
        self.legacy_orb_cb.setChecked(bool(ap["show_legacy_orb"]))
        self.legacy_orb_cb.setToolTip("Optional header Golden Orb. Compact floating VoiceOS pill is the default.")
        self.legacy_orb_cb.toggled.connect(self._handle_legacy_orb)
        theme_row.addWidget(self.legacy_orb_cb)
        theme_row.addStretch(1)
        lay.addLayout(theme_row)

        # AI Cursor customization section
        cur_row = QHBoxLayout()
        cur_row.setSpacing(14)

        self.preview_canvas = CursorPreviewCanvas(self)
        self.preview_canvas.set_cursor_preview(str(cp["design"]), int(cp["size_px"]))
        cur_row.addWidget(self.preview_canvas)

        ctrls = QVBoxLayout()
        ctrls.setSpacing(7)

        d_row = QHBoxLayout()
        d_row.addWidget(QLabel("AI Cursor:"))
        self.cursor_combo = QComboBox()
        for d in CURSOR_DESIGNS:
            self.cursor_combo.addItem(d.display_name, d.cursor_id)
        self.cursor_combo.setCurrentIndex(max(0, self.cursor_combo.findData(cp["design"])))
        self.cursor_combo.currentIndexChanged.connect(self._handle_cursor_update)
        d_row.addWidget(self.cursor_combo, 1)
        self.preview_btn = QPushButton("Preview Click")
        self.preview_btn.setObjectName("PrimaryBtn")
        self.preview_btn.clicked.connect(self.preview_canvas.play_click_preview)
        d_row.addWidget(self.preview_btn)
        ctrls.addLayout(d_row)

        s_row = QHBoxLayout()
        self.size_lbl = QLabel(f"Size: {int(cp['size_px'])} px")
        s_row.addWidget(self.size_lbl)
        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(MIN_CURSOR_SIZE, MAX_CURSOR_SIZE)
        self.size_slider.setValue(int(cp["size_px"]))
        self.size_slider.valueChanged.connect(self._handle_cursor_update)
        s_row.addWidget(self.size_slider, 1)
        ctrls.addLayout(s_row)

        cb_row = QHBoxLayout()
        cb_row.setSpacing(12)
        self.cursor_visible_cb = QCheckBox("Show AI Cursor")
        self.cursor_visible_cb.setChecked(bool(cp["visible"]))
        self.cursor_visible_cb.toggled.connect(self._handle_cursor_update)
        cb_row.addWidget(self.cursor_visible_cb)

        self.smart_vis_cb = QCheckBox("Smart Visibility")
        self.smart_vis_cb.setChecked(bool(cp["smart_visibility"]))
        self.smart_vis_cb.setToolTip("Show cursor only during meaningful desktop actions; stay invisible for internal AI/API/DB work.")
        self.smart_vis_cb.toggled.connect(self._handle_cursor_update)
        cb_row.addWidget(self.smart_vis_cb)
        cb_row.addStretch(1)
        ctrls.addLayout(cb_row)

        note = QLabel("AI cursor is an independent overlay. Your normal Windows mouse cursor is never modified.")
        note.setObjectName("CardMetaLbl")
        note.setWordWrap(True)
        ctrls.addWidget(note)

        cur_row.addLayout(ctrls, 1)
        lay.addLayout(cur_row)

    def _handle_theme_change(self) -> None:
        theme = str(self.theme_combo.currentData() or APPEARANCE_LIGHT)
        save_appearance_prefs({"theme": theme})
        if self._on_theme_changed:
            self._on_theme_changed(theme)

    def _handle_reduced_motion(self, checked: bool) -> None:
        save_appearance_prefs({"reduced_motion": bool(checked)})
        if self._on_reduced_motion_changed:
            self._on_reduced_motion_changed(bool(checked))

    def _handle_legacy_orb(self, checked: bool) -> None:
        save_appearance_prefs({"show_legacy_orb": bool(checked)})
        if self._on_legacy_orb_toggled:
            self._on_legacy_orb_toggled(bool(checked))

    def _handle_cursor_update(self) -> None:
        design = str(self.cursor_combo.currentData() or DEFAULT_CURSOR_DESIGN)
        size_px = int(self.size_slider.value())
        visible = bool(self.cursor_visible_cb.isChecked())
        smart_vis = bool(self.smart_vis_cb.isChecked())
        self.size_lbl.setText(f"Size: {size_px} px")
        self.preview_canvas.set_cursor_preview(design, size_px)
        saved = save_cursor_prefs({
            "design": design,
            "size_px": size_px,
            "visible": visible,
            "smart_visibility": smart_vis,
        })
        save_appearance_prefs({"smart_visibility": smart_vis})
        if self._on_cursor_changed:
            self._on_cursor_changed(saved)

    def _reset_cursor(self) -> None:
        saved = reset_cursor_prefs()
        self.cursor_combo.blockSignals(True)
        self.size_slider.blockSignals(True)
        self.cursor_visible_cb.blockSignals(True)
        self.smart_vis_cb.blockSignals(True)
        self.cursor_combo.setCurrentIndex(max(0, self.cursor_combo.findData(saved["design"])))
        self.size_slider.setValue(int(saved["size_px"]))
        self.cursor_visible_cb.setChecked(bool(saved["visible"]))
        self.smart_vis_cb.setChecked(bool(saved["smart_visibility"]))
        self.cursor_combo.blockSignals(False)
        self.size_slider.blockSignals(False)
        self.cursor_visible_cb.blockSignals(False)
        self.smart_vis_cb.blockSignals(False)
        self.size_lbl.setText(f"Size: {int(saved['size_px'])} px")
        self.preview_canvas.set_cursor_preview(str(saved["design"]), int(saved["size_px"]))
        self.preview_canvas.play_click_preview()
        if self._on_cursor_changed:
            self._on_cursor_changed(saved)
