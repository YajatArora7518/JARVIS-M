# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

from pathlib import Path
root = Path(SPECPATH)
import atexit
import sys
if sys.platform == "win32":
    sys.path.insert(0, str(root))
    from tools.release_guard import writer
    build_guard = writer()
    build_guard.__enter__()
    atexit.register(build_guard.__exit__, None, None, None)
hiddenimports = ["workspace_ui", "college_ui", "actions.semester_autosync"]
for package in ("actions", "agent", "core", "jarvis_api", "memory"):
    hiddenimports.extend(collect_submodules(package))

# Only product assets and non-secret defaults belong in the private build.
assets = root / "assets"
datas = [(str(assets / "icons"), "assets/icons"), (str(assets / "cursors"), "assets/cursors")]
import os
rc_hooks = [str(root / "packaging_hooks" / "rc11_smoke.py")] if os.environ.get("JARVIS_RC_PACKAGE")=="11" else []
datas.append((str(assets / "whatsapp_voice_call.png"), "assets"))
datas += [(str(root / "config" / name), "config") for name in ("runtime.json", "search_preferences.json")]
datas.append((str(root / "core/hermes_worker.py"), "core"))
datas.append((str(root / "core/prompt.txt"), "core"))
datas.append((str(root / "scripts/windows_ocr.ps1"), "scripts"))
from importlib.metadata import distribution
capture_dist = distribution("windows-capture")
for entry in capture_dist.files:
    if entry.name in ("windows_capture.pyd", "LICENCE"):
        datas.append((str(capture_dist.locate_file(entry)), "vision_native"))
datas += collect_data_files("faster_whisper", includes=["assets/*.onnx"])
datas += collect_data_files("silero_vad", includes=["data/silero_vad.onnx"])
datas += collect_data_files("rapidocr_onnxruntime", includes=["models/*.onnx", "config.yaml"])
# Keep core.silero_vad_engine torch-free via pure onnxruntime!
hiddenimports += ["onnxruntime", "rapidocr_onnxruntime", "matplotlib", "matplotlib.backends.backend_agg", "PyQt6.QtSvg"]

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[str(root / "packaging_hooks")],
    hooksconfig={},
    runtime_hooks=rc_hooks,
    excludes=['pytest', 'torch', 'tensorflow', 'ui'],
    noarchive=False,
    optimize=0,
)
# Windows 11 supplies its own ICU interface. Toolchains on PATH can expose
# an incompatible ICU with the same DLL name and break Qt at import time.
a.binaries = [entry for entry in a.binaries if Path(entry[0]).name.lower() not in {"icuuc.dll", "icudt78.dll"}]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='JarvisPrivate',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    hide_console='hide-early',
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[str(assets / "icons/jarvis.ico")],
    contents_directory='.',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='JarvisPrivate',
)
