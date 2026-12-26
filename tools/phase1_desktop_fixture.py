"""Stateful synthetic OS process/window boundary for application integration tests."""
from pathlib import Path
from types import SimpleNamespace
import os
import subprocess
import ctypes


def install(monkeypatch):
    import psutil
    import win32gui
    import win32process
    import win32com.client
    processes={}
    state={'foreground':0,'next_pid':810000}
    names={'notepad':'Notepad','calc':'Calculator','calculator':'Calculator','calculatorapp':'Calculator',
           'explorer':'File Explorer','chrome':'Google Chrome','discord':'Discord','whatsapp':'WhatsApp','systemsettings':'Settings','customdesktopapp':'Customdesktopapp'}
    class Process:
        def __init__(self,name,pid):
            self.pid=pid
            self.info={'pid':pid,'name':name+'.exe','cpu_percent':0.0,'memory_percent':0.1}
            self.title=names.get(name,name)
        def name(self): return self.info['name']
        def is_running(self): return self.pid in processes
        def kill(self): processes.pop(self.pid,None)
        terminate=kill
        def wait(self,timeout=None): return 0
        def cpu_percent(self,*a,**k): return 0.0
        def memory_info(self): return SimpleNamespace(rss=1024*1024)
        def memory_percent(self): return .1
    def launch(target):
        value=str(target).lower()
        name=Path(value).stem
        if value.startswith('ms-settings:'): name='systemsettings'
        elif 'calculator' in value: name='calc'
        elif value.startswith('whatsapp:'): name='whatsapp'
        elif 'shell:appsfolder' in value and 'explorer' in value: name='explorer'
        elif os.path.isdir(str(target)): name='explorer'
        if name not in names:
            raise OSError('Synthetic executable is unavailable: '+name)
        state['next_pid']+=1
        process=Process(name,state['next_pid'])
        processes[process.pid]=process
        state['foreground']=process.pid
        return process
    original_popen=subprocess.Popen
    def popen(command,*args,**kwargs):
        if not isinstance(command,(list,tuple)):
            raise OSError('Synthetic desktop accepts explicit application argument lists only')
        executable=str(command[0]).replace('\\','/').lower()
        if '/playwright/driver/node.exe' in executable:
            return original_popen(command,*args,**kwargs)
        target=command[-1] if Path(executable).name=='cmd.exe' and len(command)>3 and command[2]=='start' else command[0]
        if Path(executable).name=='explorer.exe' and len(command)>1 and 'Microsoft.WindowsCalculator_' in str(command[1]):
            target='calc.exe'
        return launch(target)
    original_process=psutil.Process
    def find_process(pid=None):
        if pid in processes:return processes[pid]
        if pid is None or pid==os.getpid():return original_process(pid)
        raise psutil.NoSuchProcess(pid)
    monkeypatch.setattr(subprocess,'Popen',popen)
    monkeypatch.setattr(os,'startfile',lambda target,*a,**k:launch(target))
    monkeypatch.setattr(psutil,'process_iter',lambda *a,**k:iter(list(processes.values())))
    monkeypatch.setattr(psutil,'Process',find_process)
    monkeypatch.setattr(win32gui,'EnumWindows',lambda cb,arg:[cb(pid,arg) for pid in list(processes)])
    monkeypatch.setattr(win32gui,'GetWindowText',lambda hwnd:processes[hwnd].title if hwnd in processes else '')
    monkeypatch.setattr(win32gui,'IsWindowVisible',lambda hwnd:hwnd in processes)
    monkeypatch.setattr(win32gui,'IsWindow',lambda hwnd:hwnd in processes)
    monkeypatch.setattr(win32gui,'IsIconic',lambda hwnd:False)
    monkeypatch.setattr(win32gui,'GetForegroundWindow',lambda:state['foreground'])
    monkeypatch.setattr(win32gui,'SetForegroundWindow',lambda hwnd:state.update(foreground=hwnd))
    monkeypatch.setattr(win32gui,'ShowWindow',lambda hwnd,mode:None)
    monkeypatch.setattr(win32process,'GetWindowThreadProcessId',lambda hwnd:(1,hwnd))
    monkeypatch.setattr(win32com.client,'Dispatch',lambda name:SimpleNamespace(AppActivate=lambda pid:state.update(foreground=pid) or True))
    user32=ctypes.windll.user32
    # A foreground switch queries the caller thread as well as the window
    # thread. Keep this local to the controller, never patch Python's DLL.
    from actions import windows_window_controller
    monkeypatch.setattr(windows_window_controller, '_k32',
                        lambda: SimpleNamespace(GetCurrentThreadId=lambda: 2))
    monkeypatch.setattr(user32,'GetForegroundWindow',lambda:state['foreground'])
    monkeypatch.setattr(user32,'IsWindow',lambda hwnd:hwnd in processes)
    monkeypatch.setattr(user32,'SetForegroundWindow',lambda hwnd:state.update(foreground=hwnd) or True)
    monkeypatch.setattr(user32,'ShowWindow',lambda *a:True)
    monkeypatch.setattr(user32,'IsIconic',lambda hwnd:False)
    monkeypatch.setattr(user32,'GetWindow',lambda hwnd,cmd:0)
    monkeypatch.setattr(user32,'GetWindowLongW',lambda hwnd,idx:0)
    monkeypatch.setattr(user32,'BringWindowToTop',lambda hwnd:True)
    monkeypatch.setattr(user32,'AttachThreadInput',lambda *a:True)
    if hasattr(user32,'SwitchToThisWindow'):
        monkeypatch.setattr(user32,'SwitchToThisWindow',lambda *a:None)
    monkeypatch.setattr(user32,'EnumWindows',lambda cb,arg:[cb(pid,arg) for pid in list(processes)])
    monkeypatch.setattr(user32,'IsWindowVisible',lambda hwnd:hwnd in processes)
    monkeypatch.setattr(user32,'GetWindowTextLengthW',lambda hwnd:len(processes[hwnd].title) if hwnd in processes else 0)
    def window_text(hwnd,buffer,length):
        buffer.value=processes[hwnd].title[:length-1] if hwnd in processes else ''
        return len(buffer.value)
    monkeypatch.setattr(user32,'GetWindowTextW',window_text)
    def window_thread_pid(hwnd, lp_pid=None):
        val = int(hwnd) if hwnd in processes else 0
        if lp_pid is not None:
            ctypes.cast(lp_pid, ctypes.POINTER(ctypes.c_ulong))[0] = val
        return 1
    monkeypatch.setattr(user32,'GetWindowThreadProcessId',window_thread_pid)
    def window_class(hwnd, buffer, length):
        cls_name = 'CabinetWClass' if (hwnd in processes and processes[hwnd].info['name'] == 'explorer.exe') else 'SyntheticWindow'
        buffer.value = cls_name[:length - 1]
        return len(buffer.value)
    monkeypatch.setattr(user32,'GetClassNameW',window_class)
    def window_rect(hwnd, lp_rect):
        if hwnd in processes and lp_rect is not None:
            import ctypes.wintypes as _wt
            r = ctypes.cast(lp_rect, ctypes.POINTER(_wt.RECT))[0]
            r.left, r.top, r.right, r.bottom = 0, 0, 1280, 720
            return 1
        return 0
    monkeypatch.setattr(user32,'GetWindowRect',window_rect)
    # The synthetic desktop starts with its own Explorer shell process/window.
    launch('explorer.exe')
    state['launch']=launch
    return state,processes
