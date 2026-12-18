"""Context-local request trace ID propagation across JARVIS modules."""
from __future__ import annotations

import contextvars
import uuid
from contextlib import contextmanager
from typing import Iterator, Optional

_CURRENT_TRACE_ID: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "jarvis_trace_id", default=None
)


def new_trace_id(prefix: str = "TRC") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


def get_trace_id() -> Optional[str]:
    return _CURRENT_TRACE_ID.get()


def set_trace_id(trace_id: Optional[str]) -> contextvars.Token:
    return _CURRENT_TRACE_ID.set(trace_id)


@contextmanager
def trace_scope(trace_id: Optional[str] = None) -> Iterator[str]:
    tid = trace_id or get_trace_id() or new_trace_id()
    token = _CURRENT_TRACE_ID.set(tid)
    try:
        yield tid
    finally:
        _CURRENT_TRACE_ID.reset(token)
