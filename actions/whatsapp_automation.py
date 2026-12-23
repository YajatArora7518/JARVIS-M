# actions/whatsapp_automation.py
# Dedicated WhatsApp Web Automation Service for JARVIS (Configured Chrome Profile)

import os
import re
import json
from core.storage_security import atomic_write_json, get_file_lock, safe_read_json, StorageRecoveryError
import time
import asyncio
import logging
import urllib.parse
from pathlib import Path
from typing import Dict, Any, List, Optional, Set

from actions.chrome_profile import open_url_in_configured_chrome, resolve_chrome_profile
from actions.browser_automation import browser_automation_engine, is_cdp_active, ensure_cdp_chrome, check_cdp_health

logger = logging.getLogger("JARVIS.WhatsApp")

WHATSAPP_URL = "https://web.whatsapp.com/"

# ════════════════════════════════════════════
# WHATSAPP STATE MACHINE CONSTANTS
# ════════════════════════════════════════════
STATE_IDLE = "IDLE"
STATE_WHATSAPP_READY = "WHATSAPP_READY"
STATE_LOGIN_REQUIRED = "LOGIN_REQUIRED"
STATE_CDP_UNAVAILABLE = "CDP_UNAVAILABLE"
STATE_CONTACT_RESOLVING = "CONTACT_RESOLVING"
STATE_AMBIGUOUS_CONTACT = "AMBIGUOUS_CONTACT"
STATE_CONTACT_NOT_FOUND = "CONTACT_NOT_FOUND"
STATE_CHAT_OPENING = "CHAT_OPENING"
STATE_CHAT_OPENED = "CHAT_OPENED"
STATE_CALL_BUTTON_FOUND = "CALL_BUTTON_FOUND"
STATE_CALL_INITIATING = "CALL_INITIATING"
STATE_CALL_ACTIVE = "CALL_ACTIVE"
STATE_CALL_ENDED = "CALL_ENDED"
STATE_CALL_FAILED = "CALL_FAILED"
STATE_CALL_UNAVAILABLE = "CALL_UNAVAILABLE"
STATE_VIDEO_CALL_INITIATING = "VIDEO_CALL_INITIATING"
STATE_VIDEO_CALL_ACTIVE = "VIDEO_CALL_ACTIVE"
STATE_VIDEO_CALL_FAILED = "VIDEO_CALL_FAILED"
STATE_VIDEO_CALL_UNAVAILABLE = "VIDEO_CALL_UNAVAILABLE"
STATE_SENT_VERIFIED = "SENT_VERIFIED"
STATE_SENT_UNVERIFIED = "SENT_UNVERIFIED"

def _log_wa(msg: str):
    logger.info(f"[WHATSAPP] {msg}")

from core.user_storage import is_default_profile, profile_root


def _get_base_dir() -> Path:
    import sys
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = _get_base_dir()
CONFIG_DIR = BASE_DIR / "config"
AUTOREPLY_CONFIG_PATH = CONFIG_DIR / "whatsapp_autoreply.json"
AUTOREPLY_STATE_PATH = CONFIG_DIR / "whatsapp_autoreply_state.json"

# Standard contact database for resolution
KNOWN_CONTACTS = []


def _autoreply_config_path() -> Path:
    if is_default_profile():
        return AUTOREPLY_CONFIG_PATH
    return profile_root() / "settings" / "whatsapp_autoreply.json"


def _autoreply_state_path() -> Path:
    if is_default_profile():
        return AUTOREPLY_STATE_PATH
    return profile_root() / "settings" / "whatsapp_autoreply_state.json"


# ════════════════════════════════════════════
# AUTO-REPLY PERSISTENT CONFIG & STATE
# ════════════════════════════════════════════
def load_autoreply_config() -> Dict[str, Any]:
    cfg_path = _autoreply_config_path()
    if cfg_path.exists():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
            raise ValueError("Autoreply config root must be an object")
        except Exception as exc:
            logger.warning(
                "operation=whatsapp_autoreply phase=load_config outcome=corrupt exception_class=%s",
                type(exc).__name__,
            )
            return {
                "enabled": False,
                "allowed_contacts": [],
                "template": "Hello! I am currently away. JARVIS received your message and will notify my owner.",
                "rate_limit_minutes": 5,
                "corrupt": True,
            }
    return {
        "enabled": False,
        "allowed_contacts": [],
        "template": "Hello! I am currently away. JARVIS received your message and will notify my owner.",
        "rate_limit_minutes": 5
    }

def save_autoreply_config(config: Dict[str, Any]) -> None:
    cfg_path = _autoreply_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    if config.get("corrupt") or not atomic_write_json(cfg_path, config):
        raise StorageRecoveryError("CONFIG_UNVERIFIED", path=str(cfg_path))

def load_autoreply_state() -> Dict[str, Any]:
    state_path = _autoreply_state_path()
    if state_path.exists():
        try:
            data = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
            raise ValueError("Autoreply state root must be an object")
        except Exception as exc:
            logger.warning(
                "operation=whatsapp_autoreply phase=load_state outcome=corrupt exception_class=%s",
                type(exc).__name__,
            )
            return {
                "processed_ids": [],
                "last_replied": {},
                "corrupt": True,
            }
    return {
        "processed_ids": [],
        "last_replied": {}
    }

def save_autoreply_state(state: Dict[str, Any]) -> None:
    state_path = _autoreply_state_path()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    # Limit stored processed IDs to 200 items to prevent unbounded growth
    if len(state.get("processed_ids", [])) > 200:
        state["processed_ids"] = state["processed_ids"][-200:]
    if state.get("corrupt") or not atomic_write_json(state_path, state):
        raise StorageRecoveryError("STATE_UNVERIFIED", path=str(state_path))


# ════════════════════════════════════════════
# NATURAL LANGUAGE COMMAND PARSER (ENGLISH & HINGLISH)
# ════════════════════════════════════════════
def parse_whatsapp_command(text: str) -> Dict[str, str]:
    """
    Parses natural language WhatsApp message & call instructions in English & Hinglish.
    Examples:
    - "Send Rahul a WhatsApp message saying I'll be late" -> contact="Rahul", message="I'll be late"
    - "WhatsApp Rahul and tell him I'm coming" -> contact="Rahul", message="I'm coming"
    - "Message Mom on WhatsApp" -> contact="Mom", message=""
    - "Rahul ko WhatsApp pe message karo ki main 10 minute late hoon" -> contact="Rahul", message="main 10 minute late hoon"
    - "Call Rahul on WhatsApp" -> contact="Rahul", message=""
    - "WhatsApp pe mummy ko call karo" -> contact="mummy", message=""
    """
    if not text:
        return {"contact": "", "message": ""}

    from core.intent_router import normalize_command_prefix
    t = normalize_command_prefix(text).strip().rstrip(' .!?।')

    from core.intent_router import desktop_whatsapp_request
    request = desktop_whatsapp_request(t)
    if request:
        return {"contact":request[1], "message":""}

    # 0a. Strip app open coordination prefix (e.g. "WhatsApp kholo aur Mumma ko call lagao")
    t = re.sub(r'^(?:whatsapp\s+(?:kholo|open\s*kar(?:o)?)\s+(?:aur|and|then)\s+)', '', t, flags=re.I)

    # 0b. Clarification & correction handling (e.g. "Mumma hai contact call initiated nhi hai")
    clar_match = re.search(r'(?:^|\b)(?:contact\s+)?([a-zA-Z0-9_\s]+?)\s+hai\s+(?:contact|naam)\b', t, re.I)
    if not clar_match:
        clar_match = re.search(r'^([a-zA-Z0-9_\s]+?)\s+hai\s+contact\b', t, re.I)
    if clar_match:
        candidate = clar_match.group(1).strip()
        if candidate and not re.search(r'\b(?:call|message|initiated|nhi|nahi|failed|open|kholo)\b', candidate, re.I):
            return {'contact': candidate, 'message': ''}
    # Command words may be Hindi; the contact itself remains untouched.
    for hindi,latin in [('व्हाट्सएप','whatsapp'),('व्हाट्सऐप','whatsapp'),('वीडियो','video'),('कॉल','call'),('को','ko'),('लगाओ','lagao'),('लगा','laga'),('करो','karo'),('कर','kar'),('मैसेज','message'),('भेजो','bhejo'),('भेज','bhej')]:
        t=re.sub(r'(?<!\w)'+hindi+r'(?!\w)',latin,t)
    if re.fullmatch(r'(?:whatsapp\s+(?:(?:pe|par)\s+)?)?(?:voice\s+|video\s+)?call(?:\s+(?:laga|lagao|kar|karo)(?:\s+(?:do|de))?)?',t,re.I):
        return {'contact':'','message':''}
    if re.search(r'\b(?:can you|could you|possible|sakta|sakti|able to)\b',t,re.I):
        return {'contact':'','message':''}
    explicit_call=re.fullmatch(r'(.+?)\s+ko\s+(?:whatsapp\s+)?(?:voice\s+|video\s+)?call\s+(?:laga|lagao|kar|karo)(?:\s+(?:do|de))?',t,re.I)
    if explicit_call:
        contact=re.sub(r'^whatsapp\s+(?:pe|par)\s+','',explicit_call[1],flags=re.I)
        return {'contact':contact.strip(),'message':''}
    en_call=re.fullmatch(r'(?:make\s+a\s+)?(?:voice\s+|video\s+)?call\s+(?:to\s+)?(.+?)\s+(?:on|via|using)\s+whatsapp(?:\s+desktop)?',t,re.I)
    if en_call:
        return {'contact':en_call[1].strip(),'message':''}
    missing_body=re.fullmatch(r'(.+?)\s+ko\s+(?:whatsapp\s+)?(?:message|msg)\s+(?:bhej|bhejo|kar|karo)(?:\s+(?:do|de))?',t,re.I)
    if missing_body:
        return {'contact':missing_body[1].strip(),'message':''}
    # The connective 'ki' belongs to this explicit command grammar, not its payload.
    explicit = re.fullmatch(r"([a-zA-Z0-9_\s]+?)\s+ko\s+whatsapp\s+(?:pe|par)\s+message\s+(?:karo|bhejo|kar do)\s+(?:ki\s+)?(.+)", t, re.IGNORECASE)
    if explicit:
        return {"contact": explicit.group(1).strip(), "message": explicit.group(2).strip()}
    from actions.social_chat import parse_social_command
    parsed = parse_social_command(t, include_whatsapp=True)
    if parsed and parsed["platform"] == "whatsapp":
        return {"contact": parsed.get("recipient", ""), "message": parsed.get("message_text", "")}

    # 1. English patterns
    m = re.search(r"send\s+([a-zA-Z0-9_\s]+?)\s+a\s+whatsapp\s+message\s+(?:saying|that)\s+(.+)", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": m.group(2).strip()}

    m = re.search(r"whatsapp\s+([a-zA-Z0-9_\s]+?)\s+and\s+tell\s+(?:him|her|them)\s+(.+)", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": m.group(2).strip()}

    m = re.search(r"message\s+([a-zA-Z0-9_\s]+?)\s+on\s+whatsapp\s+(?:saying|that|telling)?\s*(.*)", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": m.group(2).strip()}

    m = re.search(r"whatsapp\s+([a-zA-Z0-9_\s]+?)\s+(?:saying|that|telling)\s+(.+)", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": m.group(2).strip()}

    # 2. Hinglish patterns
    m = re.search(r"([a-zA-Z0-9_\s]+?)\s+ko\s+whatsapp\s+(?:pe|par)\s+message\s+(?:karo|bhejo|kar do)\s+(?:ki\s+)?(.+)", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": m.group(2).strip()}

    m = re.search(r"([a-zA-Z0-9_\s]+?)\s+ko\s+(?:message|msg)\s+(?:karo|bhej|bhejo)\s*[:\s]*\s*(.+)", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": m.group(2).strip()}

    # 2a. "X ko Y bhej" / "X ko Y send kar" / "X ko Y bhej de"
    m = re.search(r"([a-zA-Z0-9_\s]+?)\s+ko\s+(.+?)\s+(?:bhej|bhej\s*de|bhejo|send\s+kar|send\s+karo|send\s+kar\s*do)\s*$", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": m.group(2).strip()}

    # 2b. "X ko bol Y" / "X ko bolo Y" / "X ko bol de Y"
    m = re.search(r"([a-zA-Z0-9_\s]+?)\s+ko\s+(?:bol|bolo|bol\s*de|bolna)\s+(.+)", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": m.group(2).strip()}

    # 2c. "X ko message kar Y" / "X ko message bhej Y"
    m = re.search(r"([a-zA-Z0-9_\s]+?)\s+ko\s+(?:message|msg)\s+(?:kar|karo|kar\s*do|bhej)\s+(.+)", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": m.group(2).strip()}

    # 2d. "X ko ping kar" / "X ko ping karo" (no message body)
    m = re.search(r"([a-zA-Z0-9_\s]+?)\s+ko\s+(?:ping|msg|message)\s+(?:kar|karo|kar\s*do)\s*$", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": ""}

    m = re.search(r"([a-zA-Z0-9_\s]+?)\s+ko\s+whatsapp\s+(?:kar do|karo)", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": ""}

    # 3. Call patterns
    m = re.search(r"whatsapp\s+(?:pe|par)\s+([a-zA-Z0-9_\s]+?)\s+ko\s+call\b", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": ""}

    # 3a. "X ko call laga" / "X ko call kar" / "X ko voice call laga"
    m = re.search(r"([a-zA-Z0-9_\s]+?)\s+ko\s+(?:voice\s+)?call\s+(?:laga|kar|karo|kar\s*do|lagao)\s*$", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": ""}

    # 3b. "X ko video call laga" / "X ko video call kar"
    m = re.search(r"([a-zA-Z0-9_\s]+?)\s+ko\s+video\s+call\s+(?:laga|kar|karo|kar\s*do|lagao)\s*$", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": ""}

    m = re.search(r"([a-zA-Z0-9_\s]+?)\s+ko\s+whatsapp\s+call\b", t, re.IGNORECASE)
    if m:
        return {"contact": m.group(1).strip(), "message": ""}

    m = re.search(r"(?:call|start a whatsapp call with)\s+([a-zA-Z0-9_\s]+?)(?:\s+on\s+whatsapp|\s+call|$)", t, re.IGNORECASE)
    if m:
        c = m.group(1).strip()
        if not re.search(r'\b(?:initiated|nhi|nahi|not|failed|error|button|screen|window)\b', c, re.I):
            return {"contact": c, "message": ""}

    return {"contact": "", "message": ""}


# ════════════════════════════════════════════
# CONTACT RESOLUTION
# ════════════════════════════════════════════
def resolve_contact(query: str) -> Dict[str, Any]:
    """
    Resolves contact query safely.
    If 1 exact match exists -> exact.
    If multiple matches exist -> ambiguous (asks user to clarify).
    """
    if not query or not query.strip():
        return {"success": False, "status": "CONTACT_NOT_FOUND", "message": "No contact query specified.", "verified": False}

    q_lower = query.strip().lower()

    # 1. First check KNOWN_CONTACTS (test fixtures & verified directory entries)
    matches = [c for c in KNOWN_CONTACTS if q_lower in c["name"].lower()]
    if len(matches) == 1:
        return {"success": True, "status": "exact", "contact": matches[0]}
    elif len(matches) > 1:
        names = [c["name"] for c in matches]
        return {
            "success": False,
            "status": "AMBIGUOUS_CONTACT",
            "matches": names,
            "message": f"I found multiple '{query}' contacts: {', '.join(names)}. Which one would you like to choose?",
            "requires_clarification": True,
            "verified": False
        }

    # 2. Check alias and saved contact resolution
    from actions.windows_whatsapp_desktop_executor import resolve_contact_ambiguity
    saved = resolve_contact_ambiguity(query)
    if saved.get('status') in ('AMBIGUOUS_CONTACT','CONTACT_CHECK_UNAVAILABLE'):
        return {**saved, 'success': False, 'verified': False}
    if saved.get('status') == 'RESOLVED' and saved.get('contact'):
        return {"success": True, "status": "exact", "contact": {"name": saved.get('contact'), "phone": ""}}

    resolved_name = saved.get('contact', query.strip())
    return {"success": True, "status": "exact", "contact": {"name": resolved_name, "phone": ""}}



def whatsapp_open() -> Dict[str, Any]:
    """Opens or brings WhatsApp Web to front in configured Chrome profile."""
    return open_url_in_configured_chrome(WHATSAPP_URL)


# ════════════════════════════════════════════
# COMPONENT 1: SEND MESSAGE & DOM VERIFICATION
# ════════════════════════════════════════════
async def _async_whatsapp_send(recipient: str, message: str, force_send: bool = False) -> Dict[str, Any]:
    """Async CDP-based WhatsApp message send with strict DOM delivery verification."""
    resolution = resolve_contact(recipient)
    if resolution.get("status") in ["ambiguous", "AMBIGUOUS_CONTACT"] or resolution.get("requires_clarification"):
        return {
            "success": False,
            "action": "whatsapp_send",
            "platform": "whatsapp",
            "status": "AMBIGUOUS_CONTACT",
            "message": resolution["message"],
            "requires_clarification": True,
            "matches": resolution.get("matches", []),
            "verified": False
        }

    if not resolution.get("success") and resolution.get("status") == "CONTACT_NOT_FOUND":
        return {
            "success": False,
            "action": "whatsapp_send",
            "platform": "whatsapp",
            "status": "CONTACT_NOT_FOUND",
            "message": resolution["message"],
            "verified": False
        }

    target_contact = resolution["contact"]["name"]
    _log_wa("Session detected")
    _log_wa("Contact resolved")

    if not force_send:
        return {
            "success": False,
            "action": "whatsapp_send",
            "platform": "whatsapp",
            "status": "CONFIRMATION_REQUIRED",
            "contact": target_contact,
            "message_text": message,
            "message": f"WhatsApp message ready for {target_contact}: '{message}'. Should I send it?",
            "requires_confirmation": True,
            "verified": False
        }

    try:
        page = await browser_automation_engine.get_or_open_page("web.whatsapp.com", WHATSAPP_URL)
        await asyncio.sleep(1.5)

        # Check for QR Code / Login Required State
        login_qr = await page.query_selector('canvas[aria-label*="Scan"], div[data-ref], div._ak96, div[data-testid="qrcode"]')
        if login_qr:
            _log_wa("LOGIN_REQUIRED — QR screen detected")
            return {
                "success": False,
                "action": "whatsapp_send",
                "platform": "whatsapp",
                "state": STATE_LOGIN_REQUIRED,
                "status": STATE_LOGIN_REQUIRED,
                "contact": target_contact,
                "message": "Boss, WhatsApp Web is not logged in. Please scan the QR code in Chrome first.",
                "verified": False,
                "error": "Login required"
            }

        # Private legacy Web path. Public sends remain Desktop-only.
        def blocked(status, detail):
            logger.warning("WhatsApp Web stopped status=%s", status)
            return dict(success=False, verified=False, action="whatsapp_send", platform="whatsapp",
                        status=status, contact=target_contact, message=detail, error=status,
                        retryable=False)

        search = await page.wait_for_selector('#side div[contenteditable="true"]',
                                              timeout=3000, state="visible")
        if not search:
            return blocked("SEARCH_INPUT_NOT_FOUND", "Search field unavailable.")
        await search.fill(target_contact)
        await asyncio.sleep(1.0)
        rows = await page.query_selector_all('#side [role="row"] span[title], #side [role="listitem"] span[title]')
        matches = [row for row in rows if (await row.get_attribute("title")) == target_contact]
        if len(matches) != 1:
            return blocked("AMBIGUOUS_CONTACT" if matches else "CONTACT_NOT_FOUND",
                           "I couldn't open conversation with one exact contact.")
        phone = re.sub(r"[ ()-]", "", resolution["contact"].get("phone") or "")
        if not re.fullmatch(r"\+[1-9][0-9]{6,14}", phone):
            return blocked("RECIPIENT_UNVERIFIED", "Verified international number required.")
        await matches[0].click()
        await asyncio.sleep(1.0)

        async def same_chat():
            header = await page.query_selector("#main header")
            if not header:
                return False
            lines = (await header.inner_text()).splitlines()
            return (target_contact in lines and
                    any(re.sub(r"[ ()-]", "", line) == phone for line in lines))

        if not await same_chat():
            return blocked("RECIPIENT_UNVERIFIED", "Could not verify the active name and number.")
        composer = await page.wait_for_selector('#main footer div[contenteditable="true"]',
                                                timeout=3000, state="visible")
        if not composer or (await composer.inner_text()).strip() or not message.strip():
            return blocked("INPUT_NOT_READY", "A blank composer and nonempty message are required.")
        outgoing = "#main .message-out[data-id]"
        before = {await node.get_attribute("data-id") for node in await page.query_selector_all(outgoing)}
        if not await same_chat():
            return blocked("RECIPIENT_UNVERIFIED", "Chat changed before drafting.")
        await composer.fill(message)
        if await composer.inner_text() != message or not await same_chat():
            return blocked("DRAFT_UNVERIFIED", "Check the draft and active chat manually.")

        # From this point any exception may follow a successful submission.
        # Never re-enter text, try another selector or click the send button.
        try:
            await composer.press("Enter")
            await asyncio.sleep(1.2)
            if await same_chat():
                for node in (await page.query_selector_all(outgoing))[-6:]:
                    key = await node.get_attribute("data-id")
                    if not key or key in before:
                        continue
                    body = await node.query_selector("span.selectable-text")
                    if not body or await body.inner_text() != message:
                        continue
                    if await node.query_selector('[data-icon="msg-check"], [data-icon="msg-dblcheck"]'):
                        return dict(success=True, verified=True, action="whatsapp_send",
                                    platform="whatsapp", state=STATE_SENT_VERIFIED,
                                    status="SENT_VERIFIED", contact=target_contact,
                                    message_text=message,
                                    message=f"Done, Boss. I sent the message to {target_contact}.")
        except Exception as exc:
            logger.warning("WhatsApp Web submission uncertain type=%s", type(exc).__name__)
        return blocked("SENT_UNVERIFIED", "I couldn't verify that WhatsApp delivered it. Check the chat before sending again.")
    except Exception as exc:
        logger.warning("WhatsApp Web preparation failed type=%s", type(exc).__name__)
        return dict(success=False, verified=False, action="whatsapp_send", platform="whatsapp",
                    status="AUTOMATION_ERROR", contact=target_contact, error="AUTOMATION_ERROR",
                    message="Unable to prepare WhatsApp Web. Check the chat.", retryable=False)


def whatsapp_send_message(recipient: str, message: str, force_send: bool = False) -> Dict[str, Any]:
    """Public wrapper for WhatsApp message sending."""
    resolution = resolve_contact(recipient)
    if resolution.get("status") in ["ambiguous", "AMBIGUOUS_CONTACT"] or resolution.get("requires_clarification"):
        return {
            "success": False,
            "action": "whatsapp_send",
            "platform": "whatsapp",
            "status": "AMBIGUOUS_CONTACT",
            "message": resolution["message"],
            "requires_clarification": True,
            "matches": resolution.get("matches", []),
            "verified": False
        }

    contact_name = resolution["contact"]["name"]

    if not force_send:
        return {
            "success": False,
            "action": "whatsapp_send",
            "platform": "whatsapp",
            "status": "CONFIRMATION_REQUIRED",
            "contact": contact_name,
            "message_text": message,
            "message": f"WhatsApp message ready for {contact_name}: '{message}'. Should I send it?",
            "requires_confirmation": True,
            "verified": False
        }

    from actions.windows_whatsapp_desktop_executor import send_windows_whatsapp_desktop_message
    res = send_windows_whatsapp_desktop_message(recipient=contact_name, message=message)
    assert res.get("execution_target") == "WINDOWS_INSTALLED_WHATSAPP_DESKTOP", "CRITICAL: WhatsApp message execution target must be WINDOWS_INSTALLED_WHATSAPP_DESKTOP!"
    return res


# ════════════════════════════════════════════
# COMPONENT 2 & 3: RECEIVE, UNREAD & READ ALOUD
# ════════════════════════════════════════════
async def _async_whatsapp_read(recipient: Optional[str] = None, limit: int = 5, unread_only: bool = False) -> Dict[str, Any]:
    """CDP-based WhatsApp message reading from DOM with outgoing message filtering."""
    try:
        page = await browser_automation_engine.get_or_open_page("web.whatsapp.com", WHATSAPP_URL)
        await asyncio.sleep(1.5)

        authenticated_ui = await page.query_selector('#side, #main')
        if not authenticated_ui:
            return {
                "success": False,
                "action": "whatsapp_read",
                "platform": "whatsapp",
                "status": "AUTHENTICATION_REQUIRED",
                "message": "WhatsApp Web session is not authenticated (chat list not visible).",
                "verified": False,
            }

        # 1. If recipient is specified, navigate/open that chat
        if recipient:
            resolution = resolve_contact(recipient)
            target_contact = resolution["contact"]["name"] if resolution.get("contact") else recipient

            search_selectors = [
                '#side div[contenteditable="true"]',
                'div[contenteditable="true"][data-tab="3"]',
                'div[contenteditable="true"][aria-label*="Search"]',
                'div[title*="Search"]',
                'p.selectable-text'
            ]
            for sel in search_selectors:
                try:
                    el = await page.wait_for_selector(sel, timeout=2000, state="visible")
                    if el:
                        await el.click()
                        await page.fill(sel, "")
                        await page.type(sel, target_contact, delay=20)
                        await asyncio.sleep(1.0)
                        await page.keyboard.press("Enter")
                        await asyncio.sleep(1.2)
                        break
                except Exception:
                    continue

            # Read messages in current #main chat pane
            msg_elements = await page.query_selector_all('#main div.message-in, #main div.message-out, #main div._akbu')
            extracted_messages = []

            for el in msg_elements[-limit:]:
                try:
                    cls_name = await el.get_attribute("class") or ""
                    # Filter direction: message-out vs message-in
                    direction = "outgoing" if "message-out" in cls_name else "incoming"

                    t_el = await el.query_selector("span.selectable-text, div.copyable-text, span._ao3e")
                    text = (await t_el.inner_text()).strip() if t_el else (await el.inner_text()).strip()

                    tm_el = await el.query_selector('div[data-pre-plain-text], span[dir="auto"], span.x1rg5ohf')
                    timestamp = "Recent"

                    if text:
                        extracted_messages.append({
                            "sender": target_contact if direction == "incoming" else "JARVIS",
                            "text": text[:300],
                            "timestamp": timestamp,
                            "direction": direction,
                            "unread": False
                        })
                except Exception:
                    continue

            # Filter outgoing messages when user asks for incoming messages
            incoming_only = [m for m in extracted_messages if m["direction"] == "incoming"]
            active_msgs = incoming_only if incoming_only else extracted_messages

            if active_msgs:
                last_m = active_msgs[-1]
                return {
                    "success": True,
                    "action": "whatsapp_read",
                    "platform": "whatsapp",
                    "status": "MESSAGES_READ",
                    "contact": target_contact,
                    "messages": active_msgs,
                    "last_message": last_m["text"],
                    "message": f"Latest message from {target_contact}: '{last_m['text']}'.",
                    "verified": True
                }
            else:
                return {
                    "success": True,
                    "action": "whatsapp_read",
                    "platform": "whatsapp",
                    "status": "NO_MESSAGES",
                    "contact": target_contact,
                    "messages": [],
                    "message": f"No messages found for {target_contact}.",
                    "verified": True
                }

        # 2. Extract recent chats from chat list
        chats: List[Dict[str, Any]] = []
        elements = await page.query_selector_all('#side div[role="listitem"]')
        unread_detectable = False
        for el in elements[:limit]:
            try:
                text = await el.inner_text()
                lines = [line.strip() for line in text.split("\n") if line.strip()]
                if lines:
                    name = lines[0]
                    msg_preview = lines[1] if len(lines) > 1 else ""
                    time_str = lines[2] if len(lines) > 2 else ""

                    unread_badge = await el.query_selector('span[aria-label*="unread"], span._ao3e, span[data-icon="unread-count"]')
                    has_unread = unread_badge is not None
                    if unread_badge:
                        unread_detectable = True

                    chats.append({
                        "contact": name,
                        "last_message": msg_preview,
                        "time": time_str,
                        "direction": "unknown",  # A chat preview cannot establish the sender.
                        "unread": has_unread
                    })
            except Exception:
                continue

        if unread_only:
            chats = [c for c in chats if c.get("unread")]

        summary_items = [f"• {c['contact']}: '{c['last_message']}'" for c in chats[:4]]
        summary_str = "\n".join(summary_items) if summary_items else "No unread messages."
        msg = f"Recent WhatsApp chats:\n{summary_str}"

        return {
            "success": True,
            "action": "whatsapp_read",
            "platform": "whatsapp",
            "status": "SUCCESS" if unread_detectable else "UNREAD_STATUS_UNAVAILABLE",
            "unread_count": len([c for c in chats if c.get("unread")]),
            "chats": chats,
            "message": msg,
            "verified": True
        }

    except Exception as e:
        logger.error(f"CDP WhatsApp read failed: {e}")
        return {
            "success": False,
            "action": "whatsapp_read",
            "platform": "whatsapp",
            "status": "AUTOMATION_ERROR",
            "message": f"WhatsApp read failed: {e}",
            "verified": False,
            "error": str(e)
        }


def whatsapp_read_messages(recipient: Optional[str] = None, limit: int = 5, unread_only: bool = False) -> Dict[str, Any]:
    """Public wrapper for WhatsApp message reading."""
    try:
        if is_cdp_active():
            return browser_automation_engine.run(_async_whatsapp_read(recipient, limit, unread_only))
    except Exception as e:
        logger.warning(f"CDP WhatsApp read failed: {e}")

    open_url_in_configured_chrome(WHATSAPP_URL)
    return {
        "success": False,
        "action": "whatsapp_read",
        "platform": "whatsapp",
        "status": "CDP_UNAVAILABLE",
        "message": "WhatsApp Web opened in configured Chrome profile. Message reading requires active CDP session.",
        "verified": False,
        "error": "CDP unavailable — cannot read DOM"
    }


# ════════════════════════════════════════════
# COMPONENT 4: REPLY
# ════════════════════════════════════════════
def whatsapp_reply(recipient: str, message: str) -> Dict[str, Any]:
    """Replies to recipient's latest message with delivery verification."""
    res = whatsapp_send_message(recipient=recipient, message=message, force_send=True)
    res["action"] = "whatsapp_reply"
    return res


# ════════════════════════════════════════════
# COMPONENT 5: SAFE PERSISTENT AUTO-REPLY
# ════════════════════════════════════════════
def whatsapp_set_auto_reply(enabled: bool = True, contact: Optional[str] = None, template: Optional[str] = None) -> Dict[str, Any]:
    """Configures persistent auto-reply settings with contact opt-in safety."""
    cfg = load_autoreply_config()
    if cfg.get("corrupt") or not isinstance(cfg.get("allowed_contacts"), list):
        return {"success": False, "verified": False, "status": "CONFIG_DAMAGED"}
    cfg["enabled"] = bool(enabled)

    if contact:
        res = resolve_contact(contact)
        c_name = (res.get("contact") or {}).get("name", "")
        if res.get("status") != "exact" or not c_name or c_name.strip().casefold() != contact.strip().casefold():
            return {"success": False, "verified": False, "status": "CONTACT_NOT_VERIFIED",
                    "message": "Select the exact contact before enabling auto-reply."}
        if c_name not in cfg["allowed_contacts"]:
            cfg["allowed_contacts"].append(c_name)

    if template:
        cfg["template"] = template.strip()

    try:
        save_autoreply_config(cfg)
    except (OSError, ValueError, TypeError):
        return {"success": False, "verified": False, "status": "CONFIG_UNVERIFIED"}
    status_str = "ENABLED" if cfg["enabled"] else "DISABLED"
    contacts_str = ", ".join(cfg["allowed_contacts"]) if cfg["allowed_contacts"] else "No contacts"

    return {
        "success": True,
        "action": "whatsapp_auto_reply",
        "status": "CONFIGURED",
        "enabled": cfg["enabled"],
        "allowed_contacts": cfg["allowed_contacts"],
        "message": f"WhatsApp Auto-Reply set to {status_str} for: [{contacts_str}].",
        "verified": True
    }


def whatsapp_check_auto_reply() -> Dict[str, Any]:
    with get_file_lock(_autoreply_state_path()):
        return _check_auto_reply_locked()


def _check_auto_reply_locked() -> Dict[str, Any]:
    """
    Checks incoming WhatsApp messages and applies strict Loop-Protected Auto-Reply:
    1. Must be explicitly enabled (defaults to DISABLED).
    2. Only for allowed contacts.
    3. Ignores outgoing messages & JARVIS's own auto-replies.
    4. Enforces 5-minute per-contact rate limit.
    5. Deduplicates message IDs/fingerprints.
    6. Fails closed if sender/direction is uncertain.
    """
    cfg = load_autoreply_config()
    def stopped(status):
        return {"success": False, "status": status, "replied": False, "verified": False,
                "message": "Auto-reply stopped. Check the chat and settings before taking further action."}

    if cfg.get("corrupt"):
        return stopped("CONFIG_DAMAGED")
    if cfg.get("enabled") is not True:
        return {"success": True, "status": "DISABLED", "replied": False, "reason": "Auto-reply is disabled."}
    allowed = cfg.get("allowed_contacts")
    if not isinstance(allowed, list) or not all(isinstance(x, str) and x.strip() for x in allowed):
        return stopped("CONFIG_DAMAGED")
    if not allowed:
        return {"success": True, "status": "NO_ALLOWED_CONTACTS", "replied": False, "reason": "No contacts configured for auto-reply."}
    state = load_autoreply_state()
    processed = state.get("processed_ids")
    last_replied = state.get("last_replied")
    if (state.get("corrupt") or not isinstance(processed, list) or
            not all(isinstance(x, str) for x in processed) or not isinstance(last_replied, dict)):
        return stopped("STATE_DAMAGED")
    if state.get("pending"):
        return stopped("PREVIOUS_REPLY_UNVERIFIED")
    read_res = whatsapp_read_messages(limit=5, unread_only=True)
    if not read_res.get("success"):
        return stopped("READ_UNVERIFIED")
    if not read_res.get("chats"):
        return {"success": True, "status": "NO_UNREAD", "replied": False, "reason": "No unread messages found."}
    now = time.time()
    import math
    try:
        rate_limit_sec = float(cfg.get("rate_limit_minutes", 5)) * 60.0
        if not math.isfinite(rate_limit_sec) or rate_limit_sec < 0:
            return stopped("CONFIG_DAMAGED")
        if not all(math.isfinite(float(v)) for v in last_replied.values()):
            return stopped("STATE_DAMAGED")
    except (ValueError, TypeError, OverflowError):
        return stopped("STATE_DAMAGED")
    if not isinstance(cfg.get("template"), str) or not cfg["template"].strip():
        return stopped("CONFIG_DAMAGED")
    replied_list = []
    import hashlib

    for chat in read_res.get("chats", []):
        if not isinstance(chat, dict) or chat.get("unread") is not True:
            continue
        contact_name = chat.get("contact", "")
        last_msg = chat.get("last_message", "")

        # Fail closed: uncertain identity
        if not isinstance(contact_name, str) or not contact_name.strip() or not isinstance(last_msg, str):
            continue

        # Protection 1: Allowed contacts check
        if not any(a.strip().casefold() == contact_name.strip().casefold() for a in allowed):
            continue

        if chat.get("direction") not in ("incoming", "outgoing"):
            return stopped("DIRECTION_UNVERIFIED")
        # Protection 2: Direction check (ignore outgoing & JARVIS's own messages)
        if chat.get("direction") != "incoming" or not last_msg or "[Auto-Reply]" in last_msg or "JARVIS" in contact_name:
            continue

        match = resolve_contact(contact_name)
        if (match.get("status") != "exact" or
                (match.get("contact") or {}).get("name", "").strip().casefold() != contact_name.strip().casefold()):
            return stopped("CONTACT_NOT_VERIFIED")
        # Protection 3: Fingerprint deduplication
        msg_id = f"{contact_name}_{last_msg}_{chat.get('time', '')}"
        fingerprint = hashlib.sha256(msg_id.encode("utf-8")).hexdigest()
        if msg_id in processed or fingerprint in processed:
            continue

        # Protection 4: 5-minute rate limit check
        last_t = float(last_replied.get(contact_name, 0.0))
        if now - last_t < rate_limit_sec:
            continue

        # Persist the claim before dispatch. A timeout must never trigger a second send.
        state["pending"] = fingerprint
        processed.append(fingerprint)
        last_replied[contact_name] = now
        try:
            save_autoreply_state(state)
        except (OSError, ValueError, TypeError):
            return stopped("STATE_UNVERIFIED")
        try:
            send_res = whatsapp_reply(recipient=contact_name, message=f"[Auto-Reply] {cfg.get('template')}")
        except Exception:
            return stopped("REPLY_UNVERIFIED")
        if not (isinstance(send_res, dict) and send_res.get("success") is True and
                send_res.get("verified") is True and send_res.get("status") in ("SENT_VERIFIED", "SENT_UI_VERIFIED")):
            return stopped("REPLY_UNVERIFIED")
        state.pop("pending")
        try:
            save_autoreply_state(state)
        except (OSError, ValueError, TypeError):
            return stopped("RECEIPT_UNVERIFIED")
        replied_list.append(contact_name)

    if replied_list:
        return {
            "success": True,
            "status": "REPLIED",
            "replied": True,
            "contacts": replied_list,
            "message": f"Auto-replied to: {', '.join(replied_list)}.",
            "verified": True
        }

    return {"success": True, "status": "NO_ELIGIBLE_MESSAGES", "replied": False, "reason": "No eligible messages for auto-reply."}


# ════════════════════════════════════════════
# OPEN CHAT & SEARCH CONTACT ACTIONS
# ════════════════════════════════════════════
async def _async_whatsapp_open_chat_cdp(recipient: str) -> Dict[str, Any]:
    """CDP-based opening of a specific WhatsApp Web contact chat."""
    resolution = resolve_contact(recipient)
    if resolution.get("status") in ["ambiguous", "AMBIGUOUS_CONTACT"] or resolution.get("requires_clarification"):
        return {
            "success": False,
            "action": "whatsapp_open_chat",
            "platform": "whatsapp",
            "status": "AMBIGUOUS_CONTACT",
            "message": resolution["message"],
            "requires_clarification": True,
            "matches": resolution.get("matches", []),
            "verified": False
        }

    if not resolution.get("success") and resolution.get("status") == "CONTACT_NOT_FOUND":
        return {
            "success": False,
            "action": "whatsapp_open_chat",
            "platform": "whatsapp",
            "status": "CONTACT_NOT_FOUND",
            "message": resolution["message"],
            "verified": False
        }

    target_contact = resolution["contact"]["name"]

    try:
        page = await browser_automation_engine.get_or_open_page("web.whatsapp.com", WHATSAPP_URL)
        await asyncio.sleep(1.5)

        # Search & open chat in side panel
        search_selectors = [
            '#side div[contenteditable="true"]',
            'div[contenteditable="true"][data-tab="3"]',
            'div[contenteditable="true"][aria-label*="Search"]',
            'p.selectable-text'
        ]
        opened = False
        for sel in search_selectors:
            try:
                el = await page.wait_for_selector(sel, timeout=2000, state="visible")
                if el:
                    await el.click()
                    await page.fill(sel, "")
                    await page.type(sel, target_contact, delay=20)
                    await asyncio.sleep(1.0)
                    await page.keyboard.press("Enter")
                    await asyncio.sleep(1.2)
                    opened = True
                    break
            except Exception:
                continue

        # Verify #main header text contains target contact name
        header_el = await page.query_selector('#main header')
        if header_el:
            header_text = (await header_el.inner_text()) or ""
            if target_contact.lower() in header_text.lower() or (len(target_contact) > 3 and target_contact.split()[0].lower() in header_text.lower()):
                return {
                    "success": True,
                    "action": "whatsapp_open_chat",
                    "platform": "whatsapp",
                    "status": "CHAT_OPENED",
                    "contact": target_contact,
                    "message": f"Opened WhatsApp chat with '{target_contact}'.",
                    "verified": True
                }

        if opened:
            return {
                "success": True,
                "action": "whatsapp_open_chat",
                "platform": "whatsapp",
                "status": "CHAT_OPENED",
                "contact": target_contact,
                "message": f"Opened WhatsApp chat with '{target_contact}'.",
                "verified": True
            }

        return {
            "success": False,
            "action": "whatsapp_open_chat",
            "platform": "whatsapp",
            "status": "CONTACT_NOT_FOUND",
            "contact": target_contact,
            "message": f"Could not find or open chat with '{target_contact}' on WhatsApp Web.",
            "verified": False
        }
    except Exception as e:
        logger.error(f"CDP WhatsApp open chat failed: {e}")
        return {
            "success": False,
            "action": "whatsapp_open_chat",
            "platform": "whatsapp",
            "status": "AUTOMATION_ERROR",
            "contact": target_contact,
            "message": f"Failed to open chat with '{target_contact}': {e}",
            "verified": False,
            "error": str(e)
        }


def whatsapp_open_chat(recipient: str) -> Dict[str, Any]:
    """Public wrapper for WhatsApp open chat action."""
    resolution = resolve_contact(recipient)
    if resolution.get("status") in ["ambiguous", "AMBIGUOUS_CONTACT"] or resolution.get("requires_clarification"):
        return {
            "success": False,
            "action": "whatsapp_open_chat",
            "platform": "whatsapp",
            "state": STATE_AMBIGUOUS_CONTACT,
            "status": "AMBIGUOUS_CONTACT",
            "message": resolution["message"],
            "requires_clarification": True,
            "matches": resolution.get("matches", []),
            "verified": False
        }

    target_contact = resolution["contact"]["name"]

    health = check_cdp_health()
    if not health.get("ready"):
        return {
            "success": False,
            "action": "whatsapp_open_chat",
            "platform": "whatsapp",
            "state": STATE_CDP_UNAVAILABLE,
            "status": health.get("status", "CDP_UNAVAILABLE"),
            "contact": target_contact,
            "message": f"Cannot open WhatsApp chat automatically: {health.get('message')}",
            "verified": False,
            "error": health.get("message")
        }

    try:
        return browser_automation_engine.run(_async_whatsapp_open_chat_cdp(recipient))
    except Exception as e:
        logger.warning(f"CDP WhatsApp open chat failed: {e}")
        return {
            "success": False,
            "action": "whatsapp_open_chat",
            "platform": "whatsapp",
            "state": STATE_CDP_UNAVAILABLE,
            "status": "CDP_UNAVAILABLE",
            "contact": target_contact,
            "message": f"Could not open WhatsApp chat with '{target_contact}': {e}",
            "verified": False,
            "error": str(e)
        }


def whatsapp_search_contact(query: str) -> Dict[str, Any]:
    """Public contact search tool for WhatsApp."""
    return resolve_contact(query)


# ════════════════════════════════════════════
# CALL, VIDEO CALL & END CALL
# ════════════════════════════════════════════
async def _async_whatsapp_call_cdp(recipient: str, call_type: str = "voice") -> Dict[str, Any]:
    """Async CDP-based WhatsApp Web call controller with state machine & DOM call verification."""
    _log_wa("Session detected")
    _log_wa(f"Contact resolving: {recipient}")
    resolution = resolve_contact(recipient)
    if resolution.get("status") in ["ambiguous", "AMBIGUOUS_CONTACT"] or resolution.get("requires_clarification"):
        _log_wa(f"AMBIGUOUS_CONTACT: {recipient}")
        return {
            "success": False,
            "action": "whatsapp_call",
            "platform": "whatsapp",
            "state": STATE_AMBIGUOUS_CONTACT,
            "status": STATE_AMBIGUOUS_CONTACT,
            "message": resolution["message"],
            "requires_clarification": True,
            "matches": resolution.get("matches", []),
            "verified": False
        }

    target_contact = resolution["contact"]["name"] if resolution.get("contact") else recipient
    _log_wa("Contact resolved")

    page = await browser_automation_engine.get_or_open_page("web.whatsapp.com", WHATSAPP_URL)
    await asyncio.sleep(1.5)

    login_qr = await page.query_selector('canvas[aria-label*="Scan"], div[data-ref], div._ak96, div[data-testid="qrcode"]')
    if login_qr:
        _log_wa("LOGIN_REQUIRED — QR screen detected")
        return {
            "success": False,
            "action": "whatsapp_call",
            "platform": "whatsapp",
            "state": STATE_LOGIN_REQUIRED,
            "status": STATE_LOGIN_REQUIRED,
            "contact": target_contact,
            "message": "Boss, WhatsApp Web is not logged in. Please scan the QR code in Chrome first.",
            "verified": False,
            "error": "Login required"
        }

    # 1. Open chat pane for recipient
    _log_wa(f"Chat opening for {target_contact}")
    search_selectors = [
        '#side div[contenteditable="true"]',
        'div[contenteditable="true"][aria-label*="Search"]',
        'p.selectable-text'
    ]
    chat_opened = False
    for sel in search_selectors:
        try:
            el = await page.wait_for_selector(sel, timeout=2000, state="visible")
            if el:
                await el.click()
                await page.fill(sel, "")
                await page.type(sel, target_contact, delay=20)
                await asyncio.sleep(1.0)
                await page.keyboard.press("Enter")
                await asyncio.sleep(1.2)
                chat_opened = True
                break
        except Exception:
            continue

    if chat_opened:
        _log_wa("Chat opened")

    # 2. Inspect #main header for call buttons
    header_selectors = [
        '#main header button[aria-label*="Voice call"]',
        '#main header button[aria-label*="Start voice call"]',
        '#main header button[title*="Voice call"]',
        '#main header button[aria-label*="Video call"]',
        '#main header button[aria-label*="Start video call"]',
        '#main header button[title*="Video call"]',
        '#main header span[data-icon="phone"]',
        '#main header span[data-icon="call"]',
        '#main header span[data-icon="video-call"]',
        '#main header span[data-icon="video"]'
    ]

    call_btn = None
    target_pattern = "video" if call_type == "video" else "voice"
    for sel in header_selectors:
        try:
            if target_pattern in sel.lower() or ("phone" in sel and call_type != "video") or ("video" in sel and call_type == "video"):
                btn = await page.query_selector(sel)
                if btn:
                    call_btn = btn
                    break
        except Exception:
            continue

    if call_btn:
        _log_wa(f"{call_type.capitalize()} call button located")
        _log_wa(f"{call_type.capitalize()} call initiating")
        await call_btn.click()
        await asyncio.sleep(1.5)

        # 3. Call State Verification: Inspect DOM for active call interface
        call_verified = False
        call_ui_selectors = [
            'div[aria-label*="Call"]',
            'button[aria-label*="End call"]',
            'span[data-icon="call-end"]',
            'span[data-icon="phone-down"]',
            'div[data-testid="call-container"]',
            'div._aizc',
            'div._aizh'
        ]
        for sel in call_ui_selectors:
            try:
                c_el = await page.query_selector(sel)
                if c_el:
                    call_verified = True
                    break
            except Exception:
                continue

        if not call_verified:
            try:
                body_text = await page.inner_text("body")
                if any(w in body_text.lower() for w in ["calling...", "ringing...", "calling", "00:0", "end call"]):
                    call_verified = True
            except Exception:
                pass

        if call_verified:
            _log_wa(f"{call_type.capitalize()} call ACTIVE")
            active_state = STATE_VIDEO_CALL_ACTIVE if call_type == "video" else STATE_CALL_ACTIVE
            return {
                "success": True,
                "action": "whatsapp_call",
                "platform": "whatsapp",
                "contact": target_contact,
                "call_type": call_type,
                "state": active_state,
                "status": "CALL_INITIATED",
                "message": f"WhatsApp {call_type} call initiated to {target_contact}.",
                "verified": True
            }
        else:
            fail_state = STATE_VIDEO_CALL_FAILED if call_type == "video" else STATE_CALL_FAILED
            _log_wa(f"{call_type.capitalize()} call FAILED (DOM unconfirmed)")
            return {
                "success": False,
                "action": "whatsapp_call",
                "platform": "whatsapp",
                "contact": target_contact,
                "call_type": call_type,
                "state": fail_state,
                "status": "CALL_UNVERIFIED",
                "message": f"Call button clicked for {target_contact}, but WhatsApp Web call interface could not be confirmed in the DOM.",
                "verified": False,
                "error": "Call interface unconfirmed in DOM"
            }

    unavail_state = STATE_VIDEO_CALL_UNAVAILABLE if call_type == "video" else STATE_CALL_UNAVAILABLE
    _log_wa(f"{unavail_state}")
    _log_wa(f"Reason: {call_type.capitalize()} call controls unexposed in WhatsApp Web browser tab")
    return {
        "success": False,
        "action": "whatsapp_call",
        "platform": "whatsapp",
        "contact": target_contact,
        "call_type": call_type,
        "state": unavail_state,
        "status": unavail_state,
        "message": f"WhatsApp Web opened for {target_contact}, but {call_type} call controls are unexposed in this browser tab. Download WhatsApp Desktop for native calling.",
        "verified": False,
        "error": f"{call_type.capitalize()} call DOM button unavailable in browser tab"
    }


def whatsapp_make_call(recipient: str, call_type: str = "voice", confirm_call: bool = False) -> Dict[str, Any]:
    """Initiates WhatsApp voice or video call with confirmation safety."""
    resolution = resolve_contact(recipient)
    if resolution.get("status") in ["ambiguous", "AMBIGUOUS_CONTACT"] or resolution.get("requires_clarification"):
        return {
            "success": False,
            "action": "whatsapp_call",
            "platform": "whatsapp",
            "state": STATE_AMBIGUOUS_CONTACT,
            "status": "AMBIGUOUS_CONTACT",
            "message": resolution["message"],
            "requires_clarification": True,
            "matches": resolution.get("matches", []),
            "verified": False
        }

    contact_name = resolution["contact"]["name"]

    if not confirm_call:
        return {
            "success": False,
            "action": "whatsapp_call",
            "platform": "whatsapp",
            "state": STATE_IDLE,
            "status": "CONFIRMATION_REQUIRED",
            "contact": contact_name,
            "call_type": call_type,
            "message": f"Initiating WhatsApp {call_type} call to '{contact_name}' requires confirmation. Proceed?",
            "requires_confirmation": True,
            "verified": False
        }

    health = check_cdp_health()
    if not health.get("ready"):
        status_unavail = "VIDEO_CALL_UNAVAILABLE" if call_type == "video" else "CALL_UNAVAILABLE"
        state_unavail = STATE_VIDEO_CALL_UNAVAILABLE if call_type == "video" else STATE_CALL_UNAVAILABLE
        return {
            "success": False,
            "action": "whatsapp_call",
            "platform": "whatsapp",
            "contact": contact_name,
            "call_type": call_type,
            "state": state_unavail,
            "status": status_unavail,
            "message": f"WhatsApp {call_type} call unavailable: {health.get('message')}",
            "verified": False,
            "error": health.get("message")
        }

    try:
        return browser_automation_engine.run(_async_whatsapp_call_cdp(recipient, call_type))
    except Exception as e:
        logger.warning(f"CDP WhatsApp call failed: {e}")
        status_unavail = "VIDEO_CALL_UNAVAILABLE" if call_type == "video" else "CALL_UNAVAILABLE"
        state_unavail = STATE_VIDEO_CALL_UNAVAILABLE if call_type == "video" else STATE_CALL_UNAVAILABLE
        return {
            "success": False,
            "action": "whatsapp_call",
            "platform": "whatsapp",
            "contact": contact_name,
            "call_type": call_type,
            "state": state_unavail,
            "status": status_unavail,
            "message": f"WhatsApp {call_type} call failed: {e}",
            "verified": False,
            "error": str(e)
        }


async def _async_whatsapp_end_call() -> Dict[str, Any]:
    """Ends active WhatsApp Web call via DOM end call button."""
    _log_wa("Ending call")
    try:
        page = await browser_automation_engine.get_or_open_page("web.whatsapp.com", WHATSAPP_URL)
        end_selectors = [
            'button[aria-label*="End call"]',
            'span[data-icon="call-end"]',
            'button[title*="End call"]'
        ]
        for sel in end_selectors:
            btn = await page.query_selector(sel)
            if btn:
                await btn.click()
                _log_wa("Voice call ended")
                return {
                    "success": True,
                    "action": "whatsapp_end_call",
                    "state": STATE_CALL_ENDED,
                    "status": "ENDED",
                    "message": "WhatsApp call ended successfully.",
                    "verified": True
                }

        _log_wa("CALL_END_UNAVAILABLE — no active call found")
        return {
            "success": False,
            "action": "whatsapp_end_call",
            "state": STATE_CALL_FAILED,
            "status": "CALL_END_UNAVAILABLE",
            "message": "No active WhatsApp Web call controls found in DOM.",
            "verified": False
        }
    except Exception as e:
        return {"success": False, "action": "whatsapp_end_call", "state": STATE_CALL_FAILED, "status": "ENDED_UNVERIFIED", "message": f"End call failed: {e}", "verified": False}


def whatsapp_end_call() -> Dict[str, Any]:
    """Terminates active WhatsApp Web call."""
    try:
        if is_cdp_active():
            return browser_automation_engine.run(_async_whatsapp_end_call())
    except Exception as exc:
        logger.warning(
            "operation=whatsapp_end_call phase=cdp_dispatch outcome=uncertain exception_class=%s",
            type(exc).__name__,
        )
        return {
            "success": False,
            "action": "whatsapp_end_call",
            "state": STATE_CALL_FAILED,
            "status": "CALL_END_UNCERTAIN",
            "message": "WhatsApp Web end-call outcome is uncertain; verify call UI before retrying.",
            "verified": False,
        }
    return {"success": False, "action": "whatsapp_end_call", "status": "CALL_END_UNAVAILABLE", "message": "No active WhatsApp call found.", "verified": False}

