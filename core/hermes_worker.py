"""Run only in the installed Hermes Python environment, with a disposable home."""
import json
import sys


def local_transport(event, args):
    if event in {"socket.connect", "socket.getaddrinfo"}:
        address = args[1] if event == "socket.connect" else args
        host = str(address[0] or "")
        try:
            port = int(address[1])
        except (TypeError, ValueError, IndexError):
            port = -1
        if host not in {"127.0.0.1", "localhost"} or port != 11434:
            raise PermissionError("Only the loopback Ollama service is available.")


def _handle_task(AIAgent, task):
    try:
        preview = task.get("kind") == "downloads_preview"
        if preview:
            schema = {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 4}
            user_prompt = "Plan how to organize Downloads. Mention the existing filesystem_info tool for inspection. Do not execute any operation."
            instructions = "Give 2 to 4 short plain-language future steps as a JSON array of strings. Planning only. Do not claim files were inspected."
        else:
            schema = {"type": "array", "items": {"type": "string", "enum": task["tools"]}}
            user_prompt = "Plan these requested local observations: " + ", ".join(task["tools"])
            instructions = "Return only a JSON array of requested tool names, each once, in a suitable execution order."
        agent = AIAgent(model=task["model"], provider="custom", api_key="ollama",
                        base_url="http://127.0.0.1:11434/v1", enabled_toolsets=[],
                        max_iterations=1, max_tokens=256,
                        reasoning_config={"enabled": False},
                        request_overrides={"extra_body": {"think": False, "temperature": 0,
                            "response_format": {"type": "json_schema", "json_schema": {"name": "observations",
                                "schema": schema}}}}, quiet_mode=True, skip_context_files=True,
                        skip_memory=True, skip_background_review=True, run_budget_seconds=90)
        try:
            if agent.tools or agent.valid_tool_names:
                raise RuntimeError("Hermes native tools are active.")
            result = agent.run_conversation(user_prompt, system_message=instructions)
            print("JARVIS_PLAN=" + json.dumps(result.get("final_response")), flush=True)
        finally:
            try:
                agent.close()
            except Exception:
                pass
    except Exception as exc:
        print("JARVIS_PLAN_ERROR=" + json.dumps(type(exc).__name__), flush=True)


def main():
    sys.addaudithook(local_transport)
    from run_agent import AIAgent
    print("JARVIS_HERMES_READY", flush=True)
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        line = line.strip()
        if not line:
            continue
        try:
            task = json.loads(line)
        except Exception:
            continue
        if task.get("cmd") == "exit":
            break
        _handle_task(AIAgent, task)


if __name__ == "__main__":
    main()
