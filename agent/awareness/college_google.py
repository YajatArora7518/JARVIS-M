"""College-only desktop Google authorization; no Contacts grant reuse."""
from core.storage_security import safe_read_json, atomic_write_json, get_file_lock
import base64
import hashlib
import html as _html
import json
import re
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict
from urllib.parse import parse_qs, urlencode, urlsplit
import requests
from actions.contact_directory import _read, _save

ROOT=Path(__file__).resolve().parents[2]
from core.user_storage import academic_root, academic_email
TARGET_STUDENT_EMAIL = academic_email()
GMAIL_SCOPE='https://www.googleapis.com/auth/gmail.readonly'
CALENDAR_SCOPE='https://www.googleapis.com/auth/calendar.events.owned https://www.googleapis.com/auth/userinfo.email'
DRIVE_SCOPE='https://www.googleapis.com/auth/drive.metadata.readonly https://www.googleapis.com/auth/userinfo.email'
_SERVICES = {
    'gmail': (GMAIL_SCOPE, 'https://gmail.googleapis.com/gmail/v1/users/me/'),
    'calendar': (CALENDAR_SCOPE, 'https://www.googleapis.com/calendar/v3/'),
    'calendar_read': ('https://www.googleapis.com/auth/calendar.events.readonly https://www.googleapis.com/auth/userinfo.email', 'https://www.googleapis.com/calendar/v3/'),
    'drive': (DRIVE_SCOPE, 'https://www.googleapis.com/drive/v3/'),
    'tasks': ('https://www.googleapis.com/auth/tasks.readonly https://www.googleapis.com/auth/userinfo.email',
              'https://tasks.googleapis.com/tasks/v1/'),
}


class CollegeError(Exception):
    """Only stable, credential-free error codes cross the UI/log boundary."""


OAUTH_ERROR_CATALOG = {
    "OAUTH_CONFIGURATION_REQUIRED": (
        "Desktop OAuth Client JSON Missing",
        "No Google Cloud Desktop OAuth client JSON is saved for this account.",
        "Open Google Cloud Console -> Credentials -> Create OAuth client ID (Desktop app), download the JSON, and import it here.",
    ),
    "INVALID_GOOGLE_DESKTOP_OAUTH_CLIENT": (
        "Invalid Google Desktop OAuth JSON",
        "The selected file is not a valid Google Cloud Desktop App client JSON (must contain an 'installed' block).",
        "Download a Desktop app client JSON (client_secret_*.json) from Google Cloud Console and re-import it.",
    ),
    "OAUTH_CLIENT_DELETED": (
        "Google Cloud OAuth Client Was Deleted",
        "The saved Google Desktop OAuth client was deleted or disabled in Google Cloud Console.",
        "Create a new OAuth Client ID (Desktop app) in Google Cloud Console, ensure Audience + Test Users include this account, download the new JSON, and re-import it.",
    ),
    "OAUTH_TEST_USER_RESTRICTED": (
        "Google Account Not Registered as Test User",
        "Google authorization was denied because this account is not registered as a test user on the OAuth consent screen.",
        "In Google Cloud Console -> Google Auth Platform -> Audience, add this email address under Test users and save, then retry Sign in with Google.",
    ),
    "OAUTH_ORG_INTERNAL": (
        "Internal-Only Google Cloud OAuth App",
        "This Google Cloud OAuth application audience is set to Internal (Google Workspace org only), so personal @gmail.com accounts are blocked.",
        "Switch Audience to External (Testing) and add your personal Gmail under Test users, or create a separate Desktop OAuth client under a personal Cloud project.",
    ),
    "ADMIN_APPROVAL_REQUIRED": (
        "Google Workspace Admin Approval Required",
        "The institution's Google Workspace administrator policy restricts external third-party access for this scope/app.",
        "Ask the Workspace administrator to allowlist this OAuth client ID, or keep this service disconnected while other permitted services remain active.",
    ),
    "OAUTH_INVALID_SCOPE": (
        "Google Permission Checkbox or API Missing",
        "The Google OAuth grant did not include this service's required scope (the permission checkbox on Google's consent screen may have been left unchecked, or the API is disabled).",
        "Click Reconnect, approve and check all permission boxes on Google's consent screen, and ensure Gmail/Calendar/Drive APIs are enabled in Google Cloud Console.",
    ),
    "REDIRECT_URI_MISMATCH": (
        "Loopback Redirect URI Unsupported",
        "The configured Google OAuth client rejected the Desktop localhost loopback callback URL.",
        "Ensure the OAuth Client ID type in Google Cloud Console is 'Desktop app' (not Web application).",
    ),
    "ACCOUNT_MISMATCH": (
        "Wrong Google Account Approved",
        "You signed in with a different Google email than the selected JARVIS account role.",
        "Retry Sign in with Google and select the exact email shown on this card inside its mapped Chrome profile.",
    ),
    "PERSONAL_GOOGLE_EMAIL_REQUIRED": (
        "Personal Chrome Role Email Missing",
        "No distinct personal @gmail.com account is mapped under Chrome Profiles.",
        "Open Chrome Profiles -> map Personal Role to your personal Chrome profile cleanly separate from College.",
    ),
    "COLLEGE_EMAIL_REQUIRED": (
        "College Email Missing",
        "Your institutional email address is not configured yet.",
        "Set your @snu.edu.in address in College Configuration before connecting.",
    ),
    "OAUTH_CANCELLED": (
        "Google Authorization Denied or Canceled",
        "Google returned access_denied (this happens if consent was canceled, the app is in Testing mode without this account in Test users, or an Internal org app rejected @gmail.com).",
        "Confirm this email is in Google Cloud Console -> Audience -> Test users (External/Testing) or retry consent in the mapped Chrome profile.",
    ),
    "OAUTH_CANCELLED_OR_TIMED_OUT": (
        "Authorization Timed Out or Canceled",
        "No Google OAuth callback reached JARVIS before timeout (e.g., if the browser displayed 'Access blocked' and the tab was closed).",
        "Check if Google showed 'Access blocked / Test User' or deleted client in Chrome, fix Audience/Test Users if needed, and retry.",
    ),
    "AUTHORIZATION_REQUIRED": (
        "Google Sign-In Pending",
        "OAuth client configuration is saved, but this Google service has not been authorized yet.",
        "Click Sign in with Google and approve the requested read-only permissions in Chrome.",
    ),
    "RECONNECT_ACCOUNT_REQUIRED": (
        "Google Re-Authorization Needed",
        "The saved Google refresh token expired or was revoked.",
        "Click Reconnect to re-authorize this service cleanly.",
    ),
    "CREDENTIAL_STORAGE_UNAVAILABLE": (
        "Windows Encrypted Storage Unavailable",
        "JARVIS could not decrypt saved OAuth client/token data under the active Windows user session.",
        "Re-import your Desktop OAuth Client JSON and re-authorize under your Windows login session.",
    ),
    "NETWORK_UNAVAILABLE": (
        "Network Offline",
        "Could not reach Google OAuth endpoints.",
        "Check internet connectivity and retry.",
    ),
    "BROWSER_OPEN_FAILED": (
        "Browser Launch Failed",
        "JARVIS could not open Google Chrome or system browser for consent.",
        "Open Connections -> Chrome Profiles to verify Chrome path and profile mapping.",
    ),
}


def sanitize_oauth_text(text: str) -> str:
    """Strip any credential-like fragments from user/diagnostic strings."""
    clean = str(text or "").strip()
    clean = re.sub(r"(code|access_token|refresh_token|client_secret|state)=[^\s&\"']+", r"\1=[REDACTED]", clean, flags=re.I)
    clean = re.sub(r"ya29\.[a-zA-Z0-9_\-]+", "[REDACTED_TOKEN]", clean)
    clean = re.sub(r"1//[a-zA-Z0-9_\-]+", "[REDACTED_REFRESH]", clean)
    clean = re.sub(r"GOCSPX-[a-zA-Z0-9_\-]+", "[REDACTED_SECRET]", clean)
    return clean[:400]


def decode_google_auth_error(auth_error_b64: str) -> str:
    """Decode base64 authError payload from accounts.google.com/signin/oauth/error cleanly."""
    token = str(auth_error_b64 or "").strip()
    if not token:
        return ""
    try:
        padded = token + "=" * (-len(token) % 4)
        raw = base64.urlsafe_b64decode(padded)
        printable = re.findall(r"[A-Za-z0-9_ .,:;/'\-]{3,}", raw.decode("utf-8", errors="ignore"))
        return " | ".join(printable)[:300]
    except Exception:
        return ""


def classify_google_oauth_error(error_code: str, error_description: str = "", error_subtype: str = "") -> str:
    """Map Google OAuth callback/redirect errors into non-sensitive actionable JARVIS error codes."""
    code_l = str(error_code or "").lower()
    desc_l = str(error_description or "").lower()
    sub_l = str(error_subtype or "").lower()
    combined = f"{code_l} {sub_l} {desc_l}"
    if "admin" in combined or "policy" in combined:
        return "ADMIN_APPROVAL_REQUIRED"
    if "org_internal" in combined or "internal_only" in combined or "organization internal" in combined:
        return "OAUTH_ORG_INTERNAL"
    if "deleted_client" in combined:
        return "OAUTH_CLIENT_DELETED"
    if "invalid_client" in combined or "unauthorized_client" in combined:
        return "INVALID_GOOGLE_DESKTOP_OAUTH_CLIENT"
    if "redirect_uri" in combined:
        return "REDIRECT_URI_MISMATCH"
    if "invalid_scope" in combined or ("scope" in combined and "invalid" in combined):
        return "OAUTH_INVALID_SCOPE"
    if any(k in combined for k in ("test_user", "test user", "tester", "developer-approved", "verification process", "access_blocked")):
        return "OAUTH_TEST_USER_RESTRICTED"
    return "OAUTH_CANCELLED"


def format_oauth_error_message(error_code: str, *, email: str = "", account_role: str = "") -> Dict[str, str]:
    """Return user-friendly non-sensitive explanation + legitimate next corrective step."""
    code = str(error_code or "AUTHORIZATION_REQUIRED").strip()
    if code.startswith("PERMISSION_REQUIRED_"):
        perm = code.removeprefix("PERMISSION_REQUIRED_")
        return {
            "code": code,
            "title": f"Local JARVIS Permission '{perm}' Is Disabled",
            "message": f"JARVIS permission '{perm}' is currently switched off for {account_role or 'College Google'} ({email or 'college account'}).",
            "next_action": f"Click 'Manage Permissions' on this card to enable '{perm}', then retry Connect / Verify.",
        }
    title, msg, action = OAUTH_ERROR_CATALOG.get(
        code,
        (
            f"Google Connection Status: {code}",
            f"Google returned status '{sanitize_oauth_text(code)}' for {email or account_role or 'this account'}.",
            "Review Google Cloud Console settings and retry Connect.",
        ),
    )
    if email:
        msg = msg.replace("this account", email)
    return {
        "code": code,
        "title": title,
        "message": msg,
        "next_action": action,
    }


def _resolve_chrome_opener(role: str, expected_email: str):
    """Build an account-role-aware browser opener using explicitly mapped Chrome profiles cleanly."""
    def _open(url: str) -> bool:
        try:
            from actions.chrome_profile import (
                get_chrome_executable,
                open_url_in_chrome_profile,
                resolve_chrome_profile_for_role,
            )
            chrome_bin = get_chrome_executable()
            resolved = resolve_chrome_profile_for_role(role)
            if chrome_bin and resolved.get("verified") and resolved.get("dir_name"):
                mapped_email = str(resolved.get("account_email") or "").strip().casefold()
                exp_cf = str(expected_email or "").strip().casefold()
                if mapped_email and exp_cf and mapped_email != exp_cf:
                    return False
                launch_res = open_url_in_chrome_profile(
                    str(resolved.get("display_name") or "Default"),
                    url,
                    profile_dir=str(resolved["dir_name"]),
                    account_email=expected_email,
                )
                if launch_res.get("verified"):
                    return True
        except Exception as exc:
            logging.getLogger("JARVIS.CollegeGoogle").warning("Profile browser launch fallback: %s", type(exc).__name__)
        return bool(webbrowser.open(url))
    return _open


def save_secret(path,data):
    import win32crypt
    protected=win32crypt.CryptProtectData(json.dumps(data).encode(),'JARVIS College',None,None,None,0)
    _save(path,{'dpapi':protected.hex()})


def load_secret(path):
    if not path.exists(): return {}
    try:
        import win32crypt
        return json.loads(win32crypt.CryptUnprotectData(bytes.fromhex(_read(path)['dpapi']),None,None,None,0)[1])
    except Exception:
        raise CollegeError('CREDENTIAL_STORAGE_UNAVAILABLE') from None


def read_desktop_client(path):
    try:
        path = Path(path)
        if path.stat().st_size > 65536:
            raise ValueError()
        client = _read(path)['installed']
        client_id, secret = client['client_id'], client['client_secret']
        if not isinstance(client_id, str) or not client_id.endswith('.apps.googleusercontent.com') or not isinstance(secret, str) or not secret.strip():
            raise ValueError()
    except (OSError, ValueError, TypeError, KeyError):
        raise CollegeError('INVALID_GOOGLE_DESKTOP_OAUTH_CLIENT') from None
    return {'client_id': client_id, 'client_secret': secret}


class GoogleCollegeAccount:
    def __init__(self,kind='gmail',root=None,transport=None,*,personal=False):
        if kind not in _SERVICES: raise ValueError('Unsupported Google service')
        root = academic_root() if root is None else Path(root)
        self.root = root
        self.kind=kind
        self.personal = personal
        if personal:
            self.client_file = root / 'desktop_oauth_client.user.json'
            self.token_file = root / f'{kind}_grant.dpapi.json'
            self.diagnostics_file = root / 'oauth_diagnostics.json'
        else:
            self.client_file = root / 'config' / f'college_{kind}_client.user.json'
            self.token_file = root / 'config' / f'college_{kind}_token.user.json'
            self.diagnostics_file = root / 'memory' / 'college_oauth_diagnostics.json'
        self.scope,self.api_base=_SERVICES[kind]
        self.http=transport or requests.Session()
        self.lock=threading.RLock()

    def _record_oauth_diagnostic(self, code: str, *, email: str = '', raw_error: str = '', description: str = '') -> None:
        role = 'personal' if self.personal else 'college'
        info = format_oauth_error_message(code, email=email, account_role=role)
        try:
            payload = {
                'account_role': role,
                'email': str(email or '').strip().casefold(),
                'service': self.kind,
                'code': str(code),
                'raw_error': sanitize_oauth_text(raw_error),
                'description': sanitize_oauth_text(description),
                'title': info['title'],
                'message': info['message'],
                'next_action': info['next_action'],
                'timestamp': time.time(),
            }
            self.diagnostics_file.parent.mkdir(parents=True, exist_ok=True)
            self.diagnostics_file.write_text(json.dumps(payload, indent=2), encoding='utf-8')
        except Exception as exc:
            logging.getLogger("JARVIS.CollegeGoogle").warning("Could not write OAuth diagnostics: %s", type(exc).__name__)

    def _clear_oauth_diagnostic(self) -> None:
        try:
            if self.diagnostics_file.exists():
                self.diagnostics_file.unlink(missing_ok=True)
        except Exception as exc:
            logging.getLogger("JARVIS.CollegeGoogle").warning("Could not clear OAuth diagnostics: %s", type(exc).__name__)

    def last_oauth_error(self) -> Dict[str, Any]:
        try:
            if self.diagnostics_file.exists():
                data = json.loads(self.diagnostics_file.read_text(encoding='utf-8'))
                if isinstance(data, dict):
                    return data
        except Exception as exc:
            logging.getLogger("JARVIS.CollegeGoogle").warning("Could not read OAuth diagnostics: %s", type(exc).__name__)
        return {}

    def precheck_oauth_client(self, email: str = '', *, timeout: float = 8.0) -> Dict[str, Any]:
        """Non-sensitive check against Google OAuth endpoint to detect deleted/internal/bad clients early."""
        client = self.client()
        cid = str(client.get('client_id') or '')
        project_num = cid.split('-')[0] if '-' in cid else ''
        challenge = base64.urlsafe_b64encode(hashlib.sha256(b'jarvis_precheck').digest()).decode().rstrip('=')
        params = urlencode({
            'client_id': cid,
            'redirect_uri': 'http://127.0.0.1:54321/callback',
            'response_type': 'code',
            'scope': self.scope,
            'state': 'precheck',
            'code_challenge': challenge,
            'code_challenge_method': 'S256',
            'access_type': 'offline',
            'prompt': 'select_account consent',
            **({'login_hint': email} if email else {}),
        })
        try:
            resp = self.http.request(
                'GET',
                f'https://accounts.google.com/o/oauth2/v2/auth?{params}',
                timeout=timeout,
                allow_redirects=False,
            )
        except requests.RequestException:
            return {'valid': True, 'status': 'OFFLINE_SKIPPED', 'project_num': project_num, 'info': None}
        loc = str(getattr(resp, 'headers', {}).get('Location', '') or '')
        if 'signin/oauth/error' in loc or 'authError=' in loc:
            q = parse_qs(urlsplit(loc).query)
            decoded = decode_google_auth_error((q.get('authError') or [''])[0])
            err_code = classify_google_oauth_error(decoded or loc, decoded)
            self._record_oauth_diagnostic(err_code, email=email, raw_error='auth_precheck', description=decoded)
            return {
                'valid': False,
                'status': err_code,
                'project_num': project_num,
                'description': sanitize_oauth_text(decoded),
                'info': format_oauth_error_message(err_code, email=email, account_role='personal' if self.personal else 'college'),
            }
        if getattr(resp, 'status_code', 0) >= 400:
            err_code = classify_google_oauth_error(str(getattr(resp, 'text', '')[:300]))
            self._record_oauth_diagnostic(err_code, email=email, raw_error=f'http_{resp.status_code}')
            return {
                'valid': False,
                'status': err_code,
                'project_num': project_num,
                'info': format_oauth_error_message(err_code, email=email, account_role='personal' if self.personal else 'college'),
            }
        return {'valid': True, 'status': 'CLIENT_ACTIVE', 'project_num': project_num, 'info': None}

    def client(self):
        protected = self.client_file.with_suffix('.dpapi.json')
        if protected.exists():
            stored = load_secret(protected)
            if not isinstance(stored, dict) or not stored.get('client_id'):
                raise CollegeError('CREDENTIAL_STORAGE_UNAVAILABLE')
            return stored
        if self.personal:
            raise CollegeError('OAUTH_CONFIGURATION_REQUIRED')
        candidate_paths = [
            self.client_file,
            Path(self.client_file.parent) / "credentials.json",
            Path(self.client_file.parent) / "client_secret.json",
        ]
        if self.root.parent.name == "default":
            candidate_paths.append(ROOT / "config" / f"college_{self.kind}_client.user.json")
        client_data = {}
        for p in candidate_paths:
            if p.exists():
                try:
                    raw = _read(p)
                    client_data = raw.get('installed') or raw.get('web') or {}
                    if client_data.get('client_id'):
                        break
                except Exception:
                    continue
        if not client_data.get('client_id'):
            raise CollegeError('OAUTH_CONFIGURATION_REQUIRED')
        return client_data

    def save_desktop_client(self, path):
        save_secret(self.client_file.with_suffix('.dpapi.json'), read_desktop_client(path))
        self._clear_oauth_diagnostic()

    def request(self, method, url, *, token=None, **kwargs):
        from core.smoke_isolation import active
        if active():
            raise PermissionError("Account access disabled in smoke mode")
        import random
        headers = kwargs.pop('headers', {})
        if token:
            headers['Authorization'] = 'Bearer ' + token
        is_token_refresh = (method == 'POST' and url == 'https://oauth2.googleapis.com/token')
        retryable = (method == 'GET') or is_token_refresh
        max_attempts = 3 if retryable else 1
        response = None
        for attempt in range(max_attempts):
            try:
                response = self.http.request(method, url, headers=headers, timeout=(5, 15), allow_redirects=False, **kwargs)
            except requests.Timeout:
                if attempt + 1 < max_attempts:
                    time.sleep(min(2.0, 0.35 * (2 ** attempt)) * random.uniform(0.8, 1.2))
                    continue
                raise CollegeError('NETWORK_UNAVAILABLE' if method == 'GET' else 'REQUEST_OUTCOME_UNKNOWN') from None
            except requests.RequestException:
                if attempt + 1 < max_attempts:
                    time.sleep(min(2.0, 0.35 * (2 ** attempt)) * random.uniform(0.8, 1.2))
                    continue
                raise CollegeError('NETWORK_UNAVAILABLE' if method == 'GET' else 'REQUEST_OUTCOME_UNKNOWN') from None
            if response.status_code in {429, 500, 502, 503, 504} and retryable and attempt + 1 < max_attempts:
                retry_after = 0.0
                try:
                    raw_ra = (response.headers or {}).get('Retry-After')
                    if raw_ra is not None:
                        retry_after = min(3.0, max(0.0, float(raw_ra)))
                except (TypeError, ValueError):
                    retry_after = 0.0
                backoff = retry_after if retry_after > 0 else (min(2.5, 0.4 * (2 ** attempt)) * random.uniform(0.8, 1.2))
                time.sleep(backoff)
                continue
            break
        if response is None:
            raise CollegeError('NETWORK_UNAVAILABLE' if method == 'GET' else 'REQUEST_OUTCOME_UNKNOWN')
        if response.status_code == 400 and url == 'https://oauth2.googleapis.com/token':
            try:
                error = response.json()
            except (ValueError, TypeError):
                error = {}
            if isinstance(error, dict):
                err_val = str(error.get('error') or '')
                if err_val == 'invalid_grant':
                    raise CollegeError('RECONNECT_ACCOUNT_REQUIRED')
                if err_val == 'deleted_client':
                    raise CollegeError('OAUTH_CLIENT_DELETED')
                if err_val in ('invalid_client', 'unauthorized_client'):
                    raise CollegeError('INVALID_GOOGLE_DESKTOP_OAUTH_CLIENT')
        if response.status_code == 403:
            try:
                err_body = json.dumps(response.json()).lower()
            except Exception:
                err_body = ""
            if any(k in err_body for k in ("ratelimitexceeded", "userratelimitexceeded", "dailylimitexceeded", "quotaexceeded")):
                raise CollegeError('RATE_LIMITED')
            if any(k in err_body for k in ("accessnotconfigured", "has not been used in project", "api has not been used", "insufficient permissions", "insufficientpermissions")):
                raise CollegeError('OAUTH_INVALID_SCOPE')
            raise CollegeError('AUTHORIZATION_REQUIRED')
        if response.status_code == 401:
            raise CollegeError('AUTHORIZATION_REQUIRED')
        if response.status_code == 429:
            raise CollegeError('RATE_LIMITED')
        if not 200 <= response.status_code < 300:
            raise CollegeError('PROVIDER_HTTP_ERROR')
        if not response.content:
            return {}
        try:
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError()
            return data
        except (ValueError, TypeError):
            raise CollegeError('INVALID_PROVIDER_RESPONSE') from None

    @staticmethod
    def callback_values(path,state):
        parts=urlsplit(path); values=parse_qs(parts.query)
        if parts.path!='/callback' or values.get('state')!=[state]:
            raise CollegeError('INVALID_OAUTH_STATE')
        err_list = values.get('error', [])
        if err_list:
            raw_err = str(err_list[0])
            sub_err = str((values.get('error_subtype') or [''])[0])
            desc_err = str((values.get('error_description') or [''])[0])
            raise CollegeError(classify_google_oauth_error(raw_err, desc_err, sub_err))
        if len(values.get('code',[]))!=1: raise CollegeError('OAUTH_CODE_MISSING')
        return values['code'][0]

    def connect(self,email,cancel=None,opener=None):
        client=self.client(); cancel=cancel or threading.Event()
        browser_opener = opener if opener is not None else _resolve_chrome_opener('personal' if self.personal else 'college', email)
        if opener is None:
            precheck = self.precheck_oauth_client(email)
            if not precheck.get('valid', True):
                raise CollegeError(str(precheck.get('status') or 'INVALID_GOOGLE_DESKTOP_OAUTH_CLIENT'))
        state,verifier=secrets.token_urlsafe(32),secrets.token_urlsafe(64)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        result={}; owner=self
        class Callback(BaseHTTPRequestHandler):
            def do_GET(self):
                try:
                    result['code']=owner.callback_values(self.path,state)
                    body_html = (
                        '<html><body style="font-family:Segoe UI,sans-serif;padding:32px;color:#111;">'
                        '<h2>Google Account Connected to J.A.R.V.I.S</h2>'
                        '<p>Authorization completed cleanly. You may close this tab and return to J.A.R.V.I.S.</p>'
                        '</body></html>'
                    ).encode('utf-8')
                    self.send_response(200)
                except CollegeError as exc:
                    err_code = str(exc)
                    result['error'] = err_code
                    q_err = parse_qs(urlsplit(self.path).query)
                    raw_e = str((q_err.get('error') or [''])[0])
                    raw_d = str((q_err.get('error_description') or [''])[0])
                    owner._record_oauth_diagnostic(err_code, email=email, raw_error=raw_e, description=raw_d)
                    info = format_oauth_error_message(err_code, email=email, account_role='personal' if owner.personal else 'college')
                    body_html = (
                        '<html><body style="font-family:Segoe UI,sans-serif;padding:32px;color:#111;">'
                        f'<h2>{_html.escape(info["title"])}</h2>'
                        f'<p>{_html.escape(info["message"])}</p>'
                        f'<p><b>Next step:</b> {_html.escape(info["next_action"])}</p>'
                        '<p>No credentials are displayed here. Return to J.A.R.V.I.S.</p></body></html>'
                    ).encode('utf-8')
                    self.send_response(400)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.end_headers()
                self.wfile.write(body_html)
            def log_message(self,*args): pass
        with HTTPServer(('127.0.0.1',0),Callback) as server:
            server.timeout=.25
            redirect=f'http://127.0.0.1:{server.server_port}/callback'
            url='https://accounts.google.com/o/oauth2/v2/auth?'+urlencode({
                'client_id':client['client_id'],'redirect_uri':redirect,'response_type':'code',
                'scope':self.scope,'state':state,'code_challenge':challenge,'code_challenge_method':'S256',
                'access_type':'offline','prompt':'select_account consent','login_hint':email})
            if not browser_opener(url):
                self._record_oauth_diagnostic('BROWSER_OPEN_FAILED', email=email)
                raise CollegeError('BROWSER_OPEN_FAILED')
            end=time.monotonic()+120
            while not result and not cancel.is_set() and time.monotonic()<end: server.handle_request()
        if cancel.is_set() or not result:
            self._record_oauth_diagnostic('OAUTH_CANCELLED_OR_TIMED_OUT', email=email)
            raise CollegeError('OAUTH_CANCELLED_OR_TIMED_OUT')
        if 'error' in result:
            raise CollegeError(result['error'])
        try:
            data=self.request('POST','https://oauth2.googleapis.com/token',data={
                'client_id':client['client_id'],'client_secret':client.get('client_secret',''),
                'code':result['code'],'code_verifier':verifier,'redirect_uri':redirect,'grant_type':'authorization_code'})
            access=data.get('access_token')
            if not access or not data.get('refresh_token'): raise CollegeError('OAUTH_TOKEN_INVALID')
            profile=self.request('GET','https://gmail.googleapis.com/gmail/v1/users/me/profile' if self.kind=='gmail'
                                 else 'https://www.googleapis.com/oauth2/v2/userinfo',token=access)
            actual=str(profile.get('emailAddress',profile.get('email','')) or '').strip().casefold()
            if actual!=email.lower(): raise CollegeError('ACCOUNT_MISMATCH')
            if not self._has_required_scope(str(data.get('scope') or '')):
                raise CollegeError('OAUTH_INVALID_SCOPE')
        except CollegeError as exc:
            self._record_oauth_diagnostic(str(exc), email=email)
            raise
        data.update(email=actual,expires_at=time.time()+int(data.get('expires_in',3600)))
        with self.lock: save_secret(self.token_file,data)
        self._clear_oauth_diagnostic()
        return {'email':actual,'connected':True}

    def _has_required_scope(self, granted_scope: str) -> bool:
        """Verify non-empty granted OAuth scope includes this service's primary required scope."""
        granted = str(granted_scope or '').strip()
        if not granted:
            return True
        required = str(self.scope or '').split()
        return not required or required[0] in granted.split()

    def access_token(self,email):
        with self.lock:
            data=load_secret(self.token_file)
            if not data or data.get('email')!=email.lower(): raise CollegeError('CONNECT_ACCOUNT_REQUIRED')
            if data.get('reconnect_required'): raise CollegeError('RECONNECT_ACCOUNT_REQUIRED')
            expiry = data.get('expires_at')
            if data.get('access_token') and isinstance(expiry, (int, float)) and expiry>time.time()+60: return data['access_token']
            client=self.client()
            if not data.get('refresh_token'): raise CollegeError('RECONNECT_ACCOUNT_REQUIRED')
            try:
                fresh=self.request('POST','https://oauth2.googleapis.com/token',data={
                    'client_id':client['client_id'],'client_secret':client.get('client_secret',''),
                    'refresh_token':data['refresh_token'],'grant_type':'refresh_token'})
            except CollegeError as error:
                if str(error) == 'RECONNECT_ACCOUNT_REQUIRED':
                    data['reconnect_required'] = True
                    save_secret(self.token_file, data)
                raise
            if not fresh.get('access_token'): raise CollegeError('TOKEN_REFRESH_FAILED')
            data.update(fresh,expires_at=time.time()+int(fresh.get('expires_in',3600)))
            save_secret(self.token_file,data)
            return data['access_token']

    def authorization_status(self, email):
        """Inspect the local grant without opening a browser or calling Google."""
        if not email:
            return 'COLLEGE_EMAIL_REQUIRED'
        try:
            self.client()
            with self.lock:
                data = load_secret(self.token_file)
        except CollegeError as error:
            return str(error)
        if not data:
            return 'AUTHORIZATION_REQUIRED'
        if not isinstance(data, dict) or data.get('email') != email.casefold():
            return 'ACCOUNT_MISMATCH'
        if data.get('reconnect_required'):
            return 'RECONNECT_ACCOUNT_REQUIRED'
        if not self._has_required_scope(str(data.get('scope') or '')):
            return 'OAUTH_INVALID_SCOPE'
        expiry = data.get('expires_at')
        if data.get('refresh_token') or (data.get('access_token') and isinstance(expiry, (int, float)) and expiry > time.time() + 60):
            return 'AUTHORIZATION_SAVED'
        return 'RECONNECT_ACCOUNT_REQUIRED'

    def _invalidate_cached_access_token(self, email: str) -> None:
        with self.lock:
            data = load_secret(self.token_file)
            if isinstance(data, dict) and data.get('email') == email.lower():
                data.pop('access_token', None)
                data['expires_at'] = 0
                save_secret(self.token_file, data)

    def api(self, method, path, email, **kwargs):
        try:
            return self.request(method, self.api_base + path, token=self.access_token(email), **kwargs)
        except CollegeError as exc:
            # Refresh cached token once if the server revoked an unexpired access token (401).
            if str(exc) == 'AUTHORIZATION_REQUIRED' and method == 'GET':
                self._invalidate_cached_access_token(email)
                return self.request(method, self.api_base + path, token=self.access_token(email), **kwargs)
            raise

    def disconnect(self):
        with self.lock: self.token_file.unlink(missing_ok=True)

    def revoke(self):
        with self.lock:
            data=load_secret(self.token_file)
            token=data.get('refresh_token') or data.get('access_token')
            if token: self.request('POST','https://oauth2.googleapis.com/revoke',data={'token':token})
            self.disconnect()
        return {'revoked':True}

    def sync_unread_notices(self, target_email=None) -> dict:
        """Read only the explicitly configured institutional mailbox."""
        owner = academic_email(self.root)
        if not owner:
            raise CollegeError("COLLEGE_EMAIL_REQUIRED")
        target = (target_email or owner).lower().strip()
        if target != owner:
            raise CollegeError("ACCOUNT_MISMATCH")
        history_path = self.root / "memory" / "college_email_history.json"
        history_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with get_file_lock(history_path):
                history = safe_read_json(history_path, default={"seen_ids": [], "schema_version": 1},
                                         required_fields=("seen_ids",), raise_on_error=True)
                if not isinstance(history["seen_ids"], list) or not all(isinstance(v, str) for v in history["seen_ids"]):
                    raise ValueError("Malformed history")
                previous = history_path.read_bytes() if history_path.exists() else None
                seen_ids = set(history["seen_ids"])
        except (ValueError, OSError, TypeError):
            return {"success": False, "status": "HISTORY_DAMAGED", "message": "Review college sync history and backups."}
        try:
            token = self.access_token(target)
            from urllib.parse import quote
            q_str = quote("is:unread (subject:exam OR subject:assignment OR subject:class OR subject:quiz OR subject:notice)")
            res = self.api("GET", f"messages?q={q_str}", target)
            messages = res.get("messages", [])
            new_notices = []
            for msg_stub in messages:
                m_id = msg_stub.get("id")
                if m_id and m_id not in seen_ids:
                    seen_ids.add(m_id)
                    full_msg = self.api("GET", f"messages/{m_id}", target)
                    new_notices.append(full_msg)
            from datetime import datetime, timezone
            with get_file_lock(history_path):
                try:
                    if previous != (history_path.read_bytes() if history_path.exists() else None):
                        return {"success": False, "status": "HISTORY_CHANGED"}
                    history.update(seen_ids=sorted(seen_ids), last_sync=datetime.now(timezone.utc).isoformat())
                    if not atomic_write_json(history_path, history):
                        raise OSError("Unverified sync")
                except (ValueError, OSError, TypeError):
                    return {"success": False, "status": "HISTORY_SAVE_FAILED", "message": "College sync could not be verified."}
            return {
                "success": True,
                "target_email": target,
                "count": len(new_notices),
                "messages": new_notices
            }
        except CollegeError as e:
            err_str = str(e)
            if err_str in ["CONNECT_ACCOUNT_REQUIRED", "OAUTH_CONFIGURATION_REQUIRED", "AUTHORIZATION_REQUIRED", "ADMIN_APPROVAL_REQUIRED"]:
                return {
                    "success": False,
                    "status": "ADMIN_APPROVAL_REQUIRED" if err_str == "ADMIN_APPROVAL_REQUIRED" else "AUTHORIZATION_REQUIRED",
                    "error": err_str,
                    "message": f"Google Workspace admin approval required for {target}." if err_str == "ADMIN_APPROVAL_REQUIRED" else f"College Gmail authorization required for {target}."
                }
            raise
