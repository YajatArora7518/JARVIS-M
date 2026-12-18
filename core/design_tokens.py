"""Shared pure-white J.A.R.V.I.S workspace and golden-orb design tokens."""

from __future__ import annotations

PALETTE = {
    "app_bg": "#FFFFFF",
    "canvas_bg": "#FFFFFF",
    "secondary_bg": "#F7F8FA",
    "rail_bg": "#F7F8FA",
    "card_bg": "#FFFFFF",
    "card_border": "#E1E7F0",
    "hover_bg": "#F1F4F8",
    "border": "#E5E7EB",
    "divider": "#E5E7EB",
    "text_primary": "#171717",
    "text_secondary": "#6B7280",
    "text_placeholder": "#9CA3AF",
    "selected_bg": "#EBF4FF",
    "accent": "#007AFF",
    "accent_hover": "#0062CC",
    "orb_accent": "#F59E0B",
    "error_bg": "#FEF2F2",
    "error_text": "#991B1B",
    "error_border": "#FECACA",
}

ORB_PALETTE = {
    "idle": ("#FEF3C7", "#F59E0B", "#D97706", "#F59E0B"),
    "error": ("#FEF2F2", "#EF4444", "#B91C1C", "#EF4444"),
    "success": ("#FEF9C3", "#10B981", "#D97706", "#10B981"),
    "speaking": ("#FFFBEB", "#F59E0B", "#EA580C", "#F59E0B"),
    "executing": ("#FFF7ED", "#FB923C", "#D97706", "#EA580C"),
    "cancelled": ("#F1F5F9", "#94A3B8", "#64748B", "#64748B"),
}
