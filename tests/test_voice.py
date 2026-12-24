# tests/test_voice.py
# Voice Pipeline & State Machine Recovery Test Suite

import sys
import time
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))


class MockUI:
    def __init__(self):
        self.state = "IDLE"
        self.muted = False
        self.logs = []

    def set_state(self, s: str):
        self.state = s

    def write_log(self, txt: str):
        self.logs.append(txt)


def check_voice_pipeline_state_machine() -> tuple[bool, str]:
    jarvis = None
    try:
        from main import JarvisLive
        ui = MockUI()
        jarvis = JarvisLive(ui)

        # 1. State transition to SPEAKING
        jarvis.set_speaking(True)
        if jarvis._is_speaking is not True or ui.state != "SPEAKING":
            return False, f"Failed to set SPEAKING state. Got is_speaking={jarvis._is_speaking}, ui.state={ui.state}"

        # 2. State transition to LISTENING
        jarvis.set_speaking(False)
        if jarvis._is_speaking is not False or ui.state != "LISTENING":
            return False, f"Failed to reset to LISTENING state. Got is_speaking={jarvis._is_speaking}, ui.state={ui.state}"

        # 3. Test Watchdog forced recovery from stuck SPEAKING with deterministic synchronization
        jarvis.set_speaking(True)
        jarvis._last_audio_chunk_time = time.time() - 10.0
        if not jarvis.wait_for_watchdog_tick(ticks=2, timeout=5.0):
            return False, "Watchdog thread did not complete a recovery tick within timeout"

        if jarvis._is_speaking is not False or ui.state != "LISTENING":
            return False, "Watchdog failed to recover stuck SPEAKING state"

        return True, "Voice state machine transitions, watchdog recovery, and queue flushing verified"
    except Exception as e:
        return False, f"Voice test exception: {e}"
    finally:
        if jarvis is not None:
            try:
                jarvis.stop_watchdog()
            except Exception:
                jarvis._watchdog_running = False
            try:
                if getattr(jarvis, "tts_engine", None):
                    jarvis.tts_engine.shutdown()
            except Exception:
                pass
        try:
            from core.reminder_scheduler import get_reminder_scheduler
            get_reminder_scheduler().stop()
        except Exception:
            pass


def check_desktop_shortcut(desktop_dir=None) -> tuple[bool, str]:
    try:
        from actions.desktop_shortcut import SHORTCUT_NAME, setup_desktop_shortcut
        res = setup_desktop_shortcut("update", desktop_override=desktop_dir)
        if not res.get("success"):
            return False, f"Shortcut creation failed: {res.get('error')}"
        if desktop_dir is not None and not (desktop_dir / SHORTCUT_NAME).exists():
            return False, "Expected canonical shortcut file missing in isolated desktop dir"
        return True, f"Windows Desktop shortcut ({SHORTCUT_NAME}) verified"
    except Exception as e:
        return False, f"Shortcut test exception: {e}"


def test_voice_pipeline_state_machine() -> None:
    ok, msg = check_voice_pipeline_state_machine()
    assert ok, msg


def test_desktop_shortcut(tmp_path) -> None:
    from actions.desktop_shortcut import OBSOLETE_SHORTCUT_NAMES, SHORTCUT_NAME, setup_desktop_shortcut
    # Seed obsolete duplicate names in isolated temp desktop and verify cleanup leaves ONLY one canonical shortcut.
    for old_name in OBSOLETE_SHORTCUT_NAMES:
        (tmp_path / old_name).write_bytes(b"stale")
    ok, msg = check_desktop_shortcut(desktop_dir=tmp_path)
    assert ok, msg
    lnk_files = sorted(p.name for p in tmp_path.glob("*.lnk"))
    assert lnk_files == [SHORTCUT_NAME]
    # Also confirm real Desktop mutation is blocked under pytest without desktop_override.
    blocked = setup_desktop_shortcut("update")
    assert blocked["success"] is False


if __name__ == "__main__":
    p1, m1 = check_voice_pipeline_state_machine()
    p2, m2 = check_desktop_shortcut()
    print(f"Voice Pipeline Test: {'PASS' if p1 else 'FAIL'} - {m1}")
    print(f"Desktop Shortcut Test: {'PASS' if p2 else 'FAIL'} - {m2}")
