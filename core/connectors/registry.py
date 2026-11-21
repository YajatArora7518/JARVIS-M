"""
core/connectors/registry.py
Universal Connector Registry for JARVIS.
"""
import logging
from typing import Dict, Any, List, Optional

from core.connectors.base import BaseConnector, ConnectionState
from core.connectors.google_connector import GoogleConnector
from core.connectors.institution_connector import UniversityConnector
from core.connectors.whatsapp_connector import WhatsAppConnector

logger = logging.getLogger("JARVIS.Connectors.Registry")


class ConnectorRegistry:
    def __init__(self):
        self._connectors: Dict[str, BaseConnector] = {}
        self._register_default_connectors()

    def _register_default_connectors(self) -> None:
        self.register(GoogleConnector())
        self.register(UniversityConnector())
        self.register(WhatsAppConnector())

    def register(self, connector: BaseConnector) -> None:
        self._connectors[connector.provider_id] = connector
        logger.info(f"Registered connector: {connector.provider_id} ({connector.display_name})")

    def get(self, provider_id: str) -> Optional[BaseConnector]:
        return self._connectors.get(provider_id)

    def list_connectors(self) -> List[BaseConnector]:
        return list(self._connectors.values())

    def get_all_statuses(self) -> Dict[str, Any]:
        return {
            cid: conn.to_dict()
            for cid, conn in self._connectors.items()
        }

    def sync_all_connected(self) -> Dict[str, Any]:
        results = {}
        for cid, conn in self._connectors.items():
            if conn.get_status() == ConnectionState.CONNECTED:
                try:
                    results[cid] = conn.sync()
                except Exception as e:
                    results[cid] = {"success": False, "error": str(e)}
        return results


# Global singleton instance
default_connector_registry = ConnectorRegistry()
