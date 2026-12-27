"""core/system_intelligence.py
Lightweight real-time hardware telemetry & natural-language diagnostics for JARVIS.

Design rules:
  - Zero permanent background polling (caller invokes snapshot() only while HUD/query active).
  - Uses `psutil` + `nvidia-smi` (RTX 5050 Laptop GPU) directly — zero extra heavy packages.
  - Never fabricates sensor readings: unsupported values return `None` / `"Unavailable"`.
  - Strictly read-only by default (never kills processes or modifies settings).
"""
from __future__ import annotations

import logging
import subprocess
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

import psutil

logger = logging.getLogger("JARVIS.SystemIntelligence")

_CACHE_LOCK = threading.Lock()
_LAST_NET_IO: Optional[Any] = None
_LAST_NET_TS: float = 0.0
_LAST_GPU_DATA: Optional[Dict[str, Any]] = None
_LAST_GPU_TS: float = 0.0
_GPU_TTL_SEC = 2.5
_GPU_FAIL_TTL_SEC = 10.0
_LAST_GPU_OK = False
_LAST_PROCS: Optional[List[Dict[str, Any]]] = None
_LAST_PROCS_TS: float = 0.0
_PROCS_TTL_SEC = 2.5


@dataclass
class HardwareSnapshot:
    timestamp: float
    cpu_percent: float
    per_core_percent: List[float]
    cpu_count_physical: int
    cpu_count_logical: int
    cpu_temp_c: Optional[float]  # Honestly None when Windows doesn't expose thermal zone
    ram_used_gb: float
    ram_total_gb: float
    ram_percent: float
    disk_used_gb: float
    disk_total_gb: float
    disk_percent: float
    battery_percent: Optional[float]
    battery_plugged: Optional[bool]
    net_down_kbps: float
    net_up_kbps: float
    gpu_name: str
    gpu_util_percent: Optional[float]
    gpu_temp_c: Optional[float]
    vram_used_mb: Optional[int]
    vram_total_mb: Optional[int]
    gpu_power_w: Optional[float]
    top_processes: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _probe_nvidia_gpu(*, max_age_sec: float = _GPU_TTL_SEC) -> Dict[str, Any]:
    """Read live NVIDIA GPU metrics via nvidia-smi without allocating GPU memory."""
    global _LAST_GPU_DATA, _LAST_GPU_TS, _LAST_GPU_OK
    now = time.monotonic()
    with _CACHE_LOCK:
        ttl = max_age_sec if _LAST_GPU_OK else max(max_age_sec, _GPU_FAIL_TTL_SEC)
        if _LAST_GPU_DATA is not None and (now - _LAST_GPU_TS) < ttl:
            return dict(_LAST_GPU_DATA)
    data: Dict[str, Any] = {
        "gpu_name": "Unavailable",
        "gpu_util_percent": None,
        "gpu_temp_c": None,
        "vram_used_mb": None,
        "vram_total_mb": None,
        "gpu_power_w": None,
    }
    ok = False
    try:
        res = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total,power.draw",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2.5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode == 0 and res.stdout.strip():
            parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
            if len(parts) >= 6:
                data["gpu_name"] = parts[0] or "NVIDIA GPU"
                data["gpu_util_percent"] = _safe_float(parts[1])
                data["gpu_temp_c"] = _safe_float(parts[2])
                data["vram_used_mb"] = _safe_int(parts[3])
                data["vram_total_mb"] = _safe_int(parts[4])
                data["gpu_power_w"] = _safe_float(parts[5])
                ok = True
    except Exception as exc:
        logger.debug("[SystemIntelligence] nvidia-smi unavailable: %s", type(exc).__name__)
    with _CACHE_LOCK:
        _LAST_GPU_DATA = dict(data)
        _LAST_GPU_TS = time.monotonic()
        _LAST_GPU_OK = ok
    return data


def _safe_float(val: str) -> Optional[float]:
    try:
        return round(float(val), 2)
    except (ValueError, TypeError):
        return None


def _safe_int(val: str) -> Optional[int]:
    try:
        return int(round(float(val)))
    except (ValueError, TypeError):
        return None


def _read_cpu_temp_c() -> Optional[float]:
    """Best-effort CPU temperature; honestly returns None if unsupported on Windows."""
    fn = getattr(psutil, "sensors_temperatures", None)
    if not callable(fn):
        return None
    try:
        temps = fn()
        for entries in (temps or {}).values():
            if entries:
                val = getattr(entries[0], "current", None)
                if isinstance(val, (int, float)) and 0 < val < 130:
                    return round(float(val), 1)
    except Exception:
        pass
    return None


def _read_network_rates_kbps() -> tuple[float, float]:
    global _LAST_NET_IO, _LAST_NET_TS
    now = time.monotonic()
    io = psutil.net_io_counters()
    with _CACHE_LOCK:
        if _LAST_NET_IO is None or _LAST_NET_TS <= 0:
            _LAST_NET_IO = io
            _LAST_NET_TS = now
            return (0.0, 0.0)
        dt = max(0.05, now - _LAST_NET_TS)
        down_kbps = max(0.0, (io.bytes_recv - _LAST_NET_IO.bytes_recv) / 1024.0 / dt)
        up_kbps = max(0.0, (io.bytes_sent - _LAST_NET_IO.bytes_sent) / 1024.0 / dt)
        _LAST_NET_IO = io
        _LAST_NET_TS = now
        return (round(down_kbps, 1), round(up_kbps, 1))


def _top_processes(limit: int = 6, *, max_age_sec: float = _PROCS_TTL_SEC) -> List[Dict[str, Any]]:
    global _LAST_PROCS, _LAST_PROCS_TS
    now = time.monotonic()
    with _CACHE_LOCK:
        if _LAST_PROCS is not None and (now - _LAST_PROCS_TS) < max_age_sec:
            return list(_LAST_PROCS[: max(1, limit)])
    rows: List[Dict[str, Any]] = []
    for proc in psutil.process_iter(["pid", "name", "memory_info", "cpu_percent"]):
        try:
            info = proc.info
            mem = info.get("memory_info")
            rss_mb = round((mem.rss if mem else 0) / (1024 * 1024), 1)
            rows.append({
                "pid": int(info.get("pid") or 0),
                "name": str(info.get("name") or "unknown"),
                "ram_mb": rss_mb,
                "cpu_percent": round(float(info.get("cpu_percent") or 0.0), 1),
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    rows.sort(key=lambda r: r["ram_mb"], reverse=True)
    with _CACHE_LOCK:
        _LAST_PROCS = list(rows[:12])
        _LAST_PROCS_TS = now
    return rows[: max(1, limit)]


def collect_snapshot(*, include_processes: bool = True, process_limit: int = 6) -> HardwareSnapshot:
    """Collect a single live hardware telemetry snapshot (non-blocking, read-only)."""
    per_core = [round(x, 1) for x in psutil.cpu_percent(interval=None, percpu=True)]
    cpu_total = round(sum(per_core) / len(per_core), 1) if per_core else round(float(psutil.cpu_percent(interval=None)), 1)
    vm = psutil.virtual_memory()
    try:
        disk = psutil.disk_usage("C:\\")
        d_used = round(disk.used / (1024 ** 3), 2)
        d_tot = round(disk.total / (1024 ** 3), 2)
        d_pct = round(float(disk.percent), 1)
    except Exception:
        d_used, d_tot, d_pct = 0.0, 0.0, 0.0
    bat = psutil.sensors_battery()
    net_down, net_up = _read_network_rates_kbps()
    gpu = _probe_nvidia_gpu()

    return HardwareSnapshot(
        timestamp=time.time(),
        cpu_percent=cpu_total,
        per_core_percent=per_core,
        cpu_count_physical=int(psutil.cpu_count(logical=False) or 1),
        cpu_count_logical=int(psutil.cpu_count(logical=True) or 1),
        cpu_temp_c=_read_cpu_temp_c(),
        ram_used_gb=round(vm.used / (1024 ** 3), 2),
        ram_total_gb=round(vm.total / (1024 ** 3), 2),
        ram_percent=round(float(vm.percent), 1),
        disk_used_gb=d_used,
        disk_total_gb=d_tot,
        disk_percent=d_pct,
        battery_percent=round(float(bat.percent), 1) if bat else None,
        battery_plugged=bool(bat.power_plugged) if bat else None,
        net_down_kbps=net_down,
        net_up_kbps=net_up,
        gpu_name=str(gpu["gpu_name"]),
        gpu_util_percent=gpu["gpu_util_percent"],
        gpu_temp_c=gpu["gpu_temp_c"],
        vram_used_mb=gpu["vram_used_mb"],
        vram_total_mb=gpu["vram_total_mb"],
        gpu_power_w=gpu["gpu_power_w"],
        top_processes=_top_processes(process_limit) if include_processes else [],
    )


def diagnose_laptop(question: str = "") -> Dict[str, Any]:
    """Answer real hardware/performance questions using live read-only measurements."""
    snap = collect_snapshot(include_processes=True, process_limit=6)
    q = (question or "").strip().lower()
    notes: List[str] = []

    if snap.ram_percent >= 85:
        top = snap.top_processes[0] if snap.top_processes else None
        extra = f" Top consumer: {top['name']} ({top['ram_mb']:.0f} MB)." if top else ""
        notes.append(f"RAM usage is high at {snap.ram_percent}% ({snap.ram_used_gb}/{snap.ram_total_gb} GB).{extra}")
    if snap.cpu_percent >= 80:
        notes.append(f"CPU load is high at {snap.cpu_percent}%.")
    if snap.gpu_temp_c is not None and snap.gpu_temp_c >= 82:
        notes.append(f"GPU temperature is elevated at {snap.gpu_temp_c}°C.")
    if snap.disk_percent >= 90:
        notes.append(f"Storage C: is nearly full ({snap.disk_percent}% used).")

    if "vram" in q:
        if snap.vram_used_mb is not None and snap.vram_total_mb is not None:
            free_mb = snap.vram_total_mb - snap.vram_used_mb
            summary = f"{snap.gpu_name}: {snap.vram_used_mb} MB used / {snap.vram_total_mb} MB total VRAM ({free_mb} MB free)."
        else:
            summary = "VRAM reading is currently Unavailable."
    elif "gpu" in q and ("temp" in q or "hot" in q or "degree" in q):
        summary = (
            f"{snap.gpu_name} temperature is {snap.gpu_temp_c}°C (util {snap.gpu_util_percent}%)."
            if snap.gpu_temp_c is not None
            else "GPU temperature reading is currently Unavailable."
        )
    elif "ram" in q or "memory" in q:
        top_txt = ", ".join(f"{p['name']} ({p['ram_mb']:.0f} MB)" for p in snap.top_processes[:3])
        summary = f"RAM: {snap.ram_used_gb}/{snap.ram_total_gb} GB ({snap.ram_percent}%). Top: {top_txt or 'Unavailable'}."
    else:
        gpu_txt = (
            f"{snap.gpu_name} {snap.gpu_util_percent}% · {snap.gpu_temp_c}°C · {snap.vram_used_mb}/{snap.vram_total_mb} MB VRAM"
            if snap.vram_total_mb is not None
            else "GPU: Unavailable"
        )
        cpu_temp_txt = f"{snap.cpu_temp_c}°C" if snap.cpu_temp_c is not None else "Unavailable"
        bat_txt = (
            f"{snap.battery_percent}% ({'charging' if snap.battery_plugged else 'on battery'})"
            if snap.battery_percent is not None
            else "Unavailable"
        )
        headline = " ".join(notes) if notes else "System load looks healthy right now."
        summary = (
            f"{headline}\n"
            f"CPU: {snap.cpu_percent}% (temp: {cpu_temp_txt}) · RAM: {snap.ram_used_gb}/{snap.ram_total_gb} GB ({snap.ram_percent}%)\n"
            f"{gpu_txt}\n"
            f"Disk C: {snap.disk_used_gb}/{snap.disk_total_gb} GB ({snap.disk_percent}%) · Battery: {bat_txt}"
        )

    return {
        "success": True,
        "read_only": True,
        "summary": summary,
        "bottlenecks": notes,
        "snapshot": snap.to_dict(),
    }
