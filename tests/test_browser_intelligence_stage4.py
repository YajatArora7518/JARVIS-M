import pytest


def test_status_is_read_only_and_reports_cdp(monkeypatch):
    from actions import browser_intelligence
    monkeypatch.setattr(browser_intelligence, "is_cdp_active", lambda: False)
    result = browser_intelligence.browser_intelligence({"action": "status"})
    assert result["success"] is True
    assert result["cdp_active"] is False


def test_no_cdp_never_starts_browser(monkeypatch):
    from actions import browser_intelligence
    monkeypatch.setattr(browser_intelligence, "is_cdp_active", lambda: False)
    monkeypatch.setattr(browser_intelligence.browser_automation_engine, "run",
                        lambda *args, **kwargs: pytest.fail("CDP action must not run"))
    result = browser_intelligence.browser_intelligence({"action": "read_page"})
    assert result["status"] == "CDP_UNAVAILABLE"


@pytest.mark.parametrize("url", [
    "javascript:alert(1)",
    "file:///C:/secret.txt",
    "http://127.0.0.1:8080/",
    "https://localhost/",
])
def test_navigation_rejects_unsafe_urls(url):
    from actions.browser_intelligence import _validate_navigation_url
    with pytest.raises(ValueError):
        _validate_navigation_url(url)


def test_browser_control_preserves_existing_public_entrypoint(monkeypatch):
    from actions import browser_control
    from actions import browser_intelligence
    monkeypatch.setattr(browser_intelligence, "browser_intelligence",
                        lambda params: {"success": True, "action": params["action"]})
    result = browser_control.browser_control({"action": "status"})
    assert result == {"success": True, "action": "status"}


def test_browser_table_extraction_reuses_bounded_extractor():
    from bs4 import BeautifulSoup
    from actions.browser_intelligence import _extract_html_tables
    from actions.fetch_webpage import _extract_html_tables as fetch_tables
    html = "<table><tr><th>Rank</th><th>Team</th><th>Points</th></tr><tr><td>1</td><td>TSG</td><td>42</td></tr></table>"
    assert _extract_html_tables is fetch_tables
    tables = _extract_html_tables(BeautifulSoup(html, "html.parser"))
    assert tables[0]["kind"] == "standings"
    assert tables[0]["rows"][1] == ["1", "TSG", "42"]


def test_find_text_accepts_document_title(monkeypatch):
    import asyncio
    from actions.browser_intelligence import _execute

    class Page:
        url = "https://example.com/"

        async def title(self):
            return "Example Domain"

        def get_by_text(self, text, exact=False):
            class Locator:
                async def count(self):
                    return 0
            return Locator()

    async def get_existing_page(index):
        return Page()

    monkeypatch.setattr("actions.browser_intelligence.browser_automation_engine.get_existing_page",
                        get_existing_page)
    result = asyncio.run(_execute("find_text", {"tab_index": 0, "text": "Example Domain"}))
    assert result["success"] is True
