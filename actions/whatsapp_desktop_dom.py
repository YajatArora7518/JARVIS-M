"""Read and operate the installed WhatsApp WebView, never a browser substitute.

An existing app-owned loopback connection may be used. Otherwise the app
is read locally with Windows OCR. No debug ports or registry values are added.
"""
import asyncio
import json
import os
import re
import subprocess
import time
import urllib.request
import urllib.parse
from pathlib import Path

PORT = 9223
ENDPOINT = f"http://127.0.0.1:{PORT}"


def failed(message, status="ACTION_UNAVAILABLE"):
    return {"success": False, "verified": False, "status": status, "message": message,
            "execution_target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP"}


def desktop_connection_ready():
    import psutil
    owned = False
    for proc in psutil.process_iter(["name", "cmdline"]):
        try:
            args = proc.info.get("cmdline") or []
            if (proc.info.get("name", "").lower() == "msedgewebview2.exe"
                    and "--webview-exe-name=WhatsApp.Root.exe" in args
                    and f"--remote-debugging-port={PORT}" in args):
                owned = True
                break
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    if not owned:
        return False
    try:
        with urllib.request.urlopen(ENDPOINT + "/json/version", timeout=1) as response:
            return response.status == 200
    except Exception:
        return False


async def unique(page, selectors):
    for selector in selectors:
        loc = page.locator(selector).filter(visible=True)
        if await loc.count() == 1:
            return loc
    return None


async def open_chat(page, recipient):
    if not recipient.strip():
        return failed("Exact WhatsApp contact name do.", "RECIPIENT_REQUIRED")
    header = page.locator('#main header, [data-testid="conversation-header"]').get_by_text(recipient, exact=True).filter(visible=True)
    if await header.count() == 1:
        return None
    search = await unique(page, ['#side input[aria-label="Search or start a new chat"]',
                                '#side input[placeholder="Search or start a new chat"]',
                                '#side [contenteditable="true"][role="textbox"]',
                                '[contenteditable="true"][aria-label="Search input textbox"]',
                                '[contenteditable="true"][data-tab="3"]'])
    if search is None:
        return failed("WhatsApp search box nahi mila. Login/app check karo.", "SEARCH_UNAVAILABLE")
    await search.fill(recipient)
    match = page.locator('#pane-side span[title]').filter(has_text=re.compile(rf"^{re.escape(recipient)}$", re.I)).filter(visible=True)
    try:
        await match.first.wait_for(state="visible", timeout=5000)
    except Exception:
        return failed(f"WhatsApp contact '{recipient}' nahi mila.", "RECIPIENT_NOT_RESOLVED")
    if await match.count() != 1:
        return failed("Multiple contacts mile. Exact unique contact name do.", "AMBIGUOUS_RECIPIENT")
    await match.click()
    try:
        await header.wait_for(state="visible", timeout=5000)
    except Exception:
        return failed("Selected chat ka recipient verify nahi hua; message/call nahi kiya.", "RECIPIENT_UNVERIFIED")
    return None


async def execute_desktop_page(page, action, recipient="", message="", limit=5, *, current_only=False):
    from core.execution_control import execution_cancelled
    if execution_cancelled():return failed('WhatsApp action cancel/timeout hui.','CANCELLED')
    if await page.locator('#side').count() == 0:
        if await page.locator('canvas[aria-label*="Scan" i], [data-testid="qrcode"]').count() > 0:
            return failed("WhatsApp Desktop par QR code scan karke sign in karna baaki hai.", "WHATSAPP_QR_LOGIN_REQUIRED")
        welcome = page.get_by_text(re.compile(r"Welcome to WhatsApp|Get started", re.I))
        if await welcome.count() > 0:
            return failed("WhatsApp Desktop first-run setup screen par hai. Setup complete karo.", "WHATSAPP_FIRST_RUN")
        return failed("WhatsApp desktop login/loading complete nahi hai.", "LOGIN_REQUIRED")
    if action in ("send", "read", "open_chat", "voice_call", "video_call") and recipient:
        if current_only:
            header = page.locator('#main header').get_by_text(recipient, exact=True).filter(visible=True)
            if await header.count() != 1:
                return failed("Verified web conversation changed.", "RECIPIENT_UNVERIFIED")
        else:
            error = await open_chat(page, recipient)
            if error:
                return error
    if action in ("send", "voice_call", "video_call") and not recipient:
        return failed("Exact contact name do.", "RECIPIENT_REQUIRED")
    if action == "open_chat":
        return {"success": True, "verified": True, "message": f"{recipient} ki WhatsApp chat khol di."}
    rows = page.locator('#main .message-in .selectable-text, #main .message-out .selectable-text, [data-testid="conversation-panel-messages"] .message-in .selectable-text, [data-testid="conversation-panel-messages"] .message-out .selectable-text')
    if action=='recent_chats':
        titles=await page.locator('#pane-side span[title]').filter(visible=True).all_text_contents()
        names=list(dict.fromkeys(t.strip() for t in titles if t.strip()))[:20]
        if not names:return failed('Visible recent chats nahi mili.','NO_VISIBLE_CHATS')
        return {'success':True,'verified':True,'status':'VISIBLE_CHAT_LIST','chats':names,'message':'\n'.join(names)}
    if action == "read":
        texts = [s.strip() for s in await rows.all_text_contents() if s.strip()][-max(1, min(int(limit), 20)):]
        if not texts:
            return failed("Current WhatsApp chat mein readable messages nahi mile.", "NO_VISIBLE_MESSAGES")
        return {"success": True, "verified": True, "status": "VISIBLE_MESSAGES_READ", "messages": texts, "message": "\n".join(texts)}
    if action == "send":
        if not message.strip():
            return failed("Message text do.", "MESSAGE_REQUIRED")
        composer = await unique(page, ['[data-testid="conversation-compose-box-input"][contenteditable="true"]', '#main footer [contenteditable="true"][role="textbox"]'])
        if composer is None:
            return failed("WhatsApp composer nahi mila.", "COMPOSER_NOT_FOUND")
        if (await composer.inner_text()).strip():
            return failed("WhatsApp chat mein unsent draft hai; use overwrite nahi kiya.", "EXISTING_DRAFT")
        outgoing = page.locator('#main .message-out, [data-testid="conversation-panel-messages"] .message-out').filter(has=page.locator('.selectable-text').filter(has_text=re.compile(rf"^{re.escape(message)}$")))
        before = await outgoing.count()
        await composer.fill(message)
        if execution_cancelled():return failed('Request cancel hui; draft send nahi kiya.','CANCELLED')
        header=page.locator('#main header, [data-testid="conversation-header"]').get_by_text(recipient,exact=True).filter(visible=True)
        if await header.count()!=1:return failed('Recipient changed; message send nahi kiya.','RECIPIENT_UNVERIFIED')
        await composer.press("Enter")  # At most one send attempt; never retry on uncertainty.
        for _ in range(20):
            if await outgoing.count() > before:
                last = outgoing.last
                if await last.locator('[data-icon="msg-error"]').count():
                    return failed("WhatsApp ne send error dikhaya. Automatically dobara nahi bheja.", "SEND_ERROR")
                ticks = last.locator('[data-icon="msg-check"], [data-icon="msg-dblcheck"], [data-icon="msg-dblcheck-ack"]')
                if await ticks.count():
                    read=bool(await last.locator('[data-icon="msg-dblcheck-ack"]').count())
                    delivered=read or bool(await last.locator('[data-icon="msg-dblcheck"]').count())
                    return {"success": True, "verified": True, "status": "SENT_UI_VERIFIED",'delivery_status':'READ' if read else 'DELIVERED' if delivered else 'SENT','delivered':delivered,'read':read, "message": f"{recipient} ko WhatsApp par message bhej diya; sent tick verify hua."}
            await asyncio.sleep(0.25)
        return failed("Message submit hua, sent tick verify nahi hua. Automatically dobara nahi bheja.", "SEND_UNVERIFIED")
    if action in ("voice_call", "video_call", "answer", "decline", "end_call"):
        names = {"voice_call": r"^(Voice call|Audio call|Start voice call)$", "video_call": r"^(Video call|Start video call)$",
                 "answer": r"^(Accept|Answer|Accept call|Answer call)$",
                 "decline": r"^(Decline|Decline call|Reject call)$", "end_call": r"^(End call|Hang up)$"}
        button = page.get_by_role("button", name=re.compile(names[action], re.I)).filter(visible=True)
        if await button.count() != 1:
            return failed("WhatsApp call control available nahi hai.", "CALL_CONTROL_UNAVAILABLE")
        if execution_cancelled():return failed('Call request cancel/timeout hui.','CANCELLED')
        await button.click()
        end_button = page.get_by_role("button", name=re.compile(r"^(End call|Hang up)$", re.I)).filter(visible=True)
        for _ in range(12):
            if action in ("decline", "end_call"):
                if await button.count() == 0 and await end_button.count() == 0:
                    return {"success": True, "verified": True, "status": "CALL_ENDED", "call_phase": "ENDED", "peer_connected": False, "message": "WhatsApp call end ho gayi."}
            elif await end_button.count() == 1 and (action != "answer" or await button.count() == 0):
                ringing = await page.get_by_text(re.compile(r"\bRinging\b", re.I)).filter(visible=True).count() > 0
                connected = await page.get_by_text(re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?$")).filter(visible=True).count() > 0
                if connected:
                    phase, msg = "CONNECTED", "WhatsApp call connected."
                elif ringing:
                    phase, msg = "RINGING", "WhatsApp call ringing hai."
                else:
                    phase, msg = "INITIATING_CALL", "WhatsApp call started (waiting for ringing/connect)."
                return {"success": True, "verified": True, "status": "CALL_UI_ACTIVE", "call_phase": phase, "peer_connected": connected, "message": msg}
            await asyncio.sleep(0.25)
        return failed("Call action attempt hua, call state verify nahi hui.", "CALL_UNVERIFIED")
    return failed("Unsupported WhatsApp action.", "UNSUPPORTED")


def browser_call_fallback(action, recipient="", message="", limit=5):
    """Use only an already signed-in WhatsApp Web session, never a QR flow.

    This fallback is allowed only when native controls were unavailable before
    any call attempt. It must not duplicate an uncertain native call.
    """
    if action in {"send", "voice_call", "video_call", "answer", "decline", "end_call"}:
        return failed("This action requires WhatsApp Desktop.", "CALL_CONTROL_UNAVAILABLE")
    from actions.browser_automation import browser_automation_engine
    auth = browser_automation_engine.check_service_auth_sync("whatsapp")
    if not auth.get("authenticated"):
        return failed("Native call controls unavailable; WhatsApp Web mein bhi signed-in call session nahi mila.", "CALL_CONTROL_UNAVAILABLE")
    async def run():
        browser=await browser_automation_engine._get_cdp_browser(allow_launch=False)
        pages=[page for context in browser.contexts for page in context.pages if urllib.parse.urlparse(page.url).hostname=='web.whatsapp.com']
        if len(pages)!=1:
            return failed('Existing WhatsApp Web tab exact unique match nahi hai. Verified chat manually khol sakte ho.','CALL_CONTROL_UNAVAILABLE')
        page=pages[0]
        result = await execute_desktop_page(page, action, recipient,message,limit)
        result["execution_target"] = "SIGNED_IN_WHATSAPP_WEB_CALL_FALLBACK" if action in {'voice_call','video_call','answer','decline','end_call'} else 'SIGNED_IN_WHATSAPP_WEB_FALLBACK'
        return result
    try:
        return browser_automation_engine.run(run(), timeout=25)
    except Exception as exc:
        return failed(f"WhatsApp Web call state verify nahi hui: {type(exc).__name__}", "CALL_UNVERIFIED")


def desktop_action(action, recipient="", message="", limit=5):
    from actions.whatsapp_number_navigation import international_number, verify_number
    number = international_number(recipient)
    if number and action in {"open_chat", "send", "read", "voice_call", "video_call"}:
        try:
            identity = verify_number(number, action, message, limit)
        except Exception as exc:
            return failed(f"Contact information inspection failed: {type(exc).__name__}", "CONTACT_INFO_REQUIRED")
        if "header" not in identity or not identity.get("verified") or action == "open_chat":
            return identity
        recipient = identity["header"]
        if action in {"send", "read"}:
            from actions.whatsapp_desktop_visual import execute_visual
            return execute_visual(action, recipient, message, limit, current_only=True)
        from actions.whatsapp_desktop_accessibility import execute_accessible_call
        result = execute_accessible_call(action, recipient, current_only=True)
        if result.get("status") == "ACCESSIBILITY_CONTROL_UNAVAILABLE" and action == "voice_call":
            from actions.whatsapp_desktop_icons import execute_icon_call
            result = execute_icon_call(action, recipient, current_only=True)
        return result
    safe_unavailable={'ACCESSIBILITY_CONTROL_UNAVAILABLE','ICON_CONTROL_UNAVAILABLE','DESKTOP_UNAVAILABLE','SEARCH_UNAVAILABLE','CALL_CONTROL_UNAVAILABLE'}
    if not desktop_connection_ready():
        from actions.whatsapp_desktop_accessibility import CALL_ACTIONS, execute_accessible_call
        if action in CALL_ACTIONS:
            result = execute_accessible_call(action, recipient)
            if result.get("status") not in safe_unavailable:
                result["execution_target"] = "WINDOWS_INSTALLED_WHATSAPP_DESKTOP"
                return result
            from actions.whatsapp_desktop_icons import execute_icon_call
            native_accessibility_status = result.get('status')
            result = execute_icon_call(action, recipient)
            if result.get("status") not in safe_unavailable:
                result["execution_target"] = "WINDOWS_INSTALLED_WHATSAPP_DESKTOP"
                return result
            if action in {"voice_call","video_call","answer","decline","end_call"}:
                return result
            fallback=browser_call_fallback(action, recipient)
            if not fallback.get('success') and fallback.get('status')=='CALL_CONTROL_UNAVAILABLE':
                fallback.update(manual_chat_available=True,manual_action='open_chat')
                fallback['diagnostics'] = {'accessibility_status': native_accessibility_status,
                                           'native_icon_status': result.get('status')}
                fallback['message']+=' Exact verified chat khol sakta hoon; call manually karni hogi.'
            return fallback
        from actions.whatsapp_desktop_visual import execute_visual
        result = execute_visual(action, recipient, message, limit)
        if action not in {'send','open_chat'} and result.get('status') in {'DESKTOP_UNAVAILABLE','SEARCH_UNAVAILABLE','COMPOSER_NOT_FOUND'}:
            fallback=browser_call_fallback(action,recipient,message,limit)
            if fallback.get('execution_target','').startswith('SIGNED_IN_WHATSAPP_WEB'):
                return fallback
        result["execution_target"] = "WINDOWS_INSTALLED_WHATSAPP_DESKTOP"
        return result
    from actions.browser_automation import browser_automation_engine
    async def run():
        from playwright.async_api import async_playwright
        async with async_playwright() as playwright:
            browser = await playwright.chromium.connect_over_cdp(ENDPOINT, timeout=5000)
            try:
                pages = [p for c in browser.contexts for p in c.pages if urllib.parse.urlparse(p.url).hostname == "web.whatsapp.com"]
                if len(pages) != 1:
                    return failed("Installed WhatsApp chat page exact match nahi mila.", "DESKTOP_PAGE_UNAVAILABLE")
                return await execute_desktop_page(pages[0], action, recipient, message, limit)
            finally:
                await browser.close()  # Disconnects CDP, leaves the installed app running.
    try:
        result = browser_automation_engine.run(run(), timeout=35)
        result["execution_target"] = "WINDOWS_INSTALLED_WHATSAPP_DESKTOP"
        return result
    except Exception as exc:
        return failed(f"WhatsApp desktop action complete nahi hui: {type(exc).__name__}",
                      'SEND_UNVERIFIED' if action=='send' else 'CALL_UNVERIFIED' if action in {'voice_call','video_call','answer','end_call','decline'} else 'ACTION_UNAVAILABLE')
