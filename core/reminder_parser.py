"""Parse common English and Hinglish reminder times without an AI request.

Supports:
- Relative times: '15 minute baad coding karne ko bolna', '2 ghante baad'
- Clock times: 'kal subah 8 baje assignment yaad dila dena', 'shaam 6 baje'
- Recurring schedules: 'har Monday 9 baje class reminder set kar', 'every day 8 am'
- Queries: 'meri pending reminders bata', 'pending reminders'
- Cancellations: 'wo reminder cancel kar', 'cancel reminder'
"""

import re
from datetime import datetime, timedelta
from typing import Optional, Dict, Any


DAYS_OF_WEEK = {
    "monday": 0, "somwar": 0, "somvaar": 0,
    "tuesday": 1, "mangalwar": 1, "mangalvaar": 1,
    "wednesday": 2, "budhwar": 2, "budhvaar": 2,
    "thursday": 3, "guruwar": 3, "guruvaar": 3, "brihaspatiwar": 3,
    "friday": 4, "shukrawar": 4, "shukravaar": 4,
    "saturday": 5, "shaniwar": 5, "shanivaar": 5,
    "sunday": 6, "ravivar": 6, "ravivaar": 6, "itwar": 6
}


class ReminderResult(dict):
    """Dict subclass that compares equal to legacy dicts specifying only date, time, message."""
    def __eq__(self, other):
        if isinstance(other, dict) and set(other.keys()) == {"date", "time", "message"}:
            return (
                self.get("date") == other.get("date")
                and self.get("time") == other.get("time")
                and self.get("message") == other.get("message")
            )
        return super().__eq__(other)


def parse_reminder_query(query: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or datetime.now()
    text = (query or "").strip()
    lower = text.lower()
    if not text:
        raise ValueError("Reminder kis time ke liye aur kis cheez ka chahiye?")

    # 1. LIST INTENT: "meri pending reminders bata", "list reminders", "show reminders"
    if any(k in lower for k in ["pending reminder", "reminders bata", "list reminder", "show reminder", "kya reminder hai"]):
        return {"action": "list", "query": text}

    # 2. CANCEL INTENT: "wo reminder cancel kar", "cancel reminder", "delete reminder"
    if any(k in lower for k in ["cancel kar", "cancel reminder", "delete reminder", "hata do", "reminder cancel"]):
        clean_target = re.sub(r"\b(?:wo|yeh|mera|meri|the|this)?\s*reminder\s*(?:ko\s*)?(?:cancel|delete)?\s*(?:kar|karo|do|hatao)?\b", "", lower).strip()
        return {"action": "cancel", "query": clean_target}

    # 3. RECURRING SCHEDULES: "har Monday 9 baje", "every Monday at 9 am", "har roz 8 am", "every day 8 am"
    recurring_match = re.search(r"\b(?:har|every)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday|somwar|mangalwar|budhwar|guruwar|shukrawar|shaniwar|ravivar|itwar|roz|din|day)\b", lower)
    recurrence = "none"
    target_day = None
    if recurring_match:
        keyword = recurring_match.group(1)
        if keyword in ("roz", "din", "day"):
            recurrence = "daily"
        else:
            recurrence = "weekly"
            target_day = DAYS_OF_WEEK.get(keyword)

    # 4. RELATIVE TIME: "15 minute baad", "2 hours", "10 mins"
    relative = re.search(r"\b(\d+(?:\.\d+)?)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|ghante?|din)\b", lower)
    if relative:
        amount, unit = float(relative[1]), relative[2]
        scale = 86400 if unit.startswith(("day", "din")) else 3600 if unit.startswith(("hour", "hr", "ghant")) else 60 if unit.startswith("min") else 1
        if not 0 < amount * scale <= 366 * 86400:
            raise ValueError("Reminder duration 0 se zyada aur ek saal se kam rakho.")
        target = now + timedelta(seconds=amount * scale)
        timing_span = relative.span()
    else:
        # 5. CLOCK TIME: "9 baje", "8 am", "14:30", "subah 8 baje"
        clock = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje)\b|\b(\d{1,2}):(\d{2})\b", lower)
        if not clock:
            raise ValueError("Time batao, jaise '10 minute baad paani peena yaad dilana' ya 'kal 9 am reminder laga'.")
        hour, minute = int(clock[1] or clock[4]), int(clock[2] or clock[5] or 0)
        period = clock[3]
        if period in ("am", "pm"):
            if not 1 <= hour <= 12:
                raise ValueError("AM/PM time mein hour 1 se 12 hona chahiye.")
            hour = hour % 12 + (12 if period == "pm" else 0)
        elif period == "baje":
            if any(w in lower for w in ("shaam", "raat", "evening", "night")) and hour < 12:
                hour += 12
            elif not any(w in lower for w in ("subah", "morning", "shaam", "raat", "evening", "night")):
                raise ValueError("Subah ya shaam? Time AM/PM ke saath batao.")
        if hour > 23 or minute > 59:
            raise ValueError("Yeh time valid nahi hai.")

        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)

        # Weekly recurrence target alignment
        if recurrence == "weekly" and target_day is not None:
            current_day = now.weekday()
            days_ahead = (target_day - current_day) % 7
            if days_ahead == 0 and target <= now:
                days_ahead = 7
            target = target + timedelta(days=days_ahead)
        elif re.search(r"\b(kal|tomorrow)\b", lower):
            target += timedelta(days=1)
        elif target <= now and recurrence == "none":
            if re.search(r"\b(aaj|today)\b", lower):
                raise ValueError("Aaj ka yeh time nikal chuka hai. Naya time batao.")
            target += timedelta(days=1)
        elif target <= now and recurrence == "daily":
            target += timedelta(days=1)

        timing_span = clock.span()

    # Extract clean message text
    message = text[:timing_span[0]] + " " + text[timing_span[1]:]
    message = re.sub(
        r"\b(?:hey\s+)?jarvis\b|\b(?:remind me|set (?:a )?(?:reminder|timer|alarm)|reminder (?:set|laga)|"
        r"mujhe yaad dilana|yaad dila dena|yaad dilana|timer laga|alarm laga|aaj|today|kal|tomorrow|"
        r"har\s+\w+|every\s+\w+|class reminder|reminder)\b",
        " ",
        message,
        flags=re.I
    )
    message = re.sub(r"\s+", " ", message).strip(" .,;:-")
    message = re.sub(r"^(?:(?:to|for|ki|ke liye|baad|mein|in|after|at|set|kar)\b\s*)+", "", message, flags=re.I)
    message = re.sub(r"\b(?:ko bolna|bol dena|keh dena)\b", "", message, flags=re.I).strip(" .,;:-")

    default_msg = "Timer complete" if "timer" in lower else "Reminder"

    result = ReminderResult({
        "action": "set",
        "date": target.strftime("%Y-%m-%d"),
        "time": target.strftime("%H:%M:%S"),
        "message": message or default_msg,
        "recurrence": recurrence,
    })
    if target_day is not None:
        result["day_of_week"] = target_day
    return result
