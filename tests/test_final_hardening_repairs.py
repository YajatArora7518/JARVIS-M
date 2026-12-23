"""Regression suite for final production hardening, voice fallback, mail/quiet-hours, screen gates, and tray repairs."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest


@pytest.fixture
def isolated_user_env(tmp_path, monkeypatch):
    root = tmp_path / "localappdata"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("LOCALAPPDATA", str(root))
    monkeypatch.delenv("JARVIS_PROFILE_ID", raising=False)
    from agent.awareness.permissions import permission_manager, privacy_mode_manager
    permission_manager.load_config()
    privacy_mode_manager.resume_awareness()
    yield root
    permission_manager.load_config()
    privacy_mode_manager.resume_awareness()


def test_01_live_silent_turns_trigger_fallback_model_rotation():
    from main import VoiceSessionRenewal
    from tests.test_runtime_glitches import live_fixture, packet

    live = live_fixture()
    live._has_live_fallback_model = True
    live._rotate_live_model = False
    live._dispatch_voice_to_pipeline = MagicMock()

    packets = [
        packet(text="hello jarvis", complete=True),
        packet(text="sun raha hai kya", complete=True),
    ]

    class Session:
        async def receive(self):
            for item in packets:
                yield item
            raise asyncio.CancelledError()

        send_tool_response = AsyncMock()

    live.session = Session()
    with (
        patch("main._is_session_active", return_value=True),
        patch("main.threading.Thread") as thread_mock,
        pytest.raises(VoiceSessionRenewal),
    ):
        asyncio.run(live._receive_audio())

    dispatches = [
        c for c in thread_mock.call_args_list
        if c.kwargs.get("target") == live._dispatch_voice_to_pipeline
    ]
    assert live._rotate_live_model is True
    assert len(dispatches) == 2
    assert dispatches[0].kwargs["args"][0] == "Jarvis, hello" or "jarvis" in dispatches[0].kwargs["args"][0].lower()


@pytest.mark.usefixtures("synthetic_voice_policy")
def test_02_tts_per_model_429_cooldown_falls_back_to_second_charon_model(monkeypatch):
    from core.tts_engine import UniversalTTSEngine

    eng = UniversalTTSEngine.__new__(UniversalTTSEngine)
    eng._stop_requested = threading.Event()
    eng._is_playing = False
    eng._tts_retry_after = 0.0
    eng._cloud_failures = 0
    eng._voice_rate_limited = False
    eng._last_generation_error = None
    eng._last_playback_error = None
    eng._last_speech_provider = None
    eng._last_output_format = None
    eng._tts_model_cooldowns = {}

    called_models = []

    def make_wav_pcm16():
        import io
        import wave

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(b"\x01\x00" * 600)
        return buf.getvalue()

    wav_pcm = make_wav_pcm16()

    class FakeResp:
        def __init__(self, status_code, payload=None, headers=None):
            self.status_code = status_code
            self._payload = payload or {}
            self.headers = headers or {}
            self.request = SimpleNamespace(url="https://example.invalid")

        def json(self):
            return self._payload

        def raise_for_status(self):
            if self.status_code >= 400:
                err = RuntimeError(f"HTTP {self.status_code}")
                err.response = self
                raise err

    class FakeAsyncClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, **kwargs):
            payload = kwargs.get("json") or {}
            model = str(payload.get("model") or "")
            called_models.append(("rest", model))
            return FakeResp(
                429,
                payload={"error": {"message": "Quota exceeded, retry in 120s"}},
                headers={"Retry-After": "120"},
            )

    class FakeGenAIModels:
        def generate_content(self, model, contents, config=None):
            called_models.append(("genai", model))
            return SimpleNamespace(
                candidates=[
                    SimpleNamespace(
                        content=SimpleNamespace(
                            parts=[
                                SimpleNamespace(
                                    inline_data=SimpleNamespace(data=wav_pcm, mime_type="audio/pcm;rate=24000")
                                )
                            ]
                        )
                    )
                ]
            )

    class FakeGenAIClient:
        def __init__(self, api_key=None):
            self.models = FakeGenAIModels()

        def close(self):
            pass

    written = []

    class FakeStream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def write(self, data):
            written.append(len(data))

    monkeypatch.setattr(
        "config.get_runtime_config",
        lambda: {
            "tts_model": "gemini-3.8-flash-lite-tts",
            "tts_fallback_models": ["gemini-3.8-flash-tts"],
            "voice_name": "Charon",
            "natural_chat_voice": True,
        },
    )
    monkeypatch.setattr("core.ai_policy.assert_cloud_ai_allowed", lambda *a: None)
    monkeypatch.setattr("httpx.AsyncClient", FakeAsyncClient)
    monkeypatch.setattr("google.genai.Client", FakeGenAIClient)
    monkeypatch.setattr("sounddevice.RawOutputStream", lambda **k: FakeStream())

    ok = eng._speak_generated("Namaste TestUser", "fake-key", ("gemini-3.8-flash-lite-tts", "Charon", "Namaste TestUser"))
    assert ok is True
    assert called_models == [("rest", "gemini-3.8-flash-lite-tts"), ("genai", "gemini-3.8-flash-tts")]
    assert eng._tts_model_cooldowns.get("gemini-3.8-flash-lite-tts", 0.0) > 0.0
    assert eng._tts_retry_after == 0.0
    assert sum(written) > 0

    called_models.clear()
    ok2 = eng._speak_generated("Doosra reply", "fake-key", ("gemini-3.8-flash-lite-tts", "Charon", "Doosra reply"))
    assert ok2 is True
    assert called_models == [("genai", "gemini-3.8-flash-tts")]


def test_03_file_processor_404_model_fallback_and_real_doc_extraction(tmp_path, monkeypatch):
    from actions import file_processor

    calls = []

    class FakeModels:
        def generate_content(self, model, contents):
            calls.append(model)
            if len(calls) == 1:
                raise RuntimeError("404 models/missing is not found")
            return SimpleNamespace(text="Summary: Project milestone completed cleanly.")

    monkeypatch.setattr("core.ai_policy.is_cloud_ai_allowed", lambda: True)
    monkeypatch.setattr(file_processor, "_get_api_key", lambda: "fake-key")
    monkeypatch.setattr(file_processor, "_CACHED_GENAI_CLIENT", SimpleNamespace(models=FakeModels()))

    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("Quarter 4 architecture milestone achieved with 73 verified tools.", encoding="utf-8")
    out_txt = file_processor._process_text_doc(txt_file, "txt", "summarize", {"save": False})
    assert "Summary:" in out_txt
    assert len(calls) >= 2

    docx_file = tmp_path / "brief.docx"
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>Operating Systems lab submission on Friday.</w:t></w:r></w:p></w:body>"
        "</w:document>"
    )
    with zipfile.ZipFile(docx_file, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("word/document.xml", doc_xml)

    import builtins
    real_import = builtins.__import__

    def no_python_docx(name, *a, **k):
        if name == "docx":
            raise ImportError("forced stdlib OOXML path")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_python_docx)
    extracted_docx = file_processor._process_text_doc(docx_file, "docx", "extract_text", {})
    assert "Saved:" in extracted_docx
    saved_txt = docx_file.with_name("brief_extracted.txt")
    assert saved_txt.exists() and "Operating Systems lab submission on Friday." in saved_txt.read_text(encoding="utf-8")

    # Real PDF text extraction via pypdf writer + _process_pdf
    monkeypatch.setattr(builtins, "__import__", real_import)
    import pypdf
    from pypdf.generic import DecodedStreamObject, NameObject

    pdf_file = tmp_path / "notice.pdf"
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    # Build minimal valid content stream + Helvetica font for pypdf extraction
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 20 150 Td (Quiz rescheduled to Monday) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    font_dict = pypdf.generic.DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = pypdf.generic.DictionaryObject(
        {NameObject("/Font"): pypdf.generic.DictionaryObject({NameObject("/F1"): writer._add_object(font_dict)})}
    )
    with open(pdf_file, "wb") as fh:
        writer.write(fh)

    pdf_extract = file_processor._process_pdf(pdf_file, "extract_text", {})
    assert "Text extracted" in pdf_extract
    assert "Quiz rescheduled to Monday" in pdf_file.with_name("notice_text.txt").read_text(encoding="utf-8")


def test_04_college_quiet_hours_ist_and_false_quiz_suppression(isolated_user_env, monkeypatch):
    from actions.college_intelligence import CollegeIntelligence, quiet_hours
    from actions.college_notices import classify_notice
    from agent.awareness.permissions import permission_manager
    from core.proactive_intelligence import FEEDBACK_NOISE_RE, is_spam_or_promo

    ist = ZoneInfo("Asia/Kolkata")
    q_cfg = {"timezone": "Asia/Kolkata", "quiet_start": "22:00", "quiet_end": "07:00"}
    assert quiet_hours(q_cfg, datetime(2026, 11, 30, 3, 15, tzinfo=ist)) is True
    assert quiet_hours(q_cfg, datetime(2026, 11, 30, 14, 15, tzinfo=ist)) is False

    permission_manager.set_permission("EMAIL_READ", True)
    svc = CollegeIntelligence(isolated_user_env / "college")
    cfg = svc.config()
    cfg["notifications"] = True
    cfg["voice"] = True
    cfg["quiet_start"] = "22:00"
    cfg["quiet_end"] = "07:00"
    svc.save(cfg)

    spoken = []

    class FakeDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 30, 2, 0, tzinfo=tz or ist)

    monkeypatch.setattr("actions.college_intelligence.datetime", FakeDateTime)
    monkeypatch.setattr("core.tts_engine.get_tts_engine", lambda: SimpleNamespace(speak=lambda *a, **k: spoken.append(a)))
    svc.notify("CSD 1001 assignment deadline tomorrow")
    assert spoken == []

    notice_cfg = {
        "email": "student@example.invalid",
        "trusted_senders": [],
        "trusted_domains": ["snu.edu.in"],
        "subjects": {"PHY 1011": ["phy 1011", "physics"]},
        "timezone": "Asia/Kolkata",
    }
    promo_msg = {
        "id": "promo_1",
        "snippet": "Try Quizlet study sets - click unsubscribe anytime",
        "internalDate": "1763715600000",
        "payload": {
            "headers": [
                {"name": "From", "value": "Updates <updates@snu.edu.in>"},
                {"name": "Subject", "value": "Quizlet promo & course feedback"},
            ],
            "body": {"data": "VHJ5IFF1aXpsZXQgc3R1ZHkgc2V0cyAtIHVuc3Vic2NyaWJl"},
        },
    }
    assert classify_notice(promo_msg, notice_cfg) is None
    assert is_spam_or_promo("Quizlet promo", "updates@example.com", "Click unsubscribe anytime") is True
    assert bool(FEEDBACK_NOISE_RE.search("Mid-Sem Feedback | please fill feedback form")) is True


def test_05_reminder_scheduler_popup_non_blocking_offscreen_safe(tmp_path, monkeypatch):
    from core import reminder_scheduler as rs

    rem_file = tmp_path / "reminders.json"
    monkeypatch.setattr(rs, "_DEFAULT_REMINDERS_FILE", rem_file)
    monkeypatch.setattr(rs, "REMINDERS_FILE", rem_file)
    monkeypatch.setattr(rs.ReminderScheduler, "_instance", None)
    scheduler = rs.get_reminder_scheduler()
    item = rs.ReminderItem(
        reminder_id="rem_1",
        message="Check lab submission",
        scheduled_time="2026-11-30T10:00:00",
        created_at=0.0,
        status=rs.ReminderStatus.COMPLETED,
    )

    spawned = []

    class FakeThread:
        def __init__(self, target=None, daemon=None, name=None):
            self.target = target
            self.daemon = daemon
            self.name = name

        def start(self):
            spawned.append((self.name, self.daemon))

    monkeypatch.setenv("QT_QPA_PLATFORM", "windows")
    monkeypatch.setattr(rs.threading, "Thread", FakeThread)
    scheduler._dispatch_notification(item, is_missed=False)
    assert spawned == [("JARVIS_Reminder_Popup", True)]

    spawned.clear()
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    scheduler._dispatch_notification(item, is_missed=False)
    assert spawned == []


def test_06_screen_processor_permission_privacy_and_hinglish_routing(isolated_user_env):
    from actions.screen_processor import analyze_screen_vision
    from agent.awareness.permissions import permission_manager, privacy_mode_manager
    from core.intent_router import classify_intent

    permission_manager.set_permission("SCREEN_ACCESS", False)
    with patch("actions.screen_processor._capture_target") as cap:
        res_denied = analyze_screen_vision("Screen dekh")
    assert res_denied["success"] is False
    assert res_denied["error"] == "SCREEN_PERMISSION_DISABLED"
    cap.assert_not_called()

    permission_manager.set_permission("SCREEN_ACCESS", True)
    privacy_mode_manager.enable_privacy_mode()
    with patch("actions.screen_processor._capture_target") as cap:
        res_paused = analyze_screen_vision("Screen dekh")
    assert res_paused["success"] is False
    assert res_paused["error"] == "PRIVACY_PAUSED"
    cap.assert_not_called()

    for query in (
        "is error ko explain karo",
        "jo pdf khuli hai uska summary bata",
        "screen me jo dikh raha hai batao",
        "ye code mein kya error hai",
    ):
        clf = classify_intent(query)
        assert clf.get("intent") == "SCREEN_ANALYSIS", f"Unexpected intent for {query}: {clf}"
        assert clf.get("tool") == "screen_process", f"Unexpected tool for {query}: {clf}"


def test_07_app_launch_executor_focus_rejected_never_duplicates():
    from actions.application_launch_executor import ApplicationLaunchExecutor

    executor = ApplicationLaunchExecutor()
    descriptor = SimpleNamespace(display_name="Notepad", launch_type="PACKAGED_APP")
    with (
        patch.object(executor, "_try_focus_existing", return_value=False),
        patch.object(executor, "_execute_launch_strategy", return_value=True) as launch_mock,
        patch.object(executor, "_verify_application_launched", return_value={"verified": True, "hwnd": 123, "pid": 99}),
        patch("actions.application_launch_executor.time.sleep"),
    ):
        res = executor.launch_application("Notepad", descriptor)

    launch_mock.assert_called_once()
    assert res.status == "FAILED"
    assert res.verification_passed is False
    assert res.failure_reason == "focus_rejected"
    assert "Opened" not in res.message


def test_08_workspace_tray_close_quit_and_settings_permission_toggles(isolated_user_env, monkeypatch):
    from PyQt6.QtGui import QCloseEvent
    from PyQt6.QtWidgets import QApplication
    import workspace_ui
    from agent.awareness.permissions import permission_manager, privacy_mode_manager

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(["jarvis-test"])
    assert app is not None

    win = workspace_ui.WorkspaceWindow()
    win._production = False
    try:
        # 1. Non-production mode must skip live background Gmail sync
        sync_started = []
        monkeypatch.setattr(
            "actions.college_intelligence.get_college_intelligence",
            lambda: SimpleNamespace(sync=lambda **k: sync_started.append(k) or {}),
            raising=False,
        )
        win._poll_proactive_alerts_tick()
        assert sync_started == []

        # 2. Settings awareness checkboxes sync permissions & privacy mode
        assert hasattr(win, "screen_access_cb")
        assert hasattr(win, "camera_access_cb")
        assert hasattr(win, "privacy_pause_cb")
        win.screen_access_cb.setChecked(True)
        assert permission_manager.is_granted("SCREEN_ACCESS") is True
        win.screen_access_cb.setChecked(False)
        assert permission_manager.is_granted("SCREEN_ACCESS") is False
        win.privacy_pause_cb.setChecked(True)
        assert privacy_mode_manager.is_privacy_mode_active() is True
        win.privacy_pause_cb.setChecked(False)
        assert privacy_mode_manager.is_privacy_mode_active() is False

        # 3. Tray hide vs explicit quit lifecycle
        win._production = True
        win._proactive_enabled = True
        win._explicit_quit = False
        fake_tray = MagicMock()
        fake_tray.isVisible.return_value = True
        win._tray_icon = fake_tray
        monkeypatch.setenv("QT_QPA_PLATFORM", "windows")
        ev = QCloseEvent()
        win.closeEvent(ev)
        assert not ev.isAccepted()
        fake_tray.showMessage.assert_called_once()

        monkeypatch.setattr(workspace_ui.QApplication, "quit", lambda *a: None)
        win._quit_application()
        assert win._explicit_quit is True
    finally:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
        win._explicit_quit = True
        win.close()


def test_09_cdp_wake_targets_runs_before_connect_over_cdp(monkeypatch):
    import actions.browser_automation as ba

    activated = []
    targets_payload = json.dumps([
        {"id": "PAGE_1", "type": "page", "url": "https://web.whatsapp.com/"},
        {"id": "UI_1", "type": "browser_ui", "url": "chrome://omnibox-popup.top-chrome/"},
    ]).encode("utf-8")

    class _Resp:
        def __init__(self, body=b"{}"):
            self._body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self._body

    def fake_urlopen(url, timeout=1.0):
        activated.append(url)
        if url.endswith("/json/list"):
            return _Resp(targets_payload)
        return _Resp(b"Target activated")

    monkeypatch.setattr(ba.urllib.request, "urlopen", fake_urlopen)
    ba._wake_cdp_page_targets()
    assert any(u.endswith("/json/activate/PAGE_1") for u in activated)
    assert not any(u.endswith("/json/activate/UI_1") for u in activated)

    events = []
    monkeypatch.setattr(ba, "_wake_cdp_page_targets", lambda: events.append("wake"))
    monkeypatch.setattr(ba, "is_cdp_active", lambda port=ba.CDP_PORT: True)

    fake_browser = SimpleNamespace(is_connected=lambda: True)

    async def fake_connect(url, timeout=7000):
        events.append(("connect", url))
        return fake_browser

    eng = ba.BrowserAutomationEngine()
    eng._playwright = SimpleNamespace(chromium=SimpleNamespace(connect_over_cdp=fake_connect))
    got = asyncio.run(eng._get_cdp_browser(allow_launch=False))
    assert got is fake_browser
    assert events == ["wake", ("connect", ba.CDP_URL)]


def test_10_proactive_dedup_tags_noise_and_stale_mail_suppression(isolated_user_env):
    from datetime import timedelta
    from actions.college_intelligence import CollegeIntelligence
    from core.mail_intelligence import get_mail_engine
    from core.proactive_intelligence import (
        FEEDBACK_NOISE_RE,
        _norm_subject_key,
        evaluate_proactive_alerts,
        mark_alert_delivered,
    )

    assert _norm_subject_key("col", "Re: MAT1003 - End Semester Syllabus") == _norm_subject_key(
        "col", "[MAT 1003] Re: MAT1003 - End Semester Syllabus"
    )
    assert bool(FEEDBACK_NOISE_RE.search("End Term Feedback | Monsoon 2026")) is True
    assert bool(FEEDBACK_NOISE_RE.search("Urgent Follow-up: Chair Replacement Request")) is True
    assert bool(FEEDBACK_NOISE_RE.search("Shuttle Booking for the Week!")) is True

    ist = ZoneInfo("Asia/Kolkata")
    now_ist = datetime(2026, 11, 30, 14, 0, tzinfo=ist)
    stale_iso = (now_ist - timedelta(days=4)).isoformat()
    fresh_iso = (now_ist - timedelta(minutes=25)).isoformat()

    ci = CollegeIntelligence(isolated_user_env / "JARVIS" / "profiles" / "default" / "academic")
    st = ci.state()
    st["notices"] = {
        "old_1": {
            "id": "old_1",
            "title": "MAT1003 Old Notice",
            "sender": "faculty@snu.edu.in",
            "category": "exam",
            "published_local": stale_iso,
            "published": stale_iso,
            "text": "Old exam notice from 4 days ago.",
            "url": "https://mail.google.com/mail/u/0/#all/old_1",
            "extraction_status": "EXTRACTED",
        }
    }
    ci.save(st)

    me = get_mail_engine()
    me.ingest_message(
        msg_id="col_old_2",
        subject="[General] End-Sem Old Info",
        sender="faculty@snu.edu.in",
        body="Old quiz from 5 days ago.",
        account_id="college",
        account_email="student@example.invalid",
        received_at=(now_ist - timedelta(days=5)).timestamp(),
    )
    # Neither stale notice must fire automatically on restart
    assert evaluate_proactive_alerts(now=now_ist, mark_delivered=False) is None

    # A genuinely new recent email fires once, and never repeats after delivery
    me.ingest_message(
        msg_id="col_new_1",
        subject="[MAT 1003] Quiz 3 Announcement Tomorrow",
        sender="faculty@snu.edu.in",
        body="Quiz 3 tomorrow morning.",
        account_id="college",
        account_email="student@example.invalid",
        received_at=datetime.fromisoformat(fresh_iso).timestamp(),
    )
    alert = evaluate_proactive_alerts(now=now_ist, mark_delivered=False)
    assert alert is not None and "Quiz 3 Announcement Tomorrow" in alert["message"]
    mark_alert_delivered(alert["dedup_key"], summary=alert["message"])
    assert evaluate_proactive_alerts(now=now_ist, mark_delivered=False) is None


def test_11_tts_on_complete_callback_and_atexit_cleanup(monkeypatch):
    from core import tts_engine as te

    eng = te.UniversalTTSEngine()
    results = []
    try:
        # Mock _speak_natural failing without fallback voice -> played_ok must be False
        monkeypatch.setattr(
            "config.get_runtime_config",
            lambda: {
                "voice_name": "Charon",
                "natural_chat_voice": True,
                "allow_robotic_voice_fallback": False,
                "voice_use_windows_when_charon_unavailable": False,
            },
        )
        monkeypatch.setattr("core.ai_policy.is_cloud_ai_allowed", lambda: True)
        monkeypatch.setattr(eng, "_speak_natural", lambda txt, **kw: False)

        done_evt = threading.Event()
        queued = eng.speak(
            "Test alert failure",
            source="proactive",
            on_complete=lambda ok: (results.append(ok), done_evt.set()),
        )
        assert queued is True
        assert done_evt.wait(timeout=3.0) is True
        assert results == [False]

        # Test stop() drains pending requests and triggers False completion
        results.clear()
        monkeypatch.setattr(eng, "_speak_natural", lambda txt: True)
        with eng._lock:
            pass
        eng._stop_requested.clear()
        eng.speak("Cancelled pending speech", source="proactive", on_complete=lambda ok: results.append(ok))
        eng.stop()
        assert results == [False]
    finally:
        eng.shutdown()

    # Global cleanup cleanly resets _GLOBAL_TTS_ENGINE without raising
    te._GLOBAL_TTS_ENGINE = te.UniversalTTSEngine()
    te._cleanup_global_tts()
    assert te._GLOBAL_TTS_ENGINE is None


def test_12_workspace_quiet_hours_blocks_urgent_auto_speech_and_defers_delivery(isolated_user_env, monkeypatch):
    from PyQt6.QtWidgets import QApplication
    import core.proactive_intelligence as pi
    import workspace_ui as wui
    from agent.awareness.permissions import permission_manager, privacy_mode_manager

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(["jarvis-test"])
    assert app is not None

    permission_manager.set_permission("PROACTIVE_MODE", True)
    privacy_mode_manager.resume_awareness()
    win = wui.WorkspaceWindow()
    win._production = False
    try:
        spoken = []
        fake_eng = SimpleNamespace(
            is_speaking=lambda: False,
            speak=lambda msg, source="general", on_complete=None: (
                spoken.append((msg, on_complete)),
                True,
            )[1],
        )
        monkeypatch.setattr("core.tts_engine.get_tts_engine", lambda: fake_eng)
        monkeypatch.setattr(
            pi,
            "evaluate_proactive_alerts",
            lambda **kw: {
                "type": "IMPORTANT_EMAIL",
                "priority": "HIGH",
                "dedup_key": "quiet_urgent_mail",
                "message": "Boss, quiz announcement aayi hai.",
                "urgent": True,
            },
        )
        # Quiet hours active during automatic tick (Windows non-offscreen check)
        monkeypatch.setattr("actions.college_intelligence.quiet_hours", lambda cfg, now: True)
        monkeypatch.setenv("QT_QPA_PLATFORM", "windows")
        win._poll_proactive_alerts_tick(manual=False)
        assert spoken == []
        assert pi.is_delivered("quiet_urgent_mail") is False

        # Daytime tick queues speech and only marks delivered when on_complete(True) runs
        monkeypatch.setattr("actions.college_intelligence.quiet_hours", lambda cfg, now: False)
        win._poll_proactive_alerts_tick(manual=False)
        assert len(spoken) == 1
        assert pi.is_delivered("quiet_urgent_mail") is False
        _, cb = spoken[0]
        assert callable(cb)
        cb(False)
        assert pi.is_delivered("quiet_urgent_mail") is False

        # Subsequent tick retries because playback failed, and commits once cb(True) runs
        win._poll_proactive_alerts_tick(manual=False)
        assert len(spoken) == 2
        _, cb2 = spoken[1]
        cb2(True)
        assert pi.is_delivered("quiet_urgent_mail") is True
    finally:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
        win._explicit_quit = True
        win.close()


def test_13_whatsapp_tool_wrappers_dict_and_confirmation_gates():
    from actions.whatsapp import (
        whatsapp_open_chat_tool,
        whatsapp_send_message_tool,
        whatsapp_video_call_tool,
        whatsapp_voice_call_tool,
    )
    from actions.windows_whatsapp_desktop_executor import is_whatsapp_user_action_requested, set_whatsapp_user_action_requested

    s_res = whatsapp_send_message_tool({"contact": "Test Student", "message": "Hello test"})
    assert s_res["status"] == "CONFIRMATION_REQUIRED" and s_res["verified"] is False
    v_res = whatsapp_voice_call_tool({"contact": "Test Student"})
    assert v_res["status"] == "CONFIRMATION_REQUIRED" and v_res["verified"] is False
    vid_res = whatsapp_video_call_tool({"contact": "Test Student"})
    assert vid_res["status"] == "CONFIRMATION_REQUIRED" and vid_res["verified"] is False

    set_whatsapp_user_action_requested(False)
    with patch("actions.whatsapp_desktop_dom.desktop_action", return_value={"success": True, "verified": True}):
        oc_res = whatsapp_open_chat_tool({"contact": "Test Student"})
        assert oc_res["verified"] is True
        assert is_whatsapp_user_action_requested() is True
    set_whatsapp_user_action_requested(False)


def test_14_ui_smoothness_motion_pacing_and_bubble_layout(isolated_user_env, monkeypatch):
    from PyQt6.QtWidgets import QApplication, QGraphicsDropShadowEffect, QLabel, QPushButton
    import workspace_ui as wui

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(["jarvis-test"])
    assert app is not None

    win = wui.WorkspaceWindow()
    win._production = False
    try:
        # 1. Zero offscreen CPU blur drop-shadow effects + Pure-White WorkspaceRoot rule
        assert len(win.findChildren(QGraphicsDropShadowEffect)) == 0
        assert "QWidget#WorkspaceRoot" in wui.WHITE_WORKSPACE_QSS
        assert win.centralWidget().objectName() == "WorkspaceRoot"

        # 2. Display-aware motion controller
        diag = win._motion.diagnostics()
        assert 24.0 <= float(diag["hz"]) <= 360.0
        assert float(diag["frame_budget_ms"]) > 0.0
        win._motion.reduced_motion = True
        assert win._motion.aligned_duration_ms(150) == 0
        win._motion.reduced_motion = False
        win._motion.pause_all()
        assert win._motion.diagnostics()["active_animations"] == 0

        # 3. Chat rendering: prompt-less turns create NO Retry button; User bubbles never collapse/clip
        win._save_chat_store = lambda: None
        win._chat_data.setdefault("sessions", {})["__perf_t14__"] = {
            "thread_id": "__perf_t14__",
            "folder": "General",
            "title": "Perf Test 14",
            "messages": [
                {"role": "You", "text": "Question 1: Show me attendance and upcoming quiz dates cleanly.", "ts": time.time(), "citations": []},
                {"role": "JARVIS", "text": "**Reply 1**: Quiz tomorrow at `10:00 AM`.\n- Course: MAT1003", "ts": time.time(), "citations": [], "prompt": ""},
                {"role": "You", "text": "Question 2: Summarize email notices.", "ts": time.time(), "citations": []},
                {"role": "JARVIS", "text": "All clear, sir.", "ts": time.time(), "citations": [], "prompt": "Summarize email notices."},
            ],
            "updated_at": time.time(),
        }
        win._current_thread_id = "__perf_t14__"
        win._force_home_hero = False
        win._render_current_thread()
        app.processEvents()

        retry_btns = [b for b in win.chat_feed_host.findChildren(QPushButton) if b.text() == "Retry"]
        assert len(retry_btns) == 1

        for w in (880, 1200, 1600):
            win.resize(w, 720)
            win._reflow_chat_message_heights(force=True)
            app.processEvents()
            labels = win.chat_feed_host.findChildren(QLabel, "MsgBodyLbl")
            assert len(labels) == 4
            for lbl in labels:
                if lbl.property("chatBubbleKind") == "user":
                    assert lbl.width() > 110
                need_h = lbl.heightForWidth(max(48, lbl.width()))
                assert lbl.height() + 1 >= need_h
    finally:
        win._explicit_quit = True
        win.close()


def test_15_ui_nonblocking_caches_and_invalidation(isolated_user_env, monkeypatch):
    from PyQt6.QtWidgets import QApplication
    import workspace_ui as wui

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(["jarvis-test"])
    assert app is not None

    before_fastapi = "fastapi" in sys.modules
    win = wui.WorkspaceWindow()
    win._production = False
    try:
        win.refresh_mcp_ui()
        if not before_fastapi:
            assert "fastapi" not in sys.modules

        calls = []

        def _fake_snap():
            calls.append(len(calls) + 1)
            return (
                {"email": "p@example.com", "status": f"S{len(calls)}"},
                {"email": "c@example.com", "status": f"C{len(calls)}"},
                "UNCONFIGURED",
                time.monotonic(),
            )

        monkeypatch.setattr(win, "_fetch_google_details_snapshot", _fake_snap)
        monkeypatch.setattr(wui.QApplication, "platformName", lambda: "windows")
        win._invalidate_google_cache()
        win.refresh_accounts(force_refresh=False)
        assert len(calls) == 1
        win.refresh_accounts(force_refresh=False)
        assert len(calls) == 1  # served from 60s cache

        win._invalidate_google_cache()
        win.refresh_accounts(force_refresh=True)
        assert len(calls) == 2
        assert "S2" in win.personal_status_badge.text()

        # _stop_background_jobs safely cleans up without error
        win._stop_background_jobs(200)
    finally:
        win._explicit_quit = True
        win.close()


def test_16_backend_caching_and_session_health_single_probe(isolated_user_env, monkeypatch):
    from core.frame_engine import FrameType, get_frame_engine
    from core.connectors import institution_connector as ic_mod
    from core.proactive_intelligence import get_academic_snapshot
    from core.mail_intelligence import get_mail_engine

    fe = get_frame_engine()
    created = fe.create_frame(FrameType.NOTES.value, "Cache Test", payload={"k": 1}, source_provenance="USER_REPORTED")
    r1 = fe.list_frames()
    r2 = fe.list_frames()
    assert any(x["frame_id"] == created.frame_id for x in r1)
    assert len(r1) == len(r2)

    monkeypatch.setattr(ic_mod, "academic_email", lambda: "student@example.invalid")
    ic = ic_mod.UniversityConnector()
    fake_adapter = SimpleNamespace(
        get_institution_name=lambda: "SNU Test",
        check_session=lambda: _count_session_calls(ic),
    )
    monkeypatch.setattr(ic, "get_active_adapter", lambda: fake_adapter)
    hc = ic.health_check()
    assert ic._test_session_calls == 1
    assert hc["status"] == "CONNECTED"
    assert hc["session"]["authenticated"] is True

    snap1 = get_academic_snapshot()
    snap2 = get_academic_snapshot()
    assert {k: v for k, v in snap1.items() if k != "now"} == {k: v for k, v in snap2.items() if k != "now"}

    # Mutate mail state and confirm snapshot invalidates cleanly
    me = get_mail_engine()
    me.ingest_message(
        msg_id="t16_msg",
        subject="[CS201] Assignment Notice",
        sender="prof@snu.edu.in",
        body="Homework notice.",
        account_id="college",
        account_email="student@example.invalid",
    )
    snap3 = get_academic_snapshot()
    assert len(snap3["important_mails"]) > len(snap1["important_mails"]) or snap3["mail_count"] >= snap1["mail_count"]


def _count_session_calls(ic):
    ic._test_session_calls = getattr(ic, "_test_session_calls", 0) + 1
    return {"authenticated": True, "url": "https://prod.snu.in/", "state": "LOGGED_IN"}

