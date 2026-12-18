import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import psutil

from tools.phase1_test_runner import ProgressLedger, poll_descendants, run_status


def test_progress_reader_lock_is_retried_without_truncation(tmp_path, monkeypatch):
    ledger = ProgressLedger(tmp_path)
    ledger.path.write_text("{}")
    replace = Path.replace
    attempts = []
    def locked_once(source, target):
        if target != ledger.path:
            return replace(source, target)
        attempts.append(target)
        assert target.read_text() == "{}"
        if len(attempts) == 1:
            raise PermissionError("reader active")
        return replace(source, target)
    # The isolated pytest runner publishes its own checkpoints between phases.
    with monkeypatch.context() as scoped:
        scoped.setattr(Path, "replace", locked_once)
        ledger.publish(SimpleNamespace(items=[], reports=[], errors=[]), completed=True)
    assert len(attempts) == 2
    assert json.loads(ledger.path.read_text())["completed"]


def test_checkpoint_batches_progress_but_keeps_failures_and_final_reports(tmp_path):
    ledger = ProgressLedger(tmp_path)
    evidence = SimpleNamespace(items=["one"], reports=["setup"], errors=[])
    with patch("tools.phase1_test_runner.time.monotonic", return_value=1):
        ledger.publish(evidence)
        evidence.reports.append("call")
        ledger.publish(evidence)
        assert json.loads(ledger.path.read_text())["reports"] == ["setup"]
        evidence.errors.append("failure")
        ledger.publish(evidence, force=True)
        assert json.loads(ledger.path.read_text())["collection_errors"] == ["failure"]
        evidence.reports.append("teardown")
        ledger.publish(evidence, completed=True)
        data = json.loads(ledger.path.read_text())
        assert data["completed"] and data["reports"] == evidence.reports


def test_snapshot_error_is_reported_and_next_poll_recovers():
    owner = Mock()
    error = OSError("low commit")
    error.winerror = 1455
    helper = SimpleNamespace(pid=123, create_time=lambda: 1, name=lambda: "helper")
    owner.children.side_effect = [error, [helper]]
    tracked = {}
    issue = poll_descendants(owner, tracked, psutil)
    assert issue == ("OSError", 1455)
    assert poll_descendants(owner, tracked, psutil) is None
    assert tracked == {(123, 1): (helper, "helper")}
    assert run_status(dict(timeout=False, exit_code=0, cleanup_errors=[issue])) == 1


def test_expired_helper_does_not_disable_sibling_tracking():
    expired = Mock(pid=123)
    expired.create_time.side_effect = psutil.NoSuchProcess(123)
    sibling = SimpleNamespace(pid=124, create_time=lambda: 2, name=lambda: "live")
    owner = Mock()
    owner.children.return_value = [expired, sibling]
    tracked = {}
    assert poll_descendants(owner, tracked, psutil) is None
    assert tracked == {(124, 2): (sibling, "live")}
