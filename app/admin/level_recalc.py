"""Встроенная панель корректировки уровней заданий.

Панель открывается справа в окне администратора (как «Настройки»),
показывает предварительный расчёт изменений в виде таблицы и применяет
уровни только после нажатия кнопки «Изменить».
"""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core import settings_repo, test_history_repo
from app.core.tasks_repository import list_tasks, update_task_level


class LevelRecalcPanel:
    """Встроенная панель «Корректировка уровней»."""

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

        self._rows = []
        self._changed_rows = []
        self._preview_period = None
        self._status_text = "Подготовка предварительного просмотра…"
        self._status_color = self.MUTED
        self._start_var = tk.StringVar(master=parent)
        self._end_var = tk.StringVar(master=parent)
        self.only_changes_var = tk.BooleanVar(master=parent, value=False)

        try:
            self.parent.configure(bg=self.BG)
        except Exception:
            pass

        self._setup_styles()
        self._build_ui()
        self._load_default_dates()

        # Первичный расчёт показываем сразу, чтобы таблица не была пустой.
        self.parent.after(120, self._update_preview)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _setup_styles(self):
        """Настраивает ttk-стили в общей палитре настроек."""
        style = ttk.Style(self.parent)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure(
            "Recalc.TEntry",
            fieldbackground=self.SURFACE,
            background=self.SURFACE,
            foreground=self.TEXT,
            bordercolor=self.BORDER,
            lightcolor=self.BORDER,
            darkcolor=self.BORDER,
            padding=(8, 5),
        )
        style.map(
            "Recalc.TEntry",
            bordercolor=[("focus", self.PRIMARY)],
            lightcolor=[("focus", self.PRIMARY)],
            darkcolor=[("focus", self.PRIMARY)],
        )

        style.configure(
            "Recalc.TButton",
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            background=self.SURFACE,
            foreground=self.PRIMARY,
            bordercolor=self.BORDER,
            lightcolor=self.BORDER,
            darkcolor=self.BORDER,
            padding=(10, 6),
            relief="flat",
        )
        style.map(
            "Recalc.TButton",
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

        for name, bg, hover in (
            ("RecalcPrimary.TButton", self.PRIMARY, self.PRIMARY_HOVER),
            ("RecalcApply.TButton", self.SUCCESS, self.SUCCESS_HOVER),
        ):
            style.configure(
                name,
                font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                background=bg,
                foreground="white",
                bordercolor=bg,
                lightcolor=bg,
                darkcolor=bg,
                padding=(14, 7),
                relief="flat",
            )
            style.map(
                name,
                background=[
                    ("active", hover),
                    ("pressed", hover),
                    ("disabled", "#CBD5E1"),
                ],
                foreground=[
                    ("active", "white"),
                    ("pressed", "white"),
                    ("disabled", "#64748B"),
                ],
                bordercolor=[
                    ("active", hover),
                    ("pressed", hover),
                    ("disabled", "#CBD5E1"),
                ],
            )

        style.configure(
            "Recalc.Treeview",
            background=self.SURFACE,
            fieldbackground=self.SURFACE,
            foreground=self.TEXT,
            rowheight=34,
            borderwidth=0,
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        style.map(
            "Recalc.Treeview",
            background=[("selected", self.SOFT)],
            foreground=[("selected", self.TEXT)],
        )
        style.configure(
            "Recalc.Treeview.Heading",
            background=self.PALE,
            foreground=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            padding=(6, 8),
            relief="flat",
        )
        style.map(
            "Recalc.Treeview.Heading",
            background=[("active", self.SOFT)],
            foreground=[("active", self.TEXT)],
        )
        style.configure(
            "Recalc.Vertical.TScrollbar",
            background="#CBD5E1",
            troughcolor="#F1F5F9",
            bordercolor="#F1F5F9",
            arrowcolor=self.MUTED,
        )

    def _build_ui(self):
        """Создаёт шапку, период, сводку и таблицу."""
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
            text="🔄",
            font=("Segoe UI Emoji", 20),
            bg=self.SOFT,
            fg=self.PRIMARY,
        ).pack(expand=True)

        title_col = tk.Frame(header_inner, bg=self.SURFACE)
        title_col.pack(side="left", fill="y")

        title_row = tk.Frame(title_col, bg=self.SURFACE)
        title_row.pack(anchor="w")
        tk.Label(
            title_row,
            text="Корректировка уровней по тестам",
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
            text="Анализ статистики и предварительный просмотр изменений",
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

        # ---- Период ----
        period_card = tk.Frame(
            self.parent,
            bg=self.SURFACE,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        period_card.pack(fill="x", padx=16, pady=(0, 12))

        period_inner = tk.Frame(period_card, bg=self.SURFACE)
        period_inner.pack(fill="x", padx=18, pady=14)

        tk.Label(
            period_inner,
            text="Период анализа",
            font=(Theme.FONT_FAMILY_UI, 13, "bold"),
            bg=self.SURFACE,
            fg=self.TEXT,
        ).pack(anchor="w")

        date_row = tk.Frame(period_inner, bg=self.SURFACE)
        date_row.pack(fill="x", pady=(10, 4))

        tk.Label(
            date_row,
            text="С",
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            bg=self.SURFACE,
            fg=self.MUTED,
        ).pack(side="left", padx=(0, 6))

        ttk.Entry(
            date_row,
            textvariable=self._start_var,
            width=13,
            style="Recalc.TEntry",
        ).pack(side="left")
        ttk.Button(
            date_row,
            text="📅",
            style="Recalc.TButton",
            width=3,
            command=lambda: self._open_calendar(self._start_var),
        ).pack(side="left", padx=(6, 18))

        tk.Label(
            date_row,
            text="По",
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            bg=self.SURFACE,
            fg=self.MUTED,
        ).pack(side="left", padx=(0, 6))

        ttk.Entry(
            date_row,
            textvariable=self._end_var,
            width=13,
            style="Recalc.TEntry",
        ).pack(side="left")
        ttk.Button(
            date_row,
            text="📅",
            style="Recalc.TButton",
            width=3,
            command=lambda: self._open_calendar(self._end_var),
        ).pack(side="left", padx=(6, 18))

        self.preview_btn = ttk.Button(
            date_row,
            text="Показать предварительный просмотр",
            style="RecalcPrimary.TButton",
            command=self._update_preview,
        )
        self.preview_btn.pack(side="right")

        tk.Label(
            period_inner,
            text="Учитываются только тесты с датой в выбранном диапазоне. "
                 "Правило: больше 85% ошибок — понизить уровень, "
                 "больше 85% верных ответов — повысить (уровни 0–2).",
            font=(Theme.FONT_FAMILY_UI, 10),
            bg=self.SURFACE,
            fg=self.MUTED,
            wraplength=900,
            justify="left",
        ).pack(anchor="w", pady=(4, 0))

        # ---- Сводка ----
        summary_row = tk.Frame(self.parent, bg=self.BG)
        summary_row.pack(fill="x", padx=16, pady=(0, 12))

        self.stat_tests = self._make_stat_box(
            summary_row, "Тестов за период", self.PALE, self.PRIMARY, 0
        )
        self.stat_with_data = self._make_stat_box(
            summary_row, "Заданий с данными", "#F0FDF4", self.SUCCESS, 1
        )
        self.stat_changed = self._make_stat_box(
            summary_row, "Будет изменено", "#FFF7ED", self.WARNING, 2
        )
        self.stat_unchanged = self._make_stat_box(
            summary_row, "Без изменений", "#F8FAFC", self.MUTED, 3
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

        table_title_col = tk.Frame(table_header, bg=self.SURFACE)
        table_title_col.pack(side="left", anchor="w")
        tk.Label(
            table_title_col,
            text="Предварительный просмотр",
            font=(Theme.FONT_FAMILY_UI, 14, "bold"),
            bg=self.SURFACE,
            fg=self.TEXT,
        ).pack(anchor="w")
        tk.Label(
            table_title_col,
            text="Изменения ещё не применены к базе заданий",
            font=(Theme.FONT_FAMILY_UI, 10),
            bg=self.SURFACE,
            fg=self.MUTED,
        ).pack(anchor="w", pady=(2, 0))

        self.apply_btn = ttk.Button(
            table_header,
            text="Изменить",
            style="RecalcApply.TButton",
            command=self._apply_changes,
        )
        self.apply_btn.pack(side="right")
        self.apply_btn.state(["disabled"])

        self.only_changes_cb = tk.Checkbutton(
            table_header,
            text="Только изменения",
            variable=self.only_changes_var,
            command=self._refresh_table_rows,
            bg=self.SURFACE,
            fg=self.MUTED,
            activebackground=self.SURFACE,
            activeforeground=self.PRIMARY,
            selectcolor=self.SURFACE,
            font=(Theme.FONT_FAMILY_UI, 10),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        self.only_changes_cb.pack(side="right", padx=(0, 14))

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

        tree_frame = tk.Frame(
            table_inner,
            bg=self.SURFACE,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        tree_frame.pack(fill="both", expand=True)

        columns = (
            "num",
            "task",
            "level",
            "solved",
            "total",
            "percent",
            "new_level",
            "change",
        )
        self.tree = ttk.Treeview(
            tree_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
            style="Recalc.Treeview",
            height=10,
        )

        headings = {
            "num": "№",
            "task": "Задание",
            "level": "Уровень сейчас",
            "solved": "Верно",
            "total": "Всего",
            "percent": "% верных",
            "new_level": "Новый уровень",
            "change": "Изменение",
        }
        for column, text in headings.items():
            self.tree.heading(column, text=text)

        self.tree.column("num", width=55, minwidth=45, anchor="center", stretch=False)
        self.tree.column("task", width=330, minwidth=220, anchor="w", stretch=True)
        self.tree.column("level", width=120, minwidth=95, anchor="center", stretch=False)
        self.tree.column("solved", width=75, minwidth=65, anchor="center", stretch=False)
        self.tree.column("total", width=75, minwidth=65, anchor="center", stretch=False)
        self.tree.column("percent", width=95, minwidth=80, anchor="center", stretch=False)
        self.tree.column("new_level", width=120, minwidth=95, anchor="center", stretch=False)
        self.tree.column("change", width=135, minwidth=105, anchor="center", stretch=False)

        self.tree.tag_configure("up", background="#F0FDF4", foreground="#166534")
        self.tree.tag_configure("down", background="#FFF7ED", foreground="#9A3412")
        self.tree.tag_configure("same", background=self.SURFACE, foreground=self.TEXT)

        scroll = ttk.Scrollbar(
            tree_frame,
            orient="vertical",
            command=self.tree.yview,
            style="Recalc.Vertical.TScrollbar",
        )
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        tk.Label(
            table_inner,
            text="Строки с зелёным фоном будут повышены, с оранжевым — понижены. "
                 "Нажмите «Изменить», чтобы записать новые уровни в базу заданий.",
            font=(Theme.FONT_FAMILY_UI, 9),
            bg=self.SURFACE,
            fg=self.MUTED_LIGHT,
            anchor="w",
            justify="left",
            wraplength=900,
        ).pack(fill="x", pady=(6, 0))

    def _make_stat_box(self, parent, caption, bg, value_fg, index):
        """Создаёт одну карточку сводки и возвращает Label значения."""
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
    # Даты
    # ------------------------------------------------------------------
    def _load_default_dates(self):
        """Подставляет интервал из настроек или разумный запасной вариант."""
        start = str(getattr(_state, "GRAPH_START_DATE", "") or "")
        end = str(getattr(_state, "GRAPH_END_DATE", "") or "")
        if not start or not end:
            try:
                default_start, default_end = settings_repo.get_date_range(
                    _state.filepath,
                    default_start="2023-09-01",
                    default_end="2026-12-31",
                )
                start = start or default_start
                end = end or default_end
            except Exception:
                start = start or "2023-09-01"
                end = end or datetime.now().strftime("%Y-%m-%d")
        self._start_var.set(start)
        self._end_var.set(end)

    def _read_dates(self):
        """Проверяет даты и возвращает их в формате ``YYYY-MM-DD``."""
        start = self._start_var.get().strip()
        end = self._end_var.get().strip()
        try:
            start_dt = datetime.strptime(start, "%Y-%m-%d")
            end_dt = datetime.strptime(end, "%Y-%m-%d")
        except ValueError:
            messagebox.showerror(
                "Неверная дата",
                "Введите даты в формате ГГГГ-ММ-ДД, например 2025-09-01.",
                parent=self._top(),
            )
            return None
        if start_dt > end_dt:
            messagebox.showerror(
                "Неверный период",
                "Дата начала не может быть позже даты окончания.",
                parent=self._top(),
            )
            return None
        return start, end

    def _open_calendar(self, date_var):
        """Открывает календарь для выбора даты."""
        top = tk.Toplevel(self._top())
        top.title("Выбор даты")
        top.configure(bg=self.BG)
        top.resizable(False, False)
        top.transient(self._top())

        try:
            initial = datetime.strptime(date_var.get().strip(), "%Y-%m-%d")
        except Exception:
            initial = datetime.now()

        from tkcalendar import Calendar

        cal = Calendar(
            top,
            selectmode="day",
            year=initial.year,
            month=initial.month,
            day=initial.day,
            date_pattern="y-mm-dd",
            background=self.PALE,
            foreground=self.TEXT,
            headersbackground=self.PRIMARY,
            headersforeground="white",
            selectbackground=self.PRIMARY,
            selectforeground="white",
            normalbackground=self.SURFACE,
            weekendbackground=self.SURFACE,
            othermonthbackground="#F8FAFC",
            othermonthforeground=self.MUTED_LIGHT,
            bordercolor=self.BORDER,
        )
        cal.pack(padx=14, pady=14)

        def select_date():
            try:
                selected = cal.selection_get()
                if selected:
                    date_var.set(selected.strftime("%Y-%m-%d"))
            finally:
                top.destroy()

        buttons = tk.Frame(top, bg=self.BG)
        buttons.pack(pady=(0, 12))
        ttk.Button(
            buttons,
            text="Выбрать",
            style="RecalcPrimary.TButton",
            command=select_date,
        ).pack(side="left", padx=4)
        ttk.Button(
            buttons,
            text="Отмена",
            style="Recalc.TButton",
            command=top.destroy,
        ).pack(side="left", padx=4)

        top.update_idletasks()
        try:
            parent = self._top()
            x = parent.winfo_rootx() + (parent.winfo_width() - top.winfo_width()) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - top.winfo_height()) // 2
            top.geometry(f"+{max(0, x)}+{max(0, y)}")
        except Exception:
            pass
        Utils.safe_grab_set(top)
        top.bind("<Return>", lambda _e: select_date())
        top.bind("<Escape>", lambda _e: top.destroy())

    # ------------------------------------------------------------------
    # Предварительный расчёт
    # ------------------------------------------------------------------
    @staticmethod
    def _index_tasks(tasks):
        """Индексы заданий по полному пути и по имени файла."""
        by_path = {}
        by_basename = {}
        for task in tasks:
            path = str(task.get("image_path") or "").replace("\\", "/")
            if not path:
                continue
            by_path[path] = task
            by_basename.setdefault(os.path.basename(path), []).append(task)
        return by_path, by_basename

    @staticmethod
    def _resolve_task(task_number, image, by_path, by_basename):
        """Находит задание в банке по записи из истории теста."""
        image = str(image or "").strip().replace("\\", "/")
        if not image:
            return None

        candidates = []
        if "/" in image:
            candidates.append(image)
        candidates.append(f"{task_number}/{image}")
        for key in candidates:
            task = by_path.get(key)
            if task is not None:
                return task

        basename = os.path.basename(image)
        matches = by_basename.get(basename, [])
        if len(matches) == 1:
            return matches[0]

        prefix = f"{task_number}/"
        matches = [
            task
            for task in matches
            if str(task.get("image_path") or "").startswith(prefix)
        ]
        if len(matches) == 1:
            return matches[0]
        return None

    @staticmethod
    def _task_sort_key(row):
        try:
            number = int(row["number"])
        except (TypeError, ValueError):
            number = 9999
        return number, row["image_path"]

    def _update_preview(self, show_errors=True):
        """Строит предварительный расчёт, ничего не меняя в базе."""
        try:
            if not self.parent.winfo_exists():
                return
        except Exception:
            return

        dates = self._read_dates()
        if dates is None:
            return
        start, end = dates

        db_path = os.path.join(_state.filepath, "database.db")
        try:
            records = list(
                test_history_repo.iter_records(
                    db_path, date_from=start, date_to=end
                )
            )
            tasks = list_tasks(_state.filepath)
        except Exception as e:
            if show_errors:
                messagebox.showerror(
                    "Ошибка",
                    f"Не удалось прочитать статистику:\n{e}",
                    parent=self._top(),
                )
            try:
                _state.utils.filelog(
                    f"Ошибка предварительной корректировки уровней: {e}"
                )
            except Exception:
                pass
            # Нельзя оставлять кнопку «Изменить» активной со старыми данными.
            self._rows = []
            self._changed_rows = []
            self._preview_period = None
            self.only_changes_var.set(False)
            try:
                self._refresh_table_rows()
                self.apply_btn.state(["disabled"])
                self.apply_btn.configure(text="Изменить")
                self.only_changes_cb.configure(
                    state=tk.DISABLED, fg=self.MUTED_LIGHT
                )
                self._set_summary(0, 0, 0, 0)
            except Exception:
                pass
            self._set_status(
                f"Не удалось построить предварительный просмотр: {e}",
                self.DANGER,
            )
            return

        self._preview_period = (start, end)

        if not tasks:
            self._render_preview(
                records_count=len(records),
                rows=[],
                changed=[],
                unmatched=0,
                tasks_count=0,
            )
            self._set_status(
                "В банке заданий нет записей. Сначала добавьте задания для тестов.",
                self.WARNING,
            )
            return

        by_path, by_basename = self._index_tasks(tasks)
        stats = {}
        unmatched = 0

        for record in records:
            record_tasks = record.get("tasks") or {}
            if not isinstance(record_tasks, dict):
                continue
            for task_number, slot in record_tasks.items():
                if not isinstance(slot, dict):
                    continue
                image = slot.get("image")
                if not image:
                    continue
                task = self._resolve_task(
                    task_number, image, by_path, by_basename
                )
                if task is None:
                    unmatched += 1
                    continue

                path = str(task.get("image_path") or "")
                bucket = stats.get(path)
                if bucket is None:
                    bucket = {
                        "task": task,
                        "image_path": path,
                        "solved": 0,
                        "unsolved": 0,
                    }
                    stats[path] = bucket

                raw_solved = slot.get("is_solved", 0)
                try:
                    is_solved = int(raw_solved) == 1
                except (TypeError, ValueError):
                    is_solved = bool(raw_solved)
                if is_solved:
                    bucket["solved"] += 1
                else:
                    bucket["unsolved"] += 1

        rows = []
        changed = []
        for bucket in stats.values():
            task = bucket["task"]
            solved = bucket["solved"]
            unsolved = bucket["unsolved"]
            total = solved + unsolved
            if total <= 0:
                continue

            old_level = int(task.get("level", 0) or 0)
            new_level = old_level
            bad_ratio = unsolved / total
            good_ratio = solved / total
            if bad_ratio > 0.85 and old_level > 0:
                new_level = old_level - 1
            elif good_ratio > 0.85 and old_level < 2:
                new_level = old_level + 1

            image_path = bucket["image_path"]
            number = image_path.split("/", 1)[0] if "/" in image_path else ""
            if new_level > old_level:
                change_text = "↑ повысить"
                tag = "up"
            elif new_level < old_level:
                change_text = "↓ понизить"
                tag = "down"
            else:
                change_text = "—"
                tag = "same"

            row = {
                "number": number,
                "image_path": image_path,
                "solved": solved,
                "total": total,
                "percent": good_ratio * 100,
                "old_level": old_level,
                "new_level": new_level,
                "change_text": change_text,
                "tag": tag,
            }
            rows.append(row)
            if new_level != old_level:
                changed.append(row)

        rows.sort(key=self._task_sort_key)
        changed.sort(key=self._task_sort_key)
        self._render_preview(
            records_count=len(records),
            rows=rows,
            changed=changed,
            unmatched=unmatched,
            tasks_count=len(tasks),
        )

    def _render_preview(self, records_count, rows, changed, unmatched, tasks_count):
        """Показывает рассчитанные строки и обновляет сводку."""
        self._rows = rows
        self._changed_rows = changed

        if changed:
            self.only_changes_cb.configure(state=tk.NORMAL, fg=self.MUTED)
        else:
            # Иначе после применения изменений включённый фильтр оставил бы
            # пустую таблицу без объяснения.
            self.only_changes_var.set(False)
            self.only_changes_cb.configure(state=tk.DISABLED, fg=self.MUTED_LIGHT)

        self._refresh_table_rows()

        self._set_summary(
            records_count,
            len(rows),
            len(changed),
            len(rows) - len(changed),
        )

        if changed:
            self.apply_btn.state(["!disabled"])
            self.apply_btn.configure(text=f"Изменить ({len(changed)})")
        else:
            self.apply_btn.state(["disabled"])
            self.apply_btn.configure(text="Изменить")

        if records_count == 0:
            status = "За выбранный период тестов не найдено."
        elif not rows:
            status = "Тесты найдены, но данные по заданиям отсутствуют."
        else:
            status = (
                f"Заданий с данными: {len(rows)} · "
                f"будет изменено: {len(changed)} · "
                f"без изменений: {len(rows) - len(changed)}"
            )
            if not changed:
                status += " · изменения не требуются"
        no_data = max(0, tasks_count - len(rows))
        if no_data:
            status += f" · без данных: {no_data}"
        if unmatched:
            status += f" · не сопоставлено записей: {unmatched}"
        if tasks_count == 0:
            status += " · банк заданий пуст"

        self._set_status(
            status,
            self.WARNING if changed else self.MUTED,
        )

    def _refresh_table_rows(self):
        """Показывает все строки или только строки с изменениями."""
        if not hasattr(self, "tree"):
            return
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)

        rows = (
            self._changed_rows
            if self.only_changes_var.get()
            else self._rows
        )
        for row in rows:
            self.tree.insert(
                "",
                "end",
                values=(
                    row["number"],
                    row["image_path"],
                    row["old_level"],
                    row["solved"],
                    row["total"],
                    f"{row['percent']:.0f}%",
                    row["new_level"],
                    row["change_text"],
                ),
                tags=(row["tag"],),
            )
        self._update_status_label()

    def _set_status(self, text, color):
        """Запоминает базовый текст статуса и обновляет подпись."""
        self._status_text = text
        self._status_color = color
        self._update_status_label()

    def _update_status_label(self):
        """Добавляет к статусу пометку об активном фильтре."""
        if not hasattr(self, "status_label"):
            return
        text = self._status_text
        if self.only_changes_var.get() and self._changed_rows:
            text += " · показаны только изменения"
        self.status_label.configure(text=text, fg=self._status_color)

    def _set_summary(self, tests, with_data, changed, unchanged):
        """Обновляет четыре карточки сводки."""
        self.stat_tests.configure(text=str(tests))
        self.stat_with_data.configure(text=str(with_data))
        self.stat_changed.configure(text=str(changed))
        self.stat_unchanged.configure(text=str(unchanged))

    # ------------------------------------------------------------------
    # Применение
    # ------------------------------------------------------------------
    def _apply_changes(self):
        """Записывает новые уровни в базу после подтверждения."""
        if not self._changed_rows:
            return

        current_period = (
            self._start_var.get().strip(),
            self._end_var.get().strip(),
        )
        if self._preview_period != current_period:
            messagebox.showwarning(
                "Предпросмотр устарел",
                "Даты периода изменились. Сначала нажмите "
                "«Показать предварительный просмотр».",
                parent=self._top(),
            )
            self.apply_btn.state(["disabled"])
            self.apply_btn.configure(text="Изменить")
            return

        changed = list(self._changed_rows)
        count = len(changed)
        if not messagebox.askyesno(
            "Изменить уровни",
            f"Применить изменения для {count} заданий?\n\n"
            "Это изменит уровни сложности в базе заданий.",
            parent=self._top(),
        ):
            return

        updated = 0
        try:
            for row in changed:
                update_task_level(
                    _state.filepath,
                    row["image_path"],
                    row["new_level"],
                )
                updated += 1
        except Exception as e:
            messagebox.showerror(
                "Ошибка",
                f"Не удалось изменить уровни (обновлено {updated} из {count}):\n{e}",
                parent=self._top(),
            )
            try:
                _state.utils.filelog(
                    f"Ошибка корректировки уровней заданий: {e}"
                )
            except Exception:
                pass
            self._update_preview(show_errors=False)
            return

        try:
            _state.utils.filelog(
                "Корректировка уровней заданий: "
                f"{self._start_var.get()} — {self._end_var.get()}, "
                f"изменено {updated} заданий"
            )
        except Exception:
            pass

        self._update_preview(show_errors=False)
        remaining = len(self._changed_rows)
        message = f"Обработано заданий: {updated}."
        if remaining:
            message += (
                f"\n\nОсталось предложений: {remaining}. "
                "Их можно применить повторно, если это необходимо."
            )
        messagebox.showinfo(
            "Готово",
            message,
            parent=self._top(),
        )

    # ------------------------------------------------------------------
    # Служебное
    # ------------------------------------------------------------------
    def _top(self):
        try:
            return self.parent.winfo_toplevel()
        except Exception:
            return self.parent

    def _close(self):
        if callable(self.on_close):
            self.on_close()


class LevelRecalcWindow:
    """Совместимость: открывает панель в отдельном окне.

    Основной интерфейс администратора использует :class:`LevelRecalcPanel`
    внутри правой области, но старый вызов продолжает работать.
    """

    def __init__(self):
        root = tk.Toplevel(_state.nachalo)
        root.title("Корректировка уровней по тестам")
        root.configure(bg=LevelRecalcPanel.BG)

        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        width = min(1180, max(900, screen_w - 160))
        height = min(820, max(640, screen_h - 100))
        x = (screen_w - width) // 2
        y = (screen_h - height) // 2
        root.geometry(f"{width}x{height}+{x}+{y}")
        root.minsize(880, 600)

        LevelRecalcPanel(root, on_close=root.destroy)
        root.lift()
        root.attributes("-topmost", True)
        root.after(100, lambda: root.attributes("-topmost", False))
        root.focus_force()
