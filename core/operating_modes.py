"""core/operating_modes.py
Lightweight 4-mode coordinator for JARVIS (Normal / Technical / Study / Core).

All modes share the exact same AI, voice, telemetry, and settings singletons —
switching modes never spawns duplicate processes, AI calls, or idle timers.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

MODE_NORMAL = "normal"
MODE_TECHNICAL = "technical"
MODE_STUDY = "study"
MODE_CORE = "core"
VALID_OPERATING_MODES = (MODE_NORMAL, MODE_TECHNICAL, MODE_STUDY, MODE_CORE)


@dataclass(frozen=True)
class ModeDescriptor:
    mode_id: str
    label: str
    accent_hex: str
    description: str
    shows_hud: bool


MODE_SPECS: Dict[str, ModeDescriptor] = {
    MODE_NORMAL: ModeDescriptor(
        mode_id=MODE_NORMAL,
        label="Normal",
        accent_hex="#8475BA",
        description="Aurora Glass v4 everyday assistant, chat & desktop automation",
        shows_hud=False,
    ),
    MODE_TECHNICAL: ModeDescriptor(
        mode_id=MODE_TECHNICAL,
        label="Technical",
        accent_hex="#6D5CA8",
        description="Technical HUD overlay, visual diagrams & live diagnostics",
        shows_hud=True,
    ),
    MODE_STUDY: ModeDescriptor(
        mode_id=MODE_STUDY,
        label="Study",
        accent_hex="#2563EB",
        description="Step-by-step academic explanations, diagrams & coding tutor",
        shows_hud=True,
    ),
    MODE_CORE: ModeDescriptor(
        mode_id=MODE_CORE,
        label="Core",
        accent_hex="#DC2626",
        description="Real-time hardware telemetry, performance diagnostics (subtle red accent)",
        shows_hud=True,
    ),
}


class OperatingModeManager:
    """Thread-safe operating mode state with lightweight observer callbacks."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._current = MODE_NORMAL
        self._listeners: List[Callable[[str, ModeDescriptor], None]] = []

    def current(self) -> str:
        with self._lock:
            return self._current

    def spec(self, mode_id: Optional[str] = None) -> ModeDescriptor:
        mid = (mode_id or self.current()).strip().lower()
        return MODE_SPECS.get(mid, MODE_SPECS[MODE_NORMAL])

    def set_mode(self, mode_id: str) -> ModeDescriptor:
        mid = (mode_id or "").strip().lower()
        if mid not in MODE_SPECS:
            raise ValueError(f"Unknown operating mode: {mode_id!r}")
        with self._lock:
            self._current = mid
            listeners = list(self._listeners)
            spec = MODE_SPECS[mid]
        for cb in listeners:
            try:
                cb(mid, spec)
            except Exception:
                pass
        return spec

    def add_listener(self, cb: Callable[[str, ModeDescriptor], None]) -> None:
        with self._lock:
            if cb not in self._listeners:
                self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[str, ModeDescriptor], None]) -> None:
        with self._lock:
            if cb in self._listeners:
                self._listeners.remove(cb)


_GLOBAL_MODE_MGR: Optional[OperatingModeManager] = None
_LOCK = threading.Lock()


def get_operating_mode_manager() -> OperatingModeManager:
    global _GLOBAL_MODE_MGR
    with _LOCK:
        if _GLOBAL_MODE_MGR is None:
            _GLOBAL_MODE_MGR = OperatingModeManager()
        return _GLOBAL_MODE_MGR
