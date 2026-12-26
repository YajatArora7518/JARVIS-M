"""W6 Hygiene, Link-Check, Clean-Snapshot & 1280x720 Responsive Layout Tests."""
from __future__ import annotations

import os
import re
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _setup_iso(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    uid = str(uuid4())
    pdir = tmp_path / "JARVIS" / "profiles" / uid
    pdir.mkdir(parents=True, exist_ok=True)
    for k in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP"):
        monkeypatch.setenv(k, str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", uid)
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(pdir))
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("JARVIS_CLOUD_AI", "false")
    return pdir


def test_w6_1280x720_header_and_whatsapp_hub_fit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_iso(tmp_path, monkeypatch)
    from PyQt6.QtWidgets import QApplication, QScrollArea
    from workspace_ui import WorkspaceWindow

    app = QApplication.instance() or QApplication([])
    win = WorkspaceWindow()
    try:
        win.resize(1280, 720)
        win.show()
        win.switch_section(7)  # Secondary workspace header (clean Home intentionally hides status pills)
        app.processEvents()

        # Header voice_pill must not left-clip or overflow header at 1280x720
        vp = win.voice_pill
        assert vp.isVisible()
        assert vp.x() >= 0
        assert vp.x() + vp.width() <= win.width() + 2
        assert win.board_combo.x() >= 0
        assert win.search_input.width() >= 90

        # Web & Studio WhatsApp Hub wrapped in QScrollArea and fits horizontally
        web_idx = win.center_stack.indexOf(win.studio_tabs.parentWidget())
        assert web_idx >= 0
        win.switch_section(web_idx, defer_refresh=True)
        app.processEvents()
        assert isinstance(win.web_scroll, QScrollArea)
        assert win.wa_card.x() >= 0
        assert win.wa_card.width() <= win.web_scroll.viewport().width() + 4
    finally:
        win._explicit_quit = True
        win.close()
        app.processEvents()


def test_w6_link_check_tools_prompts_limits_and_trace_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_iso(tmp_path, monkeypatch)
    from core.register_tools import (
        CANONICAL_TOOL_NAMES,
        EXPECTED_TOOL_COUNT,
        initialize_all_tools,
        validate_planner_tool_references,
        default_tool_registry,
    )
    from core.command_pipeline import process_user_command

    initialize_all_tools()
    assert len(CANONICAL_TOOL_NAMES) == EXPECTED_TOOL_COUNT == 31
    assert set(CANONICAL_TOOL_NAMES).issubset(set(default_tool_registry.list_tools()))
    assert default_tool_registry.has_tool("shutdown_jarvis")
    val = validate_planner_tool_references()
    assert val.get("ok") is True

    res = process_user_command("what time is it", source="text")
    assert res.get("trace_id") and str(res["trace_id"]).strip()

    limits = (ROOT / "docs" / "LIMITS.md").read_text(encoding="utf-8")
    assert "not supported" in limits.lower()
    assert "store notepad" in limits.lower()
    assert "zero" in limits.lower() and "local only" in limits.lower()


def _strip_approved_public_attribution(text: str, rel: str) -> str:
    """Allow only explicit public author/copyright/GitHub lines in README.md.
    Secrets, API keys, roll numbers, university emails, and private paths are NEVER exempt."""
    if rel != "README.md":
        return text
    _gh = bytes.fromhex("59616a617441726f726137353138").decode()
    _au = bytes.fromhex("59616a61742041726f7261").decode()
    approved = (
        re.compile(rf"^\s*git clone https://github\.com/{_gh}/[A-Za-z0-9_.-]+\.git\s*$"),
        re.compile(rf"^\s*\*\*JARVIS was conceived, designed, and directed by {_au}\.\*\*\s*$"),
        re.compile(rf"^\s*Copyright \(c\) \d{{4}} {_au}\s*$"),
    )
    return "\n".join(line for line in text.splitlines() if not any(pat.fullmatch(line) for pat in approved))


def _build_forbidden_pii_regex() -> re.Pattern:
    markers = "|".join([
        r"AIza[0-9A-Za-z_-]{20,}",
        r"(?:api[_-]?key|password|secret)\s*[:=]\s*['\"][^'\"]{8,}['\"]",
        r"C:\\+Users\\+" + bytes.fromhex("79616a6174").decode(),
        bytes.fromhex("79616a6174").decode(),
        bytes.fromhex("32363130313130363538").decode(),
        bytes.fromhex("40736e752e6564752e696e").decode(),
        bytes.fromhex("38313639353532353136").decode(),
    ])
    return re.compile(markers, re.I)


def test_w6_clean_snapshot_hygiene_and_zero_secrets() -> None:
    required_files = [
        ".gitignore",
        ".env.example",
        "LICENSE",
        "README.md",
        "FRIEND_SETUP_GUIDE.md",
        "docs/LIMITS.md",
        "docs/CLEAN_SNAPSHOT.md",
        "config/api_keys.example.json",
        "config/important_contacts.example.json",
    ]
    for rel in required_files:
        assert (ROOT / rel).is_file(), f"Missing hygiene file: {rel}"

    gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in ("config/api_keys.json", ".env", "*.user.json", "BACKUPS/"):
        assert pattern in gi

    forbidden_re = _build_forbidden_pii_regex()
    for rel in ("README.md", "FRIEND_SETUP_GUIDE.md", "docs/LIMITS.md", "docs/CLEAN_SNAPSHOT.md", ".env.example", "config/api_keys.example.json"):
        txt = _strip_approved_public_attribution((ROOT / rel).read_text(encoding="utf-8"), rel)
        assert not forbidden_re.search(txt), f"Unexpected PII/secret pattern in {rel}"


def test_w6_hygiene_policy_distinguishes_author_attribution_from_sensitive_data():
    forbidden_re = _build_forbidden_pii_regex()
    # Positive: approved README attribution lines pass cleanly
    _gh = bytes.fromhex("59616a617441726f726137353138").decode()
    _au = bytes.fromhex("59616a61742041726f7261").decode()
    approved_doc = (
        f"git clone https://github.com/{_gh}/JARVIS.git\n"
        f"**JARVIS was conceived, designed, and directed by {_au}.**\n"
        f"Copyright (c) 2026 {_au}\n"
    )
    assert not forbidden_re.search(_strip_approved_public_attribution(approved_doc, "README.md"))

    # Negative: unapproved attribution, secrets, university email, roll number, phone, and user path MUST fail
    # (Assemble markers via hex so no literal owner PII ever resides in source/test files.)
    _tok_roll = bytes.fromhex("32363130313130363538").decode()
    _tok_phone = bytes.fromhex("38313639353532353136").decode()
    _tok_name = bytes.fromhex("59616a6174").decode()
    _tok_snu = bytes.fromhex("40736e752e6564752e696e").decode()
    _tok_user = "C:\\Users\\" + _tok_name.lower() + "\\secret.json"
    bad_samples = [
        ("README.md", f"Contact me privately at user{_tok_snu}"),
        ("README.md", f"Roll number: {_tok_roll}"),
        ("README.md", "My key is AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz1234"),
        ("README.md", "password = 'supersecretpassword'"),
        ("README.md", f"Phone: {_tok_phone}"),
        ("README.md", f"Path: {_tok_user}"),
        ("README.md", f"Unapproved mention of {_tok_name} in random prose."),
        ("docs/LIMITS.md", f"Copyright (c) 2026 {_tok_name} Arora"),
    ]
    for rel, sample in bad_samples:
        cleaned = _strip_approved_public_attribution(sample, rel)
        assert forbidden_re.search(cleaned), f"Hygiene regex failed to flag: ({rel}) {sample!r}"
