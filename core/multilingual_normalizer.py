"""core/multilingual_normalizer.py
Consistent Unicode & Multilingual Speech-Command Normalizer for J.A.R.V.I.S.

Whisper with automatic language detection can transcribe spoken Hinglish in:
- English / Roman Hinglish ("Jarvis, Chrome kholo")
- Hindi Devanagari ("जार्विस, क्रोम खोलो")
- Urdu Arabic script ("جارویس کروم کھولو")

This module normalizes Devanagari and Urdu command scripts into canonical Roman
command tokens for deterministic routing while preserving the exact original
transcript (`original`) untouched for display, dictation, and language policy.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, Tuple

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_URDU_ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
_ZERO_WIDTH_RE = re.compile(r"[\u200B\u200C\u200D\u200E\u200F\u0640\uFEFF]")

# Multi-word phrases normalized before single-token lookup / transliteration
_PHRASE_MAP: Tuple[Tuple[str, str], ...] = (
    # Urdu multi-word apps & phrases
    ("گوگل کروم", "google chrome"),
    ("فائل ایکسپلورر", "file explorer"),
    ("وی ایس کوڈ", "vs code"),
    ("نوٹ پیڈ", "notepad"),
    ("نوت پیڈ", "notepad"),
    ("ڈیسک ٹاپ", "desktop"),
    ("ڈاؤن لوڈز", "downloads"),
    ("واٹس ایپ", "whatsapp"),
    ("واٹس اپ", "whatsapp"),
    ("میرے سامنے", "mere samne"),
    ("سب سے اوپر", "sabse upar"),
    ("واپس لاؤ", "wapas lao"),
    ("واپس کھولو", "wapas kholo"),
    ("فارمل لیٹر", "formal letter"),
    ("بیک گراؤنڈ", "background"),
    # Devanagari multi-word apps & phrases
    ("गूगल क्रोम", "google chrome"),
    ("फाइल एक्सप्लोरर", "file explorer"),
    ("वीएस कोड", "vs code"),
    ("नोट पैड", "notepad"),
    ("डेस्क टॉप", "desktop"),
    ("व्हाट्स एप", "whatsapp"),
    ("व्हाट्स ऐप", "whatsapp"),
    ("मेरे सामने", "mere samne"),
    ("सबसे ऊपर", "sabse upar"),
    ("वापस लाओ", "wapas lao"),
    ("वापस खोलो", "wapas kholo"),
    ("औपचारिक पत्र", "formal letter"),
    ("छुट्टी का आवेदन", "leave application"),
    # Devanagari conversational, status, telemetry & academic multi-word phrases
    ("क्या कर रहे हो", "kya kar rahe ho"),
    ("क्या कर रहे हैं", "kya kar rahe hain"),
    ("क्या कर रहा है", "kya kar raha hai"),
    ("क्या चल रहा है", "kya chal raha hai"),
    ("कैसे हो", "kaise ho"),
    ("कैसे हैं", "kaise hain"),
    ("कैसा है", "kaisa hai"),
    ("तुम कौन हो", "tum kaun ho"),
    ("आप कौन हैं", "aap kaun hain"),
    ("समय क्या", "samay kya"),
    ("कितने बजे", "kitne baje"),
    ("कितना बजा", "kitna baja"),
    ("आज की तारीख", "aaj ki tarikh"),
    ("शुभ रात्रि", "good night"),
    ("सुप्रभात", "good morning"),
    ("शुभ प्रभात", "good morning"),
    ("अगली क्लास", "agli class"),
    ("कल की क्लास", "kal ki class"),
    ("आज की क्लास", "aaj ki class"),
    ("मदद कर सकते", "madad kar sakte"),
    ("व्यस्त हो", "busy ho"),
    ("क्या होता है", "kya hota hai"),
    ("रैम यूजेज", "ram usage"),
    ("गूगल पर सर्च", "google par search"),
    ("वापस खोला", "wapas kholo"),
    ("वापस खोल", "wapas khol"),
    ("इसके बारे में", "iske baare mein"),
    ("इस के बारे में", "iske baare mein"),
    ("थोड़ी देर पहले", "thodi der pehle"),
    ("देर पहले", "der pehle"),
    ("ताज़ा खबरें", "latest news"),
    ("ताजा खबरें", "latest news"),
    ("स्क्रीन देखो", "screen dekho"),
    ("स्क्रीन शॉट", "screenshot"),
    ("स्क्रीनशॉट लो", "take screenshot"),
    ("डेस्कटॉप का स्क्रीनशॉट", "desktop screenshot"),
    ("कोई काम", "koi kaam"),
    ("मान निकालो", "calculate"),
    # Urdu conversational & time multi-word phrases
    ("کیا حال ہے", "kya haal hai"),
    ("کیا کر رہے ہو", "kya kar rahe ho"),
    ("کتنے بجے", "kitne baje"),
    ("آج کی تاریخ", "aaj ki tarikh"),
)

# Exact single-token command & entity lexicon (Urdu Arabic & Hindi Devanagari)
_TOKEN_MAP: Dict[str, str] = {
    # Wake word & honorifics
    "جارویس": "jarvis",
    "جاروس": "jarvis",
    "جرویس": "jarvis",
    "جروس": "jarvis",
    "یاوروس": "jarvis",
    "जार्विस": "jarvis",
    "जारविस": "jarvis",
    "जर्विस": "jarvis",
    "जरोविस": "jarvis",
    "जॉर्विस": "jarvis",
    "بھائی": "bhai",
    "بائی": "bhai",
    "باس": "boss",
    "سر": "sir",
    "یار": "yaar",
    "भाई": "bhai",
    "बाई": "bhai",
    "बॉस": "boss",
    "सर": "sir",
    "यार": "yaar",
    # Applications & folders
    "کروم": "chrome",
    "گروم": "chrome",
    "क्रोम": "chrome",
    "करोम": "chrome",
    "گوگل": "google",
    "गूगल": "google",
    "نوٹپیڈ": "notepad",
    "نوتپیڈ": "notepad",
    "नोटपैड": "notepad",
    "کیلکولیٹر": "calculator",
    "کیلکیولیٹر": "calculator",
    "कैलकुलेटर": "calculator",
    "कैलक्युलेटर": "calculator",
    "کیلنڈر": "calendar",
    "कैलेंडर": "calendar",
    "سیٹنگز": "settings",
    "سیٹنگ": "settings",
    "सेटिंग्स": "settings",
    "सेटिंग": "settings",
    "واٹسایپ": "whatsapp",
    "व्हाट्सएप": "whatsapp",
    "व्हाट्सऐप": "whatsapp",
    "اسپاٹیفائی": "spotify",
    "اسپاٹيفائی": "spotify",
    "स्पॉटिफाई": "spotify",
    "ڈاؤنلوڈز": "downloads",
    "ڈاؤنلوڈ": "downloads",
    "डाउनलोड्स": "downloads",
    "डाउनलोड": "downloads",
    "ڈیسکٹاپ": "desktop",
    "डेस्कटॉप": "desktop",
    "فولڈر": "folder",
    "फ़ोल्डर": "folder",
    "फोल्डर": "folder",
    # Window states & actions
    "ونڈو": "window",
    "विंडो": "window",
    "سامنے": "samne",
    "सामने": "samne",
    "فورگراؤن": "foreground",
    "فورگراؤنڈ": "foreground",
    "فوکس": "focus",
    "फोरग्राउंड": "foreground",
    "फोकस": "focus",
    "بیکگراؤنڈ": "background",
    "बैग्राउन": "background",
    "बैकग्राउंड": "background",
    "واپس": "wapas",
    "वापस": "wapas",
    "ریستور": "restore",
    "रीस्टोर": "restore",
    "منیمائز": "minimize",
    "مینیمائز": "minimize",
    "मिनिमाइज": "minimize",
    "मिनीमाइज": "minimize",
    "میکسیمائز": "maximize",
    "मैक्सिमाइज": "maximize",
    "کھولو": "kholo",
    "کھولنا": "kholna",
    "کھول": "khol",
    "खोलो": "kholo",
    "खोलना": "kholna",
    "याद": "yaad",
    "दिला": "dila",
    "रिमाइंडर": "reminder",
    "प्रैक्टिकल": "practical",
    "पीडीएफ": "pdf",
    "पीपीटी": "pptx",
    "सारांश": "summary",
    "स्क्रीन": "screen",
    "एरर": "error",
    "त्रुटि": "error",
    "समस्या": "problem",
    "प्रॉब्लम": "problem",
    "खुलवा": "kholo",
    "खुलावा": "kholo",
    "खोल": "khol",
    "اوپن": "open",
    "ओपन": "open",
    "بند": "band",
    "बंद": "band",
    "کلوز": "close",
    "क्लोज": "close",
    "لاؤ": "lao",
    "لاو": "lao",
    "लाओ": "lao",
    "ला": "la",
    "لاگیس": "lao",
    "लागिस": "lao",
    "دکھاؤ": "dikhao",
    "دکھا": "dikha",
    "دکھنا": "dikhao",
    "दिखाओ": "dikhao",
    "दिखे": "dikhe",
    "दिखना": "dikhao",
    "نیا": "naya",
    "نئی": "naya",
    "नया": "naya",
    "नई": "naya",
    # Writing / Notepad workflow
    "لکھو": "likho",
    "لکھ": "likh",
    "लिखो": "likho",
    "लिख": "likh",
    "لیٹر": "letter",
    "خط": "letter",
    "पत्र": "letter",
    "लेटर": "letter",
    "فارمل": "formal",
    "औपचारिक": "formal",
    "ایپلیکیشن": "application",
    "एप्लीकेशन": "application",
    "आवेदन": "application",
    "چھٹی": "leave",
    "छुट्टी": "leave",
    "لیو": "leave",
    "غیرحاضر": "absent",
    "پرنسپل": "principal",
    "प्रिंसिपल": "principal",
    # Telemetry & common system controls
    "بیٹری": "battery",
    "बैटरी": "battery",
    "اسٹیٹس": "status",
    "स्टेटस": "status",
    "والیوم": "volume",
    "वॉल्यूम": "volume",
    "برائٹنس": "brightness",
    "ब्राइटनेस": "brightness",
    "کم": "kam",
    "कम": "kam",
    "بڑھاؤ": "badhao",
    "बढ़ाओ": "badhao",
    "بتاؤ": "batao",
    "بتا": "bata",
    "बताओ": "batao",
    "बता": "bata",
    "رکو": "ruko",
    "رک": "ruk",
    "روک": "ruk",
    "रुक": "ruk",
    "रुको": "ruko",
    # Connectors & Hindi/Urdu postpositions
    "کہاں": "kahan",
    "کرو": "karo",
    "کر": "kar",
    "کرنا": "karna",
    "करो": "karo",
    "कर": "kar",
    "करना": "karna",
    "اور": "aur",
    "और": "aur",
    "میرے": "mere",
    "میرا": "mera",
    "میری": "meri",
    "मेरे": "mere",
    "मेरा": "mera",
    "मेरी": "meri",
    "مجھے": "mujhe",
    "मुझे": "mujhe",
    "میں": "mein",
    "में": "mein",
    "پہ": "pe",
    "پر": "par",
    "पर": "par",
    "کا": "ka",
    "کی": "ki",
    "کے": "ke",
    "کو": "ko",
    "کا": "ka",
    "की": "ki",
    "के": "ke",
    "को": "ko",
    "دو": "do",
    "دے": "de",
    "दो": "do",
    "दे": "de",
    "لیے": "liye",
    "लिये": "liye",
    "लिए": "liye",
    "ایک": "ek",
    "एक": "ek",
    "یہ": "ye",
    "اس": "is",
    "यह": "ye",
    "इस": "is",
    "نہیں": "nahi",
    "नहीं": "nahi",
    "نا": "na",
    "ना": "na",
    "नमस्ते": "namaste",
    "नमस्कार": "namaste",
    "धन्यवाद": "dhanyawad",
    "शुक्रिया": "shukriya",
    "शुभ": "good",
    "रात्रि": "night",
    "समय": "samay",
    "तारीख": "tarikh",
    "दिनांक": "tarikh",
    "आज": "aaj",
    "कल": "kal",
    "अभी": "abhi",
    "कितना": "kitna",
    "कितनी": "kitni",
    "कितने": "kitne",
    "बजे": "baje",
    "बजा": "baja",
    "बज": "baj",
    "कब": "kab",
    "कैसे": "kaise",
    "कैसा": "kaisa",
    "कैसी": "kaisi",
    "कौन": "kaun",
    "क्या": "kya",
    "क्यों": "kyun",
    "किस": "kis",
    "कोई": "koi",
    "कुछ": "kuch",
    "तुम": "tum",
    "तुमसे": "tumse",
    "तुम्हें": "tumhe",
    "आप": "aap",
    "तू": "tu",
    "ठीक": "theek",
    "मस्त": "mast",
    "बढ़िया": "badhiya",
    "व्यस्त": "busy",
    "फ्री": "free",
    "चल": "chal",
    "रहा": "raha",
    "रहे": "rahe",
    "रही": "rahi",
    "बची": "bachi",
    "बचा": "bacha",
    "लैपटॉप": "laptop",
    "कंप्यूटर": "computer",
    "सिस्टम": "system",
    "रैम": "ram",
    "मेमोरी": "memory",
    "सीपीयू": "cpu",
    "प्रोसेसर": "processor",
    "डिस्क": "disk",
    "स्टोरेज": "storage",
    "जीपीयू": "gpu",
    "ग्राफिक्स": "gpu",
    "यूजेज": "usage",
    "इस्तेमाल": "use",
    "यूट्यूब": "youtube",
    "रिमाइंडर": "reminder",
    "रिमाइंडर्स": "reminders",
    "मेल": "mail",
    "ईमेल": "email",
    "जीमेल": "gmail",
    "कॉलेज": "college",
    "क्लास": "class",
    "क्लासेस": "classes",
    "अगली": "agli",
    "परीक्षा": "exam",
    "असाइनमेंट": "assignment",
    "टास्क": "task",
    "लंबित": "pending",
    "पेंडिंग": "pending",
    "मदद": "madad",
    "सहायता": "help",
    "काम": "kaam",
    "सर्च": "search",
    "खोज": "search",
    "ढूंढ": "find",
    "ढूंढो": "find",
    "समझाओ": "samjhao",
    "समझा": "samjha",
    "मतलब": "meaning",
    "बारे": "baare",
    "रिकर्शन": "recursion",
    "पॉइंटर्स": "pointers",
    "पॉइंटर": "pointer",
    "पायथन": "python",
    "चालू": "chalu",
    "चलाओ": "chalao",
    "चला": "chala",
    "माइक": "mic",
    "माइक्रोफोन": "microphone",
    "म्यूट": "mute",
    "अनम्यूट": "unmute",
    "बोल": "bol",
    "बोला": "bola",
    "कहा": "kaha",
    "पूछा": "pucha",
    "पहले": "pehle",
    "पिछला": "pichla",
    "पिछले": "pichle",
    "इंग्लिश": "english",
    "हिंदी": "hindi",
    "उपस्थिति": "attendance",
    "कक्षा": "class",
    "हर्मीस": "hermes",
    "प्रोसेस": "process",
    "स्क्रीन": "screen",
    "स्क्रीनशॉट": "screenshot",
    "देखो": "dekho",
    "देख": "dekh",
    "दिख": "dikh",
    "खाली": "free",
    "जगह": "space",
    "बाकी": "pending",
    "था": "tha",
    "थी": "thi",
    "थोड़ी": "thodi",
    "थोड़ा": "thoda",
    "देर": "der",
    "पूरा": "poora",
    "हुआ": "hua",
    "हुई": "hui",
    "इसके": "iske",
    "इसे": "ise",
    "होते": "hote",
    "होता": "hota",
    "सा": "sa",
    "मित्र": "buddy",
    "ताज़ा": "latest",
    "ताजा": "latest",
    "खबरें": "news",
    "ऑनलाइन": "online",
    "मौसम": "weather",
    "मान": "value",
    "निकालो": "calculate",
    "नोटिस": "notice",
    "वाइफाई": "wifi",
    "लो": "lo",
    "ہو": "ho",
    "ہوں": "hoon",
    "ہیں": "hain",
    "میں": "main",
    "है": "hai",
    "हूं": "hoon",
    "हैं": "hain",
    "ہے": "hai",
    "چاہیے": "chahiye",
    "चाहिए": "chahiye",
    "جائیں": "chahiye",
    "जाएं": "chahiye",
    "اوپر": "upar",
    "ऊपर": "upar",
    "سب": "sab",
    "सबसे": "sabse",
    "से": "se",
    "سے": "se",
    "کھولا": "khola",
    "खोला": "khola",
    "دین": "din",
    "दिन": "din",
    "دو": "do",
    "میں": "mein",
    "मैं": "main",
    "चुटकुला": "joke",
    "सुनाओ": "sunao",
    "सुना": "suna",
    "अच्छा": "good",
    "बाइनरी": "binary",
    "कोड": "code",
    "पर्सनल": "personal",
    "जांचो": "check",
    "जांच": "check",
    "टाइमटेबल": "timetable",
    "कैलकुलेटर": "calculator",
    "मिनिमाइज़": "minimize",
    "मिनीमाइज़": "minimize",
    "आवाज़": "volume",
    "आवाज": "volume",
    "वॉल्यूम": "volume",
    "बढ़ा": "increase",
    "बढ़ाओ": "increase",
    "कम": "decrease",
    "वाईफाई": "wifi",
    "वाइफाई": "wifi",
    "तापमान": "temperature",
    "नोट्स": "notes",
    "कैलेंडर": "calendar",
    "ज़्यादा": "much",
    "ज्यादा": "much",
    "स्थिति": "status",
    "ऑपरेटिंग": "operating",
    "प्रोग्राम": "program",
    "विंडोज़": "windows",
    "कृपया": "please",
    "लॉक": "lock",
    "कनेक्शन": "connection",
    "इंटरनेट": "internet",
    "खोजो": "search",
    "सुप्रभात": "good morning",
    "कैमरा": "camera",
    "वेबकैम": "webcam",
    "देखकर": "dekh",
}

_ROMAN_VARIANT_MAP: Dict[str, str] = {
    "khollo": "kholo",
    "kholnaa": "kholna",
    "kholoo": "kholo",
    "kolo": "kholo",
    "opn": "open",
    "btao": "batao",
    "btaao": "batao",
    "bta": "bata",
    "btaiye": "bataiye",
    "smjha": "samjha",
    "smjhao": "samjhao",
    "samjhaa": "samjha",
    "samjhaao": "samjhao",
    "kyaa": "kya",
    "ky": "kya",
    "kyu": "kyun",
    "nhi": "nahi",
    "kr": "kar",
    "kro": "karo",
    "krdo": "kar do",
    "kardo": "kar do",
    "karde": "kar de",
    "krde": "kar de",
    "krna": "karna",
    "bje": "baje",
    "tym": "time",
    "plz": "please",
    "pls": "please",
    "thx": "thanks",
    "thnx": "thanks",
    "ty": "thank you",
    "wassup": "what's up",
    "wsup": "what's up",
    "watsup": "what's up",
    "wyd": "what are you doing",
    "hru": "how are you",
    "chrom": "chrome",
    "krome": "chrome",
    "crom": "chrome",
    "krom": "chrome",
    "vindo": "window",
    "windo": "window",
    "vendo": "window",
    "minimiz": "minimize",
    "minimise": "minimize",
    "maximiz": "maximize",
    "maximise": "maximize",
    "notpad": "notepad",
    "notepd": "notepad",
    "calcuator": "calculator",
    "calcultor": "calculator",
    "calc": "calculator",
    "vscde": "vscode",
    "ytb": "youtube",
    "scrnsht": "screenshot",
    "batry": "battery",
    "batery": "battery",
    "stts": "status",
    "jldi": "jaldi",
    "recrsion": "recursion",
    "pointrs": "pointers",
    "explor": "explorer",
    "remndr": "reminder",
    "rmndr": "reminder",
    "clg": "college",
    "nxt": "next",
    "cls": "class",
    "kb": "kab",
    "msg": "message",
    "waps": "wapas",
    "capabilties": "capabilities",
    "dikha": "dikhao",
    "yr": "yaar",
}

_ROMAN_VARIANT_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in sorted(_ROMAN_VARIANT_MAP, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)


def _normalize_roman_variants(text: str) -> str:
    """Normalize common informal Hinglish/English shorthand and harmless spelling variants."""
    if not text:
        return text
    return _ROMAN_VARIANT_RE.sub(lambda m: _ROMAN_VARIANT_MAP.get(m.group(1).casefold(), m.group(0)), text)

_DEVA_CONSONANTS: Dict[str, str] = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h", "ळ": "l",
    "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f",
}
_DEVA_VOWELS: Dict[str, str] = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e",
}
_DEVA_MATRAS: Dict[str, str] = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u",
    "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e",
}
_URDU_CHARS: Dict[str, str] = {
    "ا": "a", "آ": "aa", "ب": "b", "پ": "p", "ت": "t", "ٹ": "t", "ث": "s",
    "ج": "j", "چ": "ch", "ح": "h", "خ": "kh", "د": "d", "ڈ": "d", "ذ": "z",
    "ر": "r", "ڑ": "r", "ز": "z", "ژ": "zh", "س": "s", "ش": "sh",
    "ص": "s", "ض": "z", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh",
    "ف": "f", "ق": "q", "ک": "k", "گ": "g", "ل": "l", "م": "m",
    "ن": "n", "ں": "n", "و": "o", "ہ": "h", "ھ": "h", "ء": "",
    "ی": "i", "ے": "e", "ئ": "i", "ؤ": "o",
}
_DIGIT_TRANS = str.maketrans("०१२३४५६७८९۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


@dataclass(frozen=True)
class NormalizedCommand:
    original: str
    normalized: str
    script: str
    changed: bool


def _transliterate_devanagari(token: str) -> str:
    out: list[str] = []
    i = 0
    n = len(token)
    while i < n:
        ch = token[i]
        nxt = token[i + 1] if i + 1 < n else ""
        if (ch + nxt) in _DEVA_CONSONANTS:
            cons = _DEVA_CONSONANTS[ch + nxt]
            i += 2
        elif ch in _DEVA_CONSONANTS:
            cons = _DEVA_CONSONANTS[ch]
            i += 1
        elif ch in _DEVA_VOWELS:
            out.append(_DEVA_VOWELS[ch])
            i += 1
            continue
        elif ch in _DEVA_MATRAS:
            out.append(_DEVA_MATRAS[ch])
            i += 1
            continue
        elif ch in ("ं", "ँ"):
            out.append("n")
            i += 1
            continue
        elif ch == "ः":
            out.append("h")
            i += 1
            continue
        elif ch == "्":
            i += 1
            continue
        else:
            out.append(ch)
            i += 1
            continue

        out.append(cons)
        if i < n and token[i] == "्":
            i += 1
        elif i < n and token[i] in _DEVA_MATRAS:
            out.append(_DEVA_MATRAS[token[i]])
            i += 1
        elif i < n and token[i] not in ("ं", "ँ", "ः", " "):
            out.append("a")
    return "".join(out)


def _transliterate_urdu(token: str) -> str:
    # Strip Arabic diacritics before char-by-char fallback
    stripped = "".join(ch for ch in token if unicodedata.category(ch) != "Mn")
    return "".join(_URDU_CHARS.get(ch, ch) for ch in stripped)


def _transliterate_token(token: str) -> str:
    if not token:
        return ""
    if token in _TOKEN_MAP:
        return _TOKEN_MAP[token]
    stripped = token.strip(",.!?;:।؟،\"'()[]{}")
    if stripped in _TOKEN_MAP:
        prefix = token[: len(token) - len(token.lstrip(",.!?;:।؟،\"'()[]{}"))]
        suffix = token[len(token.rstrip(",.!?;:।؟،\"'()[]{}")) :]
        return f"{prefix}{_TOKEN_MAP[stripped]}{suffix}"
    if _DEVANAGARI_RE.search(token):
        return _transliterate_devanagari(token)
    if _URDU_ARABIC_RE.search(token):
        return _transliterate_urdu(token)
    return token


def normalize_multilingual_command(text: str) -> NormalizedCommand:
    """Normalize NFC Unicode and Devanagari/Urdu script commands into Roman Hinglish."""
    original = str(text or "")
    cleaned = unicodedata.normalize("NFC", original)
    cleaned = _ZERO_WIDTH_RE.sub("", cleaned).translate(_DIGIT_TRANS)
    cleaned = cleaned.replace("।", " ").replace("؟", "?").replace("،", ",")
    has_deva = bool(_DEVANAGARI_RE.search(cleaned))
    has_urdu = bool(_URDU_ARABIC_RE.search(cleaned))
    script = "urdu" if has_urdu and not has_deva else ("hindi" if has_deva and not has_urdu else ("mixed" if has_deva or has_urdu else "latin"))

    if not (has_deva or has_urdu):
        collapsed = " ".join(_normalize_roman_variants(cleaned).split()).strip()
        return NormalizedCommand(
            original=original,
            normalized=collapsed,
            script=script,
            changed=(collapsed != original),
        )

    work = cleaned
    for src_phrase, dst_phrase in _PHRASE_MAP:
        if src_phrase in work:
            work = work.replace(src_phrase, f" {dst_phrase} ")

    # Separate punctuation cleanly so lexicon lookup matches exact tokens
    spaced = re.sub(r"([,?!.:;()\"'])", r" \1 ", work)
    mapped_tokens = [_transliterate_token(tok) for tok in spaced.split() if tok]
    normalized = " ".join(mapped_tokens)
    normalized = re.sub(r"\s+([,?!.:;)])", r"\1", normalized)
    normalized = " ".join(_normalize_roman_variants(normalized).split()).strip()
    return NormalizedCommand(
        original=original,
        normalized=normalized,
        script=script,
        changed=(normalized != original),
    )


def normalize_for_routing(text: str) -> str:
    """Return normalized Roman/ASCII-friendly routing string while never mutating caller strings."""
    return normalize_multilingual_command(text).normalized
