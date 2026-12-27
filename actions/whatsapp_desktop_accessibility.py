"""Named native WhatsApp call controls using the installed UIA backend.

Never uses guessed coordinates, keyboard shortcuts, browser tabs or other apps.
An attempted action is never retried through a second backend.
"""
import re
import time
import threading

_inventory_lock = threading.Lock()
_inventory_thread = None

CALL_ACTIONS = ("voice_call", "video_call", "answer", "decline", "end_call")
LABELS = {
    "voice_call": ("Voice call", "Audio call", "Start voice call"),
    "video_call": ("Video call", "Start video call"),
    "answer": ("Accept", "Answer", "Accept call", "Answer call"),
    "decline": ("Decline", "Reject", "Decline call", "Reject call"),
    "end_call": ("End call", "Hang up"),
}


def _name(control):
    try:
        raw = control.window_text() if control is not None else ""
    except Exception:
        return ""
    return re.sub(r"\s*\((?:Ctrl|Control|Alt|Shift)[^)]*\)\s*$", "", str(raw or ""), flags=re.I).strip().casefold()


def _collect_inventory():
    from pywinauto import Desktop
    import psutil
    windows = []
    for window in Desktop(backend="uia").windows():
        try:
            process = psutil.Process(window.element_info.process_id)
            name = process.name().casefold()
            owned = name in ("whatsapp.exe", "whatsapp.root.exe")
            if name == "msedgewebview2.exe":
                owned = any(arg.casefold() == "--webview-exe-name=whatsapp.root.exe" for arg in process.cmdline())
            if owned and window.is_visible():
                buttons = [button for button in window.descendants(control_type="Button") if button.is_visible() and button.is_enabled()]
                windows.append({"window": window, "buttons": buttons})
        except (psutil.Error, RuntimeError):
            continue
    return windows


def _inventory():
    """Bound read-only UIA scanning; a stalled provider must never delay input.

    Only one scan may remain in flight. The worker performs no actions, so a
    timeout cannot trigger a delayed call or duplicate backend attempt.
    """
    global _inventory_thread
    result = []
    def collect():
        import pythoncom
        pythoncom.CoInitialize()
        try:
            result.extend(_collect_inventory())
        except Exception as exc:
            import logging
            logging.getLogger(__name__).debug('WhatsApp UIA inventory unavailable: %s',type(exc).__name__)
        finally:
            pythoncom.CoUninitialize()
    with _inventory_lock:
        if _inventory_thread and _inventory_thread.is_alive():
            return []
        worker = threading.Thread(target=collect, daemon=True, name='WhatsAppUIAScan')
        _inventory_thread = worker
        worker.start()
    worker.join(timeout=2)
    return [] if worker.is_alive() else result


def _buttons(windows, action):
    names = {name.casefold() for name in LABELS[action]}
    return [(entry, button) for entry in windows for button in entry["buttons"] if _name(button) in names]


def _matches_call_label(raw_name: str, action: str, recipient: str = "") -> bool:
    cleaned = re.sub(r"\s*\((?:Ctrl|Control|Alt|Shift)[^)]*\)\s*$", "", str(raw_name or ""), flags=re.I).strip().casefold()
    if not cleaned:
        return False
    rec_low = str(recipient or "").strip().casefold()
    for candidate in LABELS[action]:
        c_low = candidate.casefold()
        if cleaned == c_low:
            return True
        if rec_low and (cleaned == f"{c_low} {rec_low}" or cleaned == f"{c_low} with {rec_low}"):
            return True
    return False


def header_control(hwnd, recipient, action):
    """Read only the active conversation header, never call-history buttons.
    Accepts all versioned WhatsApp Desktop call labels case-insensitively."""
    from pywinauto.uia_defines import IUIA
    import win32gui
    if action not in ("voice_call", "video_call") or not recipient.strip():
        return None
    u = IUIA().iuia
    root = u.ElementFromHandle(hwnd)
    first = None
    for candidate in LABELS[action]:
        found = root.FindFirst(4, u.CreatePropertyCondition(30005, candidate))
        if found and found.CurrentControlType == 50000:
            first = found
            break
    if first is None:
        # Case-insensitive fallback scan strictly inside top header buttons
        btn_cond = u.CreatePropertyCondition(30003, 50000)
        all_btns = root.FindAll(4, btn_cond)
        l, t, r, b = win32gui.GetWindowRect(hwnd)
        header_bottom = t + (b - t) * 0.30
        for i in range(all_btns.Length):
            el = all_btns.GetElement(i)
            try:
                if el.CurrentIsOffscreen or not el.CurrentIsEnabled:
                    continue
                br = el.CurrentBoundingRectangle
                if br.top < t or br.bottom > header_bottom or br.left < l + (r - l) * 0.14:
                    continue
                if _matches_call_label(el.CurrentName, action, recipient):
                    first = el
                    break
            except Exception:
                continue
    if first is None:
        return None
    header = u.ControlViewWalker.GetParentElement(first)
    if header is None:
        return None
    rect = header.CurrentBoundingRectangle
    l, t, r, b = win32gui.GetWindowRect(hwnd)
    if not (l + (r-l)*.14 < rect.left < rect.right <= r+2 and
            t <= rect.top < rect.bottom < t + (b-t)*.32):
        return None
    children = header.FindAll(2, u.CreateTrueCondition())
    if children is None:
        return None
    buttons, names = [], []
    for i in range(children.Length):
        try:
            e = children.GetElement(i)
            if e is None or e.CurrentIsOffscreen:
                continue
            cname = str(e.CurrentName or "")
            if e.CurrentControlType == 50000 and e.CurrentIsEnabled and _matches_call_label(cname, action, recipient):
                buttons.append(e)
            if e.CurrentControlType == 50020 and cname.strip().casefold() == recipient.strip().casefold():
                names.append(e)
        except Exception:
            continue
    if len(names) == len(buttons) == 1 and u.CompareElements(first, buttons[0]):
        return buttons[0]
    return None


def _invoke_interface(control):
    if control is None:
        return None
    try:
        from pywinauto.controls.uiawrapper import UIAWrapper
        from pywinauto.uia_element_info import UIAElementInfo
        return UIAWrapper(UIAElementInfo(control)).iface_invoke
    except (ImportError, TypeError, AttributeError, RuntimeError):
        return None


def _header_call(action, recipient):
    from actions.whatsapp_desktop_dom import failed
    from actions.whatsapp_desktop_icons import _native_voice_windows, _call_text
    from actions.windows_whatsapp_desktop_executor import win32_find_whatsapp_hwnd
    from actions.whatsapp_desktop_visual import physical_pixel_coordinates
    from core.execution_control import execution_cancelled
    import win32gui
    hwnd = win32_find_whatsapp_hwnd()
    if not hwnd or win32gui.GetForegroundWindow() != hwnd:
        return failed("WhatsApp focus changed.", "RECIPIENT_UNVERIFIED")
    with physical_pixel_coordinates():
        control = header_control(hwnd, recipient, action)
        if control is None:
            return None
        invoke = _invoke_interface(control)
        if not invoke:
            return None
        if _native_voice_windows(hwnd):
            return failed("A WhatsApp call window is already open.", "CALL_ALREADY_ACTIVE")
        if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
            return failed("Call cancelled before invocation.", "CANCELLED")
        # Nothing after this boundary may fall through to a second adapter.
        result = failed("Call attempted. Check WhatsApp for the outcome.", "CALL_UNVERIFIED")
        result.update(attempted=True, recipient_verified=True, control_found=True,
                      call_phase="UNVERIFIED", peer_connected=False)
        try:
            invoke.Invoke()
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline and not execution_cancelled():
                popup = win32gui.GetForegroundWindow()
                if popup and popup != hwnd and popup in _native_voice_windows(hwnd):
                    lines = {line.strip().casefold().rstrip(".…").strip() for line in _call_text(popup)}
                    if recipient.strip().casefold() in lines:
                        phase = next((v for k, v in (("busy","BUSY"), ("no answer","UNANSWERED"),
                            ("call ended","ENDED"), ("call failed","FAILED"), ("ringing","RINGING"),
                            ("calling","INITIATING_CALL")) if k in lines), None)
                        if not phase and any(re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", x) for x in lines):
                            phase = "CONNECTED"
                        if phase:
                            active = phase in ("INITIATING_CALL","RINGING","CONNECTED")
                            result.update(success=active, verified=True, status="CALL_UI_ACTIVE" if active else "CALL_"+phase,
                                          call_phase=phase, peer_connected=phase=="CONNECTED",
                                          message="WhatsApp call " + phase.lower().replace("_"," ") + ".")
                            break
                time.sleep(.12)
        except Exception as exc:
            result["diagnostic"] = type(exc).__name__
        return result


def execute_accessible_call(action, recipient="", *, current_only=False):
    from actions.whatsapp_desktop_dom import failed
    if action not in CALL_ACTIONS:
        return failed("Unsupported native call action.", "UNSUPPORTED")
    attempted = False
    try:
        if action in ("voice_call", "video_call") and not current_only and recipient.strip():
            from actions.whatsapp_desktop_visual import execute_visual
            selected = execute_visual("open_chat", recipient)
            if not selected.get("verified") or not selected.get("success"):
                return selected
            native = _header_call(action, recipient)
            if native is not None:
                return native
        if action in ("voice_call", "video_call") and (current_only or not recipient.strip()):
            if not recipient.strip():
                return failed("Exact WhatsApp contact name do.", "RECIPIENT_REQUIRED")
            from actions.whatsapp_desktop_visual import execute_visual
            selected = execute_visual("open_chat", recipient, current_only=True) if current_only else execute_visual("open_chat", recipient)
            if not selected.get("success") or not selected.get("verified"):
                return selected
        windows = _inventory()
        if not windows:
            return failed("Native WhatsApp accessibility unavailable.", "ACCESSIBILITY_CONTROL_UNAVAILABLE")
        if action in ("voice_call", "video_call") and _buttons(windows, "end_call"):
            return failed("WhatsApp call pehle se active hai; doosri call nahi ki.", "CALL_ALREADY_ACTIVE")
        controls = _buttons(windows, action)
        if len(controls) != 1:
            return failed("Exact unique native WhatsApp call control nahi mila.", "ACCESSIBILITY_CONTROL_UNAVAILABLE")
        entry, button = controls[0]
        if action in ("voice_call", "video_call"):
            # Recheck the selected conversation immediately before invoking.
            from actions.windows_whatsapp_desktop_executor import win32_find_whatsapp_hwnd
            from actions.whatsapp_desktop_visual import WhatsAppObservation, physical_pixel_coordinates
            from actions.whatsapp_number_navigation import recipient_matches
            import win32gui
            hwnd = win32_find_whatsapp_hwnd()
            if not hwnd or entry["window"].handle != hwnd or win32gui.GetForegroundWindow() != hwnd:
                return failed("WhatsApp call control lost focus.", "RECIPIENT_UNVERIFIED")
            with physical_pixel_coordinates():
                matches = recipient_matches(WhatsAppObservation(hwnd), recipient,
                                            current_only=current_only)
            if not matches or win32gui.GetForegroundWindow() != hwnd:
                return failed("Call recipient badal gaya; call nahi ki.", "RECIPIENT_UNVERIFIED")
        from core.execution_control import execution_cancelled
        if execution_cancelled():return failed('Call request cancel/timeout hui; call nahi ki.','CANCELLED')
        attempted = True
        button.invoke()
        for _ in range(12):
            state = _inventory()
            ends = _buttons(state, "end_call")
            if action in ("end_call", "decline"):
                if state and not ends and not _buttons(state, "answer"):
                    return {"success": True, "verified": True, "status": "CALL_ENDED", "message": "WhatsApp call controls band ho gaye."}
            elif len(ends) == 1 and (action != "answer" or not _buttons(state, "answer")):
                return {"success": True, "verified": True, "status": "CALL_UI_ACTIVE", "message": "WhatsApp call controls active hain. Peer connection abhi confirm nahi hai."}
            time.sleep(.25)
        return failed("Native call control invoke hua, lekin state verify nahi hui; dobara automatically attempt nahi kiya.", "CALL_UNVERIFIED")
    except Exception as exc:
        return failed(f"Native WhatsApp call control unavailable: {type(exc).__name__}", "CALL_UNVERIFIED" if attempted else "ACCESSIBILITY_CONTROL_UNAVAILABLE")
