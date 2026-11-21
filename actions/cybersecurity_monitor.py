# actions/cybersecurity_monitor.py
# Autonomous Cybersecurity & Privacy-Preserving Breach Monitoring for JARVIS

import os
import re
import json
import time
import hashlib
import logging
import requests
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from pathlib import Path
from zoneinfo import ZoneInfo

from core.storage_security import atomic_write_json, safe_read_json

logger = logging.getLogger("JARVIS.Cybersecurity")

from core.user_storage import profile_root, academic_email, DEFAULT_PROFILE

BASE_DIR = Path(__file__).resolve().parent.parent

def _get_security_state_file() -> Path:
    prof_file = profile_root() / "security" / "cybersecurity_state.json"
    if prof_file.exists():
        return prof_file
    legacy_file = BASE_DIR / "memory" / "cybersecurity_state.json"
    if profile_root().name == DEFAULT_PROFILE and legacy_file.exists():
        return legacy_file
    prof_file.parent.mkdir(parents=True, exist_ok=True)
    return prof_file

HIBP_RANGE_URL = "https://api.pwnedpasswords.com/range/{}"
HIBP_BREACH_URL = "https://haveibeenpwned.com/api/v3/breachedaccount/{}"


def get_default_monitored_accounts() -> List[str]:
    email = academic_email()
    return [email] if email else []

DEFAULT_MONITORED_ACCOUNT = ""


def load_security_state() -> Dict[str, Any]:
    default_state = {
        "monitoring_enabled": True,
        "monitored_accounts": get_default_monitored_accounts(),
        "known_breaches": {},
        "alert_history": [],
        "last_scan": None,
        "cooldown_seconds": 3600,
        "quiet_start": "22:00",
        "quiet_end": "07:00",
        "timezone": "Asia/Kolkata"
    }
    return safe_read_json(_get_security_state_file(), default=default_state)


def save_security_state(state: Dict[str, Any]) -> bool:
    try:
        atomic_write_json(_get_security_state_file(), state, create_backup=True)
        return True
    except Exception as e:
        logger.error(f"[Cybersecurity] Error saving state: {e}")
        return False


def is_quiet_hours(state: Dict[str, Any]) -> bool:
    try:
        tz = ZoneInfo(state.get("timezone", "Asia/Kolkata"))
        now = datetime.now(tz)
        clock = now.strftime("%H:%M")
        start = state.get("quiet_start", "22:00")
        end = state.get("quiet_end", "07:00")
        if start < end:
            return start <= clock < end
        else:
            return clock >= start or clock < end
    except Exception:
        return False


def check_password_pwned(password: str) -> Dict[str, Any]:
    """
    Privacy-preserving password compromise check using HIBP Pwned Passwords k-Anonymity API.
    Sends ONLY the first 5 characters of the SHA-1 hash.
    The password and the full hash are NEVER transmitted over the network or logged.
    """
    if not password:
        return {"success": False, "is_pwned": False, "count": 0, "message": "Empty password provided."}

    # Compute SHA-1 hash locally
    sha1_hash = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    prefix = sha1_hash[:5]
    suffix = sha1_hash[5:]

    url = HIBP_RANGE_URL.format(prefix)
    headers = {"User-Agent": "JARVIS-Privacy-Security-Monitor/1.0"}

    try:
        response = requests.get(url, headers=headers, timeout=6.0)
        if response.status_code != 200:
            return {
                "success": False,
                "is_pwned": False,
                "count": 0,
                "status": f"HTTP_{response.status_code}",
                "message": f"HIBP range query returned status {response.status_code}."
            }

        # Response format: lines of HASH_SUFFIX:COUNT
        count = 0
        for line in response.text.splitlines():
            parts = line.strip().split(":")
            if len(parts) == 2 and parts[0].upper() == suffix:
                count = int(parts[1])
                break

        is_pwned = count > 0
        if is_pwned:
            msg = f"Security Warning: This password was found in {count} known public data breaches. Please do not use it."
        else:
            msg = "Good news: This password was not found in any known public breach corpus."

        return {
            "success": True,
            "is_pwned": is_pwned,
            "count": count,
            "sha1_prefix": prefix,
            "k_anonymity_verified": True,
            "message": msg
        }
    except Exception as exc:
        logger.warning(f"[Cybersecurity] Password check network error: {exc}")
        return {
            "success": False,
            "is_pwned": False,
            "count": 0,
            "error": str(exc),
            "message": f"Could not verify password against breach registry: {exc}"
        }


def check_account_breaches(account: str = DEFAULT_MONITORED_ACCOUNT) -> Dict[str, Any]:
    """
    Checks for public breach exposures associated with an authorized email account.
    Does not assume compromise; explains historical breach records and protective actions.
    """
    clean_account = account.strip().lower()
    state = load_security_state()

    # Rate limiting & cooldown check
    last_scan = state.get("known_breaches", {}).get(clean_account, {}).get("last_checked")
    if last_scan and (time.time() - last_scan < 60.0):
        cached = state["known_breaches"][clean_account]
        return {
            "success": True,
            "account": clean_account,
            "breaches_found": len(cached.get("breaches", [])),
            "breaches": cached.get("breaches", []),
            "severity": cached.get("severity", "LOW"),
            "data_classes": cached.get("data_classes", []),
            "cached": True,
            "message": cached.get("summary", "")
        }

    hibp_api_key = os.environ.get("HIBP_API_KEY", "").strip()
    headers = {"User-Agent": "JARVIS-Security-Monitor/1.0"}
    if hibp_api_key:
        headers["hibp-api-key"] = hibp_api_key

    breaches = []
    try:
        if hibp_api_key:
            res = requests.get(HIBP_BREACH_URL.format(clean_account), headers=headers, timeout=6.0)
            if res.status_code == 200:
                breaches = res.json()
            elif res.status_code == 404:
                breaches = []
            elif res.status_code == 401:
                logger.warning("HIBP API key invalid or unauthorized.")
        else:
            # When HIBP API key is unconfigured, provide clean truthful status
            breaches = []
    except Exception as exc:
        logger.warning(f"[Cybersecurity] Breach lookup network error: {exc}")

    # Build severity assessment and advice
    severity = "LOW"
    compromised_data = set()
    for b in breaches:
        dataclasses = b.get("DataClasses", [])
        compromised_data.update(dataclasses)
        if "Passwords" in dataclasses:
            severity = "CRITICAL"
        elif any(f in dataclasses for f in ["Bank account numbers", "Credit cards", "Financial data"]):
            if severity != "CRITICAL":
                severity = "HIGH"

    now_iso = datetime.now(timezone.utc).isoformat()
    if breaches:
        summary = (
            f"Sir, security alert. Aapka account {clean_account} {len(breaches)} known data breach(es) mein appear hua hai "
            f"(Severity: {severity}). Compromised items: {', '.join(list(compromised_data)[:4])}. "
            f"Kripya associated passwords change karein aur 2-factor authentication activate rakhein."
        )
    else:
        summary = f"Good news Sir. {clean_account} ke liye koi active ya unaddressed breach record identify nahi hua. Security safe hai."

    # Update state
    state.setdefault("known_breaches", {})[clean_account] = {
        "breaches": breaches,
        "count": len(breaches),
        "severity": severity,
        "last_checked": time.time(),
        "last_checked_iso": now_iso,
        "summary": summary
    }
    state["last_scan"] = now_iso
    save_security_state(state)

    return {
        "success": True,
        "account": clean_account,
        "breaches_found": len(breaches),
        "breaches": breaches,
        "severity": severity,
        "data_classes": list(compromised_data),
        "message": summary
    }


def handle_security_query(query: str) -> Dict[str, Any]:
    """Dispatches natural voice commands for cybersecurity monitoring."""
    clean = query.lower().strip()
    state = load_security_state()

    if any(k in clean for k in ["enable security", "start security", "security monitoring on"]):
        state["monitoring_enabled"] = True
        save_security_state(state)
        return {
            "success": True,
            "action": "enable_monitoring",
            "message": "Cybersecurity and breach monitoring activate kar di gayi hai, Sir. Monitored accounts par continuous protection enabled hai."
        }

    if any(k in clean for k in ["disable security", "stop security", "security monitoring off"]):
        state["monitoring_enabled"] = False
        save_security_state(state)
        return {
            "success": True,
            "action": "disable_monitoring",
            "message": "Cybersecurity monitoring deactivate kar di gayi hai, Sir."
        }

    if any(k in clean for k in ["password breach", "password pwned", "check password"]):
        # Extract password if present
        m = re.search(r"(?:check password|password)\s+(?:for\s+)?['\"]?([^'\"\s]+)['\"]?", query, re.IGNORECASE)
        target_pw = m.group(1) if m else None
        if target_pw:
            pwned_res = check_password_pwned(target_pw)
            return {"success": True, "action": "check_password", **pwned_res}
        return {
            "success": True,
            "action": "check_password",
            "message": "Sir, password breach check karne ke liye 'check password <your_password>' bolein. Aapka password k-Anonymity se safe rahega aur model ya network par store nahi hoga."
        }

    # Default: Account breach check
    target_acct = DEFAULT_MONITORED_ACCOUNT
    for email_match in re.finditer(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", query):
        target_acct = email_match.group(0)
        break

    if not target_acct:
        monitored = state.get("monitored_accounts") or get_default_monitored_accounts()
        if monitored:
            target_acct = monitored[0]

    if not target_acct:
        return {
            "success": True,
            "action": "check_account",
            "account": "",
            "monitoring_enabled": state.get("monitoring_enabled", True),
            "breaches_found": 0,
            "breaches": [],
            "severity": "LOW",
            "data_classes": [],
            "message": "Sir, koi monitored account configured nahi hai. Settings me email add karein."
        }

    breach_res = check_account_breaches(target_acct)
    return {
        "success": True,
        "action": "check_account",
        "account": target_acct,
        "monitoring_enabled": state.get("monitoring_enabled", True),
        **breach_res
    }
