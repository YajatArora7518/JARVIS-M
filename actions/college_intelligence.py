"""Opt-in College Intelligence, using the existing college tool and UI lifecycle."""
import base64
import copy
import hashlib
import json
import re
import threading
import time
import zipfile
import io
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo
from actions.contact_directory import _read,_save
from actions.college_notices import classify_notice,DOCUMENTS
from agent.awareness.college_google import GoogleCollegeAccount,CollegeError,ROOT

DEFAULTS={'email':'','trusted_senders':[],'trusted_domains':[],'course':'','semester':'','subjects':{},
          'timezone':'Asia/Kolkata','briefing_time':'08:00','quiet_start':'22:00','quiet_end':'07:00',
          'notifications':True,'voice':False,'automatic_calls':False,'own_number':'','owns_number':False,
          'enabled':False,'poll_seconds':300,'call_cooldown_seconds':3600}


def validate_config(updates,old=None):
    if not isinstance(updates,dict) or set(updates)-set(DEFAULTS): raise CollegeError('INVALID_CONFIGURATION_FIELDS')
    cfg={**DEFAULTS,**(old or {}),**updates}
    if cfg['email'] and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',cfg['email']): raise CollegeError('INVALID_COLLEGE_EMAIL')
    cfg['email']=cfg['email'].strip().lower()
    for key in ('trusted_senders','trusted_domains'):
        if not isinstance(cfg[key],list) or len(cfg[key])>100: raise CollegeError('INVALID_ALLOWLIST')
        cfg[key]=[str(x).strip().lower() for x in cfg[key]]
        pattern=r'[^\s@]+@[a-z0-9.-]+\.[a-z]{2,}' if key=='trusted_senders' else r'(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}'
        if any(not re.fullmatch(pattern,x) for x in cfg[key]): raise CollegeError('INVALID_ALLOWLIST')
    try: ZoneInfo(cfg['timezone'])
    except Exception: raise CollegeError('INVALID_TIMEZONE') from None
    for key in ('briefing_time','quiet_start','quiet_end'):
        if not isinstance(cfg[key],str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',cfg[key]): raise CollegeError('INVALID_CLOCK_TIME')
    for key in ('notifications','voice','automatic_calls','owns_number','enabled'):
        if type(cfg[key]) is not bool: raise CollegeError('INVALID_BOOLEAN')
    for key,low,high in [('poll_seconds',60,86400),('call_cooldown_seconds',3600,86400)]:
        if type(cfg[key]) is not int or not low<=cfg[key]<=high: raise CollegeError('INVALID_INTERVAL')
    if not isinstance(cfg['subjects'],dict) or len(cfg['subjects'])>100: raise CollegeError('INVALID_SUBJECT_MAPPING')
    for subject,terms in cfg['subjects'].items():
        if not isinstance(subject,str) or not 1<=len(subject)<=100 or not isinstance(terms,list) or not 1<=len(terms)<=30 or any(not isinstance(t,str) or not 1<=len(t)<=100 for t in terms): raise CollegeError('INVALID_SUBJECT_MAPPING')
    for key in ('course','semester'):
        if not isinstance(cfg[key],str) or len(cfg[key])>200: raise CollegeError('INVALID_COURSE')
    if cfg['own_number'] and not re.fullmatch(r'\+[1-9]\d{7,14}',cfg['own_number']): raise CollegeError('INVALID_PHONE_NUMBER')
    if cfg['automatic_calls'] and (not cfg['owns_number'] or not cfg['own_number']): raise CollegeError('OWN_NUMBER_CONSENT_REQUIRED')
    return cfg


def quiet_hours(config,now):
    clock=now.astimezone(ZoneInfo(config['timezone'])).strftime('%H:%M')
    start,end=config['quiet_start'],config['quiet_end']
    return start<=clock<end if start<end else clock>=start or clock<end if start!=end else False


class CollegeIntelligence:
    def __init__(self,root=None,gmail=None,calendar=None):
        from core.user_storage import academic_root
        root = academic_root() if root is None else root
        self.root=Path(root);self.config_file=self.root/'config'/'college_intelligence.user.json'
        self.state_file=self.root/'memory'/'college_intelligence.user.json'
        self.gmail=gmail or GoogleCollegeAccount('gmail',root)
        self.calendar=calendar or GoogleCollegeAccount('calendar',root)
        self.lock=threading.RLock();self.operation_lock=threading.RLock();self.stop_event=threading.Event()
        self.worker=None;self.hud=None

    def config(self): return validate_config(_read(self.config_file))

    def state(self):
        state=_read(self.state_file)
        if not isinstance(state,dict): raise CollegeError('STATE_INVALID')
        return {'notices':{},'processed':{},'errors':[],'paused':True,'last_sync':None,**state}

    def save(self,state): _save(self.state_file,state)

    def configure(self,updates):
        with self.lock:
            old=self.config();cfg=validate_config(updates,old)
            if cfg['email']!=old['email'] and (self.gmail.token_file.exists() or self.state()['notices']):
                raise CollegeError('REMOVE_OLD_ACCOUNT_FIRST')
            _save(self.config_file,cfg)
        return cfg

    def permitted(self,permission='EMAIL_READ'):
        from agent.awareness.permissions import permission_manager,privacy_mode_manager
        if privacy_mode_manager.is_privacy_mode_active(): raise CollegeError('PRIVACY_MODE_ACTIVE')
        if not permission_manager.is_granted(permission): raise CollegeError('PERMISSION_REQUIRED_'+permission)

    def status(self):
        with self.lock:
            cfg=self.config();state=self.state()
            return {'success':True,'status':'CONNECTED' if self.gmail.token_file.exists() else 'CONFIGURATION_REQUIRED',
                    'configuration':cfg,'paused':state['paused'],'last_sync':state['last_sync'],
                    'monitoring_gap':state.get('monitoring_gap'),'errors':state['errors'][-20:],
                    'notices':len(state['notices']),'worker_running':bool(self.worker and self.worker.is_alive())}

    def error(self,code):
        with self.lock:
            state=self.state();state['errors']=(state['errors']+[{'code':code,'at':datetime.now(timezone.utc).isoformat()}])[-50:]
            state['monitoring_gap']=code;self.save(state)

    def connect(self,kind='gmail'):
        self.permitted('EMAIL_READ' if kind=='gmail' else 'CALENDAR_WRITE')
        cfg=self.config()
        if not cfg['email']: raise CollegeError('COLLEGE_EMAIL_REQUIRED')
        if not self.operation_lock.acquire(False): raise CollegeError('COLLEGE_OPERATION_BUSY')
        try:
            self.stop_event.clear()
            return (self.gmail if kind=='gmail' else self.calendar).connect(cfg['email'],self.stop_event)
        finally: self.operation_lock.release()

    def pause(self):
        with self.lock:
            state=self.state();state['paused']=True;self.save(state)
        return {'paused':True}

    def resume(self):
        self.permitted();cfg=self.config()
        if not cfg['email'] or not (cfg['trusted_senders'] or cfg['trusted_domains']): raise CollegeError('COLLEGE_CONFIGURATION_REQUIRED')
        if not self.gmail.token_file.exists(): raise CollegeError('CONNECT_ACCOUNT_REQUIRED')
        with self.lock:
            state=self.state();state['paused']=False;self.save(state)
            self.configure({'enabled':True})
        self.start()
        return {'paused':False}

    def disconnect(self,revoke=False,remove=False):
        self.pause();self.stop_event.set()
        if not self.operation_lock.acquire(timeout=20): raise CollegeError('OPERATION_STOPPING_TRY_AGAIN')
        try:
            for account in (self.gmail,self.calendar):
                account.revoke() if revoke else account.disconnect()
            self.configure({'enabled':False})
            if remove:
                self.delete_history();_save(self.config_file,DEFAULTS)
        finally: self.operation_lock.release()
        return {'disconnected':True,'revoked':revoke,'removed':remove}

    def notices(self):
        self.permitted()
        with self.lock: return list(self.state()['notices'].values())

    def delete_history(self):
        self.pause()
        with self.lock:
            state=self.state()
            for notice in state['notices'].values():
                for item in notice.get('downloads',[]):
                    path=self.root/item['path'];base=(self.root/'data'/'college_documents').resolve()
                    if path.resolve().is_relative_to(base) and path.is_file(): path.unlink()
            self.save({'notices':{},'processed':{},'errors':[],'paused':True,'last_sync':None})
        return {'history_deleted':True,'monitoring_paused':True}

    def poll(self, target_email=None):
        if target_email and target_email.lower().strip() != self.config()["email"].casefold():
            raise CollegeError('ACCOUNT_MISMATCH')
        self.permitted();cfg=self.config()
        if not cfg['enabled']: raise CollegeError('MONITORING_DISABLED')
        if not self.operation_lock.acquire(False): raise CollegeError('COLLEGE_OPERATION_BUSY')
        try:
            with self.lock: state=self.state()
            if state['paused']: return {'status':'PAUSED','processed':0}
            now=time.time();last=state['last_sync'] or now-7*86400
            if now-last>30*86400: state['monitoring_gap']='GAP_EXCEEDS_30_DAY_WINDOW'
            query=state.get('fetch_query') or 'after:'+str(int(max(now-30*86400,last-3600)))
            page=state.get('page_token');processed=0;deadline=time.monotonic()+120
            for _ in range(2):
                self.permitted()
                if self.stop_event.is_set(): break
                params={'q':query,'maxResults':10}
                if page: params['pageToken']=page
                listing=self.gmail.api('GET','messages',cfg['email'],params=params)
                messages=listing.get('messages',[])
                if not isinstance(messages,list): raise CollegeError('MALFORMED_MESSAGE_LIST')
                for item in messages:
                    self.permitted()
                    if self.stop_event.is_set() or time.monotonic()>deadline: raise CollegeError('POLL_INTERRUPTED')
                    mid=item.get('id') if isinstance(item,dict) else None
                    if not isinstance(mid,str) or not re.fullmatch('[a-zA-Z0-9_-]{1,200}',mid): raise CollegeError('MALFORMED_MESSAGE_ID')
                    if mid in state['processed']: continue
                    message=self.gmail.api('GET','messages/'+quote(mid,safe=''),cfg['email'],params={'format':'full'})
                    try: notice=classify_notice(message,cfg)
                    except CollegeError as exc:
                        state['errors']=(state['errors']+[{'code':str(exc),'message_id':mid}])[-50:];notice=None
                    if notice:
                        prior=next((n for n in state['notices'].values() if n['fingerprint']==notice['fingerprint']),None)
                        if not prior:
                            versions=[n for n in state['notices'].values() if n['event_key']==notice['event_key']]
                            if versions:
                                previous=max(versions,key=lambda n:n['published']);notice['supersedes']=previous['id']
                                notice['extraction_status']='REVIEW';notice['issues'].append('updated_or_conflicting_notice')
                            state['notices'][mid]=notice
                    state['processed'][mid]=now;processed+=1
                    with self.lock:
                        # Respect pause requests made while a request was in flight.
                        state['paused']=self.state()['paused'];self.save(state)
                    if state['paused']: return {'status':'PAUSED','processed':processed}
                page=listing.get('nextPageToken')
                if page is not None and not isinstance(page,str): raise CollegeError('INVALID_PAGE_TOKEN')
                state.update(page_token=page,fetch_query=query if page else None)
                if not page:
                    state['last_sync']=now
                    if state.get('monitoring_gap')!='GAP_EXCEEDS_30_DAY_WINDOW': state['monitoring_gap']=None
                    break
            if page: state['monitoring_gap']='PAGINATION_PENDING'
            state['processed']={k:v for k,v in state['processed'].items() if v>now-31*86400}
            with self.lock:
                state['paused']=self.state()['paused'];self.save(state)
            self.deliver_pending()
            return {'status':'PARTIAL' if page else 'OK','processed':processed}
        finally: self.operation_lock.release()

    def briefing(self):
        self.permitted()
        from actions.college_mode import load_college_config
        cfg=self.config();college=load_college_config();now=datetime.now(ZoneInfo(cfg['timezone']));today=now.strftime('%A')
        notices=self.notices()
        return {'day':today,'classes':college.get('date_overrides',{}).get(now.date().isoformat(),college.get('timetable',{}).get(today,[])),
                'assignments':[a for a in college.get('assignments',[]) if a.get('status','').lower()!='completed'],
                'exams':college.get('exams',[]),'notices':[n for n in notices if n['extraction_status']=='APPROVED' and not n.get('acknowledged')],
                'review':[{'id':n['id'],'title':n['title'],'issues':n['issues']} for n in notices if n['extraction_status']=='REVIEW']}

    def approve(self,notice_id,changes=None):
        self.permitted()
        with self.operation_lock,self.lock:
            state=self.state();notice=state['notices'][notice_id]
            if changes:
                if set(changes)-{'event_date','start_time','end_time','location','subject'}: raise CollegeError('INVALID_REVIEW_FIELDS')
                notice.update(changes)
            if notice.get('event_date'):
                try:
                    day=datetime.strptime(notice['event_date'],'%Y-%m-%d')
                    if notice.get('start_time'):
                        dt=datetime.strptime(notice['event_date']+' '+notice['start_time'],'%Y-%m-%d %H:%M')
                        notice['start']=dt.replace(tzinfo=ZoneInfo(self.config()['timezone'])).isoformat()
                except ValueError: raise CollegeError('INVALID_REVIEW_DATE') from None
            notice['extraction_status']='APPROVED';notice['reviewed_at']=datetime.now(timezone.utc).isoformat();self.save(state)
            return copy.deepcopy(notice)

    def acknowledge(self,notice_id):
        with self.lock:
            state=self.state();state['notices'][notice_id]['acknowledged']=True;self.save(state)
        return {'acknowledged':True}

    def approve_schedule(self,notice_id):
        self.permitted()
        from actions.college_mode import load_college_config,save_college_config
        from agent.task_manager import default_task_manager
        with self.operation_lock,self.lock:
            state=self.state();n=state['notices'][notice_id]
            if n['extraction_status']!='APPROVED' or not n.get('event_date'): raise CollegeError('REVIEW_NOTICE_FIRST')
            cfg=load_college_config();key='COLLEGE-'+n['id']
            if n.get('schedule_applied'): return {'already_applied':True}
            if n['cancelled']:
                previous='COLLEGE-'+str(n.get('supersedes',''))
                for field in ('assignments','exams'):
                    for item in cfg.get(field,[]):
                        if item.get('id')==previous: item['status']='Cancelled'
                for rows in cfg.get('timetable',{}).values():
                    rows[:]=[item for item in rows if item.get('id')!=previous]
                for rows in cfg.get('date_overrides',{}).values():
                    rows[:]=[item for item in rows if item.get('id')!=previous]
            elif n['category']=='schedule':
                if not n.get('start_time'): raise CollegeError('START_TIME_REQUIRED')
                day=datetime.fromisoformat(n['event_date']).strftime('%A')
                rows=cfg.setdefault('date_overrides',{}).setdefault(n['event_date'],copy.deepcopy(cfg.get('timetable',{}).get(day,[])))
                if any(row.get('time','').split('-')[0].strip()==n['start_time'] and row.get('id')!=key for row in rows): raise CollegeError('TIMETABLE_CONFLICT_REVIEW_REQUIRED')
                rows.append({'id':key,'course':n['subject'],'time':n['start_time']+('-'+n['end_time'] if n.get('end_time') else ''),'room':n.get('location') or '',
                             'date':n['event_date'],'source_message_id':n['id']})
            elif n['category'] in {'assignment','exam'}:
                field='assignments' if n['category']=='assignment' else 'exams'
                rows=cfg.setdefault(field,[])
                if not any(row.get('id')==key for row in rows): rows.append({'id':key,'course':n['subject'],'title':n['title'],'due_date':n['event_date'],'status':'Pending','source_message_id':n['id']})
                default_task_manager.add_task(title=n['title'],description='College notice '+n['id'],category=n['category'],
                    due_at=n['event_date']+(' '+n['start_time'] if n.get('start_time') else ''),project_or_subject=n['subject'],set_system_reminder=False)
            else: raise CollegeError('NO_SCHEDULE_ACTION_FOR_NOTICE')
            if not save_college_config(cfg): raise CollegeError('SCHEDULE_SAVE_FAILED')
            from actions.college_schedule import schedule_query_engine
            schedule_query_engine.store.reload()
            n['schedule_applied']=True;self.save(state)
            return {'schedule_applied':True}

    def calendar_insert(self,notice_id):
        self.permitted('CALENDAR_WRITE');cfg=self.config()
        with self.operation_lock,self.lock:
            state=self.state();n=state['notices'][notice_id]
            if n['extraction_status']!='APPROVED' or not n.get('event_date') or n['cancelled']: raise CollegeError('REVIEW_NOTICE_FIRST')
            event_id=hashlib.sha256(('jarvis-college-'+n['id']).encode()).hexdigest()
            if n.get('calendar_event_id'): return {'event_id':n['calendar_event_id'],'already_created':True}
            start={'date':n['event_date']};end={'date':(datetime.fromisoformat(n['event_date'])+timedelta(days=1)).date().isoformat()}
            if n.get('start'):
                dt=datetime.fromisoformat(n['start']);start={'dateTime':dt.isoformat()};end={'dateTime':(dt+timedelta(hours=1)).isoformat()}
                if n.get('end_time'): end={'dateTime':datetime.fromisoformat(n['event_date']+'T'+n['end_time']).replace(tzinfo=ZoneInfo(cfg['timezone'])).isoformat()}
                if end['dateTime']<=start['dateTime']: raise CollegeError('INVALID_EVENT_END_TIME')
            result=self.calendar.api('POST','calendars/primary/events',cfg['email'],json={
                'id':event_id,'summary':n['title'],'description':'Source: '+n['url'],'location':n.get('location') or '', 'start':start,'end':end})
            if result.get('id')!=event_id: raise CollegeError('CALENDAR_OUTCOME_UNVERIFIED')
            n['calendar_event_id']=event_id;self.save(state)
            return {'event_id':event_id,'status':'CREATED'}

    def download_attachment(self,notice_id,index):
        self.permitted();cfg=self.config()
        with self.lock: notice=copy.deepcopy(self.state()['notices'][notice_id])
        if notice['category']=='review' or notice['extraction_status'] not in {'EXTRACTED','APPROVED'}: raise CollegeError('REVIEW_NOTICE_FIRST')
        item=notice['attachments'][int(index)];name=Path(str(item['filename']).replace('\\','/')).name
        extension=Path(name).suffix.lower()
        if extension not in DOCUMENTS: raise CollegeError('UNSUPPORTED_ATTACHMENT')
        if not isinstance(item['size'],int) or not 0<item['size']<=10*1024*1024: raise CollegeError('ATTACHMENT_SIZE_LIMIT')
        aid=item.get('attachment_id')
        if not isinstance(aid,str) or not re.fullmatch('[a-zA-Z0-9_-]{1,1000}',aid): raise CollegeError('INVALID_ATTACHMENT_ID')
        data=self.gmail.api('GET',f'messages/{quote(notice_id,safe="")}/attachments/{quote(aid,safe="")}',cfg['email'])
        encoded=data.get('data','')
        if not isinstance(encoded,str) or len(encoded)>14*1024*1024: raise CollegeError('ATTACHMENT_SIZE_LIMIT')
        try: content=base64.b64decode(encoded+'='*(-len(encoded)%4),altchars=b'-_',validate=True)
        except Exception: raise CollegeError('CORRUPT_ATTACHMENT') from None
        if len(content)>10*1024*1024 or len(content)!=item['size']: raise CollegeError('ATTACHMENT_SIZE_MISMATCH')
        if extension=='.pdf' and not content.startswith(b'%PDF-'): raise CollegeError('CORRUPT_ATTACHMENT')
        if extension in {'.ppt','.doc'} and not content.startswith(bytes.fromhex('D0CF11E0A1B11AE1')): raise CollegeError('CORRUPT_ATTACHMENT')
        if extension in {'.pptx','.docx'}:
            try:
                with zipfile.ZipFile(io.BytesIO(content)) as archive:
                    names=archive.namelist()
                    if '[Content_Types].xml' not in names or any('vbaproject' in x.lower() for x in names): raise ValueError()
                    if sum(i.file_size for i in archive.infolist())>50*1024*1024: raise ValueError()
            except (ValueError,zipfile.BadZipFile): raise CollegeError('CORRUPT_OR_MACRO_ATTACHMENT') from None
        digest=hashlib.sha256(content).hexdigest();subject=re.sub('[^A-Za-z0-9_-]','_',notice['subject'])[:60] or 'General'
        base=(self.root/'data'/'college_documents').resolve();path=base/subject/(digest+extension)
        if not path.resolve().is_relative_to(base): raise CollegeError('ATTACHMENT_PATH_REJECTED')
        path.parent.mkdir(parents=True,exist_ok=True)
        if not path.exists(): path.write_bytes(content)
        with self.lock:
            state=self.state();downloads=state['notices'][notice_id].setdefault('downloads',[])
            entry={'sha256':digest,'path':str(path.relative_to(self.root)),'original_filename':name,'message_id':notice_id}
            if entry not in downloads: downloads.append(entry)
            self.save(state)
        return entry

    def notify(self,text):
        self.permitted();cfg=self.config()
        if not cfg['notifications']: return False
        from actions.notification_engine import notification_aggregator
        notification_aggregator.add_notification('college','College Intelligence','College','Academic update',text)
        if self.hud: self.hud(text)
        if cfg['voice'] and not quiet_hours(cfg,datetime.now(timezone.utc)):
            from core.tts_engine import get_tts_engine
            get_tts_engine().speak(text,source='college')
        return True

    def deliver_pending(self):
        cfg=self.config()
        if not cfg['notifications']: return
        with self.lock:
            state=self.state()
            for n in state['notices'].values():
                if n.get('acknowledged') or n.get('notified') or n['extraction_status']=='REVIEW': continue
                if self.notify(n['title']): n['notified']=True
            self.save(state)
        from actions.college_calls import dispatch_urgent_calls
        dispatch_urgent_calls(self)

    def tick(self):
        cfg=self.config()
        if not cfg['enabled']: return
        self.poll()
        now=datetime.now(ZoneInfo(cfg['timezone']))
        with self.lock:
            state=self.state()
            if not state['paused'] and not quiet_hours(cfg,now) and now.strftime('%H:%M')>=cfg['briefing_time'] and state.get('briefing_day')!=now.date().isoformat():
                brief=self.briefing()
                text='College briefing: '+json.dumps(brief,ensure_ascii=False)
                if self.notify(text[:4000]): state['briefing_day']=now.date().isoformat();self.save(state)

    def start(self,hud=None):
        if hud: self.hud=hud
        if not self.config()['enabled'] or self.worker and self.worker.is_alive(): return
        self.stop_event.clear()
        def run():
            while not self.stop_event.is_set():
                try: self.tick()
                except CollegeError as exc: self.error(str(exc))
                except Exception: self.error('COLLEGE_OPERATION_FAILED')
                if self.stop_event.wait(self.config()['poll_seconds']): break
        self.worker=threading.Thread(target=run,name='college-monitor',daemon=True);self.worker.start()

    def shutdown(self):
        self.stop_event.set()
        if self.worker and self.worker is not threading.current_thread(): self.worker.join(timeout=2)
        return {'stopped':not bool(self.worker and self.worker.is_alive())}


_service=None
_service_lock = threading.Lock()

def get_college_intelligence():
    from core.user_storage import academic_root
    global _service
    root = academic_root()
    with _service_lock:
        if _service is not None and _service.root != root:
            _service.shutdown()
            _service = None
        if _service is None:
            _service = CollegeIntelligence(root)
        return _service
