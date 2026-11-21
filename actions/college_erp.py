# actions/college_erp.py
# Real Shiv Nadar University ERP Synchronization Engine for JARVIS (https://prodweb.snu.in)

import logging
import time
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from pathlib import Path

logger = logging.getLogger("JARVIS.CollegeERP")

SNU_ERP_URL = "https://prodweb.snu.in"


class SNUErpSync:
    """Read-only synchronization with Shiv Nadar University ERP portal."""

    def __init__(self, erp_url: str = SNU_ERP_URL):
        self.erp_url = erp_url
        self.last_verified_sync: Optional[str] = None

    def sync_erp_data(self, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Attempts to sync attendance, timetable and semester info from SNU ERP.
        If user is not logged in / SSO session expired, returns AUTHORIZATION_REQUIRED
        prompting the user to log in via browser. NEVER bypasses SSO/MFA/CAPTCHA.
        """
        from actions.browser_automation import is_cdp_active, browser_automation_engine
        from actions.college_mode import load_college_config, save_college_config

        if not is_cdp_active():
            return {
                "success": False,
                "status": "AUTHORIZATION_REQUIRED",
                "error": "AUTHORIZATION_REQUIRED",
                "message": f"SNU ERP sync ke liye controlled Chrome browser mein {self.erp_url} par sign in karein.",
                "url": self.erp_url,
                "last_verified_sync": self.last_verified_sync
            }

        async def _check_erp_session():
            page = await browser_automation_engine.get_or_open_page("prodweb.snu.in", self.erp_url)
            current_url = page.url.lower()
            if "login" in current_url or "sso" in current_url or "auth" in current_url:
                return {
                    "authenticated": False,
                    "reason": "SSO_LOGIN_REQUIRED"
                }

            from urllib.parse import urlsplit
            if urlsplit(page.url).hostname == "prodweb.snu.in":
                logout = page.get_by_role("link", name="Logout", exact=True)
                if await logout.count() == 1 and await logout.is_visible():
                    return {"authenticated": True}
            return {
                "authenticated": False,
                "reason": "SESSION_EXPIRED"
            }

        try:
            session_check = browser_automation_engine.run(_check_erp_session(), timeout=8)
        except Exception as e:
            session_check = {"authenticated": False, "reason": str(e)}

        if not session_check.get("authenticated"):
            return {
                "success": False,
                "status": "AUTHORIZATION_REQUIRED",
                "error": "AUTHORIZATION_REQUIRED",
                "message": f"SNU ERP login required. Please log in at {self.erp_url} (SSO/MFA required).",
                "url": self.erp_url,
                "last_verified_sync": self.last_verified_sync
            }

        return {"success": False, "authenticated": True, "status": "DATA_NOT_VERIFIED",
                "message": "ERP session open. Attendance and timetable records have not been verified.",
                "last_verified_sync": self.last_verified_sync}

    def launch_portal_in_browser(self) -> Dict[str, Any]:
        """Launches SNU ERP portal in the user's browser for interactive SSO/MFA sign-in."""
        import webbrowser
        opened = False
        try:
            from actions.browser_control import browser_control
            res = browser_control(action="open_url", url=self.erp_url)
            opened = bool(isinstance(res, dict) and res.get("success"))
        except Exception:
            opened = False
        if not opened:
            try:
                opened = bool(webbrowser.open(self.erp_url))
            except Exception:
                opened = False
        return {
            "success": opened,
            "portal": self.erp_url,
            "message": f"SNU ERP portal ({self.erp_url}) browser mein open ho gaya hai, Boss. Aap personally sign in aur MFA complete karein."
        }

    def get_sync_status(self) -> Dict[str, Any]:
        from actions.college_mode import load_college_config
        cfg = load_college_config()
        last_sync = cfg.get("last_verified_sync") or self.last_verified_sync
        return {
            "portal": self.erp_url,
            "last_verified_sync": last_sync,
            "connected": False, "session_status": "NOT_CHECKED"
        }


snu_erp_sync = SNUErpSync()
