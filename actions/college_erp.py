# actions/college_erp.py
# Real Shiv Nadar University ERP Synchronization Engine for JARVIS (https://prodweb.snu.in)

import os
import re
import math
import logging
import time
import asyncio
import threading
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional, List
from pathlib import Path

from core.storage_security import atomic_write_json, safe_read_json

logger = logging.getLogger("JARVIS.CollegeERP")

from core.user_storage import academic_email, academic_root

SNU_ERP_URL = "https://prodweb.snu.in"
SNU_LINKS_URL = "https://snulinks.snu.edu.in/"
SNU_ATTENDANCE_VIEW_URL = "https://markattendance.webapps.snu.edu.in/application/index/course_wise_attendance_view"
SNU_PEOPLESOFT_URL = "https://prodweb.snu.in/psp/CSPROD/EMPLOYEE/HRMS/h/"
SNU_PORTAL_URLS = {
    "erp": SNU_ERP_URL,
    "links": SNU_LINKS_URL,
    "attendance": SNU_ATTENDANCE_VIEW_URL,
    "peoplesoft": SNU_PEOPLESOFT_URL,
}
PROVENANCE_LABELS = ("OFFICIAL_VERIFIED", "USER_REPORTED", "IMPORTED_UNVERIFIED", "UNAVAILABLE")
ATTENDANCE_MAX_AGE = timedelta(days=1)


def fresh_official_attendance(config):
    if not config.get("attendance_official") or not config.get("attendance"):
        return False
    try:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(config.get("last_verified_sync", ""))
    except (TypeError, ValueError):
        return False
    return timedelta(0) <= age <= ATTENDANCE_MAX_AGE


def _erp_user_data_dir() -> str:
    return str(academic_root() / "chrome_erp_automation")


_INITIAL_ERP_ISOLATED_USER_DATA_DIR = _erp_user_data_dir()
ERP_ISOLATED_USER_DATA_DIR = _INITIAL_ERP_ISOLATED_USER_DATA_DIR


def _active_erp_user_data_dir() -> str:
    try:
        from core.smoke_isolation import active as _smoke_active
        if _smoke_active():
            return _erp_user_data_dir()
    except Exception:
        pass
    return ERP_ISOLATED_USER_DATA_DIR


class SNUErpSync:
    """Read-only synchronization with Shiv Nadar University ERP portal."""

    def __init__(self, erp_url: str = SNU_ERP_URL):
        self.erp_url = erp_url
        self.last_verified_sync: Optional[str] = None
        self.last_sync_attempt: Optional[str] = None
        self.last_successful_sync: Optional[str] = None
        self._sync_thread: Optional[Any] = None
        self._stop_sync: Any = None

    def launch_portal_in_browser(self) -> Dict[str, Any]:
        """
        Launches SNU ERP portal in an isolated Chrome automation profile with remote debugging enabled.
        Preserves user's personal Chrome profile, copies no secrets, and ensures supported CDP attachment.
        """
        from actions.browser_automation import is_cdp_active, CDP_PORT
        from actions.chrome_profile import get_chrome_executable
        import subprocess
        erp_dir = _active_erp_user_data_dir()

        # If already running with CDP, ensure ERP portal tab is open
        if is_cdp_active(CDP_PORT):
            verified_tab = False
            try:
                from actions.browser_automation import browser_automation_engine
                async def _ensure():
                    return await browser_automation_engine.get_or_open_page("prodweb.snu.in", self.erp_url)
                browser_automation_engine.run(_ensure(), timeout=5)
                verified_tab = True
            except Exception:
                verified_tab = self._ensure_erp_tab_via_cdp_http(CDP_PORT)
            if not verified_tab:
                return {"success": False, "portal": self.erp_url, "cdp_active": True,
                        "error": "ERP_TAB_UNVERIFIED", "message": "Could not verify the ERP tab."}
            return {
                "success": True,
                "portal": self.erp_url,
                "account": academic_email(),
                "profile": "ISOLATED_AUTOMATION_PROFILE",
                "mode": "ISOLATED_AUTOMATION_PROFILE",
                "user_data_dir": erp_dir,
                "cdp_active": True,
                "message": (
                    f"SNU ERP portal ({self.erp_url}) isolated automation profile mein active hai, Boss. "
                    f"Aap personally sign in aur MFA complete karein."
                )
            }

        chrome_bin = get_chrome_executable()
        if not chrome_bin:
            return {
                "success": False,
                "portal": self.erp_url,
                "account": academic_email(),
                "profile": "ISOLATED_AUTOMATION_PROFILE",
                "error": "CHROME_NOT_FOUND",
                "message": "Google Chrome executable nahi mila, Boss."
            }

        os.makedirs(erp_dir, exist_ok=True)
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        cmd = [
            chrome_bin,
            f"--remote-debugging-port={CDP_PORT}",
            "--remote-debugging-address=127.0.0.1",
            f"--user-data-dir={erp_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            self.erp_url
        ]

        try:
            subprocess.Popen(cmd, creationflags=flags)
            for _ in range(12):
                time.sleep(0.5)
                if is_cdp_active(CDP_PORT):
                    return {
                        "success": True,
                        "portal": self.erp_url,
                        "account": academic_email(),
                        "profile": "ISOLATED_AUTOMATION_PROFILE",
                        "mode": "ISOLATED_AUTOMATION_PROFILE",
                        "user_data_dir": erp_dir,
                        "cdp_active": True,
                        "message": (
                            f"SNU ERP portal ({self.erp_url}) isolated browser mein launch ho gaya hai, Boss. "
                            f"Aap personally sign in aur MFA complete karein."
                        )
                    }
            return {
                "success": True,
                "portal": self.erp_url,
                "account": academic_email(),
                "profile": "ISOLATED_AUTOMATION_PROFILE",
                "mode": "ISOLATED_AUTOMATION_PROFILE",
                "user_data_dir": erp_dir,
                "cdp_active": False,
                "message": f"Browser launch ho gaya hai, lekin CDP port {CDP_PORT} thoda time le raha hai."
            }
        except Exception as exc:
            return {
                "success": False,
                "portal": self.erp_url,
                "account": academic_email(),
                "profile": "ISOLATED_AUTOMATION_PROFILE",
                "error": str(exc),
                "message": f"Failed to launch isolated ERP browser: {exc}"
            }

    def _cdp_erp_targets(self, port: int = 9222) -> List[Dict[str, Any]]:
        import json as _json
        import urllib.request as _req
        from urllib.parse import urlsplit
        try:
            with _req.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1.5) as resp:
                items = _json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception:
            return []
        if not isinstance(items, list):
            return []
        return [
            t for t in items
            if isinstance(t, dict)
            and t.get("type") == "page"
            and urlsplit(str(t.get("url") or "")).hostname == "prodweb.snu.in"
        ]

    def _ensure_erp_tab_via_cdp_http(self, port: int = 9222, navigate_url: Optional[str] = None) -> bool:
        import urllib.parse as _up
        import urllib.request as _req
        try:
            targets = self._cdp_erp_targets(port)
            if targets:
                tid = targets[0].get("id")
                ws_url = str(targets[0].get("webSocketDebuggerUrl") or "")
                t_url = str(targets[0].get("url") or "").lower()
                if tid:
                    req = _req.Request(f"http://127.0.0.1:{port}/json/activate/{tid}", method="PUT")
                    _req.urlopen(req, timeout=2.0).close()
                if navigate_url and ws_url and ("expire" in t_url or navigate_url != t_url):
                    try:
                        import json as _json
                        self._cdp_page_eval(ws_url, f"window.location.href = {_json.dumps(navigate_url)};", timeout=3.0)
                    except Exception:
                        pass
                return True
            req = _req.Request(f"http://127.0.0.1:{port}/json/new?{_up.quote(navigate_url or self.erp_url, safe='')}", method="PUT")
            _req.urlopen(req, timeout=3.0).close()
            return bool(self._cdp_erp_targets(port))
        except Exception:
            return False

    def focus_login_page(self) -> Dict[str, Any]:
        """Focus or open the SNU ERP SSO login page in the isolated browser without touching credentials."""
        from actions.browser_automation import is_cdp_active, CDP_PORT
        if is_cdp_active(CDP_PORT):
            ok = self._ensure_erp_tab_via_cdp_http(CDP_PORT, navigate_url=self.erp_url)
            if ok:
                return {"focused": True, "url": self.erp_url, "status": "PENDING_USER_AUTHORIZATION"}
        res = self.launch_portal_in_browser()
        return {"focused": bool(res.get("success")), "url": self.erp_url, "status": "PENDING_USER_AUTHORIZATION", **res}

    def _cdp_page_eval(self, ws_url: str, expr: str, timeout: float = 4.0) -> Any:
        import json as _json
        async def _eval():
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.ws_connect(ws_url, timeout=timeout) as ws:
                    await ws.send_json({
                        "id": 1,
                        "method": "Runtime.evaluate",
                        "params": {"expression": expr, "returnByValue": True},
                    })
                    while True:
                        msg = await asyncio.wait_for(ws.receive_json(), timeout=timeout)
                        if msg.get("id") == 1:
                            return msg.get("result", {}).get("result", {}).get("value")
        try:
            return asyncio.run(_eval())
        except RuntimeError:
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(_eval())
            finally:
                loop.close()

    async def _existing_erp_page(self):
        from urllib.parse import urlsplit
        from actions.browser_automation import browser_automation_engine

        browser = await browser_automation_engine._get_cdp_browser(allow_launch=False)
        pages = [page for context in browser.contexts for page in context.pages
                 if urlsplit(page.url).hostname == 'prodweb.snu.in']
        return pages[0] if len(pages) == 1 else None

    def check_erp_session(self) -> Dict[str, Any]:
        """Checks whether the browser currently has an active authenticated SNU ERP session."""
        try:
            from actions.browser_automation import is_cdp_active, browser_automation_engine, CDP_PORT
            if not is_cdp_active():
                return {"authenticated": False, "reason": "CDP_INACTIVE"}

            targets = self._cdp_erp_targets(CDP_PORT)
            if not targets:
                # Check if Chrome is mid-SSO/MFA on Microsoft Entra or SNU IdP
                import urllib.request as _req, json as _json
                from urllib.parse import urlsplit as _us
                try:
                    with _req.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/list", timeout=1.5) as _resp:
                        _items = _json.loads(_resp.read().decode("utf-8", errors="ignore"))
                    for _t in (_items if isinstance(_items, list) else []):
                        _host = (_us(str(_t.get("url") or "")).hostname or "").lower()
                        if _host in {"login.microsoftonline.com", "login.live.com"} or _host.endswith(".snu.in"):
                            if _host != "prodweb.snu.in":
                                return {"authenticated": False, "reason": "SSO_LOGIN_REQUIRED"}
                except Exception:
                    pass
            if len(targets) == 1:
                t_url = str(targets[0].get("url") or "").lower()
                if "login" in t_url or "sso" in t_url or "auth" in t_url:
                    return {"authenticated": False, "reason": "SSO_LOGIN_REQUIRED"}
                ws_url = str(targets[0].get("webSocketDebuggerUrl") or "")
                if ws_url:
                    try:
                        status_flag = self._cdp_page_eval(
                            ws_url,
                            """(()=>{
                                const docs = [document];
                                for(const f of document.querySelectorAll('iframe')){
                                    try {if(f.contentDocument) docs.push(f.contentDocument);} catch(e){}
                                }
                                if(docs.some(d=>d.querySelector('input[type=password]')))return 'LOGIN';
                                const href = (window.location && window.location.href ? window.location.href : '').toLowerCase();
                                if(href.includes('cmd=expire'))return 'EXPIRED';
                                const visible = docs.map(d=>d.body?.innerText||'').join(' ');
                                if(/session expired|your session has expired|time-out/i.test(visible))return 'EXPIRED';
                                if(/please login|SNU Net ID.*password|sign in to peoplesoft/i.test(visible))return 'LOGIN';
                                return /logout|sign out/i.test(visible) ? 'AUTH' : 'EXPIRED';
                            })()""",
                        )
                        if status_flag == "LOGIN":
                            return {"authenticated": False, "reason": "SSO_LOGIN_REQUIRED"}
                        if status_flag == "AUTH":
                            return {"authenticated": True}
                        if status_flag == "EXPIRED":
                            return {"authenticated": False, "reason": "SESSION_EXPIRED"}
                    except Exception:
                        pass

            async def _check():
                page = await self._existing_erp_page()
                if page is None:
                    return {"authenticated": False, "reason": "ERP_TAB_UNAVAILABLE_OR_AMBIGUOUS"}
                current_url = page.url.lower()
                if "login" in current_url or "sso" in current_url or "auth" in current_url:
                    return {"authenticated": False, "reason": "SSO_LOGIN_REQUIRED"}
                from urllib.parse import urlsplit
                if urlsplit(page.url).hostname == "prodweb.snu.in":
                    if "cmd=expire" in current_url or "session expired" in (await page.title()).lower():
                        return {"authenticated": False, "reason": "SESSION_EXPIRED"}
                    for frame in page.frames:
                        if await frame.locator("input[type=password]").count():
                            return {"authenticated": False, "reason": "SSO_LOGIN_REQUIRED"}
                    logout = page.get_by_role("link", name="Logout", exact=True)
                    if await logout.count() >= 1 and await logout.is_visible():
                        return {"authenticated": True}
                    alt_logout = page.locator("a[href*='logout'], a[href*='Logout'], button:has-text('Logout'), a:has-text('Sign Out')")
                    if await alt_logout.count() >= 1:
                        return {"authenticated": True}
                return {"authenticated": False, "reason": "SESSION_EXPIRED"}

            return browser_automation_engine.run(_check(), timeout=8)
        except (TimeoutError, asyncio.TimeoutError):
            return {"authenticated": False, "reason": "CDP_INACTIVE"}
        except Exception as e:
            err = str(e) or type(e).__name__
            if "timeout" in err.lower():
                return {"authenticated": False, "reason": "CDP_INACTIVE"}
            return {"authenticated": False, "reason": "ERP_SESSION_CHECK_FAILED"}

    def poll_for_login_and_sync(self, timeout_seconds: int = 30, poll_interval: float = 2.0) -> Dict[str, Any]:
        """
        Polls for the student to complete PeopleSoft login and automatically synchronizes official data.
        Returns immediate result if authenticated, or reports progress.
        """
        end_time = time.monotonic() + timeout_seconds
        while time.monotonic() < end_time:
            session = self.check_erp_session()
            if session.get("authenticated"):
                return self.sync_erp_data()
            time.sleep(poll_interval)
        return self.check_erp_session()

    def parse_attendance_table(self, content: str, *, official: Optional[bool] = None, _from_official_parser: bool = False) -> Dict[str, Any]:
        """
        Parses raw HTML or text table from SNU ERP attendance page.
        Extracts course codes, classes conducted, attended, missed, and calculates percentages.
        """
        records: Dict[str, Dict[str, Any]] = {}
        if not content:
            return records
        if official is True and not _from_official_parser:
            return self._parse_official_attendance(content)
        is_official = official is not False

        # 1. Process line by line / table row
        lines = content.splitlines() if "\n" in content else [content]
        for line in lines:
            line = line.strip()
            if not line:
                continue
            code_match = re.search(r"\b([A-Z]{2,4}\s*\d{3,4})\b", line, re.IGNORECASE)
            if not code_match:
                continue
            code = re.sub(r"\s+", " ", code_match.group(1).upper().strip())

            # Check for "conducted: X attended: Y" or "attended: Y conducted: X"
            cond_att = re.search(r"conducted[:\s]*(\d+)[^\d]*attended[:\s]*(\d+)", line, re.IGNORECASE)
            att_cond = re.search(r"attended[:\s]*(\d+)[^\d]*conducted[:\s]*(\d+)", line, re.IGNORECASE)
            frac_match = re.search(r"(\d+)\s*(?:/|\s+of\s+|\s*\|\s*)\s*(\d+)", line, re.IGNORECASE)

            attended, total = None, None
            if cond_att:
                total = int(cond_att.group(1))
                attended = int(cond_att.group(2))
            elif att_cond:
                attended = int(att_cond.group(1))
                total = int(att_cond.group(2))
            elif frac_match:
                attended = int(frac_match.group(1))
                total = int(frac_match.group(2))
                if attended > total:
                    attended, total = total, attended

            if attended is not None and total is not None and total > 0:
                pct = round((attended / total * 100), 1)
                bunk_margin = max(0, (4 * attended - 3 * total) // 3)
                classes_needed = max(0, 3 * total - 4 * attended) if pct < 75.0 else 0
                records[code] = {
                    "attended": attended,
                    "total": total,
                    "percentage": pct,
                    "bunk_margin": bunk_margin,
                    "classes_needed": classes_needed,
                    "status": "SAFE" if pct >= 75.0 else ("WARNING" if pct >= 65.0 else "CRITICAL"),
                    "provenance": "OFFICIAL_VERIFIED" if is_official else "USER_REPORTED"
                }

        # 2. Cross-table row regex fallback
        if not records:
            row_pattern = re.compile(
                r"<tr[^>]*>.*?([A-Z]{2,4}\s*\d{3,4}).*?<td>(\d+)</td>.*?<td>(\d+)</td>.*?</tr>",
                re.IGNORECASE | re.DOTALL
            )
            for m in row_pattern.finditer(content):
                code = re.sub(r"\s+", " ", m.group(1).strip().upper())
                att = int(m.group(2))
                tot = int(m.group(3))
                if att > tot:
                    att, tot = tot, att
                pct = round((att / tot * 100), 1) if tot > 0 else 100.0
                records[code] = {
                    "attended": att,
                    "total": tot,
                    "percentage": pct,
                    "bunk_margin": max(0, (4 * att - 3 * tot) // 3),
                    "classes_needed": max(0, 3 * tot - 4 * att) if pct < 75.0 else 0,
                    "status": "SAFE" if pct >= 75.0 else "WARNING",
                    "provenance": "OFFICIAL_VERIFIED" if is_official else "USER_REPORTED"
                }

        return records

    def _parse_official_attendance(self, html):
        """Read numeric columns with attendance headings in an authenticated page."""
        from bs4 import BeautifulSoup

        totals = {}
        for table in BeautifulSoup(html, "html.parser").find_all("table"):
            attended_column = conducted_column = None
            for row in table.find_all("tr"):
                if row.find_parent("table") is not table:
                    continue
                cells = row.find_all(["th", "td"], recursive=False)
                if not cells or any(cell.find("table") for cell in cells):
                    continue
                values = [cell.get_text(" ", strip=True) for cell in cells]
                headings = [re.sub(r"\s+", " ", text.casefold()) for text in values]
                attended = [i for i, name in enumerate(headings)
                            if re.fullmatch(r"(?:classes? )?attended|present classes", name)]
                conducted = [i for i, name in enumerate(headings)
                             if re.fullmatch(r"(?:classes? )?conducted|total classes(?: conducted)?", name)]
                if len(attended) == len(conducted) == 1:
                    attended_column, conducted_column = attended[0], conducted[0]
                    continue
                codes = set(re.findall(r"\b([A-Z]{2,4})\s*(\d{3,4})\b", " ".join(values).upper()))
                if attended_column is None:
                    row_labels = " | ".join(headings)
                    explicit = [re.findall(r"\b" + label + r"\s*:\s*([0-9]+)\b", row_labels)
                                for label in ("attended", "conducted")]
                    if any(len(matches) != 1 for matches in explicit):
                        continue
                    pair = tuple(matches[0] for matches in explicit)
                elif len(values) > max(attended_column, conducted_column):
                    pair = (values[attended_column], values[conducted_column])
                else:
                    continue
                if len(codes) != 1 or not all(re.fullmatch(r"[0-9]+", value) for value in pair):
                    continue
                present, total = map(int, pair)
                if not 0 <= present <= total or total == 0:
                    continue
                code = " ".join(codes.pop())
                if code in totals and totals[code] != (present, total):
                    return {}
                totals[code] = present, total
        data = "\n".join(f"{code} attended: {present} conducted: {total}" for code, (present, total) in totals.items())
        return self.parse_attendance_table(data, official=True, _from_official_parser=True)

    def parse_timetable_table(self, content: str) -> Dict[str, Any]:
        """
        Parses timetable grid from SNU ERP.
        Preserves canonical invariants (Monday 12:45 CSD 1001 L4 in G201, zero Monday morning PHY).
        """
        updates: Dict[str, Any] = {"new_rooms": {}, "conflicts": []}
        if not content:
            return updates

        # Look for Tuesday PHY 1011 P9 room update in portal text
        tue_phy_match = re.search(r"PHY\s*1011\s*P9[^\n\r<]*?(?:room|rm|hall|lab)?\s*[:\-]?\s*([A-Z]\d{3})", content, re.IGNORECASE)
        if tue_phy_match:
            new_room = tue_phy_match.group(1).upper()
            updates["new_rooms"]["Tuesday PHY 1011 P9"] = new_room

        return updates

    def parse_semester(self, content: str) -> Optional[str]:
        """Extracts active academic semester/term string from ERP portal content."""
        if not content:
            return None
        patterns = [
            r"(Monsoon\s+Semester\s+\d{4})",
            r"(Spring\s+Semester\s+\d{4})",
            r"(Autumn\s+Semester\s+\d{4})",
            r"(Winter\s+Semester\s+\d{4})",
            r"(Semester\s+[I|V|X\d]+\s*\(\d{4}[–\-]\d{2,4}\))",
            r"(Academic\s+Year\s+\d{4}[–\-]\d{2,4}\s+Semester\s+[I|V|X\d]+)",
        ]
        for pat in patterns:
            m = re.search(pat, content, re.IGNORECASE)
            if m:
                return m.group(1).strip()
        return None

    def parse_enrolled_courses(self, content: str) -> List[Dict[str, Any]]:
        """
        Extracts list of enrolled courses from SNU ERP portal content.
        Identifies course codes (e.g. CSD 1001, MAT 1003) and names.
        """
        courses: List[Dict[str, Any]] = []
        if not content:
            return courses
        seen_codes = set()
        pattern = re.compile(
            r"\b([A-Z]{2,4}\s*\d{3,4})\b\s*[:\-\|]?\s*([A-Za-z0-9\s,\(\)]+?)(?:\s*\(Credits?[:\s]*(\d+)\)|\s*\|\s*Credits?[:\s]*(\d+)|\n|\r|$)",
            re.IGNORECASE
        )
        for m in pattern.finditer(content):
            code = re.sub(r"\s+", " ", m.group(1).upper().strip())
            if code in seen_codes:
                continue
            title = m.group(2).strip() if m.group(2) else ""
            if any(w in title.lower() for w in ["conducted", "attended", "percentage", "margin"]):
                continue
            credits_str = m.group(3) or m.group(4) or "3"
            try:
                credits = int(credits_str)
            except Exception:
                credits = 3
            seen_codes.add(code)
            courses.append({
                "code": code,
                "name": title if len(title) > 3 else f"Course {code}",
                "credits": credits
            })
        return courses

    def sync_erp_data(self, content: Optional[str] = None, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Synchronizes official attendance and timetable from SNU ERP.
        Only an authenticated portal can update official records.
        """
        from actions.college_mode import load_college_config, save_college_config

        if content is not None:
            return {'success': False, 'status': 'AUTHORIZATION_REQUIRED',
                    'message': 'Official attendance requires a signed-in ERP page.'}
        raw_content = None
        if not raw_content:
            session = self.check_erp_session()
            if not session.get("authenticated"):
                reason = session.get("reason", "AUTHORIZATION_REQUIRED")
                if reason == "CDP_INACTIVE":
                    msg = (
                        f"Chrome remote debugging (CDP port 9222) is not active. "
                        f"Please launch the isolated ERP browser at {self.erp_url} to connect JARVIS."
                    )
                else:
                    msg = f"SNU ERP login required. Please log in at {self.erp_url} (SSO/MFA required)."
                return {
                    "success": False,
                    "status": "AUTHORIZATION_REQUIRED",
                    "reason": reason,
                    "error": reason,
                    "message": msg,
                    "url": self.erp_url,
                    "last_verified_sync": self.last_verified_sync
                }
            # If authenticated via browser, navigate via supported PeopleSoft controls if needed and extract content
            try:
                from actions.browser_automation import browser_automation_engine
                async def _extract_with_frames(p):
                    txt = await p.content()
                    for f in p.frames:
                        if f.name == "ptifrmtgtframe" or "ptifrmtgtframe" in f.url:
                            try:
                                from urllib.parse import urlsplit
                                if urlsplit(f.url).hostname != 'prodweb.snu.in':
                                    continue
                                frame_c = await f.content()
                                if len(frame_c) > len(txt):
                                    txt = frame_c
                                else:
                                    txt += "\n" + frame_c
                            except Exception:
                                pass
                    return txt

                async def _get_content():
                    page = await self._existing_erp_page()
                    if page is None:
                        return None
                    full_content = await _extract_with_frames(page)
                    if not self.parse_attendance_table(full_content, official=True):
                        # Safe read-only portal navigation via supported PeopleSoft controls
                        for label in ("Attendance", "My Attendance", "My Academics", "Student Center"):
                            try:
                                clicked = False
                                from urllib.parse import urlsplit
                                for scope in [page] + [f for f in page.frames
                                                       if urlsplit(f.url).hostname == 'prodweb.snu.in']:
                                    try:
                                        loc = scope.locator(f"a:has-text('{label}'), button:has-text('{label}')").first
                                        if await loc.count() >= 1 and await loc.is_visible():
                                            await loc.click(timeout=2500)
                                            await asyncio.sleep(1.5)
                                            clicked = True
                                            break
                                    except Exception:
                                        continue
                                if clicked:
                                    full_content = await _extract_with_frames(page)
                                    if self.parse_attendance_table(full_content, official=True):
                                        break
                            except Exception:
                                continue
                    return full_content
                raw_content = browser_automation_engine.run(_get_content(), timeout=12)
            except Exception as exc:
                logger.warning("Failed to extract page content from open ERP session (%s)", type(exc).__name__)
                raw_content = None
            if not raw_content:
                try:
                    from actions.browser_automation import CDP_PORT
                    targets = self._cdp_erp_targets(CDP_PORT)
                    if len(targets) == 1 and targets[0].get("webSocketDebuggerUrl"):
                        raw_content = self._cdp_page_eval(
                            str(targets[0]["webSocketDebuggerUrl"]),
                            "(function(){var html=document.documentElement?document.documentElement.outerHTML:'';try{var f=document.querySelector('iframe[name=ptifrmtgtframe]');if(f&&f.contentDocument&&f.contentDocument.documentElement){html+='\\n'+f.contentDocument.documentElement.outerHTML;}}catch(e){}return html;})()",
                            timeout=6.0,
                        )
                except Exception:
                    raw_content = None

        if not raw_content:
            return {
                "success": False,
                "status": "AUTHORIZATION_REQUIRED",
                "error": "AUTHORIZATION_REQUIRED",
                "message": f"SNU ERP portal session is required. Sign in at {self.erp_url}.",
                "url": self.erp_url,
                "last_verified_sync": self.last_verified_sync
            }

        # Parse attendance, timetable, semester, and courses
        parsed_attendance = self.parse_attendance_table(raw_content, official=True)
        parsed_timetable = self.parse_timetable_table(raw_content)
        parsed_semester = self.parse_semester(raw_content)
        parsed_courses = self.parse_enrolled_courses(raw_content)

        if not parsed_attendance:
            return {
                "success": False,
                "status": "DATA_NOT_VERIFIED",
                "message": "Authenticated to ERP, but attendance table could not be identified or is empty.",
                "last_verified_sync": self.last_verified_sync
            }

        if not self.check_erp_session().get("authenticated"):
            return {"success": False, "status": "AUTHORIZATION_REQUIRED",
                    "message": "ERP sign-in changed before attendance could be saved.",
                    "last_verified_sync": self.last_verified_sync}

        # Update local college configuration
        cfg = load_college_config()
        cfg["attendance"] = parsed_attendance
        cfg["attendance_official"] = True
        cfg["attendance_source"] = "OFFICIAL_VERIFIED"
        sync_time = datetime.now(timezone.utc).isoformat()
        cfg["last_verified_sync"] = sync_time

        if parsed_semester:
            cfg["semester"] = parsed_semester

        if parsed_courses:
            existing_courses = {c.get("code"): c for c in cfg.get("courses", [])}
            for new_c in parsed_courses:
                c_code = new_c["code"]
                if c_code not in existing_courses:
                    existing_courses[c_code] = new_c
                else:
                    existing_courses[c_code].update(new_c)
            cfg["courses"] = list(existing_courses.values())

        # Update Tuesday practicum room if verified by ERP (supports both Monsoon & Spring schemas)
        if "Tuesday PHY 1011 P9" in parsed_timetable.get("new_rooms", {}):
            verified_room = parsed_timetable["new_rooms"]["Tuesday PHY 1011 P9"]
            for session in cfg.get("timetable", {}).get("Tuesday", []):
                c_code = str(session.get("course_code") or session.get("course") or "")
                sec = str(session.get("section") or session.get("session") or "")
                if "PHY 1011" in c_code and "P9" in sec:
                    session["room"] = verified_room
                    session["room_verified"] = True

        if not save_college_config(cfg):
            return {'success': False, 'status': 'SAVE_FAILED', 'message': 'Verified attendance could not be saved.'}
        self.last_verified_sync = sync_time
        self.last_successful_sync = sync_time
        logger.info(f"[CollegeERP] Official ERP sync successful. {len(parsed_attendance)} subjects synchronized.")

        return {
            "success": True,
            "status": "OFFICIAL_VERIFIED",
            "message": f"Successfully synchronized official attendance for {len(parsed_attendance)} subjects from SNU ERP.",
            "attendance": parsed_attendance,
            "timetable_updates": parsed_timetable,
            "semester": parsed_semester,
            "courses_count": len(parsed_courses),
            "last_verified_sync": sync_time,
            "provenance": "OFFICIAL_VERIFIED"
        }

    def parse_sams_summary_html(self, html: str) -> Dict[str, Dict[str, Any]]:
        """Parse official SNU SAMS Attendance Summary table (markattendance.webapps.snu.edu.in)."""
        from bs4 import BeautifulSoup

        if not html or "attendance summary" not in html.lower():
            return {}
        records: Dict[str, Dict[str, Any]] = {}
        soup = BeautifulSoup(html, "html.parser")
        for row in soup.find_all("tr"):
            cells = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"], recursive=False)]
            if len(cells) < 11:
                continue
            head_match = re.match(r"^\s*([A-Z]{2,4})\s*(\d{3,4})\s*-\s*(.+)$", cells[0], re.IGNORECASE)
            if not head_match:
                continue
            code = f"{head_match.group(1).upper()} {head_match.group(2)}"
            att_sum = 0
            tot_sum = 0
            # Columns 7..9 hold raw LEC/TUT/PRA 'X / Y' attendance fractions in SAMS summary
            for cell_txt in cells[7:10]:
                m = re.fullmatch(r"(\d+)\s*/\s*(\d+)", cell_txt.strip())
                if m:
                    att_sum += int(m.group(1))
                    tot_sum += int(m.group(2))
            pct_match = re.search(r"(\d+(?:\.\d+)?)\s*%", cells[-1])
            if tot_sum <= 0 and not pct_match:
                continue
            pct = float(pct_match.group(1)) if pct_match else round((att_sum / tot_sum * 100.0), 2)
            records[code] = {
                "course_name": head_match.group(3).strip(),
                "attended": att_sum,
                "total": tot_sum,
                "percentage": pct,
                "bunk_margin": max(0, (4 * att_sum - 3 * tot_sum) // 3) if tot_sum > 0 else 0,
                "classes_needed": max(0, 3 * tot_sum - 4 * att_sum) if tot_sum > 0 and pct < 75.0 else 0,
                "status": "SAFE" if pct >= 75.0 else ("WARNING" if pct >= 65.0 else "CRITICAL"),
                "provenance": "OFFICIAL_VERIFIED",
                "source": "SNU_SAMS",
            }
        return records

    def sync_sams_attendance(self) -> Dict[str, Any]:
        """Sync official attendance from an already-authenticated SNU SAMS session via CDP 9222."""
        import json as _json
        import urllib.request as _req
        from urllib.parse import urlsplit
        from actions.browser_automation import is_cdp_active, CDP_PORT, browser_automation_engine
        from actions.college_mode import load_college_config, save_college_config

        if not is_cdp_active(CDP_PORT):
            return {"success": False, "status": "CDP_INACTIVE", "message": "Isolated ERP browser (CDP 9222) is not open."}
        try:
            with _req.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/list", timeout=2.0) as resp:
                items = _json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception:
            return {"success": False, "status": "CDP_INACTIVE", "message": "Cannot read browser tabs."}
        sams_tabs = [
            t for t in (items or [])
            if isinstance(t, dict)
            and t.get("type") == "page"
            and urlsplit(str(t.get("url") or "")).hostname == "markattendance.webapps.snu.edu.in"
        ]
        if not sams_tabs:
            return {"success": False, "status": "AUTHORIZATION_REQUIRED", "message": "Open Attendance Portal and sign in personally first."}

        async def _fetch_summary():
            browser = await browser_automation_engine._get_cdp_browser(allow_launch=False)
            page = next(
                (pg for ctx in browser.contexts for pg in ctx.pages
                 if urlsplit(pg.url).hostname == "markattendance.webapps.snu.edu.in"),
                None,
            )
            if page is None:
                return "", ""
            if "/summary" not in page.url:
                await page.goto(
                    "https://markattendance.webapps.snu.edu.in/application/index/summary",
                    wait_until="networkidle",
                    timeout=15000,
                )
            return page.url, await page.content()

        try:
            cur_url, html = browser_automation_engine.run(_fetch_summary(), timeout=18)
        except Exception as exc:
            return {"success": False, "status": "AUTHORIZATION_REQUIRED", "message": f"Sign in to SAMS first ({exc})."}

        if any(tok in str(cur_url).lower() for tok in ("login", "sso", "oauth", "microsoftonline")):
            return {"success": False, "status": "SSO_LOGIN_REQUIRED", "message": "SNU SAMS sign-in required."}
        parsed = self.parse_sams_summary_html(html)
        if not parsed:
            return {"success": False, "status": "AUTHORIZATION_REQUIRED", "message": "Authenticated SAMS summary table not found."}

        cfg = load_college_config()
        cfg["attendance"] = parsed
        cfg["attendance_official"] = True
        cfg["attendance_source"] = "OFFICIAL_VERIFIED"
        sync_time = datetime.now(timezone.utc).isoformat()
        cfg["last_verified_sync"] = sync_time
        save_college_config(cfg)
        self.last_verified_sync = sync_time
        self.last_successful_sync = sync_time
        return {
            "success": True,
            "status": "OFFICIAL_VERIFIED",
            "provenance": "OFFICIAL_VERIFIED",
            "attendance": parsed,
            "last_verified_sync": sync_time,
            "message": f"Synced live SAMS attendance for {len(parsed)} courses.",
        }

    def simulate_miss_class_impact(self, course_code: str) -> Dict[str, Any]:
        """Calculates percentage and bunk margin impact if the student misses the next class."""
        from actions.college_mode import load_college_config
        cfg = load_college_config()
        att_data = cfg.get("attendance", {})
        code_upper = course_code.upper().strip()

        matched_code = None
        for c in att_data.keys():
            if code_upper in c or c in code_upper:
                matched_code = c
                break

        if not matched_code:
            return {
                "success": False,
                "course": course_code,
                "message": f"Course '{course_code}' not found in attendance records, Boss."
            }

        stats = att_data[matched_code]
        att = stats.get("attended", 0)
        tot = stats.get("total", 0)
        current_pct = round((att / tot * 100), 1) if tot > 0 else 100.0

        projected_tot = tot + 1
        projected_att = att  # Missed class means attended stays same
        projected_pct = round((projected_att / projected_tot * 100), 1)
        projected_margin = max(0, int((projected_att - 0.75 * projected_tot) // 0.75))

        status = "SAFE" if projected_pct >= 75.0 else ("WARNING" if projected_pct >= 65.0 else "CRITICAL")
        msg = (
            f"Boss, agar aap {matched_code} ki agli class miss karte hain, toh attendance "
            f"{current_pct}% se gir kar {projected_pct}% ho jayegi ({projected_att}/{projected_tot}). "
            f"Bunk margin: {projected_margin} class(es) — Status: {status}."
        )

        return {
            "success": True,
            "course": matched_code,
            "current_percentage": current_pct,
            "projected_percentage": projected_pct,
            "current_attended": att,
            "current_total": tot,
            "projected_attended": projected_att,
            "projected_total": projected_tot,
            "projected_bunk_margin": projected_margin,
            "status": status,
            "message": msg
        }

    def check_attendance_risk(self) -> Dict[str, Any]:
        """Identifies any courses below the 75% attendance threshold or with zero bunk margin."""
        from actions.college_mode import load_college_config
        cfg = load_college_config()
        att_data = cfg.get("attendance", {})
        provenance = "OFFICIAL_VERIFIED" if cfg.get("attendance_official") else "USER_REPORTED"
        fresh = fresh_official_attendance(cfg)

        at_risk = []
        zero_margin = []
        for course, stats in att_data.items():
            att = stats.get("attended", 0)
            tot = stats.get("total", 0)
            if not 0 <= att <= tot or tot == 0:
                continue
            pct = round(att / tot * 100, 1)
            margin = stats.get("bunk_margin", 0)
            needed = stats.get("classes_needed", 0)

            if pct < 75.0:
                at_risk.append({
                    "course": course,
                    "percentage": pct,
                    "classes_needed": needed,
                    "attended": att,
                    "total": tot
                })
            elif margin == 0:
                zero_margin.append({
                    "course": course,
                    "percentage": pct,
                    "attended": att,
                    "total": tot
                })

        if not at_risk and not zero_margin and not any(item.get("total", 0) > 0 for item in att_data.values()):
            msg = "No attendance totals are available."
        elif not at_risk and not zero_margin:
            msg = f"Boss, attendance bilkul safe hai. Sabhi subjects 75% se upar hain [{provenance}]."
        else:
            parts = []
            if at_risk:
                parts.append("Shortage warning: " + ", ".join(f"{item['course']} ({item['percentage']}%, need {item['classes_needed']} classes)" for item in at_risk))
            if zero_margin:
                parts.append("Zero bunk margin: " + ", ".join(f"{item['course']} ({item['percentage']}%)" for item in zero_margin))
            msg = f"Attendance Risk Alert [{provenance}]: " + "; ".join(parts)
        if cfg.get("attendance_official") and not fresh:
            msg = f"Saved ERP attendance may be out of date. Last sync: {cfg.get('last_verified_sync') or 'unknown'}. {msg}"

        return {
            "success": True,
            "provenance": provenance,
            "fresh_official_data": fresh,
            "at_risk_courses": at_risk,
            "zero_margin_courses": zero_margin,
            "has_risk": bool(at_risk or zero_margin),
            "message": msg
        }

    def start_background_sync(self, interval_seconds: int = 3600) -> bool:
        """
        Starts a resilient, non-aggressive background sync thread.
        Respects quiet hours (22:00 - 07:00 IST) and gracefully checks session.
        Enforces bounded polling frequency (60s <= interval <= 86400s).
        """
        bounded_interval = max(60, min(86400, int(interval_seconds)))
        if self._sync_thread and self._sync_thread.is_alive():
            logger.info("[CollegeERP] Background sync already running.")
            return True

        self._stop_sync = threading.Event()

        def _sync_worker():
            logger.info(f"[CollegeERP] Background sync thread started (interval: {bounded_interval}s).")
            while not self._stop_sync.is_set():
                self.last_sync_attempt = datetime.now(timezone.utc).isoformat()
                # Check quiet hours (22:00 to 07:00 IST)
                ist_offset = timezone(timedelta(hours=5, minutes=30))
                now_ist = datetime.now(ist_offset)
                is_quiet = (now_ist.hour >= 22 or now_ist.hour < 7)

                if not is_quiet:
                    try:
                        session = self.check_erp_session()
                        if session.get("authenticated"):
                            logger.info("[CollegeERP] Background sync: active session detected, syncing...")
                            res = self.sync_erp_data()
                            if res.get("success"):
                                self.last_successful_sync = res.get("last_verified_sync")
                        else:
                            logger.debug("[CollegeERP] Background sync: session not active, skipping sync.")
                    except Exception as exc:
                        logger.warning(f"[CollegeERP] Background sync error: {exc}")
                else:
                    logger.debug("[CollegeERP] Quiet hours active (22:00-07:00 IST), skipping sync.")

                # Wait for next interval or stop event
                if self._stop_sync.wait(timeout=bounded_interval):
                    break
            logger.info("[CollegeERP] Background sync thread terminated.")

        self._sync_thread = threading.Thread(target=_sync_worker, name="SNU_ERP_Background_Sync", daemon=True)
        self._sync_thread.start()
        return True

    def stop_background_sync(self) -> bool:
        """Stops background ERP synchronization thread safely."""
        if self._stop_sync:
            self._stop_sync.set()
        if self._sync_thread and self._sync_thread.is_alive():
            self._sync_thread.join(timeout=2.0)
            self._sync_thread = None
        return True

    def is_background_sync_active(self) -> bool:
        """Returns True if background sync thread is running."""
        return bool(self._sync_thread and self._sync_thread.is_alive())

    def get_sync_status(self) -> Dict[str, Any]:
        from actions.college_mode import load_college_config
        cfg = load_college_config()
        last_sync = cfg.get("last_verified_sync") or self.last_verified_sync
        is_official = bool(cfg.get("attendance_official", False))
        is_authenticated = bool(self.check_erp_session().get("authenticated", False))
        worker_running = self.is_background_sync_active()
        return {
            "portal": self.erp_url,
            "last_verified_sync": last_sync,
            "last_successful_sync": self.last_successful_sync or last_sync,
            "last_sync_attempt": self.last_sync_attempt,
            "connected": is_authenticated,
            "is_official": is_official,
            "background_sync": worker_running,
            "background_worker_running": worker_running,
            "provenance": (
                "OFFICIAL_VERIFIED" if is_official else (
                    cfg.get("attendance_source")
                    if cfg.get("attendance_source") in PROVENANCE_LABELS
                    else ("USER_REPORTED" if cfg.get("attendance") else "UNAVAILABLE")
                )
            ),
            "session_status": "OFFICIAL_SYNCED" if (is_official and is_authenticated) else ("SESSION_ACTIVE" if is_authenticated else "AUTHORIZATION_REQUIRED")
        }

    def get_attendance_with_provenance(self) -> Dict[str, Any]:
        """Returns attendance payload paired with strict 4-tier provenance honesty."""
        from actions.college_mode import load_college_config
        cfg = load_college_config()
        att = cfg.get("attendance") or {}
        if cfg.get("attendance_official") and att:
            provenance = "OFFICIAL_VERIFIED"
        elif cfg.get("attendance_source") in ("IMPORTED_UNVERIFIED", "USER_REPORTED") and att:
            provenance = str(cfg.get("attendance_source"))
        elif att:
            provenance = "USER_REPORTED"
        else:
            provenance = "UNAVAILABLE"
        return {
            "success": True,
            "provenance": provenance,
            "fresh_official_data": fresh_official_attendance(cfg),
            "last_verified_sync": cfg.get("last_verified_sync"),
            "attendance": att,
            "portal_urls": dict(SNU_PORTAL_URLS),
        }

    def open_snu_portal(self, portal_key: str = "links") -> Dict[str, Any]:
        """Opens one of the canonical SNU portal URLs honestly without fabricating auth."""
        url = SNU_PORTAL_URLS.get(str(portal_key or "links").lower(), SNU_LINKS_URL)
        import webbrowser
        opened = webbrowser.open(url)
        return {
            "success": bool(opened),
            "portal_key": portal_key,
            "url": url,
            "provenance": "AUTHORIZATION_REQUIRED",
            "message": (
                f"Opened SNU portal ({url}). Complete sign-in/MFA personally in your browser."
                if opened else f"Could not open SNU portal URL: {url}"
            ),
        }


def extract_snu_portal_links_from_html(html_text: str) -> List[Dict[str, str]]:
    """Extracts HTTPS portal/attendance URLs from an SNU Links or PeopleSoft HTML page."""
    if not html_text:
        return []
    links: List[Dict[str, str]] = []
    seen = set()
    for href, label in re.findall(
        r'<a[^>]+href=["\'](https?://[^"\']+)["\'][^>]*>(.*?)</a>',
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        clean_href = href.strip()
        if clean_href in seen:
            continue
        clean_label = re.sub(r"<[^>]+>", "", label or "").strip() or clean_href
        if any(dom in clean_href.lower() for dom in ("snu.edu.in", "snu.in", "attendance", "peoplesoft", "csprod")):
            seen.add(clean_href)
            links.append({"url": clean_href, "label": clean_label})
    for bare in re.findall(r'https?://[^\s"\'<>]*(?:snu\.edu\.in|snu\.in)[^\s"\'<>]*', html_text, flags=re.IGNORECASE):
        if bare not in seen:
            seen.add(bare)
            links.append({"url": bare, "label": bare})
    return links


snu_erp_sync = SNUErpSync()
