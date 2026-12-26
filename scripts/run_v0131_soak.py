"""scripts/run_v0131_soak.py
Automated 30-minute continuous stability soak for JARVIS v0.13.1.

Safely exercises (disposable profile, zero real calls/messages, minimal API usage):
  - Pure-ONNX Silero VAD streaming frames
  - Visual Intelligence SVG generation & math plotting
  - Operating Mode switching (Normal / Technical / Study / Core)
  - Technical HUD open / async telemetry / resize / close (verifies timer stops!)
  - System Intelligence real hardware snapshots (psutil + nvidia-smi)
  - Periodic synthetic PaddleOCR-ONNX recognition
  - Periodic Gemini API text ping (1 every 5 minutes, max 6 total to protect quota)

Logs RSS MB, thread count, handle count, CPU%, RTX 5050 GPU/VRAM/temp, and errors every 60s.
"""
from __future__ import annotations

import gc
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import psutil
from PIL import Image, ImageDraw
from PyQt6.QtWidgets import QApplication

from core.operating_modes import MODE_CORE, MODE_NORMAL, MODE_STUDY, MODE_TECHNICAL, get_operating_mode_manager
from core.paddle_ocr_engine import PaddleOCREngine
from core.silero_vad_engine import FRAME_SAMPLES, SileroVADEngine
from core.system_intelligence import collect_snapshot
from core.technical_hud import TechnicalHUDWindow
from core.visual_intelligence import generate_visual_answer


def main() -> int:
    duration_sec = int(os.environ.get("JARVIS_SOAK_SECONDS", "1800"))
    out_dir = ROOT / "evidence" / "v0.13.1"
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "soak_30min.jsonl"

    app = QApplication.instance() or QApplication([])
    proc = psutil.Process()
    vad = SileroVADEngine(use_onnx=True)
    ocr = PaddleOCREngine()
    modes = get_operating_mode_manager()
    hud = TechnicalHUDWindow()

    # Synthetic OCR test frame (no private pixels)
    img = Image.new("RGB", (480, 120), "white")
    ImageDraw.Draw(img).text((20, 40), "JARVIS SOAK OK", fill="black")

    silence = np.zeros(FRAME_SAMPLES, dtype=np.int16).tobytes()
    start = time.monotonic()
    minute = 0
    errors = 0
    gemini_pings = 0
    gemini_ok = 0

    with log_path.open("w", encoding="utf-8") as fh:
        while True:
            elapsed = time.monotonic() - start
            if elapsed >= duration_sec:
                break
            cycle_err = None
            try:
                # 1. Silero VAD streaming (10 frames)
                for _ in range(10):
                    vad.process_frame(silence)

                # 2. Visual Intelligence SVG + AST plot
                for q in ("explain binary search for 23 visually", "plot sin(x) + cos(x)", "explain stack and heap memory"):
                    ans = generate_visual_answer(q)
                    assert b"<svg" in ans.svg_bytes and b"rgba(" not in ans.svg_bytes

                # 3. Mode switching + Technical HUD open/show/close cycle
                for m in (MODE_TECHNICAL, MODE_STUDY, MODE_CORE):
                    modes.set_mode(m)
                    hud.apply_mode(m)
                hud.show_query("computer architecture diagram")
                hud.show()
                app.processEvents()
                assert hud._telemetry_timer.isActive()
                hud.close()
                app.processEvents()
                assert not hud._telemetry_timer.isActive()
                modes.set_mode(MODE_NORMAL)

                # 4. System Intelligence real snapshot
                snap = collect_snapshot(include_processes=True, process_limit=5)

                # 5. PaddleOCR-ONNX every 5th cycle
                if minute % 5 == 0:
                    ores = ocr.extract_text(img)
                    if not ores.get("success"):
                        raise RuntimeError(f"OCR failed: {ores.get('error')}")

                # 6. Light Gemini ping every 5th cycle (max 6 calls total!)
                if minute % 5 == 0 and gemini_pings < 6:
                    gemini_pings += 1
                    from core.ai_multitier_engine import MultiTierAIEngine
                    g = MultiTierAIEngine().generate_response(
                        "Reply OK", record_history=False, include_history=False, response_tokens=8
                    )
                    if g.get("success"):
                        gemini_ok += 1

                gc.collect()
            except Exception as exc:
                errors += 1
                cycle_err = f"{type(exc).__name__}: {exc}"

            rss_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
            handles = int(proc.num_handles()) if hasattr(proc, "num_handles") else -1
            rec = {
                "minute": minute,
                "elapsed_s": round(time.monotonic() - start, 1),
                "rss_mb": rss_mb,
                "threads": threading.active_count(),
                "handles": handles,
                "cpu_pct": snap.cpu_percent if "snap" in locals() else None,
                "gpu_temp_c": snap.gpu_temp_c if "snap" in locals() else None,
                "vram_used_mb": snap.vram_used_mb if "snap" in locals() else None,
                "vad_med_ms": vad.latency_summary()[0],
                "gemini_ok": f"{gemini_ok}/{gemini_pings}",
                "errors": errors,
                "cycle_err": cycle_err,
            }
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            print(json.dumps(rec), flush=True)

            minute += 1
            next_tick = start + minute * 60.0
            sleep_s = max(0.0, min(next_tick - time.monotonic(), duration_sec - (time.monotonic() - start)))
            if sleep_s > 0:
                time.sleep(sleep_s)

    ocr.release()
    hud.deleteLater()
    app.processEvents()
    print(f"SOAK_DONE duration_s={round(time.monotonic() - start, 1)} cycles={minute} errors={errors} gemini_ok={gemini_ok}/{gemini_pings}", flush=True)
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
