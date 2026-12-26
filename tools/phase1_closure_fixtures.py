"""Disposable external prerequisites for legacy integration tests, not executors."""
from pathlib import Path
from types import SimpleNamespace
import json


def seed_academic_schedule(settings):
    """Create the synthetic schedule used by the legacy acceptance tests."""
    settings.mkdir(parents=True, exist_ok=True)
    timetable = {
        "Monday": [{"course": "CSD 1001", "time": "12:45 - 14:10", "room": "G201"}],
        "Tuesday": [{"course": "PHY 1011", "time": "14:00 - 16:00", "room": "ROOM UNVERIFIED",
                     "room_verified": False, "session": "P9"}],
    }
    for day, count in (("Monday", 4), ("Tuesday", 3), ("Wednesday", 3), ("Thursday", 3), ("Friday", 3)):
        rows = timetable.setdefault(day, [])
        while len(rows) < count:
            hour = len(rows) + 14
            rows.append({"course": "Fixture Seminar", "time": f"{hour}:00 - {hour}:45", "room": "T1"})
    attendance = {course: {"attended": attended, "total": total} for course, attended, total in [
        ("CSD 1001", 18, 20), ("PHY 1011", 16, 20),
        ("Fixture A", 14, 16), ("Fixture B", 14, 16),
        ("Fixture C", 14, 16), ("Fixture D", 14, 15),
    ]}
    schedule = {
        "college_mode_enabled": True, "timetable": timetable, "attendance": attendance,
        "attendance_official": False, "attendance_source": "USER_REPORTED",
        "assignments": [{"id": "ASG-1", "title": "Fixture assignment"}],
        "user_overrides": {"locked": True, "source": "USER_OVERRIDE"}, "courses": [],
    }
    (settings / "college_schedule.json").write_text(json.dumps(schedule), encoding="utf-8")
    (settings / "college_intelligence.user.json").write_text(json.dumps({"email": "student@example.edu"}), encoding="utf-8")


def sdk_web(monkeypatch):
    import ddgs
    import requests
    import socket
    from unittest.mock import Mock
    monkeypatch.setattr(ddgs.DDGS,'text',lambda *a,**k:[{'title':'Test documentation','href':'https://example.com/test','body':'Test documentation and test reference for the SDK fixture.'}])
    monkeypatch.setattr(socket,'getaddrinfo',lambda *a,**k:[(socket.AF_INET,socket.SOCK_STREAM,6,'',('93.184.216.34',443))])
    response=Mock(status_code=200,url='https://example.com/test',headers={'Content-Type':'text/html'},text='<html><head><title>Test documentation</title></head><body><article><p>Test documentation provides a reference for the SDK fixture. This test reference explains a synthetic integration example with no personal information.</p></article></body></html>')
    response.content=response.text.encode()
    response.encoding='utf-8'
    response.iter_content.return_value=[response.content]
    response.raise_for_status.return_value=None
    monkeypatch.setattr(requests,'get',Mock(return_value=response))
    search=Mock(status_code=200,text='<div class="result"><a class="result__a" href="https://example.com/test">Test documentation</a><a class="result__url" href="https://example.com/test">example.com/test</a><div class="result__snippet">Test documentation provides a reference for the SDK fixture.</div></div>')
    search.raise_for_status.return_value=None
    monkeypatch.setattr(requests,'post',Mock(return_value=search))
    from core.ai_multitier_engine import get_ai_engine
    monkeypatch.setattr(get_ai_engine(),'generate_response',Mock(side_effect=[
        {'success':True,'text':json.dumps({'supported':True,'claims':[{'text':'Test documentation provides a reference for the SDK fixture.','source':1,'passage':1}]})},
        {'success':True,'text':json.dumps({'conflict':False,'checks':[{'id':0,'supported':True}]})}]))


def shortcut(monkeypatch):
    import subprocess
    import re
    def run(command,**kwargs):
        assert command[:5]==['powershell','-NoProfile','-ExecutionPolicy','Bypass','-Command']
        match=re.search(r"CreateShortcut\('([^']+)'\)",command[5])
        assert match
        path=Path(match[1]).resolve()
        assert path.is_relative_to(Path.cwd().resolve())
        path.write_text('Synthetic shortcut: OS boundary fixture',encoding='utf-8')
        return subprocess.CompletedProcess(command,0,'','')
    monkeypatch.setattr(subprocess,'run',run)


def installed_registry(monkeypatch):
    import winreg
    from contextlib import nullcontext
    root=r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths'
    entries={}
    for name in ['notepad','customdesktopapp']:
        path=Path('temp')/(name+'.exe')
        path.write_bytes(b'fixture executable; never executed')
        entries[name+'.exe']=str(path.resolve())
    def open_key(parent,key,*args):
        if key==root or key.startswith(root+'\\') and key.rsplit('\\',1)[-1] in entries:
            return nullcontext(key)
        raise FileNotFoundError(key)
    monkeypatch.setattr(winreg,'OpenKey',open_key)
    monkeypatch.setattr(winreg,'QueryInfoKey',lambda key:(len(entries),0,0))
    monkeypatch.setattr(winreg,'EnumKey',lambda key,index:list(entries)[index])
    monkeypatch.setattr(winreg,'QueryValueEx',lambda key,name:(entries[key.rsplit('\\',1)[-1]],winreg.REG_SZ))
    from actions.universal_app_resolver import default_app_resolver
    monkeypatch.setattr(default_app_resolver,'_resolution_cache',{})
    previous=default_app_resolver.catalog._catalog
    monkeypatch.setattr(default_app_resolver.catalog,'_catalog',dict(previous))
    default_app_resolver.catalog._discover_registry_app_paths(default_app_resolver.catalog._catalog)


def whatsapp(monkeypatch, node):
    from playwright.async_api import BrowserType
    import actions.whatsapp_desktop_dom as dom
    monkeypatch.setattr(dom,'desktop_connection_ready',lambda:True)
    async def connect(browser_type,*args,**kwargs):
        from actions.chrome_profile import get_chrome_executable
        browser=await browser_type.launch(executable_path=get_chrome_executable(),headless=True)
        context=await browser.new_context()
        controls='' if 'answer_decline_end_call_safety' in node else '''<button onclick="startCall()">Voice call</button><button onclick="startCall()">Video call</button><button id="answer" onclick="startCall()">Answer</button><button id="end" onclick="this.remove()">End call</button>'''
        fixture='''<div id="side"><input aria-label="Search or start a new chat" oninput="document.querySelector('#contact').textContent=this.value;document.querySelector('#contact').title=this.value"></div>
        <div id="pane-side"><span id="contact" title="Aman" onclick="document.querySelector('header').textContent=this.textContent">Aman</span></div>
        <div id="main"><header>Aman</header><div id="messages"></div><footer><div id="composer" role="textbox" contenteditable="true"></div></footer></div>'''+controls+'''
        <script>function startCall(){document.querySelector('#answer')?.remove();document.querySelector('#end')?.remove();let b=document.createElement('button');b.id='end';b.textContent='End call';b.onclick=()=>b.remove();document.body.append(b);}
        document.querySelector('#composer').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();let row=document.createElement('div');row.className='message-out';let text=document.createElement('span');text.className='selectable-text';text.textContent=e.target.textContent;row.append(text);let tick=document.createElement('span');tick.setAttribute('data-icon','msg-check');row.append(tick);document.querySelector('#messages').append(row);e.target.textContent='';}};</script>'''
        await context.route('**/*',lambda route:route.fulfill(status=200,content_type='text/html',body=fixture))
        page=await context.new_page()
        await page.goto('https://web.whatsapp.com/')
        return browser
    monkeypatch.setattr(BrowserType,'connect_over_cdp',connect)


def screen(monkeypatch):
    import io
    from PIL import Image
    import actions.screen_processor as screen
    import agent.awareness.permissions as perms
    import core.ai_policy as policy
    buffer=io.BytesIO()
    Image.new('RGB',(40,40),'white').save(buffer,format='JPEG')
    monkeypatch.setattr(screen,'_capture_target',lambda player=None:(buffer.getvalue(),'VS Code'))
    monkeypatch.setattr(screen,'_capture_text',lambda data:'VS Code Python code AttributeError visible')
    monkeypatch.setattr(policy,'is_cloud_ai_allowed',lambda:True)
    monkeypatch.setattr(policy,'assert_cloud_ai_allowed',lambda *a:None)
    orig_is_granted=perms.permission_manager.is_granted
    monkeypatch.setattr(perms.privacy_mode_manager,'is_privacy_mode_active',lambda:False)
    monkeypatch.setattr(perms.permission_manager,'is_granted',lambda perm:True if perm=='SCREEN_ACCESS' else orig_is_granted(perm))
    monkeypatch.setattr(screen,'_get_cached_genai_client',lambda:__import__('google.genai',fromlist=['Client']).Client(api_key='fixture-not-a-key'))


def contacts(monkeypatch, module):
    fixture_dir = Path('temp')
    if module == 'test_universal_social_automation.py':
        import actions.universal_messaging as messaging
        monkeypatch.setattr(messaging, 'MOCK_CONTACTS_CATALOG', [
            {'name':'Rahul Sharma','alias':'Rahul'}, {'name':'Rahul Mehta','alias':'Rahul'}])
        monkeypatch.setattr(messaging, '_RECIPIENT_CACHE', {})
    if module == 'test_windows_whatsapp_desktop.py':
        import actions.contact_directory as directory
        fixture_dir.mkdir(parents=True, exist_ok=True)
        path=fixture_dir/'closure_contacts.json'
        path.write_text(json.dumps({'contacts':[
            {'id':'fixture:1','name':'Rahul','phones':['+19995550101']},
            {'id':'fixture:2','name':'Rahul','phones':['+19995550102']}]}),encoding='utf-8')
        monkeypatch.setattr(directory,'DIRECTORY',path)
    if module == 'test_universal_control.py':
        from core.important_contact_watcher import default_important_watcher
        from core import important_contact_watcher as watcher
        fixture_dir.mkdir(parents=True, exist_ok=True)
        path = fixture_dir / "fixture_important_contacts.json"
        path.write_text(json.dumps({"important_contacts": ["Mom","Papa","Mumma"]}), encoding="utf-8")
        monkeypatch.setattr(watcher, "CONFIG_PATH", path)
        monkeypatch.setattr(default_important_watcher, "__dict__", vars(watcher.ImportantContactWatcher()))
        monkeypatch.setattr(default_important_watcher,'seen_messages',set())


def discord(monkeypatch):
    """Keep actual controls, selectors, send verification and synchronous wrappers."""
    from actions.browser_automation import browser_automation_engine as engine
    import actions.browser_automation as automation
    fixture='''<h1>General</h1><div id="message-content-fixture">Fixture hello</div>
    <a href="/channels/@me/1" onclick="event.preventDefault();document.querySelector('h1').textContent='Rahul';history.pushState({},'',this.href)">Rahul</a>
    <a href="#voice" onclick="event.preventDefault();let b=document.createElement('button');b.textContent='Disconnect';b.onclick=()=>b.remove();document.body.append(b)">General, voice channel</a>
    <button id="mute">Mute</button><button id="deafen">Deafen</button>
    <div id="composer" role="textbox" contenteditable="true"></div>
    <script>
    for(const [id,on,off] of [['mute','Mute','Unmute'],['deafen','Deafen','Undeafen']])document.getElementById(id).onclick=e=>{e.target.textContent=e.target.textContent===on?off:on;};
    document.getElementById('composer').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();let d=document.createElement('div');d.id='message-content-'+Date.now();d.textContent=e.target.textContent;document.body.append(d);e.target.textContent='';}};
    </script>'''
    state={}
    async def page_for(*args,**kwargs):
        if not state:
            from playwright.async_api import async_playwright
            from actions.chrome_profile import get_chrome_executable
            manager=await async_playwright().start()
            browser=await manager.chromium.launch(executable_path=get_chrome_executable(),headless=True)
            context=await browser.new_context()
            await context.route('**/*',lambda route:route.fulfill(status=200,content_type='text/html',body=fixture))
            page=await context.new_page()
            await page.goto('https://discord.com/channels/@me/2')
            state.update(manager=manager,browser=browser,page=page)
        return state['page']
    monkeypatch.setattr(automation,'ensure_cdp_chrome',lambda *a,**k:{'success':True,'fixture':True})
    monkeypatch.setattr(engine,'get_or_open_page',page_for)
    async def close():
        if state:
            await state['browser'].close()
            await state['manager'].stop()
    return lambda: (engine.run(close(), timeout=15) if state else None)
