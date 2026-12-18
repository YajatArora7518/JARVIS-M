"""
agent/awareness/college_outlook.py
Official Microsoft 365 / Outlook Academic Email Integration for J.A.R.V.I.S.

Provides desktop OAuth 2.0 PKCE loopback authorization against Microsoft Graph API
for university and institutional Microsoft 365 / Outlook student mailboxes.
Token encryption is anchored to the Windows DPAPI mechanism.
"""

import base64
import hashlib
import json
import logging
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
import requests

from agent.awareness.college_google import CollegeError, save_secret, load_secret
from actions.contact_directory import _read, _save

logger = logging.getLogger("JARVIS.CollegeOutlook")

ROOT = Path(__file__).resolve().parents[2]
OUTLOOK_SCOPE = "https://graph.microsoft.com/Mail.Read https://graph.microsoft.com/User.Read offline_access"
GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"


class MicrosoftCollegeAccount:
    """
    Manages OAuth 2.0 connection to Microsoft 365 / Outlook student email accounts
    via Microsoft Graph API with PKCE and Windows DPAPI protected token storage.
    """

    def __init__(self, root: Path = None, transport=None):
        from core.user_storage import academic_root
        self.root = academic_root() if root is None else Path(root)
        self.client_file = self.root / "config" / "college_outlook_client.user.json"
        self.token_file = self.root / "config" / "college_outlook_token.user.json"
        self.scope = OUTLOOK_SCOPE
        self.http = transport or requests.Session()
        self.lock = threading.RLock()

    def client(self) -> dict:
        """Loads client configuration (client_id, tenant_id)."""
        try:
            data = _read(self.client_file)
            client_info = data.get("installed", data.get("app", data))
        except Exception:
            raise CollegeError("OAUTH_CONFIGURATION_INVALID") from None

        if not isinstance(client_info, dict) or not client_info.get("client_id"):
            raise CollegeError("OAUTH_CONFIGURATION_REQUIRED")
        return client_info

    def is_configured(self) -> bool:
        """Returns True if client credentials file exists and has client_id."""
        try:
            c = self.client()
            return bool(c.get("client_id"))
        except Exception:
            return False

    def is_connected(self) -> bool:
        """Returns True if a valid token file exists."""
        return self.token_file.exists()

    def request(self, method: str, url: str, *, token: str = None, **kwargs) -> dict:
        """Executes HTTP request against Microsoft Graph with bounded retries."""
        headers = kwargs.pop("headers", {})
        if token:
            headers["Authorization"] = f"Bearer {token}"

        for attempt in range(2 if method == "GET" else 1):
            try:
                response = self.http.request(
                    method,
                    url,
                    headers=headers,
                    timeout=(5, 15),
                    allow_redirects=False,
                    **kwargs,
                )
            except requests.RequestException:
                raise CollegeError(
                    "NETWORK_UNAVAILABLE" if method == "GET" else "REQUEST_OUTCOME_UNKNOWN"
                ) from None

            if response.status_code in {429, 500, 502, 503, 504} and method == "GET" and attempt == 0:
                continue
            if response.status_code in {401, 403}:
                raise CollegeError("AUTHORIZATION_REQUIRED")
            if response.status_code == 429:
                raise CollegeError("RATE_LIMITED")
            if not (200 <= response.status_code < 300):
                raise CollegeError("PROVIDER_HTTP_ERROR")
            if not response.content:
                return {}
            try:
                data = response.json()
                if not isinstance(data, dict):
                    raise ValueError()
                return data
            except (ValueError, TypeError):
                raise CollegeError("INVALID_PROVIDER_RESPONSE") from None

    @staticmethod
    def callback_values(path: str, state: str) -> str:
        parts = urlsplit(path)
        values = parse_qs(parts.query)
        if parts.path != "/callback" or values.get("state") != [state]:
            raise CollegeError("INVALID_OAUTH_STATE")
        if values.get("error"):
            raise CollegeError("OAUTH_CANCELLED")
        if len(values.get("code", [])) != 1:
            raise CollegeError("OAUTH_CODE_MISSING")
        return values["code"][0]

    def connect(self, email: str, cancel: threading.Event = None, opener=webbrowser.open) -> dict:
        """Initiates local loopback PKCE OAuth flow for Microsoft 365."""
        client = self.client()
        cancel = cancel or threading.Event()
        tenant = client.get("tenant_id", "common")

        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )

        result = {}
        owner = self

        class Callback(BaseHTTPRequestHandler):
            def do_GET(self):
                try:
                    result["code"] = owner.callback_values(self.path, state)
                except CollegeError as exc:
                    result["error"] = str(exc)
                self.send_response(400 if "error" in result else 200)
                self.end_headers()
                self.wfile.write(b"Return to JARVIS. Microsoft authorization response captured.")

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Callback) as server:
            server.timeout = 0.25
            redirect = f"http://127.0.0.1:{server.server_port}/callback"
            auth_url = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize?" + urlencode({
                "client_id": client["client_id"],
                "response_type": "code",
                "redirect_uri": redirect,
                "scope": self.scope,
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "prompt": "select_account",
                "login_hint": email,
            })

            if not opener(auth_url):
                raise CollegeError("BROWSER_OPEN_FAILED")

            end = time.monotonic() + 120
            while not result and not cancel.is_set() and time.monotonic() < end:
                server.handle_request()

        if cancel.is_set() or not result:
            raise CollegeError("OAUTH_CANCELLED_OR_TIMED_OUT")
        if "error" in result:
            raise CollegeError(result["error"])

        token_url = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
        data = self.request(
            "POST",
            token_url,
            data={
                "client_id": client["client_id"],
                "client_secret": client.get("client_secret", ""),
                "code": result["code"],
                "code_verifier": verifier,
                "redirect_uri": redirect,
                "grant_type": "authorization_code",
                "scope": self.scope,
            },
        )

        access = data.get("access_token")
        if not access or not data.get("refresh_token"):
            raise CollegeError("OAUTH_TOKEN_INVALID")

        profile = self.request("GET", f"{GRAPH_BASE_URL}/me", token=access)
        actual = (profile.get("mail") or profile.get("userPrincipalName", "")).lower()

        if email and actual and actual != email.lower():
            raise CollegeError("ACCOUNT_MISMATCH")

        data.update(email=actual or email.lower(), expires_at=time.time() + int(data.get("expires_in", 3600)))
        with self.lock:
            save_secret(self.token_file, data)

        return {"email": actual or email, "connected": True, "provider": "outlook"}

    def access_token(self, email: str = "") -> str:
        """Retrieves or refreshes OAuth access token using DPAPI-protected refresh token."""
        with self.lock:
            data = load_secret(self.token_file)
            if not data:
                raise CollegeError("CONNECT_ACCOUNT_REQUIRED")
            if email and data.get("email") and data.get("email").lower() != email.lower():
                raise CollegeError("ACCOUNT_MISMATCH")
            if data.get("access_token") and data.get("expires_at", 0) > time.time() + 60:
                return data["access_token"]

            client = self.client()
            tenant = client.get("tenant_id", "common")
            if not data.get("refresh_token"):
                raise CollegeError("RECONNECT_ACCOUNT_REQUIRED")

            fresh = self.request(
                "POST",
                f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
                data={
                    "client_id": client["client_id"],
                    "client_secret": client.get("client_secret", ""),
                    "refresh_token": data["refresh_token"],
                    "grant_type": "refresh_token",
                    "scope": self.scope,
                },
            )
            if not fresh.get("access_token"):
                raise CollegeError("TOKEN_REFRESH_FAILED")

            data.update(fresh, expires_at=time.time() + int(fresh.get("expires_in", 3600)))
            save_secret(self.token_file, data)
            return data["access_token"]

    def api(self, method: str, path: str, email: str = "", **kwargs) -> dict:
        """Calls Microsoft Graph API authenticated endpoint."""
        token = self.access_token(email)
        clean_path = path.lstrip("/")
        return self.request(method, f"{GRAPH_BASE_URL}/{clean_path}", token=token, **kwargs)

    def fetch_messages(self, email: str = "", query: str = "", max_results: int = 10) -> list:
        """Fetches messages from Microsoft Graph student mailbox."""
        params = {"$top": min(max_results, 50)}
        if query:
            params["$search"] = f'"{query}"'
        res = self.api("GET", "me/messages", email=email, params=params)
        return res.get("value", [])

    def disconnect(self):
        """Removes local credentials without revoking remote app."""
        with self.lock:
            self.token_file.unlink(missing_ok=True)

    def revoke(self):
        """Removes token file and clears stored state."""
        self.disconnect()
        return {"revoked": True, "provider": "outlook"}
