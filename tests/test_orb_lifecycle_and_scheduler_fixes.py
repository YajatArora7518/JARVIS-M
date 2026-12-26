"""Regression tests for BUG 1 (GoldenOrbWidget CFFI use-after-delete lifecycle)
and BUG 2 (WhatsApp ScheduledActions API & CRUD compatibility)."""
import datetime as dt
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest


def _get_qapp():
    from PyQt6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_orb_widget_thread_safe_audio_after_delete_no_runtime_error(tmp_path, monkeypatch):
    """Deleting GoldenOrbWidget while an audio callback thread feeds levels must never raise RuntimeError."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", str(uuid4()))
    from PyQt6 import sip
    from workspace_ui import WorkspaceWindow

    app = _get_qapp()
    win = WorkspaceWindow()
    assert hasattr(win, "golden_orb")
    orb = win.golden_orb

    # Simulate valid pre-delete audio feed from background thread
    errs = []

    def feed_audio(count=15):
        for i in range(count):
            try:
                win.set_audio_level(0.25 + 0.02 * (i % 5))
            except BaseException as exc:
                errs.append(exc)
            time.sleep(0.002)

    t1 = threading.Thread(target=feed_audio, args=(10,))
    t1.start()
    t1.join(timeout=3)
    app.processEvents()
    assert not errs, f"Unexpected pre-delete errors: {errs}"

    # Delete the underlying C++ GoldenOrbWidget while another background callback fires
    sip.delete(orb)
    t2 = threading.Thread(target=feed_audio, args=(15,))
    t2.start()
    t2.join(timeout=3)
    app.processEvents()
    assert not errs, f"Audio callback raised after GoldenOrbWidget deletion: {errs}"

    win.close()
    app.processEvents()


def test_orb_widget_replacement_and_recreation_lifecycle(tmp_path, monkeypatch):
    """Replacing/recreating GoldenOrbWidget must detach old orb cleanly and route audio to new orb."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", str(uuid4()))
    from PyQt6 import sip
    from core.orb_widget import GoldenOrbWidget
    from workspace_ui import WorkspaceWindow

    app = _get_qapp()
    win = WorkspaceWindow()
    old_orb = win.golden_orb
    old_orb.set_state("LISTENING")

    new_orb = GoldenOrbWidget(win, size=48)
    new_orb.set_state("SPEAKING")
    assert hasattr(win, "replace_golden_orb")
    win.replace_golden_orb(new_orb)
    new_orb.show()
    sip.delete(old_orb)

    # Background thread emits audio levels; new orb must receive them, zero exceptions
    errs = []

    def push():
        try:
            win.set_audio_level(0.6)
        except BaseException as exc:
            errs.append(exc)

    t = threading.Thread(target=push)
    t.start()
    t.join(timeout=2)
    app.processEvents()

    assert not errs
    assert win.golden_orb is new_orb
    assert new_orb.audio_level() > 0.0

    win.close()
    app.processEvents()


def test_jarvis_live_shutdown_stops_input_stream_and_audio_callbacks(tmp_path, monkeypatch):
    """Shutting down WorkspaceWindow/JarvisLive must stop active sounddevice streams and ignore in-flight callbacks."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", str(uuid4()))
    from PyQt6 import sip
    import main
    from workspace_ui import WorkspaceWindow

    app = _get_qapp()
    win = WorkspaceWindow()
    stopped = []
    closed = []

    class FakeStream:
        def stop(self):
            stopped.append(True)

        def close(self):
            closed.append(True)

    fake_stream = FakeStream()

    live = object.__new__(main.JarvisLive)
    live.ui = win
    live.tts_engine = None
    live.audio_in_queue = None
    live.out_queue = None
    live._loop = None
    live._is_speaking = False
    live._speaking_lock = threading.Lock()
    live._shutdown_event = threading.Event()
    live._stream_lock = threading.Lock()
    live._active_input_streams = [fake_stream]
    live._active_output_streams = []
    live._watchdog_running = False
    live._live_speech_generation = 0

    win.add_shutdown_hook(live.shutdown)
    win._quit_application()
    app.processEvents()

    assert live._shutdown_event.is_set()
    assert stopped == [True] and closed == [True]

    # Late CFFI callback firing after shutdown / widget deletion must not raise
    sip.delete(win)
    live._emit_audio_level(0.45)


def test_whatsapp_scheduled_actions_full_lifecycle_and_restart_persistence(tmp_path, monkeypatch):
    """list_scheduled, approved create, edit, weekly recurrence, cancel, and restart persistence via tool & store."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", str(uuid4()))
    from core.scheduled_whatsapp import ScheduledActions
    from core.tool_registry import default_tool_registry

    # 1. Empty list works via both store.rows()/store.list() and whatsapp tool
    store = ScheduledActions()
    assert store.rows() == []
    assert store.list() == []
    r_empty = default_tool_registry.execute_tool("whatsapp", {"action": "list_scheduled"})
    assert r_empty.success and r_empty.data.get("jobs") == []

    # 2. Create approved weekly recurring schedule safely (no dispatch/send)
    future_due = int((dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).timestamp())
    r_create = default_tool_registry.execute_tool(
        "whatsapp",
        {
            "action": "schedule",
            "contact": "+919876543210",
            "message": "Team standup reminder",
            "due": future_due,
            "weekly": True,
            "approved": True,
        },
    )
    assert r_create.success, r_create.message
    job_id = r_create.data.get("job_id")
    assert job_id

    # 3. Verify list_scheduled returns the saved recurring job across fresh instance (restart persistence)
    r_listed = default_tool_registry.execute_tool("whatsapp", {"action": "list_scheduled"})
    assert r_listed.success and len(r_listed.data["jobs"]) == 1
    job = r_listed.data["jobs"][0]
    assert job["id"] == job_id
    assert job["number"] == "+919876543210"
    assert job["text"] == "Team standup reminder"
    assert job["weekly"] is True
    assert job["state"] == "SCHEDULED"

    # 4. Edit existing schedule (preserves number & weekly when only message/due updated)
    new_due = future_due + 3600
    r_edit = default_tool_registry.execute_tool(
        "whatsapp",
        {
            "action": "edit_scheduled",
            "job_id": job_id,
            "message": "Updated weekly standup note",
            "due": new_due,
            "approved": True,
        },
    )
    assert r_edit.success, r_edit.message
    fresh_store = ScheduledActions()  # fresh DB connection (DB compatibility + restart persistence)
    rows_after_edit = fresh_store.rows()
    active_rows = [r for r in rows_after_edit if r["state"] == "SCHEDULED"]
    cancelled_rows = [r for r in rows_after_edit if r["state"] == "CANCELLED"]
    assert len(active_rows) == 1 and active_rows[0]["text"] == "Updated weekly standup note"
    assert active_rows[0]["weekly"] is True
    assert len(cancelled_rows) == 1 and cancelled_rows[0]["id"] == job_id

    # 5. Cancel active edited schedule cleanly
    new_job_id = active_rows[0]["id"]
    r_cancel = default_tool_registry.execute_tool("whatsapp", {"action": "cancel_scheduled", "job_id": new_job_id})
    assert r_cancel.success
    assert all(r["state"] == "CANCELLED" for r in ScheduledActions().rows())


def test_listen_audio_callback_and_rapid_ui_restart_safe(monkeypatch):
    """In-flight sounddevice callback across UI shutdown & rapid window restart must not raise."""
    import asyncio
    import numpy as np
    from PyQt6 import sip
    import main
    from workspace_ui import WorkspaceWindow

    app = _get_qapp()
    captured = {"cb": None, "stopped": 0, "closed": 0}
    callback_errors = []

    class FakeInputStream:
        def __init__(self, **kwargs):
            captured["cb"] = kwargs["callback"]
            self.active = True

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            self.close()

        def stop(self):
            captured["stopped"] += 1
            self.active = False

        def close(self):
            captured["closed"] += 1
            self.active = False

    main._ensure_voice_runtime_loaded()
    monkeypatch.setattr(main.sd, "InputStream", FakeInputStream)
    monkeypatch.setattr(main.sd, "query_devices", lambda *a, **k: {"name": "FakeMic", "default_samplerate": 16000, "max_input_channels": 1})

    win1 = WorkspaceWindow()
    live = object.__new__(main.JarvisLive)
    live.ui = win1
    live.tts_engine = None
    live.audio_in_queue = None
    live.out_queue = asyncio.Queue(maxsize=20)
    live._loop = None
    live._is_speaking = False
    live._speaking_lock = threading.Lock()
    live._shutdown_event = threading.Event()
    live._stream_lock = threading.Lock()
    live._active_input_streams = []
    live._active_output_streams = []
    live._managed_tasks = set()
    live._watchdog_running = False
    live._live_speech_generation = 0
    live._local_voice_active = True
    live._voice_barge_in = False
    live._last_speech_end = 0.0
    live._echo_guard_seconds = 0.0
    live._mic_stats = {"frames_captured": 0, "frames_accepted": 0, "frames_dropped": 0, "peak_since_start": 0.0}
    live._publish_voice_health = lambda: None
    win1.add_shutdown_hook(live.shutdown)

    async def _exercise():
        live._loop = asyncio.get_running_loop()
        task = asyncio.create_task(live._listen_audio())
        for _ in range(30):
            if captured["cb"] is not None:
                break
            await asyncio.sleep(0.02)
        assert captured["cb"] is not None

        cb_ref = captured["cb"]
        sample = np.full((160, 1), 3000, dtype=np.int16)

        def _spam_cffi():
            try:
                for _ in range(40):
                    cb_ref(sample, 160, None, None)
                    time.sleep(0.002)
            except BaseException as exc:
                callback_errors.append(exc)

        t = threading.Thread(target=_spam_cffi, daemon=True)
        t.start()
        await asyncio.sleep(0.02)
        win1._quit_application()
        sip.delete(win1)
        t.join(timeout=3.0)
        await asyncio.sleep(0.08)
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(_exercise())
    assert callback_errors == []
    assert captured["stopped"] >= 1 and captured["closed"] >= 1

    # Rapid restart with a fresh WorkspaceWindow stays live and clean
    win2 = WorkspaceWindow()
    win2.set_audio_level(0.55)
    app.processEvents()
    assert win2.golden_orb.is_alive()
    win2._quit_application()
    app.processEvents()
    sip.delete(win2)


def test_warm_async_worker_and_web_release_clean_shutdown(monkeypatch, tmp_path):
    """Ensure _warm_job QThread and web view cleanup terminate cleanly before QApplication teardown."""
    from PyQt6 import sip
    from PyQt6.QtWidgets import QApplication
    import workspace_ui
    from workspace_ui import WorkspaceWindow, _AsyncCallableWorker

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    win = WorkspaceWindow()
    started = threading.Event()

    def _slow_warm():
        started.set()
        for _ in range(40):
            if workspace_ui.QThread.currentThread().isInterruptionRequested():
                return {"stopped": True}
            time.sleep(0.02)
        return {"stopped": False}

    worker = _AsyncCallableWorker(_slow_warm, win)
    win._warm_job = worker
    worker.finished.connect(lambda _op=worker: win._clear_job_ref("_warm_job", _op))
    worker.start()
    assert started.wait(timeout=2.0)

    class _FakePage:
        def __init__(self):
            self.deleted = False

        def deleteLater(self):
            self.deleted = True

    class _FakeWeb:
        def __init__(self):
            self.stopped = False
            self.url = None
            self.page_obj = _FakePage()
            self.deleted = False

        def stop(self):
            self.stopped = True

        def setUrl(self, u):
            self.url = str(u.toString())

        def page(self):
            return self.page_obj

        def setParent(self, _p):
            pass

        def deleteLater(self):
            self.deleted = True

    fake_wv = _FakeWeb()
    win._exp_web_view = fake_wv
    win._prepare_app_shutdown()
    assert not worker.isRunning()
    assert win._exp_web_view is None
    assert fake_wv.stopped and fake_wv.deleted and fake_wv.page_obj.deleted
    assert fake_wv.url == "about:blank"
    win._quit_application()
    app.processEvents()
    sip.delete(win)
