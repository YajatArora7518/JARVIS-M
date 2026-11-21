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
