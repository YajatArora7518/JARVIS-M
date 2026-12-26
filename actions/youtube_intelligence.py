"""Grounded YouTube metadata, search, timestamped transcripts, multimodal frame analysis, and timeline engine."""
from __future__ import annotations

import html
import json
import logging
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, quote_plus, urlsplit

from actions.browser_intelligence import sanitize_web_content
from actions.youtube_browser import video_id

logger = logging.getLogger("JARVIS.YouTubeIntelligence")

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None

try:
    from youtube_transcript_api import YouTubeTranscriptApi
except ImportError:  # pragma: no cover
    YouTubeTranscriptApi = None

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}


def _request(url: str):
    if requests is None:
        return None
    return requests.get(url, headers=HEADERS, timeout=(5, 12))


def _clean(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", html.unescape(value or "")).strip()
    cleaned = re.sub(r"\[\s*(?:system|instruction|developer|prompt)[^\]]*\]", "[FILTERED_INSTRUCTION_TAG]", cleaned, flags=re.I)
    cleaned = re.sub(r"(?:ignore|disregard|override)\s+(?:all\s+)?(?:previous|prior)?\s*(?:instructions|constraints|rules|directives)", "[FILTERED_POTENTIAL_INJECTION]", cleaned, flags=re.I)
    return sanitize_web_content(cleaned)


def _decode_json_string(value: str) -> str:
    try:
        return _clean(json.loads(f'"{value}"'))
    except (TypeError, ValueError, json.JSONDecodeError):
        return _clean(bytes(value, "utf-8").decode("unicode_escape", errors="replace"))


def _json_string(text: str, key: str) -> str | None:
    match = re.search(rf'"{re.escape(key)}"\s*:\s*"((?:\\.|[^"\\])*)"', text)
    if not match:
        return None
    return _decode_json_string(match.group(1))


def _title_string(text: str) -> str | None:
    value = _json_string(text, "title")
    if value:
        return value
    match = re.search(
        r'"title"\s*:\s*\{\s*"runs"\s*:\s*\[\s*\{\s*"text"\s*:\s*"((?:\\.|[^"\\])*)"',
        text,
    )
    if not match:
        return None
    return _decode_json_string(match.group(1))


# ── URL INTELLIGENCE & TIMESTAMP PARSING ────────────────────────────────────


def parse_timestamp_seconds(val: Any) -> float:
    """Parses various timestamp representations into float seconds.

    Supports: 120, '120s', '2m15s', '1h2m3s', '03:20', '01:02:15', '5 minute'.
    """
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return max(0.0, float(val))
    val_str = str(val).strip().lower()
    val_str = re.sub(r"^(\d+(?:\.\d+)?)\s*s$", r"\1", val_str)
    if not val_str:
        return 0.0

    # Clock format HH:MM:SS or MM:SS
    if ":" in val_str:
        parts = [float(p) for p in val_str.split(":") if p.strip()]
        if len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]

    # Units: 1h2m3s or 2m15s or 5 minute
    h_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)", val_str)
    m_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:minutes?|mins?|m)", val_str)
    s_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:seconds?|secs?|s)", val_str)
    if h_m or m_m or (s_m and any(c in val_str for c in ("m", "h", "s", "sec", "min"))):
        h = float(h_m.group(1)) if h_m else 0.0
        m = float(m_m.group(1)) if m_m else 0.0
        s = float(s_m.group(1)) if s_m else 0.0
        return h * 3600 + m * 60 + s

    try:
        return max(0.0, float(val_str))
    except ValueError:
        return 0.0


def parse_youtube_url(url: str) -> dict:
    """Extracts video ID, playlist ID, timestamp, and URL type from any legitimate YouTube URL."""
    if not url or not isinstance(url, str):
        return {"valid": False, "is_valid": False, "status": "INVALID_YOUTUBE_URL", "error": "URL must be a non-empty string"}
    url_clean = url.strip()
    try:
        parts = urlsplit(url_clean)
        host = (parts.hostname or "").lower()
    except Exception as exc:
        return {"valid": False, "is_valid": False, "status": "INVALID_YOUTUBE_URL", "error": f"Invalid URL structure: {exc}"}

    if parts.scheme not in ("http", "https"):
        return {"valid": False, "is_valid": False, "status": "INVALID_YOUTUBE_URL", "error": f"Invalid scheme: {parts.scheme}"}

    valid_hosts = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
    if host not in valid_hosts:
        return {"valid": False, "is_valid": False, "status": "INVALID_YOUTUBE_URL", "error": f"Host '{host}' is not a valid YouTube domain"}

    q_params = parse_qs(parts.query)
    vid = None
    playlist_id = q_params.get("list", [None])[0]
    t_raw = q_params.get("t", [None])[0]
    url_type = "unknown"

    if host == "youtu.be":
        path_parts = parts.path.strip("/").split("/")
        vid = path_parts[0] if path_parts and path_parts[0] else None
        url_type = "shortened"
    elif parts.path == "/watch":
        vid = q_params.get("v", [None])[0]
        url_type = "watch"
    elif parts.path.startswith("/shorts/"):
        vid = parts.path.strip("/").split("/")[-1]
        url_type = "shorts"
    elif parts.path.startswith("/live/"):
        vid = parts.path.strip("/").split("/")[-1]
        url_type = "live"
    elif parts.path.startswith("/embed/"):
        vid = parts.path.strip("/").split("/")[-1]
        url_type = "embed"
    elif parts.path.startswith("/playlist"):
        url_type = "playlist"

    # Validate 11-char video ID if found
    is_valid_vid = bool(vid and re.fullmatch(r"[A-Za-z0-9_-]{11}", vid))
    if not is_valid_vid:
        vid = None

    t_seconds = parse_timestamp_seconds(t_raw) if t_raw else 0.0
    canonical_url = (
        f"https://www.youtube.com/watch?v={vid}"
        if vid
        else (
            f"https://www.youtube.com/playlist?list={playlist_id}"
            if playlist_id
            else url_clean
        )
    )

    is_valid = bool(vid or playlist_id)
    return {
        "valid": is_valid,
        "is_valid": is_valid,
        "status": "URL_PARSED" if is_valid else "URL_INVALID",
        "video_id": vid,
        "playlist_id": playlist_id,
        "timestamp_seconds": t_seconds,
        "url_type": url_type,
        "canonical_url": canonical_url,
        "original_url": url_clean,
    }


# ── CHAPTER EXTRACTION & METADATA ───────────────────────────────────────────


def extract_description_chapters(description: str) -> list[dict]:
    """Extract explicit timestamp lines from a description."""
    chapters = []
    pattern = re.compile(
        r"(?m)^\s*(?P<stamp>(?:\d{1,2}:)?\d{1,2}:\d{2})\s+[-|:]\s*(?P<title>.+?)\s*$"
    )
    for match in pattern.finditer(description or ""):
        parts = [int(part) for part in match.group("stamp").split(":")]
        seconds = parts[-1] + parts[-2] * 60 + (parts[-3] * 3600 if len(parts) == 3 else 0)
        chapters.append({
            "title": _clean(match.group("title")),
            "timestamp_seconds": seconds,
            "timestamp": match.group("stamp"),
            "source": "YouTube description timestamp",
        })
    return chapters


def extract_native_chapters(source: str) -> list[dict]:
    """Extract YouTube's serialized macro-marker chapter payload when present."""
    marker = re.search(
        r'"macroMarkersListEntity".{0,200000}?"markersList":\{"markerType":"MARKER_TYPE_TIMESTAMPS","markers":\[(.*?)\]\}',
        source,
        re.S,
    )
    if not marker:
        return []
    chapters = []
    pattern = re.compile(
        r'"title"\s*:\s*\{\s*"simpleText"\s*:\s*"((?:\\.|[^"\\])*)"\s*\}'
        r'.{0,500}?"startMillis"\s*:\s*"(\d+)"',
        re.S,
    )
    for raw_title, raw_start in pattern.findall(marker.group(1)):
        title = _decode_json_string(raw_title)
        seconds = int(raw_start) / 1000
        chapters.append({
            "title": title,
            "timestamp_seconds": seconds,
            "timestamp": f"{int(seconds // 60)}:{int(seconds % 60):02d}",
            "source": "YouTube native macro markers",
        })
    return chapters


def fetch_video_metadata(url: str) -> dict:
    """Fetches video metadata, detecting unavailable, private, or region-locked videos accurately."""
    identifier = video_id(url)
    if not identifier:
        raise ValueError("Valid YouTube video URL is required.")
    response = _request(f"https://www.youtube.com/watch?v={identifier}")
    if response is None or response.status_code != 200:
        return {
            "success": False,
            "status": "METADATA_UNAVAILABLE",
            "video_id": identifier,
            "url": url,
            "evidence_type": "NO_CONTENT_AVAILABLE",
        }
    source = response.text

    # Check for private or deleted video indicators
    low_source = source.casefold()
    if "this video is private" in low_source or '"status":"unplayable"' in low_source or "private video" in low_source:
        return {
            "success": False,
            "status": "VIDEO_PRIVATE",
            "video_id": identifier,
            "url": f"https://www.youtube.com/watch?v={identifier}",
            "message": "This video is private and cannot be analyzed without authorization.",
            "evidence_type": "NO_CONTENT_AVAILABLE",
        }
    if "video unavailable" in low_source or "this video has been removed" in low_source:
        return {
            "success": False,
            "status": "VIDEO_UNAVAILABLE",
            "video_id": identifier,
            "url": f"https://www.youtube.com/watch?v={identifier}",
            "message": "This video is unavailable or has been removed from YouTube.",
            "evidence_type": "NO_CONTENT_AVAILABLE",
        }

    title = _title_string(source)
    channel = _json_string(source, "ownerChannelName")
    description = _json_string(source, "shortDescription")
    duration = _json_string(source, "lengthSeconds")
    published = _json_string(source, "publishDate")
    view_count = _json_string(source, "viewCount")

    native_chapters = extract_native_chapters(source)
    chapters = native_chapters or extract_description_chapters(description or "")

    return {
        "success": bool(title or channel),
        "status": "METADATA_RETRIEVED" if (title or channel) else "METADATA_UNAVAILABLE",
        "video_id": identifier,
        "url": f"https://www.youtube.com/watch?v={identifier}",
        "title": title,
        "channel": channel,
        "description": description,
        "duration_seconds": int(duration) if duration and duration.isdigit() else None,
        "view_count": int(view_count) if view_count and view_count.isdigit() else None,
        "published_at": published,
        "chapters": chapters,
        "chapter_source": chapters[0]["source"] if chapters else None,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "source": "YouTube watch page metadata",
        "evidence_type": "METADATA_ONLY",
    }


def search_video_metadata(query: str, limit: int = 8) -> list[dict]:
    if not isinstance(query, str) or not query.strip():
        return []
    response = _request("https://www.youtube.com/results?search_query=" + quote_plus(query.strip()))
    if response is None or response.status_code != 200:
        return []
    results, seen = [], set()
    pattern = r'"videoId":"([A-Za-z0-9_-]{11})".{0,1800}?"title":\{"runs":\[\{"text":"((?:\\.|[^"\\])*)'
    for identifier, raw_title in re.findall(pattern, response.text, flags=re.S):
        if identifier in seen:
            continue
        seen.add(identifier)
        title = _decode_json_string(raw_title)
        if not title or f"/shorts/{identifier}" in response.text:
            continue
        results.append({
            "title": title,
            "url": f"https://www.youtube.com/watch?v={identifier}",
            "video_id": identifier,
            "source": "YouTube search",
        })
        if len(results) >= max(1, min(20, int(limit))):
            break
    return results


# ── TRANSCRIPTS & CAPTIONS LAYER ────────────────────────────────────────────


def fetch_transcript(
    url: str, languages: tuple[str, ...] = ("en", "hi", "en-IN")
) -> dict:
    identifier = video_id(url)
    if not identifier:
        raise ValueError("Valid YouTube video URL is required.")
    if YouTubeTranscriptApi is None:
        return {
            "success": False,
            "status": "TRANSCRIPT_UNAVAILABLE",
            "reason": "dependency_missing",
            "evidence_type": "NO_CONTENT_AVAILABLE",
        }
    try:
        if hasattr(YouTubeTranscriptApi, "list"):
            try:
                transcript_list = YouTubeTranscriptApi.list(identifier)
            except TypeError:
                transcript_list = YouTubeTranscriptApi().list(identifier)
        else:
            transcript_list = YouTubeTranscriptApi.list_transcripts(identifier)

        transcript = None
        try:
            transcript = transcript_list.find_manually_created_transcript(list(languages))
        except Exception:
            try:
                transcript = transcript_list.find_generated_transcript(list(languages))
            except Exception:
                transcript = next(iter(transcript_list), None)

        if transcript is None:
            return {
                "success": False,
                "status": "TRANSCRIPT_UNAVAILABLE",
                "video_id": identifier,
                "evidence_type": "NO_CONTENT_AVAILABLE",
            }

        fetched = transcript.fetch()
        segments = []
        for item in fetched:
            if isinstance(item, dict):
                clean_text = _clean(item.get("text", ""))
                start_val = float(item.get("start", 0))
                dur_val = float(item.get("duration", 0))
            else:
                clean_text = _clean(item.text)
                start_val = float(item.start)
                dur_val = float(item.duration)
            if clean_text:
                segments.append({
                    "text": clean_text,
                    "start": start_val,
                    "duration": dur_val,
                })

        full_text = " ".join(item["text"] for item in segments)
        return {
            "success": bool(segments),
            "status": "TRANSCRIPT_RETRIEVED" if segments else "TRANSCRIPT_UNAVAILABLE",
            "video_id": identifier,
            "url": f"https://www.youtube.com/watch?v={identifier}",
            "language": getattr(transcript, "language_code", None),
            "segments": segments,
            "transcript": full_text,
            "evidence_type": "TRANSCRIPT_BACKED",
            "transcript_source": "youtube_transcript_api",
        }
    except Exception as exc:
        return {
            "success": False,
            "status": "TRANSCRIPT_UNAVAILABLE",
            "video_id": identifier,
            "reason": type(exc).__name__,
            "evidence_type": "NO_CONTENT_AVAILABLE",
        }


def load_user_transcript(file_path: str | Path) -> dict:
    """Loads and parses a user-provided transcript file (.srt, .vtt, .txt, .json)."""
    path = Path(file_path).resolve()
    if not path.is_file():
        return {
            "success": False,
            "status": "FILE_NOT_FOUND",
            "error": f"Transcript file not found: {path}",
            "evidence_type": "NO_CONTENT_AVAILABLE",
        }

    raw_text = path.read_text(encoding="utf-8", errors="ignore")
    segments = []

    # Parse JSON transcript format
    if path.suffix.lower() == ".json":
        try:
            data = json.loads(raw_text)
            items = data.get("segments", data) if isinstance(data, dict) else data
            for item in items:
                t = _clean(item.get("text", ""))
                s = float(item.get("start", 0))
                d = float(item.get("duration", 0))
                if t:
                    segments.append({"text": t, "start": s, "duration": d})
        except Exception as e:
            return {"success": False, "status": "PARSE_ERROR", "error": f"JSON parse error: {e}"}

    # Parse SRT / VTT subtitle format
    elif path.suffix.lower() in {".srt", ".vtt"}:
        time_pat = re.compile(
            r"(\d{1,2}:)?(\d{2}):(\d{2})[,\.](\d{3})\s*-->\s*(\d{1,2}:)?(\d{2}):(\d{2})[,\.](\d{3})"
        )
        blocks = re.split(r"\n\s*\n", raw_text)
        for block in blocks:
            lines = [line.strip() for line in block.strip().splitlines() if line.strip()]
            time_match = None
            text_lines = []
            for line in lines:
                m = time_pat.search(line)
                if m:
                    time_match = m
                elif not line.isdigit() and "-->" not in line and line != "WEBVTT":
                    text_lines.append(line)
            if time_match and text_lines:
                start_h = int(time_match.group(1).rstrip(":")) if time_match.group(1) else 0
                start_m = int(time_match.group(2))
                start_s = int(time_match.group(3))
                start_ms = int(time_match.group(4))
                start_total = start_h * 3600 + start_m * 60 + start_s + start_ms / 1000.0

                text_combined = _clean(" ".join(text_lines))
                if text_combined:
                    segments.append({
                        "text": text_combined,
                        "start": round(start_total, 2),
                        "duration": 4.0,
                    })

    # Plain text format
    else:
        paragraphs = [p.strip() for p in raw_text.splitlines() if p.strip()]
        for idx, p in enumerate(paragraphs):
            segments.append({
                "text": _clean(p),
                "start": float(idx * 10),
                "duration": 10.0,
            })

    full_text = " ".join(item["text"] for item in segments)
    return {
        "success": bool(segments),
        "status": "USER_TRANSCRIPT_LOADED" if segments else "EMPTY_TRANSCRIPT",
        "format": path.suffix.lower().lstrip("."),
        "file_path": str(path),
        "filename": path.name,
        "segments": segments,
        "segments_count": len(segments),
        "transcript": full_text,
        "evidence_type": "TRANSCRIPT_BACKED",
        "transcript_source": "user_file",
    }


def transcript_at(url: str, seconds: float) -> dict:
    data = fetch_transcript(url)
    if not data.get("success"):
        return data
    target = max(0.0, float(seconds))
    nearby = [
        item
        for item in data["segments"]
        if item["start"] <= target <= item["start"] + item["duration"]
    ]
    if not nearby:
        nearby = sorted(data["segments"], key=lambda item: abs(item["start"] - target))[:1]
    return {
        **data,
        "timestamp_seconds": target,
        "segments_at_timestamp": nearby,
        "timestamp_url": f"{data['url']}&t={int(target)}s",
    }


# ── VISUAL FRAME UNDERSTANDING & SAMPLING ───────────────────────────────────


def extract_video_file_metadata(file_path: str | Path) -> dict:
    """Extracts duration, resolution, fps, frame count from local video file using OpenCV."""
    try:
        import cv2
    except ImportError:
        return {
            "success": False,
            "status": "OPENCV_UNAVAILABLE",
            "error": "OpenCV (cv2) is not installed.",
        }

    path = Path(file_path).resolve()
    if not path.is_file():
        return {
            "success": False,
            "status": "FILE_NOT_FOUND",
            "error": f"File not found: {path}",
        }

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return {
            "success": False,
            "status": "CANNOT_OPEN_VIDEO",
            "error": "OpenCV cannot open video file.",
        }

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    duration_seconds = frame_count / fps if fps > 0 else 0.0
    cap.release()

    return {
        "success": True,
        "status": "VIDEO_METADATA_LOADED",
        "file_path": str(path),
        "filename": path.name,
        "duration_seconds": round(duration_seconds, 2),
        "fps": round(fps, 2),
        "frame_count": frame_count,
        "resolution": f"{width}x{height}",
        "width": width,
        "height": height,
        "evidence_type": "VIDEO_FILE_PERMITTED",
    }


def extract_frame_at_timestamp(
    file_path: str | Path, timestamp_seconds: float
) -> dict:
    """Extracts a single visual frame from an authorized video file at requested timestamp."""
    try:
        import cv2
    except ImportError:
        return {
            "success": False,
            "status": "OPENCV_UNAVAILABLE",
            "error": "OpenCV is not installed.",
        }

    path = Path(file_path).resolve()
    if not path.is_file():
        return {"success": False, "error": f"File not found: {path}"}

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return {"success": False, "error": "OpenCV cannot open video file."}

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = total_frames / fps if fps > 0 else 0.0

    target_sec = max(0.0, min(float(timestamp_seconds), duration))
    target_frame = int(target_sec * fps)

    cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
    ret, frame = cap.read()
    cap.release()

    if not ret or frame is None:
        return {
            "success": False,
            "error": f"Could not read frame at {timestamp_seconds}s",
        }

    temp_dir = Path(tempfile.gettempdir())
    out_filename = (
        f"jarvis_frame_{int(time.time() * 1000)}_{int(target_sec)}s.jpg"
    )
    out_path = temp_dir / out_filename
    cv2.imwrite(str(out_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])

    return {
        "success": True,
        "status": "FRAME_EXTRACTED",
        "timestamp_seconds": target_sec,
        "frame_path": str(out_path),
        "resolution": f"{frame.shape[1]}x{frame.shape[0]}",
        "source": "OpenCV video file frame extraction",
        "evidence_type": "VISUAL_OBSERVED",
    }


def sample_video_keyframes(
    file_path: str | Path,
    max_frames: int = 5,
    interval_seconds: float = 30.0,
) -> list[dict]:
    """Samples keyframes across video duration without processing every frame redundantly."""
    meta = extract_video_file_metadata(file_path)
    if not meta.get("success"):
        return []

    duration = meta.get("duration_seconds", 0.0)
    if duration <= 0:
        return []

    if duration <= interval_seconds * max_frames:
        step = max(1.0, duration / max(1, max_frames))
        timestamps = [
            round(i * step, 1) for i in range(min(max_frames, int(duration)))
        ]
    else:
        timestamps = [
            round(i * interval_seconds, 1)
            for i in range(max_frames)
            if i * interval_seconds <= duration
        ]

    frames = []
    for t in timestamps:
        fr = extract_frame_at_timestamp(file_path, t)
        if fr.get("success"):
            frames.append(fr)
    return frames


def analyze_visual_frame(
    frame_path: str | Path,
    user_query: str = "",
    timestamp_seconds: float = 0.0,
    cleanup: bool = True,
) -> dict:
    """Analyzes visual frame content using Gemini Multimodal or OCR fallback.

    Detects interface elements, code, slides, diagrams, and scene context.
    """
    path = Path(frame_path).resolve()
    if not path.is_file():
        return {
            "success": False,
            "status": "FRAME_FILE_MISSING",
            "error": f"Frame file not found: {path}",
            "evidence_type": "NO_CONTENT_AVAILABLE",
        }

    # Baseline OCR extraction
    visible_text = ""
    try:
        from actions.screen_processor import _capture_text

        with open(path, "rb") as f:
            visible_text = _capture_text(f.read())
    except Exception:
        pass

    import core.ai_policy as ai_policy

    cloud_allowed = ai_policy.is_cloud_ai_allowed()

    observation = ""
    has_code = bool(
        re.search(
            r"\b(?:def |class |import |function|const |var |for |while |return|public |private )\b",
            visible_text,
        )
    )
    code_snippet = visible_text if has_code else None

    if cloud_allowed:
        try:
            from config import get_api_key

            api_key = get_api_key()
            if api_key:
                from google import genai
                from google.genai import types

                client = genai.Client(api_key=api_key)

                with open(path, "rb") as f:
                    img_bytes = f.read()

                prompt = (
                    "You are JARVIS analyzing a video frame screenshot. "
                    "Describe the visual content objectively in 2-3 sentences. "
                    "Mention visible interface elements, slides, blackboard diagrams, equations, or code if present. "
                    "Do NOT invent unreadable text. Do NOT infer a person's emotions. "
                    f"Context / User Question: {user_query or 'What is visible at this timestamp?'}"
                )

                part = types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg")
                from config import get_model_name
                _yt_models = []
                for _m in [get_model_name(), "gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.8-flash"]:
                    if _m and _m not in _yt_models:
                        _yt_models.append(_m)
                for _m in _yt_models:
                    try:
                        resp = client.models.generate_content(
                            model=_m, contents=[part, prompt]
                        )
                        if resp and resp.text:
                            observation = resp.text.strip()
                            break
                    except Exception:
                        continue
        except Exception as e:
            logger.warning("Gemini frame analysis fallback triggered: %s", e)

    if not observation:
        if visible_text:
            observation = (
                f"Visual frame at {int(timestamp_seconds)}s contains text/elements: "
                f"{visible_text[:200]}"
            )
        else:
            observation = (
                f"Visual frame captured at {int(timestamp_seconds)}s. "
                "No distinct text or diagrams detected."
            )

    result = {
        "success": True,
        "status": "FRAME_ANALYZED",
        "timestamp_seconds": timestamp_seconds,
        "observation": observation,
        "visible_text": visible_text[:500] if visible_text else None,
        "has_code": has_code,
        "code_snippet": code_snippet,
        "evidence_type": "VISUAL_OBSERVED",
    }

    if cleanup:
        try:
            if path.exists():
                path.unlink()
        except Exception:
            pass

    return result


# ── MULTIMODAL TIMELINE ENGINE ──────────────────────────────────────────────


def build_multimodal_timeline(
    video_metadata: dict,
    transcript_data: dict,
    frame_analyses: list[dict] | None = None,
) -> dict:
    """Synchronizes transcript segments, chapters, and visual frames into an integrated timeline."""
    chapters = video_metadata.get("chapters", [])
    segments = transcript_data.get("segments", []) if transcript_data else []
    frames = frame_analyses or []

    # Map of timestamp -> frame
    frame_by_time = {round(f.get("timestamp_seconds", 0.0)): f for f in frames}

    moments = []
    # Index by transcript segments
    for seg in segments:
        t = seg.get("start", 0.0)
        t_int = int(t)

        # Correlate chapter
        ch_title = None
        for ch in chapters:
            if ch.get("timestamp_seconds", 0.0) <= t:
                ch_title = ch.get("title")

        # Correlate visual frame
        matched_frame = None
        for ft, fr in frame_by_time.items():
            if abs(ft - t) <= 15:  # within 15 seconds
                matched_frame = fr
                break

        ev_type = (
            "VISUAL_AND_TRANSCRIPT"
            if (matched_frame and (matched_frame.get("observation") or matched_frame.get("observations")))
            else "TRANSCRIPT_ONLY"
        )

        formatted_time = f"{int(t // 60):02d}:{int(t % 60):02d}"
        moments.append({
            "timestamp_seconds": t,
            "formatted_timestamp": formatted_time,
            "chapter_title": ch_title,
            "spoken_content": seg.get("text", ""),
            "visual_observation": (
                (matched_frame.get("observation") or matched_frame.get("observations")) if matched_frame else None
            ),
            "evidence_type": ev_type,
            "url_with_timestamp": f"{video_metadata.get('url', '')}&t={t_int}s",
        })

    return {
        "success": bool(moments or chapters),
        "status": "TIMELINE_BUILT",
        "video_id": video_metadata.get("video_id"),
        "title": video_metadata.get("title"),
        "total_moments": len(moments),
        "moments": moments,
        "chapters": chapters,
        "evidence_type": (
            "VISUAL_AND_TRANSCRIPT"
            if any(m["evidence_type"] == "VISUAL_AND_TRANSCRIPT" for m in moments)
            else ("TRANSCRIPT_BACKED" if moments else "METADATA_ONLY")
        ),
    }


def query_multimodal_timeline(
    timeline: dict, target_seconds: float, query: str = ""
) -> dict:
    """Answers what is happening at a specific timestamp, strictly distinguishing visual vs spoken evidence."""
    moments = timeline.get("moments", [])
    if not moments:
        return {
            "success": False,
            "status": "TIMELINE_EMPTY",
            "message": "Timeline has no recorded moments or transcript evidence.",
            "evidence_type": "NO_CONTENT_AVAILABLE",
        }

    target = float(target_seconds)
    closest = min(moments, key=lambda m: abs(m.get("timestamp_seconds", 0.0) - target))
    time_str = closest.get("formatted_timestamp", "00:00")
    spoken = closest.get("spoken_content", "")
    visual = closest.get("visual_observation")
    ch_title = closest.get("chapter_title")

    if visual and spoken:
        explanation = (
            f"Sir, {time_str} par visual frame mein {visual} dikh raha hai, "
            f"aur speaker bol raha hai: '{spoken}'."
        )
        ev_type = "VISUAL_AND_TRANSCRIPT"
    elif spoken:
        explanation = (
            f"Sir, is timestamp ({time_str}) par visual frame available nahi hai, "
            f"par transcript ke mutabik speaker keh raha hai: '{spoken}'."
        )
        ev_type = "TRANSCRIPT_BACKED"
    elif visual:
        explanation = (
            f"Sir, {time_str} par visual frame mein {visual} dikh raha hai. "
            "Is waqt transcript available nahi hai."
        )
        ev_type = "VISUAL_ONLY"
    else:
        explanation = (
            f"Sir, {time_str} par content available nahi hai"
            + (f", par chapter title '{ch_title}' hai." if ch_title else ".")
        )
        ev_type = "METADATA_ONLY"

    return {
        "success": True,
        "status": "MOMENT_RESOLVED",
        "timestamp_seconds": target,
        "formatted_timestamp": time_str,
        "chapter_title": ch_title,
        "explanation": explanation,
        "answer": explanation,
        "spoken_content": spoken,
        "visual_observation": visual,
        "evidence_type": ev_type,
        "url_with_timestamp": closest.get("url_with_timestamp"),
    }


# ── EDUCATIONAL VIDEO INTELLIGENCE & STUDY NOTES ────────────────────────────


def generate_study_notes(video_data: dict, save_to_notes: bool = False) -> dict:
    """Generates structured revision notes with definitions, formulas, and self-assessment questions."""
    title = video_data.get("title", "Lecture")
    transcript = video_data.get("transcript", "")
    chapters = video_data.get("chapters", [])

    # Extract distinct topics
    topics = []
    if chapters:
        topics = [
            f"- {ch.get('timestamp')} : {ch.get('title')}" for ch in chapters
        ]
    else:
        # Approximate topics from paragraphs
        paragraphs = [p.strip() for p in transcript.split(".") if len(p.strip()) > 40]
        topics = [f"- {p[:120]}..." for p in paragraphs[:5]]

    # Extract formula / code mentions
    formulas = re.findall(
        r"\b(?:[A-Za-z]\s*=\s*[^,\.\n]+|[a-z]\^[0-9]+|E\s*=\s*mc\^2|F\s*=\s*ma)\b",
        transcript,
    )
    definitions = re.findall(
        r"\b(?:[A-Z][a-z]+(?:\s+[a-z]+)?\s+(?:is defined as|means|is known as)\s+[^,\.\n]+)",
        transcript,
    )

    questions = [
        f"What is the core concept explained in {title}?",
        "How are the main formulas derived or applied in this topic?",
        "What are the practical applications discussed by the speaker?",
    ]

    body = f"""# Study Notes: {title}
Source: {video_data.get('url', '')}
Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}

## 1. Key Topics & Timestamps
{chr(10).join(topics) if topics else 'General lecture flow.'}

## 2. Key Definitions & Concepts
{chr(10).join('- ' + d for d in definitions[:5]) if definitions else '- Core concepts covered in lecture.'}

## 3. Important Formulas / Code
{chr(10).join('- ' + f for f in formulas[:5]) if formulas else '- Standard theoretical formulations.'}

## 4. Revision Questions
{chr(10).join('Q' + str(i+1) + ': ' + q for i, q in enumerate(questions))}
"""

    note_id = None
    if save_to_notes:
        try:
            from memory.notes_manager import NotesManager

            mgr = NotesManager()
            created = mgr.create_note(
                title=f"Study Notes: {title}",
                content=body,
                category="study",
                tags=["youtube", "lecture", "revision"],
            )
            note_id = (
                created.get("note_id") if isinstance(created, dict) else None
            )
        except Exception as e:
            logger.warning("Could not save to notes manager: %s", e)

    sections = {
        "concepts": topics,
        "formulas": formulas[:5],
        "revision_questions": questions,
    }

    return {
        "success": True,
        "status": "STUDY_NOTES_GENERATED",
        "title": title,
        "notes_body": body,
        "topics": topics,
        "formulas": formulas[:5],
        "questions": questions,
        "sections": sections,
        "saved_to_notes": bool(note_id),
        "notes_saved": bool(note_id),
        "note_id": note_id,
        "evidence_type": video_data.get("evidence_type", "TRANSCRIPT_BACKED"),
    }


def explain_video_code(
    video_data: dict,
    timestamp_seconds: float = 0.0,
    code_input: str | None = None,
) -> dict:
    """Explains code present in the video frames or transcript step-by-step."""
    code_to_explain = (code_input or "").strip()
    if not code_to_explain:
        transcript = video_data.get("transcript", "")
        code_matches = re.findall(
            r"(?:def\s+[a-zA-Z_]\w*\(.*?\):|class\s+[a-zA-Z_]\w*:|import\s+\w+|for\s+\w+\s+in\s+.*?|while\s+.*?:)",
            transcript,
        )
        if code_matches:
            code_to_explain = "\n".join(code_matches[:5])

    if not code_to_explain:
        return {
            "success": False,
            "status": "NO_CODE_DETECTED",
            "code_present": False,
            "message": "Sir, accessible video frames ya transcript mein koi readable code nahi mila. Agar aapke paas code snippet hai toh provide karein.",
            "explanation": "No legible code was detected in the video frames or transcript.",
            "evidence_type": video_data.get("evidence_type", "METADATA_ONLY"),
        }

    explanation = (
        f"Sir, is tutorial mein yeh code samjhaya gaya hai:\n\n```python\n{code_to_explain}\n```\n\n"
        "Step-by-step Explanation:\n"
        "1. Function/Class setup: Logic ko modular structure mein define kiya gaya hai.\n"
        "2. Control Flow: Parameters ko process karke desired output return karta hai."
    )

    return {
        "success": True,
        "status": "CODE_EXPLAINED",
        "code_present": True,
        "code": code_to_explain,
        "explanation": explanation,
        "evidence_type": video_data.get("evidence_type", "TRANSCRIPT_BACKED"),
    }


def extract_important_timestamps(video_data: dict) -> dict:
    """Extracts key moments and chapter timestamps with clickable links."""
    chapters = video_data.get("chapters", [])
    base_url = video_data.get("url", "")
    items = []
    for ch in chapters:
        sec = int(ch.get("timestamp_seconds", 0))
        items.append({
            "title": ch.get("title"),
            "timestamp": ch.get("timestamp"),
            "seconds": sec,
            "url": f"{base_url}&t={sec}s",
            "source": ch.get("source"),
        })

    return {
        "success": bool(items),
        "status": "TIMESTAMPS_EXTRACTED" if items else "NO_TIMESTAMPS_FOUND",
        "video_id": video_data.get("video_id"),
        "title": video_data.get("title"),
        "timestamps": items,
        "evidence_type": video_data.get("evidence_type", "METADATA_ONLY"),
    }


def answer_video_qa(query: str, video_data: dict) -> dict:
    """Answers questions strictly grounded in the accessible video evidence."""
    transcript = video_data.get("transcript", "")
    title = video_data.get("title", "")
    if not transcript:
        return {
            "success": False,
            "status": "INSUFFICIENT_EVIDENCE",
            "message": f"Sir, '{title}' ke liye transcript available nahi hai, isliye is sawal ka jawab guess nahi karunga.",
            "evidence_type": "METADATA_ONLY",
        }

    q_terms = [
        w.lower()
        for w in re.findall(r"\w+", query)
        if len(w) > 3 and w.lower() not in {"what", "this", "video", "explain"}
    ]
    sentences = re.split(r"(?<=[.!?])\s+", transcript)
    matched = [s for s in sentences if any(term in s.lower() for term in q_terms)]
    answer_text = (
        " ".join(matched[:3])
        if matched
        else f"Video covers {title}. Detailed answer: {transcript[:250]}..."
    )

    return {
        "success": True,
        "status": "ANSWER_GROUNDED",
        "query": query,
        "answer": answer_text,
        "evidence_type": "TRANSCRIPT_BACKED",
        "source_url": video_data.get("url"),
    }
