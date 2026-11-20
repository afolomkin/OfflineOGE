"""Принудительный вывод окна на передний план после перезапуска.

Автообновление запускает новую копию программы из отсоединённого ``cmd``
без консоли (см. :mod:`app.core.program_sync`). Windows не считает такой
процесс «запущенным передним окном» и не отдаёт ему фокус, поэтому главное
окно появляется за тем окном, из которого программу открывали.

Обходим ограничение штатным приёмом: поток подключается к потоку текущего
переднего окна (``AttachThreadInput``) и уже от его имени просит
``SetForegroundWindow``. Без подключения Windows запрос молча игнорирует.
"""

from __future__ import annotations

import ctypes
import os

if os.name == "nt":
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _SW_RESTORE = 9

    _user32.GetForegroundWindow.argtypes = []
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.AttachThreadInput.argtypes = [
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.BOOL,
    ]
    _user32.AttachThreadInput.restype = wintypes.BOOL
    _user32.BringWindowToTop.argtypes = [wintypes.HWND]
    _user32.BringWindowToTop.restype = wintypes.BOOL
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.SetForegroundWindow.restype = wintypes.BOOL
    _user32.SetFocus.argtypes = [wintypes.HWND]
    _user32.SetFocus.restype = wintypes.HWND
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.ShowWindow.restype = wintypes.BOOL
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.IsIconic.restype = wintypes.BOOL
    _kernel32.GetCurrentThreadId.argtypes = []
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD


def activate_window(hwnd: int) -> bool:
    """Выводит окно по дескриптору на передний план. Возвращает успех."""
    if os.name != "nt" or not hwnd:
        return False
    try:
        current_thread = _kernel32.GetCurrentThreadId()
        foreground = _user32.GetForegroundWindow()
        foreground_thread = (
            _user32.GetWindowThreadProcessId(foreground, None)
            if foreground
            else 0
        )
        attached = False
        if foreground_thread and foreground_thread != current_thread:
            attached = bool(
                _user32.AttachThreadInput(
                    current_thread, foreground_thread, True
                )
            )
        try:
            if _user32.IsIconic(hwnd):
                _user32.ShowWindow(hwnd, _SW_RESTORE)
            _user32.BringWindowToTop(hwnd)
            _user32.SetForegroundWindow(hwnd)
            _user32.SetFocus(hwnd)
        finally:
            if attached:
                _user32.AttachThreadInput(
                    current_thread, foreground_thread, False
                )
        return _user32.GetForegroundWindow() == hwnd
    except Exception:  # noqa: BLE001 — фокус не важнее запуска
        return False


def bring_to_front(window) -> bool:
    """Поднимает окно Qt на передний план. Возвращает признак успеха."""
    try:
        window.raise_()
        window.activateWindow()
        hwnd = int(window.winId())
    except Exception:  # noqa: BLE001 — окно могло уже закрыться
        return False
    return activate_window(hwnd)


__all__ = ["activate_window", "bring_to_front"]