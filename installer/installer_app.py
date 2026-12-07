"""
WT Tools v1.2.0 — Setup & Uninstaller Wizard (v2.0 Engine)
=============================================================================
Features:
  - Hybrid Self-Contained Packaging (sibling override -> embedded payload fallback)
  - Per-User Default (Zero UAC) + On-Demand Elevation with full CLI state forwarding
  - De-elevated launch via explorer.exe when elevated (preserves WebView2 drag-and-drop)
  - Unified Data Storage & Crash-Safe SQLite .backup() (eliminates DB split-brain)
  - Windows Registry User Shell Folders (exact OneDrive Desktop/Documents/Start Menu)
  - Safe PowerShell shortcut creation via $env: variables (apostrophe & injection safe)
  - Atomic .tmp staging + SHA-256 verification + rollback + .old cleanup
  - Windows Installed Apps (Add/Remove Programs) registration + Data-Safe Uninstaller
  - Microsoft Edge WebView2 Runtime pre-flight check + 1-click Evergreen install
  - Smart Install / Upgrade / Repair detection + Disk Space validation
  - Non-blocking background thread worker + 3-View DPI-aware Wizard UI
  - Silent CLI flags (--silent / /S, --dir, --data-dir, --uninstall, etc.)
=============================================================================
"""

import argparse
import ctypes
import glob
import hashlib
import json
import os
import queue
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from datetime import datetime
from typing import Callable, Dict, List, Optional, Tuple

try:
    import winreg
except ImportError:
    winreg = None

APP_NAME = "WT Tools"
APP_DISPLAY_NAME = "WT Tools - Business Suite"
APP_PUBLISHER = "Waseem Traders Tanda"
APP_VERSION = "1.3.3"
APP_PHONE = "0533586756"
UNINSTALL_REG_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\WT_Tools"
WEBVIEW2_GUID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
WEBVIEW2_BOOTSTRAPPER_URL = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
CREATE_NO_WINDOW = 0x08000000
MOVEFILE_DELAY_UNTIL_REBOOT = 0x00000004


# =============================================================================
# 1. WINDOWS SHELL FOLDERS, PRIVILEGES & SYSTEM HELPERS
# =============================================================================
def enable_dpi_awareness():
    """Enable crisp DPI scaling on Windows 10/11 before creating Tk root."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _query_user_shell_folder(value_name: str) -> Optional[str]:
    if not winreg:
        return None
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as key:
            raw, _ = winreg.QueryValueEx(key, value_name)
            expanded = os.path.expandvars(str(raw)).strip()
            if expanded and os.path.isdir(expanded):
                return os.path.normpath(expanded)
    except Exception:
        pass
    return None


def get_windows_documents_folder() -> str:
    reg_path = _query_user_shell_folder("Personal")
    if reg_path:
        return reg_path
    onedrive = os.environ.get("OneDrive", "").strip()
    if onedrive:
        cand = os.path.join(onedrive, "Documents")
        if os.path.isdir(cand):
            return os.path.normpath(cand)
    return os.path.normpath(os.path.join(os.path.expanduser("~"), "Documents"))


def get_windows_desktop_folder() -> str:
    reg_path = _query_user_shell_folder("Desktop")
    if reg_path:
        return reg_path
    onedrive = os.environ.get("OneDrive", "").strip()
    if onedrive:
        cand = os.path.join(onedrive, "Desktop")
        if os.path.isdir(cand):
            return os.path.normpath(cand)
    return os.path.normpath(os.path.join(os.path.expanduser("~"), "Desktop"))


def get_windows_startmenu_programs_folder(all_users: bool = False) -> str:
    if all_users:
        prog_data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
        return os.path.normpath(os.path.join(prog_data, "Microsoft", "Windows", "Start Menu", "Programs"))
    reg_path = _query_user_shell_folder("Programs")
    if reg_path:
        return reg_path
    appdata = os.environ.get("APPDATA", os.path.join(os.path.expanduser("~"), "AppData", "Roaming"))
    return os.path.normpath(os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs"))


def get_storage_config_file() -> str:
    appdata = os.environ.get("APPDATA", os.path.expanduser("~"))
    return os.path.normpath(os.path.join(appdata, "WT_Tools", "storage_location.json"))


def read_existing_data_dir(storage_cfg_path: Optional[str] = None) -> Optional[str]:
    cfg_path = storage_cfg_path or get_storage_config_file()
    try:
        if os.path.exists(cfg_path):
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
            base = str(data.get("base_data_dir", "")).strip()
            if base and os.path.isabs(base):
                return os.path.normpath(base)
    except Exception:
        pass
    return None


def get_default_install_dir() -> str:
    local_app = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
    return os.path.normpath(os.path.join(local_app, "Programs", "WT Tools"))


def get_default_data_dir(storage_cfg_path: Optional[str] = None) -> Tuple[str, bool]:
    """Returns (data_dir, was_existing_custom)."""
    existing = read_existing_data_dir(storage_cfg_path)
    if existing:
        return existing, True
    local_app = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
    return os.path.normpath(os.path.join(local_app, "WT_Tools")), False


def get_base_dirs() -> Tuple[str, str]:
    if getattr(sys, "frozen", False):
        curr_dir = os.path.dirname(os.path.abspath(sys.executable))
        bundle_dir = getattr(sys, "_MEIPASS", curr_dir)
    else:
        curr_dir = os.path.dirname(os.path.abspath(__file__))
        bundle_dir = os.path.dirname(curr_dir)
    return curr_dir, bundle_dir


def normalize_dest_dir(raw: str) -> str:
    """Strict path normalization for installation target; returns '' if invalid."""
    text = (raw or "").strip().strip('"').strip("'")
    if not text:
        return ""
    if len(text) == 2 and text[1] == ":" and text[0].isalpha():
        text += "\\"
    if not os.path.isabs(text):
        return ""
    path = os.path.normpath(text)
    drive, tail = os.path.splitdrive(path)
    if any(ch in tail for ch in '<>"|?*'):
        return ""
    if drive and not path.startswith("\\\\"):
        if not os.path.exists(drive + "\\"):
            return ""
    base = os.path.basename(path).lower()
    if base != "wt tools":
        path = os.path.join(path, "WT Tools")
    return os.path.normpath(path)


WT_DATA_SUBDIRS = ("Data", "Invoices", "Recovery_Reports", "Exports", "Backups", "AutoPilot_Reports")
WT_DATA_FILES = (
    "manual_biller.db",
    "manual_biller.db-wal",
    "manual_biller.db-shm",
    "admin_auth.json",
    "formator_config.json",
    "storage_location.json",
)


def _is_drive_or_unc_root(path: str) -> bool:
    norm = os.path.normpath(path)
    drive, tail = os.path.splitdrive(norm)
    if tail in ("", "\\", "/"):
        return True
    # UNC root like \\server\share
    if norm.startswith("\\\\"):
        parts = [p for p in norm.lstrip("\\").split("\\") if p]
        if len(parts) <= 2:
            return True
    return False


def _is_forbidden_system_dir(path: str) -> bool:
    norm = os.path.normcase(os.path.normpath(path))
    for env_key in ("SystemRoot", "WINDIR", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "PROGRAMDATA"):
        val = os.environ.get(env_key, "").strip()
        if val:
            sys_norm = os.path.normcase(os.path.normpath(val))
            if norm == sys_norm or norm.startswith(sys_norm + os.sep):
                return True
    return False


def _get_protected_roots() -> List[str]:
    roots: List[str] = []
    home = os.path.expanduser("~")
    candidates = [
        home,
        os.path.dirname(home) if home else "",
        os.environ.get("APPDATA", ""),
        os.environ.get("LOCALAPPDATA", ""),
        os.environ.get("OneDrive", ""),
        os.environ.get("TEMP", ""),
        os.environ.get("TMP", ""),
        os.path.join(home, "Downloads") if home else "",
        os.path.join(os.environ.get("OneDrive", ""), "Downloads") if os.environ.get("OneDrive", "") else "",
        get_windows_documents_folder(),
        get_windows_desktop_folder(),
        get_windows_startmenu_programs_folder(all_users=False),
        get_windows_startmenu_programs_folder(all_users=True),
    ]
    for env_key in ("SystemRoot", "WINDIR", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "PROGRAMDATA"):
        candidates.append(os.environ.get(env_key, ""))
    for c in candidates:
        c = (c or "").strip()
        if c:
            roots.append(os.path.normcase(os.path.normpath(c)))
    return roots


def is_protected_system_or_root_path(path: str) -> bool:
    """Returns True if path is a drive/UNC root, Windows system dir, or user profile/shell root."""
    if not path or not str(path).strip():
        return True
    norm = os.path.normpath(str(path).strip())
    if _is_drive_or_unc_root(norm) or _is_forbidden_system_dir(norm):
        return True
    return os.path.normcase(norm) in set(_get_protected_roots())


def validate_data_dir(raw: str) -> Tuple[str, str]:
    """Validates and safely scopes data folder path. Returns (normalized_path, error_msg)."""
    text = (raw or "").strip().strip('"').strip("'")
    if not text:
        return "", "Data storage folder cannot be empty."
    if len(text) == 2 and text[1] == ":" and text[0].isalpha():
        text += "\\"
    if not os.path.isabs(text):
        return "", "Data storage folder must be an absolute path (e.g. D:\\WT_Tools_Data)."
    path = os.path.normpath(text)
    drive, tail = os.path.splitdrive(path)
    if any(ch in tail for ch in '<>"|?*'):
        return "", "Data storage folder contains invalid Windows path characters."
    if drive and not path.startswith("\\\\") and not os.path.exists(drive + "\\"):
        return "", f"Drive '{drive}' does not exist or is not accessible."
    if _is_forbidden_system_dir(path):
        return "", "Cannot store business data inside a Windows system or Program Files folder."
    # Never store WT Tools data directly at a drive root or shared user shell folder (e.g. D:\ or Documents)
    if is_protected_system_or_root_path(path):
        base = os.path.basename(path).lower()
        if base not in ("wt_tools", "wt_tools_data", "waseem_traders"):
            if os.path.isdir(os.path.join(path, "Waseem_Traders")):
                path = os.path.join(path, "Waseem_Traders")
            elif os.path.isdir(os.path.join(path, "WT_Tools")):
                path = os.path.join(path, "WT_Tools")
            else:
                path = os.path.join(path, "WT_Tools_Data")
            path = os.path.normpath(path)
    return path, ""


def check_dir_writable(path: str) -> bool:
    """Safely tests whether path (or its nearest existing parent) is writable."""
    try:
        probe = path
        while probe and not os.path.exists(probe):
            parent = os.path.dirname(probe)
            if parent == probe:
                break
            probe = parent
        if not probe or not os.path.isdir(probe):
            return False
        test_file = os.path.join(probe, f".wt_setup_probe_{os.getpid()}.tmp")
        with open(test_file, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(test_file)
        return True
    except Exception:
        return False


def get_free_disk_mb(path: str) -> Optional[float]:
    try:
        probe = path
        while probe and not os.path.exists(probe):
            parent = os.path.dirname(probe)
            if parent == probe:
                break
            probe = parent
        if probe and os.path.exists(probe):
            usage = shutil.disk_usage(probe)
            return round(usage.free / (1024 * 1024), 1)
    except Exception:
        pass
    return None


def parse_version_tuple(v: str) -> Tuple[int, ...]:
    parts = []
    for p in str(v or "0").strip().lstrip("vV").split("."):
        num = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(num) if num else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


# =============================================================================
# 2. PRE-FLIGHT CHECKS (WEBVIEW2, EXISTING INSTALL, PAYLOADS, PROCESSES)
# =============================================================================
def detect_webview2_runtime() -> Tuple[bool, str]:
    """Checks Windows Registry for Microsoft Edge WebView2 Runtime."""
    if not winreg:
        return False, ""
    locations = [
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_GUID}"),
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_GUID}"),
        (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_GUID}"),
    ]
    for hive, subkey in locations:
        try:
            with winreg.OpenKey(hive, subkey) as k:
                pv, _ = winreg.QueryValueEx(k, "pv")
                ver = str(pv or "").strip()
                if ver and ver != "0.0.0.0":
                    return True, ver
        except Exception:
            continue
    return False, ""


def detect_existing_installation(reg_subkey: str = UNINSTALL_REG_SUBKEY) -> Dict[str, str]:
    """Checks HKCU/HKLM Uninstall Registry and default locations for existing WT Tools."""
    info = {"installed": False, "version": "", "install_dir": "", "data_dir": "", "scope": "user"}
    if winreg:
        for hive, scope in ((winreg.HKEY_CURRENT_USER, "user"), (winreg.HKEY_LOCAL_MACHINE, "machine")):
            try:
                with winreg.OpenKey(hive, reg_subkey) as k:
                    loc, _ = winreg.QueryValueEx(k, "InstallLocation")
                    ver, _ = winreg.QueryValueEx(k, "DisplayVersion")
                    try:
                        dloc, _ = winreg.QueryValueEx(k, "DataLocation")
                    except Exception:
                        dloc = ""
                    loc = str(loc or "").strip()
                    if loc and os.path.exists(os.path.join(loc, "WT_Tools.exe")):
                        info.update({
                            "installed": True,
                            "version": str(ver or "1.0.0"),
                            "install_dir": os.path.normpath(loc),
                            "data_dir": os.path.normpath(str(dloc)) if dloc else "",
                            "scope": scope,
                        })
                        return info
            except Exception:
                continue

    # Fallback probe if installed by older Setup without ARP Registry key
    candidates = [
        (get_default_install_dir(), "user"),
        (os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "WT Tools"), "machine"),
    ]
    for path, scope in candidates:
        if os.path.exists(os.path.join(path, "WT_Tools.exe")):
            info.update({
                "installed": True,
                "version": "1.1.0",
                "install_dir": os.path.normpath(path),
                "data_dir": read_existing_data_dir() or "",
                "scope": scope,
            })
            return info
    return info


def resolve_payload_exe(curr_dir: str, bundle_dir: str) -> Tuple[Optional[str], str]:
    """
    Hybrid resolution:
      1. Sibling override (curr_dir, wt tools, dist) -> allows instant hotfix testing
      2. Embedded payload inside WT_Tools_Setup.exe (_MEIPASS/payload/WT_Tools.exe)
    Returns (path_or_none, source_label).
    """
    sibling_candidates = [
        os.path.join(curr_dir, "WT_Tools.exe"),
        os.path.join(curr_dir, "wt tools", "WT_Tools.exe"),
        os.path.join(curr_dir, "dist", "WT_Tools.exe"),
        os.path.join(os.path.dirname(curr_dir), "wt tools", "WT_Tools.exe"),
        os.path.join(os.path.dirname(curr_dir), "dist", "WT_Tools.exe"),
    ]
    for p in sibling_candidates:
        if os.path.isfile(p):
            return os.path.abspath(p), "External (Sibling)"

    bundled_candidates = [
        os.path.join(bundle_dir, "payload", "WT_Tools.exe"),
        os.path.join(bundle_dir, "WT_Tools.exe"),
    ]
    for p in bundled_candidates:
        if os.path.isfile(p):
            return os.path.abspath(p), "Self-Contained (Bundled)"

    return None, "Missing"


def resolve_icon_src(curr_dir: str, bundle_dir: str) -> Optional[str]:
    candidates = [
        os.path.join(curr_dir, "app_icon.ico"),
        os.path.join(curr_dir, "wt tools", "app_icon.ico"),
        os.path.join(curr_dir, "Waseem_Traders_Suite", "static", "app_icon.ico"),
        os.path.join(bundle_dir, "app_icon.ico"),
        os.path.join(bundle_dir, "Waseem_Traders_Suite", "static", "app_icon.ico"),
    ]
    for p in candidates:
        if os.path.isfile(p):
            return os.path.abspath(p)
    return None


def resolve_seed_db_src(curr_dir: str, bundle_dir: str) -> Optional[str]:
    candidates = [
        os.path.join(curr_dir, "manual_biller.db"),
        os.path.join(curr_dir, "wt tools", "manual_biller.db"),
        os.path.join(curr_dir, "Waseem_Traders_Suite", "manual_biller.db"),
        os.path.join(bundle_dir, "payload", "manual_biller.db"),
        os.path.join(bundle_dir, "Waseem_Traders_Suite", "manual_biller.db"),
    ]
    for p in candidates:
        if os.path.isfile(p):
            return os.path.abspath(p)
    return None


def is_wt_tools_running() -> bool:
    try:
        res = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq WT_Tools.exe", "/NH"],
            capture_output=True, text=True, creationflags=CREATE_NO_WINDOW
        )
        return "WT_Tools.exe".lower() in (res.stdout or "").lower()
    except Exception:
        return False


def stop_running_wt_tools(log: Callable[[str], None] = lambda m: None) -> None:
    """Gracefully closes WT_Tools.exe first, then force-terminates process tree (/f /t)."""
    if not is_wt_tools_running():
        return
    log("[INFO] Active WT_Tools.exe detected — closing gracefully...")
    try:
        subprocess.run(["taskkill", "/im", "WT_Tools.exe"], capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
        for _ in range(10):
            time.sleep(0.2)
            if not is_wt_tools_running():
                log("[OK] WT_Tools.exe closed gracefully.")
                return
        log("[WARN] Force-closing remaining WT_Tools.exe process tree...")
        subprocess.run(["taskkill", "/f", "/t", "/im", "WT_Tools.exe"], capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
        for _ in range(10):
            time.sleep(0.2)
            if not is_wt_tools_running():
                break
    except Exception as e:
        log(f"[WARN] Could not verify process stop: {e}")


# =============================================================================
# 3. FILE COPY (CHUNKED + SHA-256 + ATOMIC SWAP), SQLITE BACKUP & SHORTCUTS
# =============================================================================
def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def cleanup_old_exe_files(dest_dir: str, log: Callable[[str], None] = lambda m: None):
    for old_path in glob.glob(os.path.join(dest_dir, "WT_Tools_*.old")) + glob.glob(os.path.join(dest_dir, "WT_Tools.exe.tmp")):
        try:
            os.remove(old_path)
            log(f"[CLEAN] Removed stale file: {os.path.basename(old_path)}")
        except Exception:
            pass


def copy_exe_atomically(
    src_exe: str,
    dest_exe: str,
    progress_cb: Callable[[float], None] = lambda pct: None,
    log: Callable[[str], None] = lambda m: None,
) -> None:
    """
    Copies src_exe -> dest_exe.tmp in 1 MB chunks, verifies SHA-256, then atomically swaps.
    Handles SameFileError and file-lock rollback cleanly.
    """
    if os.path.exists(dest_exe):
        try:
            if os.path.samefile(src_exe, dest_exe):
                log("[INFO] Source and target WT_Tools.exe are identical — skipping self-copy.")
                progress_cb(1.0)
                return
        except Exception:
            pass

    dest_dir = os.path.dirname(dest_exe)
    tmp_exe = dest_exe + ".tmp"
    src_size = max(1, os.path.getsize(src_exe))

    src_hasher = hashlib.sha256()
    copied = 0
    with open(src_exe, "rb") as rf, open(tmp_exe, "wb") as wf:
        while True:
            buf = rf.read(1024 * 1024)
            if not buf:
                break
            wf.write(buf)
            src_hasher.update(buf)
            copied += len(buf)
            progress_cb(min(0.95, copied / src_size))

    src_digest = src_hasher.hexdigest()
    tmp_digest = sha256_file(tmp_exe)
    if src_digest != tmp_digest:
        try:
            os.remove(tmp_exe)
        except Exception:
            pass
        raise IOError("Copied executable failed SHA-256 integrity check.")

    old_backup = None
    try:
        os.replace(tmp_exe, dest_exe)
    except PermissionError:
        stop_running_wt_tools(log)
        time.sleep(0.4)
        try:
            os.replace(tmp_exe, dest_exe)
        except PermissionError:
            # Rename locked active binary to .old and schedule reboot cleanup
            old_backup = os.path.join(dest_dir, f"WT_Tools_{int(time.time())}.old")
            os.rename(dest_exe, old_backup)
            try:
                os.replace(tmp_exe, dest_exe)
            except Exception:
                # Rollback so user is never left without WT_Tools.exe!
                try:
                    os.rename(old_backup, dest_exe)
                except Exception:
                    pass
                raise
            try:
                ctypes.windll.kernel32.MoveFileExW(old_backup, None, MOVEFILE_DELAY_UNTIL_REBOOT)
                log(f"[INFO] Locked binary moved to {os.path.basename(old_backup)} (scheduled for removal on reboot).")
            except Exception:
                pass
    finally:
        if os.path.exists(tmp_exe):
            try:
                os.remove(tmp_exe)
            except Exception:
                pass

    progress_cb(1.0)
    log(f"[OK] Verified SHA-256 ({src_digest[:12]}...) and installed WT_Tools.exe.")


def inspect_sqlite_db(path: str) -> Tuple[bool, int, float]:
    """Returns (is_valid, bills_count, mtime)."""
    if not path or not os.path.isfile(path):
        return False, -1, 0.0
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        chk = c.execute("PRAGMA quick_check").fetchone()[0]
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        bills = c.execute("SELECT COUNT(*) FROM bills").fetchone()[0] if "bills" in tables else 0
        c.close()
        return (chk == "ok"), int(bills), os.path.getmtime(path)
    except Exception:
        return False, -1, 0.0


def sqlite_safe_backup(src_db: str, dst_db: str) -> int:
    """Crash-safe SQLite online backup (handles WAL cleanly) and returns verified bills count."""
    os.makedirs(os.path.dirname(dst_db), exist_ok=True)
    src = sqlite3.connect(src_db)
    dst = sqlite3.connect(dst_db)
    try:
        src.backup(dst)
        chk = dst.execute("PRAGMA quick_check").fetchone()[0]
        if chk != "ok":
            raise RuntimeError(f"Backup integrity check failed: {chk}")
        tables = {r[0] for r in dst.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        bills = dst.execute("SELECT COUNT(*) FROM bills").fetchone()[0] if "bills" in tables else 0
        return int(bills)
    finally:
        dst.close()
        src.close()


def prune_old_backups(backups_dir: str, prefix: str = "pre_upgrade_", keep: int = 10):
    try:
        files = sorted(glob.glob(os.path.join(backups_dir, f"{prefix}*.db")), key=os.path.getmtime, reverse=True)
        for old in files[keep:]:
            os.remove(old)
    except Exception:
        pass


def sync_and_protect_database(
    dest_dir: str,
    data_root: str,
    seed_db_src: Optional[str],
    existing_install_dir: str = "",
    storage_cfg_path: Optional[str] = None,
    log: Callable[[str], None] = lambda m: None,
) -> Dict[str, object]:
    """
    Single-Source-of-Truth database protection:
      1. Discovers any existing live DB across storage_location.json, old install dir,
         dest_dir, and default Documents\\Waseem_Traders\\Data.
      2. Picks the richest/newest valid live DB if multiple exist (resolving legacy split-brain).
      3. Creates a crash-safe sqlite3.backup() inside <data_root>\\Backups\\.
      4. Ensures canonical <data_root>\\Data\\manual_biller.db holds the authoritative live DB
         (or seeds it on a brand-new install).
      5. Writes %APPDATA%\\WT_Tools\\storage_location.json so WT_Tools.exe always uses <data_root>.
    """
    data_dir = os.path.join(data_root, "Data")
    backups_dir = os.path.join(data_root, "Backups")
    for sub in ("Data", "Invoices", "Recovery_Reports", "Exports", "Backups"):
        os.makedirs(os.path.join(data_root, sub), exist_ok=True)

    canonical_db = os.path.normpath(os.path.join(data_dir, "manual_biller.db"))

    # Discover all existing live candidate DBs
    probe_paths = [canonical_db]
    prev_custom = read_existing_data_dir(storage_cfg_path)
    if prev_custom:
        probe_paths.append(os.path.normpath(os.path.join(prev_custom, "Data", "manual_biller.db")))
    probe_paths.append(os.path.normpath(os.path.join(dest_dir, "manual_biller.db")))
    if existing_install_dir:
        probe_paths.append(os.path.normpath(os.path.join(existing_install_dir, "manual_biller.db")))
    default_docs_db = os.path.normpath(os.path.join(get_windows_documents_folder(), "Waseem_Traders", "Data", "manual_biller.db"))
    probe_paths.append(default_docs_db)

    seen = set()
    live_candidates: List[Tuple[int, float, str]] = []
    for p in probe_paths:
        key = os.path.normcase(p)
        if key in seen:
            continue
        seen.add(key)
        valid, bills, mtime = inspect_sqlite_db(p)
        if valid:
            live_candidates.append((bills, mtime, p))

    backup_path = ""
    verified_bills = 0
    action = "seeded"

    if live_candidates:
        # Sort by highest bill count first, then newest mtime
        live_candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
        best_bills, _, best_path = live_candidates[0]
        if len(live_candidates) > 1:
            log(f"[INFO] Multiple existing DBs detected; selected richest live DB ({best_bills:,} bills): {best_path}")
        else:
            log(f"[INFO] Existing live database detected ({best_bills:,} bills): {best_path}")

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(backups_dir, f"pre_upgrade_v{APP_VERSION}_{ts}.db")
        verified_bills = sqlite_safe_backup(best_path, backup_path)
        prune_old_backups(backups_dir)
        log(f"[OK] Crash-safe DB backup created ({verified_bills:,} bills): {backup_path}")

        if os.path.normcase(best_path) != os.path.normcase(canonical_db):
            verified_bills = sqlite_safe_backup(best_path, canonical_db)
            log(f"[OK] Synchronized live database to canonical location: {canonical_db}")
        else:
            log(f"[OK] Existing canonical database preserved intact: {canonical_db}")
        action = "preserved"
    elif seed_db_src and os.path.isfile(seed_db_src):
        verified_bills = sqlite_safe_backup(seed_db_src, canonical_db)
        log(f"[OK] Seeded initial database ({verified_bills:,} bills) to {canonical_db}")
        action = "seeded"
    else:
        log("[INFO] No seed DB found — WT Tools will initialize a fresh database on first launch.")
        action = "fresh"

    # Persist storage_location.json so WT_Tools.exe deterministically uses <data_root>
    cfg_path = storage_cfg_path or get_storage_config_file()
    os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "base_data_dir": os.path.normpath(data_root),
                "relocated_at": datetime.now().isoformat(),
                "configured_by": f"WT_Tools_Setup_{APP_VERSION}",
            },
            f,
            indent=2,
        )
    log(f"[OK] Bound WT Tools storage location -> {data_root}")

    return {
        "canonical_db": canonical_db,
        "backup_path": backup_path,
        "bills_count": verified_bills,
        "action": action,
    }


def create_shortcuts_batch(shortcuts: List[Dict[str, str]], log: Callable[[str], None] = lambda m: None) -> Tuple[bool, List[str]]:
    """
    Creates all Windows .lnk shortcuts in ONE PowerShell invocation using $env: variables
    (100% immune to apostrophes, spaces, $ signs, and command injection) and verifies files exist.
    """
    if not shortcuts:
        return True, []

    env = os.environ.copy()
    ps_lines = ["$ws = New-Object -ComObject WScript.Shell"]
    for idx, sc in enumerate(shortcuts):
        os.makedirs(os.path.dirname(sc["lnk_path"]), exist_ok=True)
        env[f"WT_LNK_{idx}"] = sc["lnk_path"]
        env[f"WT_TGT_{idx}"] = sc["target"]
        env[f"WT_DIR_{idx}"] = sc["work_dir"]
        env[f"WT_ICO_{idx}"] = f"{sc['icon_path']},0" if sc.get("icon_path") else ""
        env[f"WT_DSC_{idx}"] = sc.get("description", APP_DISPLAY_NAME)
        ps_lines.append(
            f"$s{idx} = $ws.CreateShortcut($env:WT_LNK_{idx}); "
            f"$s{idx}.TargetPath = $env:WT_TGT_{idx}; "
            f"$s{idx}.WorkingDirectory = $env:WT_DIR_{idx}; "
            f"$s{idx}.Description = $env:WT_DSC_{idx}; "
            f"if ($env:WT_ICO_{idx}) {{ $s{idx}.IconLocation = $env:WT_ICO_{idx} }}; "
            f"$s{idx}.Save()"
        )

    ps_script = "\n".join(ps_lines)
    errors: List[str] = []
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            env=env,
            capture_output=True,
            text=True,
            creationflags=CREATE_NO_WINDOW,
            timeout=30,
        )
        if res.returncode != 0 and res.stderr.strip():
            errors.append(res.stderr.strip())
    except Exception as e:
        errors.append(str(e))

    for sc in shortcuts:
        if os.path.isfile(sc["lnk_path"]):
            log(f"[OK] Created shortcut: {sc['lnk_path']}")
        else:
            msg = f"Shortcut was not created: {sc['lnk_path']}"
            errors.append(msg)
            log(f"[WARN] {msg}")

    return (len(errors) == 0), errors


def register_uninstall_entry(
    dest_dir: str,
    data_root: str,
    uninstall_exe: str,
    icon_path: str,
    machine_wide: bool = False,
    reg_subkey: str = UNINSTALL_REG_SUBKEY,
    log: Callable[[str], None] = lambda m: None,
) -> bool:
    if not winreg:
        return False
    hive = winreg.HKEY_LOCAL_MACHINE if (machine_wide and is_admin()) else winreg.HKEY_CURRENT_USER
    try:
        total_bytes = 0
        for root_p, _, files in os.walk(dest_dir):
            for fn in files:
                try:
                    total_bytes += os.path.getsize(os.path.join(root_p, fn))
                except Exception:
                    pass
        est_kb = max(1024, total_bytes // 1024)

        with winreg.CreateKeyEx(hive, reg_subkey, 0, winreg.KEY_WRITE) as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_DISPLAY_NAME)
            winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
            winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, APP_PUBLISHER)
            winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, f'"{icon_path}"')
            winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, os.path.normpath(dest_dir))
            winreg.SetValueEx(k, "DataLocation", 0, winreg.REG_SZ, os.path.normpath(data_root))
            winreg.SetValueEx(k, "InstallDate", 0, winreg.REG_SZ, datetime.now().strftime("%Y%m%d"))
            winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, int(est_kb))
            winreg.SetValueEx(k, "HelpTelephone", 0, winreg.REG_SZ, APP_PHONE)
            winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 0)
            winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{uninstall_exe}" --uninstall')
            winreg.SetValueEx(k, "QuietUninstallString", 0, winreg.REG_SZ, f'"{uninstall_exe}" --uninstall --silent --keep-data')
        scope_lbl = "HKLM (All Users)" if hive == winreg.HKEY_LOCAL_MACHINE else "HKCU (Current User)"
        log(f"[OK] Registered in Windows Installed Apps ({scope_lbl}).")
        return True
    except Exception as e:
        log(f"[WARN] Could not register in Windows Installed Apps: {e}")
        return False


def unregister_uninstall_entry(reg_subkey: str = UNINSTALL_REG_SUBKEY, log: Callable[[str], None] = lambda m: None):
    if not winreg:
        return
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            winreg.DeleteKey(hive, reg_subkey)
            log("[OK] Removed Windows Installed Apps registry entry.")
        except FileNotFoundError:
            pass
        except Exception as e:
            log(f"[WARN] Registry cleanup note: {e}")


def request_elevation_with_args(cli_args: List[str]) -> bool:
    """Re-launches Setup elevated via UAC, forwarding all user selections via list2cmdline."""
    try:
        if getattr(sys, "frozen", False):
            exe = sys.executable
            params = subprocess.list2cmdline(cli_args)
        else:
            exe = sys.executable
            params = subprocess.list2cmdline([os.path.abspath(__file__)] + cli_args)
        ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
        if ret and int(ret) > 32:
            sys.exit(0)
        return False
    except Exception:
        return False


def launch_unelevated(dest_exe: str, dest_dir: str):
    """
    Launches WT_Tools.exe at Medium integrity.
    If Setup is elevated (Admin), delegates to explorer.exe so Windows UIPI does NOT block
    HTML5 drag-and-drop from Windows Explorer into Recovery Formator!
    """
    try:
        if is_admin():
            subprocess.Popen(["explorer.exe", os.path.normpath(dest_exe)])
        else:
            subprocess.Popen([os.path.normpath(dest_exe)], cwd=os.path.normpath(dest_dir))
    except Exception:
        try:
            os.startfile(os.path.normpath(dest_exe))
        except Exception:
            pass


# =============================================================================
# 4. CORE INSTALL & UNINSTALL PIPELINES (SHARED BY GUI & SILENT CLI)
# =============================================================================
def run_install_pipeline(
    dest_dir: str,
    data_root: str,
    create_desktop: bool = True,
    create_start_menu: bool = True,
    curr_dir: Optional[str] = None,
    bundle_dir: Optional[str] = None,
    existing_install_dir: str = "",
    storage_cfg_path: Optional[str] = None,
    reg_subkey: str = UNINSTALL_REG_SUBKEY,
    register_arp: bool = True,
    desktop_override: Optional[str] = None,
    startmenu_override: Optional[str] = None,
    progress_cb: Callable[[int, str], None] = lambda p, s: None,
    log: Callable[[str], None] = lambda m: None,
) -> Dict[str, object]:
    c_dir, b_dir = (curr_dir, bundle_dir) if (curr_dir and bundle_dir) else get_base_dirs()

    # Step 0: Validate paths & payload BEFORE touching processes or directories!
    progress_cb(5, "Validating installation package & disk space...")
    exe_src, payload_source = resolve_payload_exe(c_dir, b_dir)
    if not exe_src:
        raise FileNotFoundError(
            "Could not locate WT_Tools.exe in the setup package or folder.\n"
            "Ensure you are using the complete WT_Tools_Setup.exe package."
        )
    log(f"[OK] Payload located ({payload_source}): {exe_src}")

    free_install = get_free_disk_mb(dest_dir)
    if free_install is not None and free_install < 120.0:
        raise IOError(f"Insufficient disk space on installation drive ({free_install:.0f} MB free, 120 MB required).")

    free_data = get_free_disk_mb(data_root)
    if free_data is not None and free_data < 80.0:
        raise IOError(f"Insufficient disk space on data drive ({free_data:.0f} MB free, 80 MB required).")

    # Step 1: Close running instances
    progress_cb(12, "Checking running WT Tools instances...")
    stop_running_wt_tools(log)

    # Step 2: Create destination directory & clean stale .old files
    progress_cb(18, "Preparing installation directory...")
    os.makedirs(dest_dir, exist_ok=True)
    cleanup_old_exe_files(dest_dir, log)

    # Step 3: Stage & atomically install WT_Tools.exe with chunked progress (20% -> 62%)
    progress_cb(20, "Installing WT Tools executable...")
    dest_exe = os.path.normpath(os.path.join(dest_dir, "WT_Tools.exe"))
    copy_exe_atomically(
        exe_src,
        dest_exe,
        progress_cb=lambda frac: progress_cb(int(20 + frac * 42), "Installing WT Tools executable..."),
        log=log,
    )

    # Step 4: Copy icon & optional configs
    progress_cb(66, "Installing application icon & configuration...")
    icon_src = resolve_icon_src(c_dir, b_dir)
    dest_icon = os.path.normpath(os.path.join(dest_dir, "app_icon.ico"))
    if icon_src:
        try:
            if not (os.path.exists(dest_icon) and os.path.samefile(icon_src, dest_icon)):
                shutil.copy2(icon_src, dest_icon)
            log(f"[OK] Installed icon: {dest_icon}")
        except Exception as e:
            log(f"[WARN] Icon copy note: {e}")

    data_sub = os.path.join(data_root, "Data")
    os.makedirs(data_sub, exist_ok=True)
    for cfg in ("admin_auth.json", "formator_config.json"):
        for src_try in (
            os.path.join(c_dir, cfg),
            os.path.join(c_dir, "wt tools", cfg),
            os.path.join(b_dir, "payload", cfg),
        ):
            if os.path.isfile(src_try):
                dest_cfg = os.path.join(data_sub, cfg)
                if not os.path.exists(dest_cfg):
                    try:
                        shutil.copy2(src_try, dest_cfg)
                        log(f"[OK] Seeded config: {cfg}")
                    except Exception:
                        pass
                break

    # Step 5: Unified Database Protection & Sync (Data Safe)
    progress_cb(72, "Protecting & synchronizing database...")
    seed_db_src = resolve_seed_db_src(c_dir, b_dir)
    db_result = sync_and_protect_database(
        dest_dir=dest_dir,
        data_root=data_root,
        seed_db_src=seed_db_src,
        existing_install_dir=existing_install_dir,
        storage_cfg_path=storage_cfg_path,
        log=log,
    )

    # Step 6: Install Uninstaller / Repair runner
    progress_cb(82, "Registering Uninstaller & Windows Installed Apps...")
    uninstall_exe = os.path.normpath(os.path.join(dest_dir, "Uninstall_WT_Tools.exe"))
    if getattr(sys, "frozen", False):
        try:
            if not (os.path.exists(uninstall_exe) and os.path.samefile(sys.executable, uninstall_exe)):
                shutil.copy2(sys.executable, uninstall_exe)
            log(f"[OK] Installed Repair/Uninstaller: {uninstall_exe}")
        except Exception as e:
            log(f"[WARN] Uninstaller copy note: {e}")
            uninstall_exe = dest_exe
    else:
        uninstall_exe = os.path.abspath(__file__)

    pf_dir = os.environ.get("ProgramFiles", r"C:\Program Files").lower()
    machine_wide = dest_dir.lower().startswith(pf_dir)
    target_icon = dest_icon if os.path.isfile(dest_icon) else dest_exe
    if register_arp:
        register_uninstall_entry(
            dest_dir=dest_dir,
            data_root=data_root,
            uninstall_exe=uninstall_exe,
            icon_path=target_icon,
            machine_wide=machine_wide,
            reg_subkey=reg_subkey,
            log=log,
        )

    # Step 7: Create Windows Shortcuts (Desktop & Start Menu) in a single safe PS call
    progress_cb(90, "Creating Windows shortcuts...")
    shortcuts_to_create: List[Dict[str, str]] = []
    desk_lnk = ""
    start_lnk = ""
    if create_desktop:
        desk_dir = desktop_override or get_windows_desktop_folder()
        desk_lnk = os.path.normpath(os.path.join(desk_dir, "WT Tools.lnk"))
        shortcuts_to_create.append({
            "lnk_path": desk_lnk,
            "target": dest_exe,
            "work_dir": dest_dir,
            "icon_path": target_icon,
            "description": f"{APP_DISPLAY_NAME} v{APP_VERSION}",
        })
    if create_start_menu:
        sm_base = startmenu_override or get_windows_startmenu_programs_folder(all_users=machine_wide)
        sm_folder = os.path.join(sm_base, "WT Tools")
        start_lnk = os.path.normpath(os.path.join(sm_folder, "WT Tools.lnk"))
        shortcuts_to_create.append({
            "lnk_path": start_lnk,
            "target": dest_exe,
            "work_dir": dest_dir,
            "icon_path": target_icon,
            "description": f"{APP_DISPLAY_NAME} v{APP_VERSION}",
        })

    sc_ok, sc_errors = create_shortcuts_batch(shortcuts_to_create, log=log)

    progress_cb(100, "Installation Complete!")
    return {
        "ok": True,
        "dest_dir": dest_dir,
        "dest_exe": dest_exe,
        "data_root": data_root,
        "canonical_db": db_result["canonical_db"],
        "backup_path": db_result["backup_path"],
        "bills_count": db_result["bills_count"],
        "db_action": db_result["action"],
        "payload_source": payload_source,
        "desktop_shortcut": desk_lnk if os.path.isfile(desk_lnk) else "",
        "start_shortcut": start_lnk if os.path.isfile(start_lnk) else "",
        "shortcut_warnings": sc_errors if not sc_ok else [],
    }


def _purge_wt_data_safely(data_root: str, log: Callable[[str], None] = lambda m: None) -> None:
    """
    Safely deletes ONLY WT Tools-owned files/subfolders inside data_root.
    Never calls shutil.rmtree() on data_root itself, making it impossible to wipe a drive
    or unrelated user folders even if DataLocation was previously set to e.g. D:\\ or Documents.
    """
    norm_root = os.path.normpath(data_root)
    if not norm_root or not os.path.isdir(norm_root):
        return

    if is_protected_system_or_root_path(norm_root):
        log(f"[SAFEGUARD] Protected or root path detected ({norm_root}) — skipping folder tree deletion; removing only verified WT Tools DB/backup files.")
        data_sub = os.path.join(norm_root, "Data")
        if os.path.isdir(data_sub):
            for fname in ("manual_biller.db", "manual_biller.db-wal", "manual_biller.db-shm", "admin_auth.json", "formator_config.json"):
                fp = os.path.join(data_sub, fname)
                if os.path.isfile(fp):
                    try:
                        os.remove(fp)
                        log(f"[OK] Removed {fp}")
                    except Exception:
                        pass
            for sub in ("autopilot", "logs"):
                sp = os.path.join(data_sub, sub)
                if os.path.isdir(sp):
                    shutil.rmtree(sp, ignore_errors=True)
            try:
                if not os.listdir(data_sub):
                    os.rmdir(data_sub)
            except Exception:
                pass
        backups_sub = os.path.join(norm_root, "Backups")
        if os.path.isdir(backups_sub):
            for pattern in ("pre_upgrade_*.db", "manual_biller_backup_*.db"):
                for bf in glob.glob(os.path.join(backups_sub, pattern)):
                    try:
                        os.remove(bf)
                    except Exception:
                        pass
            try:
                if not os.listdir(backups_sub):
                    os.rmdir(backups_sub)
            except Exception:
                pass
        return

    # Dedicated WT Tools data folder: delete ONLY known WT Tools subdirectories & files
    for sub in WT_DATA_SUBDIRS:
        sub_path = os.path.join(norm_root, sub)
        if os.path.isdir(sub_path):
            shutil.rmtree(sub_path, ignore_errors=True)
            log(f"[OK] Deleted WT Tools folder: {sub_path}")

    for fname in WT_DATA_FILES:
        fpath = os.path.join(norm_root, fname)
        if os.path.isfile(fpath):
            try:
                os.remove(fpath)
                log(f"[OK] Removed file: {fpath}")
            except Exception:
                pass

    # Remove parent data_root ONLY if it is now completely empty
    try:
        if os.path.isdir(norm_root) and not os.listdir(norm_root):
            os.rmdir(norm_root)
            log(f"[OK] Removed empty data folder: {norm_root}")
        elif os.path.isdir(norm_root):
            log(f"[SAFEGUARD] Preserved non-WT files remaining inside: {norm_root}")
    except Exception:
        pass


def run_uninstall_pipeline(
    dest_dir: str,
    data_root: str = "",
    keep_data: bool = True,
    storage_cfg_path: Optional[str] = None,
    reg_subkey: str = UNINSTALL_REG_SUBKEY,
    desktop_override: Optional[str] = None,
    startmenu_override: Optional[str] = None,
    progress_cb: Callable[[int, str], None] = lambda p, s: None,
    log: Callable[[str], None] = lambda m: None,
) -> Dict[str, object]:
    progress_cb(10, "Closing running WT Tools instances...")
    stop_running_wt_tools(log)

    # Remove Desktop & Start Menu shortcuts
    progress_cb(30, "Removing Windows shortcuts...")
    desk_dir = desktop_override or get_windows_desktop_folder()
    desk_lnk = os.path.join(desk_dir, "WT Tools.lnk")
    if os.path.isfile(desk_lnk):
        try:
            os.remove(desk_lnk)
            log(f"[OK] Removed Desktop shortcut: {desk_lnk}")
        except Exception as e:
            log(f"[WARN] Could not remove Desktop shortcut: {e}")

    sm_dirs = [startmenu_override] if startmenu_override else [
        get_windows_startmenu_programs_folder(all_users=False),
        get_windows_startmenu_programs_folder(all_users=True),
    ]
    for sm in sm_dirs:
        if not sm:
            continue
        sm_folder = os.path.join(sm, "WT Tools")
        if os.path.isdir(sm_folder):
            try:
                shutil.rmtree(sm_folder, ignore_errors=True)
                log(f"[OK] Removed Start Menu folder: {sm_folder}")
            except Exception as e:
                log(f"[WARN] Could not remove Start Menu folder: {e}")

    # Remove application files in dest_dir (preserving any legacy DB if keep_data=True)
    progress_cb(55, "Removing WT Tools program files...")
    if dest_dir and os.path.isdir(dest_dir):
        for name in ("WT_Tools.exe", "app_icon.ico", "Uninstall_WT_Tools.exe"):
            fpath = os.path.join(dest_dir, name)
            if os.path.isfile(fpath):
                try:
                    os.remove(fpath)
                    log(f"[OK] Removed {name}")
                except Exception:
                    try:
                        ctypes.windll.kernel32.MoveFileExW(fpath, None, MOVEFILE_DELAY_UNTIL_REBOOT)
                    except Exception:
                        pass
        cleanup_old_exe_files(dest_dir, log)
        try:
            if not is_protected_system_or_root_path(dest_dir) and not os.listdir(dest_dir):
                os.rmdir(dest_dir)
                log(f"[OK] Removed empty install directory: {dest_dir}")
        except Exception:
            pass

    # Handle Data Folder (targeted & drive-safe)
    progress_cb(75, "Checking business data & invoices...")
    if keep_data:
        log(f"[OK] Preserved bills database, invoices & backups in: {data_root or '(default Documents)'}")
    else:
        if data_root and os.path.isdir(data_root):
            _purge_wt_data_safely(data_root, log=log)
        cfg_path = storage_cfg_path or get_storage_config_file()
        if os.path.isfile(cfg_path):
            try:
                os.remove(cfg_path)
            except Exception:
                pass

    # Remove Installed Apps Registry entry
    progress_cb(90, "Cleaning Windows Installed Apps registry...")
    unregister_uninstall_entry(reg_subkey=reg_subkey, log=log)

    progress_cb(100, "Uninstallation Complete!")
    return {"ok": True, "dest_dir": dest_dir, "data_root": data_root, "data_preserved": keep_data}


def maybe_relaunch_uninstaller_from_temp(dest_dir: str, args: argparse.Namespace) -> bool:
    """
    If Uninstall_WT_Tools.exe is running from inside dest_dir, copy it to %TEMP% and re-launch
    so dest_dir can be cleanly deleted without file-lock conflicts.
    """
    if not getattr(sys, "frozen", False):
        return False
    exe_dir = os.path.normcase(os.path.dirname(os.path.abspath(sys.executable)))
    target_dir = os.path.normcase(os.path.abspath(dest_dir))
    if exe_dir != target_dir:
        return False

    tmp_runner = os.path.join(tempfile.gettempdir(), "WT_Tools_Uninstall_Runner.exe")
    try:
        shutil.copy2(sys.executable, tmp_runner)
        fwd = ["--uninstall", "--uninstall-target", dest_dir]
        if args.data_dir:
            fwd += ["--data-dir", args.data_dir]
        if args.silent:
            fwd.append("--silent")
        if args.purge_data:
            fwd.append("--purge-data")
        else:
            fwd.append("--keep-data")
        subprocess.Popen([tmp_runner] + fwd)
        return True
    except Exception:
        return False


# =============================================================================
# 5. MODERN 3-VIEW DPI-AWARE TKINTER SETUP & UNINSTALL WIZARD
# =============================================================================
def run_gui_wizard(args: argparse.Namespace):
    enable_dpi_awareness()
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk

    # Close PyInstaller native splash if present
    try:
        import pyi_splash
        pyi_splash.close()
    except Exception:
        pass

    curr_dir, bundle_dir = get_base_dirs()
    existing = detect_existing_installation()

    # Check if running in Uninstall mode
    if args.uninstall:
        target_dir = args.uninstall_target or args.dir or existing.get("install_dir") or get_default_install_dir()
        if maybe_relaunch_uninstaller_from_temp(target_dir, args):
            return
        data_dir = args.data_dir or read_existing_data_dir() or existing.get("data_dir") or get_default_data_dir()[0]
        _launch_uninstall_gui(
            tk, ttk, messagebox, scrolledtext, simpledialog,
            target_dir, data_dir, curr_dir, bundle_dir, initial_purge=bool(args.purge_data)
        )
        return

    class WTToolsSetupWizard(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title(f"{APP_NAME} v{APP_VERSION} - Setup Wizard")
            self.configure(bg="#0F172A")
            self.minsize(680, 580)
            self.resizable(True, True)

            self.curr_dir = curr_dir
            self.bundle_dir = bundle_dir
            self.existing = existing
            self._busy = False
            self._queue: queue.Queue = queue.Queue()
            self._summary: Dict[str, object] = {}

            icon_path = resolve_icon_src(self.curr_dir, self.bundle_dir)
            if icon_path:
                try:
                    self.iconbitmap(icon_path)
                except Exception:
                    pass

            # Determine initial Install Dir & Data Dir (honoring CLI args from elevation!)
            init_install = args.dir or existing.get("install_dir") or get_default_install_dir()
            default_data, has_custom_data = get_default_data_dir()
            init_data = args.data_dir or existing.get("data_dir") or default_data

            self.install_dir_var = tk.StringVar(value=init_install)
            self.data_dir_var = tk.StringVar(value=init_data)
            self.has_custom_data = has_custom_data
            self.desktop_var = tk.BooleanVar(value=not args.no_desktop)
            self.startmenu_var = tk.BooleanVar(value=not args.no_startmenu)
            self.launch_var = tk.BooleanVar(value=not args.no_launch)

            # Determine mode: INSTALL / UPGRADE / REPAIR
            self.mode = "INSTALL"
            if existing["installed"]:
                cur_v = parse_version_tuple(existing["version"])
                new_v = parse_version_tuple(APP_VERSION)
                if cur_v < new_v:
                    self.mode = "UPGRADE"
                elif cur_v == new_v:
                    self.mode = "REPAIR"
                else:
                    self.mode = "DOWNGRADE"

            self.payload_path, self.payload_source = resolve_payload_exe(self.curr_dir, self.bundle_dir)
            self.wv2_ok, self.wv2_ver = detect_webview2_runtime()
            self.app_running = is_wt_tools_running()

            self._setup_styles()
            self._build_layout()
            self.protocol("WM_DELETE_WINDOW", self._on_close)

            # Center window cleanly
            self.update_idletasks()
            w = max(700, self.winfo_reqwidth() + 20)
            h = max(610, self.winfo_reqheight() + 20)
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            self.geometry(f"{w}x{h}+{max(0, (sw - w)//2)}+{max(0, (sh - h)//2)}")

            if args.auto_install:
                self.after(250, self.start_install)

        def _setup_styles(self):
            style = ttk.Style(self)
            try:
                style.theme_use("clam")
            except Exception:
                pass
            style.configure(
                "WT.Horizontal.TProgressbar",
                troughcolor="#1E293B",
                background="#2563EB",
                bordercolor="#1E293B",
                lightcolor="#38BDF8",
                darkcolor="#1D4ED8",
                thickness=14,
            )

        def _build_layout(self):
            # --- Top Header Banner ---
            header = tk.Frame(self, bg="#1E293B", padx=24, pady=16)
            header.pack(fill="x", side="top")

            top_row = tk.Frame(header, bg="#1E293B")
            top_row.pack(fill="x")
            tk.Label(
                top_row, text=f"{APP_NAME} v{APP_VERSION}",
                font=("Segoe UI", 19, "bold"), fg="#38BDF8", bg="#1E293B"
            ).pack(side="left")

            mode_colors = {
                "INSTALL": ("#0EA5E9", "Fresh Install"),
                "UPGRADE": ("#10B981", f"Upgrade v{self.existing['version']} -> v{APP_VERSION}"),
                "REPAIR": ("#F59E0B", f"Repair / Reinstall v{APP_VERSION}"),
                "DOWNGRADE": ("#EF4444", f"Installed v{self.existing['version']}"),
            }
            badge_bg, badge_txt = mode_colors[self.mode]
            tk.Label(
                top_row, text=f"  {badge_txt}  ",
                font=("Segoe UI", 9, "bold"), fg="#0F172A", bg=badge_bg, padx=6, pady=2
            ).pack(side="right", pady=4)

            tk.Label(
                header,
                text="Waseem Traders Tanda — Distribution POS, Invoicing & Recovery Formator Setup",
                font=("Segoe UI", 10), fg="#94A3B8", bg="#1E293B"
            ).pack(anchor="w", pady=(4, 0))

            # --- Content Stack (View 1: Configure | View 2: Progress | View 3: Summary) ---
            self.content_holder = tk.Frame(self, bg="#0F172A", padx=24, pady=14)
            self.content_holder.pack(fill="both", expand=True)

            self.view_configure = tk.Frame(self.content_holder, bg="#0F172A")
            self.view_progress = tk.Frame(self.content_holder, bg="#0F172A")
            self.view_summary = tk.Frame(self.content_holder, bg="#0F172A")

            self._build_configure_view()
            self._build_progress_view()
            self._build_summary_view()

            # --- Footer Action Bar ---
            self.footer = tk.Frame(self, bg="#1E293B", padx=24, pady=12)
            self.footer.pack(fill="x", side="bottom")

            self.btn_secondary = tk.Button(
                self.footer, text="Cancel", command=self._on_close,
                bg="#334155", fg="#E2E8F0", activebackground="#475569",
                font=("Segoe UI", 10), relief="flat", padx=16, pady=7, cursor="hand2"
            )
            self.btn_secondary.pack(side="left")

            if self.existing["installed"]:
                self.btn_uninstall_link = tk.Button(
                    self.footer, text="Uninstall...", command=self._switch_to_uninstall,
                    bg="#1E293B", fg="#F87171", activebackground="#334155",
                    font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=7, cursor="hand2"
                )
                self.btn_uninstall_link.pack(side="left", padx=(10, 0))
            else:
                self.btn_uninstall_link = None

            cta_label = {
                "INSTALL": f"Install WT Tools v{APP_VERSION}",
                "UPGRADE": f"Upgrade to v{APP_VERSION} (Data Safe)",
                "REPAIR": f"Repair / Reinstall v{APP_VERSION}",
                "DOWNGRADE": f"Install v{APP_VERSION}",
            }[self.mode]

            self.btn_primary = tk.Button(
                self.footer, text=cta_label, command=self.start_install,
                bg="#2563EB", fg="white", activebackground="#1D4ED8",
                font=("Segoe UI", 10, "bold"), relief="flat", padx=20, pady=7, cursor="hand2"
            )
            self.btn_primary.pack(side="right")

            self._show_view(self.view_configure)

        def _build_configure_view(self):
            f = self.view_configure

            # Status Pills Row (Payload + WebView2 + Running Notice)
            pills = tk.Frame(f, bg="#0F172A")
            pills.pack(fill="x", pady=(0, 10))

            p_bg = "#064E3B" if self.payload_path else "#7F1D1D"
            p_fg = "#6EE7B7" if self.payload_path else "#FCA5A5"
            tk.Label(
                pills, text=f"Package: {self.payload_source}",
                font=("Segoe UI", 9, "bold"), bg=p_bg, fg=p_fg, padx=10, pady=4
            ).pack(side="left", padx=(0, 8))

            if self.wv2_ok:
                tk.Label(
                    pills, text=f"WebView2 Runtime Ready (v{self.wv2_ver})",
                    font=("Segoe UI", 9, "bold"), bg="#064E3B", fg="#6EE7B7", padx=10, pady=4
                ).pack(side="left")
            else:
                tk.Label(
                    pills, text="WebView2 Runtime Missing",
                    font=("Segoe UI", 9, "bold"), bg="#78350F", fg="#FDE68A", padx=10, pady=4
                ).pack(side="left", padx=(0, 8))
                tk.Button(
                    pills, text="Install WebView2", command=self._install_webview2,
                    bg="#D97706", fg="white", font=("Segoe UI", 9, "bold"),
                    relief="flat", padx=10, pady=3, cursor="hand2"
                ).pack(side="left")

            if self.app_running:
                tk.Label(
                    f,
                    text="Note: WT Tools is currently running and will be closed gracefully before updating.",
                    font=("Segoe UI", 9), fg="#FBBF24", bg="#1E293B", padx=10, pady=6, anchor="w"
                ).pack(fill="x", pady=(0, 10))

            # 1. Installation Folder Card
            card1 = tk.Frame(f, bg="#1E293B", padx=14, pady=12)
            card1.pack(fill="x", pady=(0, 10))

            h1 = tk.Frame(card1, bg="#1E293B")
            h1.pack(fill="x")
            tk.Label(h1, text="Application Install Directory", font=("Segoe UI", 10, "bold"), fg="#F8FAFC", bg="#1E293B").pack(side="left")
            self.lbl_install_space = tk.Label(h1, text="", font=("Segoe UI", 9), fg="#94A3B8", bg="#1E293B")
            self.lbl_install_space.pack(side="right")

            r1 = tk.Frame(card1, bg="#1E293B")
            r1.pack(fill="x", pady=(6, 0))
            tk.Entry(
                r1, textvariable=self.install_dir_var,
                font=("Segoe UI", 10), bg="#0F172A", fg="#F8FAFC",
                insertbackground="white", relief="flat", bd=6
            ).pack(side="left", fill="x", expand=True)
            tk.Button(
                r1, text="Browse...", command=self._browse_install_dir,
                bg="#334155", fg="white", activebackground="#475569",
                font=("Segoe UI", 9), relief="flat", padx=12, pady=5, cursor="hand2"
            ).pack(side="right", padx=(8, 0))

            # 2. Data & Invoices Storage Folder Card
            card2 = tk.Frame(f, bg="#1E293B", padx=14, pady=12)
            card2.pack(fill="x", pady=(0, 10))

            h2 = tk.Frame(card2, bg="#1E293B")
            h2.pack(fill="x")
            data_title = "Bills Database & Invoices Folder (Preserved)" if self.has_custom_data else "Bills Database & Invoices Folder"
            tk.Label(h2, text=data_title, font=("Segoe UI", 10, "bold"), fg="#F8FAFC", bg="#1E293B").pack(side="left")
            self.lbl_data_space = tk.Label(h2, text="", font=("Segoe UI", 9), fg="#94A3B8", bg="#1E293B")
            self.lbl_data_space.pack(side="right")

            r2 = tk.Frame(card2, bg="#1E293B")
            r2.pack(fill="x", pady=(6, 0))
            tk.Entry(
                r2, textvariable=self.data_dir_var,
                font=("Segoe UI", 10), bg="#0F172A", fg="#F8FAFC",
                insertbackground="white", relief="flat", bd=6
            ).pack(side="left", fill="x", expand=True)
            tk.Button(
                r2, text="Browse...", command=self._browse_data_dir,
                bg="#334155", fg="white", activebackground="#475569",
                font=("Segoe UI", 9), relief="flat", padx=12, pady=5, cursor="hand2"
            ).pack(side="right", padx=(8, 0))

            tk.Label(
                card2,
                text="Stores manual_biller.db, Invoices PDFs, Recovery Reports & Backups. Existing bills are backed up and never overwritten.",
                font=("Segoe UI", 9), fg="#94A3B8", bg="#1E293B", anchor="w"
            ).pack(fill="x", pady=(5, 0))

            # 3. Options
            opts = tk.Frame(f, bg="#0F172A")
            opts.pack(fill="x", pady=(4, 0))
            for text, var in (
                ("Create Desktop shortcut (WT Tools)", self.desktop_var),
                ("Add WT Tools to Windows Start Menu", self.startmenu_var),
                ("Launch WT Tools after setup completes", self.launch_var),
            ):
                tk.Checkbutton(
                    opts, text=text, variable=var,
                    bg="#0F172A", fg="#E2E8F0", selectcolor="#1E293B",
                    activebackground="#0F172A", activeforeground="white",
                    font=("Segoe UI", 10)
                ).pack(anchor="w", pady=2)

            self._refresh_disk_labels()
            self.install_dir_var.trace_add("write", lambda *_: self._refresh_disk_labels())
            self.data_dir_var.trace_add("write", lambda *_: self._refresh_disk_labels())

        def _build_progress_view(self):
            f = self.view_progress
            self.lbl_progress_step = tk.Label(
                f, text="Preparing installation...",
                font=("Segoe UI", 11, "bold"), fg="#F8FAFC", bg="#0F172A", anchor="w"
            )
            self.lbl_progress_step.pack(fill="x", pady=(4, 8))

            self.prog_bar = ttk.Progressbar(
                f, orient="horizontal", mode="determinate", style="WT.Horizontal.TProgressbar"
            )
            self.prog_bar.pack(fill="x", pady=(0, 12))

            tk.Label(f, text="Live Installation Log:", font=("Segoe UI", 9, "bold"), fg="#94A3B8", bg="#0F172A", anchor="w").pack(fill="x")
            self.log_box = scrolledtext.ScrolledText(
                f, height=14, font=("Consolas", 9),
                bg="#020617", fg="#CBD5E1", insertbackground="white",
                relief="flat", bd=8, state="disabled"
            )
            self.log_box.pack(fill="both", expand=True, pady=(4, 0))

        def _build_summary_view(self):
            f = self.view_summary
            tk.Label(
                f, text=f"{APP_NAME} v{APP_VERSION} is Ready!",
                font=("Segoe UI", 15, "bold"), fg="#34D399", bg="#0F172A", anchor="w"
            ).pack(fill="x", pady=(4, 8))

            self.summary_frame = tk.Frame(f, bg="#1E293B", padx=16, pady=14)
            self.summary_frame.pack(fill="both", expand=True)

            tk.Checkbutton(
                f, text="Launch WT Tools now", variable=self.launch_var,
                bg="#0F172A", fg="#E2E8F0", selectcolor="#1E293B",
                activebackground="#0F172A", activeforeground="white",
                font=("Segoe UI", 10, "bold")
            ).pack(anchor="w", pady=(10, 0))

        def _show_view(self, view):
            for v in (self.view_configure, self.view_progress, self.view_summary):
                v.pack_forget()
            view.pack(fill="both", expand=True)

        def _refresh_disk_labels(self):
            fi = get_free_disk_mb(self.install_dir_var.get())
            fd = get_free_disk_mb(self.data_dir_var.get())
            self.lbl_install_space.config(text=f"Free: {fi:,.0f} MB" if fi is not None else "")
            self.lbl_data_space.config(text=f"Free: {fd:,.0f} MB" if fd is not None else "")

        def _browse_install_dir(self):
            cur = self.install_dir_var.get().strip()
            init = cur if os.path.isdir(cur) else os.path.dirname(cur)
            if not os.path.isdir(init):
                init = os.path.expanduser("~")
            chosen = filedialog.askdirectory(initialdir=init, title="Select WT Tools Install Folder")
            if chosen:
                norm = normalize_dest_dir(chosen)
                if norm:
                    self.install_dir_var.set(norm)

        def _browse_data_dir(self):
            cur = self.data_dir_var.get().strip()
            init = cur if os.path.isdir(cur) else os.path.dirname(cur)
            if not os.path.isdir(init):
                init = get_windows_documents_folder()
            chosen = filedialog.askdirectory(initialdir=init, title="Select Data & Invoices Storage Folder")
            if chosen:
                norm, err = validate_data_dir(chosen)
                if not err:
                    self.data_dir_var.set(norm)

        def _install_webview2(self):
            ans = messagebox.askyesno(
                "Install Microsoft Edge WebView2 Runtime",
                "WT Tools requires Microsoft Edge WebView2 Runtime to display its desktop interface.\n\n"
                "Download and run the official Microsoft Evergreen WebView2 installer now?"
            )
            if not ans:
                return
            try:
                tmp_wv = os.path.join(tempfile.gettempdir(), "MicrosoftEdgeWebview2Setup.exe")
                urllib.request.urlretrieve(WEBVIEW2_BOOTSTRAPPER_URL, tmp_wv)
                subprocess.Popen([tmp_wv, "/install"])
                messagebox.showinfo(
                    "WebView2 Installer Started",
                    "The Microsoft WebView2 installer has been launched. Wait for it to finish, then continue WT Tools Setup."
                )
            except Exception:
                webbrowser.open(WEBVIEW2_BOOTSTRAPPER_URL)

        def _switch_to_uninstall(self):
            if self._busy:
                return
            from tkinter import simpledialog
            self.destroy()
            _launch_uninstall_gui(
                tk, ttk, messagebox, scrolledtext, simpledialog,
                self.existing.get("install_dir") or self.install_dir_var.get(),
                read_existing_data_dir() or self.existing.get("data_dir") or self.data_dir_var.get(),
                self.curr_dir, self.bundle_dir
            )

        def _append_log(self, msg: str):
            self.log_box.config(state="normal")
            self.log_box.insert("end", msg + "\n")
            self.log_box.see("end")
            self.log_box.config(state="disabled")

        def _on_close(self):
            if self._busy:
                messagebox.showwarning("Installation in Progress", "Please wait until WT Tools installation finishes.")
                return
            self.destroy()

        def start_install(self):
            dest_dir = normalize_dest_dir(self.install_dir_var.get())
            if not dest_dir:
                messagebox.showerror(
                    "Invalid Install Folder",
                    "Please enter a valid absolute installation path on an existing drive (e.g. C:\\Users\\...\\WT Tools or D:\\WT Tools)."
                )
                return
            self.install_dir_var.set(dest_dir)

            data_root, data_err = validate_data_dir(self.data_dir_var.get())
            if data_err:
                messagebox.showerror("Invalid Data Folder", data_err)
                return
            self.data_dir_var.set(data_root)

            # Check write permissions BEFORE starting worker; elevate on demand ONLY if needed!
            if (not check_dir_writable(dest_dir) or not check_dir_writable(data_root)) and not is_admin():
                ans = messagebox.askyesno(
                    "Administrator Permission Required",
                    f"Writing to:\n  {dest_dir}\n\nrequires Administrator privileges.\n\nRestart Setup as Administrator with your selected paths?"
                )
                if ans:
                    fwd = ["--dir", dest_dir, "--data-dir", data_root, "--auto-install"]
                    if not self.desktop_var.get():
                        fwd.append("--no-desktop")
                    if not self.startmenu_var.get():
                        fwd.append("--no-startmenu")
                    if not self.launch_var.get():
                        fwd.append("--no-launch")
                    ok = request_elevation_with_args(fwd)
                    if not ok:
                        messagebox.showinfo("Elevation Cancelled", "Administrator permission was cancelled. You can choose a user folder like %LOCALAPPDATA%\\Programs\\WT Tools without Admin rights.")
                return

            self._busy = True
            self._show_view(self.view_progress)
            self.btn_primary.config(state="disabled", text="Installing...")
            self.btn_secondary.config(state="disabled")
            if self.btn_uninstall_link:
                self.btn_uninstall_link.config(state="disabled")

            def worker():
                try:
                    result = run_install_pipeline(
                        dest_dir=dest_dir,
                        data_root=data_root,
                        create_desktop=self.desktop_var.get(),
                        create_start_menu=self.startmenu_var.get(),
                        curr_dir=self.curr_dir,
                        bundle_dir=self.bundle_dir,
                        existing_install_dir=self.existing.get("install_dir", ""),
                        progress_cb=lambda pct, step: self._queue.put(("progress", pct, step)),
                        log=lambda line: self._queue.put(("log", line)),
                    )
                    self._queue.put(("done", result))
                except Exception as exc:
                    self._queue.put(("error", str(exc)))

            threading.Thread(target=worker, daemon=True).start()
            self.after(50, self._poll_queue)

        def _poll_queue(self):
            try:
                while True:
                    ev = self._queue.get_nowait()
                    kind = ev[0]
                    if kind == "progress":
                        _, pct, step = ev
                        self.prog_bar["value"] = pct
                        self.lbl_progress_step.config(text=f"{step} ({pct}%)")
                    elif kind == "log":
                        self._append_log(ev[1])
                    elif kind == "done":
                        self._busy = False
                        self._summary = ev[1]
                        self._populate_summary()
                        return
                    elif kind == "error":
                        self._busy = False
                        self._append_log(f"[ERROR] {ev[1]}")
                        self.btn_primary.config(state="normal", text="Retry Install")
                        self.btn_secondary.config(state="normal")
                        messagebox.showerror("Installation Failed", f"Setup encountered an error:\n\n{ev[1]}")
                        return
            except queue.Empty:
                pass
            if self._busy:
                self.after(50, self._poll_queue)

        def _populate_summary(self):
            for w in self.summary_frame.winfo_children():
                w.destroy()

            s = self._summary
            rows = [
                ("Application Folder:", str(s.get("dest_dir", "")), str(s.get("dest_dir", ""))),
                ("Data & Invoices Folder:", str(s.get("data_root", "")), str(s.get("data_root", ""))),
                ("Bills Verified in Database:", f"{int(s.get('bills_count', 0)):,} bills ({s.get('db_action', '')})", ""),
            ]
            if s.get("backup_path"):
                rows.append(("Pre-Upgrade Safety Backup:", str(s["backup_path"]), os.path.dirname(str(s["backup_path"]))))

            for label, val, open_path in rows:
                row = tk.Frame(self.summary_frame, bg="#1E293B")
                row.pack(fill="x", pady=5)
                tk.Label(row, text=label, font=("Segoe UI", 9, "bold"), fg="#94A3B8", bg="#1E293B", anchor="w").pack(fill="x")
                val_row = tk.Frame(row, bg="#1E293B")
                val_row.pack(fill="x")
                tk.Label(val_row, text=val, font=("Segoe UI", 10), fg="#F8FAFC", bg="#1E293B", anchor="w", wraplength=520, justify="left").pack(side="left", fill="x", expand=True)
                if open_path and os.path.exists(open_path):
                    tk.Button(
                        val_row, text="Open", command=lambda p=open_path: os.startfile(p),
                        bg="#334155", fg="#38BDF8", font=("Segoe UI", 9, "bold"),
                        relief="flat", padx=10, pady=2, cursor="hand2"
                    ).pack(side="right", padx=(8, 0))

            if s.get("shortcut_warnings"):
                tk.Label(
                    self.summary_frame,
                    text="Shortcut Warning: " + "; ".join(s["shortcut_warnings"]),
                    font=("Segoe UI", 9), fg="#FBBF24", bg="#1E293B", wraplength=580, justify="left"
                ).pack(anchor="w", pady=(8, 0))

            self._show_view(self.view_summary)
            self.btn_secondary.pack_forget()
            if self.btn_uninstall_link:
                self.btn_uninstall_link.pack_forget()
            self.btn_primary.config(state="normal", text="Finish", bg="#10B981", activebackground="#059669", command=self._finish)

        def _finish(self):
            dest_exe = str(self._summary.get("dest_exe", ""))
            dest_dir = str(self._summary.get("dest_dir", ""))
            do_launch = self.launch_var.get()
            self.destroy()
            if do_launch and dest_exe and os.path.isfile(dest_exe):
                launch_unelevated(dest_exe, dest_dir)

    app = WTToolsSetupWizard()
    app.mainloop()


def _launch_uninstall_gui(
    tk,
    ttk,
    messagebox,
    scrolledtext,
    simpledialog,
    dest_dir: str,
    data_dir: str,
    curr_dir: str,
    bundle_dir: str,
    initial_purge: bool = False,
):
    class WTToolsUninstaller(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title(f"Uninstall {APP_NAME}")
            self.configure(bg="#0F172A")
            self.minsize(640, 500)
            self._busy = False
            self._queue: queue.Queue = queue.Queue()
            # Safe by default: opt-in deletion is UNCHECKED!
            self.delete_data_var = tk.BooleanVar(value=bool(initial_purge))

            icon_path = resolve_icon_src(curr_dir, bundle_dir)
            if icon_path:
                try:
                    self.iconbitmap(icon_path)
                except Exception:
                    pass

            header = tk.Frame(self, bg="#1E293B", padx=24, pady=16)
            header.pack(fill="x")
            tk.Label(header, text=f"Uninstall {APP_NAME}", font=("Segoe UI", 18, "bold"), fg="#F87171", bg="#1E293B").pack(anchor="w")
            tk.Label(header, text="Safely remove WT Tools application files & shortcuts", font=("Segoe UI", 10), fg="#94A3B8", bg="#1E293B").pack(anchor="w")

            body = tk.Frame(self, bg="#0F172A", padx=24, pady=16)
            body.pack(fill="both", expand=True)

            tk.Label(
                body, text=f"Program Folder: {dest_dir}",
                font=("Segoe UI", 10), fg="#E2E8F0", bg="#0F172A",
                anchor="w", wraplength=580, justify="left"
            ).pack(fill="x", pady=(0, 6))
            tk.Label(
                body, text=f"Data & Invoices Folder: {data_dir}",
                font=("Segoe UI", 10), fg="#94A3B8", bg="#0F172A",
                anchor="w", wraplength=580, justify="left"
            ).pack(fill="x", pady=(0, 12))

            tk.Checkbutton(
                body,
                text="Also permanently delete WT Tools database, invoices & backups",
                variable=self.delete_data_var,
                command=self._refresh_delete_notice,
                bg="#1E293B", fg="#FCA5A5", selectcolor="#7F1D1D",
                activebackground="#1E293B", activeforeground="#FECACA",
                font=("Segoe UI", 10, "bold"), padx=10, pady=8, anchor="w"
            ).pack(fill="x", pady=(0, 6))

            self.lbl_data_notice = tk.Label(
                body, text="", font=("Segoe UI", 9),
                bg="#0F172A", fg="#6EE7B7", anchor="w", wraplength=580, justify="left", pady=4
            )
            self.lbl_data_notice.pack(fill="x", pady=(0, 10))
            self._refresh_delete_notice()

            self.prog = ttk.Progressbar(body, orient="horizontal", mode="determinate")
            self.prog.pack(fill="x", pady=(0, 8))
            self.log_box = scrolledtext.ScrolledText(body, height=8, font=("Consolas", 9), bg="#020617", fg="#CBD5E1", relief="flat", state="disabled")
            self.log_box.pack(fill="both", expand=True)

            footer = tk.Frame(self, bg="#1E293B", padx=24, pady=12)
            footer.pack(fill="x", side="bottom")
            self.btn_cancel = tk.Button(footer, text="Cancel", command=self.destroy, bg="#334155", fg="white", font=("Segoe UI", 10), relief="flat", padx=16, pady=6)
            self.btn_cancel.pack(side="left")
            self.btn_go = tk.Button(footer, text="Uninstall Now", command=self._start, bg="#DC2626", fg="white", font=("Segoe UI", 10, "bold"), relief="flat", padx=18, pady=6)
            self.btn_go.pack(side="right")

        def _refresh_delete_notice(self):
            if not self.delete_data_var.get():
                self.lbl_data_notice.config(
                    text="Safe Mode (Recommended): Your bills database, invoices & backups will be preserved untouched.",
                    fg="#6EE7B7", bg="#0F172A"
                )
            elif is_protected_system_or_root_path(data_dir):
                self.lbl_data_notice.config(
                    text=(
                        f"Protected/root path detected ({data_dir}): ONLY WT Tools database & backup files inside "
                        "Data\\ and Backups\\ will be deleted. Unrelated files/folders on this drive will NEVER be touched."
                    ),
                    fg="#FDE68A", bg="#451A03"
                )
            else:
                self.lbl_data_notice.config(
                    text=(
                        f"WARNING: Checking this will delete ONLY WT Tools folders "
                        f"({', '.join(WT_DATA_SUBDIRS)}) inside {data_dir}. Other files/folders will not be touched."
                    ),
                    fg="#FECACA", bg="#450A0A"
                )

        def _append(self, msg: str):
            self.log_box.config(state="normal")
            self.log_box.insert("end", msg + "\n")
            self.log_box.see("end")
            self.log_box.config(state="disabled")

        def _start(self):
            delete_data = bool(self.delete_data_var.get())
            keep = not delete_data
            if delete_data:
                scope_msg = (
                    "ONLY WT Tools database & backup files inside Data\\ and Backups\\ (unrelated drive files are protected)."
                    if is_protected_system_or_root_path(data_dir)
                    else f"ONLY WT Tools folders ({', '.join(WT_DATA_SUBDIRS)}) inside:\n{data_dir}"
                )
                typed = simpledialog.askstring(
                    "Confirm Permanent Data Deletion",
                    f"You selected to permanently delete WT Tools business data.\n\n"
                    f"Scope: {scope_msg}\n\n"
                    f"Type DELETE in all caps to confirm:",
                    parent=self,
                )
                if (typed or "").strip() != "DELETE":
                    messagebox.showinfo("Data Preserved", "Deletion was not confirmed. Check the box off or type DELETE to confirm.")
                    return
            if dest_dir and os.path.isdir(dest_dir) and not check_dir_writable(dest_dir) and not is_admin():
                fwd = ["--uninstall", "--uninstall-target", dest_dir, "--data-dir", data_dir]
                fwd.append("--keep-data" if keep else "--purge-data")
                request_elevation_with_args(fwd)
                return

            self._busy = True
            self.btn_go.config(state="disabled", text="Uninstalling...")
            self.btn_cancel.config(state="disabled")

            def worker():
                try:
                    res = run_uninstall_pipeline(
                        dest_dir=dest_dir,
                        data_root=data_dir,
                        keep_data=keep,
                        progress_cb=lambda pct, _: self._queue.put(("progress", pct)),
                        log=lambda line: self._queue.put(("log", line)),
                    )
                    self._queue.put(("done", res))
                except Exception as exc:
                    self._queue.put(("error", str(exc)))

            threading.Thread(target=worker, daemon=True).start()
            self.after(50, self._poll)

        def _poll(self):
            try:
                while True:
                    ev = self._queue.get_nowait()
                    if ev[0] == "progress":
                        self.prog["value"] = ev[1]
                    elif ev[0] == "log":
                        self._append(ev[1])
                    elif ev[0] == "done":
                        self._busy = False
                        self.btn_go.config(state="normal", text="Close", bg="#2563EB", command=self.destroy)
                        messagebox.showinfo("Uninstall Complete", "WT Tools has been uninstalled cleanly.")
                        return
                    elif ev[0] == "error":
                        self._busy = False
                        self._append(f"[ERROR] {ev[1]}")
                        self.btn_go.config(state="normal", text="Retry")
                        self.btn_cancel.config(state="normal")
                        messagebox.showerror("Uninstall Error", ev[1])
                        return
            except queue.Empty:
                pass
            if self._busy:
                self.after(50, self._poll)

    WTToolsUninstaller().mainloop()


# =============================================================================
# 6. CLI ENTRYPOINT (SILENT & INTERACTIVE)
# =============================================================================
def parse_cli_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    raw = list(sys.argv[1:] if argv is None else argv)
    # Support standard Windows /S silent switch
    raw = ["--silent" if a.upper() == "/S" else a for a in raw]
    p = argparse.ArgumentParser(description=f"{APP_DISPLAY_NAME} Setup v{APP_VERSION}")
    p.add_argument("--version", action="store_true", help="Print version and exit")
    p.add_argument("--silent", action="store_true", help="Run unattended without GUI")
    p.add_argument("--dir", dest="dir", default="", help="Installation directory")
    p.add_argument("--data-dir", dest="data_dir", default="", help="Data & Invoices directory")
    p.add_argument("--no-desktop", action="store_true", help="Skip Desktop shortcut")
    p.add_argument("--no-startmenu", action="store_true", help="Skip Start Menu shortcut")
    p.add_argument("--no-launch", action="store_true", help="Do not launch WT Tools after setup")
    p.add_argument("--auto-install", action="store_true", help="Begin install immediately (used after UAC)")
    p.add_argument("--uninstall", action="store_true", help="Run uninstaller")
    p.add_argument("--uninstall-target", default="", help="Internal target path for temp uninstaller runner")
    p.add_argument("--keep-data", action="store_true", help="Keep bills DB & invoices on uninstall (default)")
    p.add_argument("--purge-data", action="store_true", help="Delete data folder on uninstall")
    return p.parse_args(raw)


def main():
    args = parse_cli_args()
    if args.version:
        print(f"{APP_NAME} Setup v{APP_VERSION}")
        sys.exit(0)

    if args.silent:
        log_path = os.path.join(tempfile.gettempdir(), "WT_Tools_Setup.log")
        log_lines: List[str] = []

        def silent_log(msg: str):
            line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
            log_lines.append(line)
            try:
                print(line)
            except Exception:
                pass

        try:
            existing = detect_existing_installation()
            if args.uninstall:
                target_dir = args.uninstall_target or args.dir or existing.get("install_dir") or get_default_install_dir()
                data_dir = args.data_dir or read_existing_data_dir() or existing.get("data_dir") or get_default_data_dir()[0]
                run_uninstall_pipeline(
                    dest_dir=target_dir,
                    data_root=data_dir,
                    keep_data=not args.purge_data,
                    log=silent_log,
                )
            else:
                dest_dir = normalize_dest_dir(args.dir or existing.get("install_dir") or get_default_install_dir())
                if not dest_dir:
                    raise ValueError("Invalid installation directory.")
                data_root, err = validate_data_dir(args.data_dir or existing.get("data_dir") or get_default_data_dir()[0])
                if err:
                    raise ValueError(err)
                res = run_install_pipeline(
                    dest_dir=dest_dir,
                    data_root=data_root,
                    create_desktop=not args.no_desktop,
                    create_start_menu=not args.no_startmenu,
                    existing_install_dir=existing.get("install_dir", ""),
                    log=silent_log,
                )
                if not args.no_launch and res.get("dest_exe"):
                    launch_unelevated(str(res["dest_exe"]), str(res["dest_dir"]))
            with open(log_path, "w", encoding="utf-8") as lf:
                lf.write("\n".join(log_lines) + "\n")
            sys.exit(0)
        except Exception as exc:
            silent_log(f"[FATAL] {exc}")
            with open(log_path, "w", encoding="utf-8") as lf:
                lf.write("\n".join(log_lines) + "\n")
            sys.exit(1)

    run_gui_wizard(args)


if __name__ == "__main__":
    main()
