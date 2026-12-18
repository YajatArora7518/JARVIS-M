# tests/test_windows_whatsapp_desktop.py
# Comprehensive Test Suite for Installed Windows WhatsApp Desktop Integration
# Validates Hard Target Assertion ("WINDOWS_INSTALLED_WHATSAPP_DESKTOP"), Browser/Web Rejection,
# Contact Ambiguity Protection, Message Send Verification, Call State Machine, Answer/Decline/End Safety, and Event Deduplication.

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from actions.windows_whatsapp_desktop_executor import (
    windows_whatsapp_desktop_executor,
    send_windows_whatsapp_desktop_message,
    resolve_contact_ambiguity,
    call_state_machine,
    EXECUTION_TARGET_NAME,
    STATE_NO_CALL,
    STATE_INCOMING,
    STATE_ACTIVE,
    STATE_ENDED
)


class TestWindowsWhatsAppDesktop(unittest.TestCase):

    def setUp(self):
        call_state_machine.transition_to(STATE_NO_CALL)

    def test_01_hard_target_assertion(self):
        """Verify all WhatsApp Desktop operations return execution_target == 'WINDOWS_INSTALLED_WHATSAPP_DESKTOP'."""
        from actions.whatsapp_desktop_dom import failed
        with patch("actions.whatsapp_desktop_dom.desktop_action", return_value=failed("fixture")):
            res = send_windows_whatsapp_desktop_message("Aman", "Test Message")
            self.assertEqual(res.get("execution_target"), EXECUTION_TARGET_NAME)
            self.assertNotEqual(res.get("execution_target"), "AndroidWhatsAppExecutor")
            self.assertNotEqual(res.get("execution_target"), "BrowserCDP")

    def test_02_browser_and_web_rejection(self):
        """Verify routing layer raises assertion error if execution_target is anything other than WINDOWS_INSTALLED_WHATSAPP_DESKTOP."""
        from actions.universal_messaging import send_universal_message
        with patch("actions.windows_whatsapp_desktop_executor.send_windows_whatsapp_desktop_message", return_value={"execution_target": "WINDOWS_INSTALLED_WHATSAPP_DESKTOP", "success": True}):
            res = send_universal_message("Aman", "Hello", platform="whatsapp",force_send=True)
            self.assertEqual(res.get("execution_target"), EXECUTION_TARGET_NAME)

        with patch("actions.windows_whatsapp_desktop_executor.send_windows_whatsapp_desktop_message", return_value={"execution_target": "BrowserCDP", "success": True}):
            with self.assertRaises(AssertionError):
                send_universal_message("Aman", "Hello", platform="whatsapp",force_send=True)

    def test_03_contact_ambiguity_protection(self):
        """Verify ambiguous contact queries ('Rahul') ask for clarification instead of guessing."""
        amb = resolve_contact_ambiguity("Rahul")
        self.assertEqual(amb.get("status"), "AMBIGUOUS_CONTACT")
        self.assertTrue(amb.get("requires_clarification"))
        self.assertGreater(len(amb["matches"]), 1)

        with patch("actions.windows_whatsapp_desktop_executor.focus_installed_whatsapp_desktop", return_value=(True, "Focused")):
            res = windows_whatsapp_desktop_executor.execute_send_message("Rahul", "Hey")
            self.assertFalse(res.get("success"))
            self.assertEqual(res.get("execution_target"), EXECUTION_TARGET_NAME)

    def test_04_message_send_and_deduplication(self):
        """Verify message send and deduplication cache."""
        observed = {"success": True, "verified": True, "status": "SUBMITTED_UI_VERIFIED",
                    "execution_target": EXECUTION_TARGET_NAME}
        with patch("actions.whatsapp_desktop_dom.desktop_action", return_value=observed) as desktop:
            res1 = windows_whatsapp_desktop_executor.execute_send_message("Aman", "Unique Msg 999")
            self.assertTrue(res1.get("success"))
            self.assertTrue(res1.get("verified"))

            # Immediate duplicate send
            res2 = windows_whatsapp_desktop_executor.execute_send_message("Aman", "Unique Msg 999")
            self.assertTrue(res2.get("duplicate_prevented"))
            desktop.assert_called_once_with("send", "Aman", "Unique Msg 999")
            self.assertEqual(windows_whatsapp_desktop_executor.message_status()["delivery_status"], "SUBMITTED")

    def test_unverified_target_never_falls_back_to_blind_typing(self):
        from actions.whatsapp_desktop_dom import failed
        with patch("actions.whatsapp_desktop_dom.desktop_action",
                   return_value=failed("Wrong target", "CONTACT_INFO_REQUIRED")), \
             patch("actions.windows_whatsapp_desktop_executor.focus_installed_whatsapp_desktop") as focus, \
             patch("pyautogui.write") as type_keys, patch("pyautogui.press") as press:
            res = windows_whatsapp_desktop_executor.execute_send_message("+12025550100", "Safety fixture")
            self.assertFalse(res["verified"])
            self.assertEqual(res["status"], "CONTACT_INFO_REQUIRED")
        focus.assert_not_called()
        type_keys.assert_not_called()
        press.assert_not_called()


    def test_05_call_state_machine_and_outgoing_calls(self):
        """Verify call state machine transitions and outgoing voice/video calls."""
        for category in ("voice", "video"):
            executor = type(windows_whatsapp_desktop_executor)()
            expected = {"success": True, "verified": True, "status": "CALL_UI_ACTIVE",
                        "execution_target": EXECUTION_TARGET_NAME, "call_phase": "INITIATING_CALL"}
            with patch("actions.whatsapp_desktop_dom.desktop_action", return_value=expected) as native:
                attempt = getattr(executor, f"execute_{category}_call")
                result = attempt("Priya")
                self.assertTrue(result["verified"])
                self.assertEqual(call_state_machine.call_type, category)
                self.assertFalse(result["call_state"]["peer_connected"])
                self.assertEqual(result["call_state"]["phase"], "INITIATING_CALL")
                self.assertEqual(attempt("Priya")["status"], "CALL_OUTCOME_PENDING")
                native.assert_called_once_with(f"{category}_call", "Priya")

    def test_06_answer_decline_end_call_safety(self):
        """Verify unavailable controls without consulting the user's live desktop."""
        from actions.whatsapp_desktop_dom import failed
        with patch("actions.whatsapp_desktop_dom.desktop_action",
                   return_value=failed("No supported adapter", "CALL_CONTROL_UNAVAILABLE")) as adapter:
            for method in ("execute_answer_call", "execute_decline_call", "execute_end_call"):
                result = getattr(windows_whatsapp_desktop_executor, method)()
                self.assertFalse(result["success"])
                self.assertEqual(result["status"], "CALL_CONTROL_UNAVAILABLE")
                self.assertFalse(result["verified"])
        self.assertEqual([args.args for args in adapter.call_args_list], [("answer",), ("decline",), ("end_call",)])
        self.assertEqual(call_state_machine.state, STATE_NO_CALL)

    def test_existing_call_without_incoming_call_does_not_click(self):
        from actions.whatsapp_desktop_icons import execute_call_control
        with patch("win32gui.EnumWindows", side_effect=lambda callback, data: callback(123, data)), \
             patch("win32gui.IsWindowVisible", return_value=True), patch("win32gui.IsIconic", return_value=False), \
             patch("actions.whatsapp_desktop_icons._owned_window", return_value=True), \
             patch("actions.windows_whatsapp_desktop_executor.win32_activate_hwnd", return_value=True), \
             patch("actions.whatsapp_desktop_icons._capture_call", return_value={"active": True, "incoming": False}), \
             patch("pyautogui.click") as click:
            self.assertEqual(execute_call_control("decline")["status"], "NO_INCOMING_CALL")
            click.assert_not_called()

    def test_inspect_exposes_observed_controls_and_rejects_changed_target(self):
        from actions.whatsapp_desktop_icons import execute_call_control
        snapshot = {"hwnd": 123, "rect": (0, 0, 600, 400), "active": False, "incoming": True,
                    "red": (40, 40), "green": None, "identity": "initial"}
        with patch("win32gui.EnumWindows", side_effect=lambda callback, data: callback(123, data)), \
             patch("win32gui.IsWindowVisible", return_value=True), patch("win32gui.IsIconic", return_value=False), \
             patch("actions.whatsapp_desktop_icons._owned_window", return_value=True), \
             patch("actions.windows_whatsapp_desktop_executor.win32_activate_hwnd", return_value=True), \
             patch("actions.whatsapp_desktop_icons._capture_call", side_effect=[snapshot, dict(snapshot, identity="changed")]), \
             patch("pyautogui.click") as click:
            state = execute_call_control("inspect")
            self.assertEqual(state["status"], "INCOMING_CALL_DETECTED")
            self.assertEqual(state["controls"], ["decline"])
            self.assertEqual(execute_call_control("decline", expected=state["target"])["status"], "CALL_TARGET_CHANGED")
            click.assert_not_called()

    def test_07_incoming_call_answer_flow(self):
        """Verify answering an active incoming call."""
        call_state_machine.transition_to(STATE_INCOMING, contact="Stark")
        executor = type(windows_whatsapp_desktop_executor)()
        with patch("actions.whatsapp_desktop_dom.desktop_action", side_effect=[
            {"success": False, "verified": False, "status": "CALL_CONTROL_UNAVAILABLE"},
            {"success": True, "verified": True, "peer_connected": True},
            {"success": True, "verified": True},
        ]):
            self.assertFalse(executor.execute_answer_call()["verified"])
            self.assertEqual(call_state_machine.state, STATE_INCOMING)
            self.assertTrue(executor.execute_answer_call()["verified"])
            self.assertEqual(call_state_machine.state, STATE_ACTIVE)
            self.assertTrue(executor.execute_end_call()["verified"])
            self.assertEqual(call_state_machine.state, STATE_ENDED)

    def test_08_incoming_call_deduplication(self):
        """Verify incoming call event detection and notification deduplication."""
        call_state_machine.transition_to(STATE_INCOMING, contact="Aman")
        det1 = windows_whatsapp_desktop_executor.detect_incoming_call()
        self.assertTrue(det1.get("incoming"))
        self.assertIn("Boss, Aman ka WhatsApp call aa raha hai", det1.get("message"))

        # Second detection cycle for same incoming call
        det2 = windows_whatsapp_desktop_executor.detect_incoming_call()
        self.assertFalse(det2.get("incoming"))
        self.assertTrue(det2.get("deduplicated"))

    def test_09_whatsapp_does_not_relaunch_after_manual_close(self):
        """Verify WhatsApp stays closed after manual close and does NOT relaunch automatically."""
        from actions.windows_whatsapp_desktop_executor import (
            find_running_whatsapp,
            focus_running_whatsapp,
            launch_whatsapp,
            focus_installed_whatsapp_desktop,
            set_whatsapp_user_action_requested,
            is_whatsapp_user_action_requested
        )
        set_whatsapp_user_action_requested(False)
        self.assertFalse(is_whatsapp_user_action_requested())

        # Simulate WhatsApp not running
        with patch("actions.windows_whatsapp_desktop_executor.find_running_whatsapp", return_value=None), \
             patch("actions.windows_whatsapp_desktop_executor.launch_whatsapp") as mock_launch:
            focused, msg = focus_running_whatsapp()
            self.assertFalse(focused)
            self.assertIn("not currently running", msg)
            mock_launch.assert_not_called()

            # focus_installed_whatsapp_desktop should also refuse launch when user action requested is False
            focused_inst, msg_inst = focus_installed_whatsapp_desktop()
            self.assertFalse(focused_inst)
            self.assertIn("closed and no explicit user WhatsApp action was requested", msg_inst)
            mock_launch.assert_not_called()

    def test_10_non_whatsapp_commands_do_not_open_whatsapp(self):
        """Verify non-WhatsApp commands ('Chrome kholo', 'Battery kitni hai') leave WhatsApp closed."""
        from core.command_pipeline import process_user_command
        from actions.windows_whatsapp_desktop_executor import is_whatsapp_user_action_requested

        with patch("actions.windows_whatsapp_desktop_executor.launch_whatsapp") as mock_launch:
            process_user_command("Battery kitni hai?", source="voice")
            self.assertFalse(is_whatsapp_user_action_requested())
            mock_launch.assert_not_called()

            process_user_command("Chrome kholo", source="voice")
            self.assertFalse(is_whatsapp_user_action_requested())
            mock_launch.assert_not_called()

            process_user_command("volume badhao", source="voice")
            self.assertFalse(is_whatsapp_user_action_requested())
            mock_launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
