from unittest.mock import patch


def test_brightness_percentage_command_routes_to_verified_setting():
    from core.intent_router import classify_intent

    result = classify_intent("Brightness 80 percent kar")
    assert result["intent"] == "COMPUTER_SETTINGS"
    assert result["tool"] == "windows_system_controller"
    assert result["action"] == "brightness_set"
    assert result["value"] == "80"


def test_volume_percentage_command_routes_to_volume_set():
    from core.intent_router import classify_intent

    result = classify_intent("Volume 50 kar")
    assert result["intent"] == "COMPUTER_SETTINGS"
    assert result["action"] == "volume_set"
    assert result["value"] == "50"


def test_screenshot_command_routes_to_screenshot_action():
    from core.intent_router import classify_intent

    result = classify_intent("Screenshot le")
    assert result["intent"] == "SCREENSHOT"
    assert result["tool"] == "windows_system_controller"
    assert result["action"] == "screenshot"


def test_brightness_percentage_rejects_out_of_range_without_hardware_call():
    from actions.computer_settings import computer_settings

    with patch("actions.computer_settings.set_brightness") as setter:
        result = computer_settings({"action": "brightness_set", "value": "120"})

    assert result["success"] is False
    assert result["status"] == "INVALID_BRIGHTNESS"
    setter.assert_not_called()


def test_brightness_setting_reports_verification_result():
    from actions.computer_settings import computer_settings

    expected = {
        "success": True,
        "status": "BRIGHTNESS_SET",
        "brightness_percent": 80,
        "requested_percent": 80,
        "verified": True,
        "message": "Brightness set to 80%.",
    }
    with patch("actions.computer_settings.set_brightness", return_value=expected):
        result = computer_settings({"action": "brightness_set", "value": "80"})

    assert result == expected


def test_brightness_adjusts_from_read_value():
    from actions.computer_settings import adjust_brightness

    with patch("actions.computer_settings._windows_brightness_current", return_value=60), \
         patch("actions.computer_settings._windows_brightness_set", return_value={"success": True}) as setter:
        result = adjust_brightness(10)

    assert result["success"] is True
    setter.assert_called_once_with(70)
