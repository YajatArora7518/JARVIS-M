# Stage 7.1.2 Wake-Word Acoustic Report

**Status: NOT VERIFIED — USER SPEECH REQUIRED**

The runner prompts for `Jarvis`, `Hey Jarvis`, `Okay Jarvis`, and
`Jarvis, sun`, captures from the selected production microphone, transcribes
in memory, and passes the raw transcript to the existing
`WakeWordDetector`. This is transcription-gated matching, not an independent
acoustic classifier.

No positive, negative, missed, or false activation count is reported because
no controlled spoken sample was collected in this run.
