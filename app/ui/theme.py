"""Auto-split from start.py (classes: Theme)."""

from app._deps import *  # noqa: F401,F403
from app import _state


class Theme:
    """
    Централизация настроек стиля (шрифты и цвета) для кросс-платформенности.
    """

    IS_LINUX = sys.platform.startswith("linux")

    FONT_FAMILY_UI = "Segoe UI" if IS_LINUX else "Arial"
    FONT_FAMILY_MONO = "Segoe UI" if IS_LINUX else "Arial"


    BASE_FONT_SMALL = 9
    BASE_FONT_NORMAL = 11
    BASE_FONT_LARGE = 14
    BASE_FONT_XLARGE = 18
    BASE_FONT_XXLARGE = 42

    FONT_SMALL = (FONT_FAMILY_UI, 9)
    FONT_SMALL_BOLD = (FONT_FAMILY_UI, 9)
    FONT_NORMAL = (FONT_FAMILY_UI, 11)
    FONT_NORMAL_BOLD = (FONT_FAMILY_UI, 11)

    FONT_LARGE = (FONT_FAMILY_UI, 14)
    FONT_XLARGE = (FONT_FAMILY_UI, 18)
    FONT_XXLARGE = (FONT_FAMILY_UI, 42)


    BG_COLOR = "#f8fafc"
    LEFT_PANEL_COLOR = "#3a3a3a"
    BUTTON_ACTIVE_COLOR = "#3EB489"
    SUCCESS_COLOR = "#10b981"
    ERROR_COLOR = "#ef4444"


    _ctk_fonts_initialized = False
    CTK_SMALL = None
    CTK_SMALL_BOLD = None
    CTK_NORMAL = None
    CTK_NORMAL_BOLD = None
    CTK_LARGE = None
    CTK_XLARGE = None
    CTK_XXLARGE = None

    @classmethod
    def ensure_ctk_fonts(cls):
        """Инициализирует CTkFont при первом обращении (требует Tk root)."""
        if cls._ctk_fonts_initialized:
            return


        cls.CTK_SMALL = ctk.CTkFont(family=cls.FONT_FAMILY_UI, size=Theme.scale_font_size(cls.BASE_FONT_SMALL))
        cls.CTK_SMALL_BOLD = ctk.CTkFont(
            family=cls.FONT_FAMILY_UI, size=Theme.scale_font_size(cls.BASE_FONT_SMALL), weight="bold"
        )
        cls.CTK_NORMAL = ctk.CTkFont(family=cls.FONT_FAMILY_UI, size=Theme.scale_font_size(cls.BASE_FONT_NORMAL))
        cls.CTK_NORMAL_BOLD = ctk.CTkFont(
            family=cls.FONT_FAMILY_UI, size=Theme.scale_font_size(cls.BASE_FONT_NORMAL), weight="bold"
        )
        cls.CTK_LARGE = ctk.CTkFont(family=cls.FONT_FAMILY_UI, size=Theme.scale_font_size(cls.BASE_FONT_LARGE), weight="bold")
        cls.CTK_XLARGE = ctk.CTkFont(family=cls.FONT_FAMILY_UI, size=Theme.scale_font_size(cls.BASE_FONT_XLARGE), weight="bold")
        cls.CTK_XXLARGE = ctk.CTkFont(family=cls.FONT_FAMILY_UI, size=Theme.scale_font_size(24), weight="bold")
        cls._ctk_fonts_initialized = True

    @staticmethod
    def fix_cyrillic_input(widget):
        """
        Добавляет обработчик для корректного ввода кириллицы в ctk.CTkEntry на Linux.
        """
        if not Theme.IS_LINUX:
            return

        def _on_key_press(event):
            _state.utils.filelog(
                f"Key press char: {event.char!r} | Keycode: {event.keycode} | Keysym: {event.keysym!r}"
            )
            char_to_insert = None

            if event.char and event.char.isprintable():
                char_to_insert = event.char
            elif event.keysym in _state.CYRILLIC_KEYSYM_TO_CHAR:
                char_to_insert = _state.CYRILLIC_KEYSYM_TO_CHAR[event.keysym]

            if char_to_insert:
                event.widget.insert(tk.INSERT, char_to_insert)
                return "break"

        widget.bind("<KeyPress>", _on_key_press)

    @staticmethod
    def configure_matplotlib_fonts():
        """
        Настраивает глобальные параметры шрифтов для matplotlib с учетом масштабирования.
        Вызывается один раз при инициализации приложения.
        """


        plt.rcParams['font.size'] = Theme.scale_font_size(10)
        plt.rcParams['axes.titlesize'] = Theme.scale_font_size(12)
        plt.rcParams['axes.labelsize'] = Theme.scale_font_size(10)
        plt.rcParams['xtick.labelsize'] = Theme.scale_font_size(9)
        plt.rcParams['ytick.labelsize'] = Theme.scale_font_size(9)
        plt.rcParams['legend.fontsize'] = Theme.scale_font_size(9)
        plt.rcParams['figure.titlesize'] = Theme.scale_font_size(14)

    @staticmethod
    def scale_font_size(base_size):
        """
        Масштабирует размер шрифта на основе глобального коэффициента масштабирования.

        Args:
            base_size: Базовый размер шрифта

        Returns:
            Масштабированный размер шрифта (целое число)
        """
        return int(base_size * _state.SCALE_FACTOR)

