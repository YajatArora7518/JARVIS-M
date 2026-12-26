"""Ephemeral, window-bound marks. Never synthesize input into another app."""
import ctypes
import json
import math
import os
import re
import time

from PyQt6.QtCore import Qt, QRect, QRectF, QPointF, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QWidget, QMenu, QInputDialog

from core.companion_runtime import foreground, privacy_ok

TOOLS=("Arrow","Circle","Box","Highlight","Underline","Ink","Number","Text")


def match_anchor(data,query):
    hits=[item for item in data.get("anchors",[]) if re.search(
        r"\b"+re.escape(item[0])+r"\b",query,re.I)]
    return hits[0] if len(hits)==1 else None


def translated_origin(bounds,current,scale,area):
    """Follow translations on one display. Layout changes invalidate the marks."""
    x,y,r,b=current
    if (r-x,b-y)!=(bounds[2]-bounds[0],bounds[3]-bounds[1]) or scale<=0:
        return None
    left=area.x()+round((x-area.x())/scale)
    top=area.y()+round((y-area.y())/scale)
    if not area.adjusted(-12,-12,12,12).contains(QRect(left,top,round((r-x)/scale),round((b-y)/scale))):
        return None
    return left,top


def overlay(owner,query):
    target=owner.vision.target
    raw=owner.vision.read()
    if not raw or not target:
        return None
    data=json.loads(raw)
    anchor=match_anchor(data,query) if query else None
    if query and not anchor:
        return None
    import win32gui
    bounds=tuple(data["bounds"])
    if tuple(win32gui.GetWindowRect(target[0]))!=bounds:
        return None
    scale=ctypes.windll.user32.GetDpiForWindow(ctypes.c_void_p(target[0]))/96
    if not scale:
        return None
    screen=next((s for s in owner.orb.screen().virtualSiblings()
                 if s.geometry().x()<=bounds[0]<s.geometry().x()+s.geometry().width()*s.devicePixelRatio()
                 and s.geometry().y()<=bounds[1]<s.geometry().y()+s.geometry().height()*s.devicePixelRatio()),None)
    if not screen or abs(screen.devicePixelRatio()-scale)>.02:
        return None
    area=screen.geometry()
    origin=translated_origin(bounds,bounds,scale,area)
    w,h=round((bounds[2]-bounds[0])/scale),round((bounds[3]-bounds[1])/scale)
    if w<50 or h<50 or not origin:
        return None
    left,top=origin
    marks=Marks(owner.prefs,editing=not query)
    marks.setGeometry(left,top,w,h)
    if anchor:
        name,x,y,width,height=anchor
        marks.guide(name,QRectF(x/scale,y/scale,width/scale,height/scale))
    def valid():
        if owner.dead or owner.vision.target!=target or owner.vision.stop.is_set() or not privacy_ok():
            return False
        active=foreground()
        if active!=target and active[1]!=os.getpid():
            return False
        if win32gui.IsIconic(target[0]):
            return False
        current=tuple(win32gui.GetWindowRect(target[0]))
        current_scale=ctypes.windll.user32.GetDpiForWindow(ctypes.c_void_p(target[0]))/96
        origin=translated_origin(bounds,current,scale,area)
        if not origin or current_scale!=scale:
            return False
        if anchor:
            sample=owner.vision.read()
            if not sample or match_anchor(json.loads(sample),query)!=anchor:
                return False
        if origin!=(marks.x(),marks.y()):
            marks.move(*origin)
        return True
    marks.validate=valid
    marks.show()
    marks.tick.start(120)
    return marks


class Marks(QWidget):
    def __init__(self,prefs,editing=True):
        flags=Qt.WindowType.Tool|Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowStaysOnTopHint
        if not editing:
            flags|=Qt.WindowType.WindowTransparentForInput|Qt.WindowType.WindowDoesNotAcceptFocus
        super().__init__(None,flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose,False)
        self.editing=editing
        self.pointer_enabled=not editing and prefs.get("guide_cursor",True)
        self.pointer=None
        self.reduced=prefs.get("reduced",False)
        self.motion=QTimer(self)
        self.motion.setTimerType(Qt.TimerType.PreciseTimer)
        self.motion.timeout.connect(self.advance_pointer)
        self.pen=QPen(QColor(prefs["ink"]),max(1,min(12,prefs["thickness"])),cap=Qt.PenCapStyle.RoundCap)
        self.rows=[]
        self.redo=[]
        self.draft=None
        self.tool="Arrow"
        self.until=time.monotonic()+(180 if editing else 8)
        self.tick=QTimer(self)
        self.tick.timeout.connect(self.check)
        self.validate=lambda:False
        if editing:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def check(self):
        try:
            if time.monotonic()<self.until and self.validate():
                return
        except Exception:
            pass
        self.dismiss()

    def dismiss(self):
        self.tick.stop()
        self.motion.stop()
        self.pointer=None
        self.hide()
        self.rows.clear()
        self.redo.clear()
        self.draft=None

    def guide(self,name,rect):
        base=rect.bottomLeft()+QPointF(10,42) if rect.top()<80 else rect.topLeft()+QPointF(10,-42)
        end=rect.bottomLeft() if rect.top()<80 else rect.topLeft()
        self.rows=[("Circle",[rect.topLeft()-QPointF(6,6),rect.bottomRight()+QPointF(6,6)],""),
                   ("Arrow",[base,end],""),
                   ("Text",[base+QPointF(8,0)],name.title())]
        if self.pointer_enabled:
            self.path=(base,rect.center())
            self.started=time.monotonic()
            self.pointer=rect.center() if self.reduced else base
            if not self.reduced:
                hz=min(200,max(30,self.screen().refreshRate() or 60))
                self.motion.start(round(1000/hz))
        self.update()

    def advance_pointer(self):
        if self.pointer is None or not self.isVisible():
            self.motion.stop()
            return
        t=min(1.,(time.monotonic()-self.started)/.38)
        start,end=self.path
        self.pointer=start+(end-start)*(t*t*(3-2*t))
        if t>=1:
            self.motion.stop()
        self.update()

    def change(self,action):
        if action=="Undo" and self.rows:
            self.redo.append(self.rows.pop())
        elif action=="Redo" and self.redo:
            self.rows.append(self.redo.pop())
        elif action=="Clear":
            self.rows.clear()
            self.redo.clear()
        elif action=="Done":
            self.dismiss()
        elif action in TOOLS:
            self.tool=action
        self.update()

    def mousePressEvent(self,e):
        if not self.editing:
            return
        if e.button()==Qt.MouseButton.RightButton:
            menu=QMenu()
            for action in (*TOOLS,"Undo","Redo","Clear","Done"):
                menu.addAction(action)
            item=menu.exec(e.globalPosition().toPoint())
            if item and self.isVisible():
                self.change(item.text())
        elif e.button()==Qt.MouseButton.LeftButton:
            if self.tool=="Text":
                text,ok=QInputDialog.getText(self,"Annotation","Label")
                if ok and text and self.isVisible():
                    self.rows.append(("Text",[e.position()],text[:100]))
                    self.redo.clear()
                    self.update()
            elif len(self.rows)<200:
                self.draft=(self.tool,[e.position(),e.position()],str(1+sum(t=="Number" for t,_,_ in self.rows)))

    def mouseMoveEvent(self,e):
        if self.draft:
            tool,pts,_=self.draft
            if tool=="Ink" and len(pts)<2500:
                pts.append(e.position())
            else:
                pts[-1]=e.position()
            self.update()

    def mouseReleaseEvent(self,e):
        if self.draft:
            self.mouseMoveEvent(e)
            self.rows.append(self.draft)
            self.draft=None
            self.redo.clear()
            self.update()

    def paintEvent(self,e):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.editing:
            p.fillRect(self.rect(),QColor(10,10,10,4))
            p.fillRect(6,6,295,28,QColor("#26232a"))
            p.setPen(QColor("white"))
            p.drawText(15,25,self.tool+"   ·   Right click for tools or Done")
        for kind,pts,text in self.rows+([self.draft] if self.draft else []):
            p.setPen(self.pen)
            a,b=pts[0],pts[-1]
            box=QRectF(a,b).normalized()
            if kind=="Arrow":
                p.drawLine(a,b)
                angle=math.atan2(b.y()-a.y(),b.x()-a.x())
                for t in (angle+.53,angle-.53):
                    p.drawLine(b,b-QPointF(14*math.cos(t),14*math.sin(t)))
            elif kind=="Circle":
                p.drawEllipse(box)
            elif kind=="Box":
                p.drawRect(box)
            elif kind=="Underline":
                p.drawLine(a,QPointF(b.x(),a.y()))
            elif kind=="Highlight":
                c=self.pen.color()
                c.setAlpha(76)
                p.fillRect(box,c)
            elif kind=="Ink":
                p.drawPolyline(QPolygonF(pts))
            else:
                w=max(28,p.fontMetrics().horizontalAdvance(text)+16)
                r=QRectF(a.x(),a.y()-14,w,28)
                p.fillRect(r,self.pen.color())
                p.setPen(QColor("#151313"))
                p.drawText(r,Qt.AlignmentFlag.AlignCenter,text)
        if self.pointer is not None:
            p.setBrush(self.pen.color())
            p.setPen(QPen(QColor("#242128"),1.5))
            p.drawPolygon(QPolygonF([self.pointer+QPointF(x,y) for x,y in
                         ((0,0),(3,21),(8,15),(13,24),(17,22),(12,13),(21,13))]))
        p.end()
