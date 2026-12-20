"""Regression coverage for Defects 5A, 5B, 5C and semantic action verification.

Verifies:
- 5A: Unknown apps containing "Browser" never fall back to Chrome / Google URLs.
- 5B: Unknown apps containing short substrings like "run" never launch unrelated apps.
- 5C: Explicit window restore targets are preserved and rejected with TARGET_NOT_FOUND
  instead of restoring an unrelated Chrome window.
- Semantic action receipts (`EXECUTION_SUCCESS`, `TARGET_IDENTITY_VERIFIED`,
  `REQUESTED_POSTCONDITION_VERIFIED`) and honest text + Charon speech on all failures.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from actions.app_registry import resolve_app
from actions.open_app import open_app, open_app_structured
from actions.universal_app_resolver import (
    ApplicationDescriptor,
    UniversalApplicationResolver,
    normalize_app_name,
)
from actions.windows_window_controller import (
    _RECENT_WINDOW_STATE,
    activate_hwnd,
    build_action_receipt,
    control_application_window,
)
from core.command_pipeline import process_user_command
from core.intent_router import classify_intent
from core.register_tools import initialize_all_tools
from core.tool_registry import default_tool_registry
from core.voice_conversation import natural_action_reply


def _assert_honest_failure(res: dict, user_text: str) -> None:
    assert res.get("success") is False
    assert res.get("verified") is False
    msg = str(res.get("message") or "")
    spoken = natural_action_reply(dict(res), user_text=user_text)
    for corpus in (msg.lower(), spoken.lower()):
        assert "khol diya" not in corpus
        assert "opened google chrome" not in corpus
        assert "opened run" not in corpus
        assert "wapas foreground mein le aaya" not in corpus


def test_5a_wrong_browser_never_falls_back_to_chrome(monkeypatch):
    initialize_all_tools()
    chrome_called = []
    monkeypatch.setattr("actions.chrome_profile.open_url_in_configured_chrome", lambda url: chrome_called.append(url) or {"success": True, "verified": True})
    monkeypatch.setattr("actions.windows_window_controller.control_application_window", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Chrome must not be launched")))

    reg_entry = resolve_app("ZebraQuantumBrowser999")
    assert reg_entry is not None
    assert reg_entry["web_url"] is None
    assert reg_entry["name"] != "Google Chrome"

    res = process_user_command("ZebraQuantumBrowser999 open karo", source="voice")
    assert not chrome_called
    assert res.get("failure_code") == "TARGET_NOT_FOUND"
    assert res.get("EXECUTION_SUCCESS") is False
    assert res.get("TARGET_IDENTITY_VERIFIED") is False
    assert res.get("REQUESTED_POSTCONDITION_VERIFIED") is False
    _assert_honest_failure(res, "ZebraQuantumBrowser999 open karo")


def test_5b_substring_hijack_blocked_and_legitimate_run_preserved(monkeypatch):
    resolver = UniversalApplicationResolver()
    sample_catalog = {
        "run": ApplicationDescriptor(
            requested_name="Run",
            normalized_name="run",
            display_name="Run",
            app_user_model_id="Microsoft.Windows.Shell.RunDialog",
            launch_type="PACKAGED_APP",
            aliases=["Run", "run"],
        ),
        "notepad": ApplicationDescriptor(
            requested_name="Notepad",
            normalized_name="notepad",
            display_name="Notepad",
            executable_path=r"C:\Windows\System32\notepad.exe",
            launch_type="WIN32_EXECUTABLE",
            aliases=["Notepad"],
        ),
        "calculator": ApplicationDescriptor(
            requested_name="Calculator",
            normalized_name="calculator",
            display_name="Calculator",
            launch_type="PACKAGED_APP",
            aliases=["Calculator", "calc"],
        ),
        "google chrome": ApplicationDescriptor(
            requested_name="Google Chrome",
            normalized_name="google chrome",
            display_name="Google Chrome",
            launch_type="WIN32_EXECUTABLE",
            aliases=["Google Chrome", "Chrome"],
        ),
        "settings": ApplicationDescriptor(
            requested_name="Settings",
            normalized_name="settings",
            display_name="Settings",
            launch_type="PACKAGED_APP",
            aliases=["Settings", "Windows Settings"],
        ),
    }
    monkeypatch.setattr(resolver.catalog, "get_catalog", lambda: sample_catalog)
    monkeypatch.setattr("shutil.which", lambda *a, **kw: None)

    assert normalize_app_name("Open Run") == "run"
    assert normalize_app_name("Open Windows Run") == "windows run"
    assert resolver.resolve_application("QuasarUnknownApp404") is None
    assert resolver.resolve_application("Notepad999") is None
    assert resolver.resolve_application("Open Run").display_name == "Run"
    assert resolver.resolve_application("Open Windows Run").display_name == "Run"
    assert resolver.resolve_application("Open Chrome").display_name == "Google Chrome"
    assert resolver.resolve_application("Open Notepad").display_name == "Notepad"
    assert resolver.resolve_application("Open Calculator").display_name == "Calculator"
    # Genuine unambiguous typo still works
    assert resolver.resolve_application("Notpad").display_name == "Notepad"


def test_5b_ambiguous_fuzzy_and_token_candidates_refuse_arbitrary_guess(monkeypatch):
    resolver = UniversalApplicationResolver()
    tied_catalog = {
        "alpha studio": ApplicationDescriptor(
            requested_name="Alpha Studio",
            normalized_name="alpha studio",
            display_name="Alpha Studio",
            aliases=["Alpha Studio"],
        ),
        "alpha editor": ApplicationDescriptor(
            requested_name="Alpha Editor",
            normalized_name="alpha editor",
            display_name="Alpha Editor",
            aliases=["Alpha Editor"],
        ),
        "mytool axa": ApplicationDescriptor(
            requested_name="MyTool Axa",
            normalized_name="mytool axa",
            display_name="MyTool Axa",
            aliases=["MyTool Axa"],
        ),
        "mytool axb": ApplicationDescriptor(
            requested_name="MyTool Axb",
            normalized_name="mytool axb",
            display_name="MyTool Axb",
            aliases=["MyTool Axb"],
        ),
    }
    monkeypatch.setattr(resolver.catalog, "get_catalog", lambda: tied_catalog)
    monkeypatch.setattr("shutil.which", lambda *a, **kw: None)

    assert resolver.resolve_application("alpha") is None
    assert resolver.resolve_application("mytool axx") is None


def test_5c_restore_preserves_explicit_unknown_target_without_touching_chrome(monkeypatch):
    initialize_all_tools()
    clf_unknown = classify_intent("NonExistentWindow7777 wapas kholo")
    assert clf_unknown["intent"] == "WINDOW_CONTROL"
    assert clf_unknown["capability"] == "restore_window"
    assert clf_unknown["target"] == "NonExistentWindow7777"

    clf_chrome = classify_intent("Chrome wapas kholo")
    assert clf_chrome["target"] == "chrome"

    clf_ctx = classify_intent("Jo window abhi minimize ki thi, use wapas kholo.")
    assert clf_ctx["intent"] == "WINDOW_CONTROL"
    assert clf_ctx["target"] == ""

    # Seed recent minimized Chrome window to prove explicit NonExistentWindow7777 does NOT restore Chrome
    saved = dict(_RECENT_WINDOW_STATE)
    _RECENT_WINDOW_STATE.update({"last_minimized_hwnd": 123456, "last_minimized_app": "chrome", "last_minimized_title": "Google Chrome"})
    activated = []
    monkeypatch.setattr("actions.windows_window_controller.activate_hwnd", lambda h: activated.append(h) or (True, "foreground", h))
    monkeypatch.setattr("actions.windows_window_controller.find_usable_app_windows", lambda target: [] if "nonexistent" in target.lower() else [{"hwnd": 123456, "pid": 999, "process_name": "chrome.exe", "title": "Google Chrome", "iconic": True}])
    try:
        res = process_user_command("NonExistentWindow7777 wapas kholo", source="voice")
        assert not activated
        assert res.get("failure_code") == "TARGET_NOT_FOUND"
        assert res.get("TARGET_IDENTITY_VERIFIED") is False
        _assert_honest_failure(res, "NonExistentWindow7777 wapas kholo")
    finally:
        _RECENT_WINDOW_STATE.clear()
        _RECENT_WINDOW_STATE.update(saved)


@pytest.mark.parametrize(
    "query,expected_intent,expected_action_or_cap,expected_target",
    [
        ("Chrome kholo.", "WINDOWS_APPLICATION", "OPEN", "chrome"),
        ("Open Chrome.", "WINDOWS_APPLICATION", "OPEN", "chrome"),
        ("Chrome wapas kholo.", "WINDOW_CONTROL", "restore_window", "chrome"),
        ("Chrome minimize karo.", "WINDOW_CONTROL", "minimize_window", "chrome"),
        ("Chrome foreground mein lao.", "WINDOW_CONTROL", "focus_window", "chrome"),
        ("Chrome ka naya window kholo.", "WINDOWS_APPLICATION", "OPEN_NEW_WINDOW", "chrome"),
        ("Open Notepad.", "WINDOWS_APPLICATION", None, "Notepad"),
        ("Open Calculator.", "WINDOWS_APPLICATION", None, "Calculator"),
        ("Open Windows Run.", "WINDOWS_APPLICATION", None, "Windows Run"),
        ("Open default browser.", "WINDOWS_APPLICATION", None, "default browser"),
    ],
)
def test_positive_routing_cases(query, expected_intent, expected_action_or_cap, expected_target):
    clf = classify_intent(query)
    assert clf.get("intent") == expected_intent
    act = clf.get("action") or clf.get("capability")
    if expected_action_or_cap is not None:
        assert act == expected_action_or_cap
    assert clf.get("target") == expected_target


def test_negative_failure_cases_and_semantic_receipt(monkeypatch):
    initialize_all_tools()

    # 1. Invalid window handle cannot activate (mock IsWindow if sandboxed)
    import ctypes
    u32 = getattr(getattr(ctypes, "windll", None), "user32", None)
    if u32 is not None and getattr(getattr(u32, "IsWindow", None), "side_effect", None) is not None:
        monkeypatch.setattr(u32, "IsWindow", lambda hwnd: False)
    ok_inv, st_inv, _ = activate_hwnd(999999999, wait_s=0.05)
    assert ok_inv is False
    assert st_inv in {"closed", "not_found"}

    # 2. Failed foreground activation
    monkeypatch.setattr("actions.windows_window_controller.find_usable_app_windows", lambda target: [{"hwnd": 777, "pid": 88, "process_name": "chrome.exe", "title": "Google Chrome", "iconic": False}])
    monkeypatch.setattr("actions.windows_window_controller.activate_hwnd", lambda hwnd: (False, "visible_background", 111))
    res_fg = control_application_window("FOCUS", "chrome")
    assert res_fg["EXECUTION_SUCCESS"] is False
    assert res_fg["TARGET_IDENTITY_VERIFIED"] is True
    assert res_fg["REQUESTED_POSTCONDITION_VERIFIED"] is False
    assert res_fg["failure_code"] == "FOCUS_REJECTED"
    _assert_honest_failure(res_fg, "Chrome foreground mein lao")

    # 3. Process-only without usable window cannot verify open_app
    with (
        patch("actions.open_app.resolve_website_url", return_value=None),
        patch("actions.open_app.verify_app_launched", return_value={"verified": True, "type": "process"}),
        patch("actions.application_launch_executor.default_launch_executor.launch_application") as mock_exec,
        patch("actions.universal_app_resolver.default_app_resolver.resolve_application") as mock_res,
    ):
        from actions.application_launch_executor import ActionResult
        mock_res.return_value = ApplicationDescriptor("HeadlessApp", "headlessapp", "HeadlessApp", aliases=["HeadlessApp"])
        mock_exec.return_value = ActionResult("HeadlessApp", "LAUNCH_APPLICATION", "HeadlessApp", "FAILED", message="No usable window appeared.")
        res_proc = open_app_structured("HeadlessApp")
        assert res_proc["success"] is False
        assert res_proc["verified"] is False
        assert res_proc["REQUESTED_POSTCONDITION_VERIFIED"] is False

    # 4. Tool dispatch returns False / raises exception
    tool_obj = default_tool_registry.get_tool("open_app")
    orig = tool_obj.execute_func
    try:
        tool_obj.execute_func = lambda **kw: {"success": False, "verified": False, "message": "Launch failed: aborted."}
        r_false = process_user_command("Chrome kholo", source="voice")
        _assert_honest_failure(r_false, "Chrome kholo")

        def _boom(**kw):
            raise RuntimeError("Simulated dispatch crash")

        tool_obj.execute_func = _boom
        r_exc = process_user_command("Notepad kholo", source="voice")
        _assert_honest_failure(r_exc, "Notepad kholo")
    finally:
        tool_obj.execute_func = orig


def test_build_action_receipt_semantic_flags():
    r = build_action_receipt(
        requested_action="RESTORE",
        normalized_intent="WINDOW_CONTROL",
        target_application="MissingApp",
        tool_dispatched="windows_system_controller",
        execution_success=False,
        verification_success=False,
        identity_verified=False,
        failure_reason="window_not_found",
    )
    assert r["EXECUTION_SUCCESS"] is False
    assert r["TARGET_IDENTITY_VERIFIED"] is False
    assert r["REQUESTED_POSTCONDITION_VERIFIED"] is False
    assert r["failure_code"] == "TARGET_NOT_FOUND"
