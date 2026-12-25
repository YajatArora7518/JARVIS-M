"""Read-only navigation and identity evidence for international WhatsApp numbers."""
import os
import re
import time
import webbrowser

from actions.whatsapp_desktop_dom import failed


def international_number(value):
    compact = re.sub(r"[ ().-]", "", str(value))
    return compact if re.fullmatch(r"\+[1-9]\d{6,14}", compact, re.ASCII) else None


def _focused_search(uia, hwnd, observed_point=None):
    """Check just the focused UIA edit. Never accept a generic WebView pane."""
    import win32gui
    from core.execution_control import execution_cancelled
    if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
        return False
    edit = uia.GetFocusedElement()
    if (not edit or edit.CurrentControlType != 50004 or not edit.CurrentHasKeyboardFocus
            or edit.CurrentIsOffscreen or not edit.CurrentIsEnabled):
        return False
    rect = edit.CurrentBoundingRectangle
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    x, y = (rect.left + rect.right)//2, (rect.top + rect.bottom)//2
    if not (left < x < left + (right-left)*.55 and top < y < top + (bottom-top)*.4):
        return False
    label = (edit.CurrentName or "").strip().casefold()
    cls_tokens = (getattr(edit, "CurrentClassName", "") or "").strip().lower().split()
    is_webview_search_input = (
        not label
        and bool(cls_tokens)
        and cls_tokens[0] == "html-input"
        and top < y < top + (bottom - top) * 0.25
    )
    if label not in {"search", "search or start a new chat", "search input textbox"} and not is_webview_search_input:
        if label or observed_point is None:
            return False
        px, py = observed_point
        if not (rect.left <= px < rect.right and rect.top <= py < rect.bottom):
            return False
    hit = win32gui.WindowFromPoint((x, y))
    if hit != hwnd and not win32gui.IsChild(hwnd, hit):
        return False
    root = uia.ElementFromHandle(hwnd)
    node = edit
    for _ in range(32):
        if not node or execution_cancelled():
            return False
        if uia.CompareElements(root, node):
            return (uia.CompareElements(edit, uia.GetFocusedElement())
                    and win32gui.GetForegroundWindow() == hwnd and not execution_cancelled())
        node = uia.RawViewWalker.GetParentElement(node)
    return False


def native_search(hwnd, shortcut=False, *, observed_point=None):
    """Only a named, focused Edit owned by the target window may accept text."""
    import win32gui
    import pyautogui
    from pywinauto import Desktop
    from core.execution_control import execution_cancelled

    if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
        return False
    # WebView2 repeats the same Edit in descendant lists. A named lookup
    # plus runtime identity avoids enumerating the entire chat history.
    if not shortcut and observed_point is None:
        from pywinauto.uia_defines import IUIA
        from comtypes import COMError
        try:
            uia = IUIA().iuia
            root = uia.ElementFromHandle(hwnd)
            edit = None
            # Check ControlType=Edit first (~45 ms on WebView2) before slow missing-name scans (~3s each!).
            cand = root.FindFirst(4, uia.CreatePropertyCondition(30003, 50004))
            if cand and cand.CurrentControlType == 50004 and not cand.CurrentIsOffscreen and cand.CurrentIsEnabled:
                c_name = (cand.CurrentName or "").strip().casefold()
                c_cls = (getattr(cand, "CurrentClassName", "") or "").strip().lower().split()
                if (c_name in {"search", "search or start a new chat", "search input textbox"}
                        or (not c_name and c_cls and c_cls[0] == "html-input")):
                    edit = cand
            if edit is None:
                for label in ("Search or start a new chat", "Search input textbox", "Search"):
                    cand = root.FindFirst(4, uia.CreatePropertyCondition(30005, label))
                    if cand and cand.CurrentControlType == 50004 and not cand.CurrentIsOffscreen and cand.CurrentIsEnabled:
                        edit = cand
                        break
            if edit is not None:
                if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
                    return False
                rect = edit.CurrentBoundingRectangle
                x, y = (rect.left + rect.right)//2, (rect.top + rect.bottom)//2
                left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                if not (left < x < left + (right-left)*.55 and top < y < top + (bottom-top)*.25):
                    return False
                hit = win32gui.WindowFromPoint((x, y))
                if hit != hwnd and not win32gui.IsChild(hwnd, hit):
                    return False
                if not edit.CurrentHasKeyboardFocus:
                    pyautogui.click(x, y)
                for _ in range(6):
                    if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
                        return False
                    if edit.CurrentHasKeyboardFocus:
                        return True
                    focused = uia.GetFocusedElement()
                    if focused and focused.CurrentHasKeyboardFocus and uia.CompareElements(edit, focused):
                        return True
                    time.sleep(.035)
                return False
        except (COMError, OSError, AttributeError):
            return False
    window = Desktop(backend="uia").window(handle=hwnd)
    if shortcut:
        pyautogui.hotkey("ctrl", "alt", "/")
    if (observed_point is not None or shortcut) and win32gui.IsWindow(hwnd):
        from pywinauto.uia_defines import IUIA
        from comtypes import COMError
        try:
            if _focused_search(IUIA().iuia, hwnd, observed_point):
                return True
        except (COMError, OSError, AttributeError) as exc:
            # Retain the existing scoped Edit search for older clients.
            import logging
            logging.getLogger(__name__).debug("Focused search unavailable (%s)", type(exc).__name__)
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        edits = []
        for edit in window.descendants(control_type="Edit"):
            if not edit.is_visible() or not edit.is_enabled():
                continue
            if observed_point is not None:
                if not edit.has_keyboard_focus():
                    continue
                rect = edit.rectangle()
                x, y = observed_point
                if rect.left <= x < rect.right and rect.top <= y < rect.bottom:
                    edits.append(edit)
            elif edit.window_text().strip().casefold() in {"search", "search or start a new chat", "search input textbox"}:
                edits.append(edit)
        if len(edits) == 1 and win32gui.GetForegroundWindow() == hwnd and not execution_cancelled():
            if not shortcut and observed_point is None:
                edits[0].set_focus()
            if edits[0].has_keyboard_focus():
                return True
        time.sleep(.1)
    return False


def panel_matches(observation, number):
    # Only accept a standalone phone value in the right-hand Contact info panel.
    headings = [line for line in observation.lines if line["text"].strip().casefold() == "contact info"
                and line["words"][0]["x"] > observation.width * .5 and line["words"][0]["y"] < 145]
    if len(headings) != 1:
        return False
    heading = headings[0]["words"][0]
    phones = [international_number(line["text"]) for line in observation.lines
              if line["words"][0]["x"] >= heading["x"] - 40
              and heading["y"] < line["words"][0]["y"] < observation.height * .55]
    return [phone for phone in phones if phone] == [number]


def recipient_matches(observation, recipient, *, current_only=False):
    number = international_number(recipient)
    if current_only and number:
        return panel_matches(observation, number)
    return observation.chat_header_matches(recipient)


def _number_verified(state, number, action):
    result = {"success": True, "verified": True, "status": "NUMBER_VERIFIED",
              "header": number, "message": "Exact phone number verified in WhatsApp Desktop Contact info."}
    if action == "open_chat":
        from actions.whatsapp_desktop_icons import find_voice_icon

        composer_found = bool(state.composer_placeholder())
        voice_found = find_voice_icon(state) is not None
        result["diagnostics"] = {"composer_found": composer_found, "voice_control_found": voice_found}
        result["message"] += (
            f" Empty composer: {'verified' if composer_found else 'unverified'}."
            f" Voice call icon: {'verified' if voice_found else 'unverified'}."
        )
    return result


def verify_number(number, action="open_chat", message="", limit=5):
    from core.smoke_isolation import active
    if active():
        return failed("Isolated desktop required.", "BLOCKED")
    from actions.whatsapp_desktop_visual import physical_pixel_coordinates

    with physical_pixel_coordinates():
        return _verify_number(number, action, message, limit)


def _verify_number(number, action="open_chat", message="", limit=5):
    import pyautogui
    import win32gui
    from actions.whatsapp_desktop_visual import WhatsAppObservation, execute_visual
    from actions.windows_whatsapp_desktop_executor import win32_activate_hwnd, win32_find_whatsapp_hwnd
    from core.execution_control import execution_cancelled

    number = international_number(number)
    if not number or execution_cancelled():
        return failed("Invalid number or cancelled request.", "CANCELLED")
    hwnd = win32_find_whatsapp_hwnd()
    if hwnd and win32gui.GetForegroundWindow() != hwnd:
        win32_activate_hwnd(hwnd)
    if hwnd and win32gui.GetForegroundWindow() == hwnd:
        state = WhatsAppObservation(hwnd)
        if panel_matches(state, number):
            if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
                return failed("Navigation cancelled or focus changed.", "CANCELLED")
            return _number_verified(state, number, action)
        if any(line["text"].strip().casefold() == "contact info"
               and line["words"][0]["x"] > state.width * .5
               and line["words"][0]["y"] < 145 for line in state.lines):
            return failed("Open Contact info for the intended number; the visible panel could not verify it.",
                          "CONTACT_INFO_REQUIRED")
    navigation = execute_visual("open_chat", number)
    strategy = "desktop_search"
    if not navigation.get("success") and action in ("send", "voice_call", "video_call"):
        if execution_cancelled():
            return failed("Navigation cancelled.", "CANCELLED")
        # The registered Desktop protocol carries no message. Still require
        # independent Contact info evidence below before any communication.
        strategy = "native_protocol"
        try:
            os.startfile("whatsapp://send?phone=" + number[1:])
        except OSError:
            return failed("WhatsApp Desktop protocol unavailable.", "DESKTOP_UNAVAILABLE")
        for _ in range(12):
            if execution_cancelled():
                return failed("Navigation cancelled.", "CANCELLED")
            time.sleep(.25)
            hwnd = win32_find_whatsapp_hwnd()
            if hwnd and win32gui.GetForegroundWindow() == hwnd:
                break
    elif not navigation.get("success"):
        if execution_cancelled():
            return failed("Navigation cancelled.", "CANCELLED")
        from actions.browser_automation import browser_automation_engine as engine
        auth = engine.check_service_auth_sync("whatsapp")
        if auth.get("authenticated"):
            return authenticated_web(number, action, message, limit)
        strategy = "click_to_chat"
        webbrowser.open("https://wa.me/" + number[1:])
        time.sleep(1)
        if hwnd and win32gui.GetForegroundWindow() != hwnd and not execution_cancelled():
            # Request the installed protocol handler; the URI contains no draft.
            try:
                os.startfile("whatsapp://send?phone=" + number[1:])
            except OSError:
                pass
            for _ in range(8):
                if win32gui.GetForegroundWindow() == hwnd or execution_cancelled():
                    break
                time.sleep(.25)
        if (not hwnd or win32gui.GetForegroundWindow() != hwnd) and os.environ.get("JARVIS_WHATSAPP_DEDICATED_PROFILE") == "1":
            return authenticated_web(number, action, message, limit, dedicated=True)
    hwnd = win32_find_whatsapp_hwnd()
    details = {"strategy": strategy, "search_status": navigation.get("status"), "verified": False}
    if strategy == "click_to_chat":
        details["web_auth_status"] = auth.get("status")
        details["web_auth_reason"] = auth.get("message") if auth.get("status") == "SERVICE_UNAVAILABLE" else None
    result = failed("Open the intended WhatsApp Desktop chat and its Contact info panel to verify the displayed number.", "CONTACT_INFO_REQUIRED")
    result["diagnostics"] = details
    import ctypes
    import psutil
    import win32process
    foreground = win32gui.GetForegroundWindow()
    details.update(search_focus_verified=False if navigation.get("status") in {"SEARCH_UNAVAILABLE", "SEARCH_INPUT_UNVERIFIED"} else None,
                   call_button_detection="not inspected")
    if foreground:
        try:
            details["foreground_process"] = psutil.Process(win32process.GetWindowThreadProcessId(foreground)[1]).name()
        except psutil.Error:
            pass
    if hwnd:
        dpi = ctypes.windll.user32.GetDpiForWindow(hwnd)
        details.update(bounds=list(win32gui.GetWindowRect(hwnd)), dpi=dpi, scale=dpi / 96)
    if not hwnd or foreground != hwnd:
        details["failure_stage"] = "desktop_not_foreground"
        return result

    state = WhatsAppObservation(hwnd)
    if not panel_matches(state, number):
        if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
            return result
        pyautogui.hotkey("alt", "i")
        time.sleep(.5)
        state = WhatsAppObservation(hwnd)
    if not panel_matches(state, number):
        details["failure_stage"] = "contact_info_number_not_observed"
        return result
    if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
        return result
    # Keep the independently verified panel open. Each later input action
    # rechecks the number in the same panel rather than guessing a display name.
    return _number_verified(state, number, action)


def authenticated_web(number, action, message="", limit=5, dedicated=False):
    """Use a single existing signed-in page, or an explicitly enabled isolated profile."""
    from core.smoke_isolation import active
    if active():
        return failed("Isolated desktop required.", "BLOCKED")
    from pathlib import Path
    from actions.browser_automation import browser_automation_engine as engine
    from urllib.parse import urlsplit
    from core.execution_control import execution_cancelled

    async def inspect(page):
        if execution_cancelled():
            return failed("Request cancelled.", "CANCELLED")
        await page.goto("https://web.whatsapp.com/send?phone=" + number[1:], timeout=15000)
        header = page.locator("#main header")
        await header.wait_for(timeout=8000)
        if execution_cancelled():
            return failed("Request cancelled.", "CANCELLED")
        await header.click(timeout=2000)
        panel = page.get_by_role("complementary", name="Contact info", exact=True)
        if await panel.count() != 1 or not await panel.is_visible():
            return failed("Contact info panel unavailable.", "CONTACT_INFO_REQUIRED")
        values = [international_number(line) for line in (await panel.inner_text()).splitlines()]
        if [phone for phone in values if phone] != [number]:
            return failed("Contact info number does not uniquely match.", "RECIPIENT_UNVERIFIED")
        if action == "open_chat":
            return {"success": True, "verified": True, "status": "NUMBER_VERIFIED", "execution_target": "SIGNED_IN_WHATSAPP_WEB"}
        # Only continue if the same conversation exposes a unique numeric header.
        from actions.whatsapp_desktop_dom import execute_desktop_page
        names = [line for line in (await header.inner_text()).splitlines() if international_number(line) == number]
        if len(names) != 1 or execution_cancelled():
            return failed("Verified web panel could not be bound to the active conversation.", "RECIPIENT_UNVERIFIED")
        close = panel.get_by_role("button", name="Close", exact=True)
        await close.click(timeout=2000)
        result = await execute_desktop_page(page, action, names[0], message, limit, current_only=True)
        result["execution_target"] = "SIGNED_IN_WHATSAPP_WEB"
        return result

    async def run():
        if not dedicated:
            browser = await engine._get_cdp_browser(allow_launch=False)
            pages = [p for ctx in browser.contexts for p in ctx.pages if urlsplit(p.url).hostname == "web.whatsapp.com"]
            if len(pages) != 1:
                return failed("No unique authenticated Web tab.", "SERVICE_UNAVAILABLE")
            return await inspect(pages[0])
        profile = Path(os.environ["LOCALAPPDATA"]) / "JARVIS" / "WhatsAppWebProfile"
        ctx = getattr(engine, "_whatsapp_profile_context", None)
        if ctx is None or not ctx.pages:
            ctx = await engine._playwright.chromium.launch_persistent_context(str(profile), headless=False)
            engine._whatsapp_profile_context = ctx
        if len(ctx.pages) != 1:
            return failed("Select a single WhatsApp profile tab.", "SERVICE_UNAVAILABLE")
        page = ctx.pages[0]
        if urlsplit(page.url).hostname != "web.whatsapp.com":
            await page.goto("https://web.whatsapp.com", timeout=15000)
        await page.locator("#side").wait_for(timeout=90000)
        return await inspect(page)
    try:
        return engine.run(run(), timeout=140 if dedicated else 45)
    except Exception as exc:
        status = {"send": "SEND_UNVERIFIED", "voice_call": "CALL_UNVERIFIED", "video_call": "CALL_UNVERIFIED"}
        return failed(f"WhatsApp Web action: {type(exc).__name__}", status.get(action, "CONTACT_INFO_REQUIRED"))


