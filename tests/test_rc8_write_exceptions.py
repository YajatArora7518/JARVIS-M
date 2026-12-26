"""Dedicated fault-injection tests for rc.7 P1-1-01 critical.csv exception write paths (hardened in rc.9).

Covers:
  - actions/screen_processor.py (_get_camera_index -> shared atomic_write_json with backup & lock)
  - actions/college_intelligence.py (download_attachment -> temp+fsync+SHA-256+os.replace + retry repair)
  - actions/search_preferences.py (update_search_preferences -> atomic_write_json .bak + raw .json.corrupt copy)
  - core/privacy_audit.py (record_privacy_event -> atomic os.replace rotation without unlink loss window + fsync)
"""

from __future__ import annotations

import base64
import json
import os
import sys
import threading
import types
from pathlib import Path
from unittest.mock import patch

import pytest


def test_screen_processor_camera_index_uses_shared_atomic_backup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """actions/screen_processor.py — saves via shared atomic_write_json creating verified timestamped backup."""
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

    idx = sp._get_camera_index()
    assert idx == 0
    saved = json.loads(runtime_path.read_text(encoding="utf-8"))
    assert saved == {"camera_index": 0, "existing_key": "keep-me"}
    # Shared writer creates backup (.bak or .backups/...)
    backups = list(tmp_path.rglob("*.bak"))
    assert len(backups) >= 1
    assert list(tmp_path.glob("*.tmp")) == []


def test_screen_processor_camera_index_preserves_existing_on_replace_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """actions/screen_processor.py — if os.replace fails, original runtime.json stays intact."""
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

    orig_replace = os.replace

    def _boom_replace(src, dst):
        if Path(dst).resolve() == runtime_path.resolve():
            raise PermissionError("simulated replace failure")
        return orig_replace(src, dst)

    with patch("os.replace", side_effect=_boom_replace):
        sp._get_camera_index()

    assert json.loads(runtime_path.read_text(encoding="utf-8")) == original


def test_screen_processor_camera_index_refuses_corrupt_runtime_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """actions/screen_processor.py — invalid existing runtime.json is preserved untouched."""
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


def test_college_download_attachment_atomic_and_repairs_corrupt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """actions/college_intelligence.py — temp+fsync+SHA-256+os.replace prevents partial files and repairs corrupt cache."""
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

    orig_replace = os.replace

    def _fail_replace(src, dst):
        if str(dst).endswith(".pdf"):
            raise OSError("ENOSPC simulated during replace")
        return orig_replace(src, dst)

    with patch("actions.college_intelligence.os.replace", side_effect=_fail_replace):
        with pytest.raises(OSError, match="ENOSPC"):
            ci.download_attachment("msg-1", 0)

    # No partial PDF and no leftover .tmp file
    assert list((store_dir / "data" / "college_documents").rglob("*.pdf")) == []
    assert list((store_dir / "data" / "college_documents").rglob("*.tmp")) == []

    # Normal write succeeds atomically
    entry = ci.download_attachment("msg-1", 0)
    target = store_dir / entry["path"]
    assert target.read_bytes() == pdf_bytes

    # Simulate pre-existing truncated/corrupt file on disk -> retry repairs it automatically!
    target.write_bytes(pdf_bytes[:8])
    entry2 = ci.download_attachment("msg-1", 0)
    assert (store_dir / entry2["path"]).read_bytes() == pdf_bytes


def test_search_preferences_one_time_backup_and_disk_full(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """actions/search_preferences.py — valid .json.bak refreshed by atomic_write_json; raw .json.corrupt guarded."""
    from actions import search_preferences as sp

    cfg_path = tmp_path / "search_preferences.json"
    monkeypatch.setattr(sp, "_settings_paths", lambda: (cfg_path, None))

    sp.update_search_preferences(global_settings={"default_engine": "google"})
    sp.update_search_preferences(global_settings={"default_engine": "bing"})
    bak_path = cfg_path.with_suffix(".json.bak")
    assert bak_path.exists()
    bak_first = bak_path.read_text(encoding="utf-8")
    assert '"google"' in bak_first

    sp.update_search_preferences(global_settings={"default_engine": "duckduckgo"})
    assert '"bing"' in bak_path.read_text(encoding="utf-8")
    assert bak_path.read_text(encoding="utf-8") != bak_first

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

    recovered = sp.update_search_preferences(global_settings={"default_engine": "google"})
    assert recovered["global"]["default_engine"] == "google"
    assert cfg_path.with_suffix(".json.corrupt").read_text(encoding="utf-8") == "{corrupt"


def test_privacy_audit_atomic_rotation_preserves_previous_backup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """core/privacy_audit.py — os.replace rotation preserves existing .jsonl.1 if replace fails."""
    from core import privacy_audit as pa

    log_path = tmp_path / "privacy_audit.jsonl"
    monkeypatch.setattr(pa, "audit_log_path", lambda: log_path)
    monkeypatch.setattr(pa, "_MAX_ENTRIES_BYTES", 50)

    pa.record_privacy_event("TEST_ONE", service="unit", outcome="OK")
    pa.record_privacy_event("TEST_TWO", service="unit", outcome="OK", reason="trigger rotate" * 5)
    rotated = log_path.with_suffix(".jsonl.1")
    assert rotated.exists()
    assert "TEST_ONE" in rotated.read_text(encoding="utf-8")

    # Simulate os.replace failing during rotation -> existing .jsonl.1 MUST survive!
    def _fail_replace(src, dst):
        if Path(dst) == rotated:
            raise PermissionError("simulated replace failure")
        return os.replace(src, dst)

    with patch("core.privacy_audit.os.replace", side_effect=_fail_replace):
        pa.record_privacy_event("TEST_THREE", service="unit", outcome="OK")
    assert rotated.exists()
    assert "TEST_ONE" in rotated.read_text(encoding="utf-8")
    assert "TEST_THREE" in log_path.read_text(encoding="utf-8")

    # Simulate write OSError: logged as warning and returned without raising
    orig_open = Path.open

    def _fail_open(self: Path, mode="r", *a, **kw):
        if self == log_path and "a" in mode:
            raise OSError("ENOSPC simulated")
        return orig_open(self, mode, *a, **kw)

    with patch.object(Path, "open", _fail_open):
        entry = pa.record_privacy_event("TEST_FAIL", service="unit", outcome="OK")
    assert entry["event_type"] == "TEST_FAIL"
