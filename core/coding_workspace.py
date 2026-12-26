"""core/coding_workspace.py
Pure-White Coding Workspace Backend: Repo Inspection, Git Diff, Safe Test Runner & Qwen 2.5 7B Routing.

Reuses actions/dev_agent.py, actions/code_helper.py, and core/ollama_provider.py.
Blocks destructive shell commands and never overwrites user files without explicit approval.
"""

from __future__ import annotations

import logging
import os
import re
import shlex
import shutil
import subprocess
import threading
import time
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("JARVIS.CodingWorkspace")

_DESTRUCTIVE_TOKENS = ("rm -rf", "del /f", "format ", "shutdown", "git reset --hard", "git clean -fdx", "Remove-Item -Recurse -Force")
_ALLOWED_PREFIXES = (
    "pytest",
    "python -m pytest",
    "python -m py_compile",
    "python -m compileall",
    "python -m pip check",
    "git status",
    "git diff",
    "git log",
    "python --version",
)


class CodingWorkspaceService:
    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root) if root else Path(__file__).resolve().parent.parent
        self._active_proc: Optional[subprocess.Popen] = None
        self._lock = threading.RLock()
        self.last_command_result = None
        self.last_build_result = None
        self.command_history: List[Dict[str, Any]] = []

    def cancel_active(self) -> bool:
        with self._lock:
            proc = self._active_proc
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    return True
                except Exception:
                    return False
        return False

    def inspect_repo(self, max_files: int = 120) -> Dict[str, Any]:
        branch = "unknown"
        changed: List[str] = []
        try:
            b = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=self.root, capture_output=True, text=True, timeout=4)
            if b.returncode == 0:
                branch = b.stdout.strip() or "HEAD"
            st = subprocess.run(["git", "status", "--short"], cwd=self.root, capture_output=True, text=True, timeout=4)
            if st.returncode == 0:
                changed = [ln for ln in st.stdout.splitlines() if ln.strip()][:80]
        except Exception:
            pass
        tree: List[str] = []
        for entry in sorted(os.scandir(self.root), key=lambda e: (not e.is_dir(), e.name.lower())):
            if entry.name.startswith(".") or entry.name in {"__pycache__", "node_modules", "dist", "build", "BACKUPS", "scratch"}:
                continue
            tree.append(f"{entry.name}/" if entry.is_dir() else entry.name)
            if len(tree) >= max_files:
                break
        return {"root": str(self.root), "branch": branch, "changed_files": changed, "entries": tree}

    def git_diff_preview(self, path: str = "") -> str:
        cmd = ["git", "diff", "--stat"] if not path else ["git", "diff", "--", path]
        try:
            res = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=6)
            return (res.stdout or res.stderr or "No uncommitted diff for tracked files.")[:12000]
        except Exception as exc:
            return f"Git diff unavailable: {exc}"

    def run_safe_command(self, command: str, *, timeout: int = 30) -> Dict[str, Any]:
        cmd_s = str(command or "").strip()
        low = cmd_s.lower()
        if not cmd_s or any(tok in low for tok in _DESTRUCTIVE_TOKENS):
            return {"success": False, "blocked": True, "output": "Blocked potentially destructive command."}
        try:
            args = shlex.split(cmd_s)
        except ValueError:
            args = []
        prefix = next((p.split() for p in _ALLOWED_PREFIXES if args[:len(p.split())] == p.split()), None)
        tail = args[len(prefix):] if prefix else []
        if not prefix or any(not re.fullmatch(r"[\w./:\\-]+", arg) for arg in tail) or (
            any(arg.startswith("-") and (arg != "-q" or "pytest" not in prefix) for arg in tail)
        ):
            return {"success": False, "blocked": True, "output": f"Command requires explicit approval; allowed quick commands: {', '.join(_ALLOWED_PREFIXES)}."}
        if any(not (self.root / arg.split("::", 1)[0]).resolve().is_relative_to(self.root.resolve())
               for arg in tail if not arg.startswith("-")):
            return {"success": False, "blocked": True, "output": "Command path outside workspace blocked."}
        if args[0] in ("pytest", "python"):
            from core.python_runtime import python_missing_error, resolve_python_interpreter
            py = resolve_python_interpreter()
            if not py:
                return {"success": False, "blocked": False, "output": python_missing_error("CodingWorkspace")}
            if args[0] == "pytest":
                args[:1] = [py, "-m", "pytest"]
            else:
                args[0] = py
        elif args[:2] == ["git", "diff"]:
            args[2:2] = ["--no-ext-diff", "--no-textconv"]
        proc = None
        started = time.time()
        try:
            self._emit_code_activity("CODE_EXECUTING", f"Running {cmd_s[:30]}...")
            with self._lock:
                if self._active_proc is not None:
                    return {"success": False, "blocked": True, "output": "A workspace command is running."}
                proc = subprocess.Popen(args, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
                self._active_proc = proc
            out, _ = proc.communicate(timeout=timeout)
            ok = proc.returncode == 0
            self._emit_code_activity("TASK_COMPLETED" if ok else "TASK_FAILED", f"Exit {proc.returncode}")
            receipt = {"success": ok, "returncode": proc.returncode, "output": (out or "")[:14000],
                       "command": cmd_s, "repository": str(self.root), "started_at": started,
                       "duration": time.time() - started}
            self.last_command_result = receipt
            if any(tok in cmd_s.lower() for tok in ("py_compile", "compileall", "pyinstaller", "build")):
                self.last_build_result = receipt
            self.command_history = (self.command_history + [receipt])[-15:]
            return receipt
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                logger.warning("Workspace command output remained open after termination")
            self._emit_code_activity("TASK_CANCELLED", "Command timed out")
            return {"success": False, "timeout": True, "output": "Command timed out and was cancelled."}
        except Exception as exc:
            self._emit_code_activity("TASK_FAILED", str(exc))
            return {"success": False, "output": str(exc)}
        finally:
            with self._lock:
                if proc is not None and self._active_proc is proc:
                    self._active_proc = None

    def analyze_with_qwen(self, prompt: str, code_context: str = "") -> Dict[str, Any]:
        """Route coding explanation, bug analysis, or docgen to Qwen 2.5 7B via OllamaProvider."""
        try:
            from core.ollama_provider import get_ollama_provider
            prov = get_ollama_provider()
            model = prov.select_model_for_prompt(f"code debug python {prompt}")
            full = f"{prompt}\n\n```python\n{code_context[:6000]}\n```" if code_context else prompt
            if hasattr(prov, "chat"):
                res = prov.chat(
                    full,
                    system_prompt="You are a concise, accurate Python engineer reviewing code inside JARVIS.",
                    model=model,
                    temperature=0.2,
                    timeout=120.0,
                )
                if isinstance(res, dict):
                    txt = str(res.get("text") or "")
                    return {
                        "success": bool(res.get("success")) and bool(txt),
                        "model": res.get("model_used") or model,
                        "analysis": txt,
                        **({"error": res.get("error")} if res.get("error") else {}),
                    }
                return {"success": bool(res), "model": model, "analysis": str(res or "")}
            reply = prov.generate_response(full, model=model) if hasattr(prov, "generate_response") else ""
            return {"success": bool(reply), "model": model, "analysis": str(reply or "")}
        except Exception as exc:
            return {"success": False, "model": "qwen2.5:7b", "error": str(exc)}

    def apply_approved_edit(self, rel_path: str, new_content: str, *, approved: bool = False) -> Dict[str, Any]:
        if not approved:
            return {"success": False, "approval_required": True, "message": "User approval required before modifying files."}
        target = (self.root / rel_path).resolve()
        if not target.is_relative_to(self.root.resolve()):
            return {"success": False, "message": "Path outside workspace root blocked."}
        backup_path = target.with_suffix(target.suffix + ".jarvis_bak")
        if backup_path.is_symlink():
            return {"success": False, "message": "Unsafe rollback path blocked."}
        if target.exists():
            shutil.copy2(target, backup_path)
        target.write_text(new_content, encoding="utf-8")
        return {"success": True, "path": str(target), "backup": str(backup_path) if backup_path.exists() else ""}

    def rollback_edit(self, rel_path: str) -> Dict[str, Any]:
        target = (self.root / rel_path).resolve()
        if not target.is_relative_to(self.root.resolve()):
            return {"success": False, "message": "Path outside workspace root blocked."}
        backup_path = target.with_suffix(target.suffix + ".jarvis_bak")
        if backup_path.is_symlink() or not backup_path.is_file():
            return {"success": False, "message": "No rollback backup found."}
        shutil.copy2(backup_path, target)
        return {"success": True, "restored": str(target)}

    def get_command_history(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Return recent bounded command execution receipts for Coding Studio & Hermes monitors."""
        return [dict(item) for item in self.command_history[-max(1, limit):]]

    def read_file_preview(self, rel_path: str, max_chars: int = 12000) -> Dict[str, Any]:
        """Safely preview a workspace file or directory inside the workspace root."""
        clean = str(rel_path or "").strip().rstrip("/\\")
        if not clean:
            return {"success": False, "message": "Select a file inside the workspace."}
        raw_target = self.root / clean
        if raw_target.is_symlink():
            return {"success": False, "message": "Symlink target preview blocked."}
        target = raw_target.resolve()
        if not target.is_relative_to(self.root.resolve()):
            return {"success": False, "message": "Path outside workspace root blocked."}
        if target.is_dir():
            children = sorted(
                f"{e.name}/" if e.is_dir() else e.name
                for e in os.scandir(target)
                if not e.name.startswith(".") and e.name != "__pycache__"
            )[:80]
            return {"success": True, "is_dir": True, "rel_path": clean, "entries": children,
                    "content": "\n".join(children) or "(empty directory)"}
        if not target.is_file():
            return {"success": False, "message": f"File not found: {clean}"}
        text = target.read_text(encoding="utf-8", errors="replace")
        return {
            "success": True,
            "is_dir": False,
            "rel_path": clean,
            "path": str(target),
            "truncated": len(text) > max_chars,
            "content": text[:max_chars],
        }

    def propose_bug_analysis(self, rel_path: str = "", prompt: str = "") -> Dict[str, Any]:
        """Analyze a selected workspace file and recent diff via Qwen without mutating files."""
        code_ctx = ""
        clean = str(rel_path or "").strip().rstrip("/\\")
        target_exists = False
        if clean:
            prev = self.read_file_preview(clean, max_chars=6000)
            if prev.get("success") and not prev.get("is_dir"):
                code_ctx = prev.get("content", "")
                target_exists = True
        if not code_ctx:
            code_ctx = self.git_diff_preview(clean)[:4000]
        user_q = str(prompt or "").strip() or (
            f"Analyze {clean or 'recent workspace changes'} for bugs, edge cases, and propose a minimal safe fix without modifying unrelated code."
        )
        res = self.analyze_with_qwen(user_q, code_context=code_ctx)
        res["rel_path"] = clean
        res["target_exists"] = target_exists
        res["approval_required"] = True
        return res

    def find_dev_todos(self, max_files: int = 60, limit: int = 20) -> List[Dict[str, Any]]:
        """Scan modified/workspace Python files quickly for TODO/FIXME markers."""
        candidates: List[Path] = []
        seen: set[Path] = set()
        snap = self.inspect_repo(max_files=80)
        for line in snap.get("changed_files") or []:
            rel = line[3:].strip().split(" -> ")[-1].strip()
            p = (self.root / rel)
            if p.suffix.lower() == ".py" and p.is_file() and p.resolve().is_relative_to(self.root.resolve()):
                if p not in seen:
                    seen.add(p)
                    candidates.append(p)
        for p in sorted(self.root.glob("*.py")):
            if p not in seen:
                seen.add(p)
                candidates.append(p)
            if len(candidates) >= max_files:
                break
        todos: List[Dict[str, Any]] = []
        for fp in candidates[:max_files]:
            try:
                for lineno, line in enumerate(fp.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if "# TODO" in line or "# FIXME" in line:
                        todos.append({
                            "file": str(fp.relative_to(self.root)),
                            "line": lineno,
                            "text": line.strip()[:160],
                        })
                        if len(todos) >= limit:
                            return todos
            except OSError:
                continue
        return todos

    @staticmethod
    def _emit_code_activity(event_type: str, status_text: str) -> None:
        try:
            from core.proactive_event_bus import proactive_event_bus
            proactive_event_bus.publish_activity(event_type, task_id="coding_ws", app_key="coding", source="coding_workspace", status_text=status_text)
        except Exception:
            pass


_CODING_WS: Optional[CodingWorkspaceService] = None


def get_coding_workspace() -> CodingWorkspaceService:
    global _CODING_WS
    if _CODING_WS is None:
        _CODING_WS = CodingWorkspaceService()
    return _CODING_WS
