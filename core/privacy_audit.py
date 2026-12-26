"""Sanitized privacy & outbound data audit log (zero secrets, raw captures, or transcripts)."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.trace_context import get_trace_id
from core.user_storage import profile_root

logger = logging.getLogger("JARVIS.PrivacyAudit")
_LOCK = threading.Lock()
_MAX_ENTRIES_BYTES = 2 * 1024 * 1024  # rotate at 2 MiB

_FORBIDDEN_KEYS = {
    "api_key", "token", "secret", "password", "cookie", "authorization",
    "image", "image_bytes", "screenshot", "raw_audio", "pcm", "transcript",
}


def audit_log_path() -> Path:
    return profile_root() / "events" / "privacy_audit.jsonl"


def _sanitize_meta(meta: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(meta, dict):
        return {}
    clean: Dict[str, Any] = {}
    for k, v in meta.items():
        ks = str(k).lower().strip()
        if any(bad in ks for bad in _FORBIDDEN_KEYS):
            continue
        if isinstance(v, (bool, int, float)) or v is None:
            clean[str(k)] = v
        else:
            clean[str(k)] = str(v)[:160]
    return clean


def record_privacy_event(
    event_type: str,
    *,
    service: str = "",
    outcome: str = "RECORDED",
    reason: str = "",
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    entry = {
        "utc": datetime.now(timezone.utc).isoformat(),
        "ts": round(time.time(), 3),
        "trace_id": get_trace_id(),
        "event_type": str(event_type)[:64],
        "service": str(service)[:80],
        "outcome": str(outcome)[:40],
        "reason": str(reason)[:160],
        "meta": _sanitize_meta(metadata),
    }
    try:
        path = audit_log_path()
        with _LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size > _MAX_ENTRIES_BYTES:
                rotated = path.with_suffix(".jsonl.1")
                try:
                    # os.replace atomically replaces rotated on Windows without an unlink loss window.
                    os.replace(path, rotated)
                except OSError as rot_exc:
                    logger.debug("privacy_audit rotate skipped (%s)", type(rot_exc).__name__)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
                fh.flush()
                try:
                    os.fsync(fh.fileno())
                except OSError:
                    pass
    except OSError as exc:
        logger.warning("operation=privacy_audit outcome=write_error exception_class=%s", type(exc).__name__)
    return entry


def read_privacy_audit(*, limit: int = 200) -> List[Dict[str, Any]]:
    path = audit_log_path()
    if not path.is_file():
        return []
    rows: List[Dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        for line in lines[-max(1, limit):]:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    rows.append(obj)
            except json.JSONDecodeError:
                continue
    except OSError as exc:
        logger.warning("operation=privacy_audit outcome=read_error exception_class=%s", type(exc).__name__)
    return rows
