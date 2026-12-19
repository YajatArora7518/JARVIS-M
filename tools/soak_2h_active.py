"""Ready-to-run 2-hour active disposable soak wrapper (DO NOT RUN automatically in rc.8).

Runs tools/soak_rc7_active.py for 7,200 seconds (2 hours) with 60s sampling,
ReminderScheduler, AmbientOrchestrator, and synthetic voice loop ENABLED.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    default_out = ROOT / "evidence_local" / "soak_2h_active"
    out_dir = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else default_out
    cmd = [
        sys.executable,
        "-B",
        str(ROOT / "tools" / "soak_rc7_active.py"),
        "--duration",
        "7200",
        "--interval",
        "60",
        "--out-dir",
        str(out_dir),
    ]
    print("Running 2-hour active soak:", " ".join(cmd), flush=True)
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
