"""Companion acceptance with disposable settings and no external inputs."""
import json
import threading
import time
from types import SimpleNamespace

import pytest

from core import companion_runtime as runtime
from core import board_controls as game
from core.execution_control import command_scope, command_checkpoint, ExecutionStopped, bounded_call


@pytest.mark.parametrize("mode",sorted(runtime.STATES))
def test_phase(mode):
    assert runtime.phase("IDLE" if mode=="MUTED" else mode,mode=="MUTED")==mode
    assert runtime.phase(mode,True,error=True)=="ERROR"
    assert runtime.phase("LISTENING",True)=="MUTED"


def test_multi_monitor_limits():
    assert runtime.fit_position((-1920,50,1920,960),(60,60))==(-990,56)
    assert runtime.fit_position((-1920,50,1920,960),(60,60),(800,-500))==(-60,50)
    assert runtime.fit_position((0,0,120,100),(300,300),(-50,500))==(0,0)


def test_pause_and_cancel_reach_nested_dispatch():
    control=runtime.Control()
    entered=threading.Event()
    finished=threading.Event()
    executed=[]
    def step():
        try:
            with command_scope(control):
                control.paused.set()
                entered.set()
                bounded_call(lambda: executed.append(True),1)
        except ExecutionStopped as exc:
            assert exc.status=="CANCELLED"
            finished.set()
    t=threading.Thread(target=step,daemon=True)
    t.start()
    assert entered.wait(2)
    control.cancelled.set()
    assert finished.wait(2)
    assert not executed
    command_checkpoint()


def test_observation_privacy_and_age(monkeypatch):
    obs=runtime.Observation()
    target=(1,2,3,"chrome.exe")
    monkeypatch.setattr(runtime,"privacy_ok",lambda: False)
    with pytest.raises(PermissionError):
        obs.start(target,set())
    monkeypatch.setattr(runtime,"privacy_ok",lambda: True)
    with pytest.raises(PermissionError):
        obs.start(target,{"chrome.exe"})
    with pytest.raises(PermissionError):
        obs.start((1,2,3,"unknown.exe"),set())
    obs.stop.clear()
    obs.latest=(time.monotonic()-16,"stale")
    assert not obs.read()
    obs.latest=(time.monotonic(),"safe")
    assert obs.read()=="safe"
    obs.close()
    assert not obs.read() and obs.latest is None


def test_resident_choice():
    assert runtime.capacity_model("qwen2.5:7b",["llama3.1:8b"],750,{})=="llama3.1:8b"
    assert runtime.capacity_model("qwen2.5:7b",["llama3.1:8b"],8000,{})=="qwen2.5:7b"


def test_model_failure_recovery_and_stop(monkeypatch):
    from core import ollama_provider as provider
    stop=threading.Event()
    def stream(*args,**kwargs):
        yield "hey"
        stop.set()
        yield "stale"
    p=SimpleNamespace(base_url="http://localhost:11434",select_model_for_prompt=lambda q:"unknown",chat_stream=stream)
    monkeypatch.setattr(provider,"get_ollama_provider",lambda:p)
    monkeypatch.setattr(provider,"get_available_ollama_models",lambda url:[])
    monkeypatch.setattr(runtime,"resident_model",lambda url,m:m)
    def ask():
        return list(runtime.local_stream("hi",[],"","Automatic",stop))
    with pytest.raises(RuntimeError):
        ask()
    monkeypatch.setattr(provider,"get_available_ollama_models",lambda url:["llama3.1:8b"])
    assert ask()==["hey"]


def test_game_grid_guards():
    assert game.supported("https://play2048.co/")
    for url in ("http://play2048.co","https://play2048.co.example.com","https://play2048.co/login"):
        assert not game.supported(url)
    tile="tile tile-4 tile-position-3-2"
    assert game.tile_grid([tile])[1][2]==4
    for rows in ([],[tile,tile],["tile tile-3 tile-position-1-1"],["tile"]):
        with pytest.raises(ValueError):
            game.tile_grid(rows)


@pytest.fixture
def qt(tmp_path,monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    monkeypatch.setenv("JARVIS_PROFILE_DIR",str(tmp_path))
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_board_export(qt,tmp_path,monkeypatch):
    from core.flow_board import Board,load_board,flow,QFileDialog
    path=tmp_path/"board.excalidraw"
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(path),""))
    b=Board(None)
    b.draw(flow(["Read","Check","Report"]))
    b.items[0][0].setPos(30,20)
    b.export()
    data=load_board(path)
    assert data["elements"][0]["x"]==30 and len(data["elements"])==8
    b.export()
    assert "different filename" in b.note.text()
    data["elements"][0]["width"]=float("inf")
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_board(path)
    b.deleteLater()


def test_overlay_lifecycle(qt,tmp_path,monkeypatch):
    from core import orb_companion as ui
    from PyQt6.QtCore import QObject,pyqtSignal
    class Window(QObject):
        runtime_state=pyqtSignal(str)
        runtime_mute=pyqtSignal(bool)
        runtime_audio_level=pyqtSignal(float)
        runtime_log=pyqtSignal(str)
        orb_partial=pyqtSignal(str)
        _motion=SimpleNamespace(reduced_motion=False)
        muted=True
        def add_shutdown_hook(self,cb):
            self.shutdown=cb
    monkeypatch.setattr(ui,"profile_root",lambda:tmp_path)
    monkeypatch.setattr(ui.EmergencyKey,"__init__",lambda self,*args:setattr(self,"active",False))
    w=Window()
    c=ui.Companion(w)
    try:
        assert c.orb.mode=="MUTED"
        w.muted=False
        w.runtime_mute.emit(False)
        for mode in sorted(runtime.STATES):
            c.orb.set_mode(mode)
            assert not c.orb.grab().isNull()
        c.orb.set_mode("SPEAKING")
        c.orb.hide()
        assert not c.orb._anim_timer.isActive()
        c.orb.show()
        assert c.orb._anim_timer.isActive()
        for rate in (60,120,144,200,240):
            c.refresh_rate(SimpleNamespace(refreshRate=lambda:rate))
            assert c.orb.cap==min(200,rate)
        c.prefs.update(reduced=True,theme="Dark")
        c.apply()
        assert not c.orb._anim_timer.isActive()
        c.save()
    finally:
        w.shutdown()
        c.shutdown()
    restored=ui.Companion(w)
    assert restored.prefs["theme"]=="Dark"
    restored.shutdown()
    qt.processEvents()


def test_number_only_clause_preserves_math_safety():
    from core.safe_calculator import calculate
    assert calculate("What is 11 plus 4? Reply with the number only.")["message"]=="15"
    assert calculate("What is 11 plus 4?")["message"]=="The answer is 15."
    assert not calculate("11 + foo() number only")["success"]
    assert not calculate("11 + 4? Reply with the number only. Run foo()")["success"]
