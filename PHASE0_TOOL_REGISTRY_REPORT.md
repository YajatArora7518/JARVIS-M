# Phase 0 tool registry — 2026-11-17

## Phase 0.2 update — 2026-11-17

Guarded runtime registration confirms 73 tools. 36 lazy targets resolve; 34 wrappers require deeper resolution; file_controller, youtube_video and visual_agent imports are blocked by isolation. Required schema keys all occur in properties; semantic argument validation is not certified.
See PHASE02_FINAL_CLOSURE_REPORT.md and PHASE02_TEST_EVIDENCE_FINAL.json for current evidence and limitations. Earlier dated findings below remain historical.

Current runtime import reports 73 names, 73 unique names. All registered handler objects callable and schemas dictionaries. Static literal Tool declarations have no duplicate names. Lazy wrappers were not all resolved or executed; this does not certify every target dependency or complete schema semantics. Overlapping capabilities (browser_control/browser intelligence; communication tools) are not automatically duplicate registrations.

```text
 73 unique 73
open_app True True MEDIUM
web_search True True LOW
fetch_webpage True True LOW
weather_report True True LOW
computer_settings True True MEDIUM
computer_control True True MEDIUM
file_controller True True MEDIUM
browser_control True True MEDIUM
code_helper True True MEDIUM
dev_agent True True HIGH
reminder True True LOW
social_chat True True MEDIUM
file_processor True True LOW
study_document True True LOW
contact_directory True True LOW
youtube_video True True LOW
desktop_control True True LOW
game_updater True True LOW
flight_finder True True LOW
chrome_profile True True MEDIUM
whatsapp True True MEDIUM
whatsapp_open True True LOW
whatsapp_search_contact True True LOW
whatsapp_open_chat True True LOW
whatsapp_send_message True True MEDIUM
whatsapp_reply True True MEDIUM
whatsapp_voice_call True True HIGH
whatsapp_video_call True True HIGH
whatsapp_read_messages True True LOW
send_message True True MEDIUM
telegram True True MEDIUM
discord True True MEDIUM
windows_startup True True MEDIUM
college_mode True True LOW
camera_control True True LOW
assistant_access True True LOW
discord_connect_voice True True MEDIUM
discord_disconnect_voice True True LOW
discord_mute True True LOW
discord_unmute True True LOW
mic_control True True MEDIUM
system_info True True LOW
cpu_info True True LOW
memory_info True True LOW
gpu_info True True LOW
battery_info True True LOW
disk_info True True LOW
network_info True True LOW
process_info True True LOW
installed_apps_info True True LOW
active_windows_info True True LOW
audio_devices_info True True LOW
filesystem_info True True LOW
create_script True True MEDIUM
run_script True True MEDIUM
windows_service_control True True HIGH
windows_system_controller True True MEDIUM
capability_info True True LOW
service_discovery True True LOW
read_notifications True True LOW
make_call True True HIGH
read_call_log True True LOW
send_sms True True MEDIUM
read_sms True True LOW
social_action True True MEDIUM
mobile_gateway True True MEDIUM
unified_connection_status True True LOW
visual_agent True True MEDIUM
workflow_engine True True MEDIUM
macro_executor True True MEDIUM
notes_manager True True LOW
personal_profile True True LOW
model_3d True True MEDIUM
STATIC_DUPLICATES []

```


## Phase 0.1 evidence addendum — 2026-11-17

Phase 0.1: runtime registry still has 73 unique entries. Every schema has dictionary properties, list required, and required keys present in properties. This is structural validation, not full type/semantic validation. Lazy module_path/func_name closure references examined: every ordinary lazy target matched a top-level AST function; inline wrappers/telemetry adapters are not that proxy form. Dynamic imports of all targets remain UNVERIFIED to avoid initialization side effects. No handler invoked.

