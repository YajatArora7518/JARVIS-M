"""Ready-to-run 8-hour idle disposable soak script (DO NOT RUN automatically in rc.8).

Runs WorkspaceWindow + ReminderScheduler + AmbientOrchestrator with NO synthetic voice loop
for 28,800 seconds (8 hours), sampling RSS, Private Bytes, Handles, Threads, CPU every 60s.
Uses a strictly disposable UUID profile, null keyring, and NO real accounts/mic/speakers/cloud.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import psutil

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _private_bytes(proc: psutil.Process) -> int:
    mi = proc.memory_info()
    return int(getattr(mi, "private", getattr(mi, "vms", mi.rss)))


def main() -> int:
    parser = argparse.ArgumentParser(description="8-hour idle disposable JARVIS soak runner.")
    parser.add_argument("--duration", type=float, default=28800.0, help="Duration in seconds (default 28800)")
    parser.add_argument("--interval", type=float, default=60.0, help="Sampling interval in seconds (default 60)")
    parser.add_argument("--out-dir", required=True, help="Output evidence directory")
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "soak_idle_8h.csv"
    json_path = out_dir / "soak_idle_8h.json"

    profile_id = str(uuid4())
    tmp = tempfile.TemporaryDirectory(prefix=f"jarvis_idle_soak_{profile_id[:8]}_")
    iso_root = Path(tmp.name).resolve()

    os.environ["HOME"] = str(iso_root)
    os.environ["USERPROFILE"] = str(iso_root)
    os.environ["LOCALAPPDATA"] = str(iso_root)
    os.environ["APPDATA"] = str(iso_root)
    os.environ["TEMP"] = str(iso_root)
    os.environ["TMP"] = str(iso_root)
    os.environ["JARVIS_PROFILE_ID"] = profile_id
    os.environ["JARVIS_PROFILE_DIR"] = str(iso_root / "JARVIS" / "profiles" / profile_id)
    os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["JARVIS_CLOUD_AI"] = "false"
    os.environ["JARVIS_DISABLE_AUTOSPEAK"] = "1"

    def _audit_guard(event, eargs):
        if event in ("socket.connect", "socket.getaddrinfo"):
            addr = eargs[1] if event == "socket.connect" else eargs
            host = addr[0] if isinstance(addr, tuple) and addr else ""
            if host in ("127.0.0.1", "localhost", "::1", ""):
                return
            raise PermissionError(f"Blocked external socket during disposable soak: {host}")
        if event in ("os.startfile", "os.system"):
            raise PermissionError("Blocked external OS launch during disposable soak")

    sys.addaudithook(_audit_guard)

    errors: list[str] = []
    from PyQt6.QtWidgets import QApplication
    from workspace_ui import WorkspaceWindow
    from core.reminder_scheduler import get_reminder_scheduler
    from agent.ambient_orchestrator import ambient_orchestrator

    app = QApplication.instance() or QApplication(["JARVIS_IDLE_SOAK"])
    win = WorkspaceWindow()
    win.muted = True
    win.show()
    app.processEvents()

    sched = get_reminder_scheduler()
    sched.schedule_reminder(
        message="Disposable idle soak future reminder",
        target_dt=datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(hours=12),
        timezone="Asia/Kolkata",
        reminder_id=f"idle-soak-rem-{profile_id[:8]}",
    )
    sched.start()
    try:
        ambient_orchestrator.start()
    except Exception as exc:
        errors.append(f"ambient_start:{type(exc).__name__}")

    proc = psutil.Process(os.getpid())
    proc.cpu_percent(interval=None)
    samples = []
    started_utc = datetime.now(timezone.utc).isoformat()
    t0 = time.monotonic()
    next_sample = t0
    sample_idx = 0

    try:
        while True:
            now = time.monotonic()
            elapsed = now - t0
            if now >= next_sample or elapsed >= args.duration:
                app.processEvents()
                mi = proc.memory_info()
                sched_alive = bool(getattr(sched, "_running", False) or (getattr(sched, "_thread", None) and sched._thread.is_alive()))
                amb_alive = bool(getattr(ambient_orchestrator, "_running", False))
                row = {
                    "sample_index": sample_idx,
                    "utc": datetime.now(timezone.utc).isoformat(),
                    "elapsed_sec": round(elapsed, 2),
                    "rss_bytes": int(mi.rss),
                    "private_bytes": _private_bytes(proc),
                    "handles": int(proc.num_handles()) if hasattr(proc, "num_handles") else -1,
                    "threads": int(proc.num_threads()),
                    "cpu_pct": round(proc.cpu_percent(interval=None), 2),
                    "scheduler_alive": sched_alive,
                    "ambient_alive": amb_alive,
                    "errors_count": len(errors),
                }
                samples.append(row)
                print(
                    f"[IDLE {sample_idx:03d}] t={row['elapsed_sec']:.1f}s rss={row['rss_bytes']//1048576}MB "
                    f"priv={row['private_bytes']//1048576}MB hnd={row['handles']} thr={row['threads']} "
                    f"cpu={row['cpu_pct']}% errs={len(errors)}",
                    flush=True,
                )
                sample_idx += 1
                next_sample += args.interval
            if elapsed >= args.duration:
                break
            time.sleep(min(1.0, max(0.05, next_sample - time.monotonic())))
    except KeyboardInterrupt:
        errors.append("interrupted")
    finally:
        try:
            ambient_orchestrator.stop()
        except Exception as exc:
            errors.append(f"ambient_stop:{type(exc).__name__}")
        try:
            sched.stop()
        except Exception as exc:
            errors.append(f"sched_stop:{type(exc).__name__}")
        try:
            win._prepare_app_shutdown()
            win.close()
            win.deleteLater()
            app.processEvents()
        except Exception as exc:
            errors.append(f"ui_shutdown:{type(exc).__name__}")

    total_elapsed = round(time.monotonic() - t0, 2)
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        if samples:
            w = csv.DictWriter(fh, fieldnames=list(samples[0].keys()))
            w.writeheader()
            w.writerows(samples)

    first = samples[0] if samples else {}
    last = samples[-1] if samples else {}
    after_120 = [s for s in samples if s["elapsed_sec"] >= 120.0]
    base_s = after_120[0] if after_120 else first
    summary = {
        "started_utc": started_utc,
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "profile_id": profile_id,
        "target_duration_sec": float(args.duration),
        "actual_elapsed_sec": total_elapsed,
        "interval_sec": float(args.interval),
        "sample_count": len(samples),
        "scheduler_enabled": True,
        "ambient_enabled": True,
        "synthetic_voice_enabled": False,
        "private_bytes_first": first.get("private_bytes"),
        "private_bytes_after_120s": base_s.get("private_bytes"),
        "private_bytes_last": last.get("private_bytes"),
        "private_bytes_delta_after_120s": (last.get("private_bytes", 0) - base_s.get("private_bytes", 0)) if base_s and last else 0,
        "handles_first": first.get("handles"),
        "handles_after_120s": base_s.get("handles"),
        "handles_last": last.get("handles"),
        "handles_delta_after_120s": (last.get("handles", 0) - base_s.get("handles", 0)) if base_s and last else 0,
        "threads_first": first.get("threads"),
        "threads_last": last.get("threads"),
        "threads_peak": max((s["threads"] for s in samples), default=0),
        "errors_count": len(errors),
        "errors": errors[:50],
        "csv_path": str(csv_path),
        "pass": (total_elapsed >= args.duration - 2.0 and len(errors) == 0),
    }
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    try:
        tmp.cleanup()
    except OSError:
        pass
    print("IDLE_SOAK_SUMMARY:", json.dumps(summary, indent=2), flush=True)
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
