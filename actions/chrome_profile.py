# actions/chrome_profile.py
# Dedicated Chrome Profile Controller & Local State Resolver for JARVIS

import os
import sys
import json
import re
import subprocess
import shutil
from pathlib import Path
from typing import Dict, Any, List, Optional

from core.verification import verify_app_launched


def redact_secrets(text: str) -> str:
    """Masks sensitive credentials or tokens from text before logging."""
    if not text:
        return ""
    text = re.sub(r'(sk-or-v1-[a-zA-Z0-9]{8})[a-zA-Z0-9]+', r'\1...', text)
    text = re.sub(r'(AIzaSy[a-zA-Z0-9_]{8})[a-zA-Z0-9_]+', r'\1...', text)
    text = re.sub(r'(bearer\s+)[a-zA-Z0-9_\-\.]{15,}', r'\1[REDACTED]', text, flags=re.IGNORECASE)
    return text


def get_chrome_executable() -> Optional[str]:
    """Finds installed Google Chrome binary on Windows dynamically."""
    system_drives = [os.environ.get("SystemDrive", "C:")]
    possible_paths = [
        shutil.which("chrome"),
        shutil.which("chrome.exe"),
    ]

    for drive in system_drives:
        possible_paths.extend([
            rf"{drive}\Program Files\Google\Chrome\Application\chrome.exe",
            rf"{drive}\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            rf"{os.environ.get('LOCALAPPDATA', '')}\Google\Chrome\Application\chrome.exe",
        ])

    for p in possible_paths:
        if p and os.path.exists(p):
            return str(Path(p).resolve())
_CHROME_RUNNING_CACHE = {"value": False, "ts": 0.0}


def is_chrome_running(*, max_age_sec: float = 2.0) -> bool:
    """Checks if chrome.exe is currently running on Windows (fast psutil + short TTL)."""
    import time as _t
    now = _t.monotonic()
    if (now - _CHROME_RUNNING_CACHE["ts"]) < max_age_sec:
        return bool(_CHROME_RUNNING_CACHE["value"])
    running = False
    try:
        import psutil
        running = any((p.info.get("name") or "").lower() == "chrome.exe" for p in psutil.process_iter(["name"]))
    except Exception:
        try:
            output = subprocess.check_output(
                ["tasklist", "/FI", "IMAGENAME eq chrome.exe", "/NH"],
                shell=False, text=True, errors="ignore"
            )
            running = "chrome.exe" in output.lower()
        except Exception:
            running = False
    _CHROME_RUNNING_CACHE["value"] = running
    _CHROME_RUNNING_CACHE["ts"] = now
    return running


def _chrome_user_data_path() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "User Data"


def _chrome_selection_path(jarvis_profile_id: Optional[str] = None) -> Path:
    from core.user_storage import profile_root
    return profile_root(jarvis_profile_id) / "settings" / "chrome_profile.json"


def _read_local_state_profiles() -> List[Dict[str, str]]:
    user_data_path = _chrome_user_data_path()
    if not user_data_path.exists():
        return []
    local_state_file = user_data_path / "Local State"
    try:
        data = json.loads(local_state_file.read_text(encoding="utf-8"))
        info_cache = data["profile"]["info_cache"]
    except (OSError, ValueError, KeyError, TypeError):
        info_cache = {}
    if not isinstance(info_cache, dict):
        info_cache = {}

    found: List[Dict[str, str]] = []
    for directory in sorted(user_data_path.iterdir(), key=lambda d: d.name):
        if not directory.is_dir() or not (directory.name == "Default" or re.fullmatch(r"Profile \d+", directory.name)):
            continue
        info = info_cache.get(directory.name)
        if not isinstance(info, dict) or not info:
            try:
                info = json.loads((directory / "Preferences").read_text(encoding="utf-8")).get("profile", {})
            except (OSError, ValueError, AttributeError):
                continue
        if not isinstance(info, dict):
            continue
        name, gaia, email, gaia_id = (
            str(info.get(k) or "").strip() for k in ("name", "gaia_name", "user_name", "gaia_id")
        )
        found.append({
            "dir_name": directory.name,
            "display_name": name or directory.name,
            "path": str(directory),
            "account_email": email,
            "account_name": gaia,
            "gaia_id": gaia_id,
        })
    return found


def get_selected_chrome_profile(jarvis_profile_id: Optional[str] = None) -> Dict[str, Any]:
    """Returns explicit per-JARVIS-profile Chrome profile binding, if configured."""
    from core.storage_security import safe_read_json
    path = _chrome_selection_path(jarvis_profile_id)
    data = safe_read_json(path, {})
    return data if isinstance(data, dict) else {}


def set_selected_chrome_profile(
    dir_name: str = "",
    account_email: str = "",
    gaia_id: str = "",
    jarvis_profile_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Explicitly binds a single verified Chrome profile using stable browser identifiers."""
    from core.storage_security import atomic_write_json
    resolved = resolve_chrome_profile(
        target_profile_name="",
        profile_dir=dir_name,
        account_email=account_email,
        gaia_id=gaia_id,
        jarvis_profile_id=jarvis_profile_id,
    )
    if not resolved.get("verified"):
        return {
            "success": False,
            "verified": False,
            "error": resolved.get("error") or "Chrome profile selection did not uniquely match.",
        }
    existing = get_selected_chrome_profile(jarvis_profile_id)
    record = {
        "dir_name": resolved.get("dir_name", ""),
        "account_email": resolved.get("account_email", ""),
        "gaia_id": resolved.get("gaia_id", ""),
        "display_name": resolved.get("display_name", ""),
        "account_name": resolved.get("account_name", ""),
    }
    if isinstance(existing.get("roles"), dict) and existing["roles"]:
        record["roles"] = dict(existing["roles"])
    path = _chrome_selection_path(jarvis_profile_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not atomic_write_json(path, record):
        return {"success": False, "verified": False, "error": "Failed to save Chrome profile selection."}
    return {"success": True, "verified": True, **record}


def set_chrome_profile_mapping(
    *,
    personal_dir: str = "",
    personal_email: str = "",
    college_dir: str = "",
    college_email: str = "",
    jarvis_profile_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Persistently maps explicit user-approved Chrome profiles for 'personal' and 'college' roles."""
    from core.storage_security import atomic_write_json

    roles: Dict[str, Dict[str, str]] = {}
    existing = get_selected_chrome_profile(jarvis_profile_id)
    if isinstance(existing.get("roles"), dict):
        roles.update(existing["roles"])

    if personal_dir or personal_email:
        p_res = resolve_chrome_profile("", profile_dir=personal_dir, account_email=personal_email, jarvis_profile_id=jarvis_profile_id)
        if not p_res.get("verified"):
            return {"success": False, "verified": False, "error": p_res.get("error") or "Personal Chrome profile not uniquely resolved."}
        roles["personal"] = {
            "dir_name": p_res["dir_name"],
            "account_email": p_res.get("account_email", ""),
            "gaia_id": p_res.get("gaia_id", ""),
            "display_name": p_res.get("display_name", ""),
            "account_name": p_res.get("account_name", ""),
        }

    if college_dir or college_email:
        c_res = resolve_chrome_profile("", profile_dir=college_dir, account_email=college_email, jarvis_profile_id=jarvis_profile_id)
        if not c_res.get("verified"):
            return {"success": False, "verified": False, "error": c_res.get("error") or "College Chrome profile not uniquely resolved."}
        roles["college"] = {
            "dir_name": c_res["dir_name"],
            "account_email": c_res.get("account_email", ""),
            "gaia_id": c_res.get("gaia_id", ""),
            "display_name": c_res.get("display_name", ""),
            "account_name": c_res.get("account_name", ""),
        }

    primary = roles.get("personal") or {k: existing.get(k, "") for k in ("dir_name", "account_email", "gaia_id", "display_name", "account_name")}
    record = {**primary, "roles": roles}
    path = _chrome_selection_path(jarvis_profile_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not atomic_write_json(path, record):
        return {"success": False, "verified": False, "error": "Failed to save Chrome role mapping."}
    return {"success": True, "verified": True, **record}


def resolve_chrome_profile_for_role(
    role: str = "personal",
    jarvis_profile_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolves explicit saved role ('personal' or 'college') from settings/chrome_profile.json."""
    role_key = (role or "personal").strip().lower()
    sel = get_selected_chrome_profile(jarvis_profile_id)
    roles = sel.get("roles") if isinstance(sel.get("roles"), dict) else {}
    target = roles.get(role_key) if isinstance(roles.get(role_key), dict) else (sel if role_key == "personal" and sel.get("dir_name") else {})
    if target and (target.get("dir_name") or target.get("account_email") or target.get("gaia_id")):
        res = resolve_chrome_profile(
            "",
            profile_dir=str(target.get("dir_name") or ""),
            account_email=str(target.get("account_email") or ""),
            gaia_id=str(target.get("gaia_id") or ""),
            jarvis_profile_id=jarvis_profile_id,
        )
        if res.get("verified"):
            return {**res, "role": role_key, "selection_source": "USER_APPROVED_ROLE_MAPPING"}
    return {
        "verified": False,
        "dir_name": "",
        "display_name": "",
        "path": "",
        "role": role_key,
        "error": f"No explicit Chrome profile mapping configured for role '{role_key}'.",
    }


def clear_selected_chrome_profile(jarvis_profile_id: Optional[str] = None) -> Dict[str, Any]:
    path = _chrome_selection_path(jarvis_profile_id)
    try:
        if path.exists():
            path.unlink()
    except OSError as exc:
        return {"success": False, "error": str(exc)}
    return {"success": True, "cleared": True}


def _selection_matches_candidate(selection: Dict[str, Any], candidate: Dict[str, str]) -> bool:
    sel_dir = str(selection.get("dir_name") or "").strip()
    sel_email = str(selection.get("account_email") or "").strip().lower()
    sel_gaia = str(selection.get("gaia_id") or "").strip()
    if not (sel_dir or sel_email or sel_gaia):
        return False
    if sel_dir and candidate.get("dir_name", "").lower() != sel_dir.lower():
        return False
    if sel_email and candidate.get("account_email", "").lower() != sel_email:
        return False
    if sel_gaia and candidate.get("gaia_id", "") != sel_gaia:
        return False
    return True


def resolve_chrome_profile(
    target_profile_name: str = "",
    *,
    profile_dir: str = "",
    account_email: str = "",
    gaia_id: str = "",
    jarvis_profile_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Dynamically resolves a Chrome profile directory from Chrome's Local State.
    Requires unique resolution by stable browser identifiers (dir_name, user_name/email, gaia_id)
    or explicit per-user selection. Never silently opens another private session when duplicate
    or similar display names exist.
    """
    user_data_path = _chrome_user_data_path()
    if not user_data_path.exists():
        return {
            "verified": False,
            "dir_name": "",
            "display_name": "",
            "path": "",
            "error": "Chrome User Data directory does not exist."
        }

    target_clean = (target_profile_name or "").strip()
    target_lower = target_clean.lower()
    missing = {
        "verified": False,
        "dir_name": "",
        "display_name": "",
        "path": "",
        "error": f"{target_profile_name or profile_dir or account_email or gaia_id or 'Configured'} Chrome profile was not found.",
    }

    profiles = _read_local_state_profiles()
    p_dir = (profile_dir or "").strip().lower()
    p_email = (account_email or "").strip().lower()
    p_gaia = (gaia_id or "").strip()

    # 1. Explicit stable identifier query (directory name, account email, and/or gaia_id)
    if p_dir or p_email or p_gaia:
        exact = []
        for prof in profiles:
            if p_dir and prof["dir_name"].lower() != p_dir:
                continue
            if p_email and prof["account_email"].lower() != p_email:
                continue
            if p_gaia and prof["gaia_id"] != p_gaia:
                continue
            exact.append({"verified": True, **prof, "error": None})
        if len(exact) == 1:
            return exact[0]
        if exact:
            return {
                **missing,
                "status": "AMBIGUOUS_PROFILE",
                "candidates": exact,
                "error": "Multiple Chrome profiles match. Select a unique profile directory, email, or gaia_id.",
            }
        return missing

    if not (target_lower or p_dir or p_email or p_gaia):
        role_prof = resolve_chrome_profile_for_role("personal", jarvis_profile_id=jarvis_profile_id)
        if role_prof.get("verified"):
            return role_prof
        if len(profiles) == 1:
            return {"verified": True, **profiles[0], "error": None}
        if len(profiles) > 1:
            return {
                **missing,
                "status": "AMBIGUOUS_PROFILE",
                "candidates": [{"verified": False, **p, "error": None} for p in profiles],
                "error": "Multiple Chrome profiles exist. Select or map your personal Chrome profile explicitly.",
            }
        return missing

    if not target_lower:
        return missing

    # 2. Target string is a direct email identifier
    if "@" in target_lower:
        matches = [{"verified": True, **prof, "error": None} for prof in profiles if prof["account_email"].lower() == target_lower]
        if len(matches) == 1:
            return matches[0]
        return missing

    # 3. Target string uniquely matches a stable browser identifier (gaia_id or directory name)
    stable_matches = [
        {"verified": True, **prof, "error": None}
        for prof in profiles
        if (prof["gaia_id"] and prof["gaia_id"] == target_clean) or prof["dir_name"].lower() == target_lower
    ]
    if len(stable_matches) == 1:
        return stable_matches[0]

    # 4. Display name matching — refuse silently picking if ambiguous without explicit user selection
    matches = [
        {"verified": True, **prof, "error": None}
        for prof in profiles
        if target_lower in (prof["display_name"].lower(), prof["account_name"].lower(), prof["dir_name"].lower())
    ]
    if len(matches) == 1:
        return matches[0]
    if matches:
        selection = get_selected_chrome_profile(jarvis_profile_id)
        chosen = [m for m in matches if _selection_matches_candidate(selection, m)]
        if len(chosen) == 1:
            return {**chosen[0], "selection_source": "EXPLICIT_USER_SELECTION"}
        return {
            **missing,
            "status": "AMBIGUOUS_PROFILE",
            "candidates": [
                {
                    "dir_name": m["dir_name"],
                    "display_name": m["display_name"],
                    "account_email": m["account_email"],
                    "gaia_id": m["gaia_id"],
                }
                for m in matches
            ],
            "error": "Multiple Chrome profiles match. Select a unique profile directory, email, or gaia_id.",
        }
    return missing


def list_chrome_profiles() -> List[Dict[str, str]]:
    """Discovers available Chrome profiles in User Data including stable identifiers."""
    return _read_local_state_profiles()


PROHIBITED_SCHEMES = [
    "customdesktopapp:", "customdesktopapp://", "ms-windows-store:",
    "whatsapp:", "telegram:", "tg:", "file:", "javascript:", "data:", "vbscript:"
]


def sanitize_web_url(url: str) -> Optional[str]:
    """
    Sanitizes and validates URLs for browser execution.
    - Strips whitespace.
    - Rejects prohibited custom protocol schemes (customdesktopapp, whatsapp, telegram, etc.).
    - Accepts ONLY http:// and https:// schemes.
    - If URL has no scheme, prepends https://.
    Returns clean HTTPS/HTTP URL string or None if invalid/unsafe.
    """
    if not url:
        return None

    url_str = str(url).strip()
    url_lower = url_str.lower()

    # Reject prohibited custom schemes
    for bad in PROHIBITED_SCHEMES:
        if url_lower.startswith(bad) or bad in url_lower:
            return None

    # Check if scheme is present
    if "://" in url_str:
        scheme = url_str.split("://")[0].lower().strip()
        if scheme not in ["http", "https"]:
            return None
    elif ":" in url_str and not url_str.startswith("http"):
        return None
    else:
        url_str = f"https://{url_str}"

    return url_str


def open_url_in_configured_chrome(url: str = "https://www.google.com/") -> Dict[str, Any]:
    """
    Centralized safe launcher for web/social URLs in Google Chrome's configured personal profile.
    - Validates and sanitizes URL (accepts only http:// and https://).
    - Resolves configured profile directory dynamically from Local State info_cache.
    - Launches Chrome via subprocess.Popen without shell invocation or protocol handlers.
    - Never uses --incognito, --guest, Edge, or default browser fallbacks.
    - Returns 'Configured Chrome profile was not found.' if profile resolution fails.
    """
    sanitized = sanitize_web_url(url)
    if not sanitized:
        return {
            "success": False,
            "action": "open",
            "message": "Invalid or unsafe URL scheme rejected.",
            "verified": False
        }

    chrome_bin = get_chrome_executable()
    if not chrome_bin:
        return {
            "success": False,
            "action": "open",
            "message": "Google Chrome executable not found on Windows.",
            "verified": False
        }

    res = resolve_chrome_profile("")
    if not res.get("verified"):
        return {
            "success": False,
            "action": "open",
            "status": res.get("status", "PROFILE_NOT_FOUND"),
            "candidates": res.get("candidates", []),
            "message": res.get("error") if res.get("status") == "AMBIGUOUS_PROFILE" else "Configured Chrome profile was not found.",
            "verified": False
        }

    target_dir = res["dir_name"]
    cmd = [chrome_bin, f"--profile-directory={target_dir}", sanitized]

    try:
        subprocess.Popen(cmd, shell=False)
        return {
            "success": True,
            "action": "open",
            "profile": target_dir,
            "display_name": res["display_name"],
            "url": sanitized,
            "chrome_path": chrome_bin,
            "message": f"Opened {sanitized} in Chrome with profile '{res['display_name']}' ({target_dir}).",
            "verified": True
        }
    except Exception as e:
        return {
            "success": False,
            "action": "open",
            "message": f"Failed to launch Chrome with profile '{target_dir}': {e}",
            "verified": False
        }


def open_url_in_chrome_profile(
    profile_name: str = "",
    url: str = "about:blank",
    *,
    profile_dir: str = "",
    account_email: str = "",
    gaia_id: str = "",
) -> Dict[str, Any]:
    """
    Opens specified URL inside Chrome using the verified profile.
    Strictly forbids Incognito, Guest mode, temporary profile, Edge, or desktop app fallbacks.
    """
    if not profile_name.strip() and not (profile_dir or account_email or gaia_id):
        return open_url_in_configured_chrome(url)

    sanitized = sanitize_web_url(url)
    if not sanitized:
        return {
            "success": False,
            "action": "open",
            "message": "Invalid or unsafe URL scheme rejected.",
            "verified": False
        }

    chrome_bin = get_chrome_executable()
    if not chrome_bin:
        return {
            "success": False,
            "action": "open",
            "message": "Google Chrome executable not found on Windows.",
            "verified": False
        }

    res = resolve_chrome_profile(
        profile_name,
        profile_dir=profile_dir,
        account_email=account_email,
        gaia_id=gaia_id,
    )
    if not res.get("verified"):
        return {
            "success": False,
            "action": "open",
            "status": res.get("status", "PROFILE_NOT_FOUND"),
            "candidates": res.get("candidates", []),
            "message": res.get("error") or f"{profile_name} Chrome profile was not found.",
            "verified": False
        }

    target_dir = res["dir_name"]
    cmd = [chrome_bin, f"--profile-directory={target_dir}", sanitized]

    try:
        subprocess.Popen(cmd, shell=False)
        return {
            "success": True,
            "action": "open",
            "profile": target_dir,
            "display_name": res["display_name"],
            "url": sanitized,
            "chrome_path": chrome_bin,
            "message": f"Opened {sanitized} in Chrome with profile '{res['display_name']}' ({target_dir}).",
            "verified": True
        }
    except Exception as e:
        return {
            "success": False,
            "action": "open",
            "message": f"Failed to launch Chrome with profile '{target_dir}': {e}",
            "verified": False
        }


def check_service_session_health(service_id: str, profile_name: str = "") -> Dict[str, Any]:
    """Report evidence from the existing controlled browser, without opening a tab."""
    s_norm = (service_id or "").lower().strip()
    from actions.browser_automation import browser_automation_engine

    evidence = browser_automation_engine.check_service_auth_sync(s_norm)
    authenticated = evidence.get("authenticated") is True
    return {
        "service": s_norm,
        "status": "AUTHENTICATED" if authenticated else evidence.get("status", "SERVICE_UNAVAILABLE"),
        "authenticated": authenticated,
        "chrome_running": is_chrome_running(),
    }


def _chrome_destination_windows(url: str) -> set[int]:
    from urllib.parse import urlsplit, parse_qs
    import psutil
    from pywinauto import Desktop

    expected = urlsplit(url)
    matches = set()
    for window in Desktop(backend="uia").windows(class_name="Chrome_WidgetWin_1"):
        try:
            if psutil.Process(window.process_id()).name().lower() != "chrome.exe":
                continue
            for edit in window.descendants(title="Address and search bar", control_type="Edit"):
                address = edit.get_value()
                actual = urlsplit(address if "://" in address else "https://" + address)
                same_host = actual.netloc == expected.netloc or (
                    expected.netloc == "www.google.com" and actual.netloc == "google.com"
                )
                if (actual.scheme == expected.scheme and same_host
                        and actual.path.rstrip("/") == expected.path.rstrip("/")
                        and all(parse_qs(actual.query).get(k) == v for k, v in parse_qs(expected.query).items())):
                    matches.add(window.handle)
        except (RuntimeError, OSError, psutil.Error):
            continue
    return matches


def chrome_profile(action: str = "list", profile_name: Optional[str] = None, url: Optional[str] = None, **kwargs) -> Dict[str, Any]:
    action = (action or "list").lower()
    if action == "navigate":
        import time
        from actions.search_preferences import get_search_preferences

        if not get_search_preferences()["browsers"]["chrome"]["enabled"]:
            return {"success": False, "verified": False, "status": "CHROME_DISABLED",
                    "message": "Chrome navigation is disabled in Search Preferences."}

        def observe():
            try:
                return _chrome_destination_windows(url or "")
            except Exception:
                return set()
        receipt = open_url_in_chrome_profile(profile_name or "", url or "")
        if not receipt.get("success"):
            return receipt
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if observe():
                return {**receipt, "status": "DESTINATION_VISIBLE", "verified": True,
                        "message": f"Chrome is displaying {receipt['url']}."}
            time.sleep(0.25)
        return {**receipt, "success": False, "verified": False, "status": "SEARCH_RESULTS_UNVERIFIED",
                "message": "Chrome received the URL. Navigation could not be verified."}
    if action == "list":
        profiles = list_chrome_profiles()
        selected = get_selected_chrome_profile()
        names = [f"{p['display_name']} ({p['dir_name']}{' · ' + p['account_email'] if p.get('account_email') else ''})" for p in profiles]
        return {
            "success": True,
            "action": "list",
            "message": f"Found {len(profiles)} Chrome profiles: {', '.join(names) if names else 'None'}",
            "profiles": profiles,
            "selected": selected,
            "verified": True
        }
    elif action == "select":
        return set_selected_chrome_profile(
            dir_name=str(kwargs.get("profile_dir") or profile_name or ""),
            account_email=str(kwargs.get("account_email") or ""),
            gaia_id=str(kwargs.get("gaia_id") or ""),
        )
    elif action == "selected":
        sel = get_selected_chrome_profile()
        return {"success": True, "action": "selected", "selected": sel, "verified": bool(sel)}
    elif action == "map_roles":
        return set_chrome_profile_mapping(
            personal_dir=str(kwargs.get("personal_dir") or "Default"),
            personal_email=str(kwargs.get("personal_email") or ""),
            college_dir=str(kwargs.get("college_dir") or "Profile 5"),
            college_email=str(kwargs.get("college_email") or ""),
        )
    elif action == "role_mapping":
        sel = get_selected_chrome_profile()
        return {
            "success": True,
            "action": "role_mapping",
            "roles": sel.get("roles", {}),
            "personal": resolve_chrome_profile_for_role("personal"),
            "college": resolve_chrome_profile_for_role("college"),
            "verified": bool(sel.get("roles")),
        }
    elif action == "clear_selection":
        res = clear_selected_chrome_profile()
        return {"success": bool(res.get("success")), "action": "clear_selection", **res, "verified": bool(res.get("success"))}
    elif action == "open":
        p_name = profile_name or ""
        target_url = url or "about:blank"
        return open_url_in_chrome_profile(
            p_name,
            target_url,
            profile_dir=str(kwargs.get("profile_dir") or ""),
            account_email=str(kwargs.get("account_email") or ""),
            gaia_id=str(kwargs.get("gaia_id") or ""),
        )

    return {
        "success": False,
        "action": action,
        "message": f"Unknown action '{action}' for chrome_profile tool.",
        "verified": False
    }
