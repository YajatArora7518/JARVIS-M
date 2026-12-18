from core.connectors.base import BaseConnector, ConnectionState, ConnectorCapability
from core.connectors.registry import ConnectorRegistry, default_connector_registry
from core.connectors.google_connector import GoogleConnector
from core.connectors.institution_connector import UniversityConnector, InstitutionAdapter, SNUPeopleSoftAdapter
from core.connectors.whatsapp_connector import WhatsAppConnector
from core.connectors.microsoft_outlook_connector import MicrosoftOutlookConnector
from core.connectors.github_connector import GitHubConnector

try:
    if "microsoft_outlook" not in getattr(default_connector_registry, "_connectors", {}):
        default_connector_registry.register(MicrosoftOutlookConnector())
    if "github" not in getattr(default_connector_registry, "_connectors", {}):
        default_connector_registry.register(GitHubConnector())
except Exception:
    pass

__all__ = [
    "BaseConnector",
    "ConnectionState",
    "ConnectorCapability",
    "ConnectorRegistry",
    "default_connector_registry",
    "GoogleConnector",
    "UniversityConnector",
    "InstitutionAdapter",
    "SNUPeopleSoftAdapter",
    "WhatsAppConnector",
    "MicrosoftOutlookConnector",
    "GitHubConnector",
]
