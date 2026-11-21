"""
core/connectors/whatsapp_connector.py
WhatsApp Desktop and Web Connector for JARVIS.
Detects installed Windows WhatsApp Desktop, validates CDP session availability, and tracks truthful call states.
"""
import time
import logging
from typing import Dict, Any, List, Optional

from core.connectors.base import BaseConnector, ConnectionState, ConnectorCapability

logger = logging.getLogger("JARVIS.Connectors.WhatsApp")


class WhatsAppConnector(BaseConnector):
    def __init__(self):
        super().__init__(
            provider_id="whatsapp",
            display_name="WhatsApp Desktop & Web",
            capabilities=[ConnectorCapability.MESSAGING, ConnectorCapability.CALLING],
        )

    def _is_desktop_installed(self) -> bool:
        from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor
        return windows_whatsapp_desktop_executor.is_available()

    def get_status(self, account_id: Optional[str] = None) -> ConnectionState:
        if self._is_desktop_installed():
            return ConnectionState.CONNECTED
        
        # Check if Chrome CDP has web.whatsapp.com open
        try:
            from actions.browser_automation import is_cdp_active
            if is_cdp_active():
                return ConnectionState.PARTIALLY_AVAILABLE
        except Exception:
            pass
        return ConnectionState.NOT_CONFIGURED

    def connect(self, account_id: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        from actions.whatsapp import open_whatsapp
        return open_whatsapp()

    def disconnect(self, account_id: Optional[str] = None) -> bool:
        return True

    def get_permissions(self, account_id: Optional[str] = None) -> List[str]:
        return ["whatsapp.messaging", "whatsapp.calling"]

    def get_accounts(self) -> List[Dict[str, Any]]:
        desktop_ok = self._is_desktop_installed()
        return [{
            "account_id": "whatsapp_desktop" if desktop_ok else "whatsapp_web",
            "type": "installed_desktop" if desktop_ok else "web",
            "status": self.get_status().value,
        }]

    def sync(self, account_id: Optional[str] = None) -> Dict[str, Any]:
        from actions.whatsapp_automation import whatsapp_read_messages
        return whatsapp_read_messages(limit=5, unread_only=True)

    def health_check(self) -> Dict[str, Any]:
        desktop_ok = self._is_desktop_installed()
        return {
            "desktop_installed": desktop_ok,
            "status": self.get_status().value,
        }
