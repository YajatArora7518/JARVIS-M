from core.voice_foundation import ConversationState, WakeWordDetector, audio_rms_int16


def test_wake_word_variants_and_command_extraction():
    detector = WakeWordDetector()
    assert detector.detect("Jarvis, sun").command == "sun"
    assert detector.detect("Hey Jarvis brightness 80 kar de").command == "brightness 80 kar de"
    assert detector.detect("जार्विस सुनो").matched


def test_wake_word_rejects_embedded_false_positive():
    result = WakeWordDetector().detect("jarvisomething should not activate")
    assert not result.matched


def test_conversation_state_expires_and_refreshes():
    state = ConversationState(timeout_seconds=5)
    state.activate(now=10)
    assert state.active and not state.expired(now=14)
    state.refresh(now=14)
    assert not state.expired(now=18)
    assert state.expired(now=19)
    state.pause()
    assert not state.active


def test_audio_rms_is_bounded_and_empty_safe():
    assert audio_rms_int16(b"") == 0.0
    assert audio_rms_int16((1000).to_bytes(2, "little", signed=True) * 2) == 1000.0
