"""One durable reservation per meaningful revision, shared across UI refreshes."""
import hashlib
import threading
import time
from datetime import datetime

from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root

_lock = threading.RLock()
_quiet_until = 0.
speaking = False
typing = False


def interaction(seconds=20):
    global _quiet_until
    _quiet_until = max(_quiet_until, time.monotonic()+seconds)


def busy():
    return speaking or typing or time.monotonic() < _quiet_until


def key(item):
    parts = [item.get(k) for k in ("account","mid","kind","fingerprint","day","clock")]
    if not parts[1] and not parts[3]:
        parts.append(item.get("subject"))
    return hashlib.sha256(repr(parts).encode()).hexdigest()


def _path():
    return profile_root() / "memory" / "mail_announcements.json"


def _write(data):
    if not atomic_write_json(_path(),data):
        raise OSError("Announcement reservation unavailable")


def _read():
    data = safe_read_json(_path(),default=None) if _path().exists() else {}
    if not isinstance(data,dict) or any(k in data for k in ("error","error_code","recovery_error")) or data.get("ok") is False:
        raise ValueError("Announcement ledger unavailable")
    return data


def change(items, state, until=0):
    with _lock:
        data = _read()
        for item in items:
            data[key(item)] = [state,until]
        _write(data)


def urgent(item, now):
    if not item.get("suggested") or item.get("issues") or not item.get("clock") or not item.get("day"):
        return False
    try:
        due = datetime.fromisoformat(item["day"]+"T"+item["clock"])
        if due.tzinfo is None:
            due = due.replace(tzinfo=now.tzinfo)
        return 0 < (due-now).total_seconds() <= 86400
    except (ValueError,TypeError):
        return False


def release_unplayed(reservation):
    if reservation:
        with _lock:
            data = _read()
            if data.get("voice")==reservation:
                data.pop("voice")
                _write(data)


def reserve_voice():
    with _lock:
        if busy():
            return False
        data = _read()
        now = time.time()
        if now-data.get("voice",0) < 1800:
            return False
        data["voice"] = now
        _write(data)
        return now


def reserve(items, now, can_speak=False):
    with _lock:
        if busy():
            return [], False
        data = _read()
        ts = now.timestamp()
        recent = [t for t in data.get("posts",[]) if ts-t < 3600]
        if len(recent) >= 5:
            return [], False
        batch = []
        for item in items:
            k = key(item)
            state,until = data.get(k,["new",0])
            if state in ("new","snoozed") and ts >= until:
                data[k] = ["posted",ts]
                batch.append(item)
        if not batch:
            return [], False
        data["posts"] = recent + [ts]
        voice = can_speak and ts-data.get("voice",0) >= 1800 and any(urgent(i,now) for i in batch)
        if voice:
            data["voice"] = ts
        _write(data)
        return batch,voice


def summary(batch):
    if len(batch)>1:
        return f"{len(batch)} new important emails. Open College for details."
    item = batch[0]
    topic = item.get("kind") or "Update"
    return " · ".join(str(v) for v in [topic.title(),item.get("subject"),item.get("day"),item.get("clock"),item.get("method")] if v)


def pending(batch):
    with _lock:
        data = _read()
        for item in batch:
            k = key(item)
            if data.get(k,[None])[0]=="posted":
                data[k]=["pending",0]  # text remains available, never replay automatically
        _write(data)
