# actions/whatsapp.py
# Unified WhatsApp Controller for JARVIS (Desktop-First, Web only on explicit request)

import logging
import time
from typing import Dict, Any, Optional

from actions.chrome_profile import open_url_in_chrome_profile, resolve_chrome_profile
from core.security import default_security_manager, RiskLevel

logger = logging.getLogger("JARVIS.WhatsApp")


def resolve_whatsapp_contact(query: str) -> Dict[str, Any]:
    """Resolves contact query safely."""
    from actions.whatsapp_automation import resolve_contact
    return resolve_contact(query)


def open_whatsapp_web_in_configured_profile(target_url: str = "https://web.whatsapp.com/") -> Dict[str, Any]:
    """Guarantees opening ONLY https://web.whatsapp.com/ inside the verified Chrome profile."""
    res = open_url_in_chrome_profile(profile_name="", url=target_url)
    if not res.get("success"):
        return {
            "success": False,
            "action": "open",
            "message": res.get("message", "Configured Chrome profile was not found."),
            "verified": False
        }
    return res


def whatsapp(
    action: Any = "open",
    contact: str = "",
    message: str = "",
    confirm_call: bool = False,
    force_send: bool = False,
    call_type: str = "voice",
    unread_only: bool = False,
    enabled: bool = True,
    template: Optional[str] = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Dedicated WhatsApp Controller for JARVIS.
    Actions: 'open' | 'send_message' | 'send' | 'read' | 'reply' | 'open_chat' | 'search_contact' | 'auto_reply' | 'call' | 'video_call' | 'end_call' | 'check_status'
    """
    from core.smoke_isolation import active
    if active():
        return {"success":False,"verified":False,"status":"BLOCKED","message":"WhatsApp disabled in smoke mode"}
    # 1. Positional dictionary payload handling
    if isinstance(action, dict):
        kwargs.update(action)
        action = kwargs.get("action", "open")

    # 2. Kwarg dictionary payload handling
    if "parameters" in kwargs and isinstance(kwargs["parameters"], dict):
        p_dict = kwargs.pop("parameters")
        for k, v in p_dict.items():
            kwargs.setdefault(k, v)
        if "action" in p_dict and action == "open":
            action = p_dict["action"]

    # 3. Parameter Normalization & Natural Language Prompt Parsing
    contact = contact or kwargs.get("contact") or kwargs.get("recipient") or kwargs.get("receiver") or ""
    message = message or kwargs.get("message") or kwargs.get("message_text") or kwargs.get("text") or kwargs.get("content") or ""
    raw_prompt = kwargs.get("prompt") or kwargs.get("query") or kwargs.get("text_prompt") or ""

    if (not contact or not message) and raw_prompt:
        from actions.whatsapp_automation import parse_whatsapp_command
        parsed = parse_whatsapp_command(raw_prompt)
        if not contact and parsed.get("contact"):
            contact = parsed["contact"]
        if not message and parsed.get("message"):
            message = parsed["message"]

    # Explicit security parameters (never auto-set to True by untrusted user prompts)
    confirm_call = kwargs.get("confirm_call", confirm_call) is True
    force_send = kwargs.get("force_send", force_send) is True

    action_str = str(action or "open").lower().strip()

    # Auto-derive action from raw prompt if action was defaulted to "open" but prompt specifies a distinct action
    if action_str == "open" and raw_prompt:
        low_p = raw_prompt.lower()
        if "video call" in low_p or "video_call" in low_p:
            action_str = "video_call"
        elif "call" in low_p:
            action_str = "call"
        elif any(k in low_p for k in ["message", "send", "bhej", "msg", "tell"]):
            action_str = "send_message"
        elif any(k in low_p for k in ["chat khol", "open chat"]):
            action_str = "open_chat"
        elif any(k in low_p for k in ["read", "check messages", "messages dikhao"]):
            action_str = "read"
        elif "search" in low_p:
            action_str = "search_contact"

    if action_str in ["open", "launch"]:
        # ═══════════════════════════════════════════════════════
        # CRITICAL ROUTING GATE: Desktop vs Web
        # WhatsApp Web is ONLY opened when mode="web" is explicitly
        # set by the intent router (WHATSAPP_WEB intent).
        # kwargs["query"] / contact containing "web" is NOT sufficient
        # — this was the root cause of the accidental Web opening.
        # ═══════════════════════════════════════════════════════
        explicit_web_mode = str(kwargs.get("mode", "")).lower() == "web"
        if explicit_web_mode:
            logger.info("[WHATSAPP_TELEMETRY] TargetMode=WHATSAPP_WEB (explicit mode=web)")
            from actions.whatsapp_automation import whatsapp_open
            return whatsapp_open()

        # Desktop ONLY: focus or launch installed Windows WhatsApp Desktop
        logger.info("[WHATSAPP_TELEMETRY] TargetMode=WHATSAPP_DESKTOP")
        from actions.windows_whatsapp_desktop_executor import (
            windows_whatsapp_desktop_executor,
            set_whatsapp_user_action_requested,
        )
        set_whatsapp_user_action_requested(True)
        ok, msg = windows_whatsapp_desktop_executor.focus_installed_whatsapp_desktop()
        if not ok:
            # STRICT: Desktop failed → truthful failure, NO Web fallback
            logger.warning(f"[WHATSAPP_TELEMETRY] Desktop launch FAILED. WebFallback=FALSE")
            return {
                "success": False,
                "action": "open",
                "message": f"WhatsApp Desktop nahi khul paya boss. {msg}",
                "target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP",
                "verified": False,
                "web_fallback": False
            }
        return {
            "success": True,
            "action": "open",
            "message": msg,
            "target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP",
            "verified": True,
            "web_fallback": False
        }

    # Ambiguity check first if contact is provided
    if contact:
        # Check known ambiguous contacts first (e.g. 'Rahul' matching multiple people)
        from actions.whatsapp_automation import resolve_contact as resolve_wa_contact
        wa_check = resolve_wa_contact(contact)
        if wa_check.get("status") == "AMBIGUOUS_CONTACT":
            return {
                "success": False,
                "action": action_str,
                "message": wa_check["message"],
                "matches": wa_check.get("matches", []),
                "requires_clarification": True,
                "verified": False
            }
        from actions.windows_whatsapp_desktop_executor import resolve_contact_ambiguity
        amb_check = resolve_contact_ambiguity(contact)
        if amb_check.get("status") == "CONTACT_CHECK_UNAVAILABLE":
            return {**amb_check, "action":action_str}
        if amb_check.get("status") == "AMBIGUOUS_CONTACT":
            return {
                "success": False,
                "action": action_str,
                "message": amb_check["message"],
                "matches": amb_check.get("matches", []),
                "requires_clarification": True,
                "verified": False
            }

    if action_str=='recent_chats':
        from actions.whatsapp_desktop_dom import desktop_action
        return desktop_action('recent_chats')

    if action_str == "search_contact":
        from actions.whatsapp_automation import resolve_contact
        res = wa_check if contact else resolve_contact(raw_prompt)
        if res.get("success"):
            contact_name = res.get("contact", {}).get("name", contact)
            return {
                "success": True,
                "action": "search_contact",
                "status": "EXACT_MATCH",
                "contact": res.get("contact"),
                "verified": True,
                "message": f"Found WhatsApp contact: {contact_name}"
            }
        return res

    if action_str in ("read", "read_messages", "open_chat"):
        from actions.whatsapp_desktop_dom import desktop_action
        from actions.windows_whatsapp_desktop_executor import set_whatsapp_user_action_requested
        if unread_only:
            return {"success": False, "verified": False, "message": "Unread-only desktop reading abhi available nahi hai. Visible chat messages padh sakta hoon."}
        set_whatsapp_user_action_requested(True)
        return desktop_action("read" if action_str in ("read", "read_messages") else "open_chat", contact, limit=kwargs.get("limit", 5))

    if action_str in ["send_message", "send", "reply"]:
        if not force_send:
            return {
                "success": False,
                "action": "send_message",
                "message": f"Sending WhatsApp message to '{contact}' requires confirmation. Pass force_send=True to confirm.",
                "status": "CONFIRMATION_REQUIRED",
                "verified": False,
                "requires_confirmation": True
            }
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_send_message(recipient=contact, message=message)

    elif action_str in ["call", "voice_call"]:
        if not confirm_call:
            return {
                "success": False,
                "action": "call",
                "message": f"WhatsApp call to '{contact}' requires confirmation. Pass confirm_call=True to confirm.",
                "status": "CONFIRMATION_REQUIRED",
                "verified": False,
                "requires_confirmation": True
            }
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_voice_call(recipient=contact)

    elif action_str in ["video_call"]:
        if not confirm_call:
            return {
                "success": False,
                "action": "video_call",
                "message": f"WhatsApp video call to '{contact}' requires confirmation. Pass confirm_call=True to confirm.",
                "status": "CONFIRMATION_REQUIRED",
                "verified": False,
                "requires_confirmation": True
            }
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_video_call(recipient=contact)

    elif action_str in ["answer", "answer_call", "receive"]:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_answer_call()

    elif action_str in ["decline", "decline_call", "reject"]:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_decline_call()

    elif action_str in ["end_call", "hangup", "disconnect"]:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_end_call()

    elif action_str in ["mute_call", "mute"]:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_mute_call()

    elif action_str in ["unmute_call", "unmute"]:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_unmute_call()

    elif action_str in ["camera_on", "video_on"]:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_camera_on()

    elif action_str in ["camera_off", "video_off"]:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_camera_off()

    elif action_str in ["focus_call"]:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_focus_call()

    elif action_str in ["inspect_calls", "check_calls"]:
        from actions.whatsapp_desktop_icons import workspace_call_control
        return workspace_call_control("inspect")

    elif action_str in ["select_audio_device", "audio_device"]:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_select_audio_device(str(kwargs.get("device") or kwargs.get("value") or ""))

    elif action_str in ["select_camera_device", "camera_device"]:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_select_camera_device(str(kwargs.get("device") or kwargs.get("value") or ""))

    elif action_str in ["compose_draft", "draft"]:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.execute_compose_draft(contact, message)

    elif action_str in ["send_file", "attach", "send_attachment"]:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        file_path = str(kwargs.get("file_path") or kwargs.get("path") or "")
        return windows_whatsapp_desktop_executor.execute_send_file(contact, file_path, caption=message, force_send=force_send)

    elif action_str in ["schedule", "list_scheduled", "edit_scheduled", "cancel_scheduled"]:
        from core.scheduled_whatsapp import ScheduledActions, exact_number, schedule_command
        sa = ScheduledActions()
        if action_str == "list_scheduled":
            rows = sa.rows()
            return {
                "success": True,
                "verified": True,
                "action": "list_scheduled",
                "jobs": rows,
                "count": len(rows),
                "message": f"{len(rows)} scheduled WhatsApp job(s).",
            }
        if action_str == "schedule":
            target_number = str(kwargs.get("number") or "").strip()
            target_contact = str(contact or kwargs.get("recipient") or "").strip()
            msg_text = str(message or kwargs.get("text") or "").strip()
            due_val = kwargs.get("due")
            if due_val is None and kwargs.get("delay_seconds") is not None:
                due_val = int(time.time() + float(kwargs["delay_seconds"]))
            if due_val is not None and msg_text and (target_number or target_contact):
                resolved_number = target_number or str(exact_number(target_contact) or "").strip()
                if not resolved_number:
                    return {
                        "success": False,
                        "verified": False,
                        "action": "schedule",
                        "message": f"Exact phone number could not be resolved for '{target_contact}'.",
                    }
                weekly = bool(kwargs.get("weekly", False))
                approved = bool(kwargs.get("approved", False))
                try:
                    job_id = sa.save(resolved_number, msg_text, int(due_val), weekly, approved)
                    return {
                        "success": True,
                        "verified": True,
                        "action": "schedule",
                        "job_id": job_id,
                        "id": job_id,
                        "state": "SCHEDULED" if approved else "DRAFT",
                        "weekly": weekly,
                        "due": int(due_val),
                        "message": f"Scheduled WhatsApp job {job_id}.",
                    }
                except Exception as exc:
                    return {"success": False, "verified": False, "action": "schedule", "message": str(exc)}
            cmd_text = str(kwargs.get("query") or "").strip()
            if not cmd_text:
                return {"success": False, "verified": False, "action": "schedule", "message": "Schedule command text or structured (contact/number, message, due) required."}
            res = schedule_command(cmd_text, kwargs.get("source", "tool"))
            return res or {"success": False, "verified": False, "action": "schedule", "message": "Could not parse schedule command."}
        if action_str == "edit_scheduled":
            job_id = str(kwargs.get("job_id") or kwargs.get("id") or "").strip()
            if not job_id:
                return {"success": False, "verified": False, "action": "edit_scheduled", "message": "job_id required to edit a scheduled WhatsApp job."}
            existing = next((row for row in sa.rows() if row.get("id") == job_id), None)
            if existing is None:
                return {"success": False, "verified": False, "action": "edit_scheduled", "message": f"Scheduled job '{job_id}' not found."}
            target_number = str(kwargs.get("number") or "").strip()
            target_contact = str(contact or kwargs.get("recipient") or "").strip()
            if not target_number and target_contact:
                target_number = str(exact_number(target_contact) or "").strip()
            if not target_number:
                target_number = str(existing.get("number") or "").strip()
            msg_text = str(message if message else (kwargs.get("text") if kwargs.get("text") is not None else existing.get("text") or ""))
            due_val = kwargs.get("due")
            if due_val is None and kwargs.get("delay_seconds") is not None:
                due_val = int(time.time() + float(kwargs["delay_seconds"]))
            due_ts = int(due_val) if due_val is not None else int(existing.get("due"))
            weekly_val = bool(kwargs["weekly"]) if "weekly" in kwargs else bool(existing.get("weekly"))
            approved_val = bool(kwargs["approved"]) if "approved" in kwargs else (existing.get("state") == "SCHEDULED")
            try:
                new_id = sa.save(target_number, msg_text, due_ts, weekly_val, approved_val, replace=job_id)
                return {
                    "success": True,
                    "verified": True,
                    "action": "edit_scheduled",
                    "job_id": new_id,
                    "id": new_id,
                    "previous_job_id": job_id,
                    "state": "SCHEDULED" if approved_val else "DRAFT",
                    "weekly": weekly_val,
                    "due": due_ts,
                    "message": f"Updated scheduled WhatsApp job {new_id}.",
                }
            except Exception as exc:
                return {"success": False, "verified": False, "action": "edit_scheduled", "message": str(exc)}
        job_id = str(kwargs.get("job_id") or kwargs.get("id") or "")
        try:
            sa.cancel(job_id)
            return {"success": True, "verified": True, "action": "cancel_scheduled", "job_id": job_id, "message": f"Cancelled scheduled WhatsApp job {job_id}."}
        except Exception as exc:
            return {"success": False, "verified": False, "action": "cancel_scheduled", "message": str(exc)}

    elif action_str == "check_status":
        from actions.windows_whatsapp_desktop_executor import is_whatsapp_installed_or_running
        from actions.whatsapp_desktop_dom import desktop_connection_ready
        desktop_installed, desktop_running, desktop_proc = is_whatsapp_installed_or_running()
        desktop_ok = bool(desktop_installed or desktop_running)
        desktop_detail = (
            f"installed={bool(desktop_installed)}, running={bool(desktop_running)}"
            + (f", process={desktop_proc}" if desktop_proc else "")
        )
        cdp_ready = bool(desktop_connection_ready())
        prof_res = resolve_chrome_profile("")
        return {
            "success": desktop_ok,
            "verified": desktop_ok,
            "action": "check_status",
            "desktop_installed": bool(desktop_installed),
            "desktop_running": bool(desktop_running),
            "desktop_installed_or_running": desktop_ok,
            "desktop_detail": desktop_detail,
            "desktop_cdp_ready": cdp_ready,
            "chrome_profile_verified": bool(prof_res.get("verified", False)),
            "message": (
                f"WhatsApp Desktop {'ready' if desktop_ok else 'not detected'} "
                f"({desktop_detail}; WebView CDP={'ON' if cdp_ready else 'UIA/Native'})."
            ),
        }

    return {
        "success": False,
        "action": action_str,
        "message": f"Unknown WhatsApp action '{action_str}'.",
        "verified": False
    }


# Exported Discrete Tool Call Wrappers for Tool Registry & Planner
def whatsapp_open_tool(**kwargs) -> Dict[str, Any]:
    return whatsapp(action="open", **kwargs)

def whatsapp_search_contact_tool(query: str = "", contact: str = "", **kwargs) -> Dict[str, Any]:
    if isinstance(query, dict):
        return whatsapp(action="search_contact", **query)
    return whatsapp(action="search_contact", contact=contact or query, **kwargs)

def whatsapp_open_chat_tool(contact: str = "", recipient: str = "", **kwargs) -> Dict[str, Any]:
    if isinstance(contact, dict):
        return whatsapp(action="open_chat", **contact)
    return whatsapp(action="open_chat", contact=contact or recipient, **kwargs)

def whatsapp_send_message_tool(contact: str = "", message: str = "", force_send: bool = False, **kwargs) -> Dict[str, Any]:
    if isinstance(contact, dict):
        return whatsapp(action="send_message", **contact)
    return whatsapp(action="send_message", contact=contact, message=message, force_send=force_send, **kwargs)

def whatsapp_reply_tool(contact: str = "", message: str = "", force_send: bool = False, **kwargs) -> Dict[str, Any]:
    if isinstance(contact, dict):
        return whatsapp(action="reply", **contact)
    return whatsapp(action="reply", contact=contact, message=message, force_send=force_send, **kwargs)

def whatsapp_voice_call_tool(contact: str = "", confirm_call: bool = False, **kwargs) -> Dict[str, Any]:
    if isinstance(contact, dict):
        return whatsapp(action="call", call_type="voice", **contact)
    return whatsapp(action="call", contact=contact, call_type="voice", confirm_call=confirm_call, **kwargs)

def whatsapp_video_call_tool(contact: str = "", confirm_call: bool = False, **kwargs) -> Dict[str, Any]:
    if isinstance(contact, dict):
        return whatsapp(action="video_call", call_type="video", **contact)
    return whatsapp(action="video_call", contact=contact, call_type="video", confirm_call=confirm_call, **kwargs)

def whatsapp_read_messages_tool(contact: str = "", unread_only: bool = False, limit: int = 5, **kwargs) -> Dict[str, Any]:
    if isinstance(contact, dict):
        return whatsapp(action="read", **contact)
    return whatsapp(action="read", contact=contact, unread_only=unread_only, limit=limit, **kwargs)

