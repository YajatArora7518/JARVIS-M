import json
import re
import sys
from pathlib import Path


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR        = get_base_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"


PLANNER_PROMPT = """You are the planning module of JARVIS, a personal AI assistant.
Your job: break any user goal into a sequence of steps using ONLY the tools listed below.

ABSOLUTE RULES:
- NEVER use generated_code or write Python scripts. It does not exist.
- NEVER reference previous step results in parameters. Every step is independent.
- Use web_search for ANY information retrieval, research, or current data.
- Use file_controller to save content to disk.
- Use open_app to open applications and windows_system_controller for system/desktop controls.
- Max 5 steps. Use the minimum steps needed.

AVAILABLE TOOLS AND THEIR PARAMETERS:

open_app
  app_name: string (required)

web_search
  query: string (required) — write a clear, focused search query (including weather, news, prices)
  mode: "search" or "compare" (optional, default: search)
  items: list of strings (optional, for compare mode)
  aspect: string (optional, for compare mode)

browser_control
  action: "go_to" | "search" | "click" | "type" | "scroll" | "get_text" | "press" | "close" (required)
  url: string (for go_to)
  query: string (for search)
  text: string (for click/type)
  direction: "up" | "down" (for scroll)

file_controller
  action: "write" | "create_file" | "create_folder" | "read" | "list" | "delete" | "restore" | "move" | "copy" | "rename" | "find" | "archive" | "extract" | "duplicate_files" | "disk_usage" (required)
  path: string — use "desktop" for Desktop folder
  name: string — filename
  content: string — file content (for write/create_file)

windows_system_controller
  action: string — system, window, input, settings, startup, or desktop control (volume_set, brightness_set, close_app, minimize_window, maximize_window, restore_window, type, click, hotkey, press, scroll, screenshot, wallpaper, organize_desktop, lock_screen, etc.)
  capability: string (optional alternate key for action)
  description: string (optional)
  value: string (optional)
  args: object (optional)

screen_process
  text: string (required) — what to analyze or ask about the screen
  angle: "screen" | "camera" (optional)

whatsapp
  action: "open" | "open_chat" | "read" | "send" | "send_file" | "call" | "video_call" | "answer" | "decline" | "end_call" | "mute_call" | "unmute_call" | "camera_on" | "camera_off" (required)
  contact: string (optional)
  message: string (optional)
  force_send: boolean (optional)
  confirm_call: boolean (optional)

social_chat
  platform: "discord" | "instagram" | "youtube" | "whatsapp" (required)
  action: "send" | "read" | "open_chat" | "like" | "play_media" | "pause_media" (required)
  recipient: string (optional)
  message_text: string (optional)

reminder
  date: string YYYY-MM-DD (required)
  time: string HH:MM (required)
  message: string (required)

youtube_video
  action: "play" | "summarize" | "trending" (required)
  query: string (for play)

code_helper
  action: "write" | "edit" | "run" | "explain" (required)
  description: string (required)
  language: string (optional)
  output_path: string (optional)
  file_path: string (optional)

dev_agent
  description: string (required)
  language: string (optional)
EXAMPLES:

Goal: "research mechanical engineering and save it to a notepad file"
Steps:

web_search | query: "mechanical engineering overview definition history"
web_search | query: "mechanical engineering applications and future trends"
file_controller | action: write, path: desktop, name: mechanical_engineering.txt, content: "MECHANICAL ENGINEERING RESEARCH\n\nThis file will be filled with web research results."
open_app | app_name: "notepad"

Goal: "What is the price of Bitcoin"
Steps:

web_search | query: "Bitcoin price today USD"

Goal: "List the files on the desktop and find the largest 5 files"
Steps:

file_controller | action: list, path: desktop
file_controller | action: largest, path: desktop, count: 5

Goal: "Send John a message on WhatsApp saying there is a meeting tomorrow"
Steps:

whatsapp | action: send, contact: John, message: "There is a meeting tomorrow"

Goal: "Open the clock and set a reminder for 30 minutes later"
Steps:

reminder | date: [today], time: [now+30min], message: "Reminder"

OUTPUT — return ONLY valid JSON, no markdown, no explanation, no code blocks:
{
  "goal": "...",
  "steps": [
    {
      "step": 1,
      "tool": "tool_name",
      "description": "what this step does",
      "parameters": {},
      "critical": true
    }
  ]
}
"""


def _get_api_key() -> str:
    from config import get_api_key
    return get_api_key("gemini_api_key")


def create_plan(goal: str, context: str = "") -> dict:
    user_input = f"Goal: {goal}"
    if context:
        user_input += f"\n\nContext: {context}"

    # 1. Prefer local Ollama LLM via LocalAIProvider (Structured JSON)
    try:
        from core.local_ai_provider import get_local_ai_provider
        provider = get_local_ai_provider()
        steps = provider.plan(goal)
        if steps:
            formatted_steps = []
            for s in steps:
                tool_name = s.tool if s.tool != "generated_code" else "web_search"
                formatted_steps.append({
                    "step": s.step_number,
                    "tool": tool_name,
                    "description": s.description,
                    "parameters": s.arguments or {"query": s.description},
                    "critical": True
                })
            print(f"[Planner] [OK] Ollama Local Plan: {len(formatted_steps)} steps")
            return {"goal": goal, "steps": formatted_steps}
    except Exception as ollama_err:
        print(f"[Planner] Local Ollama plan generation skipped: {ollama_err}.")

    # 2. Cloud Fallback (Guarded by AI Policy)
    import core.ai_policy as ai_policy
    if not ai_policy.is_cloud_ai_allowed():
        logger = getattr(ai_policy, "logger", None)
        print("[Planner] Cloud AI disabled by policy. Using local fallback plan.")
        return _fallback_plan(goal)

    ai_policy.assert_cloud_ai_allowed("Gemini Planner")
    try:
        from google import genai
        from google.genai import types
        from config import get_model_name

        client = genai.Client(api_key=_get_api_key())
        response = client.models.generate_content(
            model=get_model_name(),
            contents=user_input,
            config=types.GenerateContentConfig(system_instruction=PLANNER_PROMPT),
        )
        text = (response.text or "").strip()
        text     = re.sub(r"```(?:json)?", "", text).strip().rstrip("`").strip()

        plan = json.loads(text)

        if "steps" not in plan or not isinstance(plan["steps"], list):
            raise ValueError("Invalid plan structure")

        for step in plan["steps"]:
            if step.get("tool") in ("generated_code",):
                print(f"[Planner] ⚠️ generated_code detected in step {step.get('step')} — replacing with web_search")
                desc = step.get("description", goal)
                step["tool"] = "web_search"
                step["parameters"] = {"query": desc[:200]}

        print(f"[Planner] ✅ Plan: {len(plan['steps'])} steps")
        for s in plan["steps"]:
            print(f"  Step {s['step']}: [{s['tool']}] {s['description']}")

        return plan

    except json.JSONDecodeError as e:
        print(f"[Planner] ⚠️ JSON parse failed: {e}")
        return _fallback_plan(goal)
    except Exception as e:
        print(f"[Planner] ⚠️ Planning failed: {e}")
        return _fallback_plan(goal)


def _fallback_plan(goal: str) -> dict:
    print("[Planner] [FALLBACK] Using deterministic local fallback plan")
    return {
        "goal": goal,
        "steps": [
            {
                "step": 1,
                "tool": "web_search",
                "description": f"Search for: {goal}",
                "parameters": {"query": goal},
                "critical": True
            }
        ]
    }


def replan(goal: str, completed_steps: list, failed_step: dict, error: str) -> dict:
    # 1. Try local Ollama replanning first
    try:
        from core.local_ai_provider import get_local_ai_provider
        provider = get_local_ai_provider()
        steps = provider.plan(f"Revise plan for goal '{goal}'. Failed step: {failed_step.get('description', '')}. Error: {error}")
        if steps:
            formatted_steps = []
            for s in steps:
                formatted_steps.append({
                    "step": s.step_number,
                    "tool": s.tool if s.tool != "generated_code" else "web_search",
                    "description": s.description,
                    "parameters": s.arguments or {"query": s.description},
                    "critical": True
                })
            print(f"[Planner] 🔄 Local Ollama Revised plan: {len(formatted_steps)} steps")
            return {"goal": goal, "steps": formatted_steps}
    except Exception as oe:
        print(f"[Planner] Local replan error: {oe}")

    # 2. Cloud Fallback (Guarded by AI Policy)
    import core.ai_policy as ai_policy
    if not ai_policy.is_cloud_ai_allowed():
        print("[Planner] Cloud AI disabled by policy. Using fallback replan.")
        return _fallback_plan(goal)

    ai_policy.assert_cloud_ai_allowed("Gemini Replan")
    completed_summary = "\n".join(
        f"  - Step {s['step']} ({s['tool']}): DONE" for s in completed_steps
    )

    prompt = f"""Goal: {goal}

Already completed:
{completed_summary if completed_summary else '  (none)'}

Failed step: [{failed_step.get('tool')}] {failed_step.get('description')}
Error: {error}

Create a REVISED plan for the remaining work only. Do not repeat completed steps."""

    try:
        from google import genai
        from google.genai import types
        from config import get_model_name

        client = genai.Client(api_key=_get_api_key())
        response = client.models.generate_content(
            model=get_model_name(),
            contents=prompt,
            config=types.GenerateContentConfig(system_instruction=PLANNER_PROMPT),
        )
        text = (response.text or "").strip()
        text     = re.sub(r"```(?:json)?", "", text).strip().rstrip("`").strip()
        plan     = json.loads(text)

        for step in plan.get("steps", []):
            if step.get("tool") == "generated_code":
                step["tool"] = "web_search"
                step["parameters"] = {"query": step.get("description", goal)[:200]}

        print(f"[Planner] 🔄 Revised plan: {len(plan['steps'])} steps")
        return plan
    except Exception as e:
        print(f"[Planner] ⚠️ Replan failed: {e}")
        return _fallback_plan(goal)