"""P0-2 regression & property tests for strict college seat/exam lookup, permissions, identity, routing, and attachments."""
from __future__ import annotations

import base64
import random
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch
from uuid import uuid4
import sys

import pytest


def _setup_disposable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    uid = str(uuid4())
    pdir = tmp_path / "JARVIS" / "profiles" / uid
    pdir.mkdir(parents=True, exist_ok=True)
    for k in ("LOCALAPPDATA", "APPDATA", "HOME", "USERPROFILE", "TEMP", "TMP"):
        monkeypatch.setenv(k, str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", uid)
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(pdir))
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")
    return pdir


def _row(code: str, room: str, seat: str = "14", *, roll: str = "0026000042", exam: str = "Midsem", term: str = "Spring 2027", day: str = "2027-03-10", source: str = "seating.pdf", where: str = "page 2", revision: int = 1, received: str = "2027-03-01T10:00:00+05:30", account_email: str = "", student_name: str = ""):
    fields = {"room": room, "seat": seat, "roll": roll}
    if student_name:
        fields["name"] = student_name
    item = {
        "course": code,
        "subject": f"{code} {term} {exam} Seating",
        "matched_roll": roll,
        "match": "roll",
        "exam": exam,
        "term": term,
        "day": day,
        "revision": revision,
        "received": received,
        "evidence": [["roll", source, where, fields]],
    }
    if account_email:
        item["account_email"] = account_email
    return item


STUDENT = {
    "name": "Riya Verma",
    "roll_number": "0026000042",
    "course_codes": ["PHY101", "MAT101"],
}


def test_p02_a_command_covers_every_permission_provider_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_disposable(tmp_path, monkeypatch)
    from core import academic_inbox as inbox
    from actions import college_intelligence as ci_mod
    from agent.awareness import permissions as perm_mod
    from core import operator_actions as ops

    # 1. Privacy mode active -> PRIVACY_MODE_ACTIVE
    ci = ci_mod.get_college_intelligence()
    monkeypatch.setattr(perm_mod.privacy_mode_manager, "is_privacy_mode_active", lambda: True)
    with pytest.raises(ci_mod.CollegeError, match="PRIVACY_MODE_ACTIVE"):
        ci.permitted()
    assert "check access and provider status" in ops.command("check my seat")["message"].lower()

    # 2. Permission missing -> PERMISSION_REQUIRED_EMAIL_READ
    monkeypatch.setattr(perm_mod.privacy_mode_manager, "is_privacy_mode_active", lambda: False)
    monkeypatch.setattr(perm_mod.permission_manager, "is_granted", lambda _p: False)
    with pytest.raises(ci_mod.CollegeError, match="PERMISSION_REQUIRED_EMAIL_READ"):
        ci.permitted()
    assert ops.command("check my seat")["success"] is False

    # 3. Operator academic_monitor disabled -> DENIED cleanly without UnboundLocalError
    monkeypatch.setattr(perm_mod.permission_manager, "is_granted", lambda _p: True)
    monkeypatch.setattr(ops, "allowed", lambda tool: False if tool == "academic_monitor" else True)
    denied = inbox.command("check my seat")
    assert denied["status"] == "DENIED" and denied["success"] is False

    # 4. Allowed -> executes lookup_student_allocation cleanly without UnboundLocalError
    monkeypatch.setattr(ops, "allowed", lambda _t: True)
    res = inbox.command("check my seat")
    assert res is not None and res["status"] == "ROLL_REQUIRED"


def test_p02_b_c_strict_identity_leading_zeros_conflicts_and_disambiguation() -> None:
    from core.academic_inbox import lookup_student_allocation

    phy = _row("PHY101", "301", "14", roll="0026000042")
    mat = _row("MAT101", "101", "08", roll="0026000042")
    fake_data = {"college:1": {"items": [mat, phy]}}

    # Specific course selects exact match regardless of order
    assert lookup_student_allocation("PHY101 room?", data=fake_data, student=STUDENT)["room"] == "301"
    assert lookup_student_allocation("MAT101 seat?", data=fake_data, student=STUDENT)["room"] == "101"

    # Leading zeros strictly preserved ("26000042" != "0026000042")
    no_lz = lookup_student_allocation("PHY101 room?", data=fake_data, student={**STUDENT, "roll_number": "26000042"})
    assert no_lz["found"] is False and no_lz["status"] == "NOT_FOUND"

    # Missing roll -> asks for roll in Settings -> Profile even if name matches
    name_only = lookup_student_allocation("PHY101 room?", data=fake_data, student={"name": "Riya Verma"})
    assert name_only["found"] is False and name_only["status"] == "ROLL_REQUIRED"
    assert "Settings → Profile" in name_only["message"]

    # Substring/serialized JSON never matches another roll
    other_roll_row = _row("PHY101", "222", "99", roll="90026000042")
    assert lookup_student_allocation("PHY101 room?", data={"k": {"items": [other_roll_row]}}, student=STUDENT)["found"] is False

    # Ambiguous query across two courses -> lists choices safely without guessing first row
    amb = lookup_student_allocation("check my seat", data=fake_data, student=STUDENT)
    assert amb["found"] is False and amb["status"] == "AMBIGUOUS"
    assert len(amb["choices"]) == 2

    # Conflicting identity between Settings profile and protected identity.dpapi.json -> refused
    conflict_id = lookup_student_allocation(
        "PHY101 room?",
        data=fake_data,
        student=STUDENT,
        identity_file={"roll": "9999999999", "name": "Other Student"},
    )
    assert conflict_id["found"] is False and conflict_id["status"] == "IDENTITY_CONFLICT"

    # Conflicting terms or dates -> rejected
    wrong_term = lookup_student_allocation("PHY101 Monsoon 2026 room?", data=fake_data, student=STUDENT)
    assert wrong_term["found"] is False

    # Conflicting room allocations at equal revision -> ALLOCATION_CONFLICT
    phy_conflict = _row("PHY101", "999", "14", roll="0026000042", where="page 3")
    c_res = lookup_student_allocation("PHY101 room?", data={"k": {"items": [phy, phy_conflict]}}, student=STUDENT)
    assert c_res["found"] is False and c_res["status"] == "ALLOCATION_CONFLICT"


def test_p02_f_property_row_permutation_invariance() -> None:
    from core.academic_inbox import lookup_student_allocation

    rows = [
        _row("MAT101", "101", "08", exam="Midsem"),
        _row("PHY101", "301", "14", exam="Midsem"),
        _row("PHY101", "405", "22", exam="Endsem"),
        _row("PHY101", "222", "99", roll="0026000099", exam="Midsem"),
    ]
    baseline_specific = lookup_student_allocation("PHY101 Endsem room?", data={"c": {"items": rows}}, student=STUDENT)
    assert baseline_specific["found"] is True and baseline_specific["room"] == "405"

    baseline_amb = lookup_student_allocation("check my seat", data={"c": {"items": rows}}, student=STUDENT)
    assert baseline_amb["status"] == "AMBIGUOUS"

    rng = random.Random(42)
    for _ in range(25):
        shuffled = list(rows)
        rng.shuffle(shuffled)
        r1 = lookup_student_allocation("PHY101 Endsem room?", data={"c": {"items": shuffled}}, student=STUDENT)
        r2 = lookup_student_allocation("check my seat", data={"c": {"items": shuffled}}, student=STUDENT)
        assert (r1["room"], r1["seat"], r1["source"]) == ("405", "22", "seating.pdf")
        assert r2["choices"] == baseline_amb["choices"]


def test_p02_d_outer_operator_orb_workspace_voice_parity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_disposable(tmp_path, monkeypatch)
    from core.live_companion import route as orb_route
    from core.command_pipeline import _process_user_command_impl as pipeline_run
    from core import operator_actions as ops, academic_inbox as inbox
    from actions import college_intelligence as ci_mod
    from core.profile_manager import save_student_profile

    save_student_profile("Riya Verma", "0026000042", ["PHY101"])
    ci_mod.get_college_intelligence().permitted = lambda *a, **kw: None
    monkeypatch.setattr(ops, "allowed", lambda _t: True)
    monkeypatch.setattr(
        inbox,
        "state",
        lambda: {"c": {"items": [_row("PHY101", "301", "14", roll="0026000042")]}},
    )

    prompts = [
        "check my seat",
        "where is my PHY101 exam hall?",
        "which room is my PHY101 exam?",
        "meri PHY101 ki seat batao",
        "मेरा सीट नंबर बताओ",
    ]
    for p in prompts:
        assert orb_route(p) == "run", f"Orb route missed: {p}"
        for src in ("workspace", "voice"):
            res = pipeline_run(p, source=src)
            assert res["success"] is True and res["verified"] is True, (p, src, res)
            assert "Room 301" in res["message"] and "Seat 14" in res["message"]


def test_p02_e_attachment_analysis_above_three_and_skip_notice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_disposable(tmp_path, monkeypatch)
    from core.academic_inbox import analyze, MAX_MAIL_ATTACHMENTS

    profile = {"name": "Riya Verma", "roll": "0026000042"}
    cfg = {"trusted_domains": ["example.invalid"], "trusted_senders": []}
    parts = [{"mimeType": "text/plain", "body": {"data": base64.urlsafe_b64encode(b"PHY101 Seating notice").decode()}}]
    # Put matching student roster at attachment #5 (previously dropped by [:3]) plus extra beyond MAX_MAIL_ATTACHMENTS
    for idx in range(MAX_MAIL_ATTACHMENTS + 2):
        if idx == 4:
            csv_txt = "Roll Number,Name,Room,Seat\n0026000042,Riya Verma,C204,19\n"
        else:
            csv_txt = "Roll Number,Name,Room,Seat\n0026000099,Someone Else,A101,1\n"
        raw = csv_txt.encode("utf-8")
        parts.append({"filename": f"att_{idx+1}.csv", "body": {"size": len(raw), "data": base64.urlsafe_b64encode(raw).decode()}})

    msg = {
        "id": "m_att_12",
        "internalDate": "1797750000000",
        "payload": {
            "headers": [
                {"name": "Subject", "value": "PHY101 Seating Lists"},
                {"name": "From", "value": "exam@example.invalid"},
            ],
            "mimeType": "multipart/mixed",
            "parts": parts,
        },
    }
    item = analyze(msg, "college", "student@example.invalid", profile, ["PHY101"], cfg, None)
    assert item["match"] == "roll"
    assert item["evidence"][0][1] == "att_5.csv"
    assert item["evidence"][0][3]["room"] == "C204"
    assert "attachment count limit" in item["issues"]
    assert any("Skipped 2 attachment(s)" in s for s in item["skipped_attachments"])
