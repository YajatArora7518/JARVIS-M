"""Date-aware schedule and refresh cadence regression checks."""
from datetime import datetime
from types import SimpleNamespace

from actions.college_mode import classes_on
from actions.college_schedule import ScheduleParser, ScheduleQueryEngine


def test_teaching_window_ends_before_winter_break():
    raw = {'semester':'Monsoon Semester 2026','teaching_windows':{
        'Monsoon Semester 2026':{'last':'2026-12-01'},'Spring Semester 2027':{'first':'2027-01-11'}},
        'timetable':{'Monday':[{'course':'ABC 101','time':'09:00 - 10:00'}]}}
    store = SimpleNamespace(_data=ScheduleParser.parse_config(raw))
    store.get_day_classes = lambda day:store._data['timetable'].get(day,[])
    engine = ScheduleQueryEngine(store)
    assert engine.get_current_or_next_class(datetime(2026,11,30,9,15))['status']=='current'
    assert engine.get_current_or_next_class(datetime(2026,12,13))['academic_break']
    assert not engine.get_tomorrow_schedule(datetime(2026,12,13))['classes']
    assert not classes_on(raw,datetime(2027,1,11))
    raw['semester']='Spring Semester 2027'
    assert not classes_on(raw,datetime(2027,1,4))
    assert len(classes_on(raw,datetime(2027,1,11)))==1


def test_dated_exceptions_override_only_the_named_day():
    row={'course':'ABC 101','time':'09:00 - 10:00'}
    cfg={'semester':'A','teaching_windows':{'A':{'last':'2026-12-01'}},
         'timetable':{'Monday':[row]},
         'date_overrides':{'2026-12-14':[row], '2026-12-21':[dict(row,cancelled=True)]}}
    assert classes_on(cfg,datetime(2026,12,14))==[row]
    assert not classes_on(cfg,datetime(2026,12,21))
    assert not classes_on(cfg,datetime(2026,12,28))
    assert cfg['timetable']['Monday']==[row]


def test_sidebar_interruption_and_high_refresh_orb(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PyQt6.QtWidgets import QApplication,QWidget,QMainWindow
    import time
    from workspace_ui import _DisplayMotionController,GoldenOrbWidget
    app=QApplication.instance() or QApplication([])
    window=QMainWindow()
    pane=QWidget(window)
    window.show()
    app.processEvents()
    motion=_DisplayMotionController(window)
    motion.reduced_motion=False
    finished=[]
    motion.animate_width(pane,10,200,on_done=lambda:finished.append(1))
    motion.animate_width(pane,20,50,duration_ms=55,on_done=lambda:finished.append(2))
    deadline=time.monotonic()+2
    while not finished and time.monotonic()<deadline:
        app.processEvents()
        time.sleep(.005)
    assert finished==[2] and pane.maximumWidth()==50
    assert not motion.diagnostics()['active_animations']
    orb=GoldenOrbWidget(window)
    for hz, interval in ((60,17),(144,7),(200,5),(240,5)):
        orb.set_display_refresh_rate(hz)
        assert orb._anim_timer.interval()==interval
    orb.pause()
    assert not orb.is_animating()
    window.close()
