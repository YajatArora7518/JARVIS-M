"""Incremental read-only Gmail worker for the Workspace proactive timer."""
import base64
import hashlib
import html
import re
import threading
import time
from datetime import datetime, timedelta
from email.utils import parseaddr
from zoneinfo import ZoneInfo

from agent.awareness.college_google import load_secret, save_secret, CollegeError
from core.academic_documents import identity, scan, LIMIT
from core.user_storage import academic_root

IST = ZoneInfo('Asia/Kolkata')
LOCK = threading.RLock()
BUSY = threading.Lock()
CODE = r'\b[A-Z]{2,5}[- ]?\d{3,4}\b'
EVENT = r'\b(quiz(?:zes)?|assignments?|lab (?:report|submission)|projects?|exams?|examination|seating|attendance|registration|advising|timetable|class|deadline|eligibility|academic warning|submission)\b'
DOC = r'\.(pdf|docx|xlsx|csv|txt|png|jpe?g)$'


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def state():
    with LOCK:
        return load_secret(academic_root()/'inbox.dpapi.json')


def update(fn):
    with LOCK:
        data = state()
        result = fn(data)
        save_secret(academic_root()/'inbox.dpapi.json', data)
        return result


def enrollment(now):
    from actions.college_mode import load_college_config
    cfg = load_college_config()
    term = str(cfg.get('semester', '')).lower()
    current = str(now.year) in term and (('monsoon' in term and now.month >= 7)
                                        or ('spring' in term and now.month <= 5))
    return [re.sub('[- ]', '', c['code'].upper()) for c in cfg.get('courses', []) if current and c.get('code')]


def deadline(text, received):
    if not received:
        return '', ''
    text = text.lower()
    days = 'monday tuesday wednesday thursday friday saturday sunday'.split()
    dates = re.findall(r'\b(today|tomorrow|\d{4}-\d\d-\d\d|'+'|'.join(days)+r')\b', text)
    times = re.findall(r'\b([01]?\d|2[0-3])(?::([0-5]\d)\s*(am|pm)?|\s*(am|pm))\b', text)
    day = clock = ''
    if len(set(dates)) == 1:
        key = dates[0]
        if key in days:
            offset = (days.index(key)-received.weekday()) % 7
            if offset:
                day = (received.date()+timedelta(days=offset)).isoformat()
        elif key in ('today', 'tomorrow'):
            day = (received.date()+timedelta(days=int(key=='tomorrow'))).isoformat()
        else:
            try:
                day = datetime.strptime(key, '%Y-%m-%d').date().isoformat()
            except ValueError:
                pass
    if len(set(times)) == 1 and not re.search(r'\b(utc|gmt|est|pst|edt|pdt)\b', text):
        h, m, suffix, whole = times[0]
        hour = int(h)
        if not (suffix or whole) or 1 <= hour <= 12:
            if suffix or whole:
                hour = hour % 12 + 12*((suffix or whole)=='pm')
            clock = f'{hour:02}:{m or "00"}'
    return day, clock


def decode(value):
    return base64.urlsafe_b64decode(value+'='*(-len(value)%4))


def parts(payload):
    queue = [payload]
    for _ in range(80):
        if not queue:
            return
        part = queue.pop(0)
        queue.extend(part.get('parts', [])[:80])
        yield part


def analyze(msg, account, email, profile, courses, cfg, get):
    payload = msg['payload']
    headers = {h['name'].lower(): h['value'] for h in payload.get('headers', [])}
    sender = parseaddr(headers.get('from', ''))[1].lower()
    trusted = bool(sender and (sender in cfg['trusted_senders'] or sender.split('@')[-1] in cfg['trusted_domains']))
    subject = headers.get('subject') or '(No subject)'
    received = datetime.fromtimestamp(int(msg['internalDate'])/1000, IST) if msg.get('internalDate') else None
    labels = msg.get('labelIds', [])
    plain, rich, docs = [], [], []
    for part in parts(payload):
        body = part.get('body', {})
        name = part.get('filename', '')
        if name and re.search(DOC, name, re.I):
            docs.append((name, body))
        elif not name and part.get('mimeType') in ('text/plain', 'text/html'):
            raw = decode(body.get('data', '')).decode('utf8', 'replace')
            if part['mimeType']=='text/html':
                raw = re.split(r'<blockquote|class=["\x27]gmail_quote', raw, flags=re.I)[0]
                raw = re.sub(r'(?is)<(script|style|head)\b[^>]*>.*?</\1>', ' ', raw)
                rich.append(html.unescape(re.sub('<[^>]+>', ' ', raw)))
            else:
                plain.append(raw)
    body = '\n'.join(plain or rich) or msg.get('snippet', '')
    body = re.split(r'(?im)^\s*(?:>|On .+wrote:|From:|--+.*original message)', body)[0]
    text = subject+'\n'+body
    codes = {re.sub('[- ]', '', x.upper()) for x in re.findall(CODE, text, re.I)}
    course = sorted(codes.intersection(courses))
    event = re.search(EVENT, text, re.I)
    kind = event[0].lower() if event else 'notice'
    if re.search(r"\b(?:tuition|fees?)\s+(?:payment|deadline|due)|\bpay\s+(?:the\s+)?fees?\b",text,re.I):
        kind = "fee payment"
    match = identity(text, profile) if trusted else ''
    evidence, issues = [], []
    if trusted and profile and (event or re.search('allocation|roster|result|list|batch|schedule|group', text+' '.join(n for n,_ in docs), re.I)):
        for name, blob in docs[:3]:
            if not 0 < blob.get('size', 0) <= LIMIT:
                issues.append('size limit')
                continue
            try:
                value = blob.get('data') or get('messages/'+msg['id']+'/attachments/'+blob['attachmentId'])['data']
                for hit, where, fields in scan(name, decode(value), profile):
                    evidence.append([hit, name[:150], where, fields])
                    if hit=='conflict' or (match != 'conflict' and (hit=='roll' or not match)):
                        match = hit
            except (InterruptedError, CollegeError):
                raise
            except Exception as exc:
                issues.append(type(exc).__name__)
    if len(docs)>3:
        issues.append('attachment count limit')
    personal = match in ('roll', 'name')
    targeted = (email.lower() in headers.get('to','').lower().split() and ',' not in headers.get('to',''))
    applies = trusted and (personal or bool(course) or (not codes and (targeted or bool(re.search(
        r'\b(first.year|all students|all undergraduates)\b', text, re.I)))))
    day, clock = deadline(text, received)
    changed = re.search(r'cancel(?:led|ed)|reschedul|postpon|revised|changed', text, re.I)
    urgent = (kind in ('academic warning','eligibility') or (kind.startswith('exam') and changed)
              or (day and received and day==received.date().isoformat() and event)
              or (kind=='registration' and re.search(r'urgent', text, re.I)))
    priority = 'P2'
    if 'CATEGORY_PROMOTIONS' in labels or re.search(r'\b(sale|discount|unsubscribe now)\b', subject, re.I):
        priority = 'P3'
    elif applies and (urgent or match=='roll'):
        priority = 'P0'
    elif applies and (personal or event):
        priority = 'P1'
    elif account=='personal' and 'IMPORTANT' in labels and 'UNREAD' in labels and not event:
        priority = 'P1'
    elif codes and not course and not personal:
        priority = 'P3'
    # A confirmed conflicting year or a section-specific list cannot establish eligibility.
    other_year = re.search(r'(?i)\b(?:second|third|fourth|2nd|3rd|4th)[ -]year\b',subject)
    limited = re.search(r'(?i)\b(?:section|group|batch)\s+[A-Z0-9-]{1,4}\b',subject)
    if (other_year or limited) and not personal:
        applies = False
        priority = 'P2'
    if priority != 'P3' and not personal and (re.search(r'(?i)\b(loan|financing|emi|webinar|newsletter|sale|offers?)\b',subject)
                         or (kind=='class' and not re.search(r'(?i)cancel|postpon|moved|chang|shift|reschedul|extra class|venue|room',text))):
        priority = 'P2'
        applies = False
    # Retain official schedule revisions for discovery even when course filtering suppresses alerts.
    if (trusted and account=='college' and priority=='P3'
            and re.search(r'(?i)time[ _-]?table|class.schedule|group allocation|semester commencement',
                          subject+' '+' '.join(name for name,_ in docs))):
        priority = 'P2'
    if match=='conflict':
        priority = 'P2'
    title = ' '.join(subject.split())[:180]
    if profile:
        title = title.replace(profile['roll'], '[roll]')
    method = re.search(r'\b(Moodle|Google Classroom|LMS|Gradescope|Canvas|Blackboard)\b', text, re.I)
    link = re.search(r'https://[^\s<>"]+', body)
    if match == 'conflict':
        applies = False
    return dict(account=account, mid=msg['id'], thread=msg.get('threadId') or msg['id'],
                subject=title, sender=sender, course=', '.join(course), match=match, evidence=evidence,
                priority=priority, kind=kind, issues=issues, received=received.isoformat() if received else '',
                day=day, clock=clock, method=method[0] if method else '', link=link[0][:400] if link else '',
                suggested=bool(applies and event and priority in ('P0','P1')),
                correction=bool(changed and applies), fingerprint=digest(sender+text+str(evidence)+day+(received.strftime('%Y-%m-%d') if received and not event else '')),
                reason=match or ', '.join(course) or ('addressed audience' if applies else 'Gmail labels / review'),
                docs=[n[:150] for n,_ in docs[:3]])


def merge(box, item):
    items = box.setdefault('items', [])
    if any(x['fingerprint']==item['fingerprint'] for x in items):
        return
    for old in items:
        if (item['correction'] and old['thread']==item['thread'] and old['sender']==item['sender']
                and old['kind']==item['kind'] and item['received'] > old['received']):
            old['superseded'] = item['mid']
    if item['priority']!='P3':
        items.insert(0, item)
        del items[300:]


def poll(account, email, api, profile, courses, cfg, now, enabled):
    key = account+':'+digest(email.lower())
    box = state().get(key, {})
    if box.get('retry', 0)>now:
        return 'BACKOFF'
    calls = 0
    def get(path, **params):
        nonlocal calls
        if not enabled():
            raise InterruptedError()
        calls += 1
        return api('GET', path, email, params=params)
    try:
        query = box.get('query') or f"in:inbox after:{int(box.get('last', now-6*86400)-86400)}"
        args = dict(q=query, maxResults=12)
        if box.get('cursor'):
            args['pageToken'] = box['cursor']
        response = get('messages', **args)
        # Backfill never takes priority over the newest mail.
        if box.get('cursor'):
            recent = get('messages', q='in:inbox newer_than:1d', maxResults=5)
            response['messages'] = response.get('messages', []) + recent.get('messages', [])
        if not isinstance(response, dict) or not ('messages' in response or 'resultSizeEstimate' in response):
            raise ValueError()
        seen = box.get('seen', [])
        additions = []
        for stub in reversed(response.get('messages', [])):
            mid = stub['id']
            if mid in seen:
                continue
            msg = get('messages/'+mid, format='full')
            if msg['id'] != mid:
                raise ValueError()
            try:
                additions.append(analyze(msg, account, email, profile, courses, cfg, get))
            except (ValueError, KeyError, TypeError, OverflowError, IndexError):
                box['invalid'] = box.get('invalid',0)+1
                continue
            seen.append(mid)
        if not enabled():
            return 'PAUSED'
        cursor = response.get('nextPageToken')
        def commit(data):
            current = data.setdefault(key, {})
            for item in additions:
                merge(current, item)
            current.update(seen=seen[-5000:], calls=calls, status='SYNCED', retry=0, errors=0,
                           synced=now, invalid=box.get('invalid',0), new=len(additions),
                           cursor=cursor, query=query if cursor else '', start=box.get('start') or now)
            if not cursor:
                current.update(last=current.pop('start'), start=0)
        update(commit)
        return 'SYNCED'
    except InterruptedError:
        return 'PAUSED'
    except Exception as exc:
        reason = str(exc)
        code = reason if re.fullmatch(r'[A-Z_]{3,45}', reason) else type(exc).__name__
        count = min(6, box.get('errors',0)+1)
        def fail(data):
            current = data.setdefault(key, {})
            current.update(status=code, calls=calls, errors=count, retry=now+min(3600,120*2**count))
            if count >= 2:
                current.update(cursor=None, query='')
        update(fail)
        return code


def accounts():
    from core.smoke_isolation import active
    if active():
        return
    from actions.college_intelligence import get_college_intelligence
    from core.connectors import default_connector_registry
    ci = get_college_intelligence()
    g = default_connector_registry.get('google')
    cfg = ci.config()
    for account in ('college','personal'):
        try:
            email, client = (cfg['email'], ci.gmail) if account=='college' else g._personal_account('gmail')
            yield account, email, client, g
        except Exception:
            yield account, '', None, g


def sync(enabled=lambda: True):
    from core.smoke_isolation import active as isolated
    if isolated():
        return {"status":"DISABLED"}
    from actions.college_intelligence import get_college_intelligence
    if not BUSY.acquire(False):
        return {'status':'BUSY'}
    try:
        ci = get_college_intelligence()
        ci.permitted()
        profile = load_secret(academic_root()/'identity.dpapi.json')
        courses = enrollment(datetime.now(IST))
        report = {}
        for account, email, client, g in accounts():
            def active():
                ci.permitted()
                return enabled() and not g.is_paused(account)
            if not email or not client:
                report[account] = 'AUTHORIZATION_REQUIRED'
            elif not active():
                report[account] = 'PAUSED'
            else:
                report[account] = poll(account, email, client.api, profile, courses, ci.config(), time.time(), active)
        return report
    finally:
        BUSY.release()


def visible(data=None):
    data = state() if data is None else data
    for account, email, client, g in accounts():
        if email and client and not g.is_paused(account):
            key = account+':'+digest(email.lower())
            yield key, email, data.get(key, {})


def notices():
    items = [(key,email,x) for key,email,box in visible() for x in box.get('items', [])
             if not x.get('dismissed') and not x.get('superseded') and x.get('until',0)<=time.time()]
    return sorted(items, key=lambda row:row[2]['received'], reverse=True)


def mark(key, mid, **fields):
    def apply(data):
        for item in data.get(key,{}).get('items',[]):
            if item['mid']==mid:
                item.update(fields)
    update(apply)


def briefing():
    from core.proactive_intelligence import get_academic_snapshot
    from actions.college_intelligence import get_college_intelligence
    now = datetime.now(IST)
    snap = get_academic_snapshot()
    enrolled = enrollment(now)
    nxt = snap.get('next_class') or {}
    calendar = get_college_intelligence().state()
    rows = [x for _,_,x in notices() if x['account']=='college']
    important = [x for x in rows if x['priority'] in ('P0','P1')]
    lines = [f"Timetable (profile) • {len(snap['today_classes'])} today • next {nxt.get('course','unavailable')} {nxt.get('time','')}"
             if enrolled else 'Current timetable unavailable',
             f"{len(important)} important college notices • {sum(bool(x['evidence']) for x in rows)} attachment matches to review",
             'Attendance: '+str(snap['attendance_provenance']),
             'Calendar: '+(str(len(calendar.get('calendar_events',[])))+' cached events' if calendar.get('calendar_last_sync') else 'unavailable')]
    lines.extend(f"{x['kind']} {x['course']} • {x['day'] or 'date unknown'} {x['clock']}" for x in important[:6])
    return '\n'.join(lines)


def command(text):
    from core.operator_actions import result
    q = re.sub(r'^(?:hey )?jarvis[ ,]+','',text.lower().strip()).rstrip('?.!')
    if re.fullmatch(r'(?:mere? |meri |mere laptop ki )?(?:storage (?:analy[sz]e|clean)(?: karo| karni hai)?|c drive mein kya jagah le raha hai|duplicate files dhundo|kaunse files delete kar sakta hoon|kaunse applications storage kha rahe hain|selected files recycle bin mein bhejo)',q):
        from core.storage_review import review, summary, sizes
        if 'selected' in q:
            return result('REVIEW_REQUIRED','Settings > Smart Storage > select an installer and confirm the exact path.')
        data = review()
        msg = summary(data)
        if 'applications' in q:
            msg = '\n'.join(f"{name} • {sizes(n) if n else 'unknown'}" for n,name,_ in data['apps'][:8])
        return result('BOUNDED_SCAN',msg+'\nSettings > Smart Storage for details.',True)
    if not re.fullmatch(r'(?:mere |meri |mera )?(?:important emails check karo|aaj snu se kya important mail aaya|kisi list mein mera naam hai kya|roll number wali notices dikhao|quiz aur assignment ke updates batao|kal koi submission hai kya|daily college briefing do|next class batao)',q):
        return None
    from actions.college_intelligence import get_college_intelligence
    get_college_intelligence().permitted()
    from core.operator_actions import allowed
    if not allowed('academic_monitor'):
        return result('DENIED','Academic access disabled.')
    if 'briefing' in q or 'class' in q:
        return result('PROFILE_SUMMARY',briefing(),True)
    report = sync()
    rows = [x for _,_,x in notices()]
    today = datetime.now(IST).date()
    if 'aaj' in q:
        rows = [x for x in rows if x['account']=='college' and x['received'].startswith(str(today))]
    if 'naam' in q or 'roll' in q:
        rows = [x for x in rows if x['match'] in (('roll',) if 'roll' in q else ('roll','name'))]
    elif 'quiz' in q:
        rows = [x for x in rows if x['kind'].startswith(('quiz','assignment'))]
    elif 'kal ' in q:
        rows = [x for x in rows if x['suggested'] and x['day']==str(today+timedelta(days=1))]
    else:
        rows = [x for x in rows if x['priority'] in ('P0','P1')]
    status = ', '.join(f'{k} {v}' for k,v in report.items())
    lines = [f"{x['priority']} {x['account']} {x['course']} {x['kind']} {x['day']} {x['clock']}" for x in rows[:6]]
    return result('ACADEMIC_CACHE', status+'\n'+('\n'.join(lines) or 'No matching cached notice.')+
                  '\nCollege > My Academic Intelligence for evidence.',True)

