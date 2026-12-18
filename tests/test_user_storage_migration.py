import json
from uuid import uuid4

import pytest

from core.user_storage import profile_root
from tools.migrate_user_memory import migrate


def test_verified_migration_and_profile_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    raw = json.dumps({"notes": [{"title": "private fixture", "content": "A only"}]}).encode()
    (legacy / "notes.json").write_bytes(raw)
    owner = profile_root(str(uuid4())) / "memory"
    other = profile_root(str(uuid4())) / "memory"
    assert migrate(legacy, owner) == "MIGRATED"
    assert (owner / "migration-backup" / "notes.json").read_bytes() == raw
    assert not (other / "notes.json").exists()
    assert migrate(legacy, owner) == "ALREADY_MIGRATED"
    (legacy / "notes.json").write_text('{"notes":[]}')
    with pytest.raises(FileExistsError):
        migrate(legacy, owner)
    assert (owner / "notes.json").read_bytes() == raw


def test_invalid_records_leave_destination_absent(tmp_path):
    (tmp_path / "notes.json").write_text('{"notes":[9]}')
    with pytest.raises(ValueError):
        migrate(tmp_path, tmp_path / "profile" / "memory")
    assert not (tmp_path / "profile" / "memory").exists()


def test_reject_path_as_profile():
    with pytest.raises(ValueError):
        profile_root("../other")

def test_second_profile_cannot_inherit_environment_or_legacy_provider(monkeypatch):
    from unittest.mock import patch
    from config import get_api_key
    from core.user_storage import vault_service
    monkeypatch.setenv("JARVIS_PROFILE_ID", str(uuid4()))
    monkeypatch.setenv("GEMINI_API_KEY", "owner-fixture")
    with patch("keyring.get_password", return_value=None) as lookup:
        assert get_api_key() == ""
        lookup.assert_called_once_with(vault_service(), "GEMINI_API_KEY")
        assert vault_service() != "JARVIS"
