"""Auto-split from start.py (classes: ClassSkillsPanel)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.skills.reports import SkillReports


class ClassSkillsPanel:
    """Встраиваемая панель для отображения навыков класса."""

    def __init__(self, parent_frame):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.db_path = os.path.join(_state.filepath, "database.db")
        self.txt_path = os.path.join(_state.filepath, "ucheniki.txt")
        self.all_students = {}
        self._sort_directions = {}
        self.showing_graphs = False
        self.graph_frame = None
        self.tree_frame = None
        self._create_widgets()
        self._load_data()

    def _create_widgets(self):
        """Создание элементов интерфейса."""
        header_frame = tk.Frame(self.parent, bg="#475569", height=60)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)

        tk.Label(
            header_frame,
            text="Навыки класса",
            bg="#475569",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
        ).pack(side="left", padx=20, pady=15)


        filter_frame = tk.Frame(self.parent, bg="#f1f5f9")
        filter_frame.pack(fill="x", pady=10, padx=10)

        tk.Label(
            filter_frame, text="Класс:", bg="#f1f5f9", font=(Theme.FONT_FAMILY_UI, 11)
        ).pack(side="left", padx=5)

        self.class_cb = ttk.Combobox(filter_frame, state="readonly", width=15)
        self.class_cb.pack(side="left", padx=5)
        self.class_cb.bind("<<ComboboxSelected>>", self._on_class_selected)

        ttk.Button(
            filter_frame, text="Обновить", command=self._load_data
        ).pack(side="left", padx=10)

        ttk.Button(
            filter_frame, text="Экспорт CSV", command=self._export_csv
        ).pack(side="left", padx=5)


        self.graph_btn = ttk.Button(
            filter_frame, text="График", command=self._toggle_view
        )
        self.graph_btn.pack(side="left", padx=5)


        self.tree_frame = tk.Frame(self.parent)
        self.tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

        cols = ("fio", "level", "grade", "mastered", "in_progress", "avg_percent")
        hdrs = ("Фамилия Имя", "Уровень", "Оценка", "Освоено", "В процессе", "Средний процент прогресса")
        widths = (250, 100, 100, 120, 120, 180)

        style = ttk.Style()
        style.configure("ClassSkills.Treeview", rowheight=32, font=(Theme.FONT_FAMILY_UI, 11))
        style.configure(
            "ClassSkills.Treeview.Heading", font=(Theme.FONT_FAMILY_UI, 11, "bold")
        )

        self.tree = ttk.Treeview(
            self.tree_frame, columns=cols, show="headings", style="ClassSkills.Treeview"
        )

        self._sort_directions = {col: True for col in cols}

        for col, h, w in zip(cols, hdrs, widths):
            self.tree.heading(col, text=h, command=lambda c=col: self._sort_tree(c))
            self.tree.column(col, width=w, anchor="w" if col == "fio" else "center")

        vsb = ttk.Scrollbar(self.tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)


        self.graph_frame = tk.Frame(self.parent)


        self.summary_var = StringVar()
        tk.Label(
            self.parent,
            textvariable=self.summary_var,
            bg="white",
            font=(Theme.FONT_FAMILY_UI, 11),
            fg="#475569",
        ).pack(pady=5)

    def _load_data(self):
        """Загрузка данных учеников и классов."""
        try:

            classes = set()
            self.all_students = {}

            with open(self.txt_path, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 7:
                        class_name = parts[0].strip()
                        last_name = parts[1].strip()
                        first_name = parts[2].strip()
                        middle_name = parts[3].strip()
                        try:
                            student_id = int(parts[6].strip())
                        except (ValueError, IndexError):
                            continue

                        classes.add(class_name)
                        if class_name not in self.all_students:
                            self.all_students[class_name] = []
                        self.all_students[class_name].append(
                            {
                                "id": student_id,
                                "last_name": last_name,
                                "first_name": first_name,
                                "middle_name": middle_name,
                            }
                        )


            self.class_cb["values"] = sorted(classes)
            if classes:
                self.class_cb.set(sorted(classes)[0])
                self._on_class_selected()

        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка загрузки данных: {e}")
            import traceback
            traceback.print_exc()

    def _on_class_selected(self, event=None):
        """Обработка выбора класса."""
        selected_class = self.class_cb.get()
        if not selected_class:
            return


        for item in self.tree.get_children():
            self.tree.delete(item)

        students = self.all_students.get(selected_class, [])
        if not students:
            self.summary_var.set("Нет учеников в выбранном классе")
            return


        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            table_data = []

            for student in students:
                student_id = student["id"]
                fio = f"{student['last_name']} {student['first_name']}"


                cursor.execute(
                    "SELECT skills, level, avg FROM students WHERE id = ?", (student_id,)
                )
                result = cursor.fetchone()

                if result:
                    skills_json = result[0]
                    level = result[1] if result[1] is not None else 0
                    avg_grade = result[2] if result[2] is not None else 0.0

                    try:
                        skills_data = json.loads(skills_json) if skills_json else {}
                    except (json.JSONDecodeError, TypeError):
                        skills_data = {}
                else:
                    skills_data = {}
                    level = 0
                    avg_grade = 0.0


                active_skills = {
                    skill_id: progress
                    for skill_id, progress in skills_data.items()
                    if progress > 0
                }

                if not active_skills:

                    continue


                mastered = sum(1 for p in active_skills.values() if p >= 0.8)
                in_progress = sum(
                    1 for p in active_skills.values() if 0 < p < 0.8
                )
                avg_percent = (
                    sum(active_skills.values()) / len(active_skills) * 100
                    if active_skills
                    else 0
                )

                table_data.append(
                    {
                        "fio": fio,
                        "level": level,
                        "grade": avg_grade,
                        "mastered": mastered,
                        "in_progress": in_progress,
                        "avg_percent": avg_percent,
                    }
                )

            conn.close()

            for data in table_data:
                self.tree.insert(
                    "",
                    "end",
                    values=(
                        data["fio"],
                        data["level"],
                        f"{data['grade']:.1f}",
                        data["mastered"],
                        data["in_progress"],
                        f"{data['avg_percent']:.1f}%",
                    ),
                )


            total_students = len(table_data)
            self.summary_var.set(f"Всего учеников с начатыми навыками: {total_students}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка загрузки навыков: {e}")
            import traceback
            traceback.print_exc()

    def _sort_tree(self, col):
        """Сортировка таблицы по колонке."""
        self._sort_directions[col] = not self._sort_directions[col]
        reverse = self._sort_directions[col]

        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]

        def sort_key(x):
            """Сортирует key."""
            val = x[0]
            try:
                val_clean = val.replace("%", "").replace(",", ".")
                return (0, float(val_clean))
            except (ValueError, AttributeError):
                return (1, val.lower())

        items.sort(key=sort_key, reverse=reverse)

        for index, (_, k) in enumerate(items):
            self.tree.move(k, "", index)

        hdrs = {
            "fio": "Фамилия Имя",
            "level": "Уровень",
            "grade": "Оценка",
            "mastered": "Освоено",
            "in_progress": "В процессе",
            "avg_percent": "Средний процент прогресса",
        }
        arrow = " ▼" if reverse else " ▲"
        for c in self._sort_directions:
            base_name = hdrs.get(c, c)
            if c == col:
                self.tree.heading(c, text=base_name + arrow)
            else:
                self.tree.heading(c, text=base_name)

    def _export_csv(self):
        """Экспорт данных в CSV."""
        try:
            from tkinter import filedialog
            import csv

            filename = filedialog.asksaveasfilename(
                defaultextension=".csv",
                filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
                initialfile=f"class_skills_{self.class_cb.get()}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            )

            if not filename:
                return

            with open(filename, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(
                    ["Фамилия Имя", "Уровень", "Оценка", "Освоено", "В процессе", "Средний процент прогресса"]
                )

                for item in self.tree.get_children():
                    values = self.tree.item(item, "values")
                    writer.writerow(values)

            messagebox.showinfo("Успех", f"Данные экспортированы в:\n{filename}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка экспорта: {e}")
            import traceback
            traceback.print_exc()

    def _toggle_view(self):
        """Переключение между таблицей и графиками."""
        if self.showing_graphs:

            self.graph_frame.pack_forget()
            self.tree_frame.pack(fill="both", expand=True, padx=10, pady=10)
            self.graph_btn.configure(text="График")
            self.showing_graphs = False
        else:

            self.tree_frame.pack_forget()
            self._show_heatmaps()
            self.graph_frame.pack(fill="both", expand=True, padx=10, pady=10)
            self.graph_btn.configure(text="Показать таблицу")
            self.showing_graphs = True

    def _prepare_heatmap_data(self):
        """Подготовка данных для тепловой карты."""
        selected_class = self.class_cb.get()
        if not selected_class:
            return None, None

        students = self.all_students.get(selected_class, [])
        if not students:
            return None, None

        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()


            student_skills = {}
            all_skill_ids = set()

            for student in students:
                student_id = student["id"]
                fio = f"{student['last_name']} {student['first_name']}"

                cursor.execute("SELECT skills FROM students WHERE id = ?", (student_id,))
                result = cursor.fetchone()

                if result and result[0]:
                    try:
                        skills_data = json.loads(result[0])

                        active_skills = {k: v for k, v in skills_data.items() if v > 0}
                        if active_skills:
                            student_skills[fio] = active_skills
                            all_skill_ids.update(active_skills.keys())
                    except (json.JSONDecodeError, TypeError):
                        continue

            if not student_skills or not all_skill_ids:
                conn.close()
                return None, None


            skill_names = {}
            for skill_id in all_skill_ids:
                cursor.execute("SELECT skill_name FROM skills WHERE skill_id = ?", (skill_id,))
                row = cursor.fetchone()
                skill_names[skill_id] = row[0] if row else f"Навык {skill_id}"

            conn.close()

            return student_skills, skill_names

        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка подготовки данных: {e}")
            import traceback
            traceback.print_exc()
            return None, None

    def _show_heatmaps(self):
        """Отображение столбчатой диаграммы по навыкам."""
        for widget in self.graph_frame.winfo_children():
            widget.destroy()


        student_skills, skill_names = self._prepare_heatmap_data()

        if not student_skills or not skill_names:
            tk.Label(
                self.graph_frame,
                text="Нет данных для отображения графиков.\nВыберите класс с учениками, у которых есть начатые навыки.",
                font=(Theme.FONT_FAMILY_UI, 14),
                fg="#666"
            ).pack(pady=50)
            return


        canvas = tk.Canvas(self.graph_frame, bg="white")
        scrollbar = ttk.Scrollbar(self.graph_frame, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg="white")

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)


        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind_all("<MouseWheel>", _on_mousewheel)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")


        try:
            self._create_skills_histogram(scrollable_frame, student_skills, skill_names)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка построения графика: {e}")
            import traceback
            traceback.print_exc()

    def _create_skills_histogram(self, parent, student_skills, skill_names):
        """Создание столбчатой гистограммы по всем навыкам с прогрессом > 0."""
        try:

            skills = sorted(skill_names.keys())


            skill_data = []
            for skill_id in skills:
                total = 0
                count = 0
                for student_data in student_skills.values():
                    if skill_id in student_data and student_data[skill_id] > 0:
                        total += student_data[skill_id]
                        count += 1

                if count > 0:
                    avg_progress = total / count
                    skill_data.append({
                        'id': skill_id,
                        'name': skill_names[skill_id],
                        'progress': avg_progress,
                        'count': count
                    })

            if not skill_data:
                tk.Label(
                    parent,
                    text="Нет навыков с прогрессом > 0",
                    font=(Theme.FONT_FAMILY_UI, 14),
                    fg="#666"
                ).pack(pady=50)
                return

            fig_height = max(4, len(skill_data) * 0.12)
            fig = Figure(figsize=(10, fig_height), dpi=100)
            ax = fig.add_subplot(111)


            skill_labels = [f"#{i+1}" for i in range(len(skill_data))]
            progress_values = [s['progress'] * 100 for s in skill_data]


            colors = plt.cm.RdYlGn([p / 100 for p in progress_values])


            bars = ax.barh(range(len(skill_labels)), progress_values, height=0.8, color=colors, edgecolor='black', linewidth=0.5)


            ax.set_yticks(range(len(skill_labels)))
            ax.set_yticklabels(skill_labels, fontsize=8)
            ax.set_xlabel("Средний прогресс (%)", fontsize=10, weight='bold')
            ax.set_title(f"Прогресс по микронавыкам класса ({len(skill_data)} навыков)",
                        fontsize=12, weight='bold', pad=10)
            ax.set_xlim(0, 100)


            for i, (bar, val, data) in enumerate(zip(bars, progress_values, skill_data)):
                ax.text(val + 1, i, f"{val:.1f}% ({data['count']} уч.)",
                       va='center', fontsize=7, weight='bold')


            ax.grid(axis='x', alpha=0.3, linestyle='--')
            ax.set_axisbelow(True)


            fig.tight_layout(pad=1.0)


            frame = tk.LabelFrame(
                parent,
                text=f"📊 Столбчатая диаграмма прогресса по навыкам",
                font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                bg="white",
                fg="#2c3e50"
            )
            frame.pack(fill="both", expand=True, padx=10, pady=10)

            canvas_widget = FigureCanvasTkAgg(fig, master=frame)
            canvas_widget.draw()
            canvas_widget.get_tk_widget().pack(fill="both", expand=True, padx=5, pady=5)

            plt.close(fig)

        except Exception as e:
            print(f"Ошибка создания гистограммы: {e}")
            import traceback
            traceback.print_exc()

