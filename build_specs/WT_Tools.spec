# -*- mode: python ; coding: utf-8 -*-
import os
import sys

block_cipher = None

suite_dir = os.path.abspath('Waseem_Traders_Suite')

added_datas = [
    (os.path.join(suite_dir, 'templates'), 'templates'),
    (os.path.join(suite_dir, 'static'), 'static'),
    (os.path.join(suite_dir, 'fonts'), 'fonts'),
    (os.path.join(suite_dir, 'autopilot'), 'autopilot'),
]

hidden_imports = [
    'uvicorn',
    'uvicorn.logging',
    'uvicorn.loops',
    'uvicorn.loops.auto',
    'uvicorn.protocols',
    'uvicorn.protocols.http',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.http.h11_impl',
    'uvicorn.protocols.websockets',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespans',
    'uvicorn.lifespans.on',
    'uvicorn.lifespans.off',
    'fastapi',
    'starlette',
    'flask',
    'werkzeug',
    'jinja2',
    'playwright',
    'playwright.sync_api',
    'paths',
    'db_merge',
    'autopilot_service',
    'autopilot_routes',
    'epr_bot',
    'data_loader',
    'fuzzy_matcher',
    'urdu_normalizer',
    'financial_sanitizer',
    'resilient_excel_io',
    'recovery_journal',
    'ai_payment_filler',
    'windows_guard',
    'mock_server',
    'mock_data',
    'reportlab',
    'reportlab.pdfgen.canvas',
    'reportlab.platypus',
    'reportlab.lib.colors',
    'reportlab.lib.pagesizes',
    'reportlab.lib.units',
    'reportlab.pdfbase.ttfonts',
    'openpyxl',
    'openpyxl.styles',
    'openpyxl.utils',
    'arabic_reshaper',
    'bidi',
    'bidi.algorithm',
    'webview',
    'webview.platforms.winforms',
    'clr',
    'sqlite3',
    'multiprocessing',
    'multipart',
    'python_multipart',
    'xlrd',
]

a = Analysis(
    [os.path.join(suite_dir, 'app.py')],
    pathex=[suite_dir, os.path.join(suite_dir, 'autopilot')],
    binaries=[],
    datas=added_datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'scipy', 'numpy'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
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
    name='WT_Tools',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(suite_dir, 'static', 'app_icon.ico'),
)

