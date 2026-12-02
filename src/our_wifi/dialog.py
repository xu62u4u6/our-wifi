"""Windows TaskDialog with custom command-link buttons.

The plain MessageBox can only show 是/否/取消; TaskDialog lets the buttons say
what they actually do (e.g. 本地上班 / 遠端). Works from any thread.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

_TDF_USE_COMMAND_LINKS = 0x0010
_TDF_ALLOW_DIALOG_CANCELLATION = 0x0008


class _TDBTN(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("nButtonID", ctypes.c_int), ("pszButtonText", ctypes.c_wchar_p)]


class _TDCONFIG(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("cbSize", ctypes.c_uint),
        ("hwndParent", wintypes.HWND),
        ("hInstance", wintypes.HINSTANCE),
        ("dwFlags", ctypes.c_int),
        ("dwCommonButtons", ctypes.c_int),
        ("pszWindowTitle", ctypes.c_wchar_p),
        ("hMainIcon", wintypes.HANDLE),
        ("pszMainInstruction", ctypes.c_wchar_p),
        ("pszContent", ctypes.c_wchar_p),
        ("cButtons", ctypes.c_uint),
        ("pButtons", ctypes.POINTER(_TDBTN)),
        ("nDefaultButton", ctypes.c_int),
        ("cRadioButtons", ctypes.c_uint),
        ("pRadioButtons", ctypes.POINTER(_TDBTN)),
        ("nDefaultRadioButton", ctypes.c_int),
        ("pszVerificationText", ctypes.c_wchar_p),
        ("pszExpandedInformation", ctypes.c_wchar_p),
        ("pszExpandedControlText", ctypes.c_wchar_p),
        ("pszCollapsedControlText", ctypes.c_wchar_p),
        ("hFooterIcon", wintypes.HANDLE),
        ("pszFooter", ctypes.c_wchar_p),
        ("pfCallback", ctypes.c_void_p),
        ("lpCallbackData", ctypes.c_void_p),
        ("cxWidth", ctypes.c_uint),
    ]


def choose(title: str, instruction: str, content: str, options: list[tuple[int, str]]) -> int:
    """Show command-link buttons and return the chosen id.

    ``options`` is a list of ``(id, text)``; the first is the default used for
    the default button and whenever the dialog is cancelled or fails to show.
    A button's text may contain a ``\\n`` to add a smaller note line beneath it.
    """
    default = options[0][0]
    valid = {i for i, _ in options}
    btns = (_TDBTN * len(options))(*(_TDBTN(i, text) for i, text in options))
    cfg = _TDCONFIG()
    cfg.cbSize = ctypes.sizeof(_TDCONFIG)
    cfg.dwFlags = _TDF_USE_COMMAND_LINKS | _TDF_ALLOW_DIALOG_CANCELLATION
    cfg.pszWindowTitle = title
    cfg.pszMainInstruction = instruction
    cfg.pszContent = content
    cfg.cButtons = len(options)
    cfg.pButtons = btns
    cfg.nDefaultButton = default
    pressed = ctypes.c_int()
    hr = ctypes.windll.comctl32.TaskDialogIndirect(ctypes.byref(cfg), ctypes.byref(pressed), None, None)
    if hr != 0:
        return default
    return pressed.value if pressed.value in valid else default
