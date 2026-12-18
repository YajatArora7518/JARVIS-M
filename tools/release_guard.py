"""Private beta release safety. All paths are local, no profile content in stdout."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
from contextlib import contextmanager
LOCK_NAME = r"Local\JarvisPrivateDeploy0121"
from zipfile import ZipFile


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@contextmanager
def writer():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p
    create.restype = ctypes.c_void_p
    handle = create(None, False, LOCK_NAME)
    err = ctypes.get_last_error()
    if not handle:
        raise ctypes.WinError(err)
    try:
        if err == 183:
            raise RuntimeError("Another deployment is active or JARVIS tests/build are running")
        yield
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


def inventory(root):
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(root)
    rows = {}
    for f in root.rglob("*"):
        if f.is_symlink() or f.is_junction():
            raise ValueError("Unexpected linked path")
        if f.is_file():
            rows[f.relative_to(root).as_posix()] = digest(f)
    return rows


def evidence(path, data):
    with Path(path).open("x", encoding="utf8") as out:
        json.dump(data, out, sort_keys=True, indent=2)


def backup(root, dest):
    root, dest = Path(root), Path(dest)
    rows = inventory(root)
    with ZipFile(dest, "x") as z:
        for key in rows:
            z.write(root / key, key)
    with ZipFile(dest) as z:
        for key, expected in rows.items():
            with z.open(key) as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                    raise ValueError("Backup drift")
    if inventory(root) != rows:
        raise ValueError("Files changed during backup")
    evidence(dest.with_suffix(".manifest.json"), dict(sha256=digest(dest), files=rows))
    return rows


def replace(path, data, expected):
    path = Path(path)
    staged = path.with_name(path.name+".jarvis-next")
    with staged.open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    try:
        if digest(path) != expected or digest(staged) != hashlib.sha256(data).hexdigest():
            raise RuntimeError("Installation or staged file changed")
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def ensure_closed(app, expected):
    import psutil
    exe = Path(app)/"JarvisPrivate.exe"
    if digest(exe) != expected:
        raise RuntimeError("Installed version changed")
    if any((p.info["name"] or "").lower() == "jarvisprivate.exe"
           for p in psutil.process_iter(["name"])):
        raise RuntimeError("Close JARVIS normally first")


def local_voice(profile, saved):
    settings = Path(profile)/"default/settings"
    changes = {"ai_routing.json":dict(cloud_policy="local_only"),
               "profile.json":dict(ai_provider="local_ai", charon_reply_only=True, microphone_enabled=False)}
    edits = []
    for filename, updates in changes.items():
        path = settings/filename
        old = path.read_bytes()
        key = "default/settings/"+filename
        if hashlib.sha256(old).hexdigest() != saved[key]:
            raise RuntimeError("Profile changed since backup")
        data = json.loads(old)
        if filename == "profile.json" and (not data.get("setup_completed") or data.get("basic_mode")):
            raise ValueError("Unexpected profile")
        data.update(updates)
        edits.append((path,old,json.dumps(data,indent=2,ensure_ascii=False).encode(),saved[key]))
    completed = []
    try:
        for path, old, new, expected in edits:
            replace(path,new,expected)
            completed.append((path,old,hashlib.sha256(new).hexdigest()))
    except Exception:
        for path, old, expected in reversed(completed):
            replace(path,old,expected)
        raise


def package_check(source, exe, modules):
    from PyInstaller.archive.readers import CArchiveReader
    import marshal
    reader = CArchiveReader(str(exe))
    pyz = reader.open_embedded_archive("PYZ.pyz")
    result = {}
    for name in modules:
        code = marshal.loads(reader.extract("main")) if name=="main" else pyz.extract(name)
        f = Path(source)/(name.replace(".","/")+".py")
        if compile(f.read_bytes(),code.co_filename,"exec",optimize=0) != code:
            raise RuntimeError("Source mismatch: "+name)
        result[name] = dict(source=digest(f), packaged=hashlib.sha256(marshal.dumps(code)).hexdigest())
    with ZipFile(Path(exe).parent/"base_library.zip") as z:
        if z.testzip():
            raise ValueError("Invalid base library CRC")
    return result


def input_files(root):
    """Prune build trees before traversing them, including on OneDrive."""
    excluded = {".git", "backups", "__pycache__", ".venv", "venv", "graphify-out", ".agents", ".pytest_cache"}
    for directory, names, files in os.walk(root):
        folder = Path(directory)
        names[:] = [n for n in names if n.casefold() not in excluded
                    and not (folder == root and n.casefold() in {"dist", "build", "output"})
                    and not (folder/n).is_symlink() and not (folder/n).is_junction()]
        for name in files:
            path = folder / name
            if not path.is_symlink():
                yield path


def snapshot(root, out):
    """Copy only build/test inputs. Keep the manifest outside the tested tree."""
    root, out = Path(root).resolve(), Path(out).resolve()
    out.mkdir(exist_ok=False)
    files = {}
    for f in input_files(root):
        rel = f.relative_to(root)
        if not (f.suffix == ".py" or rel.parts[0]=="assets" and f.suffix.lower() in
                {".html",".js",".css",".png",".jpg",".glb",".ico",".svg"} or
                rel.as_posix() in {"core/prompt.txt","scripts/windows_ocr.ps1","JarvisPrivate.spec",
                                  "JarvisPrivate.iss","config/runtime.json","config/search_preferences.json"}):
            continue
        if not f.is_file() or not f.resolve().is_relative_to(root):
            continue
        dest = out/rel
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(f,dest)
        files[rel.as_posix()] = digest(dest)
        dest.chmod(0o444)
    if any(digest(root/key)!=value for key,value in files.items()):
        raise RuntimeError("Source changed during snapshot")
    evidence(out.with_suffix(".manifest.json"),files)
    return len(files)

