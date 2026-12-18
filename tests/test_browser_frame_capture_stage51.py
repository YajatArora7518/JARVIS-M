import asyncio
from unittest.mock import AsyncMock, patch


def test_capture_frame_is_exposed_through_browser_facade():
    from actions.browser_intelligence import browser_intelligence

    page = AsyncMock()
    locator = AsyncMock()
    locator.count = AsyncMock(return_value=1)
    video = AsyncMock()
    locator.first = video
    page.locator = lambda selector: locator
    video.evaluate = AsyncMock(side_effect=[
        None,
        {"currentTime": 840.0, "duration": 15000.0},
    ])
    video.screenshot = AsyncMock()
    page.title = AsyncMock(return_value="FFWS")
    page.url = "https://www.youtube.com/watch?v=MR0gAVJpbeA&t=840s"
    page.wait_for_timeout = AsyncMock()

    with patch("actions.browser_intelligence.is_cdp_active", return_value=True), \
         patch("actions.browser_intelligence.browser_automation_engine.get_existing_page", AsyncMock(return_value=page)), \
         patch("actions.browser_intelligence.browser_automation_engine.run", side_effect=lambda coro, timeout=35: asyncio.run(coro)):
        result = browser_intelligence({"action": "capture_frame", "timestamp_seconds": 840})

    assert result["success"] is True
    assert result["video_id"] == "MR0gAVJpbeA"
    assert result["status"] == "VIDEO_FRAME_CAPTURED"
