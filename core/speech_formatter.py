"""
core/speech_formatter.py
Central Result & Speech Formatter for JARVIS.
Transforms structured tool results into concise, natural Hinglish spoken summaries for Charon voice.
Prevents speaking raw Python dictionaries, JSON payloads, OAuth tokens, passwords or internal traces.
"""
import re
from typing import Any, Dict, Optional

# Secret patterns to redact from spoken and displayed messages
SECRET_PATTERNS = [
    re.compile(r'(?:AIzaSy[A-Za-z0-9_-]{33})', re.IGNORECASE),
    re.compile(r'(?:sk-[A-Za-z0-9_-]{20,})', re.IGNORECASE),
    re.compile(r'(?:ya29\.[A-Za-z0-9_-]+)', re.IGNORECASE),
    re.compile(r'(?:Bearer\s+[A-Za-z0-9_.-]+)', re.IGNORECASE),
    re.compile(r'(?:password["\']?\s*[:=\s]\s*["\']?[^"\'\s]+)', re.IGNORECASE),
    re.compile(r'(?:client_secret["\']?\s*[:=\s]\s*["\']?[^"\'\s]+)', re.IGNORECASE),
]


def sanitize_speech_text(text: str) -> str:
    """Redacts any credentials, secrets, or raw JSON artifacts from spoken output."""
    if not text:
        return ""
    cleaned = str(text)
    for pat in SECRET_PATTERNS:
        cleaned = pat.sub("[REDACTED]", cleaned)
    # Filter out raw memory addresses like <Object at 0x...>
    cleaned = re.sub(r'<[^>]+ at 0x[0-9a-fA-F]+>', '', cleaned)
    # Strip unnecessary raw dict brace artifacts if present
    if cleaned.startswith("{") and cleaned.endswith("}"):
        cleaned = re.sub(r'[\{\}\'"]', ' ', cleaned).strip()
    return cleaned.strip()


def format_speech_summary(result_or_data: Any, tool_name: str = "") -> str:
    """
    Produces a short, natural, user-friendly spoken summary for Charon voice.
    Ensures technical dictionaries or JSON documents are never read verbatim.
    """
    if result_or_data is None:
        return f"Boss, {tool_name} tool ne koi output return nahi kiya."

    if isinstance(result_or_data, str):
        # Check if the string itself is a raw dictionary representation
        s = result_or_data.strip()
        if (s.startswith("{") and s.endswith("}")) or (s.startswith("[{") and s.endswith("}]")):
            return f"Boss, {tool_name or 'tool'} ki technical report process ho gayi hai."
        return sanitize_speech_text(s)

    if not isinstance(result_or_data, dict):
        return sanitize_speech_text(str(result_or_data))

    d = result_or_data

    # 1. Explicit spoken summary provided by tool author
    if d.get("spoken_summary"):
        return sanitize_speech_text(str(d["spoken_summary"]))
    if d.get("spoken_message"):
        return sanitize_speech_text(str(d["spoken_message"]))

    # 2. Sports intelligence formatting
    if tool_name == "sports_intelligence" or "classification" in d or "structured_data" in d:
        query = d.get("query", "match")
        status = d.get("status", "")
        if "UNAVAILABLE" in status or not d.get("success"):
            return f"Boss, {query} ke liye verified live sports score abhi confirm nahi ho paya."
        
        # Check if live score records exist
        records = d.get("structured_data", {}).get("records", [])
        if records:
            first_rec = records[0]
            summary_text = first_rec.get("summary") or first_rec.get("score") or str(first_rec)
            return sanitize_speech_text(f"Boss, {query} ka latest verified update ye hai: {summary_text}.")
        
        results = d.get("results", [])
        if results:
            snippet = results[0].get("snippet") or results[0].get("title", "")
            return sanitize_speech_text(f"Boss, {query} ka latest update: {snippet[:120]}.")
        return f"Boss, {query} ka latest sports data check kar liya hai."

    # 3. WhatsApp call / message formatting
    if tool_name.startswith("whatsapp") or d.get("action", "").startswith("whatsapp"):
        act = d.get("action", "")
        status = d.get("status", "")
        recipient = d.get("recipient") or d.get("contact") or ""
        
        if "call" in act or "CALL" in status:
            if status == "CALL_UI_OPEN":
                return f"Boss, WhatsApp mein {recipient} ki call window khul gayi hai, lekin actual outgoing call abhi confirm nahi hui."
            if status == "CONFIRMATION_REQUIRED":
                return f"Boss, {recipient} ko WhatsApp call lagane ke liye confirmation chahiye. Confirm karo."
            if status == "AMBIGUOUS_CONTACT":
                return f"Boss, {recipient} ke naam se multiple contacts hain. Kisko call karna hai?"
            if status == "RINGING_CONFIRMED" or d.get("call_phase") == "RINGING":
                return f"Boss, {recipient} ko WhatsApp call connect ho rahi hai, ringing confirm hui."
            if not d.get("success") and not d.get("verified"):
                return f"Boss, WhatsApp call start karne ki koshish hui, lekin outgoing call confirm nahi hui."

        if "message" in act:
            if d.get("success") and d.get("verified"):
                return f"Boss, {recipient} ko WhatsApp message send ho gaya."
            if status == "CONFIRMATION_REQUIRED":
                return f"Boss, {recipient} ko message bhejne ke liye confirm karo."
            return f"Boss, WhatsApp message send nahi ho saka."

    # 4. College / academic formatting
    if tool_name.startswith("college") or "attendance" in d:
        if d.get("spoken_summary"):
            return sanitize_speech_text(str(d["spoken_summary"]))
        overall = d.get("overall_percentage")
        if overall is not None:
            prov = d.get("provenance", "USER_REPORTED")
            return f"Boss, aapki overall college attendance {overall}% hai ({prov})."

    # 5. Clean message fallback
    if "message" in d:
        msg = str(d["message"]).strip()
        if not (msg.startswith("{") and msg.endswith("}")):
            return sanitize_speech_text(msg)

    # 6. Generic success/failure fallback without dumping dictionary keys
    success = d.get("success", True)
    if success:
        return f"Boss, {tool_name or 'Action'} complete ho gaya."
    else:
        reason = d.get("error") or d.get("reason") or "unspecified error"
        return f"Boss, {tool_name or 'Action'} execute nahi hua: {reason}."
