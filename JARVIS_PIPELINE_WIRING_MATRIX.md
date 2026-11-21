# Runtime wiring and evidence

| Input and destination | Verification |
| --- | --- |
| Chat → command pipeline → current time | Live process returned COMPLETED with a verified clock result. |
| Chat → multi-tier engine → Ollama | Live local inference. Model identity appeared in runtime telemetry. |
| Chat → Hermes → Ollama → JARVIS permission gate → registry | Live CPU and RAM values. Both steps reached VERIFIED. Worker aborts if native Hermes tools are active. |
| Downloads plan → Hermes → chat | Four proposed steps. No filesystem tool execution. |
| Notes → JARVIS registry → local inference → reminder suggestion | Synthetic note in a temporary profile, real local model. Suggestion only. |
| WhatsApp correction → last recorded call state | Live command returned IDLE and no new call attempt. This is process-local history, not peer status. |
| PyQt6 dashboard → WebChannel → worker → response | Real window/event-loop and command bridge covered by regression. Local AI and Hermes also exercised through an unshown production dashboard. Speech requests captured. |
| Voice → Gemini Live → Charon | Configuration, routing, replay protection and fallback covered in regression. Physical microphone, external Gemini session and audible synthesis require separate live acceptance. |
| Accounts and college → Google services | Profile switching and local token storage tested. External OAuth consent, institution access and live inbox reads were outside these tests. |
| Windows, markets, academic features and security monitor | Isolated regression with disposable state. Network prices, endpoint events and external device operations were simulated when required. |
| Basic Mode and restart | Tool and Qt regression, planner persistence, and offline command checks. Clean Windows account acceptance is tracked separately. |

A verified call-state read cannot establish an earlier recipient connection. A generated answer cannot establish an action. All tests involving message or call dispatch used fixtures.
