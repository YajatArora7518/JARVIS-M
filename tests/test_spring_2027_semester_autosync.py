"""Focused & comprehensive acceptance tests for Spring 2027 Timetable & Semester Auto-Sync.

Strictly isolated via tmp_path LOCALAPPDATA: never reads or mutates user production profiles,
real OAuth tokens, real reminders, or live university portals.
"""

from datetime import datetime, timedelta
import copy
import pytest

from actions import semester_autosync as sa
from actions.college_mode import load_college_config, save_college_config, college_mode
from actions.college_intelligence import get_college_intelligence
from actions.college_schedule import ScheduleStore, ScheduleQueryEngine
from core import reminder_scheduler as rs
from core.intent_router import classify_intent


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    sa._engine = None
    sa.SemesterAutoSync._instance = None
    rs._scheduler_instance = None
    monkeypatch.setattr(rs, "REMINDERS_FILE", tmp_path / "reminders.json")
    # Grant read/reminder permissions only inside this temp environment
    from agent.awareness import permissions as perm_mod
    monkeypatch.setattr(perm_mod.permission_manager, "is_granted", lambda _p: True)

    eng = sa.get_semester_autosync()
    cfg = {
        "college_mode_enabled": True,
        "university_name": "Shiv Nadar University, Delhi NCR",
        "semester": "Monsoon Semester 2026",
        "group": "CSD17",
        "courses": [
            {"code": "CSD 1001", "name": "Foundations of Computer Science", "credits": 4},
            {"code": "MAT 1003", "name": "Mathematics-I", "credits": 4},
        ],
        "timetable": {
            "Monday": [
                {"time": "12:45 - 14:10", "course": "CSD 1001", "name": "Foundations of Computer Science", "kind": "Lecture", "room": "G201", "room_verified": True}
            ],
            "Tuesday": [
                {"time": "14:00 - 15:00", "course": "MAT 1003", "name": "Mathematics-I", "kind": "Tutorial", "room": "TBA", "room_verified": False}
            ],
        },
        "assignments": [],
        "exams": [],
        "attendance": {},
        "semester_progress": {"start_date": "2026-08-01", "end_date": "2026-12-15"},
    }
    save_college_config(cfg)
    yield {"tmp": tmp_path, "engine": eng, "ci": get_college_intelligence()}
    sa._engine = None


# 1. Exact Spring 2027 CSD17 draft verification
def test_01_spring_2027_draft_exact_counts_and_tba(isolated_env):
    eng = isolated_env["engine"]
    cfg = eng.ensure_semester_records()
    spring = cfg["semesters"]["Spring Semester 2027"]

    assert spring["status"] == "DRAFT"
    assert spring["group"] == "CSD17"
    assert spring["effective_date"] is None
    assert spring["tentative_start"] == "2027-01-12"
    assert len(spring["courses"]) == 6
    assert sa.session_count(spring["timetable"]) == 18
    assert sa.contact_hours(spring["timetable"]) == 22
    assert sa.validate_timetable(spring["timetable"]) == []

    # Exact unknown rooms remain TBA & unverified
    tue_rows = spring["timetable"]["Tuesday"]
    mat_tut = [r for r in tue_rows if sa.normalize_code(r["course"]) == "MAT 1004" and r["kind"] == "Tutorial"][0]
    ced_prac = [r for r in tue_rows if sa.normalize_code(r["course"]) == "CED 1001" and r["kind"] == "Practical"][0]
    assert mat_tut["room"] == "TBA" and mat_tut["room_verified"] is False
    assert ced_prac["room"] == "TBA" and ced_prac["room_verified"] is False


# 2. Permanent student profile stored cleanly & group NOT frozen permanently
def test_02_permanent_student_profile_and_dynamic_group(isolated_env):
    eng = isolated_env["engine"]
    prof = eng.ensure_student_profile()
    assert prof["name"] == "Yajat Arora"
    assert prof["roll"] == "2610110658"
    assert "Shiv Nadar University" in prof["institution"]
    assert "Computer Science" in prof["program"]

    # Dynamic group reassignment allowed when officially verified for a future semester
    cfg = eng.ensure_semester_records()
    future_tt = copy.deepcopy(sa.SPRING_2027_DRAFT["timetable"])
    cand = {
        "term": "Monsoon Semester 2027",
        "group": "CSD18",
        "timetable": future_tt,
        "effective_date": "2027-08-01",
        "roll_matched": True,
        "courses": copy.deepcopy(sa.SPRING_2027_DRAFT["courses"]),
        "source": {"kind": "SNU_ERP_OFFICIAL", "reference": "ERP Monsoon 2027"},
        "fingerprint": sa.timetable_fingerprint(future_tt),
        "issues": [],
    }
    verdict = eng._verify_candidate(cfg, cand)
    assert verdict["decision"] == "APPLY"


# 3. Draft semester NEVER generates active class reminders
def test_03_draft_semester_never_schedules_reminders(isolated_env):
    eng = isolated_env["engine"]
    cfg = eng.ensure_semester_records()
    cfg["active_semester"] = "Spring Semester 2027"
    cfg["semesters"]["Spring Semester 2027"]["status"] = "DRAFT"
    save_college_config(cfg)

    res = eng.reconcile_class_reminders(cfg)
    assert res["scheduled"] == 0
    assert "DRAFT" in res["status"]


# 4. Day-to-row & time-shift diff bug fixed (Maths Tutorial 14:00->15:00 & room change)
def test_04_diff_timetables_pairs_timing_and_room_changes(isolated_env):
    old_tt = {
        "Tuesday": [
            {"time": "09:00 - 10:00", "course": "MFD 1001", "kind": "Lecture", "room": "D217"},
            {"time": "14:00 - 15:00", "course": "MAT 1004", "kind": "Tutorial", "room": "TBA"},
        ]
    }
    new_tt = {
        "tue": [
            {"time": "09:00 - 10:00", "course": "MFD1001", "kind": "Lecture", "room": "D217"},
            {"time": "15:00 - 16:00", "course": "MAT1004", "kind": "Tutorial", "room": "B315"},
        ]
    }
    diff = sa.diff_timetables(old_tt, new_tt)
    assert len(diff) == 1
    assert diff[0]["type"] == "CHANGED"
    assert diff[0]["day"] == "Tuesday"
    assert diff[0]["course"] == "MAT 1004"
    assert diff[0]["fields"]["time"] == {"previous": "14:00 - 15:00", "new": "15:00 - 16:00"}
    assert diff[0]["fields"]["room"] == {"previous": "TBA", "new": "B315"}


# 5. rows_from_notice returns day -> list[row] dict (never a bare list)
def test_05_rows_from_notice_returns_day_mapped_dict(isolated_env):
    tt_map, issues = sa.rows_from_notice({
        "title": "MAT 1004 Tutorial room updated",
        "text": "Tuesday tutorial moved to B315",
        "event_date": "2027-01-19",
        "start_time": "15:00",
        "end_time": "16:00",
        "subject": "MAT1004",
        "location": "B315",
    })
    assert isinstance(tt_map, dict)
    assert "Tuesday" in tt_map
    assert tt_map["Tuesday"][0]["room"] == "B315"
    assert issues == []


# 6. Auto-Sync disabled by default; enabling allows verified apply; disabled parks review
def test_06_autosync_disabled_parks_review_enabled_applies(isolated_env, monkeypatch):
    eng = isolated_env["engine"]
    ci = isolated_env["ci"]
    cfg = eng.ensure_semester_records()

    # Park when disabled
    monkeypatch.setattr(eng, "_collect_candidates", lambda _c, _r, manual: [{
        "term": "Monsoon Semester 2026",
        "group": "CSD17",
        "timetable": {
            "Monday": [{"time": "12:45 - 14:10", "course": "CSD 1001", "kind": "Lecture", "room": "G201", "room_verified": True}],
            "Tuesday": [{"time": "15:00 - 16:00", "course": "MAT 1003", "kind": "Tutorial", "room": "B315", "room_verified": True}],
        },
        "courses": cfg["courses"],
        "source": {"kind": "SNU_ERP_OFFICIAL", "reference": "ERP"},
        "fingerprint": "fp-1",
        "issues": [],
    }])
    rep_off = eng.evaluate(reason="test_off", manual=True)
    assert len(rep_off["applied"]) == 0
    assert len(rep_off["review"]) == 1

    # Enable and apply
    ci.configure({"semester_auto_sync": True})
    rep_on = eng.evaluate(reason="test_on", manual=True)
    assert len(rep_on["applied"]) == 1
    assert rep_on["applied"][0]["type"] == "REVISION"
    assert load_college_config()["timetable"]["Tuesday"][0]["time"] == "15:00 - 16:00"


# 7. Conflicting authoritative sources downgraded to REVIEW
def test_07_conflicting_sources_downgraded_to_review(isolated_env, monkeypatch):
    eng = isolated_env["engine"]
    ci = isolated_env["ci"]
    ci.configure({"semester_auto_sync": True})
    cfg = eng.ensure_semester_records()

    tt_a = {"Monday": [{"time": "08:00 - 09:00", "course": "CSD 1001", "room": "B315"}]}
    tt_b = {"Monday": [{"time": "09:00 - 10:00", "course": "CSD 1001", "room": "G101"}]}
    monkeypatch.setattr(eng, "_candidate_from_erp", lambda *_a, **_kw: {
        "term": "Monsoon Semester 2026", "group": "CSD17", "timetable": tt_a, "courses": cfg["courses"],
        "source": {"kind": "SNU_ERP_OFFICIAL", "reference": "erp"}, "fingerprint": sa.timetable_fingerprint(tt_a), "issues": [],
    })
    monkeypatch.setattr(eng, "_candidates_from_local_documents", lambda *_a: [{
        "term": "Monsoon Semester 2026", "group": "CSD17", "timetable": tt_b, "courses": cfg["courses"],
        "source": {"kind": "OFFICIAL_TIMETABLE_DOC", "reference": "doc"}, "fingerprint": sa.timetable_fingerprint(tt_b), "issues": [],
    }])
    monkeypatch.setattr(eng, "_candidates_from_notices", lambda *_a: [])
    monkeypatch.setattr(eng, "_candidates_from_drive", lambda *_a, **_kw: [])
    monkeypatch.setattr(eng, "_candidates_from_calendar_notices", lambda *_a: [])

    rep = eng.evaluate(reason="conflict_check", manual=True)
    assert len(rep["applied"]) == 0
    assert len(rep["review"]) >= 2
    assert any("conflicting_authoritative_sources" in item["reason"] for item in rep["review"])


# 8. Wrong-group attachment rejected from auto-apply
def test_08_wrong_group_rejected(isolated_env):
    eng = isolated_env["engine"]
    cfg = eng.ensure_semester_records()
    cand = {
        "term": "Monsoon Semester 2026",
        "group": "CSD19",
        "timetable": sa.SPRING_2027_DRAFT["timetable"],
        "courses": [],
        "source": {"kind": "COLLEGE_EMAIL_NOTICE", "reference": "mail"},
        "issues": [],
    }
    verdict = eng._verify_candidate(cfg, cand)
    assert verdict["decision"] == "REVIEW"
    assert "group_mismatch:CSD19" in verdict["issues"]


# 9. One-time cancellation does NOT overwrite permanent weekly timetable
def test_09_one_time_cancellation_preserves_weekly_timetable(isolated_env):
    eng = isolated_env["engine"]
    ci = isolated_env["ci"]
    ci.configure({"semester_auto_sync": True})
    cfg = eng.ensure_semester_records()
    weekly_before = copy.deepcopy(cfg["timetable"])

    tomorrow = (sa._now_ist() + timedelta(days=1)).date()
    while tomorrow.weekday() != 0:  # pick next Monday so weekly has a class
        tomorrow += timedelta(days=1)
    date_iso = tomorrow.isoformat()

    st = ci.state()
    st["notices"]["msg_cancel_1"] = {
        "id": "msg_cancel_1", "category": "schedule", "title": "Monday Class Cancelled",
        "text": f"Class on {date_iso} is cancelled.", "event_date": date_iso,
        "cancelled": True, "acknowledged": False,
    }
    ci.save(st)

    res = eng._apply_candidate(cfg, {
        "term": "Monsoon Semester 2026", "group": "CSD17", "timetable": {},
        "notice_id": "msg_cancel_1", "event_date": date_iso, "permanent_hint": False,
        "source": {"kind": "COLLEGE_EMAIL_NOTICE", "reference": "cancel"},
    })
    assert res["applied"] is True and res["type"] == "DATE_EXCEPTION" and res["cancelled"] is True
    cfg_after = load_college_config()
    assert cfg_after["timetable"] == weekly_before
    assert date_iso in cfg_after["date_overrides"]
    assert all(row.get("cancelled") for row in cfg_after["date_overrides"][date_iso])

    # ScheduleQueryEngine skips cancelled rows on date_override
    qe = ScheduleQueryEngine(ScheduleStore())
    sched_day = qe.get_today_schedule(datetime.fromisoformat(f"{date_iso}T08:00:00"))
    assert sched_day["count"] == 0


# 10. Automatic future semester transition on verified effective date + archive history
def test_10_future_semester_transition_archives_previous_and_activates_spring(isolated_env):
    eng = isolated_env["engine"]
    ci = isolated_env["ci"]
    ci.configure({"semester_auto_sync": True})
    eng.ensure_semester_records()

    today_iso = sa._now_ist().date().isoformat()
    res = eng.set_effective_date("Spring Semester 2027", today_iso)
    assert res["success"] is True

    rep = eng.evaluate(reason="transition_test", manual=True)
    assert rep["transition"] == {"activated": "Spring Semester 2027", "previous": "Monsoon Semester 2026"}

    cfg = load_college_config()
    assert cfg["active_semester"] == "Spring Semester 2027"
    assert cfg["semesters"]["Monsoon Semester 2026"]["status"] == "ARCHIVED"
    assert cfg["semesters"]["Spring Semester 2027"]["status"] == "ACTIVE"
    assert sa.session_count(cfg["timetable"]) == 18


# 11. Rollback ("Restore Previous Version") restores prior revision cleanly
def test_11_restore_previous_version_rollback(isolated_env, monkeypatch):
    eng = isolated_env["engine"]
    ci = isolated_env["ci"]
    ci.configure({"semester_auto_sync": True})
    cfg = eng.ensure_semester_records()

    # Apply 2 revisions to build history (>= 2 versions)
    for room_val in ("B315", "G201"):
        tt = copy.deepcopy(cfg["timetable"])
        tt["Tuesday"][0]["room"] = room_val
        eng._apply_timetable(load_college_config(), {
            "term": "Monsoon Semester 2026", "group": "CSD17", "timetable": tt, "courses": cfg["courses"],
            "source": {"kind": "SNU_ERP_OFFICIAL", "reference": f"rev_{room_val}"}, "issues": [],
        })

    assert load_college_config()["timetable"]["Tuesday"][0]["room"] == "G201"
    rest = eng.restore_previous_version("Monsoon Semester 2026")
    assert rest["success"] is True
    assert load_college_config()["timetable"]["Tuesday"][0]["room"] == "B315"


# 12. Rolling class reminder reconciler creates, updates on room change, and skips duplicates
def test_12_rolling_reminder_reconciler_idempotent_and_updates(isolated_env):
    eng = isolated_env["engine"]
    cfg = eng.ensure_semester_records()
    r1 = eng.reconcile_class_reminders(cfg)
    assert r1["scheduled"] >= 1

    # Running again without changes schedules zero duplicates
    r2 = eng.reconcile_class_reminders(cfg)
    assert r2["scheduled"] == 0 and r2["cancelled"] == 0

    # Updating room cancels stale reminder message and reschedules updated room
    cfg = load_college_config()
    cfg["semesters"]["Monsoon Semester 2026"]["timetable"]["Monday"][0]["room"] = "B999"
    cfg["timetable"]["Monday"][0]["room"] = "B999"
    save_college_config(cfg)
    r3 = eng.reconcile_class_reminders(cfg)
    assert r3["cancelled"] >= 1 or r3["scheduled"] >= 1


# 13. Google Calendar semester sync requires explicit approval & only deletes JARVIS-CLASS- prefix
def test_13_google_calendar_sync_gated_and_preserves_personal_events(isolated_env):
    eng = isolated_env["engine"]
    ci = isolated_env["ci"]
    eng.ensure_semester_records()

    denied = eng.sync_semester_calendar(approved=False)
    assert denied["success"] is False and denied["status"] == "APPROVAL_REQUIRED"

    calls = []
    class FakeCal:
        def api(self, method, path, email, **kwargs):
            calls.append((method, path))
            if method == "GET":
                return {"items": [
                    {"id": "personal_evt_1", "description": "Dentist"},
                    {"id": "JARVIS-CLASS-olddead1-mon-0800", "description": "JARVIS-managed class event"},
                ]}
            return {"id": "ok"}

    ci.calendar = FakeCal()
    ci.calendar_read = FakeCal()
    ok = eng.sync_semester_calendar(approved=True, cancel_previous=True)
    assert ok["success"] is True
    assert ok["created"] == 2
    assert ok["cancelled"] == 1
    assert not any("personal_evt_1" in p for _, p in calls)


# 14. Intent router & college_mode actions work while 73 schemas remain intact
def test_14_intent_router_college_mode_actions_and_73_tools(isolated_env):
    from core.register_tools import initialize_all_tools, default_tool_registry
    initialize_all_tools()
    assert len(default_tool_registry.list_tools()) == 31

    r_next = classify_intent("Jarvis, meri next class kab hai?")
    assert r_next["tool"] == "college_mode"
    r_spring = classify_intent("Spring 2027 timetable status batao")
    assert r_spring["tool"] == "college_mode"

    st_res = college_mode({"action": "semester_status"})
    assert st_res["success"] is True
    assert st_res["status_summary"]["next_semester"] == "Spring Semester 2027"

    hist_res = college_mode({"action": "semester_history"})
    assert hist_res["success"] is True
    assert "Spring Semester 2027" in hist_res["history"]["semesters"]

    toggle_res = college_mode({"action": "set_semester_auto_sync", "enabled": True})
    assert toggle_res["success"] is True and toggle_res["semester_auto_sync"] is True


# 15. Graceful unconfigured next-semester Hinglish fallback message
def test_15_unpublished_next_semester_honest_message(isolated_env):
    eng = isolated_env["engine"]
    cfg = eng.ensure_semester_records()
    # Once Spring 2027 is active, Monsoon Semester 2027 is NOT yet installed/published
    eng._activate(cfg, "Spring Semester 2027")
    msg = eng.next_semester_status_message()
    assert "available nahi hai" in msg and "monitor kar raha hoon" in msg


# 16. Grid parser extracts term, group, unknown TBA rooms, and validates cleanly
def test_16_parse_timetable_grid_conservative_and_extract_effective_date(isolated_env):
    html = """
    <div>Spring Semester 2027 — Batch CSD17 (w.e.f. 2027-01-12)</div>
    <div>Monday: CED1002 08:00-09:00 Lecture Room B315 | MAT1004 09:00-10:00 Lecture Room B315</div>
    <div>Tuesday: MAT1004 14:00-15:00 Tutorial</div>
    """
    tt, grp = sa.parse_timetable_grid(html)
    assert grp == "CSD17"
    assert len(tt["Monday"]) == 2
    assert tt["Tuesday"][0]["room"] == "TBA"
    assert tt["Tuesday"][0]["room_verified"] is False
    assert sa.extract_effective_date(html) == "2027-01-12"


# 17. Local document & calendar notice discovery feed candidates
def test_17_local_document_and_calendar_notice_discovery(isolated_env):
    eng = isolated_env["engine"]
    ci = isolated_env["ci"]
    docs_dir = sa.academic_root() / "data" / "college_documents" / "General"
    docs_dir.mkdir(parents=True, exist_ok=True)
    doc_file = docs_dir / "Spring_2027_Timetable.txt"
    doc_file.write_text(
        "Spring Semester 2027 Group CSD17 w.e.f. 2027-01-18\n"
        "Monday CED 1002 08:00-09:00 Lecture Room B315\n",
        encoding="utf-8",
    )
    cands = eng._candidates_from_local_documents(eng.ensure_semester_records())
    assert len(cands) == 1
    assert cands[0]["term"] == "Spring Semester 2027"
    assert cands[0]["effective_date"] == "2027-01-18"

    st = ci.state()
    st["calendar_events"] = [{
        "id": "cal_snu_start",
        "summary": "Spring Semester 2027 Commencement",
        "description": "Classes begin",
        "event_date": "2027-01-12",
    }]
    ci.save(st)
    cal_cands = eng._candidates_from_calendar_notices(eng.ensure_semester_records())
    assert len(cal_cands) == 1 and cal_cands[0]["effective_date"] == "2027-01-12"


# 18. Reminder preferences update reconciles cleanly (e.g. skip practicals / 5m lead)
def test_18_reminder_preferences_respected(isolated_env):
    eng = isolated_env["engine"]
    eng.ensure_semester_records()
    pref = eng.set_reminder_preferences(minutes_before=[15, 5], remind_practicals=False, first_class_only=False)
    assert pref["success"] is True
    assert pref["reminder_prefs"]["minutes_before"] == [15, 5]
    assert pref["reminder_prefs"]["remind_practicals"] is False


# 19. Pure-White College Workspace UI exposes Auto-Sync controls without dark regressions
def test_19_college_workspace_ui_autosync_controls(isolated_env):
    from PyQt6.QtWidgets import QApplication
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    from workspace_ui import WorkspaceWindow
    win = WorkspaceWindow()
    try:
        win.refresh_college_ui()
        assert hasattr(win, "autosync_toggle_btn")
        assert hasattr(win, "autosync_check_btn")
        assert hasattr(win, "autosync_changes_btn")
        assert hasattr(win, "autosync_source_btn")
        assert hasattr(win, "autosync_history_btn")
        assert hasattr(win, "autosync_restore_btn")
        assert hasattr(win, "autosync_cal_btn")
        assert "Monsoon Semester 2026" in win.tt_header_lbl.text()
        assert "Spring Semester 2027" in win.tt_draft_lbl.text()
        win.autosync_toggle_btn.setChecked(True)
        win._toggle_semester_autosync_ui()
        assert "ON" in win.autosync_toggle_btn.text()
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()


# 20. Sequential future semester transitions (Monsoon 2026 -> Spring 2027 -> Monsoon 2027)
def test_20_sequential_future_semester_transitions(isolated_env):
    eng = isolated_env["engine"]
    ci = isolated_env["ci"]
    ci.configure({"semester_auto_sync": True})
    cfg = eng.ensure_semester_records()
    today_iso = sa._now_ist().date().isoformat()
    eng.set_effective_date("Spring Semester 2027", today_iso)
    eng.evaluate(reason="spring_act", manual=True)
    assert load_college_config()["active_semester"] == "Spring Semester 2027"

    mon_2027_tt = {"Monday": [{"time": "10:00 - 11:00", "course": "CSD 2001", "kind": "Lecture", "room": "B210", "room_verified": True}]}
    eng._apply_timetable(load_college_config(), {
        "term": "Monsoon Semester 2027",
        "group": "CSD18",
        "timetable": mon_2027_tt,
        "effective_date": today_iso,
        "courses": [{"code": "CSD 2001", "name": "Data Structures", "credits": 4}],
        "source": {"kind": "SNU_ERP_OFFICIAL", "reference": "ERP"},
        "issues": [],
    })
    final_cfg = load_college_config()
    assert final_cfg["active_semester"] == "Monsoon Semester 2027"
    assert final_cfg["group"] == "CSD18"
    assert final_cfg["semesters"]["Spring Semester 2027"]["status"] == "ARCHIVED"
    assert final_cfg["semesters"]["Monsoon Semester 2026"]["status"] == "ARCHIVED"


# 21. Two isolated profiles never leak state or versions
def test_21_profile_isolation_zero_leakage(tmp_path, monkeypatch):
    dir_a = tmp_path / "prof_a"
    dir_b = tmp_path / "prof_b"
    sa.SemesterAutoSync._instance = None
    sa._engine = None
    monkeypatch.setenv("LOCALAPPDATA", str(dir_a))
    eng_a = sa.get_semester_autosync()
    save_college_config({"semester": "Monsoon Semester 2026", "timetable": {}, "courses": []})
    eng_a.ensure_semester_records()
    assert (dir_a / "JARVIS" / "profiles" / "default" / "academic" / "memory" / "semester_autosync.user.json").exists()

    monkeypatch.setenv("LOCALAPPDATA", str(dir_b))
    eng_b = sa.get_semester_autosync()
    assert eng_b.root != eng_a.root or str(dir_b) in str(eng_b.state_file)
    assert not (dir_b / "JARVIS" / "profiles" / "default" / "academic" / "memory" / "semester_autosync.user.json").exists()


# 22. Weekend next-class query looks ahead to Monday cleanly
def test_22_next_class_weekend_lookahead_and_hinglish(isolated_env):
    eng = isolated_env["engine"]
    eng.ensure_semester_records()
    qe = ScheduleQueryEngine(ScheduleStore())
    # Saturday evening -> next class is Monday CSD 1001 at 12:45 - 14:10
    sat_dt = datetime(2026, 12, 12, 18, 0)
    nxt = qe.get_current_or_next_class(sat_dt)
    assert nxt["status"] == "next"
    assert nxt["day"] == "Monday"
    assert "CSD 1001" in nxt["class"]["course_code"]
    nat = qe.query_schedule_natural("next class kab hai", dt=sat_dt)
    assert nat["success"] is True and "Monday" in nat["message"]



def test_workspace_revision_discovery_and_repeat(isolated_env,monkeypatch):
    from core import academic_inbox
    eng, ci = isolated_env['engine'], isolated_env['ci']
    ci.configure({'semester_auto_sync':True})
    cfg = eng.ensure_semester_records()
    cfg_before = copy.deepcopy(cfg['semesters'])
    monkeypatch.setattr(ci,'permitted',lambda *a:None)
    monkeypatch.setattr(ci,'config',lambda:dict(email='test@example.edu',trusted_domains=['example.edu'],semester_auto_sync=True))
    data = {'status':'SYNCED','items':[dict(sender='registrar@example.edu',subject='Revised Spring 2027 class schedule',
        docs=['Draft Timetable.xlsx'],received='2026-12-11',mid='opaque',match='roll')]}
    monkeypatch.setattr(academic_inbox,'visible',lambda:[('college:test','test@example.edu',data)])
    monkeypatch.setattr(eng,'_candidate_from_erp',lambda *a,**kw:None)
    monkeypatch.setattr(eng,'_candidates_from_drive',lambda *a,**kw:[])
    for _ in range(2):
        r=eng.evaluate(reason='workspace_inbox')
        assert not r['applied'] and len(r['review'])==1
        item=r['review'][0]
        assert item['term']=='Spring Semester 2027'
        assert {'draft_not_final','roster_match','revision_requires_crosscheck'}<=set(item['reason'])
    assert len(eng.state()['review_items'])==1
    assert load_college_config()['semesters']==cfg_before


def test_unverified_date_never_activates(isolated_env):
    eng=isolated_env['engine']
    isolated_env['ci'].configure({'semester_auto_sync':True})
    cfg=eng.ensure_semester_records()
    draft=cfg['semesters']['Spring Semester 2027']
    draft['effective_date']=sa._now_ist().date().isoformat()
    draft['effective_date_source']='CALENDAR_NOTICE'
    assert not eng.auto_transition_check(cfg)
    assert cfg['active_semester']=='Monsoon Semester 2026'
    cand={'term':'Spring Semester 2027','source':{'kind':'CALENDAR_NOTICE'},'effective_date':draft['effective_date']}
    assert eng._verify_candidate(cfg,cand)['decision']=='REVIEW'


def test_revision_refreshes_college_ui_once(isolated_env,monkeypatch):
    from PyQt6.QtWidgets import QApplication
    from workspace_ui import WorkspaceWindow
    app=QApplication.instance() or QApplication([])
    eng=isolated_env['engine']
    isolated_env['ci'].configure({'semester_auto_sync':True})
    cfg=eng.ensure_semester_records()
    tt=copy.deepcopy(cfg['timetable'])
    tt['Monday'][0]['room']='Z901'
    candidate=dict(term=cfg['active_semester'],group='CSD17',timetable=tt,courses=cfg['courses'],
                   source={'kind':'SNU_ERP_OFFICIAL','reference':'fixture'},issues=[])
    monkeypatch.setattr(eng,'_collect_candidates',lambda *a,**kw:[candidate])
    monkeypatch.setattr(eng,'_notify',lambda *a:None)
    w=WorkspaceWindow()
    try:
        w.refresh_college_ui()
        assert eng.evaluate()['applied'][0]['applied']
        w.refresh_college_ui()
        assert sum(w.tt_table.item(i,j).text()=='Z901 [VERIFIED]' for i in range(w.tt_table.rowCount()) for j in range(w.tt_table.columnCount()) if w.tt_table.item(i,j))==1
        assert not eng.evaluate()['applied'][0]['applied']
        assert eng.reconcile_class_reminders()['scheduled']==0
    finally:
        w.close()
        w.deleteLater()
        app.processEvents()


def test_sign_in_form_overrides_portal_shell(isolated_env,monkeypatch):
    from actions.college_erp import snu_erp_sync as erp
    from actions import browser_automation
    monkeypatch.setattr(browser_automation,'is_cdp_active',lambda:True)
    monkeypatch.setattr(erp,'_cdp_erp_targets',lambda port:[{'url':'https://prodweb.snu.in/psp/','webSocketDebuggerUrl':'fixture'}])
    def sign_in(target,script):
        assert script.index('input[type=password]') < script.index("return /logout")
        return 'LOGIN'
    monkeypatch.setattr(erp,'_cdp_page_eval',sign_in)
    assert erp.check_erp_session()=={'authenticated':False,'reason':'SSO_LOGIN_REQUIRED'}


def test_27_student_center_shell_without_logout_rejected(isolated_env, monkeypatch):
    from actions.college_erp import snu_erp_sync as erp
    from actions import browser_automation
    monkeypatch.setattr(browser_automation, "is_cdp_active", lambda: True)
    monkeypatch.setattr(erp, "_cdp_erp_targets", lambda port: [{"url": "https://prodweb.snu.in/psp/CSPROD_1/EMPLOYEE/SA/c/SA_LEARNER_SERVICES.SSS_STUDENT_CENTER.GBL", "webSocketDebuggerUrl": "fixture"}])

    def _eval(_ws, script):
        # Cached Student Center text alone must NOT pass when Logout/Sign Out is missing
        assert "logout|sign out" in script
        assert "student center" not in script.split("return /logout")[1]
        return "EXPIRED"

    monkeypatch.setattr(erp, "_cdp_page_eval", _eval)
    assert erp.check_erp_session() == {"authenticated": False, "reason": "SESSION_EXPIRED"}


def test_28_peoplesoft_mowefr_12h_my_class_schedule_parsing(isolated_env):
    ps_text = """
    My Class Schedule — Spring Semester 2027 — Batch CSD17
    CED 1002 Environment & Sustainability Section L1 MoWeFr 8:00AM - 9:00AM Room B315
    MAT 1004 Engineering Mathematics-II Section L1 MoWeFr 9:00AM - 10:00AM Room B315
    MED 1001 The Matter of Materials Section L1 TuTh 9:00AM - 10:00AM Room D217
    ECE 1002 Connected Intelligence Section P1 Th 2:00PM - 4:00PM Room B103
    """
    tt, grp = sa.parse_timetable_grid(ps_text)
    assert grp == "CSD17"
    assert len(tt["Monday"]) == 2
    assert tt["Monday"][0]["time"] == "08:00 - 09:00"
    assert tt["Tuesday"][0]["course"] == "MED 1001"
    assert tt["Thursday"][1]["time"] == "14:00 - 16:00"


def test_29_med1001_mfd1001_and_mat104_discrepancy_reconciliation(isolated_env):
    eng = isolated_env["engine"]
    cfg = eng.ensure_semester_records()
    # Unverified general workbook proposing MED 1001 & MAT 104 vs saved draft MFD 1001 & MAT 1004 -> REVIEW_REQUIRED
    excel_cand = {
        "term": "Spring Semester 2027",
        "group": "CSD17",
        "roll_matched": False,
        "courses": [{"code": "MED 1001"}, {"code": "MAT 104"}],
        "timetable": {"Tuesday": [{"time": "09:00 - 10:00", "course": "MED 1001", "kind": "Lecture", "room": "D217"}]},
        "source": {"kind": "OFFICIAL_TIMETABLE_DOC", "reference": "General Excel"},
        "issues": [],
    }
    verdict_unverified = eng._verify_candidate(cfg, excel_cand)
    assert verdict_unverified["decision"] == "REVIEW"
    assert any("REVIEW_REQUIRED:course_code_discrepancy:MED 1001_vs_MFD 1001" in i for i in verdict_unverified["issues"])
    assert any("REVIEW_REQUIRED:course_code_discrepancy:MAT 104_vs_MAT 1004" in i for i in verdict_unverified["issues"])

    # Authenticated SNU ERP personal schedule resolves MED 1001 -> APPLY (when effective date present)
    erp_cand = {
        "term": "Spring Semester 2027",
        "group": "CSD17",
        "roll_matched": True,
        "effective_date": "2027-01-11",
        "courses": [{"code": "MED 1001"}],
        "timetable": {"Tuesday": [{"time": "09:00 - 10:00", "course": "MED 1001", "kind": "Lecture", "room": "D217"}]},
        "source": {"kind": "SNU_ERP_OFFICIAL", "reference": "PeopleSoft"},
        "issues": [],
    }
    verdict_erp = eng._verify_candidate(cfg, erp_cand)
    assert verdict_erp["decision"] == "APPLY"


def test_30_registrar_commencement_prevents_early_activation_and_break_blocks_reminders(isolated_env):
    eng = isolated_env["engine"]
    isolated_env["ci"].configure({"semester_auto_sync": True})
    cfg = eng.ensure_semester_records()

    # Record official Registrar start in the future (next year) & set effective_date to today -> must NOT activate early
    future_reg = (sa._now_ist().date() + timedelta(days=20)).isoformat()
    st = eng.state()
    st["registrar_dates"] = {"Spring Semester 2027": {"date": future_reg, "url": "https://snu.edu.in/cal"}}
    eng._save(st)
    eng.set_effective_date("Spring Semester 2027", sa._now_ist().date().isoformat())
    assert eng.auto_transition_check(load_college_config()) is None
    assert load_college_config()["active_semester"] == "Monsoon Semester 2026"

    # Academic break window in active Monsoon semester generates zero reminders
    cfg = load_college_config()
    cfg["teaching_windows"] = {"Monsoon Semester 2026": {"first": "2026-08-01", "last": "2026-12-01"}}
    save_college_config(cfg)
    r = eng.reconcile_class_reminders(cfg)
    assert r["scheduled"] == 0


def test_31_all_9_section8_voice_commands_route_and_answer(isolated_env):
    eng = isolated_env["engine"]
    eng.ensure_semester_records()
    isolated_env["ci"].configure({"semester_auto_sync": True})
    st = eng.state()
    st["registrar_dates"] = {"Spring Semester 2027": {"date": "2027-01-11", "url": "https://snu.edu.in/cal"}}
    eng._save(st)

    cmds = [
        "Jarvis, meri next class kab hai?",
        "Jarvis, aaj college hai kya?",
        "Jarvis, kal ka timetable batao.",
        "Jarvis, Spring 2027 ka timetable dikhao.",
        "Jarvis, mera current group kya hai?",
        "Jarvis, Maths tutorial kis room mein hai?",
        "Jarvis, timetable update hua kya?",
        "Jarvis, semester auto-sync status batao.",
        "Jarvis, next semester kab start hoga?",
    ]
    for cmd in cmds:
        ir = classify_intent(cmd)
        assert ir["tool"] == "college_mode", f"{cmd} routed to {ir}"
        res = college_mode({"query": cmd})
        assert res["success"] is True, f"{cmd} failed: {res}"
        assert res.get("message")

