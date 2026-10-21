"""Встроенная панель сброса уровней заданий к эталонным.

Панель открывается справа в окне администратора (как «Настройки» и
«Корректировка уровней»), показывает все задания с отличием текущего
уровня от ``reference_level`` и применяет сброс только после подтверждения.
"""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.tasks_repository import (
    list_tasks,
    reset_all_levels_to_reference,
)


_LEVEL_NAMES = {0: "лёгкий", 1: "средний", 2: "сложный"}


def _format_level(level):
    """Возвращает текстовое представление уровня сложности."""
    try:
        level_int = int(level)
    except (TypeError, ValueError):
        return str(level)
    name = _LEVEL_NAMES.get(level_int)
    if name is None:
        return str(level_int)
    return f"{level_int} ({name})"


def _tasks_word(count):
    """Согласует слово «задание» с числом."""
    number = abs(int(count)) % 100
    if 11 <= number <= 14:
        return "заданий"
    number %= 10
    if number == 1:
        return "задание"
    if 2 <= number <= 4:
        return "задания"
    return "заданий"


class LevelResetPanel:
    """Встроенная панель «Сброс к эталону»."""

    BG = "#EEF2FF"
    SURFACE = "#FFFFFF"
    BORDER = "#E2E8F0"
    TEXT = "#0F172A"
    MUTED = "#64748B"
    MUTED_LIGHT = "#94A3B8"
    PRIMARY = "#2563EB"
    PRIMARY_HOVER = "#1D4ED8"
    SOFT = "#DBEAFE"
    PALE = "#EFF6FF"
    BLUE_BORDER = "#BFDBFE"
    SUCCESS = "#16A34A"
    SUCCESS_HOVER = "#15803D"
    WARNING = "#D97706"
    DANGER = "#DC2626"

    def __init__(self, parent, on_close=None):
        """Создаёт панель внутри ``parent``."""
        self.parent = parent
        self.on_close = on_close
        self.filepath = _state.filepath

        self._diff_tasks = []
        self._raised_tasks = []
        self._lowered_tasks = []
        self._status_text = "Подготовка предварительного просмотра…"
        self._status_color = self.MUTED

        try:
            self.parent.configure(bg=self.BG)
        except Exception:
            pass

        self._setup_styles()
        self._build_ui()
        self.parent.after(120, self._load_preview)

    # ------------------------------------------------------------------
    # Стили
    # ------------------------------------------------------------------
    def _setup_styles(self):
        """Настраивает ttk-стили в палитре остальных разделов."""
        style = ttk.Style(self.parent)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure(
            "Reset.TButton",
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            background=self.SURFACE,
            foreground=self.PRIMARY,
            bordercolor=self.BORDER,
            lightcolor=self.BORDER,
            darkcolor=self.BORDER,
            padding=(12, 6),
            relief="flat",
        )
        style.map(
            "Reset.TButton",
            background=[
                ("active", self.SOFT),
                ("pressed", self.SOFT),
                ("disabled", "#F1F5F9"),
            ],
            foreground=[
                ("active", self.PRIMARY_HOVER),
                ("pressed", self.PRIMARY_HOVER),
                ("disabled", self.MUTED_LIGHT),
            ],
            bordercolor=[
                ("active", self.PRIMARY),
                ("pressed", self.PRIMARY),
            ],
        )

        style.configure(
            "ResetApply.TButton",
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            background=self.SUCCESS,
            foreground="white",
            bordercolor=self.SUCCESS,
            lightcolor=self.SUCCESS,
            darkcolor=self.SUCCESS,
            padding=(14, 7),
            relief="flat",
        )
        style.map(
            "ResetApply.TButton",
            background=[
                ("active", self.SUCCESS_HOVER),
                ("pressed", self.SUCCESS_HOVER),
                ("disabled", "#CBD5E1"),
            ],
            foreground=[
                ("active", "white"),
                ("pressed", "white"),
                ("disabled", "#64748B"),
            ],
            bordercolor=[
                ("active", self.SUCCESS_HOVER),
                ("pressed", self.SUCCESS_HOVER),
                ("disabled", "#CBD5E1"),
            ],
        )

        style.configure(
            "Reset.Treeview",
            background=self.SURFACE,
            fieldbackground=self.SURFACE,
            foreground=self.TEXT,
            rowheight=34,
            borderwidth=0,
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        style.map(
            "Reset.Treeview",
            background=[("selected", self.SOFT)],
            foreground=[("selected", self.TEXT)],
        )
        style.configure(
            "Reset.Treeview.Heading",
            background=self.PALE,
            foreground=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            padding=(6, 8),
            relief="flat",
        )
        style.map(
            "Reset.Treeview.Heading",
            background=[("active", self.SOFT)],
            foreground=[("active", self.TEXT)],
        )
        style.configure(
            "Reset.Vertical.TScrollbar",
            background="#CBD5E1",
            troughcolor="#F1F5F9",
            bordercolor="#F1F5F9",
            arrowcolor=self.MUTED,
        )

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self):
        """Создаёт шапку, пояснение, сводку, таблицу и пустое состояние."""
        # ---- Шапка ----
        header_card = tk.Frame(
            self.parent,
            bg=self.SURFACE,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        header_card.pack(fill="x", padx=16, pady=(14, 12))

        header_inner = tk.Frame(header_card, bg=self.SURFACE)
        header_inner.pack(fill="x", padx=18, pady=12)

        icon_box = tk.Frame(
            header_inner, bg=self.SOFT, width=46, height=46
        )
        icon_box.pack(side="left", padx=(0, 12))
        icon_box.pack_propagate(False)
        tk.Label(
            icon_box,
            text="↺",
            font=("Segoe UI Symbol", 22),
            bg=self.SOFT,
            fg=self.PRIMARY,
        ).pack(expand=True)

        title_col = tk.Frame(header_inner, bg=self.SURFACE)
        title_col.pack(side="left", fill="y")

        title_row = tk.Frame(title_col, bg=self.SURFACE)
        title_row.pack(anchor="w")
        tk.Label(
            title_row,
            text="Сброс уровней к эталону",
            font=(Theme.FONT_FAMILY_UI, 18, "bold"),
            bg=self.SURFACE,
            fg=self.TEXT,
        ).pack(side="left")
        tk.Label(
            title_row,
            text="ОГЭ",
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
            bg=self.SOFT,
            fg=self.PRIMARY,
            padx=8,
            pady=2,
        ).pack(side="left", padx=(8, 0))

        tk.Label(
            title_col,
            text="Возврат сложности к эталонным значениям",
            font=(Theme.FONT_FAMILY_UI, 11),
            bg=self.SURFACE,
            fg=self.MUTED,
        ).pack(anchor="w", pady=(3, 0))

        header_actions = tk.Frame(header_inner, bg=self.SURFACE)
        header_actions.pack(side="right", fill="y")

        back_wrap = tk.Frame(
            header_actions, bg=self.BLUE_BORDER, padx=1, pady=1
        )
        back_wrap.pack(side="left")
        back_btn = tk.Button(
            back_wrap,
            text="←  К записям",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
            bg=self.SURFACE,
            fg=self.PRIMARY,
            activebackground=self.SOFT,
            activeforeground=self.PRIMARY_HOVER,
            bd=0,
            relief="flat",
            padx=14,
            pady=7,
            cursor="hand2",
            command=self._close,
        )
        back_btn.pack()
        back_btn.bind(
            "<Enter>", lambda _e: back_btn.configure(bg=self.SOFT)
        )
        back_btn.bind(
            "<Leave>", lambda _e: back_btn.configure(bg=self.SURFACE)
        )

        # ---- Пояснение ----
        info_card = tk.Frame(
            self.parent,
            bg=self.PALE,
            highlightbackground=self.BLUE_BORDER,
            highlightthickness=1,
        )
        info_card.pack(fill="x", padx=16, pady=(0, 12))

        info_inner = tk.Frame(info_card, bg=self.PALE)
        info_inner.pack(fill="x", padx=14, pady=10)
        tk.Label(
            info_inner,
            text="ⓘ",
            font=("Segoe UI Symbol", 14),
            bg=self.PALE,
            fg=self.PRIMARY,
        ).pack(side="left", padx=(0, 8))
        tk.Label(
            info_inner,
            text="Сброс возвращает текущий уровень каждого задания к "
                 "эталонному (reference_level). Показаны только задания "
                 "с отличиями; действие необратимо.",
            font=(Theme.FONT_FAMILY_UI, 10),
            bg=self.PALE,
            fg=self.MUTED,
            anchor="w",
            justify="left",
            wraplength=900,
        ).pack(side="left", fill="x", expand=True)

        # ---- Сводка ----
        summary_row = tk.Frame(self.parent, bg=self.BG)
        summary_row.pack(fill="x", padx=16, pady=(0, 12))

        self.stat_total = self._make_stat_box(
            summary_row, "Всего заданий", self.PALE, self.PRIMARY, 0
        )
        self.stat_raised = self._make_stat_box(
            summary_row, "Повышенные", "#FFF7ED", self.WARNING, 1
        )
        self.stat_lowered = self._make_stat_box(
            summary_row, "Пониженные", "#F0FDF4", self.SUCCESS, 2
        )
        self.stat_reset = self._make_stat_box(
            summary_row, "К сбросу", "#FEF2F2", self.DANGER, 3
        )

        # ---- Таблица ----
        table_card = tk.Frame(
            self.parent,
            bg=self.SURFACE,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        table_card.pack(fill="both", expand=True, padx=16, pady=(0, 16))

        table_inner = tk.Frame(table_card, bg=self.SURFACE)
        table_inner.pack(fill="both", expand=True, padx=16, pady=12)

        table_header = tk.Frame(table_inner, bg=self.SURFACE)
        table_header.pack(fill="x")

        title_col = tk.Frame(table_header, bg=self.SURFACE)
        title_col.pack(side="left", anchor="w")
        tk.Label(
            title_col,
            text="Предварительный просмотр",
            font=(Theme.FONT_FAMILY_UI, 14, "bold"),
            bg=self.SURFACE,
            fg=self.TEXT,
        ).pack(anchor="w")
        tk.Label(
            title_col,
            text="Задания, которые вернутся к эталонному уровню",
            font=(Theme.FONT_FAMILY_UI, 10),
            bg=self.SURFACE,
            fg=self.MUTED,
        ).pack(anchor="w", pady=(2, 0))

        self.apply_btn = ttk.Button(
            table_header,
            text="Сбросить уровни",
            style="ResetApply.TButton",
            command=self._apply_reset,
        )
        self.apply_btn.pack(side="right")
        self.apply_btn.state(["disabled"])

        self.refresh_btn = ttk.Button(
            table_header,
            text="Обновить",
            style="Reset.TButton",
            command=self._load_preview,
        )
        self.refresh_btn.pack(side="right", padx=(0, 8))

        self.status_label = tk.Label(
            table_inner,
            text=self._status_text,
            font=(Theme.FONT_FAMILY_UI, 10),
            bg=self.SURFACE,
            fg=self._status_color,
            anchor="w",
            justify="left",
            wraplength=900,
        )
        self.status_label.pack(fill="x", pady=(8, 6))

        self.body_frame = tk.Frame(table_inner, bg=self.SURFACE)
        self.body_frame.pack(fill="both", expand=True, pady=(0, 6))

        # ---- Пустое состояние ----
        self.empty_frame = tk.Frame(
            self.body_frame,
            bg="#F0FDF4",
            highlightbackground="#BBF7D0",
            highlightthickness=1,
        )
        empty_inner = tk.Frame(self.empty_frame, bg="#F0FDF4")
        empty_inner.place(relx=0.5, rely=0.5, anchor="center")

        self.empty_icon = tk.Label(
            empty_inner,
            text="✓",
            font=(Theme.FONT_FAMILY_UI, 44, "bold"),
            bg="#F0FDF4",
            fg=self.SUCCESS,
        )
        self.empty_icon.pack(pady=(0, 4))

        self.empty_title = tk.Label(
            empty_inner,
            text="Все уровни уже совпадают с эталонными",
            font=(Theme.FONT_FAMILY_UI, 15, "bold"),
            bg="#F0FDF4",
            fg=self.TEXT,
        )
        self.empty_title.pack(pady=(0, 3))

        self.empty_subtitle = tk.Label(
            empty_inner,
            text="Сбрасывать нечего — банк заданий в эталонном состоянии.",
            font=(Theme.FONT_FAMILY_UI, 10),
            bg="#F0FDF4",
            fg=self.MUTED,
        )
        self.empty_subtitle.pack()

        # ---- Таблица ----
        self.tree_frame = tk.Frame(
            self.body_frame,
            bg=self.SURFACE,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        self.tree_frame.pack(fill="both", expand=True)

        columns = ("num", "task", "current", "reference", "change")
        self.tree = ttk.Treeview(
            self.tree_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
            style="Reset.Treeview",
            height=10,
        )

        headings = {
            "num": "№",
            "task": "Задание",
            "current": "Текущий уровень",
            "reference": "Эталонный уровень",
            "change": "Что сделает сброс",
        }
        for column, text in headings.items():
            self.tree.heading(column, text=text)

        self.tree.column("num", width=55, minwidth=45, anchor="center", stretch=False)
        self.tree.column("task", width=390, minwidth=240, anchor="w", stretch=True)
        self.tree.column("current", width=155, minwidth=130, anchor="center", stretch=False)
        self.tree.column("reference", width=155, minwidth=130, anchor="center", stretch=False)
        self.tree.column("change", width=180, minwidth=145, anchor="center", stretch=False)

        self.tree.tag_configure("raised", background="#FFF7ED", foreground="#9A3412")
        self.tree.tag_configure("lowered", background="#F0FDF4", foreground="#166534")

        scroll = ttk.Scrollbar(
            self.tree_frame,
            orient="vertical",
            command=self.tree.yview,
            style="Reset.Vertical.TScrollbar",
        )
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self.hint_label = tk.Label(
            table_inner,
            text="Нажмите «Сбросить уровни», чтобы вернуть показанные задания "
                 "к эталонным значениям. Действие необратимо.",
            font=(Theme.FONT_FAMILY_UI, 9),
            bg=self.SURFACE,
            fg=self.MUTED_LIGHT,
            anchor="w",
            justify="left",
            wraplength=900,
        )
        self.hint_label.pack(fill="x", pady=(4, 0))

    def _make_stat_box(self, parent, caption, bg, value_fg, index):
        """Создаёт карточку сводки и возвращает Label значения."""
        box = tk.Frame(
            parent,
            bg=bg,
            highlightbackground=self.BORDER,
            highlightthickness=1,
            height=64,
        )
        box.pack(
            side="left",
            fill="x",
            expand=True,
            padx=(0 if index == 0 else 8, 0),
        )
        box.pack_propagate(False)

        value_label = tk.Label(
            box,
            text="—",
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
            bg=bg,
            fg=value_fg,
            anchor="w",
        )
        value_label.pack(fill="x", padx=12, pady=(8, 0))

        tk.Label(
            box,
            text=caption,
            font=(Theme.FONT_FAMILY_UI, 9),
            bg=bg,
            fg=self.MUTED,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 6))
        return value_label

    # ------------------------------------------------------------------
    # Данные
    # ------------------------------------------------------------------
    @staticmethod
    def _task_sort_key(task):
        path = str(task.get("image_path") or "")
        try:
            number = int(path.split("/", 1)[0])
        except (TypeError, ValueError):
            number = 9999
        raised = int(task["level"]) > int(task["reference_level"])
        return (0 if raised else 1, number, path)

    def _load_preview(self):
        """Загружает задания и показывает расхождения с эталоном."""
        try:
            if not self.parent.winfo_exists():
                return
        except Exception:
            return

        try:
            tasks = list_tasks(self.filepath)
        except Exception as exc:
            messagebox.showerror(
                "Ошибка",
                f"Не удалось прочитать задания из database.db:\n{exc}",
                parent=self._top(),
            )
            try:
                _state.utils.filelog(
                    f"Ошибка загрузки сброса уровней: {exc}"
                )
            except Exception:
                pass
            self._diff_tasks = []
            self._raised_tasks = []
            self._lowered_tasks = []
            self._clear_tree()
            self._set_summary(0, 0, 0, 0)
            self.apply_btn.state(["disabled"])
            self.apply_btn.configure(text="Сбросить уровни")
            self._show_empty(
                icon="⚠",
                title="Не удалось загрузить задания",
                subtitle=str(exc),
                color=self.DANGER,
            )
            self._set_status(
                f"Не удалось загрузить задания: {exc}", self.DANGER
            )
            self.hint_label.configure(
                text="Проверьте базу заданий и нажмите «Обновить»."
            )
            return

        if not tasks:
            self._diff_tasks = []
            self._raised_tasks = []
            self._lowered_tasks = []
            self._set_summary(0, 0, 0, 0)
            self.apply_btn.state(["disabled"])
            self.apply_btn.configure(text="Сбросить уровни")
            self._clear_tree()
            self._show_empty(
                icon="ℹ",
                title="В банке заданий пока нет записей",
                subtitle="Сначала добавьте задания для тестов.",
                color=self.PRIMARY,
            )
            self._set_status("Банк заданий пуст.", self.WARNING)
            self.hint_label.configure(
                text="Сброс станет доступен после добавления заданий."
            )
            return

        raised = []
        lowered = []
        for task in tasks:
            level = int(task["level"])
            reference = int(task["reference_level"])
            if level > reference:
                raised.append(task)
            elif level < reference:
                lowered.append(task)

        diffs = sorted(raised + lowered, key=self._task_sort_key)
        raised.sort(key=lambda t: str(t.get("image_path") or ""))
        lowered.sort(key=lambda t: str(t.get("image_path") or ""))

        self._diff_tasks = diffs
        self._raised_tasks = raised
        self._lowered_tasks = lowered

        self._render_preview(len(tasks), diffs, raised, lowered)

    def _render_preview(self, total_tasks, diffs, raised, lowered):
        """Заполняет таблицу и обновляет сводку."""
        self._clear_tree()

        for index, task in enumerate(diffs, 1):
            path = str(task.get("image_path") or "")
            level = int(task["level"])
            reference = int(task["reference_level"])
            is_raised = level > reference
            self.tree.insert(
                "",
                "end",
                values=(
                    str(index),
                    path,
                    _format_level(level),
                    _format_level(reference),
                    "↓ понизить" if is_raised else "↑ повысить",
                ),
                tags=("raised" if is_raised else "lowered",),
            )

        self._set_summary(
            total_tasks, len(raised), len(lowered), len(diffs)
        )

        if diffs:
            self._show_table()
            self.apply_btn.state(["!disabled"])
            self.apply_btn.configure(text=f"Сбросить уровни ({len(diffs)})")
            self._set_status(
                f"Отличий: {len(diffs)} · повышенные: {len(raised)} · "
                f"пониженные: {len(lowered)}",
                self.WARNING,
            )
            self.hint_label.configure(
                text="Нажмите «Сбросить уровни», чтобы вернуть показанные "
                     "задания к эталонным значениям. Действие необратимо."
            )
        else:
            self._show_empty(
                icon="✓",
                title="Все уровни уже совпадают с эталонными",
                subtitle="Сбрасывать нечего — банк заданий в эталонном состоянии.",
                color=self.SUCCESS,
            )
            self.apply_btn.state(["disabled"])
            self.apply_btn.configure(text="Сбросить уровни")
            self._set_status(
                "Все уровни уже совпадают с эталонными.", self.MUTED
            )
            self.hint_label.configure(
                text="Все уровни совпадают с эталоном — сбрасывать нечего."
            )

    # ------------------------------------------------------------------
    # Применение
    # ------------------------------------------------------------------
    def _apply_reset(self):
        """Сбрасывает уровни к эталонным после подтверждения."""
        if not self._diff_tasks:
            return

        # Перед применением сверяем предпросмотр с текущим состоянием БД,
        # чтобы сброс не затронул задания, которых не было в таблице.
        self._load_preview()
        if not self._diff_tasks:
            return

        count = len(self._diff_tasks)
        confirmed = messagebox.askyesno(
            "Подтверждение сброса",
            f"Вернуть к эталонным уровням {count} {_tasks_word(count)}?\n\n"
            f"Повышенные: {len(self._raised_tasks)} · "
            f"пониженные: {len(self._lowered_tasks)}.\n"
            "Действие необратимо.",
            parent=self._top(),
        )
        if not confirmed:
            return

        try:
            changed = reset_all_levels_to_reference(self.filepath)
        except Exception as exc:
            messagebox.showerror(
                "Ошибка",
                f"Не удалось сбросить уровни заданий:\n{exc}",
                parent=self._top(),
            )
            try:
                _state.utils.filelog(
                    f"Ошибка сброса уровней заданий к эталонным: {exc}"
                )
            except Exception:
                pass
            return

        try:
            _state.utils.filelog(
                "Уровни сложности сброшены к эталонным: "
                f"изменено заданий = {changed}"
            )
        except Exception:
            pass

        messagebox.showinfo(
            "Готово",
            f"Уровни заданий сброшены к эталонным.\n"
            f"Обработано: {changed} {_tasks_word(changed)}.",
            parent=self._top(),
        )
        self._load_preview()

    # ------------------------------------------------------------------
    # Служебное
    # ------------------------------------------------------------------
    def _clear_tree(self):
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)

    def _show_table(self):
        """Показывает таблицу вместо пустого состояния."""
        try:
            self.empty_frame.pack_forget()
        except Exception:
            pass
        if not self.tree_frame.winfo_manager():
            self.tree_frame.pack(fill="both", expand=True)

    def _show_empty(self, icon, title, subtitle, color):
        """Показывает большое пустое состояние внутри карточки."""
        try:
            if self.tree_frame.winfo_manager():
                self.tree_frame.pack_forget()
        except Exception:
            pass
        self.empty_icon.configure(text=icon, fg=color)
        self.empty_title.configure(text=title)
        self.empty_subtitle.configure(text=subtitle)
        if not self.empty_frame.winfo_manager():
            self.empty_frame.pack(fill="both", expand=True)

    def _set_summary(self, total, raised, lowered, reset):
        """Обновляет четыре карточки сводки."""
        self.stat_total.configure(text=str(total))
        self.stat_raised.configure(text=str(raised))
        self.stat_lowered.configure(text=str(lowered))
        self.stat_reset.configure(text=str(reset))

    def _set_status(self, text, color):
        """Обновляет строку состояния."""
        self._status_text = text
        self._status_color = color
        if hasattr(self, "status_label"):
            self.status_label.configure(text=text, fg=color)

    def _top(self):
        try:
            return self.parent.winfo_toplevel()
        except Exception:
            return self.parent

    def _close(self):
        if callable(self.on_close):
            self.on_close()


class LevelResetWindow:
    """Совместимость: открывает панель в отдельном окне."""

    def __init__(self, parent=None):
        root = tk.Toplevel(parent or _state.nachalo)
        root.title("Сброс уровней к эталону")
        root.configure(bg=LevelResetPanel.BG)

        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        width = min(1180, max(900, screen_w - 160))
        height = min(820, max(640, screen_h - 100))
        x = (screen_w - width) // 2
        y = (screen_h - height) // 2
        root.geometry(f"{width}x{height}+{x}+{y}")
        root.minsize(880, 600)

        LevelResetPanel(root, on_close=root.destroy)
        root.lift()
        root.attributes("-topmost", True)
        root.after(100, lambda: root.attributes("-topmost", False))
        root.focus_force()
