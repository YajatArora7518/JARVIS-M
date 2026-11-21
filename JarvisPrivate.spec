# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

from pathlib import Path
root = Path(SPECPATH)
hiddenimports = []
for package in ("actions", "agent", "core", "memory"):
    hiddenimports.extend(collect_submodules(package))

# Only product assets and non-secret defaults belong in the private build.
assets = root / "assets"
datas = [(str(assets / name), "assets/" + name) for name in ("icons", "model_samples", "three/node_modules/three")]
datas += [(str(file), "assets") for pattern in ("*.html", "jarvis_globe*") for file in assets.glob(pattern)]
datas += [(str(root / "config/runtime.json"), "config"), (str(root / "core/hermes_worker.py"), "core")]

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['pytest', 'torch', 'tensorflow'],
    noarchive=False,
    optimize=0,
)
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
