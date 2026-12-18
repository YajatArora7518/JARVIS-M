"""
scripts/start_vexyl_indic_tts.py
Automated runner and lifecycle manager for Vexyl Indic-Parler-TTS server.
Uses `uv` and Python 3.12 to run ai4bharat/indic-parler-tts with CUDA/CPU acceleration.
"""

import os
import sys
import subprocess
import time
import urllib.request
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [VexylRunner] %(levelname)s %(message)s")
logger = logging.getLogger("VexylRunner")

VEXYL_DIR = Path("C:/Users/yajat/AppData/Local/Temp/tts_eval/vexyl-tts")
VENV_DIR = Path("C:/Users/yajat/AppData/Local/Temp/vexyl_env")
PYTHON_EXE = VENV_DIR / "Scripts" / "python.exe"
UV_EXE = Path("C:/Users/yajat/.local/bin/uv.exe")


def ensure_environment():
    """Ensure Python 3.12 venv and dependencies are ready via uv."""
    if not PYTHON_EXE.exists():
        logger.info("Creating Python 3.12 environment via uv...")
        subprocess.run([str(UV_EXE), "venv", str(VENV_DIR), "--python", "3.12"], check=True)

    logger.info("Verifying core dependencies in vexyl_env...")
    # Install dependencies
    deps = [
        "torch",
        "transformers",
        "soundfile",
        "websockets>=16.0",
        "numpy",
        "soxr",
        "huggingface_hub",
        "git+https://github.com/huggingface/parler-tts.git",
    ]
    subprocess.run([str(UV_EXE), "pip", "install", "--python", str(PYTHON_EXE)] + deps, check=True)
    logger.info("Environment ready.")


def is_server_running(port=8080):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/stats", timeout=1.0) as resp:
            return resp.status in (200, 204)
    except Exception:
        return False


def start_server():
    if is_server_running():
        logger.info("Vexyl Indic-Parler-TTS server is already running on port 8080.")
        return

    ensure_environment()

    server_script = VEXYL_DIR / "vexyl_tts_server.py"
    if not server_script.exists():
        logger.error("Vexyl server script not found at %s", server_script)
        return

    logger.info("Starting Vexyl Indic-Parler-TTS server on 127.0.0.1:8080...")
    env = os.environ.copy()
    env["VEXYL_TTS_HOST"] = "127.0.0.1"
    env["VEXYL_TTS_PORT"] = "8080"
    env["VEXYL_TTS_DEVICE"] = "auto"

    proc = subprocess.Popen(
        [str(PYTHON_EXE), str(server_script)],
        cwd=str(VEXYL_DIR),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    logger.info("Server process launched (PID: %d). Waiting for port 8080...", proc.pid)
    for _ in range(60):
        if is_server_running():
            logger.info("Vexyl Indic-Parler-TTS server is LIVE and READY!")
            return
        time.sleep(1.0)

    logger.warning("Server launched but not yet responding on /stats (model weights might be loading).")


if __name__ == "__main__":
    start_server()
