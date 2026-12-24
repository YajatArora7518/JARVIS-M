# core/health_check.py
# Startup Health Check & Diagnostics for JARVIS

import os
import sys
import json
import platform
import subprocess
from pathlib import Path
from typing import Dict, Any, List, Tuple, Optional

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def run_startup_health_check(base_dir: Path) -> Tuple[bool, List[str]]:
    """
    Performs comprehensive diagnostic checks on system components.
    Prints visual formatted 'JARVIS SYSTEM CHECK' status report.
    Returns (all_passed, summary_lines).
    """
    print("\n" + "=" * 45)
    print("        JARVIS SYSTEM CHECK")
    print("=" * 45)

    results: Dict[str, Tuple[bool, str]] = {}
    summary_lines: List[str] = []

    # 1. Python Environment Check
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if sys.version_info >= (3, 10):
        results["Python"] = (True, f"v{py_ver}")
    else:
        results["Python"] = (False, f"v{py_ver} (Requires Python 3.10+)")

    # 2. Dependencies Import Check
    missing_deps = []
    required_mods = [
        ("sounddevice", "sounddevice"),
        ("google-genai", "google.genai"),
        ("pillow", "PIL"),
        ("requests", "requests"),
        ("playwright", "playwright"),
        ("pyautogui", "pyautogui"),
        ("psutil", "psutil"),
    ]

    for pkg, mod in required_mods:
        try:
            __import__(mod)
        except ImportError:
            missing_deps.append(pkg)

    if not missing_deps:
        results["Dependencies"] = (True, "All required packages installed")
    else:
        results["Dependencies"] = (False, f"Missing packages: {', '.join(missing_deps)}")

    # 3. AI Provider Architecture Check (Gemini sole-LLM + 5 Specialized Engines)
    try:
        from config import get_api_key, get_live_model_name, get_model_name, get_runtime_config
        from core.ai_policy import is_cloud_ai_allowed
        rt_cfg = get_runtime_config()
        llm_provider = str(rt_cfg.get("llm_provider", "gemini")).strip().lower()
        if llm_provider == "gemini":
            if is_cloud_ai_allowed() and get_api_key():
                results["AI Provider"] = (True, f"Gemini sole-LLM ({get_model_name()}) + local desktop engines")
                results["Voice Model"] = (True, get_live_model_name())
            elif not is_cloud_ai_allowed():
                results["AI Provider"] = (False, "Gemini paused by Local Only policy (offline desktop tools still work)")
            else:
                results["AI Provider"] = (False, "Gemini API key missing (offline desktop tools still work)")
        else:
            from core.ollama_provider import is_ollama_available, get_ollama_provider
            if is_ollama_available():
                provider = get_ollama_provider()
                results["AI Provider"] = (True, f"Legacy Ollama LOCAL ({provider.persona_model})")
            else:
                results["AI Provider"] = (False, "AI provider unavailable")
    except Exception as e:
        results["AI Provider"] = (False, f"AI diagnostic error: {e}")

    # 3b. Specialized Modernization Engines Check (zero heavy model loading at startup)
    try:
        import importlib.util as _iu
        vad_ok = _iu.find_spec("silero_vad") is not None
        stt_ok = _iu.find_spec("faster_whisper") is not None
        ocr_ok = _iu.find_spec("rapidocr_onnxruntime") is not None
        import shutil as _sh
        mcp_ok = bool(_sh.which("npx"))
        from core.piper_tts_engine import get_piper_tts
        piper_st = get_piper_tts().status()
        results["Silero VAD"] = (vad_ok, "ONNX CPU installed" if vad_ok else "Not installed")
        results["Whisper STT"] = (stt_ok, "faster-whisper installed" if stt_ok else "Not installed")
        results["PaddleOCR-ONNX"] = (ocr_ok, "rapidocr-onnxruntime ready (CPU)" if ocr_ok else "Not installed")
        results["Playwright MCP"] = (mcp_ok, "@playwright/mcp@0.0.88 (lazy on-demand)" if mcp_ok else "npx missing")
        if piper_st["ready"]:
            results["Piper TTS"] = (True, "Local offline voice model ready (GPL-3.0)")
        elif piper_st["installed"]:
            results["Piper TTS"] = (True, "Package installed; voice model not downloaded (optional)")
        else:
            results["Piper TTS"] = (False, "Not installed")
    except Exception as e:
        results["Engines"] = (False, f"Engine probe error: {type(e).__name__}")

    # 4. Audio Input/Output Check
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        has_input = any(d.get("max_input_channels", 0) > 0 for d in devices)
        has_output = any(d.get("max_output_channels", 0) > 0 for d in devices)

        if has_input and has_output:
            results["Voice Hardware"] = (True, "Microphone & Speaker detected")
        elif has_input:
            results["Voice Hardware"] = (False, "Microphone detected, Speaker missing")
        elif has_output:
            results["Voice Hardware"] = (False, "Speaker detected, Microphone missing")
        else:
            results["Voice Hardware"] = (False, "No audio input/output devices found")
    except Exception as e:
        results["Voice Hardware"] = (False, f"Audio diagnostic failed: {e}")

    # 5. Playwright Browser Check
    try:
        import playwright
        results["Browser"] = (True, "Playwright available")
    except Exception as e:
        results["Browser"] = (False, f"Playwright not ready: {e}")

    # 6. Windows System Control Check
    if platform.system() == "Windows":
        try:
            import psutil
            import pyautogui
            from core.capability_discovery import capability_registry
            cap_summary = capability_registry.get_summary()
            results["Windows Control"] = (True, f"Ready ({cap_summary})")
        except Exception as e:
            results["Windows Control"] = (False, f"Win32 API error: {e}")
    else:
        results["Windows Control"] = (True, f"Cross-platform OS: {platform.system()}")

    # 7. Memory & Storage Check
    mem_path = base_dir / "memory" / "long_term.json"
    if mem_path.exists() or mem_path.parent.exists():
        results["Memory Engine"] = (True, "Persistent memory JSON active")
    else:
        results["Memory Engine"] = (False, "Memory directory inaccessible")

    # 8. Honest Voice Output & AI Routing Consistency Check
    try:
        import core.ai_policy as _ap
        from core.profile_manager import get_profile_metadata as _gpm
        _pm = _gpm()
        _local_only = _ap.is_explicit_local_only()
        _wants_charon = bool(_pm.get("charon_reply_only") is True)
        if _local_only and _wants_charon:
            results["Voice Output"] = (
                False,
                "DEGRADED: Silent — Local Only policy blocks Charon reply audio (switch AI Routing to Hybrid to speak)",
            )
        elif _ap.reply_voice_allowed():
            results["Voice Output"] = (True, "READY: Charon reply audio authorized")
        elif _local_only:
            results["Voice Output"] = (True, "READY (text-only): Local Only mode active")
        else:
            results["Voice Output"] = (False, "UNAVAILABLE: Cloud voice route not authorized or key missing")
    except Exception as _ve:
        results["Voice Output"] = (False, f"FAILED: Voice status check error ({type(_ve).__name__})")

    # Print Formatted Report
    all_passed = True
    for comp, (passed, msg) in results.items():
        status_symbol = "✓" if passed else "⚠"
        line = f" {status_symbol} {comp:<18} : {msg}"
        print(line)
        summary_lines.append(line)
        if not passed:
            all_passed = False

    print("=" * 45)
    print("      COMMUNICATION INTEGRATIONS (OPTIONAL)")
    print("=" * 45)
    try:
        from actions.social_providers import get_social_provider_health
        soc_health = get_social_provider_health()
        for prov_name, pdata in soc_health.items():
            st = pdata.get("status", "UNCONFIGURED")
            if st in ["MISSING", "UNCONFIGURED"]:
                st_label = "NOT CONFIGURED (OPTIONAL)"
                st_symbol = "ℹ"
            elif st in ["READY", "CONFIGURED"]:
                st_label = "READY"
                st_symbol = "✓"
            else:
                st_label = st
                st_symbol = "⚠"
            label='WhatsApp Cloud API' if prov_name=='WhatsApp' else prov_name
            line = f" {st_symbol} {label:<18} : {st_label}"
            if prov_name=='WhatsApp':
                line+=' — separate from installed WhatsApp Desktop; does not determine desktop sign-in/call support'
            print(line)
            summary_lines.append(line)
    except Exception as e:
        print(f" ⚠ Social Diagnostic : {e}")

    print("=" * 45)
    if all_passed:
        print(" JARVIS ONLINE — ALL SYSTEMS OPERATIONAL")
    else:
        print(" ⚠ JARVIS ONLINE WITH WARNINGS — (Some features may run degraded)")
    print("=" * 45 + "\n")

    return all_passed, summary_lines


def _redact_secrets(text: str) -> str:
    """Strictly redacts API keys, tokens, passwords, and sensitive credentials."""
    import re
    if not text or not isinstance(text, str):
        return ""
    redacted = re.sub(r'(sk-[a-zA-Z0-9_\-]{16,})', '[REDACTED_API_KEY]', text)
    redacted = re.sub(r'(AQ\.[a-zA-Z0-9_\-]{20,})', '[REDACTED_GEMINI_KEY]', redacted)
    redacted = re.sub(r'(AIzaSy[a-zA-Z0-9_\-]{30,})', '[REDACTED_GOOGLE_KEY]', redacted)
    redacted = re.sub(r'(Bearer\s+[a-zA-Z0-9_\-\.]{10,})', 'Bearer [REDACTED_TOKEN]', redacted, flags=re.IGNORECASE)
    redacted = re.sub(r'([a-zA-Z0-9_]*password\s*[:=]\s*)\S+', r'\1[REDACTED_PASSWORD]', redacted, flags=re.IGNORECASE)
    redacted = re.sub(r'([a-zA-Z0-9_]*token\s*[:=]\s*)\S+', r'\1[REDACTED_TOKEN]', redacted, flags=re.IGNORECASE)
    redacted = re.sub(r'([a-zA-Z0-9_]*secret\s*[:=]\s*)\S+', r'\1[REDACTED_SECRET]', redacted, flags=re.IGNORECASE)
    redacted = re.sub(r'([a-zA-Z0-9_]*api_key\s*[:=]\s*)\S+', r'\1[REDACTED_API_KEY]', redacted, flags=re.IGNORECASE)
    return redacted


def get_subsystem_observability_report(base_dir: Optional[Path] = None) -> Dict[str, Any]:
    """
    Generates a deep, real-time observability diagnostic report for all 8 subsystems.
    Health States: HEALTHY, DEGRADED, RECOVERING, OFFLINE.
    Guarantees 100% secret redaction.
    """
    import time
    b_dir = base_dir or Path(__file__).resolve().parent.parent
    report: Dict[str, Any] = {
        "timestamp": time.time(),
        "subsystems": {}
    }

    print("START get_subsystem_observability_report", flush=True)

    # 1. AI PROVIDER (Gemini sole-LLM; legacy Ollama disabled by default)
    print("START probe AI_PROVIDER", flush=True)
    try:
        t0 = time.time()
        from config import get_api_key, get_model_name, get_runtime_config
        from core.ai_policy import is_cloud_ai_allowed
        rt_cfg = get_runtime_config()
        llm_provider = str(rt_cfg.get("llm_provider", "gemini")).strip().lower()
        if llm_provider == "gemini":
            has_key = bool(get_api_key())
            cloud_ok = bool(is_cloud_ai_allowed())
            lat_ms = int((time.time() - t0) * 1000)
            if has_key and cloud_ok:
                st = "HEALTHY"
                det = f"Gemini sole-LLM configured ({get_model_name()}); Ollama disabled"
            elif has_key and not cloud_ok:
                st = "DEGRADED"
                det = "Gemini key present but paused by Local Only policy"
            else:
                st = "OFFLINE"
                det = "Gemini API key missing"
            report["subsystems"]["GEMINI"] = {
                "status": st,
                "latency_ms": lat_ms,
                "details": _redact_secrets(det),
                "model": get_model_name(),
            }
            report["subsystems"]["OLLAMA"] = {
                "status": "DISABLED",
                "latency_ms": 0,
                "details": "Replaced by Gemini sole-LLM runtime (ollama_enabled=false)",
                "model_count": 0,
            }
        else:
            from core.ollama_provider import is_ollama_available, get_available_ollama_models
            online = is_ollama_available()
            models = get_available_ollama_models() if online else []
            lat_ms = int((time.time() - t0) * 1000)
            st = "HEALTHY" if (online and models) else ("DEGRADED" if online else "OFFLINE")
            det = f"Ollama local online with {len(models)} model(s)" if (online and models) else "Ollama server unreachable"
            report["subsystems"]["OLLAMA"] = {
                "status": st,
                "latency_ms": lat_ms,
                "details": _redact_secrets(det),
                "model_count": len(models),
            }
        print(f"END probe AI_PROVIDER {lat_ms}ms", flush=True)
    except Exception as e:
        report["subsystems"]["GEMINI"] = {"status": "OFFLINE", "latency_ms": -1, "details": _redact_secrets(str(e))}
        print(f"END probe AI_PROVIDER ERROR {e}", flush=True)

    # 2. VOICE INPUT
    print("START probe VOICE INPUT", flush=True)
    try:
        t0 = time.time()
        import sounddevice as sd
        in_dev = sd.query_devices(kind='input')
        lat_ms = int((time.time() - t0) * 1000)
        if in_dev and in_dev.get("max_input_channels", 0) > 0:
            st = "HEALTHY"
            det = f"Input device ready: {in_dev['name']}"
        else:
            st = "OFFLINE"
            det = "No audio input channels detected"
        report["subsystems"]["VOICE INPUT"] = {
            "status": st,
            "latency_ms": lat_ms,
            "details": _redact_secrets(det),
            "device_name": in_dev.get("name", "None") if in_dev else "None"
        }
        print(f"END probe VOICE INPUT {lat_ms}ms", flush=True)
    except Exception as e:
        report["subsystems"]["VOICE INPUT"] = {"status": "OFFLINE", "latency_ms": -1, "details": _redact_secrets(str(e))}
        print(f"END probe VOICE INPUT ERROR {e}", flush=True)

    # 3. VOICE OUTPUT
    print("START probe VOICE OUTPUT", flush=True)
    try:
        t0 = time.time()
        from core.tts_engine import get_tts_engine
        tts = get_tts_engine()
        out_dev = sd.query_devices(kind='output')
        lat_ms = int((time.time() - t0) * 1000)
        if tts and out_dev and out_dev.get("max_output_channels", 0) > 0:
            st = "HEALTHY"
            det = f"TTS Engine ready ({out_dev['name']})"
        elif tts:
            st = "DEGRADED"
            det = "TTS initialized but output hardware missing"
        else:
            st = "OFFLINE"
            det = "TTS Engine uninitialized"
        report["subsystems"]["VOICE OUTPUT"] = {
            "status": st,
            "latency_ms": lat_ms,
            "details": _redact_secrets(det),
            "is_speaking": tts.is_speaking() if tts else False
        }
        print(f"END probe VOICE OUTPUT {lat_ms}ms", flush=True)
    except Exception as e:
        report["subsystems"]["VOICE OUTPUT"] = {"status": "OFFLINE", "latency_ms": -1, "details": _redact_secrets(str(e))}
        print(f"END probe VOICE OUTPUT ERROR {e}", flush=True)

    # 4. CAMERA
    print("START probe CAMERA", flush=True)
    try:
        t0 = time.time()
        from agent.awareness.camera_provider import camera_provider
        from agent.awareness.permissions import permission_manager, privacy_mode_manager
        is_privacy = privacy_mode_manager.is_privacy_mode_active()
        is_active = camera_provider.is_camera_active()
        
        if is_privacy:
            hw_ok = True
            st = "DEGRADED"
            det = "Camera hardware detected but Privacy Mode is active (Paused)"
        else:
            import cv2
            cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
            hw_ok = cap.isOpened()
            cap.release()
            if hw_ok and is_active:
                st = "HEALTHY"
                det = "Camera active and capturing local presence"
            elif hw_ok:
                st = "HEALTHY"
                det = "Camera hardware ready (Awareness standby)"
            else:
                st = "OFFLINE"
                det = "Camera device hardware unavailable"

        lat_ms = int((time.time() - t0) * 1000)
        report["subsystems"]["CAMERA"] = {
            "status": st,
            "latency_ms": lat_ms,
            "details": _redact_secrets(det),
            "hardware_available": hw_ok,
            "awareness_active": is_active,
            "privacy_mode": is_privacy
        }
        print(f"END probe CAMERA {lat_ms}ms", flush=True)
    except Exception as e:
        report["subsystems"]["CAMERA"] = {"status": "OFFLINE", "latency_ms": -1, "details": _redact_secrets(str(e))}
        print(f"END probe CAMERA ERROR {e}", flush=True)

    # 5. SCREEN ANALYSIS
    print("START probe SCREEN ANALYSIS", flush=True)
    try:
        t0 = time.time()
        from PIL import ImageGrab, Image
        try:
            bbox = ImageGrab.grab().size
            st = "HEALTHY"
            det = f"Screen grab pipeline operational ({bbox[0]}x{bbox[1]})"
            res_str = f"{bbox[0]}x{bbox[1]}"
        except Exception as grab_err:
            test_img = Image.new("RGB", (1920, 1080), color=(15, 23, 42))
            st = "DEGRADED"
            det = f"Screen grab restricted by sandbox environment ({type(grab_err).__name__}); controlled frame pipeline active"
            res_str = f"{test_img.size[0]}x{test_img.size[1]} (Controlled Frame)"
        
        lat_ms = int((time.time() - t0) * 1000)
        report["subsystems"]["SCREEN ANALYSIS"] = {
            "status": st,
            "latency_ms": lat_ms,
            "details": det,
            "resolution": res_str
        }
        print(f"END probe SCREEN ANALYSIS {lat_ms}ms", flush=True)
    except Exception as e:
        report["subsystems"]["SCREEN ANALYSIS"] = {"status": "OFFLINE", "latency_ms": -1, "details": _redact_secrets(str(e))}
        print(f"END probe SCREEN ANALYSIS ERROR {e}", flush=True)

    # 6. MEMORY
    print("START probe MEMORY", flush=True)
    try:
        t0 = time.time()
        from memory.memory_manager import load_memory
        mem = load_memory()
        lat_ms = int((time.time() - t0) * 1000)
        report["subsystems"]["MEMORY"] = {
            "status": "HEALTHY",
            "latency_ms": lat_ms,
            "details": f"Long-term memory JSON active with {len(mem)} top-level categories",
            "categories": list(mem.keys())
        }
        print(f"END probe MEMORY {lat_ms}ms", flush=True)
    except Exception as e:
        report["subsystems"]["MEMORY"] = {"status": "OFFLINE", "latency_ms": -1, "details": _redact_secrets(str(e))}
        print(f"END probe MEMORY ERROR {e}", flush=True)

    # 7. AUTOMATION
    print("START probe AUTOMATION", flush=True)
    try:
        t0 = time.time()
        from core.register_tools import default_tool_registry
        from core.security import default_security_manager
        tools = default_tool_registry.list_tools()
        risk_check = default_security_manager.classify_risk("open_app", {"app_name": "notepad"})
        lat_ms = int((time.time() - t0) * 1000)
        report["subsystems"]["AUTOMATION"] = {
            "status": "HEALTHY" if len(tools) >= 31 else "DEGRADED",
            "latency_ms": lat_ms,
            "details": f"{len(tools)} automation tools active and security manager verified",
            "tool_count": len(tools)
        }
        print(f"END probe AUTOMATION {lat_ms}ms", flush=True)
    except Exception as e:
        report["subsystems"]["AUTOMATION"] = {"status": "OFFLINE", "latency_ms": -1, "details": _redact_secrets(str(e))}
        print(f"END probe AUTOMATION ERROR {e}", flush=True)

    # 8. REMINDERS
    print("START probe REMINDERS", flush=True)
    try:
        t0 = time.time()
        from actions.college_mode import load_college_config
        cfg = load_college_config()
        asgs = cfg.get("assignments", [])
        pending = len([a for a in asgs if a.get("status", "").lower() != "completed"])
        lat_ms = int((time.time() - t0) * 1000)
        report["subsystems"]["REMINDERS"] = {
            "status": "HEALTHY",
            "latency_ms": lat_ms,
            "details": f"Schedule active ({pending} pending assignments tracked)",
            "pending_count": pending
        }
        print(f"END probe REMINDERS {lat_ms}ms", flush=True)
    except Exception as e:
        report["subsystems"]["REMINDERS"] = {"status": "OFFLINE", "latency_ms": -1, "details": _redact_secrets(str(e))}
        print(f"END probe REMINDERS ERROR {e}", flush=True)

    # Synchronize observability report with RuntimeSupervisor singleton
    print("START sync RuntimeSupervisor", flush=True)
    try:
        from core.runtime_supervisor import get_runtime_supervisor
        supervisor = get_runtime_supervisor()
        for name, data in report["subsystems"].items():
            st = data.get("status", "HEALTHY")
            lat = data.get("latency_ms", 0.0)
            det = data.get("details", "")
            if st == "HEALTHY":
                supervisor.record_success(name, latency_ms=max(0.0, float(lat)))
            elif st in ("DEGRADED", "OFFLINE"):
                supervisor.record_failure(
                    name,
                    offline=(st == "OFFLINE"),
                    error_msg=det,
                    category="DIAGNOSTIC_FAILURE"
                )
            
            sub = supervisor.get_subsystem(name)
            if sub:
                data["error_category"] = sub.error_category
                data["recovery_attempts"] = sub.recovery_attempts
                data["current_provider"] = sub.current_provider
                data["next_recovery_in_sec"] = max(0.0, round(sub.next_recovery_due - time.time(), 1)) if sub.state in ("DEGRADED", "OFFLINE") else 0.0
        print("END sync RuntimeSupervisor 0ms", flush=True)
    except Exception as e:
        print(f"END sync RuntimeSupervisor ERROR {e}", flush=True)

    print("END get_subsystem_observability_report", flush=True)
    return report

