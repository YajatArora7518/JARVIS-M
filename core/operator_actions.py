"""Narrow Windows routes for the existing command pipeline and security callback."""
import os
import re
import subprocess
from pathlib import Path

from core.user_storage import profile_root

PACKAGES = {"discord":"Discord.Discord", "spotify":"Spotify.Spotify",
            "vs code":"Microsoft.VisualStudioCode", "chrome":"Google.Chrome",
            "7zip":"7zip.7zip", "vlc":"VideoLAN.VLC", "notepad++":"Notepad++.Notepad++"}
GROUPS = {
    "PC information": "system_info",
    "Applications": "open_app windows_system_controller",
    "Files and folders": "file_controller file_processor system_info",
    "Browser": "browser_control chrome_profile web_search fetch_webpage",
    "Install apps": "operator_install",
    "Uninstall apps": "operator_uninstall",
    "WhatsApp messages": "whatsapp whatsapp_send_message whatsapp_reply",
    "Scheduled messages": "scheduled_whatsapp",
    "WhatsApp calls": "whatsapp whatsapp_voice_call whatsapp_video_call",
    "Screen analysis": "visual_agent screen_processor",
    "Calendar changes": "calendar_write",
    "Academic monitoring": "academic_monitor",
    "Email changes": "email_write",
    "System services": "windows_service_control",
}


def allowed(tool):
    from core.smoke_isolation import active
    if active() and (str(tool).startswith("whatsapp") or tool in (
            "scheduled_whatsapp","email_write","calendar_write","academic_monitor","social_chat")):
        return False
    # These are additional owner restrictions. Existing authorization still applies.
    from core.storage_security import safe_read_json
    path = profile_root()/"settings"/"operator-access.json"
    if not path.exists():
        return True
    settings = safe_read_json(path, default=False, recover_corrupt=False)
    return isinstance(settings,dict) and all(settings.get(k,True) is True
        for k,v in GROUPS.items() if tool in v.split())


def result(status, message, verified=False):
    return dict(status=status, message=message, success=verified, verified=verified)


def approve(prompt):
    from core.security import default_security_manager
    cb = default_security_manager.confirmation_callback
    return cb is not None and cb(prompt) is True


def package(action, name):
    pkg = PACKAGES.get(name.casefold())
    if not pkg:
        return result("EXACT_PACKAGE_REQUIRED","Choose an approved package: " + ", ".join(PACKAGES))
    if not allowed("operator_"+action):
        return result("DENIED","This package operation is disabled.")
    exe = Path(os.environ["LOCALAPPDATA"])/"Microsoft/WindowsApps/winget.exe"
    if not exe.is_file():
        return result("WINGET_UNAVAILABLE","Windows App Installer is required.")
    impact = " Local settings, app data and integrations may be removed. Restart requirements unknown." if action=="uninstall" else ""
    if not approve(f"{action.title()} exactly {pkg} via Windows Package Manager (winget source)?{impact}"):
        return result("CANCELLED","No package change approved.")
    args = ["--id",pkg,"--exact","--source","winget","--disable-interactivity"]
    def run(op, timeout):
        return subprocess.run([str(exe),op,*args],stdin=subprocess.DEVNULL,capture_output=True,
            timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        done = run(action,300)
        if done.returncode:
            return result("PACKAGE_UNVERIFIED",f"{pkg}: winget exited {done.returncode}. Check Windows before retrying.")
        check = run("list",30)
        code = check.returncode & 0xffffffff
        if action=="install" and code==0 and pkg.encode() in check.stdout:
            return result("INSTALLED",f"Installed and listed: {pkg}",True)
        if action=="uninstall" and code==0x8A150014:
            return result("UNINSTALLED",f"Uninstalled, no matching installed package: {pkg}",True)
        return result("PACKAGE_UNVERIFIED",f"{pkg}: cannot verify final installation state.")
    except (OSError,subprocess.TimeoutExpired):
        return result("PACKAGE_UNVERIFIED","Package operation incomplete or timed out. Check Windows before retrying.")


def command(text):
    if re.search(
        r"storage|drive mein|duplicate files|files delete|selected files|important (?:mail|email)|roll number|roll list|list mein|quiz aur|kal koi submission|daily college briefing|next class batao"
        r"|\b(?:seat|exam hall|exam room|room number|hall ticket|seating|sitting arrangement)\b"
        r"|(?:\broom\b.*\b(?:exam|midsem|endsem|midterm|endterm|quiz|[a-z]{2,5}[- ]?\d{2,4})\b)"
        r"|(?:\b(?:exam|midsem|endsem|midterm|endterm|quiz|[a-z]{2,5}[- ]?\d{2,4})\b.*\broom\b)"
        r"|सीट|रूम|कमरा|रोल\s*लिस्ट|एग्जाम\s*हॉल",
        text,
        re.I,
    ):
        try:
            from core.academic_inbox import command as insight
            response = insight(text)
            if response is not None:
                return response
        except Exception as exc:
            return result("REVIEW_UNAVAILABLE", "Check access and provider status: "+type(exc).__name__)
    folder_create = re.fullmatch(r"(desktop|downloads|documents) (?:par|mein|pe) ([\w .+-]{1,80}?) folder (?:banao|bana do)",text,re.I)
    if folder_create:
        from actions.file_controller import _resolve_path
        from actions.windows_system_controller import execute_system_capability
        base = _resolve_path(folder_create[1])
        redirected = Path(os.environ.get("OneDrive",str(Path.home()))) / "Desktop"
        if folder_create[1].lower()=="desktop" and redirected.is_dir() and redirected != base and not os.environ.get("JARVIS_ALLOWED_PATHS"):
            base = redirected
        rec = execute_system_capability("create_folder",{"path":str(base),"name":folder_create[2]})
        return {**rec,"message":rec.get("stdout") or rec.get("stderr") or "Folder not created."}
    named = re.fullmatch(r"([\w .+-]{1,64}?) (minimize|maximize|restore|focus) (?:karo|kar do)",text,re.I)
    english = re.fullmatch(r"(minimize|maximize|restore|focus|switch to) ([\w .+-]{1,64})",text,re.I)
    if named or english:
        name,op = named.groups() if named else english.groups()[::-1]
        if not re.search(r"\b(window|call|panel|chat|tab|jarvis|frame|board)\b",name,re.I):
            if not allowed("windows_system_controller"):
                return result("DENIED","App control disabled.")
            from actions.windows_system_controller import execute_system_capability
            cap = "focus" if op.lower()=="switch to" else op.lower()
            rec = execute_system_capability(cap+"_window",{"app_name":name})
            return {**rec, "message":rec.get("stdout") or rec.get("stderr") or "Window unavailable."}
    restart_match = re.fullmatch(r"restart\s+([\w .+-]{1,48})|([\w .+-]{1,48}?)\s+restart\s+(?:karo|kar do)", text, re.I)
    if restart_match:
        app_target = (restart_match.group(1) or restart_match.group(2) or "").strip()
        if not re.search(r"\b(computer|pc|laptop|system|windows|device|service)\b", app_target, re.I):
            if not allowed("open_app"):
                return result("DENIED", "App control disabled.")
            from actions.computer_settings import computer_settings
            from actions.open_app import open_app
            computer_settings({"action": "close_app", "value": app_target})
            launched = open_app(app_name=app_target)
            ok = bool(isinstance(launched, dict) and launched.get("success") and launched.get("verified"))
            msg = launched.get("message") if isinstance(launched, dict) else str(launched)
            return {**(launched if isinstance(launched, dict) else {}), "success": ok, "verified": ok, "action": "restart_app", "message": msg}
    if re.fullmatch(r"(?:background (?:mein|me) (?:kaunse|konse) apps chal rahe (?:hain|hai)|(?:list|show) background apps|unnecessary background apps identify karo)[?.]?",text,re.I):
        if not allowed("system_info"):
            return result("DENIED","PC information disabled.")
        import psutil
        procs = [(m.rss, p.info["name"] or "unknown",p.pid) for p in psutil.process_iter(["memory_info","name"])
                 if (m:=p.info["memory_info"])]
        return result("OBSERVED","Top processes by RAM (usage alone cannot identify unused apps):\n"+
                      "\n".join(f"{n} · PID {pid} · {size//1048576} MiB" for size,n,pid in sorted(procs,reverse=True)[:12]),True)
    if re.fullmatch(r"(?:unused|unnecessary|sab|all) (?:background )?(?:applications?|apps?) (?:band|close) (?:karo|kar do)",text,re.I):
        return result("CLARIFICATION_REQUIRED","Choose a specific application. Nothing closed.")
    if re.fullmatch(r"(?:downloads|documents|desktop) (?:ke|mein) duplicate files (?:identify karo|dhundo)",text,re.I):
        from actions.file_controller import _resolve_path
        text = "find duplicates in "+str(_resolve_path(text.split()[0]))
    match = re.fullmatch(r"(install|uninstall) (.{1,48})",text,re.I)
    reverse = re.fullmatch(r"(.{1,48}?) (install|uninstall) (?:kar do|karo|karna)",text,re.I)
    if match or reverse:
        op,name = match.groups() if match else reverse.groups()[::-1]
        if name.lower() in PACKAGES or op.lower()=="uninstall" or reverse:
            return package(op.lower(),name.strip())
    folder = re.fullmatch(r"(?:explorer (?:mein|me) )?(downloads|documents|desktop)(?: folder)? (?:kholo|open karo)",text,re.I)
    search = re.fullmatch(r"(downloads|documents|desktop) (?:mein|me) (.+?) (?:wali )?pdf (?:dhundo|dhoondo) aur kholo",text,re.I)
    file_op = re.fullmatch(r'(zip|extract|restore from recycle bin|find duplicates in) "?([a-z]:\\[^"]+)"?',text,re.I)
    if not (folder or search or file_op):
        return None
    if not allowed("file_controller"):
        return result("DENIED","File actions disabled.")
    from actions import file_controller as files
    try:
        if file_op:
            op,raw = file_op.groups()
            target = files._guard_path(raw)
            if op.lower()=="find duplicates in":
                return files.duplicate_files(target)
            if not approve(f"{op} exactly {target}?"):
                return result("CANCELLED","No file change approved.")
            if op.lower()=="restore from recycle bin":
                return files.restore_recycled(target)
            return files.archive(target,op.lower()=="extract")
        target = files._guard_path(files._resolve_path((folder or search)[1]))
        if search:
            found = [p for p in target.glob("*.pdf") if search[2].casefold() in p.stem.casefold()
                     and p.is_file() and not p.is_symlink()]
            if len(found)!=1:
                return result("CLARIFICATION_REQUIRED",f"{len(found)} matching PDFs. Specify a unique name.")
            target = files._guard_path(found[0])
        if not allowed("open_app"):
            return result("DENIED","App launch disabled.")
        os.startfile(str(target))
        return result("DISPATCHED",f"Windows received the open request for {target}.")
    except Exception as exc:
        return result("FILE_ACTION_FAILED",f"File operation not verified ({type(exc).__name__}).")

