import pytest
import threading
from types import SimpleNamespace as NS
from core import live_companion as live
from core.live_marks import match_anchor, Marks, TOOLS
from core.live_devices import catalog, selected
from core import companion_runtime as runtime
from core.local_view import SENSITIVE


@pytest.mark.parametrize("choice,requests",[
    ("ask",["What is a CPU?", "How do I open Gmail?", "Summarize this diagram", "Can you explain PDFs?", "What do those letters mean?", "What is 2+2?", "CPU क्या है?", "इसका मतलब बताओ", "फोन कैसे काम करता है?", "मुझे यह समझाओ", "Kya matlab hai?", "CPU kya karta hai?", "Hindi mein samjhao", "Aur short karo","What is mail?"]),
    ("run",["Open Notepad", "Search for mangoes","Please open Gmail","Set a reminder","Draft a reply","Calculate 6 times 8","Chrome kholo", "WhatsApp khol do","YouTube chalao","Gmail खोलो","खोलो Gmail","संगीत चलाओ"]),
    ("stop",["Jarvis, stop.","Don't click that","bas","बंद करो"]),
    ("wait",["wait","ruko","ठहरो"]),
    ("resume",["Continue.","jaari rakho","जारी रखो"]),
    ("locate",["Where is the settings button?", "highlight File", "circle Edit"])
])
def test_language_routing(choice,requests):
    for q in requests:
        assert live.route(q)==choice,q


def test_clarify_and_emergency():
    assert live.route('the second one',True)=='run'
    assert live.route('stop',True)=='stop'
    p=live.EscapePair()
    assert not p.edge(True,0)
    assert not p.edge(True,.2)
    assert not p.edge(False,.25)
    assert p.edge(True,.7)
    assert not p.edge(False,1)
    assert not p.edge(True,1.3)
    assert not p.edge(False,1.5)
    assert not p.edge(True,2.4)


def test_pause_takes_over_once(monkeypatch):
    control=runtime.Control()
    worker=NS(control=control,isRunning=lambda:True)
    owner=NS(win=NS(_worker=worker),input_stamp=5,prefs={'takeover':True},
             command="step",pause_btn=NS(setText=lambda v:None),sync=lambda:None)
    monkeypatch.setattr(live,'last_input',lambda:6)
    monkeypatch.setattr(runtime,'foreground',lambda:(3,987654,9,"notepad.exe"))
    live.inspect_intervention(owner)
    assert control.paused.is_set() and owner.resume_target[0]==3


def test_only_unique_visible_controls():
    anchor=["file",24,10,22,10]
    assert match_anchor(dict(anchors=[anchor]),"Highlight File")==anchor
    assert match_anchor(dict(anchors=[anchor,anchor]),"Highlight File") is None
    assert match_anchor(dict(anchors=[anchor]),"Highlight Profile") is None


def test_device_identity():
    d=dict(name='test',max_input_channels=1,hostapi=1)
    sd=NS(query_devices=lambda:[d],query_hostapis=lambda i:dict(name='Windows'))
    ui=NS(companion_input='test · Windows')
    assert selected(sd,ui,'input')==0
    sd.query_devices=lambda:[d,d]
    with pytest.raises(RuntimeError):
        selected(sd,ui,'input')
    assert selected(sd,ui,'output') is None


def test_drawing_and_clickthrough(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import QPointF,Qt
    app=QApplication.instance() or QApplication([])
    m=Marks({"thickness":3,"ink":"#ffbb44"},False)
    assert m.windowFlags() & Qt.WindowType.WindowTransparentForInput
    for tool in TOOLS:
        m.rows.append((tool,[QPointF(50,40),QPointF(140,80)],"1"))
        assert not m.grab().isNull()
    m.change('Undo')
    assert len(m.rows)==7
    m.change('Redo')
    assert len(m.rows)==8
    m.change('Clear')
    assert not m.rows
    m.dismiss()
    m.deleteLater()
    app.processEvents()


@pytest.mark.parametrize('s',['OTP 123456','secret key', 'Password','Sign in','recovery phrase'])
def test_sensitive_frames(s):
    assert SENSITIVE.search(s)


def test_screen_expiry_and_revoke(monkeypatch):
    o=runtime.Observation()
    o.stop.clear()
    o.latest=(runtime.time.monotonic(),"summary",b"image")
    monkeypatch.setattr(runtime,"privacy_ok",lambda:True)
    assert o.snapshot()==("summary",b"image")
    monkeypatch.setattr(runtime,"privacy_ok",lambda:False)
    assert o.snapshot()==("",None)
    o.close()
    assert o.latest is None
