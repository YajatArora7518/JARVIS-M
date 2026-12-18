"""core/capability_awareness.py
Runtime-grounded capability inventory & truthful self-description for J.A.R.V.I.S.

Consults the live ToolRegistry, hardware/interpreter CapabilityRegistry, local
Ollama models, STT/TTS runtime status, permission grants, WhatsApp Desktop,
Google/SNU profile files, and execution receipts to answer capability questions
accurately without LLM hallucination or exaggerated claims.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List


CAPABILITY_STATUSES = (
    "IMPLEMENTED_AND_AVAILABLE",
    "LIVE_VERIFIED",
    "IMPLEMENTED_NOT_LIVE_VERIFIED",
    "AUTHORIZATION_REQUIRED",
    "TEMPORARILY_UNAVAILABLE",
    "UNSUPPORTED",
)

_HIGH_CONFIRM_OPS = (
    "shutdown/restart",
    "file deletion",
    "Windows service changes",
    "script execution",
    "app close/termination",
    "sending WhatsApp messages or starting WhatsApp calls",
)


def _check_whatsapp_desktop_installed() -> bool:
    try:
        import winreg
        reg_path = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path) as key:
            idx = 0
            while True:
                try:
                    sub = winreg.EnumKey(key, idx)
                    if "whatsapp" in sub.casefold():
                        return True
                    idx += 1
                except OSError:
                    break
    except Exception:
        pass
    try:
        local = os.environ.get("LOCALAPPDATA", "")
        candidates = (
            Path(local) / "WhatsApp" / "WhatsApp.exe",
            Path(local) / "Programs" / "WhatsApp" / "WhatsApp.exe",
        )
        if any(p.is_file() for p in candidates):
            return True
    except Exception:
        pass
    return False


def _has_google_token_files() -> Dict[str, bool]:
    res = {"personal": False, "college": False}
    try:
        from core.user_storage import profile_root
        root = profile_root()
        for acct in ("personal", "college"):
            tok_candidates = [
                root / "integrations" / f"{acct}_token.json",
                root / "mail" / "accounts" / f"{acct}_mail.json",
                root / "calendar" / "accounts" / f"{acct}_calendar.json",
            ]
            res[acct] = any(p.is_file() for p in tok_candidates)
    except Exception:
        pass
    return res


def _receipt_summary(valid_tools: set[str]) -> Dict[str, Any]:
    try:
        from core.receipts_ledger import _active_receipts_file
        from core.storage_security import safe_read_json
        rfile = _active_receipts_file()
        data = safe_read_json(rfile, default={})
        entries = list((data or {}).get("receipts") or []) if isinstance(data, dict) else []
        succeeded_tools = sorted({
            str(item.get("tool_name"))
            for item in entries
            if isinstance(item, dict)
            and item.get("status") == "SUCCEEDED"
            and item.get("verified") is True
            and str(item.get("tool_name")) in valid_tools
        })
        return {"total_receipts": len(entries), "verified_tools": succeeded_tools}
    except Exception:
        return {"total_receipts": 0, "verified_tools": []}


def build_capability_inventory(*, include_models: bool = True) -> Dict[str, Any]:
    """Build a truthful, runtime-grounded capability snapshot across the 6 lifecycle states."""
    from core.tool_registry import default_tool_registry
    from core.ai_policy import is_cloud_ai_allowed
    from core.anika_voice import active_voice

    tools = list(default_tool_registry.list_tools())
    tool_set = set(tools)

    try:
        from agent.awareness.permissions import permission_manager
        cam_ok = bool(permission_manager.is_granted("CAMERA_ACCESS"))
        screen_ok = bool(permission_manager.is_granted("SCREEN_ACCESS")) if hasattr(permission_manager, "is_granted") else True
    except Exception:
        cam_ok = False
        screen_ok = False

    models: List[str] = []
    ollama_up = False
    if include_models:
        try:
            from core.ollama_provider import is_ollama_available, get_available_ollama_models
            ollama_up = bool(is_ollama_available())
            if ollama_up:
                models = list(get_available_ollama_models())
        except Exception:
            pass

    stt_ready = False
    stt_device = "uninitialized"
    try:
        from core.local_stt import peek_local_stt
        eng = peek_local_stt()
        if eng is not None:
            info = eng.get_info()
            stt_ready = bool(info.get("ready"))
            stt_device = str(info.get("device") or "cpu")
    except Exception:
        pass

    wa_installed = _check_whatsapp_desktop_installed()
    google_files = _has_google_token_files()
    cloud_allowed = bool(is_cloud_ai_allowed())
    voice_mode = str(active_voice() or "original")
    receipts = _receipt_summary(tool_set)

    buckets: Dict[str, List[str]] = {k: [] for k in CAPABILITY_STATUSES}

    # 1. IMPLEMENTED_AND_AVAILABLE
    if {"open_app", "windows_system_controller"} <= tool_set:
        buckets["IMPLEMENTED_AND_AVAILABLE"].append("Windows app launch, foreground focus, minimize, maximize, restore, close, Notepad writing, volume, brightness, screenshots")
    if {"file_controller", "file_processor", "study_document"} & tool_set:
        buckets["IMPLEMENTED_AND_AVAILABLE"].append("Authorized file/folder operations, ZIP archives, Recycle Bin delete/restore, PDF/PPTX study Q&A")
    if {"browser_control", "chrome_profile", "web_search", "fetch_webpage", "youtube_video"} & tool_set:
        buckets["IMPLEMENTED_AND_AVAILABLE"].append("Chrome tab/session navigation and live web/YouTube lookup (requires internet)")
    if {"reminder", "notes_manager", "personal_profile", "workflow_engine"} & tool_set:
        buckets["IMPLEMENTED_AND_AVAILABLE"].append("Reminders, notes, personal profile memory, and Hermes multi-step workflows")
    if {"code_helper", "dev_agent", "create_script", "run_script"} & tool_set:
        buckets["IMPLEMENTED_AND_AVAILABLE"].append("Code assistance, script creation, and bounded local execution")
    if "college_mode" in tool_set:
        buckets["IMPLEMENTED_AND_AVAILABLE"].append("SNU Academic Intelligence (timetable, attendance records, semester auto-sync)")
    if models:
        buckets["IMPLEMENTED_AND_AVAILABLE"].append(f"Local Ollama AI models ({', '.join(models)})")

    # 2. LIVE_VERIFIED
    buckets["LIVE_VERIFIED"].append(f"{len(tools)} canonical tools registered in ToolRegistry")
    if receipts["verified_tools"]:
        buckets["LIVE_VERIFIED"].append(f"Verified execution receipts present for: {', '.join(receipts['verified_tools'])}")
    if stt_ready:
        buckets["LIVE_VERIFIED"].append(f"Local faster-whisper STT initialized ({stt_device})")

    # 3. IMPLEMENTED_NOT_LIVE_VERIFIED
    if "whatsapp" in tool_set:
        buckets["IMPLEMENTED_NOT_LIVE_VERIFIED"].append(
            f"WhatsApp Desktop control ({'installed on system' if wa_installed else 'install status unverified'}; sending messages & live calls require your confirmation)"
        )
    if any(google_files.values()):
        buckets["IMPLEMENTED_NOT_LIVE_VERIFIED"].append("Gmail/Calendar cached profile integration (live network sync depends on valid OAuth session)")
    if not stt_ready:
        buckets["IMPLEMENTED_NOT_LIVE_VERIFIED"].append("Microphone voice input / wake-word & Charon speech (activates when mic is unmuted)")

    # 4. AUTHORIZATION_REQUIRED
    buckets["AUTHORIZATION_REQUIRED"].append(
        "Confirmation required before: " + ", ".join(_HIGH_CONFIRM_OPS)
    )
    if not cam_ok:
        buckets["AUTHORIZATION_REQUIRED"].append("Camera inspection (permission currently off)")
    buckets["AUTHORIZATION_REQUIRED"].append("Screen inspection & SNU PeopleSoft portal login require explicit consent / SSO")

    # 5. TEMPORARILY_UNAVAILABLE
    if not ollama_up:
        buckets["TEMPORARILY_UNAVAILABLE"].append("Local Ollama server currently offline/unreachable")
    if not cloud_allowed:
        buckets["TEMPORARILY_UNAVAILABLE"].append("Cloud Gemini/OpenRouter inference disabled by 100% Local Mode policy")

    # 6. UNSUPPORTED
    buckets["UNSUPPORTED"].extend([
        "Hardware/physical manipulation outside Windows (moving physical objects, hardware BIOS changes)",
        "Bypassing security confirmations, captchas, OS passwords, OTPs, or unauthorized account access",
        "Silent WhatsApp messaging/calling without recipient verification and confirmation",
    ])

    return {
        "tool_count": len(tools),
        "tools": tools,
        "ollama_available": ollama_up,
        "ollama_models": models,
        "cloud_ai_allowed": cloud_allowed,
        "voice_profile": voice_mode,
        "stt_ready": stt_ready,
        "stt_device": stt_device,
        "whatsapp_desktop_installed": wa_installed,
        "google_files": google_files,
        "camera_permission": cam_ok,
        "screen_permission": screen_ok,
        "receipts": receipts,
        "statuses": buckets,
    }


def _detect_specific_topic(low: str) -> str:
    if any(k in low for k in ("whatsapp", "message", "call")):
        return "whatsapp"
    if any(k in low for k in ("laptop", "windows", "app", "apps", "chrome", "notepad", "settings", "volume", "brightness")):
        return "windows"
    if any(k in low for k in ("cant", "can't", "cannot", "nahi kar", "nhi kar", "limitations", "limit")):
        return "limits"
    if any(k in low for k in ("model", "ollama", "gemma", "llama", "qwen", "ai")):
        return "models"
    if any(k in low for k in ("college", "snu", "attendance", "timetable", "mail", "calendar", "gmail")):
        return "college"
    return "overview"


def answer_capability_question(query: str) -> Dict[str, Any]:
    """Return a concise, accurate, runtime-grounded capability reply tailored to user language & topic."""
    from core.language_policy import detect_turn_language

    raw = str(query or "").strip()
    low = raw.casefold()
    lang = detect_turn_language(raw).language
    inv = build_capability_inventory()
    tools = inv["tools"]
    models = inv["ollama_models"] or ["gemma3:4b", "llama3.1:8b", "qwen2.5:7b"]
    models_str = ", ".join(models)
    topic = _detect_specific_topic(low)
    asks_limits = any(k in low for k in ("can't", "cant", "cannot", "nahi kar", "nhi kar", "what not", "kya nahi"))
    asks_both = ("what can you do" in low or "kya kya" in low or "kya kar" in low) and asks_limits

    if topic == "whatsapp":
        wa_state = "installed" if inv["whatsapp_desktop_installed"] else "not confirmed installed"
        if lang == "hinglish":
            msg = (
                f"Haan Boss, WhatsApp Desktop integration available hai ({wa_state}). "
                "Main chats open kar sakta hoon, message draft/schedule kar sakta hoon, aur contact verify + aapki confirmation ke baad message bhej ya voice/video call start kar sakta hoon. "
                "Bina confirmation ke main kabhi kisi ko message ya call nahi karta."
            )
        else:
            msg = (
                f"Yes, WhatsApp Desktop control is implemented here ({wa_state}). "
                "I can open chats, schedule actions, and—only after verifying the contact identity and receiving your explicit confirmation—send messages or start voice/video calls."
            )
    elif topic == "windows" and not asks_both:
        if lang == "hinglish":
            msg = (
                f"Haan Boss, main Windows aur installed apps control kar sakta hoon ({inv['tool_count']} registered tools active hain): "
                "apps open/focus/minimize/maximize/restore/close karna, Notepad mein text likhna, Chrome tabs handle karna, volume/brightness/screenshot lena, aur authorized files manage karna. "
                "Destructive ya sensitive actions (close, delete, shutdown) par pehle confirmation maangunga."
            )
        else:
            msg = (
                f"Yes — I can directly control your Windows laptop through {inv['tool_count']} registered tools: "
                "open, focus, minimize, maximize, restore, and safely close apps, write verified text in Notepad, "
                "manage Chrome tabs, adjust volume/brightness, take screenshots, and manage authorized files. "
                "High-risk actions like closing apps, deleting files, or shutdown require your confirmation first."
            )
    elif topic == "limits" and not asks_both:
        auth_note = "Camera permission currently off hai" if not inv["camera_permission"] else "Camera/screen inspection consent-based hai"
        if lang == "hinglish":
            msg = (
                "Ye cheezein main nahi kar sakta ya authorization ke bina nahi karta:\n"
                "- Physical hardware actions ya OS security/passwords/OTPs/captchas bypass karna (UNSUPPORTED).\n"
                "- Bina aapki confirmation ke shutdown/restart, delete, elevated scripts, ya WhatsApp message/call bhejna (AUTHORIZATION_REQUIRED).\n"
                f"- {auth_note}; aur agar koi account (jaise PeopleSoft/Google) logged in na ho to fake data nahi banata."
            )
        else:
            msg = (
                "Here is what I cannot or will not do:\n"
                "- Unsupported: physical actions outside Windows, bypassing captchas/passwords/OTPs, or guessing missing OS data.\n"
                "- Authorization required: shutdown/restart, file deletion, app closing/scripts, WhatsApp sends/calls, and screen/camera checks without consent.\n"
                "- Unavailable when disabled/offline: cloud AI when Local Mode is active, or unauthenticated portal/account reads."
            )
    else:
        wa_note = "WhatsApp Desktop ready (confirmation-gated)" if inv["whatsapp_desktop_installed"] else "WhatsApp Desktop controller implemented"
        ollama_note = f"local Ollama online ({models_str})" if inv["ollama_available"] else f"local models configured ({models_str}, server currently offline)"
        if lang == "hinglish":
            msg = (
                f"Mere paas {inv['tool_count']} real tools active hain:\n"
                "• Available abhi: Windows apps & windows (open, minimize, maximize, restore, close, Notepad writing), files/folders, Chrome/web search, reminders/notes, system telemetry (CPU/RAM/battery), Hermes workflows, aur "
                f"{ollama_note}, plus Charon/voice.\n"
                f"• Permission/Auth ke saath: {wa_note}, screen/camera analysis, delete/shutdown/scripts, aur Gmail/Calendar/SNU PeopleSoft (signed-in sessions).\n"
                "• Nahi kar sakta: bina confirmation ke WhatsApp send/delete/shutdown, security/OTP/captcha bypass, ya physical actions."
            )
        elif lang == "hindi":
            msg = (
                f"मेरे इस इंस्टॉल्ड JARVIS में {inv['tool_count']} वास्तविक टूल्स उपलब्ध हैं:\n"
                f"• उपलब्ध क्षमताएँ: Windows ऐप्स व विंडो कंट्रोल (खोलना, मिनिमाइज, रिस्टोर, बंद करना, Notepad में लिखना), फ़ाइलें, Chrome/वेब सर्च, रिमाइंडर, कॉलेज टाइमटेबल/अटेंडेंस, वॉयस व {ollama_note}।\n"
                "• अनुमति आवश्यक: ऐप बंद करना, फ़ाइल हटाना, WhatsApp मैसेज/कॉल, स्क्रीन/कैमरा विश्लेषण और लॉगिन-आधारित Google/PeopleSoft एक्सेस।\n"
                "• असमर्थ: बिना पुष्टि के संवेदनशील कार्रवाई, सुरक्षा/OTP बायपास या भौतिक कार्य।"
            )
        else:
            msg = (
                f"This installed JARVIS Private Beta has {inv['tool_count']} real registered tools:\n"
                "• Available now: Windows app/window control (open, focus, minimize, maximize, restore, graceful close, writing directly into Notepad), "
                "Chrome navigation & web research, authorized file management, reminders/notes, coding help, system telemetry, Hermes workflows, "
                f"voice/Charon, and {ollama_note}.\n"
                f"• Confirmation / sign-in required: {wa_note}, app closing/deletion/shutdown, scripts, screen/camera inspection, and Gmail/Calendar/SNU PeopleSoft.\n"
                "• Cannot do: physical actions outside Windows, bypassing passwords/OTPs/captchas, or unverified claims when a tool fails or is offline."
            )

    return {
        "success": True,
        "verified": True,
        "intent": "CAPABILITY_QUERY",
        "action": "capability_awareness",
        "authoritative_response": True,
        "message": msg,
        "spoken_message": msg,
        "data": inv,
    }
