"""Offline, observed text controls for Store WhatsApp without a debug port."""
import json
import re
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from actions.whatsapp_desktop_dom import failed


def _paddle_lines(path):
    """Run local PaddleOCR-ONNX and convert bounding boxes to WhatsAppObservation line format."""
    try:
        from config import get_runtime_config
        if not bool(get_runtime_config().get("paddle_ocr_enabled", True)):
            return None
    except Exception:
        pass
    try:
        from core.paddle_ocr_engine import get_paddle_ocr
        res = get_paddle_ocr().extract_text(path, min_confidence=0.45)
        if not res.get("success") or not res.get("lines"):
            return None
        out = []
        for item in res["lines"]:
            txt = str(item.get("text") or "").strip()
            box = item.get("box") or []
            if not txt or len(box) < 4:
                continue
            xs = [float(pt[0]) for pt in box]
            ys = [float(pt[1]) for pt in box]
            left, right = min(xs), max(xs)
            top, bottom = min(ys), max(ys)
            width = max(1.0, right - left)
            height = max(1.0, bottom - top)
            tokens = txt.split() or [txt]
            total_chars = max(1, sum(len(t) for t in tokens))
            cursor = left
            words = []
            for tok in tokens:
                w = width * (len(tok) / total_chars)
                words.append({"text": tok, "x": cursor, "y": top, "width": w, "height": height})
                cursor += w
            out.append({"text": txt, "words": words})
        return out or None
    except Exception:
        return None


def recognize_image(path):
    paddle_res = _paddle_lines(path)
    if paddle_res is not None:
        return paddle_res
    script = Path(__file__).resolve().parent.parent / "scripts" / "windows_ocr.ps1"
    result = subprocess.run(["powershell", "-NoProfile", "-File", str(script), "-ImagePath", str(Path(path).resolve())],
        capture_output=True, encoding="utf-8", timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError("Windows offline text recognition unavailable.")
    return json.loads(result.stdout)["lines"]


def normalize(text):
    return re.sub(r"\s+", " ", text.strip()).casefold()


def exact_lines(lines, text):
    return [line for line in lines if normalize(line["text"]) == normalize(text)]


class WhatsAppObservation:
    def __init__(self, hwnd):
        from PIL import ImageGrab
        import win32gui
        if win32gui.GetForegroundWindow() != hwnd:
            raise RuntimeError("WhatsApp lost foreground; action stopped.")
        self.hwnd = hwnd
        self.rect = win32gui.GetWindowRect(hwnd)
        self.width = self.rect[2] - self.rect[0]
        self.height = self.rect[3] - self.rect[1]
        if self.width < 700 or self.height < 450:
            raise RuntimeError("WhatsApp window ko bada karo; controls verify nahi ho rahe.")
        with tempfile.TemporaryDirectory(prefix="jarvis_ocr_") as directory:
            path = Path(directory) / "window.png"
            from PIL import Image
            image = ImageGrab.grab(bbox=self.rect, all_screens=True)
            self.image = image
            scale = min(2.0, 2400 / max(image.size))
            enlarged = image.resize((round(image.width * scale), round(image.height * scale)), Image.Resampling.LANCZOS)
            # Keep the name and subtitle in separate OCR views. A two-letter
            # name can disappear when the engine groups it with the subtitle.
            header_left = min(round(image.width * .25), 450)
            header_scale = 4
            header_top, header_bottom = 41, 73
            header_right = min(header_left + 390, image.width)
            header = image.crop((header_left, header_top, header_right, header_bottom))
            header = header.resize((header.width * header_scale, header.height * header_scale), Image.Resampling.LANCZOS)
            combined = Image.new("RGB", (max(enlarged.width, header.width), enlarged.height + header.height), "black")
            combined.paste(enlarged, (0, 0))
            combined.paste(header, (0, enlarged.height))
            combined.save(path)
            self.lines = recognize_image(path)
            kept = []
            for line in self.lines:
                header_view = line["words"][0]["y"] >= enlarged.height
                for word in line["words"]:
                    if header_view:
                        word["x"] = word["x"] / header_scale + header_left
                        word["y"] = (word["y"] - enlarged.height) / header_scale + header_top
                        word["width"] /= header_scale
                        word["height"] /= header_scale
                    else:
                        for field in ("x", "y", "width", "height"):
                            word[field] /= scale
                first = line["words"][0]
                if header_view and any(normalize(prior["text"]) == normalize(line["text"])
                                       and abs(prior["words"][0]["x"] - first["x"]) < 10
                                       and abs(prior["words"][0]["y"] - first["y"]) < 8 for prior in kept):
                    continue
                kept.append(line)
            self.lines = kept
        sidebar_heading = exact_lines(self.lines, "Chats")
        self.chat_left = (max(w["x"] + w["width"] for w in sidebar_heading[0]["words"]) + 280
                          if len(sidebar_heading) == 1 else self.width * .32)

    def click_line(self, line):
        import pyautogui
        import win32gui
        from core.execution_control import execution_cancelled
        if execution_cancelled(): raise RuntimeError('WhatsApp action cancelled before input.')
        if win32gui.GetForegroundWindow() != self.hwnd or win32gui.GetWindowRect(self.hwnd) != self.rect:
            raise RuntimeError("WhatsApp focus/layout changed; action stopped.")
        words = line["words"]
        left = min(w["x"] for w in words)
        right = max(w["x"] + w["width"] for w in words)
        top = min(w["y"] for w in words)
        bottom = max(w["y"] + w["height"] for w in words)
        pyautogui.click(self.rect[0] + (left + right) / 2, self.rect[1] + (top + bottom) / 2)

    def chat_header_matches(self, recipient):
        return len([line for line in exact_lines(self.lines, recipient)
                    if line["words"][0]["x"] > self.chat_left and line["words"][0]["y"] < 110]) == 1

    def search_control(self):
        """Locate either a placeholder or an already populated search field."""
        sidebar = [line for line in self.lines if line['words'][0]['x'] < self.chat_left]
        placeholder = [line for line in sidebar
                       if normalize(line['text']).endswith('or start a new chat')
                       and 85 < line['words'][0]['y'] < 165]
        if len(placeholder) == 1:
            return placeholder[0]
        headings = [line for line in exact_lines(sidebar, 'Chats')
                    if line['words'][0]['y'] < 120]
        filters = [line for line in sidebar if re.match(
            r'^(?:all|unread(?:\s+\d+)?|favourites|favorites|groups)(?:\s|$)', normalize(line['text']))
                   and line['words'][0]['y'] < 220]
        if len(headings) != 1 or not filters:
            return None
        lower = max(word['y'] + word['height'] for word in headings[0]['words']) + 10
        upper = min(line['words'][0]['y'] for line in filters) - 10
        heading_x = headings[0]['words'][0]['x']
        values = [line for line in sidebar if lower < line['words'][0]['y'] < upper
                  and line['words'][0]['x'] >= heading_x
                  and not (normalize(line['text']) in ('x', '×', '✕')
                           and line['words'][0]['x'] > heading_x + 200
                           and len(line['words']) == 1 and line['words'][0]['width'] < 25)]
        return values[0] if len(values) == 1 else None

    def composer_placeholder(self):
        matches = [line for line in self.lines if re.fullmatch(r"[tI|]?Type a message", line["text"], re.I)
                   if line["words"][0]["x"] > self.chat_left and line["words"][0]["y"] > self.height - 90]
        # A blinking caret can be recognized as an extra 't'. Distinguish grey
        # placeholder text from a real, brighter draft before permitting typing.
        if matches:
            import numpy as np
            words = matches[0]["words"][1:]
            if not words:
                return None
            crop = self.image.crop((min(w["x"] for w in words), min(w["y"] for w in words),
                max(w["x"] + w["width"] for w in words), max(w["y"] + w["height"] for w in words)))
            pixels = np.asarray(crop.convert("L"))
            background=float(np.median(pixels))
            if background>180:
                # Light theme: placeholders are grey; typed drafts are dark.
                text_pixels=pixels[pixels<background-40]
                if not len(text_pixels) or float(np.percentile(text_pixels,15))<45:return None
            else:
                text_pixels = pixels[pixels > 110]
                if not len(text_pixels) or float(np.median(text_pixels)) > 195:return None
        return matches[0] if len(matches) == 1 else None

    def messages(self):
        return [line for line in self.lines if line["words"][0]["x"] > self.chat_left
                and 115 < line["words"][0]["y"] < self.height - 90]

    def matching_outgoing(self, message):
        expected = normalize(message)
        panel_headings = [line["words"][0]["x"] for line in exact_lines(self.lines, "Contact info")
                          if line["words"][0]["x"] > self.width / 2 and line["words"][0]["y"] < 145]
        right = min(panel_headings, default=self.width)
        lines = sorted((line for line in self.messages()
                        if all(word["x"] + word["width"] < right for word in line["words"])),
                       key=lambda line: line["words"][0]["y"])
        matches = []
        for index, line in enumerate(lines):
            first, raw = self._bubble_line(line)
            text = _bubble_text(raw, expected)
            if not panel_headings and first["x"] > self.width * .55 and text == expected:
                matches.append(line)
                continue
            if not (expected == text or expected.startswith(text + " ")) or not self._outgoing_margin(first):
                continue
            previous = first
            for continuation in lines[index + 1:]:
                if text == expected:
                    break
                word, raw = self._bubble_line(continuation)
                line_step = word["y"] - previous["y"]
                if (not 0 < line_step <= max(12, previous["height"] * 2.4)
                        or abs(word["x"] - first["x"]) > max(6, first["height"] * .6)
                        or not self._outgoing_margin(word)
                        or not self._same_bubble_margin(previous, word)):
                    break
                text += " " + _bubble_text(raw, expected[len(text) + 1:])
                if text != expected and not expected.startswith(text + " "):
                    break
                previous = word
            if text == expected:
                matches.append(line)
        return matches

    def _bubble_line(self, line):
        first, *rest = line["words"]
        token = first["text"]
        # OCR can include the reaction glyph to the left of the actual bubble.
        if (rest and re.fullmatch(r"[^\w]+", token)
                and rest[0]["x"] - first["x"] - first["width"] > 5
                and not self._outgoing_margin(first) and self._outgoing_margin(rest[0])):
            return rest[0], line["text"].removeprefix(token).lstrip()
        return first, line["text"]

    def _outgoing_margin(self, word):
        """Check the native outgoing bubble colour beside the OCR text."""
        x = round(word["x"]) - 4
        y = round(word["y"] + word["height"] / 2)
        return all(self._green_bubble_pixel(x - dx, y) for dx in range(3))

    def _same_bubble_margin(self, previous, word):
        x = round(min(previous["x"], word["x"])) - 4
        top = round(previous["y"] + previous["height"] / 2)
        bottom = round(word["y"] + word["height"] / 2)
        return all(self._green_bubble_pixel(x, y) for y in range(top, bottom + 1))

    def _green_bubble_pixel(self, x, y):
        red, green, blue = self.image.getpixel((x, y))[:3]
        return green - red >= 12 and green - blue >= 6


def _bubble_text(text, expected):
    if normalize(text) == expected:
        return expected
    return normalize(re.sub(r"\s+\d{1,2}:\d{2}\s*(?:am|pm)?\s*[^\w]*$", "", text, flags=re.I))


def _paste(text, hwnd):
    import pyautogui
    import pyperclip
    import win32gui
    from core.execution_control import execution_cancelled
    if execution_cancelled():raise RuntimeError('WhatsApp action cancelled before typing.')
    if win32gui.GetForegroundWindow() != hwnd:
        raise RuntimeError("WhatsApp lost focus before typing.")
    previous = pyperclip.paste()
    try:
        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(.15)
    finally:
        pyperclip.copy(previous)


@contextmanager
def physical_pixel_coordinates():
    # The Qt process and its worker may use different Windows DPI contexts.
    # OCR pixel coordinates and cursor coordinates must use the same space.
    import ctypes
    from ctypes import wintypes
    setter = ctypes.windll.user32.SetThreadDpiAwarenessContext
    setter.argtypes = [wintypes.HANDLE]
    setter.restype = wintypes.HANDLE
    previous = setter(wintypes.HANDLE(-4))  # Per-monitor aware V2, this thread only.
    try:
        yield
    finally:
        if previous:
            setter(previous)


def execute_visual(action, recipient="", message="", limit=5, *, current_only=False):
    with physical_pixel_coordinates():
        if current_only:
            return _execute_visual(action, recipient, message, limit, current_only=True)
        return _execute_visual(action, recipient, message, limit)


def _focused_text_matches(text, hwnd):
    """Verify the focused editable text exactly; OCR can misread its caret."""
    import uuid
    import pyautogui
    import pyperclip
    import win32gui
    if win32gui.GetForegroundWindow() != hwnd:
        return False
    previous = pyperclip.paste()
    sentinel = 'jarvis-search-' + uuid.uuid4().hex
    try:
        pyperclip.copy(sentinel)
        pyautogui.hotkey('ctrl', 'a')
        pyautogui.hotkey('ctrl', 'c')
        time.sleep(.15)
        return (win32gui.GetForegroundWindow() == hwnd
                and pyperclip.paste().replace("\r\n","\n") == text.replace("\r\n","\n"))
    finally:
        pyperclip.copy(previous)


def _search_query_matches(recipient, hwnd):
    return _focused_text_matches(recipient, hwnd)


def _header_matches_quickly(hwnd, recipient, timeout=3.0):
    """A slow read-only UIA probe must not cancel the caller's OCR fallback."""
    from actions.whatsapp_desktop_accessibility import header_control
    from core.execution_control import bounded_call, execution_cancelled, ExecutionStopped
    if execution_cancelled():
        return False
    try:
        matched = bounded_call(lambda: bool(header_control(hwnd, recipient, "voice_call")),
                               timeout, threading.Event())
    except (ExecutionStopped, RuntimeError, ImportError, OSError, AttributeError):
        return False
    except Exception as exc:
        if "com" in type(exc).__name__.lower():
            return False
        raise
    return bool(matched) and not execution_cancelled()


def _execute_visual(action, recipient="", message="", limit=5, *, current_only=False):
    from actions.whatsapp_number_navigation import recipient_matches
    from actions.windows_whatsapp_desktop_executor import focus_installed_whatsapp_desktop, win32_find_whatsapp_hwnd
    import pyautogui
    import win32gui
    focused, reason = focus_installed_whatsapp_desktop()
    if not focused:
        return failed(reason, "DESKTOP_UNAVAILABLE")
    hwnd = win32_find_whatsapp_hwnd()
    if not hwnd:
        return failed("WhatsApp Desktop window not found.", "DESKTOP_UNAVAILABLE")
    attempted = False
    try:
        if action == "open_chat" and recipient and not current_only:
            from core.execution_control import execution_cancelled
            matched = _header_matches_quickly(hwnd, recipient)
            if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
                return failed("Contact check interrupted.", "CANCELLED")
            if matched:
                return {"success": True, "verified": True, "status":"CHAT_OPENED",
                        "recipient_verified": True, "verification_method":"native conversation header",
                        "message":f"{recipient} ki WhatsApp chat khol di."}
        state = WhatsAppObservation(hwnd)
        if any(normalize(line['text']) in {'log into whatsapp','log in to whatsapp','scan qr code','link a device'} for line in state.lines):
            return failed('WhatsApp mein sign in/link device karo; authentication automatically bypass nahi hogi.','LOGIN_REQUIRED')
        if action in ("send", "voice_call", "video_call", "open_chat") and not recipient.strip():
            return failed("Exact WhatsApp contact name do.", "RECIPIENT_REQUIRED")
        if recipient and not recipient_matches(state, recipient, current_only=current_only):
            if current_only:
                return failed("Verified conversation changed.", "RECIPIENT_UNVERIFIED")
            # The observed search label gives the click location, never Tab order.
            from actions.whatsapp_number_navigation import native_search
            from core.execution_control import bounded_call, ExecutionStopped, execution_cancelled
            focused = False
            for shortcut in (False, True):
                try:
                    focused = bounded_call(lambda: native_search(hwnd, shortcut), 1.5, threading.Event())
                except ExecutionStopped as exc:
                    if execution_cancelled() or exc.status == "CANCELLED":
                        return failed("Search cancelled.", "CANCELLED")
                    if exc.status != "TIMED_OUT" or win32gui.GetForegroundWindow() != hwnd:
                        return failed("WhatsApp search focus unavailable.", "SEARCH_INPUT_UNVERIFIED")
                    # The child timeout cancels its own probe. Re-observe the
                    # named search control before any interaction, never type blind.
                    break
                except (RuntimeError, OSError, ImportError):
                    focused = False
                if focused:
                    break
            if not focused:
                state = WhatsAppObservation(hwnd)
                search = state.search_control()
                if search is None:
                    return failed("Named search, shortcut focus and visual search control unavailable.", "SEARCH_UNAVAILABLE")
                if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
                    return failed("Search cancelled or focus changed.", "CANCELLED")
                state.click_line(search)
                import pyautogui as gui
                point = gui.position()
                import ctypes
                from ctypes import wintypes
                class GuiInfo(ctypes.Structure):
                    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD)] + [
                        (name, wintypes.HWND) for name in ("active","focus","capture","menu","move","caret")
                    ] + [("rect", wintypes.RECT)]
                info = GuiInfo()
                info.cbSize = ctypes.sizeof(info)
                if ctypes.windll.user32.GetGUIThreadInfo(0, ctypes.byref(info)) and info.caret:
                    caret = win32gui.ClientToScreen(info.caret, (info.rect.left, info.rect.top))
                    focused = abs(caret[1] - point.y) <= 22 and state.rect[0] <= caret[0] < state.rect[0] + state.chat_left
                if not focused:
                    # A modern WhatsApp edit can have keyboard focus without a Win32 caret.
                    try:
                        focused = bounded_call(lambda: native_search(hwnd, observed_point=(point.x, point.y)), 1.5)
                    except (ExecutionStopped, RuntimeError, OSError, ImportError):
                        focused = False
                if not focused:
                    return failed("WhatsApp search field focus could not be verified.", "SEARCH_INPUT_UNVERIFIED")
            from core.execution_control import execution_cancelled
            if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
                return failed("Search cancelled or focus changed.", "CANCELLED")
            pyautogui.hotkey("ctrl", "a")
            _paste(recipient, hwnd)
            if not _search_query_matches(recipient, hwnd):
                return failed('Contact search field mein text verify nahi hua; message/call nahi kiya.', 'SEARCH_INPUT_UNVERIFIED')
            time.sleep(.5)
            state = WhatsAppObservation(hwnd)
            contacts = []
            for line in state.lines:
                # OCR can place a timestamp on the same line as a contact.
                name = re.sub(r"\s+(?:\d{1,2}:\d{2}\s*(?:am|pm)?|yesterday|today)$", "", line["text"], flags=re.I)
                if normalize(name) == normalize(recipient) and line["words"][0]["x"] < state.chat_left and line["words"][0]["y"] > 180:
                    contacts.append(line)
            if len(contacts) > 1:
                return {**failed("Multiple matching WhatsApp contacts. Select the exact chat.", "AMBIGUOUS_CONTACT"),
                        "requires_clarification":True}
            if len(contacts) != 1:
                return failed("Exact unique WhatsApp contact verify nahi hua; message/call nahi kiya.", "RECIPIENT_NOT_RESOLVED")
            state.click_line(contacts[0])
            if action == "open_chat":
                # Verify the new header before paying for a full second OCR pass.
                # Other actions still need a fresh observation of the conversation.
                time.sleep(.12)
                matched = _header_matches_quickly(hwnd, recipient, timeout=.65)
                if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
                    return failed("Contact check interrupted.", "CANCELLED")
                if matched:
                    return {"success": True, "verified": True, "status":"CHAT_OPENED",
                            "recipient_verified": True, "verification_method":"native conversation header",
                            "message":f"{recipient} ki WhatsApp chat khol di."}
            else:
                time.sleep(.35)
            for attempt in range(2):
                state = WhatsAppObservation(hwnd)
                if state.chat_header_matches(recipient):
                    break
                if attempt == 0:
                    time.sleep(.35)
            else:
                return failed("WhatsApp selected recipient verify nahi hua.", "RECIPIENT_UNVERIFIED")
        if action == "open_chat":
            return {"success": True, "verified": True, "status":"CHAT_OPENED", "recipient_verified":True, "message": f"{recipient} ki WhatsApp chat khol di."}
        if action=='recent_chats':
            lines=[line['text'] for line in state.lines if line['words'][0]['x']<state.chat_left and line['words'][0]['y']>180][:30]
            if not lines:return failed('Visible recent chat list nahi mili.','NO_VISIBLE_CHATS')
            return {'success':True,'verified':True,'status':'VISIBLE_CHAT_LIST','visible_sidebar_text':lines,
                    'message':'Visible WhatsApp chat list (OCR; names aur previews):\n'+'\n'.join(lines)}
        if action == "read":
            if not recipient and not state.composer_placeholder():
                return failed("No open WhatsApp conversation could be verified.", "CHAT_NOT_VERIFIED")
            messages = [line["text"] for line in state.messages()][-max(1, min(int(limit), 20)):]
            if not messages:
                return failed("Current chat mein readable text nahi mila.", "NO_VISIBLE_MESSAGES")
            return {"success": True, "verified": True, "status": "VISIBLE_TEXT_READ", "messages": messages, "message": "\n".join(messages), "reading_method": "Windows offline OCR"}
        if action == "send":
            if not message.strip():
                return failed("Message text do.", "MESSAGE_REQUIRED")
            composer = state.composer_placeholder()
            if not composer:
                return failed("Empty composer verify nahi hua; existing draft overwrite nahi kiya.", "COMPOSER_NOT_EMPTY")
            before = len(state.matching_outgoing(message))
            state.click_line(composer)
            _paste(message, hwnd)
            state = WhatsAppObservation(hwnd)
            # The already observed, focused composer can be copied exactly.
            # A blinking caret or OCR spacing must not reject the real draft.
            if not recipient_matches(state, recipient, current_only=current_only) or not _focused_text_matches(message, hwnd):
                return failed("Draft/recipient verify nahi hua; Send press nahi kiya.", "DRAFT_UNVERIFIED")
            from core.execution_control import execution_cancelled
            if execution_cancelled():return failed('Message request cancel/timeout hui; Send press nahi kiya.','CANCELLED')
            if win32gui.GetForegroundWindow() != hwnd:
                return failed("WhatsApp lost focus; send nahi kiya.")
            attempted = True
            pyautogui.press("enter")
            time.sleep(.4)
            state = WhatsAppObservation(hwnd)
            # An outgoing bubble plus emptied composer verifies submission only.
            outgoing = state.matching_outgoing(message)
            if len(outgoing) > before and state.composer_placeholder() and recipient_matches(state, recipient, current_only=current_only):
                return {"success": True, "verified": True, "status": "SUBMITTED_UI_VERIFIED", "message": f"{recipient} ki WhatsApp chat mein message appear ho gaya. Delivery/read receipt confirm nahi hai.", "verification_method": "Windows offline OCR"}
            return failed("Send attempt hua, message verify nahi hua; automatically dobara nahi bheja.", "SEND_UNVERIFIED")
        # A named, observed call control is necessary; no guessed icon coordinates.
        labels = {"answer": ("Accept", "Answer", "Accept call"), "decline": ("Decline", "Reject", "Decline call"),
                  "end_call": ("End call", "Hang up"), "voice_call": ("Voice call", "Audio call"), "video_call": ("Video call",)}
        controls = [line for label in labels.get(action, ()) for line in exact_lines(state.lines, label)]
        if len(controls) != 1:
            return failed("WhatsApp call ka named control verify nahi hua. Is app version mein icon-only calls ke liye manual control chahiye.", "CALL_CONTROL_UNAVAILABLE")
        state.click_line(controls[0])
        return {"success": True, "verified": False, "status": "CALL_ACTION_REQUESTED", "message": "Call control activate hua; connection/answer state verify nahi hui."}
    except Exception as exc:
        return failed(f"WhatsApp action ruk gayi: {str(exc)[:120]}", "SEND_UNVERIFIED" if attempted else "DESKTOP_OBSERVATION_FAILED")
