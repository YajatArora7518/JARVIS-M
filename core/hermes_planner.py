"""Planning-only Hermes adapter for explicitly requested hardware observations."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from uuid import uuid4

from core.user_storage import profile_root

OBSERVATIONS = {"cpu": "cpu_info", "ram": "memory_info", "memory": "memory_info",
                "battery": "battery_info", "gpu": "gpu_info", "system": "system_info",
                "disk": "disk_info"}


def requested_observations(text):
    match = re.fullmatch(r"hermes[,:]?\s+(check|inspect|report) (.+?)[.?!]?", text.strip(), re.I)
    if not match:
        return []
    names = re.split(r"\s*(?:,|\band\b|\baur\b|&)\s*", match[2].lower())
    if not all(name in OBSERVATIONS for name in names):
        return []
    return list(dict.fromkeys(OBSERVATIONS[name] for name in names))


def installed_python():
    root = Path(os.environ.get("LOCALAPPDATA", "")) / "hermes" / "installs"
    candidates = []
    for facts in root.glob("*/facts.json"):
        record = json.loads(facts.read_text(encoding="utf-8"))
        exe = (Path(record["packages"]["venv"]["environment"]) / "Scripts" / "python.exe").resolve()
        if exe.is_relative_to(facts.parent.resolve() / "environments") and exe.is_file():
            candidates.append(exe)
    if len(candidates) != 1:
        raise ValueError("Could not identify one active Hermes Python installation.")
    return candidates[0]


def propose(tools, kind="observations"):
    from core.ollama_provider import get_ollama_provider
    model = get_ollama_provider().persona_model
    if not model:
        raise ValueError("Ollama has no available planner model.")
    worker = Path(__file__).with_name("hermes_worker.py").resolve()
    exe = installed_python()
    with tempfile.TemporaryDirectory(prefix="jarvis_hermes_") as temp:
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATH") if key in os.environ}
        env.update(TEMP=temp, TMP=temp, USERPROFILE=temp, HOME=temp, LOCALAPPDATA=temp, APPDATA=temp,
                   HERMES_HOME=temp, HERMES_SAFE_MODE="1", HERMES_IGNORE_USER_CONFIG="1",
                   PYTHONIOENCODING="utf-8", NO_PROXY="*")
        result = subprocess.run([str(exe), "-I", str(worker)], cwd=temp, env=env,
                                input=json.dumps({"model": model, "tools": tools, "kind": kind}), capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=110,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    rows = [line.removeprefix("JARVIS_PLAN=") for line in result.stdout.splitlines() if line.startswith("JARVIS_PLAN=")]
    if result.returncode or len(rows) != 1:
        raise ValueError("Hermes planning worker did not produce a plan.")
    answer = json.loads(rows[0])
    if not isinstance(answer, str):
        raise ValueError("Hermes did not return a response.")
    proposal = json.loads(answer.strip().removeprefix("```json").removesuffix("```").strip())
    if kind == "downloads_preview":
        if isinstance(proposal, list) and 2 <= len(proposal) <= 4 and all(isinstance(x, str) and 0 < len(x.strip()) <= 500 for x in proposal):
            return proposal
        raise ValueError("Invalid Downloads preview.")
    if not isinstance(proposal, list) or not all(isinstance(item, str) for item in proposal) or sorted(proposal) != sorted(tools):
        raise ValueError("Hermes plan did not match the requested observations.")
    return proposal


def run_observations(tools, source, command_id):
    from agent.task_planner import default_task_planner, ExecutionPlan, PlanStep, ActionType
    from core.security import default_security_manager
    owner = profile_root()
    result = {"source": source, "command_id": command_id, "action": "task_planner", "provider": "hermes",
              "success": False, "verified": False, "status": "FAILED"}
    if not tools or any(name not in OBSERVATIONS.values() for name in tools) or len(tools) != len(set(tools)):
        return {**result, "status": "DENIED", "message": "Unsupported observation list."}
    try:
        ordered = propose(tools)
    except (ValueError, KeyError, OSError, subprocess.TimeoutExpired) as exc:
        return {**result, "message": "Local Hermes planning failed.", "error": type(exc).__name__}
    steps = []
    for name in ordered:
        if owner != profile_root():
            return {**result, "status": "CANCELLED", "message": "Active profile changed."}
        allowed, reason = default_security_manager.validate_and_authorize(name, {})
        if not allowed:
            return {**result, "status": "DENIED", "message": reason}
        steps.append(PlanStep(len(steps)+1, ActionType.TOOL_ACTION.value, name, {"tool_name": name, "tool_params": {}}))
    class ProfileChanged:
        def is_set(self):
            return profile_root() != owner

    plan = default_task_planner.execute_plan(ExecutionPlan(uuid4().hex, "Local hardware observations", steps),
                                             cancel_flag=ProfileChanged())
    ok = plan.status == "COMPLETED"
    message = " ".join(step.execution_result.message for step in steps) if ok else plan.error
    from core.speech_formatter import format_speech_summary
    spoken = format_speech_summary({"spoken_summary": message, "status": plan.status}, tool_name="task_planner") if ok else (plan.error or "Hermes observation task failed.")
    return {**result, "success": ok, "verified": ok, "message": message, "spoken_summary": spoken, "status": plan.status, "data": plan.to_dict()}

