"""Regression coverage for filtering and first-turn routing in the Workspace."""
from types import SimpleNamespace


def test_filter_preserves_feed_and_routes_first_turn(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("JARVIS_PROFILE_DIR", str(tmp_path / "profile"))
    from PyQt6.QtWidgets import QApplication
    import workspace_ui as ui

    app = QApplication.instance() or QApplication([])
    w = ui.WorkspaceWindow()
    try:
        board = SimpleNamespace(board_id="local", active_thread_id="", chat_thread_ids=[])
        writes = []

        def attach(board_id, tid):
            writes.append(tid)
            board.active_thread_id = tid
            board.chat_thread_ids.append(tid)

        monkeypatch.setattr(ui, "get_boards_engine", lambda: SimpleNamespace(
            get_active_board=lambda: board, attach_chat_thread=attach))
        monkeypatch.setattr(ui.WorkspaceWindow, "_chats_path", property(lambda _: tmp_path / "sessions.json"))
        w._chat_data["sessions"] = {
            "a": dict(thread_id="a", title="Weather", messages=[dict(role="You", text="clouds")], updated_at=2),
            "b": dict(thread_id="b", title="College", messages=[dict(role="You", text="physics")], updated_at=1),
        }
        w._current_thread_id = "a"
        w._force_home_hero = False
        w._refresh_sessions_list()
        first = w.chat_feed_layout.itemAt(0).widget()
        for text in ("w", "we", "weather", "clouds"):
            w.chat_search_input.setText(text)
            assert w.chat_feed_layout.itemAt(0).widget() is first
            assert w.sessions_list.currentRow() == 0
        w.chat_search_input.setText("physics")
        assert w._current_thread_id == "b"
        assert "physics" in w._plain_chat_transcript
        w.chat_search_input.setText("no matches here")
        w._append_chat_turn("You", "first turn")
        assert not w.chat_search_input.text()
        tid = w._current_thread_id
        assert tid and tid not in ("a", "b")
        assert writes == [tid]
        saved = ui.safe_read_json(w._chats_path, default={})["sessions"]
        assert [m["text"] for m in saved[tid]["messages"]] == ["first turn"]
        assert len(saved["a"]["messages"]) == len(saved["b"]["messages"]) == 1
    finally:
        w._prepare_app_shutdown()
        w.close()
        w.deleteLater()
        app.processEvents()
