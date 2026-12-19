"""Dedicated fault-injection tests for rc.7 P1-1-01 critical.csv exception write paths.

Covers the non-migrated critical write exceptions WITHOUT modifying production source or rebuilding:
  - actions/screen_processor.py:205 (_get_camera_index -> runtime.json.tmp / replace)
  - actions/college_intelligence.py:727 (download_attachment -> direct path.write_bytes)
  - actions/search_preferences.py:166 (update_search_preferences -> one-time backup.write_bytes + atomic_write_json)
  - core/privacy_audit.py:70,74,75 (record_privacy_event -> unlink .jsonl.1, replace, append JSONL)

Each test proves the actual current behavior under mid-write, disk-full, permission, or corruption faults
and explicitly flags whether a shared backup / atomic write guarantee is present or missing.
"""

from __future__ import annotations

import base64
import json
import sys
import types
from pathlib import Path
from unittest.mock import patch

import pytest


def test_screen_processor_camera_index_preserves_existing_on_replace_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """actions/screen_processor.py:205 — temp+replace preserves old runtime.json on replace OSError,
    but leaves a .tmp orphan and has NO shared timestamped backup."""
    from actions import screen_processor as sp

    fake_api_cfg = tmp_path / "api_config.json"
    runtime_path = tmp_path / "runtime.json"
    original = {"camera_index": 2, "existing_key": "keep-me"}
    runtime_path.write_text(json.dumps(original), encoding="utf-8")
    monkeypatch.setattr(sp, "API_CONFIG_PATH", fake_api_cfg)

    class _FakeFrame:
        size = 10

    class _FakeCap:
        def __init__(self, _idx: int, *_a):
            pass
        def isOpened(self) -> bool:
            return True
        def read(self):
            return True, _FakeFrame()
        def release(self) -> None:
            pass

    fake_cv2 = types.SimpleNamespace(VideoCapture=_FakeCap, CAP_DSHOW=0)
    monkeypatch.setattr("config.get_runtime_config", lambda: {})
    monkeypatch.setattr(sp, "cv2", fake_cv2, raising=False)
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2)

    orig_replace = Path.replace

    def _boom_replace(self: Path, target):
        if self == runtime_path.with_suffix(".tmp"):
            raise PermissionError("simulated replace failure")
        return orig_replace(self, target)

    with patch.object(Path, "replace", _boom_replace):
        idx = sp._get_camera_index()

    assert idx == 0
    # Original JSON preserved intact
    assert json.loads(runtime_path.read_text(encoding="utf-8")) == original
    # Documented limitation: no shared backup created and .tmp orphan remains
    backups = list(tmp_path.glob("runtime*.bak*"))
    assert backups == []
    assert runtime_path.with_suffix(".tmp").exists()


def test_screen_processor_camera_index_refuses_corrupt_runtime_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """actions/screen_processor.py:205 — invalid existing runtime.json is preserved (not overwritten or quarantined)."""
    from actions import screen_processor as sp

    fake_api_cfg = tmp_path / "api_config.json"
    runtime_path = tmp_path / "runtime.json"
    runtime_path.write_text("{truncated", encoding="utf-8")
    monkeypatch.setattr(sp, "API_CONFIG_PATH", fake_api_cfg)

    class _FakeFrame:
        size = 10

    class _FakeCap:
        def __init__(self, _idx: int, *_a):
            pass
        def isOpened(self) -> bool:
            return True
        def read(self):
            return True, _FakeFrame()
        def release(self) -> None:
            pass

    fake_cv2 = types.SimpleNamespace(VideoCapture=_FakeCap, CAP_DSHOW=0)
    monkeypatch.setattr("config.get_runtime_config", lambda: {})
    monkeypatch.setattr(sp, "cv2", fake_cv2, raising=False)
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2)

    sp._get_camera_index()
    assert runtime_path.read_text(encoding="utf-8") == "{truncated"
    assert list(tmp_path.glob("*.corrupt*")) == []


def test_college_download_attachment_partial_write_risk_documented(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """actions/college_intelligence.py:727 — direct path.write_bytes leaves a partial file on mid-write failure,
    and a retry sees path.exists() == True so it skips rewriting the truncated file."""
    from actions.college_intelligence import CollegeIntelligence

    pdf_bytes = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
    encoded = base64.urlsafe_b64encode(pdf_bytes).decode("ascii")

    class _FakeGmail:
        def api(self, _method, _endpoint, _email):
            return {"data": encoded}

    store_dir = tmp_path / "college"
    store_dir.mkdir(parents=True)
    ci = CollegeIntelligence.__new__(CollegeIntelligence)
    ci.root = store_dir
    ci.gmail = _FakeGmail()
    import threading
    ci.lock = threading.RLock()
    state = {
        "notices": {
            "msg-1": {
                "subject": "Test Notice",
                "category": "assignment",
                "extraction_status": "EXTRACTED",
                "attachments": [
                    {
                        "filename": "notes.pdf",
                        "size": len(pdf_bytes),
                        "attachment_id": "att_123",
                    }
                ],
                "downloads": [],
            }
        }
    }
    monkeypatch.setattr(ci, "permitted", lambda *a, **kw: True)
    monkeypatch.setattr(ci, "config", lambda: {"email": "student@example.edu"})
    monkeypatch.setattr(ci, "state", lambda: state)
    monkeypatch.setattr(ci, "save", lambda s: state.update(s))

    def _partial_write(self: Path, data: bytes):
        # Simulate crash / disk full after writing only first 8 bytes
        with self.open("wb") as fh:
            fh.write(data[:8])
        raise OSError("ENOSPC simulated mid-write")

    with patch.object(Path, "write_bytes", _partial_write):
        with pytest.raises(OSError, match="ENOSPC"):
            ci.download_attachment("msg-1", 0)

    written = list((store_dir / "data" / "college_documents").rglob("*.pdf"))
    assert len(written) == 1
    assert written[0].read_bytes() == pdf_bytes[:8]  # partial file left on disk!

    # Retry succeeds WITHOUT repairing the truncated file because `if not path.exists():` skips write
    entry = ci.download_attachment("msg-1", 0)
    assert entry["original_filename"] == "notes.pdf"
    assert (store_dir / entry["path"]).read_bytes() == pdf_bytes[:8]


def test_search_preferences_one_time_backup_and_disk_full(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """actions/search_preferences.py:166 — verifies valid backup is written once (stale after subsequent writes),
    and a corrupt-file update quarantines to .json.corrupt before calling atomic_write_json."""
    from actions import search_preferences as sp

    cfg_path = tmp_path / "search_preferences.json"
    monkeypatch.setattr(sp, "_settings_paths", lambda: (cfg_path, None))

    # Initial valid write
    sp.update_search_preferences(global_settings={"default_engine": "google"})
    # Second write creates .json.bak once
    sp.update_search_preferences(global_settings={"default_engine": "bing"})
    bak_path = cfg_path.with_suffix(".json.bak")
    assert bak_path.exists()
    bak_first = bak_path.read_text(encoding="utf-8")
    assert '"google"' in bak_first

    # Third write refreshes .json.bak to previous valid version ("bing") via atomic_write_json override
    sp.update_search_preferences(global_settings={"default_engine": "duckduckgo"})
    assert '"bing"' in bak_path.read_text(encoding="utf-8")
    assert bak_path.read_text(encoding="utf-8") != bak_first

    # Simulate corrupt current file; backup.write_bytes failure aborts BEFORE overwriting cfg_path
    cfg_path.write_text("{corrupt", encoding="utf-8")
    orig_wb = Path.write_bytes

    def _fail_backup(self: Path, data: bytes):
        if self.name.endswith(".json.corrupt"):
            raise OSError("simulated disk full during corrupt copy")
        return orig_wb(self, data)

    with patch.object(Path, "write_bytes", _fail_backup):
        with pytest.raises(OSError, match="simulated disk full"):
            sp.update_search_preferences(global_settings={"default_engine": "google"})
    assert cfg_path.read_text(encoding="utf-8") == "{corrupt"

    # Normal recovery path quarantines to .json.corrupt and replaces cleanly
    recovered = sp.update_search_preferences(global_settings={"default_engine": "google"})
    assert recovered["global"]["default_engine"] == "google"
    assert cfg_path.with_suffix(".json.corrupt").read_text(encoding="utf-8") == "{corrupt"


def test_privacy_audit_rotation_and_write_error_handling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """core/privacy_audit.py:70,74,75 — rotation unlinks .jsonl.1 before replace; write error is logged not raised."""
    from core import privacy_audit as pa

    log_path = tmp_path / "privacy_audit.jsonl"
    monkeypatch.setattr(pa, "audit_log_path", lambda: log_path)
    monkeypatch.setattr(pa, "_MAX_ENTRIES_BYTES", 50)

    # First append succeeds
    pa.record_privacy_event("TEST_ONE", service="unit", outcome="OK")
    assert log_path.exists()
    first_lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(first_lines) == 1

    # Exceed threshold -> rotate to .jsonl.1
    pa.record_privacy_event("TEST_TWO", service="unit", outcome="OK", reason="trigger rotate" * 5)
    rotated = log_path.with_suffix(".jsonl.1")
    assert rotated.exists()
    assert "TEST_ONE" in rotated.read_text(encoding="utf-8")
    assert "TEST_TWO" in log_path.read_text(encoding="utf-8")

    # Simulate unlink of old .jsonl.1 succeeding then replace failing -> .jsonl.1 lost!
    orig_replace = Path.replace

    def _fail_rotate(self: Path, target):
        if self == log_path and target == rotated:
            raise PermissionError("simulated replace error after unlink")
        return orig_replace(self, target)

    with patch.object(Path, "replace", _fail_rotate):
        pa.record_privacy_event("TEST_THREE", service="unit", outcome="OK")
    assert not rotated.exists()  # documented race/loss window on unlink-before-replace
    assert "TEST_THREE" in log_path.read_text(encoding="utf-8")

    # Simulate write OSError: swallowed with warning log, caller still receives entry dict
    orig_open = Path.open

    def _fail_open(self: Path, mode="r", *a, **kw):
        if self == log_path and "a" in mode:
            raise OSError("ENOSPC simulated")
        return orig_open(self, mode, *a, **kw)

    with patch.object(Path, "open", _fail_open):
        entry = pa.record_privacy_event("TEST_FAIL", service="unit", outcome="OK")
    assert entry["event_type"] == "TEST_FAIL"
