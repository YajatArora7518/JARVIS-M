"""core/research_agent.py
Local-First Deep Research Agent with Authorized Folder Indexing, Hybrid Retrieval & Citations.

Reuses core/study_documents.py, core/documents_engine.py, core/search_index.py,
actions/web_research.py, core/mail_intelligence.py, and local Ollama models.
Never uploads private local documents to external cloud services.
"""

from __future__ import annotations

import logging
import math
import os
import re
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core.storage_security import atomic_write_json, safe_read_json
from core.user_storage import profile_root

logger = logging.getLogger("JARVIS.ResearchAgent")

_SUPPORTED_EXTS = {".pdf", ".pptx", ".docx", ".txt", ".md", ".py", ".json", ".csv"}
_BLOCKED_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", "BACKUPS", ".env"}
_SENSITIVE_FILES = {".env", "tokens.json", "credentials.json", "client_secret.json"}
_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def _index_path() -> Path:
    return profile_root() / "research" / "local_index.json"


def _history_path() -> Path:
    return profile_root() / "research" / "research_history.json"


def _tokenize(text: str) -> List[str]:
    return [t for t in _TOKEN_RE.findall(str(text or "").lower()) if len(t) > 1]


class DeepResearchAgent:
    def __init__(self, index_path: Optional[Path] = None) -> None:
        self._lock = threading.RLock()
        self._cancel_event = threading.Event()
        self._index_path = Path(index_path) if index_path is not None else _index_path()
        self._index: Dict[str, Any] = safe_read_json(self._index_path, default={"files": {}, "authorized_roots": []}) or {"files": {}, "authorized_roots": []}

    def cancel(self) -> None:
        self._cancel_event.set()

    def reset_cancel(self) -> None:
        self._cancel_event.clear()

    def authorize_folder(self, folder: str) -> List[str]:
        p = str(Path(folder).resolve())
        with self._lock:
            roots = list(self._index.get("authorized_roots") or [])
            if p not in roots and Path(p).is_dir():
                roots.append(p)
                self._index["authorized_roots"] = roots
                atomic_write_json(self._index_path, self._index)
            return roots

    def index_folder(
        self,
        folder: str,
        *,
        max_files: int = 120,
        progress_cb: Optional[Callable[[str, int, int], None]] = None,
    ) -> Dict[str, Any]:
        self.reset_cancel()
        root = Path(folder).resolve()
        if not root.is_dir():
            return {"success": False, "error": f"Folder not found: {folder}", "indexed": 0}
        self.authorize_folder(str(root))
        index_file = self._index_path.resolve()
        files_map: Dict[str, Any] = dict(self._index.get("files") or {})
        candidates: List[Path] = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in _BLOCKED_DIRS and not d.startswith(".")]
            for fn in filenames:
                if fn.lower() in _SENSITIVE_FILES or fn.startswith("."):
                    continue
                fp = Path(dirpath) / fn
                if fp.suffix.lower() not in _SUPPORTED_EXTS or fp.is_symlink():
                    continue
                resolved = fp.resolve()
                if resolved != index_file and resolved.is_relative_to(root):
                    candidates.append(fp)
                    if len(candidates) >= max_files:
                        break
            if len(candidates) >= max_files:
                break

        indexed, skipped, errors = 0, 0, 0
        for idx, fp in enumerate(candidates):
            if self._cancel_event.is_set():
                return {"success": False, "cancelled": True, "indexed": indexed, "skipped": skipped}
            key = str(fp)
            try:
                st = fp.stat()
                if st.st_size > 15 * 1024 * 1024:
                    skipped += 1
                    continue
                prev = files_map.get(key)
                if prev and prev.get("mtime_ns") == st.st_mtime_ns and prev.get("size") == st.st_size:
                    skipped += 1
                    continue
                text, units = self._extract_chunks(fp)
                if not text.strip():
                    files_map.pop(key, None)
                    skipped += 1
                    continue
                files_map[key] = {
                    "path": key,
                    "name": fp.name,
                    "ext": fp.suffix.lower(),
                    "mtime_ns": st.st_mtime_ns,
                    "mtime": st.st_mtime,
                    "size": st.st_size,
                    "chunks": units[:40],
                }
                indexed += 1
                if progress_cb:
                    progress_cb(fp.name, idx + 1, len(candidates))
            except Exception:
                errors += 1

        with self._lock:
            self._index["files"] = files_map
            atomic_write_json(self._index_path, self._index)
        return {"success": True, "indexed": indexed, "skipped": skipped, "errors": errors, "total_cached": len(files_map)}

    def indexed_document_changes(self) -> Dict[str, Any]:
        """Compare authorized index entries against file metadata without reading contents."""
        from core.execution_control import execution_cancelled

        with self._lock:
            roots = tuple(Path(root) for root in self._index.get("authorized_roots", []))
            entries = list(self._index.get("files", {}).items())
        changes = []
        checked = 0
        for filename, metadata in entries:
            if execution_cancelled():
                return {"status": "CANCELLED", "checked": checked, "changes": changes}
            path = Path(filename)
            allowed = [root for root in roots if path.is_relative_to(root)]
            if not allowed:
                continue
            checked += 1
            try:
                if path.is_symlink() or not any(path.resolve().is_relative_to(root) for root in allowed):
                    state = "OUTSIDE_SCOPE"
                else:
                    stat = path.stat()
                    if (stat.st_mtime_ns, stat.st_size) == (metadata.get("mtime_ns"), metadata.get("size")):
                        continue
                    state = "MODIFIED"
            except FileNotFoundError:
                state = "REMOVED"
            except (OSError, RuntimeError):
                state = "INACCESSIBLE"
            changes.append({"path": filename, "status": state, "indexed_at_mtime": metadata.get("mtime")})
        return {"status": "INDEX_SNAPSHOT" if roots else "NO_AUTHORIZED_INDEX", "checked": checked, "changes": changes}

    @staticmethod
    def _extract_chunks(fp: Path) -> tuple[str, List[Dict[str, Any]]]:
        ext = fp.suffix.lower()
        if ext in {".pdf", ".pptx", ".docx", ".txt", ".md"}:
            try:
                from core.study_documents import extract_document
                doc = extract_document(str(fp))
                raw_units = doc.get("units") or []
                chunks = [
                    {"unit": str(u.get("label") or u.get("id") or f"Section {i+1}"), "text": str(u.get("text") or "")[:1800]}
                    for i, u in enumerate(raw_units)
                    if str(u.get("text") or "").strip()
                ]
                if chunks:
                    return "\n".join(c["text"] for c in chunks), chunks
            except Exception:
                pass
            if ext in {".pdf", ".pptx", ".docx"}:
                return "", []
        raw = fp.read_text(encoding="utf-8", errors="ignore")[:60000]
        lines = raw.splitlines()
        chunks = []
        step = 45
        for start in range(0, len(lines), step):
            block = "\n".join(lines[start:start + step]).strip()
            if block:
                chunks.append({"unit": f"Lines {start+1}-{min(len(lines), start+step)}", "text": block[:1800]})
        return raw, chunks

    def search_hybrid(self, query: str, *, limit: int = 8) -> List[Dict[str, Any]]:
        """Hybrid keyword + TF-IDF cosine retrieval across authorized local documents."""
        q_tokens = _tokenize(query)
        if not q_tokens:
            return []
        q_tf = Counter(q_tokens)
        files_map = dict(self._index.get("files") or {})
        all_chunks: List[tuple[Dict[str, Any], Dict[str, Any], List[str]]] = []
        df: Counter[str] = Counter()
        for meta in files_map.values():
            path = Path(str(meta.get("path") or ""))
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                stat = path.stat()
                if (stat.st_mtime_ns, stat.st_size) != (meta.get("mtime_ns"), meta.get("size")):
                    continue
            except OSError:
                continue
            for ch in (meta.get("chunks") or []):
                toks = _tokenize(ch.get("text", "") + " " + meta.get("name", ""))
                if not toks:
                    continue
                all_chunks.append((meta, ch, toks))
                df.update(set(toks))

        n_docs = max(1, len(all_chunks))
        scored: List[Dict[str, Any]] = []
        for meta, ch, toks in all_chunks:
            if self._cancel_event.is_set():
                break
            d_tf = Counter(toks)
            dot = 0.0
            d_norm = 0.0
            q_norm = 0.0
            for t, qv in q_tf.items():
                idf = math.log((n_docs + 1) / (df[t] + 1)) + 1.0
                qw = qv * idf
                q_norm += qw * qw
                if t in d_tf:
                    dw = d_tf[t] * idf
                    dot += qw * dw
            for t, dv in d_tf.items():
                idf = math.log((n_docs + 1) / (df[t] + 1)) + 1.0
                dw = dv * idf
                d_norm += dw * dw
            cos = dot / (math.sqrt(q_norm) * math.sqrt(d_norm) + 1e-9) if dot > 0 else 0.0
            exact_hits = sum(1 for t in set(q_tokens) if t in d_tf)
            hybrid_score = round(cos * 0.7 + (exact_hits / len(set(q_tokens))) * 0.3, 4)
            if hybrid_score > 0.05:
                scored.append({
                    "score": hybrid_score,
                    "source_type": "local_document",
                    "title": meta.get("name"),
                    "path": meta.get("path"),
                    "unit": ch.get("unit"),
                    "mtime": meta.get("mtime"),
                    "excerpt": str(ch.get("text") or "")[:360],
                })
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]

    def compare_documents(self, paths: List[str], topic: str = "") -> Dict[str, Any]:
        docs: List[Dict[str, Any]] = []
        for p in paths[:4]:
            fp = Path(p)
            if not fp.is_file():
                continue
            txt, chunks = self._extract_chunks(fp)
            toks = Counter(_tokenize(txt))
            docs.append({
                "name": fp.name,
                "path": str(fp),
                "chars": len(txt),
                "chunks": len(chunks),
                "top_terms": [w for w, _ in toks.most_common(12)],
                "excerpt": txt[:400],
            })
        if len(docs) < 2:
            return {"success": False, "message": "Provide at least two readable documents to compare.", "documents": docs}
        shared = set(docs[0]["top_terms"]).intersection(*(set(d["top_terms"]) for d in docs[1:]))
        return {
            "success": True,
            "topic": topic,
            "documents": docs,
            "shared_concepts": sorted(shared),
            "summary": f"Compared {len(docs)} documents ({', '.join(d['name'] for d in docs)}). Shared terms: {', '.join(sorted(shared)) or 'none'}.",
        }

    def research(
        self,
        query: str,
        *,
        include_local: bool = True,
        include_gmail: bool = True,
        include_web: bool = False,
    ) -> Dict[str, Any]:
        self.reset_cancel()
        citations: List[Dict[str, Any]] = []
        if include_local:
            citations.extend(self.search_hybrid(query, limit=6))
        if include_gmail and not self._cancel_event.is_set():
            try:
                from core.mail_intelligence import get_mail_engine
                q_low = query.lower()
                for m in (get_mail_engine().list_folder("all") or [])[:50]:
                    subj = str(m.get("subject") or "")
                    body = str(m.get("snippet") or m.get("body") or "")
                    if any(w in (subj + " " + body).lower() for w in _tokenize(q_low)[:4]):
                        citations.append({
                            "score": 0.55,
                            "source_type": "gmail",
                            "title": subj[:100],
                            "path": f"gmail:{m.get('account_id', 'personal')}:{m.get('msg_id') or m.get('id', '')}",
                            "unit": m.get("sender", "Email"),
                            "excerpt": body[:240],
                        })
                        if len([c for c in citations if c.get("source_type") == "gmail"]) >= 3:
                            break
            except Exception:
                pass
        if include_web and not self._cancel_event.is_set():
            try:
                from actions.web_research import answer_from_pages
                web_res = answer_from_pages(query)
                if isinstance(web_res, dict):
                    for s in (web_res.get("sources") or [])[:3]:
                        citations.append({
                            "score": 0.5,
                            "source_type": "web",
                            "title": s.get("title", "Web source"),
                            "path": s.get("url", ""),
                            "unit": "Web",
                            "excerpt": s.get("snippet", "")[:240],
                        })
            except Exception:
                pass

        if self._cancel_event.is_set():
            return {"success": False, "cancelled": True, "summary": "Research cancelled.", "citations": citations}

        summary_lines = [f"Research Query: {query}", f"Sources retrieved: {len(citations)}"]
        for i, c in enumerate(citations[:6], 1):
            summary_lines.append(f"[{i}] ({c['source_type']}) {c['title']} — {c['unit']}: {c['excerpt'][:140]}")
        report = "\n".join(summary_lines)

        try:
            hist = safe_read_json(_history_path(), default=[]) or []
            hist.append({"query": query, "timestamp": time.time(), "citation_count": len(citations), "summary": report[:400]})
            atomic_write_json(_history_path(), hist[-40:])
        except Exception:
            pass

        return {
            "success": True,
            "query": query,
            "citations": citations,
            "summary": report,
            "timestamp": time.time(),
        }

    def list_history(self, limit: int = 15) -> List[Dict[str, Any]]:
        hist = safe_read_json(_history_path(), default=[]) or []
        return list(hist[-limit:]) if isinstance(hist, list) else []


_RESEARCH_AGENT: Optional[DeepResearchAgent] = None


def get_research_agent() -> DeepResearchAgent:
    global _RESEARCH_AGENT
    if _RESEARCH_AGENT is None:
        _RESEARCH_AGENT = DeepResearchAgent()
    return _RESEARCH_AGENT
