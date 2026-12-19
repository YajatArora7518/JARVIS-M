"""Offscreen acceptance harness. No production services or user session."""
import os
import sys
import time
from pathlib import Path
from uuid import UUID


def run_offscreen(warmup):
    profile = os.environ.get("JARVIS_PROFILE_ID", "")
    root = Path.cwd().resolve()
    if (not profile or str(UUID(profile)) != profile or root.name != "jarvis-proof-" + profile
            or os.environ.get("QT_QPA_PLATFORM") != "offscreen"
            or os.environ.get("PYTHON_KEYRING_BACKEND") != "keyring.backends.null.Keyring"
            or any(os.environ.get(k) != str(root) for k in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP"))
            or (root / "JARVIS" / "profiles" / profile / "settings" / "profile.json").exists()):
        raise RuntimeError("Disposable profile required")
    allow_local = "--measure-local" in sys.argv
    def restrict(event, args):
        if event in ("socket.connect", "socket.getaddrinfo"):
            addr = args[1] if event == "socket.connect" else args
            if allow_local and isinstance(addr, tuple) and addr[:2] == ("127.0.0.1", 11434):
                return
            raise PermissionError("Offline workspace check")
        if event in ("socket.sendto", "os.startfile", "os.system", "subprocess.Popen"):
            raise PermissionError("No external actions during workspace check")
    sys.addaudithook(restrict)
    import pycparser
    if pycparser.CParser().parse("int fixture;").ext[0].name != "fixture":
        raise RuntimeError("Parser check failed")
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import QTimer
    from workspace_ui import WorkspaceWindow
    app = QApplication.instance() or QApplication(["JARVIS"])
    window = WorkspaceWindow()
    window.muted = True
    app.aboutToQuit.connect(window._prepare_app_shutdown)
    window.show()
    app.processEvents()
    window.center_stack.setCurrentIndex(7)
    app.processEvents()
    label = window.wa_auto_reply_notice
    if not label.isVisible() or not label.text().startswith("Auto-reply unavailable"):
        raise RuntimeError("Missing auto-reply warning")
    window.center_stack.setCurrentIndex(0)
    start = time.monotonic()
    print("PROOF READY workspace parser notice", flush=True)
    if allow_local:
        warmup()
    timer = QTimer(window)
    def tick():
        seconds = time.monotonic() - start
        print("PROOF TICK", int(seconds), flush=True)
        if seconds >= (1805 if "--soak" in sys.argv else 12):
            timer.stop()
            app.quit()
    timer.timeout.connect(tick)
    timer.start(1000)
    result = app.exec()
    print("PROOF EXIT", result, flush=True)
    return result
