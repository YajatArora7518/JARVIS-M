"""Only disposable recovery and partial-commit paths. No live account."""
import json
from unittest.mock import Mock
import pytest
from core import storage_security as ss


@pytest.fixture(params=["college", "planner", "contacts"])
def store(request, tmp_path, monkeypatch):
    name = request.param
    path = tmp_path / "data.json"
    if name == "college":
        from agent.awareness import college_google as g
        path = tmp_path / "memory" / "college_email_history.json"
        path.parent.mkdir()
        monkeypatch.setattr(g, "academic_email", lambda root: "fixture@example.invalid")
        def change():
            obj = object.__new__(g.GoogleCollegeAccount)
            obj.root = tmp_path
            obj.access_token = Mock(return_value=None)
            obj.api = Mock(return_value={"messages": []})
            return obj.sync_unread_notices()["success"]
        base = {"seen_ids": ["first"]}
    elif name == "planner":
        from agent.daily_planner import DailyPlanner
        def change():
            obj = DailyPlanner(path, Mock())
            obj._save()
            return True
        base = {"days": {}, "settings": {"enabled": False}}
    else:
        from core import important_contact_watcher as contacts
        monkeypatch.setattr(contacts, "CONFIG_PATH", path)
        def change():
            return contacts.ImportantContactWatcher().add_important_contact("fixture")["success"]
        base = {"important_contacts": ["first"], "contact_aliases": {"f": "first"}}
    base["extension"] = "survives"
    return path, base, change


@pytest.mark.parametrize("broken", [b'{', b'{}', b'\xff'])
def test_restore(store, broken):
    path, base, change = store
    ss.atomic_write_json(path, base)
    path.write_bytes(broken)
    assert change()
    result = json.loads(path.read_bytes())
    assert all(result[k] == value for k, value in base.items() if k not in ("settings","important_contacts"))
    if "settings" in base:
        assert result["settings"]["enabled"] is False
    if "important_contacts" in base:
        assert result["important_contacts"] == ["first", "fixture"]
    assert any(p.read_bytes() == broken for p in path.parent.glob(path.name + ".corrupt.*"))


def test_no_backup(store):
    path, _, change = store
    path.write_bytes(b'{')
    try:
        assert not change()
    except ss.StorageRecoveryError:
        pass
    assert path.read_bytes() == b'{'


@pytest.mark.parametrize("failure", ["backup","replace"])
def test_blocked_write(store, monkeypatch, failure):
    path, base, change = store
    path.write_text(json.dumps(base))
    before = path.read_bytes()
    if failure == "backup":
        monkeypatch.setattr(ss, "_write_timestamped_backup", Mock(side_effect=PermissionError()))
    else:
        original = ss._atomic_replace_path
        def fail(src, dst):
            if dst == path:
                raise OSError("Interrupted commit")
            original(src, dst)
        monkeypatch.setattr(ss, "_atomic_replace_path", fail)
    try:
        assert not change()
    except OSError:
        pass
    assert path.read_bytes() == before


@pytest.mark.parametrize("fault", range(7))
def test_partial_report(tmp_path, monkeypatch, fault):
    from memory import adaptive_intelligence as ai
    engine = ai.AdaptiveIntelligenceEngine(tmp_path / "insights.json")
    assert engine.save()
    names = engine.last_save_report["verified"]
    assert len(names) == 7
    raw = [(tmp_path / n).read_bytes() for n in names]
    original = ai.atomic_write_json
    def step(path, data):
        if path.name == names[fault]:
            raise PermissionError()
        return original(path, dict(data, fixture=True))
    monkeypatch.setattr(ai, "atomic_write_json", step)
    assert not engine.save()
    report = engine.last_save_report
    assert report["verified"] == names[:fault]
    assert report["uncertain"] == names[fault]
    assert report["untouched"] == names[fault + 1:]
    for i, name in enumerate(names):
        actual = (tmp_path / name).read_bytes()
        if i < fault:
            assert json.loads(actual)["fixture"]
        else:
            assert actual == raw[i]
