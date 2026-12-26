"""Lightweight Win32 window helpers independent of legacy HUD UI."""

from __future__ import annotations

import platform


def get_active_window_info() -> tuple[str, int]:
    """Return (active_window_title, hwnd) on Windows safely."""
    if platform.system() == "Windows":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buff, length + 1)
                return buff.value, int(hwnd)
        except Exception:
            pass
    return "Desktop", 0


def focus_window_by_hwnd(hwnd: int) -> bool:
    """Safely bring the specified window to the foreground."""
    if platform.system() == "Windows" and hwnd > 0:
        try:
            import ctypes

            user32 = ctypes.windll.user32
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
            return True
        except Exception:
            pass
    return False


def raise_existing_workspace_window() -> bool:
    """Restore and focus an existing J.A.R.V.I.S Productivity Workspace window."""
    if platform.system() != "Windows":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        matched = []
        enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, _lp):
            if user32.IsWindowVisible(hwnd):
                ln = user32.GetWindowTextLengthW(hwnd)
                if ln > 0:
                    buf = ctypes.create_unicode_buffer(ln + 1)
                    user32.GetWindowTextW(hwnd, buf, ln + 1)
                    title = buf.value or ""
                    if title.startswith("J.A.R.V.I.S — Productivity Workspace") or title == "J.A.R.V.I.S":
                        matched.append(int(hwnd))
            return True

        user32.EnumWindows(enum_proc(_cb), 0)
        if matched:
            return focus_window_by_hwnd(matched[0])
    except Exception:
        pass
    return False
