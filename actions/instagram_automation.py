# actions/instagram_automation.py
# Dedicated Instagram Web Automation Service for JARVIS (Configured Chrome Profile)
# Note: instagram_create_post is a non-registry helper (reachability tested cleanly without
# exposing it as a canonical 31-tool registry action).

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from actions.browser_automation import browser_automation_engine, is_cdp_active
from actions.chrome_profile import open_url_in_configured_chrome
from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root

logger = logging.getLogger("JARVIS.InstagramAutomation")
INSTAGRAM_URL = "https://www.instagram.com/"


def _attempts_ledger_path() -> Path:
    return profile_root() / "events" / "instagram_post_attempts.json"


def _compute_attempt_key(media_path: str, caption: str) -> str:
    norm_media = str(Path(media_path).resolve()) if media_path else ""
    try:
        st = Path(media_path).stat()
        sig = f"{norm_media}|{st.st_size}|{st.st_mtime_ns}|{caption}"
    except OSError:
        sig = f"{norm_media}|{caption}"
    return hashlib.sha256(sig.encode("utf-8", errors="replace")).hexdigest()[:24]


def _load_attempts() -> Dict[str, Any]:
    data = safe_read_json(_attempts_ledger_path(), default={"attempts": {}})
    if isinstance(data, dict) and isinstance(data.get("attempts"), dict):
        return data
    return {"attempts": {}}


def _save_attempt(attempt_key: str, record: Dict[str, Any]) -> None:
    ledger = _load_attempts()
    ledger.setdefault("attempts", {})[attempt_key] = record
    atomic_write_json(_attempts_ledger_path(), ledger, create_backup=False)


async def _collect_visible_post_snapshots(page: Any) -> List[Dict[str, str]]:
    """Collects visible post signatures (ignoring failures cleanly)."""
    try:
        raw = await page.evaluate(
            """() => {
                const nodes = Array.from(document.querySelectorAll('article, a[href*="/p/"], a[href*="/reel/"]'));
                return nodes.slice(0, 15).map((el, i) => ({
                    id: el.getAttribute('href') || el.getAttribute('data-post-id') || String(i),
                    caption: (el.innerText || el.getAttribute('aria-label') || '').slice(0, 200)
                }));
            }"""
        )
        if isinstance(raw, list):
            out: List[Dict[str, str]] = []
            for item in raw:
                if isinstance(item, dict):
                    out.append({
                        "id": str(item.get("id") or ""),
                        "caption": str(item.get("caption") or ""),
                    })
            return out
    except Exception as exc:
        logger.debug("operation=instagram_snapshot phase=evaluate outcome=error exception_class=%s", type(exc).__name__)
    return []


def _find_new_matching_post(
    current_posts: List[Dict[str, str]],
    baseline_posts: List[Dict[str, str]],
    caption: str,
) -> Optional[Dict[str, str]]:
    """Requires a NEW post not present in baseline_posts (rejects stale receipts)."""
    baseline_ids = {str(p.get("id") or "") for p in baseline_posts if p.get("id")}
    cap_clean = (caption or "").strip().casefold()
    for post in current_posts:
        pid = str(post.get("id") or "")
        pcap = str(post.get("caption") or "").strip().casefold()
        if pid and pid in baseline_ids:
            continue  # Stale receipt from before dispatch.
        if not pid and post in baseline_posts:
            continue
        if cap_clean:
            if cap_clean in pcap or pid not in baseline_ids:
                if pid or cap_clean in pcap:
                    return post
        elif pid and pid not in baseline_ids:
            return post
    return None


def instagram_open() -> Dict[str, Any]:
    """Opens or brings Instagram Web to front in configured Chrome profile."""
    return open_url_in_configured_chrome(INSTAGRAM_URL)


async def _reconcile_uncertain_attempt(page: Any, prior: Dict[str, Any], media_path: str, caption: str) -> Dict[str, Any]:
    baseline = list(prior.get("baseline_posts") or [])
    current = await _collect_visible_post_snapshots(page)
    matched = _find_new_matching_post(current, baseline, caption)
    if matched is not None:
        updated = dict(prior)
        updated["status"] = "PUBLISHED"
        updated["post_receipt"] = matched
        updated["reconciled_at"] = time.time()
        _save_attempt(prior["attempt_key"], updated)
        return {
            "success": True,
            "verified": True,
            "status": "PUBLISHED",
            "action": "instagram_post",
            "media_path": media_path,
            "caption": caption,
            "attempt_id": prior.get("attempt_id"),
            "post_receipt": matched,
            "reconciled": True,
            "duplicate_prevented": True,
            "message": f"Instagram post '{os.path.basename(media_path)}' was already published (verified via reconciliation).",
        }
    return {
        "success": False,
        "verified": False,
        "status": "PUBLISH_UNCERTAIN",
        "uncertain": True,
        "needs_reconciliation": True,
        "duplicate_prevented": True,
        "action": "instagram_post",
        "media_path": media_path,
        "caption": caption,
        "attempt_id": prior.get("attempt_id"),
        "message": "Previous Instagram publish attempt has an uncertain outcome and no new matching post is confirmed yet. Resubmission blocked.",
    }


async def _async_instagram_post(media_path: str, caption: str = "", force_publish: bool = False) -> Dict[str, Any]:
    if not media_path or not os.path.exists(media_path):
        return {
            "success": False,
            "action": "instagram_post",
            "message": f"Media file path is invalid or missing: '{media_path}'. Please specify a valid photo/video path.",
            "verified": False,
        }

    if not force_publish:
        return {
            "success": False,
            "action": "instagram_post",
            "media_path": media_path,
            "caption": caption,
            "message": f"Instagram post ready with media '{os.path.basename(media_path)}' and caption: '{caption}'. Ready to publish?",
            "requires_confirmation": True,
            "verified": False,
        }

    attempt_key = _compute_attempt_key(media_path, caption)
    ledger = _load_attempts()
    prior = ledger.get("attempts", {}).get(attempt_key)
    page = await browser_automation_engine.get_or_open_page("instagram.com", INSTAGRAM_URL)

    if isinstance(prior, dict) and prior.get("status") in {"SUBMITTING", "PUBLISH_UNCERTAIN"}:
        return await _reconcile_uncertain_attempt(page, prior, media_path, caption)

    await asyncio.sleep(0.1)

    create_btn_selectors = [
        'svg[aria-label="New post"]',
        'a[href="#"] span:has-text("Create")',
        'svg[aria-label="Create"]',
        'span:has-text("Create")',
    ]
    for sel in create_btn_selectors:
        try:
            await page.click(sel, timeout=3000)
            await asyncio.sleep(0.1)
            break
        except Exception:
            continue

    file_uploaded = False
    try:
        async with page.expect_file_chooser(timeout=5000) as fc_info:
            await page.click('button:has-text("Select from computer")', timeout=3000)
        file_chooser = await fc_info.value
        await file_chooser.set_files(media_path)
        file_uploaded = True
    except Exception:
        try:
            file_input = await page.query_selector('input[type="file"]')
            if file_input:
                await file_input.set_input_files(media_path)
                file_uploaded = True
        except Exception:
            pass

    if not file_uploaded:
        return {
            "success": False,
            "action": "instagram_post",
            "platform": "instagram",
            "status": "UPLOAD_FAILED",
            "media_path": media_path,
            "caption": caption,
            "message": f"Could not upload media '{os.path.basename(media_path)}' to Instagram.",
            "verified": False,
            "error": "File upload failed — create button or file chooser not found",
        }

    # Pre-Share navigation / caption fill (not yet dispatched).
    try:
        await page.click('div[role="button"]:has-text("Next")', timeout=3000)
        await asyncio.sleep(0.05)
        await page.click('div[role="button"]:has-text("Next")', timeout=3000)
        await asyncio.sleep(0.05)
        if caption:
            await page.fill('div[aria-label="Write a caption..."]', caption)
    except Exception as exc:
        logger.warning("operation=instagram_post phase=prepare_share outcome=error exception_class=%s", type(exc).__name__)
        return {
            "success": False,
            "verified": False,
            "status": "PUBLISH_PREPARE_FAILED",
            "action": "instagram_post",
            "media_path": media_path,
            "caption": caption,
            "message": "Could not advance Instagram composer to Share step.",
            "error": type(exc).__name__,
        }

    # Record attempt and baseline receipts BEFORE clicking Share.
    baseline_posts = await _collect_visible_post_snapshots(page)
    attempt_id = f"ig_{uuid.uuid4().hex[:10]}"
    attempt_record: Dict[str, Any] = {
        "attempt_id": attempt_id,
        "attempt_key": attempt_key,
        "status": "SUBMITTING",
        "media_path": str(media_path),
        "caption": caption,
        "baseline_posts": baseline_posts,
        "started_at": time.time(),
    }
    _save_attempt(attempt_key, attempt_record)

    share_error: Optional[str] = None
    try:
        await page.click('div[role="button"]:has-text("Share")', timeout=3000)
        await asyncio.sleep(0.1)
    except Exception as exc:
        share_error = type(exc).__name__
        logger.warning("operation=instagram_post phase=share_click outcome=uncertain exception_class=%s", share_error)

    # Require independent post evidence (ignoring any stale baseline posts).
    current_posts = await _collect_visible_post_snapshots(page)
    matched_new = _find_new_matching_post(current_posts, baseline_posts, caption)
    if matched_new is not None:
        attempt_record["status"] = "PUBLISHED"
        attempt_record["post_receipt"] = matched_new
        attempt_record["completed_at"] = time.time()
        _save_attempt(attempt_key, attempt_record)
        return {
            "success": True,
            "verified": True,
            "status": "PUBLISHED",
            "action": "instagram_post",
            "media_path": media_path,
            "caption": caption,
            "attempt_id": attempt_id,
            "post_receipt": matched_new,
            "message": f"Instagram post successfully published and verified for '{os.path.basename(media_path)}'.",
        }

    attempt_record["status"] = "PUBLISH_UNCERTAIN"
    attempt_record["error"] = share_error or "NO_INDEPENDENT_POST_EVIDENCE"
    _save_attempt(attempt_key, attempt_record)
    return {
        "success": False,
        "verified": False,
        "status": "PUBLISH_UNCERTAIN",
        "uncertain": True,
        "needs_reconciliation": True,
        "action": "instagram_post",
        "media_path": media_path,
        "caption": caption,
        "attempt_id": attempt_id,
        "message": "Instagram Share outcome is uncertain; no new post receipt was verified yet. Reconcile before retrying.",
        "error": attempt_record["error"],
    }


def instagram_create_post(media_path: str, caption: str = "", force_publish: bool = False) -> Dict[str, Any]:
    """Public entry point for Instagram post creation."""
    if not media_path or not os.path.exists(media_path):
        return {
            "success": False,
            "action": "instagram_post",
            "message": "Kaunsi photo/video post karni hai? Please provide a valid photo/video file path.",
            "requires_media_input": True,
            "verified": False,
        }

    if not force_publish:
        return {
            "success": False,
            "action": "instagram_post",
            "media_path": media_path,
            "caption": caption,
            "message": f"Instagram par ye post publish karun?\nMedia: {os.path.basename(media_path)}\nCaption: {caption}",
            "requires_confirmation": True,
            "verified": False,
        }

    try:
        if is_cdp_active():
            return browser_automation_engine.run(_async_instagram_post(media_path, caption, force_publish))
    except Exception as exc:
        logger.warning("operation=instagram_post phase=cdp_dispatch outcome=error exception_class=%s", type(exc).__name__)
        return {
            "success": False,
            "verified": False,
            "status": "PUBLISH_UNCERTAIN",
            "uncertain": True,
            "action": "instagram_post",
            "media_path": media_path,
            "caption": caption,
            "message": "Instagram CDP publish failed with uncertain status. Check Instagram before retrying.",
            "error": type(exc).__name__,
        }

    open_url_in_configured_chrome(INSTAGRAM_URL)
    return {
        "success": False,
        "action": "instagram_post",
        "platform": "instagram",
        "status": "CDP_UNAVAILABLE",
        "media_path": media_path,
        "caption": caption,
        "message": f"Instagram opened in configured Chrome profile, but post was NOT published automatically (CDP unavailable). Please upload '{os.path.basename(media_path)}' manually.",
        "verified": False,
        "error": "CDP unavailable — manual post required",
    }
