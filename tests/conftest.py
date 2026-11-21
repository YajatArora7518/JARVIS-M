"""Unit tests never recover a mocked HTTP failure by opening the user's browser."""
from unittest.mock import patch
import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem):
    """CLI-compatible smoke tests return (passed, detail); enforce that result."""
    import inspect
    signature=inspect.signature(pyfuncitem.obj)
    annotation=signature.return_annotation
    if annotation != tuple[bool, str]:
        return None
    values={name:pyfuncitem.funcargs[name] for name in pyfuncitem._fixtureinfo.argnames}
    result=pyfuncitem.obj(**values)
    assert isinstance(result,tuple) and len(result)==2, 'Malformed smoke-test outcome'
    assert result[0] is True, result[1]
    return True


@pytest.fixture(autouse=True)
def isolate_ollama_health_cache():
    from core.ollama_provider import invalidate_ollama_cache
    invalidate_ollama_cache()
    yield
    invalidate_ollama_cache()


@pytest.fixture(autouse=True)
def restore_confirmation_callback():
    # UI smoke tests attach callbacks to a process-global security manager.
    from core.security import default_security_manager
    previous = default_security_manager.confirmation_callback
    yield
    default_security_manager.confirmation_callback = previous


@pytest.fixture(autouse=True)
def isolate_browser_search():
    with patch('actions.browser_search.search_in_browser', return_value=[]):
        yield


@pytest.fixture
def commit_lineage():
    import os
    import subprocess
    captured = os.environ.get("PHASE1_GIT_LINEAGE")
    if captured is None:
        captured = subprocess.check_output(["git", "log", "--format=%H"], text=True)
    return {sha[:7] for sha in captured.splitlines()}


@pytest.fixture
def college_account(monkeypatch, tmp_path):
    import json
    from core.user_storage import academic_root
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    account = "student@example.invalid"
    settings = academic_root() / "config"
    settings.mkdir(parents=True)
    (settings / "college_intelligence.user.json").write_text(json.dumps({"email": account}))
    chrome = tmp_path / "Google" / "Chrome" / "User Data"
    (chrome / "Profile 5").mkdir(parents=True)
    info = {"Profile 5": {"name": "Student", "user_name": account}}
    (chrome / "Local State").write_text(json.dumps({"profile": {"info_cache": info}}))
    return account


@pytest.fixture
def isolated_portal_launch(monkeypatch):
    from unittest.mock import Mock
    from actions import browser_automation, chrome_profile
    import subprocess
    monkeypatch.setattr(chrome_profile, "get_chrome_executable", lambda: "fixture-chrome.exe")
    monkeypatch.setattr(browser_automation, "is_cdp_active", Mock(side_effect=[False, True]))
    with patch.object(subprocess, "Popen") as launch:
        yield launch
        launch.assert_called_once()
        argv = launch.call_args.args[0]
        assert "--remote-debugging-address=127.0.0.1" in argv
        assert any(arg.startswith("--user-data-dir=") and "chrome_erp_automation" in arg for arg in argv)


@pytest.fixture(autouse=True)
def legacy_contact_examples(request, monkeypatch):
    if "whatsapp" in request.node.nodeid.lower() or "web_automation" in request.node.nodeid:
        from actions import whatsapp_automation
        names = ["Rahul Sharma", "Rahul Mehta", "Rahul Kumar", "Priya Patel", "Krish", "Stark Industries"]
        monkeypatch.setattr(whatsapp_automation, "KNOWN_CONTACTS", [{"name": name, "phone": ""} for name in names])
