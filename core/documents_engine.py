"""core/documents_engine.py
Documents (autosave + version history), Structured Datasheets, PDF Extraction,
Academic Revision Planner, and Reports Export Engine for J.A.R.V.I.S.
"""

from __future__ import annotations

import csv
import html
import io
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.frame_engine import FrameEngine, FrameType, get_frame_engine
from core.storage_security import atomic_write_json, safe_read_json
from core.study_documents import extract_document
from core.user_storage import profile_root


def _docs_root(storage_dir: Optional[Path] = None) -> Path:
    if storage_dir is not None:
        return Path(storage_dir)
    return profile_root() / "documents"


class DocumentsEngine:
    """Manages versioned documents, datasheets, PDF frame extraction, and exports."""

    def __init__(self, storage_dir: Optional[Path] = None, frame_engine: Optional[FrameEngine] = None):
        self._explicit_dir = Path(storage_dir) if storage_dir is not None else None
        self._frame_engine = frame_engine

    @property
    def docs_dir(self) -> Path:
        return _docs_root(self._explicit_dir)

    @property
    def docs_file(self) -> Path:
        return self.docs_dir / "documents.json"

    @property
    def sheets_file(self) -> Path:
        return self.docs_dir / "datasheets.json"

    @property
    def frame_engine(self) -> FrameEngine:
        return self._frame_engine or get_frame_engine()

    def _load_docs(self) -> Dict[str, Dict[str, Any]]:
        raw = safe_read_json(self.docs_file, default={}) or {}
        return dict(raw.get("documents", {}) if isinstance(raw, dict) else {})

    def _save_docs(self, docs: Dict[str, Dict[str, Any]]) -> None:
        atomic_write_json(self.docs_file, {"version": 1, "updated_at": time.time(), "documents": docs})

    def create_document(self, title: str, content: str = "", *, tags: Optional[List[str]] = None) -> Dict[str, Any]:
        docs = self._load_docs()
        now = time.time()
        doc_id = f"doc_{uuid.uuid4().hex[:10]}"
        doc = {
            "doc_id": doc_id,
            "title": str(title or "Untitled Document"),
            "content": str(content or ""),
            "tags": list(tags or []),
            "version": 1,
            "versions": [{"version": 1, "saved_at": now, "content": str(content or "")}],
            "created_at": now,
            "updated_at": now,
        }
        docs[doc_id] = doc
        self._save_docs(docs)
        return doc

    def update_document(self, doc_id: str, content: str, *, title: Optional[str] = None) -> Dict[str, Any]:
        docs = self._load_docs()
        doc = docs.get(doc_id)
        if not doc:
            raise KeyError(f"Unknown document: {doc_id}")
        now = time.time()
        if title is not None:
            doc["title"] = str(title)
        doc["content"] = str(content)
        doc["version"] = int(doc.get("version", 1)) + 1
        doc.setdefault("versions", []).append({
            "version": doc["version"],
            "saved_at": now,
            "content": doc["content"],
        })
        doc["versions"] = doc["versions"][-30:]
        doc["updated_at"] = now
        docs[doc_id] = doc
        self._save_docs(docs)
        return doc

    def restore_version(self, doc_id: str, version_num: int) -> Dict[str, Any]:
        docs = self._load_docs()
        doc = docs.get(doc_id)
        if not doc:
            raise KeyError(f"Unknown document: {doc_id}")
        target = next((v for v in doc.get("versions", []) if int(v.get("version", 0)) == int(version_num)), None)
        if not target:
            raise KeyError(f"Version {version_num} not found for {doc_id}")
        return self.update_document(doc_id, target["content"])

    def list_documents(self) -> List[Dict[str, Any]]:
        docs = list(self._load_docs().values())
        docs.sort(key=lambda d: d.get("updated_at", 0), reverse=True)
        return docs

    def export_document(self, doc_id: str, fmt: str = "md", dest_path: Optional[Path] = None) -> Dict[str, Any]:
        doc = self._load_docs().get(doc_id)
        if not doc:
            raise KeyError(f"Unknown document: {doc_id}")
        f = fmt.lower().strip(".")
        if f == "html":
            text = f"<html><body><h1>{html.escape(doc['title'])}</h1><pre>{html.escape(doc['content'])}</pre></body></html>"
        elif f == "txt":
            text = f"{doc['title']}\n{'=' * len(doc['title'])}\n\n{doc['content']}"
        else:
            f = "md"
            text = f"# {doc['title']}\n\n{doc['content']}"
        out_path = Path(dest_path) if dest_path else (self.docs_dir / "exports" / f"{doc_id}.{f}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        return {"success": True, "path": str(out_path), "format": f}

    # --- Structured Datasheets ---
    def _load_sheets(self) -> Dict[str, Dict[str, Any]]:
        raw = safe_read_json(self.sheets_file, default={}) or {}
        return dict(raw.get("sheets", {}) if isinstance(raw, dict) else {})

    def _save_sheets(self, sheets: Dict[str, Dict[str, Any]]) -> None:
        atomic_write_json(self.sheets_file, {"version": 1, "updated_at": time.time(), "sheets": sheets})

    def create_datasheet(self, title: str, columns: List[str], rows: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        sheets = self._load_sheets()
        sheet_id = f"sht_{uuid.uuid4().hex[:10]}"
        now = time.time()
        sheet = {
            "sheet_id": sheet_id,
            "title": str(title or "Untitled Datasheet"),
            "columns": list(columns or []),
            "rows": [dict(r) for r in (rows or [])],
            "created_at": now,
            "updated_at": now,
        }
        sheets[sheet_id] = sheet
        self._save_sheets(sheets)
        return sheet

    def add_sheet_row(self, sheet_id: str, row: Dict[str, Any]) -> Dict[str, Any]:
        sheets = self._load_sheets()
        sheet = sheets.get(sheet_id)
        if not sheet:
            raise KeyError(f"Unknown datasheet: {sheet_id}")
        sheet.setdefault("rows", []).append(dict(row))
        sheet["updated_at"] = time.time()
        sheets[sheet_id] = sheet
        self._save_sheets(sheets)
        return sheet

    def query_sheet(
        self,
        sheet_id: str,
        *,
        filter_col: Optional[str] = None,
        filter_val: Optional[str] = None,
        sort_by: Optional[str] = None,
        descending: bool = False,
    ) -> List[Dict[str, Any]]:
        sheet = self._load_sheets().get(sheet_id)
        if not sheet:
            raise KeyError(f"Unknown datasheet: {sheet_id}")
        rows = list(sheet.get("rows", []))
        if filter_col and filter_val is not None:
            fv = str(filter_val).lower()
            rows = [r for r in rows if fv in str(r.get(filter_col, "")).lower()]
        if sort_by:
            rows.sort(key=lambda r: str(r.get(sort_by, "")), reverse=descending)
        return rows

    def export_sheet_csv(self, sheet_id: str, dest_path: Optional[Path] = None) -> Dict[str, Any]:
        sheet = self._load_sheets().get(sheet_id)
        if not sheet:
            raise KeyError(f"Unknown datasheet: {sheet_id}")
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=sheet["columns"], extrasaction="ignore")
        writer.writeheader()
        for row in sheet.get("rows", []):
            writer.writerow(row)
        out_path = Path(dest_path) if dest_path else (self.docs_dir / "exports" / f"{sheet_id}.csv")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(buf.getvalue(), encoding="utf-8")
        return {"success": True, "path": str(out_path), "csv": buf.getvalue()}

    def open_file_in_frame(self, file_path: str) -> Dict[str, Any]:
        """Extracts PDF/PPTX/DOCX/TXT using existing core.study_documents into a PDF/Document frame."""
        extracted = extract_document(file_path)
        p = Path(file_path)
        ftype = FrameType.PDF_VIEWER.value if p.suffix.lower() == ".pdf" else FrameType.DOCUMENT.value
        unit_lbl = extracted.get("label") or extracted.get("unit_label") or "page"
        frame = self.frame_engine.create_frame(
            ftype,
            title=p.name,
            subtitle=f"{extracted.get('total_units', 1)} {unit_lbl}(s)",
            payload={
                "path": str(p),
                "units": extracted.get("units", []),
                "truncated": bool(extracted.get("partial") or extracted.get("truncated")),
            },
            source_provenance="USER_REPORTED",
            citations=[{"file": str(p)}],
        )
        return {"success": True, "frame": frame.to_dict()}

    def generate_revision_plan(
        self,
        course: str,
        topics: List[str],
        *,
        days: int = 5,
    ) -> Dict[str, Any]:
        clean_topics = [t.strip() for t in (topics or []) if t.strip()] or ["Core Concepts", "Practice Problems", "Mock Review"]
        total_days = max(1, min(30, int(days)))
        plan_lines = [f"# {course.upper()} Revision Plan ({total_days} Days)", ""]
        for d in range(1, total_days + 1):
            topic = clean_topics[(d - 1) % len(clean_topics)]
            plan_lines.append(f"- **Day {d}**: {topic} — 45m active recall + 30m PYQ / problem set")
        doc = self.create_document(f"{course.upper()} Revision Plan", "\n".join(plan_lines), tags=["study", course.upper()])
        return {"success": True, "document": doc}


_DEFAULT_DOCS_ENGINE = DocumentsEngine()


def get_documents_engine() -> DocumentsEngine:
    return _DEFAULT_DOCS_ENGINE
