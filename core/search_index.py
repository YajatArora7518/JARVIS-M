"""core/search_index.py
Unified Cross-Source Search & User-Managed Memory Controls for J.A.R.V.I.S.

Indexes and searches across:
  - Interactive Frames (core.frame_engine)
  - Documents & Datasheets (core.documents_engine)
  - Indexed Mail (core.mail_intelligence)
  - Calendar Events (core.calendar_engine)
  - Notes & Memory (memory.notes_manager, memory.memory_manager)

Always redacts secret tokens/API keys before returning excerpts.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from core.runtime_supervisor import redact_secrets


_SENSITIVE_KEY_RE = re.compile(
    r"(?:password|passwd|passcode|pin|otp|secret|token|api_?key|credential|"
    r"refresh_?token|access_?key|private_?key|client_secret|session_?id|cookie|auth_?code)",
    re.IGNORECASE,
)


def sanitize_excerpt(text: str, limit: int = 180) -> str:
    clean = redact_secrets(str(text or ""))
    # Also redact common cloud/OAuth/PAT/JWT credential patterns explicitly
    clean = re.sub(r"AIza[0-9A-Za-z\-_]{20,}", "[REDACTED_KEY]", clean)
    clean = re.sub(r"sk-[0-9A-Za-z\-_]{20,}", "[REDACTED_KEY]", clean)
    clean = re.sub(r"GOCSPX-[0-9A-Za-z\-_]{10,}", "[REDACTED_SECRET]", clean)
    clean = re.sub(r"ya29\.[0-9A-Za-z\-_]{15,}", "[REDACTED_TOKEN]", clean)
    clean = re.sub(r"1//[0-9A-Za-z\-_]{15,}", "[REDACTED_REFRESH]", clean)
    clean = re.sub(r"gh[pousr]_[0-9A-Za-z_]{16,}", "[REDACTED_TOKEN]", clean)
    clean = re.sub(r"xox[baprs]-[0-9A-Za-z\-]{10,}", "[REDACTED_TOKEN]", clean)
    clean = re.sub(r"eyJ[A-Za-z0-9\-_]{10,}\.[A-Za-z0-9\-_]{10,}\.[A-Za-z0-9\-_]{8,}", "[REDACTED_JWT]", clean)
    clean = re.sub(r"jmcp_[0-9A-Za-z\-_]{10,}", "[REDACTED_TOKEN]", clean)
    clean = re.sub(r"Bearer\s+[0-9A-Za-z\-_\.]{10,}", "Bearer [REDACTED]", clean, flags=re.IGNORECASE)
    clean = re.sub(
        r"\b(password|passwd|secret|token|api_key|otp|pin)\s*[:=]\s*[^\s,;]+",
        r"\1=[REDACTED]",
        clean,
        flags=re.IGNORECASE,
    )
    return " ".join(clean.split())[:limit]


def _score(query_tokens: List[str], haystack: str) -> int:
    if not query_tokens:
        return 1
    low = haystack.lower()
    return sum(10 for tok in query_tokens if tok in low)


def unified_search(query: str, *, limit: int = 25) -> List[Dict[str, Any]]:
    q_tokens = [tok for tok in re.findall(r"[a-z0-9_@.-]+", (query or "").lower()) if tok]
    hits: List[Dict[str, Any]] = []

    try:
        from core.frame_engine import get_frame_engine
        for f in get_frame_engine().list_frames(include_archived=False):
            blob = f"{f.get('title')} {f.get('subtitle')} {f.get('frame_type')} {f.get('payload')}"
            sc = _score(q_tokens, blob)
            if sc > 0:
                hits.append({
                    "source": "frame",
                    "id": f["frame_id"],
                    "title": f["title"],
                    "kind": f["frame_type"],
                    "excerpt": sanitize_excerpt(f.get("subtitle") or str(f.get("payload"))),
                    "score": sc + 5,
                })
    except Exception:
        pass

    try:
        from core.documents_engine import get_documents_engine
        for d in get_documents_engine().list_documents():
            blob = f"{d.get('title')} {d.get('content')} {' '.join(d.get('tags') or [])}"
            sc = _score(q_tokens, blob)
            if sc > 0:
                hits.append({
                    "source": "document",
                    "id": d["doc_id"],
                    "title": d["title"],
                    "kind": "document",
                    "excerpt": sanitize_excerpt(d.get("content", "")),
                    "score": sc + 4,
                })
    except Exception:
        pass

    try:
        from core.mail_intelligence import get_mail_engine
        for m in get_mail_engine().search_mail(query):
            hits.append({
                "source": "mail",
                "id": m["msg_id"],
                "title": m["subject"],
                "kind": m.get("provider", "mail"),
                "excerpt": sanitize_excerpt(m.get("snippet") or m.get("body", "")),
                "score": int(m.get("relevance_score", 10)),
            })
    except Exception:
        pass

    try:
        from core.calendar_engine import get_calendar_engine
        for ev in get_calendar_engine().list_agenda(view="month"):
            blob = f"{ev.get('title')} {ev.get('location')} {ev.get('description')}"
            sc = _score(q_tokens, blob)
            if sc > 0:
                hits.append({
                    "source": "calendar",
                    "id": ev["event_id"],
                    "title": ev["title"],
                    "kind": "event",
                    "excerpt": sanitize_excerpt(f"{ev.get('start_iso')} {ev.get('location')}"),
                    "score": sc + 3,
                })
    except Exception:
        pass

    try:
        from memory.memory_manager import retrieve_relevant_memories
        mems = retrieve_relevant_memories(query, limit=8) if callable(retrieve_relevant_memories) else []
        for idx, mem in enumerate(mems or []):
            txt = mem if isinstance(mem, str) else str(mem)
            hits.append({
                "source": "memory",
                "id": f"mem_{idx}",
                "title": "Saved Memory",
                "kind": "memory",
                "excerpt": sanitize_excerpt(txt),
                "score": 8,
            })
    except Exception:
        pass

    hits.sort(key=lambda h: -h["score"])
    return hits[: max(1, int(limit))]


def list_user_memories() -> Dict[str, Any]:
    """Reads structured user memory categories with secrets redacted for active-profile Workspace editing."""
    from memory.memory_manager import load_memory
    raw = load_memory() if callable(load_memory) else {}
    return _redact_tree(raw)


def get_active_memory_profile_info() -> Dict[str, str]:
    """Return active isolated profile identifier & path without exposing cross-profile data."""
    from core.user_storage import profile_root
    from memory.memory_manager import active_memory_path
    prof = profile_root()
    return {"profile_id": prof.name, "memory_path": str(active_memory_path())}


def delete_user_memory(category: str, key: str) -> bool:
    """Allows user to explicitly remove a remembered item from the Workspace."""
    from memory.memory_manager import load_memory, save_memory
    mem = load_memory()
    if category in mem and isinstance(mem[category], dict) and key in mem[category]:
        del mem[category][key]
        save_memory(mem)
        return True
    return False


def update_user_memory_item(category: str, key: str, value: str) -> bool:
    from memory.memory_manager import update_memory
    clean = sanitize_excerpt(value, limit=1000)
    update_memory({category: {key: {"value": clean}}})
    return True


def _redact_tree(obj: Any, *, key_name: str = "") -> Any:
    if isinstance(obj, dict):
        out: Dict[str, Any] = {}
        for k, v in obj.items():
            if _SENSITIVE_KEY_RE.search(str(k)):
                if isinstance(v, dict) and "value" in v:
                    masked = dict(v)
                    masked["value"] = "[REDACTED_SECRET]"
                    out[k] = _redact_tree(masked, key_name="")
                else:
                    out[k] = "[REDACTED_SECRET]"
            else:
                out[k] = _redact_tree(v, key_name=str(k))
        return out
    if isinstance(obj, list):
        return [_redact_tree(v, key_name=key_name) for v in obj]
    if isinstance(obj, str):
        if key_name and _SENSITIVE_KEY_RE.search(key_name):
            return "[REDACTED_SECRET]"
        return sanitize_excerpt(obj, limit=500)
    return obj
