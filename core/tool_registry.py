# core/tool_registry.py
# Unified Tool Registry & Deterministic Dispatcher for JARVIS

import re
import time
import inspect
import asyncio
from core.execution_control import bounded_call, ExecutionStopped, result_status
from core.tool_invocation import invoke_tool
import logging
import traceback
from dataclasses import dataclass, field
from typing import Dict, Any, Callable, Optional, List, Tuple

from core.security import SecurityManager, RiskLevel, default_security_manager
from core.logging_utils import configure_safe_logging

logging.basicConfig(level=logging.INFO)
configure_safe_logging(logging.INFO)
logger = logging.getLogger("JARVIS.ToolRegistry")


@dataclass
class ToolResult:
    success: bool
    tool: str
    message: str
    data: Dict[str, Any] = field(default_factory=dict)
    verification: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    execution_time_ms: float = 0.0
    status: str = ""
    spoken_summary: Optional[str] = None
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    lifecycle: List[str] = field(default_factory=list)
    outcome: str = ""

    def compute_outcome(self) -> str:
        """Standardized tri-state outcome: VERIFIED_SUCCESS, VERIFIED_FAILURE, or UNKNOWN."""
        if self.outcome in {"VERIFIED_SUCCESS", "VERIFIED_FAILURE", "UNKNOWN"}:
            return self.outcome
        st = (self.status or result_status(self)).upper()
        if st in {"UNKNOWN", "TIMED_OUT", "PARTIALLY_COMPLETED"} or self.data.get("execution_may_continue"):
            return "UNKNOWN"
        if self.success is True and self.verification.get("verified") is True and st == "SUCCESS":
            return "VERIFIED_SUCCESS"
        if self.success is True and self.verification.get("verified") is not True:
            return "UNKNOWN"
        return "VERIFIED_FAILURE"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "tool": self.tool,
            "message": self.message,
            "spoken_summary": self.spoken_summary or self.message,
            "data": self.data,
            "verification": self.verification,
            "diagnostics": self.diagnostics,
            "error": self.error,
            "lifecycle": list(self.lifecycle),
            "execution_time_ms": round(self.execution_time_ms, 2),
            "status": self.status or result_status(self),
            "outcome": self.compute_outcome(),
        }

    def __str__(self) -> str:
        if self.success:
            verif_str = " (Verified)" if self.verification.get("verified") else ""
            return f"[{self.tool}] [OK] {self.message}{verif_str}"
        return f"[{self.tool}] [ERROR]: {self.error or self.message}"


_SAFE_TO_RETRY_TOOLS = frozenset({
    "system_info",
    "web_search",
    "fetch_webpage",
    "read_notifications",
    "unified_connection_status",
    "study_document",
})

_UNSAFE_TO_RETRY_ACTIONS = frozenset({
    "send", "send_message", "reply", "send_file", "attach", "send_attachment",
    "call", "voice_call", "video_call", "send_dm", "schedule", "publish",
    "post", "submit", "click", "delete", "delete_file", "delete_directory",
    "remove", "move", "move_file", "write", "write_file", "append_file",
    "shutdown", "restart", "close_app", "kill_process", "terminate_process",
    "start_service", "stop_service", "restart_service", "install_app", "uninstall_app",
    "create_exam", "add_exam", "create_reminder", "schedule_reminder",
})

_IDEMPOTENCY_SEEN: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_IDEMPOTENCY_LOCK = __import__("threading").Lock()


def classify_retry_policy(tool_name: str, args: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Global retry rule: max 3 attempts w/ backoff for safe reads; max 1 attempt for unsafe mutations."""
    name = (tool_name or "").lower().strip()
    act = str((args or {}).get("action") or (args or {}).get("capability") or "").lower().strip()
    # Treat unknown verbs and mixed read/write handlers as unsafe.
    if name in _SAFE_TO_RETRY_TOOLS and act in {"", "get", "list", "read", "status", "query", "search", "fetch"}:
        return {"retry_class": "safe", "max_attempts": 3, "backoff_sec": 0.05}
    return {"retry_class": "unsafe", "max_attempts": 1, "backoff_sec": 0.0}


def _check_idempotency_key(key: Optional[str]) -> Optional[Dict[str, Any]]:
    if not key:
        return None
    now = time.time()
    with _IDEMPOTENCY_LOCK:
        # Expire entries older than 1 hour
        stale = [k for k, (ts, _) in _IDEMPOTENCY_SEEN.items() if now - ts > 3600.0]
        for k in stale:
            _IDEMPOTENCY_SEEN.pop(k, None)
        hit = _IDEMPOTENCY_SEEN.get(key)
        if hit is not None:
            return dict(hit[1])
        # Reserve before releasing the lock. A concurrent caller must not
        # pass the check while the first request is in flight.
        _IDEMPOTENCY_SEEN[key] = (now, {"outcome": "UNKNOWN"})
        return None


def _store_idempotency_key(key: Optional[str], payload: Dict[str, Any]) -> None:
    if not key:
        return
    with _IDEMPOTENCY_LOCK:
        _IDEMPOTENCY_SEEN[key] = (time.time(), dict(payload))


class Tool:
    """
    Encapsulates a callable JARVIS capability.
    """
    def __init__(
        self,
        name: str,
        description: str,
        parameters: Dict[str, Any],
        execute_func: Optional[Callable[..., Any]] = None,
        verify_func: Optional[Callable[..., Dict[str, Any]]] = None,
        risk_level: RiskLevel = RiskLevel.LOW,
        timeout: float = 30.0,
        required_permissions: Optional[List[str]] = None,
        handler: Optional[Callable[..., Any]] = None,
        category: str = "general",
    ):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.execute_func = execute_func or handler
        self.verify_func = verify_func
        self.risk_level = risk_level
        self.timeout = timeout
        self.required_permissions = required_permissions or []
        self.category = category

        # Pre-compute and cache signature + call strategy at registration time
        # to avoid expensive inspect.signature() on every execution hot-path
        self._cached_accepts_parameters: Optional[bool] = None
        self._cache_signature()

    def _cache_signature(self) -> None:
        """Pre-compute call strategy from function signature at registration time."""
        if self.execute_func is None:
            self._cached_accepts_parameters = None
            return
        try:
            fn = self.execute_func
            while hasattr(fn, "__wrapped__"):
                fn = fn.__wrapped__
            sig = inspect.signature(fn)
            self._cached_accepts_parameters = (
                "parameters" in sig.parameters or
                any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
            )
        except (ValueError, TypeError):
            # Built-in or wrapped callable without introspectable signature
            self._cached_accepts_parameters = None

    def execute(self, args: Dict[str, Any], player: Any = None, **kwargs) -> ToolResult:
        from core.smoke_isolation import active
        if active() and self.name not in {"current_time","get_current_time","reminder","web_search","get_system_time"}:
            _smoke_safe = False
            if self.name == "open_app":
                _tgt = str((args or {}).get("app_name") or (args or {}).get("target") or (args or {}).get("app") or "").strip().casefold()
                _smoke_safe = _tgt in {"notepad", "note pad", "calculator", "calc"}
            elif self.name == "windows_system_controller":
                _cap = str((args or {}).get("capability") or (args or {}).get("action") or "").strip().casefold()
                _tgt = str((args or {}).get("target") or (args or {}).get("app_name") or (args or {}).get("expected_app") or "").strip().casefold()
                _smoke_safe = _cap in {"notepad_write", "type", "type_text"} or (
                    _cap in {"open_application", "open_app", "launch_app", "close_application", "close_app"} and _tgt in {"notepad", "note pad", "calculator", "calc"}
                )
            if not _smoke_safe:
                return ToolResult(False, self.name, "Disabled in smoke mode", status="BLOCKED",verification={"verified":False})
        start_time = time.monotonic()
        logger.info("Executing tool '%s'", self.name)

        try:
            deadline = min(float(kwargs.pop('_execution_timeout', self.timeout)), float(self.timeout))
            cancel_event = kwargs.pop('_cancel_event', None)
            def invoke():
                output = invoke_tool(self.execute_func, args, player=player, **kwargs)
                if inspect.isawaitable(output):
                    async def await_output():
                        return await asyncio.wait_for(output, timeout=deadline)
                    return asyncio.run(await_output())
                return output
            raw_output = bounded_call(invoke, deadline, cancel_event)
            if isinstance(raw_output, ToolResult):
                return raw_output

            exec_time = (time.monotonic() - start_time) * 1000

            # Convert string or dict output to standard format
            from core.speech_formatter import format_speech_summary, sanitize_speech_text
            spoken = format_speech_summary(raw_output, tool_name=self.name)
            if isinstance(raw_output, dict) and "message" in raw_output:
                msg = str(raw_output["message"])
                # Prevent raw dictionary dumps inside message
                if msg.strip().startswith("{") and msg.strip().endswith("}"):
                    msg = spoken
            elif isinstance(raw_output, dict):
                msg = spoken
            elif raw_output is not None:
                msg = sanitize_speech_text(str(raw_output))
            else:
                msg = "Tool returned no completion evidence."

            data = raw_output if isinstance(raw_output, dict) else {"output": raw_output}

            # 2. Run post-execution verification if defined
            # Never default 'verified' to 'success' when explicit proof is absent.
            verif_res = {"verified": raw_output.get("verified") is True} if isinstance(raw_output, dict) else {"verified": False}
            if self.verify_func:
                try:
                    verif_res = bounded_call(lambda: self.verify_func(args=args, output=raw_output), max(0, deadline - (time.monotonic() - start_time)), cancel_event)
                    if not isinstance(verif_res, dict):
                        verif_res = {"verified": False, "reason": "Malformed verification result"}
                except ExecutionStopped:
                    raise
                except Exception as ve:
                    verif_res = {"verified": False, "reason": f"Verification function error: {ve}"}

            if isinstance(raw_output, dict) and "success" in raw_output:
                success = raw_output["success"] is True and (not self.verify_func or verif_res.get("verified") is True)
            else:
                str_ok = False
                if isinstance(raw_output, str) and raw_output.strip():
                    low_str = raw_output.strip().casefold()
                    str_err = (
                        low_str.startswith((
                            "unknown action", "file not found", "directory not found",
                            "error:", "failed", "cannot ", "permission denied", "invalid ",
                            "file controller error:",
                        ))
                        or "does not exist" in low_str
                        or "access denied" in low_str
                        or "path is outside jarvis allowed" in low_str
                    )
                    str_ok = not str_err
                success = verif_res.get("verified") is True or (not self.verify_func and str_ok)
            status = result_status({"success": success, "verification": verif_res, "status": raw_output.get("status", "") if isinstance(raw_output, dict) else ""})
            if raw_output is None or not isinstance(raw_output, (dict, str)):
                status, success = "UNKNOWN", False
            elif isinstance(raw_output, dict) and not isinstance(raw_output.get('success'), bool) and raw_output.get('verified') is not True:
                status, success = "UNKNOWN", False
            if status in {"FAILED", "TIMED_OUT", "CANCELLED", "BLOCKED", "PARTIALLY_COMPLETED"}:
                success = False

            if not success:
                logger.warning("Tool '%s' did not complete", self.name)

            return ToolResult(
                success=success,
                tool=self.name,
                message=msg if success or not verif_res.get("reason") else f"{msg} Verification: {verif_res['reason']}",
                data=data,
                verification=verif_res,
                error=None if success else (verif_res.get("reason") or msg),
                execution_time_ms=(time.monotonic() - start_time) * 1000,
                status=status,
                spoken_summary=spoken,
                diagnostics={"raw_status": status, "verif_reason": verif_res.get("reason")},
            )

        except asyncio.CancelledError:
            return ToolResult(False, self.name, "Handler cancelled.", verification={"verified": False},
                              error="CANCELLED", status="CANCELLED")
        except (ExecutionStopped, TimeoutError) as e:
            status = getattr(e, 'status', 'TIMED_OUT')
            continuing = getattr(e, 'may_continue', False)
            if self.name == "whatsapp":
                try:
                    from actions.windows_whatsapp_desktop_executor import (
                        current_call_stage,
                        find_running_whatsapp,
                    )
                    stage = current_call_stage() or "unknown_step"
                    hwnd_open = bool(find_running_whatsapp())
                except Exception:
                    stage = "unknown_step"
                    hwnd_open = False
                wa_msg = (
                    f"WhatsApp call timed out during step '{stage}' (window_open={hwnd_open}). Check WhatsApp before trying again."
                    if continuing
                    else f"WhatsApp step '{stage}' failed ({status})."
                )
                return ToolResult(
                    False,
                    self.name,
                    wa_msg,
                    data={"execution_may_continue": continuing, "timed_out_step": stage, "window_open": hwnd_open},
                    verification={"verified": False, "timed_out_step": stage},
                    error=status,
                    execution_time_ms=(time.monotonic() - start_time) * 1000,
                    status=status,
                )
            return ToolResult(False, self.name, 'Unknown — a handler is still active. Check the result before trying again.' if continuing else 'Verified failure — '+status,
                              data={'execution_may_continue': continuing}, verification={'verified': False},
                              error=status, execution_time_ms=(time.monotonic()-start_time)*1000, status=status)
        except Exception as e:
            exec_time = (time.monotonic() - start_time) * 1000
            err_msg = f"Tool '{self.name}' failed with exception: {e}"
            logger.error("Tool '%s' raised %s", self.name, type(e).__name__)
            return ToolResult(
                success=False,
                tool=self.name,
                message=f"Failed to execute {self.name}: {e}",
                data={},
                verification={"verified": False, "reason": str(e)},
                error=str(e),
                execution_time_ms=exec_time,
            )


class ToolRegistry:
    """
    Central Tool Registry managing registration, validation, security checks, and execution.
    """
    def __init__(self, security_manager: Optional[SecurityManager] = None):
        self._tools: Dict[str, Tool] = {}
        self.security_manager = security_manager or default_security_manager
        # Cache for pre-computed required parameter lists per tool
        self._required_cache: Dict[str, List[str]] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool
        # Invalidate cached required params on re-registration
        self._required_cache.pop(tool.name, None)
        logger.info(f"Registered tool: {tool.name} (Risk: {tool.risk_level.value})")

    def _ensure_initialized(self) -> None:
        if not self._tools:
            try:
                from core.register_tools import initialize_all_tools
                initialize_all_tools()
            except Exception as e:
                logger.warning(f"Lazy initialize_all_tools failed: {e}")

    def get_tool(self, name: str) -> Optional[Tool]:
        if not self._tools:
            self._ensure_initialized()
        return self._tools.get(name)

    def has_tool(self, name: str) -> bool:
        if not self._tools:
            self._ensure_initialized()
        return name in self._tools

    def list_tools(self, *, include_lifecycle: bool = False) -> List[str]:
        if not self._tools:
            self._ensure_initialized()
        if include_lifecycle:
            return list(self._tools.keys())
        return [name for name, tool in self._tools.items() if getattr(tool, "category", "general") != "lifecycle"]

    def list_tool_names(self, *, include_lifecycle: bool = False) -> List[str]:
        """Explicit alias — returns tool name strings."""
        if include_lifecycle:
            return list(self._tools.keys())
        return [name for name, tool in self._tools.items() if getattr(tool, "category", "general") != "lifecycle"]

    def validate_parameters(self, tool: Tool, args: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        # Use cached required-params list to avoid repeated dict traversal
        if tool.name in self._required_cache:
            required = self._required_cache[tool.name]
        else:
            required = list(tool.parameters.get("required", [])) if isinstance(tool.parameters.get("required"), list) else []
            for p_name, p_spec in tool.parameters.items():
                if isinstance(p_spec, dict) and p_spec.get("required") is True:
                    if p_name not in required:
                        required.append(p_name)
            self._required_cache[tool.name] = required

        # Fast-path: skip validation when no parameters are required
        if not required:
            return True, None

        for req in required:
            if req not in args or args[req] is None or str(args[req]).strip() == "":
                return False, f"Missing required parameter '{req}' for tool '{tool.name}'."
        return True, None

    def execute_tool(self, name: str, args: Any, player: Any = None, **kwargs) -> ToolResult:
        from core.receipts_ledger import get_receipts_ledger, ToolExecutionState
        from core.trace_context import get_trace_id
        ledger = get_receipts_ledger()
        clean_args = args if isinstance(args, dict) else {"query": str(args)}
        trace_id = kwargs.pop("trace_id", None) or get_trace_id()
        idem_key = kwargs.pop("idempotency_key", None) or (clean_args.get("idempotency_key") if isinstance(clean_args, dict) else None)
        if isinstance(clean_args, dict) and "idempotency_key" in clean_args:
            clean_args = {k: v for k, v in clean_args.items() if k != "idempotency_key"}

        # 0. Explicit idempotency key deduplication guard
        if idem_key:
            from core.user_storage import profile_root
            from hashlib import sha256
            idem_key = sha256(repr((str(profile_root()), name, str(idem_key))).encode()).hexdigest()
            prior = _check_idempotency_key(idem_key)
            if prior is not None:
                return ToolResult(
                    success=False,
                    tool=name,
                    message=f"Duplicate idempotent request '{idem_key}' suppressed (already handled as {prior.get('outcome')}).",
                    data={"duplicate_suppressed": True, "idempotency_key": str(idem_key), "prior_op_id": prior.get("op_id")},
                    error="IDEMPOTENT_REPLAY_BLOCKED",
                    status="BLOCKED",
                    outcome="VERIFIED_FAILURE",
                    diagnostics={"trace_id": trace_id, "idempotency_key": str(idem_key)},
                )

        # 1. Consequential deduplication guard
        dup = ledger.check_duplicate_action(name, clean_args)
        if dup and not kwargs.get("allow_duplicate", False) and not kwargs.get("confirmed", False):
            logger.warning("Duplicate consequential action '%s' suppressed (recent %s: %s)", name, dup.op_id, dup.status)
            return ToolResult(
                success=False,
                tool=name,
                message=f"Duplicate consequential action '{name}' suppressed (recent operation {dup.op_id} was {dup.status}).",
                data={"op_id": dup.op_id, "duplicate_suppressed": True},
                error="DUPLICATE_ACTION_SUPPRESSED",
                status="BLOCKED",
                outcome="VERIFIED_FAILURE",
                diagnostics={"trace_id": trace_id},
            )

        policy = classify_retry_policy(name, clean_args)
        stages = [ToolExecutionState.REQUESTED]
        receipt = ledger.create_receipt(name, clean_args)

        cat_lock = ledger._get_category_lock(name)
        result: Optional[ToolResult] = None
        attempts_used = 0
        with cat_lock:
            for attempt in range(1, policy["max_attempts"] + 1):
                attempts_used = attempt
                result = self._dispatch(name, clean_args, player, stages, receipt_id=receipt.op_id, ledger=ledger, **kwargs)
                st_now = result_status(result)
                # Only retry safe read-only tools on transient timeout/IO failure
                if policy["retry_class"] != "safe" or result.success or st_now in {"CANCELLED", "BLOCKED", "SUCCESS"}:
                    break
                if attempt < policy["max_attempts"] and policy["backoff_sec"] > 0:
                    time.sleep(policy["backoff_sec"] * attempt)

        assert result is not None
        status = result_status(result)
        if result.data.get("execution_may_continue") or status in {"UNKNOWN", "PARTIALLY_COMPLETED", "TIMED_OUT"}:
            terminal = ToolExecutionState.UNKNOWN
        elif status == "SUCCESS":
            terminal = ToolExecutionState.SUCCEEDED if result.verification.get("verified") is True else ToolExecutionState.UNKNOWN
        else:
            terminal = ToolExecutionState.CANCELLED if status == "CANCELLED" else ToolExecutionState.FAILED

        result.lifecycle = [*stages, terminal]
        result.data["op_id"] = receipt.op_id
        result.diagnostics = dict(result.diagnostics or {})
        result.diagnostics.update({
            "trace_id": trace_id,
            "retry_class": policy["retry_class"],
            "attempts": attempts_used,
            "max_attempts": policy["max_attempts"],
        })
        result.outcome = result.compute_outcome()
        # Retry safety is broader than mutation. Read-only responses may be
        # useful even when there is no external action to confirm.
        verb = str(clean_args.get("action") or clean_args.get("capability") or "").strip().lower()
        mutation = (name in {"open_app", "run_script", "create_script", "dev_agent"}
                    or verb in _UNSAFE_TO_RETRY_ACTIONS
                    or verb in {"create", "edit", "add", "update", "save", "create_note",
                                "save_note", "update_note", "delete_note", "type", "paste",
                                "publish", "share", "follow", "like", "comment", "schedule_message"})
        if mutation and result.outcome == "UNKNOWN" and result.success:
            if status == "SUCCESS":
                result.status = status = "UNKNOWN"
            result.success = False
            result.message = result.spoken_summary = (
                "I could not verify the result. Check the target before trying again."
            )
            result.error = "UNVERIFIED_ACTION"
            if isinstance(result.data, dict):
                result.data = {**result.data, "success": False, "status": "UNKNOWN",
                               "message": result.message, "spoken_summary": result.message}
        if idem_key:
            _store_idempotency_key(str(idem_key), {"op_id": receipt.op_id, "outcome": result.outcome, "status": status})
        ledger.update_status(
            receipt.op_id,
            terminal,
            outcome=result.message,
            error=result.error,
            verified=result.verification.get("verified", False)
        )
        return result

    def _dispatch(self, name, args, player, stages, **kwargs):
        receipt_id = kwargs.pop("receipt_id", None)
        ledger = kwargs.pop("ledger", None)
        tool = self.get_tool(name)
        if not tool:
            return ToolResult(
                success=False,
                tool=name,
                message=f"Tool '{name}' is not registered in ToolRegistry.",
                error=f"Unregistered tool: '{name}'"
            )

        # Normalize args if string or non-dict was passed
        if isinstance(args, str):
            if name in ["open_app", "open_application"]:
                args = {"app_name": args.strip(" '\"`.,")}
            elif name == "web_search":
                args = {"query": args}
            elif name == "fetch_webpage":
                args = {"url": args}
            else:
                args = {"query": args}
        elif not isinstance(args, dict):
            args = {}
        else:
            args = dict(args)

        # Tool-specific parameter alias resolution (e.g. target/app/name -> app_name for open_app)
        if name in ["open_app", "open_application"]:
            if "app_name" not in args or not str(args.get("app_name", "")).strip():
                for alias in ["target", "app", "name", "application", "query"]:
                    if alias in args and args[alias]:
                        args["app_name"] = str(args[alias]).strip(" '\"`.,")
                        break
            if "app_name" in args and isinstance(args["app_name"], str):
                args["app_name"] = args["app_name"].strip(" '\"`.,")

        # Normalize existing WhatsApp aliases before required-field validation.
        if name == 'whatsapp':
            act = str(args.get('action', '')).lower().strip()
            q_raw = args.get('query') or args.get('text_prompt') or ''
            if not act and q_raw:
                low_q = q_raw.lower()
                if re.search(r'\bvideo\s+call\b', low_q) or 'वीडियो' in low_q:
                    act = 'video_call'
                elif re.search(r'\bcall\b', low_q) or 'कॉल' in low_q:
                    act = 'voice_call'
                elif any(k in low_q for k in ('send', 'message', 'msg', 'bhej', 'bol', 'reply')):
                    act = 'send_message'
                args['action'] = act
            if act in {'voice_call', 'video_call', 'call', 'send', 'send_message', 'reply', 'send_file', 'attach', 'send_attachment'}:
                args['contact'] = args.get('contact') or args.get('recipient') or args.get('receiver') or ''
                if not args['contact']:
                    from actions.whatsapp_automation import parse_whatsapp_command
                    parsed = parse_whatsapp_command(q_raw)
                    args['contact'] = parsed.get('contact', '')
                    if act in {'send', 'send_message', 'reply'} and not (args.get('message') or args.get('message_text')):
                        args['message'] = parsed.get('message', '')
                if not args['contact']:
                    return ToolResult(False, name, 'Kis contact ko WhatsApp message/call karna hai? Exact naam batao.',
                                      data={'requires_clarification': True, 'status': 'CONTACT_REQUIRED'}, status='CONTACT_REQUIRED')
        elif name in {'whatsapp_voice_call', 'whatsapp_video_call', 'whatsapp_send_message'}:
            args['contact']=args.get('contact') or args.get('recipient') or args.get('receiver') or ''
            if not args['contact']:
                from actions.whatsapp_automation import parse_whatsapp_command
                parsed=parse_whatsapp_command(args.get('query') or args.get('text_prompt') or '')
                args['contact']=parsed.get('contact','')
                if name=='whatsapp_send_message' and not args.get('message'):
                    args['message']=parsed.get('message','')
            if not args['contact']:
                return ToolResult(False,name,'Kis contact ko WhatsApp message/call karna hai? Exact naam batao.',
                                  data={'requires_clarification':True,'status':'CONTACT_REQUIRED'},status='CONTACT_REQUIRED')

        # Parameter validation
        valid, val_err = self.validate_parameters(tool, args)
        if not valid:
            return ToolResult(
                success=False,
                tool=name,
                message=val_err or "Parameter validation failed.",
                error=val_err
            )

        stages.append("VALIDATED")
        if ledger and receipt_id:
            ledger.update_status(receipt_id, "VALIDATED")
        # Security check
        if tool.required_permissions:
            from agent.awareness.permissions import permission_manager
            if any(not permission_manager.is_granted(permission) for permission in tool.required_permissions):
                return ToolResult(False, name, "Required permission is not granted.",
                                  error="PERMISSION_DENIED", status="BLOCKED")
        authorized, sec_err = self.security_manager.validate_and_authorize(
            name,
            args,
            player=player,
            risk_level=tool.risk_level,
        )
        if not authorized:
            return ToolResult(
                success=False,
                tool=name,
                message=sec_err or "Security authorization denied.",
                error=sec_err,
                status="BLOCKED"
            )

        # This exact message has just passed the real security confirmation gate.
        if name == 'social_chat' and str(args.get('action', '')).lower() in {'send', 'send_message', 'reply'} and str(args.get('platform', 'whatsapp')).lower() in {'whatsapp', 'wa'}:
            args['force_send'] = True
        if name == 'whatsapp' and str(args.get('action', '')).lower() in {'send', 'send_message', 'reply', 'send_file', 'attach', 'send_attachment'}:
            args['force_send'] = True

        stages.extend(("AUTHORIZED", "RUNNING"))
        if ledger and receipt_id:
            ledger.update_status(receipt_id, "AUTHORIZED")
            ledger.update_status(receipt_id, "RUNNING")
        return tool.execute(args=args, player=player, **kwargs)


# Global singleton instance
default_tool_registry = ToolRegistry()
