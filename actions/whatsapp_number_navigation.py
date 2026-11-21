"""Read-only navigation and identity evidence for international WhatsApp numbers."""
import os
import re
import time
import webbrowser

from actions.whatsapp_desktop_dom import failed


def international_number(value):
    compact = re.sub(r"[ ().-]", "", str(value))
    return compact if re.fullmatch(r"\+[1-9]\d{6,14}", compact, re.ASCII) else None


def native_search(hwnd, shortcut=False):
    """Only a named, focused Edit owned by the target window may accept text."""
    import win32gui
    import pyautogui
    from pywinauto import Desktop
    from core.execution_control import execution_cancelled

    if execution_cancelled() or win32gui.GetForegroundWindow() != hwnd:
        return False
    window = Desktop(backend="uia").window(handle=hwnd)
    if shortcut:
        pyautogui.hotkey("ctrl", "alt", "/")
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        edits = [edit for edit in window.descendants(control_type="Edit")
                 if edit.is_visible() and edit.is_enabled() and
                 edit.window_text().strip().casefold() in {"search", "search or start a new chat", "search input textbox"}]
        if len(edits) == 1 and win32gui.GetForegroundWindow() == hwnd and not execution_cancelled():
            if not shortcut:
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


def verify_number(number, action="open_chat", message="", limit=5):
    import pyautogui
    import win32gui
    from actions.whatsapp_desktop_visual import WhatsAppObservation, execute_visual
    from actions.windows_whatsapp_desktop_executor import win32_find_whatsapp_hwnd
    from core.execution_control import execution_cancelled

    number = international_number(number)
    if not number or execution_cancelled():
        return failed("Invalid number or cancelled request.", "CANCELLED")
    hwnd = win32_find_whatsapp_hwnd()
    already_open = False
    if hwnd and win32gui.GetForegroundWindow() == hwnd:
        already_open = panel_matches(WhatsAppObservation(hwnd), number)
    if not already_open and hwnd and win32gui.GetForegroundWindow() == hwnd:
        # Use an observed, saved contact's exact header only to open details.
        # The independent panel-number comparison below still controls execution.
        from actions.contact_directory import resolve_saved_contact
        observation = WhatsAppObservation(hwnd)
        headers = []
        for line in observation.lines:
            word = line["words"][0]
            if observation.chat_left < word["x"] < observation.width * .65 and 35 < word["y"] < 96:
                name = line["text"].strip()
                saved = resolve_saved_contact(name)
                if saved and saved.get("contact") == name:
                    headers.append(line)
        if len(headers) == 1 and not execution_cancelled():
            observation.click_line(headers[0])
            time.sleep(.4)
            already_open = panel_matches(WhatsAppObservation(hwnd), number)
    navigation = {"success": True, "status": "CONTACT_INFO_VISIBLE"} if already_open else execute_visual("open_chat", number)
    strategy = "desktop_search"
    if not navigation.get("success"):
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
    if action == "open_chat":
        return {"success": True, "verified": True, "status": "NUMBER_VERIFIED"}
    # Capture chat-header candidates beside the verified panel before closing it.
    panel_heading = next(line for line in state.lines if line["text"].strip().casefold() == "contact info"
                         and line["words"][0]["x"] > state.width * .5)
    panel_x = panel_heading["words"][0]["x"]
    names = {line["text"].strip() for line in state.lines if line["words"][0]["x"] >= panel_x - 40
             and 100 < line["words"][0]["y"] < state.height * .55}
    stable_names = {line["text"].strip() for line in state.lines
                    if state.chat_left < line["words"][0]["x"] < panel_x - 80
                    and line["words"][0]["y"] < 105 and line["text"].strip() in names
                    and line["text"].casefold() not in {"contact info", "online", "last seen", "voice call", "video call"}}
    pyautogui.press("esc")
    time.sleep(.3)
    state = WhatsAppObservation(hwnd)
    # Bind subsequent legacy operations to the exact visible numeric header.
    headers = [line["text"] for line in state.lines if line["words"][0]["x"] > state.chat_left
               and line["words"][0]["y"] < 110 and (international_number(line["text"]) == number or line["text"] in stable_names)]
    if len(headers) != 1:
        details["failure_stage"] = "number_not_bound_to_active_header"
        return result
    return {"success": True, "verified": True, "header": headers[0], "status": "NUMBER_VERIFIED"}

def authenticated_web(number, action, message="", limit=5, dedicated=False):
    """Use a single existing signed-in page, or an explicitly enabled isolated profile."""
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
