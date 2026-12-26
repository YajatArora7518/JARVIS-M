#youtube_video.py
import json
import re
import sys
import time
import subprocess
import shutil
from pathlib import Path
from datetime import datetime
from urllib.parse import quote_plus

import pyautogui
import numpy as np

try:
    import requests
    _REQUESTS_OK = True
except ImportError:
    _REQUESTS_OK = False

try:
    from youtube_transcript_api import YouTubeTranscriptApi
    _TRANSCRIPT_OK = True
except ImportError:
    _TRANSCRIPT_OK = False

from config import get_os, is_windows, is_mac, is_linux


def _get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR        = _get_base_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_YT_VIDEO_FILTER = "EgIQAQ%3D%3D"

def _open_url(url: str) -> None:
    try:
        if is_mac():
            subprocess.Popen(["open", url])
        elif is_linux():
            subprocess.Popen(["xdg-open", url])
        else:
            subprocess.Popen(["cmd", "/c", "start", "", url], shell=False)
    except Exception as e:
        print(f"[YouTube] ⚠️ open_url failed: {e}")

def _scrape_first_video_url(query: str) -> str | None:

    if not _REQUESTS_OK:
        return None

    search_url = (
        f"https://www.youtube.com/results"
        f"?search_query={quote_plus(query)}"
        f"&sp={_YT_VIDEO_FILTER}"
    )

    try:
        r    = requests.get(search_url, headers=HEADERS, timeout=10)
        html = r.text

        video_ids = re.findall(r'"videoId":"([A-Za-z0-9_-]{11})"', html)

        seen = set()
        for vid in video_ids:
            if vid in seen:
                continue
            seen.add(vid)

            if f'/shorts/{vid}' in html:
                continue
            return f"https://www.youtube.com/watch?v={vid}"

    except Exception as e:
        print(f"[YouTube] ⚠️ scrape_first_video_url failed: {e}")

    return None

def _extract_video_id(url: str) -> str | None:
    from actions.youtube_browser import video_id
    return video_id(url)


def _is_valid_youtube_url(url: str) -> bool:
    return bool(_extract_video_id(url))


def _ask_for_url(prompt_text: str = "YouTube video URL:") -> str | None:
    try:
        import tkinter as tk
        from tkinter import simpledialog

        root = tk._default_root
        if root is None:
            root = tk.Tk()
            root.withdraw()

        url = simpledialog.askstring("J.A.R.V.I.S", prompt_text, parent=root)
        return url.strip() if url else None
    except Exception as e:
        print(f"[YouTube] ⚠️ URL dialog failed: {e}")
        return None


def _get_transcript(video_id: str) -> str | None:
    if not _TRANSCRIPT_OK:
        return None
    try:
        if hasattr(YouTubeTranscriptApi, 'list'):
            class BoundedSession(requests.Session):
                def request(self, *args, **kwargs):
                    kwargs.setdefault('timeout', 5)
                    return super().request(*args, **kwargs)
            transcript_list = YouTubeTranscriptApi(http_client=BoundedSession()).list(video_id)
        else:
            transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
        transcript      = None

        lang_priority = ["hi", "en", "en-IN"]

        try:
            transcript = transcript_list.find_manually_created_transcript(lang_priority)
        except Exception:
            pass

        if transcript is None:
            try:
                transcript = transcript_list.find_generated_transcript(lang_priority)
            except Exception:
                for t in transcript_list:
                    transcript = t
                    break

        if transcript is None:
            return None

        fetched = transcript.fetch()
        return " ".join(entry['text'] if isinstance(entry, dict) else entry.text for entry in fetched)

    except Exception as e:
        print('[YouTube] Captions unavailable.')
        return None


def _summarize_with_gemini(transcript: str, video_url: str) -> str:
    from or_client import client

    max_chars = 80000
    truncated = transcript[:max_chars] + ("..." if len(transcript) > max_chars else "")

    return client.chat(
        f"Please summarize this YouTube video transcript:\n\n{truncated}",
        system=(
            "You are JARVIS, an AI assistant. "
            "Summarize YouTube video transcripts clearly and concisely. "
            "Structure: 1-sentence overview, then 3-5 key points. "
            "Be direct. Address the user as 'sir'. "
            "Match the language of the transcript."
        ),
        max_tokens=2048,
    )


def _save_summary(content: str, video_url: str) -> str:
    ts       = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"youtube_summary_{ts}.txt"
    desktop  = Path.home() / "Desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    filepath = desktop / filename

    header = (
        f"JARVIS — YouTube Summary\n"
        f"{'─' * 50}\n"
        f"URL    : {video_url}\n"
        f"Date   : {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        f"{'─' * 50}\n\n"
    )
    filepath.write_text(header + content, encoding="utf-8")

    try:
        if is_windows():
            subprocess.Popen(["notepad.exe", str(filepath)])
        elif is_mac():
            subprocess.Popen(["open", "-t", str(filepath)])
        else:
            subprocess.Popen(["xdg-open", str(filepath)])
    except Exception as e:
        print(f"[YouTube] ⚠️ Could not open text editor: {e}")

    return str(filepath)


def _scrape_video_info(video_id: str) -> dict:
    if not _REQUESTS_OK:
        return {}
    url = f"https://www.youtube.com/watch?v={video_id}"
    try:
        r    = requests.get(url, headers=HEADERS, timeout=12)
        html = r.text
        info = {}

        for key, pattern in [
            ("title",    r'"title":\{"runs":\[\{"text":"([^"]+)"'),
            ("channel",  r'"ownerChannelName":"([^"]+)"'),
            ("views",    r'"viewCount":"(\d+)"'),
            ("duration", r'"lengthSeconds":"(\d+)"'),
            ("likes",    r'"label":"([0-9,]+ likes)"'),
        ]:
            match = re.search(pattern, html)
            if match:
                raw = match.group(1)
                if key == "views":
                    info[key] = f"{int(raw):,}"
                elif key == "duration":
                    secs = int(raw)
                    info[key] = f"{secs // 60}:{secs % 60:02d}"
                else:
                    info[key] = raw

        return info
    except Exception as e:
        print(f"[YouTube] ⚠️ Info scrape failed: {e}")
        return {}


def _scrape_trending(region: str = "TR", max_results: int = 8) -> list[dict]:
    if not _REQUESTS_OK:
        return []
    url = f"https://www.youtube.com/feed/trending?gl={region.upper()}"
    try:
        r    = requests.get(url, headers=HEADERS, timeout=12)
        html = r.text

        titles   = re.findall(r'"title":\{"runs":\[\{"text":"([^"]+)"\}\]', html)
        channels = re.findall(r'"ownerText":\{"runs":\[\{"text":"([^"]+)"', html)

        results, seen = [], set()
        for i, title in enumerate(titles):
            if title in seen or len(title) < 5:
                continue
            seen.add(title)
            channel = channels[i] if i < len(channels) else "Unknown"
            results.append({"rank": len(results) + 1, "title": title, "channel": channel})
            if len(results) >= max_results:
                break

        return results
    except Exception as e:
        print(f"[YouTube] ⚠️ Trending scrape failed: {e}")
        return []

def _handle_play(parameters: dict, player) -> str:
    from actions.youtube_browser import youtube_browser
    return youtube_browser(parameters, player=player)


def _legacy_handle_play(parameters: dict, player) -> str:
    query = parameters.get("query", "").strip()
    if not query:
        return "Please tell me what you'd like to watch, sir."

    if player:
        player.write_log(f"[YouTube] Searching: {query}")

    print(f"[YouTube] 🔍 Scraping first non-Shorts video for: {query}")

    video_url = _scrape_first_video_url(query)

    if video_url:
        print(f"[YouTube] ▶️ Opening: {video_url}")
        _open_url(video_url)
        return f"Playing: {query}"

    print(f"[YouTube] ⚠️ Scrape failed, opening filtered search page")
    fallback_url = (
        f"https://www.youtube.com/results"
        f"?search_query={quote_plus(query)}"
        f"&sp={_YT_VIDEO_FILTER}"
    )
    _open_url(fallback_url)
    return f"Opened YouTube search for: {query} (manual selection required)"


def _handle_summarize(parameters: dict, player, speak) -> str:
    if not _TRANSCRIPT_OK:
        return "youtube-transcript-api is not installed. Run: pip install youtube-transcript-api"

    url = parameters.get('url') or _ask_for_url("Please paste the YouTube video URL:")
    if not url:
        return "No URL provided, sir. Summary cancelled."
    if not _is_valid_youtube_url(url):
        return "That doesn't appear to be a valid YouTube URL, sir."

    video_id = _extract_video_id(url)
    if not video_id:
        return "Could not extract video ID from that URL, sir."

    if player:
        player.write_log(f"[YouTube] Summarizing: {url}")
    if speak:
        speak("Fetching the transcript now, sir. One moment.")

    transcript = _get_transcript(video_id)
    if not transcript:
        return "I couldn't retrieve a transcript for that video, sir."

    if speak:
        speak("Transcript retrieved. Generating summary now.")

    try:
        summary = _summarize_with_gemini(transcript, url)
    except Exception as e:
        return f"Summary generation failed, sir: {e}"

    if speak:
        speak(summary)

    if parameters.get("save", False):
        saved_path = _save_summary(summary, url)
        return f"Summary complete and saved to Desktop: {saved_path}"

    return summary


def _handle_get_info(parameters: dict, player, speak) -> str:
    url = parameters.get("url", "").strip()
    if not url:
        url = _ask_for_url("Please paste the YouTube video URL:")
    if not url or not _is_valid_youtube_url(url):
        return "Please provide a valid YouTube URL, sir."

    video_id = _extract_video_id(url)
    if not video_id:
        return "Could not extract video ID, sir."

    if player:
        player.write_log(f"[YouTube] Getting info: {url}")

    info = _scrape_video_info(video_id)
    if not info:
        return "Could not retrieve video information, sir."

    lines = [
        f"{key.capitalize()}: {info[key]}"
        for key in ("title", "channel", "views", "duration", "likes")
        if key in info
    ]
    result = "\n".join(lines)

    if speak:
        speak(f"Here's the video info, sir. {result.replace(chr(10), '. ')}")

    return result


def _handle_trending(parameters: dict, player, speak) -> str:
    region = parameters.get("region", "TR").upper()

    if player:
        player.write_log(f"[YouTube] Trending: {region}")

    trending = _scrape_trending(region=region, max_results=8)
    if not trending:
        return f"Could not fetch trending videos for region {region}, sir."

    lines  = [f"Top trending videos in {region}:"]
    lines += [f"{v['rank']}. {v['title']} — {v['channel']}" for v in trending]
    result = "\n".join(lines)

    if speak:
        top3   = trending[:3]
        spoken = "Here are the top trending videos, sir. " + ". ".join(
            f"Number {v['rank']}: {v['title']} by {v['channel']}" for v in top3
        )
        speak(spoken)

    return result

_ACTION_MAP = {
    "play":      _handle_play,
    "summarize": _handle_summarize,
    "get_info":  _handle_get_info,
    "trending":  _handle_trending,
}


def youtube_video(
    parameters:     dict,
    response=None,
    player=None,
    session_memory=None,
    speak=None,
) -> str:
    params = parameters or {}
    action = params.get("action", "play").lower().strip()

    # Phase 6: Live stream intelligence actions routed to live_stream_intelligence
    live_stream_actions = {
        "live_status", "live_metadata", "live_chat",
        "start_monitoring", "stop_monitoring", "monitoring_status",
        "chat_analysis", "chat_highlights",
        "live_summary", "live_rolling_summary", "live_timeline",
        "live_highlights", "capture_live_frame",
        "speech_process", "speech_summary",
        "pipeline_stats", "pipeline_events", "cleanup_frames",
    }

    if action in live_stream_actions:
        from actions.live_stream_intelligence import live_stream_action
        if player:
            try:
                player.write_log(f"[YouTube] Live Stream Action: {action}")
            except Exception:
                pass
        return live_stream_action({**params, "action": action})

    intelligence_actions = {
        "metadata", "get_metadata", "transcript", "timestamp", "search_metadata",
        "timestamps", "important_timestamps", "chapters",
        "explain_part", "timestamp_explain",
        "explain_code", "code_explain",
        "study_notes", "revision_notes", "lecture_notes", "notes",
        "timeline", "multimodal_timeline",
        "qa", "ask", "question",
        "analyze_video_file", "sample_keyframes",
        "analyze_frame", "frame_analysis",
        "load_user_transcript", "user_transcript",
        "parse_url", "parse_request",
    }

    if action in intelligence_actions:
        from actions.youtube_intelligence import (
            fetch_video_metadata, fetch_transcript, transcript_at, search_video_metadata,
            parse_youtube_url, parse_timestamp_seconds, load_user_transcript,
            extract_video_file_metadata, extract_frame_at_timestamp, sample_video_keyframes,
            analyze_visual_frame, build_multimodal_timeline, query_multimodal_timeline,
            generate_study_notes, explain_video_code, extract_important_timestamps,
            answer_video_qa
        )
        if player:
            try:
                player.write_log(f"[YouTube] Intelligence Action: {action}")
            except Exception:
                pass

        try:
            if action == "search_metadata":
                return {"success": True, "status": "RESULTS_FOUND",
                        "videos": search_video_metadata(str(params.get("query", "")), params.get("limit", 8))}
            if action == "parse_url":
                return parse_youtube_url(str(params.get("url", "")))
            if action == "parse_request":
                from actions.youtube_browser import parse_youtube_request
                return parse_youtube_request(str(params.get("query", params.get("text", ""))))
            if action in {"load_user_transcript", "user_transcript"}:
                return load_user_transcript(str(params.get("file_path", params.get("path", ""))))
            if action == "analyze_video_file":
                return extract_video_file_metadata(str(params.get("file_path", params.get("path", ""))))
            if action == "sample_keyframes":
                return sample_video_keyframes(
                    str(params.get("file_path", params.get("path", ""))),
                    params.get("max_frames", 10),
                    params.get("interval_seconds", 30.0)
                )
            if action in {"analyze_frame", "frame_analysis"}:
                return analyze_visual_frame(
                    str(params.get("frame_path", "")),
                    params.get("query", ""),
                    params.get("timestamp_seconds", 0.0),
                    params.get("cleanup", True)
                )

            # Operations that accept url or pre-built video_data:
            url = params.get("url", "")
            video_data = params.get("video_data")
            if not video_data and url:
                try:
                    meta = fetch_video_metadata(url)
                    trans = fetch_transcript(url)
                    video_data = {
                        **meta,
                        "transcript": trans.get("transcript", ""),
                        "segments": trans.get("segments", []),
                    }
                except Exception as meta_err:
                    video_data = {"url": url, "error": str(meta_err)}
            video_data = video_data or {}

            if action in {"metadata", "get_metadata"}:
                return fetch_video_metadata(url)
            if action == "timestamp":
                return transcript_at(url, params.get("timestamp_seconds", params.get("timestamp", 0)))
            if action == "transcript":
                return fetch_transcript(url)
            if action in {"timestamps", "important_timestamps", "chapters"}:
                return {"success": True, "status": "TIMESTAMPS_FOUND", "timestamps": extract_important_timestamps(video_data)}
            if action in {"study_notes", "revision_notes", "lecture_notes", "notes"}:
                res = generate_study_notes(video_data, save_to_notes=bool(params.get("save_notes", False)))
                if speak and res.get("notes"):
                    summary_preview = f"{res.get('title', 'Notes')}. Generated study notes."
                    speak(summary_preview)
                return res
            if action in {"explain_code", "code_explain"}:
                t_sec = parse_timestamp_seconds(params.get("timestamp_seconds", params.get("timestamp", 0)))
                return explain_video_code(video_data, timestamp_seconds=t_sec, code_input=params.get("code", ""))
            if action in {"explain_part", "timestamp_explain"}:
                t_sec = parse_timestamp_seconds(params.get("timestamp_seconds", params.get("timestamp", 0)))
                t_line = video_data.get("timeline") or build_multimodal_timeline(video_data, video_data)
                return query_multimodal_timeline(t_line, target_seconds=t_sec, query=params.get("query", ""))
            if action in {"timeline", "multimodal_timeline"}:
                t_line = video_data.get("timeline") or build_multimodal_timeline(video_data, video_data)
                if params.get("timestamp_seconds") or params.get("query"):
                    t_sec = parse_timestamp_seconds(params.get("timestamp_seconds", 0))
                    return query_multimodal_timeline(t_line, target_seconds=t_sec, query=params.get("query", ""))
                return {"success": True, "status": "TIMELINE_READY", "timeline": t_line}
            if action in {"qa", "ask", "question"}:
                res = answer_video_qa(params.get("query", ""), video_data)
                if speak and res.get("answer"):
                    speak(res["answer"])
                return res
        except (ValueError, TypeError) as exc:
            return {"success": False, "status": "YOUTUBE_REQUEST_INVALID", "error": str(exc)}
        except Exception as exc:
            return {"success": False, "status": "YOUTUBE_INTELLIGENCE_FAILED", "error": str(exc)}
    if action in ('play', 'search', 'search_only', 'recommend', 'open_channel'):
        from actions.youtube_browser import youtube_browser
        return youtube_browser({**params, 'action': 'play' if action == 'search' else action}, player=player)

    if player:
        player.write_log(f"[YouTube] Action: {action}")
    print(f"[YouTube] Action: {action}")

    handler = _ACTION_MAP.get(action)
    if handler is None:
        return (
            f"Unknown YouTube action: '{action}'. "
            "Available: play, summarize, get_info, trending."
        )

    try:
        if action == "play":
            return handler(params, player) or "Done."
        return handler(params, player, speak) or "Done."
    except Exception as e:
        print(f"[YouTube] ❌ Error in {action}: {e}")
        return f"YouTube {action} failed, sir: {e}"
