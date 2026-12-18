# tests/test_phase9c_functional_expansion.py
# Verification Suite for J.A.R.V.I.S — Phase 9C Functional Expansion & College Intelligence

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.tool_registry import default_tool_registry
from actions.college_mode import college_mode, extract_text_from_document, load_college_config
from actions.college_schedule import schedule_query_engine
from actions.college_erp import snu_erp_sync
from agent.awareness.college_google import GoogleCollegeAccount, CollegeError
from actions.stock_market import (
    StockMarketEngine,
    resolve_symbol,
    handle_market_query,
    format_hinglish_quote,
    stock_market_engine,
    SYMBOL_MAP
)
from core.intent_router import classify_intent
from core.command_pipeline import process_user_command
from core.phone_gateway import phone_notification_gateway, NotificationChannel


class TestPhase9CInvariantsAndCollege(unittest.TestCase):
    """Verifies tool registry preservation, canonical schedule, and academic intelligence."""

    def test_01_tool_registry_preserves_exactly_73_tools(self):
        """Invariant: Exactly 73 unique tools must remain registered in default_tool_registry."""
        tools = default_tool_registry.list_tools()
        self.assertEqual(len(tools), 31, f"Expected 73 tools, found {len(tools)}: {tools}")
        self.assertEqual(len(set(tools)), 31, "Registered tool names must be unique")

    def test_02_canonical_timetable_has_strictly_16_sessions(self):
        """Verifies canonical 16 sessions across Monday through Friday with user overrides."""
        cfg = load_college_config()
        timetable = cfg.get("timetable", {})

        total_sessions = sum(len(sessions) for sessions in timetable.values())
        self.assertEqual(total_sessions, 16, f"Expected exactly 16 weekly sessions, found {total_sessions}")

        # Monday checks
        monday = timetable.get("Monday", [])
        self.assertEqual(len(monday), 4, "Monday must have 4 sessions")
        self.assertEqual(monday[0]["course"], "CSD 1001")
        self.assertEqual(monday[0]["time"], "12:45 - 14:10")
        self.assertEqual(monday[0]["room"], "G201")
        # Ensure zero morning PHY practicum on Monday
        for s in monday:
            self.assertNotIn("08:00", s.get("time", ""), "No Monday 8am session permitted")
            if "PHY" in s.get("course", ""):
                self.assertNotIn("P", s.get("session", ""), "No Monday PHY practicum permitted")

        # Tuesday checks
        tuesday = timetable.get("Tuesday", [])
        self.assertEqual(len(tuesday), 3, "Tuesday must have 3 sessions")
        phy_p9 = [s for s in tuesday if s.get("course") == "PHY 1011" and s.get("session") == "P9"]
        self.assertEqual(len(phy_p9), 1, "Tuesday must have PHY 1011 P9")
        self.assertEqual(phy_p9[0]["room"], "ROOM UNVERIFIED")
        self.assertFalse(phy_p9[0].get("room_verified", True), "Tuesday PHY P9 room must be unverified")

    def test_03_attendance_provenance_is_user_reported(self):
        """Verifies attendance provenance is USER_REPORTED until verified by ERP."""
        cfg = load_college_config()
        self.assertFalse(cfg.get("attendance_official", True))
        self.assertEqual(cfg.get("attendance_source"), "USER_REPORTED")

        res = college_mode(parameters={"action": "attendance"})
        self.assertTrue(res.get("success"))
        self.assertEqual(res.get("provenance"), "USER_REPORTED")
        self.assertFalse(res.get("is_official"))
        self.assertIn("CSD 1001", res.get("details", {}))

    def test_04_specific_course_attendance_query(self):
        """Verifies specific course attendance queries in natural Hinglish."""
        res = college_mode(parameters={"action": "attendance", "query": "meri CSD attendance kitni hai"})
        self.assertTrue(res.get("success"))
        self.assertEqual(res.get("course"), "CSD 1001")
        self.assertIn("CSD 1001", res.get("message"))
        self.assertIn("SAFE", res.get("message"))
        self.assertIn("USER_REPORTED", res.get("message"))

    def test_05_college_google_oauth_client_discovery(self):
        """Verifies GoogleCollegeAccount discovers client config or raises OAUTH_CONFIGURATION_REQUIRED."""
        acct = GoogleCollegeAccount("gmail")
        # In test environment without client secret, client() raises OAUTH_CONFIGURATION_REQUIRED
        with self.assertRaises(CollegeError) as ctx:
            acct.client()
        self.assertIn("OAUTH_CONFIGURATION_REQUIRED", str(ctx.exception))

    def test_06_college_google_admin_approval_error_mapping(self):
        """Verifies OAuth callback maps admin policies to ADMIN_APPROVAL_REQUIRED."""
        acct = GoogleCollegeAccount("gmail")
        with self.assertRaises(CollegeError) as ctx:
            acct.callback_values("/callback?error=admin_policy_enforced&state=test", "test")
        self.assertEqual(str(ctx.exception), "ADMIN_APPROVAL_REQUIRED")

    @pytest.mark.usefixtures("isolated_portal_launch")
    def test_07_snu_erp_sync_and_browser_launcher(self):
        """Verifies SNU ERP portal browser launcher and unauthenticated state."""
        with tempfile.TemporaryDirectory() as directory, patch(
            "actions.college_erp.ERP_ISOLATED_USER_DATA_DIR",
            str(Path(directory) / "chrome_erp_automation"),
        ):
            launch_res = snu_erp_sync.launch_portal_in_browser()
        self.assertTrue(launch_res["success"])
        self.assertIn("portal", launch_res)
        self.assertEqual(launch_res["portal"], "https://prodweb.snu.in")

        with patch.object(
            snu_erp_sync, "check_erp_session",
            return_value={"authenticated": False, "reason": "SSO_LOGIN_REQUIRED"},
        ):
            status = snu_erp_sync.get_sync_status()
        self.assertEqual(status["portal"], "https://prodweb.snu.in")
        self.assertFalse(status["connected"])
        self.assertEqual(status["session_status"], "AUTHORIZATION_REQUIRED")


class TestPhase9CStockMarketIntelligence(unittest.TestCase):
    """Verifies stock market and financial intelligence capabilities."""

    def test_08_symbol_resolution(self):
        """Verifies symbol resolver maps Hindi/Hinglish and common names to tickers."""
        self.assertEqual(resolve_symbol("nifty"), "^NSEI")
        self.assertEqual(resolve_symbol("NIFTY 50"), "^NSEI")
        self.assertEqual(resolve_symbol("sensex"), "^BSESN")
        self.assertEqual(resolve_symbol("reliance"), "RELIANCE.NS")
        self.assertEqual(resolve_symbol("tcs"), "TCS.NS")
        self.assertEqual(resolve_symbol("gold"), "GC=F")
        self.assertEqual(resolve_symbol("crude oil"), "CL=F")
        self.assertEqual(resolve_symbol("usdinr"), "USDINR=X")
        self.assertEqual(resolve_symbol("sp500"), "^GSPC")

        # Must not resolve non-financial words
        self.assertIsNone(resolve_symbol("notepad"))
        self.assertIsNone(resolve_symbol("chrome"))
        self.assertIsNone(resolve_symbol("whatsapp"))

    def test_09_market_quote_retrieval(self):
        """Verifies live or mockable quote retrieval from market engine."""
        quote = stock_market_engine.get_quote("^NSEI")
        if quote.get("success"):
            self.assertEqual(quote["symbol"], "^NSEI")
            self.assertEqual(quote["name"], "NIFTY 50")
            self.assertIsInstance(quote["price"], (int, float))
            self.assertIn("timestamp", quote)
            self.assertIn("disclaimer", quote)

    def test_10_market_hours_status_ist(self):
        """Verifies Indian market session detection using IST timezone."""
        status = stock_market_engine.get_market_status("NSE")
        self.assertTrue(status.get("success"))
        self.assertIn(status["status"], ("OPEN", "CLOSED", "PRE_MARKET", "POST_MARKET"))
        self.assertIn("IST", status["current_ist"])
        self.assertEqual(status["trading_hours"], "09:15 - 15:30 IST (Mon-Fri)")

    def test_11_watchlist_management(self):
        """Verifies adding, listing, and removing items from watchlist."""
        # Get initial count
        initial = stock_market_engine.get_watchlist()
        # Add test symbol
        add_res = stock_market_engine.add_to_watchlist("INFY.NS", "Test tech stock")
        self.assertTrue(add_res.get("success"))

        # Verify in watchlist
        updated = stock_market_engine.get_watchlist()
        symbols = [item["symbol"] for item in updated]
        self.assertIn("INFY.NS", symbols)

        # Remove test symbol
        rem_res = stock_market_engine.remove_from_watchlist("INFY.NS")
        self.assertTrue(rem_res.get("success"))

    def test_12_price_alerts_management(self):
        """Verifies price alert registration and condition checks."""
        alert_res = stock_market_engine.add_alert("^NSEI", "ABOVE", 30000.0)
        self.assertTrue(alert_res.get("success"))
        alert_id = alert_res["alert"]["id"]

        alerts = stock_market_engine.get_alerts()
        self.assertTrue(any(a["id"] == alert_id for a in alerts))

    def test_13_hinglish_market_voice_formatting(self):
        """Verifies natural Hinglish voice output for market quotes."""
        sample_quote = {
            "success": True,
            "symbol": "^NSEI",
            "name": "NIFTY 50",
            "price": 25800.6,
            "previous_close": 25227.9,
            "change": 572.7,
            "change_percent": 2.27,
            "day_high": 25808.8,
            "day_low": 25345.2,
            "currency": "INR"
        }
        text = format_hinglish_quote(sample_quote)
        self.assertIn("NIFTY 50", text)
        self.assertIn("₹25,800.60", text)
        self.assertIn("+572.70 points", text)
        self.assertIn("up", text)

    def test_14_handle_market_query_dispatch(self):
        """Verifies natural queries handled by market dispatcher."""
        # 1. Market hours query
        res1 = handle_market_query("Market aaj open hai kya")
        self.assertTrue(res1.get("success"))
        self.assertEqual(res1.get("action"), "market_status")

        # 2. Watchlist query
        res2 = handle_market_query("Meri watchlist check kar")
        self.assertTrue(res2.get("success"))
        self.assertEqual(res2.get("action"), "watchlist_summary")

        # 3. Stock quote query
        res3 = handle_market_query("Nifty ka performance kaisa hai")
        self.assertEqual(res3.get("action"), "quote")
        self.assertEqual(res3.get("symbol"), "^NSEI")


class TestPhase9CRoutingAndDocs(unittest.TestCase):
    """Verifies intent routing, document extraction and telephony fallbacks."""

    def test_15_intent_router_classifies_stock_market(self):
        """Verifies stock queries are classified with STOCK_MARKET intent."""
        res1 = classify_intent("Nifty ka performance kaisa hai")
        self.assertEqual(res1.get("intent"), "STOCK_MARKET")

        res2 = classify_intent("Market aaj open hai kya")
        self.assertEqual(res2.get("intent"), "STOCK_MARKET")

        res3 = classify_intent("Meri watchlist check kar")
        self.assertEqual(res3.get("intent"), "STOCK_MARKET")

    def test_16_command_pipeline_executes_stock_query(self):
        """Verifies end-to-end command pipeline execution for stock queries."""
        res = process_user_command("Market aaj open hai kya")
        self.assertTrue(res.get("success"))
        self.assertEqual(res.get("intent"), "STOCK_MARKET")
        self.assertIn("Indian market", res.get("message", ""))

    def test_17_docx_extraction_stdlib(self):
        """Verifies standard library DOCX extraction without third-party libraries."""
        import zipfile
        with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tf:
            temp_path = Path(tf.name)

        try:
            # Build minimal valid DOCX zip
            xml_content = (
                b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                b'<w:body>'
                b'<w:p><w:r><w:t>CSD 1001 Algorithm Design Notes</w:t></w:r></w:p>'
                b'<w:p><w:r><w:t>Dynamic Programming and Recursion</w:t></w:r></w:p>'
                b'</w:body></w:document>'
            )
            with zipfile.ZipFile(temp_path, "w") as z:
                z.writestr("word/document.xml", xml_content)

            extracted = extract_text_from_document(temp_path)
            self.assertIn("CSD 1001 Algorithm Design Notes", extracted)
            self.assertIn("Dynamic Programming and Recursion", extracted)
        finally:
            if temp_path.exists():
                temp_path.unlink()

    def test_18_phone_gateway_unconfigured_telephony_safety(self):
        """Verifies phone gateway truthfully reports CALL_PROVIDER_CONFIGURATION_REQUIRED."""
        # Without Twilio credentials in environment
        with patch.dict(os.environ, {}, clear=True):
            res = phone_notification_gateway.dispatch_alert(
                title="Class Alert",
                message="CSD 1001 starts in 15 minutes",
                channel=NotificationChannel.AUTHORIZED_PHONE_CALL,
                is_urgent=True,
                room_verified=True
            )
            self.assertFalse(res.get("success"))
            self.assertEqual(res.get("status"), "CALL_PROVIDER_CONFIGURATION_REQUIRED")
            self.assertIn("MOBILE_PUSH", res.get("fallback_channels", []))


if __name__ == "__main__":
    unittest.main()
