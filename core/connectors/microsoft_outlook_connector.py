"""core/connectors/microsoft_outlook_connector.py
Microsoft 365 / Outlook Connector built on agent.awareness.college_outlook.
Reports honest OAuth state without fabricating connectivity.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from agent.awareness.college_google import CollegeError, load_secret
from agent.awareness.college_outlook import MicrosoftCollegeAccount, OUTLOOK_SCOPE, GRAPH_BASE_URL
from core.connectors.base import BaseConnector, ConnectionState, ConnectorCapability
from core.user_storage import academic_email


class MicrosoftOutlookConnector(BaseConnector):
    """Connects Microsoft 365 / Outlook mail cleanly with DPAPI PKCE OAuth."""

    def __init__(self, account: Optional[MicrosoftCollegeAccount] = None):
        super().__init__(
            provider_id="microsoft_outlook",
            display_name="Microsoft Outlook / 365",
            capabilities=[ConnectorCapability.EMAIL, ConnectorCapability.CALENDAR],
        )
        self._account = account

    @property
    def account(self) -> MicrosoftCollegeAccount:
        if self._account is None:
            return MicrosoftCollegeAccount()
        return self._account

    def get_status(self, account_id: Optional[str] = None) -> ConnectionState:
        acct = self.account
        if not acct.is_configured():
            return ConnectionState.CONFIGURATION_REQUIRED
        if not acct.is_connected():
            return ConnectionState.AUTHORIZATION_REQUIRED
        return ConnectionState.CONNECTED

    def connect(self, account_id: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        acct = self.account
        if not acct.is_configured():
            return {
                "success": False,
                "status": ConnectionState.CONFIGURATION_REQUIRED.value,
                "message": "Microsoft OAuth client JSON is not configured yet.",
            }
        email = str(account_id or kwargs.get("email") or academic_email() or "").strip()
        if not email:
            return {
                "success": False,
                "status": ConnectionState.CONFIGURATION_REQUIRED.value,
                "message": "Microsoft/Outlook email address is required.",
            }
        try:
            res = acct.connect(email)
            return {"success": True, "status": ConnectionState.CONNECTED.value, **res}
        except CollegeError as exc:
            return {"success": False, "status": str(exc), "error": str(exc)}

    def disconnect(self, account_id: Optional[str] = None) -> bool:
        try:
            acct = self.account
            if acct.token_file.exists():
                acct.token_file.unlink()
            return True
        except Exception:
            return False

    def get_permissions(self, account_id: Optional[str] = None) -> List[str]:
        if self.get_status(account_id) != ConnectionState.CONNECTED:
            return []
        return OUTLOOK_SCOPE.split()

    def get_accounts(self) -> List[Dict[str, Any]]:
        acct = self.account
        if not acct.token_file.exists():
            return []
        try:
            data = load_secret(acct.token_file)
            return [
                {
                    "email": data.get("account") or data.get("email") or "",
                    "provider": "microsoft_outlook",
                    "connected": True,
                }
            ]
        except Exception:
            return []

    def sync(self, account_id: Optional[str] = None, limit: int = 15) -> Dict[str, Any]:
        status = self.get_status(account_id)
        if status != ConnectionState.CONNECTED:
            return {
                "success": False,
                "verified": False,
                "status": status.value,
                "messages": [],
                "message": f"Microsoft Outlook account status: {status.value}",
            }
        try:
            if hasattr(self.account, "fetch_messages"):
                messages = self.account.fetch_messages(limit=limit)
            elif hasattr(self.account, "list_messages"):
                messages = self.account.list_messages(limit=limit)
            else:
                return {
                    "success": False,
                    "verified": False,
                    "status": ConnectionState.UNAVAILABLE.value,
                    "messages": [],
                    "message": "Outlook account backend does not expose a message reader.",
                }
            import time
            self.last_successful_sync = time.time()
            return {
                "success": True,
                "verified": True,
                "status": ConnectionState.SYNC_SUCCESS.value,
                "messages": messages,
            }
        except CollegeError as exc:
            return {"success": False, "verified": False, "status": str(exc), "messages": []}

    def fetch_recent_messages(self, limit: int = 15) -> Dict[str, Any]:
        """Direct read-only Graph fetch if authorized."""
        acct = self.account
        if not acct.is_connected():
            return {"success": False, "status": self.get_status().value, "messages": []}
        try:
            data = load_secret(acct.token_file)
            token = data.get("access_token")
            if not token:
                return {"success": False, "status": ConnectionState.AUTHORIZATION_REQUIRED.value, "messages": []}
            res = acct.request(
                "GET",
                f"{GRAPH_BASE_URL}/me/messages?$top={max(1, min(50, int(limit)))}&$select=id,subject,from,receivedDateTime,isRead,bodyPreview",
                token=token,
            )
            return {
                "success": True,
                "status": "OFFICIAL_VERIFIED",
                "messages": list(res.get("value") or []),
            }
        except CollegeError as exc:
            return {"success": False, "status": str(exc), "messages": []}

    def health_check(self) -> Dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "status": self.get_status().value,
            "accounts": self.get_accounts(),
        }
