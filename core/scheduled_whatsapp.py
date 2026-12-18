"""Profile-scoped, approved WhatsApp Desktop actions. No automatic resend."""
import contextlib
import datetime as dt
import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid

from core.user_storage import profile_root

IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "Asia/Kolkata")
WEEK = 7 * 86400
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
log = logging.getLogger(__name__)


def exact_number(name):
    from actions.whatsapp_number_navigation import international_number
    if number := international_number(name):
        return number
    from actions import contact_directory as directory
    with directory.LOCK:
        people = directory._read(directory._contact_path(directory.DIRECTORY)).get("contacts", [])
    matches = [p for p in people if p["name"].strip().casefold() == name.strip().casefold()]
    if len(matches) != 1 or len(matches[0].get("phones") or []) != 1:
        return None
    return international_number(matches[0]["phones"][0])


def parse(text, now):
    days = "|".join(DAYS)
    english = re.fullmatch(
        rf"(?:(?:jarvis)[ ,]+)?(?:schedule |send )?(?:a )?(?:whatsapp |message )+(?:to )?(.+?) (tomorrow|(?:every )?(?:{days})) (?:at )?(\d{{1,2}}(?::\d{{2}})?\s*(?:am|pm)?)\s*(?:: |saying |with text )(.+)",
        text.strip(), re.I | re.S)
    if english:
        name, day, when, message = english.groups()
        text = f"{name} ko {day} {when} message bhejna ki {message}"
    recurring = re.fullmatch(rf"(har|every) ({days}) (\d{{1,2}}(?::\d{{2}})?\s*(?:am|pm)?) (?:baje )?(.+?) ko (.+)",text.strip(),re.I|re.S)
    if recurring:
        how,day,when,who,body = recurring.groups()
        text = f"{who} ko {how} {day} {when} {body}"
    pattern = (
        r"(?:(?:jarvis|जार्विस)[ ,]+)?(?:(?:whatsapp|व्हाट्सएप)(?: pe| par)?\s+)?"
        r"(?P<who>.+?)\s+(?:ko|को)\s+(?:(?:whatsapp|व्हाट्सएप)(?: pe| par)?\s+)?"
        rf"(?P<repeat>har |every |हर )?(?P<day>kal|tomorrow|कल|{days})\s+"
        r"(?P<part>subah|shaam|सुबह|शाम)?\s*(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*"
        r"(?P<mer>am|pm)?\s*(?:baje|बजे)?\s*(?:pe |par )?(?P<body>.+)"
    )
    match = re.fullmatch(pattern, text.strip(), re.I | re.S)
    if not match:
        return None
    a = match.groupdict()
    body = a["body"].strip()
    prefix = re.match(r"(?:(?:message|मैसेज)\s+)?(?:bhej(?:na|o| dena)?|भेज(?:ना|ो| देना)?)\s+(?:ki |कि )?", body, re.I)
    suffix = re.search(r"\s+(?:bhej(?:na|o| dena)?|भेज(?:ना|ो| देना)?)$", body, re.I)
    if not prefix and not suffix:
        return None
    body = body[prefix.end():] if prefix else body[:suffix.start()]
    day = a["day"].lower()
    weekly = bool(a["repeat"])
    mer = (a["mer"] or "").lower()
    part = (a["part"] or "").lower()
    hour = int(a["h"])
    if part:
        implied = "am" if part in ("subah", "सुबह") else "pm"
        if mer and mer != implied:
            raise ValueError("Conflicting time")
        mer = implied
    if mer:
        if not 1 <= hour <= 12:
            raise ValueError("Invalid hour")
        hour = hour % 12 + 12 * (mer == "pm")
    elif 1 <= hour <= 12 and not a["m"]:
        raise ValueError("AM or PM required")
    if weekly and day not in DAYS:
        raise ValueError("Weekday required")
    offset = (DAYS.index(day) - now.weekday()) % 7 if day in DAYS else 1
    when = (now + dt.timedelta(days=offset)).replace(hour=hour, minute=int(a["m"] or 0), second=0, microsecond=0)
    if when <= now:
        when += dt.timedelta(days=7)
    return a["who"].strip(), body, int(when.timestamp()), weekly


def schedule_command(text, source):
    if not re.search(r"bhej|भेज|send|schedule|whatsapp", text, re.I):
        return None
    if re.search(r"\b(?:list|show|view|check|cancel|delete|remove|edit|modify|update)\b.*\b(?:schedule|scheduled|pending)\b", text, re.I):
        return None
    def reply(status, message):
        return dict(source=source, status=status, action="scheduled_whatsapp",
                    success=status == "DRAFT", message=message)
    try:
        if len(text)>5000:
            return reply("SCHEDULE_DETAILS_REQUIRED","Message too long. Nothing sent.")
        data = parse(text, dt.datetime.now(IST))
        if data:
            name, body, due, weekly = data
            phone = exact_number(name)
            if not phone:
                return reply("CONTACT_REQUIRED", "Unique international number chahiye. Tasks > Scheduled Actions mein exact number select karo. Nothing sent.")
            store = ScheduledActions()
            store.save(phone, body, due, weekly, False)
            return reply("DRAFT", "WhatsApp draft ready. Tasks > Scheduled Actions mein number, text aur IST time check karke approve karo. Nothing sent.")
    except ValueError:
        return reply("TIME_REQUIRED", "Exact time with AM/PM and weekday choose karo in Tasks > Scheduled Actions. Nothing sent.")
    except Exception as exc:
        log.warning("Schedule preparation failed (%s)", type(exc).__name__)
        return reply("SCHEDULE_UNAVAILABLE", "Schedule unavailable. Nothing sent.")
    # Unsupported timed requests must not fall through to immediate messaging.
    if (re.search(r"whatsapp|व्हाट्सएप|\bko\b|को", text, re.I)
            and re.search(r"\b(?:schedule|scheduled|tomorrow|kal|har|every|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|कल |हर |\d\s*(?:baje|बजे|[ap]m\b)|\bin \d+ minutes?\b", text, re.I)
            and not re.search(r"remind me|mujhe .*remind", text, re.I)):
        return reply("SCHEDULE_DETAILS_REQUIRED", "Timed message detected. Use Tasks > Scheduled Actions to confirm the exact details. Nothing sent.")
    return None


def interactive():
    import ctypes
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.OpenInputDesktop.restype = ctypes.c_void_p
    desk = user.OpenInputDesktop(0, False, 0x101)
    if not desk:
        return False
    try:
        # Inspect the active input desktop without trying to switch desktops.
        buf = ctypes.create_unicode_buffer(256)
        size = ctypes.c_ulong()
        return bool(user.GetUserObjectInformationW(ctypes.c_void_p(desk), 2, buf,
                    ctypes.sizeof(buf), ctypes.byref(size))) and buf.value.casefold()=="default"
    finally:
        user.CloseDesktop(ctypes.c_void_p(desk))


def dispatch(row):
    from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
    from core.operator_actions import allowed
    if not allowed("whatsapp_send_message") or not allowed("scheduled_whatsapp"):
        return "NEEDS_ATTENTION", "PERMISSION_DENIED"
    if not interactive():
        return "NEEDS_ATTENTION", "SESSION_UNAVAILABLE"
    result = windows_whatsapp_desktop_executor.execute_send_message(
        row["number"], row["text"], command_id=row["id"], force_send=True)
    code = result.get("status", "")
    if result.get("duplicate_prevented"):
        return "NEEDS_ATTENTION", "DUPLICATE_PREVENTED"
    if result.get("verified") is True and result.get("success") is True and code == "SENT_UI_VERIFIED":
        delivery = result.get("delivery_status")
        return "SENT_VERIFIED", delivery if delivery in ("DELIVERED", "READ") else "SENT"
    if code in ("LOGIN_REQUIRED", "DENIED", "WHATSAPP_BUSY", "CONTACT_INFO_REQUIRED", "DESKTOP_UNAVAILABLE", "SEARCH_UNAVAILABLE",
                "DRAFT_UNVERIFIED", "COMPOSER_NOT_EMPTY", "AUTHORIZATION_REQUIRED", "RECIPIENT_UNVERIFIED",
                "EXISTING_DRAFT", "COMPOSER_NOT_FOUND", "RECIPIENT_NOT_RESOLVED", "AMBIGUOUS_RECIPIENT",
                "AMBIGUOUS_CONTACT", "SEND_ERROR", "CANCELLED"):
        return "FAILED", code
    if code == "SUBMITTED_UI_VERIFIED" and result.get("verified") is True and result.get("success") is True:
        return "SENT_UNCONFIRMED", "SUBMITTED"
    return "NEEDS_ATTENTION", "OUTCOME_UNKNOWN"


class ScheduledActions:
    def __init__(self, root=None):
        self.root = root or profile_root()
        self.path = self.root / "workflow-runtime" / "scheduled-whatsapp.sqlite3"

    @contextlib.contextmanager
    def db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,due INTEGER,state TEXT,payload BLOB)")
            db.execute("CREATE INDEX IF NOT EXISTS jobs_due ON jobs(state,due)")
            db.execute("CREATE TABLE IF NOT EXISTS policy(id INTEGER PRIMARY KEY,paused INTEGER,grace INTEGER)")
            db.execute("INSERT OR IGNORE INTO policy VALUES(1,0,60)")
            yield db

    def put(self, db, row):
        import win32crypt
        blob = win32crypt.CryptProtectData(json.dumps(row).encode(), "JARVIS schedule",
                                           str(self.root).encode(), None, None, 1)
        db.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?,?)",
                   (row["id"], row["due"], row["state"], blob))

    def unpack(self, raw):
        import win32crypt
        if raw is None:
            raise ValueError("Schedule changed. Refresh first.")
        key, due, state, blob = raw
        row = json.loads(win32crypt.CryptUnprotectData(blob, str(self.root).encode(), None, None, 1)[1])
        if (key, due, state) != (row["id"], row["due"], row["state"]):
            raise ValueError("Schedule integrity check failed.")
        return row

    def rows(self):
        with self.db() as db:
            return [self.unpack(r) for r in db.execute(
                "SELECT * FROM jobs ORDER BY state IN ('DRAFT','SCHEDULED','DISPATCHING') DESC,due DESC")]

    def list(self):
        """Compatibility alias for callers expecting ScheduledActions.list()."""
        return self.rows()

    def policy(self, setting=None):
        with self.db() as db:
            if setting is not None:
                paused, grace = setting
                if grace not in (60, 300, 900):
                    raise ValueError("Invalid missed-task policy")
                db.execute("UPDATE policy SET paused=?, grace=? WHERE id=1", (bool(paused), grace))
            return db.execute("SELECT paused,grace FROM policy WHERE id=1").fetchone()

    def cancel(self, key, db=None):
        if db is None:
            with self.db() as conn:
                return self.cancel(key, conn)
        row = self.unpack(db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone())
        if row["state"] not in ("SCHEDULED", "DRAFT"):
            raise ValueError("Already claimed or finished. Refresh to see the receipt.")
        self.put(db, dict(row, state="CANCELLED"))

    def save(self, number, text, due, weekly, approved, replace=None):
        from actions.whatsapp_number_navigation import international_number
        number = international_number(number)
        if not number or not text.strip() or len(text)>4096 or "\0" in text or due <= time.time():
            raise ValueError("Enter a full +country number, a message (1–4096 characters) and a future time.")
        row = dict(id=uuid.uuid4().hex, number=number, text=text, due=int(due),
                   weekly=bool(weekly), state="SCHEDULED" if approved else "DRAFT", reason="")
        with self.db() as db:
            if replace:
                self.cancel(replace, db)
            for raw in db.execute("SELECT * FROM jobs WHERE state IN ('DRAFT','SCHEDULED','DISPATCHING')"):
                old = self.unpack(raw)
                if number == old["number"] and text == old["text"] and (
                        abs(due-old["due"]) < 60 or ((weekly or old["weekly"]) and (due-old["due"]) % WEEK == 0)):
                    raise ValueError("Matching action already exists. Review it in Scheduled Actions.")
            self.put(db, row)
        return row["id"]

    def tick(self):
        if not self.path.exists():
            return
        # Serialize the full desktop interaction across processes. A crash releases
        # this lock but leaves a durable claim that the next owner quarantines.
        import msvcrt
        with self.path.with_suffix(".lock").open("a+b") as guard:
            try:
                msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return
            now = time.time()
            # Read-only fast path when the queue is idle; tolerate 0-byte/uninitialized DB files.
            try:
                with contextlib.closing(sqlite3.connect(self.path, timeout=1)) as conn:
                    if not conn.execute("SELECT 1 FROM jobs WHERE state='DISPATCHING' OR (state='SCHEDULED' AND due<=?) LIMIT 1", (now,)).fetchone():
                        return
            except sqlite3.OperationalError:
                pass
            with self.db() as db:
                for raw in db.execute("SELECT * FROM jobs WHERE state='DISPATCHING'").fetchall():
                    self.put(db, dict(self.unpack(raw), state="NEEDS_ATTENTION", reason="INTERRUPTED"))
                paused, grace = db.execute("SELECT paused,grace FROM policy WHERE id=1").fetchone()
                if paused:
                    return
                raw = db.execute("SELECT * FROM jobs WHERE state='SCHEDULED' AND due<=? ORDER BY due LIMIT 1", (now,)).fetchone()
                if not raw:
                    return
                row = self.unpack(raw)
                self.put(db, dict(row, state="DISPATCHING"))
            if time.time() - row["due"] > grace:
                state, reason = "MISSED", "WINDOW_EXPIRED"
            else:
                try:
                    state, reason = dispatch(row)
                except Exception as exc:
                    log.warning("Desktop outcome unknown (%s)", type(exc).__name__)
                    state, reason = "NEEDS_ATTENTION", "OUTCOME_UNKNOWN"
            with self.db() as db:
                self.put(db, dict(row, state=state, reason=reason, finished=int(time.time())))
                if row["weekly"] and (state in ("SENT_VERIFIED", "MISSED") or reason == "SUBMITTED"):
                    due = row["due"] + max(1, int((now-row["due"])//WEEK)+1)*WEEK
                    self.put(db, dict(row, id=uuid.uuid4().hex, due=due))


_worker = threading.Lock()


def poll():
    if not ScheduledActions().path.exists() or not _worker.acquire(False):
        return
    def run():
        try:
            ScheduledActions().tick()
        except Exception as exc:
            log.warning("Scheduled actions unavailable (%s)", type(exc).__name__)
        finally:
            _worker.release()
    threading.Thread(target=run, name="ScheduledWhatsApp", daemon=True).start()

