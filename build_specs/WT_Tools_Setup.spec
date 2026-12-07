# -*- mode: python ; coding: utf-8 -*-
import os

root_dir = os.path.abspath(os.path.join(os.path.dirname(SPEC), '..')) if 'SPEC' in globals() else os.path.abspath('.')

# Embed WT_Tools.exe so WT_Tools_Setup.exe is a 100% self-contained single-file installer
wt_exe_candidates = [
    os.path.join(root_dir, 'dist', 'WT_Tools.exe'),
    os.path.join(root_dir, 'wt tools', 'WT_Tools.exe'),
]
wt_exe_path = next((p for p in wt_exe_candidates if os.path.isfile(p)), None)
if not wt_exe_path:
    raise FileNotFoundError("WT_Tools.exe must be built before compiling WT_Tools_Setup.spec!")

setup_datas = [
    (os.path.join(root_dir, 'Waseem_Traders_Suite', 'static', 'app_icon.ico'), '.'),
    (wt_exe_path, 'payload'),
]

a = Analysis(
    [os.path.join(root_dir, 'installer', 'installer_app.py')],
    pathex=[root_dir],
    binaries=[],
    datas=setup_datas,
    hiddenimports=[
        'tkinter',
        'tkinter.ttk',
        'tkinter.filedialog',
        'tkinter.messagebox',
        'tkinter.scrolledtext',
        'tkinter.simpledialog',
        'winreg',
        'sqlite3',
        'ctypes.wintypes',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'scipy', 'numpy', 'reportlab', 'uvicorn', 'fastapi', 'webview'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='WT_Tools_Setup',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    icon=os.path.join(root_dir, 'Waseem_Traders_Suite', 'static', 'app_icon.ico'),
    version=os.path.join(root_dir, 'build_specs', 'setup_version_info.txt'),
    uac_admin=False,
)
