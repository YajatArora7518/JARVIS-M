"""core/app_icons.py
Local vector SVG application icon catalog and HiDPI cache for Pure-White J.A.R.V.I.S.

Provides crisp multi-color local SVG icons (zero runtime network fetches, zero emoji fallbacks)
for workspace navigation sections, Bento cards, connected activity badges, and panel headers.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Dict, Optional

try:
    from PyQt6.QtCore import QRectF, QSize, Qt
    from PyQt6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap, QPixmapCache
    from PyQt6.QtSvg import QSvgRenderer
    _HAS_QT = True
except Exception:  # pragma: no cover - headless/non-Qt environments
    _HAS_QT = False


APP_ICON_FILES: Dict[str, str] = {
    "home": "home.svg",
    "chats": "chats.svg",
    "frames": "frames.svg",
    "boards": "boards.svg",
    "mail": "mail.svg",
    "gmail": "mail.svg",
    "mail_inbox": "mail.svg",
    "email": "mail.svg",
    "calendar": "calendar.svg",
    "tasks": "tasks.svg",
    "todo": "tasks.svg",
    "reminders": "tasks.svg",
    "documents": "documents.svg",
    "document": "documents.svg",
    "pdf_viewer": "documents.svg",
    "datasheet": "documents.svg",
    "notes": "documents.svg",
    "web_studio": "web_studio.svg",
    "web && studio": "web_studio.svg",
    "web & studio": "web_studio.svg",
    "web": "web_studio.svg",
    "web_page": "web_studio.svg",
    "college": "college.svg",
    "college_erp": "college.svg",
    "erp": "college.svg",
    "attendance": "attendance.svg",
    "attendance_status": "attendance.svg",
    "timetable": "timetable.svg",
    "schedule": "timetable.svg",
    "stock": "stock.svg",
    "stock market": "stock.svg",
    "stock_market": "stock.svg",
    "agents": "agents.svg",
    "hermes": "agents.svg",
    "standing_agents": "agents.svg",
    "search": "research.svg",
    "research": "research.svg",
    "deep_research": "research.svg",
    "report": "research.svg",
    "connections": "connections.svg",
    "outbox": "connections.svg",
    "settings": "settings.svg",
    "coding": "coding.svg",
    "coding_workspace": "coding.svg",
    "code_diff": "coding.svg",
    "terminal": "terminal.svg",
    "developer": "coding.svg",
    "whatsapp": "whatsapp.svg",
    "youtube": "youtube.svg",
    "spotify": "spotify.svg",
    "chrome": "chrome.svg",
    "browser": "chrome.svg",
    "briefing": "briefing.svg",
    "morning_briefing": "briefing.svg",
    "daily_briefing": "briefing.svg",
    "system_health": "system_health.svg",
    "laptop": "system_health.svg",
    "screen": "system_health.svg",
    "voice": "voice.svg",
    "tts": "voice.svg",
    "orb": "voice.svg",
    "notifications": "notifications.svg",
    "bell": "notifications.svg",
    "file_manager": "documents.svg",
}

_SECTION_KEYS: Dict[str, str] = {
    "Home": "home",
    "Chats": "chats",
    "Frames": "frames",
    "Boards": "boards",
    "Mail": "mail",
    "Calendar": "calendar",
    "Tasks": "tasks",
    "Documents": "documents",
    "Web && Studio": "web_studio",
    "Web & Studio": "web_studio",
    "College": "college",
    "Stock Market": "stock",
    "Agents": "agents",
    "Search": "research",
    "Connections": "connections",
    "Settings": "settings",
}

_ICON_CACHE: Dict[str, "QIcon"] = {}
_PIXMAP_CACHE: Dict[tuple, "QPixmap"] = {}
_CACHED_APP_ID: Optional[int] = None


def _ensure_cache_app() -> bool:
    global _CACHED_APP_ID
    if not _HAS_QT:
        return False
    inst = QGuiApplication.instance()
    if inst is None:
        _ICON_CACHE.clear()
        _PIXMAP_CACHE.clear()
        _CACHED_APP_ID = None
        return False
    cur_id = id(inst)
    if _CACHED_APP_ID != cur_id:
        _ICON_CACHE.clear()
        _PIXMAP_CACHE.clear()
        _CACHED_APP_ID = cur_id
        try:
            inst.aboutToQuit.connect(lambda: (_ICON_CACHE.clear(), _PIXMAP_CACHE.clear()))
        except Exception:
            pass
    return True


def _assets_apps_dir() -> Path:
    candidates = [
        Path(__file__).resolve().parent.parent / "assets" / "icons" / "apps",
    ]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / "icons" / "apps")
    for cand in candidates:
        if cand.is_dir():
            return cand
    return candidates[0]


def canonical_icon_key(name: str) -> str:
    raw = str(name or "").strip().lower().replace("&&", "&")
    if raw in APP_ICON_FILES:
        return APP_ICON_FILES[raw].rsplit(".", 1)[0]
    cleaned = raw.replace(" ", "_")
    if cleaned in APP_ICON_FILES:
        return APP_ICON_FILES[cleaned].rsplit(".", 1)[0]
    for alias, fname in APP_ICON_FILES.items():
        if alias in raw or alias in cleaned:
            return fname.rsplit(".", 1)[0]
    return "frames"


def get_app_icon_path(name: str) -> Optional[Path]:
    key = canonical_icon_key(name)
    fname = f"{key}.svg"
    path = _assets_apps_dir() / fname
    if path.is_file():
        return path
    fallback = _assets_apps_dir() / "frames.svg"
    return fallback if fallback.is_file() else None


def section_icon_key(section_name: str) -> str:
    return _SECTION_KEYS.get(section_name, canonical_icon_key(section_name))


def _disk_icon_cache_dir() -> Path:
    local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    return local / "JARVIS" / "cache" / "icons_v1"


def get_app_pixmap(name: str, size: int = 18, dpr: Optional[float] = None) -> "QPixmap":
    if not _ensure_cache_app():
        return QPixmap() if _HAS_QT else None  # type: ignore[return-value]
    key = canonical_icon_key(name)
    if dpr is None:
        try:
            scr = QGuiApplication.primaryScreen()
            dpr = float(scr.devicePixelRatio()) if scr is not None else 1.0
        except Exception:
            dpr = 1.0
    dpr = max(1.0, min(3.0, round(float(dpr), 2)))
    cache_key = (key, int(size), dpr)
    cached = _PIXMAP_CACHE.get(cache_key)
    if cached is not None and not cached.isNull():
        return cached

    path = get_app_icon_path(key)
    if path is None:
        return QPixmap()

    px_size = max(1, int(round(size * dpr)))
    # Fast PNG disk cache: avoids 30 synchronous QSvgRenderer calls (~550 ms) on cold/warm boot.
    png_path = _disk_icon_cache_dir() / f"{key}_{px_size}.png"
    try:
        if png_path.is_file() and png_path.stat().st_mtime_ns >= path.stat().st_mtime_ns:
            disk_pm = QPixmap(str(png_path))
            if not disk_pm.isNull():
                disk_pm.setDevicePixelRatio(dpr)
                if len(_PIXMAP_CACHE) > 256:
                    _PIXMAP_CACHE.clear()
                _PIXMAP_CACHE[cache_key] = disk_pm
                return disk_pm
    except Exception:
        pass

    pm = QPixmap(px_size, px_size)
    pm.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(str(path))
    if renderer.isValid():
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        renderer.render(painter, QRectF(0.0, 0.0, float(px_size), float(px_size)))
        painter.end()
        try:
            png_path.parent.mkdir(parents=True, exist_ok=True)
            pm.save(str(png_path), "PNG")
        except Exception:
            pass
        pm.setDevicePixelRatio(dpr)
        if len(_PIXMAP_CACHE) > 256:
            _PIXMAP_CACHE.clear()
        _PIXMAP_CACHE[cache_key] = pm
        return pm
    return QPixmap()


def get_app_icon(name: str, size: int = 18) -> "QIcon":
    if not _ensure_cache_app():
        return QIcon() if _HAS_QT else None  # type: ignore[return-value]
    key = f"{canonical_icon_key(name)}:{int(size)}"
    cached = _ICON_CACHE.get(key)
    if cached is not None and not cached.isNull():
        return cached
    target_dprs = [1.0]
    try:
        scr = QGuiApplication.primaryScreen()
        scr_dpr = max(1.0, min(3.0, round(float(scr.devicePixelRatio()), 2))) if scr is not None else 2.0
    except Exception:
        scr_dpr = 2.0
    if scr_dpr not in target_dprs:
        target_dprs.append(scr_dpr)
    icon = QIcon()
    for dpr in target_dprs:
        pm = get_app_pixmap(name, size=size, dpr=dpr)
        if not pm.isNull():
            icon.addPixmap(pm)
    if icon.isNull():
        path = get_app_icon_path(name)
        if path is not None:
            icon = QIcon(str(path))
    if len(_ICON_CACHE) > 128:
        _ICON_CACHE.clear()
    _ICON_CACHE[key] = icon
    return icon
