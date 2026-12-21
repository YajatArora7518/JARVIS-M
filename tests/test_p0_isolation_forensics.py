"""P0-1 regression tests: offline path-resolution isolation and write containment in smoke mode."""
from pathlib import Path
from uuid import uuid4
import json
import os
import subprocess
import sys

import pytest


def test_smoke_guard_blocks_all_writes_and_pathlike_escapes(tmp_path, monkeypatch):
    from core import smoke_isolation as iso

    uid = str(uuid4())
    root = tmp_path / f"jarvis-smoke-{uid}"
    prof = root / "JARVIS" / "profiles" / uid
    prof.mkdir(parents=True)
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir(parents=True)

    monkeypatch.setattr(iso, "_root", root)
    monkeypatch.setattr(iso, "_profile", prof)

    # Writes outside root must be blocked whether passed as str or PathLike.
    with pytest.raises(PermissionError):
        iso.guard("open", (str(outside_dir / "leak.txt"), "w"))
    with pytest.raises(PermissionError):
        iso.guard("open", (outside_dir / "leak_path.txt", "a"))
    with pytest.raises(PermissionError):
        iso.guard("os.mkdir", (outside_dir / "newdir",))
    with pytest.raises(PermissionError):
        iso.guard("os.replace", (root / "ok.tmp", outside_dir / "escaped.json"))
    with pytest.raises(PermissionError):
        iso.guard("os.remove", (outside_dir / "victim.json",))

    # PathLike reads against real default profile / Chrome / OneDrive must also be blocked.
    with pytest.raises(PermissionError):
        iso.guard("open", (tmp_path / "AppData" / "Local" / "JARVIS" / "profiles" / "default" / "mail" / "mail_index.json", "r"))
    with pytest.raises(PermissionError):
        iso.guard("os.listdir", (tmp_path / "Google" / "Chrome" / "User Data",))

    # Writes and reads inside smoke root are permitted.
    iso.guard("open", (prof / "settings" / "profile.json", "w"))
    iso.guard("os.replace", (prof / "settings" / "profile.json.tmp", prof / "settings" / "profile.json"))


def test_profile_listing_and_dynamic_paths_respect_isolation(tmp_path, monkeypatch):
    from core import smoke_isolation as iso
    from core import profile_manager
    from actions import college_erp, browser_automation, computer_control

    uid = str(uuid4())
    root = tmp_path / f"jarvis-smoke-{uid}"
    prof = root / "JARVIS" / "profiles" / uid
    (prof / "settings").mkdir(parents=True)
    (prof / "memory").mkdir(parents=True)
    real_default = tmp_path / "JARVIS" / "profiles" / "default"
    (real_default / "settings").mkdir(parents=True)
    (real_default / "settings" / "profile.json").write_text(json.dumps({"display_name": "REAL_LEAK"}), encoding="utf-8")

    monkeypatch.setenv("LOCALAPPDATA", str(root))
    monkeypatch.setenv("JARVIS_PROFILE_ID", uid)
    monkeypatch.setattr(iso, "_root", root)
    monkeypatch.setattr(iso, "_profile", prof)

    profiles = profile_manager.list_profiles()
    assert len(profiles) == 1
    assert profiles[0]["profile_id"] == uid
    assert profiles[0]["display_name"] != "REAL_LEAK"

    assert str(root) in college_erp._active_erp_user_data_dir()
    assert str(root) in browser_automation._active_jarvis_cdp_dir()

    (prof / "memory" / "long_term.json").write_text(
        json.dumps({"identity": {"name": {"value": "Synthetic Student"}}}),
        encoding="utf-8",
    )
    assert computer_control._user_profile().get("name") == "Synthetic Student"


def test_rc_smoke_subprocess_writes_nothing_outside_smoke_root(tmp_path):
    """Fail if importing/initializing isolated profile storage under active smoke hook attempts external writes."""
    uid = str(uuid4())
    root = tmp_path / f"jarvis-smoke-{uid}"
    prof = root / "JARVIS" / "profiles" / uid
    prof.mkdir(parents=True)
    outside = tmp_path / "outside_escape.txt"
    repo_root = Path(__file__).resolve().parents[1]

    script = (
        "import os, sys\n"
        f"sys.path.insert(0, {str(repo_root)!r})\n"
        "from core import smoke_isolation as iso\n"
        "iso.boot()\n"
        "from core.profile_manager import save_student_profile, get_student_profile\n"
        "save_student_profile('Test User', '2600000001', ['CS101'])\n"
        "assert get_student_profile()['roll_number'] == '2600000001'\n"
        "try:\n"
        f"    open({str(outside)!r}, 'w').write('leak')\n"
        "    raise SystemExit('LEAK_ALLOWED')\n"
        "except PermissionError:\n"
        "    print('WRITE_BLOCKED_OK')\n"
    )
    env = dict(os.environ)
    for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "JARVIS_SMOKE_ROOT"):
        env[k] = str(root)
    env.update(
        {
            "JARVIS_SMOKE_ID": uid,
            "JARVIS_PROFILE_ID": uid,
            "JARVIS_PROFILE_DIR": str(prof),
            "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
        }
    )
    res = subprocess.run(
        [sys.executable, "-B", "-c", script, "--rc-smoke"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert res.returncode == 0, res.stderr + res.stdout
    assert "ISOLATED: no external profile data found" in res.stdout
    assert "WRITE_BLOCKED_OK" in res.stdout
    assert not outside.exists()


def test_reminder_skips_task_scheduler_when_disabled_and_cleans_up_session_tasks(monkeypatch):
    from unittest.mock import patch
    from actions import reminder as rem_mod

    monkeypatch.setenv("JARVIS_DISABLE_TASK_SCHEDULER", "1")
    with patch("actions.reminder.subprocess.run") as mock_run:
        msg = rem_mod._schedule_reminder({"date": "2099-05-01", "time": "10:30", "message": "Disabled test"})
    mock_run.assert_not_called()
    assert "disabled" in msg.lower()

    rem_mod._SESSION_CREATED_TASKS.clear()
    rem_mod._SESSION_CREATED_TASKS.add("JARVISReminder_20990101_000000_test_abc123")
    with patch("actions.reminder.remove_scheduled_task", return_value=True) as mock_rm:
        cleaned = rem_mod.cleanup_session_scheduled_tasks()
    assert cleaned == 1
    mock_rm.assert_called_once_with("JARVISReminder_20990101_000000_test_abc123")
    assert not rem_mod._SESSION_CREATED_TASKS
