# actions/windows_whatsapp_desktop_executor.py
# Authoritative Windows Installed WhatsApp Desktop Application Executor for JARVIS
# Interacts EXCLUSIVELY with the real Installed WhatsApp Desktop Application on Windows (WhatsApp.exe / 5319275A.WhatsAppDesktop).
# Strictly forbids WhatsApp Web, Chrome, Edge, BrowserCDP, Meta API, Cloud API, or Android routing for PC requests.
# Implements Messaging, Voice Calling, Video Calling, Call State Machine, Incoming Call Detection, and Call Controls.

import os
import re
import sys
import time
import json
import hashlib
import logging
import subprocess
import threading
from typing import Dict, Any, List, Optional, Tuple

import pygetwindow as gw

logger = logging.getLogger("JARVIS.WindowsWhatsAppDesktop")

EXECUTION_TARGET_NAME = "WINDOWS_INSTALLED_WHATSAPP_DESKTOP"
_SENT_MESSAGES_DEDUP_CACHE: Dict[str, Dict[str, Any]] = {}  # hash -> attempt/result
_CALL_NOTIFICATION_DEDUP_CACHE: Dict[str, float] = {}  # call_id -> timestamp
_COMMUNICATION_LOCK=threading.Lock()
_CURRENT_CALL_STAGE: str = "idle"
_IN_FLIGHT_CALL_CONTACT: Optional[str] = None


def current_call_stage() -> str:
    return _CURRENT_CALL_STAGE


def current_in_flight_contact() -> Optional[str]:
    return _IN_FLIGHT_CALL_CONTACT

# Call State Constants
STATE_NO_CALL = "NO_CALL"
STATE_INCOMING = "INCOMING"
STATE_OUTGOING = "OUTGOING"
STATE_RINGING = "RINGING"
STATE_CONNECTING = "CONNECTING"
STATE_ACTIVE = "ACTIVE"
STATE_ENDING = "ENDING"
STATE_ENDED = "ENDED"
STATE_FAILED = "FAILED"

# Global Call State Tracker
class WhatsAppCallStateMachine:
    def __init__(self):
        self.state = STATE_NO_CALL
        self.current_contact: Optional[str] = None
        self.call_type: str = "voice"  # "voice" or "video"
        self.call_start_time: float = 0.0
        self.last_event_id: Optional[str] = None
        self.phase='IDLE'
        self.peer_connected=False

    def transition_to(self, new_state: str, contact: Optional[str] = None, call_type: str = "voice") -> None:
        logger.info(f"[WhatsAppCallStateMachine] Transition: {self.state} -> {new_state} (Contact: {contact})")
        self.state = new_state
        if contact:
            self.current_contact = contact
        self.call_type = call_type
        if new_state in [STATE_OUTGOING, STATE_RINGING, STATE_CONNECTING, STATE_ACTIVE]:
            if self.call_start_time == 0.0:
                self.call_start_time = time.time()
        elif new_state in [STATE_ENDED, STATE_FAILED, STATE_NO_CALL]:
            self.call_start_time = 0.0
            self.current_contact = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "state": self.state,
            "contact": self.current_contact,
            "call_type": self.call_type,
            "duration_sec": round(time.time() - self.call_start_time, 1) if self.call_start_time > 0 else 0.0
            ,"phase":self.phase,"peer_connected":self.peer_connected
        }

call_state_machine = WhatsAppCallStateMachine()


def _compute_message_hash(recipient: str, message: str) -> str:
    norm_rec = recipient.strip().lower()
    norm_msg = message.strip()
    return hashlib.sha256(f"{norm_rec}:{norm_msg}".encode("utf-8")).hexdigest()


import ctypes

_CACHED_WIN_HANDLE: Optional[Any] = None
_CACHED_HWND: Optional[int] = None
_CACHE_LAST_VERIFIED: float = 0.0


def _type_text_safe(text: str) -> None:
    """Types text using clipboard for reliable Unicode/Hinglish/emoji support.
    Falls back to pyautogui.write() for pure ASCII."""
    import pyautogui
    try:
        # Check if text is pure ASCII
        text.encode("ascii")
        pyautogui.write(text, interval=0.001)
    except UnicodeEncodeError:
        # Non-ASCII: use clipboard paste strategy
        try:
            import pyperclip
            old_clip = ""
            try:
                old_clip = pyperclip.paste()
            except Exception:
                pass
            pyperclip.copy(text)
            time.sleep(0.05)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.05)
            # Restore old clipboard if possible
            try:
                pyperclip.copy(old_clip)
            except Exception:
                pass
        except ImportError:
            # No pyperclip: fallback to ctypes clipboard
            try:
                import ctypes
                CF_UNICODETEXT = 13
                user32 = ctypes.windll.user32
                kernel32 = ctypes.windll.kernel32
                user32.OpenClipboard(0)
                user32.EmptyClipboard()
                h_mem = kernel32.GlobalAlloc(0x0042, (len(text) + 1) * 2)
                p_mem = kernel32.GlobalLock(h_mem)
                ctypes.cdll.msvcrt.wcscpy(ctypes.c_wchar_p(p_mem), text)
                kernel32.GlobalUnlock(h_mem)
                user32.SetClipboardData(CF_UNICODETEXT, h_mem)
                user32.CloseClipboard()
                time.sleep(0.05)
                pyautogui.hotkey("ctrl", "v")
                time.sleep(0.05)
            except Exception:
                # Last resort: just try write
                pyautogui.write(text, interval=0.005)


def win32_get_active_window_title() -> str:
    """Returns active window title using direct Win32 User32 API (0.001 ms)."""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if hwnd:
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                return buf.value
    except Exception:
        pass
    return ""


def win32_find_whatsapp_hwnd() -> Optional[int]:
    """Prefer the actual installed app root, not its covered WebView window."""
    matches = []
    try:
        import win32gui
        import win32process
        import psutil
        def collect(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = win32gui.GetWindowText(hwnd).lower()
            if "whatsapp" not in title:
                return
            try:
                process = psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1])
                if process.name().lower() in ("whatsapp.root.exe", "whatsapp.exe"):
                    matches.append(hwnd)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                return
        win32gui.EnumWindows(collect, None)
        active = win32gui.GetForegroundWindow()
        if active in matches:
            return active
        if matches:
            return matches[0]
    except Exception:
        pass

    # Safe native ctypes fallback when pywintypes/EnumWindows throws
    try:
        import ctypes
        import psutil
        user32 = ctypes.windll.user32
        ctypes_matches = []
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def enum_cb(hwnd, lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buff, length + 1)
                title = buff.value.lower()
                if "whatsapp" in title:
                    pid = ctypes.c_ulong()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    try:
                        p = psutil.Process(pid.value)
                        if p.name().lower() in ("whatsapp.root.exe", "whatsapp.exe"):
                            ctypes_matches.append(hwnd)
                    except Exception:
                        pass
            return True
        cb = WNDENUMPROC(enum_cb)
        user32.EnumWindows(cb, 0)
        active = user32.GetForegroundWindow()
        if active in ctypes_matches:
            return active
        return ctypes_matches[0] if ctypes_matches else None
    except Exception:
        return None


def win32_activate_hwnd(hwnd: int) -> bool:
    """Activates and brings HWND to foreground directly using User32 (1-5 ms)."""
    try:
        user32 = ctypes.windll.user32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        time.sleep(.05)
        if user32.GetForegroundWindow() != hwnd:
            # A user-requested foreground switch can be gated by Windows until
            # keyboard input is seen. Verify the switch rather than assuming it.
            import pyautogui
            pyautogui.press("alt")
            user32.SetForegroundWindow(hwnd)
            time.sleep(.1)
        return user32.GetForegroundWindow() == hwnd
    except Exception:
        return False


_REGISTRATION = None
_FAMILY = "5319275A.WhatsAppDesktop_cv1g1gvanyjgm"


def _registered_target():
    """Read the current user's MSIX registration before slower shell discovery."""
    import winreg
    root = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, root) as packages:
            for i in range(winreg.QueryInfoKey(packages)[0]):
                name = winreg.EnumKey(packages, i)
                if not re.fullmatch(r"5319275A\.WhatsAppDesktop_[\d.]+_(?:x64|x86|arm64|neutral)__cv1g1gvanyjgm", name, re.I):
                    continue
                with winreg.OpenKey(packages, name + r"\App"):
                    return "shell:AppsFolder\\" + _FAMILY + "!App"
    except (OSError, RuntimeError):
        logger.debug("WhatsApp MSIX registration unavailable")
    for base in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        if os.environ.get(base):
            path = os.path.join(os.environ[base], "WhatsApp", "WhatsApp.exe")
            if os.path.isfile(path):
                return path
    try:
        proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
            "(Get-StartApps -Name WhatsApp | Where-Object Name -eq WhatsApp).AppID"],
            capture_output=True, text=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
        if _FAMILY + "!App" in proc.stdout.splitlines():
            return "shell:AppsFolder\\" + _FAMILY + "!App"
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        logger.warning("WhatsApp Start menu check unavailable")
    return None


def _launch_target():
    global _REGISTRATION
    if _REGISTRATION and time.monotonic() < _REGISTRATION[0]:
        return _REGISTRATION[1]
    target = _registered_target()
    if target:
        _REGISTRATION = (time.monotonic() + 60, target)
    return target


def is_whatsapp_installed_or_running() -> Tuple[bool, bool, Optional[str]]:
    import psutil
    for process in psutil.process_iter(["name"]):
        name = process.info.get("name") or ""
        if name.casefold() in ("whatsapp.root.exe", "whatsapp.exe"):
            return True, True, name
    return bool(_launch_target()), False, None


def find_installed_whatsapp_window() -> Optional[Any]:
    """Dynamically locates installed Windows WhatsApp Desktop window."""
    try:
        titles = gw.getAllTitles()
        for t in titles:
            if t and "whatsapp" in t.lower() and not any(b in t.lower() for b in ["chrome", "edge", "browser", "web"]):
                wins = gw.getWindowsWithTitle(t)
                if wins:
                    return wins[0]
        wins = gw.getWindowsWithTitle("WhatsApp")
        if wins:
            return wins[0]
    except Exception:
        pass
    return None


# Command Intent Runtime Gate
_WHATSAPP_USER_ACTION_REQUESTED: bool = False


def set_whatsapp_user_action_requested(requested: bool = True) -> None:
    """Sets the runtime gate indicating an explicit user command requested a WhatsApp action."""
    global _WHATSAPP_USER_ACTION_REQUESTED
    _WHATSAPP_USER_ACTION_REQUESTED = requested
    logger.info(f"[WindowsWhatsAppDesktop] whatsapp_user_action_requested set to {requested}")


def is_whatsapp_user_action_requested() -> bool:
    """Returns whether the current user command requested a WhatsApp action."""
    return _WHATSAPP_USER_ACTION_REQUESTED


def find_running_whatsapp() -> Optional[int]:
    """
    Locates running WhatsApp window HWND handle without launching or creating processes.
    Returns HWND int if WhatsApp is running, or None if closed.
    """
    global _CACHED_HWND, _CACHED_WIN_HANDLE

    # Validate the owning process on each use, including recycled handles.
    _CACHED_HWND = win32_find_whatsapp_hwnd()
    _CACHED_WIN_HANDLE = None
    return _CACHED_HWND


def focus_running_whatsapp() -> Tuple[bool, str]:
    """
    Focuses an ALREADY RUNNING WhatsApp window.
    STRICT RULE: MUST NEVER LAUNCH WHATSAPP.
    If WhatsApp is not running, returns (False, "WhatsApp Desktop is not currently running.").
    """
    global _CACHED_WIN_HANDLE, _CACHED_HWND, _CACHE_LAST_VERIFIED

    hwnd = find_running_whatsapp()
    if not hwnd:
        return False, "WhatsApp Desktop is not currently running."

    from core.execution_control import execution_cancelled
    if execution_cancelled():
        return False, "WhatsApp activation cancelled."
    import win32gui
    if (win32gui.GetForegroundWindow() == hwnd and not win32gui.IsIconic(hwnd)) or win32_activate_hwnd(hwnd):
        _CACHE_LAST_VERIFIED = time.time()
        return True, "WhatsApp Desktop is in the foreground."
    return False, "WhatsApp is running but Windows did not grant foreground focus."


def launch_whatsapp() -> Tuple[bool, str]:
    """
    Launches installed WhatsApp Desktop application.
    STRICT RULE: ONLY ALLOWED WHEN _WHATSAPP_USER_ACTION_REQUESTED IS TRUE.
    After launching, VERIFIES actual window/process presence before returning success.
    """
    if not _WHATSAPP_USER_ACTION_REQUESTED:
        logger.warning("[WindowsWhatsAppDesktop] REJECTED launch_whatsapp: _WHATSAPP_USER_ACTION_REQUESTED is False.")
        return False, "Launch rejected: WhatsApp Desktop cannot be opened automatically without an explicit user command."

    from core.execution_control import execution_cancelled
    if find_running_whatsapp():
        return focus_running_whatsapp()
    target = _launch_target()
    if not target:
        return False, "WhatsApp Desktop registration could not be verified. Open it from Start and try again."
    if execution_cancelled():
        return False, "WhatsApp launch cancelled."
    try:
        if target.startswith("shell:"):
            subprocess.Popen(["explorer.exe", target], shell=False)
        else:
            os.startfile(target)
    except OSError as exc:
        return False, f"WhatsApp Desktop launch failed ({type(exc).__name__})."
    if _wait_for_whatsapp_window(10):
        return focus_running_whatsapp()
    if execution_cancelled():
        return False, "WhatsApp launch cancelled."
    return False, "WhatsApp launch requested but its desktop window was not ready in 10 seconds."


def _wait_for_whatsapp_window(timeout: float = 5.0) -> bool:
    from core.execution_control import execution_cancelled
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not execution_cancelled():
        if win32_find_whatsapp_hwnd():
            return True
        time.sleep(.08)
    return False


def focus_installed_whatsapp_desktop() -> Tuple[bool, str]:
    """
    Standard entry point for WhatsApp window management:
    1. If WhatsApp is running -> focus_running_whatsapp() (NEVER launches).
    2. If WhatsApp is NOT running -> launch_whatsapp() ONLY IF _WHATSAPP_USER_ACTION_REQUESTED is True.
    """
    hwnd = find_running_whatsapp()
    if hwnd:
        return focus_running_whatsapp()

    if _WHATSAPP_USER_ACTION_REQUESTED:
        return launch_whatsapp()

    return False, "WhatsApp Desktop is closed and no explicit user WhatsApp action was requested."


def close_whatsapp() -> Tuple[bool, str]:
    """
    Explicitly closes installed WhatsApp Desktop window when requested by user ("WhatsApp band karo").
    Invalidates cached window handles and distinguishes confirmed closed from unknown/failed inspection.
    """
    global _CACHED_HWND, _CACHED_WIN_HANDLE
    _CACHED_HWND = None
    _CACHED_WIN_HANDLE = None

    hwnd = None
    inspection_error = False
    try:
        hwnd = win32_find_whatsapp_hwnd()
    except Exception as exc:
        inspection_error = True
        logger.warning(
            "operation=close_whatsapp phase=window_lookup outcome=error exception_class=%s",
            type(exc).__name__,
        )

    if hwnd:
        try:
            user32 = ctypes.windll.user32
            WM_CLOSE = 0x0010
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            logger.info("operation=close_whatsapp phase=wm_close outcome=posted")
        except Exception as exc:
            inspection_error = True
            logger.warning(
                "operation=close_whatsapp phase=wm_close outcome=error exception_class=%s",
                type(exc).__name__,
            )

    try:
        import psutil
        still_running = False
        for p in psutil.process_iter(["pid", "name"]):
            try:
                pname = (p.info.get("name") or "").lower()
            except Exception as exc:
                inspection_error = True
                logger.warning(
                    "operation=close_whatsapp phase=process_inspect outcome=error exception_class=%s",
                    type(exc).__name__,
                )
                continue
            if "whatsapp" in pname:
                still_running = True
                break
        if still_running and not hwnd:
            return False, "WhatsApp process still active and could not be closed via window handle."
    except Exception as exc:
        inspection_error = True
        logger.warning(
            "operation=close_whatsapp phase=process_iter outcome=error exception_class=%s",
            type(exc).__name__,
        )

    if inspection_error:
        return False, "WhatsApp Desktop state is unknown (process inspection failed)."

    if hwnd:
        try:
            remaining = win32_find_whatsapp_hwnd()
            if remaining:
                return False, "WhatsApp Desktop close was requested, but window remains open."
        except Exception as exc:
            logger.warning(
                "operation=close_whatsapp phase=post_close_check outcome=error exception_class=%s",
                type(exc).__name__,
            )
            return False, "WhatsApp Desktop close state is unknown."

    return True, "WhatsApp Desktop is closed."


def _load_contact_config() -> Dict[str, Any]:
    """Loads contact configuration from active profile or legacy default config."""
    try:
        from core.user_storage import profile_root, DEFAULT_PROFILE
        prof = profile_root()
        profile_cfg = prof / "config" / "important_contacts.json"
        if profile_cfg.exists():
            with open(profile_cfg, "r", encoding="utf-8") as f:
                return json.load(f)
        if prof.name != DEFAULT_PROFILE:
            return {}
        config_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "important_contacts.json")
        if os.path.exists(config_path):
            with open(config_path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        logger.debug(f"[WindowsWhatsAppDesktop] Contact config load failed: {e}")
    return {}


def resolve_contact_ambiguity(recipient_query: str, *, exact=False) -> Dict[str, Any]:
    try:
        return _resolve_contact_ambiguity(recipient_query, exact=exact)
    except Exception as exc:
        # Never fall through to send/call on a failed directory check.
        logger.warning("operation=recipient_check task=%x category=%s", id(exc), type(exc).__name__)
        return {"status":"CONTACT_CHECK_UNAVAILABLE","verified":False,"success":False,
                "message":"Contact check unavailable. No WhatsApp action taken."}


def _resolve_contact_ambiguity(recipient_query: str, *, exact=False) -> Dict[str, Any]:
    """
    Resolves contact from important_contacts.json with alias support.
    Returns status: RESOLVED, AMBIGUOUS_CONTACT, EMPTY, or NOT_FOUND.
    """
    if not recipient_query or not recipient_query.strip():
        return {"status": "EMPTY", "matches": []}

    q = recipient_query.strip().lower()
    # Strip conversational prefixes
    q = re.sub(r"^(?:ab|bhai|jarvis|please|zara|aur|fir|phir)\s+", "", q, flags=re.IGNORECASE).strip()
    is_short_query = 1 <= len(q) <= 3

    def _name_matches_query(name: str, alias: str = "") -> bool:
        n_low = (name or "").strip().lower()
        a_low = (alias or "").strip().lower()
        if not n_low and not a_low:
            return False
        tokens = [t for t in re.split(r"[\s,._-]+", n_low) if t]
        if is_short_query:
            return q == n_low or (a_low and q == a_low) or (q in tokens)
        return q in n_low or (a_low and q in a_low)

    # 1. Check known fixtures and directory contacts
    from actions.whatsapp_automation import KNOWN_CONTACTS
    k_matches = [c for c in KNOWN_CONTACTS if _name_matches_query(c["name"], c.get("alias", ""))]
    if len(k_matches) > 1:
        names = [m["name"] for m in k_matches][:3]
        return {
            "status": "AMBIGUOUS_CONTACT",
            "message": f"Kaunse {recipient_query.title()} ko WhatsApp message/call karna hai? ({', '.join(names)})",
            "matches": names,
            "requires_clarification": True
        }
    if len(k_matches) == 1 and (not exact or q in (k_matches[0]['name'].casefold(), k_matches[0].get('alias', '').casefold())):
        return {"status": "RESOLVED", "contact": k_matches[0]["name"]}

    config = _load_contact_config()
    contact_aliases = config.get("contact_aliases", {})
    important_contacts = config.get("important_contacts", [])

    # 2. Check alias-based resolution
    alias_matches = []
    for canonical_name, info in contact_aliases.items():
        aliases = [a.lower() for a in info.get("aliases", [])]
        display = info.get("display_name", canonical_name)
        if q in aliases or q == canonical_name.lower() or q == display.lower():
            alias_matches.append({"name": display, "canonical": canonical_name})

    if len(alias_matches) == 1:
        target_name = alias_matches[0]["name"]
        from actions.contact_directory import resolve_saved_contact
        dir_res = resolve_saved_contact(target_name)
        if dir_res and dir_res.get("status") == "AMBIGUOUS_CONTACT":
            dir_res["matches"] = list(dir_res.get("matches", []))[:3]
            return dir_res
        return {"status": "RESOLVED", "contact": target_name}
    if len(alias_matches) > 1:
        names = [m["name"] for m in alias_matches][:3]
        return {
            "status": "AMBIGUOUS_CONTACT",
            "message": f"Kaunse {recipient_query.title()} ko WhatsApp message/call karna hai? ({', '.join(names)})",
            "matches": names,
            "requires_clarification": True
        }

    # 3. Check important_contacts list (strict token/exact matching for 1-3 char queries)
    ic_matches = [
        c for c in important_contacts
        if _name_matches_query(c) or (not is_short_query and c.lower() in q)
    ]
    if len(ic_matches) == 1 and (not exact or q == ic_matches[0].casefold()):
        target_name = ic_matches[0]
        from actions.contact_directory import resolve_saved_contact
        dir_res = resolve_saved_contact(target_name)
        if dir_res and dir_res.get("status") == "AMBIGUOUS_CONTACT":
            dir_res["matches"] = list(dir_res.get("matches", []))[:3]
            return dir_res
        return {"status": "RESOLVED", "contact": target_name}
    if len(ic_matches) > 1:
        top3 = ic_matches[:3]
        return {
            "status": "AMBIGUOUS_CONTACT",
            "message": f"Kaunse {recipient_query.title()} ko WhatsApp message/call karna hai? ({', '.join(top3)})",
            "matches": top3,
            "requires_clarification": True
        }

    # 4. Check saved contacts directory (only truly ambiguous if multiple suggestions)
    from actions.contact_directory import resolve_saved_contact
    saved = resolve_saved_contact(recipient_query)
    if saved and saved.get('status') == 'AMBIGUOUS_CONTACT':
        saved["matches"] = list(saved.get("matches", []))[:3]
        return saved
    if saved and saved.get('status') == 'RESOLVED' and saved.get('contact'):
        return saved

    if is_short_query and exact:
        return {
            "status": "NOT_FOUND",
            "matches": [],
            "requires_clarification": True,
            "message": f"Short contact name '{recipient_query.strip()}' uniquely match nahi hua. Poora contact naam ya phone number batao.",
        }

    # 5. Not found in config — pass through as-is (caller must confirm unverified display name)
    return {"status": "RESOLVED", "contact": recipient_query.strip(), "in_directory": False}


class WindowsWhatsAppDesktopExecutor:
    """
    Authoritative Installed Windows WhatsApp Desktop Application Executor.
    Strictly enforces execution_target == "WINDOWS_INSTALLED_WHATSAPP_DESKTOP".
    """

    def __init__(self):
        self._outgoing_hold_until = 0.0
        self._last_send_receipt = None

    def focus_installed_whatsapp_desktop(self) -> Tuple[bool, str]:
        """Direct entry point for focusing or launching installed WhatsApp Desktop."""
        return focus_installed_whatsapp_desktop()

    def execute_send_message(self, recipient, message, command_id=None, correlation_id=None, force_send=True):
        from core.operator_actions import allowed
        if not allowed("whatsapp_send_message"):
            return {"success": False, "verified": False, "status": "DENIED", "message": "Disabled by owner in Operator access."}
        if not force_send:
            return {'success':False,'verified':False,'status':'CONFIRMATION_REQUIRED','requires_confirmation':True,'message':'Message bhejne se pehle confirmation chahiye.','execution_target':EXECUTION_TARGET_NAME}
        if not recipient or not str(recipient).strip() or not message or not str(message).strip():
            return {'success':False,'verified':False,'status':'MESSAGE_DETAILS_REQUIRED','message':'Exact contact aur message text do.','execution_target':EXECUTION_TARGET_NAME}
        if not _COMMUNICATION_LOCK.acquire(False):
            return {'success':False,'verified':False,'status':'WHATSAPP_BUSY','message':'WhatsApp action already chal rahi hai; duplicate action nahi ki.','execution_target':EXECUTION_TARGET_NAME}
        try:
            from core.user_storage import profile_root

            owner = profile_root()
            result = self._send_locked(recipient, message, command_id, correlation_id)
            status = result.get("status", "UNVERIFIED")
            delivery = result.get("delivery_status")
            verified = result.get("verified") is True and result.get("success") is True
            observed = "UNVERIFIED"
            if verified and status == "SENT_UI_VERIFIED":
                observed = delivery if delivery in {"SENT", "DELIVERED", "READ"} else "SENT"
            elif verified and status == "SUBMITTED_UI_VERIFIED":
                observed = "SUBMITTED"
            self._last_send_receipt = (owner, observed, status)
            return result
        finally:
            _COMMUNICATION_LOCK.release()

    def message_status(self):
        from core.user_storage import profile_root

        receipt = self._last_send_receipt
        if receipt is None or receipt[0] != profile_root():
            return {"success": True, "verified": False, "status": "NO_MESSAGE_RECEIPT",
                    "message": "Is JARVIS session mein WhatsApp message ka receipt nahi hai."}
        _, observed, adapter_status = receipt
        return {"success": True, "verified": False, "status": "LAST_RECORDED_MESSAGE_STATE",
                "delivery_status": observed, "adapter_status": adapter_status,
                "message": f"Last recorded WhatsApp message state: {observed}. Live delivery/read status has not been refreshed."}

    def _send_locked(self, recipient, message, command_id, correlation_id):
        resolved = resolve_contact_ambiguity(recipient, exact=True)
        if resolved.get("status") in ("AMBIGUOUS_CONTACT","CONTACT_CHECK_UNAVAILABLE"):
            return {**resolved, "success": False, "verified": False, "execution_target": EXECUTION_TARGET_NAME}
        from actions.whatsapp_number_navigation import international_number
        from core.storage_security import atomic_write_json, safe_read_json
        from core.user_storage import profile_root

        prof_dir = profile_root()
        target = international_number(recipient) or resolved.get("contact", recipient)
        key = _compute_message_hash(str(prof_dir) + "|" + target.casefold(), message)
        guard_path = prof_dir / "events" / "whatsapp_send_guard.json"
        persisted = safe_read_json(guard_path, default={"entries": {}})
        entries = persisted.get("entries", {}) if isinstance(persisted, dict) else {}
        previous = _SENT_MESSAGES_DEDUP_CACHE.get(key)
        persisted_entry = entries.get(key)
        if isinstance(persisted_entry, dict):
            if persisted_entry.get("status") == "SEND_UNVERIFIED":
                return {
                    "success": False,
                    "verified": False,
                    "status": "SEND_UNCERTAIN_RECONCILE_REQUIRED",
                    "duplicate_prevented": True,
                    "persisted_across_restart": True,
                    "action": "whatsapp_send",
                    "execution_target": EXECUTION_TARGET_NAME,
                    "message": "Previous WhatsApp dispatch to this recipient has an unverified outcome; inspect WhatsApp before resending.",
                }
            if previous is None and time.time() - float(persisted_entry.get("time", 0.0)) < 60:
                previous = {
                    "time": float(persisted_entry.get("time", 0.0)),
                    "result": {
                        "success": bool(persisted_entry.get("verified")),
                        "verified": bool(persisted_entry.get("verified")),
                        "status": str(persisted_entry.get("status") or "SENT"),
                        "action": "whatsapp_send",
                        "execution_target": EXECUTION_TARGET_NAME,
                    },
                }

        if previous and time.time() - previous["time"] < 60:
            return {**previous["result"], "duplicate_prevented": True}

        from actions.whatsapp_desktop_dom import desktop_action
        result = desktop_action("send", target, message)
        result.update(action="whatsapp_send", recipient=target, command_id=command_id, correlation_id=correlation_id)
        if (result.get("success") and result.get("verified")) or result.get("status") == "SEND_UNVERIFIED":
            now_ts = time.time()
            _SENT_MESSAGES_DEDUP_CACHE[key] = {"time": now_ts, "result": dict(result)}
            try:
                entries[key] = {
                    "time": now_ts,
                    "status": str(result.get("status") or "SENT"),
                    "verified": bool(result.get("verified")),
                }
                if len(entries) > 100:
                    newest = sorted(entries.items(), key=lambda kv: float(kv[1].get("time", 0.0)))[-100:]
                    entries = dict(newest)
                atomic_write_json(guard_path, {"entries": entries}, create_backup=False)
            except Exception as exc:
                logger.warning("operation=whatsapp_send_guard phase=persist outcome=error exception_class=%s", type(exc).__name__)
        return result

    def execute_voice_call(self, recipient):
        return self._call("voice_call", recipient)

    def execute_video_call(self, recipient):
        return self._call("video_call", recipient)

    def _call(self, action, recipient):
        global _CURRENT_CALL_STAGE, _IN_FLIGHT_CALL_CONTACT
        from core.operator_actions import allowed
        if not allowed("whatsapp_voice_call"):
            return {"success": False, "verified": False, "status": "DENIED", "message": "Disabled by owner in Operator access."}
        if not _COMMUNICATION_LOCK.acquire(False):
            active_name = _IN_FLIGHT_CALL_CONTACT or call_state_machine.current_contact or str(recipient or "contact")
            return {
                'success': False,
                'verified': False,
                'status': 'CALL_IN_PROGRESS',
                'timed_out_step': _CURRENT_CALL_STAGE,
                'message': f"Still working on the call to {active_name}.",
                'execution_target': EXECUTION_TARGET_NAME,
            }
        try:
            _IN_FLIGHT_CALL_CONTACT = str(recipient or "").strip() or None
            return self._call_locked(action, recipient)
        finally:
            _IN_FLIGHT_CALL_CONTACT = None
            _COMMUNICATION_LOCK.release()

    def _call_locked(self,action,recipient):
        global _CURRENT_CALL_STAGE
        from actions.whatsapp_desktop_dom import desktop_action
        from core.execution_control import execution_cancelled
        if time.monotonic() < self._outgoing_hold_until:
            return {'success':False, 'verified':False, 'status':'CALL_OUTCOME_PENDING',
                    'message':'Check the previous attempt in WhatsApp before placing another call.',
                    'execution_target':EXECUTION_TARGET_NAME}
        _CURRENT_CALL_STAGE = "find_contact"
        call_state_machine.phase='RESOLVING_CONTACT';call_state_machine.peer_connected=False
        if execution_cancelled():
            call_state_machine.phase='CANCELLED'
            return {'success':False,'verified':False,'status':'CANCELLED','timed_out_step':_CURRENT_CALL_STAGE,'message':'Call request cancel/timeout hui (find_contact).','execution_target':EXECUTION_TARGET_NAME}
        resolved = resolve_contact_ambiguity(recipient, exact=True)
        if resolved.get("status") in ("AMBIGUOUS_CONTACT","CONTACT_CHECK_UNAVAILABLE","NOT_FOUND"):
            _CURRENT_CALL_STAGE = "idle"
            return {**resolved, "success": False, "verified": False, "execution_target": EXECUTION_TARGET_NAME}
        from actions.whatsapp_number_navigation import international_number
        target = international_number(recipient) or resolved.get("contact", recipient)
        if not target or not str(target).strip():
            _CURRENT_CALL_STAGE = "idle"
            return {'success':False,'verified':False,'status':'RECIPIENT_REQUIRED','message':'Exact WhatsApp contact name do.','execution_target':EXECUTION_TARGET_NAME}
        _CURRENT_CALL_STAGE = "open_chat"
        call_state_machine.phase='OPENING_CHAT'
        result = desktop_action(action, target)
        if result.get("timed_out_step"):
            _CURRENT_CALL_STAGE = str(result.get("timed_out_step"))
        elif result.get("status") in {"DESKTOP_UNAVAILABLE"}:
            _CURRENT_CALL_STAGE = "open_whatsapp"
        elif result.get("status") in {"CALL_CONTROL_UNAVAILABLE", "ICON_CONTROL_UNAVAILABLE", "ACCESSIBILITY_CONTROL_UNAVAILABLE"}:
            _CURRENT_CALL_STAGE = "find_call_button"
        elif result.get("call_phase") == "CONNECTED":
            _CURRENT_CALL_STAGE = "connected"
        elif result.get("call_phase") == "RINGING":
            _CURRENT_CALL_STAGE = "ringing"
        elif result.get("success") or result.get("attempted"):
            _CURRENT_CALL_STAGE = "call_started"
        if result.get('attempted') or result.get('success') or result.get('status') in {'CALL_UNVERIFIED','CALL_ALREADY_ACTIVE'}:
            self._outgoing_hold_until = time.monotonic() + 30
        if result.get("success") and result.get("verified"):
            call_state_machine.transition_to(STATE_OUTGOING, target, "video" if action == "video_call" else "voice")
            call_state_machine.phase=result.get('call_phase','INITIATING_CALL')
            call_state_machine.peer_connected=result.get('peer_connected') is True
            result['call_state']=call_state_machine.to_dict()
            result.setdefault("timed_out_step", _CURRENT_CALL_STAGE)
            return result

        status = result.get("status")
        if status in {"CALL_CONTROL_UNAVAILABLE", "ICON_CONTROL_UNAVAILABLE", "ACCESSIBILITY_CONTROL_UNAVAILABLE"}:
            call_state_machine.phase = "UNSUPPORTED"
        else:
            call_state_machine.phase = result.get("call_phase") or {"CANCELLED": "CANCELLED", "CALL_UNVERIFIED": "UNVERIFIED"}.get(status, "FAILED")
        result['call_state']=call_state_machine.to_dict()
        result.setdefault("timed_out_step", _CURRENT_CALL_STAGE)
        return result

    def execute_answer_call(self):
        return self._verified_call_control("answer", STATE_ACTIVE)

    def execute_decline_call(self):
        return self._verified_call_control("decline", STATE_ENDED)

    def execute_end_call(self):
        return self._verified_call_control("end_call", STATE_ENDED)

    def execute_mute_call(self):
        from actions.whatsapp_desktop_icons import execute_call_control
        with _COMMUNICATION_LOCK:
            return execute_call_control("mute_call")

    def execute_unmute_call(self):
        from actions.whatsapp_desktop_icons import execute_call_control
        with _COMMUNICATION_LOCK:
            return execute_call_control("unmute_call")

    def execute_camera_on(self):
        from actions.whatsapp_desktop_icons import execute_call_control
        with _COMMUNICATION_LOCK:
            return execute_call_control("camera_on")

    def execute_camera_off(self):
        from actions.whatsapp_desktop_icons import execute_call_control
        with _COMMUNICATION_LOCK:
            return execute_call_control("camera_off")

    def execute_select_audio_device(self, device_name: str = ""):
        from actions.whatsapp_desktop_icons import execute_call_control
        with _COMMUNICATION_LOCK:
            res = execute_call_control("switch_audio_device")
            if device_name and isinstance(res, dict):
                res["requested_device"] = device_name
            return res

    def execute_select_camera_device(self, device_name: str = ""):
        from actions.whatsapp_desktop_icons import execute_call_control
        with _COMMUNICATION_LOCK:
            res = execute_call_control("select_camera_device")
            if device_name and isinstance(res, dict):
                res["requested_device"] = device_name
            return res

    def execute_compose_draft(self, recipient: str, message: str = "") -> Dict[str, Any]:
        """Opens verified chat and prepares draft without sending until confirmed."""
        from actions.whatsapp_desktop_dom import desktop_action
        resolved = resolve_contact_ambiguity(recipient, exact=True)
        if resolved.get("status") in ("AMBIGUOUS_CONTACT","CONTACT_CHECK_UNAVAILABLE"):
            return {**resolved, "success": False, "verified": False, "execution_target": EXECUTION_TARGET_NAME}
        target = resolved.get("contact", recipient)
        opened = desktop_action("open_chat", target)
        if not opened.get("success"):
            return opened
        return {
            "success": True,
            "verified": True,
            "status": "DRAFT_PREPARED",
            "recipient": target,
            "draft_text": message,
            "requires_confirmation": True,
            "execution_target": EXECUTION_TARGET_NAME,
            "message": f"{target} ki chat khol di hai. Draft preview ready hai; send karne ke liye confirm karo.",
        }

    def execute_send_file(self, recipient: str, file_path: str, caption: str = "", force_send: bool = False) -> Dict[str, Any]:
        """Approval-gated WhatsApp Desktop file/document/image attachment sender."""
        from core.operator_actions import allowed
        if not allowed("whatsapp_send_message"):
            return {"success": False, "verified": False, "status": "DENIED", "message": "Disabled by owner in Operator access."}
        if not force_send:
            return {"success": False, "verified": False, "status": "CONFIRMATION_REQUIRED",
                    "requires_confirmation": True, "execution_target": EXECUTION_TARGET_NAME,
                    "message": f"'{recipient}' ko file bhejne se pehle confirmation chahiye."}
        from actions.file_controller import _guard_path
        try:
            guarded = _guard_path(file_path)
        except Exception as exc:
            return {"success": False, "verified": False, "status": "INVALID_FILE_PATH",
                    "execution_target": EXECUTION_TARGET_NAME, "message": f"Invalid file path: {exc}"}
        if not guarded.is_file() or guarded.stat().st_size == 0 or guarded.stat().st_size > 64 * 1024 * 1024:
            return {"success": False, "verified": False, "status": "INVALID_FILE",
                    "execution_target": EXECUTION_TARGET_NAME, "message": "Existing non-empty file (<= 64 MiB) chahiye."}
        resolved = resolve_contact_ambiguity(recipient, exact=True)
        if resolved.get("status") in ("AMBIGUOUS_CONTACT","CONTACT_CHECK_UNAVAILABLE"):
            return {**resolved, "success": False, "verified": False, "execution_target": EXECUTION_TARGET_NAME}
        target = resolved.get("contact", recipient)
        from actions.whatsapp_desktop_dom import desktop_action, desktop_connection_ready, ENDPOINT
        if desktop_connection_ready():
            from actions.browser_automation import browser_automation_engine
            async def run_attach():
                from playwright.async_api import async_playwright
                import urllib.parse as _up
                async with async_playwright() as pw:
                    browser = await pw.chromium.connect_over_cdp(ENDPOINT, timeout=5000)
                    try:
                        pages = [p for c in browser.contexts for p in c.pages if _up.urlparse(p.url).hostname == "web.whatsapp.com"]
                        if len(pages) != 1:
                            return {"success": False, "verified": False, "status": "DESKTOP_PAGE_UNAVAILABLE", "message": "Installed WhatsApp chat page exact match nahi mila."}
                        page = pages[0]
                        from actions.whatsapp_desktop_dom import open_chat
                        err = await open_chat(page, target)
                        if err:
                            return err
                        attach = page.locator('button[aria-label*="Attach"], span[data-icon="plus"], span[data-icon="clip"]').filter(visible=True)
                        if await attach.count() < 1:
                            return {"success": False, "verified": False, "status": "ATTACHMENT_CONTROL_UNAVAILABLE", "message": "WhatsApp Desktop attach control nahi mila."}
                        await attach.first.click()
                        file_input = page.locator('input[type="file"]').first
                        await file_input.set_input_files(str(guarded))
                        send_btn = page.locator('span[data-icon="send"], button[aria-label="Send"]').filter(visible=True)
                        await send_btn.first.wait_for(state="visible", timeout=5000)
                        if caption:
                            cap_box = page.locator('[contenteditable="true"][aria-label*="caption" i], div[role="textbox"][contenteditable="true"]').filter(visible=True)
                            if await cap_box.count() >= 1:
                                await cap_box.first.fill(caption)
                        out_msgs = page.locator("div.message-out")
                        before_out = await out_msgs.count()
                        await send_btn.first.click()
                        verified_send = False
                        for _ in range(12):
                            await page.wait_for_timeout(250)
                            if await out_msgs.count() > before_out:
                                verified_send = True
                                break
                        if verified_send:
                            return {"success": True, "verified": True, "status": "FILE_SUBMITTED_UI_VERIFIED",
                                    "recipient": target, "file_name": guarded.name, "execution_target": EXECUTION_TARGET_NAME,
                                    "message": f"{target} ko '{guarded.name}' WhatsApp Desktop par bhej kar verify kar diya."}
                        return {"success": True, "verified": False, "status": "FILE_SUBMITTED_UI_UNVERIFIED",
                                "recipient": target, "file_name": guarded.name, "execution_target": EXECUTION_TARGET_NAME,
                                "message": f"{target} ko '{guarded.name}' submit hua hai, lekin outgoing bubble verify nahi hua."}
                    finally:
                        await browser.close()
            try:
                return browser_automation_engine.run(run_attach(), timeout=35)
            except Exception as exc:
                return {"success": False, "verified": False, "status": "ATTACHMENT_UNVERIFIED",
                        "execution_target": EXECUTION_TARGET_NAME, "message": f"Attachment send verify nahi hua: {type(exc).__name__}"}
        opened = desktop_action("open_chat", target)
        if not opened.get("success"):
            return opened
        return {
            "success": False,
            "verified": False,
            "status": "ATTACHMENT_CONTROL_UNAVAILABLE",
            "recipient": target,
            "file_name": guarded.name,
            "execution_target": EXECUTION_TARGET_NAME,
            "message": f"{target} ki chat khol di hai; WhatsApp Desktop UI mein verifiable file-picker control expose nahi hua, file manually attach karo.",
        }

    def execute_focus_call(self):
        from actions.whatsapp_desktop_icons import execute_call_control
        with _COMMUNICATION_LOCK:
            return execute_call_control("focus_call")

    def check_opt_in_incoming_call_event(self, *, enabled: bool = False) -> Dict[str, Any]:
        """Lightweight opt-in incoming call awareness via native WhatsApp popup title/HWND (never OCR polling)."""
        if not enabled:
            return {"incoming": False, "opted_in": False, "execution_target": EXECUTION_TARGET_NAME}
        try:
            chat = win32_find_whatsapp_hwnd()
            if not chat:
                return {"incoming": False, "opted_in": True, "execution_target": EXECUTION_TARGET_NAME}
            from actions.whatsapp_desktop_icons import _native_voice_windows
            popups = _native_voice_windows(chat)
            if popups:
                event_id = f"wa_popup_{popups[0]}"
                if event_id not in _CALL_NOTIFICATION_DEDUP_CACHE:
                    _CALL_NOTIFICATION_DEDUP_CACHE[event_id] = time.time()
                    return {
                        "incoming": True,
                        "opted_in": True,
                        "event_id": event_id,
                        "hwnd": popups[0],
                        "message": "Boss, WhatsApp Desktop par native call window detect hui hai (Check calls dabayein).",
                        "execution_target": EXECUTION_TARGET_NAME,
                    }
        except Exception:
            pass
        return {"incoming": False, "opted_in": True, "execution_target": EXECUTION_TARGET_NAME}

    def _verified_call_control(self, action, state):
        from actions.whatsapp_desktop_dom import desktop_action

        result = desktop_action(action)
        if result.get("success") and result.get("verified"):
            call_state_machine.transition_to(state)
            call_state_machine.phase = result.get(
                "call_phase", "ENDED" if state == STATE_ENDED else "CALL_UI_ACTIVE"
            )
            call_state_machine.peer_connected = state == STATE_ACTIVE and result.get("peer_connected") is True
            if state == STATE_ENDED:
                self._outgoing_hold_until = 0.0
        return result

    def detect_incoming_call(self) -> Dict[str, Any]:
        """Detects incoming WhatsApp call events and deduplicates notifications."""
        # Event check
        if call_state_machine.state == STATE_INCOMING:
            caller = call_state_machine.current_contact or "Unknown Caller"
            event_id = f"inc_{caller}_{int(call_state_machine.call_start_time)}"
            now = time.time()
            if event_id in _CALL_NOTIFICATION_DEDUP_CACHE:
                return {"incoming": False, "deduplicated": True, "execution_target": EXECUTION_TARGET_NAME}

            _CALL_NOTIFICATION_DEDUP_CACHE[event_id] = now
            return {
                "incoming": True,
                "caller": caller,
                "message": f"Boss, {caller} ka WhatsApp call aa raha hai.",
                "event_id": event_id,
                "execution_target": EXECUTION_TARGET_NAME
            }

        return {"incoming": False, "execution_target": EXECUTION_TARGET_NAME}


# Global Singleton Instance
windows_whatsapp_desktop_executor = WindowsWhatsAppDesktopExecutor()


def send_windows_whatsapp_desktop_message(recipient: str, message: str, **kwargs) -> Dict[str, Any]:
    """Public helper function for installed Windows WhatsApp Desktop messaging."""
    return windows_whatsapp_desktop_executor.execute_send_message(recipient=recipient, message=message, **kwargs)
