"""Offline smoke invoked only from an isolated runner."""
def test_offline_smoke(tmp_path, monkeypatch):
    import os
    from tools.smoke_test_runner import run_smoke_test
    with monkeypatch.context() as env:
        for key in ("USERPROFILE", "LOCALAPPDATA", "APPDATA", "JARVIS_PROFILE_DIR"):
            env.setenv(key, str(tmp_path))
        env.setenv("JARVIS_DISABLE_AUTOSPEAK", "1")
        env.delenv("JARVIS_CLOUD_AI", raising=False)
        result = run_smoke_test()
        assert result["automated_pass"], result
