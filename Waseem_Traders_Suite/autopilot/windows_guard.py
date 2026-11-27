"""
Windows OS Environment Guard for EPR Recovery AutoPilot.
Provides:
1. Sleep & Modern Standby suppression during batch runs (SetThreadExecutionState).
2. Per-Monitor V2 DPI Awareness initialization for clean high-DPI scaling.
3. UTF-8 Windows console stdout/stderr reconfiguration to support Urdu text logging.
Zero external dependencies.
"""

import sys
import ctypes
import logging

logger = logging.getLogger("WindowsGuard")


def configure_utf8_console():
    """Ensure Windows stdout/stderr support UTF-8 (Urdu text) without cp1252 crash."""
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def init_windows_dpi_awareness():
    """Initialize Per-Monitor DPI Awareness on Windows to avoid blurred/clipped UI."""
    if sys.platform != "win32":
        return
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE_V2 = 2
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class WindowsExecutionGuard:
    """
    Controller to suppress Windows OS Sleep, Modern Standby, and Display Sleep
    during active batch automation runs.
    """
    ES_CONTINUOUS = 0x80000000
    ES_SYSTEM_REQUIRED = 0x00000001
    ES_DISPLAY_REQUIRED = 0x00000002

    _is_active = False

    @classmethod
    def enable_keep_awake(cls, keep_display_on: bool = True):
        if sys.platform != "win32":
            return
        try:
            flags = cls.ES_CONTINUOUS | cls.ES_SYSTEM_REQUIRED
            if keep_display_on:
                flags |= cls.ES_DISPLAY_REQUIRED
            res = ctypes.windll.kernel32.SetThreadExecutionState(flags)
            if res != 0:
                cls._is_active = True
                logger.info("Windows sleep mode suppressed during active batch.")
            else:
                logger.warning("SetThreadExecutionState could not acquire wake lock.")
        except Exception as e:
            logger.warning(f"Failed to configure Windows wake lock: {e}")

    @classmethod
    def release_keep_awake(cls):
        if sys.platform != "win32" or not cls._is_active:
            return
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(cls.ES_CONTINUOUS)
            cls._is_active = False
            logger.info("Windows sleep mode restored to system default.")
        except Exception as e:
            logger.warning(f"Failed to release Windows wake lock: {e}")
