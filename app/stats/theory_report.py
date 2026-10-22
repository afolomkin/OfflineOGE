"""Отчёт по использованию теории по заданиям — для класса и индивидуально."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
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
        self._records = list(
            test_history_repo.iter_records(self.db_path)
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
        top_bar = tk.Frame(self.parent, bg="#475569", height=60)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)

        tk.Label(
            top_bar,
            text="Отчёт по использованию теории",
            bg="#475569",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
        ).pack(side="left", padx=20, pady=15)

        tk.Button(
            top_bar,
            text="Обновить",
            command=self._refresh,
            bg="#60a5fa",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
            relief="flat",
            padx=15,
            cursor="hand2",
        ).pack(side="right", padx=20, pady=10)

        # --- tab buttons ---
        tab_bar = tk.Frame(self.parent, bg=Theme.BG_BASE)
        tab_bar.pack(fill="x", padx=10, pady=(10, 0))

        self._tab_buttons: dict[str, tk.Button] = {}
        for key, label in (("class", "По классу"), ("student", "Индивидуально")):
            btn = tk.Button(
                tab_bar,
                text=label,
                command=lambda k=key: self._switch_tab(k),
                bg=Theme.BG_BASE,
                fg=Theme.TEXT_PRIMARY,
                font=(Theme.FONT_FAMILY_UI, 13, "bold"),
                relief="flat",
                padx=18,
                pady=6,
                cursor="hand2",
            )
            btn.pack(side="left", padx=(0, 4))
            self._tab_buttons[key] = btn

        # --- filter bar (shared frame, contents rebuilt per tab) ---
        self._filter_frame = tk.Frame(self.parent, bg=Theme.BG_BASE)
        self._filter_frame.pack(fill="x", padx=10, pady=5)

        # --- results ---
        self._container = tk.Frame(self.parent, bg=Theme.BG_BASE)
        self._container.pack(fill="both", expand=True, padx=10, pady=10)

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
                bg=Theme.PRIMARY if k == key else Theme.BG_BASE,
                fg="white" if k == key else Theme.TEXT_PRIMARY,
            )
        self._build_filter_bar()
        self._clear_container()

    def _build_filter_bar(self):
        for w in self._filter_frame.winfo_children():
            w.destroy()

        today = datetime.now().date()
        try:
            period_start = datetime.strptime(
                _state.GRAPH_START_DATE, "%Y-%m-%d"
            ).date()
            period_end = datetime.strptime(
                _state.GRAPH_END_DATE, "%Y-%m-%d"
            ).date()
        except (TypeError, ValueError):
            period_start = today - timedelta(days=30)
            period_end = today

        tk.Label(
            self._filter_frame,
            text="Класс:",
            bg=Theme.BG_BASE,
            font=(Theme.FONT_FAMILY_UI, 12),
        ).pack(side="left", padx=(0, 5))

        self._class_cb = ttk.Combobox(
            self._filter_frame,
            values=self._classes,
            width=12,
            state="readonly",
        )
        self._class_cb.pack(side="left", padx=(0, 10))
        if self._classes:
            self._class_cb.set(self._classes[0])

        if self._current_tab == "student":
            tk.Label(
                self._filter_frame,
                text="Ученик:",
                bg=Theme.BG_BASE,
                font=(Theme.FONT_FAMILY_UI, 12),
            ).pack(side="left", padx=(0, 5))

            self._student_cb = ttk.Combobox(
                self._filter_frame, width=28, state="readonly"
            )
            self._student_cb.pack(side="left", padx=(0, 10))
            self._class_cb.bind("<<ComboboxSelected>>", self._on_class_changed)
            self._on_class_changed()
        else:
            self._student_cb = None

        tk.Label(
            self._filter_frame,
            text="С:",
            bg=Theme.BG_BASE,
            font=(Theme.FONT_FAMILY_UI, 12),
        ).pack(side="left", padx=(10, 3))

        self._date_from = DateEntry(
            self._filter_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self._date_from.set_date(period_start)
        self._date_from.pack(side="left", padx=(0, 5))

        tk.Label(
            self._filter_frame,
            text="По:",
            bg=Theme.BG_BASE,
            font=(Theme.FONT_FAMILY_UI, 12),
        ).pack(side="left", padx=(5, 3))

        self._date_to = DateEntry(
            self._filter_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self._date_to.set_date(period_end)
        self._date_to.pack(side="left", padx=(0, 10))

        tk.Button(
            self._filter_frame,
            text="Показать",
            command=self._run_report,
            bg="#60a5fa",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
            relief="flat",
            padx=14,
            cursor="hand2",
        ).pack(side="left", padx=10)

        tk.Button(
            self._filter_frame,
            text="Экспорт CSV",
            command=self._export_csv,
            bg="#34d399",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
            relief="flat",
            padx=14,
            cursor="hand2",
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
        style.configure(
            "TheoryReport.Treeview",
            rowheight=34,
            font=(Theme.FONT_FAMILY_UI, 12),
        )
        style.configure(
            "TheoryReport.Treeview.Heading",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
        )

        tree_frame = tk.Frame(self._container)
        tree_frame.pack(fill="both", expand=True)

        tree = ttk.Treeview(
            tree_frame,
            columns=cols,
            show="headings",
            style="TheoryReport.Treeview",
        )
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
                tags=(tag,),
            )

        tree.tag_configure("high", foreground="#dc2626")
        tree.tag_configure("medium", foreground="#f59e0b")
        tree.tag_configure("low", foreground="#16a34a")
        tree.tag_configure("zero", foreground=Theme.TEXT_MUTED)

        self._last_tree = tree

        summary = tk.Label(
            self._container,
            text=(
                f"Класс {klass}  |  Тестов: {total_sessions}  |  "
                f"Всего открытий теории: {total_theory}"
            ),
            bg=Theme.BG_BASE,
            fg=Theme.TEXT_PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 13, "bold"),
        )
        summary.pack(fill="x", pady=(8, 0))

    def _build_student_table(self, agg, fio, total_theory, total_sessions):
        cols = ("task", "total", "sessions", "avg")
        hdrs = ("Задание", "Всего открытий", "Тестов с открытием", "Среднее на тест")
        widths = (120, 180, 200, 180)

        style = ttk.Style()
        style.configure(
            "TheoryReport.Treeview",
            rowheight=34,
            font=(Theme.FONT_FAMILY_UI, 12),
        )
        style.configure(
            "TheoryReport.Treeview.Heading",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
        )

        tree_frame = tk.Frame(self._container)
        tree_frame.pack(fill="both", expand=True)

        tree = ttk.Treeview(
            tree_frame,
            columns=cols,
            show="headings",
            style="TheoryReport.Treeview",
        )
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
                tags=(tag,),
            )

        tree.tag_configure("high", foreground="#dc2626")
        tree.tag_configure("medium", foreground="#f59e0b")
        tree.tag_configure("low", foreground="#16a34a")
        tree.tag_configure("zero", foreground=Theme.TEXT_MUTED)

        self._last_tree = tree

        summary = tk.Label(
            self._container,
            text=(
                f"{fio}  |  Тестов: {total_sessions}  |  "
                f"Всего открытий теории: {total_theory}"
            ),
            bg=Theme.BG_BASE,
            fg=Theme.TEXT_PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 13, "bold"),
        )
        summary.pack(fill="x", pady=(8, 0))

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
