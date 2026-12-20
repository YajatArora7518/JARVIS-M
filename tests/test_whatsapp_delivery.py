# tests/test_whatsapp_delivery.py
# Targeted Unit Test Suite for WhatsApp Real Message Sending & Verification

import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from actions.whatsapp import whatsapp, resolve_whatsapp_contact
from actions.whatsapp_automation import (
    resolve_contact,
    whatsapp_send_message,
    _async_whatsapp_send,
)


class TestWhatsAppDeliveryUnit(unittest.TestCase):

    def test_recipient_resolution_exact(self):
        res = resolve_contact("Krish")
        self.assertEqual(res["status"], "exact")
        self.assertEqual(res["contact"]["name"], "Krish")

    def test_recipient_resolution_ambiguous(self):
        res = resolve_contact("Rahul")
        self.assertEqual(res["status"], "AMBIGUOUS_CONTACT")
        self.assertTrue(res["requires_clarification"])
        self.assertIn("Rahul Sharma", res["matches"])
        self.assertIn("Rahul Mehta", res["matches"])

    def test_recipient_resolution_unknown_passthrough(self):
        res = resolve_contact("Ananya")
        self.assertEqual(res["status"], "exact")
        self.assertEqual(res["contact"]["name"], "Ananya")

    def test_confirmation_required_by_default(self):
        res = whatsapp_send_message("Krish", "Hello bhai!", force_send=False)
        self.assertFalse(res["success"])
        self.assertTrue(res["requires_confirmation"])
        self.assertEqual(res["status"], "CONFIRMATION_REQUIRED")
        self.assertIn("Should I send it?", res["message"])

    def test_ambiguous_contact_blocks_send(self):
        res = whatsapp_send_message("Rahul", "Meeting at 5pm", force_send=True)
        self.assertFalse(res["success"])
        self.assertTrue(res["requires_clarification"])
        self.assertEqual(res["status"], "AMBIGUOUS_CONTACT")
        self.assertIn("I found multiple", res["message"])

    @patch("actions.whatsapp_automation.check_cdp_health", return_value={"ready": False, "status": "CDP_UNAVAILABLE", "message": "CDP port 9222 unavailable."})
    @patch("actions.whatsapp_automation.is_cdp_active", return_value=False)
    @patch("actions.whatsapp_automation.open_url_in_configured_chrome", return_value={"success": True})
    @patch("actions.whatsapp_automation.ensure_cdp_chrome")
    def test_fallback_when_cdp_unavailable(self, mock_ensure, mock_open, mock_is_active, mock_health):
        unavailable = {'success': False, 'verified': False, 'status': 'DESKTOP_UNAVAILABLE',
                       'action': 'whatsapp_send', 'execution_target': 'WINDOWS_INSTALLED_WHATSAPP_DESKTOP'}
        with patch('actions.windows_whatsapp_desktop_executor.send_windows_whatsapp_desktop_message', return_value=unavailable) as send:
            res = whatsapp_send_message("Krish", "Test fallback", force_send=True)
        send.assert_called_once()
        mock_open.assert_not_called()
        self.assertFalse(res["success"])
        self.assertFalse(res["verified"])
        self.assertEqual(res["status"], "DESKTOP_UNAVAILABLE")
        self.assertEqual(res["execution_target"], "WINDOWS_INSTALLED_WHATSAPP_DESKTOP")

    def test_login_required_detection(self):
        mock_page = AsyncMock()
        mock_qr = MagicMock()
        mock_page.query_selector = AsyncMock(side_effect=lambda sel: mock_qr if "Scan" in sel or "data-ref" in sel else None)

        with patch("actions.whatsapp_automation.browser_automation_engine") as mock_engine:
            mock_engine.get_or_open_page = AsyncMock(return_value=mock_page)
            import asyncio
            res = asyncio.run(_async_whatsapp_send("Krish", "Hello", force_send=True))

        self.assertFalse(res["success"])
        self.assertFalse(res["verified"])
        self.assertEqual(res["status"], "LOGIN_REQUIRED")
        self.assertEqual(res["error"], "Login required")
        self.assertIn("not logged in", res["message"])

    def test_contact_not_found_handling(self):
        mock_page = AsyncMock()
        # Search input found, but search result item and #main chat not found
        mock_search_el = AsyncMock()
        mock_page.wait_for_selector = AsyncMock(side_effect=lambda sel, **kw: mock_search_el if "contenteditable" in sel else None)
        mock_page.query_selector_all = AsyncMock(return_value=[])
        mock_page.query_selector = AsyncMock(return_value=None)

        with patch("actions.whatsapp_automation.browser_automation_engine") as mock_engine:
            mock_engine.get_or_open_page = AsyncMock(return_value=mock_page)
            import asyncio
            res = asyncio.run(_async_whatsapp_send("UnknownContactXYZ", "Hello", force_send=True))

        self.assertFalse(res["success"])
        self.assertFalse(res["verified"])
        self.assertIn("couldn't open conversation", res["message"])

    def web_receipt(self, *, timeout=False, old=False, wrong=False, suffix="", tick=True, duplicate=False):
        import asyncio
        page, row, header, composer, bubble, body = [AsyncMock() for _ in range(6)]
        msg = "Kal college aa raha hai? 😂👍 (Hindi test: क्या हाल है)"
        phone = "+12025550123"
        row.get_attribute.return_value = "Krish"
        header.inner_text.return_value = "Krish\n" + ("+12025550124" if wrong else phone)
        composer.inner_text.side_effect = ["", msg]
        if timeout:
            composer.press.side_effect = TimeoutError("unknown")
        bubble.get_attribute.return_value = "stable-id"
        body.inner_text.return_value = msg + suffix
        bubble.query_selector.side_effect = [body, AsyncMock() if tick else None]
        page.wait_for_selector.side_effect = [AsyncMock(), composer]
        page.query_selector.side_effect = lambda sel: header if sel == "#main header" else None
        page.query_selector_all.side_effect = [[row, row] if duplicate else [row], [bubble] if old else [], [bubble]]
        with patch("actions.whatsapp_automation.browser_automation_engine") as engine, \
                patch("actions.whatsapp_automation.KNOWN_CONTACTS", [{"name": "Krish", "phone": phone}]), \
                patch("actions.whatsapp_automation.asyncio.sleep", new_callable=AsyncMock):
            engine.get_or_open_page = AsyncMock(return_value=page)
            result = asyncio.run(_async_whatsapp_send("Krish", msg, force_send=True))
        self.assertEqual(composer.press.await_count, 0 if wrong or duplicate else 1)
        self.assertEqual(composer.fill.await_count, 0 if wrong or duplicate else 1)
        page.keyboard.press.assert_not_awaited()
        return result

    def test_unknown_submission_is_never_retried(self):
        result = self.web_receipt(timeout=True)
        self.assertEqual(result["status"], "SENT_UNVERIFIED")
        self.assertFalse(result["retryable"])

    def test_wrong_number_and_duplicate_names_stop_before_draft(self):
        self.assertEqual(self.web_receipt(wrong=True)["status"], "RECIPIENT_UNVERIFIED")
        self.assertEqual(self.web_receipt(duplicate=True)["status"], "AMBIGUOUS_CONTACT")

    def test_stale_or_partial_outgoing_bubbles_are_not_receipts(self):
        for options in (dict(old=True), dict(suffix=" another message")):
            self.assertEqual(self.web_receipt(**options)["status"], "SENT_UNVERIFIED")

    def test_successful_verified_send_with_unicode_and_emojis(self):
        res = self.web_receipt()
        self.assertTrue(res["success"])
        self.assertTrue(res["verified"])
        self.assertEqual(res["status"], "SENT_VERIFIED")
        self.assertIn("Done, Boss. I sent the message", res["message"])

    def test_unverified_send(self):
        res = self.web_receipt(tick=False)
        self.assertFalse(res["success"])
        self.assertFalse(res["verified"])
        self.assertEqual(res["status"], "SENT_UNVERIFIED")
        self.assertIn("couldn't verify that WhatsApp delivered it", res["message"])


if __name__ == "__main__":
    unittest.main()
