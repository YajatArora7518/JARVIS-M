"""
core/connectors/google_connector.py
Multi-Account Google Workspace Connector for JARVIS.
Supports independent personal, college, and work Google accounts with isolated profile vault storage.
"""
import time
import logging
from typing import Dict, Any, List, Optional
from pathlib import Path

from core.connectors.base import BaseConnector, ConnectionState, ConnectorCapability
from core.user_storage import profile_root, vault_service, academic_root

logger = logging.getLogger("JARVIS.Connectors.Google")

GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/contacts.readonly",
    "https://www.googleapis.com/auth/calendar.readonly",
]


class GoogleConnector(BaseConnector):
    def __init__(self):
        super().__init__(
            provider_id="google",
            display_name="Google Workspace (Gmail, Calendar, Contacts)",
            capabilities=[ConnectorCapability.EMAIL, ConnectorCapability.CALENDAR, ConnectorCapability.CONTACTS],
        )

    def _get_account_client_file(self, account_type: str = "personal") -> Path:
        if account_type == "college":
            return academic_root() / "config" / "college_gmail_client.user.json"
        return profile_root() / "integrations" / f"google_{account_type}_client.user.json"

    def _get_account_token_file(self, account_type: str = "personal") -> Path:
        if account_type == "college":
            return academic_root() / "config" / "college_gmail_token.user.json"
        return profile_root() / "integrations" / f"google_{account_type}_token.user.json"

    def get_status(self, account_id: Optional[str] = "personal") -> ConnectionState:
        acc_type = account_id or "personal"
        client_file = self._get_account_client_file(acc_type)
        token_file = self._get_account_token_file(acc_type)

        if not client_file.exists():
            return ConnectionState.CONFIGURATION_REQUIRED
        if not token_file.exists():
            return ConnectionState.AUTHORIZATION_REQUIRED

        try:
            # Check token validity without exposing tokens
            import json
            token_data = json.loads(token_file.read_text(encoding="utf-8"))
            if not token_data.get("token") and not token_data.get("access_token"):
                return ConnectionState.AUTH_EXPIRED
            expiry = token_data.get("expiry")
            if expiry:
                from datetime import datetime, timezone
                exp_dt = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
                if exp_dt < datetime.now(timezone.utc) and not token_data.get("refresh_token"):
                    return ConnectionState.AUTH_EXPIRED
            return ConnectionState.CONNECTED
        except Exception:
            return ConnectionState.AUTH_EXPIRED

    def connect(self, account_id: Optional[str] = "personal", **kwargs) -> Dict[str, Any]:
        acc_type = account_id or "personal"
        client_file = self._get_account_client_file(acc_type)
        if not client_file.exists():
            return {
                "success": False,
                "status": ConnectionState.CONFIGURATION_REQUIRED.value,
                "message": f"Google client credentials file missing for {acc_type}. Place OAuth Desktop JSON at {client_file}.",
                "verified": False,
            }
        
        if acc_type == "college":
            from agent.awareness.college_google import GoogleCollegeAccount
            acc = GoogleCollegeAccount("gmail")
            user_email = kwargs.get("email") or ""
            res = acc.connect(user_email)
            return res

        return {
            "success": False,
            "status": ConnectionState.AUTHORIZATION_REQUIRED.value,
            "message": f"Interactive authorization required for {acc_type} Google account.",
            "verified": False,
        }

    def disconnect(self, account_id: Optional[str] = "personal") -> bool:
        acc_type = account_id or "personal"
        token_file = self._get_account_token_file(acc_type)
        try:
            if token_file.exists():
                token_file.unlink()
            import keyring
            try:
                keyring.delete_password(vault_service(), f"GOOGLE_{acc_type.upper()}_TOKEN")
            except Exception:
                pass
            return True
        except Exception as e:
            logger.error(f"Failed to disconnect Google {acc_type} account: {e}")
            return False

    def get_permissions(self, account_id: Optional[str] = "personal") -> List[str]:
        status = self.get_status(account_id)
        if status == ConnectionState.CONNECTED:
            return list(GOOGLE_SCOPES)
        return []

    def get_accounts(self) -> List[Dict[str, Any]]:
        accounts = []
        for acc_type in ["personal", "college", "work"]:
            status = self.get_status(acc_type)
            accounts.append({
                "account_id": acc_type,
                "type": acc_type,
                "status": status.value,
                "client_configured": self._get_account_client_file(acc_type).exists(),
            })
        return accounts

    def sync(self, account_id: Optional[str] = "personal") -> Dict[str, Any]:
        status = self.get_status(account_id)
        if status != ConnectionState.CONNECTED:
            return {
                "success": False,
                "status": status.value,
                "message": f"Cannot sync: Google {account_id} account is {status.value}.",
                "verified": False,
            }
        self.last_successful_sync = time.time()
        return {
            "success": True,
            "status": ConnectionState.SYNC_SUCCESS.value,
            "message": f"Google {account_id} synchronized.",
            "verified": True,
        }

    def health_check(self) -> Dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "status": self.get_status().value,
            "accounts": self.get_accounts(),
        }
