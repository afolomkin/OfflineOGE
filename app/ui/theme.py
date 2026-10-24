"""Centralised UI theme for the OfflineOGE application.

Цель этого модуля — единый, узнаваемый Windows-подобный стиль (Fluent Design /
Windows 11) для всего приложения. Все остальные модули должны:

1. Использовать **константы цветов и шрифтов** из ``Theme`` вместо магических
   литералов (``"#0078D4"``, ``("Arial", 12)`` и т. п.).
2. Создавать кнопки через фабричные методы ``Theme.primary_button(...)``,
   ``Theme.secondary_button(...)``, ``Theme.danger_button(...)``,
   ``Theme.success_button(...)`` — это даёт одинаковые цвета, скругления,
   шрифты и эффекты hover/press на каждой кнопке.
3. Один раз при старте приложения вызывать ``Theme.apply_global_style(root)``
   — это настраивает ``ttk.Style`` (Treeview, Combobox, кнопки), глобальные
   опции ``Tk``, цвета customtkinter и matplotlib.

Палитра построена вокруг акцента Microsoft Blue (#0078D4) и нейтральной
серой шкалы Windows 11. Все кнопки используют один и тот же набор:
основной (синий), вторичный (светло-серый), успех (зелёный) и опасность
(красный) — это даёт UI единый, «виндовсовский» характер во всех окнах.
"""

from app._deps import *  # noqa: F401,F403
import tkinter as tk
import tkinter.ttk as ttk
import customtkinter as ctk

from app import _state


class Theme:
    """Единый Windows-подобный стиль (Fluent Design) для всего приложения."""

    # ------------------------------------------------------------------ flags
    IS_LINUX = sys.platform.startswith("linux")
    IS_WINDOWS = sys.platform.startswith("win")

    # ------------------------------------------------------------------ fonts
    # На Windows есть Segoe UI, на Linux его обычно нет. Tk, в отличие от Qt,
    # не умеет подставлять «похожий» шрифт: неизвестное семейство молча
    # превращается в bitmap-«fixed». Поэтому семейство подбирается по списку
    # кандидатов в :meth:`resolve_font_family` (вызывается из
    # ``apply_global_style``, когда Tk root уже создан).
    FONT_FAMILY_UI = "Segoe UI"
    FONT_FAMILY_MONO = "Consolas" if not IS_LINUX else "DejaVu Sans Mono"

    FONT_CANDIDATES = (
        "Segoe UI",
        "Segoe UI Variable Static Text",
        "Inter",
        "Noto Sans",
        "Open Sans",
        "Roboto",
        "DejaVu Sans",
        "Liberation Sans",
        "Arial",
    )
    FONT_CANDIDATES_MONO = (
        "Consolas",
        "Cascadia Mono",
        "JetBrains Mono",
        "DejaVu Sans Mono",
        "Liberation Mono",
    )

    BASE_FONT_SMALL = 10
    BASE_FONT_NORMAL = 12
    BASE_FONT_LARGE = 13
    BASE_FONT_XLARGE = 17
    BASE_FONT_XXLARGE = 22

    FONT_SMALL = (FONT_FAMILY_UI, BASE_FONT_SMALL)
    FONT_SMALL_BOLD = (FONT_FAMILY_UI, BASE_FONT_SMALL, "bold")
    FONT_NORMAL = (FONT_FAMILY_UI, BASE_FONT_NORMAL)
    FONT_NORMAL_BOLD = (FONT_FAMILY_UI, BASE_FONT_NORMAL, "bold")
    FONT_LARGE = (FONT_FAMILY_UI, BASE_FONT_LARGE)
    FONT_LARGE_BOLD = (FONT_FAMILY_UI, BASE_FONT_LARGE, "bold")
    FONT_XLARGE = (FONT_FAMILY_UI, BASE_FONT_XLARGE, "bold")
    FONT_XXLARGE = (FONT_FAMILY_UI, BASE_FONT_XXLARGE, "bold")

    # ------------------------------------------------------------ palette: brand
    # Microsoft Fluent / Windows 11 accent
    PRIMARY = "#0078D4"          # accent / основной
    PRIMARY_HOVER = "#106EBE"    # hover (немного темнее)
    PRIMARY_PRESSED = "#005A9E"  # pressed / focus border
    PRIMARY_LIGHT = "#DEECF9"    # фон выделения, ховер для светлых кнопок

    SUCCESS = "#107C10"          # Microsoft green
    SUCCESS_HOVER = "#0E6E0E"
    SUCCESS_LIGHT = "#DFF6DD"

    DANGER = "#D13438"           # Microsoft red
    DANGER_HOVER = "#A4262C"
    DANGER_LIGHT = "#FDE7E9"

    WARNING = "#F7630C"          # Microsoft orange
    WARNING_HOVER = "#D9540B"
    WARNING_LIGHT = "#FFF4CE"

    INFO = "#2B88D8"
    INFO_HOVER = "#1A7BC5"

    # ------------------------------------------------------- palette: surfaces
    # Светлая тема в духе Windows 11 (Mica / Acrylic неактивные).
    BG_BASE = "#F3F3F3"           # фон главного окна
    BG_PANEL = "#FFFFFF"          # карточки, формы
    BG_CARD = "#FAFAFA"           # альтернативный фон карточек
    BG_HOVER = "#F5F5F5"          # hover светлых поверхностей
    BG_ACTIVE = "#EAEAEA"         # pressed
    BG_SUBTLE = "#F8F9FA"         # фон секций / подзаголовков

    # Sidebar (тёмная навигация — узнаваемый для Windows-приложений тёмный
    # рельс слева).
    SIDEBAR = "#2B2B2B"
    SIDEBAR_HOVER = "#0078D4"
    SIDEBAR_PRESSED = "#005A9E"
    SIDEBAR_TEXT = "#FFFFFF"
    SIDEBAR_TEXT_MUTED = "#B0B0B0"
    SIDEBAR_INDICATOR = "#0078D4"

    # ------------------------------------------------------ palette: borders
    BORDER = "#E1E1E1"
    BORDER_STRONG = "#C8C8C8"
    BORDER_FOCUS = "#0078D4"
    DIVIDER = "#EDEDED"

    # ------------------------------------------------------- palette: text
    TEXT_PRIMARY = "#1F1F1F"     # основной текст
    TEXT_SECONDARY = "#424242"   # вторичный текст
    TEXT_TERTIARY = "#616161"    # подписи, мелкий текст
    TEXT_MUTED = "#8A8886"       # подсказки, плейсхолдеры
    TEXT_DISABLED = "#A0A0A0"
    TEXT_ON_PRIMARY = "#FFFFFF"  # текст на акцентном фоне
    TEXT_LINK = "#0078D4"

    # ----------------------------------------------------------- legacy aliases
    # Чтобы не ломать старые модули, экспортируем имена, которые они уже
    # используют. Новые модули должны опираться на ``BG_BASE`` / ``PRIMARY`` /
    # ``SIDEBAR`` напрямую.
    BG_COLOR = BG_BASE
    LEFT_PANEL_COLOR = SIDEBAR
    BUTTON_ACTIVE_COLOR = PRIMARY
    SUCCESS_COLOR = SUCCESS
    ERROR_COLOR = DANGER

    # -------------------------------------------------------- chart palettes
    # Унифицированные палитры для matplotlib/seaborn, чтобы графики
    # перекликались с акцентом приложения.
    CHART_PRIMARY = ("#0078D4", "#2B88D8", "#5AB1E8", "#A6D5F2", "#005A9E")
    CHART_QUALITATIVE = (
        "#0078D4",  # синий
        "#107C10",  # зелёный
        "#F7630C",  # оранжевый
        "#5C2D91",  # фиолетовый
        "#E81123",  # красный
        "#00B7C3",  # бирюзовый
        "#B4A0FF",  # сиреневый
        "#FFB900",  # жёлтый
    )
    CHART_GRID = "#E1E1E1"
    CHART_AXIS = "#8A8886"

    # ---------------------------------------------------------- ctk fonts
    _ctk_fonts_initialized = False
    CTK_SMALL = None
    CTK_SMALL_BOLD = None
    CTK_NORMAL = None
    CTK_NORMAL_BOLD = None
    CTK_LARGE = None
    CTK_LARGE_BOLD = None
    CTK_XLARGE = None
    CTK_XXLARGE = None

    _global_style_applied = False

    # =====================================================================
    # Font helpers
    # =====================================================================

    @classmethod
    def _rebuild_font_constants(cls):
        """Пересобирает кортежи ``FONT_*`` под текущее семейство шрифта."""
        family = cls.FONT_FAMILY_UI
        cls.FONT_SMALL = (family, cls.BASE_FONT_SMALL)
        cls.FONT_SMALL_BOLD = (family, cls.BASE_FONT_SMALL, "bold")
        cls.FONT_NORMAL = (family, cls.BASE_FONT_NORMAL)
        cls.FONT_NORMAL_BOLD = (family, cls.BASE_FONT_NORMAL, "bold")
        cls.FONT_LARGE = (family, cls.BASE_FONT_LARGE)
        cls.FONT_LARGE_BOLD = (family, cls.BASE_FONT_LARGE, "bold")
        cls.FONT_XLARGE = (family, cls.BASE_FONT_XLARGE, "bold")
        cls.FONT_XXLARGE = (family, cls.BASE_FONT_XXLARGE, "bold")
        # CTkFont'ы создаются лениво и должны быть пересозданы с новым семейством.
        cls._ctk_fonts_initialized = False
        cls.CTK_SMALL = None
        cls.CTK_SMALL_BOLD = None
        cls.CTK_NORMAL = None
        cls.CTK_NORMAL_BOLD = None
        cls.CTK_LARGE = None
        cls.CTK_LARGE_BOLD = None
        cls.CTK_XLARGE = None
        cls.CTK_XXLARGE = None

    @classmethod
    def resolve_font_family(cls, root=None):
        """Подбирает установленное в системе семейство шрифта.

        На Windows первым находится ``Segoe UI``, на Linux — ближайший
        доступный аналог. Без этого Tk подставляет ``fixed`` и все окна
        выглядят «из другого приложения».
        """
        try:
            import tkinter.font as tkfont

            families = tkfont.families(root)
        except Exception:
            families = ()

        lookup = {str(name).strip().lower(): str(name) for name in families}

        for candidate in cls.FONT_CANDIDATES:
            found = lookup.get(candidate.lower())
            if found:
                cls.FONT_FAMILY_UI = found
                break

        for candidate in cls.FONT_CANDIDATES_MONO:
            found = lookup.get(candidate.lower())
            if found:
                cls.FONT_FAMILY_MONO = found
                break

        cls._rebuild_font_constants()
        return cls.FONT_FAMILY_UI

    @classmethod
    def ensure_ctk_fonts(cls):
        """Инициализирует CTkFont при первом обращении (требует Tk root)."""
        if cls._ctk_fonts_initialized:
            return

        cls.CTK_SMALL = ctk.CTkFont(
            family=cls.FONT_FAMILY_UI, size=cls.scale_font_size(cls.BASE_FONT_SMALL)
        )
        cls.CTK_SMALL_BOLD = ctk.CTkFont(
            family=cls.FONT_FAMILY_UI,
            size=cls.scale_font_size(cls.BASE_FONT_SMALL),
            weight="bold",
        )
        cls.CTK_NORMAL = ctk.CTkFont(
            family=cls.FONT_FAMILY_UI, size=cls.scale_font_size(cls.BASE_FONT_NORMAL)
        )
        cls.CTK_NORMAL_BOLD = ctk.CTkFont(
            family=cls.FONT_FAMILY_UI,
            size=cls.scale_font_size(cls.BASE_FONT_NORMAL),
            weight="bold",
        )
        cls.CTK_LARGE = ctk.CTkFont(
            family=cls.FONT_FAMILY_UI,
            size=cls.scale_font_size(cls.BASE_FONT_LARGE),
            weight="bold",
        )
        cls.CTK_LARGE_BOLD = cls.CTK_LARGE
        cls.CTK_XLARGE = ctk.CTkFont(
            family=cls.FONT_FAMILY_UI,
            size=cls.scale_font_size(cls.BASE_FONT_XLARGE),
            weight="bold",
        )
        cls.CTK_XXLARGE = ctk.CTkFont(
            family=cls.FONT_FAMILY_UI,
            size=cls.scale_font_size(cls.BASE_FONT_XXLARGE),
            weight="bold",
        )
        cls._ctk_fonts_initialized = True

    @staticmethod
    def scale_font_size(base_size):
        """Масштабирует размер шрифта по ``_state.SCALE_FACTOR``."""
        return int(base_size * _state.SCALE_FACTOR)

    @staticmethod
    def gray_blue_gradient(ratio):
        """Возвращает очень бледный нейтрально-серый фон (0.0–1.0).

        Используется в таблицах «Отчёт навыков» и «Проблемные навыки».
        Градиент намеренно почти незаметный: он разделяет строки, но не
        отвлекает от данных и не требует белого текста.
        """
        try:
            ratio = max(0.0, min(1.0, float(ratio)))
        except (TypeError, ValueError):
            ratio = 0.0

        stops = (
            (0.0, (250, 251, 252)),   # почти белый
            (0.35, (246, 248, 250)),
            (0.70, (240, 242, 246)),
            (1.0, (232, 235, 240)),   # бледный нейтрально-серый
        )
        for index in range(len(stops) - 1):
            left_pos, left_rgb = stops[index]
            right_pos, right_rgb = stops[index + 1]
            if ratio <= right_pos:
                span = right_pos - left_pos
                factor = 0.0 if span <= 0 else (ratio - left_pos) / span
                rgb = tuple(
                    int(round(left + (right - left) * factor))
                    for left, right in zip(left_rgb, right_rgb)
                )
                return "#%02x%02x%02x" % rgb

        return "#e8ebf0"

    @staticmethod
    def fix_cyrillic_input(widget):
        """Корректный ввод кириллицы в ``ctk.CTkEntry`` под Linux."""
        if not Theme.IS_LINUX:
            return

        def _on_key_press(event):
            if _state.utils is not None:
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
        """Глобальные параметры matplotlib (шрифты, сетки, оси)."""
        family = Theme.FONT_FAMILY_UI
        # Matplotlib ищет шрифты сам и предупреждает, если имени нет в его
        # кэше. Оставляем цепочку — он возьмёт первый доступный.
        plt.rcParams["font.family"] = "sans-serif"
        plt.rcParams["font.sans-serif"] = [family, "DejaVu Sans", "sans-serif"]
        plt.rcParams["font.size"] = Theme.scale_font_size(11)
        plt.rcParams["axes.titlesize"] = Theme.scale_font_size(14)
        plt.rcParams["axes.labelsize"] = Theme.scale_font_size(12)
        plt.rcParams["xtick.labelsize"] = Theme.scale_font_size(10)
        plt.rcParams["ytick.labelsize"] = Theme.scale_font_size(10)
        plt.rcParams["legend.fontsize"] = Theme.scale_font_size(10)
        plt.rcParams["figure.titlesize"] = Theme.scale_font_size(16)
        plt.rcParams["axes.edgecolor"] = Theme.CHART_AXIS
        plt.rcParams["axes.labelcolor"] = Theme.TEXT_SECONDARY
        plt.rcParams["xtick.color"] = Theme.TEXT_SECONDARY
        plt.rcParams["ytick.color"] = Theme.TEXT_SECONDARY
        plt.rcParams["axes.titlecolor"] = Theme.TEXT_PRIMARY
        plt.rcParams["grid.color"] = Theme.CHART_GRID
        plt.rcParams["grid.linewidth"] = 0.7

    # =====================================================================
    # Global style application
    # =====================================================================

    @classmethod
    def apply_global_style(cls, root=None):
        """Настроить глобальный стиль приложения (ttk, ctk, matplotlib).

        Должно вызываться один раз после создания первого Tk root и до того,
        как создаются виджеты, на которые стиль должен повлиять.
        """
        if cls._global_style_applied:
            return
        cls._global_style_applied = True

        # ---------- font family ------------------------------------------
        # Обязательно до настройки ttk/ctk/matplotlib: ниже везде
        # используется FONT_FAMILY_UI.
        cls.resolve_font_family(root)

        # ---------- customtkinter ----------------------------------------
        try:
            ctk.set_appearance_mode("light")
            ctk.set_default_color_theme("blue")
            ctk.DrawEngine.preferred_drawing_method = "polygon_shapes"
        except Exception:
            pass

        # ---------- matplotlib -------------------------------------------
        cls.configure_matplotlib_fonts()

        # ---------- ttk styles -------------------------------------------
        try:
            style = ttk.Style()
            try:
                style.theme_use("clam")  # самая «настраиваемая» тема ttk
            except Exception:
                pass

            normal_size = cls.scale_font_size(cls.BASE_FONT_NORMAL)
            small_size = cls.scale_font_size(cls.BASE_FONT_SMALL)

            # Базовый стиль
            style.configure(
                ".",
                font=(cls.FONT_FAMILY_UI, normal_size),
                background=cls.BG_BASE,
                foreground=cls.TEXT_PRIMARY,
            )

            # Treeview — таблицы статистики, журнал заданий и т. п.
            style.configure(
                "Treeview",
                background=cls.BG_PANEL,
                fieldbackground=cls.BG_PANEL,
                foreground=cls.TEXT_PRIMARY,
                rowheight=int(34 * _state.SCALE_FACTOR),
                font=(cls.FONT_FAMILY_UI, normal_size),
                borderwidth=0,
            )
            style.map(
                "Treeview",
                background=[("selected", cls.PRIMARY_LIGHT)],
                foreground=[("selected", cls.TEXT_PRIMARY)],
            )
            style.configure(
                "Treeview.Heading",
                background=cls.PRIMARY,
                foreground=cls.TEXT_ON_PRIMARY,
                font=(cls.FONT_FAMILY_UI, normal_size, "bold"),
                padding=(8, 6),
                relief="flat",
                borderwidth=0,
            )
            style.map(
                "Treeview.Heading",
                background=[("active", cls.PRIMARY_HOVER)],
            )

            # Combobox
            style.configure(
                "TCombobox",
                font=(cls.FONT_FAMILY_UI, normal_size),
                fieldbackground=cls.BG_PANEL,
                background=cls.BG_PANEL,
                foreground=cls.TEXT_PRIMARY,
                selectbackground=cls.PRIMARY_LIGHT,
                selectforeground=cls.TEXT_PRIMARY,
                bordercolor=cls.BORDER,
                arrowcolor=cls.TEXT_SECONDARY,
                padding=4,
            )
            style.map(
                "TCombobox",
                fieldbackground=[("readonly", cls.BG_PANEL)],
                bordercolor=[("focus", cls.BORDER_FOCUS)],
            )

            # Entry
            style.configure(
                "TEntry",
                fieldbackground=cls.BG_PANEL,
                background=cls.BG_PANEL,
                foreground=cls.TEXT_PRIMARY,
                bordercolor=cls.BORDER,
                padding=4,
            )
            style.map(
                "TEntry",
                bordercolor=[("focus", cls.BORDER_FOCUS)],
            )

            # ttk.Button
            style.configure(
                "TButton",
                font=(cls.FONT_FAMILY_UI, normal_size),
                background=cls.BG_HOVER,
                foreground=cls.TEXT_PRIMARY,
                bordercolor=cls.BORDER,
                padding=(12, 6),
                relief="flat",
            )
            style.map(
                "TButton",
                background=[
                    ("active", cls.BG_ACTIVE),
                    ("pressed", cls.BG_ACTIVE),
                ],
                foreground=[("disabled", cls.TEXT_DISABLED)],
            )

            # Accent (primary) ttk.Button
            style.configure(
                "Accent.TButton",
                font=(cls.FONT_FAMILY_UI, normal_size, "bold"),
                background=cls.PRIMARY,
                foreground=cls.TEXT_ON_PRIMARY,
                bordercolor=cls.PRIMARY,
                padding=(14, 7),
                relief="flat",
            )
            style.map(
                "Accent.TButton",
                background=[
                    ("active", cls.PRIMARY_HOVER),
                    ("pressed", cls.PRIMARY_PRESSED),
                    ("disabled", cls.BG_ACTIVE),
                ],
                foreground=[("disabled", cls.TEXT_DISABLED)],
            )

            # Danger ttk.Button
            style.configure(
                "Danger.TButton",
                font=(cls.FONT_FAMILY_UI, normal_size, "bold"),
                background=cls.DANGER,
                foreground=cls.TEXT_ON_PRIMARY,
                bordercolor=cls.DANGER,
                padding=(14, 7),
                relief="flat",
            )
            style.map(
                "Danger.TButton",
                background=[
                    ("active", cls.DANGER_HOVER),
                    ("pressed", cls.DANGER_HOVER),
                ],
            )

            # Success ttk.Button
            style.configure(
                "Success.TButton",
                font=(cls.FONT_FAMILY_UI, normal_size, "bold"),
                background=cls.SUCCESS,
                foreground=cls.TEXT_ON_PRIMARY,
                bordercolor=cls.SUCCESS,
                padding=(14, 7),
                relief="flat",
            )
            style.map(
                "Success.TButton",
                background=[
                    ("active", cls.SUCCESS_HOVER),
                    ("pressed", cls.SUCCESS_HOVER),
                ],
            )

            # ttk.Label
            style.configure(
                "TLabel",
                font=(cls.FONT_FAMILY_UI, normal_size),
                background=cls.BG_BASE,
                foreground=cls.TEXT_PRIMARY,
            )
            style.configure(
                "Heading.TLabel",
                font=(cls.FONT_FAMILY_UI, cls.scale_font_size(cls.BASE_FONT_LARGE), "bold"),
                background=cls.BG_BASE,
                foreground=cls.TEXT_PRIMARY,
            )
            style.configure(
                "Subtle.TLabel",
                font=(cls.FONT_FAMILY_UI, small_size),
                background=cls.BG_BASE,
                foreground=cls.TEXT_TERTIARY,
            )

            # Notebook / tab style — узнаваемые «вкладки» Windows 11
            style.configure(
                "TNotebook",
                background=cls.BG_BASE,
                borderwidth=0,
                tabmargins=(4, 4, 4, 0),
            )
            style.configure(
                "TNotebook.Tab",
                font=(cls.FONT_FAMILY_UI, normal_size),
                padding=(14, 6),
                background=cls.BG_BASE,
                foreground=cls.TEXT_SECONDARY,
                borderwidth=0,
            )
            style.map(
                "TNotebook.Tab",
                background=[
                    ("selected", cls.BG_PANEL),
                    ("active", cls.BG_HOVER),
                ],
                foreground=[
                    ("selected", cls.PRIMARY),
                    ("active", cls.TEXT_PRIMARY),
                ],
            )

            # Progressbar — Windows-style
            style.configure(
                "TProgressbar",
                background=cls.PRIMARY,
                troughcolor=cls.BG_ACTIVE,
                bordercolor=cls.BG_ACTIVE,
                lightcolor=cls.PRIMARY,
                darkcolor=cls.PRIMARY,
            )

            # Scrollbar
            style.configure(
                "TScrollbar",
                background=cls.BG_HOVER,
                bordercolor=cls.BG_HOVER,
                arrowcolor=cls.TEXT_SECONDARY,
                troughcolor=cls.BG_BASE,
            )
        except Exception:
            pass

        # ---------- Tk option_add (Tk 1.0 виджеты) ------------------------
        if root is not None:
            try:
                normal_size = cls.scale_font_size(cls.BASE_FONT_NORMAL)
                root.option_add("*Font", (cls.FONT_FAMILY_UI, normal_size))
                root.option_add("*Background", cls.BG_BASE)
                root.option_add("*Foreground", cls.TEXT_PRIMARY)
                root.option_add("*selectBackground", cls.PRIMARY_LIGHT)
                root.option_add("*selectForeground", cls.TEXT_PRIMARY)
                root.option_add("*Entry.Background", cls.BG_PANEL)
                root.option_add("*Entry.Foreground", cls.TEXT_PRIMARY)
                root.option_add("*Entry.relief", "flat")
                root.option_add("*Entry.highlightThickness", 1)
                root.option_add("*Entry.highlightBackground", cls.BORDER)
                root.option_add("*Entry.highlightColor", cls.BORDER_FOCUS)
                root.option_add("*Listbox.Background", cls.BG_PANEL)
                root.option_add("*Listbox.Foreground", cls.TEXT_PRIMARY)
                root.option_add("*Listbox.selectBackground", cls.PRIMARY_LIGHT)
                root.option_add("*Menu.Background", cls.BG_PANEL)
                root.option_add("*Menu.activeBackground", cls.PRIMARY_LIGHT)
                root.option_add("*Menu.activeForeground", cls.TEXT_PRIMARY)
            except Exception:
                pass

    # =====================================================================
    # Button factories — главное оружие унификации стиля
    # =====================================================================

    @classmethod
    def _ctk_button_kwargs(cls, fg, hover, text="white", border=None, radius=6, **extra):
        """Базовые параметры для всех ``CTkButton`` в Theme-стиле."""
        kwargs = {
            "fg_color": fg,
            "hover_color": hover,
            "text_color": text,
            "corner_radius": radius,
            "border_width": 0,
            "font": ctk.CTkFont(
                family=cls.FONT_FAMILY_UI,
                size=cls.scale_font_size(cls.BASE_FONT_NORMAL),
                weight="bold",
            ),
        }
        if border is not None:
            kwargs["border_color"] = border
            kwargs["border_width"] = 1
        kwargs.update(extra)
        return kwargs

    @classmethod
    def primary_button(cls, parent, text="", **kwargs):
        """Главная (акцентная) кнопка действия — синий фон, белый текст."""
        cls.ensure_ctk_fonts()
        base = cls._ctk_button_kwargs(cls.PRIMARY, cls.PRIMARY_HOVER, "white")
        base.update(kwargs)
        return ctk.CTkButton(parent, text=text, **base)

    @classmethod
    def secondary_button(cls, parent, text="", **kwargs):
        """Вторичная кнопка — светло-серый фон, тёмный текст, рамка."""
        cls.ensure_ctk_fonts()
        base = cls._ctk_button_kwargs(
            cls.BG_PANEL,
            cls.BG_HOVER,
            cls.TEXT_PRIMARY,
            border=cls.BORDER_STRONG,
        )
        base.update(kwargs)
        return ctk.CTkButton(parent, text=text, **base)

    @classmethod
    def success_button(cls, parent, text="", **kwargs):
        """Успех / подтверждение — зелёный фон, белый текст."""
        cls.ensure_ctk_fonts()
        base = cls._ctk_button_kwargs(cls.SUCCESS, cls.SUCCESS_HOVER, "white")
        base.update(kwargs)
        return ctk.CTkButton(parent, text=text, **base)

    @classmethod
    def danger_button(cls, parent, text="", **kwargs):
        """Опасное действие (удалить, закрыть тест) — красный фон."""
        cls.ensure_ctk_fonts()
        base = cls._ctk_button_kwargs(cls.DANGER, cls.DANGER_HOVER, "white")
        base.update(kwargs)
        return ctk.CTkButton(parent, text=text, **base)

    @classmethod
    def warning_button(cls, parent, text="", **kwargs):
        """Предупреждение / внимание — оранжевый фон."""
        cls.ensure_ctk_fonts()
        base = cls._ctk_button_kwargs(cls.WARNING, cls.WARNING_HOVER, "white")
        base.update(kwargs)
        return ctk.CTkButton(parent, text=text, **base)

    @classmethod
    def ghost_button(cls, parent, text="", **kwargs):
        """Прозрачная кнопка для заголовков (например, ✕ в шапке)."""
        cls.ensure_ctk_fonts()
        base = cls._ctk_button_kwargs(
            "transparent", cls.PRIMARY_PRESSED, "white", radius=4
        )
        base.update(kwargs)
        return ctk.CTkButton(parent, text=text, **base)

    # =====================================================================
    # Frame / label / entry factories
    # =====================================================================

    @classmethod
    def header_frame(cls, parent, height=56, color=None, **kwargs):
        """Шапка окна (синяя полоса в Windows-стиле)."""
        return ctk.CTkFrame(
            parent,
            fg_color=color or cls.PRIMARY,
            height=height,
            corner_radius=0,
            **kwargs,
        )

    @classmethod
    def header_title(cls, parent, text, **kwargs):
        """Заголовок внутри ``header_frame`` — белый, крупный."""
        cls.ensure_ctk_fonts()
        font = kwargs.pop(
            "font",
            ctk.CTkFont(
                family=cls.FONT_FAMILY_UI,
                size=cls.scale_font_size(cls.BASE_FONT_LARGE),
                weight="bold",
            ),
        )
        return ctk.CTkLabel(
            parent,
            text=text,
            font=font,
            text_color=kwargs.pop("text_color", "white"),
            **kwargs,
        )

    @classmethod
    def card_frame(cls, parent, **kwargs):
        """Карточка — белый фон со скруглением."""
        kwargs.setdefault("fg_color", cls.BG_PANEL)
        kwargs.setdefault("corner_radius", 8)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", cls.BORDER)
        return ctk.CTkFrame(parent, **kwargs)

    @classmethod
    def panel_frame(cls, parent, **kwargs):
        """Базовая панель — без рамки, с фоном страницы."""
        kwargs.setdefault("fg_color", cls.BG_BASE)
        kwargs.setdefault("corner_radius", 0)
        return ctk.CTkFrame(parent, **kwargs)

    @classmethod
    def title_label(cls, parent, text, **kwargs):
        """Крупный заголовок страницы."""
        cls.ensure_ctk_fonts()
        kwargs.setdefault(
            "font",
            ctk.CTkFont(
                family=cls.FONT_FAMILY_UI,
                size=cls.scale_font_size(cls.BASE_FONT_XLARGE),
                weight="bold",
            ),
        )
        kwargs.setdefault("text_color", cls.TEXT_PRIMARY)
        return ctk.CTkLabel(parent, text=text, **kwargs)

    @classmethod
    def subtitle_label(cls, parent, text, **kwargs):
        """Подпись / приглушённый текст."""
        cls.ensure_ctk_fonts()
        kwargs.setdefault(
            "font",
            ctk.CTkFont(
                family=cls.FONT_FAMILY_UI,
                size=cls.scale_font_size(cls.BASE_FONT_NORMAL),
            ),
        )
        kwargs.setdefault("text_color", cls.TEXT_TERTIARY)
        return ctk.CTkLabel(parent, text=text, **kwargs)

    @classmethod
    def body_label(cls, parent, text, **kwargs):
        """Обычный текст в теле окна."""
        cls.ensure_ctk_fonts()
        kwargs.setdefault(
            "font",
            ctk.CTkFont(
                family=cls.FONT_FAMILY_UI,
                size=cls.scale_font_size(cls.BASE_FONT_NORMAL),
            ),
        )
        kwargs.setdefault("text_color", cls.TEXT_PRIMARY)
        return ctk.CTkLabel(parent, text=text, **kwargs)

    @classmethod
    def themed_entry(cls, parent, **kwargs):
        """Однострочное поле ввода в стиле Windows."""
        kwargs.setdefault("fg_color", cls.BG_PANEL)
        kwargs.setdefault("border_color", cls.BORDER)
        kwargs.setdefault("text_color", cls.TEXT_PRIMARY)
        kwargs.setdefault("corner_radius", 4)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("height", 32)
        return ctk.CTkEntry(parent, **kwargs)
