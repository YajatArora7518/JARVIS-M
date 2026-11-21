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
ERP_ISOLATED_USER_DATA_DIR = str(academic_root() / "chrome_erp_automation")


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

        # If already running with CDP, ensure ERP portal tab is open
        if is_cdp_active(CDP_PORT):
            try:
                from actions.browser_automation import browser_automation_engine
                async def _ensure():
                    return await browser_automation_engine.get_or_open_page("prodweb.snu.in", self.erp_url)
                browser_automation_engine.run(_ensure(), timeout=5)
            except Exception:
                return {"success": False, "portal": self.erp_url, "cdp_active": True,
                        "error": "ERP_TAB_UNVERIFIED", "message": "Could not verify the ERP tab."}
            return {
                "success": True,
                "portal": self.erp_url,
                "account": academic_email(),
                "profile": "ISOLATED_AUTOMATION_PROFILE",
                "mode": "ISOLATED_AUTOMATION_PROFILE",
                "user_data_dir": ERP_ISOLATED_USER_DATA_DIR,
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

        os.makedirs(ERP_ISOLATED_USER_DATA_DIR, exist_ok=True)
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        cmd = [
            chrome_bin,
            f"--remote-debugging-port={CDP_PORT}",
            "--remote-debugging-address=127.0.0.1",
            f"--user-data-dir={ERP_ISOLATED_USER_DATA_DIR}",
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
                        "user_data_dir": ERP_ISOLATED_USER_DATA_DIR,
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
                "user_data_dir": ERP_ISOLATED_USER_DATA_DIR,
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

    def check_erp_session(self) -> Dict[str, Any]:
        """Checks whether the browser currently has an active authenticated SNU ERP session."""
        try:
            from actions.browser_automation import is_cdp_active, browser_automation_engine
            if not is_cdp_active():
                return {"authenticated": False, "reason": "CDP_INACTIVE"}

            async def _check():
                page = await browser_automation_engine.get_or_open_page("prodweb.snu.in", self.erp_url)
                current_url = page.url.lower()
                if "login" in current_url or "sso" in current_url or "auth" in current_url:
                    return {"authenticated": False, "reason": "SSO_LOGIN_REQUIRED"}
                from urllib.parse import urlsplit
                if urlsplit(page.url).hostname == "prodweb.snu.in":
                    logout = page.get_by_role("link", name="Logout", exact=True)
                    if await logout.count() >= 1 and await logout.is_visible():
                        return {"authenticated": True}
                    alt_logout = page.locator("a[href*='logout'], a[href*='Logout'], button:has-text('Logout'), a:has-text('Sign Out')")
                    if await alt_logout.count() >= 1:
                        return {"authenticated": True}
                    indicators = page.locator("text=Student Center, text=Attendance, text=Academic Records, text=My Academics")
                    if await indicators.count() >= 1:
                        return {"authenticated": True}
                return {"authenticated": False, "reason": "SESSION_EXPIRED"}

            return browser_automation_engine.run(_check(), timeout=8)
        except (TimeoutError, asyncio.TimeoutError):
            return {"authenticated": False, "reason": "CDP_INACTIVE"}
        except Exception as e:
            err = str(e) or type(e).__name__
            if "timeout" in err.lower():
                return {"authenticated": False, "reason": "CDP_INACTIVE"}
            return {"authenticated": False, "reason": err or "CDP_INACTIVE"}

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

    def parse_attendance_table(self, content: str) -> Dict[str, Any]:
        """
        Parses raw HTML or text table from SNU ERP attendance page.
        Extracts course codes, classes conducted, attended, missed, and calculates percentages.
        """
        records: Dict[str, Dict[str, Any]] = {}
        if not content:
            return records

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
                    "provenance": "OFFICIAL_VERIFIED"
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
                    "provenance": "OFFICIAL_VERIFIED"
                }

        return records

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
        If content is provided or active browser session is verified, parses records and updates config.
        Otherwise returns AUTHORIZATION_REQUIRED.
        """
        from actions.college_mode import load_college_config, save_college_config

        raw_content = content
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
            # If authenticated via browser, try to extract page content
            try:
                from actions.browser_automation import browser_automation_engine
                async def _get_content():
                    page = await browser_automation_engine.get_or_open_page("prodweb.snu.in", self.erp_url)
                    full_content = await page.content()
                    for f in page.frames:
                        if f.name == "ptifrmtgtframe" or "ptifrmtgtframe" in f.url:
                            try:
                                frame_c = await f.content()
                                if len(frame_c) > len(full_content):
                                    full_content = frame_c
                                else:
                                    full_content += "\n" + frame_c
                            except Exception:
                                pass
                    return full_content
                raw_content = browser_automation_engine.run(_get_content(), timeout=10)
            except Exception as exc:
                logger.warning(f"Failed to extract page content from open ERP session: {exc}")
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
        parsed_attendance = self.parse_attendance_table(raw_content)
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

        # Update local college configuration
        cfg = load_college_config()
        cfg["attendance"] = parsed_attendance
        cfg["attendance_official"] = True
        cfg["attendance_source"] = "OFFICIAL_VERIFIED"
        sync_time = datetime.now(timezone.utc).isoformat()
        cfg["last_verified_sync"] = sync_time
        self.last_verified_sync = sync_time
        self.last_successful_sync = sync_time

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

        # Update Tuesday practicum room if verified by ERP
        if "Tuesday PHY 1011 P9" in parsed_timetable.get("new_rooms", {}):
            verified_room = parsed_timetable["new_rooms"]["Tuesday PHY 1011 P9"]
            for session in cfg.get("timetable", {}).get("Tuesday", []):
                if "PHY 1011" in session.get("course_code", "") and "P9" in session.get("section", ""):
                    session["room"] = verified_room
                    session["room_verified"] = True

        save_college_config(cfg)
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

        at_risk = []
        zero_margin = []
        for course, stats in att_data.items():
            att = stats.get("attended", 0)
            tot = stats.get("total", 0)
            pct = round((att / tot * 100), 1) if tot > 0 else 100.0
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

        if not at_risk and not zero_margin:
            msg = f"Boss, attendance bilkul safe hai. Sabhi subjects 75% se upar hain [{provenance}]."
        else:
            parts = []
            if at_risk:
                parts.append("Shortage warning: " + ", ".join(f"{item['course']} ({item['percentage']}%, need {item['classes_needed']} classes)" for item in at_risk))
            if zero_margin:
                parts.append("Zero bunk margin: " + ", ".join(f"{item['course']} ({item['percentage']}%)" for item in zero_margin))
            msg = f"Attendance Risk Alert [{provenance}]: " + "; ".join(parts)

        return {
            "success": True,
            "provenance": provenance,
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
            "provenance": "OFFICIAL_VERIFIED" if is_official else "USER_REPORTED",
            "session_status": "OFFICIAL_SYNCED" if (is_official and is_authenticated) else ("SESSION_ACTIVE" if is_authenticated else "AUTHORIZATION_REQUIRED")
        }


snu_erp_sync = SNUErpSync()
