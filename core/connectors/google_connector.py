"""
core/connectors/google_connector.py
Multi-Account Google Workspace Connector for JARVIS.
Supports independent personal, college, and work Google accounts with isolated profile vault storage.
"""
import logging
import hashlib
import threading
import time
from typing import Dict, Any, List, Optional
from pathlib import Path

from core.connectors.base import BaseConnector, ConnectionState, ConnectorCapability
from core.user_storage import academic_email, default_college_email, default_personal_email, profile_root, vault_service, academic_root
from core.storage_security import atomic_write_json, safe_read_json
from agent.awareness.college_google import (
    CollegeError,
    GoogleCollegeAccount,
    format_oauth_error_message,
)

logger = logging.getLogger("JARVIS.Connectors.Google")

class GoogleConnector(BaseConnector):
    PERSONAL_READS = {
        "gmail": ("messages", "messages", {"maxResults": 5, "labelIds": ["INBOX"], "fields": "messages(id),nextPageToken"}),
        "calendar_read": ("calendars/primary/events", "items", {"maxResults": 5, "fields": "items(id),nextPageToken"}),
        "drive": ("files", "files", {"pageSize": 5, "q": "trashed = false", "fields": "files(id),nextPageToken"}),
        "tasks": ("users/@me/lists", "items", {"maxResults": 5, "fields": "items(id),nextPageToken"}),
    }
    def __init__(self):
        super().__init__(
            provider_id="google",
            display_name="Google Workspace (Gmail, Calendar, Contacts)",
            capabilities=[ConnectorCapability.EMAIL, ConnectorCapability.CALENDAR, ConnectorCapability.CONTACTS],
        )
        self._personal_sync_lock = threading.RLock()

    def _get_account_client_file(self, account_type: str = "personal") -> Path:
        if account_type == "college":
            return academic_root() / "config" / "college_gmail_client.user.json"
        return profile_root() / "integrations" / f"google_{account_type}_client.user.json"

    def _get_account_token_file(self, account_type: str = "personal") -> Path:
        if account_type == "college":
            return academic_root() / "config" / "college_gmail_token.user.json"
        return profile_root() / "integrations" / f"google_{account_type}_token.user.json"

    def get_status(self, account_id: Optional[str] = "personal") -> ConnectionState:
        diag_code = ""
        if account_id == "personal":
            try:
                status = self.personal_health("gmail")["status"]
                if status not in ("READ_VERIFIED", "AUTHORIZATION_SAVED"):
                    _, gmail_acc = self._personal_account("gmail")
                    diag_code = str(gmail_acc.last_oauth_error().get("code") or "")
                    if diag_code in ("OAUTH_CLIENT_DELETED", "INVALID_GOOGLE_DESKTOP_OAUTH_CLIENT", "OAUTH_ORG_INTERNAL"):
                        status = diag_code
                    elif any(self.personal_health(k)["status"] == "READ_VERIFIED" for k in ("calendar_read", "drive")):
                        status = "AUTHORIZATION_SAVED"
            except CollegeError as error:
                status = str(error)
        elif account_id == "college":
            from actions.college_intelligence import get_college_intelligence
            try:
                service = get_college_intelligence()
                email = service.config()["email"]
                status = service.gmail.authorization_status(email)
                if status == "AUTHORIZATION_SAVED":
                    st_data = service.state()
                    if st_data.get("gmail_last_verified_read") or st_data.get("last_sync"):
                        status = "READ_VERIFIED"
                else:
                    diag_code = str(service.gmail.last_oauth_error().get("code") or "")
                    if diag_code in ("OAUTH_CLIENT_DELETED", "INVALID_GOOGLE_DESKTOP_OAUTH_CLIENT", "ADMIN_APPROVAL_REQUIRED"):
                        status = diag_code
            except CollegeError as error:
                status = str(error)
        else:
            return ConnectionState.UNSUPPORTED
        return {
            "READ_VERIFIED": ConnectionState.CONNECTED,
            "AUTHORIZATION_SAVED": ConnectionState.PARTIALLY_AVAILABLE,
            "AUTHORIZATION_REQUIRED": ConnectionState.AUTHORIZATION_REQUIRED,
            "RECONNECT_ACCOUNT_REQUIRED": ConnectionState.AUTH_EXPIRED,
            "ACCOUNT_MISMATCH": ConnectionState.AUTHORIZATION_REQUIRED,
            "OAUTH_CONFIGURATION_REQUIRED": ConnectionState.CONFIGURATION_REQUIRED,
            "OAUTH_CLIENT_DELETED": ConnectionState.CONFIGURATION_REQUIRED,
            "INVALID_GOOGLE_DESKTOP_OAUTH_CLIENT": ConnectionState.CONFIGURATION_REQUIRED,
            "OAUTH_ORG_INTERNAL": ConnectionState.PERMISSION_DENIED,
            "OAUTH_TEST_USER_RESTRICTED": ConnectionState.PERMISSION_DENIED,
            "ADMIN_APPROVAL_REQUIRED": ConnectionState.ADMIN_APPROVAL_REQUIRED,
            "COLLEGE_EMAIL_REQUIRED": ConnectionState.CONFIGURATION_REQUIRED,
            "PERSONAL_GOOGLE_EMAIL_REQUIRED": ConnectionState.CONFIGURATION_REQUIRED,
        }.get(status, ConnectionState.FAILED)

    def connect(self, account_id: Optional[str] = "personal", **kwargs) -> Dict[str, Any]:
        if account_id == "personal":
            try:
                kind = kwargs.get("kind", "gmail")
                email, account = self._personal_account(kind)
                if kwargs.get("email") and kwargs["email"].strip().casefold() != email:
                    raise CollegeError("ACCOUNT_MISMATCH")
                result = account.connect(email)
                (account.root / f"{kind}_last_read.json").unlink(missing_ok=True)
                return {**result, "success": True, "verified": True, "status": "CONNECTED"}
            except CollegeError as error:
                code = str(error)
                info = format_oauth_error_message(code, email=default_personal_email(), account_role="Personal Google")
                return {
                    "success": False,
                    "verified": False,
                    "status": code,
                    "error_title": info["title"],
                    "message": info["message"],
                    "next_action": info["next_action"],
                }
        if account_id != "college":
            return {"success": False, "verified": False, "status": "UNSUPPORTED",
                    "message": "This connector supports college and personal Google accounts."}
        from actions.college_intelligence import get_college_intelligence
        service = get_college_intelligence()
        kind = kwargs.get("kind", "gmail")
        try:
            email = kwargs.get("email")
            if email and email.strip().casefold() != service.config()["email"]:
                raise CollegeError("ACCOUNT_MISMATCH")
            result = service.connect(kind)
            return {**result, "success": True, "verified": True, "status": "CONNECTED"}
        except CollegeError as error:
            code = str(error)
            info = format_oauth_error_message(code, email=service.config().get("email") or default_college_email(), account_role="SNU College Google")
            return {
                "success": False,
                "verified": False,
                "status": code,
                "error_title": info["title"],
                "message": info["message"],
                "next_action": info["next_action"],
            }

    def disconnect(self, account_id: Optional[str] = "personal") -> bool:
        acc_type = account_id or "personal"
        if acc_type not in {"college", "personal", "work"}:
            return False
        if acc_type == "personal":
            try:
                for kind in self.PERSONAL_READS:
                    self.disconnect_personal(kind)
                return True
            except CollegeError as error:
                return str(error) == "PERSONAL_GOOGLE_EMAIL_REQUIRED"
        if acc_type == "college":
            from actions.college_intelligence import get_college_intelligence
            try:
                return get_college_intelligence().disconnect()["disconnected"] is True
            except CollegeError:
                return False
        token_file = self._get_account_token_file(acc_type)
        try:
            if token_file.exists():
                token_file.unlink()
            import keyring
            import keyring.errors
            try:
                keyring.delete_password(vault_service(), f"GOOGLE_{acc_type.upper()}_TOKEN")
            except keyring.errors.PasswordDeleteError:
                # Absent credential is already disconnected cleanly.
                pass
            except Exception as kexc:
                logger.warning(
                    "operation=google_disconnect phase=keyring_delete outcome=error exception_class=%s",
                    type(kexc).__name__,
                )
                return False
            return True
        except Exception as e:
            logger.error("operation=google_disconnect phase=disconnect outcome=error exception_class=%s", type(e).__name__)
            return False

    def get_permissions(self, account_id: Optional[str] = "personal") -> List[str]:
        if account_id == "personal":
            permissions = set()
            for kind in self.PERSONAL_READS:
                try:
                    email, account = self._personal_account(kind)
                    if account.authorization_status(email) == "AUTHORIZATION_SAVED":
                        permissions.update(account.scope.split())
                except CollegeError:
                    break
            return sorted(permissions)
        if account_id != "college":
            return []
        from actions.college_intelligence import get_college_intelligence
        service = get_college_intelligence()
        email = service.config()["email"]
        perms = set()
        for account in (service.gmail, service.calendar_read, service.calendar, service.drive):
            if account.authorization_status(email) == "AUTHORIZATION_SAVED":
                perms.update(account.scope.split())
        return sorted(perms)

    def get_accounts(self) -> List[Dict[str, Any]]:
        accounts = []
        for acc_type in ["personal", "college", "work"]:
            status = self.get_status(acc_type)
            client_configured = self._get_account_client_file(acc_type).exists()
            if acc_type == "personal":
                try:
                    _, account = self._personal_account("gmail")
                    account.client()
                    client_configured = True
                except CollegeError:
                    client_configured = False
            if acc_type == "college" and not client_configured:
                from actions.college_intelligence import get_college_intelligence
                try:
                    get_college_intelligence().gmail.client()
                    client_configured = True
                except CollegeError:
                    pass
            accounts.append({
                "account_id": acc_type,
                "type": acc_type,
                "status": status.value,
                "client_configured": client_configured,
            })
        return accounts

    def sync(self, account_id: Optional[str] = None) -> Dict[str, Any]:
        if account_id == "personal":
            try:
                return {**self.verify_personal("gmail"), "success": True, "verified": True}
            except CollegeError as error:
                return {"success": False, "verified": False, "status": str(error)}
        if account_id != "college":
            return {"success": False, "verified": False, "status": "UNSUPPORTED"}
        from actions.college_intelligence import get_college_intelligence
        service = get_college_intelligence()
        try:
            result = service.check_mail()
        except CollegeError as error:
            return {"success": False, "verified": False, "status": str(error)}
        if result["status"] != "OK":
            return {**result, "success": False, "verified": False}
        return {**result, "success": True, "verified": True, "status": "SYNC_SUCCESS",
                "last_sync": service.state()["last_sync"]}

    def _drive_cache_path(self, account_id: str, email: str = "") -> Path:
        if account_id == "personal":
            ident = hashlib.sha256((email or default_personal_email() or "personal").strip().casefold().encode()).hexdigest()
            return profile_root() / "integrations" / "google" / "personal" / ident / "drive_cache.json"
        return academic_root() / "memory" / "college_drive_cache.json"

    def get_cached_drive_files(self, account_id: str = "personal") -> Dict[str, Any]:
        email = ""
        if account_id == "personal":
            try:
                email, _ = self._personal_account("drive")
            except CollegeError:
                email = default_personal_email()
        return safe_read_json(self._drive_cache_path(account_id, email), default={}) or {}

    def list_drive_files(self, limit: int = 15, query: str = "", *, account_id="personal") -> Dict[str, Any]:
        """Read-only Google Drive listing without fabricated entries; strictly partitioned cache."""
        try:
            try:
                page_size = max(1, min(50, int(limit)))
            except (TypeError, ValueError):
                page_size = 15
            if account_id == "personal":
                with self._personal_sync_lock:
                    email, drive = self._personal_account("drive")
                    filter_expression = "trashed = false"
                    if query:
                        escaped = query.replace("\\", "\\\\").replace("'", "\\'")
                        filter_expression += f" and name contains '{escaped}'"
                    page = drive.api("GET", "files", email, params={"q": filter_expression,
                        "pageSize": page_size, "fields": "files(id,name,mimeType,modifiedTime)"})
            elif account_id == "college":
                from actions.college_intelligence import get_college_intelligence
                service = get_college_intelligence()
                with service.operation_lock:
                    service.permitted("DRIVE_READ")
                    email, drive = service.config()["email"], service.drive
                    filter_expression = "trashed = false"
                    if query:
                        escaped = query.replace("\\", "\\\\").replace("'", "\\'")
                        filter_expression += f" and name contains '{escaped}'"
                    page = drive.api("GET", "files", email, params={"q": filter_expression,
                        "pageSize": page_size, "fields": "files(id,name,mimeType,modifiedTime)"})
            else:
                raise CollegeError("UNSUPPORTED")
            files = page.get("files", [])
            if not isinstance(files, list) or any(not isinstance(row, dict) or not row.get("id") for row in files):
                raise CollegeError("INVALID_PROVIDER_RESPONSE")
            atomic_write_json(
                self._drive_cache_path(account_id, email),
                {"account_id": account_id, "email": email, "last_sync": time.time(), "files": files},
            )
            return {"success": True, "status": "OFFICIAL_VERIFIED", "account_id": account_id, "email": email, "files": files}
        except CollegeError as exc:
            info = format_oauth_error_message(str(exc), account_role=account_id)
            return {"success": False, "status": str(exc), "account_id": account_id, "message": info["message"], "next_action": info["next_action"], "files": []}

    def _personal_account(self, kind):
        from actions.chrome_profile import get_selected_chrome_profile
        if kind not in self.PERSONAL_READS:
            raise CollegeError("UNSUPPORTED_GOOGLE_SERVICE")
        selection = get_selected_chrome_profile()
        role = (selection.get("roles") or {}).get("personal") or {}
        email = str(role.get("account_email") or "").strip().casefold()
        college_role = (selection.get("roles") or {}).get("college") or {}
        college = str(college_role.get("account_email") or "").strip().casefold()
        if not email or email in {academic_email(), college}:
            raise CollegeError("PERSONAL_GOOGLE_EMAIL_REQUIRED")
        identity = hashlib.sha256(email.encode()).hexdigest()
        root = profile_root() / "integrations" / "google" / "personal" / identity
        return email, GoogleCollegeAccount(kind, root, personal=True)

    def configure_personal(self, path):
        _, account = self._personal_account("gmail")
        account.save_desktop_client(path)
        return {"status": "OAUTH_CLIENT_SAVED"}

    def personal_health(self, kind):
        email, account = self._personal_account(kind)
        status = account.authorization_status(email)
        receipt = safe_read_json(account.root / f"{kind}_last_read.json", default={}) or {}
        if status == "AUTHORIZATION_SAVED" and receipt.get("last_sync"):
            status = "READ_VERIFIED"
        return {"status": status, "email": email, "last_sync": receipt.get("last_sync")}

    def verify_personal(self, kind):
        email, account = self._personal_account(kind)
        path, field, params = self.PERSONAL_READS[kind]
        data = account.api("GET", path, email, params=params)
        items = data.get(field, [])
        if not isinstance(items, list) or len(items) > 5 or any(not isinstance(item, dict) or not item.get("id") for item in items):
            raise CollegeError("INVALID_PROVIDER_RESPONSE")
        receipt = {"service": kind, "email": email, "item_count": len(items), "last_sync": time.time()}
        if not atomic_write_json(account.root / f"{kind}_last_read.json", receipt):
            raise CollegeError("GOOGLE_RECEIPT_STORAGE_FAILED")
        return {**receipt, "status": "READ_VERIFIED"}

    def disconnect_personal(self, kind):
        _, account = self._personal_account(kind)
        account.disconnect()
        account._clear_oauth_diagnostic()
        (account.root / f"{kind}_last_read.json").unlink(missing_ok=True)
        if kind == "drive":
            (account.root / "drive_cache.json").unlink(missing_ok=True)
        return {"status": "DISCONNECTED"}

    def precheck_account(self, account_id: str) -> Dict[str, Any]:
        """Run non-sensitive OAuth client preflight against Google without altering College/Personal grants."""
        try:
            if account_id == "personal":
                email, acc = self._personal_account("gmail")
                res = acc.precheck_oauth_client(email)
                return {**res, "account_id": "personal", "email": email}
            if account_id == "college":
                from actions.college_intelligence import get_college_intelligence
                ci = get_college_intelligence()
                email = str(ci.config().get("email") or default_college_email())
                res = ci.gmail.precheck_oauth_client(email)
                return {**res, "account_id": "college", "email": email}
            raise CollegeError("UNSUPPORTED")
        except CollegeError as exc:
            code = str(exc)
            return {
                "valid": False,
                "account_id": account_id,
                "status": code,
                "info": format_oauth_error_message(code, account_role=account_id),
            }

    def connect_and_verify(self, account_id: str, services: Optional[List[str]] = None) -> Dict[str, Any]:
        """Authorize selected services for Personal or College Google, then verify via real read-only API calls."""
        selected = [s for s in (services or ["gmail"]) if s in ("gmail", "calendar_read", "drive")]
        if not selected:
            selected = ["gmail"]
        pre = self.precheck_account(account_id)
        if not pre.get("valid", True):
            code = str(pre.get("status") or "OAUTH_CONFIGURATION_REQUIRED")
            info = pre.get("info") or format_oauth_error_message(code, email=str(pre.get("email") or ""), account_role=account_id)
            return {
                "success": False,
                "verified": False,
                "account_id": account_id,
                "status": code,
                "error_title": info["title"],
                "message": info["message"],
                "next_action": info["next_action"],
                "services": {},
            }

        results: Dict[str, Dict[str, Any]] = {}
        overall_ok = True
        first_error = None
        if account_id == "personal":
            with self._personal_sync_lock:
                for svc in selected:
                    conn_res = self.connect("personal", kind=svc)
                    if not conn_res.get("success"):
                        overall_ok = False
                        results[svc] = conn_res
                        if first_error is None:
                            first_error = conn_res
                        continue
                    try:
                        ver = self.verify_personal(svc)
                        results[svc] = {**ver, "success": True, "verified": True}
                    except CollegeError as exc:
                        overall_ok = False
                        info = format_oauth_error_message(str(exc), email=str(conn_res.get("email") or default_personal_email()), account_role="Personal Google")
                        results[svc] = {"success": False, "verified": False, "status": str(exc), "error_title": info["title"], "message": info["message"], "next_action": info["next_action"]}
                        if first_error is None:
                            first_error = results[svc]
        elif account_id == "college":
            from actions.college_intelligence import get_college_intelligence
            ci = get_college_intelligence()
            email = str(ci.config().get("email") or default_college_email())
            for svc in selected:
                conn_res = self.connect("college", kind=svc)
                if not conn_res.get("success"):
                    overall_ok = False
                    results[svc] = conn_res
                    if first_error is None:
                        first_error = conn_res
                    continue
                try:
                    ver = ci.check_google_data(svc)
                    results[svc] = {**ver, "success": True, "verified": True}
                except CollegeError as exc:
                    overall_ok = False
                    info = format_oauth_error_message(str(exc), email=email, account_role="SNU College Google")
                    results[svc] = {"success": False, "verified": False, "status": str(exc), "error_title": info["title"], "message": info["message"], "next_action": info["next_action"]}
                    if first_error is None:
                        first_error = results[svc]
        else:
            return {"success": False, "verified": False, "status": "UNSUPPORTED", "services": {}}

        if overall_ok:
            return {
                "success": True,
                "verified": True,
                "account_id": account_id,
                "status": "CONNECTED",
                "message": f"{account_id.title()} Google authorized and verified via real API reads.",
                "services": results,
            }
        err = first_error or {}
        return {
            "success": False,
            "verified": any(v.get("verified") for v in results.values()),
            "account_id": account_id,
            "status": err.get("status") or "AUTHORIZATION_REQUIRED",
            "error_title": err.get("error_title") or "Google Authorization Incomplete",
            "message": err.get("message") or "One or more selected services did not complete verification.",
            "next_action": err.get("next_action") or "Retry authorization for pending services.",
            "services": results,
        }

    def get_reconnect_plan(self, account_id: str = "personal") -> Dict[str, Any]:
        """Return non-destructive per-service reconnect breakdown preserving already-verified tokens."""
        det = self.get_account_detail(account_id, check_client_remote=False)
        svcs = det.get("services") or {}
        key_map = {"Gmail": "gmail", "Calendar": "calendar_read", "Drive": "drive"}
        preserved = [key_map[lbl] for lbl, st in svcs.items() if st in ("READ_VERIFIED", "AUTHORIZATION_SAVED") and lbl in key_map]
        needs_reconnect = [key_map[lbl] for lbl, st in svcs.items() if st not in ("READ_VERIFIED", "AUTHORIZATION_SAVED") and lbl in key_map]
        return {
            "account_id": account_id,
            "email": det.get("email") or "",
            "status": det.get("status") or "UNKNOWN",
            "preserved": preserved,
            "needs_reconnect": needs_reconnect,
            "services": svcs,
        }

    def _access_state_file(self) -> Path:
        return profile_root() / "integrations" / "google_access_state.json"

    def is_paused(self, account_id: str) -> bool:
        data = safe_read_json(self._access_state_file(), default={}) or {}
        return bool((data.get("paused") or {}).get(account_id, False))

    def set_paused(self, account_id: str, paused: bool) -> Dict[str, Any]:
        if account_id not in {"personal", "college", "work"}:
            return {"success": False, "status": "UNSUPPORTED"}
        data = safe_read_json(self._access_state_file(), default={}) or {}
        p_map = dict(data.get("paused") or {})
        p_map[account_id] = bool(paused)
        data["paused"] = p_map
        atomic_write_json(self._access_state_file(), data)
        if account_id == "college":
            try:
                from actions.college_intelligence import get_college_intelligence
                ci = get_college_intelligence()
                if paused:
                    ci.pause()
            except Exception:
                pass
        return {"success": True, "account_id": account_id, "paused": bool(paused)}

    def get_account_detail(self, account_id: str, *, check_client_remote: bool = False) -> Dict[str, Any]:
        """Return truthful account status, email, services, client_configured, errors, and chrome binding."""
        from actions.chrome_profile import resolve_chrome_profile_for_role
        paused = self.is_paused(account_id)
        if account_id == "personal":
            services = {}
            email = ""
            client_ok = False
            client_project_num = ""
            last_sync = None
            diag = {}
            role_prof = resolve_chrome_profile_for_role("personal")
            gmail_acc = None
            for kind, label in (("gmail", "Gmail"), ("calendar_read", "Calendar"), ("drive", "Drive")):
                try:
                    info = self.personal_health(kind)
                    email = email or info.get("email", "")
                    st_val = str(info.get("status", "UNKNOWN"))
                    services[label] = st_val
                    if st_val not in ("OAUTH_CONFIGURATION_REQUIRED", "PERSONAL_GOOGLE_EMAIL_REQUIRED", "UNKNOWN", ""):
                        client_ok = True
                    if info.get("last_sync"):
                        last_sync = max(last_sync or 0.0, float(info["last_sync"]))
                except CollegeError as exc:
                    services[label] = str(exc)
                    if str(exc) not in ("OAUTH_CONFIGURATION_REQUIRED", "PERSONAL_GOOGLE_EMAIL_REQUIRED"):
                        client_ok = True
            try:
                resolved_email, gmail_acc = self._personal_account("gmail")
                email = email or resolved_email
                diag = gmail_acc.last_oauth_error()
                try:
                    cid = str(gmail_acc.client().get("client_id") or "")
                    client_project_num = cid.split("-")[0] if "-" in cid else ""
                    if check_client_remote:
                        pre = gmail_acc.precheck_oauth_client(email)
                        if not pre.get("valid", True):
                            diag = gmail_acc.last_oauth_error()
                except CollegeError:
                    pass
            except CollegeError:
                pass
            if not last_sync:
                d_cache = self.get_cached_drive_files("personal")
                if isinstance(d_cache, dict) and d_cache.get("last_sync"):
                    last_sync = float(d_cache["last_sync"])
            authorized_services = [lbl for lbl, sv in services.items() if sv in ("AUTHORIZATION_SAVED", "READ_VERIFIED")]
            verified_services = [lbl for lbl, sv in services.items() if sv == "READ_VERIFIED"]
            err_code = str(diag.get("code") or "")
            raw_st = "PAUSED" if paused else self.get_status("personal").value
            if not paused and err_code in ("OAUTH_CLIENT_DELETED", "INVALID_GOOGLE_DESKTOP_OAUTH_CLIENT", "OAUTH_TEST_USER_RESTRICTED", "OAUTH_ORG_INTERNAL") and not verified_services:
                raw_st = err_code
            fallback_email = email or default_personal_email()
            err_info = format_oauth_error_message(err_code, email=fallback_email, account_role="Personal Google") if err_code else {}
            return {
                "account_id": "personal",
                "label": "Personal Google",
                "email": fallback_email,
                "status": raw_st,
                "paused": paused,
                "client_configured": client_ok,
                "client_valid": err_code not in ("OAUTH_CLIENT_DELETED", "INVALID_GOOGLE_DESKTOP_OAUTH_CLIENT"),
                "client_project_num": client_project_num,
                "services": services,
                "authorized_services": authorized_services,
                "verified_services": verified_services,
                "scopes": self.get_permissions("personal"),
                "last_sync": last_sync,
                "last_error": err_code,
                "last_error_info": err_info,
                "chrome_profile": role_prof.get("dir_name") or "Unmapped",
            }
        if account_id == "college":
            from actions.college_intelligence import get_college_intelligence
            ci = get_college_intelligence()
            st = ci.status()
            cfg = st.get("configuration") or {}
            email = cfg.get("email") or default_college_email()
            role_prof = resolve_chrome_profile_for_role("college")
            client_ok = False
            client_project_num = ""
            diag = ci.gmail.last_oauth_error()
            try:
                cid = str(ci.gmail.client().get("client_id") or "")
                client_project_num = cid.split("-")[0] if "-" in cid else ""
                client_ok = True
                if check_client_remote:
                    pre = ci.gmail.precheck_oauth_client(email)
                    if not pre.get("valid", True):
                        diag = ci.gmail.last_oauth_error()
            except CollegeError:
                pass
            g_auth = st.get("gmail_authorization", "UNKNOWN")
            c_auth = st.get("calendar_read_authorization", "UNKNOWN")
            d_auth = st.get("drive_authorization", "UNKNOWN")
            services = {
                "Gmail": "READ_VERIFIED" if (g_auth == "AUTHORIZATION_SAVED" and (st.get("last_sync") or st.get("gmail_last_verified_read"))) else g_auth,
                "Calendar": "READ_VERIFIED" if (c_auth == "AUTHORIZATION_SAVED" and st.get("calendar_last_sync")) else c_auth,
                "Drive": "READ_VERIFIED" if (d_auth == "AUTHORIZATION_SAVED" and st.get("drive_last_sync")) else d_auth,
            }
            authorized_services = [lbl for lbl, sv in services.items() if sv in ("AUTHORIZATION_SAVED", "READ_VERIFIED")]
            verified_services = [lbl for lbl, sv in services.items() if sv == "READ_VERIFIED"]
            last_sync = max(
                float(st.get("last_sync") or 0),
                float(st.get("gmail_last_verified_read") or 0),
                float(st.get("calendar_last_sync") or 0),
                float(st.get("drive_last_sync") or 0),
            ) or None
            err_code = str(diag.get("code") or "")
            raw_st = "PAUSED" if paused else self.get_status("college").value
            if not paused and err_code in ("OAUTH_CLIENT_DELETED", "INVALID_GOOGLE_DESKTOP_OAUTH_CLIENT", "ADMIN_APPROVAL_REQUIRED") and not verified_services:
                raw_st = err_code
            err_info = format_oauth_error_message(err_code, email=email, account_role="SNU College Google") if err_code else {}
            return {
                "account_id": "college",
                "label": "SNU College Google",
                "email": email,
                "status": raw_st,
                "paused": paused,
                "client_configured": client_ok,
                "client_valid": err_code not in ("OAUTH_CLIENT_DELETED", "INVALID_GOOGLE_DESKTOP_OAUTH_CLIENT"),
                "client_project_num": client_project_num,
                "services": services,
                "authorized_services": authorized_services,
                "verified_services": verified_services,
                "scopes": self.get_permissions("college"),
                "last_sync": last_sync,
                "last_error": err_code,
                "last_error_info": err_info,
                "chrome_profile": role_prof.get("dir_name") or "Unmapped",
            }
        return {
            "account_id": account_id,
            "label": account_id.title(),
            "email": "",
            "status": ConnectionState.UNSUPPORTED.value,
            "paused": paused,
            "client_configured": False,
            "client_valid": False,
            "client_project_num": "",
            "services": {},
            "authorized_services": [],
            "verified_services": [],
            "scopes": [],
            "last_sync": None,
            "last_error": "",
            "last_error_info": {},
            "chrome_profile": "",
        }

    def health_check(self) -> Dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "status": self.get_status().value,
            "accounts": self.get_accounts(),
        }
