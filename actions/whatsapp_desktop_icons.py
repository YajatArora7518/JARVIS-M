"""Locate the observed WhatsApp phone glyph; never reuse fixed click positions."""
from pathlib import Path
import re
import tempfile
import time


def find_voice_icon(state):
    import cv2
    import numpy as np
    path = Path(__file__).resolve().parent.parent / "assets" / "whatsapp_voice_call.png"
    if not path.is_file():
        return None
    template = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if template is None:
        return None
    frame = cv2.cvtColor(np.asarray(state.image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    region = frame[40:110, int(state.chat_left):]
    peaks = []
    for scale in (.8, 1.0, 1.25, 1.5):
        glyph = cv2.resize(template, None, fx=scale, fy=scale)
        if glyph.shape[0] >= region.shape[0] or glyph.shape[1] >= region.shape[1]:
            continue
        # The shipped glyph is light-on-dark; Windows WhatsApp also has a
        # dark-on-light theme. Match both polarities, with the same threshold.
        score = np.maximum(cv2.matchTemplate(region, glyph, cv2.TM_CCOEFF_NORMED),
                           cv2.matchTemplate(region,255-glyph,cv2.TM_CCOEFF_NORMED))
        _, confidence, _, point = cv2.minMaxLoc(score)
        if confidence >= .90:
            masked = score.copy()
            x, y = point
            masked[max(0, y-glyph.shape[0]):y+glyph.shape[0], max(0, x-glyph.shape[1]):x+glyph.shape[1]] = -1
            if cv2.minMaxLoc(masked)[1] >= .90:
                return None
            center = (int(state.chat_left) + point[0] + glyph.shape[1] / 2, 40 + point[1] + glyph.shape[0] / 2)
            peaks.append((confidence, center))
    if not peaks:
        return None
    # Require a unique match, including separate occurrences at the same scale.
    confidence, center = max(peaks)
    for _, alternative in peaks:
        if abs(alternative[0] - center[0]) > 24 or abs(alternative[1] - center[1]) > 24:
            return None
    return {"x": center[0], "y": center[1], "confidence": confidence}


def _owned_window(hwnd):
    import psutil
    import win32process
    process = psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1])
    name = process.name().casefold()
    return name in ("whatsapp.root.exe", "whatsapp.exe") or name == "msedgewebview2.exe" and any(arg.casefold() == "--webview-exe-name=whatsapp.root.exe" for arg in process.cmdline())


def _ocr_lines_with_paddle_fallback(image_path: Path) -> list:
    """Prefer local PaddleOCR-ONNX (rapidocr-onnxruntime); fall back cleanly to Windows OCR."""
    try:
        from config import get_runtime_config
        use_paddle = bool(get_runtime_config().get("paddle_ocr_enabled", True))
    except Exception:
        use_paddle = True
    if use_paddle:
        try:
            from core.paddle_ocr_engine import get_paddle_ocr
            res = get_paddle_ocr().extract_text(image_path)
            if res.get("success") and res.get("lines"):
                return [str(item.get("text") or "").strip() for item in res["lines"] if str(item.get("text") or "").strip()]
        except Exception:
            pass
    from actions.whatsapp_desktop_visual import recognize_image
    return [line["text"].strip() for line in recognize_image(image_path)]


def _call_text(hwnd):
    import win32gui
    from PIL import ImageGrab
    if win32gui.GetForegroundWindow() != hwnd or not _owned_window(hwnd):
        return []
    with tempfile.TemporaryDirectory(prefix="jarvis_call_ocr_") as directory:
        path = Path(directory) / "call.png"
        ImageGrab.grab(bbox=win32gui.GetWindowRect(hwnd), all_screens=True).save(path)
        return _ocr_lines_with_paddle_fallback(path)


def _native_voice_windows(chat):
    """Return separate visible Voice call windows owned by the chat process."""
    import win32gui
    import win32process

    pid = win32process.GetWindowThreadProcessId(chat)[1]
    windows = []

    def collect(hwnd, _):
        if (hwnd != chat and win32gui.IsWindowVisible(hwnd)
                and win32gui.GetWindowText(hwnd).strip().casefold() in {"voice call", "video call"}
                and win32process.GetWindowThreadProcessId(hwnd)[1] == pid):
            windows.append(hwnd)

    win32gui.EnumWindows(collect, None)
    return windows


def color_call_button(image, color):
    """Require one solid, pill-shaped call control in the bottom toolbar."""
    import cv2
    import numpy as np
    rgb = np.asarray(image.convert("RGB"))
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mask = ((hsv[:, :, 0] < 12) | (hsv[:, :, 0] > 170)) if color == "red" else ((hsv[:, :, 0] > 35) & (hsv[:, :, 0] < 90))
    mask = (mask & (hsv[:, :, 1] > 130) & (hsv[:, :, 2] > 110)).astype("uint8") * 255
    mask[:int(image.height * .7)] = 0
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    matches = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if 40 <= w <= 180 and 25 <= h <= 80 and 1.2 <= w/h <= 4 and cv2.contourArea(contour)/(w*h) > .65:
            matches.append((x+w/2, y+h/2))
    return matches[0] if len(matches) == 1 else None


def _inspect_uia_call_controls(hwnd):
    """Best-effort Windows UIAutomation inspection of native WhatsApp Desktop call window controls."""
    info = {
        "caller": None,
        "mute_call": None,
        "unmute_call": None,
        "camera_on": None,
        "camera_off": None,
        "audio_device": None,
        "camera_device": None,
        "call_muted": None,
        "camera_disabled": None,
    }
    try:
        from pywinauto import Desktop
        win = Desktop(backend="uia").window(handle=hwnd)
        buttons = win.descendants(control_type="Button")
        for btn in buttons[:30]:
            try:
                name = str(btn.window_text() or "").strip()
            except Exception:
                continue
            low = name.casefold()
            if not low:
                continue
            if "unmute" in low or "microphone off" in low:
                info["unmute_call"] = btn
                info["call_muted"] = True
            elif "mute" in low and "unmute" not in low:
                info["mute_call"] = btn
                info["call_muted"] = False
            elif any(tok in low for tok in ("turn on camera", "start video", "camera on", "enable video", "turn camera on")):
                info["camera_on"] = btn
                info["camera_disabled"] = True
            elif any(tok in low for tok in ("turn off camera", "stop video", "camera off", "disable video", "turn camera off")):
                info["camera_off"] = btn
                info["camera_disabled"] = False
            elif any(tok in low for tok in ("camera settings", "switch camera", "video settings", "flip camera")):
                info["camera_device"] = btn
            elif any(tok in low for tok in ("audio", "speaker", "device", "microphone settings")):
                info["audio_device"] = btn
        for txt in win.descendants(control_type="Text")[:12]:
            try:
                val = str(txt.window_text() or "").strip()
            except Exception:
                continue
            if (val and not re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", val)
                    and val.casefold() not in {"calling...", "calling…", "ringing...", "ringing…", "voice call", "video call", "end-to-end encrypted"}):
                info["caller"] = val
                break
    except Exception:
        pass
    return info


def _capture_call(hwnd):
    import hashlib
    import win32gui
    from PIL import ImageGrab
    if win32gui.GetForegroundWindow() != hwnd or not _owned_window(hwnd):
        return None
    rect = win32gui.GetWindowRect(hwnd)
    image = ImageGrab.grab(bbox=rect)
    with tempfile.TemporaryDirectory(prefix="jarvis_call_control_") as directory:
        path = Path(directory)/"call.png"
        image.save(path)
        texts = _ocr_lines_with_paddle_fallback(path)
    if any("search or start a new chat" in text.casefold() for text in texts):
        return None  # The ordinary chat window is not a call-control dialog.
    incoming = any(re.search(r"\b(incoming (?:voice |video )?call|is calling)\b", text, re.I) for text in texts)
    timer = any(re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", text) for text in texts)
    pending = any(text.casefold() in ("calling...", "calling…", "ringing...", "ringing…") for text in texts)
    identity_text = "\n".join(text for text in texts if not re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", text))
    uia = _inspect_uia_call_controls(hwnd)
    return {"hwnd": hwnd, "rect": rect, "incoming": incoming, "active": timer or pending,
            "is_video": any("video" in t.casefold() for t in texts) or bool(uia.get("camera_on") or uia.get("camera_off")),
            "identity": hashlib.sha256(identity_text.encode("utf-8")).hexdigest(),
            "caller": uia.get("caller"),
            "call_muted": uia.get("call_muted"),
            "camera_disabled": uia.get("camera_disabled"),
            "uia": uia,
            "red": color_call_button(image, "red"), "green": color_call_button(image, "green")}


def execute_call_control(action, *, expected=None):
    from actions.whatsapp_desktop_visual import physical_pixel_coordinates
    with physical_pixel_coordinates():
        return _execute_call_control_impl(action, expected=expected)


def _execute_call_control_impl(action, *, expected=None):
    from actions.whatsapp_desktop_dom import failed
    import win32gui
    import pyautogui
    from actions.windows_whatsapp_desktop_executor import win32_activate_hwnd
    from core.execution_control import execution_cancelled
    windows = []
    def collect(hwnd, _):
        try:
            if win32gui.IsWindowVisible(hwnd) and not win32gui.IsIconic(hwnd) and _owned_window(hwnd):
                windows.append(hwnd)
        except Exception:
            pass
    win32gui.EnumWindows(collect, None)

    # Prefer dedicated native Voice/Video call windows first; skip inner WebView2 chat wrappers.
    def _is_named_call_win(h):
        try:
            return win32gui.GetWindowText(h).strip().casefold() in {"voice call", "video call"}
        except Exception:
            return False

    named_call_windows = [h for h in windows if _is_named_call_win(h)]
    scan_order = named_call_windows if named_call_windows else windows

    def _dedupe_overlapping(snaps):
        """Collapse outer WhatsApp.Root + inner WebView2 HWNDs showing the exact same call."""
        unique = []
        for s in snaps:
            sr = s["rect"]
            same = False
            for idx, ex in enumerate(unique):
                er = ex["rect"]
                overlap_rect = (
                    abs(sr[0] - er[0]) <= 24 and abs(sr[1] - er[1]) <= 24
                    and abs(sr[2] - er[2]) <= 24 and abs(sr[3] - er[3]) <= 24
                )
                same_id = bool(s.get("identity") and s.get("identity") == ex.get("identity"))
                if overlap_rect or same_id:
                    same = True
                    # Keep the larger outer window (WhatsApp.Root) over the inner WebView2 frame.
                    s_area = max(0, sr[2] - sr[0]) * max(0, sr[3] - sr[1])
                    e_area = max(0, er[2] - er[0]) * max(0, er[3] - er[1])
                    if s_area > e_area:
                        unique[idx] = s
                    break
            if not same:
                unique.append(s)
        return unique

    candidates = []
    observed = []
    for hwnd in scan_order[:6]:
        if execution_cancelled():
            return failed("Call action cancelled before input.", "CANCELLED")
        if not win32_activate_hwnd(hwnd):
            continue
        snapshot = _capture_call(hwnd)
        if not snapshot or not (snapshot["active"] or snapshot["incoming"]):
            continue
        observed.append(snapshot)
        matches = (action == "inspect" or
                   (snapshot["incoming"] if action in ("answer", "decline") else snapshot["active"] and not snapshot["incoming"]))
        if matches:
            candidates.append(snapshot)
    candidates = _dedupe_overlapping(candidates)
    if len(candidates) > 1 or (not named_call_windows and len(windows) > 4):
        return failed("More than one call window may match. Select the call in WhatsApp.", "CALL_TARGET_AMBIGUOUS")
    if not observed:
        return failed("Native call ki active/incoming window verify nahi hui.", "ICON_CONTROL_UNAVAILABLE")
    if not candidates:
        if action in ("answer", "decline"):
            return failed("No incoming WhatsApp call was observed.", "NO_INCOMING_CALL")
        return failed("No active WhatsApp call was observed.", "CALL_NOT_ACTIVE")
    selected = candidates[0]
    target = (selected["hwnd"], selected["rect"], selected["incoming"], selected.get("identity"))
    uia = selected.get("uia") or {}
    if action == "inspect":
        incoming = selected["incoming"]
        controls = (["answer"] if selected["green"] else []) + (["decline"] if selected["red"] else []) if incoming else (["end_call"] if selected["red"] else [])
        if not incoming:
            controls.append("focus_call")
            if uia.get("mute_call") is not None:
                controls.append("mute_call")
            if uia.get("unmute_call") is not None:
                controls.append("unmute_call")
            if uia.get("camera_off") is not None:
                controls.append("camera_off")
            if uia.get("camera_on") is not None:
                controls.append("camera_on")
        caller = selected.get("caller")
        msg = (f"Incoming WhatsApp {'video ' if selected.get('is_video') else ''}call observed{' from ' + caller if caller else ''}."
               if incoming else f"WhatsApp call controls observed{' (' + caller + ')' if caller else ''}. Peer connection is unverified.")
        return {"success": True, "verified": True,
                "status": "INCOMING_CALL_DETECTED" if incoming else "CALL_UI_ACTIVE",
                "message": msg,
                "caller": caller, "is_video": bool(selected.get("is_video")),
                "call_muted": selected.get("call_muted"),
                "camera_disabled": selected.get("camera_disabled"),
                "controls": controls, "target": target}
    if expected is not None and expected != target:
        return failed("WhatsApp call window or state changed. Check calls again.", "CALL_TARGET_CHANGED")
    if action == "focus_call":
        focused = bool(win32_activate_hwnd(selected["hwnd"]))
        return {"success": focused, "verified": focused,
                "status": "VERIFIED_SUCCESS" if focused else "CALL_CONTROL_UNAVAILABLE",
                "message": "WhatsApp call window focused." if focused else "Could not focus WhatsApp call window."}
    if action in ("mute_call", "unmute_call"):
        btn = uia.get(action)
        if btn is None:
            return failed("WhatsApp call mute/unmute control was not reliably exposed by the desktop window.", "CONTROL_NOT_FOUND")
        if execution_cancelled():
            return failed("Call action cancelled before input.", "CANCELLED")
        try:
            btn.invoke()
            return {"success": True, "verified": True, "status": "VERIFIED_SUCCESS",
                    "call_muted": action == "mute_call",
                    "message": "WhatsApp call microphone muted." if action == "mute_call" else "WhatsApp call microphone unmuted."}
        except Exception as exc:
            return failed(f"WhatsApp call {action} unavailable: {type(exc).__name__}", "CALL_CONTROL_UNAVAILABLE")
    if action in ("camera_on", "camera_off"):
        btn = uia.get(action)
        if btn is None:
            return failed("WhatsApp video call camera on/off control was not reliably exposed by the desktop window.", "CONTROL_NOT_FOUND")
        if execution_cancelled():
            return failed("Call camera action cancelled before input.", "CANCELLED")
        try:
            btn.invoke()
            return {"success": True, "verified": True, "status": "VERIFIED_SUCCESS",
                    "camera_disabled": action == "camera_off",
                    "message": "WhatsApp call camera turned off." if action == "camera_off" else "WhatsApp call camera turned on."}
        except Exception as exc:
            return failed(f"WhatsApp call {action} unavailable: {type(exc).__name__}", "CALL_CONTROL_UNAVAILABLE")
    if action in ("switch_audio_device", "list_audio_devices"):
        from actions.system_telemetry import get_audio_devices_info
        devices = get_audio_devices_info()
        exposed = uia.get("audio_device") is not None
        return {"success": False if action == "switch_audio_device" else True,
                "verified": action == "list_audio_devices",
                "status": "CALL_CONTROL_UNAVAILABLE" if action == "switch_audio_device" else "DEVICES_OBSERVED",
                "device_picker_exposed": exposed,
                "audio_devices": devices,
                "message": ("Interactive device selection inside WhatsApp audio menu requires user selection."
                            if exposed else "WhatsApp Desktop did not expose a reliable per-call audio device control.")}
    if action in ("select_camera_device", "list_camera_devices"):
        exposed = uia.get("camera_device") is not None
        return {"success": False, "verified": False, "status": "CALL_CONTROL_UNAVAILABLE",
                "device_picker_exposed": exposed,
                "message": ("Interactive camera selection inside WhatsApp video menu requires user selection."
                            if exposed else "WhatsApp Desktop did not expose a reliable per-call camera switcher control.")}
    point = selected["green"] if action == "answer" else selected["red"]
    if not point:
        return failed("The required WhatsApp call control was not found.", "CONTROL_NOT_FOUND")
    if execution_cancelled():
        return failed("Call action cancelled before input.", "CANCELLED")
    if win32gui.GetForegroundWindow() != selected["hwnd"] or win32gui.GetWindowRect(selected["hwnd"]) != selected["rect"]:
        return failed("Call control/window badal gaya; click nahi kiya.", "CALL_CONTROL_UNAVAILABLE")
    pyautogui.click(selected["rect"][0]+point[0], selected["rect"][1]+point[1])
    time.sleep(.5)
    if not win32gui.IsWindow(selected["hwnd"]) and action in ("end_call", "decline"):
        return {"success": True, "verified": True, "status": "CALL_ENDED", "message": "WhatsApp call window band ho gayi."}
    after = _capture_call(selected["hwnd"])
    if after and action == "answer" and after["active"] and not after["incoming"]:
        return {"success": True, "verified": True, "status": "CALL_UI_ACTIVE", "message": "Incoming call ka active state verify hua."}
    if after and action in ("end_call", "decline") and not after["red"] and not after["incoming"] and not after["active"]:
        return {"success": True, "verified": True, "status": "CALL_ENDED", "message": "Call ke active controls band ho gaye."}
    return failed("Call control click hua, state verify nahi hui; dobara attempt nahi kiya.", "CALL_UNVERIFIED")


def workspace_call_control(action, *, expected=None):
    from actions.whatsapp_desktop_visual import physical_pixel_coordinates
    from actions.whatsapp_desktop_dom import failed

    if action != "inspect" and (action not in {"answer", "decline", "end_call", "mute_call", "unmute_call", "camera_on", "camera_off", "focus_call"} or expected is None):
        return failed("Check the call before using a control.", "CALL_TARGET_UNVERIFIED")
    with physical_pixel_coordinates():
        return execute_call_control(action, expected=expected)


def execute_icon_call(action, recipient="", *, current_only=False):
    from actions.whatsapp_desktop_visual import physical_pixel_coordinates

    with physical_pixel_coordinates():
        return _execute_icon_call(action, recipient, current_only=current_only)


def _execute_icon_call(action, recipient="", *, current_only=False):
    from actions.whatsapp_desktop_dom import failed
    if action in ("answer", "decline", "end_call"):
        try:
            return execute_call_control(action)
        except Exception as exc:
            return failed(f"Native call state unavailable: {type(exc).__name__}", "CALL_UNVERIFIED")
    if action != "voice_call":
        return failed("Observed native icon is only for voice calls.", "ICON_CONTROL_UNAVAILABLE")
    attempted = False
    try:
        import win32gui
        import pyautogui
        from actions.whatsapp_desktop_visual import execute_visual, WhatsAppObservation, normalize
        from actions.whatsapp_number_navigation import international_number, recipient_matches
        from actions.windows_whatsapp_desktop_executor import win32_find_whatsapp_hwnd
        selected = execute_visual("open_chat", recipient, current_only=True) if current_only else execute_visual("open_chat", recipient)
        if not selected.get("success") or not selected.get("verified"):
            return selected
        hwnd = win32_find_whatsapp_hwnd()
        state = WhatsAppObservation(hwnd)
        icon = find_voice_icon(state)
        if not icon:
            return failed("Exact unique phone icon verify nahi hua.", "ICON_CONTROL_UNAVAILABLE")
        number_verified_path = current_only and bool(international_number(recipient))
        if number_verified_path and _native_voice_windows(hwnd):
            return failed("Existing WhatsApp call window detected; no new call was placed.", "CALL_ALREADY_ACTIVE")
        if not recipient_matches(state, recipient, current_only=current_only) or win32gui.GetForegroundWindow() != hwnd or win32gui.GetWindowRect(hwnd) != state.rect:
            return failed("WhatsApp recipient/window badal gaya; call nahi ki.", "RECIPIENT_UNVERIFIED")
        from core.execution_control import execution_cancelled
        if execution_cancelled():return failed('Call request cancel/timeout hui; call nahi ki.','CANCELLED')
        attempted = True
        pyautogui.click(state.rect[0] + icon["x"], state.rect[1] + icon["y"])
        time.sleep(.5)
        # A call popup can appear after the first frame. Poll observations only;
        # never click again or interpret ordinary chat timestamps as call timers.
        deadline = time.monotonic() + 5
        for _ in range(20 if number_verified_path else 4):
            popup = win32gui.GetForegroundWindow()
            native_popup = number_verified_path and _native_voice_windows(hwnd) == [popup]
            texts = _call_text(popup) if not number_verified_path or native_popup else []
            caller_verified = any(normalize(text) == normalize(recipient) for text in texts)
            states = {normalize(text).rstrip(".…").rstrip() for text in texts}
            pending = bool(states & {"calling", "ringing"})
            counter = any(re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", text) for text in texts)
            # The Store popup displays a contact name even when the verified
            # chat was selected by number. Only a newly opened native popup
            # showing an outbound state can stand in for literal peer text.
            observed = (caller_verified and (pending or counter)) or (native_popup and pending)
            if popup != hwnd and observed:
                phase = 'RINGING' if 'ringing' in states else 'INITIATING_CALL' if pending else 'CONNECTED'
                return {"success": True, "verified": True, "status": "CALL_UI_ACTIVE", "call_phase":phase,"peer_connected":bool(counter and not pending),"message": f"{recipient} ki WhatsApp call window verify hui. Peer connection {'confirm nahi hai' if pending else 'duration counter dikh raha hai'}.", "verification_method": "observed icon and offline call OCR"}
            if time.monotonic() >= deadline:
                break
            time.sleep(.25)
        return failed("Call icon click hua, lekin call state verify nahi hui. Dobara automatically call nahi ki.", "CALL_UNVERIFIED")
    except Exception as exc:
        return failed(f"Native call control: {type(exc).__name__}", "CALL_UNVERIFIED" if attempted else "ICON_CONTROL_UNAVAILABLE")
