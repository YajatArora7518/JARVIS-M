"""Offline registry and privacy checks, never open a window."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import pytest

@pytest.mark.parametrize("policy", ['{"cloud_policy":"local_only"}', '[]', 'bad-json', '{}'])
def test_deny_policy_overrides_environment(tmp_path, monkeypatch, policy):
    from core import ai_policy, user_storage
    monkeypatch.setattr(user_storage, "profile_root", lambda: tmp_path)
    monkeypatch.setenv("JARVIS_CLOUD_AI","true")
    (tmp_path/"settings").mkdir()
    (tmp_path/"settings"/"ai_routing.json").write_text(policy)
    assert not ai_policy.is_cloud_ai_allowed()
    assert not ai_policy.reply_voice_allowed()
    with pytest.raises(ai_policy.CloudAIBlocked):
        ai_policy.assert_reply_voice_allowed()


@pytest.mark.parametrize("name,field", [("TOOL_MAP","nonexistent_tool"),("OBSERVATIONS","no_such_metric")])
def test_missing_reference_is_not_filtered_out(monkeypatch, name, field):
    from core import hermes_planner, register_tools
    monkeypatch.setattr(hermes_planner,name,{"check":field},raising=False)
    with pytest.raises(RuntimeError, match=field):
        register_tools.validate_planner_tool_references()


def test_racing_requests_are_claimed_before_dispatch():
    from core.tool_registry import Tool, ToolRegistry
    calls = []
    entered,release = Event(),Event()
    def write(**kwargs):
        calls.append(1)
        entered.set()
        assert release.wait(5)
        return {"success": True, "message": "Done"}
    registry=ToolRegistry()
    registry.register(Tool("notes_manager","test",{},handler=write))
    def send():
        return registry.execute_tool("notes_manager", {"action":"write"}, idempotency_key="parallel-note", confirmed=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(send)
        try:
            assert entered.wait(2)
            second=pool.submit(send).result(2)
            assert second.error=="IDEMPOTENT_REPLAY_BLOCKED"
            assert "parallel-note" not in str(second.to_dict())
        finally:
            release.set()
        result=first.result(3)
    assert calls==[1]
    assert result.outcome=="UNKNOWN" and not result.success
    assert "Done" not in result.spoken_summary
    assert result.data["success"] is False


@pytest.mark.parametrize("tool,action", [("file_processor","convert"),("study_document","save"),("web_search","unknown")])
def test_mixed_handlers_and_unknown_verbs_never_repeat(tool,action):
    from core.tool_registry import classify_retry_policy
    assert classify_retry_policy(tool,{"action":action})["max_attempts"]==1



def test_revoke_permission_same_path(tmp_path, monkeypatch):
    from agent.awareness import permissions
    path = tmp_path / "permissions.json"
    monkeypatch.setattr(permissions, "CONFIG_FILE", path)
    path.write_text('{"screen":true}')
    mgr = permissions.PermissionManager()
    assert mgr.is_granted("SCREEN_ACCESS")
    path.write_text('{"screen":false}')
    assert not mgr.is_granted("SCREEN_ACCESS")
    path.write_text('{"screen":true}')
    assert mgr.is_granted("SCREEN_ACCESS")
    path.write_text('malformed')
    assert not mgr.is_granted("SCREEN_ACCESS")


def test_revoke_after_capture_discards_result(monkeypatch):
    from actions import screen_processor as screen
    from agent.awareness import permissions
    from types import SimpleNamespace
    from core import privacy_audit
    monkeypatch.setattr(privacy_audit,"record_privacy_event",lambda *a, **k: None)
    allowed = [True]
    monkeypatch.setattr(permissions,"require_clearance", lambda *a: allowed[0])
    def capture(*a,**kw):
        allowed[0] = False
        return b"synthetic"
    monkeypatch.setattr(screen,"_capture_screenshot",capture)
    with pytest.raises(PermissionError):
        screen._capture_active_window(SimpleNamespace(width=1,height=1,left=0,top=0,right=1,bottom=1,title="fixture"))


def test_saved_permissions_survive_reopening(tmp_path, monkeypatch):
    from agent.awareness import permissions
    monkeypatch.setattr(permissions, "CONFIG_FILE", tmp_path/"awareness.json")
    mgr = permissions.PermissionManager()
    assert mgr.set_permission("EMAIL_READ", True)
    assert mgr.set_permission("CALENDAR_READ", True)
    reopened = permissions.PermissionManager()
    assert reopened.is_granted("EMAIL_READ")
    assert reopened.is_granted("CALENDAR_READ")
    assert not reopened.is_granted("EMAIL_WRITE")
    assert reopened.set_permission("EMAIL_READ", False)
    assert not mgr.is_granted("EMAIL_READ")


@pytest.mark.parametrize("closing", [True, False])
def test_capture_cleanup_releases_waiter_and_discards_stale_frame(monkeypatch, closing):
    import workspace_ui as ui
    from types import SimpleNamespace
    from unittest.mock import Mock
    timer = Mock()
    monkeypatch.setattr(ui, "QTimer", timer)
    monkeypatch.setattr(ui, "sip", SimpleNamespace(isdeleted=lambda obj: closing))
    target = Mock()
    target.isActiveWindow.return_value = False
    target._shutting_down = False
    request = {"event": Event(), "image": b"fixture", "title": "fixture"}
    ui.WorkspaceWindow._capture_for_runtime(target, request)
    request["cancelled"] = True
    timer.singleShot.call_args.args[1]()
    assert request["event"].is_set()
    assert "image" not in request and "title" not in request
    assert "cancelled" in request["error"]
    assert target._refresh_privacy_indicator_ui.call_count == (1 if closing else 2)
