# Ollama and Hermes integration

Acceptance host, 22 November 2026. The application starts from the existing main.py and PyQt6 HUD. The command pipeline owns dispatch. Gemini Live retains its existing audio path and Charon configuration.

| Component | Observed |
| --- | --- |
| Ollama | Server 0.40.17. Loopback port 11434 responded to tags, model details and generation. The installed CLI is under LocalAppData/Programs/Ollama. |
| Model | qwen3.5:4b, 3,324,173,934 bytes. Completion, vision, tools and thinking capabilities advertised. Model metadata reports a 262,144-token maximum. The loaded test instance reported a 2,048-token context and 3,071,289,588 bytes of GPU allocation. |
| Host | AMD Ryzen 7 250, NVIDIA GeForce RTX 5050 Laptop GPU and 15.31 GiB usable system memory. |
| Hermes | Native installation under LocalAppData/hermes. CLI reported v0.23.3, local caafe5389ae5, Python 3.14.9 and OpenAI SDK 2.54.0. JARVIS itself ran on Python 3.14.6. |
| Interface | The adapter resolves the installation manifest's environment, starts its Python with isolated imports, and uses the installed run_agent.AIAgent and run_conversation. Hermes uses Ollama's OpenAI-compatible loopback endpoint. |
| Execution | Hermes emits JSON. JARVIS checks the returned observations against exactly those requested, authorizes them, then uses the existing TaskPlanner and registry. Hermes owns no device executor. A fresh temporary home contains each worker's state. |
| Supported prompts | “Hermes check CPU and RAM”, GPU and battery variations, and a Downloads organization plan in English or Hinglish using “Downloads”, “organize” and “plan”. Downloads preview produces text only. Other JARVIS tasks retain their existing routes. |

## Measured on this laptop

The first provider probe with the full default system prompt timed out at 100 seconds while loading. A subsequent short arithmetic prompt returned 7 in 59.8 seconds. On immediate repetition, the stream produced 7 in 0.14 seconds and completed. A separate warm request generated 28 tokens at 71.9 tokens/s, with 0.63 s total server time. These are individual measurements with different prompts and load conditions.

The JARVIS chat pipeline answered a six-word question locally. The live Hermes CPU and RAM command completed in 13.53 seconds with two verified registry results. The Downloads preview took 37.56 seconds and executed zero tools. A disposable profile's physics note produced an optics reminder suggestion in 13.45 seconds. The reminder store received no creation call. No model download was required.
