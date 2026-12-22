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

    markers = "|".join([
        r"AIza[0-9A-Za-z_-]{20,}",
        bytes.fromhex("79616a6174").decode(),
        bytes.fromhex("32363130313130363538").decode(),
        bytes.fromhex("40736e752e6564752e696e").decode(),
    ])
    forbidden_re = re.compile(markers, re.I)
    for rel in ("README.md", "FRIEND_SETUP_GUIDE.md", "docs/LIMITS.md", "docs/CLEAN_SNAPSHOT.md", ".env.example", "config/api_keys.example.json"):
        txt = (ROOT / rel).read_text(encoding="utf-8")
        assert not forbidden_re.search(txt), f"Unexpected PII/secret pattern in {rel}"
