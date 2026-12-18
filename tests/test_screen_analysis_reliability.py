from unittest.mock import patch

from actions.screen_processor import analyze_screen_vision
from types import SimpleNamespace
from core.intent_router import classify_intent


def test_local_analysis_reads_fresh_text_without_cloud():
    with (
        patch("agent.awareness.permissions.permission_manager.is_granted", return_value=True),
        patch("agent.awareness.permissions.privacy_mode_manager.is_privacy_mode_active", return_value=False),
        patch("core.ai_policy.is_cloud_ai_allowed", return_value=False),
        patch("actions.screen_processor._capture_target", return_value=(b"frame", "Document")),
        patch("actions.screen_processor._capture_text", return_value="Visible heading 7392") as ocr,
        patch("actions.screen_processor._get_cached_genai_client") as cloud,
    ):
        result = analyze_screen_vision("Analyze screen")
    ocr.assert_called_once_with(b"frame")
    cloud.assert_not_called()
    assert result["analysis_mode"] == "local_ocr"
    assert result["verified"] is True
    assert "Visible heading 7392" in result["message"]


def test_local_analysis_reports_unreadable_capture():
    with (
        patch("agent.awareness.permissions.permission_manager.is_granted", return_value=True),
        patch("agent.awareness.permissions.privacy_mode_manager.is_privacy_mode_active", return_value=False),
        patch("core.ai_policy.is_cloud_ai_allowed", return_value=False),
        patch("actions.screen_processor._capture_target", return_value=(b"frame", "Document")),
        patch("actions.screen_processor._capture_text", return_value=""),
    ):
        result = analyze_screen_vision("Analyze screen")
    assert result["screenshot_available"] is True
    assert result["verified"] is False
    assert result["error"] == "SCREEN_TEXT_UNAVAILABLE"


def test_single_wrapped_cloud_observation_keeps_ocr_evidence_check():
    response = SimpleNamespace(text='[{"view":"other","readable":true,"claims":[{"text":"NameError: total is missing","quote":"NameError: name total is not defined"}]}]')
    with (
        patch("agent.awareness.permissions.permission_manager.is_granted", return_value=True),
        patch("agent.awareness.permissions.privacy_mode_manager.is_privacy_mode_active", return_value=False),
        patch("core.ai_policy.is_cloud_ai_allowed", return_value=True),
        patch("core.ai_policy.assert_cloud_ai_allowed"),
        patch("actions.screen_processor._capture_target", return_value=(b"frame", "Editor")),
        patch("actions.screen_processor._capture_text", return_value="NameError: name total is not defined"),
        patch("actions.screen_processor._get_cached_genai_client") as cloud,
    ):
        cloud.return_value.models.generate_content.return_value = response
        result = analyze_screen_vision("Explain the visible code error")
        cloud.return_value.models.generate_content.assert_called_once()
    assert result["analysis_mode"] == "cloud_vision"
    assert result["evidence_verified"] is True


def test_visible_charts_and_diagrams_route_to_screen_analysis():
    for command in ("is graph ko samjhao", "ye physics diagram samjha", "is chart ka trend batao"):
        assert classify_intent(command)["intent"] == "SCREEN_ANALYSIS"


def test_code_screenshot_underscore_and_short_error_token_pass():
    response = SimpleNamespace(
        text='{"view":"code","readable":true,"claims":[{"text":"user_id lookup fails with NameError at line 12","quote":"line 12 NameError user_id"}]}'
    )
    with (
        patch("agent.awareness.permissions.permission_manager.is_granted", return_value=True),
        patch("agent.awareness.permissions.privacy_mode_manager.is_privacy_mode_active", return_value=False),
        patch("core.ai_policy.is_cloud_ai_allowed", return_value=True),
        patch("core.ai_policy.assert_cloud_ai_allowed"),
        patch("actions.screen_processor._capture_target", return_value=(b"frame", "VS Code")),
        patch("actions.screen_processor._capture_text", return_value="line 12 print(user id) NameError name user id not defined"),
        patch("actions.screen_processor._get_cached_genai_client") as cloud,
    ):
        cloud.return_value.models.generate_content.return_value = response
        result = analyze_screen_vision("Explain this code error")
    assert result["success"] is True
    assert result["analysis_mode"] == "cloud_vision"
    assert "NameError" in result["message"]


def test_physics_diagram_chart_table_mixed_and_lowres_vision():
    cases = [
        ('{"view":"diagram","readable":true,"claims":[{"text":"Pulley system shows downward arrow of 5 N on block A","quote":""}]}', "Physics Diagram"),
        ('{"view":"chart","readable":true,"claims":[{"text":"Rising line trend reaches 95 on right axis","quote":"95"}]}', "Matplotlib Chart - 95"),
        ('{"view":"table","readable":true,"claims":[{"text":"Attendance row CS201 is 88 percent","quote":"CS201 88"}]}', "CS201 88"),
        ('{"view":"error","readable":true,"claims":[{"text":"Connection refused on port 8080","quote":"Connection refused 8080"}]}', "Connection refused 8080"),
        ('{"view":"webpage","readable":true,"claims":[{"text":"Article header shows Budget 2026 summary with bar visual","quote":"Budget 2026"}]}', "Budget 2026"),
    ]
    for json_txt, ocr_txt in cases:
        resp = SimpleNamespace(text=json_txt)
        with (
            patch("agent.awareness.permissions.permission_manager.is_granted", return_value=True),
            patch("agent.awareness.permissions.privacy_mode_manager.is_privacy_mode_active", return_value=False),
            patch("core.ai_policy.is_cloud_ai_allowed", return_value=True),
            patch("core.ai_policy.assert_cloud_ai_allowed"),
            patch("actions.screen_processor._capture_target", return_value=(b"frame", "Viewer")),
            patch("actions.screen_processor._capture_text", return_value=ocr_txt),
            patch("actions.screen_processor._get_cached_genai_client") as cloud,
        ):
            cloud.return_value.models.generate_content.return_value = resp
            res = analyze_screen_vision("Describe visual")
        assert res["success"] is True
        assert res["analysis_mode"] == "cloud_vision"

    # Low-resolution unreadable image must honestly reject rather than guess
    lowres = SimpleNamespace(text='{"view":"other","readable":false,"claims":[]}')
    with (
        patch("agent.awareness.permissions.permission_manager.is_granted", return_value=True),
        patch("agent.awareness.permissions.privacy_mode_manager.is_privacy_mode_active", return_value=False),
        patch("core.ai_policy.is_cloud_ai_allowed", return_value=True),
        patch("core.ai_policy.assert_cloud_ai_allowed"),
        patch("actions.screen_processor._capture_target", return_value=(b"blur", "LowRes")),
        patch("actions.screen_processor._capture_text", return_value=""),
        patch("actions.screen_processor._get_cached_genai_client") as cloud,
    ):
        cloud.return_value.models.generate_content.return_value = lowres
        bad = analyze_screen_vision("Read this small text")
    assert bad["success"] is False
    assert bad["error"] == "VISION_EVIDENCE_UNVERIFIED"


def test_http_504_timeout_falls_back_to_local_ocr_honestly():
    class _Timeout504(Exception):
        code = 504

    with (
        patch("agent.awareness.permissions.permission_manager.is_granted", return_value=True),
        patch("agent.awareness.permissions.privacy_mode_manager.is_privacy_mode_active", return_value=False),
        patch("core.ai_policy.is_cloud_ai_allowed", return_value=True),
        patch("core.ai_policy.assert_cloud_ai_allowed"),
        patch("actions.screen_processor._capture_target", return_value=(b"frame", "Terminal")),
        patch("actions.screen_processor._capture_text", return_value="pytest exit code 0"),
        patch("actions.screen_processor._get_cached_genai_client") as cloud,
    ):
        cloud.return_value.models.generate_content.side_effect = _Timeout504("504 Deadline Exceeded")
        res = analyze_screen_vision("Analyze screen")
    assert res["success"] is True
    assert res["analysis_mode"] == "local_ocr"
    assert res["fallback_reason"] == "PROVIDER_TIMEOUT_504"
    assert "pytest exit code 0" in res["message"]

    with (
        patch("agent.awareness.permissions.permission_manager.is_granted", return_value=True),
        patch("agent.awareness.permissions.privacy_mode_manager.is_privacy_mode_active", return_value=False),
        patch("core.ai_policy.is_cloud_ai_allowed", return_value=True),
        patch("core.ai_policy.assert_cloud_ai_allowed"),
        patch("actions.screen_processor._capture_target", return_value=(b"frame", "DiagramOnly")),
        patch("actions.screen_processor._capture_text", return_value=""),
        patch("actions.screen_processor._get_cached_genai_client") as cloud,
    ):
        cloud.return_value.models.generate_content.side_effect = _Timeout504("504 Deadline Exceeded")
        res_empty = analyze_screen_vision("Explain diagram")
    assert res_empty["success"] is False
    assert res_empty["error"] == "VISION_TIMEOUT_NO_OCR"
    assert res_empty["fallback_reason"] == "PROVIDER_TIMEOUT_504"
