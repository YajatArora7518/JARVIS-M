"""College-only desktop Google authorization; no Contacts grant reuse."""
import base64
import hashlib
import json
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
import requests
from actions.contact_directory import _read, _save

ROOT=Path(__file__).resolve().parents[2]
from core.user_storage import academic_root, academic_email
TARGET_STUDENT_EMAIL = academic_email()
GMAIL_SCOPE='https://www.googleapis.com/auth/gmail.readonly'
CALENDAR_SCOPE='https://www.googleapis.com/auth/calendar.events.owned https://www.googleapis.com/auth/userinfo.email'


class CollegeError(Exception):
    """Only stable, credential-free error codes cross the UI/log boundary."""


def save_secret(path,data):
    import win32crypt
    protected=win32crypt.CryptProtectData(json.dumps(data).encode(),'JARVIS College',None,None,None,0)[1]
    _save(path,{'dpapi':protected.hex()})


def load_secret(path):
    if not path.exists(): return {}
    try:
        import win32crypt
        return json.loads(win32crypt.CryptUnprotectData(bytes.fromhex(_read(path)['dpapi']),None,None,None,0)[1])
    except Exception:
        raise CollegeError('CREDENTIAL_STORAGE_UNAVAILABLE') from None


class GoogleCollegeAccount:
    def __init__(self,kind='gmail',root=None,transport=None):
        if kind not in {'gmail','calendar'}: raise ValueError('Unsupported Google service')
        root = academic_root() if root is None else Path(root)
        self.root = root
        self.kind=kind
        self.client_file=Path(root)/'config'/f'college_{kind}_client.user.json'
        self.token_file=Path(root)/'config'/f'college_{kind}_token.user.json'
        self.scope=GMAIL_SCOPE if kind=='gmail' else CALENDAR_SCOPE
        self.http=transport or requests.Session()
        self.lock=threading.RLock()

    def client(self):
        candidate_paths = [
            self.client_file,
            Path(self.client_file.parent) / "credentials.json",
            Path(self.client_file.parent) / "client_secret.json",
        ]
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

    def request(self,method,url,*,token=None,**kwargs):
        headers=kwargs.pop('headers',{})
        if token: headers['Authorization']='Bearer '+token
        # Only safe reads retry. Writes with unknown outcomes are never repeated.
        for attempt in range(2 if method=='GET' else 1):
            try:
                response=self.http.request(method,url,headers=headers,timeout=(5,15),allow_redirects=False,**kwargs)
            except requests.RequestException:
                raise CollegeError('NETWORK_UNAVAILABLE' if method=='GET' else 'REQUEST_OUTCOME_UNKNOWN') from None
            if response.status_code in {429,500,502,503,504} and method=='GET' and attempt==0:
                continue
            if response.status_code in {401,403}: raise CollegeError('AUTHORIZATION_REQUIRED')
            if response.status_code==429: raise CollegeError('RATE_LIMITED')
            if not 200<=response.status_code<300: raise CollegeError('PROVIDER_HTTP_ERROR')
            if not response.content: return {}
            try:
                data=response.json()
                if not isinstance(data,dict): raise ValueError()
                return data
            except (ValueError,TypeError): raise CollegeError('INVALID_PROVIDER_RESPONSE') from None

    @staticmethod
    def callback_values(path,state):
        parts=urlsplit(path); values=parse_qs(parts.query)
        if parts.path!='/callback' or values.get('state')!=[state]:
            raise CollegeError('INVALID_OAUTH_STATE')
        err_list = values.get('error', [])
        if err_list:
            err_code = str(err_list[0]).lower()
            if any(w in err_code for w in ['admin', 'policy', 'access_denied']):
                raise CollegeError('ADMIN_APPROVAL_REQUIRED')
            raise CollegeError('OAUTH_CANCELLED')
        if len(values.get('code',[]))!=1: raise CollegeError('OAUTH_CODE_MISSING')
        return values['code'][0]

    def connect(self,email,cancel=None,opener=webbrowser.open):
        client=self.client(); cancel=cancel or threading.Event()
        state,verifier=secrets.token_urlsafe(32),secrets.token_urlsafe(64)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        result={}; owner=self
        class Callback(BaseHTTPRequestHandler):
            def do_GET(self):
                try: result['code']=owner.callback_values(self.path,state)
                except CollegeError as exc: result['error']=str(exc)
                self.send_response(400 if 'error' in result else 200);self.end_headers()
                self.wfile.write(b'Return to JARVIS. No credentials are displayed here.')
            def log_message(self,*args): pass
        with HTTPServer(('127.0.0.1',0),Callback) as server:
            server.timeout=.25
            redirect=f'http://127.0.0.1:{server.server_port}/callback'
            url='https://accounts.google.com/o/oauth2/v2/auth?'+urlencode({
                'client_id':client['client_id'],'redirect_uri':redirect,'response_type':'code',
                'scope':self.scope,'state':state,'code_challenge':challenge,'code_challenge_method':'S256',
                'access_type':'offline','prompt':'consent','login_hint':email})
            if not opener(url): raise CollegeError('BROWSER_OPEN_FAILED')
            end=time.monotonic()+120
            while not result and not cancel.is_set() and time.monotonic()<end: server.handle_request()
        if cancel.is_set() or not result: raise CollegeError('OAUTH_CANCELLED_OR_TIMED_OUT')
        if 'error' in result: raise CollegeError(result['error'])
        data=self.request('POST','https://oauth2.googleapis.com/token',data={
            'client_id':client['client_id'],'client_secret':client.get('client_secret',''),
            'code':result['code'],'code_verifier':verifier,'redirect_uri':redirect,'grant_type':'authorization_code'})
        access=data.get('access_token')
        if not access or not data.get('refresh_token'): raise CollegeError('OAUTH_TOKEN_INVALID')
        profile=self.request('GET','https://gmail.googleapis.com/gmail/v1/users/me/profile' if self.kind=='gmail'
                             else 'https://www.googleapis.com/oauth2/v2/userinfo',token=access)
        actual=profile.get('emailAddress',profile.get('email','')).lower()
        if actual!=email.lower(): raise CollegeError('ACCOUNT_MISMATCH')
        data.update(email=actual,expires_at=time.time()+int(data.get('expires_in',3600)))
        with self.lock: save_secret(self.token_file,data)
        return {'email':actual,'connected':True}

    def access_token(self,email):
        with self.lock:
            data=load_secret(self.token_file)
            if not data or data.get('email')!=email.lower(): raise CollegeError('CONNECT_ACCOUNT_REQUIRED')
            if data.get('access_token') and data.get('expires_at',0)>time.time()+60: return data['access_token']
            client=self.client()
            if not data.get('refresh_token'): raise CollegeError('RECONNECT_ACCOUNT_REQUIRED')
            fresh=self.request('POST','https://oauth2.googleapis.com/token',data={
                'client_id':client['client_id'],'client_secret':client.get('client_secret',''),
                'refresh_token':data['refresh_token'],'grant_type':'refresh_token'})
            if not fresh.get('access_token'): raise CollegeError('TOKEN_REFRESH_FAILED')
            data.update(fresh,expires_at=time.time()+int(fresh.get('expires_in',3600)))
            save_secret(self.token_file,data)
            return data['access_token']

    def api(self,method,path,email,**kwargs):
        base='https://gmail.googleapis.com/gmail/v1/users/me/' if self.kind=='gmail' else 'https://www.googleapis.com/calendar/v3/'
        return self.request(method,base+path,token=self.access_token(email),**kwargs)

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
        seen_ids = set()
        if history_path.exists():
            try:
                seen_ids = set(json.loads(history_path.read_text(encoding="utf-8")).get("seen_ids", []))
            except Exception:
                pass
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
            history_path.write_text(json.dumps({"seen_ids": list(seen_ids), "last_sync": datetime.now(timezone.utc).isoformat()}, indent=2), encoding="utf-8")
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
