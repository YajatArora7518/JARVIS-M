"""jarvis_api/mcp_server.py
Scoped Model Context Protocol (MCP) JSON-RPC 2.0 Server for J.A.R.V.I.S.

Strict Security Scope:
- Exposes ONLY safe read, search, frame, task, document, and Outbox draft/proposal
  tools to external MCP clients (read/search/draft only).
- Explicitly rejects arbitrary shell execution, raw filesystem secret reads, and
  ANY autonomous outbound send / message / approval execution tools.
- Enforces scoped bearer token authentication, immediate revocation, per-token
  rate limiting, and secret-redacted audit logging.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from core.calendar_engine import get_calendar_engine
from core.documents_engine import get_documents_engine
from core.frame_engine import get_frame_engine
from core.mail_intelligence import get_mail_engine
from core.outbox import OutboxKind, get_outbox_queue
from core.runtime_supervisor import redact_secrets
from core.search_index import unified_search
from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root


MCP_TOOLS: Dict[str, Dict[str, Any]] = {
    "frames_list": {
        "description": "List active interactive workspace frames.",
        "scope": "frames:read",
        "inputSchema": {"type": "object", "properties": {"frame_type": {"type": "string"}}},
    },
    "frames_create": {
        "description": "Create or update a typed workspace frame.",
        "scope": "frames:write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "frame_type": {"type": "string"},
                "title": {"type": "string"},
                "payload": {"type": "object"},
            },
            "required": ["frame_type", "title"],
        },
    },
    "search_unified": {
        "description": "Search across frames, documents, notes, calendar, and mail.",
        "scope": "search:read",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    "documents_list": {
        "description": "List editable documents stored in the workspace.",
        "scope": "docs:read",
        "inputSchema": {"type": "object", "properties": {}},
    },
    "documents_create": {
        "description": "Create a new versioned workspace document.",
        "scope": "docs:write",
        "inputSchema": {
            "type": "object",
            "properties": {"title": {"type": "string"}, "content": {"type": "string"}},
            "required": ["title"],
        },
    },
    "mail_list": {
        "description": "Read indexed mailbox folders cleanly (read-only).",
        "scope": "mail:read",
        "inputSchema": {"type": "object", "properties": {"folder": {"type": "string"}}},
    },
    "outbox_draft_create": {
        "description": "Stage a draft email or message in the Outbox (requires human approval to send).",
        "scope": "outbox:draft",
        "inputSchema": {
            "type": "object",
            "properties": {
                "recipient": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["recipient", "subject", "body"],
        },
    },
    "calendar_agenda": {
        "description": "Read day/week/month calendar agenda.",
        "scope": "calendar:read",
        "inputSchema": {"type": "object", "properties": {"view": {"type": "string"}}},
    },
    "calendar_propose_invite": {
        "description": "Stage a calendar invite proposal in Outbox for human approval.",
        "scope": "calendar:draft",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "start_iso": {"type": "string"},
                "end_iso": {"type": "string"},
                "attendees": {"type": "array"},
            },
            "required": ["title", "start_iso", "end_iso"],
        },
    },
}

DEFAULT_ALLOWED_SCOPES = sorted({t["scope"] for t in MCP_TOOLS.values()})


class ScopedMCPServer:
    """In-process scoped MCP dispatcher with bearer auth, rate limiting, and audit logs."""

    def __init__(self, storage_dir: Optional[Path] = None, rate_limit_per_min: int = 60):
        self._explicit_dir = Path(storage_dir) if storage_dir is not None else None
        self.rate_limit_per_min = max(1, int(rate_limit_per_min))
        self._lock = threading.RLock()
        self._rate_buckets: Dict[str, List[float]] = {}

    @property
    def mcp_dir(self) -> Path:
        if self._explicit_dir is not None:
            return self._explicit_dir
        return profile_root() / "mcp"

    @property
    def tokens_file(self) -> Path:
        return self.mcp_dir / "tokens.json"

    @property
    def audit_file(self) -> Path:
        return self.mcp_dir / "audit_log.json"

    @staticmethod
    def _hash_token(raw_token: str) -> str:
        return hashlib.sha256(str(raw_token).encode("utf-8")).hexdigest()

    def _load_tokens(self) -> Dict[str, Dict[str, Any]]:
        raw = safe_read_json(self.tokens_file, default={}) or {}
        return dict(raw.get("tokens", {}) if isinstance(raw, dict) else {})

    def _save_tokens(self, tokens: Dict[str, Dict[str, Any]]) -> None:
        atomic_write_json(self.tokens_file, {"version": 1, "tokens": tokens})

    def _append_audit(self, entry: Dict[str, Any]) -> None:
        raw = safe_read_json(self.audit_file, default={}) or {}
        logs = list(raw.get("logs", []) if isinstance(raw, dict) else [])
        logs.append({
            "timestamp": time.time(),
            "token_id": entry.get("token_id", ""),
            "method": entry.get("method", ""),
            "tool": entry.get("tool", ""),
            "allowed": bool(entry.get("allowed", False)),
            "detail": redact_secrets(str(entry.get("detail") or ""))[:240],
        })
        atomic_write_json(self.audit_file, {"version": 1, "logs": logs[-200:]})

    def issue_token(self, label: str, scopes: Optional[List[str]] = None) -> Dict[str, Any]:
        with self._lock:
            tokens = self._load_tokens()
            token_id = f"mcp_{uuid.uuid4().hex[:10]}"
            raw_secret = f"jmcp_{secrets.token_urlsafe(24)}"
            tokens[token_id] = {
                "token_id": token_id,
                "label": str(label or "External Client"),
                "token_hash": self._hash_token(raw_secret),
                "scopes": list(scopes or DEFAULT_ALLOWED_SCOPES),
                "revoked": False,
                "created_at": time.time(),
            }
            self._save_tokens(tokens)
            return {
                "token_id": token_id,
                "label": tokens[token_id]["label"],
                "bearer_token": raw_secret,
                "scopes": tokens[token_id]["scopes"],
            }

    def revoke_token(self, token_id: str) -> bool:
        with self._lock:
            tokens = self._load_tokens()
            rec = tokens.get(token_id)
            if not rec:
                return False
            rec["revoked"] = True
            rec["revoked_at"] = time.time()
            tokens[token_id] = rec
            self._save_tokens(tokens)
            return True

    def list_tokens(self) -> List[Dict[str, Any]]:
        return [
            {
                "token_id": v["token_id"],
                "label": v["label"],
                "scopes": list(v.get("scopes") or []),
                "revoked": bool(v.get("revoked", False)),
                "created_at": v.get("created_at"),
            }
            for v in self._load_tokens().values()
        ]

    def authenticate(self, raw_token: str) -> Dict[str, Any]:
        candidate_hash = self._hash_token(raw_token or "")
        for rec in self._load_tokens().values():
            if hmac.compare_digest(candidate_hash, str(rec.get("token_hash", ""))):
                if rec.get("revoked"):
                    raise PermissionError("MCP_TOKEN_REVOKED")
                self._check_rate_limit(rec["token_id"])
                return rec
        raise PermissionError("MCP_TOKEN_INVALID")

    def _check_rate_limit(self, token_id: str) -> None:
        now = time.time()
        with self._lock:
            bucket = [ts for ts in self._rate_buckets.get(token_id, []) if now - ts < 60.0]
            if len(bucket) >= self.rate_limit_per_min:
                raise RuntimeError("MCP_RATE_LIMITED")
            bucket.append(now)
            self._rate_buckets[token_id] = bucket

    def get_audit_logs(self) -> List[Dict[str, Any]]:
        raw = safe_read_json(self.audit_file, default={}) or {}
        return list(raw.get("logs", []) if isinstance(raw, dict) else [])

    def handle_jsonrpc(self, raw_token: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        req_id = payload.get("id")
        method = str(payload.get("method") or "")
        params = dict(payload.get("params") or {})

        try:
            token_rec = self.authenticate(raw_token)
        except PermissionError as exc:
            self._append_audit({"method": method, "allowed": False, "detail": str(exc)})
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32001, "message": str(exc)}}
        except RuntimeError as exc:
            self._append_audit({"method": method, "allowed": False, "detail": str(exc)})
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32029, "message": str(exc)}}

        token_id = token_rec["token_id"]
        if method == "initialize":
            self._append_audit({"token_id": token_id, "method": method, "allowed": True, "detail": "ok"})
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"serverInfo": {"name": "jarvis-mcp", "version": "1.0.0"}, "capabilities": {"tools": {}}},
            }

        if method == "tools/list":
            allowed_scopes = set(token_rec.get("scopes") or [])
            visible = [
                {"name": name, "description": spec["description"], "inputSchema": spec["inputSchema"]}
                for name, spec in MCP_TOOLS.items()
                if spec["scope"] in allowed_scopes
            ]
            self._append_audit({"token_id": token_id, "method": method, "allowed": True, "detail": f"{len(visible)} tools"})
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": visible}}

        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            args = dict(params.get("arguments") or {})
            if tool_name not in MCP_TOOLS:
                self._append_audit({"token_id": token_id, "method": method, "tool": tool_name, "allowed": False, "detail": "UNKNOWN_OR_FORBIDDEN_TOOL"})
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Tool '{tool_name}' is not available in scoped MCP."}}
            req_scope = MCP_TOOLS[tool_name]["scope"]
            if req_scope not in set(token_rec.get("scopes") or []):
                self._append_audit({"token_id": token_id, "method": method, "tool": tool_name, "allowed": False, "detail": f"MISSING_SCOPE:{req_scope}"})
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32003, "message": f"Missing required scope: {req_scope}"}}
            try:
                res = self._execute_scoped_tool(tool_name, args, token_id=token_id)
                self._append_audit({"token_id": token_id, "method": method, "tool": tool_name, "allowed": True, "detail": "ok"})
                return {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "json", "json": res}]}}
            except Exception as exc:
                self._append_audit({"token_id": token_id, "method": method, "tool": tool_name, "allowed": False, "detail": str(exc)})
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32603, "message": str(exc)}}

        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown method: {method}"}}

    def _execute_scoped_tool(self, tool_name: str, args: Dict[str, Any], *, token_id: str) -> Dict[str, Any]:
        if tool_name == "frames_list":
            return {"frames": get_frame_engine().list_frames(frame_type=args.get("frame_type"))}
        if tool_name == "frames_create":
            frame = get_frame_engine().create_frame(
                str(args["frame_type"]),
                str(args["title"]),
                payload=dict(args.get("payload") or {}),
                source_provenance="IMPORTED_UNVERIFIED",
            )
            return {"frame": frame.to_dict()}
        if tool_name == "search_unified":
            return {"results": unified_search(str(args.get("query") or ""))}
        if tool_name == "documents_list":
            return {"documents": get_documents_engine().list_documents()}
        if tool_name == "documents_create":
            doc = get_documents_engine().create_document(str(args["title"]), str(args.get("content") or ""))
            return {"document": doc}
        if tool_name == "mail_list":
            return {"messages": get_mail_engine().list_folder(folder=str(args.get("folder") or "inbox"))}
        if tool_name == "outbox_draft_create":
            item = get_outbox_queue().create_draft(
                kind=OutboxKind.EMAIL_DRAFT.value,
                recipient=str(args["recipient"]),
                subject=str(args["subject"]),
                body=str(args["body"]),
                source=f"mcp:{token_id}",
            )
            return {"auto_sent": False, "outbox_item": item.to_public_dict()}
        if tool_name == "calendar_agenda":
            return {"events": get_calendar_engine().list_agenda(view=str(args.get("view") or "week"))}
        if tool_name == "calendar_propose_invite":
            return get_calendar_engine().propose_external_invite(
                title=str(args["title"]),
                start_iso=str(args["start_iso"]),
                end_iso=str(args["end_iso"]),
                attendees=list(args.get("attendees") or []),
            )
        raise KeyError(f"Unsupported tool: {tool_name}")


_DEFAULT_MCP_SERVER = ScopedMCPServer()


def get_mcp_server() -> ScopedMCPServer:
    return _DEFAULT_MCP_SERVER


def create_mcp_router() -> APIRouter:
    router = APIRouter(prefix="/mcp", tags=["mcp"])

    @router.post("")
    async def mcp_endpoint(request: Request, authorization: Optional[str] = Header(None)):
        token = ""
        if authorization and authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
        payload = await request.json()
        res = get_mcp_server().handle_jsonrpc(token, payload)
        if "error" in res and res["error"].get("code") == -32001:
            raise HTTPException(status_code=401, detail=res["error"]["message"])
        if "error" in res and res["error"].get("code") == -32029:
            raise HTTPException(status_code=429, detail=res["error"]["message"])
        return res

    return router
