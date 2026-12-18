"""Scheduled Actions dialog, using the Workspace's existing palette."""
import datetime as dt
from PyQt6.QtCore import Qt, QTimer, QDateTime
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QLineEdit, QPlainTextEdit, QDateTimeEdit, QCheckBox, QComboBox, QPushButton,
    QMessageBox, QTableWidget, QTableWidgetItem, QHeaderView)
from core.scheduled_whatsapp import ScheduledActions, IST, exact_number


def operator_access(parent):
    from core.operator_actions import GROUPS, allowed
    from core.storage_security import atomic_write_json
    from core.user_storage import profile_root
    d = QDialog(parent)
    d.setWindowTitle("Operator access")
    box = QVBoxLayout(d)
    box.addWidget(QLabel("Limits for registered tools and scheduled actions.\nExisting approvals and Windows permissions still apply."))
    checks = {}
    for name, tools in GROUPS.items():
        toggle = QCheckBox(name)
        toggle.setChecked(allowed(tools.split()[0]))
        toggle.setToolTip(tools)
        box.addWidget(toggle)
        checks[name] = toggle
    save = QPushButton("Save for this profile")
    save.clicked.connect(d.accept)
    box.addWidget(save)
    if d.exec():
        if not atomic_write_json(profile_root()/"settings"/"operator-access.json",
                                 {k:v.isChecked() for k,v in checks.items()}):
            QMessageBox.warning(parent,"Access","Could not save restrictions.")
    d.deleteLater()


class ScheduledDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.store = ScheduledActions()
        self.setWindowTitle("Scheduled Actions · WhatsApp Desktop")
        self.resize(900, 510)
        box = QVBoxLayout(self)
        box.addWidget(QLabel("WhatsApp Desktop   /   India time (IST)"))
        box.addWidget(QLabel("Keep JARVIS running and Windows unlocked. Delivery depends on WhatsApp. Unknown outcomes are never retried."))
        bar = QHBoxLayout()
        box.addLayout(bar)
        self.pause = QCheckBox("Pause future dispatch")
        self.grace = QComboBox()
        for n in (1,5,15):
            self.grace.addItem(f"Mark missed after {n} min", n*60)
        paused, grace = self.store.policy()
        self.pause.setChecked(bool(paused))
        self.grace.setCurrentIndex(self.grace.findData(grace))
        self.pause.toggled.connect(self.policy)
        self.grace.currentIndexChanged.connect(self.policy)
        bar.addWidget(self.pause)
        bar.addWidget(self.grace)
        bar.addStretch()
        startup = QPushButton("Windows sign-in")
        startup.clicked.connect(self.startup)
        bar.addWidget(startup)
        self.grid = QTableWidget(0,5)
        self.grid.setHorizontalHeaderLabels(["When (IST)", "Recipient", "Message", "State", "Receipt"])
        self.grid.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.grid.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.grid.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.grid.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch)
        box.addWidget(self.grid)
        actions = QHBoxLayout()
        box.addLayout(actions)
        for title, fn in [("+ New",lambda:self.edit(None)),("Review / edit / reschedule",self.review),
                          ("Cancel selected",self.cancel),("Refresh",self.refresh),("Close",self.accept)]:
            button = QPushButton(title)
            button.clicked.connect(fn)
            actions.addWidget(button)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(10000)
        self.refresh()

    def startup(self):
        from actions.windows_startup import windows_startup
        import sys
        state = windows_startup("status")
        if not state.get("success") or not getattr(sys,"frozen",False):
            QMessageBox.information(self,"Startup","Configure sign-in from the installed application with registry access.")
            return
        action = "disable" if state.get("enabled") else "enable"
        if QMessageBox.question(self,"Windows sign-in", f"{action.title()} JARVIS at Windows sign-in for this user?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel) == QMessageBox.StandardButton.Yes:
            outcome = windows_startup(action)
            verify = windows_startup("status")
            confirmed = outcome.get("success") and verify.get("enabled") == (action=="enable")
            QMessageBox.information(self,"Windows sign-in",verify["result"] if confirmed else "Startup change not verified.")

    def policy(self):
        try:
            self.store.policy((self.pause.isChecked(), self.grace.currentData()))
        except Exception:
            self.reject()
            QMessageBox.warning(self.parent(), "Scheduled Actions", "Could not save. Reopen to verify settings.")

    def refresh(self):
        try:
            rows = self.store.rows()
        except Exception:
            self.timer.stop()
            QMessageBox.warning(self, "Scheduled Actions", "Cannot read the encrypted task store. Check Windows account and storage.")
            return
        if rows == getattr(self, "rows", None):
            return
        self.rows = rows
        self.grid.clearSelection()
        self.grid.setCurrentCell(-1,-1)
        self.grid.setRowCount(len(rows))
        for i, row in enumerate(rows):
            stamp = dt.datetime.fromtimestamp(row["due"], IST).strftime("%d %b %Y %H:%M")
            for j, value in enumerate((stamp + (" · weekly" if row["weekly"] else ""),
                    row["number"], row["text"][:60].replace("\n"," "), row["state"], row["reason"])):
                item = QTableWidgetItem(value)
                item.setToolTip("Execution ID  " + row["id"])
                self.grid.setItem(i,j,item)

    def selected(self):
        i = self.grid.currentRow()
        if i >= 0 and self.rows[i]["state"] in ("SCHEDULED", "DRAFT", "FAILED", "MISSED"):
            return self.rows[i]
        QMessageBox.information(self,"Scheduled Actions","Select a draft, pending, safely failed or missed action. Check uncertain outcomes in WhatsApp.")

    def review(self):
        row = self.selected()
        if row:
            self.edit(row)

    def cancel(self):
        row = self.selected()
        if row and row["state"] in ("SCHEDULED", "DRAFT"):
            if QMessageBox.question(self, "Cancel schedule", "Cancel this action including future repeats?") != QMessageBox.StandardButton.Yes:
                return
            try:
                self.store.cancel(row["id"])
            except Exception:
                QMessageBox.warning(self,"Scheduled Actions","Could not cancel. Check the latest state.")
            self.refresh()

    def edit(self, row):
        d = QDialog(self)
        d.setWindowTitle("Review WhatsApp message")
        form = QFormLayout(d)
        number = QLineEdit(row["number"] if row else "")
        number.setPlaceholderText("Exact saved name or +country number")
        body = QPlainTextEdit()
        body.setPlainText(row["text"] if row else "")
        stamp = dt.datetime.fromtimestamp(row["due"],IST) if row else dt.datetime.now(IST)+dt.timedelta(minutes=10)
        when = QDateTimeEdit(QDateTime.fromString(stamp.strftime("%Y-%m-%d %H:%M"),"yyyy-MM-dd HH:mm"))
        when.setDisplayFormat("ddd dd MMM yyyy HH:mm")
        when.setCalendarPopup(True)
        weekly = QCheckBox("Repeat weekly on this weekday")
        weekly.setChecked(bool(row and row["weekly"]))
        form.addRow("Recipient",number)
        form.addRow("Message",body)
        form.addRow("First send (IST)",when)
        form.addRow(weekly)
        confirm = QPushButton("Review and approve")
        form.addRow(confirm)
        def save():
            try:
                phone = exact_number(number.text().strip())
                if not phone:
                    raise ValueError("No unique international number. Enter +country and number.")
                moment = when.dateTime().toPyDateTime().replace(tzinfo=IST,second=0,microsecond=0)
                text = body.toPlainText()
                repeat = weekly.isChecked()
                prompt = QMessageBox(self)
                prompt.setTextFormat(Qt.TextFormat.PlainText)
                prompt.setWindowTitle("Authorize automatic WhatsApp Desktop send")
                prompt.setText(f"{phone}\n{moment:%A %d %b %Y %H:%M} IST · {'Every week' if repeat else 'Once'}\n\n{text}")
                prompt.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
                prompt.setDefaultButton(QMessageBox.StandardButton.Cancel)
                if prompt.exec() != QMessageBox.StandardButton.Yes:
                    return
                replace = row["id"] if row and row["state"] in ("SCHEDULED","DRAFT") else None
                self.store.save(phone,text,int(moment.timestamp()),repeat,True,replace)
                d.accept()
                self.refresh()
            except ValueError as exc:
                QMessageBox.warning(d,"Review",str(exc))
            except Exception:
                QMessageBox.warning(d,"Review","Cannot save this task. Check storage and refresh.")
        confirm.clicked.connect(save)
        d.exec()

