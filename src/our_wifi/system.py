"""OS integration besides WiFi: single instance, autostart, opening files.

Windows only for now; macOS equivalents (LaunchAgent, flock) go here later.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_VALUE = "OurWiFi"
_MUTEX_NAME = "Local\\OurWiFi-single-instance"
_ERROR_ALREADY_EXISTS = 183

_mutex_handle = None  # kept alive for the process lifetime


def acquire_single_instance() -> bool:
    global _mutex_handle
    if sys.platform != "win32":
        raise NotImplementedError("single instance lock not implemented for this platform")
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _mutex_handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
    return ctypes.get_last_error() != _ERROR_ALREADY_EXISTS


def autostart_command() -> str:
    if getattr(sys, "frozen", False):
        # Packaged single-exe (PyInstaller): run the exe directly.
        return f'"{sys.executable}"'
    # Source mode: pythonw.exe gives no console window at login.
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pythonw}" -m our_wifi'


def autostart_enabled() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, _RUN_VALUE)
    except FileNotFoundError:
        return False
    return value == autostart_command()


def set_autostart(enabled: bool) -> None:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, _RUN_VALUE, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(key, _RUN_VALUE)
            except FileNotFoundError:
                pass


def open_file(path: Path) -> None:
    os.startfile(path)  # type: ignore[attr-defined]  # Windows only
