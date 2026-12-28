"""Independent regression tests for the universal Thor Mjolnir AI cursor architecture."""
import hashlib
import json
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

REPO = Path(__file__).resolve().parent.parent


def test_canonical_mjolnir_asset_and_opaque_hotspot():
    from PIL import Image
    from core import ai_cursor

    png_path = REPO / "assets" / "cursors" / "thor_mjolnir.png"
    meta_path = REPO / "assets" / "cursors" / "thor_mjolnir_meta.json"
    sha = hashlib.sha256(png_path.read_bytes()).hexdigest().upper()
    assert sha.startswith("EB61F47D"), f"Unexpected Mjolnir asset hash: {sha}"

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["id"] == "thor_mjolnir"
    assert meta["size_px"] == 256
    assert meta["default_logical_size"] == 46
    assert meta["hotspot_norm"] == [0.0664, 0.6289]

    assert ai_cursor.DEFAULT_CURSOR_DESIGN == "thor_mjolnir"
    assert ai_cursor.DEFAULT_CURSOR_SIZE == 46
    assert ai_cursor.CURSOR_DESIGNS[0].hotspot_norm == (0.0664, 0.6289)

    im = Image.open(png_path).convert("RGBA")
    assert im.size == (256, 256)
    hx = int(round(0.0664 * 256))
    hy = int(round(0.6289 * 256))
    assert im.getpixel((hx, hy))[3] > 200, "Hotspot must land on opaque hammer striking edge!"


def test_all_seven_designs_render_across_dpi_scales():
    from PyQt6.QtWidgets import QApplication
    from core import ai_cursor

    app = QApplication.instance() or QApplication([])
    assert app is not None
    assert len(ai_cursor.CURSOR_DESIGNS) == 7
    ids = {d.cursor_id for d in ai_cursor.CURSOR_DESIGNS}
    assert "thor_mjolnir" in ids
    for d in ai_cursor.CURSOR_DESIGNS:
        for dpr in (1.0, 1.25, 1.5, 2.0):
            pm = ai_cursor.render_cursor_pixmap(d.cursor_id, 46, dpr=dpr)
            assert not pm.isNull()
            assert pm.width() == int(round(46 * dpr))


def test_cursor_feedback_non_blocking_and_has_caret_helper():
    from core import cursor_feedback

    assert hasattr(cursor_feedback, "caret")
    fake_overlay = MagicMock()
    old_ov = cursor_feedback._overlay
    try:
        cursor_feedback.bind(fake_overlay)
        t0 = time.perf_counter()
        cursor_feedback.point(250, 300, click=True)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        fake_overlay.action_point.emit.assert_called_once_with(250.0, 300.0, True)
        assert dt_ms < 25.0, f"cursor_feedback.point() must not block execution (took {dt_ms:.2f}ms)"
    finally:
        cursor_feedback._overlay = old_ov


def test_scroll_helpers_use_move_feedback_not_fake_strikes():
    from actions import computer_settings

    with (
        patch("core.cursor_feedback.point") as mock_pt,
        patch.object(computer_settings.pyautogui, "scroll") as mock_scroll,
    ):
        computer_settings.scroll_up(120)
        computer_settings.scroll_down(120)
    assert mock_scroll.call_count == 2
    assert mock_pt.call_count == 2
    for call in mock_pt.call_args_list:
        assert call.kwargs.get("click") is False


def test_computer_control_click_fires_exactly_once_with_feedback():
    from actions import computer_control

    with (
        patch.object(computer_control, "_require_pyautogui"),
        patch("core.cursor_feedback.point") as mock_pt,
        patch.object(computer_control.pyautogui, "click") as mock_click,
    ):
        computer_control._click(100, 200, button="left", clicks=1)
        computer_control._click(300, 400, button="right", clicks=1)
        computer_control._click(500, 600, button="left", clicks=2)
    assert mock_click.call_count == 3
    assert mock_pt.call_count == 3
    assert mock_pt.call_args_list[0].args == (100, 200)
    assert mock_pt.call_args_list[1].args == (300, 400)
    assert mock_pt.call_args_list[2].args == (500, 600)
