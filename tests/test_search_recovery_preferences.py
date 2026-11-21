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
    browser.assert_called_once_with("synthetic test query", 5, browser="chrome", engine="google")
    other.assert_not_called()
    assert result["success"] is False and result["fallback_used"] is False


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
