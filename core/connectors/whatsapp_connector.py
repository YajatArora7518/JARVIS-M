"""
core/connectors/whatsapp_connector.py
WhatsApp Desktop and Web Connector for JARVIS.
Detects installed Windows WhatsApp Desktop, validates CDP session availability, and tracks truthful call states.
"""
from typing import Dict, Any, List, Optional

from core.connectors.base import BaseConnector, ConnectionState, ConnectorCapability

class WhatsAppConnector(BaseConnector):
    def __init__(self):
        super().__init__(
            provider_id="whatsapp",
            display_name="WhatsApp Desktop & Web",
            capabilities=[ConnectorCapability.MESSAGING, ConnectorCapability.CALLING],
        )

    def _is_desktop_installed(self) -> bool:
        from pathlib import Path
        import os
        from actions.windows_whatsapp_desktop_executor import (
            win32_find_whatsapp_hwnd,
            windows_whatsapp_desktop_executor,
        )
        fn = getattr(windows_whatsapp_desktop_executor, "is_available", None)
        if callable(fn):
            return bool(fn())
        if win32_find_whatsapp_hwnd():
            return True
        pkgs = Path(os.environ.get("LOCALAPPDATA", "")) / "Packages"
        return any(pkgs.glob("5319275A.WhatsAppDesktop*")) if pkgs.is_dir() else False

    @staticmethod
    def _web_status() -> ConnectionState:
        from actions.browser_automation import browser_automation_engine
        state = browser_automation_engine.check_service_auth_sync("whatsapp")
        if state.get("authenticated") is True:
            return ConnectionState.CONNECTED
        if state.get("status") == "AUTHENTICATION_REQUIRED":
            return ConnectionState.AUTHORIZATION_REQUIRED
        return ConnectionState.NOT_CONFIGURED

    def get_status(self, account_id: Optional[str] = None) -> ConnectionState:
        if account_id == "whatsapp_desktop":
            return ConnectionState.PARTIALLY_AVAILABLE if self._is_desktop_installed() else ConnectionState.NOT_CONFIGURED
        web = self._web_status()
        return self.get_status("whatsapp_desktop") if account_id is None and web == ConnectionState.NOT_CONFIGURED else web

    def connect(self, account_id: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        from actions.open_app import open_app_structured
        return open_app_structured("WhatsApp")

    def disconnect(self, account_id: Optional[str] = None) -> bool:
        return False

    def get_permissions(self, account_id: Optional[str] = None) -> List[str]:
        return ["whatsapp.messaging"] if self.get_status() == ConnectionState.CONNECTED else []

    def get_accounts(self) -> List[Dict[str, Any]]:
        return [
            {"account_id": "whatsapp_desktop", "type": "installed_desktop", "status": self.get_status("whatsapp_desktop").value},
            {"account_id": "whatsapp_web", "type": "web", "status": self.get_status("whatsapp_web").value},
        ]

    def sync(self, account_id: Optional[str] = None) -> Dict[str, Any]:
        status = self.get_status()
        if status != ConnectionState.CONNECTED:
            return {"success": False, "verified": False, "status": status.value}
        from actions.whatsapp_automation import whatsapp_read_messages
        return whatsapp_read_messages(limit=5, unread_only=True)

    def health_check(self) -> Dict[str, Any]:
        desktop_ok = self._is_desktop_installed()
        return {
            "desktop_installed": desktop_ok,
            "status": self.get_status().value,
        }
