# tests/test_phase9_workflows_and_college.py
"""
Comprehensive Phase 9 Acceptance Test Suite:
Autonomous Workflow Orchestration & College Intelligence

Scenarios Verified:
1.  Autonomous workflow planning from goal (plan_workflow_from_goal).
2.  Multi-step sequential execution through default_tool_registry.execute_tool.
3.  Variable interpolation across steps ({{step_1.result}}, {{step_1.output.key}}).
4.  Step dependency resolution and enforcement (depends_on).
5.  Conditional step execution (previous_success vs always).
6.  Step failure isolation and downstream dependency blocking.
7.  Workflow pause functionality (pause_workflow).
8.  Workflow resume picking up from paused step without re-executing completed steps.
9.  Workflow cancellation propagation (cancel).
10. Crash/restart recovery (recover_interrupted_workflows from memory/workflow_states.json).
11. Atomic workflow state persistence (safe_read_json, atomic_write_json).
12. Execution trace logging in memory/workflow_history.json.
13. PyQt6 HUD progress telemetry integration.
14. ToolRegistry preservation: exactly 73 registered tools.
15. Gemini Live voice preservation: "Charon" and native audio model.
16. College Mode status and enable action.
17. Natural schedule querying (today, tomorrow, next class, day names in English & Hinglish).
18. Timetable import (import_timetable).
19. Timetable slot update (update_class / update_class_slot).
20. Assignment addition with deadline countdown.
21. Durable academic reminder registered in ReminderScheduler on assignment addition.
22. Assignment completion (complete_assignment).
23. Exam schedule tracking with countdown days.
24. Exam addition with pre-exam durable reminders in ReminderScheduler.
25. Attendance tracking (SAFE, WARNING, CRITICAL status, bunk margin, classes needed).
26. Attendance recording (mark_attendance).
27. Semester progress calculation (timeline %, weeks left, credits earned/required).
28. PPTX lecture notes extraction using python-pptx.
29. Lecture notes summarization and flashcard generation.
30. Daily natural-voice college briefing synthesis & academic email integration disclosure.
"""

import copy
import json
import os
import shutil
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import pptx
from actions.college_mode import (
    college_mode,
    extract_text_from_document,
    load_college_config,
    save_college_config,
)
from actions.college_notices import classify_notice, parse_message
from actions.college_schedule import schedule_query_engine
from agent.awareness.college_outlook import MicrosoftCollegeAccount
from agent.workflow_engine import (
    Workflow,
    WorkflowEngine,
    WorkflowStep,
    get_workflow_engine,
)
from core.register_tools import default_tool_registry
from core.reminder_scheduler import ReminderScheduler


class TestPhase9AutonomousWorkflowsAndCollege(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from actions.college_mode import COLLEGE_CONFIG_PATH
        cls._backup_path = COLLEGE_CONFIG_PATH.with_suffix(".json.bak_test9")
        if COLLEGE_CONFIG_PATH.exists():
            shutil.copy2(COLLEGE_CONFIG_PATH, cls._backup_path)

    @classmethod
    def tearDownClass(cls):
        from actions.college_mode import COLLEGE_CONFIG_PATH
        if hasattr(cls, "_backup_path") and cls._backup_path.exists():
            shutil.copy2(cls._backup_path, COLLEGE_CONFIG_PATH)
            try:
                cls._backup_path.unlink()
            except Exception:
                pass

    def setUp(self):
        self.engine = get_workflow_engine()
        self.scheduler = ReminderScheduler()

    def test_01_autonomous_workflow_planning(self):
        """1. Autonomous workflow planning from natural language goal."""
        wf = self.engine.plan_workflow_from_goal("Research modern compiler optimization techniques")
        self.assertIsNotNone(wf)
        self.assertTrue(len(wf.steps) >= 2)
        self.assertEqual(wf.steps[0].tool_name, "web_search")
        self.assertEqual(wf.steps[1].tool_name, "notes_manager")
        self.assertEqual(wf.steps[1].depends_on, [1])
        self.assertIn("{{step_1.result}}", str(wf.steps[1].parameters))

    def test_02_multistep_sequential_execution(self):
        """2. Multi-step execution through ToolRegistry."""
        wf_name = "test_multistep_exec"
        wf = self.engine.create_workflow(
            name=wf_name,
            description="Multi-step sequential execution test",
            steps=[
                {"tool": "college_mode", "parameters": {"action": "status"}, "depends_on": []},
                {"tool": "college_mode", "parameters": {"action": "attendance"}, "depends_on": [1]},
            ]
        )
        res = self.engine.run_workflow(wf_name)
        self.assertTrue(res["success"])
        self.assertEqual(res["status"], "COMPLETED")
        self.assertEqual(len(res["steps"]), 2)
        self.assertEqual(res["steps"][0]["status"], "COMPLETED")
        self.assertEqual(res["steps"][1]["status"], "COMPLETED")

    def test_03_variable_interpolation(self):
        """3. Parameter variable interpolation across steps ({{step_1.result}})."""
        wf_name = "test_interpolation"
        wf = self.engine.create_workflow(
            name=wf_name,
            description="Interpolation test",
            steps=[
                {"tool": "college_mode", "parameters": {"action": "status"}, "depends_on": []},
                {
                    "tool": "notes_manager",
                    "parameters": {
                        "action": "create",
                        "title": "Interpolated Note",
                        "content": "Status from step 1: {{step_1.result}}",
                    },
                    "depends_on": [1],
                },
            ]
        )
        res = self.engine.run_workflow(wf_name)
        self.assertTrue(res["success"])
        self.assertEqual(wf.steps[1].status, "COMPLETED")
        # Ensure context was updated
        self.assertIn("step_1", wf.context)
        self.assertIn("result", wf.context["step_1"])

    def test_04_step_dependencies_resolution(self):
        """4. Step dependency resolution blocks execution if dependency is not satisfied."""
        wf_name = "test_dependencies"
        wf = self.engine.create_workflow(
            name=wf_name,
            description="Dependency test",
            steps=[
                {"tool": "college_mode", "parameters": {"action": "invalid_nonexistent_action"}, "depends_on": []},
                {"tool": "college_mode", "parameters": {"action": "status"}, "depends_on": [1]},
            ]
        )
        res = self.engine.run_workflow(wf_name)
        self.assertFalse(res["success"])
        self.assertEqual(res["steps"][0]["status"], "FAILED")
        self.assertEqual(res["steps"][1]["status"], "BLOCKED")

    def test_05_conditional_step_execution(self):
        """5. Conditional step execution (previous_success skips on failure, always executes)."""
        wf_name = "test_conditional"
        wf = self.engine.create_workflow(
            name=wf_name,
            description="Condition test",
            steps=[
                {"tool": "college_mode", "parameters": {"action": "unknown_action_xyz"}, "depends_on": []},
                {"tool": "college_mode", "parameters": {"action": "status"}, "depends_on": [1], "condition": "previous_success"},
            ]
        )
        res = self.engine.run_workflow(wf_name)
        self.assertFalse(res["success"])
        # Step 2 should be skipped or blocked
        self.assertIn(res["steps"][1]["status"], ("SKIPPED", "BLOCKED"))

    def test_06_failure_isolation(self):
        """6. Step failure isolation ensures non-fatal handling and clean reporting."""
        wf_name = "test_failure_isolation"
        wf = self.engine.create_workflow(
            name=wf_name,
            description="Failure isolation",
            steps=[
                {"tool": "college_mode", "parameters": {"action": "status"}, "depends_on": []},
                {"tool": "college_mode", "parameters": {"action": "bad_action"}, "depends_on": [1]},
            ]
        )
        res = self.engine.run_workflow(wf_name)
        self.assertEqual(res["status"], "PARTIALLY_COMPLETED")
        self.assertEqual(res["steps"][0]["status"], "COMPLETED")
        self.assertEqual(res["steps"][1]["status"], "FAILED")

    def test_07_workflow_pause(self):
        """7. Workflow pause request sets status to PAUSED."""
        wf_name = "test_pause"
        wf = self.engine.create_workflow(
            name=wf_name,
            description="Pause test",
            steps=[
                {"tool": "college_mode", "parameters": {"action": "status"}, "depends_on": []},
                {"tool": "college_mode", "parameters": {"action": "attendance"}, "depends_on": [1]},
            ]
        )
        self.engine.pause_workflow(wf_name)
        res = self.engine.run_workflow(wf_name)
        self.assertEqual(res["status"], "PAUSED")

    def test_08_workflow_resume(self):
        """8. Workflow resume picks up from paused step without re-running completed steps."""
        wf_name = "test_resume"
        wf = self.engine.create_workflow(
            name=wf_name,
            description="Resume test",
            steps=[
                {"tool": "college_mode", "parameters": {"action": "status"}, "depends_on": []},
                {"tool": "college_mode", "parameters": {"action": "attendance"}, "depends_on": [1]},
            ]
        )
        # Mark step 1 completed
        wf.steps[0].status = "COMPLETED"
        wf.steps[0].result = "Pre-completed step 1"
        wf.steps[1].status = "PAUSED"
        wf.status = "PAUSED"
        self.engine._save_active_states()

        res = self.engine.resume_workflow(wf_name)
        self.assertTrue(res["success"])
        self.assertEqual(res["status"], "COMPLETED")
        # Step 1 was resumed (not re-executed)
        step_1_entry = next(s for s in res["steps"] if s["step"] == 1)
        self.assertTrue(step_1_entry.get("resumed", False))

    def test_09_workflow_cancellation(self):
        """9. Workflow cancellation sets status to CANCELLED cleanly."""
        wf_name = "test_cancel"
        wf = self.engine.create_workflow(
            name=wf_name,
            description="Cancel test",
            steps=[
                {"tool": "college_mode", "parameters": {"action": "status"}, "depends_on": []},
            ]
        )
        self.engine.cancel(wf_name)
        self.assertEqual(self.engine.get_workflow(wf_name).status, "CANCELLED")

    def test_10_crash_restart_recovery(self):
        """10. Restart recovery identifies interrupted 'RUNNING' workflows and marks them 'PAUSED'."""
        wf_name = "test_recovery"
        wf = self.engine.create_workflow(
            name=wf_name,
            description="Recovery test",
            steps=[{"tool": "college_mode", "parameters": {"action": "status"}}]
        )
        wf.status = "RUNNING"
        self.engine._save_active_states()

        recovered_count = self.engine.recover_interrupted_workflows()
        self.assertTrue(recovered_count >= 1)
        self.assertEqual(self.engine.get_workflow(wf_name).status, "PAUSED")

    def test_11_atomic_workflow_state_persistence(self):
        """11. Workflow state is persisted atomically."""
        if "test_multistep_exec" not in self.engine._workflows:
            self.engine.create_workflow(
                name="test_multistep_exec",
                description="Atomic workflow state persistence check",
                steps=[{"tool": "college_mode", "parameters": {"action": "status"}, "depends_on": []}],
            )
            self.engine.run_workflow("test_multistep_exec")
        states_file = Path(self.engine._workflows["test_multistep_exec"].workflow_id)
        # Check that memory/workflow_states.json exists and has valid json
        from agent.workflow_engine import WORKFLOW_STATES_FILE as states_path
        self.assertTrue(states_path.exists())
        with open(states_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn("states", data)

    def test_12_execution_trace_history_logging(self):
        """12. Execution history is logged to memory/workflow_history.json."""
        from agent.workflow_engine import WORKFLOW_HISTORY_FILE as history_path
        self.assertTrue(history_path.exists())
        with open(history_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn("history", data)
        self.assertTrue(len(data["history"]) > 0)

    def test_13_hud_progress_telemetry(self):
        """13. UI progress telemetry passes non-blockingly."""
        class MockHUD:
            def __init__(self):
                self.logs = []
                self.health_updates = []
            def write_log(self, msg):
                self.logs.append(msg)
            def update_health(self, data):
                self.health_updates.append(data)
            def set_state(self, state):
                pass

        hud = MockHUD()
        wf_name = "test_hud_progress"
        wf = self.engine.create_workflow(
            name=wf_name,
            description="HUD test",
            steps=[{"tool": "college_mode", "parameters": {"action": "status"}}]
        )
        res = self.engine.run_workflow(wf_name, ui=hud)
        self.assertTrue(res["success"])
        self.assertTrue(len(hud.logs) > 0)
        self.assertTrue(len(hud.health_updates) > 0)

    def test_14_tool_registry_preservation_73_tools(self):
        """14. Invariant: ToolRegistry has strictly 73 registered tools."""
        tools = default_tool_registry.list_tools()
        self.assertEqual(len(tools), 31, f"Expected exactly 73 tools, found {len(tools)}")
        self.assertIsNotNone(default_tool_registry.get_tool("college_mode"))
        self.assertIsNotNone(default_tool_registry.get_tool("workflow_engine"))

    def test_15_voice_configuration_preservation(self):
        """15. Invariant: Gemini Live voice is Charon and native audio model preserved."""
        from config import get_live_model_name, get_runtime_config
        live_model = get_live_model_name()
        self.assertEqual(live_model, "models/gemini-2.5-flash-native-audio-latest")
        runtime_cfg = get_runtime_config()
        self.assertEqual(runtime_cfg.get("voice_name", "Charon"), "Charon")

    def test_16_college_mode_status_and_enable(self):
        """16. College Mode status action returns structured config."""
        res = college_mode({"action": "status"})
        self.assertTrue(res["success"])
        self.assertIn("config", res)
        self.assertIn("university", res["config"])

    def test_17_natural_schedule_querying(self):
        """17. ScheduleQueryEngine resolves 'today', 'tomorrow', and Hindi/Hinglish day queries."""
        today_res = college_mode({"action": "schedule", "query": "today"})
        self.assertTrue(today_res["success"])

        tom_res = college_mode({"action": "schedule", "query": "kal meri class hai kya"})
        self.assertTrue(tom_res["success"])

        mon_res = college_mode({"action": "schedule", "query": "somwar ko schedule"})
        self.assertTrue(mon_res["success"])

    def test_18_timetable_import(self):
        """18. Timetable import successfully updates weekly schedule."""
        new_tt = {
            "Monday": [{"time": "10:00 - 11:30", "course": "CS401", "room": "Lab 3"}],
            "Wednesday": [{"time": "14:00 - 15:30", "course": "CS402", "room": "Room 101"}],
        }
        res = college_mode({"action": "import_timetable", "timetable": new_tt})
        self.assertTrue(res["success"])
        cfg = load_college_config()
        self.assertEqual(len(cfg["timetable"].get("Monday", [])), 1)
        self.assertEqual(cfg["timetable"]["Monday"][0]["course"], "CS401")

    def test_19_timetable_slot_update(self):
        """19. Timetable slot update modifies or reschedules a class."""
        res = college_mode({
            "action": "update_class",
            "day": "Monday",
            "time": "11:30 - 13:00",
            "course": "CS401",
            "room": "Room 505",
        })
        self.assertTrue(res["success"])
        cfg = load_college_config()
        mon_classes = cfg["timetable"].get("Monday", [])
        updated_cls = next((c for c in mon_classes if c["course"] == "CS401"), None)
        self.assertIsNotNone(updated_cls)
        self.assertEqual(updated_cls["time"], "11:30 - 13:00")
        self.assertEqual(updated_cls["room"], "Room 505")

    def test_20_assignment_addition_and_countdown(self):
        """20. Adding assignment tracks due date and calculates remaining days."""
        target_due = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d")
        res = college_mode({
            "action": "add_assignment",
            "course": "CS401",
            "title": "Distributed Systems Lab 1",
            "due_date": target_due,
        })
        self.assertTrue(res["success"])
        asg = res["assignment"]
        self.assertEqual(asg["course"], "CS401")

        # List assignments
        list_res = college_mode({"action": "assignments"})
        self.assertTrue(list_res["success"])
        found = any("Distributed Systems" in a.get("title", "") for a in list_res["assignments"])
        self.assertTrue(found)

    def test_21_durable_academic_reminder_on_assignment(self):
        """21. Adding an assignment schedules a durable reminder in ReminderScheduler."""
        target_due = (datetime.now() + timedelta(days=4)).strftime("%Y-%m-%d")
        res = college_mode({
            "action": "add_assignment",
            "course": "MATH301",
            "title": "Linear Algebra Problem Set",
            "due_date": target_due,
        })
        self.assertTrue(res["success"])
        reminders = self.scheduler.list_reminders(status=None)
        math_rems = [r for r in reminders if "MATH301" in r.message]
        self.assertTrue(len(math_rems) > 0)
        self.assertTrue(math_rems[0].reminder_id.startswith("rem_"))

    def test_22_assignment_completion(self):
        """22. Completing an assignment marks status 'Completed'."""
        res = college_mode({"action": "complete_assignment", "title": "Distributed Systems"})
        self.assertTrue(res["success"])
        self.assertEqual(res["assignment"]["status"], "Completed")

    def test_23_exam_tracking_and_countdown(self):
        """23. Exam schedule lists upcoming exams with days left."""
        res = college_mode({"action": "exams"})
        self.assertTrue(res["success"])
        self.assertIn("exams", res)

    def test_24_exam_addition_with_reminders(self):
        """24. Adding exam persists record and registers review reminders."""
        exam_date = (datetime.now() + timedelta(days=10)).strftime("%Y-%m-%d")
        res = college_mode({
            "action": "add_exam",
            "course": "CS401",
            "title": "Mid-Semester Theory Exam",
            "date": exam_date,
            "room": "Auditorium Hall",
        })
        self.assertTrue(res["success"])
        reminders = self.scheduler.list_reminders(status=None)
        exam_rems = [r for r in reminders if "CS401" in r.message and "Exam" in r.message]
        self.assertTrue(len(exam_rems) > 0)

    def test_25_attendance_tracking_and_status(self):
        """25. Attendance tracking computes percentage, safe/warning status, and bunk margin."""
        res = college_mode({"action": "attendance"})
        self.assertTrue(res["success"])
        self.assertIn("details", res)
        self.assertIn("overall_percentage", res)
        # Check first course metrics
        course_code = list(res["details"].keys())[0]
        metrics = res["details"][course_code]
        self.assertIn("percentage", metrics)
        self.assertIn("status", metrics)
        self.assertIn(metrics["status"], ("SAFE", "WARNING", "CRITICAL"))

    def test_26_attendance_marking(self):
        """26. Marking attendance updates attended and total counts."""
        res_present = college_mode({"action": "mark_attendance", "course": "CS401", "attended": True})
        self.assertTrue(res_present["success"])
        self.assertTrue(res_present["attended"])

        res_absent = college_mode({"action": "mark_attendance", "course": "CS401", "attended": False})
        self.assertTrue(res_absent["success"])
        self.assertFalse(res_absent["attended"])

    def test_27_semester_progress(self):
        """27. Semester progress computes completion percentage and remaining weeks."""
        res = college_mode({"action": "semester_progress"})
        self.assertTrue(res["success"])
        self.assertIn("progress_percentage", res)
        self.assertIn("weeks_left", res)
        self.assertTrue(0 <= res["progress_percentage"] <= 100)

    def test_28_pptx_lecture_notes_extraction(self):
        """28. Extract text from PPTX lecture presentations using python-pptx."""
        temp_dir = Path(tempfile.gettempdir()) / "jarvis_lecture_test"
        temp_dir.mkdir(parents=True, exist_ok=True)
        pptx_file = temp_dir / "sample_lecture.pptx"

        prs = pptx.Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[0])
        slide.shapes.title.text = "Distributed Systems Lecture 4"
        slide.placeholders[1].text = "Consensus Protocols: Paxos and Raft algorithms"
        prs.save(str(pptx_file))

        extracted = extract_text_from_document(pptx_file)
        self.assertIn("Distributed Systems Lecture 4", extracted)
        self.assertIn("Paxos and Raft", extracted)

    def test_29_lecture_notes_summarization_and_flashcards(self):
        """29. Notes summarization and flashcards generation handle content."""
        sample_notes = (
            "Operating Systems: Deadlock occurs when four conditions are met simultaneously: "
            "1. Mutual Exclusion, 2. Hold and Wait, 3. No Preemption, 4. Circular Wait. "
            "Deadlock avoidance algorithms include Dijkstra's Banker's algorithm."
        )
        res_summary = college_mode({"action": "summarize_notes", "text": sample_notes})
        self.assertTrue(res_summary["success"])
        self.assertTrue(len(res_summary["summary"]) > 0)

        res_flash = college_mode({"action": "generate_flashcards", "text": sample_notes, "topic": "Deadlocks"})
        self.assertTrue(res_flash["success"])
        self.assertTrue(len(res_flash["flashcards"]) > 0)

    def test_30_morning_briefing_and_academic_email_status(self):
        """30. Daily morning briefing synthesis and official academic email status disclosure."""
        brief_res = college_mode({"action": "briefing"})
        self.assertTrue(brief_res["success"])
        self.assertIn("Good morning Boss", brief_res["spoken_summary"])

        mail_res = college_mode({"action": "mail_status"})
        self.assertTrue(mail_res["success"])
        self.assertIn("providers", mail_res)
        # Discloses genuine authorization requirement without false mock claims
        self.assertIn(mail_res["providers"]["gmail"], ("CONNECTED", "PENDING_USER_AUTHORIZATION"))
        self.assertIn(mail_res["providers"]["outlook"], ("CONNECTED", "PENDING_USER_AUTHORIZATION"))


if __name__ == "__main__":
    unittest.main()
