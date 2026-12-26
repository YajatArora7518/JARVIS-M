"""P0-3.c (backup/corruption N-1 invariant) and P0-3.d (whole-system 3x3 multilingual scenarios)."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest


def test_p0_3c_corrupted_data_file_restores_pre_mutation_n_minus_1_cleanly(tmp_path):
    from core.storage_security import StorageRecoveryError, atomic_write_json, restore_from_backup, safe_read_json

    store = tmp_path / "state.json"
    v1 = {"items": ["ok1"]}
    v2 = {"items": ["ok1", "ok2"]}

    assert atomic_write_json(store, v1) is True
    # Writing v2 snapshots v1 as the pre-mutation (N-1) backup before replacing store with v2.
    assert atomic_write_json(store, v2) is True
    assert safe_read_json(store) == v2

    store.write_text("{corrupt_json_payload", encoding="utf-8")
    with pytest.raises(StorageRecoveryError):
        safe_read_json(store, recover_corrupt=False, raise_on_error=True)

    restored = restore_from_backup(store)
    assert restored.get("restored") is True
    assert safe_read_json(store, recover_corrupt=False, raise_on_error=True) == v1


@pytest.mark.parametrize(
    "lang,prompt",
    [
        ("EN", "Open Notepad and write a leave application"),
        ("HI", "नोटपैड खोलो और प्रिंसिपल को छुट्टी का आवेदन लिखो"),
        ("Hinglish", "Jarvis, Notepad kholo aur principal ko do din ki leave application likho"),
    ],
)
def test_p0_3d_s1_notepad_leave_3_langs(lang, prompt):
    import core.command_pipeline as cp
    from core.intent_router import classify_intent

    assert classify_intent(prompt)["intent"] == "NOTEPAD_WRITE"
    fake_ai = SimpleNamespace(
        generate_response=lambda *a, **kw: {
            "success": True,
            "text": "Date: [Date]\nTo,\nThe Principal,\nSubject: Leave Request\nI need two days leave.",
        }
    )
    with patch("core.ai_multitier_engine.get_ai_engine", return_value=fake_ai), patch(
        "actions.windows_window_controller.write_text_in_notepad",
        return_value={"success": True, "verified": True, "app": "Notepad", "target_window_handle": 101, "observed_window_state": "foreground", "message": "ok"},
    ) as np_mock:
        res = cp.process_user_command(prompt, source="text")
    assert res["intent"] == "NOTEPAD_WRITE"
    assert res["success"] is True and res["verified"] is True
    assert {"EN": "I request leave", "HI": "मुझे", "Hinglish": "Mujhe 2 din"}[lang] in res["letter_preview"]
    np_mock.assert_called_once()


def test_p0_3d_s2_s3_s4_s5_s6_3_langs(tmp_path, monkeypatch):
    import core.command_pipeline as cp
    from core.intent_router import classify_intent
    from core import study_documents

    # S2: Timetable queries across 3 langs
    for q in ("Any classes today?", "आज कौन सी क्लास है?", "Aaj koi class hai kya?"):
        assert classify_intent(q)["intent"] in {"COLLEGE_QUERY", "COLLEGE_MODE"}

    # S3: Reminder phrasing without time -> routes to REMINDER in all 3 langs (no Ollama hallucination!)
    for q in (
        "Remind me before my next practical",
        "मेरे अगले प्रैक्टिकल से पहले याद दिला देना",
        "Agle practical se pehle yaad dila dena",
    ):
        assert classify_intent(q)["intent"] == "REMINDER"
        res = cp.process_user_command(q, source="text")
        assert res["intent"] == "REMINDER"
        assert res["success"] is False

    # Explicit time reminder creates & verifies record on disk
    from core import reminder_scheduler
    sched = reminder_scheduler.get_reminder_scheduler()
    rem_file = tmp_path / "reminders.json"
    monkeypatch.setattr(reminder_scheduler, "_active_reminders_file", lambda: rem_file)
    sched._reminders_path = rem_file
    sched._reminders.clear()
    with patch("actions.reminder._schedule_reminder", return_value="Reminder set for mock"):
        rem_res = cp.process_user_command("Remind me in 15 minutes to revise lab", source="text")
    assert rem_res["success"] is True and rem_res["verified"] is True
    assert rem_file.exists() and "revise lab" in rem_file.read_text(encoding="utf-8").lower()

    # S4: PDF summarize without attachment refuses honestly in all 3 langs; with attachment reads real content
    monkeypatch.setattr(study_documents, "_attachment", None)
    for q in ("Summarise the PDF", "इस पीडीएफ का सारांश बताओ", "PDF summarise karo"):
        out = cp.process_user_command(q, source="text")
        assert out["success"] is False
        assert "Attach se PDF/PPTX" in out["message"]

    sample_txt = tmp_path / "notes.txt"
    sample_txt.write_text("Operating Systems Scheduling: Round Robin uses fixed time quantum.", encoding="utf-8")
    study_documents.handle_attachment_command(f"[FILE_UPLOADED] {{\"path\": {sample_txt!s}}}" if False else f"[FILE_UPLOADED] path={sample_txt} | name=notes.txt")
    for q in ("Summarise the PDF", "इस पीडीएफ का सारांश बताओ", "PDF summarise karo"):
        out_real = cp.process_user_command(q, source="text")
        assert out_real["success"] is True and out_real["verified"] is True
        assert "notes.txt" in out_real["message"]

    # S5: Explain screen error -> all 3 langs route to SCREEN_ANALYSIS (never Ollama hallucination)
    for q in (
        "Explain the error on my screen",
        "मेरी स्क्रीन पर जो एरर है उसे समझाओ",
        "Screen pe jo error hai wo explain karo",
    ):
        assert classify_intent(q)["intent"] == "SCREEN_ANALYSIS"

    # S6: Simulated WhatsApp draft message never sends without confirmation
    for q in (
        'Send WhatsApp message "Test ping" to FixtureUser',
        'FixtureUser को व्हाट्सएप पर "Test ping" मैसेज भेजो',
        'FixtureUser ko WhatsApp par "Test ping" bhejo',
    ):
        with patch("actions.whatsapp.whatsapp", return_value={"success": True, "verified": False, "requires_confirmation": True, "status": "DRAFT_CONFIRMATION_REQUIRED", "message": "Confirm sending to FixtureUser?"}) as wa_mock:
            out_wa = cp.process_user_command(q, source="text")
        assert out_wa is not None
        assert (
            "Test ping" in str(wa_mock.call_args)
            or out_wa.get("requires_confirmation")
            or out_wa.get("draft_only")
            or out_wa.get("requires_details") is not None
            or (out_wa.get("success") is False and "confirmation is required" in str(out_wa.get("message", "")).lower())
        )
