"""Floating view on the existing Workspace. Only the GUI thread touches Qt."""
from __future__ import annotations
import math
import os
import threading
import time
from collections import deque

from PyQt6.QtCore import Qt, QPoint, QPointF, QRectF, QTimer, QAbstractNativeEventFilter
from PyQt6.QtGui import QColor, QPainter, QPen, QRegion
from PyQt6.QtWidgets import (QWidget, QFrame, QPushButton, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QApplication, QMenu, QCheckBox, QSpinBox, QComboBox, QFormLayout, QDialog,
    QDialogButtonBox, QInputDialog, QMessageBox, QTextBrowser)

from core.orb_widget import GoldenOrbWidget
from core.live_companion import InputSurface, Wave, controls, route
from core.companion_runtime import Activities
from core.companion_runtime import Observation, foreground, privacy_ok, phase, fit_position, local_stream, SUPPORTED
from core.user_storage import profile_root

DEFAULTS = dict(input="", output="", takeover=True, guide_cursor=True, instructions="", ink="#ffad18", thickness=4, size=54, opacity=98, glow=85, rate=0, top=True, idle=True, reduced=False,
                theme="System", interface="Compact", performance="Balanced", captions=False, visible=True, excluded="", model="Automatic", monitor="", x=None, y=None)
FLAGS = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint


def style(theme):
    dark = theme == "Dark" or (theme == "System" and QApplication.palette().window().color().lightness() < 125)
    bg, fg, tile, stroke = (("rgba(27,28,34,247)", "#fcf5e6", "#373841", "#585248") if dark else
        ("rgba(255,253,249,249)", "#262329", "#f3f0ec", "#e6ded1"))
    return f"""
    QFrame#Capsule {{background:{bg};border:1px solid {stroke};border-radius:18px}}
    QLabel {{background:transparent;color:{fg};font: 10pt 'Segoe UI'}}
    QLabel#Brand {{color:{'#ffbf62' if dark else '#93530a'};font:600 9pt 'Segoe UI';letter-spacing:2px}}
    QPushButton,QLineEdit,QTextBrowser {{background:{tile};color:{fg};border:1px solid {stroke};
    padding:6px 9px;border-radius:10px;font:10pt 'Segoe UI'}}
    QPushButton:hover,QLineEdit:focus {{border:1px solid #df9a39}}
    QPushButton#Gold {{background:#ffd28a;color:#412700;border:1px solid #eeb056;font-weight:600}}
    QPushButton#Stop {{color:{'#ff9984' if dark else '#ac3727'}}}
    QPushButton:disabled {{color:#888}}
    """


class EmergencyKey(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        import ctypes
        self.callback = callback
        self.code = 0x43A2
        self.active = os.name == "nt" and QApplication.platformName()=="windows" and bool(ctypes.windll.user32.RegisterHotKey(None,self.code,0x4003,0x1B))

    def nativeEventFilter(self, kind, message):
        if self.active and bytes(kind) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            from ctypes.wintypes import MSG
            m = MSG.from_address(int(message))
            if m.message == 0x312 and m.wParam == self.code:
                QTimer.singleShot(0,self.callback)
                return True,0
        return False,0

    def release(self):
        if self.active:
            import ctypes
            ctypes.windll.user32.UnregisterHotKey(None,self.code)
            self.active = False


class Beacon(GoldenOrbWidget):
    """Reuse the native orb artwork and real audio envelope, with one animation clock."""
    def __init__(self, owner):
        super().__init__(None, size=owner.prefs["size"])
        self.owner = owner
        self.setWindowFlags(FLAGS | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setAccessibleName("Floating JARVIS • click to open, right click for options")
        self.mode = "IDLE"
        self.origin = None
        self.zoom = .86
        self.expansion = self.velocity = 0.
        self.angle = 0.
        self.intervals = deque(maxlen=600)
        self.last = 0.
        self._anim_timer.timeout.disconnect(self._on_tick)
        self._anim_timer.timeout.connect(self.advance)
        self.cap = 60
        self.degraded = False

    def showEvent(self, event):
        self._paused = False
        self.last = 0.
        self._tick_clock.start()
        super().showEvent(event)

    def _sync_timer(self):
        if not hasattr(self,"owner"):
            return
        p = self.owner.prefs
        active = self.mode in ("THINKING","WORKING","LISTENING","SPEAKING")
        settling = abs(self.velocity)>.01 or abs(self.expansion-float(active))>.001
        if not self.isVisible() or self._paused or self._reduced_motion or (not active and not settling and
                (not p["idle"] or self.mode != "IDLE")):
            self._anim_timer.stop()
            self.last = 0.
            return
        hz = min(self.cap, 60 if self.degraded else 200) if active or settling else (8 if p.get("performance")=="Eco" else 15)
        interval = max(5,round(1000/hz))
        if self._anim_timer.interval() != interval:
            self._anim_timer.setInterval(interval)
            self.intervals.clear()
            self.last = 0.
        if not self._anim_timer.isActive():
            self._anim_timer.start()

    def set_mode(self, mode):
        if self.mode != mode:
            self.intervals.clear()
            self.last = 0.
            self.degraded = False
            self.mode = mode
            if mode not in ("SPEAKING","LISTENING"):
                self._smoothed_level = self._audio_level = 0.
            self.set_state({"WORKING":"EXECUTING","WAITING":"IDLE","ERROR":"IDLE"}.get(mode,mode))
            self._sync_timer()
            self.update()

    def advance(self):
        if not self.is_alive() or not self.isVisible():
            return
        now = time.perf_counter()
        dt = min(.1, now-self.last) if self.last else .016
        if self.last:
            self.intervals.append((now-self.last)*1000)
        self.last = now
        if self.cap > 60 and not self.degraded and len(self.intervals)==90:
            if sum(v > 1600/self.cap for v in self.intervals)>27:
                self.degraded=True
                self._sync_timer()
        self.angle = (self.angle+dt*(.85 if self.mode=="IDLE" else 2.5)) % math.tau
        target = .84+.034*math.sin(self.angle) if self.mode=="IDLE" else .98
        self.zoom += (target-self.zoom)*(1-math.exp(-dt*14))
        end = float(self.mode in ("THINKING","WORKING","LISTENING","SPEAKING"))
        offset = self.expansion-end
        decay = math.exp(-24*dt)
        slope = self.velocity+24*offset
        self.expansion = end+(offset+dt*slope)*decay
        self.velocity = (self.velocity-24*dt*slope)*decay
        if not end and abs(self.velocity)<.01 and abs(self.expansion)<.001:
            self._sync_timer()
        if self.mode in ("IDLE","MUTED","ERROR","WAITING"):
            self._phase=self.angle
            self.update()
        else:
            super()._on_tick()

    def paintEvent(self, event):
        if not self.is_alive():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.owner.prefs.get("interface")=="Compact":
            try:
                self.paint_capsule(p)
            finally:
                p.end()
            return
        s = self.width()
        c = s/2
        p.translate(c,c)
        scale = .82 if self.mode=="MUTED" else .9 if self._reduced_motion else self.zoom
        p.scale(scale,scale)
        lvl = self._smoothed_level if self.mode in ("LISTENING","SPEAKING") else 0.
        p.setOpacity(.61 if self.mode=="MUTED" else 1.)
        from PyQt6.QtGui import QRadialGradient
        halo=QRadialGradient(0,0,c)
        halo.setColorAt(0,QColor(255,190,48,round(self.owner.prefs["glow"]*(1+lvl))))
        halo.setColorAt(1,QColor(255,165,24,0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(),c,c)
        pm=self._get_glow_pixmap(self.devicePixelRatioF() or 1)
        p.save()
        p.scale(1+.13*lvl,1+.13*lvl)
        p.drawPixmap(-int(c),-int(c),pm)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#ed9c20"),1.2))
        for i in (-1,1):
            p.save()
            p.rotate(i*(29+8*math.sin(self.angle)))
            p.drawEllipse(QPointF(),c*.88,c*.36)
            if not self.degraded:
                p.setBrush(QColor("#fff6d9"))
                p.drawEllipse(QPointF(c*.88*math.cos(self.angle*i),c*.36*math.sin(self.angle*i)),2.,2.)
            p.restore()
        if self.mode in ("LISTENING","SPEAKING"):
            p.setPen(QPen(QColor("white"),2.1,cap=Qt.PenCapStyle.RoundCap))
            for i in range(-2,3):
                h = 1 + min(.35*c, lvl*c*.42)*(1-.25*abs(i))
                p.drawLine(QPointF(i*4,-h),QPointF(i*4,h))
        if self.mode in ("WORKING","THINKING"):
            p.setPen(QPen(QColor("#bb6b0c"),2.1,cap=Qt.PenCapStyle.RoundCap))
            r=c*.97
            p.drawArc(QRectF(-r,-r,r*2,r*2),int(-self.angle*916),1760)
        p.end()
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("white"),1.6))
        p.setBrush(QColor("#677080" if self.owner.win.muted else "#089a6c"))
        p.drawEllipse(QPointF(s*.74,s*.76),5.5,5.5)
        if self.owner.win.muted:
            p.drawLine(QPointF(s*.74-3,s*.76+3),QPointF(s*.74+3,s*.76-3))
        p.end()

    def paint_capsule(self,p):
        p.translate(self.width()/2,self.height()/2)
        p.scale(self.width()/104,self.height()/36)
        active = self.mode in ("LISTENING","SPEAKING","THINKING","WORKING")
        t = float(active) if self._reduced_motion else self.expansion
        w = 33+17*t
        light = self.owner.prefs["theme"]=="Light"
        p.setBrush(QColor("#f7f7f9" if light else "#191a20"))
        p.setPen(QPen(QColor("#999da6" if light else "#53545b"),1))
        p.drawRoundedRect(QRectF(-w,-15,w*2,30),15,15)
        p.setPen(Qt.PenStyle.NoPen)
        gold = QColor("#a65e00" if light else "#ffc562")
        p.setBrush(QColor("#ed6962") if self.mode=="ERROR" else gold)
        radius=5 if self._reduced_motion or active else 5+.45*math.sin(self.angle)
        p.drawEllipse(QPointF(-w+16,0),radius,radius)
        p.setPen(QPen(QColor("#272931" if light else "#f8f8fa"),2.1,cap=Qt.PenCapStyle.RoundCap))
        for i,level in enumerate(self.owner.wave.levels):
            if not active and i not in (3,5,7):
                continue
            x=(i-5)*(2.5+1.9*t)
            h=1+8*level if self.mode in ("LISTENING","SPEAKING") else 1
            if self.mode in ("WORKING","THINKING") and not self._reduced_motion:
                h+=3*(1+math.cos(self.angle*2-i*.65))
            if self.mode=="WAITING":
                h=2.8
            elif self.mode=="ERROR":
                if i!=5:
                    continue
                h=4
            p.drawLine(QPointF(x,-h),QPointF(x,h))
        x=w-14
        p.setPen(QPen(QColor("#ed6962") if self.owner.win.muted else gold,1.45))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(x-2,-6,4,8),2,2)
        p.drawArc(QRectF(x-4,-4,8,9),180*16,180*16)
        p.drawLine(QPointF(x,5),QPointF(x,7))
        if self.owner.win.muted:
            p.drawLine(QPointF(x-6,-6),QPointF(x+6,6))

    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.RightButton:
            self.owner.menu(e.globalPosition().toPoint())
        elif e.button()==Qt.MouseButton.LeftButton:
            self.origin=e.globalPosition().toPoint()
            self.offset=self.origin-self.pos()
            self.moving=False

    def mouseMoveEvent(self,e):
        if self.origin is None:
            return
        pt=e.globalPosition().toPoint()
        if (pt-self.origin).manhattanLength()>=QApplication.startDragDistance():
            self.moving=True
        if self.moving:
            self.move(pt-self.offset)
            self.owner.align()

    def mouseReleaseEvent(self,e):
        if self.origin is None:
            return
        self.origin=None
        if self.moving:
            self.owner.remember_position()
        else:
            self.owner.toggle_panel()


class Companion:
    def __init__(self, win):
        from core.storage_security import safe_read_json
        self.win = win
        self.path = profile_root()/"settings"/"floating_orb.json"
        raw = safe_read_json(self.path,default={})
        self.prefs=DEFAULTS.copy()
        if isinstance(raw,dict):
            for key, default in DEFAULTS.items():
                if key in raw and (type(raw[key]) is type(default) or
                                   (key in ("x","y") and type(raw[key]) is int)):
                    self.prefs[key]=raw[key]
        for k,lo,hi in (("size",40,60),("opacity",45,100),("glow",0,100),("rate",0,200)):
            self.prefs[k]=max(lo,min(hi,self.prefs[k]))
        self.dead=False
        self.voice="IDLE"
        self.activities=Activities()
        self.command=""
        self.pending=False
        self.failed=False
        self.reply=""
        self.vision=Observation()
        self.history=deque(maxlen=4)
        self.last_turn=0
        self.ask_stop=threading.Event()
        self.ask_thread=None
        self.mailbox=deque(maxlen=1)
        self.asking=False
        self.game_stop=threading.Event()
        self.game_thread=None
        self.game_result=deque(maxlen=1)
        self.pick_at=0
        self.selection_rev=0
        self.orb=Beacon(self)
        self.pill=QPushButton()
        self.pill.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.pill.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose,False)
        self.pill.clicked.connect(self.pill_action)
        self.input_stamp=None
        self.resume_target=None
        self.resume_at=0
        self.pixels=False
        self.marks=None
        self.panel=InputSurface(self)
        self.panel.setWindowTitle("JARVIS Live Companion")
        self.panel.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.panel.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose,False)
        self.panel.setFixedWidth(360)
        shell=QVBoxLayout(self.panel)
        shell.setContentsMargins(0,0,0,0)
        box=QFrame()
        box.setObjectName("Capsule")
        shell.addWidget(box)
        col=QVBoxLayout(box)
        col.setContentsMargins(10,7,10,7)
        shell.setSizeConstraint(shell.SizeConstraint.SetNoConstraint)
        col.setSizeConstraint(col.SizeConstraint.SetNoConstraint)
        col.setSpacing(3)
        def row():
            r=QHBoxLayout()
            r.setSpacing(6)
            col.addLayout(r)
            return r
        def btn(r,label,fn,role=""):
            b=QPushButton(label)
            b.setObjectName(role)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False:fn())
            r.addWidget(b)
            return b
        self.status=QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setContentsMargins(10,3,6,0)
        col.addWidget(self.status)
        self.readout=QTextBrowser()
        self.readout.setOpenLinks(False)
        self.readout.setFixedHeight(0)
        col.addWidget(self.readout)
        self.readout.textChanged.connect(self.resize_reply)
        r=row()
        self.more=btn(r,"•••",lambda:controls(self))
        self.more.setAccessibleName("More controls")
        self.wave=Wave(self)
        r.addWidget(self.wave)
        self.entry=QLineEdit()
        self.entry.setMaxLength(2000)
        self.entry.setPlaceholderText("Ask or give a task…")
        self.entry.setAccessibleName("Ask JARVIS")
        self.entry.returnPressed.connect(self.submit)
        r.addWidget(self.entry,1)
        self.halt=btn(r,"■",self.stop,"Stop")
        self.halt.setAccessibleName("Stop")
        self.send=btn(r,"↑",self.submit,"Gold")
        self.send.setAccessibleName("Submit")
        for b in (self.more,self.send,self.halt):
            b.setFixedSize(32,32)
        self.entry.setFixedHeight(34)
        self.pause_btn=QPushButton("Pause")
        self.eye=QPushButton("Observe window")
        self.hotkey=EmergencyKey(self.emergency)
        if self.hotkey.active:
            QApplication.instance().installNativeEventFilter(self.hotkey)
        self.hint=QLabel("Ctrl + Alt + Esc  •  Emergency stop" if self.hotkey.active else
                         "Global shortcut unavailable • use Stop")
        self.panel.resize(360,48)
        self.timer=QTimer(self.orb)
        self.timer.timeout.connect(self.poll)
        self.timer.start(250)
        self.screen_change=lambda *_: self.place() if not self.dead else None
        app=QApplication.instance()
        app.screenRemoved.connect(self.screen_change)
        app.screenAdded.connect(self.screen_change)
        win.runtime_state.connect(self.set_voice)
        win.runtime_mute.connect(self.mute_changed)
        win.runtime_audio_level.connect(self.audio)
        win.runtime_log.connect(self.transcript)
        win.orb_partial.connect(self.partial)
        win.add_shutdown_hook(self.shutdown)
        self.apply()
        if self.orb.windowHandle():
            self.orb.windowHandle().screenChanged.connect(self.refresh_rate)

    def save(self):
        from core.storage_security import atomic_write_json
        self.path.parent.mkdir(parents=True,exist_ok=True)
        atomic_write_json(self.path,self.prefs)

    def refresh_rate(self,screen=None):
        if self.dead:
            return
        screen=screen or self.orb.screen() or QApplication.primaryScreen()
        self.orb.cap=min(200,max(30,screen.refreshRate() or 60),max(30,self.prefs["rate"] or 200))
        if self.prefs["performance"]=="Eco":
            self.orb.cap=min(self.orb.cap,60)
        self.orb.set_reduced_motion(self.prefs["reduced"] or self.win._motion.reduced_motion)
        self.orb._sync_timer()

    def _legacy_overlay_enabled(self) -> bool:
        """Single authoritative floating UI gate: suppress legacy black/gold beacon whenever FloatingVoicePill is active."""
        new_pill = getattr(self.win, "floating_pill", None)
        if new_pill is None:
            return True
        try:
            from core.design_tokens import load_appearance_prefs
            return bool(load_appearance_prefs().get("show_legacy_orb", False))
        except Exception:
            return False

    def apply(self):
        p=self.prefs
        self.win.orb_captions=p["captions"]
        self.win.companion_input=p["input"]
        self.win.companion_output=p["output"]
        allow_legacy = self._legacy_overlay_enabled()
        flags=FLAGS | (Qt.WindowType.WindowStaysOnTopHint if p["top"] else Qt.WindowType.Widget)
        for widget in (self.orb,self.panel,self.pill):
            # A Tool popup can send keyboard input to the underlying Workspace on Windows.
            if widget is self.panel:
                widget.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint | (flags & Qt.WindowType.WindowStaysOnTopHint))
            else:
                widget.setWindowFlags(flags | Qt.WindowType.WindowDoesNotAcceptFocus)
        s=self.orb._orb_size=p["size"]
        if p["interface"]=="Compact":
            self.orb.clearMask()
            self.orb.setFixedSize(round(s*104/54),round(s*36/54))
        else:
            self.orb.setFixedSize(s,s)
            self.orb.setMask(QRegion(0,0,s,s,QRegion.RegionType.Ellipse))
        self.orb._glow_cache.clear()
        self.orb.setWindowOpacity(p["opacity"]/100)
        self.panel.setStyleSheet(style(p["theme"])+"""
            QFrame#Capsule {border-radius:23px}
            QLineEdit,QTextBrowser {background:transparent;border:none;padding:2px 5px}
            QPushButton {border-radius:16px;padding:0;font:600 13pt 'Segoe UI'}
            QPushButton#Gold {background:#ffc45b}
            QPushButton#Stop {color:#ce523b}
            QLabel {font:600 9pt 'Segoe UI'}
        """)
        self.pill.setStyleSheet(style(p["theme"]))
        self.panel.setMinimumWidth(360)
        self.place()
        if allow_legacy:
            self.orb.setVisible(p["visible"])
        else:
            self.orb.hide()
            self.orb._anim_timer.stop()
            self.pill.hide()
            if self.panel.isVisible():
                self.panel.hide()
        self.refresh_rate()
        self.sync()

    def place(self):
        p=self.prefs
        screen=next((s for s in QApplication.screens() if s.name()==p["monitor"]),None)
        saved=(p["x"],p["y"]) if screen and None not in (p["x"],p["y"]) else None
        screen=screen or QApplication.primaryScreen()
        self.orb.move(*fit_position(screen.availableGeometry().getRect(),(self.orb.width(),self.orb.height()),saved))
        self.align()

    def align(self):
        c=self.orb.geometry().center()
        screen=QApplication.screenAt(c) or QApplication.primaryScreen()
        bounds=screen.availableGeometry()
        for obj in (self.panel,self.pill):
            if not obj.isVisible():
                continue
            top=self.orb.geometry().bottom()+4
            if top+obj.height()>bounds.bottom():
                top=self.orb.y()-obj.height()-4
            obj.move(*fit_position(bounds.getRect(),(obj.width(),obj.height()),(c.x()-obj.width()//2,top)))

    def remember_position(self):
        screen=QApplication.screenAt(self.orb.geometry().center()) or QApplication.primaryScreen()
        self.prefs.update(x=self.orb.x(),y=self.orb.y(),monitor=screen.name())
        self.place()
        self.refresh_rate(screen)
        self.save()

    def collapse(self):
        self.panel.closing=True
        self.panel.resize_to(1)
        if not self.panel.motion.state().value:
            self.panel.settled()

    def pill_action(self):
        if self.command or self.asking or self.pick_at or not self.vision.stop.is_set() or self.voice=="SPEAKING":
            self.stop()
        else:
            self.toggle_panel()

    def toggle_panel(self):
        if self.panel.isVisible():
            self.collapse()
        else:
            self.panel.closing=False
            self.panel.target=0
            self.panel.reflow(1)
            self.panel.show()
            if QApplication.platformName()=="windows":
                import ctypes
                api=ctypes.windll.user32
                hwnd=ctypes.c_void_p(int(self.panel.winId()))
                flags=api.GetWindowLongW(hwnd,-20)
                api.SetWindowLongW(hwnd,-20,(flags|0x80)&~0x40000)
            self.sync()
            self.panel.raise_()
            self.panel.activateWindow()
            self.entry.setFocus()

    def show_workspace(self):
        self.collapse()
        self.win.raise_workspace()

    def set_voice(self,state):
        if self.dead:
            return
        if state.upper()=="LISTENING" and self.voice=="SPEAKING":
            self.wave.levels=[0.]*11
            self.wave.update()
        self.voice=state.upper()
        self.sync()

    def mute_changed(self,muted):
        if not self.dead:
            if muted:
                self.orb.set_audio_level(0.)
                if self.voice=="LISTENING":
                    self.voice="IDLE"
            self.sync()

    def audio(self,value):
        if not self.dead and (self.voice=="SPEAKING" or not self.win.muted):
            self.orb.set_audio_level(value)
            self.wave.feed(value)

    def partial(self,text):
        if not self.dead and not self.win.muted and text.strip():
            self.activities.pulse("SPEECH",.7)
        if not self.dead and self.panel.isVisible() and not self.asking and not self.win.muted and self.prefs["captions"]:
            self.readout.setPlainText("… "+text)
            # Partial speech may prepare a route hint, never enqueue an action.
            if not self.command and self.vision.stop.is_set():
                self.status.setText("Listening · "+("possible task" if route(text)=="run" else "question"))

    def transcript(self,text):
        if self.dead or not self.panel.isVisible() or self.asking:
            return
        if text.startswith(("User (Voice","JARVIS:","You:")):
            self.readout.setPlainText(text.partition(":")[2].strip()[:1800])

    def toggle_mic(self):
        self.win._toggle_mic_mute()

    def talk(self):
        if self.win.muted:
            self.readout.setPlainText("Enable the mic first, then press Talk.")
        else:
            self.win._trigger_voice_turn()

    def begin(self,text):
        self.resume_target=None
        self.resume_at=0
        self.input_stamp=None
        self.command="Running command"
        self.pause_btn.setText("Pause")
        self.pending=self.failed=False
        self.sync()

    def finish(self,res):
        if self.dead:
            return
        self.command=""
        self.resume_at=0
        status=str(res.get("status",""))
        self.pending=bool(res.get("requires_confirmation") or res.get("needs_clarification")
                          or any(k in status for k in ("REQUIRED","CLARIF","AMBIGUOUS")))
        self.failed=not self.pending and not res.get("success",False)
        if not self.pending and not self.failed and res.get("verified"):
            self.activities.pulse("COMPLETED")
        self.reply=str(res.get("message",""))[:1800]
        if not self.asking:
            self.readout.setPlainText(self.reply)
        self.sync()

    def sync(self):
        if self.dead:
            return
        mic=self.win.muted
        mode=phase("THINKING" if self.asking else self.voice,mic,bool(self.command),self.pending,self.failed)
        if self.orb.mode!=mode:
            self.wave.levels=[0.]*11
            self.wave.update()
        _use_legacy_pill = self._legacy_overlay_enabled()
        if _use_legacy_pill:
            self.orb.set_mode(mode)
            self.orb.update()
        else:
            self.orb.hide()
            self.orb._anim_timer.stop()
        self.wave.setVisible(mode in ("LISTENING","SPEAKING"))
        observing=not self.vision.stop.is_set()
        self.active_signals=self.activities.read(self.voice,mic,bool(self.command),self.asking,observing,self.pending,self.failed)
        self.orb.setAccessibleDescription(" · ".join(Activities.labels[x] for x in self.active_signals))
        self.eye.setText("Stop view" if observing or self.pick_at else "Observe window")
        label={"MUTED":"Mic off","IDLE":"Ready","WORKING":self.command or "Working",
               "THINKING":"Thinking…","WAITING":"Input needed","ERROR":"Check response",
               "SPEAKING":"Speaking","LISTENING":"Listening"}[mode]
        if self.pick_at:
            label="Switch to the window to observe…"
        elif observing:
            target=self.vision.target
            label="◉ "+target[3]+" · "+self.vision.status if target else "View off"
        self.status.setText(label+("  •  Mic off" if mic and mode!="MUTED" else ""))
        self.orb.setToolTip(self.orb.accessibleDescription()+" • Drag to move • Right-click for settings")
        if self.command or self.asking or self.pick_at or observing or mode=="SPEAKING":
            label+="   ■ Stop"
        if label!=self.pill.text():
            self.pill.setText(label)
            self.pill.adjustSize()
        _use_legacy_pill = self._legacy_overlay_enabled()
        if not _use_legacy_pill and self.orb.isVisible():
            self.orb.hide()
            self.orb._anim_timer.stop()
        self.pill.setVisible(_use_legacy_pill and self.orb.isVisible() and not self.panel.isVisible() and
            (observing or bool(self.pick_at) or mode in ("WORKING","THINKING","WAITING","ERROR","SPEAKING")))
        active=bool(self.command or self.asking or observing or self.pick_at or
                    mode in ("WORKING","THINKING","LISTENING","SPEAKING","WAITING") or
                    (self.game_thread and self.game_thread.is_alive()))
        self.halt.setVisible(active)
        self.status.setVisible(active or self.failed)
        if QApplication.platformName()=="windows":
            if active and not self.panel.guard.isActive():
                self.panel.guard.start()
            elif not active:
                self.panel.guard.stop()
        self.resize_reply()
        self.align()

    def resize_reply(self):
        if self.dead or self.panel.closing:
            return
        shown=bool(self.readout.toPlainText())
        self.readout.setVisible(shown)
        h=0
        if shown:
            doc=self.readout.document()
            doc.setTextWidth(306)
            h=min(148,max(32,int(doc.size().height())+10))
        self.readout.setFixedHeight(h)
        self.panel.resize_to(48+(h+3 if h else 0)+(26 if not self.status.isHidden() else 0))

    def forget(self):
        if QMessageBox.question(self.panel,"Forget local conversation?",
                "Clear the current companion replies and local follow-up context? Workspace history is preserved.",
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel)!=QMessageBox.StandardButton.Yes:
            return
        if self.asking:
            self.ask_stop.set()
            self.asking=False
        self.history.clear()
        self.timer.setInterval(250)
        self.current_context=""
        self.mailbox.clear()
        self.question=self.reply=""
        self.readout.clear()
        self.sync()

    def clear_marks(self):
        if self.marks:
            self.marks.dismiss()
            self.marks.deleteLater()
            self.marks=None

    def annotate(self,query=""):
        from core.live_marks import overlay
        self.clear_marks()
        self.marks=overlay(self,query)
        if self.marks:
            self.collapse()
        else:
            self.readout.setPlainText("Observe a supported window first. For automatic marking, name a visible control such as File or Edit.")

    def submit(self):
        q=self.entry.text().strip()
        if not q:
            return
        choice=route(q,self.pending)
        if choice=="run":
            self.run()
        elif choice=="ask":
            self.ask()
        else:
            self.entry.clear()
            if choice=="stop":
                self.stop()
            elif choice=="clear":
                self.clear_marks()
            elif choice=="flow":
                import re
                from core.flow_board import flow
                _,_,steps=q.partition(":")
                if not steps:
                    self.board()
                    self.diagram.create()
                else:
                    try:
                        data=flow([s.strip() for s in re.split(r"\s*(?:->|→|\n)\s*",steps)])
                    except ValueError as error:
                        self.readout.setPlainText(str(error))
                        return
                    self.board()
                    if self.diagram.discard():
                        self.diagram.draw(data)
                        self.diagram.dirty=True
                        self.diagram.note.setText(f"{len(self.diagram.items)} elements · Save copy to keep this chart")
            elif choice=="locate":
                self.annotate(q)
            elif self.command and ((choice=="resume")== (self.pause_btn.text()=="Resume")):
                self.pause()

    def run(self):
        text=self.entry.text().strip()
        if not text:
            return
        if self.win._worker and self.win._worker.isRunning():
            self.readout.setPlainText("A command is active. Ask locally or stop it first.")
            return
        if self.win.chat_input.text().strip():
            self.readout.setPlainText("Finish the draft in Workspace first.")
            return
        self.entry.clear()
        self.win.chat_input.setText(text)
        self.win.send_chat_command()

    def ask(self, use_image=False):
        q=self.entry.text().strip()
        if not q or self.asking:
            return
        if self.ask_thread and self.ask_thread.is_alive():
            self.readout.setPlainText("Previous stream is closing. Try again shortly.")
            return
        if time.monotonic()-self.last_turn>300:
            self.history.clear()
        revision=self.vision.changes
        context,png=self.vision.snapshot()
        if revision!=self.vision.changes:
            self.readout.setPlainText("Window changed. Ask again on the current view.")
            return
        if use_image and not png:
            self.readout.setPlainText("Start Read window text locally and select an eligible window first.")
            return
        self.pending=self.failed=False
        self.entry.clear()
        self.readout.setPlainText("Connecting to Ollama…")
        self.asking=True
        self.ask_stop=stop=threading.Event()
        self.question=q
        self.screen_question=bool(context)
        self.current_context=context
        self.frame_id=revision
        history=list(self.history)
        self.mailbox=box=deque(maxlen=1)
        model=self.prefs["model"]
        preferences=self.prefs["instructions"]
        def ask_worker():
            answer=""
            try:
                if use_image:
                    from core.local_view import vision_answer
                    stream=vision_answer(q,png,stop)
                else:
                    stream=local_stream(q,history,context,model,stop,preferences)
                for piece in stream:
                    if stop.is_set():
                        return
                    answer+=piece
                    box.append((answer,False,False))
                if not stop.is_set():
                    box.append((answer,True,False))
            except Exception as exc:
                if not stop.is_set():
                    message="Incomplete response. Check Ollama and retry."
                    if use_image:
                        from core.local_view import VisionUnavailable, ocr_fallback
                        message=str(exc) if isinstance(exc,VisionUnavailable) else "Image response unavailable. Check Ollama and try again."
                        fallback=ocr_fallback(context)
                        if fallback:
                            message+="\n"+fallback
                            answer=""
                    box.append((answer+"\n"+message,True,True))
        self.ask_thread=threading.Thread(target=ask_worker,daemon=True,name="Orb-local-QA")
        self.ask_thread.start()
        self.timer.setInterval(40)
        self.sync()

    def poll(self):
        if self.dead:
            return
        if self.activities.until:
            signals=self.activities.read(self.voice,self.win.muted,bool(self.command),self.asking,
                                         not self.vision.stop.is_set(),self.pending,self.failed)
            if signals!=self.active_signals:
                self.sync()
        if self.resume_at and time.monotonic()>=self.resume_at:
            self.resume_at=0
            worker=self.win._worker
            if worker and worker.isRunning() and worker.control.paused.is_set():
                try:
                    if foreground()!=self.resume_target:
                        raise PermissionError
                    self.resume_target=None
                    self.pause()
                except Exception:
                    self.command="Window changed · still paused"
                    self.sync()
        if self.marks and not self.marks.isVisible():
            self.clear_marks()
        if self.game_result:
            self.readout.setPlainText(self.game_result.pop())
            self.sync()
        if self.pick_at and time.monotonic()>=self.pick_at:
            self.pick_at=0
            try:
                target=foreground()
                excluded={s.strip().lower() for s in self.prefs["excluded"].split(",")}
                from core.local_view import PIXEL_APPS
                if target[3] in excluded or target[3] not in (PIXEL_APPS if self.pixels else SUPPORTED):
                    raise PermissionError
                revision=self.selection_rev
                if QMessageBox.question(self.orb,"Confirm observed window",
                        (f"Read pixels and text of {target[3]} locally? Keep private material out of this window." if self.pixels else
                         f"Read control types from the selected {target[3]} window while it is active?"),
                        QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.Cancel,
                        QMessageBox.StandardButton.Cancel)==QMessageBox.StandardButton.Yes and not self.dead and revision==self.selection_rev and self.orb.isVisible():
                    self.vision.start(target,excluded,self.pixels)
            except Exception:
                self.readout.setPlainText("No approved window found. Check Screen Access and exclusions.")
                self.failed=True
            self.sync()
        if not self.vision.stop.is_set():
            if not privacy_ok() or not self.orb.isVisible():
                self.end_view()
            self.sync()
        elif self.eye.text()=="Stop view" and not self.pick_at:
            self.end_view()
            self.sync()
        if self.asking and self.screen_question and not self.vision.still_current(self.current_context,self.frame_id):
            self.ask_stop.set()
            self.asking=False
            self.timer.setInterval(250)
            self.readout.setPlainText("Window changed or sample expired. Ask again on the current view.")
            self.sync()
        if self.asking and self.mailbox:
            data,done,error=self.mailbox.pop()
            self.readout.setPlainText(data)
            self.readout.verticalScrollBar().setValue(self.readout.verticalScrollBar().maximum())
            if done:
                self.asking=False
                self.timer.setInterval(250)
                self.failed=error
                if not error and not self.screen_question:
                    self.history.append((self.question,data))
                    self.last_turn=time.monotonic()
                self.sync()

    def observe(self,pixels=False):
        if self.pick_at or not self.vision.stop.is_set():
            self.end_view()
        elif not privacy_ok():
            self.readout.setPlainText("Enable Screen Access in Workspace Settings and turn off Privacy Pause first.")
        elif QMessageBox.question(self.panel,"Observe one window?",
                ("Switch to a non-sensitive Notepad, Calculator or Paint window in 4 seconds. "
                 "Read pixels and text locally while active. No saved screenshots. Stop view to end." if pixels else
                 "Switch to an allowed app within 4 seconds. Read control types locally while it is active. "
                 "No screenshots or document text. Click Stop view to end."),
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel)==QMessageBox.StandardButton.Yes:
            self.pixels=pixels
            self.pick_at=time.monotonic()+4
            self.panel.hide()
        self.sync()

    def end_view(self):
        self.selection_rev+=1
        self.pick_at=0
        self.clear_marks()
        self.vision.close()
        self.current_context=""
        if getattr(self,"screen_question",False):
            self.ask_stop.set()
            self.asking=False
            self.timer.setInterval(250)
            self.readout.clear()
            self.screen_question=False

    def pause(self):
        worker=self.win._worker
        if not worker or not worker.isRunning():
            return
        event=worker.control.paused
        if event.is_set():
            if self.resume_target:
                self.resume_at=time.monotonic()+4
                self.command="Return to the same window in 4 s"
                self.collapse()
                self.sync()
                return
            event.clear()
            self.command="Running command"
            self.pause_btn.setText("Pause")
        else:
            event.set()
            self.command="Pause at next step"
            self.pause_btn.setText("Resume")
        self.sync()

    def stop(self):
        if self.dead:
            return
        self.resume_at=0
        self.ask_stop.set()
        self.game_stop.set()
        self.activities.until.clear()
        self.activities.pulse("INTERRUPTED")
        self.game_result.clear()
        self.asking=False
        self.timer.setInterval(250)
        self.end_view()
        self.win._cancel_active_command()
        if self.command:
            self.command="Stop requested"
        self.pause_btn.setText("Pause")
        self.failed=self.pending=False
        self.readout.setPlainText("Stop requested. Check any action already submitted.")
        self.sync()

    def emergency(self):
        if not self.dead:
            if not self.win.muted:
                self.win.muted=True
            self.stop()

    def board(self):
        from core.flow_board import Board
        if not getattr(self,"diagram",None):
            self.diagram=Board(self.win)
        self.collapse()
        self.diagram.show()
        self.diagram.raise_()
        self.diagram.activateWindow()

    def game_menu(self):
        from core.board_controls import play
        if self.game_thread and self.game_thread.is_alive():
            self.readout.setPlainText("Wait for the current move receipt.")
            return
        options=QMenu()
        for move in ("Open","Read","Left","Right","Up","Down"):
            options.addAction(move)
        selected=options.exec(self.panel.mapToGlobal(QPoint(100,220)))
        if not selected:
            return
        move=selected.text().lower()
        if "chrome.exe" in {v.strip().lower() for v in self.prefs["excluded"].split(",")}:
            self.readout.setPlainText("Chrome is excluded in privacy settings.")
            return
        if move!="open" and not privacy_ok():
            self.readout.setPlainText("Enable Screen Access to read a game board.")
            return
        self.game_stop=stop=threading.Event()
        results=self.game_result
        def task():
            result=play(move,stop)
            if not stop.is_set():
                results.append(result)
        self.game_thread=threading.Thread(target=task,daemon=True,name="Orb-2048")
        self.game_thread.start()
        self.readout.setPlainText("Checking Chrome…")
        self.sync()

    def menu(self,pos):
        menu=QMenu()
        menu.addAction("Open Workspace",self.show_workspace)
        menu.addAction("Enable microphone" if self.win.muted else "Mute microphone",self.toggle_mic)
        menu.addAction("Stop",self.emergency)
        menu.addAction("Appearance and privacy",self.settings)
        menu.addAction("Hide orb",self.hide)
        menu.exec(pos)

    def hide(self):
        self.end_view()
        self.prefs["visible"]=False
        self.panel.hide()
        self.orb.hide()
        self.pill.hide()
        self.save()

    def settings(self):
        dialog=QDialog(self.panel if self.panel.isVisible() else self.win)
        dialog.setWindowTitle("Integrations · JARVIS Live Companion")
        form=QFormLayout(dialog)
        fields={}
        for k,name in (("visible","Show companion"),("top","Always on top"),("idle","Idle breathing"),("reduced","Reduce motion"),("guide_cursor","Show guide pointer"),("captions","Local partial captions"),("takeover","Pause on desktop input")):
            field=QCheckBox(name)
            field.setChecked(self.prefs[k])
            form.addRow(field)
            fields[k]=field.isChecked
        for k,name,minimum,maximum in (("size","Size · px",40,60),("opacity","Opacity · %",45,100),
                                       ("glow","Glow",0,100),("rate","Hz cap · 0 = display",0,200)):
            field=QSpinBox()
            field.setRange(minimum,maximum)
            field.setValue(self.prefs[k])
            form.addRow(name,field)
            fields[k]=field.value
        for k,label,options in (("interface","Interface",["Compact","Golden Orb"]),
                                 ("performance","Performance",["Eco","Balanced","Performance"]),
                                 ("theme","Appearance",["System","Light","Dark"]),
                                 ("model","Local Q&A",["Automatic","gemma3:4b","llama3.1:8b","qwen2.5:7b"])):
            field=QComboBox()
            field.addItems(options)
            field.setCurrentText(self.prefs[k])
            form.addRow(label,field)
            fields[k]=field.currentText
        from core.live_devices import device_options
        device_options(dialog,form,fields,self.prefs)
        instructions=QLineEdit(self.prefs["instructions"])
        instructions.setMaxLength(400)
        form.addRow("Local reply preferences",instructions)
        fields["instructions"]=instructions.text
        ink=QComboBox()
        ink.addItems(["#ffad18","#30a3ff","#d74861","#36bc87"])
        ink.setCurrentText(self.prefs["ink"])
        form.addRow("Annotation colour",ink)
        fields["ink"]=ink.currentText
        width=QSpinBox()
        width.setRange(1,12)
        width.setValue(self.prefs["thickness"])
        fields["thickness"]=width.value
        form.addRow("Stroke width",width)
        excluded=QLineEdit(self.prefs["excluded"])
        excluded.setPlaceholderText("chrome.exe, notepad.exe")
        form.addRow("Exclude apps",excluded)
        fields["excluded"]=excluded.text
        reset=QCheckBox("Return to top center")
        form.addRow(reset)
        frames=sorted(self.orb.intervals)
        form.addRow(QLabel(f"Timer p95 · {frames[int(.95*len(frames))]:.1f} ms" if frames else "Animation timer idle"))
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            self.end_view()
            self.prefs.update({k:v() for k,v in fields.items()})
            if reset.isChecked():
                self.prefs.update(x=None,y=None,monitor="")
            self.save()
            self.panel.hide()
            self.apply()
        dialog.deleteLater()

    def shutdown(self):
        if self.dead:
            return
        self.dead=True
        self.clear_marks()
        self.panel.motion.stop()
        self.panel.guard.stop()
        self.game_stop.set()
        self.ask_stop.set()
        self.vision.close()
        for worker in (self.game_thread,self.ask_thread,self.vision.worker):
            if worker and worker.is_alive():
                worker.join(.12)
        self.timer.stop()
        app = QApplication.instance()
        if app is not None:
            for sig in (app.screenRemoved, app.screenAdded):
                try:
                    sig.disconnect(self.screen_change)
                except Exception:
                    pass
        for sig, fn in (
            (self.win.runtime_state, self.set_voice),
            (self.win.runtime_mute, self.mute_changed),
            (self.win.runtime_audio_level, self.audio),
            (self.win.runtime_log, self.transcript),
            (self.win.orb_partial, self.partial),
        ):
            try:
                sig.disconnect(fn)
            except Exception:
                pass
        if self.hotkey.active and app is not None:
            app.removeNativeEventFilter(self.hotkey)
            self.hotkey.release()
        self.orb.detach()
        for widget in (self.panel,self.pill,self.orb):
            widget.hide()
            widget.deleteLater()
