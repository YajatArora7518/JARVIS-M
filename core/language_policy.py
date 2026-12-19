"""core/language_policy.py
Per-turn language detection and explicit override policy for JARVIS.

Matches the user's actual language cleanly on every turn:
- English question -> English answer
- Hindi (Devanagari) question -> Hindi answer
- Hinglish (Romanized Hindi + English mix) question -> natural Hinglish answer
- Explicit user language requests override automatic detection.
Preserves technical identifiers, code tokens, and subject/course codes.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Optional

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

# Explicit user language request patterns
_EXPLICIT_ENGLISH_RE = re.compile(
    r"\b(?:reply|respond|answer|speak|talk|write|explain|bolo|likho|jawab\s*do)\s+(?:to\s+me\s+)?(?:in|mein|me)\s+(?:pure\s+|only\s+)?english\b"
    r"|\benglish\s+(?:mein|me)\s+(?:bolo|batao|baat\s+karo|jawab\s*do|reply|likho|samjhao)\b"
    r"|\bswitch\s+(?:back\s+)?to\s+english\b"
    r"|\bin\s+(?:pure\s+)?english\s+please\b"
    r"|\buse\s+(?:only\s+)?english\b",
    re.IGNORECASE,
)
_EXPLICIT_HINDI_RE = re.compile(
    r"\b(?:reply|respond|answer|speak|talk|write|explain|bolo|likho|jawab\s*do)\s+(?:to\s+me\s+)?(?:in|mein|me)\s+(?:pure\s+|shuddh\s+)?hindi\b"
    r"|\bhindi\s+(?:mein|me)\s+(?:bolo|batao|baat\s+karo|jawab\s*do|reply|likho|samjhao)\b"
    r"|\bswitch\s+(?:back\s+)?to\s+hindi\b"
    r"|\bin\s+(?:pure\s+|shuddh\s+)?hindi\s+please\b"
    r"|हिंदी\s*(?:में|मे)\s*(?:बोलो|बताओ|बात\s*करो|जवाब|लिखो|समझाओ)"
    r"|\buse\s+(?:only\s+)?hindi\b",
    re.IGNORECASE,
)
_EXPLICIT_HINGLISH_RE = re.compile(
    r"\b(?:reply|respond|answer|speak|talk|write|explain|bolo|likho|jawab\s*do)\s+(?:to\s+me\s+)?(?:in|mein|me)\s+hinglish\b"
    r"|\bhinglish\s+(?:mein|me)\s+(?:bolo|batao|baat\s+karo|jawab\s*do|reply|likho|samjhao)\b"
    r"|\bswitch\s+(?:back\s+)?to\s+hinglish\b"
    r"|\bin\s+hinglish\s+please\b"
    r"|\buse\s+hinglish\b",
    re.IGNORECASE,
)

# Common Romanized Hindi function words, pronouns, verbs, and question markers.
# Focused carefully so normal English sentences ("Jarvis, what is my next class?")
# never false-match as Hinglish.
_ROMAN_HINDI_WORDS = frozenset({
    "aaj", "ab", "abhi", "accha", "achha", "agla", "agli", "agle", "apna", "apne", "apni",
    "aap", "aapka", "aapki", "aapke", "arre", "aur", "baad", "baare", "baat", "baje",
    "bana", "banao", "band", "bas", "bata", "batao", "bataiye", "bhai", "bhej", "bhejo", "bhejna",
    "bhi", "bhool", "bilkul", "bol", "bolo", "bolna", "chal", "chala", "chalao", "chale",
    "chalu", "chahiye", "chuka", "chuki", "chup", "de", "dekh", "dekho", "dena", "dhund",
    "dhundho", "dhoond", "dhoondho", "dikha", "dikhao", "din", "diya", "diye", "do",
    "dobara", "dost", "ek", "fir", "firse", "gaali", "gali", "gaya", "gayi", "gaye",
    "ghata", "ghatao", "ghar", "haan", "hain", "hai", "hal", "haal", "hamara", "hum",
    "haziri", "hoga", "hogi", "honge", "hoon", "hota", "hoti", "hote", "hua", "hui", "hue",
    "hun", "iska", "iske", "iski", "isko", "isme", "ja", "jao", "jab", "jankari", "jawab",
    "ka", "kab", "kahan", "kaisa", "kaisi", "kaise", "kal", "kam", "kaam", "kar", "kare",
    "karega", "karein", "karenge", "karna", "karo", "kardo", "karu", "karun", "kaun",
    "ke", "kehkar", "khabar", "khol", "kholo", "kholna", "ki", "kis", "kiska", "kisko",
    "kitna", "kitne", "kitni", "kya", "kyu", "kyun", "kyon", "laga", "lagao", "lekin",
    "liye", "likh", "likho", "madad", "main", "mat", "mausam", "me", "mein", "mera", "mere",
    "meri", "mila", "mili", "mile", "mujhe", "naam", "nahi", "nhi", "na", "nikal", "nikalo",
    "padh", "padho", "par", "pariksha", "pata", "pe", "pehla", "pehli", "pehle", "phir", "pooch", "poora",
    "puch", "pucho", "puchun", "raha", "rahe", "rahi", "rakh", "rakho", "rehne", "rok",
    "ruk", "ruko", "sab", "sabhi", "samajh", "samjha", "samjhao", "samjho", "se", "shaam",
    "shuru", "subah", "sun", "suno", "suna", "sunao", "tarikh", "teri", "tera", "tere",
    "tha", "theek", "thik", "thi", "toh", "tum", "tumhara", "tumhari", "uska", "uske",
    "uski", "usko", "usse", "utha", "uthao", "waapas", "wapas", "wala", "wale", "wali",
    "wo", "woh", "yaad", "yaar", "yahan", "ye", "yeh", "zara",
})

# Short tokens or English homographs ("main", "par", "hum", "me", "do", etc.) overlap
# with valid English words! Exclude them from single-word Hinglish detection so
# "Fix main.py" or "under par" stays English unless accompanied by real Hindi context.
_AMBIGUOUS_WITH_ENGLISH = frozenset({
    "me", "do", "no", "na", "so", "ab", "id", "in", "he", "is", "main", "par", "hum", "din", "kam", "se",
})
_STRONG_ROMAN_HINDI = _ROMAN_HINDI_WORDS - _AMBIGUOUS_WITH_ENGLISH


@dataclass(frozen=True)
class LanguageDirective:
    language: str  # "english" | "hindi" | "hinglish"
    explicit: bool
    source: str    # "explicit_command" | "devanagari" | "roman_hindi" | "english_default" | "wake_default"

    def instruction(self) -> str:
        if self.language == "english":
            return (
                "Respond in clear, natural English matching the user's English phrasing. "
                "Keep technical terms, file paths, code, and course/subject names accurate."
            )
        if self.language == "hindi":
            return (
                "Respond naturally in Hindi (Devanagari script) matching the user's Hindi query, "
                "while keeping technical names, code identifiers, and subject codes (like CSD 1001, CPU, RAM) intact."
            )
        return (
            "Respond in natural everyday Indian Hinglish matching the user's mixed phrasing, "
            "keeping technical names, code, and subject terminology natural and accurate."
        )


_SESSION_LANG_LOCK = threading.Lock()
_LAST_DETECTED_LANGUAGE: str = "hinglish"


def parse_explicit_language_request(text: str) -> Optional[str]:
    clean = (text or "").strip()
    if not clean:
        return None
    if _EXPLICIT_HINDI_RE.search(clean):
        return "hindi"
    if _EXPLICIT_ENGLISH_RE.search(clean):
        return "english"
    if _EXPLICIT_HINGLISH_RE.search(clean):
        return "hinglish"
    return None


def _strip_wake_prefix(text: str) -> str:
    clean = " ".join(str(text or "").split()).strip()
    return re.sub(
        r"^(?:(?:hey|hi|hello|ok|okay|ओके|हे|हेलो)[,\s]+)?"
        r"(?:jarvis|jervis|जार्विस|जारविस|जर्विस)\b[,\s:!?।]*",
        "",
        clean,
        count=1,
        flags=re.IGNORECASE,
    ).strip()


def detect_turn_language(text: str, explicit_override: Optional[str] = None) -> LanguageDirective:
    global _LAST_DETECTED_LANGUAGE
    if explicit_override in ("english", "hindi", "hinglish"):
        with _SESSION_LANG_LOCK:
            _LAST_DETECTED_LANGUAGE = explicit_override
        return LanguageDirective(explicit_override, explicit=True, source="explicit_override")

    raw = (text or "").strip()
    explicit = parse_explicit_language_request(raw)
    if explicit:
        with _SESSION_LANG_LOCK:
            _LAST_DETECTED_LANGUAGE = explicit
        return LanguageDirective(explicit, explicit=True, source="explicit_command")

    body = _strip_wake_prefix(raw)
    if not body:
        # Bare wake word like "Jarvis" without a query -> preserve recent or Hinglish greeting
        with _SESSION_LANG_LOCK:
            lang = _LAST_DETECTED_LANGUAGE
        return LanguageDirective(lang, explicit=False, source="wake_default")

    if _DEVANAGARI_RE.search(body):
        with _SESSION_LANG_LOCK:
            _LAST_DETECTED_LANGUAGE = "hindi"
        return LanguageDirective("hindi", explicit=False, source="devanagari")

    tokens = re.findall(r"[a-zA-Z']+", body.casefold())
    strong_hits = [tok for tok in tokens if tok in _STRONG_ROMAN_HINDI]
    if strong_hits:
        with _SESSION_LANG_LOCK:
            _LAST_DETECTED_LANGUAGE = "hinglish"
        return LanguageDirective("hinglish", explicit=False, source="roman_hindi")

    # Pure Latin input with no Romanized Hindi words -> English!
    with _SESSION_LANG_LOCK:
        _LAST_DETECTED_LANGUAGE = "english"
    return LanguageDirective("english", explicit=False, source="english_default")


def language_instruction(user_text: str, explicit_override: Optional[str] = None) -> str:
    directive = detect_turn_language(user_text, explicit_override=explicit_override)
    return f"[TURN LANGUAGE RULE: {directive.language.upper()}]\n{directive.instruction()}"


def charon_tts_style_instruction(reply_text: str, user_text: str = "") -> tuple[str, str]:
    """Return (language, style_instruction) for Gemini Charon synthesis on every turn.

    Detects language from the user turn when provided (else from reply_text) so Charon
    always matches English->English, Hinglish->Hinglish, Hindi->Hindi, including switches.
    """
    source_text = str(user_text or "").strip() or str(reply_text or "").strip()
    directive = detect_turn_language(source_text)
    if directive.language == "english":
        return (
            "english",
            "Speak in natural, calm, friendly English matching the user's English turn. "
            "No announcer voice. Pronounce technical terms clearly.",
        )
    if directive.language == "hindi":
        return (
            "hindi",
            "Speak in natural, calm, friendly Hindi matching the user's Hindi turn. "
            "No announcer voice. Keep technical terms clear.",
        )
    return (
        "hinglish",
        "Speak in natural, calm, friendly everyday Indian Hinglish matching the user's Hinglish turn. "
        "Keep English technical words natural; no announcer voice.",
    )
