"""Opt-in College Intelligence, using the existing college tool and UI lifecycle."""
import base64
import copy
import hashlib
import json
import logging
import os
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
from actions.college_notices import classify_notice, parse_message, DOCUMENTS
from agent.awareness.college_google import GoogleCollegeAccount, CollegeError, ROOT

DEFAULT_NOTIFICATION_CATEGORIES = {
    'announcements': True,
    'quizzes': True,
    'assignments': True,
    'exams': True,
    'seating': True,
    'materials': True,
    'schedule_changes': True,
    'attendance_warnings': True,
    'tomorrow_timetable': True,
}

DEFAULTS={'email':'','trusted_senders':[],'trusted_domains':[],'course':'','semester':'','subjects':{},
          'timezone':'Asia/Kolkata','briefing_time':'08:00','quiet_start':'22:00','quiet_end':'07:00',
          'notifications':True,'voice':False,'automatic_calls':False,'own_number':'','owns_number':False,
          'enabled':False,'poll_seconds':300,'call_cooldown_seconds':3600,
          'semester_auto_sync':False,
          'notification_categories':dict(DEFAULT_NOTIFICATION_CATEGORIES)}

_GOOGLE_PERMISSIONS = {'gmail':'EMAIL_READ', 'calendar':'CALENDAR_WRITE', 'calendar_read':'CALENDAR_READ', 'drive':'DRIVE_READ'}


def validate_config(updates,old=None):
    if not isinstance(updates,dict) or set(updates)-set(DEFAULTS): raise CollegeError('INVALID_CONFIGURATION_FIELDS')
    old_cats=(old or {}).get('notification_categories') if isinstance((old or {}).get('notification_categories'),dict) else {}
    cfg={**DEFAULTS,**(old or {}),**updates}
    new_cats=updates.get('notification_categories')
    if new_cats is not None:
        if not isinstance(new_cats,dict) or set(new_cats)-set(DEFAULT_NOTIFICATION_CATEGORIES):
            raise CollegeError('INVALID_NOTIFICATION_CATEGORIES')
        if any(type(v) is not bool for v in new_cats.values()):
            raise CollegeError('INVALID_BOOLEAN')
        cfg['notification_categories']={**DEFAULT_NOTIFICATION_CATEGORIES,**old_cats,**new_cats}
    else:
        cfg['notification_categories']={**DEFAULT_NOTIFICATION_CATEGORIES,**old_cats}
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
    for key in ('notifications','voice','automatic_calls','owns_number','enabled','semester_auto_sync'):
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
    tz_name = str((config or {}).get('timezone') or 'Asia/Kolkata')
    clock=now.astimezone(ZoneInfo(tz_name)).strftime('%H:%M')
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
        self.calendar_read=GoogleCollegeAccount('calendar_read',root)
        self.drive=GoogleCollegeAccount('drive',root)
        self.lock=threading.RLock();self.operation_lock=threading.RLock();self.stop_event=threading.Event()
        self.worker=None;self.hud=None

    def config(self): return validate_config(_read(self.config_file))

    def state(self):
        state=_read(self.state_file)
        if not isinstance(state,dict): raise CollegeError('STATE_INVALID')
        return {
            'notices':{},'processed':{},'errors':[],'paused':True,'last_sync':None,
            'recent_messages':[],'calendar_events':[],'delivered_alerts':{},
            **state,
        }

    def save(self,state): _save(self.state_file,state)

    def configure(self,updates):
        with self.lock:
            old=self.config();cfg=validate_config(updates,old)
            if cfg['email']!=old['email'] and (any(account.token_file.exists() for account in (self.gmail,self.calendar,self.calendar_read,self.drive)) or self.state()['notices']):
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
            status = {'success':True,'configuration':cfg,'paused':state['paused'],'last_sync':state['last_sync'],
                      'monitoring_gap':state.get('monitoring_gap'),'errors':state['errors'][-20:],
                      'notices':len(state['notices']),'worker_running':bool(self.worker and self.worker.is_alive())}
        gmail = self.gmail.authorization_status(cfg['email'])
        calendar = self.calendar.authorization_status(cfg['email'])
        return {**status, 'status': gmail, 'gmail_authorization': gmail, 'calendar_authorization': calendar,
                'calendar_read_authorization': self.calendar_read.authorization_status(cfg['email']),
                'drive_authorization': self.drive.authorization_status(cfg['email']),
                'gmail_last_verified_read': state.get('gmail_last_verified_read'),
                'calendar_last_sync': state.get('calendar_last_sync'), 'drive_last_sync': state.get('drive_last_sync')}

    def error(self,code):
        with self.lock:
            state=self.state();state['errors']=(state['errors']+[{'code':code,'at':datetime.now(timezone.utc).isoformat()}])[-50:]
            state['monitoring_gap']=code;self.save(state)

    def connect(self,kind='gmail'):
        if kind not in _GOOGLE_PERMISSIONS:
            raise CollegeError('UNSUPPORTED_COLLEGE_CONNECTOR')
        self.permitted(_GOOGLE_PERMISSIONS[kind])
        cfg=self.config()
        if not cfg['email']: raise CollegeError('COLLEGE_EMAIL_REQUIRED')
        if not self.operation_lock.acquire(False): raise CollegeError('COLLEGE_OPERATION_BUSY')
        try:
            self.stop_event.clear()
            return getattr(self,kind).connect(cfg['email'],self.stop_event)
        finally:
            self.operation_lock.release()

    def pause(self):
        with self.lock:
            state=self.state();state['paused']=True;self.save(state)
        return {'paused':True}

    def resume(self):
        self.permitted();cfg=self.config()
        if not cfg['email'] or not (cfg['trusted_senders'] or cfg['trusted_domains']): raise CollegeError('COLLEGE_CONFIGURATION_REQUIRED')
        authorization = self.gmail.authorization_status(cfg['email'])
        if authorization != 'AUTHORIZATION_SAVED':
            raise CollegeError(authorization)
        with self.lock:
            state=self.state();state['paused']=False;self.save(state)
            self.configure({'enabled':True})
        self.start()
        return {'paused':False}

    def disconnect(self,revoke=False,remove=False):
        self.pause();self.stop_event.set()
        if not self.operation_lock.acquire(timeout=20): raise CollegeError('OPERATION_STOPPING_TRY_AGAIN')
        try:
            for account in (self.gmail,self.calendar,self.calendar_read,self.drive):
                account.revoke() if revoke else account.disconnect()
            self.configure({'enabled':False})
            if remove:
                self.delete_history();_save(self.config_file,DEFAULTS)
        finally:
            self.operation_lock.release()
        return {'disconnected':True,'revoked':revoke,'removed':remove}

    def disconnect_google(self, kind):
        if kind not in _GOOGLE_PERMISSIONS:
            raise CollegeError('UNSUPPORTED_COLLEGE_CONNECTOR')
        if not self.operation_lock.acquire(False):
            raise CollegeError('COLLEGE_OPERATION_BUSY')
        try:
            if kind == 'gmail':
                self.pause()
                self.configure({'enabled': False})
            getattr(self, kind).disconnect()
            return {'service': kind, 'disconnected': True}
        finally:
            self.operation_lock.release()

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

    def check_mail(self):
        """Fetch notices on request without resuming monitoring or delivering alerts."""
        return self.poll(manual=True)

    def configure_google_client(self, kind, path):
        if kind not in _GOOGLE_PERMISSIONS:
            raise CollegeError('UNSUPPORTED_COLLEGE_CONNECTOR')
        with self.operation_lock:
            getattr(self,kind).save_desktop_client(path)
        return {'service':kind,'status':'OAUTH_CLIENT_SAVED'}

    def check_google_data(self, kind):
        """Read one bounded page, showing counts without copying content to the HUD."""
        if kind == 'gmail':
            self.permitted('EMAIL_READ')
            path, field, params = 'messages', 'messages', {'maxResults': 10, 'fields': 'messages(id),nextPageToken'}
            timestamp_field = 'gmail_last_verified_read'
        elif kind == 'calendar_read':
            self.permitted('CALENDAR_READ')
            path, field, params = 'calendars/primary/events', 'items', {'maxResults': 10, 'fields': 'items(id),nextPageToken'}
            timestamp_field = 'calendar_last_sync'
        elif kind == 'drive':
            self.permitted('DRIVE_READ')
            path, field, params = 'files', 'files', {'pageSize': 10, 'fields': 'files(id),nextPageToken', 'q': 'trashed = false'}
            timestamp_field = 'drive_last_sync'
        else:
            raise CollegeError('UNSUPPORTED_COLLEGE_CONNECTOR')
        if not self.operation_lock.acquire(False):
            raise CollegeError('COLLEGE_OPERATION_BUSY')
        try:
            cfg=self.config()
            data=getattr(self,kind).api('GET',path,cfg['email'],params=params)
            rows=data.get(field, [])
            if not isinstance(rows,list) or any(not isinstance(row,dict) or not row.get('id') for row in rows):
                raise CollegeError('INVALID_PROVIDER_RESPONSE')
            stamp=time.time()
            with self.lock:
                state=self.state();state[timestamp_field]=stamp;self.save(state)
            return {'service':kind,'status':'READ_VERIFIED','item_count':len(rows),'last_sync':stamp}
        finally:
            self.operation_lock.release()

    def poll(self, target_email=None, *, manual=False):
        self.permitted()
        cfg = self.config()
        if target_email and target_email.lower().strip() != cfg["email"].casefold():
            raise CollegeError('ACCOUNT_MISMATCH')
        if not manual and not cfg['enabled']: raise CollegeError('MONITORING_DISABLED')
        if manual and (not cfg['email'] or not (cfg['trusted_senders'] or cfg['trusted_domains'])):
            raise CollegeError('COLLEGE_CONFIGURATION_REQUIRED')
        if not self.operation_lock.acquire(False): raise CollegeError('COLLEGE_OPERATION_BUSY')
        try:
            with self.lock: state=self.state()
            if state['paused'] and not manual: return {'status':'PAUSED','processed':0}
            if manual:
                self.stop_event.clear()
            now=time.time();last=state['last_sync'] or now-7*86400
            if now-last>30*86400: state['monitoring_gap']='GAP_EXCEEDS_30_DAY_WINDOW'
            query=state.get('fetch_query') or 'after:'+str(int(max(now-30*86400,last-3600)))
            page=state.get('page_token');processed=0;deadline=time.monotonic()+120
            for _ in range(2):
                self.permitted()
                if self.stop_event.is_set(): raise CollegeError('POLL_INTERRUPTED')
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
                    parsed_meta=None
                    try:
                        parsed_meta=parse_message(message)
                    except CollegeError:
                        parsed_meta=None
                    try: notice=classify_notice(message,cfg)
                    except CollegeError as exc:
                        state['errors']=(state['errors']+[{'code':str(exc),'message_id':mid}])[-50:];notice=None
                    if parsed_meta:
                        tz_name=cfg.get('timezone','Asia/Kolkata')
                        try:
                            pub_local=datetime.fromisoformat(parsed_meta['published']).astimezone(ZoneInfo(tz_name)).isoformat()
                        except Exception:
                            pub_local=parsed_meta.get('published','')
                        entry={
                            'id':parsed_meta['id'],
                            'title':parsed_meta['title'],
                            'sender':parsed_meta['sender'],
                            'published':parsed_meta['published'],
                            'published_local':pub_local,
                            'url':parsed_meta['url'],
                            'classified_as':notice['category'] if notice else None,
                            'subject':notice['subject'] if notice else None,
                        }
                        recent=[m for m in state.get('recent_messages',[]) if m.get('id')!=mid]
                        recent.append(entry)
                        state['recent_messages']=recent[-20:]
                    if notice:
                        try:
                            notice['published_local']=datetime.fromisoformat(notice['published']).astimezone(ZoneInfo(cfg.get('timezone','Asia/Kolkata'))).isoformat()
                        except Exception:
                            notice['published_local']=notice.get('published','')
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
                    if state['paused'] and not manual: return {'status':'PAUSED','processed':processed}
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
            if not manual and not state['paused']:
                self.deliver_pending()
            return {'status':'PARTIAL' if page else 'OK','processed':processed}
        finally:
            self.operation_lock.release()

    def check_mail_summary(self, limit=10):
        """Manual bounded mail check (paused monitoring safe) with structured message metadata."""
        self.permitted('EMAIL_READ')
        cfg=self.config()
        poll_res=self.check_mail()
        state=self.state()
        notices=sorted(state['notices'].values(),key=lambda n:n.get('published',''),reverse=True)[:max(1,int(limit))]
        recent=list(reversed(state.get('recent_messages',[])))[:max(1,int(limit))]
        return {
            'success':True,
            'status':poll_res['status'],
            'processed':poll_res['processed'],
            'account':cfg.get('email',''),
            'authorization':self.gmail.authorization_status(cfg.get('email','')),
            'last_sync':state.get('last_sync'),
            'notices':notices,
            'recent_messages':recent,
            'monitoring_paused':bool(state.get('paused',True)),
        }

    def fetch_calendar_events(self, days_ahead=7, max_results=20):
        """Read-only Google Calendar event retrieval with timezone normalization and upcoming detection."""
        self.permitted('CALENDAR_READ')
        cfg=self.config()
        tz=ZoneInfo(cfg.get('timezone','Asia/Kolkata'))
        now_local=datetime.now(tz)
        end_local=now_local+timedelta(days=max(1,min(30,int(days_ahead))))
        if not self.operation_lock.acquire(False):
            raise CollegeError('COLLEGE_OPERATION_BUSY')
        try:
            data=self.calendar_read.api('GET','calendars/primary/events',cfg['email'],params={
                'timeMin':now_local.isoformat(),
                'timeMax':end_local.isoformat(),
                'singleEvents':'true',
                'orderBy':'startTime',
                'maxResults':max(1,min(50,int(max_results))),
            })
            rows=data.get('items',[])
            if not isinstance(rows,list):
                raise CollegeError('INVALID_PROVIDER_RESPONSE')
            events=[]
            today_events=[]
            upcoming_events=[]
            today_str=now_local.date().isoformat()
            for row in rows:
                if not isinstance(row,dict) or not row.get('id'):
                    continue
                start_obj=row.get('start') or {}
                end_obj=row.get('end') or {}
                raw_start=start_obj.get('dateTime') or start_obj.get('date') or ''
                raw_end=end_obj.get('dateTime') or end_obj.get('date') or ''
                all_day='dateTime' not in start_obj
                start_local=raw_start
                end_local_str=raw_end
                event_date=raw_start[:10] if len(raw_start)>=10 else ''
                is_upcoming=False
                if raw_start and not all_day:
                    try:
                        dt_s=datetime.fromisoformat(raw_start.replace('Z','+00:00'))
                        if dt_s.tzinfo is None: dt_s=dt_s.replace(tzinfo=tz)
                        dt_s_loc=dt_s.astimezone(tz)
                        start_local=dt_s_loc.isoformat()
                        event_date=dt_s_loc.date().isoformat()
                        is_upcoming=dt_s_loc>=now_local
                    except ValueError:
                        pass
                elif event_date:
                    is_upcoming=event_date>=today_str
                if raw_end and not all_day:
                    try:
                        dt_e=datetime.fromisoformat(raw_end.replace('Z','+00:00'))
                        if dt_e.tzinfo is None: dt_e=dt_e.replace(tzinfo=tz)
                        end_local_str=dt_e.astimezone(tz).isoformat()
                    except ValueError:
                        pass
                item={
                    'id':str(row['id']),
                    'summary':str(row.get('summary') or 'Untitled event')[:300],
                    'start':raw_start,
                    'end':raw_end,
                    'start_local':start_local,
                    'end_local':end_local_str,
                    'event_date':event_date,
                    'all_day':all_day,
                    'location':str(row.get('location') or ''),
                    'html_link':str(row.get('htmlLink') or ''),
                    'status':str(row.get('status') or 'confirmed'),
                    'timezone':cfg.get('timezone','Asia/Kolkata'),
                    'source':'google_calendar',
                }
                events.append(item)
                if event_date==today_str:
                    today_events.append(item)
                if is_upcoming:
                    upcoming_events.append(item)
            stamp=time.time()
            with self.lock:
                state=self.state()
                state['calendar_events']=events[:50]
                state['calendar_last_sync']=stamp
                if state.get('monitoring_gap')=='CALENDAR_UNAVAILABLE':
                    state['monitoring_gap']=None
                self.save(state)
            return {
                'success':True,
                'status':'READ_VERIFIED',
                'account':cfg.get('email',''),
                'timezone':cfg.get('timezone','Asia/Kolkata'),
                'today_events':today_events,
                'upcoming_events':upcoming_events,
                'all_events':events,
                'item_count':len(events),
                'last_sync':stamp,
            }
        except CollegeError as exc:
            self.error(str(exc))
            raise
        finally:
            self.operation_lock.release()

    def has_duplicate_calendar_event(self, title, event_date, start_time=None):
        norm_title=re.sub(r'\s+',' ',str(title or '').strip()).casefold()
        if not norm_title or not event_date:
            return False
        state=self.state()
        for n in state.get('notices',{}).values():
            if n.get('calendar_event_id') and n.get('event_date')==event_date:
                if re.sub(r'\s+',' ',str(n.get('title','')).strip()).casefold()==norm_title:
                    if not start_time or n.get('start_time')==start_time:
                        return True
        for ev in state.get('calendar_events',[]):
            if ev.get('event_date')==event_date:
                if re.sub(r'\s+',' ',str(ev.get('summary','')).strip()).casefold()==norm_title:
                    if not start_time or (len(ev.get('start_local',''))>=16 and ev['start_local'][11:16]==start_time):
                        return True
        return False

    def suggest_scheduling_slots(self, duration_minutes=60, days=3):
        """Suggest free slots using verified timetable and synced calendar events in local timezone."""
        from actions.college_mode import load_college_config, classes_on
        cfg=self.config()
        tz=ZoneInfo(cfg.get('timezone','Asia/Kolkata'))
        now=datetime.now(tz)
        college=load_college_config()
        cal_events=self.state().get('calendar_events',[])
        suggestions=[]
        dur=max(15,min(240,int(duration_minutes)))
        for offset in range(max(1,min(7,int(days)))):
            day_dt=(now+timedelta(days=offset)).date()
            day_iso=day_dt.isoformat()
            day_name=day_dt.strftime('%A')
            busy=[]
            rows=classes_on(college, day_dt)
            for r in rows:
                tr=str(r.get('time',''))
                if '-' in tr:
                    parts=[p.strip() for p in tr.split('-',1)]
                    try:
                        s_t=datetime.fromisoformat(f'{day_iso}T{parts[0]}:00').replace(tzinfo=tz)
                        e_t=datetime.fromisoformat(f'{day_iso}T{parts[1]}:00').replace(tzinfo=tz)
                        busy.append((s_t,e_t))
                    except ValueError:
                        pass
            for ev in cal_events:
                if ev.get('event_date')==day_iso and not ev.get('all_day'):
                    try:
                        s_t=datetime.fromisoformat(ev['start_local'])
                        e_t=datetime.fromisoformat(ev['end_local']) if ev.get('end_local') else s_t+timedelta(hours=1)
                        busy.append((s_t,e_t))
                    except ValueError:
                        pass
            busy.sort(key=lambda x:x[0])
            win_start=datetime.fromisoformat(f'{day_iso}T08:00:00').replace(tzinfo=tz)
            if offset==0 and now>win_start:
                minute_step=((now.minute//15)+1)*15
                win_start=(now.replace(minute=0,second=0,microsecond=0)+timedelta(minutes=minute_step))
            win_end=datetime.fromisoformat(f'{day_iso}T21:00:00').replace(tzinfo=tz)
            cursor=win_start
            for b_s,b_e in busy:
                if b_s>=cursor+timedelta(minutes=dur) and b_s<=win_end:
                    suggestions.append({'date':day_iso,'day':day_name,'start':cursor.strftime('%H:%M'),'end':(cursor+timedelta(minutes=dur)).strftime('%H:%M'),'timezone':cfg['timezone']})
                if b_e>cursor:
                    cursor=b_e
            if cursor+timedelta(minutes=dur)<=win_end:
                suggestions.append({'date':day_iso,'day':day_name,'start':cursor.strftime('%H:%M'),'end':(cursor+timedelta(minutes=dur)).strftime('%H:%M'),'timezone':cfg['timezone']})
        return suggestions[:6]

    def format_briefing_text(self, brief=None):
        """Human Hinglish/English daily briefing grounded strictly in verified local and authorized data."""
        cfg=self.config()
        data=brief or self.briefing()
        classes=data.get('classes') or []
        assignments=data.get('assignments') or []
        exams=data.get('exams') or []
        notices=data.get('notices') or []
        cal_events=data.get('calendar_events') or []
        att_warnings=data.get('attendance_warnings') or []
        parts=[f"Good morning. Aaj {data.get('day','')} hai."]
        if classes:
            first=classes[0]
            cname=first.get('course') or first.get('course_code') or 'Class'
            ctime=str(first.get('time','')).split('-')[0].strip()
            parts.append(f"Aaj aapki {len(classes)} scheduled class(es) hain; pehli {cname} ({ctime}) hai.")
        else:
            parts.append("Aaj timetable mein koi scheduled classes nahi hain.")
        if assignments:
            parts.append(f"{len(assignments)} pending assignment(s) hain.")
        if exams:
            parts.append(f"{len(exams)} upcoming exam/quiz entry tracked hai.")
        if notices:
            parts.append(f"College inbox mein {len(notices)} approved announcement/notice hai.")
        if cal_events:
            parts.append(f"Google Calendar par {len(cal_events)} upcoming event(s) hain.")
        if att_warnings:
            parts.append("Attendance warning: " + ", ".join(att_warnings) + ".")
        tomorrow=data.get('tomorrow_classes') or []
        if cfg.get('notification_categories',{}).get('tomorrow_timetable',True) and tomorrow:
            parts.append(f"Kal ke timetable mein {len(tomorrow)} class(es) hain.")
        return " ".join(parts)

    def briefing(self):
        self.permitted()
        from actions.college_mode import load_college_config, classes_on
        cfg=self.config();college=load_college_config();now=datetime.now(ZoneInfo(cfg['timezone']));today=now.strftime('%A')
        tomorrow_dt=now+timedelta(days=1);tomorrow_day=tomorrow_dt.strftime('%A')
        notices=self.notices()
        state=self.state()
        cal_events=[]
        try:
            from agent.awareness.permissions import permission_manager
            if permission_manager.is_granted('CALENDAR_READ'):
                cal_events=[ev for ev in state.get('calendar_events',[]) if ev.get('event_date','')>=now.date().isoformat()]
        except Exception:
            pass
        att_warnings=[]
        for course,stats in (college.get('attendance') or {}).items():
            att=stats.get('attended',0);tot=stats.get('total',0)
            if tot>0 and (att/tot*100)<75.0:
                att_warnings.append(f"{course} ({round(att/tot*100,1)}%)")
        brief={
            'day':today,
            'classes':classes_on(college, now),
            'tomorrow_classes':classes_on(college, tomorrow_dt),
            'assignments':[a for a in college.get('assignments',[]) if a.get('status','').lower()!='completed'],
            'exams':college.get('exams',[]),
            'notices':[n for n in notices if n['extraction_status']=='APPROVED' and not n.get('acknowledged')],
            'review':[{'id':n['id'],'title':n['title'],'issues':n['issues']} for n in notices if n['extraction_status']=='REVIEW'],
            'calendar_events':cal_events[:10],
            'attendance_warnings':att_warnings,
        }
        brief['summary_text']=self.format_briefing_text(brief)
        return brief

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
            reconciled = True
            try:
                from actions.semester_autosync import get_semester_autosync
                get_semester_autosync().reconcile_class_reminders(cfg)
            except Exception as exc:
                reconciled = False
                n['reminder_reconcile_pending'] = True
                logging.getLogger("JARVIS.CollegeIntel").warning(
                    "operation=college_approve_schedule phase=reconcile_reminders outcome=error exception_class=%s",
                    type(exc).__name__,
                )
            n['schedule_applied'] = True
            self.save(state)
            return {'schedule_applied': True, 'reminders_reconciled': reconciled, 'partial_failure': not reconciled}

    def calendar_insert(self,notice_id):
        self.permitted('CALENDAR_WRITE');cfg=self.config()
        with self.operation_lock,self.lock:
            state=self.state();n=state['notices'][notice_id]
            if n['extraction_status']!='APPROVED' or not n.get('event_date') or n['cancelled']: raise CollegeError('REVIEW_NOTICE_FIRST')
            event_id=hashlib.sha256(('jarvis-college-'+n['id']).encode()).hexdigest()
            if n.get('calendar_event_id'): return {'event_id':n['calendar_event_id'],'already_created':True}
            if self.has_duplicate_calendar_event(n.get('title',''),n.get('event_date'),n.get('start_time')):
                return {'event_id':event_id,'already_created':True,'duplicate_prevented':True}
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
        needs_write = True
        if path.exists():
            try:
                needs_write = (hashlib.sha256(path.read_bytes()).hexdigest() != digest)
            except OSError:
                needs_write = True
        if needs_write:
            tmp_path = path.with_suffix(path.suffix + f'.{os.getpid()}.tmp')
            try:
                with tmp_path.open('wb') as fh:
                    fh.write(content)
                    fh.flush()
                    os.fsync(fh.fileno())
                if hashlib.sha256(tmp_path.read_bytes()).hexdigest() != digest:
                    raise CollegeError('ATTACHMENT_WRITE_CORRUPT')
                os.replace(tmp_path, path)
            except Exception:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
        with self.lock:
            state=self.state();downloads=state['notices'][notice_id].setdefault('downloads',[])
            entry={'sha256':digest,'path':str(path.relative_to(self.root)),'original_filename':name,'message_id':notice_id}
            if entry not in downloads: downloads.append(entry)
            self.save(state)
        return entry

    @staticmethod
    def notification_category_for_notice(notice):
        cat=str((notice or {}).get('category') or '').lower()
        title_text=(str((notice or {}).get('title') or '')+' '+str((notice or {}).get('text') or '')).lower()
        if cat=='exam':
            return 'quizzes' if re.search(r'\bquiz(?:zes)?\b',title_text) else 'exams'
        mapping={
            'assignment':'assignments',
            'seating':'seating',
            'notes':'materials',
            'schedule':'schedule_changes',
            'review':'announcements',
        }
        return mapping.get(cat,'announcements')

    def is_notification_category_enabled(self, category, cfg=None):
        cfg=cfg or self.config()
        cats=cfg.get('notification_categories') or DEFAULT_NOTIFICATION_CATEGORIES
        return cats.get(category,True) is True

    def schedule_academic_reminders(self):
        """Synchronize verified notice deadlines and tomorrow timetable with the existing ReminderScheduler."""
        from core.reminder_scheduler import get_reminder_scheduler, ReminderStatus
        cfg=self.config()
        tz=ZoneInfo(cfg.get('timezone','Asia/Kolkata'))
        now=datetime.now(tz)
        sched=get_reminder_scheduler()
        existing={r.message for r in sched.list_reminders(status=ReminderStatus.PENDING)}
        scheduled=[]
        for n in self.state().get('notices',{}).values():
            if n.get('cancelled') or n.get('acknowledged') or not n.get('event_date'):
                continue
            cat=self.notification_category_for_notice(n)
            if not self.is_notification_category_enabled(cat,cfg):
                continue
            marker=f"[COLLEGE:{n['id']}]"
            if any(marker in m for m in existing):
                continue
            try:
                if n.get('start'):
                    target=datetime.fromisoformat(n['start'])
                    if target.tzinfo is None:
                        target=target.replace(tzinfo=tz)
                    else:
                        target=target.astimezone(tz)
                    target=target-timedelta(hours=1)
                else:
                    target=datetime.fromisoformat(n['event_date']+'T09:00:00').replace(tzinfo=tz)
                if target>now:
                    msg=f"{marker} {n.get('subject','College')}: {n.get('title','Academic notice')}"
                    item=sched.schedule_reminder(message=msg,target_dt=target.replace(tzinfo=None),timezone=cfg.get('timezone','Asia/Kolkata'))
                    scheduled.append(item.reminder_id)
            except Exception:
                continue
        return scheduled

    def trigger_local_test_notification(self, category='announcements', title='Local College Test Notice', message='Disposable local notification check'):
        """Verify local notification routing & duplicate suppression without any external requests."""
        cfg=self.config()
        if not cfg['notifications']:
            return {'delivered':False,'reason':'NOTIFICATIONS_DISABLED'}
        if not self.is_notification_category_enabled(category,cfg):
            return {'delivered':False,'reason':'CATEGORY_DISABLED','category':category}
        from actions.notification_engine import notification_aggregator
        from core.reminder_scheduler import get_reminder_scheduler
        alert_text=f"[{category}] {title}: {message}"
        notif=notification_aggregator.add_notification('college','College Intelligence','College',title,alert_text)
        if self.hud: self.hud(alert_text)
        item=get_reminder_scheduler().schedule_reminder(
            message=f"[COLLEGE:LOCAL_TEST:{category}] {title}",
            target_dt=datetime.now()+timedelta(minutes=5),
            timezone=cfg.get('timezone','Asia/Kolkata'),
        )
        return {'delivered':True,'notification_id':notif.id,'reminder_id':item.reminder_id,'category':category,'timestamp':notif.timestamp}

    def notify(self,text):
        self.permitted();cfg=self.config()
        if not cfg['notifications']: return False
        from actions.notification_engine import notification_aggregator
        notification_aggregator.add_notification('college','College Intelligence','College','Academic update',text)
        if self.hud: self.hud(text)
        if cfg['voice'] and not quiet_hours(cfg,datetime.now(ZoneInfo(cfg.get('timezone','Asia/Kolkata')))):
            from core.tts_engine import get_tts_engine
            get_tts_engine().speak(text,source='college')
        return True

    def deliver_pending(self):
        cfg=self.config()
        if not cfg['notifications']: return
        with self.lock:
            state=self.state()
            delivered_alerts=state.setdefault('delivered_alerts',{})
            for n in state['notices'].values():
                if n.get('acknowledged') or n.get('notified') or n['extraction_status']=='REVIEW': continue
                cat=self.notification_category_for_notice(n)
                if not self.is_notification_category_enabled(cat,cfg):
                    continue
                dedup_key=n.get('fingerprint') or n['id']
                if dedup_key in delivered_alerts:
                    n['notified']=True
                    continue
                text=f"[{cat}] {n['title']} ({n.get('url','')})" if n.get('url') else f"[{cat}] {n['title']}"
                if self.notify(text):
                    n['notified']=True
                    delivered_alerts[dedup_key]=datetime.now(timezone.utc).isoformat()
            if len(delivered_alerts)>500:
                state['delivered_alerts']=dict(list(delivered_alerts.items())[-300:])
            self.save(state)
        try:
            self.schedule_academic_reminders()
        except Exception as exc:
            logging.getLogger("JARVIS.CollegeIntel").warning(
                "operation=college_deliver_pending phase=schedule_reminders outcome=error exception_class=%s",
                type(exc).__name__,
            )
        if self.is_notification_category_enabled('attendance_warnings',cfg):
            try:
                from actions.college_erp import snu_erp_sync
                risk=snu_erp_sync.check_attendance_risk()
                if risk.get('has_risk') and risk.get('fresh_official_data'):
                    today_tag='att-risk:'+datetime.now(ZoneInfo(cfg['timezone'])).date().isoformat()
                    with self.lock:
                        state=self.state()
                        if today_tag not in state.setdefault('delivered_alerts',{}):
                            if self.notify(risk['message']):
                                state['delivered_alerts'][today_tag]=datetime.now(timezone.utc).isoformat()
                                self.save(state)
            except Exception as exc:
                logging.getLogger("JARVIS.CollegeIntel").warning(
                    "operation=college_deliver_pending phase=attendance_risk outcome=error exception_class=%s",
                    type(exc).__name__,
                )
        from actions.college_calls import dispatch_urgent_calls
        dispatch_urgent_calls(self)

    def tick(self):
        cfg=self.config()
        if not cfg['enabled']: return
        self.poll()
        if cfg.get('semester_auto_sync'):
            try:
                from actions.semester_autosync import get_semester_autosync
                get_semester_autosync().evaluate(reason='college_tick', manual=False)
            except Exception:
                pass
        now=datetime.now(ZoneInfo(cfg['timezone']))
        with self.lock:
            state=self.state()
            if not state['paused'] and not quiet_hours(cfg,now) and now.strftime('%H:%M')>=cfg['briefing_time'] and state.get('briefing_day')!=now.date().isoformat():
                brief=self.briefing()
                text=brief.get('summary_text') or self.format_briefing_text(brief)
                if self.notify(text[:4000]): state['briefing_day']=now.date().isoformat();self.save(state)

    def background_tick_if_enabled(self):
        """Called by AmbientOrchestrator; strictly obeys enabled/paused state and poll_seconds."""
        cfg=self.config()
        if not cfg['enabled']: return None
        state=self.state()
        if state.get('paused',True): return None
        last_sync=state.get('last_sync') or 0
        if time.time()-float(last_sync)<max(60,int(cfg.get('poll_seconds',300))):
            return None
        return self.tick()

    def start(self,hud=None):
        if hud: self.hud=hud
        if not self.config()['enabled'] or self.worker and self.worker.is_alive(): return
        self.stop_event.clear()
        def run():
            while not self.stop_event.is_set():
                try:
                    self.tick()
                except CollegeError as exc:
                    self.error(str(exc))
                except Exception:
                    self.error('COLLEGE_OPERATION_FAILED')
                poll_s = 300
                try:
                    poll_s = max(60, int(self.config().get('poll_seconds', 300)))
                except Exception:
                    poll_s = 300
                if self.stop_event.wait(poll_s):
                    break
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
