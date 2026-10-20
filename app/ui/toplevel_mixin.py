"""Auto-split from start.py (classes: SafeCTkToplevelMixin, BaseWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state


class SafeCTkToplevelMixin:
    """Миксин для безопасной работы с CTkToplevel окнами."""

    def _init_safe_window(self):
        """Инициализация безопасного окна. Вызывать после создания self.window."""
        if not hasattr(self, '_after_ids'):
            self._after_ids = []


        if hasattr(self, 'window') and self.window:
            self.window.protocol("WM_DELETE_WINDOW", self._on_closing)

    def _safe_after(self, ms, func):
        """Безопасное планирование задачи с отслеживанием ID."""
        if hasattr(self, 'window') and self.window:
            after_id = self.window.after(ms, func)
            if hasattr(self, '_after_ids'):
                self._after_ids.append(after_id)
            return after_id
        return None

    def _safe_set_topmost(self, value):
        """Безопасная установка topmost атрибута."""
        try:
            if hasattr(self, 'window') and self.window and self.window.winfo_exists():
                self.window.attributes('-topmost', value)
        except Exception:
            pass

    def _on_closing(self):
        """Обработчик закрытия окна."""

        if hasattr(self, '_after_ids'):
            for after_id in self._after_ids:
                try:
                    if hasattr(self, 'window') and self.window:
                        self.window.after_cancel(after_id)
                except Exception:
                    pass
            self._after_ids.clear()


        try:
            if hasattr(self, 'window') and self.window:
                self.window.destroy()
        except Exception:
            pass


class BaseWindow:
    """Базовый класс для всех окон приложения."""

    def __init__(self, title="Окно", geometry=None, parent=None, toplevel=True):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.filepath = _state.filepath
        self.utils = _state.utils
        if toplevel:
            self.window = Toplevel(parent) if parent else Toplevel(_state.nachalo)
        else:
            self.window = Toplevel(_state.nachalo)
        self.window.title(title)
        if geometry:
            self.window.geometry(geometry)

    def center_window(self, width=None, height=None):
        """Центрирование окна на экране."""
        self.window.update_idletasks()
        width = width or self.window.winfo_width()
        height = height or self.window.winfo_height()
        x = (self.window.winfo_screenwidth() // 2) - (width // 2)
        y = (self.window.winfo_screenheight() // 2) - (height // 2)
        self.window.geometry(f"{width}x{height}+{x}+{y}")

    def destroy(self):
        """Закрытие окна."""
        self.window.destroy()

