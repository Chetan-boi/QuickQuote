# -*- mode: python ; coding: utf-8 -*-
import sys
import tkinter

# The build copies Tk from the Python running it. Tk 8.5 (Apple's Python) gives a blank window.
if tkinter.TkVersion < 8.6:
    raise SystemExit(f"Build with a Python that has Tk 8.6 or newer (this one has {tkinter.TkVersion}).")

a = Analysis(
    ['src/GUI.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

# Windows/Linux: one portable file. macOS: a normal .app folder, because a
# one-file .app unpacks itself on every launch and takes many seconds to open.
is_mac = sys.platform == 'darwin'

exe = EXE(
    pyz,
    a.scripts,
    [] if is_mac else a.binaries,
    [] if is_mac else a.datas,
    [],
    exclude_binaries=is_mac,
    name='QuickQuote',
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
)

if is_mac:
    app = BUNDLE(
        COLLECT(exe, a.binaries, a.datas, name='QuickQuote'),
        name='QuickQuote.app',
        icon=None,
        bundle_identifier=None,
    )
