import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from agent.macros import MacroManager, BUILTIN_MACROS
from agent.task_manager import UnifiedTaskManager
from memory.personal_profile import PersonalProfile
from core import storage_security as storage


@pytest.fixture(params=["fields", "macros", "tasks"])
def store(request, tmp_path):
    section = request.param
    path = tmp_path / (section + ".json")
    factory = {"fields": PersonalProfile, "macros": MacroManager, "tasks": UnifiedTaskManager}[section]

    def change(instance, name):
        if section == "fields":
            return instance.set_field(name, "fixture")["success"]
        if section == "macros":
            return instance.create_macro(name, "fixture", [])["success"]
        return instance.add_task(name)[1]

    return path, section, lambda: factory(path), change


@pytest.mark.parametrize("damage", ["truncate", "garbage", "missing", "shape", "nested"])
def test_refuse_damage_without_backup(store, damage):
    path, section, factory, change = store
    invalid = [{}] if section == "tasks" else {"item": {}}
    original = {"truncate": b'{"x":', "garbage": b'\xff', "missing": b'{"other":1}',
                "shape": json.dumps({section: 4}).encode(),
                "nested": json.dumps({section: invalid}).encode()}[damage]
    path.write_bytes(original)
    instance = factory()
    if section == "tasks":
        with pytest.raises(OSError):
            change(instance, "fixture")
    else:
        assert not change(instance, "fixture")
    assert path.read_bytes() == original


def test_preserve_other_writer_and_snapshot(store):
    path, section, factory, change = store
    first, second = factory(), factory()
    assert change(first, "red")
    original = path.read_bytes()
    assert change(second, "blue")
    assert any(item["valid"] and type(path)(item["path"]).read_bytes() == original
               for item in storage.list_backups(path))
    reopened = factory()
    if section == "tasks":
        assert {t.title for t in reopened._load_tasks()} == {"red", "blue"}
    elif section == "fields":
        assert reopened.get_all() == {"red": "fixture", "blue": "fixture"}
    else:
        assert reopened.get_macro("red") and reopened.get_macro("blue")


def test_refuse_failed_snapshot(store, monkeypatch):
    path, section, factory, change = store
    instance = factory()
    assert change(instance, "red")
    before = path.read_bytes()
    monkeypatch.setattr(storage, "_write_timestamped_backup", Mock(side_effect=PermissionError()))
    if section == "tasks":
        import actions.reminder as reminders
        trigger = Mock()
        monkeypatch.setattr(reminders, "reminder", trigger)
        with pytest.raises(OSError):
            instance.add_task("blue", due_at="2099-08-08 12:00", set_system_reminder=True)
        trigger.assert_not_called()
    elif section == "fields":
        assert not change(instance, "blue")
        assert not instance.delete_field("red")
        assert not instance.clear_all()["success"]
        assert instance.get_all() == {"red": "fixture"}
    else:
        assert not change(instance, "blue")
        assert not instance.delete_macro("red")
        assert instance.get_macro("red") and not instance.get_macro("blue")
    assert path.read_bytes() == before


def test_parallel_instances(store):
    path, section, factory, change = store
    with ThreadPoolExecutor(max_workers=3) as workers:
        assert all(workers.map(lambda name: change(factory(), name), ["red", "blue", "green"]))
    assert len(json.loads(path.read_bytes())[section]) == 3


def test_builtin_macro_cannot_report_phantom_save(tmp_path):
    path = tmp_path / "macros.json"
    assert not MacroManager(path).create_macro(next(iter(BUILTIN_MACROS)), "fixture", [])["success"]
    assert not path.exists()
