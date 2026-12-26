# actions/file_controller.py
# File management — create, delete, move, rename, list, find, organize

import shutil
import os
from pathlib import Path
from datetime import datetime
import send2trash

def _get_desktop() -> Path:
    """Returns active desktop path (honoring OneDrive folder redirection on Windows)."""
    if os.environ.get("OneDrive"):
        od_desktop = Path(os.environ["OneDrive"]) / "Desktop"
        if od_desktop.is_dir() and not (Path.home() / "Desktop").exists():
            return od_desktop
    return Path.home() / "Desktop"


def _get_downloads() -> Path:
    return Path.home() / "Downloads"


def _allowed_roots() -> tuple[Path, ...]:
    configured = os.environ.get("JARVIS_ALLOWED_PATHS", "")
    if configured.strip():
        candidates = [Path(item.strip()).expanduser() for item in configured.split(os.pathsep) if item.strip()]
    else:
        home = Path.home()
        candidates = [
            home / folder
            for folder in ("Desktop", "Downloads", "Documents", "Pictures", "Music", "Videos")
        ]
        if os.environ.get("OneDrive"):
            for folder in ("Desktop", "Documents", "Pictures"):
                redirected = Path(os.environ["OneDrive"]) / folder
                if redirected.is_dir():
                    candidates.append(redirected)
        candidates.append(Path(__file__).resolve().parent.parent)

    return tuple(path.resolve(strict=False) for path in candidates)


def _guard_path(path: str | Path) -> Path:
    target = Path(path).expanduser().resolve(strict=False)
    for root in _allowed_roots():
        try:
            target.relative_to(root)
            return target
        except ValueError:
            continue
    raise PermissionError(
        f"Path is outside JARVIS allowed folders: {target}. "
        "Configure JARVIS_ALLOWED_PATHS to add an explicit trusted folder."
    )


def _resolve_path(raw: str) -> Path:
    """
    Resolves a path from user input.
    Supports shortcuts: 'desktop', 'downloads', 'documents', 'home'
    """
    od = Path(os.environ["OneDrive"]) if os.environ.get("OneDrive") else None
    docs_dir = (od / "Documents") if (od and (od / "Documents").is_dir() and not (Path.home() / "Documents").exists()) else Path.home() / "Documents"
    shortcuts = {
        "desktop":   _get_desktop(),
        "downloads": Path.home() / "Downloads",
        "documents": docs_dir,
        "pictures":  Path.home() / "Pictures",
        "music":     Path.home() / "Music",
        "videos":    Path.home() / "Videos",
        "home":      Path.home(),
    }
    lower = raw.strip().lower()
    if lower in shortcuts:
        return shortcuts[lower]
    return Path(raw).expanduser()


def _format_size(bytes_size: int) -> str:
    """Converts bytes to human readable format."""
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if bytes_size < 1024:
            return f"{bytes_size:.1f} {unit}"
        bytes_size /= 1024
    return f"{bytes_size:.1f} TB"


def list_files(path: str = "desktop", show_hidden: bool = False) -> str:
    """Lists files and folders in a directory."""
    try:
        target = _guard_path(_resolve_path(path))
        if not target.exists():
            return f"Path not found: {target}"
        if not target.is_dir():
            return f"Not a directory: {target}"

        items = []
        for item in sorted(target.iterdir()):
            if not show_hidden and item.name.startswith("."):
                continue
            if item.is_dir():
                items.append(f"📁 {item.name}/")
            else:
                size = _format_size(item.stat().st_size)
                items.append(f"📄 {item.name} ({size})")

        if not items:
            return f"Directory is empty: {target}"

        return f"Contents of {target.name}/ ({len(items)} items):\n" + "\n".join(items)

    except PermissionError:
        return f"Permission denied: {path}"
    except Exception as e:
        return f"Error listing files: {e}"


def create_file(path: str, content: str = "") -> str:
    """Creates a new file with optional content and verifies read-back."""
    try:
        target = _guard_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8") as stream:
            stream.write(content)
        observed = target.read_text(encoding="utf-8", errors="replace")
        if observed != content:
            return f"Could not create file: read-back content mismatch at {target.name}"
        return f"File created: {target.name}"
    except Exception as e:
        return f"Could not create file: {e}"


def create_folder(path: str) -> str:
    """Creates a new folder (and parent folders if needed) and verifies presence."""
    try:
        target = _guard_path(path)
        target.mkdir(parents=True, exist_ok=True)
        if not target.is_dir():
            return f"Could not create folder: {target} not verified on disk"
        return f"Folder created: {target}"
    except Exception as e:
        return f"Could not create folder: {e}"


def delete_file(path: str, confirm: bool = True) -> str:
    """Recycle only. Never permanently delete if the shell provider fails."""
    try:
        target = _guard_path(path)
        if not target.exists():
            return f"Not found: {path}"
        if target in _allowed_roots() or Path(path).is_symlink() or Path(path).is_junction():
            return "Refused to recycle a managed root or link."
        send2trash.send2trash(str(target))
        if target.exists():
            return f"Could not delete: {target} still exists on disk"
        return f"Moved to Recycle Bin: {target}"

    except PermissionError:
        return f"Permission denied: {path}"
    except Exception as e:
        return f"Could not delete: {e}"


def move_file(source: str, destination: str) -> str:
    """Moves a file or folder to a new location."""
    try:
        src  = _guard_path(source)
        dst  = _guard_path(_resolve_path(destination))

        if not src.exists():
            return f"Source not found: {source}"

        if dst.is_dir():
            dst = _guard_path(dst / src.name)

        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() or src in _allowed_roots():
            return "Refused managed root or existing destination."
        shutil.move(str(src), str(dst))
        if not dst.exists() or src.exists():
            return f"Could not move: post-move state unverified for {src.name}"
        return f"Moved: {src.name} → {dst.parent.name}/"

    except Exception as e:
        return f"Could not move: {e}"


def copy_file(source: str, destination: str) -> str:
    """Copies a file or folder."""
    try:
        src = _guard_path(source)
        dst = _guard_path(_resolve_path(destination))

        if not src.exists():
            return f"Source not found: {source}"

        if dst.is_dir():
            dst = _guard_path(dst / src.name)

        dst.parent.mkdir(parents=True, exist_ok=True)

        if dst.exists() or src in _allowed_roots():
            return "Refused managed root or existing destination."
        if src.is_dir():
            shutil.copytree(str(src), str(dst))
            if not dst.is_dir():
                return f"Could not copy: destination folder missing for {src.name}"
        else:
            shutil.copy2(str(src), str(dst))
            if not dst.is_file() or dst.stat().st_size != src.stat().st_size:
                return f"Could not copy: destination file mismatch for {src.name}"

        return f"Copied: {src.name} → {dst.parent.name}/"

    except Exception as e:
        return f"Could not copy: {e}"


def rename_file(path: str, new_name: str) -> str:
    """Renames a file or folder."""
    try:
        target   = _guard_path(path)
        if target in _allowed_roots() or not new_name or Path(new_name).name != new_name or ":" in new_name:
            return "Invalid name or managed root."
        new_path = target.parent / new_name
        new_path = _guard_path(new_path)

        if not target.exists():
            return f"Not found: {path}"
        if new_path.exists():
            return f"A file named '{new_name}' already exists."

        target.rename(new_path)
        if not new_path.exists() or target.exists():
            return f"Could not rename: post-rename state unverified for {target.name}"
        return f"Renamed: {target.name} → {new_name}"

    except Exception as e:
        return f"Could not rename: {e}"


def read_file(path: str, max_chars: int = 3000) -> str:
    """Reads and returns the content of a text file."""
    try:
        target = _guard_path(path)
        if not target.exists():
            return f"File not found: {path}"
        if not target.is_file():
            return f"Not a file: {path}"

        content = target.read_text(encoding="utf-8", errors="ignore")
        if len(content) > max_chars:
            content = content[:max_chars] + f"\n\n... (truncated, {len(content)} total chars)"
        return content

    except Exception as e:
        return f"Could not read file: {e}"


def write_file(path: str, content: str, append: bool = False) -> str:
    """Writes or appends content to a file."""
    try:
        target = _guard_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        mode = "a" if append else "w"
        with open(target, mode, encoding="utf-8") as f:
            f.write(content)
        observed = target.read_text(encoding="utf-8", errors="ignore")
        expected_norm = content.replace("\r\n", "\n")
        observed_norm = observed.replace("\r\n", "\n")
        if append:
            if not observed_norm.endswith(expected_norm):
                return f"Could not write file: appended text not verified in {target.name}"
        elif observed_norm != expected_norm:
            return f"Could not write file: written text mismatch in {target.name}"
        action = "Appended to" if append else "Written to"
        return f"{action}: {target.name}"
    except Exception as e:
        return f"Could not write file: {e}"


def find_files(name: str = "", extension: str = "", path: str = "home",
               max_results: int = 20) -> str:
    """
    Searches for files by name or extension.
    Example: find_files(extension=".pdf", path="documents")
    """
    try:
        search_path = _guard_path(_resolve_path(path))
        if not search_path.exists():
            return f"Search path not found: {path}"

        results = []
        pattern = f"*{extension}" if extension else "*"

        for item in search_path.rglob(pattern):
            if item.is_file():
                if name and name.lower() not in item.name.lower():
                    continue
                size = _format_size(item.stat().st_size)
                results.append(f"📄 {item.name} ({size}) — {item.parent}")
                if len(results) >= max_results:
                    break

        if not results:
            query = name or extension or "files"
            return f"No {query} found in {search_path.name}/"

        return f"Found {len(results)} file(s):\n" + "\n".join(results)

    except Exception as e:
        return f"Search error: {e}"


def get_largest_files(path: str = "home", count: int = 10) -> str:
    """Returns the largest files in a directory."""
    try:
        search_path = _guard_path(_resolve_path(path))
        if not search_path.exists():
            return f"Path not found: {path}"

        files = []
        for item in search_path.rglob("*"):
            if item.is_file():
                try:
                    files.append((item.stat().st_size, item))
                except Exception:
                    continue

        files.sort(reverse=True)
        top = files[:count]

        if not top:
            return "No files found."

        lines = [f"Top {len(top)} largest files in {search_path.name}/:\n"]
        for size, f in top:
            lines.append(f"  {_format_size(size):>10}  {f.name}  ({f.parent})")

        return "\n".join(lines)

    except Exception as e:
        return f"Error: {e}"


def get_disk_usage(path: str = "home") -> str:
    """Returns disk usage information."""
    try:
        target = _guard_path(_resolve_path(path))
        usage  = shutil.disk_usage(target)
        total  = _format_size(usage.total)
        used   = _format_size(usage.used)
        free   = _format_size(usage.free)
        pct    = usage.used / usage.total * 100

        return (
            f"Disk usage for {target}:\n"
            f"  Total : {total}\n"
            f"  Used  : {used} ({pct:.1f}%)\n"
            f"  Free  : {free}"
        )
    except Exception as e:
        return f"Could not get disk usage: {e}"


def organize_desktop() -> str:
    """
    Organizes the desktop by grouping files into folders by type.
    Creates folders: Images, Documents, Videos, Music, Archives, Others
    """
    try:
        desktop = _get_desktop()
        type_map = {
            "Images":    [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".ico"],
            "Documents": [".pdf", ".doc", ".docx", ".txt", ".xls", ".xlsx", ".ppt", ".pptx", ".csv"],
            "Videos":    [".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm"],
            "Music":     [".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma"],
            "Archives":  [".zip", ".rar", ".7z", ".tar", ".gz"],
            "Code":      [".py", ".js", ".html", ".css", ".json", ".xml", ".ts", ".cpp", ".java"],
        }

        moved    = []
        skipped  = []

        for item in desktop.iterdir():

            if item.is_dir() or item.name.startswith("."):
                continue

            ext        = item.suffix.lower()
            target_dir = None

            for folder, extensions in type_map.items():
                if ext in extensions:
                    target_dir = desktop / folder
                    break

            if target_dir is None:
                target_dir = desktop / "Others"

            target_dir.mkdir(exist_ok=True)
            new_path = target_dir / item.name

            if new_path.exists():
                skipped.append(item.name)
                continue

            shutil.move(str(item), str(new_path))
            moved.append(f"{item.name} → {target_dir.name}/")

        result = f"Desktop organized. {len(moved)} files moved."
        if moved:
            result += "\n" + "\n".join(moved[:10])
            if len(moved) > 10:
                result += f"\n... and {len(moved)-10} more."
        if skipped:
            result += f"\n{len(skipped)} files skipped (already exist)."

        return result

    except Exception as e:
        return f"Could not organize desktop: {e}"


def get_file_info(path: str) -> str:
    """Returns detailed information about a file."""
    try:
        target = _guard_path(path)
        if not target.exists():
            return f"Not found: {path}"

        stat = target.stat()
        info = {
            "Name":     target.name,
            "Type":     "Folder" if target.is_dir() else "File",
            "Size":     _format_size(stat.st_size),
            "Location": str(target.parent),
            "Created":  datetime.fromtimestamp(stat.st_ctime).strftime("%Y-%m-%d %H:%M"),
            "Modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "Extension": target.suffix or "None",
        }

        return "\n".join(f"  {k}: {v}" for k, v in info.items())

    except Exception as e:
        return f"Could not get file info: {e}"

def restore_recycled(path):
    """Restore a single exact original path with the Windows shell."""
    import pythoncom
    import time
    import win32com.client
    from core.operator_actions import result
    target = _guard_path(path)
    if target.exists() or target in _allowed_roots():
        return result("BLOCKED", "Destination exists or is a managed root.")
    pythoncom.CoInitialize()
    try:
        recycle = win32com.client.Dispatch("Shell.Application").NameSpace(10)
        matches = []
        for item in recycle.Items():
            parent = item.ExtendedProperty("System.Recycle.DeletedFrom")
            name = item.ExtendedProperty("System.FileName")
            if parent and name and Path(parent) / name == target and not item.IsFolder:
                matches.append(item)
        if len(matches) != 1:
            return result("AMBIGUOUS_OR_MISSING", "Require one exact file in the Recycle Bin.")
        matches[0].InvokeVerb("undelete")
        for _ in range(30):
            if target.is_file():
                return result("RESTORED", f"Restored {target}", True)
            time.sleep(.1)
        return result("RESTORE_UNVERIFIED", "Restore not observed. Inspect the Recycle Bin.")
    finally:
        pythoncom.CoUninitialize()


def duplicate_files(folder):
    import hashlib
    from core.operator_actions import result
    seen = {}
    total = 0
    for i, p in enumerate(_guard_path(folder).iterdir()):
        if i >= 2000 or total > 512*1024*1024:
            return result("SCAN_LIMIT", "Narrow the folder. Scan exceeded 2,000 entries or 512 MiB.")
        if p.is_file() and not p.is_symlink():
            total += p.stat().st_size
            if total > 512*1024*1024:
                return result("SCAN_LIMIT","Select a smaller folder.")
            with _guard_path(p).open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").digest()
            seen.setdefault(digest, []).append(p.name)
    groups = [", ".join(names) for names in seen.values() if len(names)>1]
    return result("SCANNED", f"{len(groups)} duplicate groups (top level only).\n" + "\n".join(groups[:20]), True)


def archive(path, extract=False):
    import zipfile
    import tempfile
    from core.operator_actions import result
    target = _guard_path(path)
    dest = _guard_path(target.with_suffix("") if extract else target.with_name(target.name+".zip"))
    if dest.exists() or target in _allowed_roots():
        return result("BLOCKED", "Choose a new destination or a smaller folder.")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staging = Path(tmp)/"output"
        if extract:
            if target.suffix.lower() != ".zip":
                return result("BLOCKED","Only ZIP archives are supported.")
            with zipfile.ZipFile(target) as z:
                members = z.infolist()
                if len(members)>5000 or sum(m.file_size for m in members)>1024**3:
                    return result("BLOCKED","Archive exceeds extraction limits.")
                staging.mkdir()
                for m in members:
                    parts = m.filename.replace("\\","/").rstrip("/").split("/")
                    is_res = getattr(os.path, "isreserved", None)
                    if any(part in ("", ".", "..") or part.endswith((" ", ".")) or ":" in part
                           or (callable(is_res) and is_res(part)) for part in parts):
                        return result("BLOCKED","Unsafe archive path.")
                    out = staging.joinpath(*parts)
                    if m.is_dir():
                        out.mkdir(parents=True,exist_ok=True)
                    else:
                        out.parent.mkdir(parents=True,exist_ok=True)
                        with z.open(m) as source, out.open("xb") as sink:
                            shutil.copyfileobj(source,sink)
        else:
            with zipfile.ZipFile(staging,"x",zipfile.ZIP_DEFLATED) as z:
                for p in (target.rglob("*") if target.is_dir() else [target]):
                    if p.is_symlink() or p.is_junction():
                        return result("BLOCKED","Archive contains links.")
                    z.write(_guard_path(p),p.relative_to(target) if target.is_dir() else p.name)
            with zipfile.ZipFile(staging) as z:
                if z.testzip():
                    return result("CRC_FAILED","Archive did not pass validation.")
        staging.rename(dest)
    return result("EXTRACTED" if extract else "COMPRESSED",str(dest),True)


def file_controller(
    parameters: dict,
    response=None,
    player=None,
    session_memory=None
) -> str:
    action  = (parameters or {}).get("action", "").lower().strip()
    path    = (parameters or {}).get("path", "desktop")
    name    = (parameters or {}).get("name", "")
    content = (parameters or {}).get("content", "")

    def _full_path(p: str, n: str) -> str:
        base = _resolve_path(p)
        if n:
            if Path(n).name != n or n in (".","..") or ":" in n:
                raise ValueError("Single filename required")
            if (base/n).is_symlink() or (base/n).is_junction():
                raise ValueError("Select original path.")
            return str(_guard_path(base / n))
        if base.is_symlink() or base.is_junction():
            raise ValueError("Select original path.")
        return str(_guard_path(base))

    result = "Unknown action."

    try:
        if action in ["list", "list_files", "list_directory"]:
            result = list_files(path)

        elif action in ["create_file", "create"]:
            full = _full_path(path, name)
            result = create_file(full, content=content)

        elif action in ["create_folder", "create_directory", "mkdir"]:
            full = _full_path(path, name)
            result = create_folder(full)

        elif action in ["delete", "delete_file", "delete_directory", "remove"]:
            full = _full_path(path, name)
            result = delete_file(full)

        elif action in ["move", "move_file"]:
            full = _full_path(path, name)
            result = move_file(full, parameters.get("destination", ""))

        elif action in ["copy", "copy_file"]:
            full = _full_path(path, name)
            result = copy_file(full, parameters.get("destination", ""))

        elif action in ["rename", "rename_file"]:
            full = _full_path(path, name)
            result = rename_file(full, parameters.get("new_name", ""))

        elif action in ["read", "read_file"]:
            full = _full_path(path, name)
            result = read_file(full)

        elif action in ["write", "write_file", "append_file"]:
            full = _full_path(path, name)
            result = write_file(
                full,
                content=content,
                append=parameters.get("append", False) or action == "append_file"
            )

        elif action in ["find", "search_files", "find_file"]:
            result = find_files(
                name=name or parameters.get("query", parameters.get("name", "")),
                extension=parameters.get("extension", ""),
                path=path,
                max_results=parameters.get("max_results", 20)
            )

        elif action in ["largest", "largest_files"]:
            result = get_largest_files(
                path=path,
                count=parameters.get("count", 10)
            )

        elif action == "disk_usage":
            result = get_disk_usage(path)

        elif action == "organize_desktop":
            result = organize_desktop()

        elif action in ["info", "file_info"]:
            full = _full_path(path, name)
            result = get_file_info(full)

        elif action in ["archive", "zip"]:
            full = _full_path(path, name)
            result = archive(full, extract=False)

        elif action in ["extract", "unzip"]:
            full = _full_path(path, name)
            result = archive(full, extract=True)

        elif action in ["restore", "restore_recycled"]:
            full = _full_path(path, name)
            result = restore_recycled(full)

        elif action in ["duplicate_files", "duplicates"]:
            full = _full_path(path, name)
            result = duplicate_files(full)

        else:
            result = f"Unknown action: '{action}'"

    except Exception as e:
        result = f"File controller error: {e}"

    if player:
        log_msg = result.get("message", "") if isinstance(result, dict) else str(result)
        player.write_log(f"[file] {log_msg[:60]}")

    return result