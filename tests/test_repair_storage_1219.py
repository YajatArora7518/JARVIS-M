"""Disposable data only. No Windows profile or account required."""
import errno
import json
import os
import stat
from pathlib import Path

import pytest
from core import storage_security as storage


def test_missing_field_and_bad_latest_snapshot(tmp_path):
    path = tmp_path / "prefs.json"
    for version in range(3):
        storage.atomic_write_json(path, {"revision": version}, create_backup=False)
    latest = storage.list_backups(path)[0]
    assert not latest.get("legacy")
    Path(latest["path"]).write_bytes(b'{"revision": 9}')
    assert not storage.list_backups(path)[0]["valid"]
    path.write_bytes(b"{}")
    assert storage.safe_read_json(path, {}, required_fields=("revision",)) == {"revision": 0}
    assert json.loads(path.read_bytes()) == {"revision": 0}
    assert any(p.read_bytes() == b"{}" for p in tmp_path.glob("*.corrupt.*"))


@pytest.mark.parametrize("bad", [b"[]", b"{}", b"corrupt", None])
def test_missing_or_invalid_metadata_is_untrusted(tmp_path, bad):
    path = tmp_path / "notes.json"
    storage.atomic_write_json(path, {"note": 1})
    snap = Path(storage.list_backups(path)[0]["path"])
    meta = snap.with_suffix(".bak.meta.json")
    if bad is None:
        meta.unlink()
    else:
        meta.write_bytes(bad)
    assert not storage.list_backups(path)[0]["valid"]
    with pytest.raises(storage.StorageRecoveryError):
        storage.restore_from_backup(path, snap)


@pytest.mark.parametrize("fault", ["quota", "rename", "backup", "readonly"])
def test_failure_preserves_original(tmp_path, monkeypatch, fault):
    path = tmp_path / "state.json"
    data = b'{"revision": 1}'
    path.write_bytes(data)
    stage, replace = storage._fsync_write_temp, storage._atomic_replace_path

    def quota(target, raw):
        if len(raw) > 64:
            raise OSError(errno.ENOSPC, "fixture quota")
        return stage(target, raw)

    def commit(src, dst):
        if (fault == "rename" and dst == path) or (fault == "backup" and dst.suffix == ".bak"):
            raise PermissionError("fixture")
        return replace(src, dst)

    monkeypatch.setattr(storage, "_atomic_replace_path", commit)
    if fault == "quota":
        monkeypatch.setattr(storage, "_fsync_write_temp", quota)
    if fault == "readonly":
        path.chmod(stat.S_IREAD)
    try:
        with pytest.raises(OSError):
            storage.atomic_write_json(path, {"revision": "x" * 100}, create_backup=False)
        assert path.read_bytes() == data
    finally:
        if fault == "readonly":
            path.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_restore_receipt_matches_actual_bytes(tmp_path):
    path = tmp_path / "state.json"
    path.write_bytes(b'{"rev":1}')
    storage.atomic_write_json(path, {"rev": 2})
    result = storage.restore_from_backup(path)
    assert result["sha256"] == storage._sha256_bytes(path.read_bytes())
    assert json.loads(path.read_bytes()) == {"rev": 1}
    assert json.loads(Path(result["quarantined_previous"]).read_bytes()) == {"rev": 2}
