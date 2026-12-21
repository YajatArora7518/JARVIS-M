"""Incremental read-only Gmail worker for the Workspace proactive timer."""
import base64
import hashlib
import html
import json
import re
import threading
import time
from datetime import datetime, timedelta
from email.utils import parseaddr
from zoneinfo import ZoneInfo

from agent.awareness.college_google import load_secret, save_secret, CollegeError
from core.academic_documents import identity, scan, extract_text, LIMIT
from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import academic_root, profile_root

IST = ZoneInfo('Asia/Kolkata')
LOCK = threading.RLock()
BUSY = threading.Lock()
MAX_MAIL_ATTACHMENTS = 10
MAX_TOTAL_ATTACHMENT_BYTES = 20 * 1024 * 1024
CODE = r'\b[A-Z]{2,5}[- ]?\d{2,4}\b'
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


def extract_mail_details(text, received=None):
    """Extract structured facts (dates, times, rooms, seats, deadlines, amounts, instructions) from mail/attachment text."""
    src = str(text or "")
    def _uniq(vals, limit=12):
        out = []
        for v in vals:
            s = re.sub(r"\s+", " ", str(v)).strip(" .,;:")
            if s and s not in out:
                out.append(s)
            if len(out) >= limit:
                break
        return out

    dates = _uniq(
        re.findall(r"\b\d{4}-\d{2}-\d{2}\b", src)
        + re.findall(r"\b\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)(?:\s+\d{4})?\b", src, re.I)
    )
    if received:
        d0, _c0 = deadline(src, received)
        if d0 and d0 not in dates:
            dates.insert(0, d0)
    times = _uniq(
        re.findall(r"\b(?:[01]?\d|2[0-3]):[0-5]\d(?:\s*(?:am|pm|AM|PM|IST))?(?:\s*[-–]\s*(?:[01]?\d|2[0-3]):[0-5]\d(?:\s*(?:am|pm|AM|PM|IST))?)?\b", src)
        + re.findall(r"\b(?:1[0-2]|[1-9])\s*(?:am|pm|AM|PM)\b", src)
    )
    rooms = _uniq([
        m.group(0) for m in re.finditer(
            r"\b(?:Room|Hall|Lab|Classroom|Venue|Block)\s*(?:No\.?|:)?\s*[A-Za-z0-9][A-Za-z0-9-]{0,16}\b",
            src, re.I,
        )
    ])
    seats = _uniq([
        m.group(0) for m in re.finditer(
            r"\b(?:Seat|Desk|Bench|Row)\s*(?:No\.?|:)?\s*[A-Za-z0-9][A-Za-z0-9-]{0,12}\b",
            src, re.I,
        )
    ])
    deadlines = _uniq(
        ln.strip() for ln in src.splitlines()
        if re.search(r"\b(?:deadline|due(?:\s+by|\s+on|\s+date)?|last\s+date|submit\s+(?:before|by)|closing\s+date)\b", ln, re.I)
    )
    amounts = _uniq(
        re.findall(r"(?:INR|Rs\.?|₹|\$|USD)\s*\d[\d,]*(?:\.\d{1,2})?", src, re.I)
    )
    instructions = _uniq(
        ln.strip() for ln in src.splitlines()
        if re.search(r"\b(?:instruction|bring|carry|report|submit|upload|must|mandatory|note:|admit card|id card)\b", ln, re.I)
    )
    return {
        "dates": dates,
        "times": times,
        "rooms": rooms,
        "seats": seats,
        "deadlines": deadlines,
        "amounts": amounts,
        "instructions": instructions,
    }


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
    evidence, issues, doc_texts, skipped_details = [], [], [], []
    total_attachment_bytes = 0
    if trusted and docs:
        for name, blob in docs[:MAX_MAIL_ATTACHMENTS]:
            sz = int(blob.get('size', 0) or 0)
            if not 0 < sz <= LIMIT:
                issues.append('size limit')
                skipped_details.append(f"{name[:60]} (exceeds {LIMIT // (1024 * 1024)} MiB size limit)")
                continue
            if total_attachment_bytes + sz > MAX_TOTAL_ATTACHMENT_BYTES:
                issues.append('total attachment size limit')
                skipped_details.append(f"{name[:60]} (exceeds total {MAX_TOTAL_ATTACHMENT_BYTES // (1024 * 1024)} MiB budget)")
                continue
            try:
                value = blob.get('data') or get('messages/'+msg['id']+'/attachments/'+blob['attachmentId'])['data']
                raw_bytes = decode(value)
                total_attachment_bytes += len(raw_bytes)
                txt_part = extract_text(name, raw_bytes)
                if txt_part:
                    doc_texts.append(txt_part)
                if profile and (event or re.search('allocation|roster|result|list|batch|schedule|group', text+' '+name, re.I)):
                    for hit, where, fields in scan(name, raw_bytes, profile):
                        evidence.append([hit, name[:150], where, fields])
                        if hit=='conflict' or (match != 'conflict' and (hit=='roll' or not match)):
                            match = hit
            except (InterruptedError, CollegeError):
                raise
            except Exception as exc:
                issues.append(type(exc).__name__)
    if len(docs) > MAX_MAIL_ATTACHMENTS:
        issues.append('attachment count limit')
        skipped_names = [n[:60] for n, _ in docs[MAX_MAIL_ATTACHMENTS:]]
        skipped_details.append(
            f"Skipped {len(docs) - MAX_MAIL_ATTACHMENTS} attachment(s) beyond safe limit ({MAX_MAIL_ATTACHMENTS} files): {', '.join(skipped_names[:5])}"
        )
    full_extracted_text = text + ('\n' + '\n'.join(doc_texts) if doc_texts else '')
    details = extract_mail_details(full_extracted_text, received)
    if skipped_details:
        details["skipped_attachments"] = skipped_details
    exam_m = re.search(r'\b(mid[- ]?sem(?:ester)?|mid[- ]?term|end[- ]?sem(?:ester)?|end[- ]?term|final exam|practical|lab exam|quiz|make[- ]?up|re[- ]?exam)\b', full_extracted_text, re.I)
    term_m = re.search(r'\b((?:spring|monsoon|fall|autumn|winter|summer)\s+20\d{2}|sem(?:ester)?\s*[1-8])\b', full_extracted_text, re.I)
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
                subject=title, sender=sender, course=', '.join(course), match=match,
                matched_roll=(profile.get('roll', '') if (profile and match == 'roll') else ''),
                evidence=evidence,
                priority=priority, kind=kind, issues=issues, received=received.isoformat() if received else '',
                day=day, clock=clock, method=method[0] if method else '', link=link[0][:400] if link else '',
                suggested=bool(applies and event and priority in ('P0','P1')),
                correction=bool(changed and applies), fingerprint=digest(sender+text+str(evidence)+day+(received.strftime('%Y-%m-%d') if received and not event else '')),
                reason=match or ', '.join(course) or ('addressed audience' if applies else 'Gmail labels / review'),
                docs=[n[:150] for n,_ in docs[:MAX_MAIL_ATTACHMENTS]],
                skipped_attachments=skipped_details,
                exam=(exam_m.group(1) if exam_m else ''),
                term=(term_m.group(1) if term_m else ''),
                details=details)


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
    from core.operator_actions import allowed, result
    q = re.sub(r'^(?:hey )?(?:jarvis|जार्विस)[ ,]+', '', text.lower().strip()).rstrip('?.!।')
    if re.fullmatch(r'(?:mere? |meri |mere laptop ki )?(?:storage (?:analy[sz]e|clean)(?: karo| karni hai)?|c drive mein kya jagah le raha hai|duplicate files dhundo|kaunse files delete kar sakta hoon|kaunse applications storage kha rahe hain|selected files recycle bin mein bhejo)', q):
        from core.storage_review import review, summary, sizes
        if 'selected' in q:
            return result('REVIEW_REQUIRED', 'Settings > Smart Storage > select an installer and confirm the exact path.')
        data = review()
        msg = summary(data)
        if 'applications' in q:
            msg = '\n'.join(f"{name} • {sizes(n) if n else 'unknown'}" for n, name, _ in data['apps'][:8])
        return result('BOUNDED_SCAN', msg + '\nSettings > Smart Storage for details.', True)

    is_seat_lookup = bool(
        re.fullmatch(
            r'(?:mere |meri |mera )?(?:kisi list mein mera naam hai kya|roll number wali notices dikhao|check my (?:exam )?(?:seat|room|hall)|find my (?:roll number|room|seat|exam hall)|where is my (?:exam|seat|room|hall))',
            q,
        )
        or (
            (re.search(r'\b(?:seat|room|exam hall|seating|roll list|sitting arrangement|hall ticket)\b', q)
             or re.search(r'(?:सीट|रूम|कमरा|रोल\s*लिस्ट|एग्जाम\s*हॉल)', q))
            and (re.search(r'\b(?:my|mera|meri|mere|check|find|where|which|what|batao|dekho|kahan|kon|kaun)\b', q)
                 or re.search(r'(?:मेरा|मेरी|मेरे|कहाँ|बताओ|देखो|क्या)', q))
        )
    )
    if is_seat_lookup:
        from actions.college_intelligence import get_college_intelligence
        get_college_intelligence().permitted()
        if not allowed('academic_monitor'):
            return result('DENIED', 'Academic access disabled.')
        lookup_fn = globals().get('lookup_student_allocation')
        if lookup_fn is None:
            from core.academic_inbox import lookup_student_allocation as lookup_fn
        res = lookup_fn(text)
        return result(res.get('status') or 'PROFILE_LOOKUP', res['message'], bool(res.get('found')))

    if not re.fullmatch(r'(?:mere |meri |mera )?(?:important emails check karo|aaj snu se kya important mail aaya|kisi list mein mera naam hai kya|roll number wali notices dikhao|quiz aur assignment ke updates batao|kal koi submission hai kya|daily college briefing do|next class batao)', q):
        return None
    from actions.college_intelligence import get_college_intelligence
    get_college_intelligence().permitted()
    if not allowed('academic_monitor'):
        return result('DENIED', 'Academic access disabled.')
    if 'briefing' in q or 'class' in q:
        return result('PROFILE_SUMMARY', briefing(), True)
    report = sync()
    rows = [x for _, _, x in notices()]
    today = datetime.now(IST).date()
    if 'aaj' in q:
        rows = [x for x in rows if x['account'] == 'college' and x['received'].startswith(str(today))]
    if 'naam' in q or 'roll' in q:
        rows = [x for x in rows if x['match'] in (('roll',) if 'roll' in q else ('roll', 'name'))]
    elif 'quiz' in q:
        rows = [x for x in rows if x['kind'].startswith(('quiz', 'assignment'))]
    elif 'kal ' in q:
        rows = [x for x in rows if x['suggested'] and x['day'] == str(today + timedelta(days=1))]
    else:
        rows = [x for x in rows if x['priority'] in ('P0', 'P1')]
    status = ', '.join(f'{k} {v}' for k, v in report.items())
    lines = [f"{x['priority']} {x['account']} {x['course']} {x['kind']} {x['day']} {x['clock']}" for x in rows[:6]]
    return result('ACADEMIC_CACHE', status + '\n' + ('\n'.join(lines) or 'No matching cached notice.') +
                  '\nCollege > My Academic Intelligence for evidence.', True)


def lookup_student_allocation(query="", *, data=None, student=None, identity_file=None, configured_email=None):
    """Look up room/seat/schedule allocation from scanned mails/attachments using strict exact roll identity."""
    def _norm_course_token(val):
        return re.sub(r'[\s\-]+', '', str(val or '').upper())

    def _norm_exam_token(text):
        t = str(text or '').lower()
        if re.search(r'\bmid[- ]?(?:sem|term)\b', t):
            return 'midsem'
        if re.search(r'\bend[- ]?(?:sem|term)\b|\bfinal\b', t):
            return 'endsem'
        if re.search(r'\bpractical\b|\blab\b', t):
            return 'practical'
        if re.search(r'\bquiz\b', t):
            return 'quiz'
        if re.search(r'\bmake[- ]?up\b|\bre[- ]?exam\b', t):
            return 'makeup'
        return ''

    def _norm_term_token(text):
        m = re.search(r'\b(spring|monsoon|fall|autumn|winter|summer)\s*(20\d{2})\b', str(text or ''), re.I)
        return f"{m.group(1).lower()} {m.group(2)}" if m else ''

    def _names_conflict(name_a, name_b):
        a_tokens = {w for w in re.sub(r'\s+', ' ', str(name_a or '').strip().casefold()).split() if w}
        b_tokens = {w for w in re.sub(r'\s+', ' ', str(name_b or '').strip().casefold()).split() if w}
        if not a_tokens or not b_tokens:
            return False
        return not (a_tokens & b_tokens)

    using_default_profile = student is None
    if student is None:
        from core.profile_manager import get_student_profile
        student = get_student_profile()

    roll = str(student.get("roll_number") or student.get("roll") or "").strip()
    name = str(student.get("name") or "").strip()
    courses = {_norm_course_token(c) for c in (student.get("course_codes") or []) if _norm_course_token(c)}

    if not roll:
        return {
            "found": False,
            "status": "ROLL_REQUIRED",
            "message": "I need your roll number in Settings → Profile",
        }

    # Verify identity agreement across Settings profile, protected academic identity file, and email account.
    if identity_file is None and using_default_profile:
        try:
            id_path = academic_root() / "identity.dpapi.json"
            if id_path.exists():
                identity_file = load_secret(id_path)
        except Exception:
            identity_file = None

    if isinstance(identity_file, dict) and identity_file:
        id_roll = str(identity_file.get("roll") or identity_file.get("roll_number") or "").strip()
        id_name = str(identity_file.get("name") or "").strip()
        if id_roll and id_roll != roll:
            return {
                "found": False,
                "status": "IDENTITY_CONFLICT",
                "message": "Conflicting identity detected between Settings → Profile and protected academic identity. Resolve the roll number conflict first.",
            }
        if name and id_name and _names_conflict(name, id_name):
            return {
                "found": False,
                "status": "IDENTITY_CONFLICT",
                "message": "Conflicting student name between Settings → Profile and protected academic identity.",
            }

    acct_email = str(configured_email or student.get("account_email") or "").strip().casefold()
    if using_default_profile and not acct_email:
        try:
            from core.user_storage import academic_email
            acct_email = academic_email()
        except Exception:
            acct_email = ""
    if acct_email and student.get("account_email") and acct_email != str(student["account_email"]).strip().casefold():
        return {
            "found": False,
            "status": "IDENTITY_CONFLICT",
            "message": "Configured academic email disagrees with Settings → Profile account.",
        }

    q_str = str(query or "")
    q_courses = {_norm_course_token(c) for c in re.findall(r'\b[A-Z]{2,5}[- ]?\d{2,4}\b', q_str, re.I)}
    q_exam = _norm_exam_token(q_str)
    q_term = _norm_term_token(q_str)
    q_dates = set(re.findall(r'\b\d{4}-\d{2}-\d{2}\b', q_str))

    inbox_data = data if isinstance(data, dict) else state()
    candidates = []
    identity_mismatch_seen = False

    for box_key, box in inbox_data.items():
        if not isinstance(box, dict):
            continue
        for item in box.get("items", []) or []:
            if not isinstance(item, dict) or item.get("dismissed") or item.get("superseded"):
                continue

            item_courses = [_norm_course_token(c) for c in str(item.get("course") or "").split(",") if _norm_course_token(c)]
            if not item_courses:
                item_courses = [_norm_course_token(c) for c in re.findall(r'\b[A-Z]{2,5}[- ]?\d{2,4}\b', str(item.get("subject") or ""), re.I)]
            item_course_set = set(item_courses)

            if acct_email and item.get("account_email") and str(item["account_email"]).strip().casefold() != acct_email:
                continue

            if courses and item_course_set and not (courses & item_course_set):
                continue

            if q_courses and (not item_course_set or not (q_courses & item_course_set)):
                continue

            # Reject name-only or conflicting roll records; never search json.dumps.
            if item.get("match") == "conflict":
                identity_mismatch_seen = True
                continue
            item_roll = str(item.get("matched_roll") or "").strip()
            if not item_roll or item_roll != roll:
                continue

            item_subject = str(item.get("subject") or "")
            item_exam = str(item.get("exam") or _norm_exam_token(item_subject)).lower()
            item_term = str(item.get("term") or _norm_term_token(item_subject)).lower()
            item_date = str(item.get("day") or ((item.get("details") or {}).get("dates") or [""])[0] or "").strip()
            if q_exam and item_exam and item_exam != q_exam:
                continue
            if q_exam and not item_exam:
                continue
            if q_term and item_term and item_term != q_term:
                continue
            if q_term and not item_term:
                continue
            if q_dates and (not item_date or item_date not in q_dates):
                continue

            course_label = ", ".join(sorted(q_courses & item_course_set) if q_courses else sorted(item_course_set))
            try:
                rev_num = int(item.get("revision") or 0)
            except (TypeError, ValueError):
                rev_num = 0
            rec_ts = str(item.get("received") or "")

            found_ev = False
            for ev in item.get("evidence") or []:
                if len(ev) >= 4 and isinstance(ev[3], dict):
                    fields = ev[3]
                    ev_roll = str(fields.get("roll") or "").strip()
                    if ev_roll and ev_roll != roll:
                        identity_mismatch_seen = True
                        continue
                    if name and fields.get("name") and _names_conflict(name, fields.get("name")):
                        identity_mismatch_seen = True
                        continue
                    if ev[0] != "roll":
                        continue
                    room = str(fields.get("room") or "").strip()
                    seat = str(fields.get("seat") or "").strip()
                    if room or seat:
                        candidates.append({
                            "course": course_label,
                            "exam": item_exam,
                            "term": item_term,
                            "date": item_date,
                            "room": room,
                            "seat": seat,
                            "source": str(ev[1] or ""),
                            "where": str(ev[2] or ""),
                            "revision": rev_num,
                            "received": rec_ts,
                        })
                        found_ev = True

            if not found_ev and item.get("match") == "roll":
                det = item.get("details") or {}
                r0 = re.sub(r"^(?:Room|Hall|Lab|Classroom|Venue|Block)\s*(?:No\.?|:)?\s*", "", (det.get("rooms") or [""])[0], flags=re.I).strip()
                s0 = re.sub(r"^(?:Seat|Desk|Bench|Row)\s*(?:No\.?|:)?\s*", "", (det.get("seats") or [""])[0], flags=re.I).strip()
                if r0 or s0:
                    candidates.append({
                        "course": course_label,
                        "exam": item_exam,
                        "term": item_term,
                        "date": item_date,
                        "room": r0,
                        "seat": s0,
                        "source": str((item.get("docs") or ["mail"])[0]),
                        "where": "mail body",
                        "revision": rev_num,
                        "received": rec_ts,
                    })

    if not candidates:
        if identity_mismatch_seen:
            return {
                "found": False,
                "status": "IDENTITY_CONFLICT",
                "message": "Record conflict detected; refusing unverified seat allocation.",
            }
        return {"found": False, "status": "NOT_FOUND", "message": "I did not find it"}

    # Retain only latest revision per (course, exam, date) when higher revision or newer timestamp supersedes older ones.
    latest_by_slot = {}
    for c in candidates:
        slot = (c["course"], c["exam"], c["term"], c["date"])
        cur_best = latest_by_slot.get(slot)
        rank = (c["revision"], c["received"])
        if cur_best is None or rank > (cur_best[0]["revision"], cur_best[0]["received"]):
            latest_by_slot[slot] = [c]
        elif rank == (cur_best[0]["revision"], cur_best[0]["received"]):
            cur_best.append(c)

    filtered = []
    for slot, group in latest_by_slot.items():
        allocs = {(g["room"], g["seat"]) for g in group}
        if len(allocs) > 1:
            return {
                "found": False,
                "status": "ALLOCATION_CONFLICT",
                "message": f"Conflicting seat/room notices found for {slot[0] or 'your course'}. Check the original documents.",
            }
        group.sort(key=lambda x: (x["course"], x["term"], x["exam"], x["date"], x["room"], x["seat"], x["source"], x["where"]))
        filtered.append(group[0])

    # Sort deterministically so swapped/shuffled input row order never changes output.
    filtered.sort(key=lambda x: (x["course"], x["term"], x["exam"], x["date"], x["room"], x["seat"], x["source"], x["where"]))

    distinct_sigs = {(c["course"], c["exam"], c["term"], c["room"], c["seat"]) for c in filtered}
    if len(distinct_sigs) > 1:
        safe_choices = []
        seen_lbl = set()
        for c in filtered:
            parts = [p for p in (c["course"], c["term"], c["exam"], c["date"]) if p]
            lbl = " · ".join(parts) or "Notice"
            if lbl not in seen_lbl:
                seen_lbl.add(lbl)
                safe_choices.append(lbl)
        return {
            "found": False,
            "status": "AMBIGUOUS",
            "choices": safe_choices,
            "message": "Multiple matching allocations found: " + "; ".join(safe_choices) + ". Which course or exam should I check?",
        }

    chosen = filtered[0]
    room, seat = chosen["room"], chosen["seat"]
    if room and seat:
        msg = f"I found your roll number: Room {room}, Seat {seat}"
    elif room:
        msg = f"I found your roll number: Room {room}"
    elif seat:
        msg = f"I found your roll number: Seat {seat}"
    else:
        return {"found": False, "status": "NOT_FOUND", "message": "I did not find it"}

    meta_parts = [p for p in (chosen["course"], chosen["term"], chosen["exam"], chosen["date"], chosen["source"], chosen["where"]) if p]
    return {
        "found": True,
        "status": "FOUND",
        "message": f"{msg} ({', '.join(meta_parts)})",
        "room": room,
        "seat": seat,
        "course": chosen["course"],
        "exam": chosen["exam"],
        "term": chosen["term"],
        "date": chosen["date"],
        "source": chosen["source"],
        "location": chosen["where"],
    }


def build_plan_proposal(item):
    """Build one concise Unconfirmed plan/follow-up summary from a mail item and ask before saving."""
    det = item.get("details") or {}
    parts = [f"{item.get('course') or 'Academic'} {item.get('kind') or 'notice'}"]
    if item.get("subject"):
        parts.append(str(item["subject"])[:80])
    when = " ".join(filter(None, [item.get("day") or (det.get("dates") or [""])[0], item.get("clock") or (det.get("times") or [""])[0]])).strip()
    if when:
        parts.append(f"When: {when}")
    if det.get("rooms"):
        parts.append(f"Where: {det['rooms'][0]}")
    if det.get("deadlines"):
        parts.append(f"Deadline: {det['deadlines'][0][:70]}")
    if det.get("amounts"):
        parts.append(f"Amount: {det['amounts'][0]}")
    if det.get("instructions"):
        parts.append(f"Note: {det['instructions'][0][:70]}")
    summary_text = " · ".join(parts)
    return {
        "proposal_id": f"prop_{digest(str(item.get('mid', '')) + summary_text)[:10]}",
        "source_mid": item.get("mid", ""),
        "title": f"{item.get('course') or ''} {item.get('kind') or 'Follow-up'}".strip(),
        "when": when,
        "summary": summary_text,
        "ask": "Should I create this plan/follow-up?",
        "confirmed": False,
        "status": "Unconfirmed",
        "verified_readback": False,
    }


def _parse_proposal_deadline(proposal: dict) -> Optional[Any]:
    from datetime import datetime, timedelta
    raw_when = str(proposal.get("deadline") or proposal.get("when") or "").strip()
    if raw_when:
        m_dt = re.search(r"(\d{4}-\d{2}-\d{2})[T\s]+(\d{1,2}:\d{2}(?::\d{2})?)", raw_when)
        if m_dt:
            hhmm = m_dt.group(2)
            if len(hhmm) == 5:
                hhmm = hhmm + ":00"
            try:
                return datetime.fromisoformat(f"{m_dt.group(1)}T{hhmm}")
            except ValueError:
                pass
        try:
            from core.reminder_parser import parse_reminder_query
            parsed = parse_reminder_query(raw_when)
            return datetime.fromisoformat(f"{parsed['date']}T{parsed['time']}")
        except Exception:
            pass
        m_d = re.search(r"(\d{4}-\d{2}-\d{2})", raw_when)
        if m_d:
            try:
                return datetime.fromisoformat(f"{m_d.group(1)}T09:00:00")
            except ValueError:
                pass
    return datetime.now().replace(second=0, microsecond=0) + timedelta(hours=1)


def confirm_plan_proposal(proposal, *, confirmed=False):
    """Create a follow-up plan and single-firing local reminder ONLY after explicit confirmation, verified by read-back."""
    if confirmed is not True:
        return {**proposal, "confirmed": False, "status": "Unconfirmed", "verified_readback": False}
    plan_file = profile_root() / "planning" / "followups.json"
    plan_file.parent.mkdir(parents=True, exist_ok=True)
    current = safe_read_json(plan_file, default={"schema_version": 1, "items": []}, required_fields=("items",))
    items = list(current.get("items") or [])
    entry = {
        "proposal_id": proposal["proposal_id"],
        "source_mid": proposal.get("source_mid", ""),
        "title": proposal.get("title", ""),
        "when": proposal.get("when", ""),
        "summary": proposal.get("summary", ""),
        "status": "Confirmed",
        "confirmed": True,
        "created_at": time.time(),
    }
    if not any(it.get("proposal_id") == entry["proposal_id"] for it in items):
        items.append(entry)
    payload = {"schema_version": 1, "items": items}
    if not atomic_write_json(plan_file, payload, create_backup=True):
        return {**proposal, "confirmed": False, "status": "Unconfirmed", "verified_readback": False}
    readback = safe_read_json(plan_file, default={"items": []})
    followup_ok = any(it.get("proposal_id") == entry["proposal_id"] and it.get("status") == "Confirmed" for it in (readback.get("items") or []))

    reminder_id = f"rem_{entry['proposal_id']}"
    reminders_verified = False
    reminder_deadline = None
    target_dt = _parse_proposal_deadline(proposal)
    if target_dt is not None:
        from pathlib import Path
        from core.reminder_scheduler import get_reminder_scheduler
        sched = get_reminder_scheduler()
        sched._ensure_active_profile_store()
        existing = sched._reminders.get(reminder_id)
        if existing is None:
            item = sched.schedule_reminder(
                message=entry["title"] or entry["summary"][:80] or "Academic follow-up",
                target_dt=target_dt,
                recurrence="none",
                reminder_id=reminder_id,
            )
            reminder_deadline = item.scheduled_time
        else:
            reminder_deadline = existing.scheduled_time
        rem_file = getattr(sched, "_reminders_path", None)
        if rem_file and Path(rem_file).exists():
            rem_data = safe_read_json(Path(rem_file), default={"reminders": []})
            rows = rem_data.get("reminders", []) if isinstance(rem_data, dict) else []
            matched_rows = [r for r in rows if isinstance(r, dict) and r.get("reminder_id") == reminder_id and r.get("recurrence") == "none"]
            reminders_verified = len(matched_rows) == 1

    ok = bool(followup_ok and reminders_verified)
    return {
        **entry,
        "reminder_id": reminder_id,
        "reminder_deadline": reminder_deadline,
        "reminder_single_firing": True,
        "reminders_verified": reminders_verified,
        "status": "Confirmed" if ok else "Unconfirmed",
        "confirmed": ok,
        "verified_readback": ok,
    }

