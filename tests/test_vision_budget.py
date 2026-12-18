import pytest
from core.local_view import vision_budget


def test_vision_budget_distinguishes_host_and_gpu_memory():
    from core.local_view import VisionUnavailable
    with pytest.raises(VisionUnavailable,match="Available RAM 711 MB"):
        vision_budget([],7900,711254016,"test",b"png")
    with pytest.raises(VisionUnavailable,match="GPU memory 500 MiB"):
        vision_budget([],500,3_000_000_000,"test",b"png")


def test_runner_returns_failure_to_shell():
    from tools.phase1_test_runner import run_status
    ok=dict(timeout=False,exit_code=0,cleanup_errors=[])
    assert run_status(ok)==0
    assert run_status(dict(ok,exit_code=5))==5
    assert run_status(dict(ok,timeout=True))==124
    assert run_status(dict(ok,cleanup_errors=["failed"]))!=0


def test_blank_window_never_becomes_a_desktop_capture(monkeypatch):
    import sys
    if sys.platform!="win32":
        pytest.skip("Windows-only capture")
    from core import local_view,companion_runtime
    from PIL import ImageGrab,Image
    import threading,win32gui
    target=(123,1,1,"notepad.exe")
    monkeypatch.setattr(companion_runtime,"foreground",lambda:target)
    monkeypatch.setattr(companion_runtime,"privacy_ok",lambda:True)
    monkeypatch.setattr(win32gui,"IsIconic",lambda h:False)
    monkeypatch.setattr(win32gui,"GetWindowText",lambda h:"Test")
    monkeypatch.setattr(local_view.ctypes.windll.user32,"GetWindowDisplayAffinity",lambda *args:1)
    calls=[]
    def grab(*,window):
        calls.append(window)
        return Image.new("RGB",(8,8))
    def fallback(hwnd,guard):
        guard()
        calls.append(hwnd)
        return Image.new("RGB",(8,8),"white")
    monkeypatch.setattr(ImageGrab,"grab",grab)
    monkeypatch.setattr(local_view,"_composited_window",fallback)
    monkeypatch.setattr(local_view,"recognize",lambda data:"verified")
    stop=threading.Event()
    assert local_view.window_frame(target,stop,None)[1]=="verified"
    stop.set()
    with pytest.raises(PermissionError):
        local_view.window_frame(target,stop,None)
    assert calls==[123,123]


def test_reuse_only_gpu_resident_runner():
    m=dict(size=2880385842,size_vram=2880385842,context_length=2048)
    assert vision_budget([m],3000,10**9,"button?",b"x")== (2048,128)
    assert vision_budget([m],3000,2*10**9,"button?",b"x")== (4096,400)
    for runners in ([],[m,m],[dict(m,size_vram=0)],[dict(m,context_length=4096)]):
        with pytest.raises(RuntimeError):
            vision_budget(runners,4200,10**9,"button?",b"x")
    for gpu,ram,q,p in [(2999,10**9,"a",b"x"),(4000,10**9-1,"a",b"x"),
                        (4000,10**9,"a"*513,b"x"),(4000,10**9,"a",b"x"*1000001)]:
        with pytest.raises(RuntimeError):
            vision_budget([m],gpu,ram,q,p)
