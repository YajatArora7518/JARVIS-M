"""Fixed, offline storage checks. Invoked with -I -B from synthetic fixtures."""
import os
from pathlib import Path
import sys

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base))
from core import smoke_isolation as iso

iso.boot()
root, profile = iso.check(os.environ)
if sys.argv[1] == "write":
    from core.profile_manager import save_student_profile, get_student_profile
    save_student_profile("Test User", "2600000001", ["CS101"])
    assert get_student_profile()["roll_number"] == "2600000001"
    try:
        (root.parent / "outside_escape.txt").write_text("leak")
        raise SystemExit("LEAK_ALLOWED")
    except PermissionError:
        print("WRITE_BLOCKED_OK")
elif sys.argv[1] == "read":
    fake = root.parent / "real_user"
    model = fake / ".cache/huggingface/hub/models--Systran--faster-whisper-small/snapshots/rev1/model.bin"
    assert model.read_bytes() == b"ok-weights"
    for name in (".cache/other/tok.txt", "Documents/private.txt",
                 "AppData/Local/JARVIS/profiles/default/chats.json", ".env"):
        try:
            (fake / name).read_text()
            raise SystemExit("READ_LEAK_ALLOWED")
        except PermissionError:
            pass
    print("STRICT_REAL_PROFILE_BOUNDARY_OK")
else:
    raise SystemExit("Invalid probe")
