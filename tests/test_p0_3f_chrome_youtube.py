"""P0-3.f tests: YouTube query cleanup & channel search, Chrome search stripping, outcome labels, 10x fixture run."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def test_p0_3f_youtube_no_hindi_hinglish_suffix_and_channel_parse():
    from actions.youtube_browser import parse_youtube_request, preferred_query

    assert preferred_query("Veritasium black holes") == "Veritasium black holes"
    assert "Hindi Hinglish" not in preferred_query("python async tutorial")

    ch = parse_youtube_request("Open Veritasium channel on YouTube in Chrome")
    assert ch is not None
    assert ch["action"] == "open_channel"
    assert ch["query"] == "Veritasium"

    vid = parse_youtube_request("Play Python async tutorial on YouTube in Chrome")
    assert vid is not None
    assert vid["action"] == "play"
    assert "chrome" not in vid["query"].lower()
    assert "python async tutorial" in vid["query"].lower()


def test_p0_3f_web_search_strips_google_in_chrome_for_and_distinguishes_outcomes():
    from core.intent_router import classify_intent
    from actions import web_search as ws

    routed = classify_intent("search google in chrome for python documentation")
    assert routed["intent"] == "WEB_SEARCH"
    assert routed["query"].lower() == "python documentation"

    # Outcome label: Google blocked
    with patch("actions.web_search._web_search_structured_impl", return_value={"success": False, "results": [], "status": "GOOGLE_BLOCKED", "error": "GOOGLE_BLOCKED"}):
        blocked = ws.web_search_tool({"query": "search google in chrome for python documentation", "browser": "chrome", "search_engine": "google", "action": "list_results"})
    assert blocked["success"] is False
    assert blocked["status"] == "GOOGLE_BLOCKED"
    assert blocked["outcome_label"] == "Google blocked"

    # Outcome label: Links extracted (verifies cleaned evidence_query across 10 runs!)
    fake_results = {"success": True, "results": [{"title": "Python Docs", "url": "https://docs.python.org/3/", "source": "docs.python.org", "snippet": "docs"}], "provider": "Browser Google"}
    for _ in range(10):
        with patch("actions.web_search._web_search_structured_impl", return_value=dict(fake_results)):
            ok = ws.web_search_tool({"query": "search google in chrome for python documentation", "browser": "chrome", "search_engine": "google", "action": "list_results"})
        assert ok["success"] is True and ok["verified"] is True
        assert ok["outcome_label"] == "Links extracted"
        assert "google in chrome" not in ok["data"]["query"].lower()


def test_p0_3f_youtube_channel_search_sp_filter_and_disambiguation():
    from actions import youtube_browser as yb

    captured_urls = []
    page = MagicMock()
    page.bring_to_front = AsyncMock()

    async def fake_goto(url, **_kw):
        captured_urls.append(url)

    page.goto = fake_goto

    def _make_card(title, href):
        card = MagicMock()
        link = MagicMock()
        link.get_attribute = AsyncMock(return_value=href)
        tloc = MagicMock()
        tloc.count = AsyncMock(return_value=1)
        tloc.inner_text = AsyncMock(return_value=title)
        card.locator.side_effect = lambda sel: SimpleObj(link if "main-link" in sel else tloc)
        return card

    class SimpleObj:
        def __init__(self, first):
            self.first = first

    cards = MagicMock()
    cards.first = MagicMock()
    cards.first.wait_for = AsyncMock()
    items = [_make_card("Veritasium", "/@veritasium"), _make_card("Veritasium Espanol", "/@veritasiumes")]
    cards.count = AsyncMock(return_value=len(items))
    cards.nth.side_effect = lambda idx: items[idx]
    page.locator.return_value = cards

    with patch("actions.browser_automation.browser_automation_engine.get_or_open_page", new=AsyncMock(return_value=page)):
        res = asyncio.run(yb._execute({"action": "open_channel", "query": "Veritasium"}))
    assert any("sp=EgIQAg%3D%3D" in u for u in captured_urls)
    assert res["success"] is True and res["verified"] is True
    assert res["status"] == "CHANNEL_OPENED"
    assert res["selected_url"] == "https://www.youtube.com/@veritasium"

    # Ambiguous query without exact match returns top-3 disambiguation
    items_amb = [_make_card("Python One", "/@py1"), _make_card("Python Two", "/@py2"), _make_card("Python Three", "/@py3"), _make_card("Python Four", "/@py4")]
    cards.count = AsyncMock(return_value=len(items_amb))
    cards.nth.side_effect = lambda idx: items_amb[idx]
    with patch("actions.browser_automation.browser_automation_engine.get_or_open_page", new=AsyncMock(return_value=page)):
        res_amb = asyncio.run(yb._execute({"action": "open_channel", "query": "Python"}))
    assert res_amb["success"] is False and res_amb["requires_clarification"] is True
    assert res_amb["status"] == "CHANNEL_DISAMBIGUATION"
    assert len(res_amb["channels"]) == 3


def test_p0_3f_chrome_blank_profile_in_test_mode_and_first_time_confirmation(tmp_path, monkeypatch):
    from actions import browser_automation as ba
    from core import smoke_isolation

    monkeypatch.setattr(ba, "is_cdp_active", lambda port=9222: False)
    monkeypatch.setattr(ba, "get_chrome_executable", lambda: r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    monkeypatch.setattr(ba, "_iter_frames", lambda: [])
    monkeypatch.setattr("core.user_storage.profile_root", lambda *_a, **_kw: tmp_path)

    # First-time normal mode requires confirmation
    normal = ba.ensure_cdp_chrome("https://example.com", require_first_time_confirmation=True)
    assert normal["success"] is False and normal["status"] == "CONFIRMATION_REQUIRED"

    # Test / smoke mode uses blank --user-data-dir under smoke root
    monkeypatch.setattr(smoke_isolation, "active", lambda: True)
    monkeypatch.setattr(smoke_isolation, "_root", tmp_path / "smoke")
    data_dir = ba._active_jarvis_cdp_dir()
    assert "chrome-cdp-blank" in data_dir and str(tmp_path) in data_dir
