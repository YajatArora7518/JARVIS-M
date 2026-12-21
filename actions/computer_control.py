#computer_control.py
import io
import json
import re
import string
import subprocess
import sys
import time
import random
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple

try:
    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.PAUSE    = 0.05
    _PYAUTOGUI = True
except ImportError:
    _PYAUTOGUI = False

try:
    import pyperclip
    _PYPERCLIP = True
except ImportError:
    _PYPERCLIP = False

def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


_BASE         = _base_dir()
BASE_DIR      = _BASE
_CONFIG_PATH  = _BASE / "config" / "api_keys.json"
_MEMORY_PATH  = _BASE / "memory" / "long_term.json"

def _load_config() -> dict:
    try:
        return json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}

def _get_os() -> str:
    return _load_config().get("os_system", "windows").lower()

_SAFE_SCREENSHOT_ROOTS = (
    Path.home(),
)

def _safe_screenshot_path(requested: str | None) -> Path:
    fallback = Path.home() / "Desktop" / "jarvis_screenshot.png"
    if not requested:
        return fallback
    try:
        p = Path(requested).expanduser().resolve()
        for root in _SAFE_SCREENSHOT_ROOTS:
            if p.is_relative_to(root.resolve()):
                p.parent.mkdir(parents=True, exist_ok=True)
                return p
    except Exception:
        pass
    return fallback

def _require_pyautogui():
    if not _PYAUTOGUI:
        raise RuntimeError("PyAutoGUI not installed. Run: pip install pyautogui")
    try:
        pyautogui.FAILSAFE = False
        cur_x, cur_y = pyautogui.position()
        if cur_x < 5 and cur_y < 5:
            pyautogui.moveTo(200, 200, duration=0.0)
    except Exception:
        pass

_FIRST_NAMES = [
    "Alex", "Jordan", "Taylor", "Morgan", "Casey", "Riley", "Drew", "Quinn",
    "Avery", "Blake", "Cameron", "Dakota", "Emerson", "Finley", "Harper",
]
_LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller",
    "Davis", "Wilson", "Moore", "Taylor", "Anderson", "Thomas", "Jackson",
]
_DOMAINS = ["gmail.com", "yahoo.com", "outlook.com", "proton.me", "mail.com"]


def _random_data(data_type: str) -> str:
    dt = data_type.lower().strip()

    if dt == "first_name":
        return random.choice(_FIRST_NAMES)

    if dt == "last_name":
        return random.choice(_LAST_NAMES)

    if dt == "name":
        return f"{random.choice(_FIRST_NAMES)} {random.choice(_LAST_NAMES)}"

    if dt == "email":
        first = random.choice(_FIRST_NAMES).lower()
        last  = random.choice(_LAST_NAMES).lower()
        num   = random.randint(10, 999)
        return f"{first}.{last}{num}@{random.choice(_DOMAINS)}"

    if dt == "username":
        return f"{random.choice(_FIRST_NAMES).lower()}{random.randint(100, 9999)}"

    if dt == "password":
        chars = string.ascii_letters + string.digits + "!@#$%"
        raw   = (
            random.choice(string.ascii_uppercase)
            + random.choice(string.digits)
            + random.choice("!@#$%")
            + "".join(random.choices(chars, k=9))
        )
        return "".join(random.sample(raw, len(raw)))

    if dt == "phone":
        return f"+1{random.randint(200,999)}{random.randint(1_000_000, 9_999_999)}"

    if dt == "birthday":
        y = random.randint(1980, 2000)
        m = random.randint(1, 12)
        d = random.randint(1, 28)
        return f"{m:02d}/{d:02d}/{y}"

    if dt == "address":
        num    = random.randint(100, 9999)
        street = random.choice(["Main St", "Oak Ave", "Park Blvd", "Elm St", "Cedar Ln"])
        return f"{num} {street}"

    if dt == "zip_code":
        return str(random.randint(10000, 99999))

    if dt == "city":
        return random.choice(["New York", "Los Angeles", "Chicago", "Houston", "Phoenix"])

    return f"random_{data_type}_{random.randint(1000, 9999)}"

def _user_profile() -> dict:
    """Read identity fields from active profile long-term memory."""
    try:
        from memory.memory_manager import active_memory_path
        mem_path = active_memory_path()
        if mem_path.exists():
            data = json.loads(mem_path.read_text(encoding="utf-8"))
            identity = data.get("identity", {})
            return {k: v.get("value", "") for k, v in identity.items()}
    except Exception:
        pass
    return {}

def _type(text: str, interval: float = 0.03) -> str:
    _require_pyautogui()
    time.sleep(0.3)
    pyautogui.typewrite(text, interval=interval)
    return f"Typed: {text[:60]}{'…' if len(text) > 60 else ''}"


_UIA_EXECUTOR = None
_UIA_EXECUTOR_LOCK = None


def _run_on_uia_thread(fn):
    """Run UIA COM automation on a single persistent STA thread so worker-thread teardown never invalidates IUIA."""
    import ctypes
    import threading
    from concurrent.futures import ThreadPoolExecutor

    if threading.current_thread().name.startswith("JarvisUIAWorker"):
        return fn()

    global _UIA_EXECUTOR, _UIA_EXECUTOR_LOCK
    if _UIA_EXECUTOR_LOCK is None:
        _UIA_EXECUTOR_LOCK = threading.Lock()
    with _UIA_EXECUTOR_LOCK:
        if _UIA_EXECUTOR is None:
            def _init_sta():
                try:
                    ctypes.windll.ole32.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
                except Exception:
                    pass
            _UIA_EXECUTOR = ThreadPoolExecutor(
                max_workers=1,
                thread_name_prefix="JarvisUIAWorker",
                initializer=_init_sta,
            )
    return _UIA_EXECUTOR.submit(fn).result(timeout=30)


def _verified_windows_type(text, expected_app):
    """Target a Windows editor and confirm its content changed as requested."""
    return _run_on_uia_thread(lambda: _verified_windows_type_impl(text, expected_app))


def _verified_windows_type_impl(text, expected_app):
    """Implementation executed on the persistent UIA STA worker thread."""
    from ctypes import windll
    from pywinauto import Desktop
    from pywinauto.controls.uiawrapper import UIAWrapper
    from pywinauto.keyboard import KeyAction
    from pywinauto.uia_defines import IUIA
    from pywinauto.uia_element_info import UIAElementInfo

    def result(status, message, verified=False, **extra):
        out = {"success": verified, "verified": verified, "status": status, "message": message}
        if extra:
            out.update(extra)
        return out

    if not text or len(text) > 1000 or any(ord(char) < 32 and char not in "\t\r\n" for char in text):
        return result("INVALID_TEXT", "Provide up to 1,000 characters of text.")
    foreground = windll.user32.GetForegroundWindow
    try:
        if expected_app:
            expected_cf = expected_app.casefold()
            windows = []
            active = []
            for attempt_w in range(6):
                all_uia = Desktop(backend="uia").windows()
                if expected_cf == "notepad":
                    windows = [
                        w for w in all_uia
                        if (getattr(w, "class_name", lambda: "")() == "Notepad")
                        or ("notepad" in w.window_text().casefold() and "chrome" not in w.window_text().casefold() and "edge" not in w.window_text().casefold())
                    ]
                else:
                    windows = [w for w in all_uia if expected_cf in w.window_text().casefold()]
                active = [w for w in windows if w.handle == foreground()]
                if active or len(windows) >= 1:
                    break
                if attempt_w < 5:
                    time.sleep(0.15)
            if not active:
                if len(windows) != 1:
                    return result("TARGET_NOT_VERIFIED", "Select the intended editor window and try again.")
                try:
                    from actions.windows_window_controller import activate_hwnd
                    activate_hwnd(windows[0].handle)
                except Exception:
                    windows[0].set_focus()
                for _ in range(12):
                    if foreground() == windows[0].handle:
                        break
                    time.sleep(0.05)
                if foreground() != windows[0].handle:
                    return result("TARGET_NOT_VERIFIED", "Could not focus the intended editor.")
        hwnd = foreground()
        focus = IUIA().iuia.GetFocusedElement()
        editor = UIAWrapper(UIAElementInfo(focus))
        if (not hwnd or focus.CurrentIsPassword or editor.element_info.control_type not in ("Edit", "Document")
                or not focus.CurrentIsKeyboardFocusable) and (
                    (expected_app and "notepad" in expected_app.casefold())
                    or (hwnd and any("notepad" in w.window_text().casefold() for w in Desktop(backend="uia").windows() if w.handle == hwnd))
                ):
            try:
                from actions.windows_window_controller import _focus_notepad_editor_control
                for _ in range(12):
                    if hwnd:
                        _focus_notepad_editor_control(hwnd)
                    time.sleep(0.1)
                    focus = IUIA().iuia.GetFocusedElement()
                    editor = UIAWrapper(UIAElementInfo(focus))
                    if hwnd and not focus.CurrentIsPassword and editor.element_info.control_type in ("Edit", "Document") and focus.CurrentIsKeyboardFocusable:
                        break
            except Exception:
                pass
        if (not hwnd or focus.CurrentIsPassword or editor.element_info.control_type not in ("Edit", "Document")
                or not focus.CurrentIsKeyboardFocusable):
            return result("EDITOR_NOT_VERIFIED", "Select a supported text editor before typing.")

        if editor.element_info.control_type == "Document":
            read = lambda: editor.iface_text.DocumentRange.GetText(-1)
        else:
            if editor.iface_value.CurrentIsReadOnly:
                return result("EDITOR_NOT_VERIFIED", "The selected field is read-only.")
            read = lambda: editor.iface_value.CurrentValue
        before = read()
        if "\n" in text and editor.element_info.control_type != "Document":
            return result("EDITOR_NOT_VERIFIED", "Select a multiline document editor.")
    except Exception:
        return result("EDITOR_NOT_VERIFIED", "Could not verify a writable editor.")

    text = text.replace("\r\n", "\n").replace("\r", "\n")
    before_norm = before.replace("\r\n", "\n").replace("\r", "\n")
    original_count = before_norm.count(text)
    units = text.replace("\n", "\r").encode("utf-16-le")
    try:
        deadline = time.monotonic() + 22
        for index in range(0, len(units), 2):
            if time.monotonic() >= deadline:
                actual_now = read().replace("\r\n", "\n").replace("\r", "\n")
                return result(
                    "TYPING_UNVERIFIED",
                    f"Typing window expired (expected {len(text)} chars, found {len(actual_now)} chars).",
                    expected_chars=len(text),
                    actual_chars=len(actual_now),
                    expected_text=text,
                    actual_text=actual_now,
                )
            if foreground() != hwnd or not IUIA().iuia.CompareElements(focus, IUIA().iuia.GetFocusedElement()):
                actual_now = read().replace("\r\n", "\n").replace("\r", "\n")
                return result(
                    "TYPING_UNVERIFIED",
                    f"The active field changed during typing (expected {len(text)} chars, found {len(actual_now)} chars).",
                    expected_chars=len(text),
                    actual_chars=len(actual_now),
                    expected_text=text,
                    actual_text=actual_now,
                )
            KeyAction(chr(int.from_bytes(units[index:index + 2], "little"))).run()
            time.sleep(0.015)
        deadline = time.monotonic() + 2.0
        actual_last = ""
        while time.monotonic() < deadline:
            after = read().replace("\r\n", "\n").replace("\r", "\n")
            actual_last = after
            if before_norm == "":
                if after == text:
                    return result("TYPING_VERIFIED", "Text typed and verified in the editor.", True, expected_chars=len(text), actual_chars=len(after))
            else:
                if after.count(text) == original_count + 1 and len(after) == len(before_norm) + len(text):
                    return result("TYPING_VERIFIED", "Text typed and verified in the editor.", True, expected_chars=len(text), actual_chars=len(after))
            time.sleep(0.05)
        return result(
            "TYPING_UNVERIFIED",
            f"Text mismatch in editor (expected {len(text)} chars: {text!r}, actual {len(actual_last)} chars: {actual_last!r}).",
            expected_chars=len(text),
            actual_chars=len(actual_last),
            expected_text=text,
            actual_text=actual_last,
        )
    except Exception:
        pass
    return result("TYPING_UNVERIFIED", "Text submission could not be verified. Check the editor before retrying.")


def _smart_type(text: str, clear_first: bool = True) -> str:
    _require_pyautogui()
    if clear_first:
        _clear_field()
        time.sleep(0.1)

    if len(text) > 20 and _PYPERCLIP:
        pyperclip.copy(text)
        time.sleep(0.1)
        pyautogui.hotkey("ctrl", "v")
        return f"Smart-typed (clipboard): {text[:60]}{'…' if len(text) > 60 else ''}"

    pyautogui.typewrite(text, interval=0.04)
    return f"Smart-typed: {text[:60]}{'…' if len(text) > 60 else ''}"


def _click(x=None, y=None, button: str = "left", clicks: int = 1) -> str:
    _require_pyautogui()
    if x is not None and y is not None:
        pyautogui.click(x, y, button=button, clicks=clicks)
        return f"{'Double-c' if clicks == 2 else 'C'}licked ({x}, {y}) [{button}]"
    pyautogui.click(button=button, clicks=clicks)
    return f"Clicked at current position [{button}]"


def _hotkey(*keys) -> str:
    _require_pyautogui()
    pyautogui.hotkey(*keys)
    return f"Hotkey: {'+'.join(keys)}"


def _press(key: str) -> str:
    _require_pyautogui()
    pyautogui.press(key)
    return f"Pressed: {key}"


def _scroll(direction: str = "down", amount: int = 3) -> str:
    _require_pyautogui()
    vertical   = direction in ("up", "down")
    clicks     = amount if direction in ("up", "right") else -amount
    pyautogui.scroll(clicks) if vertical else pyautogui.hscroll(clicks)
    return f"Scrolled {direction} ×{amount}"


def _move(x: int, y: int, duration: float = 0.3) -> str:
    _require_pyautogui()
    pyautogui.moveTo(x, y, duration=duration)
    return f"Mouse → ({x}, {y})"


def _drag(x1: int, y1: int, x2: int, y2: int, duration: float = 0.5) -> str:
    _require_pyautogui()
    pyautogui.moveTo(x1, y1, duration=0.2)
    pyautogui.dragTo(x2, y2, duration=duration, button="left")
    return f"Dragged ({x1},{y1}) → ({x2},{y2})"


def _clipboard_get() -> str:
    if _PYPERCLIP:
        return pyperclip.paste()
    _hotkey("ctrl", "c")
    time.sleep(0.2)
    return "(copied — pyperclip unavailable for read)"


def _clipboard_paste(text: str) -> str:
    if _PYPERCLIP:
        pyperclip.copy(text)
        time.sleep(0.1)
        _require_pyautogui()
        pyautogui.hotkey("ctrl", "v")
        return f"Pasted: {text[:60]}{'…' if len(text) > 60 else ''}"
    return "pyperclip not available"


def _screenshot(save_path: str | None = None) -> str:
    path = _safe_screenshot_path(save_path)
    path_str = str(path)
    captured = False

    # 1. Try PIL ImageGrab
    try:
        from PIL import ImageGrab
        img = ImageGrab.grab()
        img.save(path_str)
        captured = True
    except Exception:
        pass

    # 2. Try mss fallback
    if not captured:
        try:
            import mss, mss.tools
            with mss.MSS() as sct:
                sct_img = sct.grab(sct.monitors[0])
                mss.tools.to_png(sct_img.rgb, sct_img.size, output=path_str)
                captured = True
        except Exception:
            pass

    # 3. Try pyautogui fallback
    if not captured and _PYAUTOGUI:
        try:
            img = pyautogui.screenshot()
            img.save(path_str)
            captured = True
        except Exception:
            pass

    if not captured:
        return "Screen capture failed: no native display capture backend succeeded."

    from core.verification import verify_screenshot_created
    verif = verify_screenshot_created(path_str)
    if verif["verified"]:
        return f"Screenshot saved successfully: {path} ({verif.get('size_bytes', 0)} bytes)"
    return f"Screenshot capture failed: {verif.get('reason')}"


def _clear_field() -> str:
    _require_pyautogui()
    pyautogui.hotkey("ctrl", "a")
    time.sleep(0.1)
    pyautogui.press("delete")
    return "Field cleared"

def _focus_window(title: str) -> str:
    os_name = _get_os()

    if os_name == "windows":
        try:
            from ctypes import windll
            from pywinauto import Desktop
            windows = [window for window in Desktop(backend="uia").windows()
                       if title and title.casefold() in window.window_text().casefold()]
            if len(windows) != 1:
                return "Could not uniquely identify the requested window."
            windows[0].set_focus()
            if windll.user32.GetForegroundWindow() != windows[0].handle:
                return "Could not focus the requested window."
            return f"Focused window: {title}"
        except Exception as e:
            return f"focus_window (Windows) failed: {e}"

    if os_name == "mac":
        script = (
            f'tell application "System Events" to '
            f'set frontmost of (first process whose name contains "{title}") to true'
        )
        try:
            subprocess.run(
                ["osascript", "-e", script],
                capture_output=True, timeout=5,
            )
            time.sleep(0.3)
            return f"Focused window: {title}"
        except Exception as e:
            return f"focus_window (macOS) failed: {e}"

    if os_name == "linux":
        try:
            result = subprocess.run(
                ["wmctrl", "-a", title],
                capture_output=True, timeout=5,
            )
            if result.returncode == 0:
                time.sleep(0.3)
                return f"Focused window: {title}"
        except FileNotFoundError:
            pass
        try:
            result = subprocess.run(
                ["xdotool", "search", "--name", title, "windowactivate"],
                capture_output=True, timeout=5,
            )
            time.sleep(0.3)
            return f"Focused window: {title}"
        except FileNotFoundError:
            return "focus_window (Linux) requires wmctrl or xdotool"
        except Exception as e:
            return f"focus_window (Linux) failed: {e}"

    return f"focus_window: unknown OS '{os_name}'"
def _screen_find(description: str) -> tuple[int, int] | None:
    try:
        import base64
        from or_client import client

        _require_pyautogui()
        w, h  = pyautogui.size()
        img   = pyautogui.screenshot()
        buf   = io.BytesIO()
        img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode()

        text = client.vision(
            f"This is a screenshot of a {w}×{h} pixel screen. "
            f"Locate the UI element: '{description}'. "
            f"Reply ONLY with center coordinates as: x,y — or NOT_FOUND",
            image_b64=b64,
            mime="image/png",
        )

        if "NOT_FOUND" in text.upper():
            return None
        match = re.search(r"(\d+)\s*,\s*(\d+)", text)
        if match:
            return int(match.group(1)), int(match.group(2))
    except Exception as e:
        print(f"[ComputerControl] ⚠️ screen_find failed: {e}")
    return None

def computer_control(
    parameters: Optional[Dict[str, Any]] = None,
    response: Any = None,
    player: Any = None,
    session_memory: Any = None,
    speak: Any = None,
    **kwargs: Any
) -> str:
    """
    Dispatch table for all computer control actions.

    parameters keys (all optional unless noted):
      action        : (required) one of the actions listed below
      text          : text to type or paste
      x, y          : screen coordinates
      button        : 'left' | 'right' (default: left)
      keys          : hotkey string, e.g. 'ctrl+c'
      key           : single key name, e.g. 'enter'
      direction     : 'up' | 'down' | 'left' | 'right'
      amount        : scroll amount (default: 3)
      seconds       : wait duration
      title         : window title fragment for focus_window
      description   : natural-language element description for screen_find/click
      type          : data type for random_data
      field         : memory field name for user_data
      clear_first   : bool, clear field before typing (default: true)
      path          : save path for screenshot (must be inside home dir)

    Actions:
      type          — type text at cursor
      smart_type    — clear field + type (clipboard-backed)
      click         — left click
      double_click  — double left click
      right_click   — right click
      move          — move mouse
      drag          — click-drag between two points
      hotkey        — key combination
      press / key   — single key
      scroll        — scroll the wheel
      copy          — read clipboard
      paste         — write + paste clipboard
      screenshot    — capture screen (safe path only)
      wait          — sleep N seconds
      clear_field   — select-all + delete
      focus_window  — bring window to foreground
      screen_find   — AI element finder (returns x,y)
      screen_click  — AI element finder + click
      random_data   — generate fake form data
      user_data     — pull real data from memory
    """
    params = dict(parameters) if isinstance(parameters, dict) else {}
    if kwargs:
        for k, v in kwargs.items():
            if k not in ("speak", "player", "response", "session_memory") and k not in params:
                params[k] = v

    action = params.get("action", "").lower().strip()

    if not action:
        return "No action specified for computer_control."

    if player and hasattr(player, "write_log"):
        player.write_log(f"[Computer] {action}")

    print(f"[ComputerControl] Action: {action}")

    try:

        if action == "type":
            if params.get("verify_text") is True and sys.platform == "win32":
                return _verified_windows_type(params.get("text", ""), params.get("expected_app"))
            return _type(params.get("text", ""))

        if action == "smart_type":
            return _smart_type(
                params.get("text", ""),
                clear_first=params.get("clear_first", True),
            )

        if action in ("click", "left_click"):
            return _click(params.get("x"), params.get("y"), "left", 1)

        if action == "double_click":
            return _click(params.get("x"), params.get("y"), "left", 2)

        if action == "right_click":
            return _click(params.get("x"), params.get("y"), "right", 1)

        if action == "move":
            return _move(int(params.get("x", 0)), int(params.get("y", 0)))

        if action == "drag":
            return _drag(
                int(params.get("x1", 0)), int(params.get("y1", 0)),
                int(params.get("x2", 0)), int(params.get("y2", 0)),
            )

        if action == "hotkey":
            raw  = params.get("keys", "")
            keys = [k.strip() for k in raw.split("+")] if isinstance(raw, str) else raw
            return _hotkey(*keys)

        if action in ("press", "key"):
            return _press(params.get("key", "enter"))

        if action == "scroll":
            return _scroll(
                direction=params.get("direction", "down"),
                amount=int(params.get("amount", 3)),
            )

        if action == "copy":
            return _clipboard_get()

        if action == "paste":
            return _clipboard_paste(params.get("text", ""))

        if action == "screenshot":
            return _screenshot(params.get("path"))

        if action == "screen_find":
            coords = _screen_find(params.get("description", ""))
            return f"{coords[0]},{coords[1]}" if coords else "NOT_FOUND"

        if action == "screen_click":
            desc   = params.get("description", "")
            coords = _screen_find(desc)
            if coords:
                time.sleep(0.2)
                _click(x=coords[0], y=coords[1])
                return f"Clicked '{desc}' at {coords}"
            return f"Element not found on screen: '{desc}'"

        if action == "wait":
            secs = float(params.get("seconds", 1.0))
            secs = min(secs, 30.0)
            time.sleep(secs)
            return f"Waited {secs}s"

        if action == "clear_field":
            return _clear_field()

        if action == "focus_window":
            return _focus_window(params.get("title", ""))

        if action == "random_data":
            dt     = params.get("type", "name")
            result = _random_data(dt)
            print(f"[ComputerControl] 🎲 random {dt} → {result}")
            return result

        if action == "user_data":
            field   = params.get("field", "name")
            profile = _user_profile()
            value   = profile.get(field, "")
            if not value:
                value = _random_data(field)
                print(f"[ComputerControl] ⚠️ No '{field}' in memory, using random: {value}")
            return value

        return f"Unknown action: '{action}'"

    except Exception as e:
        if action == "type" and params.get("verify_text") is True:
            return {"success": False, "verified": False, "status": "TYPING_UNVERIFIED",
                    "message": "Windows text submission could not be verified. Check the editor before retrying."}
        print(f"[ComputerControl] [ERROR] {action}: {e}")
        return f"computer_control '{action}' failed: {e}"