"""core/logging_utils.py
UTF-8 and handle-safe logging configuration for Windows GUI / frozen builds.

Prevents Python `--- Logging error ---` tracebacks caused by cp1252 console
codepages rejecting Unicode/emoji log messages or closed/detached standard
handles under `hide_console='hide-early'` / background worker threads.
"""

from __future__ import annotations

import logging
import sys
from typing import Optional, TextIO


def _reconfigure_utf8_stream(stream: Optional[TextIO]) -> Optional[TextIO]:
    """Reconfigure writable text streams to UTF-8 with `errors='replace'` when supported."""
    if stream is None:
        return None
    if hasattr(stream, "reconfigure"):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    return stream


def _encode_safe_for_stream(text: str, stream: TextIO) -> str:
    """Return text safely encodable by `stream` without raising UnicodeEncodeError."""
    enc = getattr(stream, "encoding", None) or "utf-8"
    if enc.lower().replace("-", "") == "utf8":
        return text
    try:
        return text.encode(enc, errors="replace").decode(enc, errors="replace")
    except Exception:
        return text.encode("ascii", errors="replace").decode("ascii", errors="replace")


class SafeStreamHandler(logging.StreamHandler):
    """StreamHandler resilient to cp1252 streams and closed/detached GUI handles."""

    def emit(self, record: logging.LogRecord) -> None:
        stream = self.stream
        if stream is None:
            return
        if getattr(stream, "closed", False):
            return
        try:
            msg = self.format(record)
            msg = _encode_safe_for_stream(msg, stream)
            stream.write(msg + self.terminator)
            self.flush()
        except RecursionError:
            raise
        except (UnicodeEncodeError, ValueError, OSError):
            # Ignore encoding/closed-handle errors from detached console handles during GUI/shutdown.
            return
        except Exception:
            self.handleError(record)


def configure_safe_logging(level: int = logging.INFO) -> None:
    """Ensure stdout/stderr are UTF-8 where possible and upgrade root StreamHandlers cleanly."""
    _reconfigure_utf8_stream(getattr(sys, "stdout", None))
    _reconfigure_utf8_stream(getattr(sys, "stderr", None))

    root = logging.getLogger()
    if root.level == logging.NOTSET:
        root.setLevel(level)

    target_stream = getattr(sys, "stderr", None) or getattr(sys, "stdout", None)
    upgraded = False
    new_handlers = []
    for h in list(root.handlers):
        if type(h) is logging.StreamHandler:
            s = _reconfigure_utf8_stream(getattr(h, "stream", None)) or target_stream
            safe = SafeStreamHandler(s)
            safe.setLevel(h.level)
            if h.formatter is not None:
                safe.setFormatter(h.formatter)
            for f in getattr(h, "filters", ()):
                safe.addFilter(f)
            new_handlers.append(safe)
            upgraded = True
        else:
            if isinstance(h, SafeStreamHandler):
                upgraded = True
            new_handlers.append(h)

    if upgraded:
        root.handlers[:] = new_handlers
    elif not root.handlers:
        handler = SafeStreamHandler(target_stream)
        handler.setFormatter(logging.Formatter("%(levelname)s:%(name)s:%(message)s"))
        root.addHandler(handler)
