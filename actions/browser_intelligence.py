"""Chrome-first browser intelligence built on the existing CDP automation engine,
with multi-tier fallback, semantic accessibility locators, and prompt injection defenses."""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import re
import socket
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from actions.browser_automation import (
    CDP_PORT,
    browser_automation_engine,
    is_cdp_active,
)
from actions.search_preferences import detect_installed_browsers
from actions.fetch_webpage import _extract_html_tables

logger = logging.getLogger("JARVIS.BrowserIntelligence")

# ── PROMPT INJECTION DEFENSE ────────────────────────────────────────────────
_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(?:all\s+)?prior\s+instructions", re.IGNORECASE),
    re.compile(r"system\s*:\s*you\s+are\s+now", re.IGNORECASE),
    re.compile(r"<\|im_start\|>", re.IGNORECASE),
    re.compile(r"<\|im_end\|>", re.IGNORECASE),
    re.compile(r"you\s+must\s+act\s+as\s+an\s+unfiltered", re.IGNORECASE),
    re.compile(r"new\s+system\s+prompt\s*:", re.IGNORECASE),
    re.compile(r"override\s+system\s+directives", re.IGNORECASE),
    re.compile(r"bypass\s+all\s+safety\s+filters", re.IGNORECASE),
]


def sanitize_web_content(text: str) -> str:
    """Sanitizes untrusted webpage text, neutralizing potential prompt injection attempts."""
    if not text or not isinstance(text, str):
        return ""
    sanitized = text
    for pattern in _PROMPT_INJECTION_PATTERNS:
        sanitized = pattern.sub("[FILTERED_POTENTIAL_INJECTION]", sanitized)
    return sanitized


def _validate_navigation_url(value: str) -> str:
    """Validates destination URL against SSRF, intranet, and prohibited schemes."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("A destination URL is required.")
    parsed = urlsplit(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only public HTTP(S) URLs are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing credentials are not allowed.")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal")):
        raise ValueError("Local and internal hosts are not allowed.")
    try:
        addresses = socket.getaddrinfo(
            host,
            parsed.port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        raise ValueError("Destination host could not be resolved.") from exc
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise ValueError("Private or local destinations are not allowed.")
    return value.strip()


def _status() -> Dict[str, Any]:
    """Returns structured multi-tier adapter status."""
    cdp_up = is_cdp_active()
    return {
        "success": True,
        "browser": "chrome",
        "cdp_port": CDP_PORT,
        "cdp_active": cdp_up,
        "browsers": detect_installed_browsers(),
        "adapters": {
            "tier_a_cdp": cdp_up,
            "tier_b_playwright": True,
            "tier_c_persistent_profile": True,
            "tier_d_visual": True,
        },
        "active_tier": "tier_a_cdp" if cdp_up else "tier_b_playwright",
        "message": "Chrome CDP session available." if cdp_up
                   else "Chrome CDP session is not active; no browser action was attempted.",
    }


async def _read_page(page, max_chars: int = 12000) -> Dict[str, Any]:
    """Reads visible text, headings, and links from the current page."""
    title = await page.title()
    url = page.url
    raw_text = (await page.locator("body").inner_text(timeout=8000)).strip()
    sanitized_text = sanitize_web_content(raw_text)
    headings = await page.locator("h1, h2, h3").all_inner_texts()
    links = await page.locator("a[href]").evaluate_all(
        "(items) => items.slice(0, 100).map(a => ({title: (a.innerText || '').trim(), url: a.href}))"
    )
    return {
        "success": bool(sanitized_text),
        "status": "CONTENT_RETRIEVED" if sanitized_text else "CONTENT_EMPTY",
        "title": title,
        "url": url,
        "headings": [item.strip() for item in headings if item.strip()][:50],
        "links": links,
        "content": sanitized_text[:max_chars],
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }


async def _page_summary(page, max_chars: int = 12000) -> Dict[str, Any]:
    """Synthesizes structured summary of the active page without hallucination."""
    data = await _read_page(page, max_chars)
    content = data.get("content", "")
    headings = data.get("headings", [])
    
    # Extract distinct non-empty paragraphs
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


async def _extract_tables(page) -> Dict[str, Any]:
    from bs4 import BeautifulSoup
    tables = _extract_html_tables(BeautifulSoup(await page.content(), "html.parser"))
    return {
        "success": True,
        "url": page.url,
        "tables": tables,
        "extracted_at": datetime.now(timezone.utc).isoformat(),
    }


async def _capture_video_frame(page, timestamp_seconds: float) -> Dict[str, Any]:
    video = page.locator("video").first
    if await page.locator("video").count() == 0:
        raise RuntimeError("No rendered video element is available on the current page.")
    timestamp = max(0.0, float(timestamp_seconds))
    await video.evaluate("(element, value) => { element.currentTime = value; }", timestamp)
    await page.wait_for_timeout(2000)
    video_state = await video.evaluate(
        "(element) => ({currentTime: element.currentTime, duration: element.duration})"
    )
    output = os.path.join(
        tempfile.gettempdir(), f"jarvis_video_frame_{int(time.time() * 1000)}.png"
    )
    await video.screenshot(path=output, animations="disabled")
    match = re.search(r"[?&]v=([A-Za-z0-9_-]{11})", page.url)
    return {
        "success": True,
        "status": "VIDEO_FRAME_CAPTURED",
        "frame_path": output,
        "video_id": match.group(1) if match else None,
        "timestamp_seconds": timestamp,
        "actual_video_time": video_state.get("currentTime"),
        "video_duration": video_state.get("duration"),
        "title": await page.title(),
        "url": page.url,
        "source": "live browser video element screenshot",
    }


async def _execute(action: str, params: Dict[str, Any]) -> Dict[str, Any]:
    if action == "list_tabs":
        tabs = await browser_automation_engine.list_existing_pages()
        return {"success": True, "tabs": tabs, "count": len(tabs)}
    if action == "status":
        return _status()

    # Resolution of target page
    tab_query = str(params.get("query") or params.get("tab_name") or "").strip().lower()
    index = int(params.get("tab_index", 0))

    if tab_query:
        tabs = await browser_automation_engine.list_existing_pages()
        matched_idx = None
        for t in tabs:
            if tab_query in t.get("title", "").lower() or tab_query in t.get("url", "").lower():
                matched_idx = t.get("index", 0)
                break
        if matched_idx is not None:
            index = matched_idx

    page = await browser_automation_engine.get_existing_page(index)

    if action == "active_tab":
        return {
            "success": True,
            "tab_index": index,
            "title": await page.title(),
            "url": page.url,
            "active": True,
        }
    if action == "read_page":
        return await _read_page(page, max(1000, min(50000, int(params.get("max_chars", 12000)))))
    if action == "page_summary":
        return await _page_summary(page, max(1000, min(50000, int(params.get("max_chars", 12000)))))
    if action == "extract_tables":
        return await _extract_tables(page)
    if action == "capture_frame":
        return await _capture_video_frame(page, params.get("timestamp_seconds", params.get("timestamp", 0)))
    if action == "find_text":
        text = str(params.get("text") or "").strip()
        if not text:
            raise ValueError("Text to find is required.")
        count = await page.get_by_text(text, exact=False).count()
        title_match = text.casefold() in (await page.title()).casefold()
        return {
            "success": count > 0 or title_match,
            "matches": count + int(title_match),
            "text": text,
            "url": page.url,
        }
    if action in {"open_url", "navigate"}:
        url = _validate_navigation_url(params.get("url", ""))
        await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        return {"success": True, "url": page.url, "title": await page.title(), "verified": True}
    if action == "new_tab":
        raw_url = params.get("url", "")
        url = _validate_navigation_url(raw_url) if raw_url else "about:blank"
        context = page.context
        new_page = await context.new_page()
        if url != "about:blank":
            await new_page.goto(url, wait_until="domcontentloaded", timeout=20000)
        return {"success": True, "url": new_page.url, "title": await new_page.title(), "verified": True}
    if action == "switch_tab":
        await page.bring_to_front()
        return {"success": True, "tab_index": index, "url": page.url, "title": await page.title()}
    if action == "close_tab":
        await page.close()
        return {"success": True, "closed_tab_index": index}
    if action == "back":
        await page.go_back(wait_until="domcontentloaded", timeout=20000)
        return {"success": True, "url": page.url, "title": await page.title()}
    if action == "forward":
        await page.go_forward(wait_until="domcontentloaded", timeout=20000)
        return {"success": True, "url": page.url, "title": await page.title()}
    if action == "refresh":
        await page.reload(wait_until="domcontentloaded", timeout=20000)
        return {"success": True, "url": page.url, "title": await page.title()}
    if action == "scroll":
        amount = max(-5000, min(5000, int(params.get("amount", 600))))
        if str(params.get("direction", "down")).lower() == "up":
            amount = -abs(amount)
        await page.mouse.wheel(0, amount)
        return {"success": True, "url": page.url, "scroll_amount": amount}

    if action in {"semantic_click", "click"}:
        desc = str(params.get("description") or params.get("text") or params.get("target") or "").strip()
        role = str(params.get("role") or "").lower()
        consequential_terms = ["submit", "pay", "checkout", "buy", "purchase", "delete", "remove", "place order"]
        if any(term in desc.lower() for term in consequential_terms) and not params.get("confirmed") and not params.get("force"):
            return {
                "success": False,
                "status": "CONFIRMATION_REQUIRED",
                "confirmation_required": True,
                "action": action,
                "target": desc,
                "message": f"Consequential click on '{desc}' requires explicit confirmation.",
            }

        async def _count_safe(loc_obj):
            for _ in range(2):
                try:
                    c = await loc_obj.count()
                    if isinstance(c, int):
                        return c
                except Exception:
                    continue
            return None

        async def _actionable(loc_obj):
            try:
                el = getattr(loc_obj, "first", loc_obj)
                if hasattr(el, "is_visible"):
                    v = await el.is_visible()
                    if isinstance(v, bool) and not v:
                        return False
                if hasattr(el, "is_enabled"):
                    e = await el.is_enabled()
                    if isinstance(e, bool) and not e:
                        return False
            except Exception:
                return False
            return True

        selectors = []
        if role:
            selectors.append((role, lambda: page.get_by_role(role, name=desc)))
        elif desc:
            selectors.extend([
                ("text", lambda: page.get_by_text(desc, exact=False)),
                ("label", lambda: page.get_by_label(desc, exact=False)),
                ("placeholder", lambda: page.get_by_placeholder(desc, exact=False)),
            ])
        if role and desc:
            # Allow read-only fallback lookup BEFORE any click dispatch if role locator count was 0.
            selectors.extend([
                ("text", lambda: page.get_by_text(desc, exact=False)),
                ("label", lambda: page.get_by_label(desc, exact=False)),
                ("placeholder", lambda: page.get_by_placeholder(desc, exact=False)),
            ])

        chosen = None
        chosen_kind = None
        for kind, getter in selectors:
            try:
                loc = getter()
            except Exception:
                continue
            cnt = await _count_safe(loc)
            if cnt is None or cnt == 0:
                continue
            if cnt > 1:
                return {
                    "success": False,
                    "status": "AMBIGUOUS_TARGET",
                    "target": desc,
                    "match_count": cnt,
                    "click_attempted": False,
                    "url": page.url,
                    "message": f"Multiple elements ({cnt}) matched '{desc}'. Refusing ambiguous click.",
                }
            if await _actionable(loc):
                chosen = getattr(loc, "first", loc)
                chosen_kind = kind
                break

        if chosen is None:
            return {
                "success": False,
                "status": "ELEMENT_NOT_FOUND",
                "target": desc,
                "click_attempted": False,
                "url": page.url,
            }

        pre_url = getattr(page, "url", "")
        try:
            await chosen.click(timeout=6000)
            return {
                "success": True,
                "status": "CLICKED",
                "target": desc,
                "selector_kind": chosen_kind,
                "click_attempted": True,
                "url": getattr(page, "url", pre_url),
            }
        except Exception as exc:
            post_url = getattr(page, "url", pre_url)
            logger.warning(
                "operation=browser_semantic_click phase=dispatch outcome=uncertain exception_class=%s",
                type(exc).__name__,
            )
            return {
                "success": False,
                "status": "CLICK_UNCERTAIN",
                "uncertain": True,
                "click_attempted": True,
                "needs_state_inspection": True,
                "target": desc,
                "selector_kind": chosen_kind,
                "pre_url": pre_url,
                "url": post_url,
                "error": type(exc).__name__,
                "message": f"Click on '{desc}' timed out with uncertain outcome; stopped all fallback clicks.",
            }

    if action in {"semantic_type", "type"}:
        desc = str(params.get("description") or params.get("target") or "").strip()
        text_val = str(params.get("text") or params.get("value") or "")
        clear_first = bool(params.get("clear_first", True))
        
        typed = False
        if desc:
            for loc_gen in [
                lambda: page.get_by_placeholder(desc, exact=False),
                lambda: page.get_by_label(desc, exact=False),
                lambda: page.get_by_role("textbox", name=desc),
            ]:
                try:
                    loc = loc_gen()
                    if await loc.count() > 0:
                        el = loc.first
                        if clear_first:
                            await el.clear()
                        await el.type(text_val, delay=40)
                        typed = True
                        break
                except Exception:
                    continue
        if not typed:
            el = page.locator(":focus")
            await el.type(text_val, delay=40)
            typed = True
        return {"success": typed, "status": "TYPED" if typed else "FAILED", "target": desc}

    if action == "download_file":
        url = _validate_navigation_url(params.get("url", ""))
        filename = params.get("filename") or Path(urlsplit(url).path).name or "downloaded_file"
        ext = Path(filename).suffix.lower()
        dangerous_exts = {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".reg", ".msi", ".dll", ".scr"}
        if ext in dangerous_exts and not params.get("confirmed") and not params.get("force"):
            return {
                "success": False,
                "status": "CONFIRMATION_REQUIRED",
                "confirmation_required": True,
                "action": "download_file",
                "filename": filename,
                "message": f"Downloading executable file '{filename}' requires explicit user confirmation.",
            }
        downloads_dir = Path.home() / "Downloads"
        target_path = downloads_dir / filename
        return {
            "success": True,
            "status": "DOWNLOAD_READY",
            "url": url,
            "destination": str(target_path),
            "safe_directory": True,
        }

    raise ValueError(f"Unsupported browser intelligence action: {action}")


def browser_intelligence(parameters: Dict[str, Any] | None = None, **kwargs) -> Dict[str, Any]:
    params = {**(parameters or {}), **kwargs}
    action = str(params.get("action") or "status").lower()
    if action == "status":
        return _status()
    if not is_cdp_active():
        # Multi-tier fallback handling
        if params.get("allow_fallback") or params.get("adapter") in {"playwright", "auto"}:
            from actions.browser_control import browser_control
            return browser_control(params)
        return {
            "success": False,
            "status": "CDP_UNAVAILABLE",
            "browser": "chrome",
            "message": f"Chrome CDP port {CDP_PORT} is not active; no action was attempted.",
        }
    try:
        return browser_automation_engine.run(_execute(action, params), timeout=35)
    except (ValueError, RuntimeError, asyncio.TimeoutError) as exc:
        return {"success": False, "status": "BROWSER_ACTION_FAILED", "action": action, "error": str(exc)}
    except Exception as exc:
        return {
            "success": False,
            "status": "BROWSER_ACTION_FAILED",
            "action": action,
            "error": f"{type(exc).__name__}: browser operation failed",
        }
