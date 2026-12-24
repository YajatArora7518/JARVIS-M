import asyncio
import concurrent.futures
import inspect
import logging
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from playwright.async_api import TimeoutError as PlaywrightTimeout, async_playwright

logger = logging.getLogger("JARVIS.BrowserControl")


async def _is_actionable_locator(loc: Any) -> bool:
    try:
        el = getattr(loc, "first", loc)
        if hasattr(el, "is_visible"):
            vis = await el.is_visible()
            if isinstance(vis, bool) and not vis:
                return False
        if hasattr(el, "is_enabled"):
            en = await el.is_enabled()
            if isinstance(en, bool) and not en:
                return False
    except Exception as exc:
        logger.debug("operation=browser_lookup phase=actionable_check outcome=error exception_class=%s", type(exc).__name__)
        return False
    return True


async def _safe_locator_count(loc: Any) -> Optional[int]:
    for _ in range(2):
        try:
            cnt = await loc.count()
            if isinstance(cnt, int):
                return cnt
        except Exception as exc:
            logger.debug("operation=browser_lookup phase=count outcome=retry exception_class=%s", type(exc).__name__)
    return None


def _get_default_browser_id() -> str:
    """Returns raw default browser identifier string for current OS."""
    system = platform.system()
    try:
        if system == "Windows":
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice",
            )
            prog_id = winreg.QueryValueEx(key, "ProgId")[0].lower()
            winreg.CloseKey(key)
            return prog_id

        elif system == "Darwin":
            result = subprocess.run(
                [
                    "defaults",
                    "read",
                    "com.apple.LaunchServices/com.apple.launchservices.secure",
                    "LSHandlers",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return result.stdout.lower()

        elif system == "Linux":
            result = subprocess.run(
                ["xdg-settings", "get", "default-web-browser"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return result.stdout.lower()

    except Exception:
        pass

    return ""


_BROWSER_BINARIES = {
    "Windows": {
        "opera": ["opera.exe"],
        "brave": ["brave.exe"],
        "vivaldi": ["vivaldi.exe"],
        "chrome": ["chrome.exe"],
        "firefox": ["firefox.exe"],
    },
    "Darwin": {
        "opera": ["opera"],
        "brave": ["brave browser", "brave"],
        "vivaldi": ["vivaldi"],
        "chrome": ["google chrome", "google-chrome"],
        "firefox": ["firefox"],
    },
    "Linux": {
        "opera": ["opera", "opera-stable"],
        "brave": ["brave-browser", "brave"],
        "vivaldi": ["vivaldi-stable", "vivaldi"],
        "chrome": ["google-chrome", "google-chrome-stable", "chromium-browser", "chromium"],
        "firefox": ["firefox"],
    },
}


def _get_opera_executable() -> str | None:
    if platform.system() != "Windows":
        return None
    try:
        import winreg

        candidate_keys = [
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\opera.exe",
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\launcher.exe",
            r"SOFTWARE\Clients\StartMenuInternet\OperaStable\shell\open\command",
            r"SOFTWARE\Clients\StartMenuInternet\OperaGXStable\shell\open\command",
        ]
        for key_path in candidate_keys:
            for hive in [winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER]:
                try:
                    key = winreg.OpenKey(hive, key_path)
                    val = winreg.QueryValue(key, None)
                    winreg.CloseKey(key)
                    exe = val.strip().strip('"').split('"')[0].split(" --")[0].strip()
                    if exe and Path(exe).exists():
                        return exe
                except Exception:
                    continue
    except Exception:
        pass
    return None


def _find_browser_executable(prog_id: str) -> tuple:
    system = platform.system()
    os_bins = _BROWSER_BINARIES.get(system, {})

    if any(x in prog_id for x in ["firefox", "mozilla"]):
        return "firefox", None, None, False

    if "safari" in prog_id:
        return "webkit", None, None, False

    if "edge" in prog_id:
        return "chromium", None, "msedge", False

    if "opera" in prog_id:
        exe = _get_opera_executable()
        if exe:
            return "chromium", exe, None, True
        for binary in os_bins.get("opera", []):
            path = shutil.which(binary)
            if path:
                return "chromium", path, None, True

    browser_patterns = {
        "brave": ["brave"],
        "vivaldi": ["vivaldi"],
        "chrome": ["chrome"],
    }
    for browser_name, patterns in browser_patterns.items():
        if not any(p in prog_id for p in patterns):
            continue
        binaries = os_bins.get(browser_name, [])
        for binary in binaries:
            path = shutil.which(binary)
            if path:
                return "chromium", path, None, False

    if "chrome" in prog_id or not prog_id:
        return "chromium", None, "chrome", False

    return "chromium", None, None, False


class _BrowserThread:
    """Dedicated background Playwright thread for isolated, reliable browser operations."""

    def __init__(self):
        self._loop = None
        self._thread = None
        self._ready = threading.Event()
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._engine_name = "chromium"
        self._exe_path = None
        self._channel = None
        self._is_opera = False

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._ready.clear()
        self._thread = threading.Thread(
            target=self._run_loop, daemon=True, name="BrowserThread"
        )
        self._thread.start()
        self._ready.wait(timeout=15)

    def _run_loop(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._init())
        self._ready.set()
        self._loop.run_forever()

    async def _init(self):
        self._playwright = await async_playwright().start()

    def run(self, coro, timeout: int = 30):
        try:
            if not self._loop or not self._ready.is_set() or self._loop.is_closed():
                raise RuntimeError("BrowserThread not started.")
            future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        except Exception:
            if inspect.iscoroutine(coro):
                coro.close()
            raise
        try:
            return future.result(timeout=timeout)
        except concurrent.futures.TimeoutError:
            future.cancel()
            raise

    # ── Tarayıcı ve sayfa yönetimi ───────────────────────────────────────────

    async def _launch_browser_if_needed(self):
        if self._browser and self._browser.is_connected():
            return

        prog_id = _get_default_browser_id()
        self._engine_name, self._exe_path, self._channel, self._is_opera = _find_browser_executable(
            prog_id
        )
        engine = getattr(self._playwright, self._engine_name)

        chromium_args = ["--start-maximized"]
        if self._is_opera:
            chromium_args += ["--disable-features=OperaPrivacyMode", "--no-private"]

        launch_kwargs = {"headless": False}
        if self._engine_name == "chromium":
            launch_kwargs["args"] = chromium_args
        if self._exe_path:
            launch_kwargs["executable_path"] = self._exe_path
        elif self._channel:
            launch_kwargs["channel"] = self._channel

        try:
            self._browser = await engine.launch(**launch_kwargs)
        except Exception:
            # Fallback to standard headless=False Chromium
            self._browser = await self._playwright.chromium.launch(
                headless=False, args=["--start-maximized"]
            )

    async def _get_page(self):
        """Returns the active page, recovering gracefully from disconnected sessions."""
        await self._launch_browser_if_needed()

        if self._context is None:
            self._context = await self._browser.new_context(
                viewport=None,
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
            )

        if self._page is None or self._page.is_closed():
            open_pages = [p for p in self._context.pages if not p.is_closed()]
            if open_pages:
                self._page = open_pages[-1]
            else:
                self._page = await self._context.new_page()

        return self._page

    # ── Eylemler ─────────────────────────────────────────────────────────────

    async def _go_to(self, url: str) -> str:
        if not url.startswith("http"):
            url = "https://" + url
        from actions.browser_intelligence import _validate_navigation_url
        valid_url = _validate_navigation_url(url)
        page = await self._get_page()
        try:
            await page.goto(valid_url, wait_until="domcontentloaded", timeout=20000)
            return f"Opened: {page.url}"
        except PlaywrightTimeout:
            return f"Timeout loading: {url}"
        except Exception as e:
            return f"Navigation error: {e}"

    async def _search(self, query: str, engine: str = "google") -> str:
        from actions.search_preferences import build_search_url, get_search_preferences
        if get_search_preferences()["global"].get("chrome_google_only"):
            from actions.browser_search import search_in_browser
            results = await asyncio.to_thread(search_in_browser, query, 3, "chrome", "google")
            return "\n".join(f"{row['title']} — {row['url']}" for row in results) or "Google results unavailable in Chrome."
        if engine.lower() not in {"google", "bing", "duckduckgo"}:
            engine = "google"
        url = build_search_url(query, browser="chrome", explicit_engine=engine.lower())
        return await self._go_to(url)

    async def _list_tabs(self) -> List[Dict[str, Any]]:
        await self._launch_browser_if_needed()
        if not self._context:
            return []
        pages = []
        for idx, p in enumerate(self._context.pages):
            if p.is_closed():
                continue
            pages.append({
                "context": 0,
                "index": idx,
                "url": p.url,
                "title": await p.title(),
                "active": (p == self._page),
            })
        return pages

    async def _new_tab(self, url: str = "") -> Dict[str, Any]:
        await self._launch_browser_if_needed()
        if not self._context:
            await self._get_page()
        new_page = await self._context.new_page()
        self._page = new_page
        if url:
            from actions.browser_intelligence import _validate_navigation_url
            valid_url = _validate_navigation_url(url)
            await new_page.goto(valid_url, wait_until="domcontentloaded", timeout=20000)
        return {
            "success": True,
            "title": await new_page.title(),
            "url": new_page.url,
            "index": len(self._context.pages) - 1,
            "verified": True,
        }

    async def _switch_tab(self, index: int | None = None, query: str = "") -> Dict[str, Any]:
        await self._launch_browser_if_needed()
        if not self._context or not self._context.pages:
            return {"success": False, "message": "No open tabs available."}

        pages = [p for p in self._context.pages if not p.is_closed()]
        if not pages:
            return {"success": False, "message": "No active pages."}

        target_page = None
        target_idx = 0
        if query:
            q_lower = query.strip().lower()
            for idx, p in enumerate(pages):
                title = (await p.title()).lower()
                if q_lower in title or q_lower in p.url.lower():
                    target_page = p
                    target_idx = idx
                    break
        if not target_page:
            if index is not None and 0 <= index < len(pages):
                target_page = pages[index]
                target_idx = index
            else:
                target_page = pages[0]
                target_idx = 0

        await target_page.bring_to_front()
        self._page = target_page
        return {
            "success": True,
            "tab_index": target_idx,
            "title": await target_page.title(),
            "url": target_page.url,
        }

    async def _close_tab(self, index: int | None = None) -> Dict[str, Any]:
        await self._launch_browser_if_needed()
        if not self._context or not self._context.pages:
            return {"success": False, "message": "No open tabs to close."}
        pages = [p for p in self._context.pages if not p.is_closed()]
        if not pages:
            return {"success": False, "message": "No open tabs."}
        target = (
            pages[index]
            if (index is not None and 0 <= index < len(pages))
            else self._page or pages[-1]
        )
        await target.close()
        remaining = [p for p in self._context.pages if not p.is_closed()]
        self._page = remaining[-1] if remaining else None
        return {
            "success": True,
            "closed_tab_index": index if index is not None else -1,
            "remaining_tabs": len(remaining),
        }

    async def _active_tab(self) -> Dict[str, Any]:
        page = await self._get_page()
        return {
            "success": True,
            "title": await page.title(),
            "url": page.url,
            "active": True,
        }

    async def _read_page(self, max_chars: int = 12000) -> Dict[str, Any]:
        from actions.browser_intelligence import sanitize_web_content

        page = await self._get_page()
        title = await page.title()
        url = page.url
        try:
            raw_text = (await page.locator("body").inner_text(timeout=8000)).strip()
        except Exception:
            raw_text = ""
        sanitized = sanitize_web_content(raw_text)
        headings = await page.locator("h1, h2, h3").all_inner_texts()
        links = await page.locator("a[href]").evaluate_all(
            "(items) => items.slice(0, 100).map(a => ({title: (a.innerText || '').trim(), url: a.href}))"
        )
        return {
            "success": bool(sanitized),
            "status": "CONTENT_RETRIEVED" if sanitized else "CONTENT_EMPTY",
            "title": title,
            "url": url,
            "headings": [item.strip() for item in headings if item.strip()][:50],
            "links": links,
            "content": sanitized[:max_chars],
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        }

    async def _page_summary(self, max_chars: int = 12000) -> Dict[str, Any]:
        data = await self._read_page(max_chars)
        content = data.get("content", "")
        headings = data.get("headings", [])
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", content) if len(p.strip()) > 30]
        takeaways = paragraphs[:5] if paragraphs else [content[:300]]
        summary_text = f"Page: {data.get('title')}\nURL: {data.get('url')}\n\nKey Takeaways:\n"
        for i, pt in enumerate(takeaways, 1):
            summary_text += f"{i}. {pt[:200]}\n"
        return {
            "success": bool(content),
            "status": "SUMMARY_GENERATED" if content else "CONTENT_EMPTY",
            "title": data.get("title", ""),
            "url": data.get("url", ""),
            "headings": headings[:15],
            "summary": summary_text.strip(),
            "key_takeaways": takeaways,
            "retrieved_at": data.get("retrieved_at"),
        }

    async def _extract_tables(self) -> Dict[str, Any]:
        page = await self._get_page()
        from bs4 import BeautifulSoup
        from actions.fetch_webpage import _extract_html_tables

        tables = _extract_html_tables(BeautifulSoup(await page.content(), "html.parser"))
        return {
            "success": True,
            "url": page.url,
            "tables": tables,
            "extracted_at": datetime.now(timezone.utc).isoformat(),
        }

    async def _find_text(self, text: str) -> Dict[str, Any]:
        if not text:
            raise ValueError("Text to find is required.")
        page = await self._get_page()
        count = await page.get_by_text(text, exact=False).count()
        title_match = text.casefold() in (await page.title()).casefold()
        return {
            "success": count > 0 or title_match,
            "matches": count + int(title_match),
            "text": text,
            "url": page.url,
        }

    async def _back(self) -> Dict[str, Any]:
        page = await self._get_page()
        await page.go_back(wait_until="domcontentloaded", timeout=20000)
        return {"success": True, "url": page.url, "title": await page.title()}

    async def _forward(self) -> Dict[str, Any]:
        page = await self._get_page()
        await page.go_forward(wait_until="domcontentloaded", timeout=20000)
        return {"success": True, "url": page.url, "title": await page.title()}

    async def _refresh(self) -> Dict[str, Any]:
        page = await self._get_page()
        await page.reload(wait_until="domcontentloaded", timeout=20000)
        return {"success": True, "url": page.url, "title": await page.title()}

    async def _click(self, selector=None, text=None) -> str:
        page = await self._get_page()
        try:
            if text:
                loc = page.get_by_text(text, exact=False)
                cnt = await _safe_locator_count(loc)
                if not cnt:
                    return f"Could not find: '{text}'"
                if cnt > 1:
                    return f"Ambiguous target (AMBIGUOUS_TARGET): {cnt} elements matched '{text}'."
                await loc.first.click(timeout=8000)
                return f"Clicked: '{text}'"
            elif selector:
                loc = page.locator(selector)
                cnt = await _safe_locator_count(loc)
                if not cnt:
                    return f"Could not find: '{selector}'"
                if cnt > 1:
                    return f"Ambiguous target (AMBIGUOUS_TARGET): {cnt} elements matched '{selector}'."
                await loc.first.click(timeout=8000)
                return f"Clicked: {selector}"
            return "No selector or text provided."
        except PlaywrightTimeout:
            return "Click uncertain (CLICK_UNCERTAIN): timed out; inspect page state before retry."
        except Exception as e:
            return f"Click uncertain (CLICK_UNCERTAIN): {type(e).__name__}"

    async def _type(self, selector=None, text: str = "", clear_first: bool = True) -> str:
        page = await self._get_page()
        try:
            element = page.locator(selector).first if selector else page.locator(":focus")
            if clear_first:
                await element.clear()
            await element.type(text, delay=50)
            return "Text typed."
        except Exception as e:
            return f"Type error: {e}"

    async def _scroll(self, direction: str = "down", amount: int = 500) -> str:
        page = await self._get_page()
        try:
            y = amount if direction == "down" else -amount
            await page.mouse.wheel(0, y)
            return f"Scrolled {direction}."
        except Exception as e:
            return f"Scroll error: {e}"

    async def _press(self, key: str) -> str:
        page = await self._get_page()
        try:
            await page.keyboard.press(key)
            return f"Pressed: {key}"
        except Exception as e:
            return f"Key error: {e}"

    async def _get_text(self) -> str:
        page = await self._get_page()
        try:
            text = await page.inner_text("body")
            return text[:4000] if len(text) > 4000 else text
        except Exception as e:
            return f"Could not get page text: {e}"

    async def _fill_form(self, fields: dict) -> str:
        page = await self._get_page()
        results = []
        for selector, value in fields.items():
            try:
                el = page.locator(selector).first
                await el.clear()
                await el.type(str(value), delay=40)
                results.append(f"✓ {selector}")
            except Exception as e:
                results.append(f"✗ {selector}: {e}")
        return "Form filled: " + ", ".join(results)

    async def _smart_click(self, description: str, role: str = "") -> str:
        page = await self._get_page()
        desc = str(description or "").strip()
        if not desc:
            return "Could not find: ''"

        uncertain_key = f"{getattr(page, 'url', '')}::{role}::{desc}"
        uncertain_map = getattr(self, "_uncertain_clicks", None)
        if isinstance(uncertain_map, dict) and uncertain_key in uncertain_map:
            return (
                f"Click uncertain (CLICK_UNCERTAIN): previous click on '{desc}' timed out; "
                "inspect page state before attempting another click."
            )

        desc_lower = desc.lower()
        candidates = []
        if role:
            candidates.append((role, lambda: page.get_by_role(role, name=desc)))
        else:
            role_hints = {
                "button": ["button", "buton", "btn", "submit"],
                "link": ["link", "bağlantı"],
                "searchbox": ["search", "arama"],
                "textbox": ["input", "field", "alan"],
            }
            for r, keywords in role_hints.items():
                if any(k in desc_lower for k in keywords):
                    candidates.append((r, lambda r=r: page.get_by_role(r, name=desc)))

        candidates.extend([
            ("text", lambda: page.get_by_text(desc, exact=False)),
            ("label", lambda: page.get_by_label(desc, exact=False)),
            ("placeholder", lambda: page.get_by_placeholder(desc, exact=False)),
        ])

        chosen_label: Optional[str] = None
        chosen_loc: Any = None
        for label, getter in candidates:
            try:
                loc = getter()
            except Exception:
                continue
            cnt = await _safe_locator_count(loc)
            if cnt is None or cnt == 0:
                continue
            if cnt > 1:
                return f"Ambiguous target (AMBIGUOUS_TARGET): {cnt} elements matched '{desc}' ({label})."
            if await _is_actionable_locator(loc):
                chosen_label = label
                chosen_loc = getattr(loc, "first", loc)
                break

        if chosen_loc is None:
            return f"Could not find: '{desc}'"

        try:
            await chosen_loc.click(timeout=5000)
            return f"Clicked ({chosen_label}): '{desc}'"
        except Exception as exc:
            logger.warning(
                "operation=browser_smart_click phase=dispatch outcome=uncertain exception_class=%s",
                type(exc).__name__,
            )
            try:
                if not hasattr(self, "_uncertain_clicks") or not isinstance(self._uncertain_clicks, dict):
                    self._uncertain_clicks = {}
                self._uncertain_clicks[uncertain_key] = time.time()
            except Exception:
                pass
            post_url = str(getattr(page, "url", "") or "")
            return (
                f"Click uncertain (CLICK_UNCERTAIN): timed out clicking '{desc}' ({chosen_label}) on {post_url}. "
                "Stopped fallback clicks; inspect page before retry."
            )

    async def _smart_type(self, description: str, text: str, clear_first: bool = True) -> str:
        page = await self._get_page()

        for method, locator in [
            ("placeholder", page.get_by_placeholder(description, exact=False)),
            ("label", page.get_by_label(description, exact=False)),
            ("role", page.get_by_role("textbox")),
        ]:
            try:
                el = locator.first
                if clear_first:
                    await el.clear()
                await el.type(text, delay=50)
                return f"Typed into ({method}): '{description}'"
            except Exception:
                continue

        return f"Could not find input: '{description}'"

    async def _close_browser(self) -> str:
        if self._browser:
            await self._browser.close()
            self._browser = None
            self._context = None
            self._page = None

        if self._playwright:
            await self._playwright.stop()
            self._playwright = None

        return "Browser closed."

    def stop(self, timeout: float = 2.0) -> None:
        loop = getattr(self, "_loop", None)
        thread = getattr(self, "_thread", None)
        if loop is not None and not loop.is_closed():
            try:
                if loop.is_running():
                    async def _shutdown():
                        try:
                            await self._close_browser()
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


# ── Singleton browser thread ─────────────────────────────────────────────────

_bt = _BrowserThread()
_bt_started = False
_bt_lock = threading.Lock()


def _ensure_started():
    global _bt_started
    with _bt_lock:
        if not _bt_started:
            _bt.start()
            _bt_started = True


# ── Public API ───────────────────────────────────────────────────────────────


def browser_control(
    parameters: dict | None = None,
    player=None,
    response=None,
    session_memory=None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Unified 4-Tier Browser Controller for J.A.R.V.I.S.
    Supports tab management, semantic navigation, readability extraction, and safe automation.

    Tiers:
      Tier A: Active Chrome Remote Debugging (port 9222) if running.
      Tier B: Official Playwright-controlled browser (automated, reliable, isolated).
      Tier C: Dedicated persistent automation profile (Configured Chrome).
      Tier D: Safe visual interaction fallback.
    """
    if parameters is None:
        parameters = {}
    if kwargs:
        parameters = {**parameters, **kwargs}

    action = (parameters or {}).get("action", "").lower().strip()
    if not action:
        if "url" in parameters:
            action = "go_to"
        elif "query" in parameters:
            action = "search"
        else:
            action = "status"

    def emit_telemetry(msg: str):
        if player and hasattr(player, "write_log"):
            player.write_log(f"[browser] {msg}")

    # Security Gate: Consequential Actions
    consequential_terms = ["submit", "pay", "checkout", "buy", "purchase", "delete", "remove", "place order"]
    target_desc = str(
        parameters.get("description") or parameters.get("text") or parameters.get("target") or ""
    ).lower()
    if action in {"click", "smart_click", "semantic_click"} and any(t in target_desc for t in consequential_terms):
        if not parameters.get("confirmed") and not parameters.get("force"):
            return {
                "success": False,
                "status": "CONFIRMATION_REQUIRED",
                "confirmation_required": True,
                "action": action,
                "target": target_desc,
                "message": f"Consequential click on '{target_desc}' requires explicit confirmation.",
            }

    # Security Gate: Safe Download
    if action == "download_file":
        url = parameters.get("url", "")
        filename = parameters.get("filename") or Path(urlsplit(url).path).name or "download"
        ext = Path(filename).suffix.lower()
        if ext in {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".reg", ".msi", ".dll"} and not parameters.get("confirmed") and not parameters.get("force"):
            return {
                "success": False,
                "status": "CONFIRMATION_REQUIRED",
                "confirmation_required": True,
                "action": "download_file",
                "filename": filename,
                "message": f"Downloading executable file '{filename}' requires explicit user confirmation.",
            }

    # Tier A: Chrome CDP integration if active
    from actions.browser_automation import is_cdp_active
    from actions.browser_intelligence import browser_intelligence

    if action == "status":
        res = browser_intelligence({"action": "status"})
        emit_telemetry("Status verified")
        return res

    cdp_actions = {
        "list_tabs", "read_page", "page_summary", "open_url", "navigate", "new_tab",
        "switch_tab", "close_tab", "active_tab", "back", "forward", "refresh",
        "find_text", "extract_tables", "capture_frame", "semantic_click", "semantic_type"
    }

    if is_cdp_active() and action in cdp_actions and parameters.get("adapter") != "playwright":
        emit_telemetry(f"Tier A CDP: Executing {action}")
        res = browser_intelligence(parameters)
        if (
            res.get("success")
            or res.get("uncertain")
            or res.get("click_attempted")
            or res.get("status") in (
                "CONFIRMATION_REQUIRED",
                "SECURITY_DENIED",
                "ACCESS_DENIED",
                "CLICK_UNCERTAIN",
                "AMBIGUOUS_TARGET",
                "TIMEOUT",
                "BROWSER_ACTION_FAILED",
                "RECONCILIATION_REQUIRED",
            )
        ):
            return res

    # Tier B: Official Playwright Browser Thread
    _ensure_started()
    emit_telemetry(f"Tier B Playwright: Executing {action}")

    try:
        if action == "list_tabs":
            tabs = _bt.run(_bt._list_tabs())
            emit_telemetry(f"Listed {len(tabs)} open tabs")
            return {"success": True, "tabs": tabs, "count": len(tabs), "action": "list_tabs"}

        elif action in {"read_page", "get_text"}:
            max_chars = int(parameters.get("max_chars", 12000))
            data = _bt.run(_bt._read_page(max_chars))
            emit_telemetry(f"Read page: {data.get('title')}")
            return data

        elif action == "page_summary":
            max_chars = int(parameters.get("max_chars", 12000))
            data = _bt.run(_bt._page_summary(max_chars))
            emit_telemetry(f"Generated summary: {data.get('title')}")
            return data

        elif action == "active_tab":
            return _bt.run(_bt._active_tab())

        elif action in {"new_tab"}:
            url = parameters.get("url", "")
            return _bt.run(_bt._new_tab(url))

        elif action == "switch_tab":
            idx = parameters.get("tab_index", parameters.get("index"))
            query = parameters.get("query", parameters.get("tab_name", ""))
            return _bt.run(_bt._switch_tab(index=int(idx) if idx is not None else None, query=str(query)))

        elif action == "close_tab":
            idx = parameters.get("tab_index", parameters.get("index"))
            return _bt.run(_bt._close_tab(index=int(idx) if idx is not None else None))

        elif action == "extract_tables":
            return _bt.run(_bt._extract_tables())

        elif action == "find_text":
            text = str(parameters.get("text") or "").strip()
            return _bt.run(_bt._find_text(text))

        elif action == "back":
            return _bt.run(_bt._back())

        elif action == "forward":
            return _bt.run(_bt._forward())

        elif action == "refresh":
            return _bt.run(_bt._refresh())

        elif action == "research_topic":
            query = parameters.get("query", parameters.get("topic", ""))
            emit_telemetry(f"Researching topic: {query}")
            from actions.web_search import web_search
            search_res = web_search(query)
            results = search_res.get("results", []) if isinstance(search_res, dict) else []
            sources = []
            findings = []
            for item in results[:3]:
                u = item.get("url")
                if not u:
                    continue
                try:
                    from actions.fetch_webpage import fetch_webpage
                    page_data = fetch_webpage(u, max_chars=5000)
                    if page_data.get("success") and page_data.get("content"):
                        snippet = page_data.get("content")[:300].replace("\n", " ").strip()
                        sources.append({
                            "title": page_data.get("title", item.get("title", "")),
                            "url": u,
                            "domain": page_data.get("domain", item.get("source", "")),
                            "snippet": snippet,
                        })
                        findings.append(f"- {page_data.get('title')}: {snippet[:180]}... (Source: {u})")
                except Exception:
                    continue

            summary = (
                f"Research findings for '{query}':\n" + "\n".join(findings)
                if findings
                else f"No verified sources found for '{query}'."
            )
            return {
                "success": bool(sources),
                "status": "RESEARCH_COMPLETED" if sources else "RESEARCH_NO_SOURCES",
                "query": query,
                "sources": sources,
                "summary": summary,
                "verified_source_count": len(sources),
                "action": "research_topic",
            }

        elif action in {"go_to", "open_url", "navigate"}:
            target_url = parameters.get("url", "")
            # If explicit Chrome profile requested
            if parameters.get("adapter") == "profile" or parameters.get("use_chrome_profile"):
                from actions.chrome_profile import open_url_in_configured_chrome, sanitize_web_url
                sanitized = sanitize_web_url(target_url)
                if not sanitized:
                    return {"success": False, "status": "INVALID_URL", "message": "Invalid or unsafe URL rejected."}
                c_res = open_url_in_configured_chrome(url=sanitized)
                return {
                    "success": c_res.get("success", False),
                    "message": c_res.get("message", ""),
                    "status": "PROFILE_OPENED" if c_res.get("success") else "PROFILE_FAILED",
                }
            msg = _bt.run(_bt._go_to(target_url))
            success = "error" not in msg.lower() and "timeout" not in msg.lower()
            return {"success": success, "message": msg, "action": action, "verified": success}

        elif action == "search":
            msg = _bt.run(_bt._search(parameters.get("query", ""), parameters.get("engine", "google")))
            success = "error" not in msg.lower()
            return {"success": success, "message": msg, "action": action}

        elif action in {"semantic_click", "smart_click"}:
            desc = parameters.get("description") or parameters.get("text") or parameters.get("target") or ""
            role = parameters.get("role", "")
            msg = _bt.run(_bt._smart_click(description=str(desc), role=str(role)))
            low = msg.lower()
            if "click_uncertain" in low or "uncertain" in low:
                return {"success": False, "status": "CLICK_UNCERTAIN", "uncertain": True, "click_attempted": True, "message": msg, "action": action}
            if "ambiguous_target" in low or "ambiguous" in low:
                return {"success": False, "status": "AMBIGUOUS_TARGET", "uncertain": False, "click_attempted": False, "message": msg, "action": action}
            success = "could not find" not in low and "error" not in low and "timeout" not in low
            return {"success": success, "status": "CLICKED" if success else "ELEMENT_NOT_FOUND", "message": msg, "action": action}

        elif action in {"semantic_type", "smart_type"}:
            desc = parameters.get("description") or parameters.get("target") or ""
            text_val = parameters.get("text", parameters.get("value", ""))
            clear = parameters.get("clear_first", True)
            msg = _bt.run(_bt._smart_type(description=str(desc), text=str(text_val), clear_first=clear))
            success = "could not find" not in msg.lower()
            return {"success": success, "message": msg, "action": action}

        elif action == "click":
            msg = _bt.run(_bt._click(selector=parameters.get("selector"), text=parameters.get("text")))
            success = "error" not in msg.lower() and "not found" not in msg.lower()
            return {"success": success, "message": msg, "action": action}

        elif action == "type":
            msg = _bt.run(_bt._type(
                selector=parameters.get("selector"),
                text=parameters.get("text", ""),
                clear_first=parameters.get("clear_first", True),
            ))
            return {"success": "error" not in msg.lower(), "message": msg, "action": action}

        elif action == "scroll":
            msg = _bt.run(_bt._scroll(
                direction=parameters.get("direction", "down"),
                amount=int(parameters.get("amount", 500)),
            ))
            return {"success": True, "message": msg, "action": action}

        elif action == "fill_form":
            msg = _bt.run(_bt._fill_form(parameters.get("fields", {})))
            return {"success": True, "message": msg, "action": action}

        elif action == "press":
            msg = _bt.run(_bt._press(parameters.get("key", "Enter")))
            return {"success": True, "message": msg, "action": action}

        elif action == "close":
            msg = _bt.run(_bt._close_browser())
            return {"success": True, "message": msg, "action": action}

        else:
            return {"success": False, "status": "UNKNOWN_ACTION", "action": action, "message": f"Unknown action: {action}"}

    except concurrent.futures.TimeoutError:
        emit_telemetry(f"Timeout during {action}")
        return {"success": False, "status": "TIMEOUT", "action": action, "message": "Browser action timed out."}
    except Exception as e:
        emit_telemetry(f"Error during {action}: {e}")
        return {"success": False, "status": "BROWSER_ERROR", "action": action, "error": str(e)}


def get_mcp_client():
    """Lazy accessor for pinned Microsoft Playwright MCP (@playwright/mcp@0.0.88)."""
    from config import get_runtime_config
    if not bool(get_runtime_config().get("playwright_mcp_enabled", True)):
        return None
    from actions.playwright_mcp_client import get_playwright_mcp_client
    return get_playwright_mcp_client()


def run_mcp_browser_action(tool_name: str, arguments: Optional[Dict[str, Any]] = None, *, timeout: float = 25.0) -> Dict[str, Any]:
    """Execute one allowlisted Playwright MCP tool lazily with isolated session & untrusted-data framing."""
    client = get_mcp_client()
    if client is None:
        return {
            "success": False,
            "error": "MCP_DISABLED",
            "message": "Playwright MCP is disabled in config/runtime.json.",
        }
    return client.call_tool(tool_name, arguments or {}, timeout=timeout)
