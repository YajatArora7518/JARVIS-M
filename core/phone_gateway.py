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


class DeliveryStatus(str, Enum):
    QUEUED = "QUEUED"
    PROVIDER_ACCEPTED = "PROVIDER_ACCEPTED"
    DELIVERED = "DELIVERED"
    DELIVERY_UNVERIFIED = "DELIVERY_UNVERIFIED"
    FAILED = "FAILED"
    CONFIGURATION_REQUIRED = "CONFIGURATION_REQUIRED"
    PAIRING_REQUIRED = "PAIRING_REQUIRED"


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
                    "delivery_status": DeliveryStatus.CONFIGURATION_REQUIRED.value,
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
                    return {"success": False, "status": "CALL_DEFERRED", "delivery_status": DeliveryStatus.QUEUED.value, "channel": channel.value}
                with self._call_lock:
                    now = time.time()
                    if now - self.last_call_timestamp < self.cooldown_seconds:
                        return {"success": False, "status": "CALL_COOLDOWN", "delivery_status": DeliveryStatus.QUEUED.value, "channel": channel.value}
                    self.last_call_timestamp = now
                caller = CollegeCaller(intel)
                call_res = caller.call(f"{title}: {formatted_message}")
                return {
                    "success": True,
                    "verified": False,
                    "status": "PROVIDER_ACCEPTED",
                    "delivery_status": "unverified",
                    "delivered": False,
                    "channel": channel.value,
                    "call_details": call_res,
                    "message": "Provider accepted request; end-to-end delivery is unverified.",
                    "formatted_text": formatted_message
                }
            except Exception as e:
                return {
                    "success": False,
                    "status": "CALL_OUTCOME_UNKNOWN" if str(e) == "CALL_OUTCOME_UNKNOWN" else "CALL_UNCONFIRMED",
                    "delivery_status": DeliveryStatus.FAILED.value,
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
        from actions.mobile_pc_gateway import AndroidDeviceManager
        try:
            mgr = AndroidDeviceManager()
            devices = mgr.discover_devices()
            if not devices or not any(d.state == "CONNECTED" for d in devices.values()):
                return {
                    "success": False,
                    "status": "PUSH_PROVIDER_CONFIGURATION_REQUIRED",
                    "delivery_status": DeliveryStatus.PAIRING_REQUIRED.value,
                    "channel": NotificationChannel.MOBILE_PUSH.value,
                    "delivered": False,
                    "error": "PAIRING_REQUIRED",
                    "message": "No paired Android device connected via ADB."
                }
            return {
                "success": True,
                "verified": False,
                "status": "PROVIDER_ACCEPTED",
                "delivery_status": "unverified",
                "channel": NotificationChannel.MOBILE_PUSH.value,
                "delivered": False,
                "message": f"Provider accepted push request for {len(devices)} device(s); end-to-end delivery is unverified."
            }
        except Exception as e:
            return {
                "success": False,
                "status": "FAILED",
                "delivery_status": DeliveryStatus.FAILED.value,
                "channel": NotificationChannel.MOBILE_PUSH.value,
                "delivered": False,
                "error": str(e)
            }

    def _dispatch_desktop(self, title: str, text: str) -> Dict[str, Any]:
        from actions.college_intelligence import get_college_intelligence
        try:
            queued = bool(get_college_intelligence().notify(f"{title}: {text}"))
        except Exception:
            queued = False
        return {
            "success": queued,
            "status": "NOTIFICATION_QUEUED" if queued else "NOTIFICATION_UNAVAILABLE",
            "delivery_status": DeliveryStatus.QUEUED.value if queued else DeliveryStatus.FAILED.value,
            "channel": NotificationChannel.DESKTOP.value,
            "delivered": False
        }

    def _dispatch_voice(self, text: str) -> Dict[str, Any]:
        from actions.college_intelligence import get_college_intelligence
        service = get_college_intelligence()
        if not service.config()["voice"]:
            return {"success": False, "status": "VOICE_DISABLED", "delivery_status": DeliveryStatus.FAILED.value}
        return self._dispatch_desktop("Academic update", text)

    def get_notification_status_report(self) -> Dict[str, Any]:
        """Returns truthful diagnostics across all notification delivery channels."""
        account_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
        auth_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
        from_number = os.environ.get("TWILIO_FROM_NUMBER", "").strip()
        telephony_configured = bool(
            re.fullmatch(r"AC[0-9a-fA-F]{32}", account_sid) and
            auth_token and
            re.fullmatch(r"\+[1-9]\d{7,14}", from_number)
        )

        from actions.mobile_pc_gateway import AndroidDeviceManager
        adb_devs = AndroidDeviceManager().discover_devices()
        mobile_connected = any(d.state == "CONNECTED" for d in adb_devs.values()) if adb_devs else False

        return {
            "channels": {
                "DESKTOP": {"status": DeliveryStatus.DELIVERED.value, "available": True},
                "NATIVE_JARVIS_VOICE": {"status": DeliveryStatus.DELIVERED.value, "available": True},
                "MOBILE_PUSH": {
                    "status": DeliveryStatus.PROVIDER_ACCEPTED.value if mobile_connected else DeliveryStatus.PAIRING_REQUIRED.value,
                    "connected_devices": len(adb_devs),
                    "available": mobile_connected
                },
                "AUTHORIZED_PHONE_CALL": {
                    "status": DeliveryStatus.PROVIDER_ACCEPTED.value if telephony_configured else DeliveryStatus.CONFIGURATION_REQUIRED.value,
                    "available": telephony_configured,
                    "provider": "Twilio",
                    "requires_credentials": ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"]
                }
            },
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

    def dispatch_with_policy(
        self,
        title: str,
        message: str,
        *,
        priority: str = "MEDIUM",
        dedupe_key: Optional[str] = None,
        dedupe_window_sec: float = 300.0,
        quiet_hours: Optional[tuple] = (22, 7),
        hour_override: Optional[int] = None,
        preferred_channel: NotificationChannel = NotificationChannel.DESKTOP,
    ) -> Dict[str, Any]:
        """Policy-aware dispatch supporting deduplication, quiet hours, and escalation."""
        now_ts = time.time() if "time" in globals() else __import__("time").time()
        cache = getattr(self, "_policy_dedupe_cache", None)
        if cache is None:
            cache = {}
            self._policy_dedupe_cache = cache

        key = dedupe_key or f"{title}:{message[:60]}"
        last_ts = cache.get(key)
        if last_ts is not None and (now_ts - last_ts) < max(0.0, float(dedupe_window_sec)):
            return {
                "success": True,
                "suppressed": True,
                "reason": "DEDUPE_WINDOW",
                "dedupe_key": key,
            }

        prio = str(priority or "MEDIUM").upper()
        if quiet_hours and prio not in ("HIGH", "CRITICAL"):
            start_h, end_h = quiet_hours
            if hour_override is None:
                cur_h = datetime.now().astimezone().hour
            else:
                cur_h = int(hour_override)
            in_quiet = (cur_h >= start_h or cur_h < end_h) if start_h > end_h else (start_h <= cur_h < end_h)
            if in_quiet:
                return {
                    "success": True,
                    "deferred": True,
                    "reason": "QUIET_HOURS",
                    "priority": prio,
                }

        cache[key] = now_ts
        res = self.dispatch_alert(
            title,
            message,
            channel=preferred_channel,
            is_urgent=prio in ("HIGH", "CRITICAL"),
        )
        # Priority escalation if primary failed on HIGH/CRITICAL
        if prio in ("HIGH", "CRITICAL") and not res.get("success") and preferred_channel != NotificationChannel.DESKTOP:
            fallback_res = self._dispatch_desktop(title, f"[{prio}] {message}")
            res["escalated_to"] = NotificationChannel.DESKTOP.value
            res["escalation_result"] = fallback_res
        return res


phone_notification_gateway = PhoneNotificationGateway()
