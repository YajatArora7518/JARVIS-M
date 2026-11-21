# core/phone_gateway.py
# Multichannel Emergency and College Notification Gateway for JARVIS
# Channels: DESKTOP, NATIVE_JARVIS_VOICE, MOBILE_PUSH, AUTHORIZED_PHONE_CALL

import os
import re
import time
import threading
import logging
from enum import Enum
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List
from pathlib import Path

logger = logging.getLogger("JARVIS.PhoneGateway")


class NotificationChannel(str, Enum):
    DESKTOP = "DESKTOP"
    NATIVE_JARVIS_VOICE = "NATIVE_JARVIS_VOICE"
    MOBILE_PUSH = "MOBILE_PUSH"
    AUTHORIZED_PHONE_CALL = "AUTHORIZED_PHONE_CALL"


class PhoneNotificationGateway:
    """
    Multichannel Notification Gateway supporting:
    - DESKTOP (HUD banner and OS notification)
    - NATIVE_JARVIS_VOICE (JARVIS spoken output)
    - MOBILE_PUSH (Push notification to user's mobile device via mobile gateway)
    - AUTHORIZED_PHONE_CALL (Automated phone call via Twilio to verified user phone)
    """

    def __init__(self):
        self.last_call_timestamp: float = 0.0
        self.cooldown_seconds: int = 3600
        self._call_lock = threading.Lock()

    def dispatch_alert(
        self,
        title: str,
        message: str,
        channel: NotificationChannel = NotificationChannel.AUTHORIZED_PHONE_CALL,
        is_urgent: bool = True,
        room_verified: bool = True
    ) -> Dict[str, Any]:
        """
        Dispatches notification through requested channel with automatic graceful fallback.
        If AUTHORIZED_PHONE_CALL is unconfigured (Twilio missing), truthfully returns
        CALL_PROVIDER_CONFIGURATION_REQUIRED and cascades to MOBILE_PUSH / DESKTOP.
        """
        # Ensure room verification notice is included if unverified
        formatted_message = message
        if not room_verified or "UNVERIFIED" in message.upper():
            if "UNVERIFIED" not in formatted_message:
                formatted_message = f"{formatted_message} [ROOM UNVERIFIED]"

        if channel == NotificationChannel.AUTHORIZED_PHONE_CALL:
            # Check Twilio credentials
            account_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
            auth_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
            from_number = os.environ.get("TWILIO_FROM_NUMBER", "").strip()

            if not (re.fullmatch(r"AC[0-9a-fA-F]{32}", account_sid) and auth_token and re.fullmatch(r"\+[1-9]\d{7,14}", from_number)):
                # Fallback cascade to MOBILE_PUSH and DESKTOP
                fallback_push = self._dispatch_mobile_push(title, formatted_message)
                fallback_desktop = self._dispatch_desktop(title, formatted_message)
                return {
                    "success": False,
                    "status": "CALL_PROVIDER_CONFIGURATION_REQUIRED",
                    "channel": channel.value,
                    "error": "CALL_PROVIDER_CONFIGURATION_REQUIRED",
                    "fallback_delivered": False,
                    "fallback_results": [fallback_push, fallback_desktop],
                    "fallback_channels": ["MOBILE_PUSH", "DESKTOP"],
                    "message": f"Twilio telephony unconfigured. Cascaded notification to Mobile Push and Desktop: {formatted_message}",
                    "formatted_text": formatted_message
                }

            # If Twilio configured, dispatch call
            try:
                from actions.college_intelligence import get_college_intelligence
                from actions.college_calls import CollegeCaller
                intel = get_college_intelligence()
                from actions.college_intelligence import quiet_hours
                settings = intel.config()
                if not is_urgent or quiet_hours(settings, datetime.now(timezone.utc)):
                    return {"success": False, "status": "CALL_DEFERRED", "channel": channel.value}
                with self._call_lock:
                    now = time.time()
                    if now - self.last_call_timestamp < self.cooldown_seconds:
                        return {"success": False, "status": "CALL_COOLDOWN", "channel": channel.value}
                    self.last_call_timestamp = now
                caller = CollegeCaller(intel)
                call_res = caller.call(f"{title}: {formatted_message}")
                return {
                    "success": True,
                    "status": "CALL_DISPATCHED",
                    "channel": channel.value,
                    "call_details": call_res,
                    "formatted_text": formatted_message
                }
            except Exception as e:
                return {
                    "success": False,
                    "status": "CALL_OUTCOME_UNKNOWN" if str(e) == "CALL_OUTCOME_UNKNOWN" else "CALL_UNCONFIRMED",
                    "error": type(e).__name__,
                    "channel": channel.value,
                    "fallback_delivered": False,
                    "fallback_results": [self._dispatch_desktop(title, formatted_message)],
                    "fallback_channels": ["DESKTOP"],
                    "formatted_text": formatted_message
                }

        elif channel == NotificationChannel.MOBILE_PUSH:
            return self._dispatch_mobile_push(title, formatted_message)

        elif channel == NotificationChannel.NATIVE_JARVIS_VOICE:
            return self._dispatch_voice(formatted_message)

        else:
            return self._dispatch_desktop(title, formatted_message)

    def _dispatch_mobile_push(self, title: str, text: str) -> Dict[str, Any]:
        return {"success": False, "status": "PUSH_PROVIDER_CONFIGURATION_REQUIRED",
                "channel": NotificationChannel.MOBILE_PUSH.value, "delivered": False}

    def _dispatch_desktop(self, title: str, text: str) -> Dict[str, Any]:
        from actions.college_intelligence import get_college_intelligence
        try:
            queued = bool(get_college_intelligence().notify(f"{title}: {text}"))
        except Exception:
            queued = False
        return {"success": queued, "status": "NOTIFICATION_QUEUED" if queued else "NOTIFICATION_UNAVAILABLE",
                "channel": NotificationChannel.DESKTOP.value, "delivered": False}

    def _dispatch_voice(self, text: str) -> Dict[str, Any]:
        from actions.college_intelligence import get_college_intelligence
        service = get_college_intelligence()
        if not service.config()["voice"]:
            return {"success": False, "status": "VOICE_DISABLED"}
        return self._dispatch_desktop("Academic update", text)


phone_notification_gateway = PhoneNotificationGateway()
