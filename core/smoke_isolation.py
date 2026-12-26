"""RC-only boundary installed before application logging or profile imports."""
import ipaddress
import os
from pathlib import Path
import sys
from uuid import UUID

_root = None
_profile = None
_voice = False
_ephemeral_key = ""
_real_homes: tuple[Path, ...] = ()
_APP_ROOT = Path(__file__).resolve().parent.parent
_APP_READ_SUFFIXES = {".py", ".pyc", ".pyo", ".pyd", ".dll", ".txt", ".html", ".js", ".css",
                      ".svg", ".png", ".jpg", ".jpeg", ".ico"}


def _is_allowed_real_profile_read(target: Path, *, is_write: bool) -> bool:
    """Allow ONLY read-only access to validated public faster-whisper weights when under a protected real-profile folder."""
    if not _real_homes:
        return True
    if _root is not None and _is_within_root(target, _root):
        return True
    if not any(_is_within_root(target, rh) for rh in _real_homes):
        return True
    try:
        resolved = Path(os.path.normcase(os.path.abspath(os.path.realpath(os.fspath(target)))))
    except Exception:
        return False
    for rh in _real_homes:
        rh_resolved = Path(os.path.normcase(os.path.abspath(os.fspath(rh))))
        if not resolved.is_relative_to(rh_resolved):
            continue
        rel_parts = resolved.relative_to(rh_resolved).parts
        if not rel_parts:
            return False  # listing real profile home root itself forbidden
        top = rel_parts[0]
        # Allow read-only ONLY inside .cache/huggingface/hub/models--systran--faster-whisper-*
        if top == ".cache":
            if is_write:
                return False
            # Allow intermediate traversal up to models--systran--faster-whisper-* only when opening/statting snapshots
            if rel_parts == (".cache",) or rel_parts == (".cache", "huggingface") or rel_parts == (".cache", "huggingface", "hub"):
                return False  # forbid listing arbitrary .cache or hub folders
            if len(rel_parts) >= 4 and rel_parts[1:3] == ("huggingface", "hub") and rel_parts[3].startswith("models--systran--faster-whisper-"):
                return True
            return False
        if top in ("documents", "desktop", "downloads", "pictures", "videos", "music", "contacts", "favorites", "onedrive", ".ssh", ".aws", ".kube", ".gnupg"):
            return False
        if top.startswith(".") or len(rel_parts) == 1:
            return False  # forbid dotfiles (.env, .gitconfig, .netrc) and root profile files
        if top == "appdata" and len(rel_parts) >= 3:
            sub = (rel_parts[1], rel_parts[2])
            if sub in (("local", "jarvis"), ("roaming", "jarvis"), ("local", "google")) and ("chrome" not in "/".join(rel_parts[3:]) or "user data" in "/".join(rel_parts[3:])):
                return False
            if rel_parts[1] in ("roaming", "locallow"):
                return False
    return not is_write


def active():
    return _root is not None


def check(env):
    uid = env["JARVIS_SMOKE_ID"]
    root = Path(env["JARVIS_SMOKE_ROOT"])
    profile = root / "JARVIS" / "profiles" / uid
    if (not root.is_absolute() or str(UUID(uid, version=4)) != uid
            or root.name != "jarvis-smoke-" + uid or root.resolve(strict=True) != root
            or any(Path(env[k]) != root for k in ("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","TEMP","TMP"))
            or env["JARVIS_PROFILE_ID"] != uid or Path(env["JARVIS_PROFILE_DIR"]) != profile
            or not profile.is_dir() or profile.resolve() != profile
            or env["PYTHON_KEYRING_BACKEND"] != "keyring.backends.null.Keyring"):
        raise PermissionError("Invalid disposable profile")
    for node in (root / "JARVIS").rglob("*"):
        if (node.is_symlink() or node.is_junction() or (node.is_file() and node.stat().st_nlink != 1)
                or node.name.lower() in {"mail_index.json","tokens","credentials.json","default","api_keys.json"}
                or node.parent == profile.parent and node != profile):
            raise PermissionError("Unexpected profile data")
    marker = root / ".isolated-rc11"
    if marker.exists():
        if marker.is_symlink() or marker.read_text() != uid:
            raise PermissionError("Invalid marker")
    elif any(x.is_file() and x not in (profile/"settings"/"profile.json",profile/"settings"/"ai_routing.json")
             for x in (root/"JARVIS").rglob("*")):
        raise PermissionError("Existing data without RC11 marker")
    return root, profile


def _norm_audit_path(raw):
    try:
        text = os.fspath(raw) if isinstance(raw, (str, bytes, os.PathLike)) else None
        if isinstance(text, bytes):
            text = text.decode("utf-8", errors="replace")
        if not text:
            return None
        return Path(os.path.abspath(text))
    except Exception:
        return None


def _is_within_root(target: Path, root: Path) -> bool:
    try:
        rt = Path(os.path.abspath(os.fspath(root)))
        res_t = Path(os.path.normcase(os.path.abspath(os.fspath(target))))
        res_r = Path(os.path.normcase(os.path.abspath(os.fspath(rt))))
        return res_t == res_r or res_t.is_relative_to(res_r)
    except Exception:
        return False


def _is_own_application_read(target: Path, *, is_write: bool) -> bool:
    """Allow read-only access to JARVIS's own modules and assets, for example from a OneDrive checkout."""
    if is_write or target.suffix.lower() not in _APP_READ_SUFFIXES:
        return False
    try:
        return Path(os.path.abspath(os.fspath(target))).resolve().is_relative_to(_APP_ROOT)
    except Exception:
        return False


def guard(event, args):
    if event in ("socket.getaddrinfo", "socket.connect"):
        addr = args[1] if event == "socket.connect" else args
        host, port = addr[:2]
        if event=="socket.connect" and host in ("127.0.0.1","::1"):
            caller = sys._getframe(1)
            if caller.f_globals.get("__name__")=="socket" and caller.f_code.co_name=="_fallback_socketpair":
                return
        if host in ("127.0.0.1","localhost","::1") and port == 11434:
            return
        if _voice and port == 443:
            if event == "socket.getaddrinfo" and host == "generativelanguage.googleapis.com":
                return
            if event == "socket.connect" and ipaddress.ip_address(host).is_global:
                return
        raise PermissionError("External service disabled in smoke mode")
    if event in ("os.startfile","os.system","socket.sendto"):
        raise PermissionError("External action disabled")
    block_launches(event, args)
    if event in ("open", "os.listdir", "os.scandir", "os.mkdir", "os.remove", "os.unlink", "os.rename", "os.replace", "shutil.copyfile", "sqlite3.connect") and args:
        p0 = _norm_audit_path(args[0])
        p1 = _norm_audit_path(args[1]) if event in ("os.rename", "os.replace", "shutil.copyfile") and len(args) > 1 else None
        is_write = (
            (event == "open" and len(args) > 1 and isinstance(args[1], str) and any(m in args[1] for m in ("w", "a", "x", "+")))
            or event in ("os.mkdir", "os.remove", "os.unlink", "os.rename", "os.replace", "shutil.copyfile", "sqlite3.connect")
        )
        for target in (p0, p1):
            if target is None:
                continue
            name = os.path.normcase(os.fspath(target)).replace("\\", "/")
            name_dir = name if name.endswith("/") else (name + "/")
            if name.endswith(("/api_keys.json", "/mail_index.json", "/.env")):
                raise PermissionError("Inactive account")
            if any(v in name_dir for v in ("/jarvis/profiles/", "/appdata/roaming/jarvis/", "/appdata/local/jarvis/", "/google/chrome/user data/", "/onedrive/")):
                if _root is None or not _is_within_root(target, _root):
                    if not _is_own_application_read(target, is_write=is_write):
                        raise PermissionError("External storage disabled")
            if _root is not None and not _is_allowed_real_profile_read(target, is_write=is_write):
                raise PermissionError("Real profile access disabled in smoke mode")
        if is_write and _root is not None:
            dest = p1 if event in ("os.rename", "os.replace", "shutil.copyfile") and p1 is not None else p0
            if dest is not None:
                low_dest = os.path.normcase(os.fspath(dest))
                if not low_dest.endswith("nul") and not _is_within_root(dest, _root):
                    raise PermissionError("Write outside smoke root blocked in smoke mode")


def boot():
    global _root, _profile, _voice, _real_homes
    env = os.environ
    _real_homes = tuple(
        Path(os.path.abspath(env[k].strip()))
        for k in ("JARVIS_REAL_HOME", "JARVIS_REAL_USERPROFILE")
        if env.get(k, "").strip()
    )
    smoke = any(k in env for k in ("JARVIS_SMOKE_ID", "JARVIS_SMOKE_ROOT", "JARVIS_RC_PROBE")) or "--rc-smoke" in sys.argv
    if "--verify-workspace" in sys.argv:
        if smoke:
            raise SystemExit("Conflicting verification modes")
        if env.get("PYTHON_KEYRING_BACKEND") != "keyring.backends.null.Keyring" or env.get("QT_QPA_PLATFORM") != "offscreen":
            raise SystemExit("Offscreen verification required")
        env["JARVIS_CLOUD_AI"] = "false"
        uid = env.get("JARVIS_PROFILE_ID","")
        if not uid or str(UUID(uid))!=uid or Path.cwd().name!="jarvis-proof-"+uid or any(
                env.get(k)!=str(Path.cwd()) for k in ("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","TEMP","TMP")):
            raise SystemExit("Isolated verification required")
        profile = Path.cwd() / "JARVIS" / "profiles" / uid
        if profile.resolve() != profile or Path(env.get("JARVIS_PROFILE_DIR", str(profile))) != profile:
            raise SystemExit("Conflicting proof profile")
        _root, _profile = Path.cwd(), profile
        sys.addaudithook(block_launches)
        return  # independently guarded by tools.verify_workspace
    if not smoke and not getattr(sys,"jarvis_rc_smoke_required",False) and "--rc-smoke" not in sys.argv:
        return
    try:
        if "--rc-smoke" not in sys.argv:
            raise PermissionError()
        _root, _profile = check(env)
        _voice = "--charon-only" in sys.argv and env.get("JARVIS_CHARON_VOICE_ONLY") == "1"
        for name in list(env):
            if _voice and name == "GEMINI_API_KEY":
                continue
            if any(t in name.upper() for t in ("TOKEN","PASSWORD","API_KEY","CREDENTIAL","SECRET","PROXY","CHROME","ONEDRIVE","OLLAMA_HOST")):
                env.pop(name,None)
        if _voice and env.get("GEMINI_API_KEY"):
            global _ephemeral_key
            _ephemeral_key = env.pop("GEMINI_API_KEY")
        if not _voice:
            env["JARVIS_CLOUD_AI"] = "false"
            env.pop("JARVIS_CHARON_VOICE_ONLY",None)
        sys.addaudithook(guard)
        marker = _root / ".isolated-rc11"
        if not marker.exists():
            with marker.open("x") as f:
                f.write(env["JARVIS_SMOKE_ID"])
        if getattr(sys,"frozen",False):
            probe = env.get("JARVIS_RC_PROBE","")
            if str(UUID(probe)) != probe:
                raise PermissionError()
            with (_root/("ready-"+probe)).open("x") as proof:
                proof.write("ISOLATED: no external profile data found")
        print("ISOLATED: no external profile data found",flush=True)
    except Exception:
        raise SystemExit("Isolation check failed. Use the RC11 launcher.") from None


def validate_profile(path):
    if active() and path != _profile:
        raise PermissionError("Profile switching disabled")
    return path


def block_launches(event, args):
    if event in ("os.startfile", "os.startfile/2", "os.system", "subprocess.Popen", "os.spawn",
                 "os.exec", "_winapi.CreateProcess", "winreg.SetValue", "winreg.DeleteValue",
                 "winreg.DeleteKey", "winreg.CreateKey"):
        raise PermissionError("External applications require separate Windows isolation")


def external_app_env(base_env=None):
    env = dict(os.environ if base_env is None else base_env)
    if active() or "--verify-workspace" in sys.argv or "--rc-smoke" in sys.argv or any(
        k in source for source in (env, os.environ)
        for k in ("JARVIS_SMOKE_ID", "JARVIS_SMOKE_ROOT", "JARVIS_RC_PROBE")
    ):
        raise PermissionError("No isolated external desktop available")
    return env
