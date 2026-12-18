import pytest
from memory import notes_manager as notes

@pytest.mark.parametrize("operation", ["create","update","delete"])
def test_no_success_or_phantom_note_on_io_failure(tmp_path,monkeypatch,operation):
    path=tmp_path/"notes.json"
    mgr=notes.NotesManager(path)
    saved=mgr.create_note("Title","First")
    assert saved["verified"]
    key=saved["note_id"]
    prior=path.read_bytes()
    def deny(*a,**kw):
        raise PermissionError()
    monkeypatch.setattr(notes,"atomic_write_json",deny)
    r={"create": lambda:mgr.create_note("other","text"),
       "update": lambda:mgr.update_note(key,content="Changed"),
       "delete": lambda:mgr.delete_note(key)}[operation]()
    assert r["status"]=="UNKNOWN" and not r["success"]
    assert mgr.get_note(key).content=="First" and len(mgr.get_recent_notes())==1
    assert path.read_bytes()==prior

def test_note_roundtrip_and_stale_writer(tmp_path):
    path=tmp_path/"notes.json"
    mgr=notes.NotesManager(path)
    key=mgr.create_note("Title","First")["note_id"]
    other=notes.NotesManager(path)
    assert other.update_note(key,content="Second")["verified"]
    assert not mgr.delete_note(key)["success"]
    assert notes.NotesManager(path).get_note(key).content=="Second"
    assert other.delete_note(key)["verified"]
    assert notes.NotesManager(path).get_note(key) is None

def test_missing_notes_field_blocks_autosave(tmp_path):
    path=tmp_path/"notes.json"
    path.write_bytes(b'{"wrong":[]}')
    assert not notes.NotesManager(path).create_note("bad","bad")["success"]
    assert path.read_bytes()==b'{"wrong":[]}'

