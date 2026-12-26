"""Native College Intelligence controls hosted by the existing JARVIS window."""
import json
import weakref
from PyQt6.QtCore import QThread,pyqtSignal
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLineEdit,QCheckBox,
    QPushButton,QTextEdit,QComboBox,QScrollArea,QWidget,QMessageBox,QInputDialog,QLabel,QFileDialog)
from agent.awareness.college_google import CollegeError


class CollegeOperation(QThread):
    _LIVE_INSTANCES = weakref.WeakSet()
    completed=pyqtSignal(object)
    def __init__(self,operation,parent):
        super().__init__(parent);self.operation=operation
        self._LIVE_INSTANCES.add(self)
    def run(self):
        try: result={'success':True,'data':self.operation()}
        except CollegeError as exc: result={'success':False,'error':str(exc)}
        except Exception: result={'success':False,'error':'COLLEGE_OPERATION_FAILED'}
        if not self.isInterruptionRequested():
            self.completed.emit(result)

    @classmethod
    def stop_all_live(cls, timeout_ms: int = 5000) -> int:
        stopped = 0
        try:
            from PyQt6 import sip
        except Exception:
            sip = None
        for job in list(cls._LIVE_INSTANCES):
            try:
                if sip is not None and sip.isdeleted(job):
                    continue
                if job.isRunning():
                    job.requestInterruption()
                    job.quit()
                    job.wait(timeout_ms)
                    stopped += 1
            except Exception:
                pass
        return stopped


class CollegeDialog(QDialog):
    def __init__(self,parent=None):
        super().__init__(parent)
        from actions.college_intelligence import get_college_intelligence
        from agent.awareness.permissions import permission_manager
        self.service=get_college_intelligence();self.job=None;self.buttons=[]
        self.setWindowTitle('College Intelligence');self.resize(820,760)
        layout=QVBoxLayout(self);scroll=QScrollArea();scroll.setWidgetResizable(True);container=QWidget();form=QFormLayout(container)
        cfg=self.service.config();self.fields={};self.checks={}
        labels={'email':'College Gmail address','trusted_senders':'Trusted sender addresses (comma separated)',
            'trusted_domains':'Trusted domains (comma separated)','course':'Course','semester':'Semester',
            'timezone':'Timezone (for example Asia/Kolkata)','briefing_time':'Daily briefing (HH:MM)',
            'quiet_start':'Quiet hours start (HH:MM)','quiet_end':'Quiet hours end (HH:MM)','own_number':'Your own phone number (+country code)'}
        for key,label in labels.items():
            value=cfg[key];field=QLineEdit(', '.join(value) if isinstance(value,list) else value)
            self.fields[key]=field;form.addRow(label,field)
        for key,label in [('notifications','Text notifications'),('voice','Speak college notifications'),
                          ('owns_number','I own the configured phone number'),('automatic_calls','Enable automatic urgent calls to my verified number'),
                          ('semester_auto_sync','Automatically update my university timetable')]:
            field=QCheckBox(label);field.setChecked(cfg.get(key, False));self.checks[key]=field;form.addRow(field)
        self.permissions={}
        for permission,label in [('EMAIL_READ','Allow college email reading'),('CALENDAR_READ','Allow calendar reading'),('CALENDAR_WRITE','Allow separately approved calendar changes'),('DRIVE_READ','Allow Drive metadata reading'),('COLLEGE_CALL','Allow calls and phone verification')]:
            field=QCheckBox(label);field.setChecked(permission_manager.is_granted(permission));self.permissions[permission]=field;form.addRow(field)
        self.notification_categories={}
        category_labels=[
            ('announcements','Notify: New college announcements'),
            ('quizzes','Notify: Upcoming quizzes'),
            ('assignments','Notify: Assignment submissions'),
            ('exams','Notify: Exam schedules'),
            ('seating','Notify: Seating arrangements'),
            ('materials','Notify: Released study materials'),
            ('schedule_changes','Notify: Class schedule changes'),
            ('attendance_warnings','Notify: Attendance warnings'),
            ('tomorrow_timetable',"Notify: Tomorrow's timetable"),
        ]
        saved_cats=cfg.get('notification_categories',{})
        for cat_key,cat_label in category_labels:
            cb=QCheckBox(cat_label);cb.setChecked(saved_cats.get(cat_key,True) is True)
            self.notification_categories[cat_key]=cb;form.addRow(cb)
        self.subjects=QTextEdit(json.dumps(cfg['subjects'],indent=2));self.subjects.setMaximumHeight(90)
        form.addRow('Subjects and keywords, e.g. {"Physics": ["PHY101", "physics"]}',self.subjects)
        from actions.college_mode import load_college_config
        self.timetable=QTextEdit(json.dumps(load_college_config().get('timetable',{}),indent=2));self.timetable.setMaximumHeight(100)
        form.addRow('Verified weekly timetable: day → list of time/course/room records',self.timetable)
        scroll.setWidget(container);layout.addWidget(scroll)
        self.output=QTextEdit();self.output.setReadOnly(True);self.output.setMaximumHeight(160)
        self.selection=QComboBox();layout.addWidget(self.selection)
        rows=[ [('Save settings',self.save_settings),('Save timetable',self.save_timetable),('Status',lambda:self.run(self.service.status))],
               [('Import Google OAuth client',self.import_client),('Connect / reconnect Gmail',lambda:self.run(lambda:self.service.connect('gmail'))),('Disconnect',lambda:self.confirm('Disconnect college accounts?',lambda:self.service.disconnect())),('Revoke access',lambda:self.confirm('Revoke saved college Google grants?',lambda:self.service.disconnect(revoke=True)))],
               [('Pause',lambda:self.run(self.service.pause)),('Resume',lambda:self.run(self.service.resume)),('Check mail',lambda:self.run(self.service.check_mail)),('Briefing',lambda:self.run(self.service.briefing))],
               [('Review notices / history',self.refresh_notices),('Approve notice',self.review_notice),('Apply approved schedule change',lambda:self.selected('Apply this reviewed notice to the schedule?',self.service.approve_schedule)),('Acknowledge',lambda:self.selected('Acknowledge this notice?',self.service.acknowledge))],
               [('Connect Calendar (read)',lambda:self.run(lambda:self.service.connect('calendar_read'))),('Check Calendar events',lambda:self.run(self.service.fetch_calendar_events)),('Free scheduling slots',lambda:self.run(self.service.suggest_scheduling_slots)),('Connect Calendar (write)',lambda:self.run(lambda:self.service.connect('calendar')))],
               [('Connect Drive metadata',lambda:self.run(lambda:self.service.connect('drive'))),('Check Drive metadata',lambda:self.run(lambda:self.service.check_google_data('drive'))),('Create calendar event',lambda:self.selected('Create this reviewed event on your primary Google calendar?',self.service.calendar_insert)),('Download attachment',self.download)],
               [('Check mail (bounded)',lambda:self.run(self.service.check_mail_summary)),('Test local notification',lambda:self.run(self.service.trigger_local_test_notification)),('Verify my number',lambda:self.confirm('Send a verification SMS to your configured own number?',self.send_verification)),('Enter verification code',self.verify_code)],
               [('Check call status',self.call_status),('Delete college history',lambda:self.confirm('Delete local college history and downloaded college files? Existing tasks/calendar entries stay unchanged.',self.service.delete_history)),('Remove account',lambda:self.confirm('Disconnect accounts and remove local college history/configuration?',lambda:self.service.disconnect(remove=True)))] ]
        for buttons in rows:
            row=QHBoxLayout()
            for label,callback in buttons:
                button=QPushButton(label);button.clicked.connect(callback);row.addWidget(button);self.buttons.append(button)
            layout.addLayout(row)
        cancel=QPushButton('Cancel pending connection / stop worker');cancel.clicked.connect(self.service.stop_event.set);layout.addWidget(cancel)
        layout.addWidget(QLabel('Calendar writes and schedule changes require the explicit review buttons. No automatic email replies, forwarding or deletion.'))
        layout.addWidget(self.output)
        self.output.setPlainText(json.dumps(self.service.status(),indent=2))

    def run(self,operation):
        if self.job and self.job.isRunning(): return
        for button in self.buttons: button.setEnabled(False)
        self.job=CollegeOperation(operation,self);self.job.completed.connect(self.finished_operation)
        self.job.finished.connect(lambda:[b.setEnabled(True) for b in self.buttons]);self.job.start()

    def finished_operation(self,result): self.output.setPlainText(json.dumps(result,indent=2,ensure_ascii=False))

    def import_client(self):
        labels={'Gmail':'gmail', 'Calendar read':'calendar_read', 'Calendar write':'calendar', 'Drive metadata':'drive'}
        selected, ok = QInputDialog.getItem(self, 'Google OAuth client', 'Choose a service', list(labels), editable=False)
        if not ok:
            return
        path, _ = QFileDialog.getOpenFileName(self, 'Select Google Desktop OAuth client JSON', '', 'JSON (*.json)')
        if path:
            self.run(lambda: self.service.configure_google_client(labels[selected], path))

    def confirm(self,text,operation):
        if QMessageBox.question(self,'Confirm college action',text)==QMessageBox.StandardButton.Yes: self.run(operation)

    def save_settings(self):
        def save():
            from agent.awareness.permissions import permission_manager
            updates={k:v.text().strip() for k,v in self.fields.items()}
            for key in ('trusted_senders','trusted_domains'): updates[key]=[x.strip() for x in updates[key].split(',') if x.strip()]
            updates.update({k:v.isChecked() for k,v in self.checks.items()});updates['subjects']=json.loads(self.subjects.toPlainText())
            updates['notification_categories']={k:v.isChecked() for k,v in self.notification_categories.items()}
            result=self.service.configure(updates)
            for name,field in self.permissions.items():
                if not permission_manager.set_permission(name,field.isChecked()): raise CollegeError('PERMISSION_SAVE_FAILED')
            return result
        # Read widgets only on the GUI thread; validation/persistence is local.
        try: self.finished_operation({'success':True,'data':save()})
        except (CollegeError,ValueError,TypeError) as exc: self.finished_operation({'success':False,'error':str(exc) if isinstance(exc,CollegeError) else 'INVALID_SETTINGS_JSON'})

    def save_timetable(self):
        from actions.college_mode import load_college_config,save_college_config
        from actions.college_schedule import schedule_query_engine
        try:
            import re
            data=json.loads(self.timetable.toPlainText())
            if not isinstance(data,dict) or set(data)-{'Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'}: raise ValueError()
            for rows in data.values():
                if not isinstance(rows,list): raise ValueError()
                for row in rows:
                    if not isinstance(row,dict) or not row.get('course') or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d(?:-(?:[01]\d|2[0-3]):[0-5]\d)?',row.get('time','')): raise ValueError()
            if QMessageBox.question(self,'Save timetable','Replace your verified weekly timetable with these entries?')!=QMessageBox.StandardButton.Yes:return
            cfg=load_college_config();cfg['timetable']=data
            if not save_college_config(cfg): raise CollegeError('TIMETABLE_SAVE_FAILED')
            schedule_query_engine.store.reload();self.output.setPlainText('Verified timetable saved.')
        except (ValueError,TypeError,CollegeError): self.output.setPlainText('Invalid timetable or save failure. Existing timetable was not intentionally replaced.')

    def refresh_notices(self):
        try:
            notices=self.service.notices();self.selection.clear()
            for n in notices: self.selection.addItem(n['title']+' ['+n['extraction_status']+']',n['id'])
            self.output.setPlainText(json.dumps(notices,indent=2,ensure_ascii=False))
        except CollegeError as exc:self.output.setPlainText(str(exc))

    def selected(self,prompt,operation):
        notice_id=self.selection.currentData()
        if notice_id:self.confirm(prompt,lambda:operation(notice_id))

    def review_notice(self):
        notice_id=self.selection.currentData()
        if not notice_id:return
        notice=next(n for n in self.service.notices() if n['id']==notice_id)
        initial={k:notice.get(k) for k in ('event_date','start_time','end_time','location','subject')}
        text,ok=QInputDialog.getMultiLineText(self,'Review source and extracted dates',notice['title']+'\n'+notice['text'][:1500]+'\nCorrect fields below (JSON). Approving does not update calendar or timetable.',json.dumps(initial,indent=2))
        if ok:
            try: changes=json.loads(text)
            except ValueError:self.output.setPlainText('Invalid review JSON.');return
            self.confirm('Approve these reviewed details?',lambda:self.service.approve(notice_id,changes))

    def download(self):
        notice_id=self.selection.currentData()
        if not notice_id:return
        notice=next(n for n in self.service.notices() if n['id']==notice_id)
        names=[a['filename'] for a in notice['attachments']]
        if not names:self.output.setPlainText('No attachments.');return
        name,ok=QInputDialog.getItem(self,'Download academic document','Attachment',names,0,False)
        if ok:self.run(lambda:self.service.download_attachment(notice_id,names.index(name)))

    def send_verification(self):
        from actions.college_calls import CollegeCaller
        return CollegeCaller(self.service).verify()

    def verify_code(self):
        code,ok=QInputDialog.getText(self,'Verify own number','SMS verification code',QLineEdit.EchoMode.Password)
        if ok:
            from actions.college_calls import CollegeCaller
            self.run(lambda:CollegeCaller(self.service).verify(code))

    def call_status(self):
        notice_id=self.selection.currentData()
        if not notice_id:return
        with self.service.lock:
            call=self.service.state()['notices'][notice_id].get('call',{})
        if not call.get('sid'):self.output.setPlainText(json.dumps(call or {'status':'NO_CALL'}));return
        from actions.college_calls import CollegeCaller
        self.run(lambda:CollegeCaller(self.service).status(call['sid']))

    def closeEvent(self,event):
        if self.job and self.job.isRunning():
            self.service.stop_event.set();self.output.setPlainText('Cancelling pending work. Close again after it stops.');event.ignore();return
        event.accept()
