"""
memory/notes_manager.py
Searchable Notes System for J.A.R.V.I.S.

Provides:
- Create, read, update, delete notes
- Categories: general, project, study, personal
- Timestamps, searchable by keyword
- Stored in memory/notes.json
- Commands: "Note this down", "Open my hackathon notes", "What did I note yesterday?"
"""

import json
import time
import uuid
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta

from core.storage_security import atomic_write_json, safe_read_json, get_file_lock
import copy

logger = logging.getLogger("JARVIS.NotesManager")

from core.user_storage import profile_root

BASE_DIR = Path(__file__).resolve().parent.parent
NOTES_FILE = profile_root() / "memory" / "notes.json"


class Note:
    """A single note entry."""
    def __init__(self, note_id: str = "", title: str = "", content: str = "", category: str = "general",
                 tags: List[str] = None, created_at: float = 0.0, updated_at: float = 0.0):
        self.note_id = note_id or str(uuid.uuid4())[:8]
        self.title = title
        self.content = content
        self.category = category  # general | project | study | personal
        self.tags = tags or []
        self.created_at = created_at or time.time()
        self.updated_at = updated_at or time.time()

    def to_dict(self) -> dict:
        return {
            "note_id": self.note_id,
            "title": self.title,
            "content": self.content,
            "category": self.category,
            "tags": self.tags,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @staticmethod
    def from_dict(data: dict) -> "Note":
        return Note(
            note_id=data.get("note_id", ""),
            title=data.get("title", ""),
            content=data.get("content", ""),
            category=data.get("category", "general"),
            tags=data.get("tags", []),
            created_at=data.get("created_at", 0.0),
            updated_at=data.get("updated_at", 0.0),
        )

    def matches(self, query: str) -> bool:
        """Check if this note matches a search query."""
        q = query.lower()
        return (
            q in self.title.lower()
            or q in self.content.lower()
            or q in self.category.lower()
            or any(q in t.lower() for t in self.tags)
        )


class NotesManager:
    """Manages persistent searchable notes."""

    def __init__(self, path=None):
        self.path = path or profile_root() / "memory" / "notes.json"
        self._notes: Dict[str, Note] = {}
        self._load()

    def _load(self):
        self._loaded = None
        try:
            data = safe_read_json(self.path, default={"notes": []}, required_fields=("notes",),
                                  raise_on_error=True)
            if not isinstance(data["notes"], list):
                raise ValueError("Malformed notes")
            notes = {}
            for entry in data["notes"]:
                if not isinstance(entry, dict) or not {"note_id", "content", "title"} <= entry.keys():
                    raise ValueError("Incomplete note")
                note = Note.from_dict(entry)
                if not entry["note_id"] or note.note_id in notes:
                    raise ValueError("Invalid note identity")
                notes[note.note_id] = note
            self._notes = notes
            self._loaded = data
        except Exception as exc:
            logger.warning("Notes unavailable (%s)", type(exc).__name__)

    def _commit(self, changes, message, note_id):
        with get_file_lock(self.path):
            try:
                if self._loaded is None:
                    raise ValueError("Review damaged notes before editing")
                saved = safe_read_json(self.path, default={"notes": []},
                                       recover_corrupt=False, raise_on_error=True)
                if saved != self._loaded:
                    raise ValueError("Concurrent modification")
                updated = dict(self._notes)
                if changes is None:
                    del updated[note_id]
                else:
                    updated[note_id] = changes
                data = {**saved, "notes": [n.to_dict() for n in updated.values()]}
                if not atomic_write_json(self.path, data, indent=2):
                    raise OSError("Write not acknowledged")
                observed = safe_read_json(self.path, recover_corrupt=False, raise_on_error=True)
                if data != observed:
                    raise OSError("Readback mismatch")
            except Exception as exc:
                logger.error("Note change unverified (%s)", type(exc).__name__)
                return {"success": False, "verified": False, "status": "UNKNOWN",
                        "message": "Could not verify the note change. Reopen notes before retrying."}
            self._notes = updated
            self._loaded = data
            return {"success": True, "verified": True, "note_id": note_id, "message": message}

    def create_note(self, title: str, content: str, category: str = "general", tags: List[str] = None) -> Dict[str, Any]:
        """Create a new note."""
        note = Note(title=title, content=content, category=category, tags=tags or [])
        return self._commit(note, f"Note saved: '{title}'", note.note_id)

    def get_note(self, note_id: str) -> Optional[Note]:
        return self._notes.get(note_id)

    def search_notes(self, query: str) -> List[Note]:
        """Search notes by keyword across title, content, category, tags."""
        return [n for n in self._notes.values() if n.matches(query)]

    def get_recent_notes(self, count: int = 5) -> List[Note]:
        """Get the most recently created/updated notes."""
        sorted_notes = sorted(self._notes.values(), key=lambda n: n.updated_at, reverse=True)
        return sorted_notes[:count]

    def get_notes_by_category(self, category: str) -> List[Note]:
        return [n for n in self._notes.values() if n.category.lower() == category.lower()]

    def update_note(self, note_id: str, title: str = None, content: str = None, category: str = None, tags: List[str] = None) -> Dict[str, Any]:
        note = self._notes.get(note_id)
        if not note:
            return {"success": False, "message": f"Note '{note_id}' not found."}
        note = copy.deepcopy(note)
        if title:
            note.title = title
        if content:
            note.content = content
        if category:
            note.category = category
        if tags is not None:
            note.tags = tags
        note.updated_at = time.time()
        return self._commit(note, f"Note '{note.title}' updated.", note_id)

    def delete_note(self, note_id: str) -> Dict[str, Any]:
        if note_id in self._notes:
            title = self._notes[note_id].title
            return self._commit(None, f"Deleted note: '{title}'", note_id)
        return {"success": False, "message": f"Note '{note_id}' not found."}

    def get_summary(self) -> str:
        if not self._notes:
            return "No notes saved yet."
        lines = []
        for n in sorted(self._notes.values(), key=lambda x: x.updated_at, reverse=True)[:10]:
            dt = datetime.fromtimestamp(n.created_at).strftime("%d %b %H:%M")
            lines.append(f"- [{n.category}] {n.title} ({dt})")
        return f"Notes ({len(self._notes)} total):\n" + "\n".join(lines)


# Global singleton
_NOTES_MANAGER: Optional[NotesManager] = None

def get_notes_manager() -> NotesManager:
    global _NOTES_MANAGER
    path = profile_root() / "memory" / "notes.json"
    if _NOTES_MANAGER is None or _NOTES_MANAGER.path != path:
        _NOTES_MANAGER = NotesManager(path)
    return _NOTES_MANAGER


def notes_manager_tool(
    parameters: Optional[Dict[str, Any]] = None,
    response: Any = None,
    player: Any = None,
    session_memory: Any = None,
    speak: Any = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Standard tool entry point for Notes Manager."""
    params = dict(parameters) if isinstance(parameters, dict) else {}
    if kwargs:
        for k, v in kwargs.items():
            if k not in ("speak", "player", "response", "session_memory") and k not in params:
                params[k] = v

    action = params.get("action", "list").lower()
    mgr = get_notes_manager()

    if action in ("create", "add", "save", "save_note"):
        title = params.get("title", "Untitled Note")
        content = params.get("content", params.get("text", ""))
        category = params.get("category", "general")
        tags = params.get("tags", [])
        return mgr.create_note(title, content, category, tags)

    elif action == "search":
        query = params.get("query", params.get("text", ""))
        results = mgr.search_notes(query)
        if not results:
            return {"success": True, "message": f"No notes found matching '{query}'."}
        msg = f"Found {len(results)} notes:\n" + "\n".join(f"- {n.title}: {n.content[:80]}" for n in results)
        return {"success": True, "message": msg}

    elif action == "list":
        return {"success": True, "message": mgr.get_summary()}

    elif action == "get":
        note_id = params.get("note_id", "")
        note = mgr.get_note(note_id)
        if note:
            return {"success": True, "message": f"{note.title}\n{note.content}", "data": note.to_dict()}
        return {"success": False, "message": f"Note '{note_id}' not found."}

    elif action == "update":
        note_id = params.get("note_id", "")
        return mgr.update_note(note_id, title=params.get("title"), content=params.get("content"), category=params.get("category"), tags=params.get("tags"))

    elif action == "delete":
        note_id = params.get("note_id", "")
        return mgr.delete_note(note_id)

    elif action == "recent":
        count = int(params.get("count", 5))
        notes = mgr.get_recent_notes(count)
        if not notes:
            return {"success": True, "message": "No notes yet."}
        msg = "Recent notes:\n" + "\n".join(f"- {n.title}: {n.content[:60]}" for n in notes)
        return {"success": True, "message": msg}

    return {"success": False, "message": f"Unknown notes action: {action}"}
