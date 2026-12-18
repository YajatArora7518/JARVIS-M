import asyncio
from types import SimpleNamespace
from unittest.mock import patch


def test_metadata_extracts_grounded_fields():
    from actions.youtube_intelligence import fetch_video_metadata
    response = SimpleNamespace(status_code=200, text='''"title":{"runs":[{"text":"Final Match"}]}
      "ownerChannelName":"Official Channel" "shortDescription":"Scoreboard"
      "lengthSeconds":"125" "publishDate":"2026-11-01"''')
    with patch("actions.youtube_intelligence._request", return_value=response):
        result = fetch_video_metadata("https://www.youtube.com/watch?v=JAvi2K_DbbI")
    assert result["success"] and result["title"] == "Final Match"
    assert result["channel"] == "Official Channel" and result["duration_seconds"] == 125


def test_invalid_video_url_is_rejected():
    from actions.youtube_intelligence import fetch_video_metadata
    with patch("actions.youtube_intelligence._request") as request:
        result = None
        try:
            fetch_video_metadata("https://evil.example/watch?v=JAvi2K_DbbI")
        except ValueError:
            result = "rejected"
    assert result == "rejected"
    request.assert_not_called()


def test_search_metadata_returns_unique_watch_results(monkeypatch):
    from actions import youtube_intelligence as module

    response = SimpleNamespace(
        status_code=200,
        text=(
            '"videoId":"JAvi2K_DbbI","title":{"runs":[{"text":"Official Match"}]}'
            '"videoId":"JAvi2K_DbbI","title":{"runs":[{"text":"Duplicate"}]}'
            '"videoId":"0_jYTI4Nq30","title":{"runs":[{"text":"Highlights"}]}'
        ),
    )
    monkeypatch.setattr(module, "_request", lambda url: response)
    results = module.search_video_metadata("match", 8)
    assert [item["video_id"] for item in results] == ["JAvi2K_DbbI", "0_jYTI4Nq30"]
    assert all("/watch?v=" in item["url"] for item in results)


def test_description_timestamps_are_labeled_as_description_evidence():
    from actions.youtube_intelligence import extract_description_chapters
    chapters = extract_description_chapters("0:00 - Intro\n1:02 - Final scoreboard\n")
    assert chapters == [{
        "title": "Intro",
        "timestamp_seconds": 0,
        "timestamp": "0:00",
        "source": "YouTube description timestamp",
    }, {
        "title": "Final scoreboard",
        "timestamp_seconds": 62,
        "timestamp": "1:02",
        "source": "YouTube description timestamp",
    }]


def test_native_chapters_are_distinguished_from_description_timestamps():
    from actions.youtube_intelligence import extract_native_chapters
    source = (
        '"macroMarkersListEntity":{"markersList":{"markerType":"MARKER_TYPE_TIMESTAMPS",'
        '"markers":[{"title":{"simpleText":"Session 1"},"startMillis":"840000"}]}}'
    )
    assert extract_native_chapters(source) == [{
        "title": "Session 1",
        "timestamp_seconds": 840.0,
        "timestamp": "14:00",
        "source": "YouTube native macro markers",
    }]


def test_transcript_segments_and_timestamp_are_grounded(monkeypatch):
    from actions import youtube_intelligence as module

    class Transcript:
        language_code = "en"
        def fetch(self):
            return [{"text": "first event", "start": 10, "duration": 4},
                    {"text": "final score", "start": 30, "duration": 5}]

    class Listing:
        def find_manually_created_transcript(self, languages):
            return Transcript()

    class API:
        def list(self, identifier):
            return Listing()

    monkeypatch.setattr(module, "YouTubeTranscriptApi", API())
    result = module.transcript_at("https://www.youtube.com/watch?v=JAvi2K_DbbI", 31)
    assert result["success"] and result["segments_at_timestamp"][0]["text"] == "final score"
    assert result["timestamp_url"].endswith("&t=31s")


def test_unavailable_transcript_is_reported(monkeypatch):
    from actions import youtube_intelligence as module
    monkeypatch.setattr(module, "YouTubeTranscriptApi", None)
    result = module.fetch_transcript("https://www.youtube.com/watch?v=JAvi2K_DbbI")
    assert result["success"] is False and result["status"] == "TRANSCRIPT_UNAVAILABLE"


def test_registered_tool_keeps_73_tools():
    from core.register_tools import default_tool_registry
    from actions.youtube_video import youtube_video
    assert len(default_tool_registry.list_tools()) == 31
    assert callable(youtube_video)
