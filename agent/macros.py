"""
agent/macros.py
Reusable Macro System for J.A.R.V.I.S.

Provides pre-built and user-defined macros for common desktop automation sequences.
Macros are stored in config/macros.json and executed through the ToolRegistry/SecurityManager.
"""

import json
from core.storage_security import atomic_write_json, get_file_lock, read_store_section, StorageRecoveryError
import time
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
from core.execution_control import result_status, execution_cancelled
from core.user_storage import profile_root, DEFAULT_PROFILE

logger = logging.getLogger("JARVIS.Macros")

BASE_DIR = Path(__file__).resolve().parent.parent
_DEFAULT_MACROS_FILE = BASE_DIR / "config" / "macros.json"
MACROS_FILE = _DEFAULT_MACROS_FILE


def _active_macros_file() -> Path:
    if MACROS_FILE != _DEFAULT_MACROS_FILE:
        return Path(MACROS_FILE)
    prof = profile_root()
    if prof.name == DEFAULT_PROFILE:
        return _DEFAULT_MACROS_FILE
    return prof / "planning" / "macros.json"

# Built-in macros that are always available
BUILTIN_MACROS = {
    "study_mode": {
        "name": "Study Mode",
        "description": "Opens coding environment and study tools",
        "steps": [
            {"tool": "open_app", "params": {"app_name": "VS Code"}, "description": "Open VS Code"},
            {"tool": "open_app", "params": {"app_name": "Google Chrome"}, "description": "Open Chrome"},
        ],
        "tags": ["productivity", "study"],
    },
    "morning_routine": {
        "name": "Morning Routine",
        "description": "Opens daily productivity apps",
        "steps": [
            {"tool": "open_app", "params": {"app_name": "Google Chrome"}, "description": "Open Chrome"},
            {"tool": "web_search", "params": {"query": "weather today"}, "description": "Check weather"},
        ],
        "tags": ["routine", "morning"],
    },
    "coding_setup": {
        "name": "Coding Setup",
        "description": "Opens VS Code and terminal for coding session",
        "steps": [
            {"tool": "open_app", "params": {"app_name": "VS Code"}, "description": "Open VS Code"},
            {"tool": "open_app", "params": {"app_name": "Windows Terminal"}, "description": "Open Terminal"},
        ],
        "tags": ["coding", "productivity"],
    },
}


class MacroManager:
    """Manages reusable macro sequences."""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else _active_macros_file()
        self._macros: Dict[str, Dict[str, Any]] = {}
        self._load_macros()

    def _load_macros(self):
        """Load user macros from active profile macros.json, then overlay builtins."""
        # Start with builtins
        self._macros = dict(BUILTIN_MACROS)

        try:
            self._refresh()
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Macros unavailable (%s)", type(exc).__name__)

    def _refresh(self):
        data = read_store_section(self.path, "macros", dict, "steps")
        if any(not isinstance(v["steps"], list) for v in data["macros"].values()):
            raise StorageRecoveryError("INVALID_MACRO", path=str(self.path))
        self._macros = {**BUILTIN_MACROS, **{k.lower(): v for k, v in data["macros"].items()}}
        return data

    def _commit(self, key, macro=None):
        if not key or key in BUILTIN_MACROS:
            return False
        with get_file_lock(self.path):
            try:
                data = self._refresh()
                records = data["macros"]
                existing = next((k for k in records if k.lower() == key), key)
                if macro is None:
                    if existing not in records:
                        return False
                    del records[existing]
                else:
                    records[existing] = macro
                if not atomic_write_json(self.path, data):
                    return False
                self._macros = {**BUILTIN_MACROS, **{k.lower(): v for k, v in records.items()}}
                return True
            except (OSError, ValueError, TypeError) as exc:
                logger.error("Macro save unverified (%s)", type(exc).__name__)
                return False

    def create_macro(self, name: str, description: str, steps: List[Dict[str, Any]], tags: List[str] = None) -> Dict[str, Any]:
        """Create a new named macro."""
        key = name.lower().replace(" ", "_")
        macro = {
            "name": name,
            "description": description,
            "steps": steps,
            "tags": tags or [],
            "created_at": time.time(),
        }
        if not isinstance(steps, list) or not self._commit(key, macro):
            return {"success": False, "message": "Macro save unverified. Check its name and storage."}
        return {"success": True, "message": f"Macro '{name}' created with {len(steps)} steps."}

    def list_macros(self) -> List[Dict[str, Any]]:
        """Return all available macros."""
        return [
            {"key": k, "name": v.get("name", k), "description": v.get("description", ""), "steps": len(v.get("steps", [])), "tags": v.get("tags", [])}
            for k, v in self._macros.items()
        ]

    def get_macro(self, name: str) -> Optional[Dict[str, Any]]:
        key = name.lower().replace(" ", "_")
        return self._macros.get(key)

    def delete_macro(self, name: str) -> bool:
        key = name.lower().replace(" ", "_")
        return self._commit(key)

    def run_macro(self, name: str, player=None, speak_fn=None) -> Dict[str, Any]:
        """Execute a macro by name."""
        macro = self.get_macro(name)
        if not macro:
            return {"success": False, "message": f"Macro '{name}' not found."}

        steps = macro.get("steps", [])
        results = []
        failure_status = None
        failed_step = None

        for i, step in enumerate(steps):
            tool_name = step.get("tool", "")
            if failure_status or execution_cancelled():
                failure_status = failure_status or "CANCELLED"
                failed_step = failed_step or i + 1
                results.append({"step": i + 1, "tool": tool_name, "status": "BLOCKED", "message": "Prior step did not complete or execution cancelled"})
                continue
            params = step.get("params", step.get("parameters", {}))
            desc = step.get("description", f"Step {i + 1}")

            try:
                from core.register_tools import default_tool_registry
                tool = default_tool_registry.get_tool(tool_name)
                if tool:
                    res = default_tool_registry.execute_tool(tool_name, params, player=player, speak=speak_fn)
                    result_msg = res.message if hasattr(res, "message") else str(res)
                    status = result_status(res)
                    results.append({"step": i + 1, "tool": tool_name, "status": "COMPLETED" if status == "SUCCESS" else status, "message": result_msg[:200]})
                else:
                    results.append({"step": i + 1, "tool": tool_name, "status": "FAILED", "message": f"Tool '{tool_name}' not found"})
            except Exception as e:
                results.append({"step": i + 1, "tool": tool_name, "status": "FAILED", "message": str(e)[:200]})
            if results[-1]["status"] != "COMPLETED":
                failure_status = results[-1]["status"]
                failed_step = i + 1

        completed = sum(1 for r in results if r["status"] == "COMPLETED")
        summary = f"Macro '{macro.get('name', name)}': {completed}/{len(results)} steps completed."
        if speak_fn:
            speak_fn(summary)

        return {"success": failure_status is None, "message": summary, "steps": results,
                "status": "SUCCESS" if failure_status is None else "PARTIALLY_COMPLETED" if completed else failure_status,
                "failure_status": failure_status, "failed_step": failed_step}


# Global singleton
_MACRO_MANAGER: Optional[MacroManager] = None

def get_macro_manager() -> MacroManager:
    global _MACRO_MANAGER
    target = _active_macros_file()
    if _MACRO_MANAGER is None or _MACRO_MANAGER.path != target:
        _MACRO_MANAGER = MacroManager(target)
    return _MACRO_MANAGER


def macro_executor(
    parameters: Optional[Dict[str, Any]] = None,
    response: Any = None,
    player: Any = None,
    session_memory: Any = None,
    speak: Any = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Standard tool entry point for the Macro system."""
    params = dict(parameters) if isinstance(parameters, dict) else {}
    if kwargs:
        for k, v in kwargs.items():
            if k not in ("speak", "player", "response", "session_memory") and k not in params:
                params[k] = v

    action = params.get("action", "list").lower()
    mgr = get_macro_manager()

    if action == "run":
        name = params.get("name", params.get("macro_name", ""))
        return mgr.run_macro(name, player=player, speak_fn=speak)

    elif action == "create":
        name = params.get("name", "Untitled Macro")
        desc = params.get("description", "")
        steps = params.get("steps", [])
        tags = params.get("tags", [])
        return mgr.create_macro(name, desc, steps, tags)

    elif action == "list":
        macros = mgr.list_macros()
        if not macros:
            return {"success": True, "message": "No macros available."}
        msg = "Available macros:\n" + "\n".join(f"- {m['name']}: {m['description']} ({m['steps']} steps)" for m in macros)
        return {"success": True, "message": msg}

    elif action == "delete":
        name = params.get("name", "")
        ok = mgr.delete_macro(name)
        return {"success": ok, "message": f"Deleted macro '{name}'." if ok else f"Macro '{name}' unavailable, built-in or removal unverified."}

    return {"success": False, "message": f"Unknown macro action: {action}"}
