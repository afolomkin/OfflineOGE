"""Отчёт по использованию теории по заданиям — для класса и индивидуально."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.stats import ui_style, scope
from app.ui.theme import Theme
from app.ui import icons as ui_icons

from app.core import test_history_repo


class TheoryUsageReportPanel:
    """Встраиваемая панель отчёта по использованию теории.

    Два режима (переключаются табами):
    * **По классу** — сводка по каждому заданию (1-10): суммарное кол-во
      открытий теории, кол-во уникальных учеников и среднее на ученика.
    * **Индивидуально** — аналогичная таблица для конкретного ученика.
    """

    TASK_COUNT = 10

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.db_path = os.path.join(self.filepath, "database.db")
        self._records: list[dict] = []
        self._classes: list[str] = []
        self._students_map: dict[str, list[str]] = {}
        self._load_data()
        self._create_widgets()

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------

    def _load_data(self):
        """Загрузить записи и построить карту классов/учеников."""
        date_from, date_to = scope.admin_period_iso()
        self._records = list(
            test_history_repo.iter_records(
                self.db_path,
                date_from=date_from,
                date_to=date_to,
            )
        )
        classes_set: dict[str, set[str]] = {}
        for rec in self._records:
            klass = rec.get("klass", "").strip()
            if not klass:
                continue
            fio = f"{rec.get('lname', '')} {rec.get('fname', '')}".strip()
            if not fio:
                continue
            classes_set.setdefault(klass, set()).add(fio)
        self._classes = sorted(classes_set)
        self._students_map = {k: sorted(v) for k, v in classes_set.items()}

    @staticmethod
    def _extract_per_task_theory(rec: dict) -> dict[int, int]:
        """Извлечь кол-во открытий теории по каждому заданию из записи.

        Сначала пытается взять ``theory_used`` из JSON-поля ``tasks``.
        Если per-task данные пусты (все 0), но ``theory_total`` > 0,
        распределяет ``theory_total`` равномерно по заданиям (1 каждому,
        остаток — с первого), чтобы не терять агрегат.
        """
        tasks = rec.get("tasks") or {}
        per_task: dict[int, int] = {}
        for i in range(1, 11):
            slot = tasks.get(str(i)) or {}
            if not isinstance(slot, dict):
                per_task[i] = 0
                continue
            try:
                per_task[i] = int(slot.get("theory_used", 0) or 0)
            except (TypeError, ValueError):
                per_task[i] = 0

        per_task_sum = sum(per_task.values())
        theory_total = int(rec.get("theory_total", 0) or 0)

        if per_task_sum == 0 and theory_total > 0:
            base, extra = divmod(theory_total, 10)
            for i in range(1, 11):
                per_task[i] = base + (1 if i <= extra else 0)

        return per_task

    # ------------------------------------------------------------------
    # UI skeleton
    # ------------------------------------------------------------------

    def _create_widgets(self):
        ui_style.page_header(
            self.parent,
            ui_icons.book,
            "Отчёт по теории",
            "Открытия подсказок по заданиям — класс и ученик",
        )

        top_bar = ui_style.card(self.parent)
        top_bar.pack(fill="x", padx=12, pady=(0, 8))

        top_inner = tk.Frame(top_bar, bg=ui_style.SURFACE)
        top_inner.pack(fill="x", padx=12, pady=8)

        ui_style.secondary_button(
            top_inner, "Обновить", self._refresh, compact=True
        ).pack(side="right")

        # --- tab buttons ---
        tab_bar = ui_style.card(self.parent)
        tab_bar.pack(fill="x", padx=12, pady=(0, 8))

        tab_inner = tk.Frame(tab_bar, bg=ui_style.SURFACE)
        tab_inner.pack(fill="x", padx=8, pady=8)

        self._tab_buttons: dict[str, tk.Button] = {}
        for key, label in (("class", "По классу"), ("student", "Индивидуально")):
            btn = tk.Button(
                tab_inner,
                text=label,
                command=lambda k=key: self._switch_tab(k),
                bg=ui_style.SURFACE,
                fg=ui_style.TEXT,
                font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                relief="flat",
                bd=0,
                highlightbackground=ui_style.BORDER,
                highlightthickness=1,
                padx=16,
                pady=5,
                cursor="hand2",
            )
            btn.pack(side="left", padx=(0, 6))
            self._tab_buttons[key] = btn

        # --- filter bar (shared frame, contents rebuilt per tab) ---
        filter_card = ui_style.card(self.parent)
        filter_card.pack(fill="x", padx=12, pady=(0, 8))

        self._filter_frame = tk.Frame(filter_card, bg=ui_style.SURFACE)
        self._filter_frame.pack(fill="x", padx=12, pady=8)

        # --- results ---
        self._container = tk.Frame(self.parent, bg=ui_style.PAGE_BG)
        self._container.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self._current_tab = ""
        self._switch_tab("class")

    # ------------------------------------------------------------------
    # Tab switching
    # ------------------------------------------------------------------

    def _switch_tab(self, key: str):
        if key == self._current_tab:
            return
        self._current_tab = key
        for k, btn in self._tab_buttons.items():
            btn.configure(
                bg=ui_style.PRIMARY if k == key else ui_style.SURFACE,
                fg="white" if k == key else ui_style.TEXT,
                activebackground=ui_style.PRIMARY_HOVER if k == key else ui_style.PRIMARY_PALE,
                activeforeground="white" if k == key else ui_style.PRIMARY_HOVER,
            )
        self._build_filter_bar()
        self._clear_container()

    def _build_filter_bar(self):
        for w in self._filter_frame.winfo_children():
            w.destroy()

        period_start, period_end = scope.admin_period()

        ui_style.field_label(self._filter_frame, "Класс:").pack(side="left", padx=(0, 5))

        self._class_cb = ttk.Combobox(
            self._filter_frame,
            values=self._classes,
            width=12,
            state="readonly",
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        self._class_cb.pack(side="left", padx=(0, 10))
        scope.set_default_class(self._class_cb, self._classes)

        if self._current_tab == "student":
            ui_style.field_label(self._filter_frame, "Ученик:").pack(
                side="left", padx=(0, 5)
            )

            self._student_cb = ttk.Combobox(
                self._filter_frame,
                width=28,
                state="readonly",
                font=(Theme.FONT_FAMILY_UI, 11),
            )
            self._student_cb.pack(side="left", padx=(0, 10))
            self._class_cb.bind("<<ComboboxSelected>>", self._on_class_changed)
            self._on_class_changed()
        else:
            self._student_cb = None

        ui_style.field_label(self._filter_frame, "С:").pack(
            side="left", padx=(10, 3)
        )

        self._date_from = DateEntry(
            self._filter_frame,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self._date_from.set_date(period_start)
        self._date_from.pack(side="left", padx=(0, 5))

        ui_style.field_label(self._filter_frame, "По:").pack(
            side="left", padx=(5, 3)
        )

        self._date_to = DateEntry(
            self._filter_frame,
            width=12,
            background=ui_style.PRIMARY,
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self._date_to.set_date(period_end)
        self._date_to.pack(side="left", padx=(0, 10))

        ui_style.primary_button(
            self._filter_frame, "Показать", self._run_report, compact=True
        ).pack(side="left", padx=10)

        ui_style.secondary_button(
            self._filter_frame, "Экспорт CSV", self._export_csv, compact=True
        ).pack(side="left", padx=4)

    def _on_class_changed(self, _event=None):
        klass = self._class_cb.get()
        students = self._students_map.get(klass, [])
        if self._student_cb is not None:
            self._student_cb.configure(values=students)
            if students:
                self._student_cb.set(students[0])
            else:
                self._student_cb.set("")

    def _parse_period(self):
        """Получить границы выбранного периода (date, date) или None при ошибке."""
        try:
            d_from = datetime.strptime(self._date_from.get(), "%Y-%m-%d").date()
            d_to = datetime.strptime(self._date_to.get(), "%Y-%m-%d").date()
            return d_from, d_to
        except (ValueError, AttributeError):
            messagebox.showerror("Ошибка", "Некорректный формат даты")
            return None

    def _record_in_period(self, rec: dict, d_from, d_to) -> bool:
        """Проверить, попадает ли запись в выбранный период."""
        try:
            rec_date = datetime.strptime(
                rec.get("test_date", "").strip(), "%Y-%m-%d"
            ).date()
        except (ValueError, TypeError):
            return False
        return d_from <= rec_date <= d_to

    # ------------------------------------------------------------------
    # Report logic
    # ------------------------------------------------------------------

    def _run_report(self):
        if self._current_tab == "class":
            self._report_class()
        else:
            self._report_student()

    def _report_class(self):
        self._clear_container()
        klass = self._class_cb.get().strip()
        if not klass:
            return

        period = self._parse_period()
        if period is None:
            return
        d_from, d_to = period

        agg: dict[int, dict] = {
            i: {"total": 0, "students": set(), "sessions": 0}
            for i in range(1, self.TASK_COUNT + 1)
        }
        total_theory = 0
        total_sessions = 0

        for rec in self._records:
            if rec.get("klass", "").strip() != klass:
                continue
            if not self._record_in_period(rec, d_from, d_to):
                continue
            fio = f"{rec.get('lname', '')} {rec.get('fname', '')}".strip()
            total_sessions += 1
            theory_total_rec = int(rec.get("theory_total", 0) or 0)
            total_theory += theory_total_rec

            per_task = self._extract_per_task_theory(rec)
            for i in range(1, self.TASK_COUNT + 1):
                used = per_task[i]
                if used > 0:
                    agg[i]["total"] += used
                    agg[i]["students"].add(fio)
                    agg[i]["sessions"] += 1

        self._build_class_table(agg, klass, total_theory, total_sessions)

    def _report_student(self):
        self._clear_container()
        klass = self._class_cb.get().strip()
        student_fio = (self._student_cb.get().strip() if self._student_cb else "")
        if not klass or not student_fio:
            return

        period = self._parse_period()
        if period is None:
            return
        d_from, d_to = period

        agg: dict[int, dict] = {
            i: {"total": 0, "sessions": 0}
            for i in range(1, self.TASK_COUNT + 1)
        }
        total_theory = 0
        total_sessions = 0

        for rec in self._records:
            if rec.get("klass", "").strip() != klass:
                continue
            fio = f"{rec.get('lname', '')} {rec.get('fname', '')}".strip()
            if fio != student_fio:
                continue
            if not self._record_in_period(rec, d_from, d_to):
                continue
            total_sessions += 1
            theory_total_rec = int(rec.get("theory_total", 0) or 0)
            total_theory += theory_total_rec

            per_task = self._extract_per_task_theory(rec)
            for i in range(1, self.TASK_COUNT + 1):
                used = per_task[i]
                if used > 0:
                    agg[i]["total"] += used
                    agg[i]["sessions"] += 1

        self._build_student_table(agg, student_fio, total_theory, total_sessions)

    # ------------------------------------------------------------------
    # Table builders
    # ------------------------------------------------------------------

    def _build_class_table(self, agg, klass, total_theory, total_sessions):
        cols = ("task", "total", "unique_students", "sessions", "avg")
        hdrs = ("Задание", "Всего открытий", "Уч-ков", "Сессий", "Среднее на уч-ка")
        widths = (100, 180, 140, 140, 180)

        style = ttk.Style()
        ui_style.setup_tree(style, "TheoryReport.Treeview")

        table_card = ui_style.card(self._container)
        table_card.pack(fill="both", expand=True)

        tree_frame = tk.Frame(table_card, bg=ui_style.SURFACE)
        tree_frame.pack(fill="both", expand=True, padx=8, pady=8)

        tree = ttk.Treeview(
            tree_frame,
            columns=cols,
            show="headings",
            style="TheoryReport.Treeview",
        )
        ui_style.tag_rows(tree)
        for col, h, w in zip(cols, hdrs, widths):
            tree.heading(col, text=h)
            tree.column(col, width=w, anchor="center")

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)

        max_total = max((d["total"] for d in agg.values()), default=1) or 1

        for i in range(1, self.TASK_COUNT + 1):
            d = agg[i]
            n_students = len(d["students"])
            avg = f"{d['total'] / n_students:.1f}" if n_students else "0"
            tag = self._intensity_tag(d["total"], max_total)
            tree.insert(
                "",
                tk.END,
                values=(f"Задание {i}", d["total"], n_students, d["sessions"], avg),
                tags=(tag, "oddrow" if i % 2 else "evenrow"),
            )

        tree.tag_configure("high", foreground="#BE123C")
        tree.tag_configure("medium", foreground="#B45309")
        tree.tag_configure("low", foreground="#047857")
        tree.tag_configure("zero", foreground=ui_style.MUTED)

        self._last_tree = tree

        summary_card = ui_style.card(self._container)
        summary_card.pack(fill="x", pady=(8, 0), before=table_card)

        summary = tk.Label(
            summary_card,
            text=(
                f"Класс {klass}  |  Тестов: {total_sessions}  |  "
                f"Всего открытий теории: {total_theory}"
            ),
            bg=ui_style.SURFACE,
            fg=ui_style.TEXT,
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            anchor="w",
            padx=14,
            pady=10,
        )
        summary.pack(fill="x")

    def _build_student_table(self, agg, fio, total_theory, total_sessions):
        cols = ("task", "total", "sessions", "avg")
        hdrs = ("Задание", "Всего открытий", "Тестов с открытием", "Среднее на тест")
        widths = (120, 180, 200, 180)

        style = ttk.Style()
        ui_style.setup_tree(style, "TheoryReport.Treeview")

        table_card = ui_style.card(self._container)
        table_card.pack(fill="both", expand=True)

        tree_frame = tk.Frame(table_card, bg=ui_style.SURFACE)
        tree_frame.pack(fill="both", expand=True, padx=8, pady=8)

        tree = ttk.Treeview(
            tree_frame,
            columns=cols,
            show="headings",
            style="TheoryReport.Treeview",
        )
        ui_style.tag_rows(tree)
        for col, h, w in zip(cols, hdrs, widths):
            tree.heading(col, text=h)
            tree.column(col, width=w, anchor="center")

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)

        max_total = max((d["total"] for d in agg.values()), default=1) or 1

        for i in range(1, self.TASK_COUNT + 1):
            d = agg[i]
            avg = (
                f"{d['total'] / total_sessions:.1f}" if total_sessions else "0"
            )
            tag = self._intensity_tag(d["total"], max_total)
            tree.insert(
                "",
                tk.END,
                values=(f"Задание {i}", d["total"], d["sessions"], avg),
                tags=(tag, "oddrow" if i % 2 else "evenrow"),
            )

        tree.tag_configure("high", foreground="#BE123C")
        tree.tag_configure("medium", foreground="#B45309")
        tree.tag_configure("low", foreground="#047857")
        tree.tag_configure("zero", foreground=ui_style.MUTED)

        self._last_tree = tree

        summary_card = ui_style.card(self._container)
        summary_card.pack(fill="x", pady=(8, 0), before=table_card)

        summary = tk.Label(
            summary_card,
            text=(
                f"{fio}  |  Тестов: {total_sessions}  |  "
                f"Всего открытий теории: {total_theory}"
            ),
            bg=ui_style.SURFACE,
            fg=ui_style.TEXT,
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            anchor="w",
            padx=14,
            pady=10,
        )
        summary.pack(fill="x")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _intensity_tag(value: int, max_val: int) -> str:
        if value == 0:
            return "zero"
        ratio = value / max_val
        if ratio >= 0.66:
            return "high"
        if ratio >= 0.33:
            return "medium"
        return "low"

    def _clear_container(self):
        for w in self._container.winfo_children():
            w.destroy()
        self._last_tree = None

    def _refresh(self):
        self._load_data()
        self._build_filter_bar()
        self._clear_container()

    def _export_csv(self):
        tree = getattr(self, "_last_tree", None)
        if tree is None or not tree.get_children():
            messagebox.showinfo("Экспорт", "Нет данных для экспорта. Сначала нажмите «Показать».")
            return

        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            title="Сохранить отчёт",
        )
        if not path:
            return

        cols = tree["columns"]
        headers = [tree.heading(c)["text"] for c in cols]
        rows = [
            [tree.set(child, c) for c in cols] for child in tree.get_children()
        ]

        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow(headers)
                writer.writerows(rows)
            messagebox.showinfo("Экспорт", f"Отчёт сохранён:\n{path}")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить: {e}")
