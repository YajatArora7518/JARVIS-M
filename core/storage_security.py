# core/storage_security.py
"""Atomic Persistent Storage & Thread-Safe JSON Manager for J.A.R.V.I.S.

Prevents file corruption from partial writes, concurrent access, or abrupt shutdown.
Supports automatic backups, corrupt-file isolation, and thread-safe file locking.
"""

import os
import sys
import json
import time
import uuid
import shutil
import logging
import threading
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("JARVIS.StorageSecurity")

_FILE_LOCKS: Dict[str, threading.RLock] = {}
_META_LOCK = threading.Lock()


def get_file_lock(file_path: str | Path) -> threading.RLock:
    """Returns a re-entrant thread lock keyed by normalized absolute file path."""
    resolved = str(Path(file_path).resolve())
    with _META_LOCK:
        if resolved not in _FILE_LOCKS:
            _FILE_LOCKS[resolved] = threading.RLock()
        return _FILE_LOCKS[resolved]


def atomic_write_json(
    file_path: str | Path,
    data: Any,
    indent: int = 2,
    create_backup: bool = True
) -> bool:
    """Atomically writes JSON data to disk using a temporary file and atomic replace.
    
    Guarantees that readers never observe partially written or corrupt states.
    Creates a .bak fallback file when enabled.
    """
    path = Path(file_path).resolve()
    lock = get_file_lock(path)

    with lock:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = path.parent / f"{path.name}.tmp.{uuid.uuid4().hex[:8]}"

            json_str = json.dumps(data, indent=indent, ensure_ascii=False)
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(json_str)
                f.flush()
                os.fsync(f.fileno())

            # Atomic rename / replace with Windows OneDrive lock resilience
            for attempt in range(5):
                try:
                    os.replace(tmp_path, path)
                    break
                except (PermissionError, OSError) as pe:
                    if attempt < 4:
                        time.sleep(0.05 * (attempt + 1))
                    else:
                        try:
                            shutil.copyfile(tmp_path, path)
                            tmp_path.unlink(missing_ok=True)
                            break
                        except Exception:
                            raise pe

            # If backup requested, create/update .bak
            if create_backup:
                bak_path = path.with_suffix(path.suffix + ".bak")
                try:
                    shutil.copy2(path, bak_path)
                except Exception as be:
                    logger.debug(f"[StorageSecurity] Backup warning for {path.name}: {be}")

            return True

        except Exception as e:
            logger.error(f"[StorageSecurity] Atomic write failed for {path}: {e}")
            try:
                if 'tmp_path' in locals() and tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
            except Exception:
                pass
            raise


def safe_read_json(
    file_path: str | Path,
    default: Any = None,
    recover_corrupt: bool = True
) -> Any:
    """Safely reads and deserializes JSON from disk with thread-safety and corruption recovery.
    
    If the file is corrupted (e.g. invalid JSON), archives the bad file as .corrupt.<timestamp>,
    attempts recovery from .bak, and returns default if recovery fails.
    """
    path = Path(file_path).resolve()
    lock = get_file_lock(path)

    with lock:
        if not path.exists():
            return default if default is not None else {}

        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, ValueError) as err:
            logger.warning(f"[StorageSecurity] JSON corruption detected in {path.name}: {err}")
            if not recover_corrupt:
                return default if default is not None else {}

            # Quarantine corrupt file
            ts = time.strftime("%Y%m%d_%H%M%S")
            corrupt_dest = path.parent / f"{path.name}.corrupt.{ts}"
            try:
                shutil.copy2(path, corrupt_dest)
                logger.warning(f"[StorageSecurity] Quarantined corrupted file to {corrupt_dest.name}")
            except Exception:
                pass

            # Try loading from .bak
            bak_path = path.with_suffix(path.suffix + ".bak")
            if bak_path.exists():
                try:
                    logger.info(f"[StorageSecurity] Attempting recovery from {bak_path.name}...")
                    with open(bak_path, "r", encoding="utf-8") as bf:
                        recovered_data = json.load(bf)
                    # Restore .bak to original file
                    atomic_write_json(path, recovered_data, create_backup=False)
                    logger.info(f"[StorageSecurity] Successfully recovered {path.name} from backup.")
                    return recovered_data
                except Exception as bak_err:
                    logger.error(f"[StorageSecurity] Backup recovery also failed: {bak_err}")

            # Return safe default if backup was unreadable or unavailable
            fallback = default if default is not None else {}
            try:
                atomic_write_json(path, fallback, create_backup=False)
            except Exception:
                pass
            return fallback
        except Exception as e:
            logger.error(f"[StorageSecurity] Unexpected read error for {path}: {e}")
            return default if default is not None else {}
