"""
agent/workflow_engine.py
Autonomous Workflow Orchestration Engine for J.A.R.V.I.S. (Phase 9)

Provides:
- Multi-step autonomous workflow planning and execution via ToolRegistry.
- Persistent workflow states, dependencies, pause/resume, cancellation and restart recovery.
- Safe execution through the existing 73-tool registry with ReceiptsLedger integration.
- Variable interpolation & context passing between workflow steps ({{step_1.result}}, etc.).
- Long-term contextual workflow memory and execution trace logging.
- Non-blocking PyQt6 HUD progress telemetry.
"""

import copy
import json
import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from core.user_storage import profile_root
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core.execution_control import execution_cancelled, result_status
from core.storage_security import atomic_write_json, safe_read_json

logger = logging.getLogger("JARVIS.WorkflowEngine")

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = profile_root() / "planning"
MEMORY_DIR = profile_root() / "workflow-runtime"

_DEFAULT_WORKFLOWS_FILE = CONFIG_DIR / "workflows.json"
_DEFAULT_WORKFLOW_STATES_FILE = MEMORY_DIR / "workflow_states.json"
_DEFAULT_WORKFLOW_HISTORY_FILE = MEMORY_DIR / "workflow_history.json"

WORKFLOWS_FILE = _DEFAULT_WORKFLOWS_FILE
WORKFLOW_STATES_FILE = _DEFAULT_WORKFLOW_STATES_FILE
WORKFLOW_HISTORY_FILE = _DEFAULT_WORKFLOW_HISTORY_FILE


def _active_workflows_file() -> Path:
    if WORKFLOWS_FILE != _DEFAULT_WORKFLOWS_FILE:
        return Path(WORKFLOWS_FILE)
    return profile_root() / "planning" / "workflows.json"


def _active_states_file() -> Path:
    if WORKFLOW_STATES_FILE != _DEFAULT_WORKFLOW_STATES_FILE:
        return Path(WORKFLOW_STATES_FILE)
    return profile_root() / "workflow-runtime" / "workflow_states.json"


def _active_history_file() -> Path:
    if WORKFLOW_HISTORY_FILE != _DEFAULT_WORKFLOW_HISTORY_FILE:
        return Path(WORKFLOW_HISTORY_FILE)
    return profile_root() / "workflow-runtime" / "workflow_history.json"


@dataclass
class WorkflowStep:
    """A single step in a workflow with dependency and context support."""
    step_number: int
    tool_name: str
    description: str
    parameters: Dict[str, Any] = field(default_factory=dict)
    depends_on: List[int] = field(default_factory=list)
    condition: Optional[str] = None  # None | "previous_success" | "always" | "on_failure"
    max_retries: int = 1
    timeout_seconds: float = 30.0
    status: str = "PENDING"  # PENDING | EXECUTING | COMPLETED | FAILED | SKIPPED | CANCELLED | BLOCKED | PAUSED
    result: Optional[str] = None
    output_data: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step_number": self.step_number,
            "tool_name": self.tool_name,
            "description": self.description,
            "parameters": self.parameters,
            "depends_on": self.depends_on,
            "condition": self.condition,
            "max_retries": self.max_retries,
            "timeout_seconds": self.timeout_seconds,
            "status": self.status,
            "result": self.result,
            "output_data": self.output_data,
            "error": self.error,
        }

    @staticmethod
    def from_dict(data: dict) -> "WorkflowStep":
        return WorkflowStep(
            step_number=data.get("step_number", 0),
            tool_name=data.get("tool_name", ""),
            description=data.get("description", ""),
            parameters=data.get("parameters", {}),
            depends_on=data.get("depends_on", []),
            condition=data.get("condition"),
            max_retries=data.get("max_retries", 1),
            timeout_seconds=data.get("timeout_seconds", 30.0),
            status=data.get("status", "PENDING"),
            result=data.get("result"),
            output_data=data.get("output_data", {}),
            error=data.get("error"),
        )


@dataclass
class Workflow:
    """A persistent, replayable workflow supporting dependencies and pause/resume."""
    workflow_id: str
    name: str
    description: str
    steps: List[WorkflowStep] = field(default_factory=list)
    status: str = "PENDING"  # PENDING | RUNNING | PAUSED | COMPLETED | PARTIALLY_COMPLETED | FAILED | CANCELLED
    created_at: float = field(default_factory=time.time)
    last_run_at: Optional[float] = None
    run_count: int = 0
    tags: List[str] = field(default_factory=list)
    context: Dict[str, Any] = field(default_factory=dict)
    pause_requested: bool = False
    interrupted_at: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "name": self.name,
            "description": self.description,
            "steps": [s.to_dict() for s in self.steps],
            "status": self.status,
            "created_at": self.created_at,
            "last_run_at": self.last_run_at,
            "run_count": self.run_count,
            "tags": self.tags,
            "context": self.context,
            "pause_requested": self.pause_requested,
            "interrupted_at": self.interrupted_at,
        }

    @staticmethod
    def from_dict(data: dict) -> "Workflow":
        return Workflow(
            workflow_id=data.get("workflow_id", str(uuid.uuid4())[:8]),
            name=data.get("name", "Untitled"),
            description=data.get("description", ""),
            steps=[WorkflowStep.from_dict(s) for s in data.get("steps", [])],
            status=data.get("status", "PENDING"),
            created_at=data.get("created_at", time.time()),
            last_run_at=data.get("last_run_at"),
            run_count=data.get("run_count", 0),
            tags=data.get("tags", []),
            context=data.get("context", {}),
            pause_requested=data.get("pause_requested", False),
            interrupted_at=data.get("interrupted_at"),
        )


def _interpolate_value(val: Any, context: Dict[str, Any]) -> Any:
    """Recursively interpolates {{variable}} or {{step_N.result}} tokens."""
    if isinstance(val, str):
        matches = re.findall(r"\{\{([^}]+)\}\}", val)
        if not matches:
            return val
        new_val = val
        for expr in matches:
            expr_clean = expr.strip()
            resolved = None
            if expr_clean in context:
                resolved = context[expr_clean]
            elif "." in expr_clean:
                parts = expr_clean.split(".")
                curr = context
                found = True
                for part in parts:
                    if isinstance(curr, dict) and part in curr:
                        curr = curr[part]
                    else:
                        found = False
                        break
                if found:
                    resolved = curr
            if resolved is not None:
                if val.strip() == f"{{{{{expr}}}}}":
                    return resolved
                new_val = new_val.replace(f"{{{{{expr}}}}}", str(resolved))
        return new_val
    elif isinstance(val, dict):
        return {k: _interpolate_value(v, context) for k, v in val.items()}
    elif isinstance(val, list):
        return [_interpolate_value(item, context) for item in val]
    return val


class WorkflowEngine:
    """
    Production-grade Autonomous Workflow Orchestration Engine:
    - Plans and executes multi-step plans via ToolRegistry
    - Supports step dependencies, condition checking, and parameter interpolation
    - Saves persistent states with restart recovery
    - Supports pause, resume, and cancellation
    - Logs execution history and metrics
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._profile = profile_root()
        self._workflows_file = _active_workflows_file()
        self._states_file = _active_states_file()
        self._history_file = _active_history_file()
        self._workflows: Dict[str, Workflow] = {}
        self._active_workflow: Optional[str] = None
        self._cancelled = False
        self._cancel_event = threading.Event()
        self._pause_requested = False

        self._load_saved_workflows()
        self._load_active_states()
        self.recover_interrupted_workflows()

    def _load_saved_workflows(self):
        """Loads reusable workflow definitions from profile workflows.json."""
        with self._lock:
            try:
                data = safe_read_json(self._workflows_file, default={"workflows": []})
                for wf_data in data.get("workflows", []):
                    wf = Workflow.from_dict(wf_data)
                    self._workflows[wf.name.lower()] = wf
                logger.info(f"[WorkflowEngine] Loaded {len(self._workflows)} saved workflows.")
            except Exception as e:
                logger.warning(f"[WorkflowEngine] Could not load workflows: {e}")

    def _save_workflows(self):
        """Persists reusable workflow definitions to profile workflows.json."""
        with self._lock:
            try:
                data = {"workflows": [wf.to_dict() for wf in self._workflows.values()]}
                atomic_write_json(self._workflows_file, data, create_backup=True)
            except Exception as e:
                logger.error(f"[WorkflowEngine] Save workflows failed: {e}")

    def _load_active_states(self):
        """Loads runtime states from profile workflow_states.json."""
        with self._lock:
            try:
                states_data = safe_read_json(self._states_file, default={"states": {}})
                for key, wf_data in states_data.get("states", {}).items():
                    wf = Workflow.from_dict(wf_data)
                    if wf.name.lower() not in self._workflows or wf.last_run_at:
                        self._workflows[wf.name.lower()] = wf
            except Exception as e:
                logger.warning(f"[WorkflowEngine] Could not load workflow states: {e}")

    def _save_active_states(self):
        """Persists runtime states to profile workflow_states.json."""
        with self._lock:
            try:
                states = {name: wf.to_dict() for name, wf in self._workflows.items()}
                atomic_write_json(self._states_file, {"states": states}, create_backup=True)
            except Exception as e:
                logger.error(f"[WorkflowEngine] Save states failed: {e}")

    def _record_history(self, wf: Workflow, results: List[Dict[str, Any]], duration: float):
        """Appends execution trace to profile workflow_history.json."""
        try:
            history = safe_read_json(self._history_file, default={"history": []})
            entry = {
                "workflow_id": wf.workflow_id,
                "name": wf.name,
                "status": wf.status,
                "started_at": wf.last_run_at,
                "completed_at": time.time(),
                "duration_seconds": round(duration, 3),
                "steps_completed": sum(1 for r in results if r.get("status") == "COMPLETED"),
                "total_steps": len(wf.steps),
                "steps": results,
            }
            history_list = history.get("history", [])
            history_list.append(entry)
            if len(history_list) > 200:
                history_list = history_list[-200:]
            history["history"] = history_list
            atomic_write_json(self._history_file, history, create_backup=False)
        except Exception as e:
            logger.warning(f"[WorkflowEngine] Record history failed: {e}")

    def recover_interrupted_workflows(self) -> int:
        """
        Scans persistent states for any workflow left in 'RUNNING' status
        due to sudden shutdown or process crash. Safely marks them 'PAUSED'
        to allow manual or automatic resumption.
        """
        recovered_count = 0
        with self._lock:
            for wf in self._workflows.values():
                if wf.status == "RUNNING":
                    wf.status = "PAUSED"
                    wf.pause_requested = True
                    wf.interrupted_at = time.time()
                    logger.warning(
                        f"[WorkflowEngine] Recovered interrupted workflow '{wf.name}' (id: {wf.workflow_id}). Marked PAUSED."
                    )
                    recovered_count += 1
            if recovered_count > 0:
                self._save_active_states()
        return recovered_count

    def create_workflow(
        self,
        name: str,
        description: str,
        steps: List[Dict[str, Any]],
        tags: Optional[List[str]] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> Workflow:
        """Create and persist a new workflow definition."""
        with self._lock:
            wf_steps = []
            for i, s in enumerate(steps):
                step_num = i + 1
                dep = s.get("depends_on")
                if dep is None:
                    dep = [step_num - 1] if step_num > 1 else []
                wf_steps.append(
                    WorkflowStep(
                        step_number=step_num,
                        tool_name=s.get("tool", s.get("tool_name", "")),
                        description=s.get("description", ""),
                        parameters=copy.deepcopy(s.get("parameters", s.get("params", {}))),
                        depends_on=dep,
                        condition=s.get("condition"),
                        max_retries=int(s.get("max_retries", 1)),
                        timeout_seconds=float(s.get("timeout_seconds", 30.0)),
                    )
                )

            wf = Workflow(
                workflow_id=f"wf_{uuid.uuid4().hex[:8]}",
                name=name,
                description=description,
                steps=wf_steps,
                tags=tags or [],
                context=context or {},
            )
            self._workflows[name.lower()] = wf
            self._save_workflows()
            self._save_active_states()
            logger.info(f"[WorkflowEngine] Created workflow '{name}' with {len(wf.steps)} steps.")
            return wf

    def plan_workflow_from_goal(self, goal: str, name: Optional[str] = None) -> Workflow:
        """
        Autonomous Workflow Planning:
        Decomposes a user goal into multi-step execution plan using
        the existing 73-tool registry and heuristic decomposition.
        """
        wf_name = name or f"goal_{re.sub(r'[^a-zA-Z0-9_]', '_', goal[:20]).strip('_').lower()}"
        steps = []

        lower_goal = goal.lower()
        if "research" in lower_goal or "search" in lower_goal:
            steps.append({
                "tool": "web_search",
                "description": f"Perform grounded web research on: {goal}",
                "parameters": {"query": goal},
                "depends_on": [],
                "condition": None,
            })
            steps.append({
                "tool": "notes_manager",
                "description": "Save research summary to personal study notes",
                "parameters": {
                    "action": "save_note",
                    "title": f"Research: {goal[:40]}",
                    "content": "{{step_1.result}}",
                    "tags": ["research", "autonomous_workflow"],
                },
                "depends_on": [1],
                "condition": "previous_success",
            })
            if "remind" in lower_goal or "kal" in lower_goal or "tomorrow" in lower_goal:
                steps.append({
                    "tool": "reminder",
                    "description": "Set reminder to review research notes",
                    "parameters": {
                        "action": "set",
                        "message": f"Review research notes on {goal[:30]}",
                        "time": "10:00",
                    },
                    "depends_on": [2],
                    "condition": "previous_success",
                })
        elif "college" in lower_goal or "assignment" in lower_goal or "exam" in lower_goal:
            steps.append({
                "tool": "college_mode",
                "description": "Check current college schedule and assignment deadlines",
                "parameters": {"action": "status", "query": goal},
                "depends_on": [],
            })
            steps.append({
                "tool": "college_mode",
                "description": "Retrieve pending assignments and deadlines",
                "parameters": {"action": "assignments"},
                "depends_on": [1],
                "condition": "previous_success",
            })
        else:
            steps.append({
                "tool": "capability_info",
                "description": f"Analyze system capabilities for goal: {goal}",
                "parameters": {"query": goal},
                "depends_on": [],
            })
            steps.append({
                "tool": "notes_manager",
                "description": "Record goal task in persistent memory",
                "parameters": {
                    "action": "save_note",
                    "title": f"Goal: {goal[:30]}",
                    "content": f"Task initiated for goal: {goal}\nStatus: in progress",
                    "tags": ["workflow_goal"],
                },
                "depends_on": [1],
                "condition": "always",
            })

        return self.create_workflow(
            name=wf_name,
            description=f"Autonomous workflow for goal: {goal}",
            steps=steps,
            tags=["autonomous", "goal_plan"],
            context={"goal": goal},
        )

    def list_workflows(self) -> List[Dict[str, Any]]:
        """Return summaries of all saved workflows."""
        with self._lock:
            return [
                {
                    "workflow_id": wf.workflow_id,
                    "name": wf.name,
                    "description": wf.description,
                    "steps": len(wf.steps),
                    "status": wf.status,
                    "run_count": wf.run_count,
                    "tags": wf.tags,
                    "last_run_at": wf.last_run_at,
                }
                for wf in self._workflows.values()
            ]

    def get_workflow(self, name_or_id: str) -> Optional[Workflow]:
        """Fetch workflow by name or ID."""
        with self._lock:
            query = name_or_id.lower().strip()
            if query in self._workflows:
                return self._workflows[query]
            for wf in self._workflows.values():
                if wf.workflow_id.lower() == query or wf.name.lower() == query:
                    return wf
            return None

    def delete_workflow(self, name: str) -> bool:
        """Delete a saved workflow."""
        with self._lock:
            key = name.lower().strip()
            if key in self._workflows:
                del self._workflows[key]
                self._save_workflows()
                self._save_active_states()
                return True
            return False

    def pause_workflow(self, name_or_id: Optional[str] = None) -> Dict[str, Any]:
        """Request pause of currently active or specific workflow."""
        with self._lock:
            wf_key = (name_or_id or self._active_workflow or "").lower().strip()
            wf = self.get_workflow(wf_key)
            if not wf:
                return {"success": False, "message": f"Workflow '{wf_key}' not found."}
            wf.pause_requested = True
            self._pause_requested = True
            logger.info(f"[WorkflowEngine] Pause requested for workflow '{wf.name}'.")
            return {"success": True, "message": f"Pause requested for workflow '{wf.name}'."}

    def cancel(self, name_or_id: Optional[str] = None):
        """Cancel the currently running workflow."""
        with self._lock:
            self._cancelled = True
            self._cancel_event.set()
            wf_key = (name_or_id or self._active_workflow or "").lower().strip()
            wf = self.get_workflow(wf_key)
            if wf:
                wf.status = "CANCELLED"
                self._save_active_states()
            logger.info("[WorkflowEngine] Workflow cancellation requested.")

    def run_workflow(
        self,
        name: str,
        ui: Any = None,
        speak_fn: Optional[Callable] = None,
        resume: bool = False,
    ) -> Dict[str, Any]:
        """
        Execute a saved workflow by name with full dependency resolution,
        variable interpolation, timeout handling, pause/resume, and UI telemetry.
        """
        wf = self.get_workflow(name)
        if not wf:
            return {"success": False, "message": f"Workflow '{name}' not found."}

        with self._lock:
            if self._active_workflow and self._active_workflow != wf.name.lower():
                return {
                    "success": False,
                    "status": "BLOCKED",
                    "message": f"Workflow '{self._active_workflow}' is already active.",
                }
            self._cancelled = False
            self._cancel_event = threading.Event()
            self._active_workflow = wf.name.lower()
            wf.status = "RUNNING"
            if resume:
                wf.pause_requested = False
                self._pause_requested = False
            wf.last_run_at = time.time()
            if not resume:
                wf.run_count += 1
                wf.context.setdefault("run_count", wf.run_count)
                for step in wf.steps:
                    step.status = "PENDING"
                    step.result = None
                    step.error = None
                    step.output_data = {}

        self._save_active_states()
        start_time = time.monotonic()

        self._notify_ui(ui, "EXECUTING", f"Starting workflow: {wf.name}")

        results: List[Dict[str, Any]] = []
        failure_status = None
        failed_step = None
        paused_step = None

        step_status_map: Dict[int, str] = {}
        for s in wf.steps:
            step_status_map[s.step_number] = s.status
            if s.status == "COMPLETED":
                wf.context[f"step_{s.step_number}"] = {
                    "result": s.result,
                    "output": s.output_data,
                    "status": s.status,
                }
                results.append({
                    "step": s.step_number,
                    "tool": s.tool_name,
                    "status": "COMPLETED",
                    "message": s.result,
                    "resumed": True,
                })

        for step in wf.steps:
            if resume and step.status == "COMPLETED":
                continue

            if self._pause_requested or wf.pause_requested:
                step.status = "PAUSED"
                wf.status = "PAUSED"
                paused_step = step.step_number
                results.append({
                    "step": step.step_number,
                    "tool": step.tool_name,
                    "status": "PAUSED",
                    "message": "Workflow paused by request",
                })
                break

            if self._cancelled or execution_cancelled():
                step.status = "CANCELLED"
                failure_status = failure_status or "CANCELLED"
                failed_step = failed_step or step.step_number
                results.append({
                    "step": step.step_number,
                    "tool": step.tool_name,
                    "status": "CANCELLED",
                    "message": "Execution cancelled",
                })
                continue

            if failure_status:
                step.status = "BLOCKED"
                results.append({
                    "step": step.step_number,
                    "tool": step.tool_name,
                    "status": "BLOCKED",
                    "message": f"Blocked by prior failure in step {failed_step}",
                })
                continue

            dep_blocked = False
            for dep_num in step.depends_on:
                dep_status = step_status_map.get(dep_num)
                if dep_status != "COMPLETED":
                    dep_blocked = True
                    break

            if dep_blocked:
                step.status = "BLOCKED"
                step_status_map[step.step_number] = "BLOCKED"
                results.append({
                    "step": step.step_number,
                    "tool": step.tool_name,
                    "status": "BLOCKED",
                    "message": f"Dependencies {step.depends_on} not satisfied",
                })
                continue

            if step.condition == "previous_success":
                prev_step = step.step_number - 1
                if prev_step in step_status_map and step_status_map[prev_step] != "COMPLETED":
                    step.status = "SKIPPED"
                    step_status_map[step.step_number] = "SKIPPED"
                    results.append({
                        "step": step.step_number,
                        "tool": step.tool_name,
                        "status": "SKIPPED",
                        "message": "Condition previous_success not met",
                    })
                    continue

            self._notify_progress(
                ui,
                wf.name,
                step.step_number,
                len(wf.steps),
                step.tool_name,
                "RUNNING",
            )

            interpolated_params = _interpolate_value(step.parameters, wf.context)

            step.status = "EXECUTING"
            success = False
            result_msg = ""
            status = "FAILED"
            step_output = {}

            step_deadline = time.monotonic() + max(1.0, float(step.timeout_seconds))
            attempts = max(1, min(5, int(step.max_retries)))

            for attempt in range(attempts):
                try:
                    from core.register_tools import default_tool_registry

                    tool = default_tool_registry.get_tool(step.tool_name)
                    if tool:
                        res = default_tool_registry.execute_tool(
                            step.tool_name,
                            interpolated_params,
                            _execution_timeout=max(0.5, step_deadline - time.monotonic()),
                            _cancel_event=self._cancel_event,
                        )
                        result_msg = res.message if hasattr(res, "message") else str(res)
                        if hasattr(res, "data") and isinstance(res.data, dict):
                            step_output = res.data
                        elif isinstance(res, dict):
                            step_output = res

                        status = result_status(res)
                        success = status == "SUCCESS"

                        safe_retry = getattr(tool, "retry_safe", False) is True
                        if success or not safe_retry:
                            break
                    else:
                        result_msg = f"Tool '{step.tool_name}' not found in registry."
                        status = "FAILED"
                        break
                except Exception as e:
                    success = False
                    status = "FAILED"
                    result_msg = f"Step {step.step_number} error: {e}"
                    step.error = str(e)
                    break

                if attempt < attempts - 1 and not success:
                    backoff = min(2 ** attempt, max(0.1, step_deadline - time.monotonic()))
                    if self._cancel_event.wait(backoff):
                        status = "CANCELLED"
                        break

            step.status = "COMPLETED" if success else status
            step.result = str(result_msg)[:1000]
            step.output_data = step_output
            step_status_map[step.step_number] = step.status

            wf.context[f"step_{step.step_number}"] = {
                "result": step.result,
                "output": step_output,
                "status": step.status,
            }

            if not success and step.condition != "always":
                failure_status = status
                failed_step = step.step_number

            results.append({
                "step": step.step_number,
                "tool": step.tool_name,
                "status": step.status,
                "message": step.result[:200],
            })

            self._save_active_states()

        duration = time.monotonic() - start_time
        completed_count = sum(1 for r in results if r.get("status") == "COMPLETED")

        with self._lock:
            if wf.status == "PAUSED":
                pass
            elif self._cancelled:
                wf.status = "CANCELLED"
            elif failure_status is None:
                wf.status = "COMPLETED"
            elif completed_count > 0:
                wf.status = "PARTIALLY_COMPLETED"
            else:
                wf.status = failure_status or "FAILED"

            self._active_workflow = None
            self._pause_requested = False
            self._save_workflows()
            self._save_active_states()

        self._record_history(wf, results, duration)
        self._notify_ui(ui, "LISTENING", f"Workflow {wf.name} {wf.status}")

        summary = (
            f"Workflow '{wf.name}': {completed_count}/{len(wf.steps)} steps completed "
            f"(Status: {wf.status}, Duration: {duration:.2f}s)."
        )
        if speak_fn:
            try:
                speak_fn(summary)
            except Exception:
                pass

        return {
            "success": wf.status == "COMPLETED",
            "message": summary,
            "status": wf.status,
            "workflow_id": wf.workflow_id,
            "steps": results,
            "failure_status": failure_status,
            "failed_step": failed_step,
            "paused_step": paused_step,
            "duration_seconds": round(duration, 3),
        }

    def resume_workflow(
        self,
        name: str,
        ui: Any = None,
        speak_fn: Optional[Callable] = None,
    ) -> Dict[str, Any]:
        """Resumes a paused or interrupted workflow from its last incomplete step."""
        wf = self.get_workflow(name)
        if not wf:
            return {"success": False, "message": f"Workflow '{name}' not found."}
        if wf.status not in ("PAUSED", "PARTIALLY_COMPLETED", "FAILED"):
            return {
                "success": False,
                "message": f"Workflow '{name}' is not in a paused or interrupted state (current: {wf.status}).",
            }
        logger.info(f"[WorkflowEngine] Resuming workflow '{wf.name}'...")
        wf.pause_requested = False
        self._pause_requested = False
        return self.run_workflow(name, ui=ui, speak_fn=speak_fn, resume=True)

    def _notify_ui(self, ui: Any, state: str, message: str = ""):
        """Non-blocking UI notification."""
        if not ui:
            return
        try:
            if hasattr(ui, "set_state"):
                ui.set_state(state)
            if hasattr(ui, "write_log") and message:
                ui.write_log(message)
        except Exception as exc:
            logger.debug(f"[WorkflowEngine] UI notification skipped: {exc}")

    def _notify_progress(
        self,
        ui: Any,
        wf_name: str,
        current_step: int,
        total_steps: int,
        tool_name: str,
        status: str,
    ):
        """Sends workflow progress telemetry to PyQt6 HUD or logger."""
        log_msg = f"[Workflow: {wf_name}] Step {current_step}/{total_steps}: {tool_name} ({status})"
        logger.info(log_msg)
        if not ui:
            return
        try:
            if hasattr(ui, "write_log"):
                ui.write_log(log_msg)
            if hasattr(ui, "update_health"):
                ui.update_health({
                    "subsystem": "workflow_engine",
                    "status": "RUNNING",
                    "details": {
                        "active_workflow": wf_name,
                        "step": f"{current_step}/{total_steps}",
                        "current_tool": tool_name,
                    },
                })
        except Exception:
            pass


# Global singleton
_WORKFLOW_ENGINE: Optional[WorkflowEngine] = None
_ENGINE_LOCK = threading.Lock()


def get_workflow_engine() -> WorkflowEngine:
    global _WORKFLOW_ENGINE
    target_wf = _active_workflows_file()
    with _ENGINE_LOCK:
        if _WORKFLOW_ENGINE is None or _WORKFLOW_ENGINE._workflows_file != target_wf:
            _WORKFLOW_ENGINE = WorkflowEngine()
        return _WORKFLOW_ENGINE


def workflow_engine(
    parameters: Optional[Dict[str, Any]] = None,
    response: Any = None,
    player: Any = None,
    session_memory: Any = None,
    speak: Any = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Standard tool entry point for the Workflow Engine in the 73-tool registry."""
    params = dict(parameters) if isinstance(parameters, dict) else {}
    if kwargs:
        for k, v in kwargs.items():
            if k not in ("speak", "player", "response", "session_memory") and k not in params:
                params[k] = v

    action = (params.get("action") or "list").lower().strip()
    engine = get_workflow_engine()

    if action in ("create", "add"):
        name = params.get("name", "Untitled Workflow")
        desc = params.get("description", "")
        steps = params.get("steps", [])
        tags = params.get("tags", [])
        context = params.get("context", {})
        wf = engine.create_workflow(name, desc, steps, tags, context)
        return {"success": True, "message": f"Created workflow '{wf.name}' with {len(wf.steps)} steps.", "workflow_id": wf.workflow_id}

    elif action in ("plan", "create_from_goal"):
        goal = params.get("goal") or params.get("query") or ""
        if not goal:
            return {"success": False, "message": "Goal description is required for autonomous workflow planning."}
        name = params.get("name")
        wf = engine.plan_workflow_from_goal(goal, name=name)
        return {"success": True, "message": f"Planned autonomous workflow '{wf.name}' with {len(wf.steps)} steps for goal: {goal}", "workflow_id": wf.workflow_id, "steps": [s.to_dict() for s in wf.steps]}

    elif action == "run":
        name = params.get("name") or params.get("workflow_id") or ""
        return engine.run_workflow(name, ui=player, speak_fn=speak)

    elif action == "pause":
        name = params.get("name") or params.get("workflow_id")
        return engine.pause_workflow(name)

    elif action == "resume":
        name = params.get("name") or params.get("workflow_id") or ""
        return engine.resume_workflow(name, ui=player, speak_fn=speak)

    elif action == "cancel":
        name = params.get("name") or params.get("workflow_id")
        engine.cancel(name)
        return {"success": True, "message": "Workflow cancellation requested."}

    elif action == "list":
        workflows = engine.list_workflows()
        if not workflows:
            return {"success": True, "workflows": [], "message": "No saved workflows."}
        msg = "Saved workflows:\n" + "\n".join(
            f"- {w['name']} [{w['status']}]: {w['description']} ({w['steps']} steps, run {w['run_count']}x)"
            for w in workflows
        )
        return {"success": True, "workflows": workflows, "message": msg}

    elif action == "status":
        name = params.get("name") or params.get("workflow_id") or ""
        wf = engine.get_workflow(name)
        if not wf:
            return {"success": False, "message": f"Workflow '{name}' not found."}
        return {"success": True, "workflow": wf.to_dict(), "message": f"Workflow '{wf.name}' status: {wf.status}"}

    elif action == "recover":
        count = engine.recover_interrupted_workflows()
        return {"success": True, "recovered_count": count, "message": f"Recovered {count} interrupted workflows."}

    elif action == "delete":
        name = params.get("name") or params.get("workflow_id") or ""
        ok = engine.delete_workflow(name)
        return {"success": ok, "message": f"Deleted workflow '{name}'." if ok else f"Workflow '{name}' not found."}

    elif action == "history":
        history = safe_read_json(engine._history_file, default={"history": []})
        entries = history.get("history", [])
        return {"success": True, "count": len(entries), "history": entries[-10:], "message": f"Retrieved {len(entries)} historical workflow runs."}

    elif action in ("run_macro", "create_macro", "list_macros", "delete_macro", "macro"):
        from agent.macros import macro_executor
        sub = {"run_macro": "run", "macro": "run", "create_macro": "create", "list_macros": "list", "delete_macro": "delete"}[action]
        return macro_executor({**params, "action": sub}, player=player, speak=speak)

    return {"success": False, "message": f"Unknown workflow action: {action}"}
