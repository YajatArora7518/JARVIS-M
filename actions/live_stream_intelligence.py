"""Phase 6 — Real-Time Live Stream Intelligence for J.A.R.V.I.S.

Provides live-stream detection, YouTube Live / Twitch monitoring,
live-chat intelligence, visual frame capture from live streams,
rolling timeline, highlight detection, and event pipeline.

All stream content is treated as untrusted and sanitized.
No new tools added — routed through existing ``youtube_video`` dispatcher.
"""
from __future__ import annotations

import asyncio
import collections
import hashlib
import json
import logging
import os
import re
import tempfile
import time
import threading
from datetime import datetime, timezone
from enum import Enum, auto
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional
from urllib.parse import parse_qs, urlsplit

from actions.browser_intelligence import sanitize_web_content
from actions.youtube_intelligence import _clean, parse_timestamp_seconds

logger = logging.getLogger("JARVIS.LiveStreamIntelligence")

try:
    import requests as _requests
except ImportError:  # pragma: no cover
    _requests = None

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

# ── ENUMS ────────────────────────────────────────────────────────────────────

class StreamPlatform(Enum):
    YOUTUBE = "youtube"
    TWITCH = "twitch"
    UNKNOWN = "unknown"

class StreamStatus(Enum):
    LIVE = "LIVE"
    UPCOMING = "UPCOMING"
    ENDED = "ENDED"
    OFFLINE = "OFFLINE"
    UNKNOWN = "UNKNOWN"

class LiveEventType(Enum):
    STREAM_STARTED = auto()
    STREAM_ENDED = auto()
    CHAT_MESSAGE = auto()
    IMPORTANT_EVENT = auto()
    VISUAL_OBSERVATION = auto()
    AUDIO_OBSERVATION = auto()
    CONNECTION_LOST = auto()
    CONNECTION_RECOVERED = auto()
    CHAT_HIGHLIGHT = auto()
    CHAT_SPIKE = auto()

# ── PLATFORM DETECTION ───────────────────────────────────────────────────────

def detect_live_stream(url: str) -> dict:
    """Detects platform, extracts stream/channel ID, and checks live status from a URL."""
    if not url or not isinstance(url, str):
        return {
            "success": False,
            "status": "INVALID_URL",
            "platform": StreamPlatform.UNKNOWN.value,
            "stream_status": StreamStatus.UNKNOWN.value,
            "error": "URL must be a non-empty string.",
        }

    url_clean = url.strip()
    try:
        parts = urlsplit(url_clean)
        host = (parts.hostname or "").lower()
    except Exception as exc:
        return {
            "success": False,
            "status": "INVALID_URL",
            "platform": StreamPlatform.UNKNOWN.value,
            "stream_status": StreamStatus.UNKNOWN.value,
            "error": f"Invalid URL: {exc}",
        }

    # YouTube detection
    yt_hosts = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
    if host in yt_hosts:
        from actions.youtube_browser import video_id
        vid = video_id(url_clean)
        result = {
            "success": True,
            "platform": StreamPlatform.YOUTUBE.value,
            "video_id": vid,
            "channel_id": None,
            "url": url_clean,
        }
        # Check live status via page scrape
        live_info = _check_youtube_live_status(vid) if vid else {"stream_status": StreamStatus.UNKNOWN.value}
        result.update(live_info)
        return result

    # Twitch detection
    twitch_hosts = {"twitch.tv", "www.twitch.tv", "m.twitch.tv"}
    if host in twitch_hosts:
        path_parts = [p for p in parts.path.strip("/").split("/") if p]
        channel = path_parts[0] if path_parts else None
        result = {
            "success": bool(channel),
            "platform": StreamPlatform.TWITCH.value,
            "channel": channel,
            "url": url_clean,
        }
        if channel:
            live_info = _check_twitch_live_status(channel)
            result.update(live_info)
        else:
            result["stream_status"] = StreamStatus.UNKNOWN.value
        return result

    return {
        "success": False,
        "status": "UNSUPPORTED_PLATFORM",
        "platform": StreamPlatform.UNKNOWN.value,
        "stream_status": StreamStatus.UNKNOWN.value,
        "url": url_clean,
        "error": f"Platform '{host}' is not supported for live stream monitoring.",
    }


# ── YOUTUBE LIVE ─────────────────────────────────────────────────────────────

def _check_youtube_live_status(video_id: str) -> dict:
    """Scrapes YouTube watch page to detect live broadcast state."""
    if not _requests or not video_id:
        return {"stream_status": StreamStatus.UNKNOWN.value, "status": "CANNOT_CHECK"}

    try:
        resp = _requests.get(
            f"https://www.youtube.com/watch?v={video_id}",
            headers=HEADERS,
            timeout=(5, 12),
        )
        if resp.status_code != 200:
            return {"stream_status": StreamStatus.UNKNOWN.value, "status": "HTTP_ERROR"}

        source = resp.text

        # Detect isLiveBroadcast or liveBroadcastContent
        is_live_broadcast = '"isLiveBroadcast":true' in source or '"isLiveBroadcast": true' in source
        live_content_match = re.search(r'"liveBroadcastContent"\s*:\s*"(\w+)"', source)
        live_content = live_content_match.group(1).lower() if live_content_match else ""

        # Extract liveChatId if present
        live_chat_match = re.search(r'"liveChatId"\s*:\s*"([^"]+)"', source)
        live_chat_id = live_chat_match.group(1) if live_chat_match else None

        # Determine status
        if live_content == "live" or (is_live_broadcast and '"isLiveContent":true' in source):
            stream_status = StreamStatus.LIVE.value
        elif live_content == "upcoming":
            stream_status = StreamStatus.UPCOMING.value
        elif live_content == "none" or not is_live_broadcast:
            stream_status = StreamStatus.ENDED.value if is_live_broadcast else StreamStatus.OFFLINE.value
        else:
            stream_status = StreamStatus.UNKNOWN.value

        # Extract viewer count if live
        viewer_match = re.search(r'"viewCount"\s*:\s*"(\d+)"', source)
        concurrent_viewers = int(viewer_match.group(1)) if viewer_match and stream_status == StreamStatus.LIVE.value else None

        # Extract title
        title_match = re.search(r'"title"\s*:\s*\{\s*"runs"\s*:\s*\[\s*\{\s*"text"\s*:\s*"((?:\\.|[^"\\])*)"', source)
        title = _clean(json.loads(f'"{title_match.group(1)}"')) if title_match else None

        return {
            "stream_status": stream_status,
            "status": f"YOUTUBE_LIVE_{stream_status}",
            "is_live": stream_status == StreamStatus.LIVE.value,
            "live_chat_id": live_chat_id,
            "concurrent_viewers": concurrent_viewers,
            "title": title,
        }
    except Exception as exc:
        logger.warning("YouTube live status check failed: %s", exc)
        return {"stream_status": StreamStatus.UNKNOWN.value, "status": "CHECK_FAILED", "error": str(exc)}


def fetch_youtube_live_metadata(url: str) -> dict:
    """Fetches comprehensive YouTube live stream metadata including chat ID."""
    from actions.youtube_browser import video_id as extract_vid
    vid = extract_vid(url)
    if not vid:
        return {"success": False, "status": "INVALID_URL", "error": "Valid YouTube URL required."}

    live_info = _check_youtube_live_status(vid)
    return {
        "success": True,
        "video_id": vid,
        "url": f"https://www.youtube.com/watch?v={vid}",
        "platform": StreamPlatform.YOUTUBE.value,
        **live_info,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }


def poll_youtube_live_chat(
    live_chat_id: str,
    page_token: Optional[str] = None,
    api_key: Optional[str] = None,
) -> dict:
    """Polls YouTube Live Chat Messages API for new messages.

    Requires a YouTube Data API v3 key.
    Returns messages and next page token for continuation.
    """
    if not _requests:
        return {"success": False, "status": "REQUESTS_UNAVAILABLE"}
    if not live_chat_id:
        return {"success": False, "status": "NO_CHAT_ID", "error": "liveChatId is required."}

    # Try to get API key
    key = api_key
    if not key:
        try:
            from config import get_api_key
            keys_path = Path(__file__).resolve().parent.parent / "config" / "api_keys.json"
            if keys_path.is_file():
                data = json.loads(keys_path.read_text(encoding="utf-8"))
                key = data.get("youtube_data_api_key") or data.get("youtube_api_key")
        except Exception:
            pass

    if not key:
        return {
            "success": False,
            "status": "NO_API_KEY",
            "error": "YouTube Data API key not configured. Set 'youtube_data_api_key' in api_keys.json.",
            "messages": [],
        }

    params = {
        "liveChatId": live_chat_id,
        "part": "snippet,authorDetails",
        "maxResults": 200,
        "key": key,
    }
    if page_token:
        params["pageToken"] = page_token

    try:
        resp = _requests.get(
            "https://www.googleapis.com/youtube/v3/liveChat/messages",
            params=params,
            timeout=10,
        )
        if resp.status_code == 403:
            return {"success": False, "status": "API_QUOTA_EXCEEDED", "error": "YouTube API quota exceeded."}
        if resp.status_code != 200:
            return {"success": False, "status": "API_ERROR", "http_status": resp.status_code}

        data = resp.json()
        messages = []
        for item in data.get("items", []):
            snippet = item.get("snippet", {})
            author = item.get("authorDetails", {})
            msg_text = _clean(snippet.get("displayMessage", ""))
            messages.append({
                "message_id": item.get("id", ""),
                "author": _clean(author.get("displayName", "")),
                "author_channel_id": author.get("channelId", ""),
                "is_moderator": author.get("isChatModerator", False),
                "is_owner": author.get("isChatOwner", False),
                "text": msg_text,
                "published_at": snippet.get("publishedAt", ""),
                "type": snippet.get("type", "textMessageEvent"),
            })

        return {
            "success": True,
            "status": "CHAT_RETRIEVED",
            "messages": messages,
            "message_count": len(messages),
            "next_page_token": data.get("nextPageToken"),
            "polling_interval_ms": data.get("pollingIntervalMillis", 5000),
            "total_results": data.get("pageInfo", {}).get("totalResults", 0),
        }
    except Exception as exc:
        logger.warning("YouTube live chat poll failed: %s", exc)
        return {"success": False, "status": "POLL_FAILED", "error": str(exc), "messages": []}


# ── TWITCH LIVE ──────────────────────────────────────────────────────────────

def _get_twitch_credentials() -> tuple:
    """Returns (client_id, oauth_token) from api_keys.json if available."""
    try:
        keys_path = Path(__file__).resolve().parent.parent / "config" / "api_keys.json"
        if keys_path.is_file():
            data = json.loads(keys_path.read_text(encoding="utf-8"))
            return (
                data.get("twitch_client_id", ""),
                data.get("twitch_oauth_token", ""),
            )
    except Exception:
        pass
    return ("", "")


def _check_twitch_live_status(channel: str) -> dict:
    """Checks if a Twitch channel is live using Helix API."""
    client_id, oauth_token = _get_twitch_credentials()
    if not client_id or not _requests:
        return {
            "stream_status": StreamStatus.UNKNOWN.value,
            "status": "TWITCH_CREDENTIALS_MISSING",
            "error": "Twitch API credentials not configured.",
        }

    headers = {
        "Client-ID": client_id,
        "Authorization": f"Bearer {oauth_token}",
    }

    try:
        resp = _requests.get(
            f"https://api.twitch.tv/helix/streams?user_login={channel.lower()}",
            headers=headers,
            timeout=10,
        )
        if resp.status_code != 200:
            return {"stream_status": StreamStatus.UNKNOWN.value, "status": "TWITCH_API_ERROR"}

        data = resp.json()
        streams = data.get("data", [])

        if streams:
            stream = streams[0]
            return {
                "stream_status": StreamStatus.LIVE.value,
                "status": "TWITCH_LIVE",
                "is_live": True,
                "title": _clean(stream.get("title", "")),
                "game_name": _clean(stream.get("game_name", "")),
                "viewer_count": stream.get("viewer_count", 0),
                "started_at": stream.get("started_at", ""),
                "stream_id": stream.get("id", ""),
                "language": stream.get("language", ""),
            }
        else:
            return {
                "stream_status": StreamStatus.OFFLINE.value,
                "status": "TWITCH_OFFLINE",
                "is_live": False,
                "channel": channel,
            }
    except Exception as exc:
        logger.warning("Twitch status check failed: %s", exc)
        return {"stream_status": StreamStatus.UNKNOWN.value, "status": "CHECK_FAILED", "error": str(exc)}


def fetch_twitch_stream_status(channel: str) -> dict:
    """Public API: fetch comprehensive Twitch stream status."""
    if not channel or not isinstance(channel, str):
        return {"success": False, "status": "INVALID_CHANNEL", "error": "Channel name required."}

    result = _check_twitch_live_status(channel.strip().lower())
    return {
        "success": result.get("stream_status") != StreamStatus.UNKNOWN.value,
        "platform": StreamPlatform.TWITCH.value,
        "channel": channel.strip().lower(),
        **result,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }


# ── REAL-TIME EVENT PIPELINE ────────────────────────────────────────────────

class LiveEvent:
    """Single event in the live stream pipeline."""

    __slots__ = (
        "source_platform", "stream_id", "timestamp", "event_type",
        "evidence", "confidence", "status", "event_hash",
    )

    def __init__(
        self,
        source_platform: str,
        stream_id: str,
        event_type: LiveEventType,
        evidence: str,
        confidence: float = 1.0,
        status: str = "NEW",
    ):
        self.source_platform = source_platform
        self.stream_id = stream_id
        self.timestamp = datetime.now(timezone.utc).isoformat()
        self.event_type = event_type
        self.evidence = _clean(evidence)
        self.confidence = max(0.0, min(1.0, confidence))
        self.status = status
        self.event_hash = self._compute_hash()

    def _compute_hash(self) -> str:
        payload = f"{self.stream_id}|{self.event_type.name}|{self.timestamp}|{self.evidence}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    def to_dict(self) -> dict:
        return {
            "source_platform": self.source_platform,
            "stream_id": self.stream_id,
            "timestamp": self.timestamp,
            "event_type": self.event_type.name,
            "evidence": self.evidence,
            "confidence": self.confidence,
            "status": self.status,
            "event_hash": self.event_hash,
        }


class LiveEventPipeline:
    """Bounded, deduplicated event pipeline for live stream monitoring."""

    def __init__(self, max_events: int = 500):
        self.max_events = max(50, min(5000, max_events))
        self._events: Deque[LiveEvent] = collections.deque(maxlen=self.max_events)
        self._seen_hashes: set = set()
        self._lock = threading.Lock()

    def push(self, event: LiveEvent) -> bool:
        """Adds event if not a duplicate. Returns True if added."""
        with self._lock:
            if event.event_hash in self._seen_hashes:
                return False
            self._events.append(event)
            self._seen_hashes.add(event.event_hash)
            # Prune seen hashes if too large
            if len(self._seen_hashes) > self.max_events * 2:
                active_hashes = {e.event_hash for e in self._events}
                self._seen_hashes = active_hashes
            return True

    def recent(self, count: int = 20) -> list[dict]:
        """Returns the most recent events."""
        with self._lock:
            items = list(self._events)[-count:]
        return [e.to_dict() for e in items]

    def by_type(self, event_type: LiveEventType, count: int = 20) -> list[dict]:
        """Filter events by type."""
        with self._lock:
            filtered = [e for e in self._events if e.event_type == event_type][-count:]
        return [e.to_dict() for e in filtered]

    def clear(self):
        with self._lock:
            self._events.clear()
            self._seen_hashes.clear()

    @property
    def size(self) -> int:
        return len(self._events)

    def stats(self) -> dict:
        with self._lock:
            type_counts = {}
            for e in self._events:
                name = e.event_type.name
                type_counts[name] = type_counts.get(name, 0) + 1
        return {
            "total_events": len(self._events),
            "max_events": self.max_events,
            "event_types": type_counts,
        }


# ── LIVE STREAM MONITOR ─────────────────────────────────────────────────────

class LiveStreamMonitor:
    """Manages active monitoring sessions with bounded resources.

    Usage is opt-in only — monitoring starts only on explicit user command.
    """

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._sessions: Dict[str, dict] = {}  # stream_id -> session info
        self._pipeline = LiveEventPipeline(max_events=1000)
        self._max_sessions = 3
        self._initialized = True

    @property
    def pipeline(self) -> LiveEventPipeline:
        return self._pipeline

    def start_session(self, stream_id: str, platform: str, url: str, **kwargs) -> dict:
        """Registers a new monitoring session."""
        if len(self._sessions) >= self._max_sessions:
            return {
                "success": False,
                "status": "MAX_SESSIONS_REACHED",
                "error": f"Maximum {self._max_sessions} concurrent streams supported.",
                "active_sessions": list(self._sessions.keys()),
            }

        if stream_id in self._sessions:
            return {
                "success": True,
                "status": "ALREADY_MONITORING",
                "stream_id": stream_id,
                "session": self._sessions[stream_id],
            }

        session = {
            "stream_id": stream_id,
            "platform": platform,
            "url": url,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "status": "ACTIVE",
            "chat_page_token": None,
            "frames_captured": 0,
            "messages_processed": 0,
            **kwargs,
        }
        self._sessions[stream_id] = session

        self._pipeline.push(LiveEvent(
            source_platform=platform,
            stream_id=stream_id,
            event_type=LiveEventType.STREAM_STARTED,
            evidence=f"Monitoring started for {url}",
        ))

        return {"success": True, "status": "MONITORING_STARTED", "session": session}

    def stop_session(self, stream_id: str) -> dict:
        """Stops monitoring a stream."""
        if stream_id not in self._sessions:
            return {"success": False, "status": "SESSION_NOT_FOUND", "stream_id": stream_id}

        session = self._sessions.pop(stream_id)
        session["status"] = "STOPPED"
        session["stopped_at"] = datetime.now(timezone.utc).isoformat()

        self._pipeline.push(LiveEvent(
            source_platform=session["platform"],
            stream_id=stream_id,
            event_type=LiveEventType.STREAM_ENDED,
            evidence=f"Monitoring stopped for {session['url']}",
        ))

        return {"success": True, "status": "MONITORING_STOPPED", "session": session}

    def stop_all(self) -> dict:
        """Stops all monitoring sessions."""
        stopped = []
        for sid in list(self._sessions.keys()):
            result = self.stop_session(sid)
            stopped.append(result)
        return {"success": True, "stopped": stopped, "active_count": 0}

    def get_session(self, stream_id: str) -> Optional[dict]:
        return self._sessions.get(stream_id)

    def list_sessions(self) -> dict:
        return {
            "success": True,
            "active_count": len(self._sessions),
            "max_sessions": self._max_sessions,
            "sessions": list(self._sessions.values()),
        }

    def update_session(self, stream_id: str, **kwargs):
        """Update session metadata (e.g., chat_page_token, counters)."""
        if stream_id in self._sessions:
            self._sessions[stream_id].update(kwargs)


# ── LIVE CHAT INTELLIGENCE ──────────────────────────────────────────────────

def analyze_chat_window(
    messages: list[dict],
    window_minutes: float = 5.0,
) -> dict:
    """Analyzes a window of live chat messages for topics, questions, and spam."""
    if not messages:
        return {
            "success": False,
            "status": "NO_MESSAGES",
            "topics": [],
            "questions": [],
            "spam_ratio": 0.0,
        }

    # Extract text
    texts = [_clean(m.get("text", "")) for m in messages if m.get("text")]
    total = len(texts)
    if total == 0:
        return {"success": False, "status": "EMPTY_MESSAGES", "topics": [], "questions": []}

    # Spam detection: messages with excessive caps, repeated characters, or very short
    spam_count = 0
    questions = []
    word_freq: Dict[str, int] = {}

    for text in texts:
        low = text.lower()
        # Spam heuristics
        if len(text) < 3 or text == text.upper() and len(text) > 10:
            spam_count += 1
            continue
        if re.fullmatch(r"(.)\1{4,}", text):
            spam_count += 1
            continue

        # Question detection
        if "?" in text or re.search(r"\b(how|what|when|where|why|kya|kaise|kab|kahan|kyun)\b", low):
            questions.append(text[:200])

        # Word frequency for topics
        words = re.findall(r"\b[a-zA-Z\u0900-\u097F]{3,}\b", low)
        for w in words:
            if w not in {"the", "and", "for", "are", "this", "that", "with", "from", "hai", "aur", "nahi"}:
                word_freq[w] = word_freq.get(w, 0) + 1

    # Top topics by frequency
    topics = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)[:10]
    topic_list = [{"term": t, "count": c} for t, c in topics]

    # Unique questions (deduplicated)
    seen_q = set()
    unique_questions = []
    for q in questions:
        q_lower = q.lower().strip()
        if q_lower not in seen_q:
            seen_q.add(q_lower)
            unique_questions.append(q)
        if len(unique_questions) >= 10:
            break

    return {
        "success": True,
        "status": "CHAT_ANALYZED",
        "total_messages": total,
        "window_minutes": window_minutes,
        "topics": topic_list,
        "questions": unique_questions,
        "question_count": len(unique_questions),
        "spam_ratio": round(spam_count / max(total, 1), 3),
        "spam_count": spam_count,
    }


def detect_chat_highlights(
    messages: list[dict],
    spike_threshold: float = 2.0,
    window_seconds: float = 30.0,
) -> dict:
    """Detects activity spikes, repeated questions, and announcements in chat."""
    if not messages:
        return {"success": False, "status": "NO_MESSAGES", "highlights": []}

    highlights = []

    # Group messages by time buckets
    buckets: Dict[int, list] = {}
    for msg in messages:
        ts = msg.get("published_at", "")
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            bucket = int(dt.timestamp() / window_seconds)
        except (ValueError, TypeError):
            bucket = 0
        buckets.setdefault(bucket, []).append(msg)

    if not buckets:
        return {"success": False, "status": "NO_MESSAGES", "highlights": []}

    avg_per_bucket = sum(len(v) for v in buckets.values()) / max(len(buckets), 1)

    # Detect spikes
    for bucket_id, msgs in buckets.items():
        if len(msgs) > avg_per_bucket * spike_threshold and len(msgs) >= 5:
            sample_texts = [_clean(m.get("text", ""))[:100] for m in msgs[:5]]
            highlights.append({
                "type": "CHAT_SPIKE",
                "message_count": len(msgs),
                "average": round(avg_per_bucket, 1),
                "sample_messages": sample_texts,
                "confidence": min(1.0, len(msgs) / max(avg_per_bucket * 3, 1)),
            })

    # Detect repeated questions (same question asked by different users)
    question_counts: Dict[str, int] = {}
    for msg in messages:
        text = msg.get("text", "").strip().lower()
        if "?" in text and len(text) > 10:
            # Normalize
            normalized = re.sub(r"\s+", " ", text)
            question_counts[normalized] = question_counts.get(normalized, 0) + 1

    for q, count in question_counts.items():
        if count >= 3:
            highlights.append({
                "type": "REPEATED_QUESTION",
                "question": _clean(q)[:200],
                "repeat_count": count,
                "confidence": min(1.0, count / 10.0),
            })

    # Detect moderator/owner announcements
    for msg in messages:
        if msg.get("is_moderator") or msg.get("is_owner"):
            text = msg.get("text", "").strip()
            if len(text) > 20:  # Only meaningful announcements
                highlights.append({
                    "type": "ANNOUNCEMENT",
                    "author": _clean(msg.get("author", "")),
                    "text": _clean(text)[:300],
                    "is_owner": msg.get("is_owner", False),
                    "confidence": 0.9 if msg.get("is_owner") else 0.7,
                })

    return {
        "success": True,
        "status": "HIGHLIGHTS_DETECTED" if highlights else "NO_HIGHLIGHTS",
        "total_messages": len(messages),
        "highlight_count": len(highlights),
        "highlights": highlights[:20],
    }


# ── ROLLING TIMELINE ────────────────────────────────────────────────────────

def build_rolling_timeline(
    events: list[dict],
    window_minutes: float = 10.0,
) -> dict:
    """Creates a timeline from recent live events within a rolling window."""
    if not events:
        return {
            "success": False,
            "status": "NO_EVENTS",
            "moments": [],
            "window_minutes": window_minutes,
        }

    now = datetime.now(timezone.utc)
    cutoff_seconds = window_minutes * 60

    # Filter events within window
    recent = []
    for ev in events:
        ts = ev.get("timestamp", "")
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            age = (now - dt).total_seconds()
            if age <= cutoff_seconds:
                recent.append({**ev, "_age_seconds": age})
        except (ValueError, TypeError):
            recent.append({**ev, "_age_seconds": 0})

    if not recent:
        return {
            "success": True,
            "status": "WINDOW_EMPTY",
            "moments": [],
            "window_minutes": window_minutes,
            "message": f"No events in the last {window_minutes} minutes.",
        }

    # Build moments sorted by time
    moments = []
    for ev in sorted(recent, key=lambda x: x.get("timestamp", "")):
        moments.append({
            "timestamp": ev.get("timestamp", ""),
            "event_type": ev.get("event_type", ""),
            "evidence": ev.get("evidence", ""),
            "confidence": ev.get("confidence", 1.0),
            "source_platform": ev.get("source_platform", ""),
        })

    return {
        "success": True,
        "status": "ROLLING_TIMELINE_BUILT",
        "total_moments": len(moments),
        "window_minutes": window_minutes,
        "moments": moments,
    }


def summarize_rolling_window(
    timeline: dict,
    minutes: float = 5.0,
) -> dict:
    """Generates a natural Hinglish summary of recent live events."""
    moments = timeline.get("moments", [])
    if not moments:
        return {
            "success": False,
            "status": "NOTHING_TO_SUMMARIZE",
            "summary": f"Sir, pichhle {int(minutes)} minute mein koi notable activity nahi hui.",
        }

    event_types = {}
    for m in moments:
        et = m.get("event_type", "UNKNOWN")
        event_types[et] = event_types.get(et, 0) + 1

    parts = []
    total = len(moments)
    parts.append(f"Sir, pichhle {int(minutes)} minute mein {total} events recorded hue")

    if "CHAT_MESSAGE" in event_types:
        parts.append(f"{event_types['CHAT_MESSAGE']} chat messages aaye")
    if "VISUAL_OBSERVATION" in event_types:
        parts.append(f"{event_types['VISUAL_OBSERVATION']} visual observations mile")
    if "CHAT_SPIKE" in event_types or "CHAT_HIGHLIGHT" in event_types:
        parts.append("chat mein activity spike detect hua")
    if "STREAM_ENDED" in event_types:
        parts.append("stream end ho gaya hai")
    if "CONNECTION_LOST" in event_types:
        parts.append("connection temporarily lost hua tha")

    summary = ". ".join(parts) + "."

    return {
        "success": True,
        "status": "SUMMARY_GENERATED",
        "summary": summary,
        "window_minutes": minutes,
        "event_counts": event_types,
        "total_events": total,
    }


# ── HIGHLIGHT DETECTION (MULTI-SIGNAL) ──────────────────────────────────────

def detect_stream_highlights(
    chat_messages: list[dict] | None = None,
    visual_events: list[dict] | None = None,
    pipeline_events: list[dict] | None = None,
) -> dict:
    """Detects highlights using chat spikes, visual changes, and announcements."""
    highlights = []

    # Chat-based highlights
    if chat_messages:
        chat_result = detect_chat_highlights(chat_messages)
        for h in chat_result.get("highlights", []):
            highlights.append({**h, "source": "chat"})

    # Visual-event highlights (significant scene changes)
    if visual_events:
        for ve in visual_events:
            if ve.get("confidence", 0) > 0.7:
                highlights.append({
                    "type": "VISUAL_CHANGE",
                    "evidence": ve.get("evidence", ""),
                    "confidence": ve.get("confidence", 0.8),
                    "timestamp": ve.get("timestamp", ""),
                    "source": "visual",
                })

    # Pipeline event highlights
    if pipeline_events:
        for pe in pipeline_events:
            if pe.get("event_type") in {"IMPORTANT_EVENT", "CHAT_SPIKE"}:
                highlights.append({
                    "type": pe.get("event_type", "IMPORTANT_EVENT"),
                    "evidence": pe.get("evidence", ""),
                    "confidence": pe.get("confidence", 0.8),
                    "timestamp": pe.get("timestamp", ""),
                    "source": "pipeline",
                })

    # Sort by confidence
    highlights.sort(key=lambda h: h.get("confidence", 0), reverse=True)

    return {
        "success": bool(highlights),
        "status": "HIGHLIGHTS_FOUND" if highlights else "NO_HIGHLIGHTS",
        "highlight_count": len(highlights),
        "highlights": highlights[:20],
    }


# ── LIVE VISUAL FRAME CAPTURE ───────────────────────────────────────────────

async def capture_live_browser_frame(
    page,
    stream_id: str = "",
) -> dict:
    """Captures a screenshot of the browser <video> element for live stream analysis.

    Requires an already-open Playwright page with a visible video element.
    """
    try:
        video_loc = page.locator("video").first
        if await page.locator("video").count() == 0:
            return {
                "success": False,
                "status": "VISUAL_UNAVAILABLE",
                "error": "No video element found on the page.",
            }

        # Get current video state
        state = await video_loc.evaluate(
            "(el) => ({currentTime: el.currentTime, duration: el.duration, paused: el.paused, readyState: el.readyState})"
        )

        output = os.path.join(
            tempfile.gettempdir(),
            f"jarvis_live_frame_{stream_id}_{int(time.time() * 1000)}.png",
        )
        await video_loc.screenshot(path=output, animations="disabled")

        return {
            "success": True,
            "status": "LIVE_FRAME_CAPTURED",
            "frame_path": output,
            "stream_id": stream_id,
            "video_time": state.get("currentTime"),
            "video_paused": state.get("paused"),
            "source": "live browser video element screenshot",
            "evidence_type": "VISUAL_OBSERVED",
        }
    except Exception as exc:
        logger.warning("Live frame capture failed: %s", exc)
        return {
            "success": False,
            "status": "VISUAL_UNAVAILABLE",
            "error": str(exc),
            "evidence_type": "NO_CONTENT_AVAILABLE",
        }


def capture_live_frame_sync(stream_id: str = "") -> dict:
    """Synchronous wrapper for live frame capture via existing browser session."""
    try:
        from actions.browser_automation import browser_automation_engine as engine

        async def _capture():
            page = await engine.get_existing_page(0)
            return await capture_live_browser_frame(page, stream_id)

        return engine.run(_capture(), timeout=15)
    except Exception as exc:
        return {
            "success": False,
            "status": "VISUAL_UNAVAILABLE",
            "error": str(exc),
        }


# ── LIVE AUDIO/SPEECH INTELLIGENCE ──────────────────────────────────────────

def process_live_speech_segment(
    audio_text: str,
    stream_id: str = "",
    timestamp: str = "",
) -> dict:
    """Processes a speech transcription segment from a live stream.

    This handles speech-to-text output from Gemini or Whisper.
    Strictly separated from JARVIS's own microphone/Gemini Live audio.
    """
    if not audio_text:
        return {
            "success": False,
            "status": "NO_AUDIO_TEXT",
        }

    cleaned = _clean(audio_text)
    return {
        "success": True,
        "status": "SPEECH_PROCESSED",
        "stream_id": stream_id,
        "timestamp": timestamp or datetime.now(timezone.utc).isoformat(),
        "text": cleaned,
        "word_count": len(cleaned.split()),
        "evidence_type": "AUDIO_OBSERVED",
    }


def summarize_speech_window(
    segments: list[dict],
    window_minutes: float = 5.0,
) -> dict:
    """Creates a rolling summary from recent speech segments."""
    if not segments:
        return {
            "success": False,
            "status": "NO_SEGMENTS",
            "summary": "No speech segments available.",
        }

    texts = [_clean(s.get("text", "")) for s in segments if s.get("text")]
    combined = " ".join(texts)

    # Simple extractive summary: take first and last significant sentences
    sentences = [s.strip() for s in re.split(r"[.!?]+", combined) if len(s.strip()) > 20]
    if sentences:
        summary_parts = sentences[:3] + (sentences[-2:] if len(sentences) > 5 else [])
        summary = ". ".join(dict.fromkeys(summary_parts)) + "."
    else:
        summary = combined[:500]

    return {
        "success": True,
        "status": "SPEECH_SUMMARIZED",
        "summary": summary,
        "total_segments": len(segments),
        "total_words": len(combined.split()),
        "window_minutes": window_minutes,
    }


# ── RESOURCE MANAGEMENT ─────────────────────────────────────────────────────

def cleanup_live_frames(max_age_seconds: int = 3600):
    """Removes old live stream frame captures from temp directory."""
    temp_dir = Path(tempfile.gettempdir())
    cleaned = 0
    now = time.time()

    for f in temp_dir.glob("jarvis_live_frame_*.png"):
        try:
            if now - f.stat().st_mtime > max_age_seconds:
                f.unlink()
                cleaned += 1
        except Exception:
            pass

    return {"cleaned": cleaned}


# ── MAIN DISPATCHER ─────────────────────────────────────────────────────────

def live_stream_action(parameters: dict, **kwargs) -> dict:
    """Main entry point for all live stream intelligence actions.

    Called from youtube_video dispatcher — no new tools added.
    """
    params = parameters or {}
    action = params.get("action", "live_status").lower().strip()

    try:
        if action == "live_status":
            url = params.get("url", "")
            if url:
                return detect_live_stream(url)
            channel = params.get("channel", "")
            if channel:
                return fetch_twitch_stream_status(channel)
            return {"success": False, "status": "URL_OR_CHANNEL_REQUIRED"}

        if action == "live_metadata":
            return fetch_youtube_live_metadata(params.get("url", ""))

        if action == "live_chat":
            return poll_youtube_live_chat(
                live_chat_id=params.get("live_chat_id", ""),
                page_token=params.get("page_token"),
                api_key=params.get("api_key"),
            )

        if action == "start_monitoring":
            monitor = LiveStreamMonitor()
            url = params.get("url", "")
            detection = detect_live_stream(url)
            platform = detection.get("platform", StreamPlatform.UNKNOWN.value)
            stream_id = detection.get("video_id") or detection.get("channel") or url
            return monitor.start_session(
                stream_id=stream_id,
                platform=platform,
                url=url,
                live_chat_id=detection.get("live_chat_id"),
            )

        if action == "stop_monitoring":
            monitor = LiveStreamMonitor()
            stream_id = params.get("stream_id", "")
            if stream_id:
                return monitor.stop_session(stream_id)
            return monitor.stop_all()

        if action == "monitoring_status":
            return LiveStreamMonitor().list_sessions()

        if action == "chat_analysis":
            messages = params.get("messages", [])
            return analyze_chat_window(messages, params.get("window_minutes", 5.0))

        if action == "chat_highlights":
            messages = params.get("messages", [])
            return detect_chat_highlights(messages)

        if action in {"live_summary", "live_rolling_summary"}:
            monitor = LiveStreamMonitor()
            minutes = params.get("minutes", 5.0)
            events = monitor.pipeline.recent(100)
            timeline = build_rolling_timeline(events, minutes)
            return summarize_rolling_window(timeline, minutes)

        if action == "live_timeline":
            monitor = LiveStreamMonitor()
            minutes = params.get("minutes", 10.0)
            events = monitor.pipeline.recent(200)
            return build_rolling_timeline(events, minutes)

        if action == "live_highlights":
            return detect_stream_highlights(
                chat_messages=params.get("chat_messages"),
                visual_events=params.get("visual_events"),
                pipeline_events=params.get("pipeline_events"),
            )

        if action == "capture_live_frame":
            return capture_live_frame_sync(params.get("stream_id", ""))

        if action == "speech_process":
            return process_live_speech_segment(
                audio_text=params.get("audio_text", ""),
                stream_id=params.get("stream_id", ""),
            )

        if action == "speech_summary":
            return summarize_speech_window(
                segments=params.get("segments", []),
                window_minutes=params.get("window_minutes", 5.0),
            )

        if action == "pipeline_stats":
            return LiveStreamMonitor().pipeline.stats()

        if action == "pipeline_events":
            count = params.get("count", 20)
            event_type = params.get("event_type")
            monitor = LiveStreamMonitor()
            if event_type:
                try:
                    et = LiveEventType[event_type.upper()]
                    return {"success": True, "events": monitor.pipeline.by_type(et, count)}
                except KeyError:
                    return {"success": False, "error": f"Unknown event type: {event_type}"}
            return {"success": True, "events": monitor.pipeline.recent(count)}

        if action == "cleanup_frames":
            return cleanup_live_frames(params.get("max_age_seconds", 3600))

        return {
            "success": False,
            "status": "UNKNOWN_LIVE_ACTION",
            "error": f"Unknown live stream action: '{action}'",
            "available_actions": [
                "live_status", "live_metadata", "live_chat",
                "start_monitoring", "stop_monitoring", "monitoring_status",
                "chat_analysis", "chat_highlights",
                "live_summary", "live_rolling_summary", "live_timeline",
                "live_highlights", "capture_live_frame",
                "speech_process", "speech_summary",
                "pipeline_stats", "pipeline_events", "cleanup_frames",
            ],
        }

    except Exception as exc:
        logger.error("Live stream action '%s' failed: %s", action, exc)
        return {
            "success": False,
            "status": "LIVE_STREAM_ERROR",
            "action": action,
            "error": str(exc),
        }
