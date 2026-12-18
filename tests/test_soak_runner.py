"""Tests for tools/soak_acceptance_runner.py (sandbox-safe)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import soak_acceptance_runner as soak


class _FakeProc:
    def __init__(self, pid: int = 44556, exit_after_polls: int | None = None, exit_code: int = 0) -> None:
        self.pid = pid
        self._polls = 0
        self._exit_after = exit_after_polls
        self._rc = exit_code
        self._terminated = False

    def poll(self):
        self._polls += 1
        if self._terminated:
            return self._rc
        if self._exit_after is not None and self._polls >= self._exit_after:
            return self._rc
        return None

    def terminate(self):
        self._terminated = True

    def kill(self):
        self._terminated = True

    def wait(self, timeout=None):
        self._terminated = True
        return self._rc


class _FakePsProcess:
    def __init__(self, fake_proc: _FakeProc, ctime: float = 1700000000.0) -> None:
        self._proc = fake_proc
        self.pid = fake_proc.pid
        self._ctime = ctime

    def is_running(self):
        return self._proc.poll() is None

    def create_time(self):
        return self._ctime

    def memory_info(self):
        return SimpleNamespace(rss=210 * 1024 * 1024, vms=420 * 1024 * 1024)

    def num_threads(self):
        return 18

    def children(self, recursive=True):
        return []


def test_soak_runner_bounded_synthetic_run_records_honest_incomplete(tmp_path):
    fake_exe = tmp_path / "JarvisCandidate.exe"
    fake_exe.write_bytes(b"MZ_CANDIDATE_BINARY_FIXTURE")
    report_out = tmp_path / "soak_report.json"

    fake_proc = _FakeProc(pid=44556)
    fake_ps = _FakePsProcess(fake_proc)
    called = {"interact": 0, "shutdown": 0}

    def _interact(proc, iso_root):
        called["interact"] += 1
        assert proc.poll() is None
        return {"navigated": True}

    def _shutdown(proc, iso_root):
        called["shutdown"] += 1
        proc.terminate()
        rc = proc.wait(timeout=5)
        return {"clean_exit_code": rc}

    with patch.object(soak.subprocess, "Popen", return_value=fake_proc), \
         patch.object(soak.psutil, "Process", return_value=fake_ps), \
         patch.object(soak.psutil, "process_iter", return_value=[]), \
         patch.object(soak, "query_windows_crash_events", return_value=[]):
        soak.run_soak_acceptance(
            fake_exe,
            duration_sec=0.8,
            interval_sec=0.2,
            report_path=report_out,
            readiness_timeout_sec=1.0,
            interaction_hook=_interact,
            shutdown_hook=_shutdown,
        )

    assert report_out.is_file()
    loaded = json.loads(report_out.read_text(encoding="utf-8"))
    assert loaded["sha256_unchanged"] is True
    assert loaded["qualifies_7200s_soak"] is False
    assert loaded["soak_status"] == "INCOMPLETE_BOUNDED_RUN"
    assert loaded["sample_count"] >= 2
    assert loaded["sample_gaps"] == []
    assert loaded["interaction_result"] == {"navigated": True}
    assert called == {"interact": 1, "shutdown": 1}
    assert loaded["orphans"] == []


def test_soak_runner_detects_early_exit(tmp_path):
    fake_exe = tmp_path / "JarvisCandidate.exe"
    fake_exe.write_bytes(b"MZ_CANDIDATE_BINARY_FIXTURE")
    fake_proc = _FakeProc(pid=44557, exit_after_polls=1, exit_code=7)
    fake_ps = _FakePsProcess(fake_proc)

    with patch.object(soak.subprocess, "Popen", return_value=fake_proc), \
         patch.object(soak.psutil, "Process", return_value=fake_ps), \
         patch.object(soak.psutil, "process_iter", return_value=[]), \
         patch.object(soak, "query_windows_crash_events", return_value=[]):
        res = soak.run_soak_acceptance(
            fake_exe,
            duration_sec=2.0,
            interval_sec=0.2,
            readiness_timeout_sec=0.5,
        )
    assert res["early_exit_code"] == 7
    assert res["qualifies_7200s_soak"] is False
    assert res["soak_status"] == "INCOMPLETE_BOUNDED_RUN"
