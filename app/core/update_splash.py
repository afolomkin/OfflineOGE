"""Экран проверки обновлений — до запуска Qt.

Окно рисуется напрямую через Win32 (``ctypes``): PySide6 в этот момент ещё
не импортирован, а обратную связь нужно показать сразу, иначе первый запуск
после обновления выглядит как «программа не отвечает».

Класс намеренно не тянет ни Qt, ни Tk: только стандартная библиотека, чтобы
его можно было вызвать из ``start.py`` до загрузки тяжёлых модулей.
На не-Windows и при любой ошибке создания окна работает как заглушка —
сбой экрана не должен мешать запуску программы.
"""

from __future__ import annotations

import ctypes
import os
import sys

_IS_WINDOWS = os.name == "nt"

#: Экземпляр, которому сейчас принадлежит окно. Класс окна регистрируется один
#: раз на процесс, поэтому оконная процедура не может «захватывать» объект —
#: она берёт текущий экземпляр отсюда.
_current_splash: "UpdateSplash | None" = None

#: Сколько держать экран минимум, чтобы он не мигал на быстром диске.
MIN_VISIBLE_SECONDS = 0.45


class UpdateSplash:
    """Небольшое окно с заголовком, строкой состояния и полосой прогресса."""

    def __init__(self, title: str = "Проверка наличия обновлений") -> None:
        self._title = title
        self._status = "Смотрим сетевую папку…"
        self._progress: float | None = None
        self._hwnd = None
        self._ready = False
        if _IS_WINDOWS:
            try:
                self._create()
            except Exception:  # noqa: BLE001 — экран не должен ломать запуск
                self._hwnd = None
                self._ready = False

    # ------------------------------------------------------------------ API
    @property
    def visible(self) -> bool:
        return bool(self._ready and self._hwnd)

    def set_status(self, text: str) -> None:
        self._status = text
        self._redraw()

    def set_progress(self, fraction: float | None, text: str | None = None) -> None:
        self._progress = None if fraction is None else max(0.0, min(1.0, fraction))
        if text is not None:
            self._status = text
        self._redraw()

    def pump(self) -> None:
        """Обрабатывает сообщения окна. Вызывать из того же потока."""
        if not self.visible:
            return
        msg = _wintypes.MSG()
        while _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, _PM_REMOVE):
            _user32.TranslateMessage(ctypes.byref(msg))
            _user32.DispatchMessageW(ctypes.byref(msg))

    def close(self) -> None:
        global _current_splash
        if not self.visible:
            return
        try:
            _user32.DestroyWindow(self._hwnd)
            self.pump()
        except Exception:  # noqa: BLE001
            pass
        if _current_splash is self:
            _current_splash = None
        self._hwnd = None
        self._ready = False

    # -------------------------------------------------------------- создание
    def _create(self) -> None:
        global _current_splash

        self._scale = _dpi_scale()
        width = int(560 * self._scale)
        height = int(168 * self._scale)

        _instance = _kernel32.GetModuleHandleW(None)
        class_name = _ensure_class(_instance)
        _current_splash = self

        rect = _wintypes.RECT()
        _user32.SystemParametersInfoW(_SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
        x = rect.left + max(0, (rect.right - rect.left - width) // 2)
        y = rect.top + max(0, (rect.bottom - rect.top - height) // 2)

        hwnd = _user32.CreateWindowExW(
            _WS_EX_TOPMOST | _WS_EX_TOOLWINDOW,
            class_name,
            self._title,
            _WS_POPUP | _WS_BORDER,
            x,
            y,
            width,
            height,
            None,
            None,
            _instance,
            None,
        )
        if not hwnd:
            _current_splash = None
            return
        self._hwnd = hwnd
        self._ready = True
        self._font_title = _make_font(self._scale, 15, bold=True)
        self._font_text = _make_font(self._scale, 10, bold=False)
        _user32.ShowWindow(hwnd, _SW_SHOWNOACTIVATE)
        _user32.UpdateWindow(hwnd)
        self.pump()

    # --------------------------------------------------------------- отрисовка
    def _redraw(self) -> None:
        if not self.visible:
            return
        _user32.InvalidateRect(self._hwnd, None, True)
        self.pump()

    def _on_message(self, hwnd, msg, wparam, lparam):
        try:
            if msg == _WM_PAINT:
                self._paint(hwnd)
                return 0
            if msg == _WM_ERASEBKGND:
                return 1
            if msg == _WM_CLOSE:
                # Закрывать крестиком нечего: окно живёт секунды.
                return 0
            if msg == _WM_DESTROY:
                return 0
            return _user32.DefWindowProcW(hwnd, msg, wparam, lparam)
        except Exception:  # noqa: BLE001 — исключение в оконной процедуре
            # роняет процесс, поэтому глушим: экран не важнее запуска.
            return 0

    def _paint(self, hwnd) -> None:
        ps = _PAINTSTRUCT()
        hdc = _user32.BeginPaint(hwnd, ctypes.byref(ps))
        try:
            rect = _wintypes.RECT()
            _user32.GetClientRect(hwnd, ctypes.byref(rect))
            scale = self._scale

            background = _solid(_COLOR_BG)
            _user32.FillRect(hdc, ctypes.byref(rect), background)
            _gdi32.DeleteObject(background)

            pad = int(24 * scale)
            title_rect = _wintypes.RECT(
                rect.left + pad,
                rect.top + int(18 * scale),
                rect.right - pad,
                rect.top + int(48 * scale),
            )
            _draw_text(hdc, self._title, title_rect, self._font_title, _COLOR_TEXT)

            status_rect = _wintypes.RECT(
                rect.left + pad,
                rect.top + int(52 * scale),
                rect.right - pad,
                rect.top + int(80 * scale),
            )
            _draw_text(hdc, self._status, status_rect, self._font_text, _COLOR_MUTED)

            bar = _wintypes.RECT(
                rect.left + pad,
                rect.top + int(96 * scale),
                rect.right - pad,
                rect.top + int(112 * scale),
            )
            frame = _solid(_COLOR_TRACK)
            _user32.FillRect(hdc, ctypes.byref(bar), frame)
            _gdi32.DeleteObject(frame)

            if self._progress is not None:
                filled = _wintypes.RECT(
                    bar.left,
                    bar.top,
                    bar.left + int((bar.right - bar.left) * self._progress),
                    bar.bottom,
                )
                accent = _solid(_COLOR_ACCENT)
                _user32.FillRect(hdc, ctypes.byref(filled), accent)
                _gdi32.DeleteObject(accent)

            footer_rect = _wintypes.RECT(
                rect.left + pad,
                rect.bottom - int(30 * scale),
                rect.right - pad,
                rect.bottom - int(10 * scale),
            )
            _draw_text(
                hdc,
                "Данные и настройки не затрагиваются.",
                footer_rect,
                self._font_text,
                _COLOR_MUTED,
            )
        finally:
            _user32.EndPaint(hwnd, ctypes.byref(ps))


if not _IS_WINDOWS:  # pragma: no cover — на Windows не выполняется
    def _make_font(scale, points, *, bold):  # type: ignore[misc]
        return None

    def _ensure_class(instance):  # type: ignore[misc]
        return ""


if _IS_WINDOWS:
    import ctypes.wintypes as _wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _PM_REMOVE = 0x0001
    _WM_PAINT = 0x000F
    _WM_ERASEBKGND = 0x0014
    _WM_CLOSE = 0x0010
    _WM_DESTROY = 0x0002
    _WS_POPUP = 0x80000000
    _WS_BORDER = 0x00800000
    _WS_EX_TOPMOST = 0x00000008
    _WS_EX_TOOLWINDOW = 0x00000080
    _SW_SHOWNOACTIVATE = 4
    _SPI_GETWORKAREA = 0x0030
    _IDC_ARROW = 32512
    _DT_LEFT = 0x0000
    _DT_SINGLELINE = 0x0020
    _DT_VCENTER = 0x0004
    _DT_END_ELLIPSIS = 0x8000

    # COLORREF — 0x00BBGGRR
    _COLOR_BG = 0x00FFFFFF
    _COLOR_TEXT = 0x00202020
    _COLOR_MUTED = 0x00707070
    _COLOR_TRACK = 0x00E6E6E6
    _COLOR_ACCENT = 0x00ED6F2F

    _WNDPROC = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t, _wintypes.HWND, _wintypes.UINT,
        _wintypes.WPARAM, _wintypes.LPARAM,
    )

    class _WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", _wintypes.UINT),
            ("lpfnWndProc", _WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", _wintypes.HINSTANCE),
            ("hIcon", _wintypes.HICON),
            ("hCursor", ctypes.c_void_p),
            ("hbrBackground", ctypes.c_void_p),
            ("lpszMenuName", _wintypes.LPCWSTR),
            ("lpszClassName", _wintypes.LPCWSTR),
        ]

    class _PAINTSTRUCT(ctypes.Structure):
        _fields_ = [
            ("hdc", _wintypes.HDC),
            ("fErase", _wintypes.BOOL),
            ("rcPaint", _wintypes.RECT),
            ("fRestore", _wintypes.BOOL),
            ("fIncUpdate", _wintypes.BOOL),
            ("rgbReserved", ctypes.c_byte * 32),
        ]

    _wndproc_ref = None
    _class_name = ""

    def _dispatch(hwnd, msg, wparam, lparam):
        """Оконная процедура класса: передаёт сообщения текущему экземпляру."""
        splash = _current_splash
        if splash is not None and splash._hwnd == hwnd:
            return splash._on_message(hwnd, msg, wparam, lparam)
        return _user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _ensure_class(instance) -> str:
        """Регистрирует класс окна один раз за процесс и держит его живым."""
        global _wndproc_ref, _class_name

        if _class_name:
            return _class_name
        name = "OfflineOGEUpdateSplash"
        wc = _WNDCLASSW()
        wc.style = 0
        wc.lpfnWndProc = _WNDPROC(_dispatch)
        wc.cbClsExtra = 0
        wc.cbWndExtra = 0
        wc.hInstance = instance
        wc.hIcon = None
        wc.hCursor = _user32.LoadCursorW(None, _IDC_ARROW)
        wc.hbrBackground = None
        wc.lpszMenuName = None
        wc.lpszClassName = name
        _user32.RegisterClassW(ctypes.byref(wc))
        # Ссылки на thunk и на строку имени класса должны жить до выхода:
        # иначе Windows вызовет освобождённую функцию.
        _wndproc_ref = wc.lpfnWndProc
        _class_name = name
        return name

    # Явные прототипы: без них ctypes считает, что функции принимают и
    # возвращают 32-битные int, и на 64-битной системе теряет дескрипторы.
    _user32.CreateWindowExW.restype = _wintypes.HWND
    _user32.CreateWindowExW.argtypes = [
        _wintypes.DWORD, _wintypes.LPCWSTR, _wintypes.LPCWSTR, _wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        _wintypes.HWND, ctypes.c_void_p, _wintypes.HINSTANCE, ctypes.c_void_p,
    ]
    _user32.DefWindowProcW.restype = ctypes.c_ssize_t
    _user32.DefWindowProcW.argtypes = [
        _wintypes.HWND, _wintypes.UINT, _wintypes.WPARAM, _wintypes.LPARAM,
    ]
    _user32.BeginPaint.restype = _wintypes.HDC
    _user32.BeginPaint.argtypes = [_wintypes.HWND, ctypes.POINTER(_PAINTSTRUCT)]
    _user32.EndPaint.argtypes = [_wintypes.HWND, ctypes.POINTER(_PAINTSTRUCT)]
    _user32.GetClientRect.argtypes = [_wintypes.HWND, ctypes.POINTER(_wintypes.RECT)]
    _user32.FillRect.argtypes = [
        _wintypes.HDC, ctypes.POINTER(_wintypes.RECT), ctypes.c_void_p
    ]
    _user32.DrawTextW.argtypes = [
        _wintypes.HDC, _wintypes.LPCWSTR, ctypes.c_int,
        ctypes.POINTER(_wintypes.RECT), _wintypes.UINT,
    ]
    _user32.InvalidateRect.argtypes = [
        _wintypes.HWND, ctypes.POINTER(_wintypes.RECT), _wintypes.BOOL
    ]
    _user32.ShowWindow.argtypes = [_wintypes.HWND, ctypes.c_int]
    _user32.UpdateWindow.argtypes = [_wintypes.HWND]
    _user32.DestroyWindow.argtypes = [_wintypes.HWND]
    _user32.LoadCursorW.restype = ctypes.c_void_p
    _user32.LoadCursorW.argtypes = [_wintypes.HINSTANCE, ctypes.c_void_p]
    _user32.SystemParametersInfoW.argtypes = [
        _wintypes.UINT, _wintypes.UINT, ctypes.c_void_p, _wintypes.UINT
    ]

    _gdi32.SelectObject.restype = ctypes.c_void_p
    _gdi32.SelectObject.argtypes = [_wintypes.HDC, ctypes.c_void_p]
    _gdi32.CreateFontW.restype = ctypes.c_void_p
    _gdi32.CreateFontW.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        _wintypes.DWORD, _wintypes.DWORD, _wintypes.DWORD, _wintypes.DWORD,
        _wintypes.DWORD, _wintypes.DWORD, _wintypes.DWORD, _wintypes.DWORD,
        _wintypes.LPCWSTR,
    ]
    _gdi32.CreateSolidBrush.restype = ctypes.c_void_p
    _gdi32.CreateSolidBrush.argtypes = [_wintypes.DWORD]
    _gdi32.SetTextColor.argtypes = [_wintypes.HDC, _wintypes.DWORD]
    _gdi32.SetBkMode.argtypes = [_wintypes.HDC, ctypes.c_int]
    _gdi32.DeleteObject.argtypes = [ctypes.c_void_p]

    _user32.RegisterClassW.restype = _wintypes.ATOM
    _user32.RegisterClassW.argtypes = [ctypes.POINTER(_WNDCLASSW)]
    _user32.PeekMessageW.restype = _wintypes.BOOL
    _user32.PeekMessageW.argtypes = [
        ctypes.POINTER(_wintypes.MSG), _wintypes.HWND,
        _wintypes.UINT, _wintypes.UINT, _wintypes.UINT,
    ]
    _user32.TranslateMessage.argtypes = [ctypes.POINTER(_wintypes.MSG)]
    _user32.DispatchMessageW.restype = ctypes.c_ssize_t
    _user32.DispatchMessageW.argtypes = [ctypes.POINTER(_wintypes.MSG)]
    _kernel32.GetModuleHandleW.restype = _wintypes.HINSTANCE
    _kernel32.GetModuleHandleW.argtypes = [_wintypes.LPCWSTR]

    def _dpi_scale() -> float:
        try:
            dpi = int(_user32.GetDpiForSystem())
            if dpi > 0:
                return dpi / 96.0
        except Exception:  # noqa: BLE001 — старые Windows
            pass
        return 1.0

    def _make_font(scale: float, points: int, *, bold: bool) -> int:
        height = -int(round(points * 96 / 72 * scale))
        weight = 600 if bold else 400
        return int(
            _gdi32.CreateFontW(
                height,
                0,
                0,
                0,
                weight,
                0,
                0,
                0,
                204,  # DEFAULT_CHARSET
                0,
                0,
                5,  # CLEARTYPE_QUALITY
                0,
                "Segoe UI",
            )
        )

    def _solid(color: int) -> int:
        return int(_gdi32.CreateSolidBrush(color))

    def _draw_text(hdc, text: str, rect, font, color) -> None:
        old = _gdi32.SelectObject(hdc, font)
        _gdi32.SetTextColor(hdc, color)
        _gdi32.SetBkMode(hdc, 1)  # TRANSPARENT
        _user32.DrawTextW(
            hdc,
            text,
            -1,
            ctypes.byref(rect),
            _DT_LEFT | _DT_SINGLELINE | _DT_VCENTER | _DT_END_ELLIPSIS,
        )
        _gdi32.SelectObject(hdc, old)


__all__ = ["MIN_VISIBLE_SECONDS", "UpdateSplash"]