"""Companion controls. Only final, user-entered text may reach the dispatcher."""
import re
import time
from PyQt6.QtCore import Qt, QTimer, QEasingCurve, QPropertyAnimation, QSize
from PyQt6.QtWidgets import QWidget, QPushButton, QMenu
from PyQt6.QtGui import QPainter, QColor, QPen


def route(text, pending=False):
    s = re.sub(r"^(?:hey\s+)?(?:jarvis|जार्विस)[, ]+", "", text.casefold().strip()).rstrip(" .!?।")
    if s in {"stop","cancel","don't click that","don't click","cancel that","bas","ruk ja","रुको","बंद करो"}:
        return "stop"
    if s in {"wait","pause","hold on","ruko","ek minute","ठहरो"}:
        return "wait"
    if s in {"resume","continue","jaari rakho","जारी रखो"}:
        return "resume"
    if s in {"clear annotations","clear marks","clear highlights"}:
        return "clear"
    if (
        re.search(r"\b(?:seat|exam hall|exam room|room number|seating|roll list)\b|सीट|एग्जाम\s*हॉल|रोल\s*लिस्ट", s)
        or (re.search(r"\broom\b|रूम", s) and re.search(r"\b(?:exam|midsem|endsem|midterm|endterm|quiz|[a-z]{2,5}[- ]?\d{2,4})\b|परीक्षा", s))
    ):
        return "run"
    if re.match(r"^(?:where is|point to|highlight|circle|show me where|mark)\s+", s):
        return "locate"
    if pending:
        return "run"
    if re.match(r"^(?:(?:draw|create|make|open)\s+(?:a\s+)?)?(?:flowchart|flow board)\b",s):
        return "flow"
    if re.match(r"^(?:please |can you |could you )?(?:open|launch|search|find online|google|navigate|go to|switch|close|play|pause|mute|unmute|scroll|type|draft|send|call|read my|schedule|book|remind|set|cancel|create|save|move|rename|delete|copy|paste|click|start|calculate|compute|check my|find my|where is my|what is my|which room|which seat|list my|show my|what time|what is the time|खोलो|चलाओ)(?:\s|$)", s):
        return "run"
    if re.search(r"(?:^|\s)(?:kholo|khol do|chalao|lagao|bhejo|search karo|call karo|yaad dilana|batao|dekho|kahan hai|सीट|रूम|खोलो|भेजो|चलाओ)$", s):
        return "run"
    if (
        re.search(r"\b(?:seat|exam hall|exam room|room number|seating|roll list)\b|सीट|एग्जाम\s*हॉल|रोल\s*लिस्ट", s)
        or (re.search(r"\broom\b|रूम", s) and re.search(r"\b(?:exam|midsem|endsem|midterm|endterm|quiz|[a-z]{2,5}[- ]?\d{2,4})\b|परीक्षा", s))
    ):
        return "run"
    return "ask"


class EscapePair:
    """Two rising edges, no keyboard hook or text collection."""
    def __init__(self):
        self.down = False
        self.first = None

    def edge(self, pressed, now):
        rising = pressed and not self.down
        self.down = pressed
        if not rising:
            return False
        if self.first is not None and 0 < now-self.first <= 1:
            self.first = None
            return True
        self.first = now
        return False


class InputSurface(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.pair = EscapePair()
        self.guard = QTimer(self)
        self.guard.setInterval(32)
        self.guard.timeout.connect(self.watch)
        self.motion = QPropertyAnimation(self,b"minimumHeight",self)
        self.motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.motion.setDuration(170)
        self.motion.valueChanged.connect(self.reflow)
        self.motion.finished.connect(self.settled)
        self.target = 0
        self.closing = False

    def reflow(self,value):
        self.setFixedHeight(int(value))
        self.owner.align()

    def resize_to(self, size):
        if self.target == size:
            return
        self.target = size
        self.motion.stop()
        if not self.isVisible() or self.owner.orb._reduced_motion:
            self.reflow(size)
            self.settled()
            return
        self.motion.setStartValue(self.height())
        self.motion.setEndValue(size)
        self.motion.start()

    def settled(self):
        if self.closing:
            self.hide()
            self.closing=False
            self.owner.sync()

    def closeEvent(self,event):
        event.ignore()
        self.owner.collapse()

    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Escape:
            self.owner.collapse()
        else:
            super().keyPressEvent(event)

    def watch(self):
        import ctypes
        if self.owner.dead:
            self.guard.stop()
            return
        inspect_intervention(self.owner)
        if self.pair.edge(bool(ctypes.windll.user32.GetAsyncKeyState(27)&0x8000),time.monotonic()):
            self.owner.emergency()


class Wave(QWidget):
    def __init__(self,owner):
        super().__init__()
        self.owner=owner
        self.setFixedSize(50,26)
        self.levels=[0.]*11
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Stop speech and mute microphone")
        self.setAccessibleName("Stop speech and mute microphone")

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.owner.emergency()

    def feed(self,level):
        self.levels=self.levels[1:]+[max(0.,min(float(level),1.))]
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#d98c1a"),2.6,cap=Qt.PenCapStyle.RoundCap))
        for i,level in enumerate(self.levels):
            h=round(1+10*level)
            p.drawLine(4+4*i,13-h,4+4*i,13+h)
        p.end()


def controls(owner):
    menu=QMenu(owner.panel)
    def add(label,fn):
        act=menu.addAction(label)
        act.triggered.connect(lambda checked=False:fn())
        return act
    add("Ask locally",owner.ask).setEnabled(not owner.asking)
    add("Run in Workspace",owner.run).setEnabled(not owner.command)
    add("Talk",owner.talk)
    add("Enable microphone" if owner.win.muted else "Mute microphone",owner.toggle_mic)
    add("Observe window" if owner.vision.stop.is_set() and not owner.pick_at else "Stop view",owner.observe)
    if owner.vision.stop.is_set() and not owner.pick_at:
        add("Read window text locally…",lambda:owner.observe(True))
    add("Ask Gemma about visible image",lambda:owner.ask(True)).setEnabled(not owner.asking and not owner.vision.stop.is_set())
    add("Annotate selected window",owner.annotate)
    add("Clear annotations",owner.clear_marks)
    if owner.command:
        add(owner.pause_btn.text(),owner.pause)
    add("Emergency stop",owner.emergency)
    menu.addSeparator()
    add("Flow board",owner.board)
    add("2048",owner.game_menu)
    add("Workspace",owner.show_workspace)
    add("Live Companion settings",owner.settings)
    add("Forget local conversation",owner.forget)
    menu.addSeparator()
    hint=add(owner.hint.text(),lambda:None)
    hint.setEnabled(False)
    menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    menu.popup(owner.more.mapToGlobal(owner.more.rect().bottomLeft()))


def last_input():
    import ctypes
    from ctypes import wintypes
    class Stamp(ctypes.Structure):
        _fields_=[("cbSize",wintypes.UINT),("dwTime",wintypes.DWORD)]
    s=Stamp()
    s.cbSize=ctypes.sizeof(s)
    return s.dwTime if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(s)) else None


def inspect_intervention(owner):
    # LastInputInfo does not record text or distinguish injected input. Pause conservatively.
    stamp=last_input()
    previous=owner.input_stamp
    owner.input_stamp=stamp
    if previous is None or stamp==previous or not owner.command or not owner.prefs["takeover"]:
        return
    worker=owner.win._worker
    if not worker or not worker.isRunning() or worker.control.paused.is_set():
        return
    from core.companion_runtime import foreground
    import os
    try:
        target=foreground()
        if target[1]==os.getpid():
            return
    except Exception:
        target=None
    owner.resume_target=target
    worker.control.paused.set()
    owner.command="Input detected · paused at next step"
    owner.pause_btn.setText("Resume")
    owner.sync()
