"""
core/connectors/base.py
Standard Connector Contract and Enums for JARVIS Universal Connections.
"""
from enum import Enum
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional


class ConnectionState(str, Enum):
    NOT_CONFIGURED = "NOT_CONFIGURED"
    CONFIGURATION_REQUIRED = "CONFIGURATION_REQUIRED"
    AUTHORIZATION_REQUIRED = "AUTHORIZATION_REQUIRED"
    CONNECTED = "CONNECTED"
    SYNCING = "SYNCING"
    SYNC_SUCCESS = "SYNC_SUCCESS"
    AUTH_EXPIRED = "AUTH_EXPIRED"
    ADMIN_APPROVAL_REQUIRED = "ADMIN_APPROVAL_REQUIRED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    RATE_LIMITED = "RATE_LIMITED"
    PARTIALLY_AVAILABLE = "PARTIALLY_AVAILABLE"
    UNSUPPORTED = "UNSUPPORTED"
    FAILED = "FAILED"


class ConnectorCapability(str, Enum):
    EMAIL = "email"
    CALENDAR = "calendar"
    CONTACTS = "contacts"
    ACADEMIC = "academic"
    MESSAGING = "messaging"
    CALLING = "calling"
    AI_INFERENCE = "ai_inference"
    BROWSER_AUTOMATION = "browser_automation"


class BaseConnector(ABC):
    """
    Abstract contract for all JARVIS service connectors.
    Provides consistent status tracking, credentials isolation, and synchronization.
    """
    def __init__(self, provider_id: str, display_name: str, capabilities: List[ConnectorCapability]):
        self.provider_id = provider_id
        self.display_name = display_name
        self.capabilities = capabilities
        self.last_successful_sync: Optional[float] = None
        self._state: ConnectionState = ConnectionState.NOT_CONFIGURED

    @abstractmethod
    def connect(self, account_id: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        """Initiates connection or authentication flow for specified account."""
        pass

    @abstractmethod
    def disconnect(self, account_id: Optional[str] = None) -> bool:
        """Disconnects account and revokes / clears stored credentials safely."""
        pass

    @abstractmethod
    def get_status(self, account_id: Optional[str] = None) -> ConnectionState:
        """Returns truthful connection state without guessing or assuming success."""
        pass

    @abstractmethod
    def get_permissions(self, account_id: Optional[str] = None) -> List[str]:
        """Returns authorized OAuth scopes or access permissions granted."""
        pass

    @abstractmethod
    def get_accounts(self) -> List[Dict[str, Any]]:
        """Lists connected or configured account identities."""
        pass

    @abstractmethod
    def sync(self, account_id: Optional[str] = None) -> Dict[str, Any]:
        """Executes authorized background synchronization."""
        pass

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        """Runs diagnostics and returns health verification evidence."""
        pass

    def to_dict(self) -> Dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "display_name": self.display_name,
            "capabilities": [c.value for c in self.capabilities],
            "status": self.get_status().value,
            "accounts": self.get_accounts(),
            "last_successful_sync": self.last_successful_sync,
        }
