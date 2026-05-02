"""Окно сброса уровней заданий к эталонным.

Перед сбросом администратор видит две колонки:

* «Повышенные» — задания, у которых текущий уровень выше эталонного
  (после пересчёта они стали сложнее, чем заложено в банке заданий).
* «Пониженные» — задания, у которых текущий уровень ниже эталонного.

После подтверждения у всех таких заданий ``level`` приравнивается к
``reference_level``.
"""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.tasks_repository import (
    list_tasks_with_level_diff,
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


class LevelResetWindow:
    """Окно «Сброс уровней заданий к эталонным» для администратора."""

    WINDOW_WIDTH = 1100
    WINDOW_HEIGHT = 720

    def __init__(self, parent=None):
        """Создаёт окно и наполняет его списком заданий с расхождениями."""
        self.parent = parent or _state.nachalo
        self.filepath = _state.filepath

        self.raised_tasks = []
        self.lowered_tasks = []
        self.total_changes = 0

        self.window = tk.Toplevel(self.parent) if self.parent else tk.Toplevel()
        self.window.title("Сброс уровней заданий к эталонным")
        self.window.configure(bg=Theme.BG_BASE)
        self.window.geometry(f"{self.WINDOW_WIDTH}x{self.WINDOW_HEIGHT}")

        self.window.update_idletasks()
        screen_w = self.window.winfo_screenwidth()
        screen_h = self.window.winfo_screenheight()
        x = max(0, (screen_w - self.WINDOW_WIDTH) // 2)
        y = max(0, (screen_h - self.WINDOW_HEIGHT) // 2)
        self.window.geometry(
            f"{self.WINDOW_WIDTH}x{self.WINDOW_HEIGHT}+{x}+{y}"
        )

        try:
            self.window.transient(self.parent)
        except Exception:
            pass
        Utils.safe_grab_set(self.window)
        self.window.lift()
        self.window.focus_force()

        self._load_changes()
        self._build_ui()

    def _load_changes(self):
        """Загружает список заданий с расхождениями уровней."""
        try:
            tasks = list_tasks_with_level_diff(self.filepath)
        except Exception as exc:
            messagebox.showerror(
                "Ошибка",
                f"Не удалось прочитать задания из database.db:\n{exc}",
                parent=self.window,
            )
            tasks = []

        raised = []
        lowered = []
        for task in tasks:
            level = int(task["level"])
            reference = int(task["reference_level"])
            if level > reference:
                raised.append(task)
            elif level < reference:
                lowered.append(task)

        raised.sort(key=lambda t: t["image_path"])
        lowered.sort(key=lambda t: t["image_path"])

        self.raised_tasks = raised
        self.lowered_tasks = lowered
        self.total_changes = len(raised) + len(lowered)

    # ------------------------------------------------------------------ UI

    def _build_ui(self):
        """Строит шапку, тело со списками и нижнюю панель кнопок."""
        self._build_header()
        self._build_body()
        self._build_footer()

    def _build_header(self):
        """Шапка с заголовком и счётчиками."""
        header = tk.Frame(self.window, bg=Theme.PRIMARY)
        header.pack(fill="x", side="top", ipady=14)

        title_box = tk.Frame(header, bg=Theme.PRIMARY)
        title_box.pack(side="left", fill="y", padx=24, pady=4)

        tk.Label(
            title_box,
            text="Сброс уровней заданий",
            bg=Theme.PRIMARY,
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 18, "bold"),
            anchor="w",
        ).pack(anchor="w", pady=(0, 2))

        tk.Label(
            title_box,
            text="Возврат текущего уровня сложности к эталонному",
            bg=Theme.PRIMARY,
            fg="#E6F1FB",
            font=(Theme.FONT_FAMILY_UI, 11),
            anchor="w",
        ).pack(anchor="w", pady=(0, 2))

        chips = tk.Frame(header, bg=Theme.PRIMARY)
        chips.pack(side="right", padx=24, pady=4)

        self._add_chip(
            chips,
            text=f"Повышенных: {len(self.raised_tasks)}",
            bg="#FDE7E9",
            fg=Theme.DANGER_HOVER,
        )
        self._add_chip(
            chips,
            text=f"Пониженных: {len(self.lowered_tasks)}",
            bg="#DFF6DD",
            fg=Theme.SUCCESS_HOVER,
        )
        self._add_chip(
            chips,
            text=f"Всего изменений: {self.total_changes}",
            bg="white",
            fg=Theme.PRIMARY_PRESSED,
        )

    def _add_chip(self, parent, *, text, bg, fg):
        """Маленькая «таблетка»-счётчик в шапке."""
        chip = tk.Label(
            parent,
            text=text,
            bg=bg,
            fg=fg,
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            padx=12,
            pady=4,
        )
        chip.pack(side="left", padx=(8, 0))
        return chip

    def _build_body(self):
        """Тело окна: либо две колонки со списками, либо «изменений нет»."""
        body = tk.Frame(self.window, bg=Theme.BG_BASE)
        body.pack(fill="both", expand=True, padx=16, pady=12)

        if self.total_changes == 0:
            self._build_empty_state(body)
            return

        info = tk.Label(
            body,
            text=(
                "Ниже показано, какие задания изменили уровень относительно "
                "эталонного. После сброса все эти задания вернутся к исходным "
                "значениям сложности."
            ),
            bg=Theme.BG_BASE,
            fg=Theme.TEXT_SECONDARY,
            font=(Theme.FONT_FAMILY_UI, 11),
            justify="left",
            wraplength=self.WINDOW_WIDTH - 60,
            anchor="w",
        )
        info.pack(fill="x", pady=(0, 10))

        columns = tk.Frame(body, bg=Theme.BG_BASE)
        columns.pack(fill="both", expand=True)
        columns.grid_columnconfigure(0, weight=1, uniform="col")
        columns.grid_columnconfigure(1, weight=1, uniform="col")
        columns.grid_rowconfigure(0, weight=1)

        self._build_list_card(
            columns,
            row=0,
            column=0,
            title="Повышенные",
            subtitle="текущий уровень выше эталонного",
            tasks=self.raised_tasks,
            accent=Theme.DANGER,
            accent_bg="#FDE7E9",
            empty_text="Нет заданий, у которых уровень был повышен.",
        )

        self._build_list_card(
            columns,
            row=0,
            column=1,
            title="Пониженные",
            subtitle="текущий уровень ниже эталонного",
            tasks=self.lowered_tasks,
            accent=Theme.SUCCESS,
            accent_bg="#DFF6DD",
            empty_text="Нет заданий, у которых уровень был понижен.",
        )

    def _build_empty_state(self, parent):
        """Состояние «всё совпадает с эталоном»."""
        card = tk.Frame(
            parent,
            bg=Theme.BG_PANEL,
            highlightbackground=Theme.BORDER,
            highlightthickness=1,
        )
        card.pack(fill="both", expand=True)

        inner = tk.Frame(card, bg=Theme.BG_PANEL)
        inner.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(
            inner,
            text="✓",
            bg=Theme.BG_PANEL,
            fg=Theme.SUCCESS,
            font=(Theme.FONT_FAMILY_UI, 56, "bold"),
        ).pack(pady=(0, 8))

        tk.Label(
            inner,
            text="Все уровни заданий уже совпадают с эталонными",
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
        ).pack(pady=(0, 4))

        tk.Label(
            inner,
            text="Сбрасывать нечего — банк заданий в эталонном состоянии.",
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_TERTIARY,
            font=(Theme.FONT_FAMILY_UI, 11),
        ).pack()

    def _build_list_card(
        self,
        parent,
        *,
        row,
        column,
        title,
        subtitle,
        tasks,
        accent,
        accent_bg,
        empty_text,
    ):
        """Карточка со списком заданий одной из категорий."""
        card = tk.Frame(
            parent,
            bg=Theme.BG_PANEL,
            highlightbackground=Theme.BORDER,
            highlightthickness=1,
        )
        card.grid(
            row=row,
            column=column,
            sticky="nsew",
            padx=(0 if column == 0 else 8, 0 if column == 1 else 8),
        )

        head = tk.Frame(card, bg=accent_bg)
        head.pack(fill="x", side="top", ipady=10)

        marker = tk.Frame(head, bg=accent, width=4)
        marker.pack(side="left", fill="y")

        title_box = tk.Frame(head, bg=accent_bg)
        title_box.pack(side="left", fill="y", padx=12, pady=2)

        tk.Label(
            title_box,
            text=title,
            bg=accent_bg,
            fg=Theme.TEXT_PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 13, "bold"),
            anchor="w",
        ).pack(anchor="w", pady=(0, 2))

        tk.Label(
            title_box,
            text=subtitle,
            bg=accent_bg,
            fg=Theme.TEXT_TERTIARY,
            font=(Theme.FONT_FAMILY_UI, 10),
            anchor="w",
        ).pack(anchor="w", pady=(0, 2))

        count_label = tk.Label(
            head,
            text=str(len(tasks)),
            bg=accent_bg,
            fg=accent,
            font=(Theme.FONT_FAMILY_UI, 18, "bold"),
        )
        count_label.pack(side="right", padx=16)

        tree_frame = tk.Frame(card, bg=Theme.BG_PANEL)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

        if not tasks:
            tk.Label(
                tree_frame,
                text=empty_text,
                bg=Theme.BG_PANEL,
                fg=Theme.TEXT_MUTED,
                font=(Theme.FONT_FAMILY_UI, 11, "italic"),
            ).pack(pady=24)
            return

        cols = ("image_path", "current", "arrow", "reference")
        tree = ttk.Treeview(
            tree_frame, columns=cols, show="headings", height=18
        )
        tree.heading("image_path", text="Задание")
        tree.heading("current", text="Текущий")
        tree.heading("arrow", text="")
        tree.heading("reference", text="Эталонный")

        tree.column(
            "image_path", width=140, minwidth=120, anchor="w", stretch=True
        )
        tree.column(
            "current", width=110, minwidth=100, anchor="center", stretch=False
        )
        tree.column(
            "arrow", width=24, minwidth=24, anchor="center", stretch=False
        )
        tree.column(
            "reference", width=120, minwidth=110, anchor="center", stretch=False
        )

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)

        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        for task in tasks:
            tree.insert(
                "",
                "end",
                values=(
                    task["image_path"],
                    _format_level(task["level"]),
                    "→",
                    _format_level(task["reference_level"]),
                ),
            )

    def _build_footer(self):
        """Нижняя панель с кнопками действий."""
        footer = tk.Frame(self.window, bg=Theme.BG_PANEL, height=64)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        separator = tk.Frame(self.window, bg=Theme.BORDER, height=1)
        separator.pack(fill="x", side="bottom")

        hint_text = (
            "Нажмите «Сбросить уровни», чтобы вернуть все показанные задания "
            "к эталонным значениям."
            if self.total_changes
            else "Изменений нет — кнопка сброса недоступна."
        )
        tk.Label(
            footer,
            text=hint_text,
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_TERTIARY,
            font=(Theme.FONT_FAMILY_UI, 10),
        ).pack(side="left", padx=16)

        Theme.secondary_button(
            footer,
            text="Отмена",
            command=self._on_cancel,
            width=120,
        ).pack(side="right", padx=(8, 16), pady=12)

        if self.total_changes > 0:
            Theme.success_button(
                footer,
                text=f"Сбросить уровни ({self.total_changes})",
                command=self._on_confirm_reset,
                width=240,
            ).pack(side="right", padx=8, pady=12)

    # ------------------------------------------------------------- handlers

    def _on_cancel(self):
        """Закрыть окно без изменений."""
        try:
            self.window.destroy()
        except Exception:
            pass

    def _on_confirm_reset(self):
        """Запросить подтверждение и применить сброс."""
        if self.total_changes == 0:
            return

        confirmed = messagebox.askyesno(
            "Подтверждение сброса",
            (
                f"Уровень будет сброшен у {self.total_changes} заданий "
                f"({len(self.raised_tasks)} повышенных и "
                f"{len(self.lowered_tasks)} пониженных).\n\n"
                "Действие необратимо. Продолжить?"
            ),
            parent=self.window,
        )
        if not confirmed:
            return

        try:
            changed = reset_all_levels_to_reference(self.filepath)
        except Exception as exc:
            messagebox.showerror(
                "Ошибка",
                f"Не удалось сбросить уровни заданий:\n{exc}",
                parent=self.window,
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
                f"Уровни сложности сброшены к эталонным: изменено заданий = {changed}"
            )
        except Exception:
            pass

        messagebox.showinfo(
            "Готово",
            f"Уровни заданий сброшены к эталонным.\nИзменено заданий: {changed}.",
            parent=self.window,
        )
        try:
            self.window.destroy()
        except Exception:
            pass
