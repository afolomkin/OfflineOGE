"""Auto-split from start.py (classes: SkillsUsageReportPanel)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.skills.reports import SkillReports
from qapp.skills.task_list import TaskListWindow


class SkillsUsageReportPanel:
    """Встраиваемая панель отчёта по использованию микронавыков в базе."""

    def __init__(self, parent_frame):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.db_path = os.path.join(_state.filepath, "database.db")
        self._sort_directions = {}
        self._max_count = 1
        self._create_widgets()
        self._load_report()

    def _create_widgets(self):
        """Создание виджетов."""

        top_bar = tk.Frame(self.parent, bg="#475569", height=60)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)

        tk.Label(
            top_bar,
            text="Отчёт по использованию микронавыков",
            bg="#475569",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
        ).pack(side="left", padx=20, pady=15)

        tk.Button(
            top_bar,
            text="Обновить",
            command=self._load_report,
            bg="#60a5fa",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
            relief="flat",
            padx=15,
            cursor="hand2",
        ).pack(side="right", padx=20, pady=10)

        tk.Button(
            top_bar,
            text="Экспорт CSV",
            command=self._export_csv,
            bg="#34d399",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
            relief="flat",
            padx=15,
            cursor="hand2",
        ).pack(side="right", padx=10, pady=10)


        self.container = tk.Frame(self.parent, bg=Theme.BG_BASE)
        self.container.pack(fill="both", expand=True, padx=10, pady=10)

    def _load_report(self):
        """Загрузка и отображение отчёта."""

        for widget in self.container.winfo_children():
            widget.destroy()

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()


            c.execute("""
                SELECT s.skill_id, s.skill_name, s.task_type, s.priority,
                       COUNT(ts.task_id) as usage_count,
                       COALESCE(MIN(t.level), -1) as task_level
                FROM skills s
                LEFT JOIN task_skills ts ON s.skill_id = ts.skill_id
                LEFT JOIN tasks t ON ts.task_id = t.image_path
                GROUP BY s.skill_id, s.skill_name, s.task_type, s.priority
                ORDER BY usage_count ASC, s.skill_id ASC
            """)

            skills_data = c.fetchall()
            conn.close()

            if not skills_data:
                tk.Label(
                    self.container,
                    text="Нет данных о навыках в базе",
                    bg=Theme.BG_BASE,
                    fg=Theme.DANGER,
                    font=(Theme.FONT_FAMILY_UI, 14),
                ).pack(pady=50)
                return


            self._max_count = max(row[4] for row in skills_data) if skills_data else 1
            if self._max_count == 0:
                self._max_count = 1

            self._level_cache = {row[0]: row[5] for row in skills_data}

            self._create_table(skills_data)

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

    def _create_table(self, skills_data):
        """Создание таблицы с цветовой индикацией."""

        tree_frame = tk.Frame(self.container)
        tree_frame.pack(fill="both", expand=True)


        cols = ("skill_id", "task_type", "skill_name", "task_level", "usage_count")
        hdrs = ("ID", "Тип задания", "Название навыка", "Уровень", "Кол-во использований")
        widths = (80, 130, 550, 100, 150)


        style = ttk.Style()
        style.configure("Report.Treeview", rowheight=32, font=(Theme.FONT_FAMILY_UI, 12))
        style.configure("Report.Treeview.Heading", font=(Theme.FONT_FAMILY_UI, 12, "bold"))


        self.tree = ttk.Treeview(
            tree_frame, columns=cols, show="headings", style="Report.Treeview"
        )


        self._sort_directions = {col: True for col in cols}


        for col, h, w in zip(cols, hdrs, widths):
            self.tree.heading(col, text=h, command=lambda c=col: self._sort_tree(c))
            if col == "skill_name":
                self.tree.column(col, width=w, anchor="w")
            else:
                self.tree.column(col, width=w, anchor="center")


        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        def _on_mousewheel(event):
            self.tree.yview_scroll(int(-1 * (event.delta / 120)), "units")

        self.tree.bind("<MouseWheel>", _on_mousewheel)
        self.container.bind("<MouseWheel>", _on_mousewheel)


        for idx, row in enumerate(skills_data):
            skill_id, skill_name, task_type, priority, usage_count, task_level = row

            level_str = str(task_level) if task_level >= 0 else "-"

            if usage_count == 0:
                bg_color = "#fecdd3"
            else:
                bg_color = self._get_color(usage_count, self._max_count)


            tag_name = f"row_{idx}"
            self.tree.tag_configure(tag_name, background=bg_color)


            self.tree.insert(
                "",
                "end",
                values=(
                    skill_id,
                    task_type if task_type else "-",
                    skill_name,
                    level_str,
                    usage_count,
                ),
                tags=(tag_name,),
            )


        self.tree.bind("<Double-Button-1>", self._on_skill_double_click)

    def _sort_tree(self, col):
        """Сортировка таблицы по колонке с переключением направления."""

        self._sort_directions[col] = not self._sort_directions[col]
        reverse = self._sort_directions[col]


        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]

        def sort_key(x):
            """Сортируем: для числовых колонок — как числа, для текстовых — как строки"""
            val = x[0]
            try:
                return (0, float(val))
            except (ValueError, TypeError):
                return (1, str(val).lower())

        items.sort(key=sort_key, reverse=reverse)


        for index, (_, k) in enumerate(items):
            self.tree.move(k, "", index)


        hdrs = {
            "skill_id": "ID",
            "task_type": "Тип задания",
            "skill_name": "Название навыка",
            "task_level": "Уровень",
            "usage_count": "Кол-во использований",
        }
        arrow = " ▼" if reverse else " ▲"
        for c in self._sort_directions:
            base_name = hdrs.get(c, c)
            if c == col:
                self.tree.heading(c, text=base_name + arrow)
            else:
                self.tree.heading(c, text=base_name)

    def _get_color(self, value, max_value):
        """Получение пастельного цвета для тепловой карты.

        Градиент: пастельный оранжевый → жёлтый → зелёный
        """
        if max_value == 0:
            return "#fed7aa"

        ratio = min(value / max_value, 1.0)


        if ratio < 0.5:

            r = int(254 * (1 - ratio * 2) + 254 * ratio * 2)
            g = int(215 * (1 - ratio * 2) + 240 * ratio * 2)
            b = int(170 * (1 - ratio * 2) + 138 * ratio * 2)
        else:

            r = int(254 * (1 - (ratio - 0.5) * 2) + 134 * (ratio - 0.5) * 2)
            g = int(240 * (1 - (ratio - 0.5) * 2) + 239 * (ratio - 0.5) * 2)
            b = int(138 * (1 - (ratio - 0.5) * 2) + 172 * (ratio - 0.5) * 2)


        r = max(0, min(255, r))
        g = max(0, min(255, g))
        b = max(0, min(255, b))

        return f"#{r:02x}{g:02x}{b:02x}"

    def _export_csv(self):
        """Экспорт отчёта в CSV."""
        try:
            from tkinter import filedialog

            filename = filedialog.asksaveasfilename(
                defaultextension=".csv",
                filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
                initialfile=f"skills_usage_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            )

            if not filename:
                return

            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            c.execute("""
                SELECT s.skill_id, s.skill_name, s.task_type, s.priority,
                       COUNT(ts.task_id) as usage_count,
                       COALESCE(MIN(t.level), -1) as task_level
                FROM skills s
                LEFT JOIN task_skills ts ON s.skill_id = ts.skill_id
                LEFT JOIN tasks t ON ts.task_id = t.image_path
                GROUP BY s.skill_id, s.skill_name, s.task_type, s.priority
                ORDER BY usage_count ASC, s.skill_id ASC
            """)

            skills_data = c.fetchall()
            conn.close()

            with open(filename, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(
                    [
                        "ID навыка",
                        "Название",
                        "Тип задания",
                        "Уровень",
                        "Приоритет",
                        "Кол-во использований",
                    ]
                )

                for idx, row in enumerate(skills_data, 1):
                    skill_id, skill_name, task_type, priority, usage_count, task_level = row
                    level_str = str(task_level) if task_level >= 0 else "-"
                    writer.writerow(
                        [
                            skill_id,
                            skill_name,
                            task_type,
                            level_str,
                            priority if priority else "-",
                            usage_count,
                        ]
                    )

            messagebox.showinfo("Успех", f"Отчёт экспортирован в:\n{filename}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка экспорта: {e}")
            import traceback

            traceback.print_exc()

    def _on_skill_double_click(self, event):
        """Обработка двойного клика по строке с навыком."""

        selected_item = self.tree.focus()
        if not selected_item:
            return


        values = self.tree.item(selected_item, "values")
        if not values or len(values) < 5:
            return

        skill_id = values[0]
        task_type = values[1]
        skill_name = values[2]


        try:
            skill_id_int = int(skill_id)
        except (ValueError, TypeError):
            messagebox.showwarning("Внимание", f"Некорректный ID навыка: {skill_id}")
            return


        TaskListWindow(
            self.parent,
            skill_id=skill_id_int,
            task_type=task_type,
            skill_name=skill_name,
        )

