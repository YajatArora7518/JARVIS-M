# actions/reminder.py

import csv
import hashlib
import io
import logging
import shutil
import subprocess
import os
import sys
from datetime import datetime
from xml.sax.saxutils import escape
import uuid
from typing import Dict, Any, Optional

from core.python_runtime import resolve_python_interpreter
from core.reminder_scheduler import get_reminder_scheduler, ReminderItem, ReminderStatus
from core.user_storage import profile_root

logger = logging.getLogger("JARVIS.Reminder")
_SESSION_CREATED_TASKS: set[str] = set()


def cleanup_session_scheduled_tasks() -> int:
    """Remove only Windows Task Scheduler jobs created cleanly during the current session."""
    removed = 0
    for tn in list(_SESSION_CREATED_TASKS):
        if remove_scheduled_task(tn):
            removed += 1
        _SESSION_CREATED_TASKS.discard(tn)
    return removed


def _profile_tag() -> str:
    return hashlib.sha256(str(profile_root()).encode("utf-8")).hexdigest()[:6]


def profile_mutex_name() -> str:
    return f"Local\\JARVIS_PROFILE_{_profile_tag()}"


def remove_scheduled_task(task_name: str) -> bool:
    from core import smoke_isolation
    if smoke_isolation.active() or os.environ.get("JARVIS_RC_INVESTIGATION") == "1":
        return False
    if not task_name:
        return False
    try:
        res = subprocess.run(
            ["schtasks", "/Delete", "/TN", task_name, "/F"],
            capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return res.returncode == 0
    except Exception:
        return False


def cleanup_orphan_scheduled_tasks() -> Dict[str, Any]:
    """List JARVISReminder_* tasks and remove orphans belonging to this profile."""
    try:
        from core.smoke_isolation import active as _smoke_active
        if _smoke_active() or os.environ.get("JARVIS_RC_INVESTIGATION") == "1":
            return {"checked": 0, "removed": 0, "skipped": "smoke_isolation"}
    except Exception as exc:
        logging.getLogger("JARVIS.Reminder").warning("Smoke isolation check failed in cleanup: %s", type(exc).__name__)
        return {"checked": 0, "removed": 0, "skipped": "isolation_error"}
    tag = _profile_tag()
    prefix = f"_{tag}_"
    scheduler = get_reminder_scheduler()
    pending_ids = {
        r.reminder_id.replace("rem_", "")
        for r in scheduler.list_reminders(status=ReminderStatus.PENDING)
    }
    checked = 0
    removed = 0
    try:
        res = subprocess.run(
            ["schtasks", "/Query", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode != 0:
            return {"checked": 0, "removed": 0}
        for row in csv.reader(io.StringIO(res.stdout)):
            if not row:
                continue
            tn = row[0].strip().lstrip("\\")
            if not tn.startswith("JARVISReminder_") or prefix not in tn:
                continue
            checked += 1
            tail = tn.split(prefix, 1)[1]
            if tail not in pending_ids:
                if remove_scheduled_task(tn):
                    removed += 1
        logger.info("[ReminderCleanup] profile_tag=%s checked=%d removed=%d", tag, checked, removed)
    except Exception as exc:
        logger.warning("[ReminderCleanup] scan error: %s", type(exc).__name__)
    return {"checked": checked, "removed": removed}


def _resolve_reminder_runner() -> tuple[Optional[str], bool]:
    """Return (interpreter_path, is_python_interpreter) safe for frozen and source builds."""
    py = resolve_python_interpreter(windowless=True)
    if py:
        return py, True
    ps = shutil.which("powershell.exe") or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return ps, False


def _schedule_reminder(
    parameters: dict,
    response: str | None = None,
    player=None,
    session_memory=None
) -> str:
    """
    Sets a timed reminder using Windows Task Scheduler.

    parameters:
        - date    (str) YYYY-MM-DD
        - time    (str) HH:MM
        - message (str)

    Returns a result string — Live API voices it automatically.
    No edge_speak needed.
    """

    date_str = parameters.get("date")
    time_str = parameters.get("time")
    message  = parameters.get("message", "Reminder")

    if not date_str or not time_str:
        return "I need both a date and a time to set a reminder."

    if os.environ.get("JARVIS_DISABLE_TASK_SCHEDULER") == "1":
        return f"Reminder scheduled in workspace timer for {date_str} {time_str} (OS Task Scheduler disabled)."
    try:
        from core.smoke_isolation import active as _smoke_active
        if _smoke_active() or os.environ.get("JARVIS_RC_INVESTIGATION") == "1":
            return f"Reminder scheduled in workspace timer for {date_str} {time_str} (smoke isolation)."
    except Exception as exc:
        logger.debug("Smoke isolation check in _schedule_reminder: %s", type(exc).__name__)
        return "Task registration blocked because isolation could not be checked."

    try:
        target_dt = datetime.fromisoformat(f"{date_str}T{time_str}")

        if target_dt <= datetime.now():
            return "That time is already in the past."

        rem_id = str(parameters.get("reminder_id") or uuid.uuid4().hex[:8]).replace("rem_", "")
        tag = _profile_tag()
        task_name    = f"JARVISReminder_{target_dt.strftime('%Y%m%d_%H%M%S')}_{tag}_{rem_id}"
        safe_message = str(message).strip()[:1000]
        mutex_name   = profile_mutex_name()

        runner_exe, uses_python = _resolve_reminder_runner()
        if not runner_exe:
            return "I couldn't schedule the reminder because no script runner was found."

        temp_dir      = os.environ.get("TEMP", "C:\\Temp")
        notify_script = os.path.join(temp_dir, f"{task_name}.pyw")
        project_root  = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..")
        )

        script_code = f'''import ctypes, sys, os, subprocess, time
sys.path.insert(0, {project_root!r})
message = {safe_message!r}
task_name = {task_name!r}
profile_mutex = {mutex_name!r}

def _app_is_running():
    try:
        k32 = ctypes.windll.kernel32
        for mname in (profile_mutex, "Global\\\\JARVIS_SINGLE_INSTANCE_MUTEX"):
            h = k32.OpenMutexW(0x00100000, False, mname)
            if h:
                k32.CloseHandle(h)
                return True
    except Exception:
        pass
    return False

try:
    subprocess.run(["schtasks", "/Delete", "/TN", task_name, "/F"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
except Exception:
    pass

if _app_is_running():
    try:
        os.remove(__file__)
    except Exception:
        pass
    raise SystemExit(0)

# Non-Charon SAPI voice output removed (rc.10 Charon-only voice policy).
# Reminder still alerts visibly (popup) and via system chime when JARVIS is closed.
try:
    import winsound
    for freq in [800, 1000, 1200]:
        winsound.Beep(freq, 200)
        time.sleep(0.1)
except Exception:
    pass

try:
    import win32com.client
    win32com.client.Dispatch("WScript.Shell").Popup(message, 15, "JARVIS Reminder", 0x40)
except Exception:
    pass

time.sleep(3)
try:
    os.remove(__file__)
except Exception:
    pass
'''
        if uses_python:
            with open(notify_script, "w", encoding="utf-8") as f:
                f.write(script_code)
            exec_args = f'"{notify_script}"'
        else:
            ps_script = os.path.join(temp_dir, f"{task_name}.ps1")
            ps_msg = safe_message.replace("'", "''")
            ps_code = (
                f"$msg = '{ps_msg}'\n"
                f"$tn = '{task_name}'\n"
                f"$mname = '{mutex_name}'\n"
                "try { schtasks /Delete /TN $tn /F | Out-Null } catch {}\n"
                "$running = $false\n"
                "foreach ($m in @($mname, 'Global\\JARVIS_SINGLE_INSTANCE_MUTEX')) {\n"
                "  try { $mx = [System.Threading.Mutex]::OpenExisting($m); if ($mx) { $mx.Dispose(); $running = $true; break } } catch {}\n"
                "}\n"
                "if (-not $running) {\n"
                "  try { [console]::Beep(800, 200); Start-Sleep -Milliseconds 100; "
                "[console]::Beep(1000, 200); Start-Sleep -Milliseconds 100; "
                "[console]::Beep(1200, 200) } catch {}\n"
                "  try { (New-Object -ComObject WScript.Shell).Popup($msg, 15, 'JARVIS Reminder', 0x40) | Out-Null } catch {}\n"
                "}\n"
                "Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue\n"
            )
            with open(ps_script, "w", encoding="utf-8") as f:
                f.write(ps_code)
            notify_script = ps_script
            exec_args = f'-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{ps_script}"'

        xml_content = f'''<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>JARVIS Reminder: {escape(safe_message)}</Description>
  </RegistrationInfo>
  <Triggers>
    <TimeTrigger>
      <StartBoundary>{target_dt.strftime("%Y-%m-%dT%H:%M:%S")}</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>
  </Triggers>
  <Actions>
    <Exec>
      <Command>{escape(runner_exe)}</Command>
      <Arguments>{escape(exec_args)}</Arguments>
    </Exec>
  </Actions>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <WakeToRun>true</WakeToRun>
    <ExecutionTimeLimit>PT5M</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Principals>
    <Principal>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
</Task>'''

        xml_path = os.path.join(temp_dir, f"{task_name}.xml")
        with open(xml_path, "w", encoding="utf-16") as f:
            f.write(xml_content)

        result = subprocess.run(
            ["schtasks", "/Create", "/TN", task_name, "/XML", xml_path, "/F"],
            capture_output=True, text=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )

        try:
            os.remove(xml_path)
        except Exception:
            pass

        if result.returncode != 0:
            err = result.stderr.strip() or result.stdout.strip()
            print(f"[Reminder] ❌ schtasks failed: {err}")
            try:
                os.remove(notify_script)
            except Exception:
                pass
            return "I couldn't schedule the reminder due to a system error."

        _SESSION_CREATED_TASKS.add(task_name)
        if player:
            player.write_log(f"[reminder] set for {date_str} {time_str}")

        return f"Reminder set for {target_dt.strftime('%B %d at %I:%M %p')}."

    except ValueError:
        return "I couldn't understand that date or time format."

    except Exception as e:
        return f"Something went wrong while scheduling the reminder: {str(e)[:80]}"


def reminder(parameters: dict, response=None, player=None, session_memory=None, **kwargs) -> dict:
    """Primary reminder tool interface: schedules, lists, or cancels reminders with durable persistence."""
    p = dict(parameters or {})
    scheduler = get_reminder_scheduler()

    # 1. Parse natural query if date/time or action not explicitly supplied
    if p.get("action") != "list" and (not p.get("date") or not p.get("time")):
        query = p.get("query", "")
        from core.reminder_parser import parse_reminder_query
        try:
            parsed = parse_reminder_query(query)
            p.update(parsed)
        except ValueError as exc:
            return {"success": False, "verified": False, "requires_details": True, "message": str(exc)}

    action = p.get("action", "set")

    # 2. LIST ACTION: "meri pending reminders bata"
    if action == "list":
        pending = scheduler.list_reminders(status=ReminderStatus.PENDING)
        if not pending:
            return {
                "success": True,
                "verified": True,
                "message": "Aapka koi pending reminder nahi hai, Sir.",
                "reminders": []
            }
        lines = []
        for i, r in enumerate(pending, 1):
            recur_str = f" ({r.recurrence})" if r.recurrence != "none" else ""
            lines.append(f"{i}. '{r.message}' at {r.scheduled_time}{recur_str} [ID: {r.reminder_id}]")
        msg = f"Aapke {len(pending)} pending reminders hain:\n" + "\n".join(lines)
        return {"success": True, "verified": True, "message": msg, "reminders": [r.to_dict() for r in pending]}

    # 3. CANCEL ACTION: "wo reminder cancel kar"
    if action == "cancel":
        target = p.get("reminder_id") or p.get("query") or ""
        cancelled = scheduler.cancel_reminder(target)
        if cancelled:
            msg = f"Reminder '{cancelled.message}' cancel kar diya gaya hai, Sir."
            return {"success": True, "verified": True, "message": msg, "cancelled_id": cancelled.reminder_id}
        return {"success": False, "verified": False, "message": f"Matching reminder '{target}' nahi mila jise cancel kar sakein."}

    # 4. SET ACTION: schedule in durable scheduler + Windows Task Scheduler
    date_str = p.get("date")
    time_str = p.get("time")
    msg_text = p.get("message", "Reminder")
    recurrence = p.get("recurrence", "none")

    try:
        target_dt = datetime.fromisoformat(f"{date_str}T{time_str}")
        durable_item = scheduler.schedule_reminder(
            message=msg_text,
            target_dt=target_dt,
            recurrence=recurrence,
            day_of_week=p.get("day_of_week")
        )
        # Register OS Task Scheduler fallback ONLY for when app is closed (skipped in isolated smoke mode)
        try:
            from core.smoke_isolation import active as _smoke_active
            if not _smoke_active():
                sched_msg = _schedule_reminder({**p, "reminder_id": durable_item.reminder_id}, response=response, player=player, session_memory=session_memory)
                if "Reminder set for" in str(sched_msg):
                    tag = _profile_tag()
                    tn = f"JARVISReminder_{target_dt.strftime('%Y%m%d_%H%M%S')}_{tag}_{durable_item.reminder_id.replace('rem_', '')}"
                    scheduler.set_task_name(durable_item.reminder_id, tn)
        except Exception as os_exc:
            logging.getLogger("JARVIS.Reminder").warning("OS Task Scheduler fallback failed: %s", type(os_exc).__name__)

        recur_info = f" ({recurrence})" if recurrence != "none" else ""
        formatted_msg = f"Reminder set for {target_dt.strftime('%B %d at %I:%M %p')}{recur_info}."
        return {
            "success": True,
            "verified": True,
            "message": formatted_msg,
            "date": date_str,
            "time": time_str,
            "reminder_id": durable_item.reminder_id
        }
    except Exception as e:
        return {"success": False, "verified": False, "message": f"Reminder schedule karne mein error aayi: {str(e)[:80]}"}
