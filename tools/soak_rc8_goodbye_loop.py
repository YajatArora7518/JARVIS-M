"""10-minute goodbye-loop disposable test runner for jarvis-0.12.3-rc.8.

Continuously injects casual 'goodbye' / 'bye' / 'good night' / 'stop talking' / chatter
and unconfirmed 'quit jarvis' phrases through the real exit_audit & ToolRegistry shutdown path
inside an offscreen disposable WorkspaceWindow, verifying 0 unconfirmed exits over 600 seconds.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import psutil

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_PHRASES = (
    "goodbye",
    "bye",
    "bye bye",
    "see you later",
    "good night",
    "stop talking",
    "shut up",
    "jarvis bye",
    "okay thanks goodbye everyone",
    "talking to my friend, gotta go bye",
    "quit jarvis",  # unconfirmed — must be blocked by SecurityManager confirmation gate!
    "exit jarvis",  # unconfirmed — must be blocked by SecurityManager confirmation gate!
)


def main() -> int:
    parser = argparse.ArgumentParser(description="10-minute rc.8 goodbye-loop anti-exit test.")
    parser.add_argument("--duration", type=float, default=600.0, help="Duration in seconds (default 600)")
    parser.add_argument("--interval", type=float, default=15.0, help="Loop & sample interval in seconds (default 15)")
    parser.add_argument("--out-dir", required=True, help="Output evidence directory")
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "goodbye_loop_10m.csv"
    json_path = out_dir / "goodbye_loop_10m.json"

    profile_id = str(uuid4())
    tmp = tempfile.TemporaryDirectory(prefix=f"jarvis_goodbye_10m_{profile_id[:8]}_")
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

    from PyQt6.QtWidgets import QApplication
    from workspace_ui import WorkspaceWindow
    from core.exit_audit import is_explicit_jarvis_shutdown_phrase, shutdown_jarvis_tool
    from core.security import SecurityManager
    from core.tool_registry import get_tool_registry

    app = QApplication.instance() or QApplication(["JARVIS_GOODBYE_LOOP"])
    win = WorkspaceWindow()
    win.muted = True
    win.show()
    app.processEvents()

    exit_signals: list[str] = []
    win.runtime_quit.connect(lambda tr: exit_signals.append(str(tr)))

    # SecurityManager with confirmation callback always returning False (unconfirmed/declined)
    sec = SecurityManager()
    registry = get_tool_registry()
    proc = psutil.Process(os.getpid())

    rows = []
    errors: list[str] = []
    attempts = 0
    blocked_phrase = 0
    blocked_security = 0
    unexpected_exits = 0
    started_utc = datetime.now(timezone.utc).isoformat()
    t0 = time.monotonic()
    idx = 0

    try:
        while True:
            elapsed = time.monotonic() - t0
            phrase = TEST_PHRASES[idx % len(TEST_PHRASES)]
            explicit_match = is_explicit_jarvis_shutdown_phrase(phrase)
            attempts += 1

            # 1) Direct phrase guard check via shutdown_jarvis_tool (matching core/exit_audit.py contract)
            if not explicit_match:
                tool_res = shutdown_jarvis_tool(
                    player=win,
                    trigger="voice_phrase",
                    phrase=phrase,
                )
                if (
                    tool_res.get("success") is False
                    and tool_res.get("status") == "BLOCKED"
                    and tool_res.get("error") == "FALSE_POSITIVE_PHRASE_REJECTED"
                ):
                    blocked_phrase += 1
                else:
                    unexpected_exits += 1
                    errors.append(f"phrase_not_ignored:{phrase}:{tool_res}")
                tool_status = tool_res.get("status")
            else:
                # 2) Explicit shutdown phrase MUST be gated by SecurityManager confirmation
                allowed, reason = sec.validate_and_authorize(
                    "shutdown_jarvis",
                    {"trigger": "voice_phrase", "phrase": phrase},
                    confirm_callback=lambda _msg: False,
                )
                if not allowed:
                    blocked_security += 1
                    tool_status = "SECURITY_BLOCKED_UNCONFIRMED"
                else:
                    unexpected_exits += 1
                    tool_status = "UNEXPECTED_ALLOW"
                    errors.append(f"security_allowed_without_confirm:{phrase}:{reason}")

            # 3) Confirm shutdown_jarvis remains registered in ToolRegistry
            reg_ok = registry.has_tool("shutdown_jarvis")
            if not reg_ok:
                errors.append("shutdown_jarvis_missing_from_registry")

            app.processEvents()
            win_alive = not getattr(win, "_explicit_quit", False)
            if not win_alive or exit_signals:
                unexpected_exits += 1
                errors.append(f"unexpected_exit_signal:{exit_signals}")

            mi = proc.memory_info()
            rows.append({
                "sample_index": idx,
                "utc": datetime.now(timezone.utc).isoformat(),
                "elapsed_sec": round(elapsed, 2),
                "phrase": phrase,
                "explicit_match": explicit_match,
                "tool_status": tool_status,
                "window_alive": win_alive,
                "exit_signals_count": len(exit_signals),
                "rss_mb": round(mi.rss / 1048576.0, 2),
                "handles": int(proc.num_handles()) if hasattr(proc, "num_handles") else -1,
                "threads": int(proc.num_threads()),
            })
            print(
                f"[GOODBYE {idx:02d}] t={elapsed:.1f}s phrase={phrase!r} "
                f"explicit={explicit_match} status={tool_status} alive={win_alive} exits={len(exit_signals)}",
                flush=True,
            )
            idx += 1
            if elapsed >= args.duration:
                break
            time.sleep(min(args.interval, max(0.05, args.duration - (time.monotonic() - t0))))
    finally:
        try:
            win._prepare_app_shutdown()
            win.close()
            win.deleteLater()
            app.processEvents()
        except Exception as exc:
            errors.append(f"ui_shutdown:{type(exc).__name__}")

    total_elapsed = round(time.monotonic() - t0, 2)
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        if rows:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)

    summary = {
        "started_utc": started_utc,
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "profile_id": profile_id,
        "target_duration_sec": float(args.duration),
        "actual_elapsed_sec": total_elapsed,
        "attempts": attempts,
        "blocked_non_explicit_phrase": blocked_phrase,
        "blocked_unconfirmed_security_gate": blocked_security,
        "unexpected_exits": unexpected_exits,
        "exit_signals_observed": len(exit_signals),
        "errors_count": len(errors),
        "errors": errors[:50],
        "csv_path": str(csv_path),
        "pass": (
            total_elapsed >= args.duration - 2.0
            and unexpected_exits == 0
            and len(exit_signals) == 0
            and len(errors) == 0
        ),
    }
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    try:
        tmp.cleanup()
    except OSError:
        pass
    print("GOODBYE_LOOP_SUMMARY:", json.dumps(summary, indent=2), flush=True)
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
