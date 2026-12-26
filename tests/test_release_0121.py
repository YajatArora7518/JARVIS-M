import json
import os
import pytest
from tools import release_guard as guard
from core.companion_runtime import Activities


@pytest.mark.skipif(os.name!="nt",reason="Win32 mutex")
def test_writer_excludes_other_deployments(monkeypatch):
    from unittest.mock import Mock
    kernel=Mock()
    kernel.CreateMutexW.side_effect=[100,101,102]
    # The isolated test runner replaces native Windows calls. Model the
    # actual Win32 result where a duplicate still returns a valid handle.
    monkeypatch.setattr(guard.ctypes,"WinDLL",Mock(return_value=kernel))
    monkeypatch.setattr(guard.ctypes,"get_last_error",Mock(side_effect=[0,183,0]))
    with guard.writer():
        with pytest.raises(RuntimeError):
            with guard.writer():
                pytest.fail("second writer entered")
    with guard.writer():
        pass
    assert [c.args[0].value for c in kernel.CloseHandle.call_args_list]==[101,100,102]


def test_changed_binary_and_rollback(tmp_path):
    app=tmp_path/"app"
    app.mkdir()
    exe=app/"JarvisPrivate.exe"
    exe.write_bytes(b"original")
    saved=guard.backup(app,tmp_path/"rollback.zip")
    old=saved[exe.name]
    guard.replace(exe,b"new",old)
    with pytest.raises(RuntimeError):
        guard.replace(exe,b"stale",old)
    assert exe.read_bytes()==b"new"
    with guard.ZipFile(tmp_path/"rollback.zip") as z:
        guard.replace(exe,z.read(exe.name),guard.digest(exe))
    assert guard.inventory(app)==saved


def test_profile_migration_preserves_history(tmp_path):
    settings=tmp_path/"default/settings"
    settings.mkdir(parents=True)
    p=settings/"profile.json"
    p.write_text('{"setup_completed":true,"custom":123}')
    (settings/"ai_routing.json").write_text('{"model_mode":"auto"}')
    before=guard.inventory(tmp_path)
    guard.local_voice(tmp_path,before)
    assert json.loads(p.read_text())==dict(setup_completed=True,custom=123,ai_provider="local_ai",charon_reply_only=True,microphone_enabled=False)
    with pytest.raises(RuntimeError):
        guard.local_voice(tmp_path,before)


@pytest.mark.parametrize("name",Activities.labels)
def test_signal(name):
    a=Activities()
    assert a.read(name,False,False,False,False,False,False)==(name,)


def test_parallel_signals():
    a=Activities()
    a.pulse("SPEECH")
    assert set(a.read("SPEAKING",False,True,False,True,False,False))=={"SPEECH","SPEAKING","WORKING","OBSERVING"}
    assert a.read("LISTENING",True,False,False,False,False,False)==("MUTED",)

