"""Низкоуровневый ввод мыши и клавиатуры Windows для удалённого управления.

Используется прямым каналом «Монитор класса»: учитель кликает, тянет, крутит
колесо и печатает на увеличенном экране ученика, а программа ученика
превращает присланные нормализованные координаты и нажатия в системные
события через ``SendInput``. Это работает поверх любых окон (браузер,
калькулятор, сам OfflineOGE), без прав администратора.

Модуль не зависит от Qt. На других ОС функции просто возвращают ``False``.
"""

from __future__ import annotations

import ctypes
import sys

IS_WINDOWS = sys.platform == "win32"

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_ABSOLUTE = 0x8000

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_UNICODE = 0x0004

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12

#: Маска модификаторов из протокола: 1 — Shift, 2 — Ctrl, 4 — Alt.
_MOD_BITS = ((1, VK_SHIFT), (2, VK_CONTROL), (4, VK_MENU))
_MOD_ORDER = (VK_CONTROL, VK_SHIFT, VK_MENU)

#: Qt::Key -> виртуальный код Windows. Числовые значения Qt не зависят от Qt.
_QT_VK: dict[int, int] = {
    0x01000000: 0x1B,  # Escape
    0x01000001: 0x09,  # Tab
    0x01000002: 0x09,  # Backtab
    0x01000003: 0x08,  # Backspace
    0x01000004: 0x0D,  # Return
    0x01000005: 0x0D,  # Enter
    0x01000006: 0x2D,  # Insert
    0x01000007: 0x2E,  # Delete
    0x01000008: 0x13,  # Pause
    0x01000009: 0x2C,  # Print
    0x0100000A: 0x2C,  # SysReq
    0x0100000B: 0x0C,  # Clear
    0x01000010: 0x24,  # Home
    0x01000011: 0x23,  # End
    0x01000012: 0x25,  # Left
    0x01000013: 0x26,  # Up
    0x01000014: 0x27,  # Right
    0x01000015: 0x28,  # Down
    0x01000016: 0x21,  # PageUp
    0x01000017: 0x22,  # PageDown
    0x01000020: 0x10,  # Shift
    0x01000021: 0x11,  # Control
    0x01000022: 0x5B,  # Meta (Win)
    0x01000023: 0x12,  # Alt
    0x01000024: 0x14,  # CapsLock
    0x01000025: 0x90,  # NumLock
    0x01000026: 0x91,  # ScrollLock
    0x01000053: 0x5B,  # Super_L
    0x01000054: 0x5C,  # Super_R
    0x01000055: 0x5D,  # Menu (контекстное меню)
}
for _index in range(12):
    _QT_VK[0x01000030 + _index] = 0x70 + _index  # F1..F12

#: Клавиши, которым Windows нужен флаг extended (стрелки, Ins/Del, Win, NumLock).
_EXTENDED_VKS = frozenset(
    {0x2D, 0x2E, 0x24, 0x23, 0x25, 0x26, 0x27, 0x28, 0x21, 0x22, 0x2C,
     0x5B, 0x5C, 0x5D, 0x90, 0x13}
)

if IS_WINDOWS:
    from ctypes import wintypes

    _ULONG_PTR = ctypes.c_size_t

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [
            ("mi", _MOUSEINPUT),
            ("ki", _KEYBDINPUT),
            ("hi", _HARDWAREINPUT),
        ]

    class _INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    try:
        _user32 = ctypes.WinDLL("user32", use_last_error=True)
        _send_input = _user32.SendInput
        _send_input.argtypes = [
            wintypes.UINT,
            ctypes.POINTER(_INPUT),
            ctypes.c_int,
        ]
        _send_input.restype = wintypes.UINT
    except Exception:  # noqa: BLE001 — без user32 просто нет управления
        _user32 = None
        _send_input = None
    _INPUT_SIZE = ctypes.sizeof(_INPUT)
else:  # pragma: no cover - проект Windows-only
    _user32 = None
    _send_input = None
    _INPUT_SIZE = 0


# ------------------------------------------------------------------- helpers
def _clamp01(value: object, default: float = 0.5) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number:  # NaN
        return default
    return max(0.0, min(1.0, number))


def _int_in(value: object, low: int, high: int, default: int = 0) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _mods_from_mask(mask: object) -> list[int]:
    try:
        bits = int(mask or 0) & 0x07
    except (TypeError, ValueError):
        bits = 0
    result = []
    for bit, vk in _MOD_BITS:
        if bits & bit and vk not in result:
            result.append(vk)
    return result


def _ordered_mods(mods: list[int]) -> list[int]:
    return [vk for vk in _MOD_ORDER if vk in mods]


def _send_mouse(
    flags: int,
    dx: int = 0,
    dy: int = 0,
    data: int = 0,
) -> bool:
    if _send_input is None:
        return False
    item = _INPUT()
    item.type = INPUT_MOUSE
    item.mi = _MOUSEINPUT(
        dx=int(dx),
        dy=int(dy),
        mouseData=int(data) & 0xFFFFFFFF,
        dwFlags=int(flags),
        time=0,
        dwExtraInfo=0,
    )
    try:
        return bool(_send_input(1, ctypes.byref(item), _INPUT_SIZE))
    except Exception:  # noqa: BLE001
        return False


def _send_key(vk: int = 0, scan: int = 0, flags: int = 0) -> bool:
    if _send_input is None:
        return False
    item = _INPUT()
    item.type = INPUT_KEYBOARD
    item.ki = _KEYBDINPUT(
        wVk=int(vk) & 0xFFFF,
        wScan=int(scan) & 0xFFFF,
        dwFlags=int(flags),
        time=0,
        dwExtraInfo=0,
    )
    try:
        return bool(_send_input(1, ctypes.byref(item), _INPUT_SIZE))
    except Exception:  # noqa: BLE001
        return False


def _vk_down(vk: int) -> bool:
    flags = KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED_VKS else 0
    return _send_key(vk=vk, flags=flags)


def _vk_up(vk: int) -> bool:
    flags = KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED_VKS else 0)
    return _send_key(vk=vk, flags=flags)


def _vk_tap(vk: int) -> None:
    _vk_down(vk)
    _vk_up(vk)


def _move_normalized(nx: float, ny: float) -> bool:
    dx = int(round(nx * 65535.0))
    dy = int(round(ny * 65535.0))
    return _send_mouse(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, dx, dy)


def _with_mods(mods: list[int], action) -> None:
    pressed = _ordered_mods(mods)
    for vk in pressed:
        _vk_down(vk)
    try:
        action()
    finally:
        for vk in reversed(pressed):
            _vk_up(vk)


_BUTTONS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


# ---------------------------------------------------------------------- mouse
def handle_mouse(meta: dict) -> bool:
    """Выполняет пакет ``mouse``: move / press / release / dblclick."""
    if not IS_WINDOWS or _send_input is None or not isinstance(meta, dict):
        return False
    nx = _clamp01(meta.get("x"), 0.0)
    ny = _clamp01(meta.get("y"), 0.0)
    action = str(meta.get("action") or "").strip().lower()
    if action == "move":
        return _move_normalized(nx, ny)
    button = str(meta.get("btn") or "left").strip().lower()
    down_flag, up_flag = _BUTTONS.get(button, _BUTTONS["left"])
    mods = _mods_from_mask(meta.get("mods"))

    if action == "press":
        _move_normalized(nx, ny)

        def _press() -> None:
            _send_mouse(down_flag)

        _with_mods(mods, _press)
        return True
    if action == "release":
        _move_normalized(nx, ny)

        def _release() -> None:
            _send_mouse(up_flag)

        _with_mods(mods, _release)
        return True
    if action == "dblclick":
        _move_normalized(nx, ny)

        def _double() -> None:
            # Полный двойной клик: нажатие-отпускание дважды подряд.
            for _ in range(2):
                _send_mouse(down_flag)
                _send_mouse(up_flag)

        _with_mods(mods, _double)
        return True
    return False


def handle_wheel(meta: dict) -> bool:
    """Выполняет пакет ``wheel``: прокрутка колеса в точке (x, y)."""
    if not IS_WINDOWS or _send_input is None or not isinstance(meta, dict):
        return False
    nx = _clamp01(meta.get("x"))
    ny = _clamp01(meta.get("y"))
    dx = _int_in(meta.get("dx"), -2400, 2400, 0)
    dy = _int_in(meta.get("dy"), -2400, 2400, 0)
    if not dx and not dy:
        return False
    _move_normalized(nx, ny)
    mods = _mods_from_mask(meta.get("mods"))

    def _wheel() -> None:
        if dy:
            _send_mouse(MOUSEEVENTF_WHEEL, data=dy & 0xFFFFFFFF)
        if dx:
            _send_mouse(MOUSEEVENTF_HWHEEL, data=dx & 0xFFFFFFFF)

    _with_mods(mods, _wheel)
    return True


# ------------------------------------------------------------------- keyboard
def _qt_key_to_vk(qt_key: int) -> int:
    if qt_key in _QT_VK:
        return _QT_VK[qt_key]
    if 0x20 <= qt_key <= 0x7E:
        return qt_key
    return 0


def _send_unicode_text(text: str) -> bool:
    """Печатает символы как Unicode (работает для кириллицы при любой раскладке)."""
    units: list[int] = []
    for char in text:
        raw = char.encode("utf-16-le", errors="ignore")
        for index in range(0, len(raw), 2):
            units.append(int.from_bytes(raw[index : index + 2], "little"))
    if not units:
        return False
    for unit in units:
        _send_key(scan=unit, flags=KEYEVENTF_UNICODE)
    for unit in reversed(units):
        _send_key(scan=unit, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)
    return True


def handle_key(meta: dict) -> bool:
    """Выполняет пакет ``key``: нажатие клавиши с модификаторами."""
    if not IS_WINDOWS or _send_input is None or not isinstance(meta, dict):
        return False
    action = str(meta.get("action") or "press").strip().lower()
    if action != "press":
        return False
    try:
        qt_key = int(meta.get("key") or 0)
    except (TypeError, ValueError):
        qt_key = 0
    text = str(meta.get("text") or "")
    mods = _mods_from_mask(meta.get("mods"))
    has_ctrl = VK_CONTROL in mods
    has_alt = VK_MENU in mods

    # Обычный печатный символ без Ctrl/Alt: шлём Unicode — не зависим от
    # раскладки и получаем кириллицу, знаки препинания и заглавные буквы.
    printable = (
        bool(text)
        and not has_ctrl
        and not has_alt
        and all(ord(char) >= 32 and char != "\x7f" for char in text)
    )
    if printable:
        return _send_unicode_text(text)

    vk = _qt_key_to_vk(qt_key)
    if not vk:
        return False
    # Сами модификаторы (Shift/Control/Alt) не удерживаем дважды.
    if vk in (VK_SHIFT, VK_CONTROL, VK_MENU):
        _vk_tap(vk)
        return True

    def _tap() -> None:
        _vk_tap(vk)

    _with_mods(mods, _tap)
    return True


def struct_size() -> int:
    """Размер структуры ``INPUT`` (для самопроверок на Windows)."""
    return _INPUT_SIZE


def is_available() -> bool:
    return bool(IS_WINDOWS and _send_input is not None)


__all__ = [
    "IS_WINDOWS",
    "handle_key",
    "handle_mouse",
    "handle_wheel",
    "is_available",
    "struct_size",
]
