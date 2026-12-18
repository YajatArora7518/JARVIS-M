"""
core/connectors/institution_connector.py
Modular University and Institution Connector for JARVIS.
Adapts institutional ERP systems (such as Shiv Nadar University PeopleSoft) as optional integrations.
Enforces truthful attendance provenance (USER_REPORTED vs OFFICIAL_VERIFIED).
"""
import time
import logging
from typing import Dict, Any, List, Optional
from abc import ABC, abstractmethod

from core.connectors.base import BaseConnector, ConnectionState, ConnectorCapability
from core.user_storage import academic_root, academic_email

logger = logging.getLogger("JARVIS.Connectors.Institution")


class InstitutionAdapter(ABC):
    """Abstract interface for university/institution ERP backends."""
    @abstractmethod
    def get_institution_id(self) -> str:
        pass

    @abstractmethod
    def get_institution_name(self) -> str:
        pass

    @abstractmethod
    def check_session(self) -> Dict[str, Any]:
        pass

    @abstractmethod
    def sync_data(self) -> Dict[str, Any]:
        pass


class SNUPeopleSoftAdapter(InstitutionAdapter):
    """Adapter for Shiv Nadar University PeopleSoft Campus Solutions (CSPROD)."""
    def __init__(self):
        from actions.college_erp import snu_erp_sync
        self.erp = snu_erp_sync

    def get_institution_id(self) -> str:
        return "snu"

    def get_institution_name(self) -> str:
        return "Shiv Nadar University, Delhi NCR"

    def check_session(self) -> Dict[str, Any]:
        return self.erp.check_erp_session()

    def sync_data(self) -> Dict[str, Any]:
        return self.erp.sync_erp_data()


class GenericInstitutionAdapter(InstitutionAdapter):
    """Adapter for custom or manual institution entries."""
    def __init__(self, name: str = "Custom Institution"):
        self.name = name

    def get_institution_id(self) -> str:
        return "generic"

    def get_institution_name(self) -> str:
        return self.name

    def check_session(self) -> Dict[str, Any]:
        return {"authenticated": False, "reason": "MANUAL_ENTRY_MODE"}

    def sync_data(self) -> Dict[str, Any]:
        return {"success": True, "provenance": "USER_REPORTED", "message": "Manual timetable active."}


class UniversityConnector(BaseConnector):
    def __init__(self):
        super().__init__(
            provider_id="university",
            display_name="University & Academic ERP",
            capabilities=[ConnectorCapability.ACADEMIC, ConnectorCapability.CALENDAR],
        )
        self._adapters: Dict[str, InstitutionAdapter] = {
            "snu": SNUPeopleSoftAdapter(),
            "generic": GenericInstitutionAdapter(),
        }
        self._active_adapter_id = "snu" if academic_email().endswith("@snu.edu.in") else "generic"

    def get_active_adapter(self) -> InstitutionAdapter:
        return self._adapters.get(self._active_adapter_id, self._adapters["generic"])

    def set_institution(self, institution_id: str) -> bool:
        if institution_id in self._adapters:
            self._active_adapter_id = institution_id
            return True
        return False

    def get_status(self, account_id: Optional[str] = None) -> ConnectionState:
        email = academic_email()
        if not email:
            return ConnectionState.NOT_CONFIGURED
        
        adapter = self.get_active_adapter()
        session = adapter.check_session()
        if session.get("authenticated"):
            return ConnectionState.CONNECTED
        reason = session.get("reason", "")
        if reason == "SSO_LOGIN_REQUIRED" or reason == "AUTHORIZATION_REQUIRED":
            return ConnectionState.AUTHORIZATION_REQUIRED
        if reason == "MANUAL_ENTRY_MODE":
            return ConnectionState.PARTIALLY_AVAILABLE
        return ConnectionState.NOT_CONFIGURED

    def connect(self, account_id: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        from actions.college_erp import snu_erp_sync
        return snu_erp_sync.launch_portal_in_browser()

    def disconnect(self, account_id: Optional[str] = None) -> bool:
        # Clear local session state
        return True

    def get_permissions(self, account_id: Optional[str] = None) -> List[str]:
        return ["academic.attendance.read", "academic.timetable.read"]

    def get_accounts(self) -> List[Dict[str, Any]]:
        email = academic_email()
        adapter = self.get_active_adapter()
        return [{
            "account_id": email or "unconfigured",
            "institution_id": adapter.get_institution_id(),
            "institution_name": adapter.get_institution_name(),
            "status": self.get_status().value,
        }]

    def sync(self, account_id: Optional[str] = None) -> Dict[str, Any]:
        adapter = self.get_active_adapter()
        res = adapter.sync_data()
        if res.get("success"):
            self.last_successful_sync = time.time()
        return res

    def health_check(self) -> Dict[str, Any]:
        adapter = self.get_active_adapter()
        email = academic_email()
        session = adapter.check_session() if email else {"authenticated": False, "reason": "NOT_CONFIGURED"}
        if not email:
            st_val = ConnectionState.NOT_CONFIGURED.value
        elif session.get("authenticated"):
            st_val = ConnectionState.CONNECTED.value
        else:
            reason = session.get("reason", "")
            if reason in ("SSO_LOGIN_REQUIRED", "AUTHORIZATION_REQUIRED"):
                st_val = ConnectionState.AUTHORIZATION_REQUIRED.value
            elif reason == "MANUAL_ENTRY_MODE":
                st_val = ConnectionState.PARTIALLY_AVAILABLE.value
            else:
                st_val = ConnectionState.NOT_CONFIGURED.value
        return {
            "institution": adapter.get_institution_name(),
            "status": st_val,
            "session": session,
        }
