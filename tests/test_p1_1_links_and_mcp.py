"""P1-1 tests: proposal -> reminder readback, trace_id propagation, phone gateway unverified status, real MCP HTTP handshake."""
import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import HTTPServer
from types import SimpleNamespace
from unittest.mock import patch

import pytest


def test_p1_1_proposal_confirmation_creates_single_firing_reminder_with_readback(tmp_path, monkeypatch):
    from core.academic_inbox import build_plan_proposal, confirm_plan_proposal
    from core import reminder_scheduler

    monkeypatch.setattr("core.academic_inbox.profile_root", lambda *_a, **_k: tmp_path)
    monkeypatch.setattr("core.user_storage.profile_root", lambda *_a, **_k: tmp_path)
    rem_file = tmp_path / "memory" / "reminders.json"
    monkeypatch.setattr(reminder_scheduler, "_active_reminders_file", lambda: rem_file)
    sched = reminder_scheduler.get_reminder_scheduler()
    sched._reminders_path = rem_file
    sched._reminders.clear()

    due = datetime.now(timezone.utc) + timedelta(hours=3)
    item = {
        "mid": "mid_42",
        "kind": "assignment",
        "course": "CSD201",
        "subject": "Lab 5 Submission",
        "day": due.date().isoformat(),
        "clock": due.strftime("%H:%M"),
        "details": {"deadlines": [f"{due.date().isoformat()} {due.strftime('%H:%M')}"]},
    }
    proposal = build_plan_proposal(item)
    unconf = confirm_plan_proposal(proposal, confirmed=False)
    assert unconf["confirmed"] is False and not rem_file.exists()

    conf1 = confirm_plan_proposal(proposal, confirmed=True)
    assert conf1["confirmed"] is True
    assert conf1["reminders_verified"] is True
    assert conf1["reminder_single_firing"] is True
    assert conf1["verified_readback"] is True

    # Confirming twice keeps single-firing identity without duplicating entries
    conf2 = confirm_plan_proposal(proposal, confirmed=True)
    assert conf2["reminders_verified"] is True
    disk = json.loads(rem_file.read_text(encoding="utf-8"))
    matching = [r for r in disk["reminders"] if r["reminder_id"] == conf1["reminder_id"]]
    assert len(matching) == 1
    assert matching[0]["recurrence"] == "none"


def test_p1_1_trace_id_propagates_across_pipeline_planner_receipt(tmp_path):
    from agent.task_planner import ActionType, ExecutionPlan, PlanStep, TaskPlanner
    import core.command_pipeline as cp
    from core.trace_context import trace_scope

    target = tmp_path / "traced.txt"
    with trace_scope("TRC-P1TEST0001"):
        plan = ExecutionPlan(
            plan_id="p_trace",
            goal="traced write",
            steps=[
                PlanStep(
                    step_number=1,
                    action_type=ActionType.SAFE_WRITE_FILE.value,
                    description="write traced file",
                    parameters={"path": str(target), "content": "trace check"},
                )
            ],
        )
        executed = TaskPlanner().execute_plan(plan, auto_confirm_medium=True)

    assert executed.trace_id == "TRC-P1TEST0001"
    assert executed.effect_receipt["trace_id"] == "TRC-P1TEST0001"
    assert executed.to_dict()["trace_id"] == "TRC-P1TEST0001"

    with trace_scope("TRC-P1TEST0001"), patch("core.intent_router.classify_intent", return_value={"intent": "COMPLEX_PLANNER", "query": "do"}), patch(
        "agent.task_planner.default_task_planner.create_plan", return_value=executed
    ), patch("agent.task_planner.default_task_planner.execute_plan", return_value=executed):
        out = cp.process_user_command("open antigravity and check build error", source="text")
    assert out["trace_id"] == "TRC-P1TEST0001"
    assert out["verified"] is True


def test_p1_1_phone_gateway_returns_unverified_not_dispatched(monkeypatch):
    from core.phone_gateway import NotificationChannel, PhoneNotificationGateway

    gw = PhoneNotificationGateway()
    fake_mgr = SimpleNamespace(discover_devices=lambda: {"dev1": SimpleNamespace(state="CONNECTED")})
    with patch("actions.mobile_pc_gateway.AndroidDeviceManager", return_value=fake_mgr):
        res = gw.dispatch_alert("Exam", "Starting soon", channel=NotificationChannel.MOBILE_PUSH)
    assert res["status"] == "PROVIDER_ACCEPTED"
    assert res["delivery_status"] == "unverified"
    assert res["delivered"] is False and res["verified"] is False
    assert "dispatched" not in res["message"].lower()


def test_p1_1_real_mcp_http_server_handshake_and_out_of_scope_rejection(tmp_path):
    from http.server import BaseHTTPRequestHandler
    from jarvis_api.mcp_server import ScopedMCPServer

    mcp = ScopedMCPServer(storage_dir=tmp_path / "mcp", rate_limit_per_min=20)
    tok = mcp.issue_token("TestHTTPClient", scopes=["frames:read", "search:read"])
    bearer = tok["bearer_token"]

    class MCPOnlyHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            auth = str(self.headers.get("Authorization") or "")
            token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            res = mcp.handle_jsonrpc(token, body)
            code = 401 if res.get("error", {}).get("code") == -32001 else 200
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(res).encode("utf-8"))

    httpd = HTTPServer(("127.0.0.1", 0), MCPOnlyHandler)
    port = httpd.server_address[1]
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    try:
        def rpc(payload, token=bearer):
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/mcp",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                return json.loads(resp.read().decode("utf-8"))

        init = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert init["result"]["serverInfo"]["name"] == "jarvis-mcp"

        tools = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = {t["name"] for t in tools["result"]["tools"]}
        assert "frames_list" in tool_names
        assert "outbox_draft_create" not in tool_names

        # Out-of-scope tool call rejected cleanly (-32003)
        denied_scope = rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "outbox_draft_create", "arguments": {"recipient": "x", "subject": "y", "body": "z"}}})
        assert denied_scope["error"]["code"] == -32003

        # Forbidden arbitrary shell call rejected cleanly (-32601)
        forbidden = rpc({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "shell_exec", "arguments": {}}})
        assert forbidden["error"]["code"] == -32601
    finally:
        httpd.shutdown()
        httpd.server_close()
