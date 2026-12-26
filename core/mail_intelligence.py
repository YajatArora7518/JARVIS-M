"""core/mail_intelligence.py
Unified Mail Intelligence & Reply Studio Engine for J.A.R.V.I.S.

Integrates Gmail / Outlook connectors cleanly with local indexed cache, folders,
threads, attachments, labels, unanswered detection, deadline extraction, task
proposals, and Reply Studio drafts strictly routed through core.outbox.
Never sends email directly without Outbox explicit approval.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.language_policy import detect_turn_language
from core.outbox import OutboxKind, OutboxQueue, get_outbox_queue
from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root


DEADLINE_RE = re.compile(
    r"\b(?:due|deadline|submit\s+by|before|by)\s+([A-Za-z0-9,:/\-\s]{3,32})",
    re.IGNORECASE,
)


def _mail_store_path(storage_path: Optional[Path] = None) -> Path:
    if storage_path is not None:
        return Path(storage_path)
    return profile_root() / "mail" / "mail_index.json"


@dataclass
class MailMessage:
    msg_id: str
    thread_id: str
    subject: str
    sender: str
    recipients: List[str] = field(default_factory=list)
    body: str = ""
    snippet: str = ""
    folder: str = "inbox"  # inbox | sent | archived
    unread: bool = True
    priority: bool = False
    answered: bool = False
    labels: List[str] = field(default_factory=list)
    attachments: List[Dict[str, Any]] = field(default_factory=list)
    provider: str = "gmail"  # gmail | outlook | imported
    provenance: str = "OFFICIAL_VERIFIED"
    account_id: str = "general"  # personal | college | outlook | general
    account_email: str = ""
    received_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "msg_id": self.msg_id,
            "thread_id": self.thread_id,
            "subject": self.subject,
            "sender": self.sender,
            "recipients": list(self.recipients),
            "body": self.body,
            "snippet": self.snippet or self.body[:160],
            "folder": self.folder,
            "unread": self.unread,
            "priority": self.priority,
            "answered": self.answered,
            "labels": list(self.labels),
            "attachments": list(self.attachments),
            "provider": self.provider,
            "provenance": self.provenance,
            "account_id": self.account_id,
            "account_email": self.account_email,
            "untrusted_external_content": True,
            "received_at": self.received_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MailMessage":
        return cls(
            msg_id=str(data.get("msg_id") or uuid.uuid4().hex[:10]),
            thread_id=str(data.get("thread_id") or data.get("msg_id") or uuid.uuid4().hex[:10]),
            subject=str(data.get("subject") or "(No Subject)"),
            sender=str(data.get("sender") or "unknown"),
            recipients=list(data.get("recipients") or []),
            body=str(data.get("body") or ""),
            snippet=str(data.get("snippet") or ""),
            folder=str(data.get("folder") or "inbox"),
            unread=bool(data.get("unread", True)),
            priority=bool(data.get("priority", False)),
            answered=bool(data.get("answered", False)),
            labels=list(data.get("labels") or []),
            attachments=list(data.get("attachments") or []),
            provider=str(data.get("provider") or "gmail"),
            provenance=str(data.get("provenance") or "OFFICIAL_VERIFIED"),
            account_id=str(data.get("account_id") or ("outlook" if data.get("provider") == "outlook" else "general")),
            account_email=str(data.get("account_email") or ""),
            received_at=float(data.get("received_at") or time.time()),
        )


class MailIntelligenceEngine:
    """Thread, triage, search, deadline-extraction, and Reply Studio engine."""

    def __init__(self, storage_path: Optional[Path] = None, outbox: Optional[OutboxQueue] = None):
        self._explicit_path = Path(storage_path) if storage_path is not None else None
        self._outbox = outbox
        self._cache_sig: Optional[tuple] = None
        self._cache_rows: Optional[List[Dict[str, Any]]] = None

    @property
    def storage_path(self) -> Path:
        return _mail_store_path(self._explicit_path)

    @property
    def outbox(self) -> OutboxQueue:
        return self._outbox or get_outbox_queue()

    @staticmethod
    def _file_sig(path: Path) -> tuple:
        try:
            st = path.stat()
            return (str(path), st.st_mtime_ns, st.st_size)
        except OSError:
            return (str(path), 0, -1)

    def _load(self) -> Dict[str, MailMessage]:
        from core.smoke_isolation import active
        if active():
            return {}
        path = self.storage_path
        sig = self._file_sig(path)
        if self._cache_rows is not None and self._cache_sig == sig:
            return {
                str(item["msg_id"]): MailMessage.from_dict(item)
                for item in self._cache_rows
                if isinstance(item, dict) and item.get("msg_id")
            }
        raw = safe_read_json(path, default={}) or {}
        entries = raw.get("messages", []) if isinstance(raw, dict) else []
        out: Dict[str, MailMessage] = {}
        clean_rows: List[Dict[str, Any]] = []
        for item in entries:
            if isinstance(item, dict) and item.get("msg_id"):
                msg = MailMessage.from_dict(item)
                out[msg.msg_id] = msg
                clean_rows.append(msg.to_dict())
        self._cache_sig = self._file_sig(path)
        self._cache_rows = clean_rows
        return out

    def _save(self, messages: Dict[str, MailMessage]) -> None:
        now = time.time()
        all_rows = [m.to_dict() for m in messages.values()]
        path = self.storage_path
        atomic_write_json(
            path,
            {
                "version": 1,
                "updated_at": now,
                "messages": all_rows,
            },
        )
        self._cache_sig = self._file_sig(path)
        self._cache_rows = all_rows
        if self._explicit_path is None:
            acct_dir = path.parent / "accounts"
            for acct_key in ("personal", "college", "outlook"):
                sub_rows = [r for r in all_rows if str(r.get("account_id") or "").lower() == acct_key]
                atomic_write_json(
                    acct_dir / f"{acct_key}_mail.json",
                    {"version": 1, "account_id": acct_key, "updated_at": now, "messages": sub_rows},
                )

    def sync_live_accounts(self, account_filter: Optional[str] = None) -> Dict[str, Any]:
        from core.smoke_isolation import active
        if active():
            return {"ok": False, "success": False, "error": "Mail disabled in smoke mode"}
        """Pulls authenticated Personal Gmail, College Gmail, and Outlook headers cleanly separated."""
        report: Dict[str, Any] = {
            "personal": "NOT_REQUESTED",
            "personal_gmail": "NOT_REQUESTED",
            "college": "NOT_REQUESTED",
            "gmail": "NOT_REQUESTED",
            "outlook": "AUTHORIZATION_REQUIRED",
            "synced": 0,
        }
        want = (account_filter or "all").lower()
        store = self._load()
        dirty = False

        if want in ("all", "personal"):
            try:
                from core.connectors import default_connector_registry
                g = default_connector_registry.get("google")
                if g and hasattr(g, "is_paused") and g.is_paused("personal"):
                    report["personal_gmail"] = report["personal"] = "PAUSED"
                elif g:
                    email, gmail_acc = g._personal_account("gmail")
                    if gmail_acc.authorization_status(email) == "AUTHORIZATION_SAVED":
                        res_p = gmail_acc.api("GET", "messages", email, params={"maxResults": 10, "labelIds": ["INBOX"]})
                        report["personal_gmail"] = report["personal"] = "OFFICIAL_VERIFIED"
                        for stub in (res_p.get("messages") or [])[:10]:
                            mid = stub.get("id")
                            if not mid:
                                continue
                            detail = gmail_acc.api(
                                "GET",
                                f"messages/{mid}?format=metadata&metadataHeaders=Subject&metadataHeaders=From",
                                email,
                            )
                            hdrs = {
                                h.get("name", "").lower(): h.get("value", "")
                                for h in ((detail.get("payload") or {}).get("headers") or [])
                            }
                            internal_ms = detail.get("internalDate")
                            try:
                                recv_ts = float(internal_ms) / 1000.0 if internal_ms else None
                            except (TypeError, ValueError):
                                recv_ts = None
                            lbls = [str(x).upper() for x in (detail.get("labelIds") or [])]
                            existing_p = store.get(f"pers_{mid}")
                            msg = MailMessage.from_dict({
                                "msg_id": f"pers_{mid}",
                                "thread_id": f"pers_{detail.get('threadId') or mid}",
                                "subject": str(hdrs.get("subject") or "(No Subject)"),
                                "sender": str(hdrs.get("from") or "unknown"),
                                "body": str(detail.get("snippet") or ""),
                                "unread": ("UNREAD" in lbls) if lbls else (existing_p.unread if existing_p else True),
                                "provider": "gmail",
                                "account_id": "personal",
                                "account_email": email,
                                "provenance": "OFFICIAL_VERIFIED",
                                "received_at": recv_ts or (existing_p.received_at if existing_p else time.time()),
                            })
                            store[msg.msg_id] = msg
                            dirty = True
                            report["synced"] += 1
                    else:
                        st_p = gmail_acc.authorization_status(email)
                        report["personal_gmail"] = report["personal"] = st_p
            except Exception as exc:
                report["personal_gmail"] = report["personal"] = str(exc)

        if want in ("all", "college"):
            try:
                from actions.college_intelligence import get_college_intelligence
                from core.connectors import default_connector_registry
                g = default_connector_registry.get("google")
                if g and hasattr(g, "is_paused") and g.is_paused("college"):
                    report["gmail"] = report["college"] = "PAUSED"
                else:
                    ci = get_college_intelligence()
                    c_email = str(ci.config().get("email") or "")
                    res = ci.check_mail()
                    if res.get("status") == "OK":
                        msgs = res.get("messages") or res.get("items") or ci.state().get("recent_messages") or []
                        report["gmail"] = report["college"] = "OFFICIAL_VERIFIED"
                        from datetime import datetime as _dt
                        for m in msgs:
                            if isinstance(m, dict):
                                course_tag = m.get("subject")
                                raw_title = m.get("title") or m.get("subject") or "(No Subject)"
                                subj = f"[{course_tag}] {raw_title}" if (course_tag and m.get("title") and course_tag not in str(m.get("title"))) else str(raw_title)
                                cid = f"col_{m.get('id') or uuid.uuid4().hex[:10]}"
                                existing_c = store.get(cid)
                                recv_ts = existing_c.received_at if existing_c else None
                                pub_raw = m.get("published") or m.get("published_local")
                                if pub_raw:
                                    try:
                                        recv_ts = _dt.fromisoformat(str(pub_raw).replace("Z", "+00:00")).timestamp()
                                    except Exception:
                                        pass
                                msg = MailMessage.from_dict({
                                    "msg_id": cid,
                                    "thread_id": f"col_{m.get('threadId') or m.get('id') or ''}",
                                    "subject": subj,
                                    "sender": str(m.get("from") or m.get("sender") or "unknown"),
                                    "body": str(m.get("snippet") or m.get("body") or raw_title),
                                    "provider": "gmail",
                                    "account_id": "college",
                                    "account_email": c_email,
                                    "provenance": "OFFICIAL_VERIFIED",
                                    "received_at": recv_ts or time.time(),
                                })
                                store[msg.msg_id] = msg
                                dirty = True
                                report["synced"] += 1
                    else:
                        report["gmail"] = report["college"] = str(res.get("status") or "AUTHORIZATION_REQUIRED")
            except Exception as exc:
                report["gmail"] = report["college"] = str(exc)

        if want in ("all", "outlook"):
            try:
                from core.connectors import default_connector_registry
                outlook = default_connector_registry.get("microsoft_outlook")
                if outlook:
                    res_o = outlook.fetch_recent_messages(limit=15)
                    report["outlook"] = res_o.get("status", "AUTHORIZATION_REQUIRED")
                    if res_o.get("success"):
                        for m in res_o.get("messages", []):
                            sender = (
                                ((m.get("from") or {}).get("emailAddress") or {}).get("address")
                                or "unknown"
                            )
                            msg = MailMessage.from_dict({
                                "msg_id": str(m.get("id") or uuid.uuid4().hex[:10]),
                                "thread_id": str(m.get("conversationId") or m.get("id") or ""),
                                "subject": str(m.get("subject") or "(No Subject)"),
                                "sender": str(sender),
                                "body": str(m.get("bodyPreview") or ""),
                                "unread": not bool(m.get("isRead", False)),
                                "provider": "outlook",
                                "account_id": "outlook",
                                "provenance": "OFFICIAL_VERIFIED",
                            })
                            store[msg.msg_id] = msg
                            dirty = True
                            report["synced"] += 1
            except Exception as exc:
                report["outlook"] = str(exc)
        if dirty:
            self._save(store)
        return report

    def ingest_message(self, **kwargs) -> MailMessage:
        messages = self._load()
        msg = MailMessage.from_dict(kwargs)
        messages[msg.msg_id] = msg
        self._save(messages)
        return msg

    def list_folder(
        self,
        folder: str = "inbox",
        *,
        label: Optional[str] = None,
        account_id: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        if folder == "drafts":
            return self.outbox.list_items(status="PENDING_APPROVAL", kind=OutboxKind.EMAIL_DRAFT.value) + \
                   self.outbox.list_items(status="PENDING_APPROVAL", kind=OutboxKind.EMAIL_REPLY.value)

        messages = list(self._load().values())
        filtered: List[MailMessage] = []
        f = folder.lower()
        acc = (account_id or "").lower()
        for m in messages:
            if acc and acc != "all" and m.account_id.lower() != acc:
                continue
            if f == "unread" and not m.unread:
                continue
            elif f == "priority" and not m.priority:
                continue
            elif f in ("inbox", "sent", "archived") and m.folder != f:
                continue
            if label and label not in m.labels:
                continue
            filtered.append(m)
        filtered.sort(key=lambda m: m.received_at, reverse=True)
        return [m.to_dict() for m in filtered[:limit]]

    def list_threads(self, folder: str = "inbox") -> List[Dict[str, Any]]:
        items = self.list_folder(folder=folder, limit=500)
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for item in items:
            tid = item.get("thread_id") or item.get("msg_id")
            grouped.setdefault(tid, []).append(item)
        threads = []
        for tid, msgs in grouped.items():
            msgs.sort(key=lambda x: x["received_at"])
            latest = msgs[-1]
            threads.append({
                "thread_id": tid,
                "subject": latest["subject"],
                "participants": sorted({m["sender"] for m in msgs if m.get("sender")}),
                "message_count": len(msgs),
                "unread": any(m.get("unread") for m in msgs),
                "priority": any(m.get("priority") for m in msgs),
                "latest_at": latest["received_at"],
                "messages": msgs,
            })
        threads.sort(key=lambda t: t["latest_at"], reverse=True)
        return threads

    def search_mail(
        self,
        query: str,
        *,
        folder: Optional[str] = None,
        sender: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        q_tokens = [tok for tok in re.findall(r"[a-z0-9_@.-]+", (query or "").lower()) if tok]
        results = []
        for msg in self._load().values():
            if folder and msg.folder != folder:
                continue
            if sender and sender.lower() not in msg.sender.lower():
                continue
            haystack = f"{msg.subject} {msg.sender} {msg.body} {' '.join(msg.labels)}".lower()
            if not q_tokens:
                score = 1
            else:
                hits = sum(1 for tok in q_tokens if tok in haystack)
                if hits == 0:
                    continue
                score = hits * 10 + (5 if msg.priority else 0) + (3 if msg.unread else 0)
            entry = msg.to_dict()
            entry["relevance_score"] = score
            results.append(entry)
        results.sort(key=lambda r: (-r["relevance_score"], -r["received_at"]))
        return results

    def add_label(self, msg_id: str, label: str) -> bool:
        messages = self._load()
        msg = messages.get(msg_id)
        if not msg:
            return False
        if label not in msg.labels:
            msg.labels.append(label)
            self._save(messages)
        return True

    def set_priority(self, msg_id: str, priority: bool = True) -> bool:
        messages = self._load()
        msg = messages.get(msg_id)
        if not msg:
            return False
        msg.priority = bool(priority)
        self._save(messages)
        return True

    def detect_unanswered(self, min_age_hours: float = 0.0) -> List[Dict[str, Any]]:
        cutoff = time.time() - (max(0.0, float(min_age_hours)) * 3600.0)
        unanswered = []
        for msg in self._load().values():
            if msg.folder == "inbox" and not msg.answered and msg.received_at <= cutoff:
                unanswered.append(msg.to_dict())
        unanswered.sort(key=lambda m: (not m["priority"], m["received_at"]))
        return unanswered

    def extract_deadlines_and_tasks(self, msg_id: Optional[str] = None, *, text: Optional[str] = None) -> Dict[str, Any]:
        target_text = ""
        subject = ""
        if msg_id:
            msg = self._load().get(msg_id)
            if not msg:
                return {"deadlines": [], "proposed_tasks": []}
            target_text = f"{msg.subject}\n{msg.body}"
            subject = msg.subject
        else:
            target_text = str(text or "")

        deadlines = [m.group(1).strip(" .,:;") for m in DEADLINE_RE.finditer(target_text)]
        proposed_tasks = []
        for line in target_text.splitlines():
            clean = line.strip(" -*\t")
            if not clean:
                continue
            if any(k in clean.lower() for k in ("please", "submit", "deadline", "review", "confirm", "complete", "due")):
                proposed_tasks.append({
                    "title": clean[:120],
                    "source_msg_id": msg_id,
                    "source_subject": subject,
                    "due_hint": deadlines[0] if deadlines else "",
                })
        return {"deadlines": deadlines, "proposed_tasks": proposed_tasks[:8]}

    def summarize_thread(self, thread_id: str) -> Dict[str, Any]:
        msgs = [m for m in self._load().values() if m.thread_id == thread_id]
        if not msgs:
            return {"found": False, "thread_id": thread_id, "summary": "Thread not found."}
        msgs.sort(key=lambda m: m.received_at)
        participants = sorted({m.sender for m in msgs})
        bullets = [f"[{m.sender}] {m.subject}: {(m.snippet or m.body)[:120]}" for m in msgs[-5:]]
        return {
            "found": True,
            "thread_id": thread_id,
            "subject": msgs[-1].subject,
            "participants": participants,
            "message_count": len(msgs),
            "citations": [{"msg_id": m.msg_id, "sender": m.sender} for m in msgs],
            "summary": "\n".join(bullets),
        }

    def create_reply_draft(
        self,
        *,
        recipient: str,
        subject: str,
        body: str,
        thread_id: str = "",
        msg_id: str = "",
        user_language_prompt: str = "",
        source: str = "reply_studio",
    ) -> Dict[str, Any]:
        """Stages a reply/draft STRICTLY in Outbox awaiting explicit user approval."""
        lang = detect_turn_language(user_language_prompt or body).language
        item = self.outbox.create_draft(
            kind=OutboxKind.EMAIL_REPLY.value if (thread_id or msg_id) else OutboxKind.EMAIL_DRAFT.value,
            recipient=recipient,
            subject=subject if subject.lower().startswith("re:") or not (thread_id or msg_id) else f"Re: {subject}",
            body=body,
            source=source,
            metadata={
                "thread_id": thread_id,
                "in_reply_to": msg_id,
                "language": lang,
            },
        )
        return {
            "success": True,
            "auto_sent": False,
            "status": item.status,
            "outbox_item": item.to_public_dict(),
            "message": f"Draft staged in Outbox ({item.item_id}) for {recipient}. Approve in Outbox to send.",
        }


_DEFAULT_MAIL_ENGINE = MailIntelligenceEngine()


def get_mail_engine() -> MailIntelligenceEngine:
    return _DEFAULT_MAIL_ENGINE
