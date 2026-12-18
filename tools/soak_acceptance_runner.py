"""Resumable, isolated soak and under-load shutdown runner for JARVIS candidate binaries.

Usage (full qualifying 7,200s run on a pinned candidate EXE):
    py -B tools/soak_acceptance_runner.py --exe "<path-to-JarvisPrivate.exe>" --duration 7200 --interval 15

For verification or bounded checks:
    py -B tools/soak_acceptance_runner.py --exe "<path-to-JarvisPrivate.exe>" --duration 60 --interval 5
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import psutil


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def query_windows_crash_events(since_utc: datetime, exe_name: str = "JarvisPrivate.exe") -> List[Dict[str, Any]]:
    """Query Windows Application Event Log for Application Error / Hang events mentioning exe_name."""
    if sys.platform != "win32":
        return []
    iso_since = since_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    ps_cmd = (
        f"$since=[DateTime]::Parse('{iso_since}').ToUniversalTime(); "
        "$evts=Get-WinEvent -FilterHashtable @{LogName='Application'; StartTime=$since} -ErrorAction SilentlyContinue "
        "| Where-Object { $_.Id -in 1000,1001,1002 -and $_.Message -match [regex]::Escape('"
        + exe_name.replace("'", "")
        + "') } | Select-Object TimeCreated, Id, ProviderName, LevelDisplayName, Message; "
        "$evts | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=10,
        )
        raw = (proc.stdout or "").strip()
        if not raw:
            return []
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return [parsed]
        return list(parsed) if isinstance(parsed, list) else []
    except Exception as exc:
        return [{"query_error": type(exc).__name__}]


def _proc_snapshot(proc: psutil.Process, expected_create_time: float) -> Dict[str, Any]:
    if not proc.is_running():
        return {"alive": False, "pid": proc.pid, "pid_reused": False}
    try:
        ctime = proc.create_time()
        if abs(ctime - expected_create_time) > 1.5:
            return {"alive": False, "pid": proc.pid, "pid_reused": True, "observed_create_time": ctime}
        mem = proc.memory_info()
        threads = proc.num_threads()
        children = []
        for ch in proc.children(recursive=True):
            try:
                children.append({"pid": ch.pid, "name": ch.name(), "create_time": ch.create_time()})
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return {
            "alive": True,
            "pid": proc.pid,
            "pid_reused": False,
            "create_time": ctime,
            "rss_mb": round(mem.rss / (1024 ** 2), 2),
            "vms_mb": round(mem.vms / (1024 ** 2), 2),
            "threads": threads,
            "child_count": len(children),
            "children": children,
        }
    except (psutil.NoSuchProcess, psutil.AccessDenied) as exc:
        return {"alive": False, "pid": proc.pid, "error": type(exc).__name__}


def run_soak_acceptance(
    exe_path: Path,
    *,
    duration_sec: float = 7200.0,
    interval_sec: float = 15.0,
    report_path: Optional[Path] = None,
    readiness_timeout_sec: float = 20.0,
    extra_env: Optional[Dict[str, str]] = None,
    extra_args: Optional[List[str]] = None,
    interaction_hook: Optional[Callable[[subprocess.Popen, Path], Dict[str, Any]]] = None,
    shutdown_hook: Optional[Callable[[subprocess.Popen, Path], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Launch candidate EXE in isolated LOCALAPPDATA/profile, monitor continuously, and verify exit + parity."""
    exe_path = Path(exe_path).resolve()
    if not exe_path.is_file():
        raise FileNotFoundError(f"Candidate executable not found: {exe_path}")

    sha_before = file_sha256(exe_path)
    started_utc = datetime.now(timezone.utc)
    tmp_dir = tempfile.TemporaryDirectory(prefix="jarvis_soak_iso_")
    try:
        iso_root = Path(tmp_dir.name)
        iso_local = iso_root / "localappdata"
        iso_profile = iso_root / "profile"
        iso_local.mkdir(parents=True, exist_ok=True)
        iso_profile.mkdir(parents=True, exist_ok=True)

        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(iso_local)
        env["JARVIS_PROFILE_DIR"] = str(iso_profile)
        env["JARVIS_DISABLE_AUTOSPEAK"] = "1"
        env.setdefault("QT_QPA_PLATFORM", "windows")
        if extra_env:
            env.update(extra_env)

        cmd = [str(exe_path)] + list(extra_args or [])
        stdout_log = iso_root / "stdout.log"
        stderr_log = iso_root / "stderr.log"

        launch_wall = time.time()
        launch_mono = time.monotonic()
        tracked_descendants: set[tuple[int, float]] = set()
        with stdout_log.open("wb") as out_f, stderr_log.open("wb") as err_f:
            proc = subprocess.Popen(
                cmd,
                cwd=str(exe_path.parent),
                env=env,
                stdout=out_f,
                stderr=err_f,
            )
            try:
                ps_proc = psutil.Process(proc.pid)
                expected_ctime = ps_proc.create_time()
            except psutil.NoSuchProcess:
                ps_proc = None
                expected_ctime = 0.0

            # Wait boundedly for process stability / readiness
            runtime_ready_elapsed_ms: Optional[float] = None
            ready_deadline = time.monotonic() + max(2.0, readiness_timeout_sec)
            while time.monotonic() < ready_deadline:
                if proc.poll() is not None:
                    break
                snap = _proc_snapshot(ps_proc, expected_ctime) if ps_proc is not None else {"alive": False}
                if snap.get("alive") and (time.monotonic() - launch_mono) >= min(2.0, duration_sec * 0.2):
                    runtime_ready_elapsed_ms = round((time.monotonic() - launch_mono) * 1000.0, 2)
                    break
                time.sleep(0.25)

            samples: List[Dict[str, Any]] = []
            gaps: List[Dict[str, Any]] = []
            max_gap_threshold = max(45.0, interval_sec * 2.5)
            soak_start_mono = time.monotonic()
            last_sample_mono = soak_start_mono
            early_exit_code: Optional[int] = proc.poll()
            interrupted = False

            try:
                while early_exit_code is None:
                    now_mono = time.monotonic()
                    elapsed = now_mono - soak_start_mono
                    snap = _proc_snapshot(ps_proc, expected_ctime) if ps_proc is not None else {"alive": False}
                    for ch in snap.get("children") or []:
                        tracked_descendants.add((int(ch["pid"]), round(float(ch.get("create_time", 0.0)), 1)))
                    dt_since_last = now_mono - last_sample_mono
                    if samples and dt_since_last > max_gap_threshold:
                        gaps.append({
                            "sample_index": len(samples),
                            "gap_sec": round(dt_since_last, 2),
                            "threshold_sec": round(max_gap_threshold, 2),
                        })
                    last_sample_mono = now_mono
                    samples.append({
                        "elapsed_sec": round(elapsed, 2),
                        "utc": datetime.now(timezone.utc).isoformat(),
                        **snap,
                    })
                    if not snap.get("alive"):
                        early_exit_code = proc.poll()
                        break
                    if elapsed >= duration_sec:
                        break
                    sleep_for = min(interval_sec, max(0.05, duration_sec - elapsed))
                    time.sleep(sleep_for)
                    early_exit_code = proc.poll()
            except KeyboardInterrupt:
                interrupted = True

            interaction_result: Optional[Dict[str, Any]] = None
            if early_exit_code is None and not interrupted and interaction_hook is not None:
                interaction_result = interaction_hook(proc, iso_root)

            shutdown_result: Optional[Dict[str, Any]] = None
            if proc.poll() is None:
                if shutdown_hook is not None:
                    shutdown_result = shutdown_hook(proc, iso_root)
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=10.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5.0)
                        shutdown_result = shutdown_result or {"forced_kill": True}

            final_exit_code = proc.poll()
            elapsed_total_sec = round(time.monotonic() - soak_start_mono, 2)

            # Orphan check: tracked descendants (by pid+create_time) or processes spawned from this exe path after launch
            orphans: List[Dict[str, Any]] = []
            exe_resolved_lower = str(exe_path).lower()
            for p in psutil.process_iter(["pid", "ppid", "name", "exe", "create_time"]):
                try:
                    if p.pid in (proc.pid, os.getpid()):
                        continue
                    ctime = float(p.info.get("create_time") or 0.0)
                    key = (int(p.pid), round(ctime, 1))
                    p_exe = str(p.info.get("exe") or "").lower()
                    is_child = int(p.info.get("ppid") or -1) == proc.pid or key in tracked_descendants
                    is_same_candidate_bin = bool(p_exe and p_exe == exe_resolved_lower and exe_path.name.lower() != "python.exe" and ctime >= launch_wall - 2.0)
                    if is_child or is_same_candidate_bin:
                        orphans.append({"pid": p.pid, "name": p.info.get("name"), "ppid": p.info.get("ppid")})
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue

        sha_after = file_sha256(exe_path)
        crash_events = query_windows_crash_events(started_utc, exe_name=exe_path.name)

        qualifies_7200s = (
            not interrupted
            and early_exit_code is None
            and elapsed_total_sec >= 7200.0
            and len(gaps) == 0
            and len(orphans) == 0
            and len(crash_events) == 0
            and sha_before == sha_after
        )

        report = {
            "exe_path": str(exe_path),
            "exe_sha256_before": sha_before,
            "exe_sha256_after": sha_after,
            "sha256_unchanged": sha_before == sha_after,
            "isolated_root": str(iso_root),
            "target_duration_sec": float(duration_sec),
            "actual_elapsed_sec": elapsed_total_sec,
            "interval_sec": float(interval_sec),
            "runtime_ready_elapsed_ms": runtime_ready_elapsed_ms,
            "sample_count": len(samples),
            "sample_gaps": gaps,
            "early_exit_code": early_exit_code,
            "final_exit_code": final_exit_code,
            "interrupted": interrupted,
            "qualifies_7200s_soak": qualifies_7200s,
            "soak_status": (
                "COMPLETE_7200S"
                if qualifies_7200s
                else ("INCOMPLETE_BOUNDED_RUN" if elapsed_total_sec < 7200.0 else "FAILED_VERIFICATION")
            ),
            "interaction_result": interaction_result,
            "shutdown_result": shutdown_result,
            "orphans": orphans,
            "windows_crash_events": crash_events,
            "rss_min_mb": min((s["rss_mb"] for s in samples if "rss_mb" in s), default=None),
            "rss_max_mb": max((s["rss_mb"] for s in samples if "rss_mb" in s), default=None),
            "samples": samples,
        }
        if report_path is not None:
            report_path = Path(report_path)
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    finally:
        try:
            tmp_dir.cleanup()
        except OSError:
            pass


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run isolated JARVIS candidate soak & shutdown check.")
    parser.add_argument("--exe", required=True, help="Path to candidate JarvisPrivate.exe")
    parser.add_argument("--duration", type=float, default=7200.0, help="Soak duration seconds (default 7200)")
    parser.add_argument("--interval", type=float, default=15.0, help="Sampling interval seconds (default 15)")
    parser.add_argument("--report", default="docs/evidence/dec18_repair/soak_report.json", help="Output JSON path")
    args = parser.parse_args(argv)

    result = run_soak_acceptance(
        Path(args.exe),
        duration_sec=args.duration,
        interval_sec=args.interval,
        report_path=Path(args.report),
    )
    print(json.dumps({k: v for k, v in result.items() if k != "samples"}, indent=2))
    return 0 if result["sha256_unchanged"] and not result["orphans"] and not result["windows_crash_events"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
