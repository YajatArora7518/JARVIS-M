"""No real profile, network, notifications or file disposal in regression tests."""
import base64
import io
import zipfile
from datetime import datetime
import pytest
from core import academic_inbox as mail, academic_documents as doc, storage_review as disk

PERSON = dict(name='Sampleton Sharma', roll='1234567890')


@pytest.mark.parametrize('line,want',[
    ('SampletonSharma','name'), ('sampleton   SHARMA','name'), ('Sampleton S.', 'possible'),
    ('12345678900',''), ('01234567890',''), ('1234567890','roll'), ('> 1234567890',''),
    ('Sampleton Sharma 1234567891','conflict'), ('example 1234567890','')])
def test_match(line,want):
    assert doc.identity(line,PERSON)==want


def test_csv():
    data = b'Roll No,Name,Room,Seat\n1234567891,Other,A,1\n1234567890,Sampleton Sharma,B,2'
    assert doc.scan('file.csv',data,PERSON)==[('roll','CSV row 3',{'room':'B','seat':'2'})]
    assert doc.scan('file.csv',data.replace(b'Sampleton Sharma',b'Other'),PERSON)[0][0]=='conflict'
    assert not doc.scan('file.csv',data.splitlines()[1],PERSON)


def test_workbook():
    out = io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        z.writestr('xl/worksheets/sheet2.xml','''<worksheet><sheetData>
        <row r="1"><c r="A1"><v>Roll Number</v></c><c r="C1"><v>Batch</v></c></row>
        <row r="2"><c r="A2"><v>1234567891</v></c><c r="C2"><v>3</v></c></row>
        <row r="7"><c r="A7"><v>1234567890</v></c><c r="C7"><v>2</v></c></row>
        </sheetData></worksheet>''')
    assert doc.scan('test.xlsx',out.getvalue(),PERSON)==[('roll','sheet2 row 7',{'batch':'2'})]


def test_block():
    assert doc.scan('file.txt',b'Roll Number: 1234567890\nName: Sampleton Sharma\nRoom: D\nSeat: 11\nRoll Number: 1234567891\nSeat: 50',PERSON)[0][2]=={'room':'D','seat':'11'}


@pytest.mark.parametrize('text,expected',[
    ('Tomorrow 11:59 PM',('2026-12-14','23:59')),
    ('Monday',('2026-12-14','')),
    ('3 PM',('','15:00')),('today or tomorrow',('','')),('01/02',('','')),('tomorrow 3 PM GMT',('2026-12-14',''))])
def test_deadlines(text,expected):
    assert mail.deadline(text,datetime(2026,12,13,23,tzinfo=mail.IST))==expected


def message(text='MAT1003 quiz tomorrow',mid='1'):
    return dict(id=mid,internalDate='1797143251000',payload=dict(headers=[
        dict(name='from',value='teacher@example.edu'),dict(name='subject',value=text)],
        mimeType='text/plain',body={'data':base64.urlsafe_b64encode(b'notice').decode()}))


CFG = dict(trusted_domains=['example.edu'],trusted_senders=[])


def test_priority():
    def analyze(subject):
        return mail.analyze(message(subject),'college','student@example.edu',PERSON,['MAT1003'],CFG,None)
    assert analyze('MAT1003 quiz tomorrow')['priority']=='P1'
    assert analyze('MAT1003 exam rescheduled')['priority']=='P0'
    assert analyze('ABC9999 quiz tomorrow')['priority']=='P3'
    assert analyze('quiz tomorrow')['priority']=='P2'
    assert analyze('MAT1003 class financing options')['priority']=='P2'
    assert analyze('MAT1003 class rescheduled')['priority']=='P1'


def test_incremental(tmp_path,monkeypatch):
    monkeypatch.setattr(mail,'academic_root',lambda:tmp_path)
    calls = []
    def api(method,path,email,params):
        if email.startswith('expired'):
            raise RuntimeError('AUTHORIZATION_REQUIRED')
        calls.append((path,email))
        return {'messages':[{'id':'1'}]} if path=='messages' else message()
    def run(email,active=True):
        return mail.poll('college',email,api,PERSON,['MAT1003'],CFG,1797143251,lambda:active)
    assert run('first')=='SYNCED'
    assert run('first')=='SYNCED'
    assert calls.count(('messages/1','first'))==1
    assert run('second')=='SYNCED'
    assert len(mail.state())==2
    assert run('expired')=='AUTHORIZATION_REQUIRED'
    assert run('expired')=='BACKOFF'
    assert run('paused',False)=='PAUSED'
    assert len(mail.state())==3
    assert 'teacher@example.edu' not in (tmp_path/'inbox.dpapi.json').read_text()


def test_merge():
    box = {}
    x = mail.analyze(message(),'college','student@example.edu',PERSON,['MAT1003'],CFG,None)
    mail.merge(box,x)
    mail.merge(box,dict(x,mid='2'))
    assert len(box['items'])==1
    mail.merge(box,dict(x,mid='3',correction=True,fingerprint='changed',received='2027-01-01'))
    assert box['items'][1]['superseded']=='3'


def test_disk(tmp_path,monkeypatch):
    monkeypatch.setattr(disk,'allowed',lambda _:True)
    for name in ['first','second','third']:
        (tmp_path/name).write_bytes(b'same' if name!='third' else b'diff')
    result = disk.inventory({'Downloads':tmp_path})
    assert result['totals']['Downloads']==12
    assert sum(x['duplicate'] for x in result['files'])==2
    assert all(x['risk']=='PROTECTED' for x in result['files'])
    assert disk.inventory({'Downloads':tmp_path},limit=1)['count']==1
    assert disk.recycle(result['files'][0],lambda _:True)=='No change.'
    assert (tmp_path/'first').exists()


def test_denied(monkeypatch):
    monkeypatch.setattr(disk,'allowed',lambda _:False)
    with pytest.raises(PermissionError):
        disk.inventory({})


def test_workspace_academic_worker_before_quit(tmp_path,monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path))
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import QEventLoop,QTimer
    import workspace_ui
    import core.operator_actions as ops
    import core.academic_ui as ui
    app = QApplication.instance() or QApplication([])
    win = workspace_ui.WorkspaceWindow()
    calls = []
    monkeypatch.setattr(mail,'state',lambda:{})
    monkeypatch.setattr(ui,'enabled',lambda:True)
    monkeypatch.setattr(ops,'allowed',lambda _:True)
    monkeypatch.setattr(win.academic,'refresh',lambda notify:calls.append(('done',notify)))
    def read(active):
        calls.append(('active',active()))
        return {'college':'SYNCED'}
    monkeypatch.setattr(mail,'sync',read)
    win._proactive_enabled = True
    win._start_academic_sync(False)
    win._start_academic_sync(False)
    loop = QEventLoop()
    QTimer.singleShot(100,loop.quit)
    loop.exec()
    assert win._mail_sync_job.wait(2000)
    app.processEvents()
    assert calls.count(('active',True))==1
    assert ('done',True) in calls
    win.close()
