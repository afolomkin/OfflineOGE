"""Auto-split from start.py (classes: LowCoverageSkillsReportPanel)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.skills.reports import SkillReports
from qapp.skills.task_list import TaskListWindow


class LowCoverageSkillsReportPanel:
    """Панель навыков с малым количеством заданий.

    Порог N задаётся пользователем. Навык считается «проблемным», если
    количество привязанных к нему заданий ``task_count <= N``. Если N == 0,
    в списке окажутся только навыки без заданий вовсе (task_count == 0).
    """

    MAX_TASKS = 5

    def __init__(self, parent_frame):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent_frame
        self.db_path = os.path.join(_state.filepath, "database.db")
        self.max_tasks_var = tk.IntVar(value=self.MAX_TASKS)
        self.only_problem_var = tk.BooleanVar(value=True)
        self._sort_directions = {}
        self._create_widgets()
        self._load_report()

    def _create_widgets(self):
        header_frame = tk.Frame(self.parent, bg="#475569", height=60)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)

        tk.Label(
            header_frame,
            text="Проблемные микронавыки",
            bg="#475569",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
        ).pack(side="left", padx=20, pady=15)

        tk.Button(
            header_frame,
            text="Экспорт CSV",
            command=self._export_csv,
            bg="#34d399",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
            relief="flat",
            padx=15,
            cursor="hand2",
        ).pack(side="right", padx=10, pady=10)

        tk.Button(
            header_frame,
            text="Обновить",
            command=self._load_report,
            bg="#60a5fa",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
            relief="flat",
            padx=15,
            cursor="hand2",
        ).pack(side="right", padx=20, pady=10)

        filter_frame = tk.Frame(self.parent, bg=Theme.BG_BASE)
        filter_frame.pack(fill="x", padx=10, pady=(10, 0))

        tk.Label(
            filter_frame,
            text="Не более заданий:",
            bg=Theme.BG_BASE,
            fg="#334155",
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
        ).pack(side="left", padx=(0, 8))

        threshold_spinbox = tk.Spinbox(
            filter_frame,
            from_=0,
            to=99,
            width=5,
            textvariable=self.max_tasks_var,
            command=self._load_report,
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        threshold_spinbox.pack(side="left")


        self.max_tasks_var.trace_add("write", lambda *_: self._load_report())

        tk.Checkbutton(
            filter_frame,
            text="Показывать только проблемные",
            variable=self.only_problem_var,
            command=self._load_report,
            bg=Theme.BG_BASE,
            fg="#334155",
            font=(Theme.FONT_FAMILY_UI, 11),
        ).pack(side="left", padx=20)

        self.summary_label = tk.Label(
            filter_frame,
            text="",
            bg=Theme.BG_BASE,
            fg="#475569",
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        self.summary_label.pack(side="left", padx=10)

        self.container = tk.Frame(self.parent, bg=Theme.BG_BASE)
        self.container.pack(fill="both", expand=True, padx=10, pady=10)

    def _load_report(self):
        for widget in self.container.winfo_children():
            widget.destroy()

        try:
            max_tasks = max(0, int(self.max_tasks_var.get()))
        except (tk.TclError, ValueError):
            max_tasks = self.MAX_TASKS
            self.max_tasks_var.set(max_tasks)

        try:
            rows = self._fetch_rows()
        except Exception as e:
            tk.Label(
                self.container,
                text=f"Ошибка загрузки данных: {e}",
                bg=Theme.BG_BASE,
                fg=Theme.DANGER,
                font=(Theme.FONT_FAMILY_UI, 12),
            ).pack(pady=50)
            import traceback

            traceback.print_exc()
            return

        problem_rows = [row for row in rows if row[4] <= max_tasks]
        display_rows = problem_rows if self.only_problem_var.get() else rows
        without_tasks = sum(1 for row in rows if row[4] == 0)

        self.summary_label.configure(
            text=(
                f"Всего навыков: {len(rows)} | Без заданий: {without_tasks} | "
                f"Не более {max_tasks}: {len(problem_rows)}"
            )
        )

        if not display_rows:
            tk.Label(
                self.container,
                text="Проблемные микронавыки не найдены",
                bg=Theme.BG_BASE,
                fg="#16a34a",
                font=(Theme.FONT_FAMILY_UI, 14, "bold"),
            ).pack(pady=50)
            return

        self._create_table(display_rows, max_tasks)

    def _fetch_rows(self):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("""
            SELECT s.skill_id, s.task_type, s.skill_name, s.priority,
                   COUNT(ts.task_id) AS task_count
            FROM skills s
            LEFT JOIN task_skills ts ON s.skill_id = ts.skill_id
            GROUP BY s.skill_id, s.task_type, s.skill_name, s.priority
            ORDER BY task_count ASC, s.task_type ASC, s.skill_id ASC
        """)
        rows = c.fetchall()
        conn.close()
        return rows

    def _create_table(self, rows, max_tasks):
        tree_frame = tk.Frame(self.container)
        tree_frame.pack(fill="both", expand=True)

        cols = ("task_count", "skill_id", "task_type", "skill_name", "priority")
        hdrs = ("Кол-во заданий", "ID", "Тип задания", "Название навыка", "Приоритет")
        widths = (140, 80, 120, 650, 130)

        style = ttk.Style()
        style.configure("LowCoverage.Treeview", rowheight=32, font=(Theme.FONT_FAMILY_UI, 12))
        style.configure("LowCoverage.Treeview.Heading", font=(Theme.FONT_FAMILY_UI, 12, "bold"))

        self.tree = ttk.Treeview(
            tree_frame, columns=cols, show="headings", style="LowCoverage.Treeview"
        )
        self._sort_directions = {col: True for col in cols}

        for col, h, w in zip(cols, hdrs, widths):
            self.tree.heading(col, text=h, command=lambda c=col: self._sort_tree(c))
            anchor = "w" if col == "skill_name" else "center"
            self.tree.column(col, width=w, anchor=anchor)

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        self.tree.tag_configure("missing", background="#fecdd3")
        self.tree.tag_configure("low", background="#fed7aa")
        self.tree.tag_configure("ok", background="#dcfce7")


        for skill_id, task_type, skill_name, priority, task_count in rows:
            if task_count == 0:
                tag = "missing"
            elif task_count <= max_tasks:
                tag = "low"
            else:
                tag = "ok"

            self.tree.insert(
                "",
                "end",
                values=(
                    task_count,
                    skill_id,
                    task_type if task_type else "-",
                    skill_name,
                    priority if priority else "-",
                ),
                tags=(tag,),
            )

        self.tree.bind("<Double-Button-1>", self._on_skill_double_click)

    def _sort_tree(self, col):
        self._sort_directions[col] = not self._sort_directions[col]
        reverse = self._sort_directions[col]
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]

        def sort_key(item):
            """Сортирует key."""
            val = item[0]
            try:
                return (0, float(val))
            except (ValueError, TypeError):
                return (1, str(val).lower())

        items.sort(key=sort_key, reverse=reverse)
        for index, (_, k) in enumerate(items):
            self.tree.move(k, "", index)

        hdrs = {
            "task_count": "Кол-во заданий",
            "skill_id": "ID",
            "task_type": "Тип задания",
            "skill_name": "Название навыка",
            "priority": "Приоритет",
        }
        arrow = " ▼" if reverse else " ▲"
        for c in self._sort_directions:
            text = hdrs.get(c, c)
            self.tree.heading(c, text=text + arrow if c == col else text)

    def _export_csv(self):
        try:
            max_tasks = max(0, int(self.max_tasks_var.get()))
        except (tk.TclError, ValueError):
            max_tasks = self.MAX_TASKS

        try:
            filename = filedialog.asksaveasfilename(
                defaultextension=".csv",
                filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
                initialfile=f"low_coverage_skills_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            )
            if not filename:
                return

            rows = self._fetch_rows()
            if self.only_problem_var.get():
                rows = [row for row in rows if row[4] <= max_tasks]

            with open(filename, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(
                    [
                        "Количество заданий",
                        "ID навыка",
                        "Тип задания",
                        "Название навыка",
                        "Приоритет",
                    ]
                )
                for skill_id, task_type, skill_name, priority, task_count in rows:
                    writer.writerow(
                        [
                            task_count,
                            skill_id,
                            task_type if task_type else "-",
                            skill_name,
                            priority if priority else "-",
                        ]
                    )

            messagebox.showinfo("Успех", f"Отчёт экспортирован в:\n{filename}")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка экспорта: {e}")
            import traceback

            traceback.print_exc()

    def _on_skill_double_click(self, event):
        selected_item = self.tree.focus()
        if not selected_item:
            return

        values = self.tree.item(selected_item, "values")
        if not values or len(values) < 4:
            return

        try:
            skill_id = int(values[1])
        except (ValueError, TypeError):
            messagebox.showwarning("Внимание", f"Некорректный ID навыка: {values[1]}")
            return

        TaskListWindow(
            self.parent,
            skill_id=skill_id,
            task_type=values[2],
            skill_name=values[3],
        )

