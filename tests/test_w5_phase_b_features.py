"""W5 Phase B TDD tests (strictly synthetic fake data, disposable UUID profile, zero PII)."""
from __future__ import annotations

import base64
import io
import json
import zipfile
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest


def _setup_disposable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    uid = str(uuid4())
    pdir = tmp_path / "JARVIS" / "profiles" / uid
    pdir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", uid)
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(pdir))
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")
    return pdir


def _make_docx_bytes(rows: list[list[str]], extra_para: str = "") -> bytes:
    tr_xml = ""
    for row in rows:
        cells = "".join(f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in row)
        tr_xml += f"<w:tr>{cells}</w:tr>"
    para_xml = f"<w:p><w:r><w:t>{extra_para}</w:t></w:r></w:p>" if extra_para else ""
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body><w:tbl>{tr_xml}</w:tbl>{para_xml}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def _make_xlsx_bytes(rows: list[list[str]]) -> bytes:
    strings: list[str] = []
    sheet_rows = ""
    for r_idx, row in enumerate(rows, 1):
        c_xml = ""
        for c_idx, val in enumerate(row):
            col = chr(ord("A") + c_idx)
            if val not in strings:
                strings.append(val)
            si = strings.index(val)
            c_xml += f'<c r="{col}{r_idx}" t="s"><v>{si}</v></c>'
        sheet_rows += f'<row r="{r_idx}">{c_xml}</row>'
    sst_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        + "".join(f"<si><t>{s}</t></si>" for s in strings)
        + "</sst>"
    )
    ws_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{sheet_rows}</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", sst_xml)
        z.writestr("xl/worksheets/sheet1.xml", ws_xml)
    return buf.getvalue()


def _make_pdf_bytes(text_lines: list[str]) -> bytes:
    cmds = " ".join(f"({line}) Tj 0 -18 Td" for line in text_lines)
    stream_txt = f"BT /F1 12 Tf 72 720 Td {cmds} ET"
    objs = [
        "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        "2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        "3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_txt)} >> stream\n{stream_txt}\nendstream endobj\n",
        "5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = ["%PDF-1.4\n"]
    offsets = []
    pos = len(out[0].encode("latin1"))
    for o in objs:
        offsets.append(pos)
        out.append(o)
        pos += len(o.encode("latin1"))
    xref = pos
    out.append(f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n")
    for off in offsets:
        out.append(f"{off:010d} 00000 n \n")
    out.append(f"trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n")
    return "".join(out).encode("latin1")


def test_w5_full_mail_and_attachment_extraction_pdf_docx_xlsx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_disposable(tmp_path, monkeypatch)
    from core.academic_inbox import analyze, extract_mail_details

    profile = {"name": "Aarav Sharma", "roll": "99100042"}
    cfg = {"trusted_domains": ["example.invalid"], "trusted_senders": []}

    body_text = (
        "Midterm Exam & Fee Notice for CS101.\n"
        "Date: 2026-12-28 at 10:00 AM.\n"
        "Fee due: INR 2500. Deadline: submit form by 2026-12-26 17:00.\n"
        "Instruction: Bring student ID card and report 15 minutes before exam."
    )
    pdf_bytes = _make_pdf_bytes([
        "CS101 Seating Roster",
        "99100042",
        "Name: Aarav Sharma",
        "Room: B315",
        "Seat: 14",
    ])
    docx_bytes = _make_docx_bytes(
        [["Roll", "Name", "Room", "Seat"], ["99100042", "Aarav Sharma", "B315", "14"]],
        extra_para="Venue confirmed: Room B315 Seat 14 on 2026-12-28 at 10:00 AM. Carry admit card.",
    )
    xlsx_bytes = _make_xlsx_bytes([["Roll Number", "Name", "Room", "Seat"], ["99100042", "Aarav Sharma", "B315", "14"]])

    msg = {
        "id": "m_full_1",
        "internalDate": "1797750000000",
        "payload": {
            "headers": [
                {"name": "Subject", "value": "CS101 Seating and Fee Notice"},
                {"name": "From", "value": "dean@example.invalid"},
            ],
            "mimeType": "multipart/mixed",
            "parts": [
                {"mimeType": "text/plain", "body": {"data": base64.urlsafe_b64encode(body_text.encode()).decode()}},
                {"filename": "seating.pdf", "body": {"size": len(pdf_bytes), "data": base64.urlsafe_b64encode(pdf_bytes).decode()}},
                {"filename": "roster.docx", "body": {"size": len(docx_bytes), "data": base64.urlsafe_b64encode(docx_bytes).decode()}},
                {"filename": "seats.xlsx", "body": {"size": len(xlsx_bytes), "data": base64.urlsafe_b64encode(xlsx_bytes).decode()}},
            ],
        },
    }
    item = analyze(msg, "college", "student@example.invalid", profile, ["CS101"], cfg, None)
    details = item.get("details") or extract_mail_details(body_text)
    assert any("2026-12-28" in d for d in details["dates"])
    assert any("10:00" in t for t in details["times"])
    assert any("B315" in r for r in details["rooms"])
    assert any("14" in s for s in details["seats"])
    assert details["deadlines"]
    assert any("2500" in a for a in details["amounts"])
    assert details["instructions"]
    assert item["match"] == "roll"


def test_w5_student_profile_save_atomic_and_lookup_room_seat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pdir = _setup_disposable(tmp_path, monkeypatch)
    from core.profile_manager import save_student_profile, get_student_profile
    from core.academic_inbox import lookup_student_allocation

    saved = save_student_profile(name="Aarav Sharma", roll_number="99100042", course_codes="CS101, MA102")
    assert saved["name"] == "Aarav Sharma"
    assert saved["roll_number"] == "99100042"
    assert saved["course_codes"] == ["CS101", "MA102"]

    loaded = get_student_profile()
    assert loaded == saved
    assert (pdir / "settings" / "profile.json").exists()

    # Exact lookup found -> "I found your roll number: Room X, Seat Y"
    fake_inbox = {
        "college:abc": {
            "items": [
                {
                    "account": "college",
                    "mid": "m1",
                    "subject": "CS101 Exam Seating",
                    "course": "CS101",
                    "match": "roll",
                    "matched_roll": "99100042",
                    "received": "2026-12-20T10:00:00+05:30",
                    "day": "2026-12-28",
                    "clock": "10:00",
                    "evidence": [["roll", "seats.xlsx", "sheet1 row 2", {"room": "B315", "seat": "14"}]],
                    "details": {"rooms": ["Room B315"], "seats": ["Seat 14"]},
                }
            ]
        }
    }
    found = lookup_student_allocation(student=loaded, data=fake_inbox)
    assert found["found"] is True
    assert "I found your roll number: Room B315, Seat 14" in found["message"]

    # Missing match -> honest "I did not find it" (no guessing)
    missing = lookup_student_allocation(student={"name": "Aarav Sharma", "roll_number": "99999999", "course_codes": ["CS101"]}, data=fake_inbox)
    assert missing["found"] is False
    assert missing["message"] == "I did not find it"


def test_w5_plan_proposal_requires_confirmation_and_once_only_announcements(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pdir = _setup_disposable(tmp_path, monkeypatch)
    from core.academic_inbox import build_plan_proposal, confirm_plan_proposal
    from core import mail_announcements as ma
    from datetime import datetime, timedelta, timezone

    ma._quiet_until = 0.0
    ma.typing = False
    ma.speaking = False
    now = datetime.now(timezone.utc)
    due_soon = now + timedelta(hours=1)
    sample_item = {
        "mid": "m_plan_1",
        "kind": "assignment",
        "suggested": True,
        "course": "CS101",
        "subject": "Assignment 3 Submission",
        "day": due_soon.date().isoformat(),
        "clock": due_soon.strftime("%H:%M"),
        "details": {
            "dates": ["2026-12-29"],
            "times": ["17:00"],
            "rooms": [],
            "seats": [],
            "deadlines": ["Deadline: 2026-12-29 17:00"],
            "amounts": [],
            "instructions": ["Submit PDF on Moodle"],
        },
    }
    proposal = build_plan_proposal(sample_item)
    assert proposal["confirmed"] is False
    assert proposal["status"] == "Unconfirmed"
    assert "confirm" in proposal["ask"].lower() or "create" in proposal["ask"].lower()
    assert not (pdir / "planning" / "followups.json").exists()

    unconfirmed = confirm_plan_proposal(proposal, confirmed=False)
    assert unconfirmed["status"] == "Unconfirmed"
    assert unconfirmed["confirmed"] is False
    assert not (pdir / "planning" / "followups.json").exists()

    confirmed = confirm_plan_proposal(proposal, confirmed=True)
    assert confirmed["status"] == "Confirmed"
    assert confirmed["confirmed"] is True
    assert confirmed["verified_readback"] is True
    saved = json.loads((pdir / "planning" / "followups.json").read_text(encoding="utf-8"))
    assert len(saved["items"]) == 1

    # Once-only announcements never speak over active TTS/user typing
    now = datetime.now(timezone.utc)
    ma.speaking = True
    assert ma.reserve([sample_item], now, True) == ([], False)
    ma.speaking = False
    ma.typing = True
    assert ma.reserve([sample_item], now, True) == ([], False)
    ma.typing = False
    first_batch, first_voice = ma.reserve([sample_item], now, True)
    assert len(first_batch) == 1 and first_voice is True
    second_batch, _ = ma.reserve([sample_item], now, True)
    assert second_batch == []


def test_w5_settings_profile_ui_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_disposable(tmp_path, monkeypatch)
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    from workspace_ui import WorkspaceWindow
    from core.profile_manager import get_student_profile

    app = QApplication.instance() or QApplication([])
    win = WorkspaceWindow()
    try:
        win.profile_name_edit.setText("Priya Nair")
        win.profile_roll_edit.setText("88200123")
        win.profile_courses_edit.setText("CS201, EC104")
        win._save_student_profile_ui()
        saved = get_student_profile()
        assert saved == {"name": "Priya Nair", "roll_number": "88200123", "course_codes": ["CS201", "EC104"]}
        assert "Profile saved" in win.profile_status_lbl.text()
    finally:
        win._explicit_quit = True
        win.close()
        app.processEvents()


def test_w5_w3_bugfixes_honest_failures_and_routing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_disposable(tmp_path, monkeypatch)
    from core.register_tools import initialize_all_tools, default_tool_registry
    from core.intent_router import classify_intent
    from core.study_documents import attachment_request

    initialize_all_tools()
    # 1. Plain error strings from file_controller never report success=True
    r1 = default_tool_registry.execute_tool("file_controller", {"action": "invalid_action_xyz", "path": str(tmp_path)})
    assert r1.success is False
    r2 = default_tool_registry.execute_tool("file_controller", {"action": "read", "path": str(tmp_path / "missing.txt")})
    assert r2.success is False

    # 2. Unknown telemetry metric returns honest failure instead of silently falling back to "all"
    r3 = default_tool_registry.execute_tool("system_info", {"metric": "unknown_metric_xyz"})
    assert r3.success is False

    # 3. English "Explain the error on my screen" routes to SCREEN_ANALYSIS (never hallucinating LLM chatter)
    assert classify_intent("Explain the error on my screen")["intent"] == "SCREEN_ANALYSIS"

    # 4. British "Summarise this PDF <path>" matches attachment_request with path
    req = attachment_request(rf"Summarise this PDF {tmp_path}\notes.pdf")
    assert req is not None and req.get("action") == "analyze"
    assert req.get("file_path", "").endswith("notes.pdf")

    # 5. TaskPlanner "open notepad and write ..." targets Notepad directly (not raw Desktop file)
    from agent.task_planner import TaskPlanner
    plan = TaskPlanner().create_plan("open notepad and write HELLO 42")
    assert plan is not None and plan.steps
    step4 = next(s for s in plan.steps if s.step_number == 4)
    assert step4.parameters.get("target_app") == "notepad"
    assert step4.parameters.get("content") == "HELLO 42"
