"""core/design_tokens.py
Shared Hedwig-inspired minimal design tokens, appearance modes (Light / Dark / System),
typography resolver, and QSS builder for J.A.R.V.I.S.
"""

from __future__ import annotations

from typing import Dict, Optional

from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root

APPEARANCE_LIGHT = "light"
APPEARANCE_DARK = "dark"
APPEARANCE_SYSTEM = "system"
VALID_APPEARANCES = (APPEARANCE_LIGHT, APPEARANCE_DARK, APPEARANCE_SYSTEM)

LIGHT_PALETTE: Dict[str, str] = {
    "app_bg": "#FAFAFA",
    "canvas_bg": "#FAFAFA",
    "secondary_bg": "#F1F3F5",
    "rail_bg": "#F1F3F5",
    "card_bg": "#FFFFFF",
    "card_border": "#E3E6EB",
    "hover_bg": "#E9ECEF",
    "border": "#E0E3E8",
    "divider": "#E5E7EB",
    "floating_bg": "#202124",
    "floating_border": "#35373C",
    "floating_text": "#F8F9FA",
    "floating_muted": "#9AA0A6",
    "text_primary": "#16181D",
    "text_secondary": "#5F6368",
    "text_placeholder": "#8A9099",
    "selected_bg": "#E8F0FE",
    "selected_text": "#1967D2",
    "accent": "#4285F4",
    "accent_hover": "#3367D6",
    "accent_soft": "#E8F0FE",
    "orb_accent": "#F59E0B",
    "success_bg": "#E6F4EA",
    "success_text": "#137333",
    "warning_bg": "#FEF7E0",
    "warning_text": "#B06000",
    "error_bg": "#FCE8E6",
    "error_text": "#C5221F",
    "error_border": "#FAD2CF",
}

DARK_PALETTE: Dict[str, str] = {
    "app_bg": "#141518",
    "canvas_bg": "#141518",
    "secondary_bg": "#1C1E22",
    "rail_bg": "#181A1E",
    "card_bg": "#202124",
    "card_border": "#303237",
    "hover_bg": "#2A2D33",
    "border": "#2E3136",
    "divider": "#2B2E33",
    "floating_bg": "#202124",
    "floating_border": "#3C4043",
    "floating_text": "#F1F3F4",
    "floating_muted": "#9AA0A6",
    "text_primary": "#F1F3F4",
    "text_secondary": "#9AA0A6",
    "text_placeholder": "#70757A",
    "selected_bg": "#1E314F",
    "selected_text": "#8AB4F8",
    "accent": "#4285F4",
    "accent_hover": "#5A95F5",
    "accent_soft": "#1E314F",
    "orb_accent": "#F59E0B",
    "success_bg": "#163322",
    "success_text": "#81C995",
    "warning_bg": "#3A2B12",
    "warning_text": "#FDD663",
    "error_bg": "#3D1F1D",
    "error_text": "#F28B82",
    "error_border": "#5C2B29",
}

# Backward-compatible module-level reference (defaults to approved Light palette).
PALETTE: Dict[str, str] = dict(LIGHT_PALETTE)

ORB_PALETTE = {
    "idle": ("#FEF3C7", "#F59E0B", "#D97706", "#F59E0B"),
    "error": ("#FEF2F2", "#EF4444", "#B91C1C", "#EF4444"),
    "success": ("#FEF9C3", "#10B981", "#D97706", "#10B981"),
    "speaking": ("#FFFBEB", "#F59E0B", "#EA580C", "#F59E0B"),
    "executing": ("#FFF7ED", "#FB923C", "#D97706", "#EA580C"),
    "cancelled": ("#F1F5F9", "#94A3B8", "#64748B", "#64748B"),
}


def resolve_ui_font_family() -> str:
    """Return Segoe UI Variable or Inter if installed, falling back to Segoe UI."""
    try:
        from PyQt6.QtGui import QFontDatabase, QGuiApplication
        if QGuiApplication.instance() is not None:
            fams = set(QFontDatabase.families())
            for cand in ("Segoe UI Variable", "Segoe UI Variable Text", "Inter", "Segoe UI"):
                if cand in fams:
                    return cand
    except Exception:
        pass
    return "Segoe UI"


def detect_system_dark_mode() -> bool:
    """Detect Windows light/dark app theme preference safely."""
    try:
        import winreg
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(val) == 0
    except Exception:
        return False


def resolve_palette(mode: str = APPEARANCE_LIGHT) -> Dict[str, str]:
    m = (mode or APPEARANCE_LIGHT).strip().lower()
    if m == APPEARANCE_DARK:
        return dict(DARK_PALETTE)
    if m == APPEARANCE_SYSTEM:
        return dict(DARK_PALETTE if detect_system_dark_mode() else LIGHT_PALETTE)
    return dict(LIGHT_PALETTE)


def _appearance_prefs_path():
    return profile_root() / "settings" / "appearance.json"


def load_appearance_prefs() -> Dict[str, object]:
    defaults: Dict[str, object] = {
        "theme": APPEARANCE_LIGHT,
        "reduced_motion": False,
        "show_legacy_orb": False,
        "smart_visibility": True,
    }
    raw = safe_read_json(_appearance_prefs_path(), default={})
    if isinstance(raw, dict):
        theme = str(raw.get("theme") or APPEARANCE_LIGHT).strip().lower()
        if theme in VALID_APPEARANCES:
            defaults["theme"] = theme
        for key in ("reduced_motion", "show_legacy_orb", "smart_visibility"):
            if key in raw:
                defaults[key] = bool(raw[key])
    return defaults


def save_appearance_prefs(prefs: Dict[str, object]) -> Dict[str, object]:
    cur = load_appearance_prefs()
    if "theme" in prefs and str(prefs["theme"]).strip().lower() in VALID_APPEARANCES:
        cur["theme"] = str(prefs["theme"]).strip().lower()
    for key in ("reduced_motion", "show_legacy_orb", "smart_visibility"):
        if key in prefs:
            cur[key] = bool(prefs[key])
    path = _appearance_prefs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, cur)
    return cur


def build_workspace_qss(mode: str = APPEARANCE_LIGHT, font_family: Optional[str] = None) -> str:
    """Build cohesive Hedwig-inspired minimal QSS stylesheet for the chosen appearance."""
    p = resolve_palette(mode)
    ff = font_family or resolve_ui_font_family()
    return f"""
    QMainWindow, QWidget#WorkspaceRoot {{
        background-color: {p['app_bg']};
        color: {p['text_primary']};
        font-family: '{ff}', 'Segoe UI', sans-serif;
        font-size: 9.5pt;
    }}
    QWidget#HeaderChrome {{
        background-color: {p['card_bg']};
        border-bottom: 1px solid {p['border']};
    }}
    QWidget#LeftRail {{
        background-color: {p['rail_bg']};
        border-right: 1px solid {p['border']};
    }}
    QWidget#ChatSidebar {{
        background-color: {p['secondary_bg']};
        border-right: 1px solid {p['border']};
    }}
    QWidget#CenterCanvas, QWidget#ChatFeedHost, QScrollArea#ChatScroll, QWidget#SettingsInner {{
        background-color: {p['canvas_bg']};
    }}
    QWidget#RightFramePane, QWidget#RightFramePane QScrollArea, QWidget#RightFramePane QScrollArea > QWidget > QWidget {{
        background-color: {p['secondary_bg']};
        border-left: 1px solid {p['border']};
    }}
    QLabel#PrivacyIndicator {{
        color: {p['text_secondary']};
        background-color: {p['secondary_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 10px;
        padding: 3px 8px;
        font-size: 8.5pt;
        font-weight: 600;
    }}
    QLabel#ModelWarmupBadge {{
        color: {p['warning_text']};
        background-color: {p['warning_bg']};
        border: 1px solid #FCD34D;
        border-radius: 10px;
        padding: 3px 8px;
        font-size: 8.5pt;
        font-weight: 600;
    }}
    QFrame#WhiteCard, QFrame#ComposerCard, QFrame#InlineFrameCard, QFrame#EmptyStateCard {{
        background-color: {p['card_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 14px;
    }}
    QFrame#UserBubble {{
        background-color: {p['secondary_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 14px;
    }}
    QFrame#AssistantBubble {{
        background-color: {p['card_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 14px;
    }}
    QFrame#WarningBanner {{
        background-color: {p['warning_bg']};
        border: 1px solid #F3D999;
        border-radius: 10px;
    }}
    QLabel {{
        color: {p['text_primary']};
        background: transparent;
    }}
    QLabel#PageTitle {{
        font-size: 16pt;
        font-weight: 700;
        color: {p['text_primary']};
        letter-spacing: -0.2px;
    }}
    QLabel#SectionSubtitle {{
        font-size: 9.2pt;
        color: {p['text_secondary']};
    }}
    QLabel#CardTitleLbl {{
        font-size: 9.8pt;
        font-weight: 600;
        color: {p['text_primary']};
    }}
    QLabel#CardSubLbl {{
        font-size: 8.8pt;
        color: {p['text_secondary']};
    }}
    QLabel#CardMetaLbl {{
        font-size: 8pt;
        color: {p['text_placeholder']};
    }}
    QLabel#StatusBadge {{
        background-color: {p['secondary_bg']};
        color: {p['text_secondary']};
        border: 1px solid {p['card_border']};
        border-radius: 10px;
        padding: 3px 9px;
        font-size: 8.2pt;
        font-weight: 600;
    }}
    QLabel#MutedTag {{
        background-color: {p['secondary_bg']};
        color: {p['text_secondary']};
        border-radius: 6px;
        padding: 2px 6px;
        font-size: 7.8pt;
    }}
    QPushButton {{
        background-color: {p['card_bg']};
        color: {p['text_primary']};
        border: 1px solid {p['card_border']};
        border-radius: 9px;
        padding: 6px 12px;
        font-size: 9pt;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background-color: {p['hover_bg']};
        border-color: {p['accent']};
    }}
    QPushButton:pressed {{
        background-color: {p['selected_bg']};
    }}
    QPushButton:disabled {{
        color: {p['text_placeholder']};
        border-color: {p['border']};
    }}
    QPushButton#PrimaryBtn {{
        background-color: {p['accent']};
        color: #FFFFFF;
        border: 1px solid {p['accent']};
        font-weight: 600;
    }}
    QPushButton#PrimaryBtn:hover {{
        background-color: {p['accent_hover']};
        border-color: {p['accent_hover']};
    }}
    QPushButton#GhostBtn, QPushButton#MiniGhostBtn {{
        background-color: transparent;
        border: 1px solid transparent;
        color: {p['text_secondary']};
        padding: 4px 8px;
        border-radius: 8px;
    }}
    QPushButton#GhostBtn:hover, QPushButton#MiniGhostBtn:hover {{
        background-color: {p['hover_bg']};
        color: {p['text_primary']};
    }}
    QPushButton#ChipBtn {{
        background-color: {p['secondary_bg']};
        color: {p['text_primary']};
        border: 1px solid {p['card_border']};
        border-radius: 14px;
        padding: 5px 11px;
        font-size: 8.6pt;
    }}
    QPushButton#ChipBtn:hover {{
        background-color: {p['selected_bg']};
        border-color: {p['accent']};
        color: {p['selected_text']};
    }}
    QPushButton#RailItem {{
        background-color: transparent;
        color: {p['text_secondary']};
        border: none;
        border-radius: 9px;
        padding: 8px 11px;
        text-align: left;
        font-size: 9.4pt;
        font-weight: 500;
    }}
    QPushButton#RailItem:hover {{
        background-color: {p['hover_bg']};
        color: {p['text_primary']};
    }}
    QPushButton#RailItem[active="true"] {{
        background-color: {p['selected_bg']};
        color: {p['selected_text']};
        font-weight: 600;
    }}
    QLineEdit, QTextEdit, QTextBrowser, QSpinBox, QComboBox {{
        background-color: {p['card_bg']};
        color: {p['text_primary']};
        border: 1px solid {p['card_border']};
        border-radius: 9px;
        padding: 5px 9px;
        selection-background-color: {p['accent']};
        selection-color: #FFFFFF;
    }}
    QLineEdit:focus, QTextEdit:focus, QComboBox:focus {{
        border: 1.5px solid {p['accent']};
    }}
    QLineEdit#GlobalSearchInput {{
        background-color: {p['secondary_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 16px;
        padding: 5px 13px;
    }}
    QListWidget, QTableWidget {{
        background-color: {p['card_bg']};
        color: {p['text_primary']};
        border: 1px solid {p['card_border']};
        border-radius: 11px;
        gridline-color: {p['divider']};
        outline: none;
    }}
    QListWidget::item {{
        padding: 6px 8px;
        border-radius: 7px;
    }}
    QListWidget::item:selected {{
        background-color: {p['selected_bg']};
        color: {p['selected_text']};
    }}
    QHeaderView::section {{
        background-color: {p['secondary_bg']};
        color: {p['text_secondary']};
        border: none;
        border-bottom: 1px solid {p['border']};
        padding: 6px 8px;
        font-size: 8.5pt;
        font-weight: 600;
    }}
    QTabWidget::pane {{
        border: 1px solid {p['card_border']};
        border-radius: 12px;
        background-color: {p['card_bg']};
    }}
    QTabBar::tab {{
        background-color: transparent;
        color: {p['text_secondary']};
        padding: 7px 14px;
        margin-right: 4px;
        border-bottom: 2px solid transparent;
        font-size: 9pt;
        font-weight: 500;
    }}
    QTabBar::tab:selected {{
        color: {p['selected_text']};
        border-bottom: 2px solid {p['accent']};
        font-weight: 600;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {p['border']};
        border-radius: 4px;
        min-height: 24px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {p['text_placeholder']};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """
