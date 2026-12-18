"""Local whiteboard backed by editable Excalidraw files. Never executes file content."""
import copy
import json
from pathlib import Path
import random
import uuid
from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QColor, QPen, QPainter, QBrush
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGraphicsScene, QGraphicsView,
    QGraphicsRectItem, QGraphicsItem, QGraphicsTextItem, QPushButton, QFileDialog, QInputDialog,
    QMessageBox, QLabel)


def element(kind, x, y, w, h, **extra):
    return dict(id=uuid.uuid4().hex, type=kind, x=x, y=y, width=w, height=h, angle=0,
                strokeColor="#664418",backgroundColor="#ffedbe" if kind=="rectangle" else "transparent",
                fillStyle="solid",strokeWidth=2,strokeStyle="solid",roughness=0,opacity=100,
                groupIds=[],roundness=None,seed=random.randrange(1,2**30),version=1,
                versionNonce=random.randrange(1,2**30),isDeleted=False,boundElements=None,
                link=None,locked=False,**extra)


def flow(labels):
    if not 1 <= len(labels) <= 40 or any(not x.strip() or len(x)>64 for x in labels):
        raise ValueError("Use 1–40 steps with 1–64 characters per label.")
    rows=[]
    for i,label in enumerate(labels):
        y=i*114
        width=max(240,len(label)*12+32)
        rows.append(element("rectangle",0,y,width,68))
        rows.append(element("text",14,y+20,width-28,26,text=label,originalText=label,
                            fontSize=20,fontFamily=2,textAlign="left",verticalAlign="top",
                            containerId=None,lineHeight=1.25,autoResize=True))
        if i+1<len(labels):
            rows.append(element("arrow",115,y+70,0,42,points=[[0,0],[0,42]],
                                startArrowhead=None,endArrowhead="arrow",startBinding=None,endBinding=None))
    return {"type":"excalidraw","version":2,"source":"JARVIS","elements":rows,"files":{},
            "appState":{"viewBackgroundColor":"#ffffff"}}


def load_board(path):
    if path.stat().st_size > 4_000_000:
        raise ValueError("Board exceeds 4 MB.")
    data=json.loads(path.read_text(encoding="utf-8-sig"))
    rows=data.get("elements",[]) if isinstance(data,dict) else []
    if not isinstance(rows,list) or not rows or len(rows)>500 or data.get("type")!="excalidraw":
        raise ValueError("Expected an Excalidraw file with 1–500 elements.")
    for row in rows:
        if not isinstance(row,dict) or row.get("type") not in {"rectangle","text","arrow","line"}:
            raise ValueError("This editor supports text, rectangles, lines and arrows.")
        if any(type(row.get(k)) not in (int,float) or not abs(row[k])<100000 for k in ("x","y","width","height")):
            raise ValueError("Invalid coordinates.")
        if row.get("angle") or row.get("isDeleted") or row.get("locked"):
            raise ValueError("Use Excalidraw for rotated, deleted or locked elements.")
        if row["type"]=="text" and (not isinstance(row.get("text"),str) or len(row["text"])>2000):
            raise ValueError("Invalid text.")
        if row["type"] in ("arrow","line"):
            pts=row.get("points")
            if not isinstance(pts,list) or not 2<=len(pts)<=100 or any(
                    not isinstance(p,list) or len(p)!=2 or any(type(n) not in (int,float) or not abs(n)<100000 for n in p)
                    for p in pts):
                raise ValueError("Unsupported path.")
    return data


class Board(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("JARVIS  /  Flow board")
        self.resize(820,600)
        layout=QVBoxLayout(self)
        bar=QHBoxLayout()
        layout.addLayout(bar)
        self.scene=QGraphicsScene(self)
        self.view=QGraphicsView(self.scene)
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.view.setBackgroundBrush(QColor("#fffcf5"))
        layout.addWidget(self.view)
        self.note=QLabel("Drag to move. Select a label and choose Rename. Export saves a new editable copy.")
        layout.addWidget(self.note)
        for title,fn in (("Flowchart",self.create),("Box",self.add_box),("Label",self.label),
                         ("Connect",self.connect_boxes),("Rename",self.rename),("Open",self.open_file),
                         ("Save copy",self.export)):
            btn=QPushButton(title)
            btn.clicked.connect(lambda _,f=fn:f())
            bar.addWidget(btn)
        self.data={"type":"excalidraw","version":2,"elements":[],"files":{},"appState":{}}
        self.items=[]
        self.dirty=False
        self.scene.changed.connect(self.track)

    def track(self,*_):
        if any(i.pos().x()!=r["x"] or i.pos().y()!=r["y"] for i,r in self.items):
            self.dirty=True

    def discard(self):
        self.track()
        return not self.dirty or QMessageBox.question(self,"Unsaved diagram","Discard changes to this diagram?",
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.Cancel,QMessageBox.StandardButton.Cancel)==QMessageBox.StandardButton.Yes

    def reject(self):
        if self.discard():
            super().reject()

    def draw(self,data):
        self.items.clear()
        self.scene.clear()
        self.data=data
        for row in data["elements"]:
            self.insert(row)
        self.view.centerOn(120,125)

    def insert(self,r):
        typ=r["type"]
        pen=QPen(QColor("#96672b"),2)
        if typ=="text":
            item=self.scene.addText("")
            item.setPlainText(r["text"])
            font=item.font()
            font.setPixelSize(20)
            item.setFont(font)
            item.setDefaultTextColor(QColor("#382608"))
            item.setZValue(2)
        elif typ=="rectangle":
            item=self.scene.addRect(0,0,r["width"],r["height"],pen,QBrush(QColor("#ffedbe")))
        else:
            from PyQt6.QtGui import QPainterPath
            import math
            pts=r["points"]
            path=QPainterPath()
            path.moveTo(*pts[0])
            for pt in pts[1:]:
                path.lineTo(*pt)
            if typ=="arrow":
                x,y=pts[-1]
                a=math.atan2(y-pts[-2][1],x-pts[-2][0])
                for angle in (a-.48,a+.48):
                    path.moveTo(x,y)
                    path.lineTo(x-11*math.cos(angle),y-11*math.sin(angle))
            item=self.scene.addPath(path,pen)
        item.setPos(r["x"],r["y"])
        item.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable|QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        self.items.append((item,r))

    def add(self,r):
        self.data["elements"].append(r)
        self.insert(r)
        self.dirty=True

    def create(self):
        text,ok=QInputDialog.getMultiLineText(self,"Create flowchart","One step per line")
        if ok:
            try:
                data=flow([x.strip() for x in text.splitlines() if x.strip()])
                if self.discard():
                    self.draw(data)
                    self.dirty=True
            except ValueError as e:
                self.note.setText(str(e))

    def add_box(self):
        self.add(element("rectangle",0,self.scene.itemsBoundingRect().bottom()+30,240,68))
        self.view.ensureVisible(self.items[-1][0])

    def label(self):
        text,ok=QInputDialog.getText(self,"Label","Text")
        if ok and text.strip():
            r=element("text",20,20,len(text)*12,26,text=text,originalText=text,fontSize=20,
                      fontFamily=2,lineHeight=1.25,verticalAlign="top",textAlign="left")
            self.add(r)
            self.view.ensureVisible(self.items[-1][0])

    def rename(self):
        for item,row in self.items:
            if item.isSelected() and row["type"]=="text":
                text,ok=QInputDialog.getText(self,"Rename","Text",text=row["text"])
                if ok and text.strip():
                    item.setPlainText(text)
                    row.update(text=text,originalText=text,width=len(text)*12)
                    self.dirty=True
                return
        self.note.setText("Select a text label first.")

    def connect_boxes(self):
        selected=[item.sceneBoundingRect() for item,r in self.items if r["type"]=="rectangle" and item.isSelected()]
        if len(selected)!=2:
            self.note.setText("Ctrl-click two boxes to connect them.")
            return
        a,b=selected
        dx,dy=b.center().x()-a.center().x(),b.center().y()-a.center().y()
        if abs(dx)>abs(dy):
            x,y=(a.right() if dx>=0 else a.left()),a.center().y()
            dx=(b.left() if dx>=0 else b.right())-x
        else:
            x,y=a.center().x(),(a.bottom() if dy>=0 else a.top())
            dy=(b.top() if dy>=0 else b.bottom())-y
        self.add(element("arrow",x,y,abs(dx),abs(dy),points=[[0,0],[dx,dy]],endArrowhead="arrow",startArrowhead=None))

    def open_file(self):
        file,_=QFileDialog.getOpenFileName(self,"Open diagram","","Excalidraw (*.excalidraw)")
        if file:
            try:
                data=load_board(Path(file))
                if self.discard():
                    self.draw(data)
                    self.dirty=False
            except (OSError,ValueError):
                self.note.setText("Unsupported board. Open the original in Excalidraw.")

    def export(self):
        if not self.items:
            return
        file,_=QFileDialog.getSaveFileName(self,"Save a new copy","diagram.excalidraw","Excalidraw (*.excalidraw)")
        if not file:
            return
        path=Path(file).with_suffix(".excalidraw")
        for item,row in self.items:
            row.update(x=item.x(),y=item.y())
        try:
            with path.open("x",encoding="utf8") as output:
                json.dump(self.data,output,ensure_ascii=False,allow_nan=False)
            if load_board(path)!=self.data:
                raise ValueError
            self.note.setText(f"Verified {len(self.items)} elements in {path.name}")
            self.dirty=False
        except (OSError,ValueError):
            self.note.setText("Could not verify a new file. Choose a different filename.")
