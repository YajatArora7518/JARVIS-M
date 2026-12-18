from types import SimpleNamespace


def test_memory_question_never_writes(monkeypatch):
    from memory import memory_manager as m
    writes = []
    monkeypatch.setattr(m, "remember", lambda k, v: writes.append((k, v)))
    monkeypatch.setattr(m, "query_memory", lambda topic: topic)
    assert m.parse_memory_command("What do you remember about music?") == "music"
    assert not writes
    m.parse_memory_command("remember green notebook")
    m.parse_memory_command("remember red notebook")
    assert len(writes) == 2 and writes[0][0] != writes[1][0]


def test_android_battery_validated(monkeypatch):
    from actions import mobile_pc_gateway as g
    calls = []
    mgr = object.__new__(g.AndroidDeviceManager)
    monkeypatch.setattr(mgr, "get_adb_path", lambda: "adb")
    def run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(stdout="  level: 79", returncode=0)
    monkeypatch.setattr(g.subprocess, "run", run)
    assert mgr._get_battery_level("bad serial") is None
    assert mgr._get_battery_level("device_01") == 79
    assert len(calls) == 1


def test_pane_reversal_keeps_width(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication, QWidget, QMainWindow
    from workspace_ui import WorkspaceWindow, _DisplayMotionController
    app = QApplication.instance() or QApplication([])
    win = QMainWindow()
    win.chat_sidebar = QWidget(win)
    win.right_frames_pane = QWidget(win)
    win._sidebar_saved_w = 225
    win._frames_saved_w = 326
    win._motion = _DisplayMotionController(win)
    win._motion.reduced_motion = False
    win.show()
    app.processEvents()
    for pane, toggle, saved, full in (
        (win.chat_sidebar, WorkspaceWindow._toggle_chat_sidebar, "_sidebar_saved_w", 225),
        (win.right_frames_pane, WorkspaceWindow._toggle_right_pane, "_frames_saved_w", 326),
    ):
        pane.resize(full, 200)
        toggle(win)
        pane.setMaximumWidth(92)
        toggle(win)
        assert pane.maximumWidth() == 92
        toggle(win)
        assert getattr(win, saved) == full
        win._motion.pause_all()
        assert pane.isHidden()
        toggle(win)
        win._motion.pause_all()
        assert pane.isVisible() and not win._motion._anims
    win.close()
