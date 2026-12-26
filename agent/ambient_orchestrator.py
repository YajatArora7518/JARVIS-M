# agent/ambient_orchestrator.py
"""
Ambient Orchestrator for JARVIS Awareness & Proactive AI Companion.
Runs non-blocking background monitoring loops with independent fail-safe error handling and clean shutdown.
"""

import time
import threading
from typing import Optional, Callable
from agent.awareness.permissions import privacy_mode_manager
from agent.awareness.camera_provider import camera_provider
from agent.awareness.screen_provider import screen_provider
from agent.context_engine import context_engine
from agent.proactive_engine import proactive_decision_engine


class AmbientOrchestrator:
    """
    Manages non-blocking background awareness loops and proactive decision checks.
    Every provider fails independently without ever crashing JARVIS.
    """
    def __init__(self, speak_callback: Optional[Callable[[str], None]] = None):
        self.speak_callback = speak_callback
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._briefing_retry_after = 0.0
        self._stop_event = threading.Event()
        self._lifecycle_lock = threading.Lock()

    def start(self) -> None:
        with self._lifecycle_lock:
            if self._running:
                return
            if self._thread is not None and self._thread.is_alive():
                print("[AmbientOrchestrator] Previous worker is still stopping; refusing duplicate start.")
                return
            self._stop_event.clear()
            self._running = True
            self._thread = threading.Thread(
                target=self._ambient_loop,
                daemon=True,
                name="AmbientOrchestratorThread",
            )
            self._thread.start()

    def stop(self) -> None:
        with self._lifecycle_lock:
            self._running = False
            self._stop_event.set()
            thread = self._thread
        if thread is None:
            self._cleanup_providers()
            return
        if thread is threading.current_thread():
            return
        thread.join(timeout=5.0)
        if thread.is_alive():
            print("[AmbientOrchestrator] Shutdown pending: the active background tick has not returned.")
            return
        with self._lifecycle_lock:
            if self._thread is thread:
                self._thread = None

    @staticmethod
    def _cleanup_providers() -> None:
        for cleanup in (camera_provider.cleanup, screen_provider.disable):
            try:
                cleanup()
            except Exception as ex:
                print(f"[AmbientOrchestrator] Provider cleanup note: {ex}")

    def _ambient_loop(self) -> None:
        try:
            while self._running:
                if self._stop_event.wait(10.0) or not self._running:
                    break
                try:
                    self.tick()
                except Exception as ex:
                    print(f"[AmbientOrchestrator] Worker note: {ex}")
        finally:
            with self._lifecycle_lock:
                self._running = False
            self._cleanup_providers()

    def tick(self):
        from agent.daily_planner import get_daily_planner, desktop_idle_seconds
        # Yield background polling cycles when voice playback or active command turns are running
        tts_busy = False
        try:
            from core import tts_engine as _te
            eng = getattr(_te, "_GLOBAL_TTS_ENGINE", None)
            tts_busy = bool(eng is not None and (eng.is_speaking() or eng.is_playing()))
        except Exception:
            tts_busy = False
        if (
            tts_busy
            or proactive_decision_engine.is_speaking
            or proactive_decision_engine.is_user_speaking
            or proactive_decision_engine.is_command_executing
            or proactive_decision_engine.is_tool_executing
        ):
            return None
        planner = get_daily_planner()
        planner.heartbeat()
        try:
            from actions.college_intelligence import get_college_intelligence
            college = get_college_intelligence()
            if college.config().get('enabled') and not college.state().get('paused', True):
                if hasattr(college, 'background_tick_if_enabled'):
                    college.background_tick_if_enabled()
        except Exception:
            pass
        if privacy_mode_manager.is_privacy_mode_active():
            return None
        try:
            from agent.standing_agents import get_standing_agent_manager
            get_standing_agent_manager().run_due(max_agents=1)
        except Exception as ex:
            print(f"[AmbientOrchestrator] Standing-agent scheduler note: {ex}")

        if not self.speak_callback:
            return None
        if time.monotonic() >= self._briefing_retry_after:
            try:
                from core.morning_briefing import check_and_run_scheduled_briefing
                scheduled_briefing = check_and_run_scheduled_briefing(speak_cb=self.speak_callback)
                if scheduled_briefing.get("ran"):
                    self._briefing_retry_after = 0.0
                    briefing = scheduled_briefing.get("briefing") or {}
                    return {
                        "type": "MORNING_BRIEFING",
                        "message": briefing.get("spoken_summary", ""),
                    }
                if scheduled_briefing.get("reason") in ("speech_deferred", "speech_failed"):
                    self._briefing_retry_after = time.monotonic() + 60.0
            except Exception as ex:
                self._briefing_retry_after = time.monotonic() + 60.0
                print(f"[AmbientOrchestrator] Scheduled briefing note: {ex}")

        ctx = context_engine.get_current_context()
        event = None
        academic_alert = None
        decision = proactive_decision_engine.evaluate_proactive_speech(ctx)
        if not decision:
            event = planner.next_check_in(idle_seconds=desktop_idle_seconds())
            if event:
                decision = proactive_decision_engine.evaluate_proactive_speech({'explicit_event': {
                    'type': 'DAILY_CHECK_IN', 'priority': 'MEDIUM', 'message': event['message']}})
        if not decision:
            try:
                from core.proactive_intelligence import evaluate_proactive_alerts, mark_alert_delivered
                academic_alert = evaluate_proactive_alerts(mark_delivered=False)
                # Inbox UI owns automatic mail notifications. Do not speak a second copy here.
                if academic_alert and academic_alert.get("type")=="IMPORTANT_EMAIL" and "evidence" in academic_alert:
                    academic_alert = None
                if academic_alert and academic_alert.get('dedup_key') in getattr(self, '_delivered_dedup_cache', set()):
                    academic_alert = None
                if academic_alert:
                    decision = proactive_decision_engine.evaluate_proactive_speech({'explicit_event': academic_alert})
            except Exception:
                academic_alert = None
        if decision and decision.get('message'):
            try:
                delivered = self.speak_callback(decision['message'])
            except Exception:
                proactive_decision_engine.delivery_failed(decision)
                raise
            if delivered is False:
                proactive_decision_engine.delivery_failed(decision)
                return None
            if event:
                planner.mark_delivered(event)
            if academic_alert and academic_alert.get('dedup_key'):
                dkey = academic_alert['dedup_key']
                if not hasattr(self, '_delivered_dedup_cache'):
                    self._delivered_dedup_cache = set()
                self._delivered_dedup_cache.add(dkey)
                try:
                    from core.proactive_intelligence import mark_alert_delivered
                    mark_alert_delivered(dkey, summary=decision['message'])
                except Exception as exc:
                    import logging as _lg
                    _lg.getLogger("JARVIS.AmbientOrchestrator").warning(
                        "operation=ambient_tick phase=mark_delivered outcome=error exception_class=%s",
                        type(exc).__name__,
                    )
                    decision['marker_save_failed'] = True
            return decision
        return None


ambient_orchestrator = AmbientOrchestrator()
