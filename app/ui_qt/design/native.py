"""Системные части окон: заголовки и диалоги выбора файла.

Windows рисует рамку окна и стандартные диалоги «Открыть/Сохранить» по
своей схеме, а не по палитре Qt. Если на компьютере включён тёмный режим, а
в программе выбрана светлая тема, эти окна остаются тёмными — хотя всё
содержимое уже светлое. Здесь два независимых исправления:

* заголовку каждого окна принудительно задаётся та же светлота, что и теме
  (``DwmSetWindowAttribute``, атрибут ``DWMWA_USE_IMMERSIVE_DARK_MODE``);
* если системный диалог выбора файла вышел бы другого цвета, чем тема,
  программа показывает собственный диалог Qt — он оформлен общим QSS.

Системное оформление меняется только там, где оно действительно расходится
с темой: на компьютере со светлой Windows и светлой темой диалоги остаются
родными. Все вызовы Win32 необязательны: при любой ошибке интерфейс просто
остаётся таким, каким его нарисовала система.
"""

from __future__ import annotations

import ctypes
import os

from PySide6.QtCore import QEvent, QLibraryInfo, QLocale, QObject, Qt, QTranslator
from PySide6.QtWidgets import QApplication, QWidget

from app.ui_qt.theme import Theme

#: Атрибуты DWM для тёмного заголовка: в Windows 11 и свежих сборках Windows 10
#: это 20, в первых сборках с поддержкой — 19.
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19

_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020

if os.name == "nt":
    from ctypes import wintypes

    _dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
    _user32 = ctypes.WinDLL("user32", use_last_error=True)

    _dwmapi.DwmSetWindowAttribute.argtypes = [
        wintypes.HWND,
        ctypes.c_uint,
        ctypes.c_void_p,
        ctypes.c_uint,
    ]
    _dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
    _user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    _user32.SetWindowPos.restype = wintypes.BOOL

#: Загруженные переводы Qt живут до выхода из программы: QTranslator не
#: копируется, а ссылку на него держит только список.
_TRANSLATORS: list[QTranslator] = []


def os_prefers_dark_apps() -> bool:
    """Включён ли в Windows тёмный режим приложений.

    Это именно режим приложений (``AppsUseLightTheme``), а не тема панели
    задач: окна и диалоги Windows красятся по нему.
    """
    if os.name != "nt":
        return False
    try:
        import winreg

        path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            value, _kind = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return not bool(value)
    except OSError:
        return False


def _windows_translations_dir() -> str:
    """Папка с ``qtbase_ru.qm`` в установленном и в собранном виде."""
    folders = [QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)]
    try:
        import PySide6

        folders.append(
            os.path.join(os.path.dirname(PySide6.__file__), "translations")
        )
    except Exception:  # noqa: BLE001 — перевод не важнее запуска
        pass
    for folder in folders:
        if folder and os.path.isdir(folder):
            return folder
    return ""


#: Строки стандартных диалогов Qt, которых нет в русском каталоге qtbase:
#: диалог выбора файла в Qt 6 часть подписей оставляет английскими.
_DIALOG_STRINGS = {
    "&Look in:": "&Папка:",
    "Look in:": "Папка:",
    "Files of &type:": "Тип &файлов:",
    "Files of type:": "Тип файлов:",
    "File &name:": "&Имя файла:",
    "&File name:": "&Имя файла:",
    "Desktop": "Рабочий стол",
    "Documents": "Документы",
}


class _DialogTranslator(QTranslator):
    """Русский каталог Qt плюс недостающие подписи диалога выбора файла.

    Устанавливается один переводчик, а не два: цепочка переводчиков Qt
    останавливается на первом, вернувшем пустую строку, и вторая ссылка на
    каталог после неё уже не срабатывает. Поэтому каталог загружается внутрь
    этого же объекта.
    """

    def __init__(self, path: str, name: str, parent=None, russian: bool = False) -> None:
        super().__init__(parent)
        self._base = QTranslator()
        self._loaded = bool(path) and self._base.load(name, path)
        self._russian = russian

    def translate(self, context, source, disambiguation=None, n=-1):  # noqa: N802
        if self._russian:
            text = _DIALOG_STRINGS.get(source)
            if text is not None:
                return text
        if not self._loaded:
            return ""
        return self._base.translate(
            context,
            source,
            disambiguation if disambiguation is not None else "",
            n,
        )


def _is_child_of(obj: QObject | None, app: QApplication) -> bool:
    """Принадлежит ли объект этому приложению (прошлое могло быть удалено)."""
    if obj is None:
        return False
    try:
        return obj.parent() is app
    except RuntimeError:
        return False


def install_system_translations(app: QApplication) -> None:
    """Переводит стандартные диалоги Qt на язык системы.

    Нужно только для собственных диалогов Qt: системное окно Windows само
    показывает русские подписи, а диалог Qt без перевода — английские.
    """
    if _TRANSLATORS and _is_child_of(_TRANSLATORS[0], app):
        return
    folder = _windows_translations_dir()
    if not folder:
        return
    locale = QLocale.system()
    translator = _DialogTranslator(
        folder,
        f"qtbase_{locale.name()}",
        app,
        russian=locale.language() == QLocale.Language.Russian,
    )
    if not translator._loaded:  # noqa: SLF001 — проверка внутри класса
        translator.deleteLater()
        return
    if app.installTranslator(translator):
        _TRANSLATORS.append(translator)


def apply_window_title_bar(window: QWidget) -> None:
    """Красит заголовок окна под действующую тему (только Windows)."""
    if os.name != "nt":
        return
    try:
        handle = int(window.winId())
    except (RuntimeError, TypeError, ValueError):
        return
    if not handle:
        return
    dark = 1 if Theme.is_dark() else 0
    value = ctypes.c_int(dark)
    for attribute in (
        _DWMWA_USE_IMMERSIVE_DARK_MODE,
        _DWMWA_USE_IMMERSIVE_DARK_MODE_OLD,
    ):
        result = _dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(handle),
            attribute,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
        if result == 0:
            # Заголовок перерисовывается только после смены рамки.
            _user32.SetWindowPos(
                wintypes.HWND(handle),
                None,
                0,
                0,
                0,
                0,
                _SWP_NOMOVE
                | _SWP_NOSIZE
                | _SWP_NOZORDER
                | _SWP_NOACTIVATE
                | _SWP_FRAMECHANGED,
            )
            return


def refresh_window_titles(app: QApplication | None = None) -> None:
    """Повторяет оформление заголовков после смены темы."""
    app = app or QApplication.instance()
    if app is None:
        return
    for widget in app.topLevelWidgets():
        try:
            if widget.isWindow():
                apply_window_title_bar(widget)
        except RuntimeError:
            # Окно уже закрыто и удалено — оформлять нечего.
            continue


class _WindowTitleFilter(QObject):
    """Ставит заголовок окна под тему, как только окно появляется."""

    def eventFilter(self, watched, event):  # noqa: N802 — API Qt
        if event.type() == QEvent.Show and isinstance(watched, QWidget):
            if watched.isWindow():
                apply_window_title_bar(watched)
        return False


_TITLE_FILTER: _WindowTitleFilter | None = None


def install_window_title_filter(app: QApplication) -> None:
    """Один раз ставит фильтр, который оформляет каждое новое окно."""
    global _TITLE_FILTER
    if _is_child_of(_TITLE_FILTER, app):
        return
    _TITLE_FILTER = _WindowTitleFilter(app)
    app.installEventFilter(_TITLE_FILTER)


def apply_native_theme(app: QApplication | None = None) -> None:
    """Согласует системные окна с действующей темой программы."""
    app = app or QApplication.instance()
    if app is None:
        return
    dark = Theme.is_dark()
    # Qt подсказывает стилю и платформе, какой схемы придерживаться: иначе на
    # компьютере с тёмным режимом Windows часть рамок и меню остаётся тёмной.
    try:
        hints = app.styleHints()
        hints.setColorScheme(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)
    except Exception:  # noqa: BLE001 — старые версии Qt без этой возможности
        pass
    # Родной диалог выбора файла красится системой. Если Windows в тёмном
    # режиме, а тема программы светлая, системное окно вышло бы тёмным —
    # показываем собственный диалог Qt: он оформлен QSS и переведён.
    native_mismatch = not dark and os_prefers_dark_apps()
    app.setAttribute(
        Qt.ApplicationAttribute.AA_DontUseNativeDialogs, native_mismatch
    )
    if native_mismatch:
        install_system_translations(app)
    refresh_window_titles(app)


__all__ = [
    "apply_native_theme",
    "apply_window_title_bar",
    "install_system_translations",
    "install_window_title_filter",
    "os_prefers_dark_apps",
    "refresh_window_titles",
]
