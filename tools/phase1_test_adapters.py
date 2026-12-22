"""Test-only external devices. Never import this module from production."""
import sys
import types
from unittest.mock import MagicMock


def unavailable(*args, **kwargs):
    raise RuntimeError('PHASE1_ADAPTER_UNCONFIGURED: configure a deterministic external fixture')


def install(owned_ports=None):
    import ctypes
    import numpy as np
    import comtypes
    import comtypes.client
    from pycaw.pycaw import AudioUtilities
    comtypes.CoCreateInstance=unavailable
    comtypes.client.CreateObject=unavailable
    comtypes.client.GetActiveObject=unavailable
    for name in ['GetSpeakers','GetMicrophone','GetAllSessions','GetAllDevices']:
        setattr(AudioUtilities,name,staticmethod(unavailable))
    class NativeDLL:
        def __getattr__(self, name):
            function = MagicMock(name=name, side_effect=unavailable)
            setattr(self, name, function)
            return function
    ctypes.windll = types.SimpleNamespace(user32=NativeDLL(), kernel32=NativeDLL(), shell32=NativeDLL(), shcore=NativeDLL(), dwmapi=NativeDLL())
    # Named handles stay inside the simulated OS, including duplicate acquisitions.
    handles = {}
    last_error = [0]
    def acquire(_, owned, name):
        last_error[0] = 183 if name in handles.values() else 0
        handle = max(handles, default=0) + 1
        handles[handle] = name
        return handle
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW = acquire
    kernel.OpenMutexW = lambda rights, inherit, name: acquire(None, False, name) if name in handles.values() else 0
    kernel.GetLastError = lambda: last_error[0]
    kernel.CloseHandle = lambda handle: handles.pop(handle, None) is not None
    ctypes.WinDLL = lambda *a, **k: NativeDLL()
    ctypes.oledll = types.SimpleNamespace(ole32=NativeDLL(), oleaut32=NativeDLL())
    ctypes.OleDLL = lambda *a, **k: NativeDLL()
    modules = {}
    def module(name, attrs=None, default=unavailable):
        obj=types.ModuleType(name)
        obj.__path__=[]
        obj.__getattr__=lambda attr: default if not attr.startswith('__') else (_ for _ in ()).throw(AttributeError(attr))
        obj.__dict__.update(attrs or {})
        sys.modules[name]=obj
        modules[name]=obj
        return obj
    class Camera:
        def __init__(self,*a,**kw): self.opened=True
        def isOpened(self): return self.opened
        def read(self): return (True,np.zeros((32,32,3),dtype=np.uint8)) if self.opened else (False,None)
        def release(self): self.opened=False
        def set(self,*a): return self.opened
        def get(self,*a): return 32
    # Real image transformations are retained; only hardware capture is replaced.
    import cv2
    from pathlib import Path
    import tempfile
    native_capture = cv2.VideoCapture
    def capture(source=0, *args, **kwargs):
        if isinstance(source, str):
            path = Path(source).resolve()
            if path.is_relative_to(Path(tempfile.gettempdir()).resolve()) and path.suffix.lower() == ".mp4" and path.is_file():
                return native_capture(str(path), *args, **kwargs)
        return Camera(source, *args, **kwargs)
    cv2.VideoCapture=capture
    cv2.imshow=unavailable
    module('sounddevice', {'query_devices':lambda *a,**k: [{'name':'Synthetic input/output','max_input_channels':1,'max_output_channels':1,'default_samplerate':16000}], 'default':types.SimpleNamespace(device=(0,0))})
    module('pyaudio', {'paInt16':8})
    module('pyautogui', {'size':lambda:(1920,1080),'position':lambda:(0,0),'FAILSAFE':True,'PAUSE':0})
    module('pygetwindow', {'getAllWindows':lambda:[], 'getWindowsWithTitle':lambda title:[], 'getActiveWindow':lambda:None})
    clipboard={'text':''}
    module('pyperclip', {'copy':lambda value:clipboard.update(text=value),'paste':lambda:clipboard['text']})
    module('mss')
    module('pywinauto')
    modules['mss'].tools = module('mss.tools')
    for name in ['win32gui','win32api','win32process','win32event','win32security','win32file']:
        module(name)
    module('win32con', default=0)
    modules['win32gui'].__dict__.update(GetForegroundWindow=lambda:0, GetWindowText=lambda handle:'',
        EnumWindows=lambda callback,arg:None, IsWindowVisible=lambda handle:False, IsWindow=lambda handle:False,
        IsIconic=lambda handle:False, GetClassName=lambda handle:'')
    ctypes.windll.user32.SetThreadDpiAwarenessContext = MagicMock(return_value=0)
    ctypes.windll.user32.SetProcessDPIAware = MagicMock(return_value=0)
    ctypes.windll.shell32.IsUserAnAdmin = MagicMock(return_value=0)
    module('win32com')
    client=module('win32com.client')
    modules['win32com'].client=client
    module('pythoncom', {'CoInitialize':lambda:None,'CoUninitialize':lambda:None})
    module('winsound')
    import psutil
    psutil.process_iter=lambda *a,**k:iter(())
    for method in ['kill','terminate','suspend','resume','send_signal']:
        setattr(psutil.Process,method,unavailable)
    # Native registry access is an external boundary too.
    import winreg
    winreg.OpenKey=unavailable
    winreg.CreateKey=unavailable
    winreg.SetValueEx=unavailable
    winreg.DeleteKey=unavailable
    winreg.DeleteValue=unavailable
    import urllib.request
    urllib.request.getproxies=lambda:{}
    from playwright.async_api import BrowserType
    async def no_existing_session(*args, **kwargs):
        raise RuntimeError('PHASE1_ADAPTER_UNCONFIGURED: existing CDP sessions are forbidden')
    BrowserType.connect_over_cdp=no_existing_session
    BrowserType.launch_persistent_context=no_existing_session
    import os
    from urllib.parse import urlsplit
    from playwright.async_api import Browser, BrowserContext
    from playwright.sync_api import BrowserType as SyncBrowserType
    original_launch=BrowserType.launch
    original_sync_launch=SyncBrowserType.launch
    def launch_options(kwargs):
        if os.environ.get('PHASE1_CHROMIUM'):
            kwargs['executable_path']=os.environ['PHASE1_CHROMIUM']
            kwargs.pop('channel',None)
        kwargs['headless']=True
        kwargs['args']=[a for a in kwargs.get('args',[]) if not a.startswith('--user-data-dir')]
        return kwargs
    async def launch(self,**kwargs):
        return await original_launch(self,**launch_options(kwargs))
    def sync_launch(self,**kwargs):
        return original_sync_launch(self,**launch_options(kwargs))
    BrowserType.launch=launch
    SyncBrowserType.launch=sync_launch
    SyncBrowserType.connect_over_cdp=unavailable
    SyncBrowserType.launch_persistent_context=unavailable
    original_page=Browser.new_page
    original_context=Browser.new_context
    async def route_request(route):
        url=urlsplit(route.request.url)
        if url.hostname=='127.0.0.1' and url.port in (owned_ports or set()):
            await route.continue_()
        else:
            await route.abort()
    async def new_page(self,**kwargs):
        page=await original_page(self,**kwargs)
        await page.route('**/*',route_request)
        return page
    async def new_context(self,**kwargs):
        context=await original_context(self,**kwargs)
        await context.route('**/*',route_request)
        return context
    Browser.new_page=new_page
    Browser.new_context=new_context
