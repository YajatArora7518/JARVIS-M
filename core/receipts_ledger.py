# core/receipts_ledger.py
"""Execution Receipts Ledger, Concurrency Mutex & Idempotency Controller for J.A.R.V.I.S.

Maintains durable records of every tool execution, prevents duplicate replays
of consequential operations (WhatsApp messages/calls, destructive filesystem ops),
and enforces concurrency locks across worker threads.
"""

import os
import time
import uuid
import logging
import threading
from core.user_storage import profile_root
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Dict, Any, Optional, List, Set

from core.storage_security import atomic_write_json, safe_read_json
from core.runtime_supervisor import redact_secrets

logger = logging.getLogger("JARVIS.ReceiptsLedger")

BASE_DIR = Path(__file__).resolve().parent.parent
RECEIPTS_FILE = profile_root() / "events" / "execution_receipts.json"


class ToolExecutionState:
    REQUESTED = "REQUESTED"
    VALIDATED = "VALIDATED"
    AUTHORIZED = "AUTHORIZED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"
    CANCELLED = "CANCELLED"


# Consequential tools that must have concurrency mutex and strict idempotency
CONSEQUENTIAL_TOOLS: Set[str] = {
    "whatsapp",
    "whatsapp_send_message",
    "whatsapp_reply",
    "whatsapp_voice_call",
    "whatsapp_video_call",
    "send_message",
    "make_call",
    "send_sms",
    "windows_system_controller",
    "file_controller",
    "windows_service_control",
    "run_script",
}


@dataclass
class ExecutionReceipt:
    op_id: str
    tool_name: str
    parameters: Dict[str, Any]
    status: str
    start_time: float
    end_time: Optional[float] = None
    duration_ms: float = 0.0
    outcome: Optional[str] = None
    error: Optional[str] = None
    verified: bool = False
    consequential: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "op_id": self.op_id,
            "tool_name": self.tool_name,
            "parameters": self.parameters,
            "status": self.status,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_ms": round(self.duration_ms, 2),
            "outcome": self.outcome,
            "error": self.error,
            "verified": self.verified,
            "consequential": self.consequential,
        }


class ReceiptsLedger:
    """Singleton Receipts Ledger & Concurrency Coordinator."""
    _instance: Optional['ReceiptsLedger'] = None
    _init_lock = threading.Lock()

    def __new__(cls):
        with cls._init_lock:
            if cls._instance is None:
                cls._instance = super(ReceiptsLedger, cls).__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self, max_in_memory: int = 500, dedup_window_sec: float = 15.0):
        if getattr(self, "_initialized", False):
            return
        self._lock = threading.RLock()
        self.max_in_memory = max_in_memory
        self.dedup_window_sec = dedup_window_sec
        self._receipts: Dict[str, ExecutionReceipt] = {}
        # Mutex locks per tool category to serialize consequential executions
        self._category_locks: Dict[str, threading.Lock] = {
            "whatsapp": threading.Lock(),
            "telephony": threading.Lock(),
            "filesystem": threading.Lock(),
            "system_power": threading.Lock(),
            "default": threading.Lock(),
        }
        self._load_receipts()
        self._initialized = True

    def _get_category_lock(self, tool_name: str) -> threading.Lock:
        name = tool_name.lower()
        if "whatsapp" in name or name == "send_message":
            return self._category_locks["whatsapp"]
        if name in ("make_call", "send_sms"):
            return self._category_locks["telephony"]
        if "file" in name or "script" in name:
            return self._category_locks["filesystem"]
        if "system" in name or "power" in name or "shutdown" in name:
            return self._category_locks["system_power"]
        return self._category_locks["default"]

    def _load_receipts(self) -> None:
        try:
            data = safe_read_json(RECEIPTS_FILE, default={"receipts": []})
            for r in data.get("receipts", []):
                receipt = ExecutionReceipt(**r)
                self._receipts[receipt.op_id] = receipt
        except Exception as e:
            logger.debug(f"[ReceiptsLedger] Receipts load notice: {e}")

    def _persist(self) -> None:
        try:
            # Keep newest max_in_memory
            sorted_receipts = sorted(self._receipts.values(), key=lambda r: r.start_time)
            trimmed = sorted_receipts[-self.max_in_memory:]
            payload = {"receipts": [r.to_dict() for r in trimmed]}
            atomic_write_json(RECEIPTS_FILE, payload, indent=2, create_backup=False)
        except Exception as e:
            logger.debug(f"[ReceiptsLedger] Persist error: {e}")

    def create_receipt(self, tool_name: str, parameters: Dict[str, Any]) -> ExecutionReceipt:
        """Generates a new unique operation receipt in REQUESTED state with secrets redacted."""
        with self._lock:
            op_id = f"op_{uuid.uuid4().hex[:12]}"
            clean_params = {}
            for k, v in (parameters or {}).items():
                if isinstance(v, str):
                    clean_params[k] = redact_secrets(v)
                else:
                    clean_params[k] = v

            is_consequential = tool_name.lower() in CONSEQUENTIAL_TOOLS
            receipt = ExecutionReceipt(
                op_id=op_id,
                tool_name=tool_name,
                parameters=clean_params,
                status=ToolExecutionState.REQUESTED,
                start_time=time.time(),
                consequential=is_consequential,
            )
            self._receipts[op_id] = receipt
            return receipt

    def check_duplicate_action(self, tool_name: str, parameters: Dict[str, Any]) -> Optional[ExecutionReceipt]:
        """Checks if an identical consequential operation was run or is running within the dedup window."""
        if tool_name.lower() not in CONSEQUENTIAL_TOOLS:
            return None

        now = time.time()
        with self._lock:
            for receipt in reversed(list(self._receipts.values())):
                if now - receipt.start_time > self.dedup_window_sec:
                    break
                if receipt.tool_name == tool_name and receipt.parameters == parameters:
                    if receipt.status in (ToolExecutionState.RUNNING, ToolExecutionState.SUCCEEDED, ToolExecutionState.UNKNOWN):
                        return receipt
        return None

    def update_status(
        self,
        op_id: str,
        status: str,
        outcome: Optional[str] = None,
        error: Optional[str] = None,
        verified: bool = False
    ) -> None:
        """Updates operation lifecycle state and flushes receipt to disk upon terminal state."""
        with self._lock:
            receipt = self._receipts.get(op_id)
            if not receipt:
                return

            receipt.status = status
            if outcome is not None:
                receipt.outcome = str(outcome)[:500]
            if error is not None:
                receipt.error = str(error)[:500]
            receipt.verified = verified

            if status in (
                ToolExecutionState.SUCCEEDED,
                ToolExecutionState.FAILED,
                ToolExecutionState.UNKNOWN,
                ToolExecutionState.CANCELLED
            ):
                receipt.end_time = time.time()
                receipt.duration_ms = (receipt.end_time - receipt.start_time) * 1000
                self._persist()

    def get_receipt(self, op_id: str) -> Optional[ExecutionReceipt]:
        with self._lock:
            return self._receipts.get(op_id)

    def get_recent_receipts(self, count: int = 20) -> List[Dict[str, Any]]:
        with self._lock:
            sorted_receipts = sorted(self._receipts.values(), key=lambda r: r.start_time, reverse=True)
            return [r.to_dict() for r in sorted_receipts[:count]]


def get_receipts_ledger() -> ReceiptsLedger:
    return ReceiptsLedger()
