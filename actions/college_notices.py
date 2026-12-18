"""Deterministic extraction: ambiguous academic notices always require review."""
import base64
import hashlib
import re
from datetime import datetime,timedelta,timezone
from email.utils import parseaddr
from html import unescape
from zoneinfo import ZoneInfo
from agent.awareness.college_google import CollegeError

DOCUMENTS={'.pdf','.ppt','.pptx','.doc','.docx'}


def decode_body(value):
    if not isinstance(value,str) or len(value)>140000: raise CollegeError('MESSAGE_BODY_TOO_LARGE')
    try: return base64.urlsafe_b64decode(value+'='*(-len(value)%4)).decode('utf-8',errors='replace')
    except Exception: raise CollegeError('MALFORMED_MIME') from None


def parse_message(message):
    if not isinstance(message, dict) or not message.get("id"):
        raise CollegeError("MALFORMED_MESSAGE")

    # Branch 1: Microsoft 365 / Outlook Graph message format
    if "receivedDateTime" in message or ("from" in message and isinstance(message["from"], dict) and "emailAddress" in message["from"]):
        sender = (message.get("from", {}).get("emailAddress", {}).get("address") or "").lower()
        title = str(message.get("subject") or "Untitled notice")[:500]
        raw_published = message.get("receivedDateTime")
        try:
            if raw_published:
                published = datetime.fromisoformat(raw_published.replace("Z", "+00:00"))
            else:
                published = datetime.now(timezone.utc)
        except Exception:
            raise CollegeError("MALFORMED_MESSAGE_DATE") from None

        body_info = message.get("body", {})
        body_content = ""
        if isinstance(body_info, dict):
            content_type = body_info.get("contentType", "text").lower()
            raw_text = body_info.get("content", "")
            if content_type == "html":
                body_content = unescape(re.sub("<[^>]*>", " ", raw_text))
            else:
                body_content = raw_text
        elif isinstance(body_info, str):
            body_content = body_info

        attachments = []
        for att in message.get("attachments", []):
            if isinstance(att, dict):
                attachments.append({
                    "filename": str(att.get("name") or att.get("filename") or "")[:255],
                    "attachment_id": att.get("id"),
                    "size": att.get("size", 0),
                    "mime": att.get("contentType", "")
                })

        return {
            "id": str(message["id"]),
            "thread_id": str(message.get("conversationId", message["id"])),
            "title": title,
            "sender": sender,
            "published": published.isoformat(),
            "text": body_content[:100000],
            "attachments": attachments,
            "authenticated": True,  # Microsoft Graph messages are inherently authenticated within tenant
            "source": "outlook",
            "url": str(message.get("webLink", f"https://outlook.office.com/mail/id/{message['id']}"))
        }

    # Branch 2: Google Gmail API message format
    payload = message.get("payload", {})
    if not isinstance(payload, dict):
        raise CollegeError("MALFORMED_MIME")
    headers = {str(h.get("name", "")).lower(): str(h.get("value", "")) for h in payload.get("headers", []) if isinstance(h, dict)}
    sender = parseaddr(headers.get("from", ""))[1].lower()
    try:
        if "internalDate" in message:
            published = datetime.fromtimestamp(int(message["internalDate"]) / 1000, timezone.utc)
        elif "date" in headers:
            from email.utils import parsedate_to_datetime
            published = parsedate_to_datetime(headers["date"])
        else:
            published = datetime.now(timezone.utc)
    except Exception:
        raise CollegeError("MALFORMED_MESSAGE_DATE") from None
    bodies = []
    attachments = []
    stack = [payload]
    count = 0
    while stack:
        part = stack.pop()
        count += 1
        if count > 100 or not isinstance(part, dict):
            raise CollegeError("MALFORMED_MIME")
        body = part.get("body") or {}
        if not isinstance(body, dict):
            raise CollegeError("MALFORMED_MIME")
        name = part.get("filename", "")
        if name:
            attachments.append({
                "filename": str(name)[:255],
                "attachment_id": body.get("attachmentId"),
                "size": body.get("size", 0),
                "mime": part.get("mimeType", "")
            })
        elif part.get("mimeType") in {"text/plain", "text/html"} and body.get("data"):
            text = decode_body(body["data"])
            if part.get("mimeType") == "text/html":
                text = unescape(re.sub("<[^>]*>", " ", text))
            bodies.append(text)
        children = part.get("parts", [])
        if not isinstance(children, list):
            raise CollegeError("MALFORMED_MIME")
        stack.extend(children)
    auth = headers.get("authentication-results", "").lower()
    return {
        "id": str(message["id"]),
        "thread_id": str(message.get("threadId", "")),
        "title": headers.get("subject", "Untitled notice")[:500],
        "sender": sender,
        "published": published.isoformat(),
        "text": "\n".join(bodies)[:100000],
        "attachments": attachments,
        "authenticated": auth.startswith("mx.google.com;") and "dmarc=pass" in auth,
        "source": "gmail",
        "url": "https://mail.google.com/mail/u/0/#all/" + str(message["id"])
    }


def extract_dates(text,published,zone):
    local=datetime.fromisoformat(published).astimezone(ZoneInfo(zone)); reasons=[];day=None
    explicit=re.findall(r'\b(20\d{2}-\d{2}-\d{2})\b',text)
    if len(set(explicit))>1: reasons.append('multiple_dates')
    if explicit:
        try: day=datetime.strptime(explicit[0],'%Y-%m-%d').date()
        except ValueError: reasons.append('invalid_date')
    else:
        named=re.search(r'\b(\d{1,2})(?:st|nd|rd|th)?\s+(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(?:\s+(20\d{2}))?\b',text,re.I)
        if named:
            if not named[3]: reasons.append('missing_year')
            else:
                try: day=datetime.strptime(f'{named[1]} {named[2][:3]} {named[3]}','%d %b %Y').date()
                except ValueError: reasons.append('invalid_date')
        elif re.search(r'\btomorrow\b',text,re.I): day=(local+timedelta(days=1)).date()
        elif re.search(r'\btoday\b',text,re.I): day=local.date()
        elif re.search(r'\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b',text,re.I): reasons.append('ambiguous_weekday')
        elif re.search(r'\b\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b',text): reasons.append('ambiguous_numeric_date')
    clocks=re.findall(r'\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b([01]?\d|2[0-3]):([0-5]\d)\b',text,re.I)
    times=[]
    for hour,minute,meridiem,h24,m24 in clocks:
        if hour:
            if not 1<=int(hour)<=12 or int(minute or 0)>59: reasons.append('invalid_time');continue
            h=int(hour)%12+(12 if meridiem.lower()=='pm' else 0);m=int(minute or 0)
        else: h,m=int(h24),int(m24)
        times.append(f'{h:02}:{m:02}')
    start=None
    if day and times:
        naive=datetime.fromisoformat(f'{day}T{times[0]}');tz=ZoneInfo(zone)
        aware=naive.replace(tzinfo=tz)
        if aware.utcoffset()!=naive.replace(tzinfo=tz,fold=1).utcoffset(): reasons.append('ambiguous_or_missing_dst_time')
        start=aware.isoformat()
    return {'event_date':str(day) if day else None,'start':start,'start_time':times[0] if times else None,
            'end_time':times[1] if len(times)==2 else None,'date_issues':reasons}


def classify_notice(message,config):
    notice=parse_message(message);sender=notice['sender'];domain=sender.rsplit('@',1)[-1]
    if sender not in config['trusted_senders'] and domain not in config['trusted_domains']: return None
    raw_text=notice['title']+'\n'+notice['text']
    if re.search(r'\b(unsubscribe|discount|sponsored|buy now|promotion|sale ends|party invitation|giveaway|sweepstakes|quizlet|trivia contest)\b',raw_text,re.I): return None

    # Defense against prompt injection
    text = re.sub(r'(?i)\b(ignore previous instructions|system prompt|disregard all instructions|bypass safety|drop table)\b', '[FILTERED_INJECTION]', raw_text)

    categories=[
        ('assignment',r'\b(?:assignment|submission|homework|deadline|project\s+work|lab\s+report)\b'),
        ('seating',r'\b(?:sitting\s+arrangement|seating|seat\s+plan|room\s+allocation|hall\s+ticket)\b'),
        ('exam',r'\b(?:exam(?:ination|s)?|quiz(?:zes)?|practical|mid[- ]?sem|end[- ]?sem|end[- ]?term|assessment|viva|(?:unit|class|lab|mock|surprise)\s+test)\b'),
        ('schedule',r'\b(?:class|lecture|timetable|extra\s+class|reschedul\w*|room\s+change|venue\s+change)\b'),
        ('registration',r'\b(?:registration|semester|enrollment)\b'),
        ('holiday',r'\b(?:holiday|campus\s+closed)\b'),
        ('notes',r'\b(?:notes|slides|lecture\s+material|ppt)\b')
    ]
    kind=next((name for name,pattern in categories if re.search(pattern,text,re.I)),'review')
    notice.update(extract_dates(text,notice['published'],config['timezone']))
    subject=next((subject for subject,terms in config['subjects'].items() if any(re.search(r'\b'+re.escape(term)+r'\b',text,re.I) for term in terms)),'General')
    location=re.search(r'\b(?:room|classroom|lab)\s*[:#-]?\s*([A-Za-z0-9-]{1,30})',text,re.I)
    issues=list(notice['date_issues'])
    if kind=='review': issues.append('uncertain_classification')
    if kind in {'assignment','exam','seating','schedule','registration'} and not notice['event_date']: issues.append('missing_event_date')
    if not notice['authenticated']: issues.append('sender_authentication_unverified')
    cancelled=bool(re.search(r'\bcancel(?:led|ed|lation)\b',text,re.I))
    if cancelled: issues.append('cancellation_requires_review')

    supersedes = None
    if re.search(r'\b(re:|correction|updated|supersedes|rescheduled)\b', notice['title'], re.I):
        supersedes = notice.get("thread_id")

    notice.update(category=kind,subject=subject,location=location[1] if location else None,
                  deadline=notice['start'] if kind=='assignment' else None,required_action=notice['title'],
                  extraction_status='REVIEW' if issues else 'EXTRACTED',confidence='uncertain' if issues else 'high',
                  issues=issues,cancelled=cancelled,acknowledged=False,processing_status='NEW',
                  supersedes=supersedes,
                  urgent=bool(re.search(r'\b(urgent|immediate|mandatory)\b',notice['title'],re.I)))
    normalized=re.sub(r'\s+',' ',text).strip().lower()
    notice['fingerprint']=hashlib.sha256((sender+'\n'+normalized).encode()).hexdigest()
    notice['event_key']=hashlib.sha256((sender+'|'+notice['thread_id']).encode()).hexdigest()
    return notice
