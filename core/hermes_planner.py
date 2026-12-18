"""Hermes planning adapter for explicitly requested local Windows observations."""
import atexit
import json
import os
from queue import Empty, Queue
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
from uuid import uuid4

from core.user_storage import profile_root

OBSERVATIONS = {"cpu": "cpu_info", "ram": "memory_info", "memory": "memory_info",
                "battery": "battery_info", "gpu": "gpu_info", "system": "system_info",
                "disk": "disk_info", "installed apps": "installed_apps_info",
                "open windows": "active_windows_info", "audio devices": "audio_devices_info"}

_worker_lock = threading.RLock()
_worker_proc = None
_worker_owner = None
_worker_temp = None
_worker_messages = None


class InvalidObservationPlan(ValueError):
    """Hermes changed the requested tool set."""


def requested_observations(text):
    clean = text.strip().rstrip(".?!।")
    # Pattern 1: English command: hermes [,]? (check|inspect|report) <items>
    m1 = re.fullmatch(r"hermes[,:]?\s+(?:check|inspect|report)\s+(.+)", clean, re.I)
    if m1:
        raw_items = m1.group(1)
        names = re.split(r"\s*(?:,|\band\b|\baur\b|&)\s*", raw_items.lower())
        if all(name in OBSERVATIONS for name in names):
            return list(dict.fromkeys(OBSERVATIONS[name] for name in names))

    # Pattern 2: Hinglish command: hermes se (mera|meri|apna)? <items> (check|inspect|report) (karwa|karwao|karo|kar do|kijiye)?
    m2 = re.fullmatch(r"hermes(?:\s+se|\s+ko)?(?:\s+(?:mera|meri|mere|apna|apni))?\s+(.+?)\s+(?:check|inspect|report)(?:\s+(?:karwa|karwao|karwaye|kijiye|karo|kar\s+do))?", clean, re.I)
    if m2:
        raw_items = m2.group(1)
        names = re.split(r"\s*(?:,|\band\b|\baur\b|&)\s*", raw_items.lower())
        if all(name in OBSERVATIONS for name in names):
            return list(dict.fromkeys(OBSERVATIONS[name] for name in names))
    return []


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


def shutdown_hermes_worker():
    global _worker_proc, _worker_owner, _worker_temp, _worker_messages
    with _worker_lock:
        proc, folder = _worker_proc, _worker_temp
        _worker_proc = _worker_owner = _worker_temp = _worker_messages = None
        if proc is not None:
            try:
                if proc.poll() is None:
                    try:
                        proc.stdin.write('{"cmd":"exit"}\n')
                        proc.stdin.flush()
                        proc.wait(timeout=2)
                    except (OSError, subprocess.TimeoutExpired):
                        proc.kill()
                        proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                pass
            finally:
                proc.stdin.close()
        if folder is not None:
            folder.cleanup()


atexit.register(shutdown_hermes_worker)


def _read_worker_output(stream, messages):
    with stream:
        for line in stream:
            if line.startswith(("JARVIS_HERMES_READY", "JARVIS_PLAN=", "JARVIS_PLAN_ERROR=")):
                messages.put(line.rstrip())
    messages.put(None)


def _worker_message(messages, deadline):
    try:
        message = messages.get(timeout=max(0, deadline - time.monotonic()))
    except Empty as exc:
        raise TimeoutError("Hermes worker response timed out.") from exc
    if message is None:
        raise ValueError("Hermes worker closed its output.")
    return message


def _get_live_worker(exe, worker, owner, deadline):
    global _worker_proc, _worker_owner, _worker_temp, _worker_messages
    if _worker_proc is not None and _worker_proc.poll() is None and _worker_owner == owner:
        return _worker_proc, _worker_messages
    shutdown_hermes_worker()
    _worker_temp = tempfile.TemporaryDirectory(prefix="jarvis_hermes_", ignore_cleanup_errors=True)
    temp = _worker_temp.name
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATH") if key in os.environ}
    env.update(TEMP=temp, TMP=temp, USERPROFILE=temp, HOME=temp, LOCALAPPDATA=temp, APPDATA=temp,
               HERMES_HOME=temp, HERMES_SAFE_MODE="1", HERMES_IGNORE_USER_CONFIG="1", NO_PROXY="*")
    _worker_proc = subprocess.Popen(
        [str(exe), "-I", "-X", "utf8", str(worker)], cwd=temp, env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    _worker_messages = Queue()
    threading.Thread(target=_read_worker_output, args=(_worker_proc.stdout, _worker_messages),
                     name="HermesOutput", daemon=True).start()
    if _worker_message(_worker_messages, deadline) != "JARVIS_HERMES_READY":
        raise ValueError("Hermes worker failed to initialize.")
    _worker_owner = owner
    return _worker_proc, _worker_messages


def _request_plan(exe, worker, owner, request, timeout=110):
    deadline = time.monotonic() + timeout
    if not _worker_lock.acquire(timeout=timeout):
        raise TimeoutError("Hermes planner is busy.")
    try:
        proc, messages = _get_live_worker(exe, worker, owner, deadline)
        proc.stdin.write(json.dumps(request) + "\n")
        proc.stdin.flush()
        message = _worker_message(messages, deadline)
        if not message.startswith("JARVIS_PLAN="):
            raise ValueError("Hermes worker could not produce a plan.")
        return json.loads(message.removeprefix("JARVIS_PLAN="))
    except (OSError, ValueError):
        shutdown_hermes_worker()
        raise
    finally:
        _worker_lock.release()


def _model_supports_hermes_ctx(model_name):
    """Return False only if local Ollama explicitly caps this model's num_ctx below Hermes's 64K floor."""
    import urllib.request
    from core.ollama_provider import OLLAMA_BASE_URL, open_local_inference
    try:
        req = urllib.request.Request(
            f"{OLLAMA_BASE_URL}/api/show",
            data=json.dumps({"model": model_name}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with open_local_inference(OLLAMA_BASE_URL, req, timeout=1.5) as resp:
            info = json.loads(resp.read().decode("utf-8"))
        params = str(info.get("parameters") or "")
        m = re.search(r"\bnum_ctx\s+(\d+)", params)
        if m and int(m.group(1)) < 64000:
            return False
    except Exception:
        pass
    return True


def _select_hermes_model(provider):
    model = getattr(provider, "persona_model", None)
    if not model:
        return None
    installed = list(getattr(provider, "_available_models", None) or [])
    if len(installed) <= 1 or _model_supports_hermes_ctx(model):
        return model
    for candidate in installed:
        if candidate != model and _model_supports_hermes_ctx(candidate):
            return candidate
    return model


def propose(tools, kind="observations"):
    from core.ollama_provider import get_ollama_provider
    provider = get_ollama_provider()
    model = _select_hermes_model(provider)
    if not model:
        raise ValueError("Ollama has no available planner model.")
    worker = Path(__file__).with_name("hermes_worker.py").resolve()
    request = {"model": model, "tools": tools, "kind": kind}
    answer = _request_plan(installed_python(), worker, profile_root(), request)

    if not isinstance(answer, str):
        raise ValueError("Hermes did not return a response.")
    proposal = json.loads(answer.strip().removeprefix("```json").removesuffix("```").strip())
    if kind == "downloads_preview":
        if isinstance(proposal, list) and 2 <= len(proposal) <= 4 and all(isinstance(x, str) and 0 < len(x.strip()) <= 500 for x in proposal):
            return proposal
        raise ValueError("Invalid Downloads preview.")
    if not isinstance(proposal, list) or not all(isinstance(item, str) for item in proposal) or sorted(proposal) != sorted(tools):
        raise InvalidObservationPlan("Hermes plan did not match the requested observations.")
    return proposal


def discover_observations():
    from core.tool_registry import default_tool_registry
    from core.security import RiskLevel

    catalog = {}
    tool = default_tool_registry.get_tool("system_info")
    if (tool and callable(tool.execute_func) and tool.risk_level == RiskLevel.LOW
            and not tool.parameters.get("required")):
        for name in dict.fromkeys(OBSERVATIONS.values()):
            catalog[name] = {
                "description": tool.description,
                "parameters": tool.parameters,
                "required_permissions": list(tool.required_permissions),
            }
    return catalog


_READ_ONLY_TOOLS = frozenset({
    "web_search", "fetch_webpage", "system_info", "read_notifications",
    "unified_connection_status", "assistant_access", "study_document", "contact_directory",
})
_CONSEQUENTIAL_TOOLS = frozenset({
    "whatsapp", "dev_agent", "windows_service_control",
    "run_script", "social_chat", "discord",
})


def _tool_category(name: str) -> str:
    if name in {"file_controller", "file_processor", "notes_manager"}:
        return "Files"
    if name in {"browser_control", "chrome_profile", "web_search", "fetch_webpage", "youtube_video"}:
        return "Browser"
    if name in {"code_helper", "dev_agent", "create_script", "run_script"}:
        return "Developer"
    if name in {"college_mode", "reminder", "study_document", "personal_profile"}:
        return "Productivity"
    if name in {"whatsapp", "discord", "social_chat", "contact_directory", "read_notifications", "unified_connection_status"}:
        return "Communication"
    if name in {"system_info", "assistant_access"}:
        return "Telemetry"
    return "Windows"


def discover_capabilities(*, include_mutating: bool = True):
    """Dynamic capability discovery over all registered tools with safety & verification metadata."""
    from core.tool_registry import default_tool_registry
    from core.security import RiskLevel

    catalog = {}
    for name in default_tool_registry.list_tools():
        tool = default_tool_registry.get_tool(name)
        if not tool or not callable(tool.execute_func):
            continue
        is_read_only = name in _READ_ONLY_TOOLS or (tool.risk_level == RiskLevel.LOW and not _is_mutating_tool(name))
        if not include_mutating and not is_read_only:
            continue
        side_effect = (
            "READ_ONLY" if is_read_only
            else ("CONSEQUENTIAL" if (name in _CONSEQUENTIAL_TOOLS or tool.risk_level == RiskLevel.HIGH) else "REVERSIBLE_STATE_CHANGE")
        )
        catalog[name] = {
            "name": tool.name,
            "category": _tool_category(name),
            "description": tool.description,
            "parameters": tool.parameters,
            "required": list((tool.parameters or {}).get("required") or []),
            "risk_level": tool.risk_level.value,
            "required_permissions": list(tool.required_permissions),
            "side_effect": side_effect,
            "verification_method": "post_condition_check" if side_effect != "READ_ONLY" else "direct_readback",
            "supports_cancellation": True,
        }
    return catalog


def _is_mutating_tool(name: str) -> bool:
    return name in _CONSEQUENTIAL_TOOLS or name in {
        "open_app", "file_controller", "browser_control",
        "windows_system_controller", "mic_control", "camera_control",
        "reminder", "create_script", "chrome_profile",
        "notes_manager", "workflow_engine", "visual_agent",
    }


def _normalize_hermes_goal_steps(goal_text: str):
    """Split a goal-based Hermes request into bounded (<= 8) executable steps preserving target order."""
    clean = re.sub(
        r"^(?:hey\s+)?hermes(?:\s*,?\s*(?:mere\s+pc\s+par|on\s+my\s+pc))?\s*(?:[:,-]\s*|\s+)?",
        "",
        str(goal_text or "").strip(),
        flags=re.I,
    ).strip()
    clean = re.sub(
        r"^(?:ye\s+multi[\-\s]*step\s+task\s+complete\s+karo|complete\s+this\s+task|please\s+)\s*[:,-]?\s*",
        "",
        clean,
        flags=re.I,
    ).strip()
    if not clean:
        return []
    # Split explicit clauses (then / phir / ; / , / and between distinct action verbs)
    raw_clauses = [
        p.strip(" ,.")
        for p in re.split(r"\s*(?:;|\b(?:and then|then|phir|fir|उसके बाद|फिर)\b|\s*,\s*(?=(?:open|close|check|find|create|rename|minimize|maximize|restore|focus|switch|run|inspect|search|mute|unmute|set|get|show)\b))\s*", clean, flags=re.I)
        if p.strip(" ,.")
    ]
    # Also split 'X and check Y' / 'X aur Y' when right side begins with an action verb
    steps = []
    for clause in raw_clauses:
        sub_parts = re.split(
            r"\s+\b(?:and|aur)\b\s+(?=(?:open|launch|close|check|inspect|find|search|create|rename|move|copy|minimize|maximize|restore|focus|switch|run|mute|unmute|set|get|show|read)\b)",
            clause,
            flags=re.I,
        )
        for sp in sub_parts:
            sp_c = sp.strip(" ,.")
            if sp_c:
                steps.append(sp_c)
    return steps[:8]


def _resolve_goal_fallback_step(step_text: str):
    """Map supported Windows/File/Browser/Developer goal sub-steps not covered directly by intent_router."""
    low = step_text.lower().strip()
    m_min = re.fullmatch(r"(?:minimize|minimise)\s+(?:window\s+)?(.+)", low)
    if m_min:
        tgt = m_min.group(1).strip()
        return ("windows_system_controller", {"capability": "minimize_window", "args": {"target": "" if tgt in {"it", "this window", "active window"} else tgt}})
    m_max = re.fullmatch(r"(?:maximize|maximise)\s+(?:window\s+)?(.+)", low)
    if m_max:
        tgt = m_max.group(1).strip()
        return ("windows_system_controller", {"capability": "maximize_window", "args": {"target": "" if tgt in {"it", "this window", "active window"} else tgt}})
    m_res = re.fullmatch(r"(?:restore)\s+(?:window\s+)?(.+)", low)
    if m_res:
        tgt = m_res.group(1).strip()
        return ("windows_system_controller", {"capability": "restore_window", "args": {"target": "" if tgt in {"it", "this window", "active window"} else tgt}})
    if re.search(r"\bopen\s+file\s+explorer\b", low):
        return ("windows_system_controller", {"capability": "open_explorer", "args": {}})
    if re.search(r"\bswitch\s+window\b", low):
        return ("windows_system_controller", {"capability": "switch_window", "args": {}})
    if re.search(r"\b(?:inspect\s+repo|check\s+git\s+status|git\s+diff)\b", low):
        return ("__coding_inspect__", {"command": step_text})
    if re.search(r"\b(?:run\s+(?:project\s+)?tests?|pytest)\b", low):
        return ("__coding_tests__", {"command": step_text})
    m_find = re.search(r"\b(?:find|search)\s+(?:file\s+|report\s+)?(.+?)(?:\s+in\s+(desktop|downloads|documents|my files|folders))?$", low)
    if m_find and any(w in low for w in ("file", "files", "document", "documents", "desktop", "downloads", "report", "folder")):
        q = m_find.group(1).strip()
        folder = m_find.group(2) or "documents"
        if folder in ("my files", "folders"):
            folder = "documents"
        return ("file_controller", {"action": "search_files", "query": q, "path": folder})
    return None


def execute_autonomous_goal(goal_text: str, source: str, command_id: str, execute_fn, progress=None):
    """Execute a bounded goal-based PC workflow with discovery, security checks, verification, and receipts."""
    from core.activity_events import ActivityEventType, get_activity_event_bus
    from core.execution_control import execution_cancelled
    from core.security import default_security_manager
    from core.tool_registry import default_tool_registry

    bus = get_activity_event_bus()
    steps_raw = _normalize_hermes_goal_steps(goal_text)
    if not steps_raw:
        return {"success": False, "verified": False, "source": source, "command_id": command_id,
                "status": "UNSUPPORTED", "message": "Specify clear PC steps or observations for Hermes to execute."}

    bus.emit(ActivityEventType.THINKING_STARTED, command_id, app_key="hermes", message=f"Hermes planning {len(steps_raw)} step(s)...")
    receipts = []
    for idx, step_text in enumerate(steps_raw, 1):
        if execution_cancelled():
            bus.emit(ActivityEventType.TASK_CANCELLED, command_id, app_key="hermes", message="Hermes goal cancelled.")
            return {
                "success": False, "verified": False, "status": "CANCELLED", "provider": "hermes",
                "action": "hermes_goal", "source": source, "command_id": command_id,
                "steps": receipts, "remaining_commands": steps_raw[idx - 1:],
                "message": f"Cancelled before step {idx}/{len(steps_raw)}: {step_text}",
            }
        if progress:
            progress(f"Hermes step {idx}/{len(steps_raw)}: {step_text}")

        obs_query = step_text if step_text.lower().startswith(("check ", "hermes ")) else f"hermes check {step_text}"
        obs_tools = requested_observations(obs_query)
        if obs_tools:
            res = run_observations(obs_tools, source, command_id, progress=progress)
        else:
            fallback = _resolve_goal_fallback_step(step_text)
            if fallback and fallback[0] == "__coding_inspect__":
                from core.coding_workspace import get_coding_workspace
                snap = get_coding_workspace().inspect_repo()
                res = {"success": True, "verified": True, "action": "coding_inspect", "data": snap,
                       "message": f"Repo branch {snap.get('branch', 'HEAD')}: {len(snap.get('changed_files', []))} changed file(s)."}
            elif fallback and fallback[0] == "__coding_tests__":
                from core.coding_workspace import get_coding_workspace
                cw = get_coding_workspace()
                cmd = step_text if step_text.lower().startswith("pytest") else "pytest -q tests/test_final_hardening_repairs.py"
                t_res = cw.run_safe_command(cmd)
                res = {"success": bool(t_res.get("success")), "verified": not bool(t_res.get("blocked")),
                       "action": "coding_tests", "data": t_res,
                       "message": t_res.get("output") or f"Tests exited with {t_res.get('returncode')}"}
            elif fallback:
                tname, targs = fallback
                ok_auth, auth_msg = default_security_manager.validate_and_authorize(tname, targs)
                if not ok_auth:
                    res = {"success": False, "verified": False, "status": "SECURITY_BLOCKED", "message": auth_msg}
                else:
                    tr = default_tool_registry.execute_tool(tname, targs)
                    res = {"success": tr.success, "verified": bool(tr.verification.get("verified", tr.success)),
                           "action": tname, "data": tr.data, "message": tr.message}
            else:
                res = execute_fn(step_text, source=source)

        receipts.append({"step": idx, "command": step_text, "result": res})
        if not res.get("success") or res.get("requires_confirmation") or res.get("status") == "SECURITY_BLOCKED":
            bus.emit(ActivityEventType.TASK_FAILED, command_id, app_key="hermes", message=f"Stopped at step {idx}")
            return {
                **res,
                "success": False,
                "verified": False,
                "provider": "hermes",
                "action": "hermes_goal",
                "source": source,
                "command_id": command_id,
                "steps": receipts,
                "remaining_commands": steps_raw[idx:],
                "message": f"Step {idx}/{len(steps_raw)} ({step_text}) ruka: {res.get('message', 'Step failed')}",
            }

    bus.emit(ActivityEventType.TASK_COMPLETED, command_id, app_key="hermes", message="Hermes workflow complete.")
    summary = "\n".join(f"{r['step']}. {r['result'].get('message', 'Done')}" for r in receipts)
    return {
        "success": True, "verified": all(bool(r["result"].get("verified", r["result"].get("success"))) for r in receipts),
        "status": "COMPLETED", "provider": "hermes", "action": "hermes_goal",
        "source": source, "command_id": command_id,
        "steps": receipts, "remaining_commands": [], "message": summary,
    }


def run_observations(tools, source, command_id, progress=None):
    from agent.task_planner import default_task_planner, ExecutionPlan, PlanStep, ActionType
    from core.security import default_security_manager
    from core.execution_control import execution_cancelled
    owner = profile_root()
    result = {"source": source, "command_id": command_id, "action": "task_planner", "provider": "hermes",
              "success": False, "verified": False, "status": "FAILED"}
    if not tools or any(name not in OBSERVATIONS.values() for name in tools) or len(tools) != len(set(tools)):
        return {**result, "status": "DENIED", "message": "Unsupported observation list."}
    missing = [name for name in tools if name not in discover_observations()]
    if missing:
        return {**result, "status": "TOOL_UNAVAILABLE",
                "message": "No eligible registered observation for: " + ", ".join(missing)}
    if execution_cancelled():
        return {**result, "status": "CANCELLED", "message": "Task cancelled before planning."}
    try:
        ordered = propose(tools)
    except InvalidObservationPlan as exc:
        return {**result, "status": "DENIED", "message": str(exc)}
    except (ValueError, KeyError, OSError, subprocess.TimeoutExpired) as exc:
        # Requests already name independent reads. Preserve their exact order
        # when the optional model planner is unavailable.
        ordered = tools
        result.update(provider="local_registry", planner_error=type(exc).__name__)
    steps = []
    for name in ordered:
        if owner != profile_root():
            shutdown_hermes_worker()
            return {**result, "status": "CANCELLED", "message": "Active profile changed."}
        obs_params = {"metric": name}
        allowed, reason = default_security_manager.validate_and_authorize("system_info", obs_params)
        if not allowed:
            return {**result, "status": "DENIED", "message": reason}
        steps.append(PlanStep(len(steps)+1, ActionType.TOOL_ACTION.value, name, {"tool_name": "system_info", "tool_params": obs_params}))
    class ProfileChanged:
        def is_set(self):
            return profile_root() != owner or execution_cancelled()

    if progress:
        progress(f"Checking {len(steps)} local Windows observations.")
    plan = default_task_planner.execute_plan(ExecutionPlan(uuid4().hex, "Local Windows observations", steps),
                                             cancel_flag=ProfileChanged())
    ok = plan.status == "COMPLETED"
    message = " ".join(step.execution_result.message for step in steps) if ok else plan.error
    from core.speech_formatter import format_speech_summary
    spoken = format_speech_summary({"spoken_summary": message, "status": plan.status}, tool_name="task_planner") if ok else (plan.error or "Hermes observation task failed.")
    return {**result, "success": ok, "verified": ok, "message": message, "spoken_summary": spoken, "status": plan.status, "data": plan.to_dict()}
