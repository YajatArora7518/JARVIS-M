# core/storage_security.py
"""Atomic Persistent Storage & Thread-Safe JSON Manager for J.A.R.V.I.S.

Prevents file corruption from partial writes, concurrent access, or abrupt shutdown.
Enforces verified pre-mutation backups, verified quarantine before recovery,
write-protection over unrecovered corrupt files, and sanitized diagnostic logging.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("JARVIS.StorageSecurity")

MAX_TIMESTAMPED_BACKUPS = 10
_FILE_LOCKS: Dict[str, threading.RLock] = {}
_META_LOCK = threading.Lock()
_RECOVERY_ERRORS: Dict[str, Dict[str, Any]] = {}


def _backup_dir_for(path: Path) -> Path:
    return path.parent / ".jarvis_backups" / path.name


def _write_timestamped_backup(path: Path, backup_bytes: bytes, *, schema_version: Optional[int] = None) -> Path:
    """Write a verified timestamped backup snapshot with SHA-256 sidecar and retain last 10."""
    bdir = _backup_dir_for(path)
    bdir.mkdir(parents=True, exist_ok=True)
    digest = _sha256_bytes(backup_bytes)
    ts = time.strftime("%Y%m%d_%H%M%S")
    nonce = uuid.uuid4().hex[:6]
    dest = bdir / f"{ts}_{nonce}.bak"
    tmp = bdir / f"{ts}_{nonce}.bak.tmp"
    _fsync_write_temp(tmp, backup_bytes)
    _parse_json_bytes(tmp.read_bytes())
    _atomic_replace_path(tmp, dest)
    meta = {
        "source_path": str(path),
        "source_name": path.name,
        "created_at": time.time(),
        "created_iso": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "sha256": digest,
        "size_bytes": len(backup_bytes),
        "schema_version": schema_version,
    }
    meta_bytes = json.dumps(meta, indent=2).encode("utf-8")
    _write_verified_bytes_atomic(dest.with_suffix(".bak.meta.json"), meta_bytes)
    # Prune oldest beyond MAX_TIMESTAMPED_BACKUPS
    snaps = sorted(bdir.glob("*.bak"), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in snaps[MAX_TIMESTAMPED_BACKUPS:]:
        try:
            stale.unlink(missing_ok=True)
            stale.with_suffix(".bak.meta.json").unlink(missing_ok=True)
        except OSError as prune_exc:
            logger.debug("operation=storage_backup phase=prune exception_class=%s", type(prune_exc).__name__)
    return dest


def list_backups(file_path: str | Path) -> list[Dict[str, Any]]:
    """List verified timestamped backups (newest first) plus legacy single .bak if present."""
    path = Path(file_path).resolve()
    entries: list[Dict[str, Any]] = []
    bdir = _backup_dir_for(path)
    if bdir.is_dir():
        for bak in sorted(bdir.glob("*.bak"), key=lambda p: p.stat().st_mtime, reverse=True):
            meta_file = bak.with_suffix(".bak.meta.json")
            meta: Dict[str, Any] = {}
            if meta_file.is_file():
                try:
                    meta = json.loads(meta_file.read_text(encoding="utf-8"))
                except (OSError, ValueError, UnicodeError):
                    meta = {}
            if not isinstance(meta, dict):
                meta = {}
            try:
                raw = bak.read_bytes()
                actual_sha = _sha256_bytes(raw)
                _parse_json_bytes(raw)
                expected_sha = meta.get("sha256")
                valid = expected_sha == actual_sha and meta.get("size_bytes") == len(raw)
                entries.append({
                    "path": str(bak),
                    "created_at": meta.get("created_at", bak.stat().st_mtime),
                    "created_iso": meta.get("created_iso", time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(bak.stat().st_mtime))),
                    "sha256": actual_sha,
                    "size_bytes": len(raw),
                    "schema_version": meta.get("schema_version"),
                    "valid": valid,
                })
            except Exception as exc:
                entries.append({
                    "path": str(bak),
                    "created_at": meta.get("created_at", 0.0),
                    "created_iso": meta.get("created_iso", "unknown"),
                    "sha256": meta.get("sha256"),
                    "size_bytes": 0,
                    "schema_version": meta.get("schema_version"),
                    "valid": False,
                    "error": type(exc).__name__,
                })
    legacy_bak = path.with_suffix(path.suffix + ".bak")
    if legacy_bak.is_file():
        try:
            raw = legacy_bak.read_bytes()
            _parse_json_bytes(raw)
            entries.append({
                "path": str(legacy_bak),
                "created_at": legacy_bak.stat().st_mtime,
                "created_iso": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(legacy_bak.stat().st_mtime)),
                "sha256": _sha256_bytes(raw),
                "size_bytes": len(raw),
                "schema_version": None,
                "valid": True,
                "legacy": True,
            })
        except Exception as exc:
            entries.append({
                "path": str(legacy_bak),
                "created_at": 0.0,
                "created_iso": "legacy",
                "sha256": None,
                "size_bytes": 0,
                "valid": False,
                "legacy": True,
                "error": type(exc).__name__,
            })
    return entries


def restore_from_backup(file_path: str | Path, backup_path: Optional[str | Path] = None) -> Dict[str, Any]:
    """Explicitly restore file_path from a verified backup, quarantining any existing damaged file."""
    path = Path(file_path).resolve()
    lock = get_file_lock(path)
    with lock:
        chosen: Optional[Dict[str, Any]] = None
        candidates = list_backups(path)
        if backup_path is not None:
            bp_str = str(Path(backup_path).resolve())
            for item in candidates:
                if str(Path(item["path"]).resolve()) == bp_str:
                    chosen = item
                    break
            if chosen is None:
                raise StorageRecoveryError("BACKUP_NOT_FOUND", f"Backup not found: {backup_path}", path=str(path))
        else:
            for item in candidates:
                if item.get("valid"):
                    chosen = item
                    break
        if chosen is None or not chosen.get("valid"):
            raise StorageRecoveryError("NO_VALID_BACKUP", "No valid backup available for restore.", path=str(path))

        bak_file = Path(chosen["path"])
        raw = bak_file.read_bytes()
        actual_sha = _sha256_bytes(raw)
        if chosen.get("sha256") and actual_sha != chosen["sha256"]:
            raise StorageRecoveryError("BACKUP_CHECKSUM_MISMATCH", "Backup checksum mismatch.", path=str(path))
        parsed = _parse_json_bytes(raw)

        quarantined: Optional[str] = None
        if path.exists():
            try:
                orig = path.read_bytes()
                quarantined = str(_quarantine_corrupt_file(path, orig))
            except Exception as q_exc:
                raise StorageRecoveryError(
                    "QUARANTINE_FAILED",
                    f"Could not preserve existing file before restore: {type(q_exc).__name__}",
                    path=str(path),
                ) from q_exc

        atomic_write_json(path, parsed, create_backup=False, _recovery_restore=True)
        committed = path.read_bytes()
        if committed != json.dumps(parsed, indent=2, ensure_ascii=False).encode("utf-8"):
            raise StorageRecoveryError("RESTORE_UNVERIFIED", path=str(path))
        clear_recovery_error(path)
        return {
            "restored": True,
            "path": str(path),
            "backup_used": str(bak_file),
            "sha256": _sha256_bytes(committed),
            "quarantined_previous": quarantined,
        }


def run_startup_integrity_check(profile_dir: Optional[str | Path] = None) -> Dict[str, Any]:
    """Read-only integrity check over profile JSON files; reports problems without silent overwrites."""
    if profile_dir is None:
        from core.user_storage import profile_root
        root = profile_root()
    else:
        root = Path(profile_dir).resolve()
    issues: list[Dict[str, Any]] = []
    checked = 0
    if root.is_dir():
        for jf in sorted(root.rglob("*.json")):
            if ".jarvis_backups" in jf.parts or jf.name.endswith(".meta.json"):
                continue
            checked += 1
            try:
                raw = jf.read_bytes()
                _parse_json_bytes(raw)
            except Exception as exc:
                issues.append({
                    "path": str(jf),
                    "error": type(exc).__name__,
                    "valid_backups_available": sum(1 for b in list_backups(jf) if b.get("valid")),
                })
    return {
        "profile_root": str(root),
        "checked_files": checked,
        "issues_count": len(issues),
        "issues": issues,
        "ok": len(issues) == 0,
    }


class StorageRecoveryError(OSError):
    """Raised when corrupt storage cannot be recovered or is write-protected."""

    def __init__(
        self,
        code: str,
        message: str = "",
        *,
        path: str = "",
        original_sha256: str = "",
        quarantine_path: Optional[str] = None,
    ) -> None:
        super().__init__(message or code)
        self.code = code
        self.path = path
        self.original_sha256 = original_sha256
        self.quarantine_path = quarantine_path


class RecoveryDict(dict):
    """Dictionary fallback annotated with explicit unrecovered storage state."""

    def __init__(self, initial: Optional[Dict[str, Any]] = None, *, recovery_error: Dict[str, Any]) -> None:
        super().__init__(initial or {})
        self.recovery_error = copy.deepcopy(recovery_error)
        self.degraded = True


class RecoveryList(list):
    """List fallback annotated with explicit unrecovered storage state."""

    def __init__(self, initial: Optional[list] = None, *, recovery_error: Dict[str, Any]) -> None:
        super().__init__(initial or [])
        self.recovery_error = copy.deepcopy(recovery_error)
        self.degraded = True


def get_file_lock(file_path: str | Path) -> threading.RLock:
    """Returns a re-entrant thread lock keyed by normalized absolute file path."""
    resolved = str(Path(file_path).resolve())
    with _META_LOCK:
        if resolved not in _FILE_LOCKS:
            _FILE_LOCKS[resolved] = threading.RLock()
        return _FILE_LOCKS[resolved]


def get_recovery_error(file_path: str | Path) -> Optional[Dict[str, Any]]:
    """Returns recorded unrecovered corruption metadata for file_path, if any."""
    resolved = str(Path(file_path).resolve())
    with _META_LOCK:
        err = _RECOVERY_ERRORS.get(resolved)
        return copy.deepcopy(err) if err is not None else None


def clear_recovery_error(file_path: str | Path) -> None:
    """Clears an explicit recovery block once external remediation is complete."""
    resolved = str(Path(file_path).resolve())
    with _META_LOCK:
        _RECOVERY_ERRORS.pop(resolved, None)


def _record_recovery_error(path: Path, payload: Dict[str, Any]) -> Dict[str, Any]:
    resolved = str(path.resolve())
    entry = dict(payload)
    entry.setdefault("recovery_error", True)
    entry.setdefault("path", resolved)
    entry.setdefault("timestamp", time.time())
    with _META_LOCK:
        _RECOVERY_ERRORS[resolved] = entry
    return copy.deepcopy(entry)


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _parse_json_bytes(raw: bytes) -> Any:
    if not raw or b"\x00" in raw or not raw.strip(b"\x00\r\n\t "):
        raise ValueError("Empty or NUL-contaminated JSON bytes")
    return json.loads(raw.decode("utf-8-sig"))


def _fsync_write_temp(tmp_path: Path, payload: bytes) -> None:
    with open(tmp_path, "wb") as f:
        written = f.write(payload)
        if written != len(payload):
            raise OSError("Incomplete write to staging file")
        f.flush()
        os.fsync(f.fileno())
    # Verify staged bytes on disk match payload digest before atomic replace.
    if _sha256_bytes(tmp_path.read_bytes()) != _sha256_bytes(payload):
        raise OSError("Staged write verification mismatch")


def _atomic_replace_path(src: Path, dst: Path) -> None:
    for attempt in range(5):
        try:
            os.replace(src, dst)
            return
        except OSError:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))


def _write_verified_bytes_atomic(dst: Path, raw_bytes: bytes) -> None:
    tmp_path = dst.parent / f"{dst.name}.tmp.{uuid.uuid4().hex[:8]}"
    try:
        _fsync_write_temp(tmp_path, raw_bytes)
        _atomic_replace_path(tmp_path, dst)
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
        except Exception as cleanup_exc:
            logger.debug("operation=storage_cleanup phase=tmp_unlink outcome=warning exception_class=%s", type(cleanup_exc).__name__)


def atomic_write_json(
    file_path: str | Path,
    data: Any,
    indent: int = 2,
    create_backup: bool = True,
    *,
    _recovery_restore: bool = False,
    allow_overwrite_corrupt: bool = False,
) -> bool:
    """Atomically writes JSON data to disk with serialized locking and pre-mutation backup."""
    path = Path(file_path).resolve()
    lock = get_file_lock(path)
    started = time.monotonic()

    with lock:
        tmp_path: Optional[Path] = None
        bak_tmp: Optional[Path] = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            json_bytes = json.dumps(data, indent=indent, ensure_ascii=False).encode("utf-8")

            existed_before = path.exists()
            bak_path = path.with_suffix(path.suffix + ".bak")
            existing_bytes: Optional[bytes] = None

            if existed_before and not _recovery_restore:
                existing_bytes = path.read_bytes()
                try:
                    _parse_json_bytes(existing_bytes)
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as corrupt_exc:
                    if not allow_overwrite_corrupt:
                        orig_hash = _sha256_bytes(existing_bytes)
                        _record_recovery_error(
                            path,
                            {
                                "error": "CORRUPT_FILE_PROTECTED",
                                "code": "CORRUPT_FILE_PROTECTED",
                                "recovered": False,
                                "preserved": True,
                                "original_sha256": orig_hash,
                                "exception_class": type(corrupt_exc).__name__,
                            },
                        )
                        logger.error(
                            "operation=storage_write phase=prewrite_guard outcome=blocked exception_class=%s elapsed_ms=%.1f",
                            type(corrupt_exc).__name__,
                            (time.monotonic() - started) * 1000.0,
                        )
                        raise StorageRecoveryError(
                            "CORRUPT_FILE_PROTECTED",
                            "Refusing to overwrite unrecovered corrupt JSON file.",
                            path=str(path),
                            original_sha256=orig_hash,
                        ) from corrupt_exc

            # A caller can omit the first snapshot, never the pre-overwrite copy.
            if existed_before and not _recovery_restore:
                if allow_overwrite_corrupt:
                    try:
                        _parse_json_bytes(existing_bytes)
                    except ValueError:
                        _quarantine_corrupt_file(path, existing_bytes)
                        create_backup = False
                    else:
                        create_backup = True
                else:
                    create_backup = True
            # Require verified recovery copy BEFORE mutating an existing valid file.
            if create_backup:
                backup_bytes = existing_bytes if existed_before and existing_bytes is not None else json_bytes
                bak_tmp = bak_path.parent / f"{bak_path.name}.bakstage.{uuid.uuid4().hex[:8]}"
                _fsync_write_temp(bak_tmp, backup_bytes)
                # Validate backup bytes parse cleanly before accepting recovery copy.
                _parse_json_bytes(bak_tmp.read_bytes())

            tmp_path = path.parent / f"{path.name}.tmp.{uuid.uuid4().hex[:8]}"
            _fsync_write_temp(tmp_path, json_bytes)

            if create_backup and bak_tmp is not None:
                _atomic_replace_path(bak_tmp, bak_path)
                bak_tmp = None
                try:
                    previous = _parse_json_bytes(backup_bytes)
                    sv = previous.get("schema_version") if isinstance(previous, dict) else None
                    _write_timestamped_backup(path, backup_bytes, schema_version=sv if isinstance(sv, int) else None)
                except Exception as snap_exc:
                    logger.error(
                        "operation=storage_backup phase=timestamped outcome=error exception_class=%s",
                        type(snap_exc).__name__,
                    )
                    raise StorageRecoveryError(
                        "BACKUP_FAILED",
                        "Failed to create verified timestamped backup; write aborted.",
                        path=str(path),
                    ) from snap_exc

            _atomic_replace_path(tmp_path, path)
            tmp_path = None

            if path.read_bytes() != json_bytes:
                raise StorageRecoveryError("WRITE_UNVERIFIED", path=str(path))

            clear_recovery_error(path)
            return True

        except Exception as e:
            logger.error(
                "operation=storage_write phase=commit outcome=error exception_class=%s elapsed_ms=%.1f",
                type(e).__name__,
                (time.monotonic() - started) * 1000.0,
            )
            raise
        finally:
            for leftover in (tmp_path, bak_tmp):
                if leftover is not None:
                    try:
                        if leftover.exists():
                            leftover.unlink(missing_ok=True)
                    except Exception as ce:
                        logger.debug(
                            "operation=storage_write phase=cleanup outcome=warning exception_class=%s",
                            type(ce).__name__,
                        )


def _quarantine_corrupt_file(path: Path, orig_bytes: bytes) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    corrupt_dest = path.parent / f"{path.name}.corrupt.{ts}.{uuid.uuid4().hex[:6]}"
    orig_hash = _sha256_bytes(orig_bytes)
    shutil.copy2(path, corrupt_dest)
    if not corrupt_dest.exists() or _sha256_bytes(corrupt_dest.read_bytes()) != orig_hash:
        corrupt_dest.unlink(missing_ok=True)
        raise StorageRecoveryError(
            "QUARANTINE_VERIFICATION_FAILED",
            "Quarantine copy could not be verified.",
            path=str(path),
            original_sha256=orig_hash,
        )
    return corrupt_dest


def _recovery_fallback(default: Any, err_info: Dict[str, Any], *, return_error: bool) -> Any:
    if return_error or default is None:
        return dict(err_info)
    if isinstance(default, dict):
        return RecoveryDict(copy.deepcopy(default), recovery_error=err_info)
    if isinstance(default, list):
        return RecoveryList(copy.deepcopy(default), recovery_error=err_info)
    return copy.deepcopy(default)


def safe_read_json(
    file_path: str | Path,
    default: Any = None,
    recover_corrupt: bool = True,
    *,
    return_error: bool = False,
    raise_on_error: bool = False,
    required_fields: tuple[str, ...] = (),
) -> Any:
    """Safely reads JSON from disk, preserving corrupt files when recovery cannot be verified."""
    path = Path(file_path).resolve()
    lock = get_file_lock(path)
    started = time.monotonic()

    with lock:
        if not path.exists():
            clear_recovery_error(path)
            return copy.deepcopy(default) if default is not None else {}

        try:
            raw_bytes = path.read_bytes()
        except Exception as exc:
            err_info = _record_recovery_error(
                path,
                {
                    "error": "READ_FAILED",
                    "code": "READ_FAILED",
                    "recovered": False,
                    "preserved": path.exists(),
                    "degraded": True,
                    "exception_class": type(exc).__name__,
                },
            )
            logger.error(
                "operation=storage_read phase=read_bytes outcome=error exception_class=%s elapsed_ms=%.1f",
                type(exc).__name__,
                (time.monotonic() - started) * 1000.0,
            )
            if raise_on_error:
                raise StorageRecoveryError("READ_FAILED", path=str(path)) from exc
            return _recovery_fallback(default, err_info, return_error=return_error)

        try:
            parsed = _parse_json_bytes(raw_bytes)
            if required_fields and (not isinstance(parsed, dict) or not set(required_fields) <= parsed.keys()):
                raise ValueError("Missing required fields")
            clear_recovery_error(path)
            return parsed
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as err:
            orig_hash = _sha256_bytes(raw_bytes)
            logger.warning(
                "operation=storage_read phase=parse outcome=corrupt exception_class=%s",
                type(err).__name__,
            )
            if not recover_corrupt:
                err_info = _record_recovery_error(
                    path,
                    {
                        "error": "CORRUPT_UNRECOVERED",
                        "code": "CORRUPT_UNRECOVERED",
                        "recovered": False,
                        "preserved": True,
                        "degraded": True,
                        "original_sha256": orig_hash,
                        "exception_class": type(err).__name__,
                    },
                )
                if raise_on_error:
                    raise StorageRecoveryError("CORRUPT_UNRECOVERED", path=str(path), original_sha256=orig_hash) from err
                return copy.deepcopy(default) if default is not None else {}

            # 1. Require verified quarantine copy BEFORE any mutation of `path`.
            try:
                corrupt_dest = _quarantine_corrupt_file(path, raw_bytes)
            except Exception as q_err:
                err_info = _record_recovery_error(
                    path,
                    {
                        "error": "QUARANTINE_FAILED",
                        "code": "QUARANTINE_FAILED",
                        "recovered": False,
                        "preserved": True,
                        "degraded": True,
                        "original_sha256": orig_hash,
                        "exception_class": type(q_err).__name__,
                    },
                )
                logger.error(
                    "operation=storage_read phase=quarantine outcome=error exception_class=%s elapsed_ms=%.1f",
                    type(q_err).__name__,
                    (time.monotonic() - started) * 1000.0,
                )
                if raise_on_error:
                    raise StorageRecoveryError(
                        "QUARANTINE_FAILED",
                        "Failed to quarantine corrupt JSON; original file preserved.",
                        path=str(path),
                        original_sha256=orig_hash,
                    ) from q_err
                return _recovery_fallback(default, err_info, return_error=return_error)

            # 2. Validate backup before restoring.
            bak_path = path.with_suffix(path.suffix + ".bak")
            candidates = [item for item in list_backups(path) if item["valid"]]
            if not candidates:
                err_info = _record_recovery_error(
                    path,
                    {
                        "error": "BACKUP_MISSING",
                        "code": "BACKUP_MISSING",
                        "recovered": False,
                        "preserved": True,
                        "degraded": True,
                        "original_sha256": orig_hash,
                        "quarantine_path": str(corrupt_dest),
                    },
                )
                if raise_on_error:
                    raise StorageRecoveryError(
                        "BACKUP_MISSING",
                        "No backup available; original corrupt file preserved.",
                        path=str(path),
                        original_sha256=orig_hash,
                        quarantine_path=str(corrupt_dest),
                    )
                return _recovery_fallback(default, err_info, return_error=return_error)

            try:
                for item in candidates:
                    try:
                        raw = Path(item["path"]).read_bytes()
                        if _sha256_bytes(raw) != item["sha256"]:
                            continue
                        recovered_data = _parse_json_bytes(raw)
                        if isinstance(default, (dict, list)) and not isinstance(recovered_data, type(default)):
                            continue
                        if required_fields and (not isinstance(recovered_data, dict) or not set(required_fields) <= recovered_data.keys()):
                            continue
                    except (OSError, ValueError):
                        continue
                    break
                else:
                    raise ValueError("No compatible snapshot")
                atomic_write_json(path, recovered_data, create_backup=False, _recovery_restore=True)
                logger.warning("operation=storage_read outcome=restored original_preserved=true")
                clear_recovery_error(path)
                logger.info(
                    "operation=storage_read phase=restore_backup outcome=recovered elapsed_ms=%.1f",
                    (time.monotonic() - started) * 1000.0,
                )
                return recovered_data
            except Exception as bak_err:
                err_info = _record_recovery_error(
                    path,
                    {
                        "error": "BACKUP_INVALID",
                        "code": "BACKUP_INVALID",
                        "recovered": False,
                        "preserved": True,
                        "degraded": True,
                        "original_sha256": orig_hash,
                        "quarantine_path": str(corrupt_dest),
                        "exception_class": type(bak_err).__name__,
                    },
                )
                logger.error(
                    "operation=storage_read phase=restore_backup outcome=error exception_class=%s elapsed_ms=%.1f",
                    type(bak_err).__name__,
                    (time.monotonic() - started) * 1000.0,
                )
                if raise_on_error:
                    raise StorageRecoveryError(
                        "BACKUP_INVALID",
                        "Backup recovery failed; original corrupt file preserved.",
                        path=str(path),
                        original_sha256=orig_hash,
                        quarantine_path=str(corrupt_dest),
                    ) from bak_err
                return _recovery_fallback(default, err_info, return_error=return_error)


def read_store_section(path, section, kind, required_key):
    """Reject malformed nested records before a read-modify-write operation."""
    data = safe_read_json(path, default={section: kind(), "schema_version": 1},
                          required_fields=(section,), raise_on_error=True)
    records = data[section]
    if not isinstance(records, kind):
        raise StorageRecoveryError("INVALID_SECTION", path=str(path))
    for record in records.values() if kind is dict else records:
        if not isinstance(record, dict) or required_key not in record:
            raise StorageRecoveryError("INVALID_RECORD", path=str(path))
    return data
