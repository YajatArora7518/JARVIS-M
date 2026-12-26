"""Regression tests for core/academic_ui.py safe selection reconciliation
and consolidated 6-section sidebar compatibility (no ValueError on refresh)."""
from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock, patch

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_APP = None


def _qapp():
    global _APP
    from PyQt6.QtWidgets import QApplication
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def _make_fake_window(sections):
    from PyQt6.QtWidgets import QPushButton, QWidget
    class _FakeWin(QWidget):
        pass
    win = _FakeWin()
    win.NAV_SECTIONS = list(sections)
    win._rail_buttons = [QPushButton(s) for s in sections]
    win._proactive_timer = MagicMock()
    win._proactive_timer.isActive.return_value = False
    win._proactive_enabled = False
    win._production = False
    win._explicit_quit = False
    return win


def _sample_rows():
    return [
        ("acc1", "student@example.invalid", {"mid": "m1", "priority": "P0", "account": "college", "course": "CS101", "kind": "Quiz", "subject": "Quiz 1", "received": "", "shown": True}),
        ("acc1", "student@example.invalid", {"mid": "m2", "priority": "P2", "account": "college", "course": "CS102", "kind": "Note", "subject": "Slides", "received": "", "shown": True}),
    ]


@pytest.fixture
def patched_env():
    with (
        patch("actions.college_intelligence.get_college_intelligence") as ci,
        patch("core.academic_ui.allowed", return_value=True),
        patch("core.academic_ui.enabled", return_value=True),
        patch("core.academic_ui.inbox.state", return_value={}),
        patch("core.academic_ui.inbox.visible", return_value=[]),
        patch("core.academic_ui.inbox.enrollment", return_value=["CS101"]),
        patch("core.academic_ui.inbox.notices", return_value=[]),
    ):
        ci.return_value.permitted.return_value = True
        yield


def test_missing_college_nav_section_does_not_raise(patched_env):
    _qapp()
    from core.academic_ui import Academic
    win = _make_fake_window(["Home", "Chats", "Actions", "Activity", "Connections", "Settings"])
    w = Academic(win)
    w.refresh(notify=False)
    assert w.rows == []
    assert w.list.count() == 0
    assert w.list.currentRow() == -1


def test_empty_list_resets_selection_cleanly(patched_env):
    _qapp()
    from core.academic_ui import Academic
    win = _make_fake_window(["Home", "Chats", "Actions", "Activity", "Connections", "Settings"])
    w = Academic(win)
    with patch("core.academic_ui.inbox.notices", return_value=_sample_rows()):
        w.refresh(notify=False)
        assert w.list.count() == 2
        w.list.setCurrentRow(1)
    # Dataset becomes empty on subsequent refresh
    with patch("core.academic_ui.inbox.notices", return_value=[]):
        w.refresh(notify=False)
        assert w.list.count() == 0
        assert w.list.currentRow() == -1


def test_stale_selection_falls_back_to_first_row(patched_env):
    _qapp()
    from core.academic_ui import Academic
    win = _make_fake_window(["Home", "Chats", "Actions", "Activity", "Connections", "Settings"])
    w = Academic(win)
    with patch("core.academic_ui.inbox.notices", return_value=_sample_rows()):
        w.selected = lambda: ("deleted_acc", "old@example.invalid", {"mid": "gone_mid"})
        w.refresh(notify=False)
        assert w.list.currentRow() == 0


def test_valid_selection_is_preserved_across_refresh(patched_env):
    _qapp()
    from core.academic_ui import Academic
    win = _make_fake_window(["Home", "Chats", "Actions", "Activity", "Connections", "Settings"])
    w = Academic(win)
    rows = _sample_rows()
    with patch("core.academic_ui.inbox.notices", return_value=rows):
        w.refresh(notify=False)
        w.list.setCurrentRow(1)
        w.refresh(notify=False)
        assert w.list.currentRow() == 1


def test_repeated_and_async_order_refresh_with_legacy_badge(patched_env):
    _qapp()
    from core.academic_ui import Academic
    win = _make_fake_window(["Home", "College", "Settings"])
    w = Academic(win)
    rows = _sample_rows()
    for current in (rows, [], [rows[1]], rows):
        with patch("core.academic_ui.inbox.notices", return_value=current):
            w.refresh(notify=False)
    assert win._rail_buttons[1].text() == " College (1)"
    assert w.list.count() == 2
