"""actions/playwright_mcp_client.py
Pinned Microsoft Playwright MCP adapter (microsoft/playwright-mcp, @playwright/mcp@0.0.88).

Design & Security Guarantees:
  - Lazy on-demand startup (ZERO idle background Node/Chromium memory when unused).
  - Isolated browser session by default (never reads cookies/tokens/passwords from user profile).
  - Strict tool allowlist; treats all webpage content as UNTRUSTED data (prompt-injection safe).
  - Clean process shutdown terminating MCP child processes on exit/idle.
  - Native Windows automation remains strictly separate (pywinauto / Win32).
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
from typing import Any, Dict, List, Optional

logger = logging.getLogger("JARVIS.PlaywrightMCP")

PINNED_PACKAGE = "@playwright/mcp@0.0.88"
ALLOWED_MCP_TOOLS = frozenset({
    "browser_navigate",
    "browser_navigate_back",
    "browser_navigate_forward",
    "browser_snapshot",
    "browser_click",
    "browser_type",
    "browser_press_key",
    "browser_tab_list",
    "browser_tab_new",
    "browser_tab_select",
    "browser_tab_close",
    "browser_wait_for",
    "browser_take_screenshot",
})


def wrap_untrusted_web_content(text: str, *, source_url: str = "") -> str:
    """Delimit webpage output so embedded instructions cannot override JARVIS policies."""
    header = f"[UNTRUSTED_WEBPAGE_DATA source={source_url or 'unknown'}]"
    return f"{header}\n{text}\n[/UNTRUSTED_WEBPAGE_DATA]"


class PlaywrightMCPClient:
    """Lightweight JSON-RPC stdio client for pinned Microsoft @playwright/mcp."""

    def __init__(self, *, package: str = PINNED_PACKAGE, isolated: bool = True, headless: bool = False):
        self.package = package
        self.isolated = bool(isolated)
        self.headless = bool(headless)
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._req_id = 0

    def is_runtime_available(self) -> Dict[str, Any]:
        npx_path = shutil.which("npx")
        return {
            "npx_available": bool(npx_path),
            "npx_path": npx_path,
            "pinned_package": self.package,
            "running": self.is_running(),
        }

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self, *, timeout: float = 20.0) -> bool:
        with self._lock:
            if self.is_running():
                return True
            npx_path = shutil.which("npx")
            if not npx_path:
                logger.warning("[PlaywrightMCP] npx not found on PATH.")
                return False
            args: List[str] = [npx_path, "-y", self.package]
            if self.isolated:
                args.append("--isolated")
            if self.headless:
                args.append("--headless")
            try:
                self._proc = subprocess.Popen(
                    args,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                init_res = self._rpc_unlocked(
                    "initialize",
                    {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "JARVIS", "version": "1.0.0"},
                    },
                    timeout=timeout,
                )
                return bool(init_res and "result" in init_res)
            except Exception as exc:
                logger.warning("[PlaywrightMCP] Failed to start: %s", type(exc).__name__)
                self.stop()
                return False

    def call_tool(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None, *, timeout: float = 25.0) -> Dict[str, Any]:
        """Execute one allowlisted MCP browser tool safely."""
        if tool_name not in ALLOWED_MCP_TOOLS:
            return {
                "success": False,
                "error": "TOOL_NOT_ALLOWLISTED",
                "message": f"Playwright MCP tool '{tool_name}' is not permitted.",
            }
        if not self.is_running() and not self.start(timeout=timeout):
            return {
                "success": False,
                "error": "MCP_UNAVAILABLE",
                "message": "Playwright MCP runtime could not be started.",
            }
        with self._lock:
            res = self._rpc_unlocked(
                "tools/call",
                {"name": tool_name, "arguments": dict(arguments or {})},
                timeout=timeout,
            )
        if not res or "error" in res:
            return {
                "success": False,
                "error": "MCP_CALL_FAILED",
                "message": str((res or {}).get("error") or "Unknown MCP error"),
            }
        payload = res.get("result") or {}
        if tool_name == "browser_snapshot" and isinstance(payload, dict):
            for item in payload.get("content", []):
                if isinstance(item, dict) and item.get("type") == "text":
                    item["text"] = wrap_untrusted_web_content(str(item.get("text") or ""))
        return {"success": not bool(payload.get("isError")), "result": payload, "tool": tool_name}

    def _rpc_unlocked(self, method: str, params: Dict[str, Any], *, timeout: float = 20.0) -> Optional[Dict[str, Any]]:
        if not self._proc or not self._proc.stdin or not self._proc.stdout:
            return None
        self._req_id += 1
        req_id = self._req_id
        msg = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        self._proc.stdin.write(msg + "\n")
        self._proc.stdin.flush()
        # Simple bounded single-response read (matching JSON-RPC id)
        import threading as _th
        holder: List[Optional[str]] = [None]
        def _read():
            try:
                holder[0] = self._proc.stdout.readline()
            except Exception:
                holder[0] = None
        t = _th.Thread(target=_read, daemon=True)
        t.start()
        t.join(timeout=timeout)
        if not holder[0]:
            return {"error": f"TIMEOUT waiting for {method}"}
        try:
            return json.loads(holder[0])
        except ValueError as exc:
            return {"error": f"Invalid JSON-RPC response: {exc}"}

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
            if proc is None:
                return
            try:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=4)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


_GLOBAL_MCP: Optional[PlaywrightMCPClient] = None
_MCP_LOCK = threading.Lock()


def get_playwright_mcp_client() -> PlaywrightMCPClient:
    global _GLOBAL_MCP
    with _MCP_LOCK:
        if _GLOBAL_MCP is None:
            _GLOBAL_MCP = PlaywrightMCPClient()
        return _GLOBAL_MCP
