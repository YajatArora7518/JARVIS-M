from tools.stage7_1_2_voice_acceptance import _resolve_device


def test_device_resolution_accepts_index_or_name(monkeypatch):
    rows = [
        {"index": 1, "name": "Microphone Array", "input_channels": 2, "output_channels": 0},
        {"index": 3, "name": "Speakers", "input_channels": 0, "output_channels": 2},
    ]
    monkeypatch.setattr(
        "tools.stage7_1_2_voice_acceptance._device_rows",
        lambda: rows,
    )
    assert _resolve_device("1", "input") == 1
    assert _resolve_device("speakers", "output") == 3


def test_device_resolution_rejects_wrong_direction(monkeypatch):
    monkeypatch.setattr(
        "tools.stage7_1_2_voice_acceptance._device_rows",
        lambda: [{"index": 1, "name": "Mic", "input_channels": 1, "output_channels": 0}],
    )
    try:
        _resolve_device("1", "output")
    except ValueError:
        pass
    else:
        raise AssertionError("Expected wrong-direction device to be rejected")
