"""core/paddle_ocr_engine.py
Local OCR engine running official PaddleOCR PP-OCR ONNX models via
rapidocr-onnxruntime on existing onnxruntime (Python 3.14 Win64 compatible —
zero paddlepaddle dependency, zero GPU contention, lazy initialization).

Screen-understanding hierarchy:
  1. Native Windows UI Automation / accessibility
  2. Structured browser accessibility via Playwright MCP
  3. PaddleOCR-ONNX (this module) for visible text / error dialogs / fallback
  4. Gemini Vision (only when complex interpretation is needed & authorized)
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np

logger = logging.getLogger("JARVIS.PaddleOCR")

DEFAULT_MIN_CONFIDENCE = 0.55


class PaddleOCREngine:
    """Thread-safe lazy singleton wrapper around PaddleOCR PP-OCR ONNX models."""

    def __init__(self, *, min_confidence: float = DEFAULT_MIN_CONFIDENCE):
        self.min_confidence = max(0.0, min(1.0, float(min_confidence)))
        self._engine = None
        self._lock = threading.Lock()
        self._init_error: Optional[str] = None
        self._last_latency_ms: float = 0.0

    def is_available(self) -> bool:
        try:
            import rapidocr_onnxruntime  # noqa: F401
            return True
        except ImportError:
            return False

    def _ensure_engine(self):
        with self._lock:
            if self._engine is not None:
                return self._engine
            try:
                from rapidocr_onnxruntime import RapidOCR
                self._engine = RapidOCR()
                self._init_error = None
                logger.info("[PaddleOCR] Loaded PP-OCR ONNX engine (CPU).")
                return self._engine
            except Exception as exc:
                self._init_error = f"{type(exc).__name__}: {exc}"
                logger.warning("[PaddleOCR] Init failed: %s", self._init_error)
                return None

    def extract_text(
        self,
        image_input: Union[str, Path, np.ndarray, Any],
        *,
        region: Optional[Tuple[int, int, int, int]] = None,
        min_confidence: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Run local OCR on an image path, PIL Image, or numpy array.
        Optionally crop to region=(left, top, right, bottom) to avoid full-screen cost.
        """
        t0 = time.perf_counter()
        engine = self._ensure_engine()
        if engine is None:
            return {
                "success": False,
                "engine": "paddleocr_onnx",
                "lines": [],
                "text": "",
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "error": self._init_error or "PaddleOCR ONNX engine unavailable",
            }
        min_conf = self.min_confidence if min_confidence is None else float(min_confidence)
        try:
            if isinstance(image_input, (str, Path)):
                from PIL import Image
                with Image.open(image_input) as im:
                    rgb = im.convert("RGB")
                    if region is not None:
                        rgb = rgb.crop(region)
                    arr = np.asarray(rgb)
            elif hasattr(image_input, "convert"):
                rgb = image_input.convert("RGB")
                if region is not None:
                    rgb = rgb.crop(region)
                arr = np.asarray(rgb)
            else:
                arr = np.asarray(image_input)
                if region is not None:
                    l, t, r, b = region
                    arr = arr[t:b, l:r]

            raw_res, _elapse = engine(arr)
            lines: List[Dict[str, Any]] = []
            offset_x = int(region[0]) if region is not None else 0
            offset_y = int(region[1]) if region is not None else 0
            if raw_res:
                for item in raw_res:
                    if not isinstance(item, (list, tuple)) or len(item) < 3:
                        continue
                    box, text, conf = item[0], str(item[1] or "").strip(), float(item[2] or 0.0)
                    if not text or conf < min_conf:
                        continue
                    shifted_box = [[float(pt[0]) + offset_x, float(pt[1]) + offset_y] for pt in box] if box else []
                    lines.append({"text": text, "confidence": round(conf, 4), "box": shifted_box})
            dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self._last_latency_ms = dt_ms
            return {
                "success": True,
                "engine": "paddleocr_onnx",
                "lines": lines,
                "text": "\n".join(x["text"] for x in lines),
                "latency_ms": dt_ms,
                "error": None,
            }
        except Exception as exc:
            dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return {
                "success": False,
                "engine": "paddleocr_onnx",
                "lines": [],
                "text": "",
                "latency_ms": dt_ms,
                "error": f"{type(exc).__name__}: {exc}",
            }

    def release(self) -> None:
        with self._lock:
            self._engine = None


_GLOBAL_OCR: Optional[PaddleOCREngine] = None
_OCR_LOCK = threading.Lock()


def get_paddle_ocr() -> PaddleOCREngine:
    global _GLOBAL_OCR
    with _OCR_LOCK:
        if _GLOBAL_OCR is None:
            _GLOBAL_OCR = PaddleOCREngine()
        return _GLOBAL_OCR
