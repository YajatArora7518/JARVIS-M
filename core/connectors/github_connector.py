"""core/connectors/github_connector.py
Read-only GitHub Connector for J.A.R.V.I.S Productivity Workspace.

Stores optional PAT encrypted via DPAPI (reusing college_google save_secret /
load_secret) or reads GITHUB_TOKEN / GH_TOKEN environment variable cleanly.
Never fabricates repository or PR state when unauthenticated.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests

from agent.awareness.college_google import load_secret, save_secret
from core.connectors.base import BaseConnector, ConnectionState, ConnectorCapability
from core.user_storage import profile_root


class GitHubConnector(BaseConnector):
    """GitHub read-only connector for repositories, issues, and pull requests."""

    API_BASE = "https://api.github.com"

    def __init__(self, token_path: Optional[Path] = None, transport=None):
        super().__init__(
            provider_id="github",
            display_name="GitHub",
            capabilities=[ConnectorCapability.AI_INFERENCE],
        )
        self._explicit_token_path = Path(token_path) if token_path is not None else None
        self.http = transport or requests.Session()
        self._last_user: Optional[Dict[str, Any]] = None

    @property
    def token_file(self) -> Path:
        if self._explicit_token_path is not None:
            return self._explicit_token_path
        return profile_root() / "connectors" / "github_token.user.json"

    def _get_token(self) -> str:
        env_tok = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
        if env_tok:
            return env_tok
        if self.token_file.exists():
            try:
                data = load_secret(self.token_file)
                return str(data.get("token") or "").strip()
            except Exception:
                return ""
        return ""

    def get_status(self, account_id: Optional[str] = None) -> ConnectionState:
        tok = self._get_token()
        if not tok:
            return ConnectionState.AUTHORIZATION_REQUIRED
        return ConnectionState.CONNECTED

    def connect(self, account_id: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        token = str(kwargs.get("token") or "").strip()
        if not token:
            return {
                "success": False,
                "status": ConnectionState.AUTHORIZATION_REQUIRED.value,
                "message": "GitHub personal access token is required to connect.",
            }
        try:
            resp = self.http.get(
                f"{self.API_BASE}/user",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github+json",
                },
                timeout=(5, 12),
            )
            if resp.status_code in (401, 403):
                return {
                    "success": False,
                    "status": ConnectionState.AUTHORIZATION_REQUIRED.value,
                    "message": "GitHub rejected the supplied token.",
                }
            resp.raise_for_status()
            user = resp.json()
            self._last_user = user
            save_secret(
                self.token_file,
                {
                    "token": token,
                    "login": user.get("login", ""),
                    "name": user.get("name", ""),
                    "saved_at": time.time(),
                },
            )
            return {
                "success": True,
                "status": ConnectionState.CONNECTED.value,
                "login": user.get("login", ""),
                "name": user.get("name", ""),
            }
        except Exception as exc:
            return {"success": False, "status": ConnectionState.FAILED.value, "error": str(exc)}

    def disconnect(self, account_id: Optional[str] = None) -> bool:
        try:
            if self.token_file.exists():
                self.token_file.unlink()
            self._last_user = None
            return True
        except Exception:
            return False

    def get_permissions(self, account_id: Optional[str] = None) -> List[str]:
        return ["repo:read", "user:read"] if self._get_token() else []

    def get_accounts(self) -> List[Dict[str, Any]]:
        if self.token_file.exists():
            try:
                data = load_secret(self.token_file)
                if data.get("login"):
                    return [{"login": data["login"], "provider": "github", "connected": True}]
            except Exception:
                pass
        env_tok = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
        if env_tok:
            return [{"login": "env_token", "provider": "github", "connected": True}]
        return []

    def list_repositories(self, limit: int = 10) -> Dict[str, Any]:
        tok = self._get_token()
        if not tok:
            return {"success": False, "status": ConnectionState.AUTHORIZATION_REQUIRED.value, "repos": []}
        try:
            resp = self.http.get(
                f"{self.API_BASE}/user/repos?sort=updated&per_page={max(1, min(30, int(limit)))}",
                headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
                timeout=(5, 12),
            )
            if resp.status_code in (401, 403):
                return {"success": False, "status": ConnectionState.AUTHORIZATION_REQUIRED.value, "repos": []}
            resp.raise_for_status()
            repos = [
                {
                    "full_name": r.get("full_name"),
                    "private": bool(r.get("private")),
                    "html_url": r.get("html_url"),
                    "updated_at": r.get("updated_at"),
                }
                for r in (resp.json() or [])
            ]
            self.last_successful_sync = time.time()
            return {"success": True, "status": "OFFICIAL_VERIFIED", "repos": repos}
        except Exception as exc:
            return {"success": False, "status": ConnectionState.FAILED.value, "error": str(exc), "repos": []}

    def sync(self, account_id: Optional[str] = None) -> Dict[str, Any]:
        return self.list_repositories(limit=10)

    def health_check(self) -> Dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "status": self.get_status().value,
            "accounts": self.get_accounts(),
        }
