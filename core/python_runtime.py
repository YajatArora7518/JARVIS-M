"""Frozen-safe Python interpreter lookup shared across developer, script, and reminder tools."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Optional


def _is_frozen_binary(candidate: str, frozen_exe: str) -> bool:
    if not candidate:
        return True
    try:
        cand = Path(candidate).resolve()
        if not cand.is_file():
            return True
        if frozen_exe:
            fexe = Path(frozen_exe).resolve()
            if cand == fexe or cand.parent == fexe.parent or cand.name.lower() == fexe.name.lower():
                return True
        return "jarvisprivate" in cand.name.lower()
    except OSError:
        return True


def resolve_python_interpreter(*, windowless: bool = False) -> Optional[str]:
    """Return a real Python interpreter path, or None if no Python runtime is available.

    When running inside a frozen PyInstaller executable (`JarvisPrivate.exe`),
    never falls back to `sys.executable`.
    """
    exe = sys.executable or ""
    if not getattr(sys, "frozen", False):
        if exe and os.path.exists(exe) and "jarvisprivate" not in Path(exe).name.lower():
            if windowless and exe.lower().endswith("python.exe"):
                pythonw = exe[:-10] + "pythonw.exe"
                if os.path.exists(pythonw):
                    return pythonw
            return exe

    names = ("pythonw", "python") if windowless else ("python", "pythonw")
    for name in names:
        found = shutil.which(name)
        if found and not _is_frozen_binary(found, exe):
            return found

    base = getattr(sys, "_base_executable", None)
    if isinstance(base, str) and not _is_frozen_binary(base, exe):
        if windowless and base.lower().endswith("python.exe"):
            pw = base[:-10] + "pythonw.exe"
            if os.path.exists(pw) and not _is_frozen_binary(pw, exe):
                return pw
        return base

    return None


def python_missing_error(tool: str = "Python") -> str:
    return (
        f"{tool} could not run because no system Python interpreter was found on PATH. "
        "Install Python 3 or add it to PATH to run scripts locally."
    )
