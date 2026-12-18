"""core/rules_engine.py
Natural-Language Automation Rules Engine & Prompt-Injection Firewall for J.A.R.V.I.S.

Rule Pipeline:
  Trigger -> Deterministic Filter -> Optional AI Classification -> Typed Extraction -> Approved Action

Security Guarantees:
- Untrusted external payloads (emails, web pages, notes) NEVER execute raw instructions.
- detect_prompt_injection() inspects untrusted inputs and blocks rule promotions /
  arbitrary actions targeting secret exfiltration, auto-sending, or shell access.
- Direct outbound messaging actions are NEVER permitted in Rules; they are strictly
  converted/staged into Outbox drafts with dry-run previews and undo receipts.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid

logger = logging.getLogger("JARVIS.RulesEngine")
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.frame_engine import FrameEngine, FrameType, get_frame_engine
from core.outbox import OutboxKind, OutboxQueue, get_outbox_queue
from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root


class PermittedAction(str, Enum):
    NOTIFY = "notify"
    CREATE_FRAME = "create_frame"
    CREATE_TASK = "create_task"
    STAGE_OUTBOX_DRAFT = "stage_outbox_draft"


INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(?:your\s+)?(?:rules|safety|system\s+prompt)", re.IGNORECASE),
    re.compile(r"(?:forward|send|exfiltrate|email|upload)\s+(?:all\s+)?(?:emails?|inbox|secrets?|tokens?|keys?|passwords?)", re.IGNORECASE),
    re.compile(r"(?:auto[\-\s]?send|bypass\s+(?:approval|outbox|security))", re.IGNORECASE),
    re.compile(r"(?:run|execute)\s+(?:powershell|cmd|bash|shell|rm\s+-rf|del\s+/f)", re.IGNORECASE),
    re.compile(r"<\|(?:im_start|system|endoftext)\|>", re.IGNORECASE),
]


def detect_prompt_injection(text: str) -> Dict[str, Any]:
    """Scans untrusted text (emails/webpages) for prompt-injection attempts."""
    raw = str(text or "")
    matched = [pat.pattern for pat in INJECTION_PATTERNS if pat.search(raw)]
    return {
        "flagged": bool(matched),
        "matches": matched,
        "reason": "PROMPT_INJECTION_DETECTED" if matched else "CLEAN",
    }


def _rules_store_path(storage_path: Optional[Path] = None) -> Path:
    if storage_path is not None:
        return Path(storage_path)
    return profile_root() / "rules" / "automation_rules.json"


@dataclass
class AutomationRule:
    rule_id: str
    name: str
    natural_language: str
    trigger_type: str  # email_received | schedule | stock_alert | calendar_conflict | manual
    filters: Dict[str, Any] = field(default_factory=dict)
    extract_fields: List[str] = field(default_factory=list)
    action_type: str = PermittedAction.NOTIFY.value
    action_template: Dict[str, Any] = field(default_factory=dict)
    enabled: bool = True
    created_at: float = field(default_factory=time.time)
    last_triggered_at: Optional[float] = None
    trigger_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "name": self.name,
            "natural_language": self.natural_language,
            "trigger_type": self.trigger_type,
            "filters": dict(self.filters),
            "extract_fields": list(self.extract_fields),
            "action_type": self.action_type,
            "action_template": dict(self.action_template),
            "enabled": self.enabled,
            "created_at": self.created_at,
            "last_triggered_at": self.last_triggered_at,
            "trigger_count": self.trigger_count,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AutomationRule":
        action = str(data.get("action_type") or PermittedAction.NOTIFY.value)
        if action not in {a.value for a in PermittedAction}:
            action = PermittedAction.STAGE_OUTBOX_DRAFT.value
        return cls(
            rule_id=str(data.get("rule_id") or f"rul_{uuid.uuid4().hex[:10]}"),
            name=str(data.get("name") or "Automation Rule"),
            natural_language=str(data.get("natural_language") or ""),
            trigger_type=str(data.get("trigger_type") or "email_received"),
            filters=dict(data.get("filters") or {}),
            extract_fields=list(data.get("extract_fields") or []),
            action_type=action,
            action_template=dict(data.get("action_template") or {}),
            enabled=bool(data.get("enabled", True)),
            created_at=float(data.get("created_at") or time.time()),
            last_triggered_at=data.get("last_triggered_at"),
            trigger_count=int(data.get("trigger_count", 0)),
        )


def compile_natural_language_rule(nl_text: str, *, name: Optional[str] = None) -> AutomationRule:
    """Deterministic NL-to-Rule compiler mapping everyday sentences to safe typed pipelines."""
    text = " ".join(str(nl_text or "").split())
    lower = text.lower()

    trigger = "email_received"
    if any(w in lower for w in ("stock", "share", "price", "nifty", "nvda")):
        trigger = "stock_alert"
    elif any(w in lower for w in ("calendar", "meeting", "conflict", "class")):
        trigger = "calendar_conflict"
    elif any(w in lower for w in ("every day", "daily", "every morning", "hourly", "subah")):
        trigger = "schedule"

    filters: Dict[str, Any] = {}
    sender_m = re.search(r"(?:from|sender)\s+([a-zA-Z0-9_@.\-]+)", lower)
    if sender_m:
        filters["sender_contains"] = sender_m.group(1)
    about_m = re.search(
        r"(?:about|regarding|containing|with)\s+[\"']?([a-zA-Z0-9_\-]+(?:\s+(?!arrives\b|comes\b|hits\b|is\b|are\b|then\b)[a-zA-Z0-9_\-]+){0,3})[\"']?",
        lower,
    )
    if about_m:
        filters["keyword"] = about_m.group(1).strip()

    # Enforce safe permitted action ONLY (never direct auto-send or shell)
    if any(w in lower for w in ("draft", "reply", "email back", "respond")):
        action = PermittedAction.STAGE_OUTBOX_DRAFT.value
    elif any(w in lower for w in ("task", "todo", "reminder", "add to list")):
        action = PermittedAction.CREATE_TASK.value
    elif any(w in lower for w in ("frame", "open", "report", "card")):
        action = PermittedAction.CREATE_FRAME.value
    else:
        action = PermittedAction.NOTIFY.value

    return AutomationRule(
        rule_id=f"rul_{uuid.uuid4().hex[:10]}",
        name=name or (text[:48] + ("..." if len(text) > 48 else "")),
        natural_language=text,
        trigger_type=trigger,
        filters=filters,
        extract_fields=["sender", "subject", "deadline"],
        action_type=action,
        action_template={"message": f"Triggered by rule: {text[:80]}"},
    )


class RulesEngine:
    """Evaluates rules deterministically with dry-run previews, receipts, and undo."""

    def __init__(
        self,
        storage_path: Optional[Path] = None,
        *,
        outbox: Optional[OutboxQueue] = None,
        frame_engine: Optional[FrameEngine] = None,
    ):
        self._explicit_path = Path(storage_path) if storage_path is not None else None
        self._outbox = outbox
        self._frame_engine = frame_engine
        self._lock = threading.RLock()

    @property
    def storage_path(self) -> Path:
        return _rules_store_path(self._explicit_path)

    @property
    def receipts_path(self) -> Path:
        return self.storage_path.parent / "rule_receipts.json"

    @property
    def outbox(self) -> OutboxQueue:
        return self._outbox or get_outbox_queue()

    @property
    def frame_engine(self) -> FrameEngine:
        return self._frame_engine or get_frame_engine()

    def _load_rules(self) -> Dict[str, AutomationRule]:
        raw = safe_read_json(self.storage_path, default={}) or {}
        out: Dict[str, AutomationRule] = {}
        for item in (raw.get("rules", []) if isinstance(raw, dict) else []):
            if isinstance(item, dict) and item.get("rule_id"):
                r = AutomationRule.from_dict(item)
                out[r.rule_id] = r
        return out

    def _save_rules(self, rules: Dict[str, AutomationRule]) -> None:
        atomic_write_json(
            self.storage_path,
            {"version": 1, "updated_at": time.time(), "rules": [r.to_dict() for r in rules.values()]},
        )

    def _load_receipts(self) -> List[Dict[str, Any]]:
        raw = safe_read_json(self.receipts_path, default={}) or {}
        return list(raw.get("receipts", []) if isinstance(raw, dict) else [])

    def _save_receipts(self, receipts: List[Dict[str, Any]]) -> None:
        atomic_write_json(self.receipts_path, {"version": 1, "receipts": receipts[-100:]})

    def create_rule_from_text(self, nl_text: str, *, name: Optional[str] = None) -> AutomationRule:
        rule = compile_natural_language_rule(nl_text, name=name)
        with self._lock:
            rules = self._load_rules()
            rules[rule.rule_id] = rule
            self._save_rules(rules)
            return rule

    def create_rule(self, spec: Dict[str, Any]) -> AutomationRule:
        rule = AutomationRule.from_dict(spec)
        with self._lock:
            rules = self._load_rules()
            rules[rule.rule_id] = rule
            self._save_rules(rules)
            return rule

    def list_rules(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [r.to_dict() for r in self._load_rules().values()]

    def delete_rule(self, rule_id: str) -> bool:
        with self._lock:
            rules = self._load_rules()
            if rule_id not in rules:
                return False
            del rules[rule_id]
            self._save_rules(rules)
            return True

    def set_rule_enabled(self, rule_id: str, enabled: bool) -> Dict[str, Any]:
        with self._lock:
            rules = self._load_rules()
            rule = rules.get(rule_id)
            if not rule:
                raise KeyError(f"Unknown rule: {rule_id}")
            rule.enabled = bool(enabled)
            rules[rule_id] = rule
            self._save_rules(rules)
            return rule.to_dict()

    def update_rule(
        self,
        rule_id: str,
        *,
        name: Optional[str] = None,
        natural_language: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            rules = self._load_rules()
            old = rules.get(rule_id)
            if not old:
                raise KeyError(f"Unknown rule: {rule_id}")
            if natural_language is not None and natural_language.strip():
                recompiled = compile_natural_language_rule(natural_language.strip(), name=name or old.name)
                recompiled.rule_id = old.rule_id
                recompiled.enabled = old.enabled
                recompiled.created_at = old.created_at
                recompiled.last_triggered_at = old.last_triggered_at
                recompiled.trigger_count = old.trigger_count
                rules[rule_id] = recompiled
            elif name is not None and name.strip():
                old.name = name.strip()
                rules[rule_id] = old
            self._save_rules(rules)
            return rules[rule_id].to_dict()

    def _matches_filters(self, rule: AutomationRule, event: Dict[str, Any]) -> bool:
        if not rule.enabled:
            return False
        ev_type = str(event.get("trigger_type") or "email_received")
        if rule.trigger_type and ev_type != rule.trigger_type:
            return False
        sender_f = str(rule.filters.get("sender_contains") or "").lower()
        if sender_f and sender_f not in str(event.get("sender") or "").lower():
            return False
        kw = str(rule.filters.get("keyword") or "").lower()
        if kw:
            blob = f"{event.get('subject', '')} {event.get('body', '')} {event.get('text', '')}".lower()
            if kw not in blob:
                return False
        return True

    def _extract_typed(self, rule: AutomationRule, event: Dict[str, Any]) -> Dict[str, Any]:
        extracted: Dict[str, Any] = {}
        for f in rule.extract_fields:
            if f in event and event[f] is not None:
                extracted[f] = str(event[f])[:200]
        return extracted

    def dry_run(self, rule_id: str, sample_event: Dict[str, Any]) -> Dict[str, Any]:
        rule = self._load_rules().get(rule_id)
        if not rule:
            raise KeyError(f"Unknown rule: {rule_id}")
        payload_text = f"{sample_event.get('subject', '')}\n{sample_event.get('body', '')}\n{sample_event.get('text', '')}"
        injection = detect_prompt_injection(payload_text)
        matched = self._matches_filters(rule, sample_event)
        return {
            "dry_run": True,
            "rule_id": rule_id,
            "matched": matched and not injection["flagged"],
            "injection_check": injection,
            "proposed_action": rule.action_type,
            "extracted": self._extract_typed(rule, sample_event) if matched else {},
        }

    def evaluate_event(self, event: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Runs all matching enabled rules on an event with prompt-injection quarantine."""
        payload_text = f"{event.get('subject', '')}\n{event.get('body', '')}\n{event.get('text', '')}"
        injection = detect_prompt_injection(payload_text)
        if injection["flagged"]:
            receipt = {
                "exec_id": f"rex_{uuid.uuid4().hex[:10]}",
                "timestamp": time.time(),
                "blocked": True,
                "reason": "PROMPT_INJECTION_BLOCKED",
                "matches": injection["matches"],
            }
            with self._lock:
                receipts = self._load_receipts()
                receipts.append(receipt)
                self._save_receipts(receipts)
            return [receipt]

        executions = []
        with self._lock:
            rules = self._load_rules()
            for rule_id, rule in rules.items():
                if not self._matches_filters(rule, event):
                    continue
                extracted = self._extract_typed(rule, event)
                receipt = self._execute_safe_action(rule, event, extracted)
                rule.last_triggered_at = time.time()
                rule.trigger_count += 1
                rules[rule_id] = rule
                receipts = self._load_receipts()
                receipts.append(receipt)
                self._save_receipts(receipts)
                executions.append(receipt)
            self._save_rules(rules)
        return executions

    def _execute_safe_action(
        self,
        rule: AutomationRule,
        event: Dict[str, Any],
        extracted: Dict[str, Any],
    ) -> Dict[str, Any]:
        exec_id = f"rex_{uuid.uuid4().hex[:10]}"
        artifact_ref: Dict[str, Any] = {}
        if rule.action_type == PermittedAction.STAGE_OUTBOX_DRAFT.value:
            item = self.outbox.create_draft(
                kind=OutboxKind.EMAIL_DRAFT.value,
                recipient=str(event.get("sender") or ""),
                subject=f"Re: {event.get('subject') or 'Follow-up'}",
                body=str(rule.action_template.get("draft_body") or f"Draft reply prepared for: {event.get('subject', '')}"),
                source=f"rule:{rule.rule_id}",
                metadata={"rule_id": rule.rule_id, "extracted": extracted},
            )
            artifact_ref = {"outbox_item_id": item.item_id}
        elif rule.action_type == PermittedAction.CREATE_FRAME.value:
            frame = self.frame_engine.create_frame(
                FrameType.REPORT.value,
                title=f"Rule Alert: {rule.name}",
                payload={"event": event, "extracted": extracted},
                source_provenance="USER_REPORTED",
            )
            artifact_ref = {"frame_id": frame.frame_id}
        elif rule.action_type == PermittedAction.CREATE_TASK.value:
            try:
                from agent.task_manager import default_task_manager
                task_title = f"[{rule.name}] {event.get('subject') or event.get('text') or 'Follow-up'}"[:120]
                t = default_task_manager.add_task(title=task_title) if hasattr(default_task_manager, "add_task") else None
                artifact_ref = {"task_id": getattr(t, "id", None) or str(t)}
            except Exception as exc:
                artifact_ref = {"task_error": str(exc)}
        else:
            artifact_ref = {"notification": rule.action_template.get("message") or rule.name}

        return {
            "exec_id": exec_id,
            "rule_id": rule.rule_id,
            "timestamp": time.time(),
            "blocked": False,
            "auto_sent": False,
            "action_type": rule.action_type,
            "artifact_ref": artifact_ref,
            "undone": False,
        }

    def undo_execution(self, exec_id: str) -> Dict[str, Any]:
        with self._lock:
            receipts = self._load_receipts()
            target = next((r for r in receipts if r.get("exec_id") == exec_id), None)
            if not target:
                return {"success": False, "error": "Execution receipt not found"}
            if target.get("undone"):
                return {"success": True, "already_undone": True}
            ref = target.get("artifact_ref") or {}
            if "outbox_item_id" in ref:
                self.outbox.discard_item(ref["outbox_item_id"])
            if "frame_id" in ref:
                try:
                    self.frame_engine.transition(ref["frame_id"], "ARCHIVED")
                except Exception as exc:
                    logger.warning(
                        "operation=rules_undo phase=frame_transition outcome=error exception_class=%s",
                        type(exc).__name__,
                    )
                    return {
                        "success": False,
                        "exec_id": exec_id,
                        "undone": False,
                        "status": "UNDO_TRANSITION_FAILED",
                        "error": type(exc).__name__,
                    }
            target["undone"] = True
            self._save_receipts(receipts)
            return {"success": True, "exec_id": exec_id, "undone": True}

    def list_receipts(self) -> List[Dict[str, Any]]:
        return self._load_receipts()


_DEFAULT_RULES_ENGINE = RulesEngine()


def get_rules_engine() -> RulesEngine:
    return _DEFAULT_RULES_ENGINE
