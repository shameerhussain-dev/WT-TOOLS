"""
Waseem Traders Suite - Central Path Resolution for WT Tools v1.3.0.
Integrates unified storage location (%APPDATA%/WT_Tools/storage_location.json),
auto-relocation, and AutoPilot bot storage without hardcoded drive assumptions.
"""
import os
import sys
import json
import shutil
from pathlib import Path

FROZEN = bool(getattr(sys, 'frozen', False))
CODE_DIR = os.path.dirname(os.path.abspath(__file__))
RES_DIR = getattr(sys, '_MEIPASS', CODE_DIR) if FROZEN else CODE_DIR
EXE_DIR = os.path.dirname(sys.executable) if FROZEN else CODE_DIR

# 1. Config storage directory in %APPDATA%/WT_Tools
CONFIG_STORAGE_DIR = os.path.join(os.environ.get('APPDATA', CODE_DIR), 'WT_Tools')
os.makedirs(CONFIG_STORAGE_DIR, exist_ok=True)
CONFIG_STORAGE_FILE = os.path.join(CONFIG_STORAGE_DIR, 'storage_location.json')

def check_dir_writable(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        testfile = os.path.join(path, '.perm_test')
        with open(testfile, 'w') as f:
            f.write('1')
        os.remove(testfile)
        return True
    except Exception:
        return False

def _resolve_custom_storage():
    try:
        if os.path.exists(CONFIG_STORAGE_FILE):
            with open(CONFIG_STORAGE_FILE, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
                custom = cfg.get('base_data_dir')
                if custom and os.path.isdir(custom) and check_dir_writable(custom):
                    return custom
    except Exception:
        pass
    return None

_custom = _resolve_custom_storage()

# Output Root (Documents/Waseem_Traders or custom relocated folder)
if _custom:
    OUTPUT_ROOT = _custom
else:
    try:
        import recovery_engine as _rec
        OUTPUT_ROOT = os.path.join(str(_rec.get_windows_documents_folder()), 'Waseem_Traders')
    except Exception:
        OUTPUT_ROOT = os.path.join(os.path.expanduser('~'), 'Documents', 'Waseem_Traders')

os.makedirs(OUTPUT_ROOT, exist_ok=True)

# Data Dir (Database, auth, settings) — aligned with app.py (%LOCALAPPDATA%/WT_Tools/Data)
def _resolve_data_dir() -> str:
    env = os.environ.get('WT_DATA_DIR', '').strip()
    if env and check_dir_writable(env):
        return os.path.abspath(env)
    if _custom:
        return os.path.join(_custom, 'Data')
    local_app = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    return os.path.join(local_app, 'WT_Tools', 'Data')

DATA_DIR = _resolve_data_dir()
os.makedirs(DATA_DIR, exist_ok=True)

# AutoPilot paths
AUTOPILOT_DIR = os.path.join(RES_DIR, 'autopilot')
AUTOPILOT_DATA = os.path.join(DATA_DIR, 'autopilot')
BROWSER_PROFILE = os.path.join(AUTOPILOT_DATA, 'browser_profile')
SIGNIN_HISTORY = os.path.join(AUTOPILOT_DATA, 'signin_history.json')
AUTOPILOT_PREFS = os.path.join(AUTOPILOT_DATA, 'autopilot_prefs.json')
AUTOPILOT_REPORTS = os.path.join(OUTPUT_ROOT, 'AutoPilot_Reports')
os.makedirs(AUTOPILOT_DATA, exist_ok=True)
os.makedirs(AUTOPILOT_REPORTS, exist_ok=True)

# Logs dir
LOGS_DIR = os.path.join(DATA_DIR, 'logs')
os.makedirs(LOGS_DIR, exist_ok=True)


def sync_autopilot_paths(base_root: str) -> None:
    """Update runtime OUTPUT_ROOT / DATA_DIR / AutoPilot paths after storage relocation."""
    global OUTPUT_ROOT, DATA_DIR, AUTOPILOT_DATA, BROWSER_PROFILE, SIGNIN_HISTORY, AUTOPILOT_PREFS, AUTOPILOT_REPORTS, LOGS_DIR
    OUTPUT_ROOT = os.path.normpath(base_root)
    DATA_DIR = os.path.join(OUTPUT_ROOT, 'Data')
    AUTOPILOT_DATA = os.path.join(DATA_DIR, 'autopilot')
    BROWSER_PROFILE = os.path.join(AUTOPILOT_DATA, 'browser_profile')
    SIGNIN_HISTORY = os.path.join(AUTOPILOT_DATA, 'signin_history.json')
    AUTOPILOT_PREFS = os.path.join(AUTOPILOT_DATA, 'autopilot_prefs.json')
    AUTOPILOT_REPORTS = os.path.join(OUTPUT_ROOT, 'AutoPilot_Reports')
    LOGS_DIR = os.path.join(DATA_DIR, 'logs')
    for _d in (OUTPUT_ROOT, DATA_DIR, AUTOPILOT_DATA, AUTOPILOT_REPORTS, LOGS_DIR):
        os.makedirs(_d, exist_ok=True)
