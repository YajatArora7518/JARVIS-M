# actions/discord.py
# Dedicated Discord Controller for JARVIS

import sys
import subprocess
from pathlib import Path
from typing import Dict, Any, List, Optional

from actions.open_app import open_app
from actions.browser_control import browser_control


# Mock/Sample Discord Users & Voice Channels for Resolution Safety
KNOWN_DISCORD_USERS = [
    {"username": "Rahul#1234", "display_name": "Rahul Sharma"},
    {"username": "Rahul#5678", "display_name": "Rahul Kumar"},
    {"username": "Tony#0001", "display_name": "Tony Stark"},
]

KNOWN_VOICE_CHANNELS = ["General", "Gaming", "Development", "Lounge"]


def resolve_discord_user(query: str) -> Dict[str, Any]:
    """Resolves Discord user query safely."""
    if not query:
        return {"status": "not_found", "message": "No Discord user specified."}

    q_lower = query.strip().lower()
    matches = [u for u in KNOWN_DISCORD_USERS if q_lower in u["display_name"].lower() or q_lower in u["username"].lower()]

    if len(matches) == 1:
        return {"status": "exact", "user": matches[0]}
    elif len(matches) > 1:
        names = [f"{u['display_name']} ({u['username']})" for u in matches]
        return {
            "status": "ambiguous",
            "matches": matches,
            "message": f"Multiple Discord users match '{query}': {', '.join(names)}. Please specify exact username."
        }

    return {"status": "exact", "user": {"username": query, "display_name": query}}


def discord(action: str = "open", target: str = "", message: str = "", confirm_call: bool = False, **kwargs) -> Dict[str, Any]:
    """
    Dedicated Discord Controller for JARVIS.
    Actions: 'open' | 'send_dm' | 'call' | 'join_vc' | 'leave_vc' | 'open_server'
    """
    action = (action or "open").lower()

    def legacy_result(result, **fields):
        # Preserve the public wrapper fields while retaining provider evidence.
        return {**result, **fields, "action": action}

    def browser_failure():
        from actions.browser_automation import ensure_cdp_chrome
        cdp = ensure_cdp_chrome()
        if cdp.get("success"):
            return None
        return {
            "success": False,
            "verified": False,
            "action": action,
            "message": cdp.get("message", "Controlled browser connect nahi hua.")
        }

    if action == "open":
        from actions.discord_automation import discord_provider
        return legacy_result(discord_provider.open())

    elif action == "send_dm":
        if not target:
            return {"success": False, "action": "send_dm", "message": "Target Discord user is required.", "verified": False}
        if not message:
            return {"success": False, "action": "send_dm", "message": "Message text is required.", "verified": False}

        resolution = resolve_discord_user(target)
        if resolution["status"] == "ambiguous":
            return {
                "success": False,
                "action": "send_dm",
                "message": resolution["message"],
                "requires_clarification": True,
                "verified": False
            }

        failure = browser_failure()
        if failure:
            return failure
        resolved_user = resolution["user"]["display_name"]
        from actions.discord_automation import discord_provider
        return legacy_result(discord_provider.send_message(resolved_user, message), target=resolved_user, message_text=message)

    elif action == "call":
        if not confirm_call:
            return {
                "success": False,
                "action": "call",
                "message": f"HIGH RISK: Initiating Discord call to '{target}' requires explicit user confirmation.",
                "requires_confirmation": True,
                "verified": False
            }

        resolution = resolve_discord_user(target)
        if resolution["status"] == "not_found":
            return {"success":False,"verified":False,"action":action,"message":resolution["message"]}
        if resolution["status"] == "ambiguous":
            return {"success":False,"verified":False,"requires_clarification":True,"message":resolution["message"]}
        failure = browser_failure()
        if failure:
            return failure
        from actions.discord_automation import discord_provider
        resolved_user = resolution["user"]["display_name"]
        return legacy_result(discord_provider.call(resolved_user, confirm_call=True), target=resolved_user)

    elif action in ("join_vc", "connect_voice", "join"):
        failure = browser_failure() if action == "join_vc" else None
        if failure:
            return failure
        from actions.discord_automation import discord_provider
        ch = target or kwargs.get("channel") or "General"
        return legacy_result(discord_provider.join_voice(ch), channel=ch)

    elif action in ("leave_vc", "disconnect_voice", "disconnect"):
        failure = browser_failure() if action == "leave_vc" else None
        if failure:
            return failure
        from actions.discord_automation import discord_provider
        return legacy_result(discord_provider.disconnect_voice())

    elif action == "mute":
        from actions.discord_automation import discord_provider
        return legacy_result(discord_provider.mute(True))

    elif action == "unmute":
        from actions.discord_automation import discord_provider
        return legacy_result(discord_provider.mute(False))

    elif action == "deafen":
        from actions.discord_automation import discord_provider
        desired = bool(kwargs.get("desired", True))
        return legacy_result(discord_provider.deafen(desired))

    return {
        "success": False,
        "action": action,
        "message": f"Unknown Discord action '{action}'.",
        "verified": False
    }
