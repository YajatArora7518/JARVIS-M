"""Interactive, non-persistent Stage 7.1.2 voice acceptance runner.

This runner deliberately keeps captured PCM in memory and never executes
state-changing commands. Physical speech tests require the user to speak.
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import sounddevice as sd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SAMPLE_RATE = 16000
CHANNELS = 1
BLOCKSIZE = 1024


def _device_rows() -> list[dict[str, Any]]:
    rows = []
    for index, device in enumerate(sd.query_devices()):
        rows.append({
            "index": index,
            "name": device.get("name", ""),
            "input_channels": int(device.get("max_input_channels", 0)),
            "output_channels": int(device.get("max_output_channels", 0)),
            "default_samplerate": device.get("default_samplerate"),
        })
    return rows


def _resolve_device(requested: str | None, direction: str) -> int | None:
    candidates = [
        row for row in _device_rows()
        if row[f"{direction}_channels"] > 0
    ]
    if requested:
        try:
            selected = int(requested)
            if any(row["index"] == selected for row in candidates):
                return selected
        except ValueError:
            pass
        lowered = requested.casefold()
        for row in candidates:
            if lowered in row["name"].casefold():
                return row["index"]
        raise ValueError(f"No {direction} device matched {requested!r}.")
    default_index = sd.default.device[0 if direction == "input" else 1]
    if isinstance(default_index, int) and any(row["index"] == default_index for row in candidates):
        return default_index
    return candidates[0]["index"] if candidates else None


def capture_pcm(device: int, duration: float) -> dict[str, Any]:
    """Capture PCM in memory and return signal metrics plus the samples."""
    chunks: list[np.ndarray] = []
    status_messages: list[str] = []
    callback_count = 0

    def callback(indata, _frames, _time_info, status):
        nonlocal callback_count
        callback_count += 1
        if status:
            status_messages.append(str(status))
        chunks.append(indata.copy())

    started = time.perf_counter()
    with sd.InputStream(
        device=device,
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="float32",
        blocksize=BLOCKSIZE,
        callback=callback,
    ):
        time.sleep(max(0.1, duration))
    elapsed = (time.perf_counter() - started) * 1000
    audio = np.concatenate(chunks, axis=0).reshape(-1) if chunks else np.array([], dtype=np.float32)
    return {
        "audio": audio,
        "duration_seconds": round(len(audio) / SAMPLE_RATE, 3),
        "callback_count": callback_count,
        "stream_errors": status_messages,
        "rms": float(np.sqrt(np.mean(np.square(audio)))) if audio.size else 0.0,
        "peak": float(np.max(np.abs(audio))) if audio.size else 0.0,
        "capture_elapsed_ms": round(elapsed, 1),
    }


def preflight(input_request: str | None, output_request: str | None, duration: float) -> dict[str, Any]:
    input_device = _resolve_device(input_request, "input")
    output_device = _resolve_device(output_request, "output")
    if input_device is None or output_device is None:
        raise RuntimeError("Both an input and output device are required.")
    input_info = sd.query_devices(input_device)
    output_info = sd.query_devices(output_device)
    capture = capture_pcm(input_device, duration)
    capture.pop("audio", None)
    return {
        "input": {"index": input_device, "name": input_info["name"], "native_rate": input_info["default_samplerate"]},
        "output": {"index": output_device, "name": output_info["name"], "native_rate": output_info["default_samplerate"]},
        "test_rate": SAMPLE_RATE,
        "channels": CHANNELS,
        "capture": capture,
    }


def _capture_and_transcribe(input_device: int, duration: float) -> dict[str, Any]:
    capture = capture_pcm(input_device, duration)
    audio = capture.pop("audio")
    from core.local_stt import get_local_stt
    started = time.perf_counter()
    transcript, stt_latency = get_local_stt().transcribe(audio)
    capture.update({
        "transcript": transcript,
        "stt_latency_ms": round(stt_latency, 1),
        "processing_elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
    })
    return capture


def run_wake_tests(input_device: int, duration: float) -> list[dict[str, Any]]:
    from core.voice_foundation import WakeWordDetector
    detector = WakeWordDetector()
    results = []
    for phrase in ("Jarvis", "Hey Jarvis", "Okay Jarvis", "Jarvis, sun"):
        print(f"\nSpeak now: {phrase!r}. Press Ctrl+C to cancel.")
        started = time.perf_counter()
        capture = _capture_and_transcribe(input_device, duration)
        detected = detector.detect(capture["transcript"])
        results.append({
            "prompt": phrase,
            "transcript": capture["transcript"],
            "detected": detected.matched,
            "detection_latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "stt_latency_ms": capture["stt_latency_ms"],
        })
        print(results[-1])
    return results


def run_stt_tests(input_device: int, duration: float) -> list[dict[str, Any]]:
    from core.intent_router import classify_intent
    prompts = (
        "Jarvis, brightness eighty percent kar de.",
        "Chrome khol aur YouTube open kar.",
        "Mujhe latest cricket score bata.",
        "FFWS ki latest standings search kar.",
        "Kal aath baje mujhe yaad dila.",
    )
    results = []
    for prompt in prompts:
        print(f"\nSpeak the phrase exactly: {prompt!r}")
        capture = _capture_and_transcribe(input_device, duration)
        results.append({
            "expected": prompt,
            "transcript": capture["transcript"],
            "stt_latency_ms": capture["stt_latency_ms"],
            "intent": classify_intent(capture["transcript"]) if capture["transcript"] else None,
        })
        print(results[-1])
    return results


def run_tts_test() -> dict[str, Any]:
    from core.tts_engine import get_tts_engine
    engine = get_tts_engine()
    started = time.perf_counter()
    queued = engine.speak(
        "This is a Stage 7.1.2 safe TTS acceptance sentence. No command will be executed.",
        interrupt=True,
        source="stage7.1.2",
    )
    first_playback = None
    while time.perf_counter() - started < 30:
        if engine.is_playing() and first_playback is None:
            first_playback = time.perf_counter()
        if first_playback is not None and not engine.is_speaking():
            break
        time.sleep(0.01)
    return {
        "queued": queued,
        "first_playback_ms": round((first_playback - started) * 1000, 1) if first_playback else None,
        "completion_ms": round((time.perf_counter() - started) * 1000, 1),
        "completed": not engine.is_speaking(),
    }


def run_routing_tests() -> list[dict[str, Any]]:
    from core.intent_router import classify_intent
    commands = (
        "Jarvis brightness 80 percent kar de",
        "Jarvis volume badha do",
        "Jarvis Chrome kholo",
        "Jarvis screenshot le lo",
        "Jarvis latest AI news search kar",
        "Jarvis YouTube par cricket highlights search kar",
    )
    return [{"text": command, "intent": classify_intent(command), "executed": False} for command in commands]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-device", help="Input device index or name substring.")
    parser.add_argument("--output-device", help="Output device index or name substring.")
    parser.add_argument("--duration", type=float, default=5.0, help="Capture duration per spoken test.")
    parser.add_argument("--preflight", action="store_true", help="Run device and short-stream preflight.")
    parser.add_argument("--wake", action="store_true", help="Run interactive wake-word tests.")
    parser.add_argument("--stt", action="store_true", help="Run interactive multilingual STT tests.")
    parser.add_argument("--tts", action="store_true", help="Run one configured TTS playback test.")
    parser.add_argument("--routing", action="store_true", help="Classify safe dry-run voice commands.")
    parser.add_argument("--list-devices", action="store_true")
    args = parser.parse_args()

    try:
        if args.list_devices:
            for row in _device_rows():
                print(row)
            return 0
        input_device = _resolve_device(args.input_device, "input")
        output_device = _resolve_device(args.output_device, "output")
        if input_device is None or output_device is None:
            raise RuntimeError("No usable input/output device found.")
        print(f"Input device: {input_device}; output device: {output_device}")
        if args.preflight or not any((args.wake, args.stt, args.tts, args.routing)):
            print(preflight(str(input_device), str(output_device), args.duration))
        if args.wake:
            print({"wake_results": run_wake_tests(input_device, args.duration)})
        if args.stt:
            print({"stt_results": run_stt_tests(input_device, args.duration)})
        if args.tts:
            print({"tts_result": run_tts_test()})
        if args.routing:
            print({"dry_run_routing": run_routing_tests()})
        print("No audio was saved; no state-changing command was executed.")
        return 0
    except KeyboardInterrupt:
        print("\nCancelled safely; in-memory audio discarded.")
        return 130
    except Exception as exc:
        print(f"Acceptance runner blocked: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
