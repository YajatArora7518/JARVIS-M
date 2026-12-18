"""Bounded communication with the local OmniVoice worker."""
import base64
import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path

VOICE_LABEL = "Hinglish Neural Voice (OmniVoice)"


class HinglishVoice:
    def __init__(self):
        self.process = None
        self.messages = None

    def close(self):
        process, self.process = self.process, None
        if process is not None:
            if process.poll() is None:
                process.kill()
            try:
                process.wait(timeout=3)
            finally:
                process.stdin.close()
                process.stdout.close()

    def _read(self, stop, timeout):
        deadline = time.monotonic() + timeout
        while not stop.is_set() and time.monotonic() < deadline:
            try:
                line = self.messages.get(timeout=0.05)
            except queue.Empty:
                continue
            if not line:
                raise RuntimeError("OmniVoice exited during synthesis")
            return json.loads(line)
        if stop.is_set():
            raise InterruptedError
        raise TimeoutError("OmniVoice did not respond")

    def _start(self, stop):
        python = Path(os.environ["LOCALAPPDATA"]) / "JARVIS" / "voice-runtime" / "Scripts" / "python.exe"
        if not python.is_file():
            raise FileNotFoundError("OmniVoice local runtime")
        worker = Path(__file__).with_name("hinglish_voice_worker.py")
        process = self.process = subprocess.Popen(
            [str(python), "-I", "-u", str(worker)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        messages = self.messages = queue.Queue()

        def read_worker():
            try:
                while line := process.stdout.readline(4_000_000):
                    messages.put(line)
            except (OSError, ValueError):
                pass
            finally:
                messages.put(None)

        threading.Thread(target=read_worker, daemon=True).start()
        if self._read(stop, 120).get("ready") not in {"cuda", "cpu"}:
            raise RuntimeError("OmniVoice failed to initialize")

    def synthesize(self, text, stop):
        if stop.is_set():
            raise InterruptedError
        try:
            if self.process is None:
                self._start(stop)
            self.process.stdin.write(json.dumps({"text": text}) + "\n")
            self.process.stdin.flush()
            result = self._read(stop, 60)
            if "pcm" not in result:
                raise RuntimeError("OmniVoice could not synthesize the reply")
            pcm = base64.b64decode(result["pcm"], validate=True)
            if not pcm or len(pcm) % 2 or not any(pcm):
                raise ValueError("Invalid OmniVoice PCM")
            return pcm
        except Exception:
            self.close()
            raise
