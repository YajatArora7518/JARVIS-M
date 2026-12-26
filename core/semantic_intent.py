"""core/semantic_intent.py
Zero-dependency hybrid semantic intent classifier for multilingual
English, Roman Hinglish, and normalized Hindi inputs.

Runs strictly as a secondary semantic layer inside core/intent_router.py after
explicit high-precision command rules, using multi-exemplar word + char-ngram
cosine similarity with ambiguity/safety gating so unclear or noisy utterances
never execute unintended tools.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Dict, List, Optional, Tuple

_WORD_RE = re.compile(r"[a-z0-9]+")

# Multi-exemplar semantic clusters per intent (generalized domain stems/phrasings).
_INTENT_EXEMPLARS: Dict[str, Tuple[str, ...]] = {
    "CASUAL_CONVERSATION": (
        "hello hi hey yo sup buddy namaste namaskar everything good",
        "good morning afternoon evening night goodbye bye have peaceful",
        "how are you doing kaisa feel kar raha hai kaise ho kya haal chaal sab badhiya",
        "thank you thanks shukriya dhanyawad appreciate help great job",
        "tell me who you are tum kaun ho aap kaun hain apna parichay",
        "tell me a quick joke ek achha chutkula sunao funny joke",
        "hmm okay got it sunna ek baat puchni thi kya scenes hai aaj",
    ),
    "CAPABILITY_QUERY": (
        "what can you do what cant you do what are your features capabilities skills limits",
        "can you control my laptop open apps use whatsapp kya kya kar sakte ho",
    ),
    "PERSONAL_ASSISTANT_STATUS": (
        "what are you doing occupied anything moment right now abhi kya kar rahe ho bhai kya kar raha hai",
        "are you busy free currently listening or idle vyast ho ya free",
        "any active background work jobs tasks running koi kaam chal raha hai currently working on",
        "aur bata sab theek chal raha hai kya",
        "what did i ask earlier before this maine abhi thodi der pehle kya bola pucha tha",
        "what was the previous question i asked wait kya bola tune summarize what we just discussed",
        "did my previous command action finish succeed fail pichla pehle wala kaam poora complete hua",
    ),
    "CURRENT_TIME": (
        "what time is it give me current clock time ghadi mein abhi kitne baje baj rahe hain",
        "abhi samay kya hua hai kitna baja time batao",
        "today calendar date aaj ki tarikh dinank what day of the week is it today",
    ),
    "SYSTEM_TELEMETRY": (
        "how much ram memory free used on machine laptop computer kitni ram khali",
        "why is jarvis chrome consuming using so much ram memory itni ram memory kyun le raha",
        "which cpu processor inside high processor utilization mera cpu kitna load use",
        "battery percentage charging state disk ssd storage space kitni jagah khali bachi hai",
        "which apps programs processes running in windows laptop mein kaun se chal rahe process memory",
        "gpu graphics card temperature nvidia wifi internet network connected active connectors health",
        "what local ai model is loaded ollama uptime audio input device speakers microphone active",
    ),
    "INFORMATIONAL_QUESTION": (
        "what is explain describe samjhao samjha de define concept virtual memory recursion pointers c++",
        "what is difference between process thread stack queue kya fark hota hai operating system",
        "break down step by step algorithm binary search bubble sort tcp handshake udp",
        "write a python function script algorithm for binary search bubble sort read python file for bugs",
        "explain that once more simpler words detail mein iske baare mein thoda aur bata tell me more",
        "in english please hindi mein hinglish mein batao samjhao translate ek example bhi do change",
        "iska solution concept meaning kya hota hai optimize code usme kya change karna hoga",
    ),
    "COLLEGE_QUERY": (
        "do i have any university college class lecture kal subah meri class hai kya kal college hai kya",
        "next class agli lecture kis room samay time mein hogi aaj ka timetable schedule batao",
        "college semester attendance haziri kitni percentage chal rahi hai",
        "college inbox email mail notice important assignment due exam quiz",
    ),
    "TASK_MANAGER": (
        "any pending tasks kaam bache baki hain aaj ka pending kaam batao kuch important pending hai",
        "show all upcoming scheduled reminders aaj ke reminders dikhao check",
        "todo list assignments due task deadlines mark complete cancel pichla reminder",
    ),
    "HERMES": (
        "list out what hermes tools capabilities skills support hermes kya kar sakta hai",
        "hermes run workflow chalao agent tools",
    ),
    "WEB_SEARCH": (
        "search google look up online internet pe dhundho release notes guide",
        "today global tech news weather forecast mausam taza khabar",
        "who won nba finals ipl match score latest ranking prime minister ceo",
    ),
    "WINDOWS_APPLICATION": (
        "open launch start bring up chrome browser notepad calculator spotify vscode",
        "settings notes control panel snipping tool word",
    ),
    "WINDOW_CONTROL": (
        "minimize maximize restore focus foreground window wapas lao samne lao",
        "open file explorer downloads folder downloads wala folder khol do",
        "usko minimize maximize karo us app ko focus mein lao pichli window restore kar do",
    ),
    "CLOSE_APPLICATION": (
        "close notepad chrome calculator band kar do",
    ),
    "SCREENSHOT": (
        "take full desktop screenshot screen shot capture lo",
    ),
    "COMPUTER_SETTINGS": (
        "increase decrease speaker volume awaz thodi kam badha do mute system lock screen",
        "set display screen brightness percent badhao kam karo open settings",
    ),
    "MODEL_SWITCH": (
        "switch ai model to coding fast general ollama gemma llama qwen mode",
    ),
    "WEATHER": (
        "mausam kaisa hai aaj weather forecast temperature",
    ),
    "STOP": (
        "ruk jao stop speaking chup raho shant ho jao",
    ),
    "MIC_CONTROL": (
        "turn off on mute unmute microphone mic listening usko mute band chalu karo",
    ),
    "MAIL_INTELLIGENCE": (
        "open gmail mail frame workspace check unread emails mera personal mail check jancho",
    ),
    "CALENDAR_ENGINE": (
        "show my calendar tomorrow kal ka calendar dikhao events schedule",
    ),
    "NOTES": (
        "mere notes dikhao show my notes create note",
    ),
    "WHATSAPP_MESSAGE": (
        "msg bhejna hai whatsapp pe message status batao same contact ko call lagao",
    ),
    "CONTEXTUAL_FOLLOWUP": (
        "make it shorter cancel the last action if possible isse hindi mein translate",
    ),
    "SCREEN_ANALYSIS": (
        "look at my screen analyze inspect error dekho aur batao kya dikh raha hai",
    ),
}

_STOPWORDS = frozenset({
    "the", "is", "are", "am", "was", "were", "a", "an", "in", "on", "at", "to",
    "for", "of", "and", "or", "with", "from", "into", "me", "my", "you", "your",
    "i", "it", "this", "that", "please", "pls", "jarvis", "bhai", "boss", "sir",
    "yaar", "dost", "buddy", "ke", "ki", "ka", "ko", "se", "mein", "me", "pe",
    "par", "hai", "ho", "hain", "hoon", "tha", "thi", "kar", "karo", "karna",
    "karta", "karte", "raha", "rahe", "rahi", "wala", "wali", "tu", "tum", "aap",
    "mera", "meri", "mere", "abhi", "aaj", "kya", "could", "would", "can", "will",
    "tell", "give", "show", "check", "batao", "bata", "do", "de", "lo", "zara",
    "jaldi", "thoda", "thodi", "ab", "hi", "bhi", "aur", "ya", "theek",
})

_ACTION_INTENTS = frozenset({
    "WINDOWS_APPLICATION",
    "WINDOW_CONTROL",
    "CLOSE_APPLICATION",
    "SCREENSHOT",
    "COMPUTER_SETTINGS",
    "MIC_CONTROL",
    "MAIL_INTELLIGENCE",
})


def _simple_stem(w: str) -> str:
    for suf in ("ing", "tion", "ment", "ness", "ers", "es", "ed", "ly", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[:-len(suf)]
    return w


def _featurize(text: str) -> Counter:
    low = (text or "").casefold()
    raw_words = [w for w in _WORD_RE.findall(low) if len(w) > 1]
    content = [_simple_stem(w) for w in raw_words if w not in _STOPWORDS]
    if not content:
        content = [_simple_stem(w) for w in raw_words]
    feats: Counter = Counter()
    for w in content:
        feats[f"w:{w}"] += 2.2
        padded = f"^{w}$"
        if len(padded) >= 4:
            for i in range(len(padded) - 3):
                feats[f"c4:{padded[i:i+4]}"] += 0.35
    for i in range(len(content) - 1):
        feats[f"bg:{content[i]}_{content[i+1]}"] += 2.5
    return feats


def _norm_vec(vec: Counter) -> Tuple[Counter, float]:
    norm = math.sqrt(sum(v * v for v in vec.values()))
    return vec, (norm or 1.0)


_COMPILED_EXEMPLARS: Dict[str, Tuple[Tuple[Counter, float], ...]] = {
    intent_name: tuple(_norm_vec(_featurize(doc)) for doc in docs)
    for intent_name, docs in _INTENT_EXEMPLARS.items()
}


def _cosine(a: Tuple[Counter, float], b: Tuple[Counter, float]) -> float:
    va, na = a
    vb, nb = b
    if not va or not vb:
        return 0.0
    if len(va) > len(vb):
        va, vb = vb, va
    dot = sum(val * vb[k] for k, val in va.items() if k in vb)
    return dot / (na * nb)


def classify_semantic_intent(
    norm_lower: str,
    *,
    min_score: float = 0.24,
    min_margin: float = 0.025,
) -> Optional[Dict[str, object]]:
    """Classify an unseen normalized query using multi-exemplar semantic similarity."""
    text = (norm_lower or "").strip()
    if not text:
        return None
    words = _WORD_RE.findall(text)
    if not words:
        return None
    # Single unclear tokens must never be forced into commands/answers semantically
    if len(words) == 1 and words[0] not in {
        "namaste", "hello", "hi", "hey", "thanks", "shukriya", "dhanyawad", "hermes", "time"
    }:
        return None
    if text in {"theek hai", "ok hai", "acha theek hai", "haan theek hai"}:
        return None
    # Vague filler phrases stay unresolved/ambiguous
    non_stop = [w for w in words if w not in _STOPWORDS]
    if not non_stop:
        return None
    if len(non_stop) == 1 and non_stop[0] in {"idk", "random", "noise", "static", "something", "thing", "blah", "xyz", "qwerty", "asdf", "zxcv"}:
        return None

    q_vec = _norm_vec(_featurize(text))
    is_interrogative = bool(
        re.search(r"\?$", text)
        or re.search(r"\b(?:what|why|how|who|when|which|kya|kyun|kaise|kaun|kab|kitna|kitni)\b", text)
    )

    scored: List[Tuple[str, float]] = []
    for intent_name, vecs in _COMPILED_EXEMPLARS.items():
        # Never elevate pure interrogatives or uncertain phrases into mutating Windows actions
        if intent_name in _ACTION_INTENTS:
            if is_interrogative and intent_name not in {"COMPUTER_SETTINGS", "MIC_CONTROL"}:
                continue
            if any(k in text for k in ("maybe", "idk", "pata nahi", "random", "something")):
                continue
        sims = sorted((_cosine(q_vec, ev) for ev in vecs), reverse=True)
        top1 = sims[0] if sims else 0.0
        top2 = sims[1] if len(sims) > 1 else top1
        score = 0.82 * top1 + 0.18 * top2
        scored.append((intent_name, score))

    scored.sort(key=lambda item: item[1], reverse=True)
    if not scored:
        return None
    best_intent, best_score = scored[0]
    second_score = scored[1][1] if len(scored) > 1 else 0.0

    if best_score < min_score:
        return None
    if (best_score - second_score) < min_margin and best_score < 0.45:
        return None

    payload: Dict[str, object] = {
        "intent": best_intent,
        "confidence": round(best_score, 4),
        "semantic": True,
        "tool": None,
    }
    if best_intent == "PERSONAL_ASSISTANT_STATUS":
        history_cue = any(k in text for k in (
            "bola tha", "pucha tha", "asked", "last command", "pichla",
            "pehle bola", "pehle wala", "complete hua", "poora hua", "previous",
        ))
        payload["status_kind"] = "history" if history_cue else "activity"
        payload["include_time"] = any(k in text for k in ("time", "baje", "baja", "samay"))
    elif best_intent == "SYSTEM_TELEMETRY":
        payload["tool"] = "system_info"
        if any(k in text for k in ("ram", "memory")):
            payload["metric"] = "ram_breakdown" if any(k in text for k in ("kyun", "why", "tu ", "jarvis", "itni", "consuming", "much")) else "memory"
        elif any(k in text for k in ("cpu", "processor", "utilization")):
            payload["metric"] = "cpu"
        elif any(k in text for k in ("battery", "charging")):
            payload["metric"] = "battery"
        elif any(k in text for k in ("gpu", "graphics", "vram")):
            payload["metric"] = "gpu"
        elif any(k in text for k in ("disk", "ssd", "storage", "space")):
            payload["metric"] = "disk"
        elif any(k in text for k in ("wifi", "network", "internet", "ip")):
            payload["metric"] = "network"
        elif any(k in text for k in ("laptop mein kya chal", "running", "process", "processes", "programs", "apps chal")):
            payload["metric"] = "processes"
        else:
            payload["metric"] = "all"
    elif best_intent == "COLLEGE_QUERY":
        payload["tool"] = "college_mode"
    elif best_intent == "TASK_MANAGER":
        payload["tool"] = "task_manager"
    elif best_intent == "WEB_SEARCH":
        payload["tool"] = "web_search"
    elif best_intent == "CURRENT_TIME":
        payload["tool"] = "system_info"
    elif best_intent == "SCREENSHOT":
        payload["tool"] = "windows_system_controller"
        payload["action"] = "screenshot"
    elif best_intent == "COMPUTER_SETTINGS":
        payload["tool"] = "windows_system_controller"
        if "brightness" in text:
            payload["action"] = "brightness_down" if any(w in text for w in ("kam", "decrease", "down", "low")) else "brightness_up"
        elif "setting" in text:
            payload["action"] = "open_settings"
        elif "mute" in text:
            payload["action"] = "unmute" if "unmute" in text else "mute"
        else:
            payload["action"] = "volume_down" if any(w in text for w in ("kam", "decrease", "down", "low")) else "volume_up"
    elif best_intent == "MIC_CONTROL":
        payload["tool"] = "mic_control"
    elif best_intent == "SCREEN_ANALYSIS":
        payload["tool"] = "screen_process"
    elif best_intent == "WINDOWS_APPLICATION":
        payload["tool"] = "open_app"
        for app in ("google chrome", "chrome", "notepad", "calculator", "spotify", "vs code", "vscode", "edge", "whatsapp", "discord"):
            if app in text:
                payload["target"] = "chrome" if app == "google chrome" else app
                break
    elif best_intent == "CLOSE_APPLICATION":
        payload["tool"] = "windows_system_controller"
        payload["action"] = "close_app"
        for app in ("chrome", "notepad", "calculator", "spotify", "vs code", "edge", "whatsapp", "discord"):
            if app in text:
                payload["target"] = app
                break
        payload.setdefault("target", "")
    elif best_intent == "WINDOW_CONTROL":
        payload["tool"] = "windows_system_controller"
        if "folder" in text or "explorer" in text or "downloads" in text:
            payload["capability"] = "open_explorer"
            if "downloads" in text:
                payload["path"] = "~/Downloads"
        elif any(w in text for w in ("minimize", "minimise")):
            payload["capability"] = "minimize_window"
        elif any(w in text for w in ("maximize", "maximise")):
            payload["capability"] = "maximize_window"
        elif any(w in text for w in ("restore", "wapas")):
            payload["capability"] = "restore_window"
        else:
            payload["capability"] = "focus_window"
    return payload
