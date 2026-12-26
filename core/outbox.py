"""core/outbox.py
Centralized Outbox & Approval Centre for J.A.R.V.I.S.

Safety boundary:
- AI turns, Standing Agents, Rules Engine, Reply Studio, and MCP tools may ONLY
  create drafts / proposals in the Outbox. They can NEVER send mail, external
  messages, calendar invites, or share files directly.
- Every item gets an expiring, single-use, content-bound SHA-256 approval token.
- Any modification to recipient, subject, body, or metadata invalidates prior
  approvals and requires a fresh explicit human confirmation.
- Supports a configurable undo hold window (default 5 seconds) before final
  dispatch when triggered interactively from the Productivity Workspace.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root

logger = logging.getLogger("JARVIS.Outbox")


class OutboxKind(str, Enum):
    EMAIL_DRAFT = "email_draft"
    EMAIL_REPLY = "email_reply"
    EXTERNAL_MESSAGE = "external_message"
    CALENDAR_INVITE = "calendar_invite"
    CALENDAR_UPDATE = "calendar_update"
    FILE_SHARE = "file_share"
    DESTRUCTIVE_ACTION = "destructive_action"


class OutboxStatus(str, Enum):
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED_HOLD = "APPROVED_HOLD"
    EXECUTING = "EXECUTING"
    SENT = "SENT"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    FAILED = "FAILED"
    DISCARDED = "DISCARDED"


DEFAULT_APPROVAL_TTL_SEC = 900.0  # 15 minutes
DEFAULT_UNDO_HOLD_SEC = 5.0


def compute_content_hash(
    *,
    kind: str,
    recipient: str,
    subject: str,
    body: str,
    metadata: Optional[Dict[str, Any]] = None,
) -> str:
    """Deterministic SHA-256 digest binding an approval to exact draft payload."""
    canonical = json.dumps(
        {
            "kind": str(kind or ""),
            "recipient": str(recipient or ""),
            "subject": str(subject or ""),
            "body": str(body or ""),
            "metadata": metadata or {},
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class OutboxItem:
    item_id: str
    kind: str
    recipient: str
    subject: str
    body: str
    source: str = "assistant"
    status: str = OutboxStatus.PENDING_APPROVAL.value
    metadata: Dict[str, Any] = field(default_factory=dict)
    content_hash: str = ""
    approval_token: str = ""
    token_used: bool = False
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    expires_at: float = 0.0
    undo_deadline: float = 0.0
    executed_at: Optional[float] = None
    error: Optional[str] = None
    receipt: Optional[Dict[str, Any]] = None

    def is_expired(self, now: Optional[float] = None) -> bool:
        t = time.time() if now is None else now
        return bool(self.expires_at and t > self.expires_at)

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "item_id": self.item_id,
            "kind": self.kind,
            "recipient": self.recipient,
            "subject": self.subject,
            "body": self.body,
            "source": self.source,
            "status": self.status,
            "metadata": dict(self.metadata),
            "content_hash": self.content_hash,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "expires_at": self.expires_at,
            "undo_deadline": self.undo_deadline,
            "executed_at": self.executed_at,
            "error": self.error,
            "receipt": dict(self.receipt) if self.receipt else None,
        }

    def to_storage_dict(self) -> Dict[str, Any]:
        data = self.to_public_dict()
        data["approval_token"] = self.approval_token
        data["token_used"] = self.token_used
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OutboxItem":
        return cls(
            item_id=str(data.get("item_id", "")),
            kind=str(data.get("kind", OutboxKind.EMAIL_DRAFT.value)),
            recipient=str(data.get("recipient", "")),
            subject=str(data.get("subject", "")),
            body=str(data.get("body", "")),
            source=str(data.get("source", "assistant")),
            status=str(data.get("status", OutboxStatus.PENDING_APPROVAL.value)),
            metadata=dict(data.get("metadata") or {}),
            content_hash=str(data.get("content_hash", "")),
            approval_token=str(data.get("approval_token", "")),
            token_used=bool(data.get("token_used", False)),
            created_at=float(data.get("created_at") or time.time()),
            updated_at=float(data.get("updated_at") or time.time()),
            expires_at=float(data.get("expires_at") or 0.0),
            undo_deadline=float(data.get("undo_deadline") or 0.0),
            executed_at=data.get("executed_at"),
            error=data.get("error"),
            receipt=data.get("receipt"),
        )


def _outbox_path(storage_path: Optional[Path] = None) -> Path:
    if storage_path is not None:
        return Path(storage_path)
    return profile_root() / "outbox" / "outbox.json"


class OutboxQueue:
    """Thread-safe persistent Outbox and Approval Centre."""

    def __init__(self, storage_path: Optional[Path] = None):
        self._explicit_path = Path(storage_path) if storage_path is not None else None
        self._lock = threading.RLock()

    @property
    def storage_path(self) -> Path:
        return _outbox_path(self._explicit_path)

    def _load(self) -> Dict[str, OutboxItem]:
        raw = safe_read_json(self.storage_path, default={}) or {}
        items_raw = raw.get("items", []) if isinstance(raw, dict) else []
        loaded: Dict[str, OutboxItem] = {}
        now = time.time()
        changed = False
        for entry in items_raw:
            if not isinstance(entry, dict) or not entry.get("item_id"):
                continue
            item = OutboxItem.from_dict(entry)
            if item.status == OutboxStatus.PENDING_APPROVAL.value and item.is_expired(now):
                item.status = OutboxStatus.EXPIRED.value
                item.updated_at = now
                changed = True
            loaded[item.item_id] = item
        if changed:
            self._save(loaded)
        return loaded

    def _save(self, items: Dict[str, OutboxItem]) -> None:
        payload = {
            "version": 1,
            "updated_at": time.time(),
            "items": [item.to_storage_dict() for item in items.values()],
        }
        atomic_write_json(self.storage_path, payload)

    def create_draft(
        self,
        *,
        kind: str,
        recipient: str,
        subject: str,
        body: str,
        source: str = "assistant",
        metadata: Optional[Dict[str, Any]] = None,
        ttl_sec: float = DEFAULT_APPROVAL_TTL_SEC,
    ) -> OutboxItem:
        """Queues a draft/proposal awaiting explicit human approval."""
        with self._lock:
            items = self._load()
            now = time.time()
            meta = dict(metadata or {})
            content_hash = compute_content_hash(
                kind=kind,
                recipient=recipient,
                subject=subject,
                body=body,
                metadata=meta,
            )
            item = OutboxItem(
                item_id=f"obx_{uuid.uuid4().hex[:12]}",
                kind=str(kind),
                recipient=str(recipient or ""),
                subject=str(subject or ""),
                body=str(body or ""),
                source=str(source or "assistant"),
                status=OutboxStatus.PENDING_APPROVAL.value,
                metadata=meta,
                content_hash=content_hash,
                approval_token=secrets.token_urlsafe(24),
                token_used=False,
                created_at=now,
                updated_at=now,
                expires_at=now + max(1.0, float(ttl_sec)),
            )
            items[item.item_id] = item
            self._save(items)
            return item

    def get_item(self, item_id: str) -> Optional[OutboxItem]:
        with self._lock:
            return self._load().get(item_id)

    def get_approval_token(self, item_id: str) -> Optional[str]:
        """Returns active unused token ONLY for authorized UI / human approval prompt."""
        with self._lock:
            item = self._load().get(item_id)
            if not item or item.token_used or item.status != OutboxStatus.PENDING_APPROVAL.value:
                return None
            if item.is_expired():
                return None
            return item.approval_token

    def list_items(
        self,
        *,
        status: Optional[str] = None,
        kind: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        with self._lock:
            items = self._load().values()
            results = []
            for item in sorted(items, key=lambda x: x.updated_at, reverse=True):
                if status and item.status != status:
                    continue
                if kind and item.kind != kind:
                    continue
                results.append(item.to_public_dict())
            return results

    def edit_draft(
        self,
        item_id: str,
        *,
        recipient: Optional[str] = None,
        subject: Optional[str] = None,
        body: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        ttl_sec: float = DEFAULT_APPROVAL_TTL_SEC,
    ) -> OutboxItem:
        """Edits a draft and rotates its content hash & single-use approval token."""
        with self._lock:
            items = self._load()
            item = items.get(item_id)
            if not item:
                raise KeyError(f"Unknown outbox item: {item_id}")
            if item.status not in (
                OutboxStatus.PENDING_APPROVAL.value,
                OutboxStatus.CANCELLED.value,
                OutboxStatus.EXPIRED.value,
            ):
                raise ValueError(f"Cannot edit outbox item in status {item.status}")

            if recipient is not None:
                item.recipient = str(recipient)
            if subject is not None:
                item.subject = str(subject)
            if body is not None:
                item.body = str(body)
            if metadata is not None:
                item.metadata = dict(metadata)

            now = time.time()
            item.content_hash = compute_content_hash(
                kind=item.kind,
                recipient=item.recipient,
                subject=item.subject,
                body=item.body,
                metadata=item.metadata,
            )
            # Invalidate old token and issue a fresh token for the modified content
            item.approval_token = secrets.token_urlsafe(24)
            item.token_used = False
            item.status = OutboxStatus.PENDING_APPROVAL.value
            item.updated_at = now
            item.expires_at = now + max(1.0, float(ttl_sec))
            item.error = None
            items[item_id] = item
            self._save(items)
            return item

    def discard_item(self, item_id: str) -> bool:
        with self._lock:
            items = self._load()
            item = items.get(item_id)
            if not item:
                return False
            if item.status == OutboxStatus.SENT.value:
                return False
            item.status = OutboxStatus.DISCARDED.value
            item.token_used = True
            item.updated_at = time.time()
            items[item_id] = item
            self._save(items)
            return True

    def hold_for_undo(
        self,
        item_id: str,
        approval_token: str,
        *,
        hold_sec: float = DEFAULT_UNDO_HOLD_SEC,
        expected_hash: Optional[str] = None,
    ) -> OutboxItem:
        """Validates approval token and places item in short 5s undo hold window."""
        with self._lock:
            items = self._load()
            item = items.get(item_id)
            if not item:
                raise KeyError(f"Unknown outbox item: {item_id}")
            self._validate_approval_locked(item, approval_token, expected_hash)
            now = time.time()
            item.status = OutboxStatus.APPROVED_HOLD.value
            item.undo_deadline = now + max(0.0, float(hold_sec))
            item.updated_at = now
            items[item_id] = item
            self._save(items)
            return item

    def undo_hold(self, item_id: str) -> bool:
        """Cancels a queued outbound hold before dispatch."""
        with self._lock:
            items = self._load()
            item = items.get(item_id)
            if not item or item.status != OutboxStatus.APPROVED_HOLD.value:
                return False
            item.status = OutboxStatus.PENDING_APPROVAL.value
            item.undo_deadline = 0.0
            item.updated_at = time.time()
            # Keep pending review safe by rotating token after cancellation
            item.approval_token = secrets.token_urlsafe(24)
            item.token_used = False
            items[item_id] = item
            self._save(items)
            return True

    def _validate_approval_locked(
        self,
        item: OutboxItem,
        approval_token: str,
        expected_hash: Optional[str],
    ) -> None:
        now = time.time()
        if item.status not in (
            OutboxStatus.PENDING_APPROVAL.value,
            OutboxStatus.APPROVED_HOLD.value,
        ):
            raise PermissionError(f"Outbox item {item.item_id} is {item.status}, cannot execute")
        if item.is_expired(now):
            item.status = OutboxStatus.EXPIRED.value
            item.updated_at = now
            raise PermissionError(f"Approval expired for outbox item {item.item_id}")
        if item.token_used or not item.approval_token:
            raise PermissionError(f"Single-use approval token already consumed for {item.item_id}")
        if not hmac.compare_digest(str(approval_token or ""), item.approval_token):
            raise PermissionError(f"Invalid approval token for {item.item_id}")
        live_hash = compute_content_hash(
            kind=item.kind,
            recipient=item.recipient,
            subject=item.subject,
            body=item.body,
            metadata=item.metadata,
        )
        if not hmac.compare_digest(live_hash, item.content_hash):
            raise PermissionError("Draft payload mutated outside edit_draft; re-approval required")
        if expected_hash is not None and not hmac.compare_digest(str(expected_hash), live_hash):
            raise PermissionError("Expected content hash mismatch; draft was edited")

    def approve_and_execute(
        self,
        item_id: str,
        approval_token: str,
        executor_fn: Callable[[OutboxItem], Dict[str, Any]],
        *,
        expected_hash: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Verifies content-bound single-use approval token, marks token consumed BEFORE
        calling executor_fn (preventing replay), executes delivery, and stores receipt.
        """
        from core.smoke_isolation import active
        if active():
            raise PermissionError("External delivery disabled in smoke mode")
        with self._lock:
            items = self._load()
            item = items.get(item_id)
            if not item:
                raise KeyError(f"Unknown outbox item: {item_id}")
            try:
                self._validate_approval_locked(item, approval_token, expected_hash)
            except PermissionError:
                self._save(items)
                raise

            from core.operator_actions import allowed
            for prefix, gate in (("calendar_", "calendar_write"), ("email_", "email_write")):
                if item.kind.startswith(prefix) and not allowed(gate):
                    raise PermissionError("Disabled in Operator access.")
            item.token_used = True
            item.status = OutboxStatus.EXECUTING.value
            item.updated_at = time.time()
            items[item_id] = item
            self._save(items)

        # Run external executor outside storage lock so long I/O doesn't stall reads
        try:
            result = executor_fn(item) or {}
            ok = bool(result.get("success", True))
        except Exception as exc:
            result = {"success": False, "error": str(exc)}
            ok = False

        with self._lock:
            items = self._load()
            latest = items.get(item_id, item)
            now = time.time()
            latest.updated_at = now
            latest.executed_at = now
            latest.receipt = dict(result)
            if ok:
                latest.status = OutboxStatus.SENT.value
                latest.error = None
            else:
                latest.status = OutboxStatus.FAILED.value
                latest.error = str(result.get("error") or result.get("message") or "Execution failed")
            items[item_id] = latest
            self._save(items)

        receipt_sync_pending = False
        try:
            from core.receipts_ledger import get_receipts_ledger
            get_receipts_ledger().record_completed_op(
                tool_name=f"outbox:{item.kind}",
                parameters={"item_id": item.item_id, "recipient": item.recipient, "hash": item.content_hash[:12]},
                outcome=str(result.get("message") or latest.status),
                verified=ok,
                error=latest.error,
            )
        except Exception as exc:
            receipt_sync_pending = True
            logger.warning(
                "operation=outbox_execute phase=ledger_write outcome=error exception_class=%s",
                type(exc).__name__,
            )

        return {
            "success": ok,
            "item_id": latest.item_id,
            "status": latest.status,
            "receipt": latest.receipt,
            "receipt_sync_pending": receipt_sync_pending,
            "error": latest.error,
        }

    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            items = list(self._load().values())
            counts: Dict[str, int] = {}
            for item in items:
                counts[item.status] = counts.get(item.status, 0) + 1
            return {
                "total": len(items),
                "pending": counts.get(OutboxStatus.PENDING_APPROVAL.value, 0),
                "counts": counts,
            }


_DEFAULT_OUTBOX = OutboxQueue()


def get_outbox_queue() -> OutboxQueue:
    return _DEFAULT_OUTBOX
