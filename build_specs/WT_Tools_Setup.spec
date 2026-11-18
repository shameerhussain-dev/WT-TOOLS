# -*- mode: python ; coding: utf-8 -*-
import os
import sys

block_cipher = None

root_dir = os.path.abspath(os.path.join(os.path.dirname(SPEC), '..')) if 'SPEC' in dir() else os.path.abspath('.')

a = Analysis(
    [os.path.join(root_dir, 'installer', 'installer_app.py')],
    pathex=[root_dir],
    binaries=[],
    datas=[
        (os.path.join(root_dir, 'Waseem_Traders_Suite', 'static', 'app_icon.ico'), '.'),
    ],
    hiddenimports=['tkinter', 'tkinter.ttk', 'tkinter.filedialog', 'tkinter.messagebox'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'scipy', 'numpy', 'reportlab', 'uvicorn', 'fastapi', 'webview'],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='WT_Tools_Setup',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    icon=os.path.join(root_dir, 'Waseem_Traders_Suite', 'static', 'app_icon.ico'),
    uac_admin=True,
)

