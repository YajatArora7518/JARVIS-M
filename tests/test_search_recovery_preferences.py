import io
import json
import time
from unittest.mock import patch


def test_google_chrome_only_fails_closed():
    from actions.web_search import web_search_structured
    from actions.search_preferences import _default_config
    config = _default_config()
    config["global"]["chrome_google_only"] = True
    with patch("actions.search_preferences.get_search_preferences", return_value=config), \
         patch("actions.browser_search.search_in_browser", return_value=[]) as browser, \
         patch("actions.web_search.search_duckduckgo") as other:
        result = web_search_structured("synthetic test query", force_refresh=True)
    browser.assert_called_once_with("synthetic test query", 5, browser="chrome", engine="google", report_verification=True)
    other.assert_not_called()
    assert result["success"] is False and result["fallback_used"] is False
    assert result["status"] == "CHROME_GOOGLE_NO_RESULTS"


def test_google_verification_is_reported_and_never_falls_back():
    from actions.browser_search import GoogleVerificationRequired
    from actions.search_preferences import _default_config
    from actions.web_search import format_search_results_with_sources, web_search_structured

    config = _default_config()
    config["global"]["chrome_google_only"] = True
    with (
        patch("actions.search_preferences.get_search_preferences", return_value=config),
        patch("actions.browser_search.search_in_browser", side_effect=GoogleVerificationRequired),
        patch("actions.web_search.search_duckduckgo") as fallback,
    ):
        result = web_search_structured("synthetic verification check", force_refresh=True)
    fallback.assert_not_called()
    assert result["status"] == "GOOGLE_VERIFICATION_REQUIRED"
    assert "authorize other providers" in format_search_results_with_sources("query", result)


def test_google_opaque_result_uses_the_destination_and_closes_its_tab():
    from actions.browser_search import _follow_google_result

    cdp_url = "http://127.0.0.1:9222"
    google_link = "https://www.google.com/goto?token=fixture"
    destination = "https://docs.python.org/3/library/pathlib.html"
    replies = [
        io.StringIO(json.dumps({"id": "temporary-tab"})),
        io.StringIO(json.dumps([
            {"id": "user-tab", "url": "https://example.invalid/"},
            {"id": "temporary-tab", "url": destination},
        ])),
        io.StringIO("OK"),
    ]
    with patch("urllib.request.urlopen", side_effect=replies) as open_url:
        assert _follow_google_result(cdp_url, google_link, time.monotonic() + 5) == destination
    assert open_url.call_args_list[0].args[0].get_method() == "PUT"
    assert open_url.call_args_list[-1].args[0] == cdp_url + "/json/close/temporary-tab"


def test_plain_chrome_lookup_returns_verified_links_without_model_synthesis():
    from actions.search_preferences import _default_config
    from actions.web_search import web_search_tool

    config = _default_config()
    config["global"]["chrome_google_only"] = True
    url = "https://docs.python.org/3/library/pathlib.html"
    found = {"success": True, "provider": "Browser Google", "results": [
        {"title": "pathlib", "url": url, "source": "docs.python.org"},
    ]}
    with patch("actions.search_preferences.get_search_preferences", return_value=config), patch(
        "actions.web_search.web_search_structured", return_value=found
    ), patch("actions.web_research.answer_from_pages") as answer:
        result = web_search_tool({"query": "Python pathlib official documentation"})

    answer.assert_not_called()
    assert result["verified"] and url in result["message"]


def test_cached_fallback_cannot_cross_profile_or_fallback_preference(monkeypatch, tmp_path):
    from uuid import uuid4
    from actions.search_preferences import _default_config
    from actions.web_search import _search_cache, web_search_structured

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_ID", str(uuid4()))
    config = _default_config()
    result = [{"title": "Python bookshelf", "url": "https://docs.python.org/3/", "snippet": "Python bookshelf"}]
    _search_cache._cache.clear()
    with patch("actions.search_preferences.get_search_preferences", return_value=config), patch(
        "actions.web_search._PROVIDER_STATUS", {}
    ), patch("actions.web_search.search_duckduckgo", return_value=result) as duck:
        assert web_search_structured("Python bookshelf")["success"]
        assert web_search_structured("Python bookshelf")["cached"]
        config["global"]["fallback"] = False
        assert not web_search_structured("Python bookshelf")["success"]
        config["global"]["fallback"] = True
        monkeypatch.setenv("JARVIS_PROFILE_ID", str(uuid4()))
        assert not web_search_structured("Python bookshelf")["cached"]

    assert duck.call_count == 2


def test_supervisor_idle_worker_stops_before_a_recovery_pass():
    from core.runtime_supervisor import get_runtime_supervisor
    supervisor = get_runtime_supervisor()
    supervisor.stop_background_monitor()
    with patch.object(supervisor, "trigger_self_healing_pass") as probe:
        supervisor.start_background_monitor(interval_sec=60)
        worker = supervisor._monitor_thread
        supervisor.stop_background_monitor()
        assert not worker.is_alive()
        probe.assert_not_called()
