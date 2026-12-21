"""P0-4 tests: pre-unmute STT/mic readiness, hash-verified public model cache, RMS+VAD turn-taking."""
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


def test_p0_4_empty_cache_and_sha256_verification(tmp_path):
    from core.local_stt import ensure_verified_stt_model

    empty_dir = tmp_path / "empty_cache"
    empty_dir.mkdir()
    missing = ensure_verified_stt_model("small", cache_dir=empty_dir, allow_download=False)
    assert missing["ready"] is False
    assert missing["status"] == "MODEL_MISSING"
    assert "missing" in missing["message"].lower()

    model_dir = tmp_path / "cached_small"
    model_dir.mkdir()
    (model_dir / "model.bin").write_bytes(b"weights-payload")
    (model_dir / "config.json").write_text('{"model_type": "whisper"}', encoding="utf-8")
    (model_dir / "tokenizer.json").write_text("{}", encoding="utf-8")

    expected = hashlib.sha256(b"weights-payload").hexdigest()
    ok = ensure_verified_stt_model(
        "small",
        cache_dir=model_dir,
        expected_hashes={"model.bin": expected},
        allow_download=False,
    )
    assert ok["ready"] is True
    assert ok["status"] == "READY"
    assert ok["hashes"]["model.bin"] == expected

    bad = ensure_verified_stt_model(
        "small",
        cache_dir=model_dir,
        expected_hashes={"model.bin": "0" * 64},
        allow_download=False,
    )
    assert bad["ready"] is False
    assert bad["status"] == "MODEL_HASH_MISMATCH"


def test_p0_4_readiness_states_and_ui_toggle_blocks_fake_unmute(tmp_path, monkeypatch):
    from core import local_stt
    import workspace_ui as wui

    monkeypatch.setattr(local_stt, "peek_local_stt", lambda: None)
    monkeypatch.setattr(local_stt, "_STT_LOADING", True)
    loading = local_stt.check_local_speech_readiness()
    assert loading["ready"] is False and loading["status"] == "MODEL_LOADING"
    assert "loading" in loading["message"].lower()

    monkeypatch.setattr(local_stt, "_STT_LOADING", False)
    empty = tmp_path / "no_model"
    empty.mkdir()
    missing = local_stt.check_local_speech_readiness(cache_dir=empty, probe_mic=False)
    assert missing["ready"] is False and missing["status"] == "MODEL_MISSING"
    assert "speech model missing" in missing["message"].lower()

    # Model ready, microphone unavailable -> blocks unmute cleanly
    monkeypatch.setattr(local_stt, "peek_local_stt", lambda: SimpleNamespace(_is_ready=True, model_size="small"))
    monkeypatch.setattr(local_stt, "_probe_microphone_available", lambda: (False, "No input device"))
    no_mic = local_stt.check_local_speech_readiness(probe_mic=True)
    assert no_mic["ready"] is False and no_mic["status"] == "MICROPHONE_UNAVAILABLE"
    assert "microphone unavailable" in no_mic["message"].lower()

    notices = []
    logs = []
    fake_ws = SimpleNamespace(
        muted=True,
        _preference_save_error=None,
        _voice_readiness_error=None,
        _push_notification=lambda t, m: notices.append((t, m)),
        write_log=lambda m: logs.append(m),
    )
    monkeypatch.setattr(wui, "profile_root", lambda: tmp_path)
    with patch("core.local_stt.check_local_speech_readiness", return_value=no_mic):
        wui.WorkspaceWindow._toggle_mic_mute(fake_ws)
    assert fake_ws.muted is True
    assert fake_ws._voice_readiness_error == "MICROPHONE_UNAVAILABLE"
    assert any("microphone unavailable" in m.lower() for _, m in notices)


def test_p0_4_turn_taking_rms_plus_vad_rejects_non_speech_noise():
    from core.turn_taking import Turn, is_speech_frame

    assert is_speech_frame(1500, vad_speech=False) is False
    assert is_speech_frame(1500, vad_speech=True) is True
    assert is_speech_frame(400, vad_speech=True) is False

    engine = MagicMock()
    turn = Turn()
    # Loud non-speech burst (e.g., desk thud) with vad_speech=False must NOT duck or interrupt TTS!
    for _ in range(10):
        confirmed = turn.sample(1500, 0.064, True, engine, vad_speech=False)
        assert confirmed is False
    engine.barge_in_stop.assert_not_called()
    assert engine.ducked is False

    # Genuine speech (rms>500 and vad_speech=True) triggers after >=0.19s echo guard
    assert turn.sample(1000, 0.064, True, engine, vad_speech=True) is False
    engine.barge_in_stop.assert_not_called()
    for _ in range(4):
        turn.sample(1000, 0.064, True, engine, vad_speech=True)
    engine.barge_in_stop.assert_called_once()


def test_p0_4_readonly_real_userprofile_hf_cache_fallback(tmp_path, monkeypatch):
    from core import local_stt

    fake_smoke = tmp_path / "smoke_home"
    fake_real = tmp_path / "real_home"
    snap = fake_real / ".cache" / "huggingface" / "hub" / "models--Systran--faster-whisper-small" / "snapshots" / "abc123"
    snap.mkdir(parents=True)
    (snap / "model.bin").write_bytes(b"weights-data")
    (snap / "config.json").write_text("{}", encoding="utf-8")
    (snap / "tokenizer.json").write_text("{}", encoding="utf-8")

    monkeypatch.setenv("USERPROFILE", str(fake_smoke))
    monkeypatch.setenv("HOME", str(fake_smoke))
    monkeypatch.delenv("JARVIS_STT_MODEL_DIR", raising=False)
    monkeypatch.delenv("JARVIS_REAL_USERPROFILE", raising=False)
    monkeypatch.delenv("JARVIS_REAL_HOME", raising=False)
    with patch("faster_whisper.utils.download_model", return_value=None):
        miss = local_stt.ensure_verified_stt_model("small", allow_download=False)
        assert miss["ready"] is False and miss["status"] == "MODEL_MISSING"

        monkeypatch.setenv("JARVIS_REAL_USERPROFILE", str(fake_real))
        hit = local_stt.ensure_verified_stt_model("small", allow_download=False)
        assert hit["ready"] is True and hit["status"] == "READY"
        assert hit["model_dir"] == str(snap)

        dummy_engine = local_stt.LocalSTTEngine.__new__(local_stt.LocalSTTEngine)
        dummy_engine.model_size = "small"
        ref, is_local = dummy_engine._resolved_model_arg()
        assert ref == str(snap) and is_local is True


def test_p0_4_smoke_forbids_other_real_profile_reads_except_whisper_model(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path
    from uuid import uuid4

    from core.local_stt import _resolve_readonly_real_hf_model

    fake_real = tmp_path / "real_user"
    model_snap = fake_real / ".cache" / "huggingface" / "hub" / "models--Systran--faster-whisper-small" / "snapshots" / "rev1"
    model_snap.mkdir(parents=True)
    mbin = model_snap / "model.bin"
    mbin.write_bytes(b"ok-weights")

    # Reject non-Systran repo names or traversal
    assert _resolve_readonly_real_hf_model("small", "OtherOrg/secret-model") is None
    assert _resolve_readonly_real_hf_model("small", "Systran/faster-whisper-../../etc") is None

    other_cache = fake_real / ".cache" / "other" / "tok.txt"
    other_cache.parent.mkdir(parents=True)
    other_cache.write_text("secret-cache", encoding="utf-8")

    doc_file = fake_real / "Documents" / "private.txt"
    doc_file.parent.mkdir(parents=True)
    doc_file.write_text("secret-doc", encoding="utf-8")

    jarvis_prof = fake_real / "AppData" / "Local" / "JARVIS" / "profiles" / "default" / "chats.json"
    jarvis_prof.parent.mkdir(parents=True)
    jarvis_prof.write_text("{}", encoding="utf-8")

    env_file = fake_real / ".env"
    env_file.write_text("KEY=123", encoding="utf-8")

    uid = str(uuid4())
    smoke_root = tmp_path / f"jarvis-smoke-{uid}"
    prof = smoke_root / "JARVIS" / "profiles" / uid
    prof.mkdir(parents=True)
    repo_root = Path(__file__).resolve().parent.parent

    script = (
        "from pathlib import Path\n"
        "from core import smoke_isolation as iso\n"
        "iso.boot()\n"
        f"assert open({str(mbin)!r}, 'rb').read() == b'ok-weights'\n"
        f"for p in ({str(other_cache)!r}, {str(doc_file)!r}, {str(jarvis_prof)!r}, {str(env_file)!r}):\n"
        "    try:\n"
        "        open(p, 'r').read()\n"
        "        raise SystemExit(f'READ_LEAK_ALLOWED:{p}')\n"
        "    except PermissionError:\n"
        "        pass\n"
        "print('STRICT_REAL_PROFILE_BOUNDARY_OK')\n"
    )
    env = dict(os.environ)
    for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "JARVIS_SMOKE_ROOT"):
        env[k] = str(smoke_root)
    env.update({
        "JARVIS_REAL_USERPROFILE": str(fake_real),
        "JARVIS_REAL_HOME": str(fake_real),
        "JARVIS_SMOKE_ID": uid,
        "JARVIS_PROFILE_ID": uid,
        "JARVIS_PROFILE_DIR": str(prof),
        "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
    })
    proc = subprocess.run(
        [sys.executable, "-B", "-c", script, "--rc-smoke"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "STRICT_REAL_PROFILE_BOUNDARY_OK" in proc.stdout
