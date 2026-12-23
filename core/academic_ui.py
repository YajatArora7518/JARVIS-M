"""Workspace controls. Untrusted mail content is shown exclusively as plain text."""
import time
from datetime import datetime
from urllib.parse import quote
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QDialog,
    QListWidget, QPlainTextEdit, QCheckBox, QMessageBox, QInputDialog, QSpinBox, QTimeEdit)
from core import academic_inbox as inbox
from core.operator_actions import allowed


def button(layout, text, slot):
    b = QPushButton(text)
    b.clicked.connect(slot)
    layout.addWidget(b)
    return b


def enabled():
    from agent.awareness.permissions import permission_manager, privacy_mode_manager
    return (permission_manager.is_granted('PROACTIVE_MODE') and permission_manager.is_granted('EMAIL_READ')
            and not privacy_mode_manager.is_privacy_mode_active() and allowed('academic_monitor'))


class Academic(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("My Academic Intelligence")
        self.resize(860, 530)
        self.window = window
        box = QVBoxLayout(self)
        self.status = QLabel()
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        top = QHBoxLayout()
        box.addLayout(top)
        button(top,'Refresh inbox',self.check)
        button(top,'Briefing',self.brief)
        button(top,'Monitoring settings',self.settings)
        self.rows = []
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.detail)
        box.addWidget(self.list,2)
        self.info = QPlainTextEdit()
        self.info.setReadOnly(True)
        box.addWidget(self.info,1)
        row = QHBoxLayout()
        box.addLayout(row)
        for title, action in [('Open email',self.original),('Attachments in Gmail',self.original),
                              ('Add / update task',self.task),('Snooze 1h',lambda:self.change(until=time.time()+3600,shown=False)),
                              ("Don't remind me about this",lambda:self.change(dismissed=True))]:
            button(row,title,action)

    def open_inbox(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def showEvent(self,event):
        super().showEvent(event)
        self.refresh()

    def settings(self):
        from PyQt6.QtCore import QTime
        data = inbox.state()
        dlg = QDialog(self)
        dlg.setWindowTitle('Notification settings • IST')
        box = QVBoxLayout(dlg)
        box.addWidget(QLabel('Check Gmail every (minutes)'))
        minutes = QSpinBox()
        minutes.setRange(2,5)
        minutes.setValue(data.get('minutes',3))
        box.addWidget(minutes)
        priority = QCheckBox('Only interrupt for P0')
        priority.setChecked(data.get('priority',False))
        box.addWidget(priority)
        daily = QCheckBox('Daily briefing while running')
        daily.setChecked(bool(data.get('daily')))
        box.addWidget(daily)
        clocks = []
        for title,key,default in [('Briefing time','daily','08:00'),('Quiet from','quiet_start','22:00'),('Until','quiet_end','07:00')]:
            box.addWidget(QLabel(title))
            clock = QTimeEdit(QTime.fromString(data.get(key) or default,'HH:mm'))
            clock.setDisplayFormat('HH:mm')
            box.addWidget(clock)
            clocks.append(clock)
        button(box,'Save',dlg.accept)
        if dlg.exec():
            a,b,c = [v.time().toString('HH:mm') for v in clocks]
            inbox.update(lambda d:d.update(minutes=minutes.value(),priority=priority.isChecked(),
                                            daily=a if daily.isChecked() else '',quiet_start=b,quiet_end=c))

    def check(self):
        self.window._start_academic_sync(True)

    def brief(self):
        if enabled():
            self.info.setPlainText(inbox.briefing())
        else:
            self.info.setPlainText('Monitoring or read permission paused.')

    @staticmethod
    def _resolve_nav_badge(window, section_name: str = 'College'):
        """Safely locate an optional sidebar rail button without raising ValueError
        when consolidated navigation omits legacy top-level entries."""
        sections = getattr(window, 'NAV_SECTIONS', ()) or ()
        buttons = getattr(window, '_rail_buttons', ()) or ()
        try:
            idx = list(sections).index(section_name)
        except ValueError:
            return None
        if 0 <= idx < len(buttons):
            return buttons[idx]
        return None

    def refresh(self, notify=False):
        from actions.college_intelligence import get_college_intelligence, quiet_hours
        w = self.window
        self.setEnabled(True)
        selection = self.selected()
        self.list.clear()
        self.info.clear()
        self.rows = []
        badge = self._resolve_nav_badge(w, 'College')
        if badge is not None:
            badge.setText(' College')
        try:
            get_college_intelligence().permitted()
            if not allowed('academic_monitor'):
                self.status.setText('Disabled in Operator access')
                return
            now = datetime.now(inbox.IST)
            active = enabled() and w._proactive_timer.isActive() and w._proactive_enabled and w._production
            data = inbox.state()
            parts = ['Timer on' if active else 'Paused']
            for key,email,box in inbox.visible(data):
                stamp = datetime.fromtimestamp(box['synced'],inbox.IST).strftime('%d %b %H:%M') if box.get('synced') else '—'
                parts.append(f"{key.split(':')[0]} {box.get('status','not checked')} {stamp} IST"+(' • backlog' if box.get('cursor') else ''))
            self.status.setText(' | '.join(parts)+'\nTerm profile: '+(', '.join(inbox.enrollment(now)) or 'unavailable'))
            self.rows = inbox.notices()
            high = [(k,e,x) for k,e,x in self.rows if x['priority'] in ('P0','P1')]
            if badge is not None:
                badge.setText(f' College ({len(high)})' if high else ' College')
            for _,_,x in self.rows:
                self.list.addItem(f"{x['priority']} · {x['account']} · {x['course']} {x['kind']} · {x['subject']}")
            if self.rows:
                sel_key = selection[0] if (isinstance(selection, (tuple, list)) and len(selection) >= 3) else None
                sel_mid = selection[2].get('mid') if (isinstance(selection, (tuple, list)) and len(selection) >= 3 and isinstance(selection[2], dict)) else None
                target_row = next(
                    (
                        i for i, row in enumerate(self.rows)
                        if sel_key is not None and sel_mid is not None
                        and len(row) >= 3 and isinstance(row[2], dict)
                        and row[0] == sel_key and row[2].get('mid') == sel_mid
                    ),
                    0,
                )
                if 0 <= target_row < self.list.count():
                    self.list.setCurrentRow(target_row)
            else:
                self.list.setCurrentRow(-1)
            if not notify or not active or getattr(w,'_explicit_quit',False):
                return
            cfg = get_college_intelligence().config()
            for name in ('quiet_start','quiet_end'):
                cfg[name] = data.get(name,cfg[name])
            if quiet_hours(cfg,now):
                return
            pending = [(k,x) for k,_,x in high if not x.get('shown') and (not data.get('priority') or x['priority']=='P0')
                       and x['received'] and (now-datetime.fromisoformat(x['received'])).total_seconds() <= 86400]
            if pending:
                from core import mail_announcements as ledger
                from core.smoke_isolation import active as isolated
                if isolated() or ledger.busy():
                    return
                batch,voice = ledger.reserve([x for _,x in pending],now,not getattr(w,"muted",True))
                if not batch:
                    return
                msg = ledger.summary(batch)
                if voice:
                    from core.tts_engine import get_tts_engine
                    engine = get_tts_engine()
                    if ledger.busy() or engine.is_speaking() or not engine.speak(
                            msg,source="proactive",on_complete=lambda ok: None if ok else ledger.pending(batch)):
                        ledger.pending(batch)
                w._push_notification('JARVIS',msg)
                if getattr(w,'_tray_icon',None):
                    w._tray_icon.showMessage('JARVIS','New private updates available.')
                for key,x in pending:
                    inbox.mark(key,x['mid'],shown=True)
            if data.get('daily') and now.strftime('%H:%M')>=data['daily'] and data.get('briefed')!=str(now.date()):
                brief = inbox.briefing()
                self.info.setPlainText(brief)
                w._push_notification('College briefing',brief)
                inbox.update(lambda d:d.update(briefed=str(now.date())))
        except Exception as exc:
            self.status.setText('Inbox unavailable • '+type(exc).__name__)

    def selected(self):
        i = self.list.currentRow()
        return self.rows[i] if 0<=i<len(self.rows) else None

    def detail(self,i):
        sel = self.selected()
        if not sel or len(sel) < 3 or not isinstance(sel[2], dict):
            return
        _,_,x = sel
        text = [f"{x.get('sender','')} • {x.get('received','')} • {x.get('reason','')} • {x.get('match','')}",
                f"Suggested task: {x.get('suggested','')} • date {x.get('day') or 'unknown'} • time {x.get('clock') or 'unknown'} IST • {x.get('method','')}",
                x.get('link',''),', '.join(x.get('docs') or []),', '.join(x.get('issues') or [])]
        for hit,name,where,fields in (x.get('evidence') or []):
            text.append(f'{hit} • {name} • {where} • '+', '.join(f'{k} {v}' for k,v in fields.items()))
        self.info.setPlainText('\n'.join(filter(bool,text)))

    def change(self,**fields):
        if self.selected():
            k,_,x = self.selected()
            from core import mail_announcements as ledger
            if fields.get("dismissed") or fields.get("until"):
                ledger.change([x],"dismissed" if fields.get("dismissed") else "snoozed",fields.get("until",0))
            inbox.mark(k,x['mid'],**fields)
            self.refresh()

    def original(self):
        from core.smoke_isolation import active
        if active():
            return
        if self.selected() and allowed('browser_control'):
            key,email,x = self.selected()
            if any(k==key for k,_,_ in inbox.visible()):
                QDesktopServices.openUrl(QUrl('https://mail.google.com/mail/u/?authuser='+quote(email,safe='')+'#all/'+quote(x['mid'],safe='')))

    def task(self):
        if not self.selected() or not allowed('academic_monitor'):
            return
        from agent.task_manager import default_task_manager
        key,_,x = self.selected()
        title,ok = QInputDialog.getText(self,'Review suggestion','Task title',text=f"{x['course']} {x['kind']} [{x['thread'][-8:]}]")
        if not ok or not title.strip():
            return
        due,ok = QInputDialog.getText(self,'Review date','YYYY-MM-DD HH:MM IST or blank',text=(x['day']+' '+x['clock']).strip())
        if not ok:
            return
        try:
            if due:
                datetime.strptime(due,'%Y-%m-%d %H:%M' if ' ' in due else '%Y-%m-%d')
        except ValueError:
            self.info.setPlainText('Invalid date. No task saved.')
            return
        remind = ' ' in due and QMessageBox.question(self,'Reminder','Request a system reminder at this time?')==QMessageBox.StandardButton.Yes
        task,new = default_task_manager.add_task(title.strip(),description='Gmail source '+x['account']+' '+x['mid'],
            category='academic',priority='HIGH',due_at=due or None,set_system_reminder=remind,assignee='self')
        self.info.setPlainText(('Task added' if new else 'Matching task updated')+f' • reminder recorded: {task.reminder_set}')


def storage_dialog(parent):
    from college_ui import CollegeOperation
    from core.storage_review import review, summary, sizes, recycle
    job = getattr(parent,'_storage_job',None)
    if job and job.isRunning():
        return
    dlg = QDialog(parent)
    dlg.resize(800,570)
    dlg.setWindowTitle('Smart Storage • preview')
    layout = QVBoxLayout(dlg)
    details = QPlainTextEdit('Scanning local folders…')
    details.setReadOnly(True)
    layout.addWidget(details)
    items = QListWidget()
    layout.addWidget(items)
    rows = []
    def choose():
        index = items.currentRow()
        if index<0 or rows[index]['risk']!='SAFE_TO_REVIEW':
            details.setPlainText('Select a reviewable installer in Downloads. Other entries are protected here.')
            return
        def confirm(msg):
            q = QMessageBox(dlg)
            q.setTextFormat(Qt.TextFormat.PlainText)
            q.setText(msg)
            q.setStandardButtons(QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No)
            q.setDefaultButton(QMessageBox.StandardButton.No)
            return q.exec()==QMessageBox.StandardButton.Yes
        details.setPlainText(recycle(rows[index],confirm))
    button(layout,'Review selected installer for Recycle Bin',choose)
    def done(res):
        if not dlg.isVisible():
            return
        r = res.get('data')
        if not r:
            details.setPlainText('Storage unavailable. Check Operator access.')
            return
        lines = [summary(r),'Recycle Bin: '+(sizes(r['recycle']) if r['recycle'] is not None else 'unavailable'),
                 'Largest folders (direct files only)']
        lines.extend(f'{sizes(n)} {path}' for path,n in r['folders'])
        lines.append('Installed applications • reported estimates only • usage and dependencies unknown')
        lines.extend(f'{sizes(n) if n else "unknown"} {name} {path}' for n,name,path in r['apps'])
        details.setPlainText('\n'.join(lines))
        rows.extend(sorted(r['files'],key=lambda f:(f['risk']!='SAFE_TO_REVIEW',not f['duplicate']))[:500])
        for x in rows:
            items.addItem(f"{x['risk']} {sizes(x['size'])} {'duplicate' if x['duplicate'] else ''} {'90d+' if x['old'] else ''} {x['path']}")
    parent._storage_job = CollegeOperation(review,parent)
    parent._storage_job.completed.connect(done)
    dlg.show()
    parent._storage_job.start()
