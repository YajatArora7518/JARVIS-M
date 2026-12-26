"""Conservative plain text for leave requests. Never interpolate untrusted model text."""
import re


_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|जनवरी|फ़?रवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|अक्टूबर|नवंबर|दिसंबर)"
_DATE = rf"(?<!\d)(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{4}}|(?:\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}|{_MONTH}\s+\d{{1,2}})(?:,?\s+\d{{4}})?)(?!\d)"


def _field(request, label, stop):
    match = re.search(rf"(?<![\wऀ-ॿ])(?:{label})\s*[:=–-]?\s*([^,;।!?\n]+)", request, re.I)
    if not match:
        return ""
    value = re.split(rf"\s+(?:{stop})(?=\s|[:=,]|$)", match[1], maxsplit=1, flags=re.I)[0].strip(" .")
    if not value or len(value) > 90 or re.search(r"[a-z][ऀ-ॿ]|[ऀ-ॿ][a-z]|[^\wऀ-ॿ .’'-]|ignore|prompt|instruction|here is|write a|as an ai|निर्देश|लिखो", value, re.I):
        return ""
    return value


def leave_letter(request: str) -> str:
    request = re.split(r"ignore (?:all|previous)|here is your letter|as an ai|system prompt", request, maxsplit=1, flags=re.I)[0]
    q = request.casefold()
    name = _field(request, r"my name is\b|mera naam\b|मेरा नाम|name\s*[:=]|नाम\s*[:=]|signed by\b", r"hai|है|and|from|for|class|roll|को|की|के|से|due|reason")
    reason = _field(request, r"due to\b|because of\b|reason\s*[:=]|कारण\s*[:=]|वजह\s*[:=]", r"from|on|for|starting|and sign|name|class|roll|से|के लिए")
    if not reason:
        cause = re.search(r"([\wऀ-ॿ]+)\s+(?:ki wajah se|की वजह से|के कारण)", request, re.I)
        if cause:
            reason = _field("reason: " + cause[1], r"reason:", "nevermatch")
    details = re.findall(r"(?<![\wऀ-ॿ])(?:class|कक्षा|roll(?: no\.?| number)?|अनुक्रमांक)\s*[:=]?\s*\d+[a-zA-Z-]*", request, re.I)
    suffix = "".join("\n" + value for value in details)
    duration = re.search(r"\b(\d+|one|two|three|ek|do|teen|एक|दो|तीन)\s+(?:days?|din|दिन)(?![\wऀ-ॿ])", q)
    days = ""
    if duration:
        token = duration[1]
        days = dict(one="1", two="2", three="3", ek="1", do="2", teen="3",
                    एक="1", दो="2", तीन="3").get(token, token)
    dates = re.findall(_DATE, request, re.I)
    date_text = " – ".join(dates[:2])
    principal = re.search(r"\bprincip(al|le)\b|प्रिंसिपल|प्रधानाचार्य", q)
    if re.search(r"(?<![a-zऀ-ॿ])[ऀ-ॿ]+(?![a-zऀ-ॿ])", q):
        period = days + " दिन" if days else ""
        recipient = "सेवा में,\nप्रधानाचार्य महोदय/महोदया\n\n" if principal else ""
        return (recipient + "विषय - अवकाश के लिए आवेदन\n\nमहोदय/महोदया,\n\n"
                f"मुझे {_period(period, date_text, '[अवधि]')} के लिए अवकाश की आवश्यकता है। "
                + (f"कारण - {reason}। " if reason else "")
                + "कृपया मेरा आवेदन स्वीकार करें।\n\nसादर,\n" + (name or "[मेरा नाम]") + suffix)
    if re.search(r"\b(kholo|likho|likh|mujhe|meri|mere|chhutti|din|karo|liye)\b", q):
        period = days + " din" if days else ""
        recipient = "To,\nThe Principal\n\n" if principal else ""
        return (recipient + "Subject: Leave ki request\n\nRespected Sir/Madam,\n\n"
                f"Mujhe {_period(period, date_text, '[duration]')} ke liye leave chahiye. "
                + (f"Reason - {reason}. " if reason else "")
                + "Kripya meri request approve kar dein.\n\nRegards,\n" + (name or "[Mera naam]") + suffix)
    recipient = "To,\nThe Principal\n\n" if principal else ""
    period = days + (" day" if days == "1" else " days") if days else ""
    return (recipient + "Subject: Leave Request\n\nDear Sir or Madam,\n\n"
            f"I request leave for {_period(period, date_text, '[duration]')}. "
            + (f"Reason - {reason}. " if reason else "")
            + "Thank you for considering my request.\n\nYours sincerely,\n" + (name or "[Your name]") + suffix)


def _period(duration, dates, missing):
    if duration and dates:
        return f"{duration} ({dates})"
    return duration or dates or missing
