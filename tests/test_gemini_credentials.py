"""Isolated regression tests for secure Gemini credential swapping, redaction, and HTTP 429 diagnosis."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


class _FakeAPIError(Exception):
    def __init__(self, message="", *, code=None, status=None, details=None, headers=None, json_body=None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status
        self.details = details
        if headers is not None or json_body is not None:
            self.response = SimpleNamespace(
                status_code=code,
                headers=headers or {},
                json=(lambda: json_body) if json_body is not None else (lambda: (_ for _ in ()).throw(ValueError("no json"))),
            )
        else:
            self.response = None


def test_classify_project_quota_exhaustion_is_non_retryable():
    from core.gemini_credentials import classify_rate_limit
    from core.ai_multitier_engine import provider_failure_detail

    exc = _FakeAPIError(
        "You exceeded your current quota, please check your plan and billing details.",
        code=429,
        status="RESOURCE_EXHAUSTED",
        details={
            "error": {
                "code": 429,
                "status": "RESOURCE_EXHAUSTED",
                "message": "You exceeded your current quota, please check your plan and billing details.",
            }
        },
    )
    info = classify_rate_limit(exc)
    assert info.is_429 is True
    assert info.kind == "quota_exhausted"
    assert info.retryable is False
    assert provider_failure_detail(exc) == ("QUOTA", "QUOTA_EXHAUSTED_429")


def test_classify_temporary_rate_limit_with_retry_after():
    from core.gemini_credentials import classify_rate_limit
    from core.ai_multitier_engine import provider_failure_detail

    exc = _FakeAPIError(
        "Too many requests per minute.",
        code=429,
        status="RESOURCE_EXHAUSTED",
        headers={"Retry-After": "2"},
    )
    info = classify_rate_limit(exc)
    assert info.is_429 is True
    assert info.kind == "temporary_rate_limit"
    assert info.retry_after_seconds == pytest.approx(2.0)
    assert info.retryable is True
    assert provider_failure_detail(exc) == ("QUOTA", "RATE_LIMITED_429")


def test_classify_temporary_rate_limit_with_retry_info_detail():
    from core.gemini_credentials import classify_rate_limit

    exc = _FakeAPIError(
        "Rate limit exceeded, please try again.",
        code=429,
        status="RESOURCE_EXHAUSTED",
        details={
            "error": {
                "details": [
                    {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "3.5s"}
                ]
            }
        },
    )
    info = classify_rate_limit(exc)
    assert info.kind == "temporary_rate_limit"
    assert info.retry_after_seconds == pytest.approx(3.5)
    assert info.retryable is True


def test_classify_large_retry_after_is_not_auto_retried():
    from core.gemini_credentials import classify_rate_limit

    exc = _FakeAPIError(
        "Rate limit exceeded.",
        code=429,
        status="RESOURCE_EXHAUSTED",
        headers={"Retry-After": "60"},
    )
    info = classify_rate_limit(exc)
    assert info.kind == "temporary_rate_limit"
    assert info.retryable is False


def test_classify_non_429():
    from core.gemini_credentials import classify_rate_limit

    exc = _FakeAPIError("Not found", code=404, status="NOT_FOUND")
    info = classify_rate_limit(exc)
    assert info.is_429 is False
    assert info.kind == "none"


def test_bounded_retry_fails_fast_on_quota_exhaustion():
    from core.gemini_credentials import run_with_bounded_retry

    calls = 0

    def _boom():
        nonlocal calls
        calls += 1
        raise _FakeAPIError(
            "You exceeded your current quota, please check your plan and billing details.",
            code=429,
            status="RESOURCE_EXHAUSTED",
        )

    sleeps = []
    with pytest.raises(_FakeAPIError):
        run_with_bounded_retry(_boom, max_retries=3, sleep_fn=sleeps.append)
    assert calls == 1
    assert sleeps == []


def test_bounded_retry_succeeds_after_temporary_429():
    from core.gemini_credentials import run_with_bounded_retry

    calls = 0

    def _flaky():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise _FakeAPIError(
                "Too many requests per minute.",
                code=429,
                status="RESOURCE_EXHAUSTED",
                headers={"Retry-After": "1"},
            )
        return "OK"

    sleeps = []
    out = run_with_bounded_retry(_flaky, max_retries=2, max_delay=2.0, sleep_fn=sleeps.append)
    assert out == "OK"
    assert calls == 2
    assert len(sleeps) == 1
    assert 0.25 <= sleeps[0] <= 2.0


def test_bounded_retry_respects_max_retries():
    from core.gemini_credentials import run_with_bounded_retry

    calls = 0

    def _always_temp():
        nonlocal calls
        calls += 1
        raise _FakeAPIError("Rate limit exceeded per minute.", code=429, status="RESOURCE_EXHAUSTED")

    sleeps = []
    with pytest.raises(_FakeAPIError):
        run_with_bounded_retry(_always_temp, max_retries=2, sleep_fn=sleeps.append)
    assert calls == 3
    assert len(sleeps) == 2


def test_bounded_retry_respects_cancellation():
    from core.gemini_credentials import run_with_bounded_retry

    calls = 0

    def _should_not_run():
        nonlocal calls
        calls += 1
        return "OK"

    with pytest.raises(RuntimeError, match="EXECUTION_CANCELLED"):
        run_with_bounded_retry(_should_not_run, is_cancelled=lambda: True)
    assert calls == 0


def test_redact_key_text_strips_secrets():
    from core.gemini_credentials import redact_key_text
    from core.runtime_supervisor import redact_secrets

    fake_key = "AQ.FakeTestKey_1234567890abcdefghij.XYZ"
    fake_gkey = "AIzaSyFakeTestKey1234567890abcdefghijklmno"
    raw = f"err key={fake_key} and https://example.invalid/?key={fake_gkey}&x=1"
    out = redact_key_text(raw, fake_key)
    assert fake_key not in out
    assert fake_gkey not in out
    assert "FakeTest" not in redact_secrets(raw)


def test_replace_key_rejects_bad_format_without_touching_keyring():
    from core.gemini_credentials import replace_gemini_api_key

    with patch("keyring.set_password") as set_pw:
        for bad in ("", "   ", "short", "your_gemini_key_here_123456", "has space inside 1234567890"):
            res = replace_gemini_api_key(bad)
            assert res["saved"] is False
            assert res["preserved_previous"] is True
        set_pw.assert_not_called()


def test_replace_key_preserves_previous_when_validation_fails():
    from core.gemini_credentials import replace_gemini_api_key

    candidate = "SYNTHETIC_KEY_FOR_UNIT_TEST_ONLY_123456789"
    with patch("keyring.set_password") as set_pw:
        res = replace_gemini_api_key(
            candidate,
            validator=lambda k, model=None: {"ok": False, "category": "CREDENTIAL", "message": "Invalid key."},
        )
    assert res["saved"] is False
    assert res["preserved_previous"] is True
    assert candidate not in res["message"]
    set_pw.assert_not_called()


def test_replace_key_saves_only_after_validation_and_reloads():
    from core.gemini_credentials import replace_gemini_api_key

    candidate = "SYNTHETIC_VALID_KEY_UNIT_TEST_9876543210"
    with (
        patch("keyring.set_password") as set_pw,
        patch("keyring.get_password", return_value=candidate),
        patch("core.gemini_credentials._reload_runtime_clients") as reload_fn,
    ):
        res = replace_gemini_api_key(
            candidate,
            validator=lambda k, model=None: {"ok": True, "category": "OK", "message": "Validated."},
        )
    assert res["saved"] is True
    assert res["preserved_previous"] is False
    assert candidate not in res["message"]
    set_pw.assert_called_once()
    assert set_pw.call_args[0][1] == "GEMINI_API_KEY"
    assert set_pw.call_args[0][2] == candidate
    reload_fn.assert_called_once()


def test_replace_key_handles_keyring_write_failure():
    from core.gemini_credentials import replace_gemini_api_key

    candidate = "SYNTHETIC_VALID_KEY_UNIT_TEST_9876543210"
    with patch("keyring.set_password", side_effect=RuntimeError("vault locked")):
        res = replace_gemini_api_key(
            candidate,
            validator=lambda k, model=None: {"ok": True, "category": "OK", "message": "Validated."},
        )
    assert res["saved"] is False
    assert res["preserved_previous"] is True
    assert res["category"] == "KEYRING_WRITE_FAILED"
    assert candidate not in res["message"]


def test_credential_source_status_never_leaks_secret_values():
    from core.gemini_credentials import credential_source_status

    fake_vault = "SYNTHETIC_VAULT_SECRET_NEVER_LEAK_1111"
    fake_env = "SYNTHETIC_ENV_SECRET_NEVER_LEAK_222222"
    with (
        patch("keyring.get_password", return_value=fake_vault),
        patch("keyring.get_keyring", return_value=MagicMock()),
        patch.dict("os.environ", {"GEMINI_API_KEY": fake_env}, clear=False),
    ):
        st = credential_source_status()
    flat = str(st)
    assert fake_vault not in flat
    assert fake_env not in flat
    assert st["keyring_present"] is True
    assert st["env_differs_from_keyring"] is True
    assert st["active_source"] == "keyring"


def test_tts_and_ai_engine_credential_reset():
    from core import ai_multitier_engine as ame
    from core.tts_engine import UniversalTTSEngine

    tts = UniversalTTSEngine.__new__(UniversalTTSEngine)
    fake_client = MagicMock()
    tts._cached_genai_client = fake_client
    tts._cached_genai_key = "old-key"
    tts._cached_genai_cls = object
    tts._cloud_retry_after = 9999.0
    tts._tts_retry_after = 9999.0
    tts._cloud_failures = 4
    tts._voice_rate_limited = True
    tts._model_cooldowns = {"m1": 9999.0}
    tts.reset_credentials()
    assert tts._cached_genai_client is None
    assert tts._cached_genai_key is None
    assert tts._cloud_retry_after == 0.0
    assert tts._tts_retry_after == 0.0
    assert tts._cloud_failures == 0
    assert tts._voice_rate_limited is False
    assert tts._model_cooldowns == {}
    fake_client.close.assert_called_once()

    ame._EXHAUSTED_GEMINI_MODELS["gemini-3.5-flash-lite"] = 9999999999.0
    eng = ame.MultiTierAIEngine.__new__(ame.MultiTierAIEngine)
    eng._load_config = MagicMock()
    eng._router_retry_after = 1234.0
    eng.reload_credentials()
    eng._load_config.assert_called_once()
    assert ame._EXHAUSTED_GEMINI_MODELS == {}
    assert eng._router_retry_after == 0.0


def test_jarvis_config_never_bypasses_get_api_key_into_plaintext_file():
    from jarvis_api.config import JarvisConfig

    with (
        patch("config.get_api_key", return_value="") as mock_get,
        patch.object(
            JarvisConfig,
            "_load_disk_config",
            return_value={
                "gemini_api_key": "PLAINTEXT_MUST_NOT_LEAK_1234567890",
                "openrouter_api_key": "PLAINTEXT_OR_MUST_NOT_LEAK_1234567890",
            },
        ),
    ):
        cfg = JarvisConfig()
    assert cfg.gemini_api_key == ""
    assert cfg.openrouter_api_key == ""
    assert mock_get.call_count == 2

