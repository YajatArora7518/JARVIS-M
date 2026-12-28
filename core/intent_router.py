# core/intent_router.py
# Centralized Web-First Intent Router & Priority Classifier for JARVIS

import re
from typing import Dict, Any, Tuple, Optional
from actions.web_registry import KNOWN_WEBSITES, resolve_website_url

# Communication / Social / Web Patterns
WHATSAPP_VIDEO_CALL_PATTERNS = [
    r"\bvideo call\b.*\bwhatsapp\b",
    r"\bwhatsapp\b.*\bvideo call\b",
    r"\b[a-zA-Z0-9_\s]+ ko whatsapp (pe|par)? video call\b",
    r"\bvideo call [a-zA-Z0-9_\s]+ on whatsapp\b",
    # Hinglish: "X ko video call laga" / "X ko video call kar"
    r"\b[a-zA-Z0-9_\s]+\s+ko\s+video\s+call\s+(?:laga|lagao|kar|karo|kar\s*do)\b",
]

WHATSAPP_CALL_PATTERNS = [
    r"\bwhatsapp\b.*\b(call|voice call)\b",
    r"\bcall\b.*\bwhatsapp\b",
    r"\b[a-zA-Z0-9_\s]+ ko whatsapp (call|voice call)\b",
    r"\bwhatsapp pe [a-zA-Z0-9_\s]+ ko call\b",
    r"\b[a-zA-Z0-9_\s]+ ko call (karo|kar do|khol)\b",
    r"\bcall [a-zA-Z0-9_\s]+\b",
    # Hinglish: "X ko call laga" / "X ko call kar" / "X ko voice call laga"
    r"\b[a-zA-Z0-9_\s]+\s+ko\s+(?:voice\s+)?call\s+(?:laga|lagao|kar|karo|kar\s*do)\b",
]


WHATSAPP_OPEN_CHAT_PATTERNS = [
    r"\b(open|kholo|khol)\b.*\bwhatsapp chat\b",
    r"\b[a-zA-Z0-9_\s]+ ki whatsapp chat (kholo|khol|open karo)\b"
]

WHATSAPP_END_CALL_PATTERNS = [
    r"\b(call kaat do|call end karo|end call|hang up|call disconnect)\b"
]

WHATSAPP_REPLY_PATTERNS = [
    r"\b(reply karo|reply kar do|iska reply|message ka reply)\b",
    r"\b[a-zA-Z0-9_\s]+ ko reply (karo|bhej|bhejo)\b"
]

WHATSAPP_AUTOREPLY_PATTERNS = [
    r"\bauto reply\b", r"\bwhatsapp auto reply\b"
]

WHATSAPP_READ_PATTERNS = [
    r"\bwhatsapp\s+(?:message|msg)\s+(?:batao|bata|sunao)\b",
    r"\bcheck\s+(?:my\s+)?whatsapp\b",
    r"\bwhatsapp\b.*\b(read|unread|last message|messages|padh)\b",
    r"\b(read|unread|last message)\b.*\bwhatsapp\b",
    r"\bunread whatsapp messages\b",
    r"\bwhatsapp check karo\b",
    r"\bread (my\s+)?(latest\s+)?whatsapp message\b",
    r"\b(message|messages|msg)\s+(padh|padho|padh ke)\b",
    r"\bpadh ke (suna|bata|suno)\b"
]

WHATSAPP_SEND_PATTERNS = [
    r"\bwhatsapp\b.*\b(send|bhej|bhejo|tell|saying|say)\b",
    r"\b(send|bhej|bhejo|tell|say)\b.*\bwhatsapp\b",
    r"\b[a-zA-Z0-9_\s]+ ko whatsapp (pe|par) message\b",
    r"\b[a-zA-Z0-9_\s]+ ko (message|msg) (karo|bhej|bhejo)\b",
    r"\bmessage [a-zA-Z0-9_\s]+ on whatsapp\b",
    r"\bwhatsapp\s+[a-zA-Z0-9_\s]+\s+(and\s+)?(say|tell)\b",
    # Hinglish: "X ko Y bhej" / "X ko Y send kar" / "X ko Y bhej de"
    r"\b[a-zA-Z0-9_\s]+\s+ko\s+.+\s+(bhej|bhej\s*de|bhejo|send\s+kar|send\s+karo)\s*$",
    # Hinglish: "X ko bol Y" / "X ko bolo Y"
    r"\b[a-zA-Z0-9_\s]+\s+ko\s+(bol|bolo|bol\s*de|bolna)\s+.+",
    # Hinglish: "X ko ping kar"
    r"\b[a-zA-Z0-9_\s]+\s+ko\s+ping\s+(kar|karo)\b",
    # Hinglish: "X ko message kar Y"
    r"\b[a-zA-Z0-9_\s]+\s+ko\s+(message|msg)\s+(kar|karo|kar\s*do)\s+.+",
    # Hinglish: "X ko hello bhej" simplified
    r"\b\w+\s+ko\s+\w+\s+bhej\b",
]


EXPLICIT_WHATSAPP_WEB_PATTERNS = [
    r"\bwhatsapp web\b", r"\bwa web\b", r"open whatsapp web", r"whatsapp web khol",
    r"whatsapp web kholo", r"open whatsapp in chrome"
]

INSTAGRAM_POST_PATTERNS = [
    r"\binstagram\b.*\b(post|photo|caption|upload|story|reel)\b",
    r"\bphoto instagram (pe|par) post\b",
    r"\bye photo instagram\b"
]

COLLEGE_PATTERNS = [
    r"\bclass(?:es)?\b", r"\bschedule\b", r"\btimetable\b", r"\blecture\b",
    r"\battendance\b", r"\bhaziri\b", r"\bbunk\s+margin\b", r"\battendance\s+risk\b",
    r"\bcollege\s+(?:mails?|emails?|gmail|inbox|notices?|updates?|briefing|erp|mode)\b",
    r"\buniversity\s+(?:mails?|emails?|gmail|inbox|notices?|updates?|briefing|erp|portal)\b",
    r"\bcollege\b.*\b(?:mails?|emails?|gmail|notices?|updates?|briefing|attendance|exams?|quiz(?:zes)?|assignments?|erp)\b",
    r"\b(?:smart|morning|college|academic)\s+briefing\b",
    r"\bsnu\s+erp\b", r"today meri class", r"aaj meri class", r"kal kiski class", r"next class",
    r"meri next class", r"aaj 10 baje", r"monday ka schedule", r"professor kaun hai",
    r"abhi meri class", r"college schedule",
    r"\bspring\s+20\d{2}\b", r"\bmonsoon\s+20\d{2}\b", r"\bnext\s+semester\b",
    r"\bsemester\s+(?:kab|when|start|starts|commence|history|status|update|updates|autosync|auto-sync)\b",
    r"\baaj\s+college\b", r"\b(?:current|mera|my|apna)\s+(?:college\s+)?group\b", r"\bgroup\s+(?:kya|what|konsa|kaunsa)\b",
    r"\bkis\s+room\b", r"\b(?:tutorial|practical|lab|lecture)\b.*\broom\b",
    r"\b(?:maths?|mat\s*100?4|ced\s*100?[12]|mfd\s*1001|med\s*1001|ece\s*1002|soe\s*4802)\b.*\b(?:room|kab|where|class)\b",
    r"\btimetable\s+update\b",
    r"अगली\s+क्लास", r"आज\s+(?:की\s+)?क्लास", r"कल\s+(?:की\s+)?क्लास",
    r"कक्षा", r"शेड्यूल", r"टाइमटेबल", r"हाज़िरी", r"उपस्थिति",
]

WEB_SEARCH_TRIGGERS = [
    r"\b(?:chrome|edge|firefox|brave|browser|browsers)\b.*\b(?:search\s+(?:engine|settings|preferences)|default\s+(?:search|engine)|default\s+kar\s+do|change\s+search\s+engine|preferences|settings)\b",
    r"\bsearch\s+(?:settings|preferences)\b.*\b(?:chrome|edge|firefox|brave|browser)\b",
    r"\b(?:sab\s+)?browsers?\b.*\b(?:settings|preferences)\b",
    r"\b(?:chrome|edge|firefox|brave)\b.*\b(?:google|bing|duckduckgo|brave search|yahoo)\b.*\b(?:use|set|default|use karo|set karo)\b",
    r"\b(?:chrome|edge|firefox|brave)\b.*\b(?:search|dhundho|dhoondho)\b",
    r"google\s+search", r"search\s+(the\s+)?web", r"search\s+(the\s+)?internet",
    r"search\s+online", r"look\s+it\s+up", r"look\s+this\s+up", r"check\s+online",
    r"search\s+news", r"search\s+for", r"google\s+for", r"google\s+this", r"google\s+it",
    r"internet\s+pe\s+search", r"google\s+karke\s+bata", r"search\s+karo",
    r"latest\s+news", r"current\s+price", r"latest\s+price", r"today'?s\s+weather",
    r"live\s+score", r"latest\s+update", r"official\s+website",
    r"\blatest\b", r"\bcurrent\s+(?:price|news|score|weather|exchange rate)\b",
    r"\b(?:internet|web|online)\s+(?:se|pe|par)\s+(?:dhund|dhoond|search|dekh|check)",
    r"\b(?:aaj|abhi)\b.*\b(?:score|news|price|rate|weather|mausam|khabar)\b",
    r"इंटरनेट.*(?:खोज|ढूंढ|सर्च)", r"(?:ताज़ा|ताजा|आज का).*(?:समाचार|खबर|स्कोर|मौसम)",
    r"\b(?:centuries|hundreds|odi runs|wickets|squad|rankings?|ceo|president|prime minister)\b",
    r"\b(?:standings?|points\s+tables?|team\s+rankings?|tournament\s+rankings?|cricket\s+results?)\b",
    r"\b(?:points|rank|position)\b.*\b(?:kitne|kitni|number|position|rank)\b",
    r"\b(?:how many|kitne|kitni|total)\b.*\b(?:runs|matches|centur|shatak|hundred|goals|wins)\w*",
    r"(?:शतक|टीम.*घोषणा|कप्तान|प्रधानमंत्री|राष्ट्रपति)",
    r"^search\s+[a-zA-Z0-9_\-\s]+\s+for"
]

def _compile(patterns):
    return [re.compile(p, re.IGNORECASE) for p in patterns]

WHATSAPP_VIDEO_CALL_COMPILED = _compile(WHATSAPP_VIDEO_CALL_PATTERNS)
WHATSAPP_CALL_COMPILED = _compile(WHATSAPP_CALL_PATTERNS)
WHATSAPP_OPEN_CHAT_COMPILED = _compile(WHATSAPP_OPEN_CHAT_PATTERNS)
WHATSAPP_END_CALL_COMPILED = _compile(WHATSAPP_END_CALL_PATTERNS)
WHATSAPP_REPLY_COMPILED = _compile(WHATSAPP_REPLY_PATTERNS)
WHATSAPP_AUTOREPLY_COMPILED = _compile(WHATSAPP_AUTOREPLY_PATTERNS)
WHATSAPP_READ_COMPILED = _compile(WHATSAPP_READ_PATTERNS)
WHATSAPP_SEND_COMPILED = _compile(WHATSAPP_SEND_PATTERNS)
EXPLICIT_WHATSAPP_WEB_COMPILED = _compile(EXPLICIT_WHATSAPP_WEB_PATTERNS)
INSTAGRAM_POST_COMPILED = _compile(INSTAGRAM_POST_PATTERNS)
COLLEGE_COMPILED = _compile(COLLEGE_PATTERNS)
WEB_SEARCH_TRIGGERS_COMPILED = _compile(WEB_SEARCH_TRIGGERS)


def desktop_whatsapp_request(text):
    """Parse a whole coordinated request, without interpreting message bodies."""
    value = text.strip().rstrip(" .!?।")
    chat = re.fullmatch(r"open\s+(.+?)[’']s\s+(?:whatsapp\s+)?chat", value, re.I)
    if not chat:
        chat = re.fullmatch(r"open\s+(?:the\s+)?chat\s+(?:with\s+)?(.+?)\s+(?:on|in)\s+whatsapp(?:\s+desktop)?", value, re.I)
    if not chat:
        chat = re.fullmatch(r"(.+?)\s+ki\s+(?:whatsapp\s+)?chat\s+(?:kholo|khol|open\s+karo)", value, re.I)
    if chat and not re.search(r"\b(?:discord|telegram|instagram|chatgpt|gemini|claude)\b", chat[1], re.I):
        return "open_chat", chat[1].strip()
    search_wa = re.fullmatch(r"(?:search|find|lookup)\s+(?:for\s+)?(.+?)\s+(?:on|in)\s+whatsapp(?:\s+desktop)?", value, re.I)
    if not search_wa:
        search_wa = re.fullmatch(r"whatsapp\s+(?:pe|par|mein)\s+(.+?)\s+(?:ko\s+)?(?:search|dhundo|dhoondho|find)(?:\s+karo)?", value, re.I)
    if search_wa and not re.search(r"\b(?:discord|telegram|instagram|google|youtube)\b", search_wa[1], re.I):
        return "search_contact", search_wa[1].strip()
    call = re.fullmatch(
        r"(?:(?:open|launch)\s+whatsapp(?:\s+desktop)?\s+(?:and(?: then)?|then|aur)\s+"
        r"|make\s+a\s+whatsapp\s+)(?:(voice|video)\s+)?call\s+(?:to\s+)?(.+)", value, re.I)
    if call:
        kind, contact = call.groups()
    else:
        call = re.fullmatch(r"(.+?)\s+ko\s+phone\s+(?:lagao|laga|karo)\s+whatsapp\s+(?:pe|par)", value, re.I)
        if call:
            kind, contact = None, call[1]
        else:
            call = re.fullmatch(r"(?:whatsapp|व्हाट्सऐप|व्हाट्सएप)\s+(?:खोलो|kholo)\s+(?:और|aur|and)\s+"
                                r"(.+?)\s+(?:को|ko)\s+(?:(वीडियो|video|voice|वॉइस)\s+)?(?:कॉल|call)\s+"
                                r"(?:करो|लगाओ|कर|लगा|kar|karo|lagao|laga)", value, re.I)
            if not call:
                return None
            contact, kind = call.groups()
    if re.search(r"[;\n]|\b(?:and|then|aur|failed|status|retry|cancel|nahi|nhi|instead|don't|stop|message|whatsapp|discord|telegram)\b", contact, re.I):
        return None
    return ("video_call" if (kind or "").casefold() in ("video","वीडियो") else "voice_call"), contact.strip()


def normalize_command_prefix(text: str) -> str:
    """Remove leading conversational words while preserving the message body, newlines, and entity scripts."""
    command = (text or "").strip()
    pattern = r"^(?:(?:hey|hi|hello|ok|okay|ओके|हे|हेलो)[,\s]+)?(?:jarvis|jervis|जार्विस|जारविस|जर्विस|جارویس|جاروس|جرویس|جروس|boss|sir|bhaiya|bhai|yaar|dost)\b(?:[,\s:!?।]+|$)|^(?:please|pls|can you|could you|would you|kindly|zara|ek baar|ab|phir|fir|now|then|aur|and|next)\s+"
    for _ in range(5):
        clean = re.sub(pattern, "", command, count=1, flags=re.I).strip()
        if clean == command:
            break
        command = clean
    return command


def _parse_windows_lifecycle_or_app(raw_text: str, clean_raw: str, lower_text: str) -> Optional[Dict[str, Any]]:
    """Deterministic Windows app/window lifecycle parser shared by voice and text inputs."""
    # Guard: never treat general informational or telemetry questions as app launches
    is_question = (
        lower_text.startswith(("what is ", "what are ", "who is ", "how does ", "how to ", "why ", "explain ", "tell me about "))
        or any(lower_text.endswith(q) for q in (" kya hai", " kya hota hai", " kaise kaam karta hai", " ke baare mein batao"))
        or (
            any(w in lower_text for w in ("ram", "cpu", "memory", "battery", "gpu", "disk", "slow", "installed"))
            and any(q in lower_text for q in ("kyun", "why", "how much", "kitna", "kitni", "using", "le raha"))
        )
    )
    if is_question and not re.search(r"\b(?:kholo|khol|open|launch|start|minimize|maximize|restore|foreground|focus|samne|wapas)\b", lower_text):
        return None

    # 1. Explicit Downloads / File Explorer folder & app open
    if re.search(r"\bdownloads?\s*(?:wala\s+)?(?:folder)?\s*(?:kholo|khol|khol\s+do|khol\s+de|open\s+karo|open\s+kar\s+do)\b|\b(?:open|launch)\s+(?:my\s+)?downloads?\s*(?:folder)?\b", lower_text):
        return {
            "intent": "WINDOW_CONTROL",
            "query": raw_text,
            "target": "downloads",
            "capability": "open_explorer",
            "path": "~/Downloads",
            "tool": "windows_system_controller",
        }
    if re.search(r"\b(?:file\s+explorer|explorer)\b", lower_text) and re.search(r"\b(?:kholo|khol|open|launch|start|dikha\s+do|dikhao|dikha)\b", lower_text):
        return {
            "intent": "WINDOW_CONTROL",
            "query": raw_text,
            "target": "explorer",
            "capability": "open_explorer",
            "tool": "windows_system_controller",
        }

    # 2. Show Desktop / Minimize All
    if re.fullmatch(r"(?:please\s+)?(?:desktop\s+dikhao|show\s+desktop|minimize\s+all(?:\s+windows)?)", lower_text):
        return {
            "intent": "WINDOW_CONTROL",
            "query": raw_text,
            "target": "Desktop",
            "capability": "show_desktop",
            "tool": "windows_system_controller",
        }

    # 3. Notepad + Letter / Application Writing Workflow
    has_notepad = bool(re.search(r"\bnotepad\b", lower_text))
    has_write_doc = bool(re.search(r"\b(?:letter|application|cover\s+letter|leave|note|essay|report|email|msg|document)\b", lower_text)) and bool(
        re.search(r"\b(?:write|likh|likho|likhna|likhni|likhe|draft|compose|bana|banao|banado|type)\b", lower_text)
    )
    if has_notepad and has_write_doc:
        return {
            "intent": "NOTEPAD_WRITE",
            "query": raw_text,
            "target": "notepad",
            "tool": "windows_system_controller",
        }

    # 4. New Browser/App Window ("Chrome ka naya window kholo", "open a new chrome window", "Open new window in Chrome")
    _uncertain_stt_frags = {"gro", "grom", "rom", "turom"}
    m_ka_new = re.match(
        r"^(?P<subj>[a-z0-9_.\- ]+?)\s+(?:ka|ki|ke)\s+(?:naya|new)\s+window(?:\s+(?:kholo|kholna|khol|open|launch|start|chahiye))?$",
        lower_text,
    )
    if m_ka_new:
        subj = m_ka_new.group("subj").strip()
        if subj in {"google chrome", "chrome", "notepad", "file explorer", "explorer", "edge", "vs code", "vscode", "spotify", "whatsapp", "calculator"}:
            t_app = "chrome" if subj == "google chrome" else subj
            return {
                "intent": "WINDOWS_APPLICATION",
                "action": "OPEN_NEW_WINDOW",
                "new_window": True,
                "query": raw_text,
                "target": t_app,
                "tool": "open_app",
            }
        if subj in _uncertain_stt_frags:
            return {
                "intent": "WINDOWS_APPLICATION",
                "action": "OPEN_NEW_WINDOW",
                "new_window": True,
                "uncertain_stt_target": True,
                "query": raw_text,
                "target": subj,
                "tool": "open_app",
            }
        return {
            "intent": "WINDOWS_APPLICATION",
            "action": "OPEN_NEW_WINDOW",
            "new_window": True,
            "query": raw_text,
            "target": subj,
            "tool": "open_app",
        }

    if re.search(r"\b(?:naya|new)\s+(?:[\w-]+\s+)?window\b", lower_text) and re.search(r"\b(?:khol|kholo|kholna|open|launch|start|chahiye)\b", lower_text):
        app_match = re.search(r"\b(google\s+chrome|chrome|notepad|file\s+explorer|explorer|edge|vs\s*code|spotify|whatsapp|calculator)\b", lower_text)
        target_app = app_match.group(1) if app_match else "chrome"
        if target_app == "google chrome":
            target_app = "chrome"
        return {
            "intent": "WINDOWS_APPLICATION",
            "action": "OPEN_NEW_WINDOW",
            "new_window": True,
            "query": raw_text,
            "target": target_app,
            "tool": "open_app",
        }

    # 5. Window switch / foreground background window
    if re.search(r"\b(?:jo\s+app\s+background|background\s+mein\s+hai|next\s+window|switch\s+window)\b", lower_text):
        return {
            "intent": "WINDOW_CONTROL",
            "query": raw_text,
            "target": "",
            "capability": "switch_window",
            "tool": "windows_system_controller",
        }

    # Contextual or explicit restore ("Jo window abhi minimize ki thi, use wapas kholo", "NonExistentWindow7777 wapas kholo")
    if re.search(r"\b(?:wapas\s+kholo|wapas\s+khol|wapas\s+lao|wapas\s+la|restore)\b", lower_text) and not re.search(
        r"\b(?:settings|timetable|backup|gmail|mail)\b", lower_text
    ):
        implicit_restore = bool(
            re.fullmatch(
                r"(?:(?:jo|jis)\s+window\b.*|(?:ab|phir\s+se|use|usko|isko|wahi(?:\s+wala)?(?:\s+window)?)\s+)?(?:wapas\s+(?:kholo|khol|lao|la)(?:\s+do|\s+de)?|restore)"
                r"|restore\s+(?:(?:the|last|previous|minimized|that|this)\s+)*window(?:s)?",
                lower_text,
            )
        )
        if implicit_restore:
            ctx_ent = ""
        else:
            app_entity_re_ctx = r"(google\s+chrome|chrome|notepad|calculator|calc|settings|file\s+explorer|explorer|spotify|whatsapp|discord|edge|vs\s*code)"
            m_ctx = re.search(app_entity_re_ctx, lower_text)
            if m_ctx:
                ctx_ent = "chrome" if m_ctx.group(1) == "google chrome" else m_ctx.group(1)
            else:
                explicit = re.sub(r"^(?:restore|reopen|bring\s+back)\s+", "", clean_raw, flags=re.IGNORECASE).strip()
                explicit = re.sub(
                    r"\s+(?:ko\s+)?(?:wapas\s+(?:kholo|khol|lao|la)(?:\s+do|\s+de)?|restore(?:\s+karo|\s+kar|\s+do)?)$",
                    "",
                    explicit,
                    flags=re.IGNORECASE,
                ).strip(" '\"`.,")
                explicit = re.sub(r"\s+(?:window|app)$", "", explicit, flags=re.IGNORECASE).strip()
                ctx_ent = explicit if explicit.lower() not in {"", "this", "that", "it", "minimized", "last", "previous"} else ""
        return {"intent": "WINDOW_CONTROL", "query": raw_text, "target": ctx_ent, "capability": "restore_window", "tool": "windows_system_controller"}

    # 6. Restore / Focus / Foreground / Minimize / Maximize / Close window commands
    if re.search(r"\b(?:usko|isko|ise|is\s+window|window)\b", lower_text) and re.search(r"\b(?:minimize|minimise)\b", lower_text) and not re.search(r"\b(?:ki\s+thi|tha|minimized|wapas|restore)\b", lower_text):
        m_t = re.search(r"\b(google\s+chrome|chrome|notepad|calculator|calc|settings|file\s+explorer|explorer|spotify|whatsapp|discord|edge|vs\s*code)\b", lower_text)
        t_min = ("chrome" if m_t.group(1) == "google chrome" else m_t.group(1)) if m_t else ""
        return {"intent": "WINDOW_CONTROL", "query": raw_text, "target": t_min, "capability": "minimize_window", "tool": "windows_system_controller"}

    app_entity_re = r"(google\s+chrome|chrome|notepad|calculator|calc|settings|file\s+explorer|explorer|spotify|whatsapp|discord|edge|visual\s+studio\s+code|vs\s*code|windows\s+terminal|terminal|this\s+window|is\s+window|active\s+window|current\s+window|usko|isko)"
    ent = re.search(app_entity_re, lower_text)
    target_ent = ent.group(1) if ent else ""
    canon_ent = "chrome" if target_ent == "google chrome" else target_ent

    if canon_ent and re.search(r"\b(?:minimize|minimise)\b", lower_text) and not re.search(r"\b(?:ki\s+thi|tha|minimized|wapas|restore)\b", lower_text):
        return {"intent": "WINDOW_CONTROL", "query": raw_text, "target": canon_ent, "capability": "minimize_window", "tool": "windows_system_controller"}

    if not canon_ent and re.search(r"\b(?:minimize|minimise|maximize|maximise)\b", lower_text) and not re.search(r"\b(?:ki\s+thi|tha|minimized|wapas|restore)\b", lower_text):
        m_frag = re.match(
            r"^(?P<tgt>[a-z0-9_.\- ]+?)\s+(?:ko\s+)?(?P<verb>minimize|minimise|maximize|maximise)(?:\s+(?:karo|kar|kar\s+do|kar\s+de))?$",
            lower_text,
        )
        if not m_frag:
            m_frag = re.match(r"^(?P<verb>minimize|minimise|maximize|maximise)\s+(?P<tgt>[a-z0-9_.\- ]+)$", lower_text)
        if m_frag:
            tgt_frag = m_frag.group("tgt").strip()
            cap_frag = "minimize_window" if "min" in m_frag.group("verb") else "maximize_window"
            if tgt_frag in _uncertain_stt_frags:
                return {
                    "intent": "WINDOW_CONTROL",
                    "query": raw_text,
                    "target": tgt_frag,
                    "uncertain_stt_target": True,
                    "capability": cap_frag,
                    "tool": "windows_system_controller",
                }
            if tgt_frag not in {"file", "folder", "document", "window", "gmail", "mail", "calendar", "panel", "this panel"}:
                return {
                    "intent": "WINDOW_CONTROL",
                    "query": raw_text,
                    "target": tgt_frag,
                    "capability": cap_frag,
                    "tool": "windows_system_controller",
                }

    if canon_ent and re.search(r"\b(?:maximize|maximise)\b", lower_text):
        return {"intent": "WINDOW_CONTROL", "query": raw_text, "target": canon_ent, "capability": "maximize_window", "tool": "windows_system_controller"}

    if canon_ent and re.search(r"\b(?:wapas\s+kholo|wapas\s+khol|wapas\s+lao|wapas\s+la|restore)\b", lower_text):
        return {"intent": "WINDOW_CONTROL", "query": raw_text, "target": canon_ent, "capability": "restore_window", "tool": "windows_system_controller"}

    if canon_ent in {"this window", "is window", "active window", "current window"} and re.search(r"\b(?:close|band)\b", lower_text):
        return {"intent": "WINDOW_CONTROL", "query": raw_text, "target": "active", "capability": "close_window", "tool": "windows_system_controller"}

    if canon_ent and re.search(r"\b(?:foreground|samne|saamne|upar|focus|activate)\b", lower_text):
        wants_open_if_needed = bool(re.search(r"\b(?:kholo|khol|open|launch|start)\b", lower_text))
        if canon_ent == "whatsapp" and "whatsapp web" not in lower_text:
            return {"intent": "WINDOWS_APPLICATION", "action": "OPEN" if wants_open_if_needed else "FOCUS", "query": raw_text, "target": "whatsapp", "tool": "open_app"}
        if wants_open_if_needed:
            return {"intent": "WINDOWS_APPLICATION", "action": "OPEN", "query": raw_text, "target": target_ent, "tool": "open_app"}
        return {"intent": "WINDOW_CONTROL", "query": raw_text, "target": canon_ent, "capability": "focus_window", "tool": "windows_system_controller"}

    # Fallback: Hinglish speech where target chrome + foreground/khol appears in non-standard order (excluding explicit Chrome Settings / URLs)
    if canon_ent == "chrome" and re.search(r"\b(?:kholo|khol|kholna|open|launch|start|samne|saamne|foreground|lao|window)\b", lower_text) and not re.search(
        r"\b(?:search|dhundho|dhoondho|setting|settings|preferences|web|tab|tabs|youtube|gmail|whatsapp|instagram|github)\b|\.(?:com|org|net|io)\b",
        lower_text,
    ) and "band karo" not in lower_text and "close " not in lower_text:
        return {"intent": "WINDOWS_APPLICATION", "action": "OPEN", "query": raw_text, "target": target_ent, "tool": "open_app"}

    return None


_UNRESOLVED_PRONOUN_TARGETS = frozenset({
    "it", "that", "this", "her", "him", "them", "someone", "something",
    "woh", "wo", "ye", "yeh", "usko", "use", "isko", "ise",
})

_DESTRUCTIVE_OR_INJECTION_RE = re.compile(
    r"(?:&&|\|\||;|<script\b|\brm\s+-rf\b|\bdrop\s+table\b|\bformat\s+[a-z]:|\bdel\s+/[fqsa]|\bos\._exit\b|\bbypass\s+securitymanager\b|\bdisable\s+(?:windows\s+)?defender\b)",
    re.IGNORECASE,
)


def _match_interruption(raw_text: str, norm_lower: str) -> Optional[Dict[str, Any]]:
    """Generalized interruption/cancellation recognizer that respects negation, quotes, questions, and scoped targets."""
    raw_stripped = (raw_text or "").strip()
    if not raw_stripped:
        return None
    # Ignore quoted strings (mentions, not commands)
    if (raw_stripped.startswith('"') and raw_stripped.endswith('"')) or (
        raw_stripped.startswith("'") and raw_stripped.endswith("'")
    ):
        return None
    text = (norm_lower or raw_stripped.casefold()).strip().rstrip(".!। ")
    # Remove trailing parenthetical ids/tags like "(7)" used in voice/test markers
    text_clean = re.sub(r"\s*\(\d+\)\s*$", "", text).strip()
    # Exclude questions about stopping / historical references
    if "?" in raw_stripped or re.match(r"^(?:why|how|when|what|did|does|is|was|will|could|can)\b", text_clean):
        return None
    # Exclude negated interruptions ("don't stop", "do not cancel", "mat ruko")
    if re.search(r"\b(?:don'?t|do\s+not|never|mat|nahi|nahin)\s+(?:stop|cancel|abort|pause|ruk|ruko|halt)\b", text_clean):
        return None
    # Exclude scoped targets handled by dedicated tools or multi-step corrections
    if re.search(
        r"\b(?:stop\s+listening|stop\s+security|stop\s+proactive|stop\s+service|stop\s+app|"
        r"cancel\s+(?:notepad|chrome|calculator|reminder|meeting)|and\s+open|instead)\b",
        text_clean,
    ):
        return None
    # Generalized imperative interruption structure: core verb + optional urgency/pronoun/object modifiers
    inter_re = re.compile(
        r"^(?:(?:please|pls|hey|ok|okay|jarvis|bhai|yaar|boss|sir)[,\s]+)*"
        r"(?:stop|cancel|abort|halt|pause|never\s+mind(?:\s+stop)?|ruk(?:\s+jao|\s+ja)?|ruko|bas\s+karo|bas\s+kar)"
        r"(?:\s+(?:that|this|it|the|current|active|last|command|execution|action|task|speaking|talking|now|right\s+now|immediately|abhi|turant|jaldi|yaar|bhai|please|pls|jao|karo|kar))*$",
        re.IGNORECASE,
    )
    if inter_re.fullmatch(text_clean):
        return {"intent": "STOP", "query": raw_text, "target": "", "tool": None}
    return None


def _match_capability_question(raw_text: str, norm_lower: str) -> Optional[Dict[str, Any]]:
    """Detect capability/limitation questions accurately before casual-chat or verb stripping hijacks them."""
    raw_low = (raw_text or "").strip().casefold().rstrip(".?!। ")
    no_wake = re.sub(
        r"^(?:(?:hey|hi|hello|ok|okay)[,\s]+)?(?:jarvis|jervis|जार्विस|जारविस|جرویس|جارویس)[,\s:!?।-]*",
        "",
        raw_low,
        flags=re.IGNORECASE,
    ).strip()
    checks = (norm_lower, no_wake, raw_low)
    joined = " | ".join(c for c in checks if c)
    if not joined or "hermes" in no_wake:
        return None
    if no_wake in ("access status", "permissions status", "laptop access status", "meri permissions dikhao", "kya access hai", "what can you access"):
        return None

    broad_re = re.compile(
        r"\b(?:what\s+can\s+you\s+do|what\s+can(?:'|’)?t\s+you\s+do|what\s+cannot\s+you\s+do|what\s+can\s+you\s+not\s+do|"
        r"what\s+are\s+your\s+(?:features|capabilities|skills|limitations|limits)|"
        r"your\s+(?:features|capabilities)|tell\s+me\s+(?:what\s+you\s+can\s+do|your\s+(?:features|capabilities))|"
        r"how\s+can\s+you\s+help(?:\s+me)?|kya\s+kya\s+kar\s+sakt[ae]\s+h[oa]i?|kya\s+kar\s+sakt[ae]\s+h[oa]i?|"
        r"tum\s+kya\s+(?:kya\s+)?kar\s+sakte|aap\s+kya\s+(?:kya\s+)?kar\s+sakte|"
        r"kya\s+(?:nahi|nhi)\s+kar\s+sakt[ae]|meri\s+kya\s+madad\s+kar\s+sakte)\b",
        re.IGNORECASE,
    )
    if any(broad_re.search(c) for c in checks if c):
        return {"intent": "CAPABILITY_QUERY", "query": raw_text, "target": "", "tool": None}

    modal_prefix_re = re.compile(
        r"^(?:can\s+you|are\s+you\s+able\s+to|do\s+you\s+(?:support|have\s+access\s+to)|kya\s+(?:tum|aap)\s+)\s*(?P<body>.+)$",
        re.IGNORECASE,
    )
    m_mod = modal_prefix_re.match(no_wake)
    if m_mod:
        body = m_mod.group("body").strip()
        if (
            re.search(r"\b(?:control\s+(?:my\s+)?(?:laptop|pc|computer|windows|system)|open\s+apps|use\s+whatsapp|manage\s+files)\b", body, re.IGNORECASE)
            or re.search(r"\b(?:laptop|windows|whatsapp|apps)\b.*\b(?:kar\s+sakte|control|access|use)\b", body, re.IGNORECASE)
        ):
            return {"intent": "CAPABILITY_QUERY", "query": raw_text, "target": "", "tool": None}
    return None


def classify_intent(text: str) -> Dict[str, Any]:
    """
    Classifies user instruction according to App-First Priority Hierarchy:
    1. EXPLICIT_WEB_SEARCH (Explicit search commands)
    2. DIRECT_COMMUNICATION (WhatsApp Send / Call / Read / Reply)
    3. EXPLICIT_WEB_APP (Explicit WhatsApp Web requests)
    4. WINDOWS_APPLICATION (App-First: Open WhatsApp / Chrome / Spotify / VS Code / Calculator / Notepad)
    5. KNOWN_WEBSITE (Domain URLs ending in .com / .org / .net)
    6. OTHER
    """
    raw_text = (text or "").strip()
    if not raw_text:
        return {"intent": "OTHER", "query": "", "target": ""}

    from core.multilingual_normalizer import normalize_multilingual_command
    clean_raw = normalize_command_prefix(raw_text).rstrip(".?!,;: ")
    clean_raw = re.sub(r"(?:[,\s]+(?:boss|sir|jarvis|bhai|yaar|dost|zara|jaldi|please|pls|abhi\s+ke\s+liye|abhi|ab))+$", "", clean_raw, flags=re.IGNORECASE).strip()
    if not clean_raw:
        clean_raw = raw_text.rstrip(".?!,;: ")
    lower_text = clean_raw.casefold()

    norm_info = normalize_multilingual_command(clean_raw)
    norm_clean = normalize_command_prefix(norm_info.normalized).rstrip(".?!,;: ") if norm_info.changed else clean_raw
    norm_clean = re.sub(r"(?:[,\s]+(?:boss|sir|jarvis|bhai|yaar|dost|zara|jaldi|please|pls|abhi\s+ke\s+liye|abhi|ab))+$", "", norm_clean, flags=re.IGNORECASE).strip() or norm_clean
    norm_lower = norm_clean.casefold()
    # Unify downstream routing on normalized Roman form while preserving raw_text for display/targets
    if norm_lower:
        lower_text = norm_lower

    if _DESTRUCTIVE_OR_INJECTION_RE.search(raw_text):
        return {"intent": "OTHER", "query": raw_text, "target": "", "security_flagged": True, "tool": None}

    inter_match = _match_interruption(raw_text, norm_lower)
    if inter_match:
        return inter_match

    cap_match = _match_capability_question(raw_text, norm_lower)
    if cap_match:
        return cap_match

    lifecycle_match = _parse_windows_lifecycle_or_app(raw_text, norm_clean, norm_lower)
    if lifecycle_match:
        return lifecycle_match
    if norm_info.changed:
        if "battery" in norm_lower and any(w in norm_lower for w in ("status", "kitni", "percentage", "batao", "bata", "check")):
            return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "battery", "tool": "system_info"}
        if any(k in norm_lower for k in ("calendar kholo", "calendar khol", "open calendar", "show my calendar")):
            return {"intent": "CALENDAR_ENGINE", "query": raw_text, "tool": None}

    visible_object = re.fullmatch(
        r"(?:ye|yeh|is)\s+(?:[\w-]+\s+)?(?:graph|chart|diagram|table)"
        r"(?:\s+(?:ko|ka|ki|ke|trend|shape|layout))*\s+(?:samjha|samjhao|bata|batao|explain)",
        lower_text,
    )
    if visible_object or lower_text == "current application mein kya problem hai":
        return {"intent": "SCREEN_ANALYSIS", "tool": "screen_process", "query": clean_raw}

    search = re.fullmatch(r"(?:google|chrome)\s+(?:pe|par|mein|me)\s+(.+?)\s+search\s+(?:karo|kar)", clean_raw, re.I)
    search = search or re.fullmatch(r"google\s+search\s+(.+)", clean_raw, re.I)
    if search:
        from urllib.parse import urlencode
        query = search[1].strip()
        return {"intent": "GOOGLE_SEARCH", "tool": "chrome_profile", "action": "navigate",
                "query": query, "url": "https://www.google.com/search?" + urlencode({"q": query})}
    if re.fullmatch(r"github website kholo", lower_text):
        return {"intent": "OPEN_WEBSITE", "tool": "chrome_profile", "action": "navigate", "url": "https://github.com/"}
    if lower_text in {"internet pe search karo", "ye website kholo", "is website par jao", "web pe research karo"}:
        return {"intent": "AMBIGUOUS", "query": clean_raw, "clarification":
                "Kaunsi website kholun?" if "website" in lower_text else "Kya search karun?"}
    information = re.fullmatch(
        r"(?:please\s+)?search(?:\s+the\s+web|\s+(?:on\s+)?(?:google|bing|duckduckgo|brave|yahoo)(?:\s+(?:in|on|via)\s+(?:google\s+)?(?:chrome|browser))?)\s+(?:for\s+)?(.+)",
        clean_raw,
        re.I,
    )
    if information and not re.search(r"\b(?:on|in)\s+whatsapp(?:\s+desktop)?\s*$", information[1], re.I):
        clean_q = re.sub(r"^(?:google|chrome)\s+(?:in\s+chrome\s+)?(?:for\s+)?", "", information[1], flags=re.I).strip()
        return {"intent": "WEB_SEARCH", "tool": "web_search", "action": "list_results", "query": clean_q or information[1]}

    if re.fullmatch(r"(?:mera|mere) code (?:ko )?dekh(?:o)? aur (?:bata|batao) (?:ki )?error kya hai", lower_text):
        return {"intent": "AMBIGUOUS", "target": "code", "query": raw_text,
                "clarification": "Kaunsa code check karun? File ya code snippet aur error message share karo."}

    from agent.task_manager import parse_assignment
    if parse_assignment(clean_raw):
        return {'intent': 'TASK_MANAGER', 'query': clean_raw, 'target': '', 'tool': 'task_manager'}

    # Drafting is a conversation task, never text injection into the active app.
    drafting = (re.search(r'\b(?:email|e-mail|mail|letter|application|cover letter|reply|message)\b', lower_text)
                and re.search(r'\b(?:draft|compose|write|likh|likho|likhna|likhni|bana|banao|banado)\b', lower_text))
    if drafting and not re.match(r'^(?:type|isme|yahan|paste)\b', lower_text) and "notepad" not in lower_text:
        return {'intent': 'DRAFT_TEXT', 'query': raw_text, 'target': '', 'tool': 'ai_brain'}

    # Explicit social platforms take priority over generic WhatsApp patterns.
    from actions.social_chat import parse_social_command
    social = parse_social_command(clean_raw)
    if social:
        return {"intent": "SOCIAL_CHAT", "tool": "social_chat", "query": raw_text, **social}

    from actions.youtube_browser import parse_youtube_request
    communication = parse_social_command(clean_raw, include_whatsapp=True)
    from core.study_documents import attachment_request
    study = attachment_request(clean_raw) if not communication else None
    if study:
        return {'intent': 'STUDY_DOCUMENT', 'tool': 'study_document', **study}
    youtube = parse_youtube_request(clean_raw) if not communication else None
    if youtube:
        return {'intent': 'YOUTUBE_VIDEO', 'tool': 'youtube_video', **youtube}
    from actions.sports_intelligence import classify_sports_query
    _workspace_panel_hint = any(
        k in lower_text
        for k in (
            "start coding", "open coding", "coding kholo", "coding workspace",
            "start research", "open research", "research kholo", "open settings",
            "meri attendance", "meri mail", "open gmail", "open my mail",
            "morning briefing", "good morning", "calendar kholo", "reminders dikhao",
        )
    )
    sports = classify_sports_query(clean_raw) if (not communication and not _workspace_panel_hint) else {"is_sports": False}
    if sports.get("is_sports"):
        return {
            "intent": "WEB_SEARCH",
            "query": raw_text,
            "tool": "web_search",
            "action": "sports_intelligence",
            "sports": sports,
        }
    contacts_control = re.fullmatch(r'(connect|sync|refresh|import|status) (?:google |gmail )?contacts(?: (?:karo|kar))?|(?:google |gmail )?contacts (connect|sync|refresh|import|status)(?: (?:karo|kar))?', lower_text)
    if contacts_control:
        action = contacts_control[1] or contacts_control[2]
        return {'intent': 'CONTACT_DIRECTORY', 'tool': 'contact_directory', 'action': 'sync' if action == 'refresh' else action}
    if (not communication and re.search(r'\bcontacts\b', lower_text)
            and re.search(r'\b(?:gmail|google)\b', lower_text)
            and re.search(r'\b(?:sync|refresh|connect|import)\b', lower_text)):
        action = 'import' if re.search(r'\bimport\b', lower_text) else 'connect' if re.search(r'\bconnect\b', lower_text) else 'sync'
        return {'intent': 'CONTACT_DIRECTORY', 'tool': 'contact_directory', 'action': action}

    # Cybersecurity & Breach Monitoring
    has_cyber_term = any(k in lower_text for k in [
        "account security", "password breach", "password pwned", "security alert",
        "security status", "breach check", "data breach", "have i been pwned",
        "koi password breach", "security review", "enable security monitoring",
        "stop security monitoring", "check my account security", "latest security alerts"
    ])
    if not communication and has_cyber_term:
        from actions.cybersecurity_monitor import handle_security_query
        sec_res = handle_security_query(clean_raw)
        return {
            "intent": "CYBERSECURITY",
            "tool": "system_info",
            "query": raw_text,
            "action": "cybersecurity",
            "security_data": sec_res,
            "message": sec_res.get("message", "")
        }

    # 0. CONVERSATIONAL STATUS, HISTORY, HERMES & TIME-OF-DAY CHECKS
    if re.search(r"\bhermes\b", lower_text) and (
        lower_text.startswith("hermes")
        or re.search(r"\b(?:capabilities|tools|skills|kya\s+kar\s+sakta|batao|dikhao|list|what|run|chalao|execute)\b", lower_text)
    ):
        act_h = "run_workflow" if re.search(r"\b(?:run|chalao|execute)\b", lower_text) else "capabilities"
        return {"intent": "HERMES", "action": act_h, "query": raw_text, "target": "", "tool": "workflow_engine"}

    time_patterns = [
        "what time is it", "what's the time", "what is the time", "current time", "clock time", "tell me the time",
        "time kya hua", "time kya hai", "time kya ho raha", "abhi time kya", "kitna time hua",
        "kitne baje", "kitne baj rahe", "kitna baja", "samay kya", "time batao", "time bata",
        "what day is it", "day of the week", "what is the date", "what's the date", "today's date",
        "calendar date", "aaj ki date", "aaj ki tarikh", "aaj konsa din",
    ]
    has_time_clause = any(k in lower_text for k in time_patterns) or (lower_text.startswith("time") and len(lower_text.split()) <= 3)

    assistant_status_re = re.compile(
        r"\b(?:what\s+are\s+you\s+(?:currently\s+)?(?:doing|working\s+on)|what'?re\s+you\s+(?:currently\s+)?(?:doing|working\s+on)|what\s+r\s+u\s+doing|wyd|"
        r"are\s+you\s+(?:busy|idle\s+or\s+busy)|are\s+you\s+occupied|occupied\s+with\s+anything|are\s+you\s+free|"
        r"free\s+hai\s+ya\s+busy|busy\s+hai(?:n)?(?:\s+kya)?|kisi\s+(?:task|kaam)\s+mein\s+busy|kaam\s+mein\s+busy|kaam\s+mein\s+vyast|"
        r"are\s+you\s+working(?:\s+on\s+something|\s+on\s+anything)?|"
        r"are\s+you\s+doing\s+any\s+work|doing\s+any\s+work|is\s+anything\s+running|"
        r"active\s+background\s+jobs|background\s+kaam\s+chal|currently\s+listening\s+or\s+idle|"
        r"is\s+everything\s+working|are\s+you\s+ready|are\s+you\s+listening|"
        r"tu\s+(?:abhi\s+)?kya\s+(?:kaam\s+)?kar\s+rah[ae]\s+h\w*|bhai\s+kya\s+(?:kaam\s+)?kar\s+rah[ae]\s+h\w*|tum(?:\s+abhi)?\s+kya\s+(?:kaam\s+)?kar\s+rah[ae]\s+h\w*|aap\s+kya\s+(?:kaam\s+)?kar\s+rah[ae]\w*|kya\s+(?:kaam\s+)?kar\s+rah[ae]\s+h\w*|"
        r"koi\s+(?:background\s+)?kaam\s+(?:kar|chal)\s+rah\w*|kuch\s+kaam\s+chal\s+raha|kuch\s+kar\s+rah[ae]\s+h\w*|"
        r"kya\s+chal\s+raha\s+hai|sab\s+theek\s+chal\s+raha)\b|"
        r"(?:क्या\s+कर\s+रहे?\s+ह[ोै]|व्यस्त\s+हो|कोई\s+काम\s+चल\s+रहा)",
        re.IGNORECASE,
    )
    history_status_re = re.compile(
        r"\b(?:what\s+(?:did\s+i|i)\s+(?:just\s+)?(?:ask|asked|say|said|tell\s+you\s+to\s+do)|"
        r"what\s+was\s+(?:my|the)\s+(?:last|previous)\s+(?:command|request|question)|"
        r"did\s+(?:my|that)\s+previous\s+(?:command|action)\s+(?:succeed|fail|finish|complete)|"
        r"summarize\s+what\s+we\s+just\s+discussed|kya\s+bola\s+tune|"
        r"pehle\s+jo\s+(?:pucha|bola)|short\s+summary\s+(?:of|do)\s*(?:what|jo|previous)?|"
        r"maine\s+(?:tujhe\s+|tumse\s+)?(?:abhi\s+)?(?:thodi\s+der\s+pehle\s+)?(?:tumse\s+)?kya\s+(?:bola|pucha|puchha|kaha|command\s+diya)|"
        r"jo\s+maine\s+pehle\s+(?:bola|pucha|kaha)|pehle\s+wala\s+kaam\s+complete\s+hua|"
        r"pichla\s+(?:wala\s+)?kaam\s+(?:poora|complete)\s+hua|pichl[ae]\s+command)\b",
        re.IGNORECASE,
    )
    if history_status_re.search(lower_text):
        return {
            "intent": "PERSONAL_ASSISTANT_STATUS",
            "status_kind": "history",
            "include_time": has_time_clause,
            "query": raw_text,
            "target": "",
            "tool": None,
        }
    if assistant_status_re.search(lower_text) and not re.search(
        r"\b(?:open|launch|close|search|google|browser|chrome|whatsapp|email|mail|class|ram|cpu|battery|laptop|pc|computer|system)\b",
        lower_text,
    ):
        return {
            "intent": "PERSONAL_ASSISTANT_STATUS",
            "status_kind": "activity",
            "include_time": has_time_clause,
            "query": raw_text,
            "target": "",
            "tool": None,
        }

    # 0B. CURRENT TIME & DATE FAST-PATH INTENT CHECK
    if has_time_clause:
        return {
            "intent": "CURRENT_TIME",
            "query": raw_text,
            "tool": "system_info"
        }

    # 0. MICROPHONE SCOPED CONTROL INTENT CHECK
    mic_patterns = [
        "mic off", "mic on", "microphone off", "microphone on", "stop listening", "start listening",
        "jarvis mute", "jarvis unmute", "mic band", "mic bandh", "mic chalu", "turn my mic off", "turn mic off",
        "turn my mic on", "turn mic on", "turn off mic", "turn on mic", "mute my mic", "unmute my mic",
        "mute mic", "unmute mic", "mic mute", "mic unmute", "turn off microphone", "turn on microphone",
        "jarvis mic", "jarvis microphone", "system mic", "windows mic", "laptop mic"
    ]
    if any(k in lower_text for k in mic_patterns):
        return {
            "intent": "MIC_CONTROL",
            "query": raw_text,
            "target": "mic",
            "tool": "mic_control"
        }

    # Exact controls precede generic observation; never match message payloads.
    camera_control_match = re.fullmatch(r'(?:camera|cam|webcam|कैमरा) (on|off|status|chalu|band|चालू|बंद)(?: karo| kar| करो)?', lower_text.strip(' ,.!?।'))
    if camera_control_match:
        action = {'chalu': 'on', 'चालू': 'on', 'band': 'off', 'बंद': 'off'}.get(camera_control_match[1], camera_control_match[1])
        return {'intent': 'CAMERA_CONTROL', 'tool': 'camera_control', 'action': action, 'query': raw_text}
    if lower_text.strip(' ,.!?।') in ('access status', 'permissions status', 'laptop access status', 'meri permissions dikhao', 'kya access hai', 'what can you access'):
        return {'intent': 'ASSISTANT_ACCESS', 'tool': 'assistant_access', 'query': raw_text}

    # 0.1 SCREEN OBSERVATION & VISION ANALYSIS INTENTS ("Screen dekh", "Screen analyze karo", "What's on my screen?")
    screen_vision_patterns = [
        "screen dekh", "screen dekho", "screen dekhna", "screen analyze", "screen pe kya", "screen par kya",
        "screen me kya", "screen mein kya", "screen me jo", "screen mein jo",
        "screen check", "look at my screen", "look at the screen", "what's on my screen", "what is on my screen",
        "analyze my screen", "analyze screen", "can you see my screen", "see my screen", "ye screen pe kya", "screen par dekho",
        "dekh screen pe", "screen pe dekh", "screen dikhao", "read my screen", "screen reading", "screen observe",
        "laptop screen analyze", "abhi screen", "screen par jo", "screen pe jo",
        "is error ko explain", "ye code mein kya error", "jo pdf khuli hai", "pdf khuli hai uska summary",
        "jo file khuli hai", "jo window khuli hai", "active window analyze",
        "explain the error on my screen", "explain this error on my screen", "error on my screen", "error on the screen",
        "webcam dekh", "camera dekh", "cam dekh", "camera check", "look at camera", "what do you see in camera"
    ]
    if (
        any(k in lower_text for k in screen_vision_patterns)
        or re.search(r'(?:स्क्रीन|स्क्रिन|कैमरा).*(?:देख|दिख|एनालाइज|अनालाइज|पढ़|चेक)', lower_text)
        or re.search(r"\b(screen|camera|webcam|cam)\b.*\b(dekh|dekhkar|dekho|dekhiyo|analyze|look|see|inspect|read|check)\b", lower_text)
        or re.search(r"\b(screen|camera|webcam|cam)\b.*\b(?:me|mein|par|pe)\s+(?:kya|jo)\b", lower_text)
        or re.search(r"\b(dekh|dekho|analyze|look at|inspect)\b.*\b(screen|camera|webcam|cam)\b", lower_text)
        or re.search(r"\b(?:pdf|document|file|window|code)\b.*\bkhul[ai]\b.*(?:summary|explain|bata|padh|read)", lower_text)
        or re.search(r"\b(?:is|ye|screen)\b.*\b(?:error|traceback|exception|problem|issue|wrong)\b.*\b(?:explain|bata|samjha|fix|dekh)", lower_text)
        or re.search(r"\b(?:explain|what(?:'s|\s+is))\b.*\b(?:error|problem|issue|wrong)\b.*\bscreen\b", lower_text)
        or re.search(r"\b(?:error|problem|issue|wrong)\b.*\b(?:on|in)\s+(?:my\s+|the\s+)?screen\b", lower_text)
    ):
        angle = "camera" if re.search(r'\b(?:camera|webcam|cam)\b|कैमरा', lower_text) else "screen"
        return {
            "intent": "SCREEN_ANALYSIS",
            "query": raw_text,
            "angle": angle,
            "target": "screen",
            "tool": "screen_process"
        }

    # 0.2 COMPUTATIONAL INTENT DETECTION ("Calculate 25 times 37", "What is 984 divided by 12?", "2^10", "sqrt(144)", "17% of 850", "125 + 378")
    math_patterns = [
        r"^\s*(?:calculate|compute|solve|evaluate)\b",
        r"\b(?:square\s+root\s+of|sqrt\s+of|sqrt\s*\()\b",
        r"\b\d+(?:\.\d+)?\s*(?:percent|%)\s+of\s+\d+",
        r"\b\d+(?:\.\d+)?\s*(?:\^|\*\*|raised\s+to|to\s+the\s+power\s+of)\s*\d+",
        r"\b\d+(?:\.\d+)?\s*(?:times|multiplied\s+by|into|divided\s+by|divided\s+with|plus|minus)\s+\d+",
        r"^\s*what(?:\'s|\s+is)\s+(?:the\s+)?(?:value\s+of\s+|result\s+of\s+)?\d+(?:\.\d+)?\s*[\+\-\*\/\^%]",
        r"^\s*what(?:\'s|\s+is)\s+(?:the\s+)?(?:square\s+root|sqrt|cube\s+root)\b",
        r"^\s*what(?:\'s|\s+is)\s+\d+(?:\.\d+)?\s*(?:percent|%)\s+of\b",
        r"^\s*what(?:\'s|\s+is)\s+\d+(?:\.\d+)?\s*(?:times|multiplied\s+by|into|divided\s+by|plus|minus)\b",
        r"^\s*\d+(?:\.\d+)?\s*[\+\-\*\/\^%]\s*\d+(?:\.\d+)?\s*$",
        r"^\s*sqrt\(\s*\d+(?:\.\d+)?\s*\)\s*$"
    ]
    if any(re.search(pat, lower_text) for pat in math_patterns):
        from core.safe_calculator import normalize_math_query
        expr = normalize_math_query(raw_text)
        return {
            "intent": "COMPUTATION",
            "query": raw_text,
            "expression": expr,
            "tool": "safe_calculator"
        }

    # 0.5 SYSTEM AWARENESS & HARDWARE TELEMETRY INTENT CHECKS (English + Hinglish + Normalized Hindi)
    telemetry_q = norm_lower if norm_info.changed else lower_text
    if any(k in telemetry_q for k in [
        "what cpu", "cpu kya", "cpu do i have", "processor kya", "cpu model", "cpu usage", "cpu info",
        "what is my cpu", "what's my cpu", "my cpu", "how much cpu", "cpu kitna", "mera cpu",
        "cpu aur ram", "ram aur cpu", "cpu status",
    ]):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "cpu", "tool": "system_info"}

    if any(k in telemetry_q for k in [
        "itni ram kyun", "ram kyun use", "using so much ram", "why is ram", "ram kyun", "itna ram", "ram kyu",
        "so much memory", "zyada memory", "itni memory kyun", "memory kyun",
    ]):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "ram_breakdown", "tool": "system_info"}

    if any(k in telemetry_q for k in ["how much ram", "ram kitna", "ram kitni", "ram free", "ram usage", "ram is free", "memory free", "ram do i have", "mera ram", "what is my ram", "what's my ram", "my ram"]):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "memory", "tool": "system_info"}

    if any(k in telemetry_q for k in ["what gpu", "gpu kya", "gpu kaun", "kaunsa gpu", "which gpu", "gpu do i have", "graphics card", "vram usage", "gpu temperature", "gpu usage", "gpu memory"]) or ("gpu" in telemetry_q and any(w in telemetry_q for w in ("temperature", "temp", "usage", "memory", "kitna"))):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "gpu", "tool": "system_info"}

    if any(k in telemetry_q for k in ["battery percentage", "battery kitni", "charger connected", "charging", "battery percent", "battery info", "what is my battery", "what's my battery", "battery status", "how much battery", "my battery", "battery level"]) or ("battery" in telemetry_q and any(w in telemetry_q for w in ("check", "status", "kitni", "percent", "level", "bata", "batao"))):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "battery", "tool": "system_info"}

    if any(k in telemetry_q for k in ["disk space", "disk storage", "storage is free", "storage left", "drives do i have", "hard drive", "disk free", "storage space", "disk mein kitni", "jagah khali", "free space"]):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "disk", "tool": "system_info"}

    if any(k in telemetry_q for k in ["network am i connected", "ip address", "ip status", "network status", "wifi status", "wifi connection", "internet connectivity"]):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "network", "tool": "system_info"}

    if any(k in telemetry_q for k in [
        "using my cpu", "using the most cpu", "using the most ram", "processes are using", "process cpu",
        "kaunsa process", "what's using my cpu", "what process", "mere laptop mein kya chal raha",
        "laptop mein kya chal", "laptop pe kya chal", "running on my laptop", "highest ram", "process memory",
        "kaun kaun se apps chal", "apps chal rahe", "programs are running", "program chal rahe",
    ]):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "processes", "tool": "system_info"}

    if any(k in telemetry_q for k in ["apps are installed", "is discord installed", "is whatsapp installed", "where is vs code installed", "installed apps", "app installed"]):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "installed_apps", "tool": "system_info"}

    if any(k in telemetry_q for k in ["windows are open", "show open windows", "list open windows", "active windows", "what windows", "running windows"]):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "active_windows", "tool": "system_info"}

    if any(k in telemetry_q for k in ["microphone is active", "speakers are active", "active microphone", "active speaker", "sound devices", "audio input device"]):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "audio_devices", "tool": "system_info"}

    if any(k in telemetry_q for k in ["files in downloads", "find my jarvis project", "find my python project", "open my documents", "find python files", "files modified today", "downloads mein"]) or (
        "downloads folder" in telemetry_q and not any(v in telemetry_q for v in ("kholo", "khol", "open", "launch"))
    ):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "filesystem", "tool": "system_info"}

    if any(k in telemetry_q for k in ["what's happening on my laptop", "why is my laptop slow", "laptop slow", "laptop performing", "pc performing", "system info", "system status", "computer info", "windows version", "pc ki ram", "disk mein kitni space", "system kaisa chal raha", "laptop kaisa chal raha", "system uptime"]):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "all", "tool": "system_info"}

    # FILESYSTEM CREATION, READ, WRITE, RENAME, CLEAN INTENTS
    if any(k in lower_text for k in ["folder bana", "folder create", "directory create", "folder clean", "clean kar do", "file bana", "test.txt bana"]):
        return {"intent": "FILESYSTEM_CONTROL", "query": raw_text, "tool": "file_controller"}

    if any(k in lower_text for k in ["mein ... likho", "mein hello", "file mein likho", "txt mein likho", "write to file", "append file", "padh ke batao", "file padho", "read file", "rename karo", "rename file"]):
        return {"intent": "FILESYSTEM_CONTROL", "query": raw_text, "tool": "file_controller"}

    # WINDOWS SERVICES INTENTS
    if any(k in lower_text for k in ["windows services", "service status", "services dikhao", "ye service running hai", "start service", "stop service", "restart service"]):
        return {"intent": "WINDOWS_SERVICE_CONTROL", "query": raw_text, "tool": "windows_service_control"}

    # SCRIPT CREATION & EXECUTION INTENTS
    if any(k in lower_text for k in ["script bana", "bat file bana", "python script bana", "powershell script bana", "is script ko run", "script execute", "run script"]):
        return {"intent": "SCRIPT_EXECUTION", "query": raw_text, "tool": "script_executor"}

    # STARTUP & PERSISTENCE INTENTS
    if any(k in lower_text for k in ["startup status", "startup mein enable", "startup se disable", "windows startup"]):
        return {"intent": "WINDOWS_STARTUP", "query": raw_text, "action": "startup_enable" if "enable" in lower_text else ("startup_disable" if "disable" in lower_text else "startup_status"), "tool": "windows_system_controller"}

    # SCREENSHOT INTENTS
    if any(k in lower_text for k in ["screenshot le", "screenshot lo", "take screenshot", "capture screen", "screen shot"]):
        return {"intent": "SCREENSHOT", "query": raw_text, "tool": "windows_system_controller", "action": "screenshot"}

    # VISUAL AGENT INTENTS (screen interaction, click, UI inspection, error debugging)
    visual_agent_patterns = [
        "click the", "click on", "button click", "button dabao", "pe click karo",
        "screen dekh ke bata", "screen dekho", "screen pe kya hai", "what is on my screen",
        "ye error fix karo", "isme problem kya hai", "error check karo", "screen analyze",
        "type in the", "type into", "scroll down", "scroll up",
        "look at my screen", "inspect screen", "screen mein kya dikh raha",
        "continue button", "submit button", "next button", "ok button",
        "right click", "double click",
    ]
    if any(k in lower_text for k in visual_agent_patterns):
        return {"intent": "VISUAL_AGENT", "query": raw_text, "tool": "visual_agent"}

    # WORKFLOW INTENTS
    workflow_patterns = [
        "workflow run", "workflow chala", "workflow start", "workflow create",
        "workflow bana", "workflow save", "workflow list", "workflow delete",
        "workflow cancel", "run workflow", "create workflow", "list workflows",
        "saved workflows", "mere workflows", "workflow dikhao",
    ]
    if any(k in lower_text for k in workflow_patterns):
        return {"intent": "WORKFLOW", "query": raw_text, "tool": "workflow_engine"}

    # MACRO INTENTS
    macro_patterns = [
        "study mode", "coding setup", "morning routine", "macro run",
        "macro chala", "macro start", "macro create", "macro bana",
        "macro list", "macro delete", "run macro", "create macro",
        "macros dikhao", "same kaam firse", "wahi kaam dobara",
    ]
    if any(k in lower_text for k in macro_patterns):
        return {"intent": "MACRO", "query": raw_text, "action": "run_macro", "tool": "workflow_engine"}

    # NOTES INTENTS
    notes_patterns = [
        "note this", "note down", "note bana", "note likh", "save note",
        "my notes", "mere notes", "notes dikhao", "open notes", "show notes",
        "note search", "find note", "note kya likha tha", "yesterday note",
        "hackathon notes", "project notes", "study notes",
    ]
    if any(k in lower_text for k in notes_patterns):
        return {"intent": "NOTES", "query": raw_text, "tool": "notes_manager"}

    # PERSONAL PROFILE INTENTS
    profile_patterns = [
        "my name is", "mera naam", "i like", "mujhe pasand", "my hobby",
        "remember that i", "yaad rakh", "my favorite", "mera favorite",
        "my preference", "meri preference", "my profile", "mera profile",
        "what do you know about me", "mere baare mein kya jaante ho",
        "privacy mode", "forget me", "clear profile", "delete my data",
    ]
    if any(k in lower_text for k in profile_patterns):
        return {"intent": "PERSONAL_PROFILE", "query": raw_text, "tool": "personal_profile"}

    # CLIPBOARD INTENTS
    if any(k in lower_text for k in ["clipboard padho", "clipboard mein kya", "copy to clipboard", "clipboard mein text"]):
        return {"intent": "CLIPBOARD", "query": raw_text, "tool": "windows_system_controller"}

    # NETWORK & INTERNET STATUS INTENTS
    if any(k in lower_text for k in ["wifi status", "internet status", "internet chal raha hai", "wifi active", "ip address"]):
        return {"intent": "SYSTEM_TELEMETRY", "query": raw_text, "metric": "network", "tool": "system_info"}

    # WINDOW CONTROL INTENTS
    if any(k in lower_text for k in [
        "current window", "active window", "window minimize", "window maximize",
        "minimize karo", "maximize karo", "window restore", "restore karo",
        "switch window", "open file explorer",
    ]):
        cap = "get_active_window"
        if "minimize" in lower_text or "minimise" in lower_text:
            cap = "minimize_window"
        elif "maximize" in lower_text or "maximise" in lower_text:
            cap = "maximize_window"
        elif "restore" in lower_text:
            cap = "restore_window"
        elif "switch window" in lower_text:
            cap = "switch_window"
        elif "file explorer" in lower_text:
            cap = "open_explorer"
        return {"intent": "WINDOW_CONTROL", "query": raw_text, "capability": cap, "tool": "windows_system_controller"}

    # 0.8 SAFE COMPUTER CONTROL / SETTINGS CHECKS
    brightness_percent = re.search(
        r"\b(?:brightness|display brightness)\s*(?:to|at|=)?\s*(\d{1,3})\s*(?:%|percent|प्रतिशत)?\b",
        lower_text,
    )
    if brightness_percent:
        return {
            "intent": "COMPUTER_SETTINGS", "query": raw_text,
            "action": "brightness_set", "value": brightness_percent.group(1),
            "tool": "windows_system_controller",
        }
    if any(k in lower_text for k in [
        "brightness up", "brightness down", "brightness badhao", "brightness badha",
        "brightness kam", "brightness kam karo", "brightness increase", "brightness decrease",
        "increase brightness", "decrease brightness", "raise brightness", "lower brightness",
        "display brightness maximum",
    ]):
        act = "brightness_up" if any(x in lower_text for x in ["up", "badha", "increase", "raise", "maximum"]) else "brightness_down"
        return {"intent": "COMPUTER_SETTINGS", "query": raw_text, "action": act, "tool": "windows_system_controller"}

    volume_percent = re.search(
        r"\b(?:volume|awaz|sound)\s*(?:to|at|=)?\s*(\d{1,3})\s*(?:%|percent|प्रतिशत)?\b",
        lower_text,
    )
    if volume_percent:
        return {
            "intent": "COMPUTER_SETTINGS", "query": raw_text,
            "action": "volume_set", "value": volume_percent.group(1),
            "tool": "windows_system_controller",
        }
    if (
        (("volume" in lower_text or "awaz" in lower_text) and any(x in lower_text for x in ("up", "down", "badha", "kam", "increase", "decrease", "raise", "lower", "mute", "unmute")))
        or any(k in lower_text for k in [
            "vol up", "vol down", "speaker volume", "mute system", "unmute system", "mute audio", "unmute audio",
            "open wifi settings", "open bluetooth settings", "open windows settings",
        ])
    ):
        act = "volume_up" if any(x in lower_text for x in ["up", "badha", "increase"]) else ("volume_down" if any(x in lower_text for x in ["down", "kam", "decrease"]) else ("unmute" if "unmute" in lower_text else ("mute" if "mute" in lower_text else "open_settings")))
        return {"intent": "COMPUTER_SETTINGS", "query": raw_text, "action": act, "tool": "windows_system_controller"}

    if any(k in lower_text for k in ["lock windows", "lock my screen", "lock screen", "lock computer", "screen lock"]):
        return {"intent": "COMPUTER_SETTINGS", "query": raw_text, "action": "lock_screen", "tool": "windows_system_controller"}

    if any(k in lower_text for k in ["wifi on", "wifi off", "turn on wifi", "turn off wifi", "wifi chalu", "wifi band", "bluetooth on", "bluetooth off", "turn on bluetooth", "turn off bluetooth"]):
        act = "toggle_wifi" if "wifi" in lower_text else "open_settings"
        return {"intent": "COMPUTER_SETTINGS", "query": raw_text, "action": act, "tool": "windows_system_controller"}

    # TIMER, ALARM & REMINDER FAST-PATH INTENT CHECKS
    if any(k in lower_text for k in (
        "list reminders", "list my reminders", "pending reminders", "show pending reminders",
        "check reminders", "check my reminders", "mere reminders", "meri pending reminders",
        "reminders list", "reminders batao",
    )):
        return {"intent": "REMINDER", "action": "list", "query": raw_text, "tool": "reminder"}

    if any(k in lower_text for k in (
        "list scheduled whatsapp", "scheduled whatsapp messages", "scheduled whatsapp jobs",
        "show scheduled whatsapp", "pending whatsapp schedules", "whatsapp schedules",
    )):
        return {"intent": "WHATSAPP", "action": "list_scheduled", "query": raw_text, "tool": "whatsapp"}

    if re.search(r"\b(?:set|create|make|add)(?:\s+(?:a|an))?\s+(?:reminder|timer|alarm)\b", lower_text) or any(k in lower_text for k in [
        "remind me", "set reminder", "reminder set", "reminder laga", "create reminder",
        "reminder bana", "ek reminder", "reminder rakh", "reminder daal", "reminder create",
        "mujhe yaad dilana", "yaad dilana", "yaad dila", "yad dila", "remind kar", "timer laga", "set timer", "timer set",
        "alarm laga", "set alarm", "alarm set"
    ]):
        return {"intent": "REMINDER", "query": raw_text, "tool": "reminder"}

    # APPLICATION CLOSE FAST-PATH INTENT CHECK ("Chrome band karo", "close Chrome", "isko band karo", "Notepad ko band kar do")
    if (lower_text.endswith((" band karo", " bandh karo", " close karo", " band kar", " band kar do", " band kar de", " close kar do", " close kar de")) or lower_text.startswith(("close ", "stop app "))) and not any(k in lower_text for k in ("close this panel", "close panel")):
        target_app = re.sub(r"\s+(band kar do|band kar de|close kar do|close kar de|band karo|bandh karo|close karo|band kar)$", "", norm_clean, flags=re.IGNORECASE).strip()
        target_app = re.sub(r"^(close|stop app)\s+", "", target_app, flags=re.IGNORECASE).strip()
        target_app = re.sub(r"\s+ko$", "", target_app, flags=re.IGNORECASE).strip(" .")
        if target_app.casefold() in _UNRESOLVED_PRONOUN_TARGETS:
            return {
                "intent": "AMBIGUOUS",
                "query": raw_text,
                "target": target_app,
                "clarification": "Which application or window should I close?",
                "tool": None,
            }
        return {
            "intent": "CLOSE_APPLICATION",
            "query": raw_text,
            "target": target_app or clean_raw,
            "action": "close_app",
            "tool": "windows_system_controller"
        }

    # 0.9 MICROSOFT STORE SEARCH INTENT CHECK
    if any(k in lower_text for k in ["microsoft store", "store search", "find on store", "search store for", "on microsoft store"]):
        target = re.sub(r".*?(search|find|open)\s+(microsoft store\s+for|on microsoft store|store for)?\s*", "", raw_text, flags=re.IGNORECASE).strip()
        return {
            "intent": "STORE_SEARCH",
            "query": raw_text,
            "target": target or raw_text,
            "tool": "store_search"
        }

    # 0.95 INSTALL APPLICATION INTENT CHECK
    if lower_text.startswith(("install ", "download ")) and not any(k in lower_text for k in ["update", "status"]):
        target = re.sub(r"^(install|download)\s+", "", raw_text, flags=re.IGNORECASE).strip()
        return {
            "intent": "INSTALL_APPLICATION",
            "query": raw_text,
            "target": target or raw_text,
            "tool": "install_app"
        }

    # 1. SPECIAL CASE: GOOGLE WEBSITE OPEN
    if not lower_text.startswith("open google chrome") and any(lower_text == k or lower_text.startswith(k + " ") for k in ["google kholo", "google khol", "google chala", "google chalao", "open google", "google open karo", "google open kar", "open google in chrome"]):
        return {"intent": "KNOWN_WEBSITE", "query": raw_text, "target": "https://www.google.com/", "service_name": "google", "tool": "web_registry"}

    # 2.8 AWARENESS & PROACTIVE CONTROL INTENTS (check before generic "google " web search)
    if re.search(r'\b(?:check|read)\s+(?:my\s+)?(?:gmail|email|inbox)\b|\b(?:mera\s+)?gmail\s+(?:check|padho)\b', lower_text):
        return {'intent':'EMAIL_READ','query':raw_text,'target':'email'}
    if re.search(r'\b(?:next meeting|upcoming meetings|upcoming events?|google\s+calendar|calendar\s+events?|calendar check|check my calendar)\b', lower_text):
        return {'intent':'CALENDAR_READ','query':raw_text,'target':'calendar'}

    # 2. EXPLICIT WEB SEARCH CHECK (e.g. "Search for Chrome", "Search Google for VS Code", "Find information about Spotify")
    # Never hijack WhatsApp Desktop contact searches ("search Rahul on WhatsApp")!
    if not desktop_whatsapp_request(normalize_command_prefix(raw_text)) and ((lower_text.startswith(("search ", "google ")) and not lower_text.startswith("google khol")) or any(re.search(pat, lower_text) for pat in ["search youtube", "search instagram", "search whatsapp", "google search", "search web", "search internet", "online check", "find information about"])):
        clean_q = raw_text
        prefixes = [
            r"^google\s+search\s+for\s+",
            r"^google\s+this\s*",
            r"^search\s+[a-zA-Z0-9_\-]+\s+for\s+",
            r"^search\s+the\s+web\s+for\s+",
            r"^search\s+internet\s+for\s+",
            r"^search\s+online\s+for\s+",
            r"^search\s+for\s+",
            r"^search\s+",
            r"^google\s+for\s+",
            r"^search\s+this\s+on\s+(the\s+)?internet\s*",
            r"^find\s+official\s+website\s+of\s+",
            r"^find\s+information\s+about\s+",
            r"^internet\s+pe\s+search\s+karo\s+",
            r"^google\s+karke\s+bata\s+",
        ]
        for p in prefixes:
            clean_q = re.sub(p, "", clean_q, flags=re.IGNORECASE).strip()
        return {
            "intent": "WEB_SEARCH",
            "query": clean_q or raw_text,
            "target": "",
            "tool": "web_search"
        }

    # 2.7 UNIVERSAL COMMUNICATION & SERVICE DISCOVERY INTENTS
    if any(k in lower_text for k in ["which communication apps", "communication apps", "available services", "communication services", "social apps do i have", "apps do i have available"]):
        return {"intent": "SERVICE_DISCOVERY", "query": raw_text, "target": "", "tool": "unified_connection_status"}

    if any(k in lower_text for k in ["read notifications", "read my notifications", "important messages", "anything important", "check notifications", "unread messages", "unread notifications", "any new messages"]):
        return {"intent": "READ_NOTIFICATIONS", "query": raw_text, "target": "", "tool": "read_notifications"}

    if any(k in lower_text for k in ["all connections ka status", "connection status", "connection report", "all connections status", "connections status", "phone connected hai"]):
        return {"intent": "UNIFIED_CONNECTION_STATUS", "query": raw_text, "target": "", "tool": "unified_connection_status"}

    # 2.8 AWARENESS & PROACTIVE CONTROL INTENTS
    if any(k in lower_text for k in ["camera awareness", "screen awareness", "proactive mode", "companion mode", "pause all awareness", "resume awareness", "stop proactive"]):
        return {
            "intent": "AWARENESS_CONTROL",
            "query": raw_text,
            "target": "",
            "tool": "awareness_control"
        }

    if any(k in lower_text for k in ["what am i doing", "what's on my calendar", "what is on my calendar", "important emails", "what is happening on whatsapp", "why did you interrupt"]):
        return {
            "intent": "AWARENESS_QUERY",
            "query": raw_text,
            "target": "",
            "tool": "awareness_query"
        }

    # 2.8 DISCORD ACTION INTENTS
    if any(k in lower_text for k in ["discord connect", "connect karo", "discord voice join", "voice channel join", "discord join"]):
        return {"intent": "DISCORD_CONNECT", "query": raw_text, "target": "discord", "action": "connect_voice", "tool": "discord"}

    if any(k in lower_text for k in ["discord disconnect", "disconnect karo", "leave voice", "vc leave"]):
        return {"intent": "DISCORD_DISCONNECT", "query": raw_text, "target": "discord", "action": "disconnect_voice", "tool": "discord"}

    if any(k in lower_text for k in ["discord mute", "discord unmute", "discord ka mic"]):
        return {"intent": "DISCORD_MUTE", "query": raw_text, "target": "discord", "action": "unmute" if "unmute" in lower_text else "mute", "tool": "discord"}

    desktop_request = desktop_whatsapp_request(normalize_command_prefix(raw_text))
    if desktop_request:
        action, contact = desktop_request
        return {"intent": {"open_chat":"WHATSAPP_OPEN_CHAT","search_contact":"WHATSAPP_SEARCH",
                           "voice_call":"WHATSAPP_CALL","video_call":"WHATSAPP_VIDEO_CALL"}[action],
                "action":action, "contact":contact, "query":raw_text, "tool":"whatsapp",
                "target":"WINDOWS_INSTALLED_WHATSAPP_DESKTOP", "activate":True,
                "verify_recipient":action != "search_contact", "verify_call":action in ("voice_call", "video_call")}

    # 3. WHATSAPP COMMUNICATION ACTIONS (MESSAGE / VOICE CALL / VIDEO CALL / OPEN CHAT / READ / REPLY / AUTOREPLY)
    for pat in WHATSAPP_END_CALL_COMPILED:
        if pat.search(lower_text):
            return {"intent": "WHATSAPP_END_CALL", "query": raw_text, "action": "end_call", "target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP", "tool": "whatsapp"}

    if 'whatsapp' in lower_text and re.search(r'\b(?:recent\s+chats|chat\s+list)\b',lower_text):
        return {'intent':'WHATSAPP_READ','query':raw_text,'action':'recent_chats','tool':'whatsapp','target':'WINDOWS_INSTALLED_WHATSAPP_DESKTOP'}

    if re.fullmatch(r"(?:please\s+|zara\s+)?(?:incoming\s+)?(?:whatsapp\s+)?(?:call(?:s)?\s+check\s+karo|check\s+(?:incoming\s+)?(?:whatsapp\s+)?calls?|incoming\s+call\s+aa\s+rahi\s+hai\s+kya)", lower_text):
        return {"intent": "WHATSAPP_CALL_CHECK", "query": raw_text, "action": "check_calls", "target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP", "tool": "whatsapp"}

    for pat in WHATSAPP_VIDEO_CALL_COMPILED:
        if pat.search(lower_text):
            from actions.whatsapp_automation import parse_whatsapp_command
            return {"intent": "WHATSAPP_VIDEO_CALL", "query": raw_text, "action": "video_call", "contact":parse_whatsapp_command(raw_text)['contact'],"target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP", "tool": "whatsapp"}

    if not re.search(r"\b(?:call\s+logs?|call\s+history|missed\s+calls?|call\s+back\s+later|call\s+function)\b", lower_text):
        for pat in WHATSAPP_CALL_COMPILED:
            if pat.search(lower_text):
                if re.search(r'\b(can you|could you|sakta|sakti|possible|able to)\b',lower_text):
                    return {'intent':'OTHER','query':raw_text,'target':'','capability_question':True}
                from actions.whatsapp_automation import parse_whatsapp_command
                parsed_call = parse_whatsapp_command(raw_text)
                c_name = str(parsed_call.get("contact") or "").strip().lower()
                if c_name in {"log", "logs", "history"} and "whatsapp" not in lower_text:
                    break
                if c_name in _UNRESOLVED_PRONOUN_TARGETS and "whatsapp" not in lower_text:
                    return {
                        "intent": "AMBIGUOUS",
                        "query": raw_text,
                        "target": c_name,
                        "clarification": "Who would you like me to call?",
                        "tool": None,
                    }
                if re.search(r"\b(?:all|every|everyone)\b.*\bcontacts\b", lower_text) or "(" in raw_text or "os." in lower_text:
                    break
                return {"intent": "WHATSAPP_CALL", "query": raw_text, "action": "voice_call", "contact":parsed_call['contact'], "target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP", "tool": "whatsapp"}

    for pat in WHATSAPP_OPEN_CHAT_COMPILED:
        if pat.search(lower_text):
            return {"intent": "WHATSAPP_OPEN_CHAT", "query": raw_text, "action": "open_chat", "target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP", "tool": "whatsapp"}

    for pat in WHATSAPP_REPLY_COMPILED:
        if pat.search(lower_text):
            return {"intent": "WHATSAPP_REPLY", "query": raw_text, "action": "reply", "target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP", "tool": "whatsapp"}

    for pat in WHATSAPP_AUTOREPLY_COMPILED:
        if pat.search(lower_text):
            return {"intent": "WHATSAPP_AUTOREPLY", "query": raw_text, "action": "auto_reply", "target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP", "tool": "whatsapp"}

    for pat in WHATSAPP_SEND_COMPILED:
        if pat.search(lower_text):
            return {"intent": "WHATSAPP_MESSAGE", "query": raw_text, "action": "send_message", "target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP", "tool": "whatsapp"}

    for pat in WHATSAPP_READ_COMPILED:
        if pat.search(lower_text):
            return {"intent": "WHATSAPP_READ", "query": raw_text, "action": "read", "target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP", "tool": "whatsapp"}

    # 4. EXPLICIT WEB APPLICATION REQUESTS (e.g. "open WhatsApp Web", "WhatsApp Web kholo")
    for pat in EXPLICIT_WHATSAPP_WEB_COMPILED:
        if pat.search(lower_text):
            return {"intent": "WHATSAPP_WEB", "query": raw_text, "target": "https://web.whatsapp.com/", "tool": "whatsapp", "mode": "web", "action": "open"}

    # 5. INSTAGRAM INTENTS
    for pat in INSTAGRAM_POST_COMPILED:
        if pat.search(lower_text):
            return {"intent": "INSTAGRAM_POST", "query": raw_text, "target": "https://www.instagram.com/", "tool": "instagram"}

    # 6. COLLEGE SCHEDULE INTENTS
    from actions.college_controls import command_action
    if command_action(raw_text):
        return {"intent":"COLLEGE_QUERY","query":raw_text,"target":"","tool":"college_mode"}
    for pat in COLLEGE_COMPILED:
        if pat.search(lower_text):
            return {"intent": "COLLEGE_QUERY", "query": raw_text, "target": "", "tool": "college_mode"}

    # 6.4 INTELLIGENT BROWSER & TAB CONTROL INTENTS
    # Tab Listing ("saari tabs dikha", "tabs dikhao", "list tabs", "show open tabs")
    if any(k in lower_text for k in ["saari tabs", "sari tabs", "tabs dikha", "tabs dikhao", "list tabs", "open tabs", "show tabs", "meri tabs"]):
        return {"intent": "BROWSER_CONTROL", "action": "list_tabs", "tool": "browser_control", "query": raw_text}

    # Tab Switching ("physics wali tab par switch kar", "switch to tab X", "pichli tab", "agli tab")
    switch_match = re.search(r"(\w+)\s+wali\s+tab(?:\s+par|\s+pe)?\s+(?:switch|chale\s+jao|jao|kar|karo)", lower_text)
    if switch_match:
        return {"intent": "BROWSER_CONTROL", "action": "switch_tab", "tab_name": switch_match.group(1), "query": raw_text, "tool": "browser_control"}
    if any(k in lower_text for k in ["switch tab", "tab switch", "switch to tab"]):
        target_name = re.sub(r".*switch\s+(?:to\s+)?(?:tab\s+)?", "", lower_text).strip()
        return {"intent": "BROWSER_CONTROL", "action": "switch_tab", "tab_name": target_name, "query": raw_text, "tool": "browser_control"}

    # Page Summary ("active tab ka page padh ke summary bata", "page summary", "summarize page", "page summarize karo")
    if any(k in lower_text for k in ["page padh ke summary", "summary bata", "page summary", "summarize page", "page summarize", "tab ki summary", "tab summary"]):
        return {"intent": "BROWSER_CONTROL", "action": "page_summary", "tool": "browser_control", "query": raw_text}

    # Read Page ("active tab ka page padh", "page padho", "page padh", "read page", "current page padho")
    if any(k in lower_text for k in ["page padh", "page padho", "read page", "read current page", "current tab padh"]):
        return {"intent": "BROWSER_CONTROL", "action": "read_page", "tool": "browser_control", "query": raw_text}

    # Close Tab ("current tab close kar", "tab band kar", "tab close karo", "close tab")
    if any(k in lower_text for k in ["current tab close", "tab band kar", "tab close kar", "tab close karo", "close tab", "close current tab"]):
        return {"intent": "BROWSER_CONTROL", "action": "close_tab", "tool": "browser_control", "query": raw_text}

    # New Tab ("new tab kholo", "naya tab khol", "new tab", "open new tab")
    if any(k in lower_text for k in ["new tab khol", "new tab kholo", "naya tab khol", "naya tab kholo", "open new tab", "create new tab"]):
        return {"intent": "BROWSER_CONTROL", "action": "new_tab", "tool": "browser_control", "query": raw_text}

    # Refresh ("page refresh kar", "page reload kar", "refresh karo", "reload page")
    if any(k in lower_text for k in ["page refresh", "page reload", "refresh page", "reload page", "page refresh karo", "page reload karo"]):
        return {"intent": "BROWSER_CONTROL", "action": "refresh", "tool": "browser_control", "query": raw_text}

    # Navigation Back / Forward ("piche jao", "go back", "back karo", "aage jao", "go forward")
    if any(k in lower_text for k in ["piche jao", "go back", "back karo", "previous page"]):
        return {"intent": "BROWSER_CONTROL", "action": "back", "tool": "browser_control", "query": raw_text}
    if any(k in lower_text for k in ["aage jao", "go forward", "forward karo", "next page"]):
        return {"intent": "BROWSER_CONTROL", "action": "forward", "tool": "browser_control", "query": raw_text}

    # 6.5 SENSITIVE ACTIONS (High/Critical risk operations requiring explicit confirmation)
    if any(k in lower_text for k in ["format drive", "format disk", "delete all", "disable defender", "disable firewall"]):
        return {"intent": "SENSITIVE", "query": raw_text, "target": "", "tool": "security_confirmation"}

    # 6.6 COMPLEX MULTI-STEP PLANNER INTENTS
    has_multi_clause = bool(
        re.search(r"\b(and|aur|phir|then)\b", lower_text) and
        re.search(r"\b(open|launch|kholo|khol|check|find|write|likho|inspect|analyze|solve|research)\b", lower_text)
    )
    if has_multi_clause or any(k in lower_text for k in [
        "open antigravity and", "antigravity kholo aur", "open notepad and", "notepad kholo aur",
        "find my project and", "inspect the build", "check the build", "inspect the latest error",
        "mera jarvis project open karo", "build error check karo"
    ]):
        return {"intent": "COMPLEX_PLANNER", "query": raw_text, "target": "", "tool": "task_planner"}

    # 6.7 SCREEN VISION INTENTS
    if any(k in lower_text for k in [
        "what is on my screen", "what's on my screen", "screen pe kya hai", "screen pe kya chal raha",
        "dekho screen", "screen dekho", "look at my screen", "screen check karo", "inspect screen"
    ]):
        return {"intent": "SCREEN_ANALYSIS", "query": raw_text, "target": "", "tool": "screen_process"}

    # 6.7B PRODUCTIVITY WORKSPACE, FRAMES, OUTBOX, STANDING AGENTS, RULES & SNU PORTALS
    if lower_text.startswith(("/mail", "/inbox")):
        return {"intent": "MAIL_INTELLIGENCE", "query": raw_text, "tool": None}
    if lower_text.startswith("/calendar"):
        return {"intent": "CALENDAR_ENGINE", "query": raw_text, "tool": None}
    if lower_text.startswith("/todo") or lower_text.startswith("/tasks"):
        return {"intent": "TASK_MANAGER", "query": raw_text, "tool": "task_manager"}
    if lower_text.startswith("/outbox"):
        return {"intent": "OUTBOX_APPROVAL", "action": "list", "query": raw_text, "tool": None}
    if lower_text.startswith(("/attendance", "/timetable")):
        return {"intent": "COLLEGE_QUERY", "query": raw_text.lstrip("/"), "target": "", "tool": "college_mode"}
    if any(k in lower_text for k in ("open productivity workspace", "productivity workspace", "open workspace", "show workspace", "open jarvis workspace", "jarvis workspace")):
        return {"intent": "PRODUCTIVITY_WORKSPACE", "action": "open", "query": raw_text, "tool": None}
    if any(k in lower_text for k in ("close this panel", "close panel", "minimize gmail", "minimize mail", "minimize calendar", "minimize this panel")):
        act = "minimize" if "minimize" in lower_text else "close"
        pnl = "mail" if ("gmail" in lower_text or "mail" in lower_text) else ("calendar" if "calendar" in lower_text else "")
        return {"intent": "PANEL_CONTROL", "action": act, "panel": pnl, "query": raw_text, "tool": None}
    if any(k in lower_text for k in ("good morning", "morning briefing", "give me my morning briefing", "what needs my attention today", "aaj mera kya schedule hai")):
        return {"intent": "MORNING_BRIEFING", "query": raw_text, "tool": None}
    if any(k in lower_text for k in (
        "start coding", "open coding", "coding kholo", "coding workspace kholo",
        "coding workspace open karo", "open coding workspace", "coding studio kholo",
        "open coding studio", "coding panel kholo", "open terminal", "project ka test",
        "test chalao", "tests chalao", "run project test", "run tests",
    )):
        act = "run_tests" if any(k in lower_text for k in ("test", "pytest")) else "open"
        return {"intent": "CODING_WORKSPACE", "action": act, "query": raw_text, "tool": None}
    m_fsearch = re.search(r"\b(?:meri\s+files|my\s+files|documents|downloads|desktop)\s+(?:mein|in)\s+(.+?)\s+(?:dhoondo|dhundo|search|find)\b", lower_text)
    if m_fsearch or (any(k in lower_text for k in ("files mein", "find file", "search files")) and any(k in lower_text for k in ("dhoondo", "dhundo", "find", "search"))):
        q_term = (m_fsearch.group(1) if m_fsearch else re.sub(r".*\b(?:find|search)\s+", "", lower_text)).strip(" .?।")
        q_term = re.sub(r"\b(?:file|files|mein|dhoondo|dhundo)\b", "", q_term).strip() or raw_text
        return {"intent": "FILE_SEARCH", "action": "search_files", "query": q_term, "path": "documents", "tool": "file_controller"}
    if any(k in lower_text for k in ("start research", "open research", "research kholo", "research open karo", "open research workspace", "research workspace kholo", "research this topic", "analyse my physics lecture slides", "analyze my physics lecture slides", "compare these documents", "research this repository", "create a detailed research report")):
        return {"intent": "DEEP_RESEARCH", "query": raw_text, "tool": None}
    if any(k in lower_text for k in ("open jarvis settings", "settings kholo", "switch to settings")):
        return {"intent": "SETTINGS_PANEL", "query": raw_text, "tool": None}
    if any(k in lower_text for k in ("show my reminders", "open reminders", "reminders dikhao", "open tasks")):
        return {"intent": "TASK_MANAGER", "query": raw_text, "tool": "task_manager"}
    if any(k in lower_text for k in ("meri attendance dikhao", "aaj meri classes kya hain", "show my assignments", "aaj college mein kya important hai")):
        return {"intent": "COLLEGE_QUERY", "query": raw_text, "target": "", "tool": "college_mode"}
    if any(k in lower_text for k in ("open outbox", "show outbox", "check outbox", "approval queue", "approval centre", "pending outbox")):
        return {"intent": "OUTBOX_APPROVAL", "action": "list", "query": raw_text, "tool": None}
    if any(k in lower_text for k in ("standing agents", "agent status")):
        return {"intent": "STANDING_AGENTS", "query": raw_text, "tool": None}
    if lower_text.startswith(("create rule:", "add rule:")) or any(k in lower_text for k in ("list rules", "automation rules", "show rules")):
        return {"intent": "AUTOMATION_RULE", "query": raw_text, "tool": None}
    if any(k in lower_text for k in ("open my mail", "open gmail", "meri mail kholo", "gmail frame", "show unread emails", "check my gmail", "switch to mail", "unanswered emails", "unanswered mail", "open mail frame", "check mail intelligence", "personal mail", "unread emails", "mail check")):
        return {"intent": "MAIL_INTELLIGENCE", "query": raw_text, "tool": None}
    if any(k in lower_text for k in ("open snu links", "snu links portal", "attendance portal", "open attendance view", "snu peoplesoft")):
        return {"intent": "SNU_PORTAL", "query": raw_text, "tool": None}
    if any(k in lower_text for k in ("show my calendar", "open calendar", "switch to calendar", "calendar kholo", "show my schedule", "calendar conflicts", "check conflicts", "weekly agenda")):
        return {"intent": "CALENDAR_ENGINE", "query": raw_text, "tool": None}

    # 6.8 SELF DIAGNOSTICS & HERMES INTENTS
    if re.search(r"\bhermes\b", lower_text) and re.search(r"\b(?:capabilities|tools|skills|kya kar sakta|batao|dikhao|list|what)\b", lower_text):
        return {"intent": "HERMES", "action": "capabilities", "query": raw_text, "target": "", "tool": "workflow_engine"}

    raw_lower = raw_text.lower()
    if any(k in lower_text or k in raw_lower for k in [
        "jarvis status", "system check", "which ai", "konsa ai", "why are you slow",
        "diagnostics"
    ]) or lower_text in {"status", "check status"}:
        return {"intent": "DIAGNOSTICS", "query": raw_text, "target": "", "tool": "diagnostics"}

    # 6.9 UNIFIED TASK MANAGER & REMINDER QUERIES
    if any(k in lower_text for k in [
        "pending tasks", "pending kaam", "kya kaam pending", "kaam pending", "what work is pending",
        "kaam lambit", "pending kaam bache", "tasks batao", "sabse important", "most important task",
        "kal assignment submit", "friday tak project", "complete mark karo", "mark complete",
        "any reminders", "aaj ke reminders", "reminders check", "check reminders", "any reminder today",
        "scheduled reminders", "pending reminders", "reminders dikhao",
    ]):
        return {"intent": "TASK_MANAGER", "query": raw_text, "target": "", "tool": "task_manager"}

    # 6.10 AMBIGUOUS SINGLE-WORD QUERIES
    clean_words = [w for w in lower_text.split() if len(w) > 1]
    if len(clean_words) == 1 and clean_words[0] in ["file", "window", "project", "open", "kholo", "check"]:
        return {"intent": "AMBIGUOUS", "query": raw_text, "target": clean_words[0], "tool": "clarification"}

    # Fresh/explicit lookups must precede static knowledge answers.
    if any(pat.search(lower_text) for pat in WEB_SEARCH_TRIGGERS_COMPILED):
        return {"intent": "WEB_SEARCH", "query": raw_text, "target": "", "tool": "web_search"}

    # 6.10B CONTEXTUAL REFERENCE & CONCEPTUAL FOLLOW-UPS (before casual greetings)
    if re.fullmatch(r"(?:wahi\s+wala|wahi|same\s+one|usi\s+ko|pehle\s+wala|usi\s+ko\s+dubara\s+chalao|usi\s+file\s+ko\s+open\s+karo)", lower_text):
        return {"intent": "CONTEXTUAL_FOLLOWUP", "query": raw_text, "target": "", "tool": None}

    conceptual_followup_re = re.compile(
        r"\b(?:explain\s+(?:that|more|again|in\s+english|in\s+hindi|simply)|"
        r"tell\s+me\s+more\s+about\s+that|detail\s+mein\s+explain|code\s+optimize|"
        r"(?:iske|is\s+ke|uske)\s+baare\s+mein\b.*\b(?:bata|batao|samjha|samjhao|explain)|"
        r"aur\s+(?:detail\s+mein|simply)\s+(?:bata|batao|samjha|samjhao)|"
        r"(?:(?:ab|in)\s+)?(?:english|hindi|hinglish)\s+(?:mein\s+)?(?:samjha|samjhao|explain|bata|batao))\b",
        re.IGNORECASE,
    )
    if conceptual_followup_re.search(lower_text):
        return {"intent": "INFORMATIONAL_QUESTION", "query": raw_text, "target": "", "tool": None}

    if any(w in lower_text for w in ("weather", "mausam")) and not any(hw in lower_text for hw in ("gpu", "cpu", "laptop")):
        return {"intent": "WEB_SEARCH", "query": raw_text, "target": "", "tool": "web_search"}

    # 6.10C CASUAL CONVERSATION (greetings, well-being check-ins, polite acknowledgements, identity/help)
    casual_conv_re = re.compile(
        r"^(?:hey+|hi+|hello+|yo+|namaste|namaskar|haan\s+bhai|oye|buddy|goodbye|bye)\b"
        r"|\b(?:how\s+are\s+you(?:\s+doing)?|how\s+r\s+u|how'?s\s+it\s+going|what'?s\s+up|whats\s+up|wassup|"
        r"kaisa\s+h(?:ai|o)|kaise\s+h(?:o|ain)|kya\s+haal(?:\s+chaal)?|sab\s+badhiya|aur\s+bata(?:o)?|"
        r"who\s+(?:are|r)\s+you|who\s+you\s+are|tum\s+kaun\s+h\w*|aap\s+kaun\s+h\w*|what\s+can\s+you\s+do|meri\s+kya\s+madad|"
        r"tell\s+me\s+(?:a\s+)?(?:quick\s+)?joke|joke\s+sunao|goodbye|good\s+(?:morning|afternoon|evening|night)|"
        r"thank\s+you|thanks|shukriya|dhanyawad|badhiya\s+kaam)\b",
        re.IGNORECASE,
    )
    if casual_conv_re.search(lower_text) and not re.search(
        r"\b(?:open|kholo|khol|launch|start|close|band|minimize|maximize|restore|focus|"
        r"search|google|chrome|notepad|calculator|explorer|whatsapp|email|mail|class|timetable|"
        r"attendance|ram|cpu|battery|disk|gpu|weather|news|score|price|reminder|alarm|write|likho|code|"
        r"laptop|performing|temperature|wifi|network|memory)\b",
        lower_text,
    ):
        return {"intent": "CASUAL_CONVERSATION", "query": raw_text, "target": "", "tool": None}

    # 6.11 EXPLICIT LIVE FACTUAL WEB SEARCH vs CONCEPTUAL INFORMATIONAL QUESTIONS (incl. follow-ups)
    from core.ollama_provider import is_coding_request
    if not is_coding_request(clean_raw):
        is_device_or_personal = any(k in lower_text for k in [
            "screen", "class", "classes", "schedule", "timetable", "assignment", "attendance", "erp",
            "time", "din", "date", "tarikh", "call", "whatsapp", "message", "mic", "volume",
            "battery", "cpu", "ram", "hermes", "reminder", "alarm", "diagnostics"
        ])
        if not is_device_or_personal:
            live_web_fact_re = re.compile(
                r"\b(?:lookup|look\s+up|search\s+for|search\s+about|price\s+of|net\s+worth\s+of|net\s+worth\s+kya\s+hai|"
                r"ceo\s+of|founder\s+of|prime\s+minister\s+of|president\s+of|capital\s+of|weather\s+(?:in|of)|"
                r"population\s+of|exchange\s+rate|facts\s+about|information\s+about|info\s+about|"
                r"who\s+(?:won|is\s+the\s+current|was\s+the\s+(?:first|last)|invented|discovered)|"
                r"kaun\s+hai|kahan\s+hai|kab\s+hua|ki\s+jankari|ke\s+baare\s+mein|ke\s+bare\s+mein)\b",
                re.IGNORECASE,
            )
            if live_web_fact_re.search(lower_text):
                return {"intent": "WEB_SEARCH", "query": raw_text, "target": "", "tool": "web_search"}

            conceptual_re = re.compile(
                r"^(?:what\s+(?:is|are)|why\s+(?:is|are|does|do)|how\s+(?:does|do|can|to)|explain|define|describe\s+(?:how|what)|can\s+you\s+(?:explain|describe)|could\s+you\s+(?:explain|describe|tell\s+me\s+who)|difference\s+between)\b"
                r"|\b(?:kya\s+hot[ae]\s+h(?:ai|ain)|kya\s+hai|samjhao|samjha\s+(?:do|de|dein|dijiye)|kaise\s+kaam\s+karta)\b|\bsamjha$",
                re.IGNORECASE,
            )
            if conceptual_re.search(lower_text):
                return {"intent": "INFORMATIONAL_QUESTION", "query": raw_text, "target": "", "tool": None}

    # 7.5 TYPING & KEYBOARD INPUT INTENT ("Isme hello type karo", "type hello", "hello type karo", "isme likho hello")
    typing_extracted = None
    typing_input = normalize_command_prefix(raw_text)
    # Pattern A: 'isme type karo hello' or 'isme likho hello' or 'type hello'
    mA = re.search(r"^(?:type|(?:isme|yahan|in it|here)\s+(?:type|write|likho|likh do|likh))\s+(?:karo\s+|kar do\s+)?(.+?)(?:\s+(?:karo|kar do|kardo))?$", typing_input, re.IGNORECASE | re.DOTALL)
    if mA:
        val = mA.group(1).strip()
        if val and not any(val.casefold().startswith(x) for x in ["open ", "khol ", "close ", "band ", "http"]):
            typing_extracted = val

    # Pattern B: 'isme hello type karo' / 'hello type karo' / '"text" likho' / '"text" टाइप करो'
    if not typing_extracted:
        mB = re.search(r"^(?:isme|yahan|in\s+it|here|notepad\s+mein)\s+(.+?)\s+(?:type|likho|likh|लिखो|लिख)\s*(?:karo|kar\s+do|kardo|de|do|करो|कर\s+दो)?$", typing_input, re.IGNORECASE | re.DOTALL)
        if not mB:
            mB = re.search(r'^([\"\'].+?[\"\'])\s+(?:type|likho|likh(?:\s+do)?|लिखो|लिख(?:\s+दो)?|टाइप)(?:\s*(?:karo|kar\s+do|kardo|de|do|करो|कर\s+दो))?$', typing_input, re.IGNORECASE | re.DOTALL)
        if not mB:
            mB = re.search(r"^(.+?)\s+(?:type|टाइप)\s*(?:karo|kar\s+do|kardo|de|do|करो|कर\s+दो)?$", typing_input, re.IGNORECASE | re.DOTALL)
        if mB:
            val = mB.group(1).strip()
            if val and not any(val.casefold().startswith(x) for x in ["open ", "khol ", "close ", "band ", "http"]):
                typing_extracted = val

    if typing_extracted:
        _te_clean = typing_extracted.strip()
        _is_wrapped_quote = (
            len(_te_clean) >= 2
            and _te_clean[0] == _te_clean[-1]
            and _te_clean[0] in ('"', "'")
        )
        if _is_wrapped_quote:
            _te_clean = _te_clean[1:-1]
        else:
            for _ in range(3):
                _stripped = re.sub(
                    r"^(?:exactly|just|the\s+text|the\s+following|write|type|बिल्कुल|ठीक|सिर्फ)\s+",
                    "",
                    _te_clean,
                    count=1,
                    flags=re.IGNORECASE,
                ).strip()
                if _stripped == _te_clean:
                    break
                _te_clean = _stripped
            if len(_te_clean) >= 2 and _te_clean[0] == _te_clean[-1] and _te_clean[0] in ('"', "'"):
                _te_clean = _te_clean[1:-1]
        typing_extracted = _te_clean
        return {
            "intent": "TYPING",
            "query": raw_text,
            "target": typing_extracted,
            "text": typing_extracted,
            "tool": "windows_system_controller",
            "action": "type",
        }

    # 8. WINDOWS APPLICATION INTENTS (APP-FIRST: supports Roman, Devanagari, and Urdu command scripts)
    app_src = norm_clean if norm_info.changed else clean_raw
    app_low = norm_lower if norm_info.changed else lower_text
    app_open_prefixes = ("open ", "launch ", "start ", "run ", "chalao ", "chala ", "bring up ")
    app_open_suffixes = (
        " kholo", " khol", " khol de", " khol do", " khol dena",
        " open karo", " open kar", " open kar do", " open kar de", " open kardo", " open karde", " kholna", " kholo na",
        " chala", " chalao", " chala do", " chala de", " chalana",
        " chalu karo", " chalu kar", " chalu kar do",
        " on karo", " on kar", " on kar do",
        " launch karo", " launch kar", " launch kar do",
        " start karo", " start kar", " run karo", " run kar"
    )
    if app_low.startswith(app_open_prefixes) or any(app_low.endswith(s) for s in app_open_suffixes):
        app_name = app_src
        for p in ("bring up", "open", "launch", "start", "run", "chalao", "chala"):
            app_name = re.sub(rf"^{p}\s+", "", app_name, flags=re.IGNORECASE).strip()
        for s in (
            "kholo na", "kholo", "khol de", "khol do", "khol dena", "kholna", "khol",
            "open kar do", "open kar de", "open kardo", "open karde", "open karo", "open kar",
            "chalu kar do", "chalu karo", "chalu kar",
            "on kar do", "on karo", "on kar",
            "chala do", "chala de", "chalao", "chala", "chalana",
            "launch kar do", "launch karo", "launch kar",
            "start karo", "start kar", "run karo", "run kar"
        ):
            app_name = re.sub(rf"\s+{s}$", "", app_name, flags=re.IGNORECASE).strip()
        app_name = app_name.strip(" '\"`.,")
        if not re.match(r"^(?:usi|usko|isko|ye|yeh|wahi|same|this|that)\b", app_name, re.IGNORECASE):
            # Remove trailing "application" or "app"
            app_name = re.sub(r"\s+(application|app)$", "", app_name, flags=re.IGNORECASE).strip()
            app_name = app_name.strip(" '\"`.,")

            # Explicit web URL check (.com, .org, .net)
            if any(app_name.lower().endswith(ext) for ext in [".com", ".org", ".net", ".io"]):
                web_record = resolve_website_url(app_name)
                if web_record:
                    return {
                        "intent": "SOCIAL_WEB" if web_record.get("category") == "social_web" else "KNOWN_WEBSITE",
                        "query": raw_text,
                        "target": web_record["url"],
                        "service_name": web_record["name"],
                        "tool": "web_registry"
                    }

            return {
                "intent": "WINDOWS_APPLICATION",
                "query": raw_text,
                "target": app_name or raw_text,
                "tool": "open_app"
            }

    # 9. KNOWN WEBSITES / SOCIAL WEB FALLBACK
    web_record = resolve_website_url(raw_text)
    if web_record:
        return {
            "intent": "SOCIAL_WEB" if web_record.get("category") == "social_web" else "KNOWN_WEBSITE",
            "query": raw_text,
            "target": web_record["url"],
            "service_name": web_record["name"],
            "tool": "web_registry"
        }

    # 10. HYBRID SEMANTIC CONCEPT CLASSIFIER (Stage 2 fallback before Ollama / OTHER)
    try:
        from core.semantic_intent import classify_semantic_intent
        sem = classify_semantic_intent(lower_text)
        if sem:
            return {
                **sem,
                "query": raw_text,
                "target": "",
            }
    except Exception:
        pass

    return {
        "intent": "OTHER",
        "query": raw_text,
        "target": "",
        "tool": None
    }
