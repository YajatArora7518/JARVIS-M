# actions/desktop_shortcut.py
# Windows Desktop Shortcut & Icon Manager for JARVIS

import os
import sys
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
ICON_PATH = BASE_DIR / "assets" / "icons" / "jarvis.ico"
SHORTCUT_NAME = "JARVIS Private Beta.lnk"
OBSOLETE_SHORTCUT_NAMES = ("J.A.R.V.I.S.lnk", "JARVIS.lnk")


def _installed_production_exe() -> Optional[Path]:
    local_app = os.environ.get("LOCALAPPDATA", "")
    if not local_app:
        return None
    cand = Path(local_app) / "Programs" / "JARVIS Private Beta" / "JarvisPrivate.exe"
    return cand if cand.is_file() else None


def get_desktop_paths() -> list[Path]:
    """Finds the canonical Windows desktop directory (OneDrive Desktop preferred if redirected)."""
    user_home = Path.home()
    od = user_home / "OneDrive" / "Desktop"
    std = user_home / "Desktop"
    # Never duplicate shortcuts across both Desktop folders when OneDrive Desktop is active.
    if od.exists():
        return [od]
    return [std] if std.exists() else []


def _running_under_test() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("JARVIS_TEST_MODE") == "1")


def setup_desktop_shortcut(action: str = "update", *, desktop_override: Optional[Path] = None, **kwargs) -> Dict[str, Any]:
    """
    Creates or updates the single canonical Windows Desktop shortcut pointing to JARVIS.
    Actions: 'update' | 'create' | 'status'
    Never writes to the real user Desktop during automated tests or smoke isolation.
    """
    from core.smoke_isolation import active
    if active():
        return {"success": False, "verified": False, "tool": "desktop_shortcut", "error": "Isolated desktop required"}

    action = (action or "update").lower().strip()
    if desktop_override is not None:
        desktops = [Path(desktop_override)]
    else:
        if action in ("update", "create") and _running_under_test() and os.environ.get("JARVIS_ALLOW_TEST_SHORTCUT") != "1":
            return {
                "success": False,
                "verified": False,
                "tool": "desktop_shortcut",
                "error": "Refused to mutate real user Desktop during automated tests.",
            }
        desktops = get_desktop_paths()

    if not desktops:
        return {"success": False, "tool": "desktop_shortcut", "result": None, "error": "Desktop directory not found."}

    if not ICON_PATH.exists():
        return {"success": False, "tool": "desktop_shortcut", "result": None, "error": f"Icon file missing at {ICON_PATH}"}

    prod_exe = _installed_production_exe()
    target_bat = BASE_DIR / "start_jarvis.bat"
    target_exe = str(prod_exe) if prod_exe is not None else (shutil_which_jarvis() or str(target_bat))
    work_dir = str(prod_exe.parent) if prod_exe is not None else str(BASE_DIR)
    icon_loc = f"{prod_exe},0" if prod_exe is not None else str(ICON_PATH)

    results = []
    for desktop in desktops:
        desktop.mkdir(parents=True, exist_ok=True)
        shortcut_path = desktop / SHORTCUT_NAME

        if action in ("update", "create"):
            # Clean obsolete duplicate names in the target folder when managing the canonical link.
            for old_name in OBSOLETE_SHORTCUT_NAMES:
                old_p = desktop / old_name
                if old_p.exists():
                    try:
                        old_p.unlink()
                    except OSError:
                        pass
            ps_script = (
                "$WshShell = New-Object -ComObject WScript.Shell; "
                f"$Shortcut = $WshShell.CreateShortcut('{shortcut_path}'); "
                f"$Shortcut.TargetPath = '{target_exe}'; "
                f"$Shortcut.WorkingDirectory = '{work_dir}'; "
                f"$Shortcut.IconLocation = '{icon_loc}'; "
                "$Shortcut.Description = 'JARVIS Private Beta'; "
                "$Shortcut.Save()"
            )
            try:
                subprocess.run(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
                    capture_output=True, text=True, check=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                results.append(str(shortcut_path))
            except Exception as e:
                return {"success": False, "tool": "desktop_shortcut", "result": None, "error": f"Failed PowerShell shortcut creation: {e}"}

        elif action == "status":
            exists = shortcut_path.exists()
            results.append(f"{shortcut_path} ({'EXISTS' if exists else 'MISSING'})")

    return {
        "success": True,
        "tool": "desktop_shortcut",
        "result": f"Desktop shortcut operation '{action}' complete on: {', '.join(results)}",
        "icon_path": icon_loc,
        "target_path": target_exe,
        "shortcut_name": SHORTCUT_NAME,
        "error": None,
    }


def shutil_which_jarvis() -> str | None:
    import shutil
    return shutil.which("jarvis") or shutil.which("jarvis.exe")
