"""Bounded read-only inventory. Only plain, old installers directly in Downloads can be selected."""
import hashlib
import os
import re
import shutil
import stat
import tempfile
import time
from collections import Counter
from pathlib import Path

from core.operator_actions import allowed


def sizes(n):
    return f'{n/1024**3:.2f} GiB' if n >= 1024**3 else f'{n/1024**2:.2f} MiB'


def capacity():
    import psutil
    drives = {}
    for part in psutil.disk_partitions():
        if 'cdrom' in part.opts or 'remote' in part.opts:
            continue
        try:
            drives[part.mountpoint] = shutil.disk_usage(part.mountpoint)._asdict()
        except OSError:
            continue
    return drives


def applications():
    import winreg as reg
    result = []
    for root in (reg.HKEY_CURRENT_USER, reg.HKEY_LOCAL_MACHINE):
        for view in (reg.KEY_WOW64_32KEY, reg.KEY_WOW64_64KEY):
            try:
                with reg.OpenKey(root, r'Software\Microsoft\Windows\CurrentVersion\Uninstall',0,reg.KEY_READ|view) as key:
                    for i in range(min(reg.QueryInfoKey(key)[0], 2000)):
                        try:
                            with reg.OpenKey(key, reg.EnumKey(key,i)) as sub:
                                def field(name, default=''):
                                    try:
                                        return reg.QueryValueEx(sub,name)[0]
                                    except OSError:
                                        return default
                                if field('DisplayName') and not field('SystemComponent'):
                                    result.append((int(field('EstimatedSize',0))*1024,str(field('DisplayName')),str(field('InstallLocation'))))
                        except (OSError,ValueError,TypeError):
                            continue
            except OSError:
                continue
    return sorted(set(result),reverse=True)


def roots():
    home = Path.home()
    local = Path(os.environ['LOCALAPPDATA'])
    result = {n: home/n for n in ('Downloads','Desktop','Documents','Pictures','Videos')}
    result.update({'Temp':Path(tempfile.gettempdir()),'Ollama':Path(os.getenv('OLLAMA_MODELS') or home/'.ollama/models'),
                   'AI cache':home/'.cache/huggingface','Chrome cache':local/'Google/Chrome/User Data/Default/Cache',
                   'Windows temp': Path(os.environ['SystemRoot'])/'Temp'})
    if os.getenv('OneDrive'):
        for n in ('Desktop','Documents','Pictures'):
            result['Synced '+n] = Path(os.environ['OneDrive'])/n
    return result


def unsafe(meta):
    return getattr(meta,'st_file_attributes',0) & (0x400|0x1000|0x40000|0x400000) or stat.S_ISLNK(meta.st_mode)


def plain(path):
    return all(not unsafe(p.lstat()) for p in (path,*path.parents))


def installer(path, meta):
    return (path.parent == Path.home()/'Downloads' and path.suffix.lower() in ('.msi','.exe')
            and re.search(r'(setup|installer|install[-_.])', path.stem, re.I)
            and not re.search('jarvis|backup|recovery|assignment|course|project|exam|college',path.name,re.I)
            and meta.st_nlink==1 and time.time()-meta.st_mtime>30*86400)


def signature(meta):
    return meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns, meta.st_ctime_ns


def inventory(paths=None, limit=18000, seconds=5, stop=lambda:False):
    if not allowed('filesystem_info') or not allowed('disk_info'):
        raise PermissionError('Operator access')
    start = time.monotonic()
    folders, totals, files, seen, duplicate = Counter(), Counter(), [], set(), {}
    count = skipped = hashed = 0
    paths = roots() if paths is None else paths
    partial = []
    for label, root in paths.items():
        top = count
        try:
            if not plain(root) or not root.is_dir():
                skipped += 1
                continue
        except OSError:
            skipped += 1
            continue
        queue = [root]
        totals[label] = 0
        while queue:
            folder = queue.pop()
            try:
                if not plain(folder):
                    skipped += 1
                    continue
                with os.scandir(folder) as entries:
                    for entry in entries:
                        if count >= limit or count-top>=4500 or time.monotonic()-start>seconds or stop():
                            partial.append(label)
                            queue.clear()
                            break
                        count += 1
                        p = Path(entry.path)
                        try:
                            meta = entry.stat(follow_symlinks=False)
                            if unsafe(meta) or p.name.lower() in ('.git','.ssh','.aws','credentials','tokens','jarvis-backups'):
                                skipped += 1
                                continue
                            if stat.S_ISDIR(meta.st_mode):
                                queue.append(p)
                                continue
                            if not stat.S_ISREG(meta.st_mode) or p in seen:
                                continue
                            seen.add(p)
                            n = meta.st_size
                            totals[label] += n
                            folders[folder] += n
                            if label not in ('Downloads','Videos','Desktop','Documents','Pictures','Synced Desktop','Synced Documents','Synced Pictures'):
                                continue
                            # Windows DirEntry reports zero file IDs/link counts. Re-stat without following links.
                            if label=='Downloads':
                                meta = p.lstat()
                                if unsafe(meta) or not stat.S_ISREG(meta.st_mode) or meta.st_size!=n:
                                    skipped += 1
                                    continue
                            risk = 'PROTECTED'
                            eligible = label=='Downloads' and bool(installer(p,meta))
                            if eligible:
                                risk = 'SAFE_TO_REVIEW'
                            elif p.suffix.lower() in ('.mp4','.mov','.zip','.7z','.mkv','.msi','.exe'):
                                risk = 'NEEDS_USER_DECISION'
                            item = dict(path=str(p), size=n, signature=signature(meta), risk=risk,
                                        old=time.time()-meta.st_mtime>90*86400, duplicate=False)
                            files.append(item)
                            if label=='Downloads' and 0<n<=64*1024**2:
                                duplicate.setdefault(n,[]).append(item)
                        except OSError:
                            skipped += 1
            except OSError:
                skipped += 1
    matches = {}
    for n, group in sorted(duplicate.items(),reverse=True):
        if len(group)<2:
            continue
        for item in group:
            if hashed+n>128*1024**2 or time.monotonic()-start>seconds or stop():
                partial.append('hashes')
                break
            try:
                path = Path(item['path'])
                if not plain(path) or signature(path.stat())!=item['signature']:
                    continue
                with path.open('rb') as handle:
                    key = hashlib.sha256(handle.read(n)).hexdigest()
                hashed += n
                if key in matches:
                    matches[key]['duplicate'] = item['duplicate'] = True
                matches[key] = item
            except OSError:
                skipped += 1
    files.sort(key=lambda x:x['size'], reverse=True)
    return dict(count=count, skipped=skipped, partial=sorted(set(partial)), totals=dict(totals),
                folders=folders.most_common(12), files=files, hashed=hashed, elapsed=time.monotonic()-start)


def review():
    result = inventory()
    result.update(drives=capacity(), apps=applications(), recycle=None)
    try:
        import ctypes
        class Bin(ctypes.Structure):
            _fields_ = [('size',ctypes.c_uint32), ('bytes',ctypes.c_int64), ('items',ctypes.c_int64)]
        info = Bin()
        info.size = ctypes.sizeof(info)
        if not ctypes.windll.shell32.SHQueryRecycleBinW(None,ctypes.byref(info)):
            result['recycle'] = info.bytes
    except (AttributeError,OSError):
        pass
    return result


def summary(result):
    lines = [f"{d} {sizes(v['free'])} free / {sizes(v['total'])} • {sizes(v['used'])} used" for d,v in result['drives'].items()]
    lines.extend(f'{k} {sizes(v)}' for k,v in result['totals'].items())
    files = result['files']
    lines.append(f"Review only {sizes(sum(x['size'] for x in files if x['risk']=='SAFE_TO_REVIEW'))} • "
                 f"{sum(x['duplicate'] for x in files)} duplicate files • {result['count']} entries • "
                 f"{result['skipped']} skipped • bounded sample, partial {', '.join(result['partial']) or 'none'}")
    return '\n'.join(lines)


def recycle(item, confirm):
    import win32file
    from actions.file_controller import delete_file
    path = Path(item['path'])
    def verify():
        if not allowed('file_controller') or not plain(path):
            return False
        meta = path.lstat()
        if not stat.S_ISREG(meta.st_mode) or not installer(path,meta) or signature(meta)!=item['signature']:
            return False
        handle = win32file.CreateFile(str(path),win32file.GENERIC_READ,0,None,win32file.OPEN_EXISTING,0,None)
        handle.Close()
        return True
    try:
        if not verify() or confirm(f"Move exactly this installer to Recycle Bin?\n{path}\n{item['size']} bytes") is not True:
            return 'No change.'
        if not verify():
            return 'Blocked. Rescan required.'
        before = shutil.disk_usage(path.parent).free
        receipt = delete_file(str(path))
        after = shutil.disk_usage(path.parent).free
        if path.exists() or not receipt.startswith('Moved to Recycle Bin:'):
            return 'Move unverified. Check original and Recycle Bin.'
        return f'{receipt}\nObserved free-space change {after-before:+} bytes (includes other disk activity).'
    except Exception as exc:
        return 'Locked, inaccessible or unverified: '+type(exc).__name__
