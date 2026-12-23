"""core/design_tokens.py
Shared Hedwig / VoiceOS minimal design tokens, appearance modes (Light / Dark / System),
cached typography resolver, and rounded square-free QSS builder for J.A.R.V.I.S.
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
    "app_bg": "#FFFFFF",
    "canvas_bg": "#FFFFFF",
    "secondary_bg": "#F6F8FB",
    "rail_bg": "#F3F6FA",
    "card_bg": "#FFFFFF",
    "card_hover": "#F8FAFE",
    "card_border": "#E5EAF0",
    "hover_bg": "#E9EEF5",
    "border": "#E4E8EE",
    "divider": "#ECF0F5",
    "floating_bg": "#1C1F26",
    "floating_border": "#323742",
    "floating_text": "#F8F9FA",
    "floating_muted": "#9AA3B2",
    "text_primary": "#111827",
    "text_secondary": "#667085",
    "text_placeholder": "#98A2B3",
    "selected_bg": "#E4EFFE",
    "selected_text": "#1D63ED",
    "accent": "#2563EB",
    "accent_hover": "#1D4ED8",
    "accent_soft": "#EBF3FF",
    "orb_accent": "#F59E0B",
    "success_bg": "#E7F7EE",
    "success_text": "#12804A",
    "warning_bg": "#FEF7E0",
    "warning_text": "#B06000",
    "error_bg": "#FDECEC",
    "error_text": "#C5221F",
    "error_border": "#FAD2CF",
}

DARK_PALETTE: Dict[str, str] = {
    "app_bg": "#111318",
    "canvas_bg": "#111318",
    "secondary_bg": "#171A21",
    "rail_bg": "#15181E",
    "card_bg": "#1B1F27",
    "card_hover": "#222732",
    "card_border": "#2A303C",
    "hover_bg": "#262B36",
    "border": "#272C36",
    "divider": "#232832",
    "floating_bg": "#1C1F26",
    "floating_border": "#343A46",
    "floating_text": "#F3F4F6",
    "floating_muted": "#9AA3B2",
    "text_primary": "#F3F4F6",
    "text_secondary": "#9CA3AF",
    "text_placeholder": "#6B7280",
    "selected_bg": "#1D2F52",
    "selected_text": "#93C5FD",
    "accent": "#3B82F6",
    "accent_hover": "#2563EB",
    "accent_soft": "#1C2942",
    "orb_accent": "#F59E0B",
    "success_bg": "#143022",
    "success_text": "#6EE7A8",
    "warning_bg": "#3A2B12",
    "warning_text": "#FCD34D",
    "error_bg": "#3A1E1E",
    "error_text": "#FCA5A5",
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

_CACHED_FONT_FAMILY: Optional[str] = None


def resolve_ui_font_family() -> str:
    """Return Segoe UI Variable or Inter if installed, falling back to Segoe UI (cached)."""
    global _CACHED_FONT_FAMILY
    if _CACHED_FONT_FAMILY:
        return _CACHED_FONT_FAMILY
    try:
        from PyQt6.QtGui import QFontDatabase, QGuiApplication
        if QGuiApplication.instance() is not None:
            fams = set(QFontDatabase.families())
            for cand in ("Segoe UI Variable", "Segoe UI Variable Text", "Inter", "Segoe UI"):
                if cand in fams:
                    _CACHED_FONT_FAMILY = cand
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
    """Build cohesive, soft-rounded, zero-square-feel QSS for the chosen appearance."""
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
        background-color: {p['canvas_bg']};
        border-bottom: 1px solid {p['divider']};
    }}
    QWidget#HeaderChrome[minimal="true"] {{
        background-color: {p['canvas_bg']};
        border-bottom: none;
    }}
    QWidget#LeftRail {{
        background-color: {p['rail_bg']};
        border-right: 1px solid {p['divider']};
    }}
    QWidget#ChatSidebar {{
        background-color: {p['secondary_bg']};
        border-right: 1px solid {p['divider']};
    }}
    QWidget#CenterCanvas, QWidget#ChatFeedHost, QScrollArea#ChatScroll, QWidget#SettingsInner {{
        background-color: {p['canvas_bg']};
        border: none;
    }}
    QScrollArea#RailScroll {{
        background-color: {p['rail_bg']};
        border: none;
    }}
    QWidget#RightFramePane, QWidget#RightFramePane QScrollArea, QWidget#RightFramePane QScrollArea > QWidget > QWidget {{
        background-color: {p['secondary_bg']};
        border-left: 1px solid {p['divider']};
    }}
    QLabel#BrandTitle {{
        font-size: 14.5pt;
        font-weight: 700;
        color: {p['text_primary']};
        letter-spacing: 0.3px;
    }}
    QLabel#BrandSub {{
        font-size: 9pt;
        color: {p['text_secondary']};
    }}
    QLabel#HeroTitle {{
        font-size: 36pt;
        font-weight: 700;
        color: {p['text_primary']};
        letter-spacing: -0.9px;
    }}
    QLabel#HeroSubtitle {{
        font-size: 14pt;
        color: {p['text_secondary']};
    }}
    QLabel#SectionHeaderLbl {{
        font-size: 13.5pt;
        font-weight: 700;
        color: {p['text_primary']};
    }}
    QLabel#PrivacyIndicator {{
        color: {p['text_secondary']};
        background-color: {p['secondary_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 12px;
        padding: 3px 10px;
        font-size: 8.2pt;
        font-weight: 600;
    }}
    QLabel#ModelWarmupBadge {{
        color: {p['warning_text']};
        background-color: {p['warning_bg']};
        border: 1px solid #FCD34D;
        border-radius: 12px;
        padding: 3px 10px;
        font-size: 8.2pt;
        font-weight: 600;
    }}
    QFrame#WhiteCard, QFrame#InlineFrameCard, QFrame#EmptyStateCard {{
        background-color: {p['card_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 18px;
    }}
    QFrame#QuickActionCard {{
        background-color: {p['card_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 22px;
    }}
    QFrame#QuickActionCard:hover {{
        background-color: {p['card_hover']};
        border: 1.5px solid {p['accent']};
    }}
    QLabel#QuickActionIconBadge {{
        background-color: {p['accent_soft']};
        color: {p['accent']};
        border-radius: 16px;
        font-size: 14pt;
        font-weight: 600;
    }}
    QFrame#RecentActivityCard {{
        background-color: {p['card_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 22px;
    }}
    QFrame#ActivityRow {{
        background-color: transparent;
        border: none;
        border-radius: 14px;
    }}
    QFrame#ActivityRow:hover {{
        background-color: {p['card_hover']};
    }}
    QFrame#ActivityDivider {{
        background-color: {p['divider']};
        border: none;
        max-height: 1px;
    }}
    QFrame#ComposerCard {{
        background-color: {p['card_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 28px;
    }}
    QFrame#ComposerCard:focus-within {{
        border: 1.5px solid {p['accent']};
    }}
    QFrame#ProfileFooterCard {{
        background-color: transparent;
        border: none;
        border-radius: 14px;
    }}
    QFrame#ProfileFooterCard:hover {{
        background-color: {p['hover_bg']};
    }}
    QLabel#ProfileAvatar {{
        background-color: {p['secondary_bg']};
        color: {p['text_secondary']};
        border: 1px solid {p['card_border']};
        border-radius: 21px;
        font-size: 11pt;
        font-weight: 700;
    }}
    QFrame#UserBubble, QFrame#UserMsgBubble {{
        background-color: {p['selected_bg']};
        border: 1px solid transparent;
        border-radius: 18px;
    }}
    QFrame#AssistantBubble {{
        background-color: {p['card_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 18px;
    }}
    QLabel#JarvisMsgSender {{
        color: {p['selected_text']};
        font-size: 8.6pt;
        font-weight: 700;
    }}
    QFrame#WarningBanner {{
        background-color: {p['warning_bg']};
        border: 1px solid #F3D999;
        border-radius: 14px;
    }}
    QLabel {{
        color: {p['text_primary']};
        background: transparent;
    }}
    QCheckBox {{
        color: {p['text_primary']};
        background: transparent;
        spacing: 7px;
        font-size: 9pt;
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 5px;
        border: 1px solid {p['card_border']};
        background-color: {p['card_bg']};
    }}
    QCheckBox::indicator:checked {{
        background-color: {p['accent']};
        border-color: {p['accent']};
    }}
    QLabel#PageTitle {{
        font-size: 17pt;
        font-weight: 700;
        color: {p['text_primary']};
        letter-spacing: -0.3px;
    }}
    QLabel#SectionSubtitle {{
        font-size: 9.4pt;
        color: {p['text_secondary']};
    }}
    QLabel#CardTitleLbl {{
        font-size: 10.2pt;
        font-weight: 600;
        color: {p['text_primary']};
    }}
    QLabel#CardSubLbl {{
        font-size: 8.9pt;
        color: {p['text_secondary']};
    }}
    QLabel#CardMetaLbl {{
        font-size: 8.2pt;
        color: {p['text_placeholder']};
    }}
    QLabel#StatusBadge {{
        background-color: {p['accent_soft']};
        color: {p['selected_text']};
        border: 1px solid transparent;
        border-radius: 12px;
        padding: 3px 10px;
        font-size: 8.2pt;
        font-weight: 600;
    }}
    QLabel#MutedTag {{
        background-color: {p['secondary_bg']};
        color: {p['text_secondary']};
        border-radius: 8px;
        padding: 2px 8px;
        font-size: 7.9pt;
    }}
    QPushButton {{
        background-color: {p['card_bg']};
        color: {p['text_primary']};
        border: 1px solid {p['card_border']};
        border-radius: 12px;
        padding: 6px 14px;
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
        border-radius: 12px;
        font-weight: 600;
    }}
    QPushButton#PrimaryBtn:hover {{
        background-color: {p['accent_hover']};
        border-color: {p['accent_hover']};
    }}
    QPushButton#ComposerSendBtn {{
        background-color: {p['accent']};
        color: #FFFFFF;
        border: none;
        border-radius: 23px;
        font-size: 15pt;
        font-weight: 700;
        padding: 0px;
    }}
    QPushButton#ComposerSendBtn:hover {{
        background-color: {p['accent_hover']};
    }}
    QPushButton#ComposerMicBtn {{
        background-color: {p['accent_soft']};
        color: {p['accent']};
        border: none;
        border-radius: 23px;
        font-size: 12pt;
        font-weight: 600;
        padding: 0px;
    }}
    QPushButton#ComposerMicBtn:hover {{
        background-color: {p['selected_bg']};
    }}
    QPushButton#ComposerAttachBtn {{
        background-color: transparent;
        color: {p['text_secondary']};
        border: none;
        border-radius: 21px;
        font-size: 12pt;
        padding: 0px;
    }}
    QPushButton#ComposerAttachBtn:hover {{
        background-color: {p['hover_bg']};
        color: {p['text_primary']};
    }}
    QPushButton#LinkBtn {{
        background-color: transparent;
        color: {p['selected_text']};
        border: none;
        padding: 2px 6px;
        font-size: 11pt;
        font-weight: 600;
    }}
    QPushButton#LinkBtn:hover {{
        text-decoration: underline;
    }}
    QPushButton#GhostBtn, QPushButton#MiniGhostBtn {{
        background-color: transparent;
        border: 1px solid transparent;
        color: {p['text_secondary']};
        padding: 5px 10px;
        border-radius: 10px;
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
        padding: 5px 12px;
        font-size: 8.7pt;
    }}
    QPushButton#ChipBtn:hover {{
        background-color: {p['selected_bg']};
        border-color: {p['accent']};
        color: {p['selected_text']};
    }}
    QPushButton#RailItem {{
        background-color: transparent;
        color: {p['text_primary']};
        border: none;
        border-radius: 14px;
        padding: 13px 18px;
        text-align: left;
        font-size: 11.5pt;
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
        border-radius: 12px;
        padding: 6px 11px;
        selection-background-color: {p['accent']};
        selection-color: #FFFFFF;
    }}
    QLineEdit:focus, QTextEdit:focus, QComboBox:focus {{
        border: 1.5px solid {p['accent']};
    }}
    QLineEdit#GlobalSearchInput {{
        background-color: {p['secondary_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 18px;
        padding: 6px 14px;
    }}
    QListWidget, QTableWidget {{
        background-color: {p['card_bg']};
        color: {p['text_primary']};
        border: 1px solid {p['card_border']};
        border-radius: 14px;
        gridline-color: {p['divider']};
        outline: none;
    }}
    QListWidget::item {{
        padding: 7px 10px;
        border-radius: 10px;
    }}
    QListWidget::item:selected {{
        background-color: {p['selected_bg']};
        color: {p['selected_text']};
    }}
    QHeaderView::section {{
        background-color: {p['secondary_bg']};
        color: {p['text_secondary']};
        border: none;
        border-bottom: 1px solid {p['divider']};
        padding: 7px 10px;
        font-size: 8.5pt;
        font-weight: 600;
    }}
    QTabWidget::pane {{
        border: 1px solid {p['card_border']};
        border-radius: 14px;
        background-color: {p['card_bg']};
    }}
    QTabBar::tab {{
        background-color: transparent;
        color: {p['text_secondary']};
        padding: 8px 14px;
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
        width: 7px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {p['border']};
        border-radius: 3px;
        min-height: 24px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {p['text_placeholder']};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """
