# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

packaging_dir = Path(SPECPATH)

a = Analysis(
    [str(packaging_dir / 'our_wifi_app.py')],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=['pystray._win32', 'our_wifi.settings'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='our-wifi',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[str(packaging_dir / 'our-wifi.ico')],
)
