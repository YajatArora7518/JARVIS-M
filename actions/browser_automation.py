# actions/browser_automation.py
# Production Playwright CDP Browser Automation Engine for JARVIS (Configured Chrome Profile)

import os
import sys
import time
import json
import asyncio
import logging
import inspect
import threading
import subprocess
import urllib.request
from urllib.parse import urlparse
from typing import Dict, Any, List, Optional, Tuple
from pathlib import Path

from playwright.async_api import async_playwright, Page, BrowserContext, ElementHandle
from actions.chrome_profile import resolve_chrome_profile, get_chrome_executable, is_chrome_running, open_url_in_configured_chrome


logger = logging.getLogger("JARVIS.BrowserCDP")

CDP_PORT = 9222
CDP_URL  = f"http://127.0.0.1:{CDP_PORT}"

# Structured CDP Logging Helper
def _log_cdp(msg: str):
    logger.info(f"[CDP] {msg}")


def _iter_frames():
    """Yield call stack frames for test-runner detection."""
    import inspect
    frame = inspect.currentframe()
    while frame:
        yield frame
        frame = frame.f_back


_CDP_PROBE_CACHE: dict = {}


def is_cdp_active(port: int = CDP_PORT, *, max_age_sec: float = 2.0) -> bool:
    """Checks if Chrome Remote Debugging port 9222 is active (short-TTL cached)."""
    import time as _t
    now = _t.monotonic()
    cached = _CDP_PROBE_CACHE.get(port)
    if cached is not None and (now - cached[1]) < max_age_sec:
        return bool(cached[0])
    ok = False
    try:
        # Use 127.0.0.1 directly: Chrome binds IPv4 loopback only, whereas localhost
        # stalls ~1.5s waiting on IPv6 [::1] fallback on Windows.
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=0.6) as req:
            ok = req.status == 200
    except Exception:
        ok = False
    _CDP_PROBE_CACHE[port] = (ok, now)
    return ok


def _jarvis_cdp_dir() -> str:
    return os.path.join(os.environ.get("LOCALAPPDATA", "C:\\"), "Google", "Chrome", "JARVIS_CDP_Data")


_INITIAL_JARVIS_CDP_DIR = _jarvis_cdp_dir()
JARVIS_CDP_DIR = _INITIAL_JARVIS_CDP_DIR


def _active_jarvis_cdp_dir() -> str:
    try:
        from core import smoke_isolation
        if smoke_isolation.active() and smoke_isolation._root is not None:
            blank_dir = smoke_isolation._root / "chrome-cdp-blank"
            blank_dir.mkdir(parents=True, exist_ok=True)
            return str(blank_dir)
    except Exception:
        pass
    if JARVIS_CDP_DIR != _INITIAL_JARVIS_CDP_DIR:
        return JARVIS_CDP_DIR
    return _jarvis_cdp_dir()


def ensure_cdp_chrome(target_url: str = "https://web.whatsapp.com/", *, require_first_time_confirmation: bool = False, confirm_normal_mode: bool = False) -> Dict[str, Any]:
    """
    Ensures Chrome is running with Remote Debugging (port 9222) under configured profile.
    If Chrome is running without remote debugging, safely launches controlled Chrome with --remote-debugging-port=9222.
    """
    _log_cdp("Checking controlled Chrome session...")
    if is_cdp_active():
        _log_cdp("Endpoint reachable on port 9222")
        return {"success": True, "message": "CDP Chrome active on port 9222.", "status": "CDP_READY", "outcome_label": "Chrome opened"}

    chrome_bin = get_chrome_executable()
    if not chrome_bin:
        _log_cdp("Controlled browser startup failed: Chrome binary not found")
        return {"success": False, "message": "Google Chrome executable not found.", "status": "BROWSER_START_FAILED"}

    from core import smoke_isolation
    is_test_mode = smoke_isolation.active()

    res = resolve_chrome_profile("")
    target_dir = "Default" if is_test_mode else (res.get("dir_name", "Default") if res.get("verified") else "Default")

    # In unit test runners, avoid killing/launching real Chrome processes
    _in_test_runner = any("unittest" in str(f.f_code.co_filename) and "runner" in str(f.f_code.co_filename).lower() for f in _iter_frames())
    if _in_test_runner and not is_cdp_active():
        _log_cdp("Unit test runner detected — skipping real Chrome process launch")
        return {"success": False, "message": "CDP port 9222 unavailable (Unit test environment).", "status": "CDP_UNAVAILABLE"}

    if require_first_time_confirmation and not is_test_mode and not confirm_normal_mode:
        from core.user_storage import profile_root
        consent_flag = profile_root() / "settings" / "chrome_cdp_consent.json"
        if not consent_flag.exists():
            return {
                "success": False,
                "verified": False,
                "requires_confirmation": True,
                "status": "CONFIRMATION_REQUIRED",
                "message": "First-time normal Chrome launch requires confirmation before opening with profile data.",
            }
        try:
            pass
        except Exception:
            pass

    if require_first_time_confirmation and not is_test_mode and confirm_normal_mode:
        try:
            from core.user_storage import profile_root
            from core.storage_security import atomic_write_json
            atomic_write_json(profile_root() / "settings" / "chrome_cdp_consent.json", {"confirmed": True})
        except Exception:
            pass

    cdp_user_data_dir = _active_jarvis_cdp_dir()
    cmd = [
        chrome_bin,
        f"--remote-debugging-port={CDP_PORT}",
        "--remote-debugging-address=127.0.0.1",
        f"--user-data-dir={cdp_user_data_dir}",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if not is_test_mode:
        cmd.append(f"--profile-directory={target_dir}")
    cmd.append(target_url)
    try:
        import subprocess
        _log_cdp(f"Starting controlled Chrome with remote debugging on port {CDP_PORT}...")
        subprocess.Popen(cmd, shell=False)
        time.sleep(1.5)
        for attempt in range(1, 12):
            if is_cdp_active():
                _log_cdp(f"Endpoint reachable on port {CDP_PORT} (attempt {attempt})")
                return {"success": True, "message": f"Launched Chrome with CDP port {CDP_PORT}.", "status": "CDP_READY"}
            time.sleep(0.5)
    except Exception as e:
        _log_cdp(f"Controlled browser recovery failed: {e}")
        return {"success": False, "message": f"Failed to launch CDP Chrome: {e}", "status": "BROWSER_START_FAILED"}

    _log_cdp("Endpoint unavailable after 6 seconds")
    return {"success": False, "message": "CDP port 9222 did not become active.", "status": "CDP_UNAVAILABLE"}


def check_cdp_health() -> Dict[str, Any]:
    """
    Performs comprehensive CDP & WhatsApp health check.
    Returns: CDP_READY | CDP_UNAVAILABLE | BROWSER_START_FAILED | WHATSAPP_NOT_OPEN | WHATSAPP_LOGIN_REQUIRED | WHATSAPP_READY
    """
    _log_cdp("Performing CDP & session health check...")
    if not is_cdp_active():
        start_res = ensure_cdp_chrome()
        if not start_res.get("success"):
            return {
                "ready": False,
                "status": start_res.get("status", "CDP_UNAVAILABLE"),
                "message": start_res.get("message", "CDP port 9222 unavailable.")
            }

    try:
        with urllib.request.urlopen(f"{CDP_URL}/json/list", timeout=2.0) as req:
            pages_info = json.loads(req.read().decode("utf-8"))
        
        wa_tabs = [p for p in pages_info if "web.whatsapp.com" in p.get("url", "").lower()]
        if wa_tabs:
            _log_cdp("WhatsApp tab found in CDP session")
            return {
                "ready": True,
                "status": "WHATSAPP_READY",
                "tab_count": len(pages_info),
                "whatsapp_tab": wa_tabs[0],
                "message": "CDP endpoint active and WhatsApp Web tab attached."
            }
        else:
            _log_cdp("CDP endpoint active; WhatsApp tab not currently open")
            return {
                "ready": True,
                "status": "WHATSAPP_NOT_OPEN",
                "tab_count": len(pages_info),
                "message": "CDP endpoint active; WhatsApp Web tab can be opened."
            }
    except Exception as e:
        _log_cdp(f"CDP health check exception: {e}")
        if is_cdp_active():
            return {
                "ready": True,
                "status": "WHATSAPP_READY",
                "message": "CDP endpoint active."
            }
        return {
            "ready": False,
            "status": "CDP_UNAVAILABLE",
            "message": f"CDP health check failed: {e}"
        }


def _wake_cdp_page_targets():
    """Wake up sleeping background page targets so Playwright connect_over_cdp does not stall on discarded tabs."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/list", timeout=0.8) as resp:
            targets = json.loads(resp.read().decode())
        for t in targets:
            tid = t.get("id")
            if t.get("type") == "page" and tid:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/activate/{tid}", timeout=0.5):
                        pass
                except Exception:
                    pass
    except Exception:
        pass


class BrowserAutomationEngine:
    """Reusable Playwright CDP Browser Automation Engine."""

    def __init__(self):
        self._loop = None
        self._thread = None
        self._ready = threading.Event()
        self._start_lock = threading.Lock()
        self._startup_error = None
        self._playwright = None
        self._browser = None
        self._service_pages = {}

    def start(self):
        with self._start_lock:
            if not self._thread or not self._thread.is_alive():
                self._ready.clear()
                self._startup_error = None
                self._thread = threading.Thread(target=self._run_loop, daemon=True, name="BrowserAutomationThread")
                self._thread.start()
            if not self._ready.wait(timeout=15):
                raise RuntimeError('Browser automation initialize timeout hua.')
            if self._startup_error:
                raise RuntimeError('Browser automation initialize nahi hua.') from self._startup_error

    def _run_loop(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._init())
        except Exception as exc:
            self._startup_error = exc
            self._ready.set()
            self._loop.close()
            logger.error('Browser automation initialization failed: %s', type(exc).__name__)
            return
        self._ready.set()
        self._loop.run_forever()

    async def _init(self):
        self._playwright = await async_playwright().start()

    def run(self, coro, timeout: int = 45):
        try:
            thread = getattr(self, '_thread', None)
            if not self._loop or getattr(self, '_startup_error', None) or (thread and (not thread.is_alive() or not self._ready.is_set())):
                self.start()
            future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        except Exception:
            if inspect.iscoroutine(coro):
                coro.close()  # Nothing was submitted; don't leak an unawaited task.
            raise
        try:
            return future.result(timeout=timeout)
        except TimeoutError:
            future.cancel()  # A failed request must not navigate/send later.
            raise

    async def _get_cdp_browser(self, allow_launch=True):
        if self._browser and self._browser.is_connected():
            return self._browser
        if not self._playwright:
            self._playwright = await async_playwright().start()
        start_res = ensure_cdp_chrome() if allow_launch else {"success": is_cdp_active(), "message": "No existing controlled browser."}
        if not start_res.get("success"):
            raise RuntimeError(f"Chrome CDP port {CDP_PORT} is not available: {start_res.get('message')}")
        
        for attempt in range(1, 3):
            try:
                _wake_cdp_page_targets()
                browser = await self._playwright.chromium.connect_over_cdp(CDP_URL, timeout=7000)
                self._browser = browser
                _log_cdp("Browser attached")
                return browser
            except Exception as e:
                _log_cdp(f"Browser attach attempt {attempt} failed: {e}")
                if attempt < 2:
                    await asyncio.sleep(1.5)

        _log_cdp("Browser attach failed after 2 attempts")
        raise RuntimeError(f"Failed to connect to CDP endpoint on port {CDP_PORT} after 2 attempts.")

    async def get_or_open_page(self, url_pattern: str, target_url: str, allow_launch: bool = True) -> Page:
        browser = await self._get_cdp_browser(allow_launch=allow_launch)
        contexts = browser.contexts
        context = contexts[0] if contexts else await browser.new_context()

        def belongs_to_service(page):
            host = (urlparse(page.url).hostname or "").lower()
            domain = url_pattern.lower()
            return host == domain or host.endswith("." + domain)
        for p in context.pages:
            if belongs_to_service(p):
                _log_cdp("WhatsApp tab found")
                self._service_pages[url_pattern] = p
                await p.bring_to_front()
                return p

        previous = self._service_pages.get(url_pattern)
        if previous and not previous.is_closed():
            # Reuse the service's tab after a login/marketing redirect.
            await previous.goto(target_url, wait_until="domcontentloaded", timeout=30000)
            await previous.bring_to_front()
            return previous

        # Preserve the user's existing tabs when opening a new service.
        page = await context.new_page()
        await page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
        self._service_pages[url_pattern] = page
        await page.bring_to_front()
        return page

    async def list_existing_pages(self) -> List[Dict[str, Any]]:
        """Return metadata for pages in an already-connected CDP session."""
        browser = await self._get_cdp_browser(allow_launch=False)
        pages = []
        for context_index, context in enumerate(browser.contexts):
            for page_index, page in enumerate(context.pages):
                if page.is_closed():
                    continue
                pages.append({
                    "context": context_index,
                    "index": page_index,
                    "url": page.url,
                    "title": await page.title(),
                    "active": page is context.pages[-1],
                })
        return pages

    async def get_existing_page(self, index: int = 0) -> Page:
        """Get a page from the current CDP session without opening or navigating."""
        browser = await self._get_cdp_browser(allow_launch=False)
        pages = [page for context in browser.contexts for page in context.pages
                 if not page.is_closed()]
        if not pages:
            raise RuntimeError("No open pages are available in the Chrome CDP session.")
        if index < 0 or index >= len(pages):
            raise ValueError(f"Tab index {index} is out of range.")
        return pages[index]

    async def find_element(
        self,
        page: Page,
        selectors: List[str] = None,
        text: str = None,
        aria_label: str = None,
        placeholder: str = None,
        title: str = None,
        role: str = None,
        timeout: float = 5.0
    ) -> Optional[ElementHandle]:
        """Multi-strategy element locator adhering to requirement 2."""
        selectors = selectors or []

        if aria_label:
            selectors.insert(0, f'[aria-label*="{aria_label}"]')
        if placeholder:
            selectors.insert(0, f'[placeholder*="{placeholder}"]')
        if title:
            selectors.insert(0, f'[title*="{title}"]')
        if role:
            selectors.insert(0, f'[role="{role}"]')
        if text:
            selectors.insert(0, f'text="{text}"')
            selectors.insert(1, f':has-text("{text}")')

        for sel in selectors:
            try:
                el = await page.wait_for_selector(sel, timeout=timeout * 1000, state="visible")
                if el:
                    return el
            except Exception:
                continue

        return None

    async def click(self, page: Page, selector: str, timeout: float = 5.0) -> bool:
        try:
            await page.click(selector, timeout=timeout * 1000)
            return True
        except Exception:
            return False

    async def type_text(self, page: Page, selector: str, text: str, clear: bool = True, press_enter: bool = False) -> bool:
        try:
            if clear:
                await page.fill(selector, "")
            await page.type(selector, text, delay=50)
            if press_enter:
                await page.keyboard.press("Enter")
            return True
        except Exception:
            return False


    async def _check_service_auth_async(self, service: str) -> Dict[str, Any]:
        if not is_cdp_active():
            return {"status": "SERVICE_UNAVAILABLE", "authenticated": False, "message": "Chrome CDP port 9222 not active."}

        patterns = {
            "discord": ("discord.com", "https://discord.com/channels/@me"),
            "gmail": ("mail.google.com", "https://mail.google.com/"),
            "calendar": ("calendar.google.com", "https://calendar.google.com/"),
            "instagram": ("instagram.com", "https://www.instagram.com/"),
            "whatsapp": ("web.whatsapp.com", "https://web.whatsapp.com/"),
        }
        if service not in patterns:
            return {"status": "SERVICE_UNAVAILABLE", "authenticated": False, "message": "Unknown service."}

        pat, target = patterns[service]
        try:
            # Background awareness only examines existing tabs. It must never
            # launch apps, navigate, steal focus or create repeated login tabs.
            browser = await self._get_cdp_browser(allow_launch=False)
            candidates = []
            for context in browser.contexts:
                for existing in context.pages:
                    host = (urlparse(existing.url).hostname or "").lower()
                    if host == pat or host.endswith("." + pat):
                        candidates.append(existing)
            if not candidates:
                return {"status": "TAB_NOT_OPEN", "authenticated": False, "message": f"{service.capitalize()} is not open in the controlled browser."}
            page = candidates[0]
            url = page.url.lower()

            if service == "gmail":
                if "accounts.google.com" in url or "signin" in url:
                    return {"status": "AUTHENTICATION_REQUIRED", "authenticated": False, "message": "Gmail login required."}
                if "mail.google.com" in url:
                    # DOM check
                    inbox_el = await page.query_selector('div[role="main"], tr.zA, a[href*="#inbox"]')
                    if inbox_el:
                        # Extract unread count if visible
                        unread_count = 0
                        title = await page.title()
                        import re
                        m = re.search(r'\((\d+)\)', title)
                        if m:
                            unread_count = int(m.group(1))

                        return {
                            "status": "LIVE_VERIFIED",
                            "authenticated": True,
                            "unread_count": unread_count,
                            "emails": [],
                            "message": "Gmail authenticated session active."
                        }

            elif service == "calendar":
                if "accounts.google.com" in url or "signin" in url:
                    return {"status": "AUTHENTICATION_REQUIRED", "authenticated": False, "message": "Google Calendar login required."}
                if "calendar.google.com" in url:
                    cal_el = await page.query_selector('div[role="main"], div[data-calendar-id], div[data-eventid]')
                    if cal_el:
                        return {
                            "status": "LIVE_VERIFIED",
                            "authenticated": True,
                            "events": [],
                            "message": "Google Calendar authenticated session active."
                        }

            elif service == "instagram":
                if "/accounts/login" in urlparse(url).path or "/challenge" in urlparse(url).path:
                    return {"status": "AUTHENTICATION_REQUIRED", "authenticated": False, "message": "Instagram login required."}
                if "instagram.com" in url:
                    ig_el = await page.query_selector('svg[aria-label="Home"], svg[aria-label="Direct"], a[href*="/direct/"], section._a83y')
                    if ig_el:
                        return {
                            "status": "LIVE_VERIFIED",
                            "authenticated": True,
                            "activity": [],
                            "message": "Instagram authenticated session active."
                        }

            elif service == "whatsapp":
                if "web.whatsapp.com" in url:
                    qr_el = await page.query_selector('canvas[aria-label*="Scan"], div[data-ref], div._ak96')
                    if qr_el:
                        return {"status": "AUTHENTICATION_REQUIRED", "authenticated": False, "message": "WhatsApp Web QR code scan required."}
                    chat_el = await page.query_selector('#pane-side, div[contenteditable="true"], span[data-icon="chat"]')
                    if chat_el:
                        return {
                            "status": "LIVE_VERIFIED",
                            "authenticated": True,
                            "message": "WhatsApp Web active."
                        }

            elif service == "discord":
                if "/login" in url:
                    return {"status": "AUTHENTICATION_REQUIRED", "authenticated": False, "message": "Controlled Discord browser login required."}
                sidebar = await page.query_selector('[data-list-id="private-channels"], nav[aria-label="Servers sidebar"]')
                if sidebar:
                    return {"status": "LIVE_VERIFIED", "authenticated": True, "message": "Discord signed-in controls verified."}
            return {"status": "AUTHENTICATION_REQUIRED", "authenticated": False, "message": f"{service.capitalize()} authentication required in the controlled JARVIS browser."}
        except Exception as ex:
            return {"status": "SERVICE_UNAVAILABLE", "authenticated": False, "error": str(ex)}

    def check_service_auth_sync(self, service: str) -> Dict[str, Any]:
        if not is_cdp_active():
            return {"status": "SERVICE_UNAVAILABLE", "authenticated": False, "message": "Chrome CDP port 9222 not active."}
        try:
            return self.run(self._check_service_auth_async(service), timeout=10)
        except Exception as ex:
            return {"status": "SERVICE_UNAVAILABLE", "authenticated": False, "error": str(ex)}

    def stop(self, timeout: float = 2.0) -> None:
        loop = getattr(self, "_loop", None)
        thread = getattr(self, "_thread", None)
        if loop is not None and not loop.is_closed():
            try:
                if loop.is_running():
                    async def _shutdown():
                        try:
                            pw = getattr(self, "_playwright", None)
                            if pw is not None:
                                await pw.stop()
                                self._playwright = None
                        except Exception:
                            pass
                        loop.stop()
                    fut = asyncio.run_coroutine_threadsafe(_shutdown(), loop)
                    try:
                        fut.result(timeout=min(timeout, 1.5))
                    except Exception:
                        try:
                            loop.call_soon_threadsafe(loop.stop)
                        except Exception:
                            pass
            except Exception:
                pass
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)


# Global singleton instance
browser_automation_engine = BrowserAutomationEngine()
