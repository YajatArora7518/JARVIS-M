import datetime as dt
import threading
import zipfile
from unittest.mock import Mock
import pytest

from core import scheduled_whatsapp as jobs
from core import operator_actions as op

PHONE = "+12025550133"
BODY = "Synthetic only\nSecond LINE"


@pytest.fixture
def store(tmp_path, monkeypatch):
    clock = [1800000000]
    monkeypatch.setattr(jobs, "time", Mock(time=lambda:clock[0]))
    monkeypatch.setattr(jobs,"dispatch",Mock(side_effect=AssertionError("unexpected dispatch")))
    return jobs.ScheduledActions(tmp_path), clock


@pytest.mark.parametrize("query,content,hour,weekly",[
    ("Jarvis, Vedant ko kal subah 9 baje Happy Birthday bhej dena","Happy Birthday",9,False),
    ("Rohan ko Monday 8 PM pe message bhejna ki assignment submit kar dena","assignment submit kar dena",20,False),
    ("हरि को कल सुबह ९ बजे नमस्ते भेज देना","नमस्ते",9,False),
    ("Send WhatsApp to Test tomorrow at 7 PM: Hello\nOK","Hello\nOK",19,False),
    ("Har Friday 6 PM baje Test ko weekly reminder bhejna","weekly reminder",18,True)])
def test_ist(query,content,hour,weekly):
    now=dt.datetime(2026,12,14,21,tzinfo=jobs.IST)
    who,message,due,repeat=jobs.parse(query,now)
    stamp=dt.datetime.fromtimestamp(due,jobs.IST)
    assert stamp>now and stamp.hour==hour and message==content and weekly==repeat
    if who=="Rohan":
        assert stamp.day==21


def test_pipeline_never_sends_future_message(tmp_path,monkeypatch):
    from core.command_pipeline import process_user_command
    monkeypatch.setattr(jobs,"profile_root",lambda:tmp_path)
    monkeypatch.setattr(jobs,"exact_number",lambda name:PHONE)
    r=process_user_command("Test ko kal subah 9 baje Hello bhejna",source="voice")
    assert r["status"]=="DRAFT"
    assert jobs.ScheduledActions().rows()[0]["state"]=="DRAFT"
    assert process_user_command("Test ko kal 9 baje Hello bhejna")["status"]=="TIME_REQUIRED"
    assert process_user_command("send WhatsApp to Test in 5 minutes")["status"]=="SCHEDULE_DETAILS_REQUIRED"


def test_approval_persistence_encryption_cancel_and_edit(store):
    s,c=store
    key=s.save(PHONE,BODY,c[0]+10,False,False)
    assert PHONE.encode() not in s.path.read_bytes() and b"Synthetic only" not in s.path.read_bytes()
    s.tick()
    key2=s.save(PHONE,BODY,c[0]+20,False,True,replace=key)
    with pytest.raises(ValueError):
        s.save(PHONE,BODY,c[0]+20,False,True)
    s.cancel(key2)
    c[0]+=30
    jobs.ScheduledActions(s.root).tick()
    assert all(r["state"]=="CANCELLED" for r in s.rows())
    jobs.dispatch.assert_not_called()


def test_weekly_and_missed(store,monkeypatch):
    s,c=store
    s.save(PHONE,BODY,c[0]+1,True,True)
    s.policy((True,60))
    c[0]+=200
    s.tick()
    assert s.rows()[0]["state"]=="SCHEDULED"
    s.policy((False,60))
    s.tick()
    pending,old=s.rows()
    assert old["state"]=="MISSED" and pending["due"]==old["due"]+jobs.WEEK
    jobs.dispatch.assert_not_called()
    c[0]=pending["due"]
    fake=Mock(return_value=("SENT_VERIFIED","SENT"))
    monkeypatch.setattr(jobs,"dispatch",fake)
    jobs.ScheduledActions(s.root).tick()
    s.tick()
    fake.assert_called_once()
    assert [r["state"] for r in s.rows()]==["SCHEDULED","SENT_VERIFIED","MISSED"]


def test_concurrent_claim_and_uncertain_result(store,monkeypatch):
    s,c=store
    s.save(PHONE,BODY,c[0]+1,True,True)
    c[0]+=1
    started,release=threading.Event(),threading.Event()
    def block(row):
        started.set()
        release.wait(4)
        raise TimeoutError
    fake=Mock(side_effect=block)
    monkeypatch.setattr(jobs,"dispatch",fake)
    t=threading.Thread(target=s.tick)
    t.start()
    try:
        assert started.wait(3)
        jobs.ScheduledActions(s.root).tick()
    finally:
        release.set()
        t.join(5)
    s.tick()
    fake.assert_called_once()
    assert [r["state"] for r in s.rows()]==["NEEDS_ATTENTION"]


def test_crash_after_claim(store):
    s,c=store
    key=s.save(PHONE,BODY,c[0]+1,False,True)
    row=s.rows()[0]
    with s.db() as db:
        s.put(db,dict(row,state="DISPATCHING"))
    c[0]+=2
    jobs.ScheduledActions(s.root).tick()
    assert s.rows()[0]["reason"]=="INTERRUPTED"
    jobs.dispatch.assert_not_called()
    with pytest.raises(ValueError):
        s.cancel(key)


@pytest.mark.parametrize("status,expected",[
    ("SENT_UI_VERIFIED","SENT_VERIFIED"),("SUBMITTED_UI_VERIFIED","SENT_UNCONFIRMED"),
    ("LOGIN_REQUIRED","FAILED"),("SEND_UNVERIFIED","NEEDS_ATTENTION"),
    ("DESKTOP_UNAVAILABLE","FAILED")])
def test_desktop_only_dispatch(monkeypatch,status,expected):
    from actions.windows_whatsapp_desktop_executor import windows_whatsapp_desktop_executor as native
    monkeypatch.setattr(op,"allowed",lambda name:True)
    monkeypatch.setattr(jobs,"interactive",lambda:True)
    send=Mock(return_value=dict(status=status,success=True,verified=True))
    monkeypatch.setattr(native,"execute_send_message",send)
    row=dict(id="probe",number=PHONE,text=BODY)
    assert jobs.dispatch(row)[0]==expected
    send.assert_called_once_with(PHONE,BODY,command_id="probe",force_send=True)
    monkeypatch.setattr(jobs,"interactive",lambda:False)
    assert jobs.dispatch(row)[1]=="SESSION_UNAVAILABLE"
    assert send.call_count==1


def test_blocked_package_and_restrictions(tmp_path,monkeypatch):
    monkeypatch.setattr(op,"profile_root",lambda:tmp_path)
    (tmp_path/"settings").mkdir()
    (tmp_path/"settings/operator-access.json").write_text('{"Install apps":false,"Scheduled messages":false}')
    assert not op.allowed("scheduled_whatsapp")
    assert op.command("Discord install karo")["status"]=="DENIED"
    assert op.command("uninstall everything")["status"]=="EXACT_PACKAGE_REQUIRED"
    assert op.command("uninstall Discord & calc")["status"]=="EXACT_PACKAGE_REQUIRED"


def test_files(tmp_path,monkeypatch):
    from actions import file_controller as f
    monkeypatch.setenv("JARVIS_ALLOWED_PATHS",str(tmp_path))
    assert "Refused" in f.delete_file(str(tmp_path))
    src=tmp_path/"one.txt"
    src.write_text("abc")
    monkeypatch.setattr(f.send2trash,"send2trash",Mock(side_effect=ImportError))
    assert "Could not delete" in f.delete_file(src) and src.exists()
    other=tmp_path/"two.txt"
    other.write_text("original")
    f.copy_file(src,str(other))
    assert other.read_text()=="original"
    assert f.archive(src)["verified"]
    src.rename(tmp_path/"old.txt")
    assert f.archive(tmp_path/"one.txt.zip",True)["verified"]
    assert (src/"one.txt").read_text()=="abc"
    with zipfile.ZipFile(tmp_path/"malicious.zip","w") as z:
        z.writestr("../escape.txt","bad")
    assert not f.archive(tmp_path/"malicious.zip",True)["verified"]
    assert not (tmp_path/"escape.txt").exists()


def test_controller_verifies_file_results(tmp_path,monkeypatch):
    from actions.windows_system_controller import execute_system_capability as execute
    monkeypatch.setenv("JARVIS_ALLOWED_PATHS",str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    path=tmp_path/"probe.txt"
    assert execute("create_file",dict(path=str(path),content="unique"))["verified"]
    assert not execute("create_file",dict(path=str(path),content="overwritten"))["verified"]
    assert execute("read_file",dict(path=str(path)))["stdout"]=="unique"
    assert execute("rename_file",dict(source=str(path),new_name="test.txt"))["verified"]
    assert not execute("delete_file",dict(path=str(tmp_path)))["verified"]


def test_no_force_tree_or_substring_kill(monkeypatch):
    from actions.computer_settings import computer_settings
    from types import SimpleNamespace
    import psutil,subprocess
    monkeypatch.setattr(psutil,"process_iter",lambda *a:[SimpleNamespace(info={"pid":555,"name":"otherchrome.exe"})])
    run=Mock()
    monkeypatch.setattr(subprocess,"run",run)
    assert not computer_settings({"action":"close_app","value":"chrome"})["success"]
    run.assert_not_called()


def test_no_browser_substitution_on_search_failure(monkeypatch):
    from actions import whatsapp_number_navigation as nav
    import actions.whatsapp_desktop_visual as visual
    import actions.windows_whatsapp_desktop_executor as desktop
    monkeypatch.setattr(desktop,"win32_find_whatsapp_hwnd",lambda:0)
    monkeypatch.setattr(visual,"execute_visual",Mock(return_value={"status":"SEARCH_UNAVAILABLE"}))
    start=Mock(side_effect=OSError)
    monkeypatch.setattr(nav.os,"startfile",start)
    browser=Mock()
    monkeypatch.setattr(nav.webbrowser,"open",browser)
    for action in ["send","voice_call"]:
        assert nav.verify_number(PHONE,action,BODY)["status"]=="DESKTOP_UNAVAILABLE"
    assert start.call_count==2
    assert all(BODY not in call.args[0] for call in start.call_args_list)
    browser.assert_not_called()


def test_calendar_permissions_and_service_ownership(tmp_path,monkeypatch):
    monkeypatch.setattr(op,"profile_root",lambda:tmp_path)
    (tmp_path/"settings").mkdir()
    path=tmp_path/"settings/operator-access.json"
    path.write_text("not json")
    assert not op.allowed("whatsapp_voice_call")
    path.write_text('{"Calendar changes":false}')
    assert not op.allowed("calendar_write")
    assert op.allowed("email_write")


def test_frozen_startup_explicit(monkeypatch):
    from actions import windows_startup as startup
    import sys
    key=Mock()
    monkeypatch.setattr(startup,"winreg",key)
    monkeypatch.setattr(sys,"frozen",True,raising=False)
    assert startup.windows_startup("enable")["success"]
    assert key.SetValueEx.call_args.args[-1]=='"'+sys.executable+'"'

def test_keyboard_and_visible_quit_use_guarded_shutdown(monkeypatch,tmp_path):
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    from PyQt6.QtWidgets import QApplication, QMessageBox
    from PyQt6.QtGui import QShortcut
    from workspace_ui import WorkspaceWindow
    app=QApplication.instance() or QApplication([])
    w=WorkspaceWindow()
    try:
        quit_app=Mock()
        monkeypatch.setattr(w,"_quit_application",quit_app)
        monkeypatch.setattr(QMessageBox,"question",Mock(return_value=QMessageBox.StandardButton.Cancel))
        assert w.quit_workspace_btn.accessibleName()=="Quit JARVIS"
        w.quit_workspace_btn.click()
        quit_app.assert_not_called()
        shortcut=next(s for s in w.findChildren(QShortcut) if s.key().toString()=="Ctrl+Q")
        monkeypatch.setattr(QMessageBox,"question",Mock(return_value=QMessageBox.StandardButton.Yes))
        shortcut.activated.emit()
        quit_app.assert_called_once()
    finally:
        w.close()
        w.deleteLater()
        app.processEvents()
