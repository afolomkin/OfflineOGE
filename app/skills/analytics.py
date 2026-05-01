"""Auto-split from start.py (classes: SkillAnalyticsWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.skills.reports import SkillReports


class SkillAnalyticsWindow:
    """Окно аналитики навыков для учителя/администратора."""

    def __init__(self, parent=None, parent_frame=None):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.filepath = _state.filepath
        self.db_path = _state.filepath + "/database.db"
        self.txt_path = _state.filepath + "/ucheniki.txt"
        self._embedded = parent_frame is not None
        self.action_button_style = {
            "bg": Theme.BG_ACTIVE,
            "fg": Theme.TEXT_PRIMARY,
            "activebackground": Theme.BORDER_STRONG,
            "activeforeground": Theme.TEXT_PRIMARY,
            "font": (Theme.FONT_FAMILY_UI, 12, "bold"),
            "relief": tk.FLAT,
            "padx": 18,
            "pady": 5,
        }

        if self._embedded:
            self.window = parent_frame
        else:
            self.window = tk.Toplevel(parent) if parent else tk.Tk()
            self.window.title("Аналитика навыков")
            Utils.maximize_window(self.window)


        self.main_container = tk.Frame(self.window, bg="white")
        self.main_container.pack(fill=tk.BOTH, expand=True)


        ctrl_panel = self._create_control_panel()
        ctrl_panel.pack(fill=tk.X, side=tk.TOP)


        self.tab_view = ttk.Notebook(self.main_container)
        self.tab_view.pack(fill=tk.BOTH, expand=True, padx=8, pady=5)

        self.heat_tab = ttk.Frame(self.tab_view)
        self.tab_view.add(self.heat_tab, text="🔥 Тепловая карта")

        self.rating_tab = ttk.Frame(self.tab_view)
        self.tab_view.add(self.rating_tab, text="📊 Рейтинг проблемных")

        self.progress_tab = ttk.Frame(self.tab_view)
        self.tab_view.add(self.progress_tab, text="✅ Прогресс освоения")

        self.compare_tab = ttk.Frame(self.tab_view)
        self.tab_view.add(self.compare_tab, text="👥 Сравнение учеников")

        self._create_heatmap_tab(self.heat_tab)
        self._create_rating_tab(self.rating_tab)
        self._create_progress_tab(self.progress_tab)
        self._create_compare_tab(self.compare_tab)

    def _create_control_panel(self):
        """Создать панель управления с периодом и кнопками."""
        panel = tk.Frame(self.main_container, bg="#1e293b", height=65)
        panel.pack_propagate(False)


        left_frame = tk.Frame(panel, bg="#1e293b")
        left_frame.pack(side=tk.LEFT, fill=tk.Y, padx=15)

        tk.Label(
            left_frame,
            text="📅 Период:",
            bg="#1e293b",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 13, "bold"),
        ).pack(side=tk.LEFT, padx=12)

        self.date_from_var = tk.StringVar()
        self.date_to_var = tk.StringVar()

        today = datetime.now()
        year_ago = today - timedelta(days=365)
        self.date_from_var.set(year_ago.strftime("%Y-%m-%d"))
        self.date_to_var.set(today.strftime("%Y-%m-%d"))

        tk.Label(
            left_frame, text="С:", bg="#1e293b", fg=Theme.TEXT_DISABLED, font=(Theme.FONT_FAMILY_UI, 12)
        ).pack(side=tk.LEFT, padx=8)
        self.date_from_entry = DateEntry(
            left_frame,
            textvariable=self.date_from_var,
            width=12,
            date_pattern="yyyy-mm-dd",
            font=(Theme.FONT_FAMILY_UI, 12),
        )
        self.date_from_entry.pack(side=tk.LEFT, padx=4)

        tk.Label(
            left_frame, text="По:", bg="#1e293b", fg=Theme.TEXT_DISABLED, font=(Theme.FONT_FAMILY_UI, 12)
        ).pack(side=tk.LEFT, padx=8)
        self.date_to_entry = DateEntry(
            left_frame,
            textvariable=self.date_to_var,
            width=12,
            date_pattern="yyyy-mm-dd",
            font=(Theme.FONT_FAMILY_UI, 12),
        )
        self.date_to_entry.pack(side=tk.LEFT, padx=4)

        tk.Button(
            left_frame,
            text="✅ Применить",
            command=self._refresh_all,
            **self.action_button_style,
        ).pack(side=tk.LEFT, padx=20)


        right_frame = tk.Frame(panel, bg="#1e293b")
        right_frame.pack(side=tk.RIGHT, fill=tk.Y, padx=15)

        tk.Button(
            right_frame,
            text="💾 Сохранить PDF",
            command=self._save_to_pdf,
            **self.action_button_style,
        ).pack(side=tk.LEFT, padx=8)
        tk.Button(
            right_frame,
            text="🖨 Печать",
            command=self._print_report,
            **self.action_button_style,
        ).pack(side=tk.LEFT, padx=8)

        return panel

    def _get_db_students(self):
        """Получить учеников из таблицы students."""
        if not os.path.exists(self.db_path):
            return {}

        students_by_id = {}
        try:
            with sqlite3.connect(self.db_path) as conn:
                c = conn.cursor()
                c.execute("SELECT id, lname, fname, COALESCE(och, '') FROM students")
                for sid, lname, fname, och in c.fetchall():
                    try:
                        students_by_id[int(sid)] = (
                            str(lname).strip(),
                            str(fname).strip(),
                            str(och).strip(),
                        )
                    except (TypeError, ValueError):
                        continue
        except Exception:
            return {}

        return students_by_id

    def _get_current_students(self):
        """Получить учеников из ucheniki.txt, которые есть в database.db."""
        current = set()
        db_students = self._get_db_students()
        if not db_students:
            return current

        try:
            with open(self.txt_path, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 7:
                        try:
                            sid = int(parts[6])
                        except ValueError:
                            continue
                        student = db_students.get(sid)
                        if student == (
                            parts[1].strip(),
                            parts[2].strip(),
                            parts[3].strip(),
                        ):
                            current.add(
                                (parts[0].strip(), parts[1].strip(), parts[2].strip())
                            )
        except Exception:
            pass

        return current

    def _get_available_classes(self):
        """Получить классы из статистики, ограниченные актуальными учениками БД."""
        statistic_classes = set(k[0] for k in self._get_all_students_tests().keys())
        db_classes = set(k[0] for k in self._get_current_students())
        return sorted(statistic_classes & db_classes)

    def _refresh_all(self):
        """Обновить все вкладки при изменении периода."""
        for tab in [
            self.heat_tab,
            self.rating_tab,
            self.progress_tab,
            self.compare_tab,
        ]:
            for w in tab.winfo_children():
                w.destroy()

        self._create_heatmap_tab(self.heat_tab)
        self._create_rating_tab(self.rating_tab)
        self._create_progress_tab(self.progress_tab)
        self._create_compare_tab(self.compare_tab)

    def _get_all_students_tests(self):
        """Загрузить все тесты всех учеников из statistic.txt (с фильтрацией по периоду)."""
        statistic_file = self.filepath + "/variant/statistic.txt"
        students_data = {}

        date_from = self.date_from_var.get()
        date_to = self.date_to_var.get()

        if not os.path.exists(statistic_file):
            return students_data

        try:
            with open(statistic_file, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("|")
                    if len(parts) < 50:
                        continue
                    if parts[0].startswith("#"):
                        continue

                    kl = parts[3].strip()
                    lname = parts[4].strip()
                    fname = parts[5].strip()
                    test_date = parts[2].strip()


                    if date_from and test_date < date_from:
                        continue
                    if date_to and test_date > date_to:
                        continue

                    task_results = {}
                    for i in range(10):
                        val = parts[27 + i].strip()
                        task_results[i + 1] = int(val) if val in ["0", "1"] else 0

                    theory_used = set()
                    if len(parts) > 51:
                        theory_field = parts[51].strip()
                        if theory_field:
                            for sep in [",", ";", " "]:
                                if sep in theory_field:
                                    try:
                                        theory_used = set(
                                            int(x.strip())
                                            for x in theory_field.split(sep)
                                            if x.strip().isdigit()
                                        )
                                        break
                                    except Exception:
                                        pass
                            if not theory_used and theory_field.isdigit():
                                theory_used.add(int(theory_field))

                    key = (kl, lname, fname)
                    if key not in students_data:
                        students_data[key] = []

                    students_data[key].append(
                        {
                            "date": test_date,
                            "tasks": task_results,
                            "theory_used": theory_used,
                            "score": parts[48].strip() if len(parts) > 48 else "0",
                        }
                    )

            for key in students_data:
                students_data[key].sort(key=lambda x: x["date"])

        except Exception as e:
            print(f"Ошибка чтения statistic.txt: {e}")

        return students_data

    def _calculate_student_skills(self, tests):
        """Вычислить навыки ученика по всем тестам."""
        if not os.path.exists(self.db_path):
            return {}

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute(
                "SELECT ts.task_id, ts.skill_id FROM task_skills ts JOIN skills s ON ts.skill_id = s.skill_id"
            )
            task_skills = c.fetchall()
            conn.close()

            task_to_skills = {}
            for task_id, skill_id in task_skills:
                try:
                    task_num = int(task_id.split("/")[0])
                except Exception:
                    continue
                if task_num not in task_to_skills:
                    task_to_skills[task_num] = []
                task_to_skills[task_num].append(str(skill_id))

            running_skills = {}
            for test in tests:
                for task_num, is_solved in test["tasks"].items():
                    if task_num not in task_to_skills:
                        continue
                    used_theory = task_num in test.get("theory_used", set())
                    for skill_id in task_to_skills[task_num]:
                        if skill_id not in running_skills:
                            running_skills[skill_id] = 0.0
                        if is_solved == 1:
                            delta = 0.15 if used_theory else 0.2
                        else:
                            delta = 0.0
                        running_skills[skill_id] = max(
                            0.0, min(1.0, running_skills[skill_id] + delta)
                        )

            return running_skills
        except Exception:
            return {}

    def _create_heatmap_tab(self, parent):
        """Создать вкладку тепловой карты."""
        ctrl_frame = tk.Frame(parent, bg="white")
        ctrl_frame.pack(fill=tk.X, padx=20, pady=15)

        tk.Label(
            ctrl_frame, text="Класс:", bg="white", font=(Theme.FONT_FAMILY_UI, 14, "bold")
        ).pack(side=tk.LEFT, padx=10)
        class_cb = ttk.Combobox(
            ctrl_frame, state="readonly", width=14, font=(Theme.FONT_FAMILY_UI, 13)
        )
        class_cb.pack(side=tk.LEFT, padx=10)

        period_info = tk.Label(
            ctrl_frame, text="", bg="white", fg="#666", font=(Theme.FONT_FAMILY_UI, 12)
        )
        period_info.pack(side=tk.LEFT, padx=20)


        self.heat_show_zero = tk.BooleanVar(value=False)
        self.heat_show_full = tk.BooleanVar(value=False)

        tk.Checkbutton(
            ctrl_frame,
            text="Показать неосвоенные (0)",
            variable=self.heat_show_zero,
            bg="white",
            font=(Theme.FONT_FAMILY_UI, 11),
            command=lambda: load_heatmap(),
        ).pack(side=tk.LEFT, padx=10)
        tk.Checkbutton(
            ctrl_frame,
            text="Показать освоенные (1)",
            variable=self.heat_show_full,
            bg="white",
            font=(Theme.FONT_FAMILY_UI, 11),
            command=lambda: load_heatmap(),
        ).pack(side=tk.LEFT, padx=10)

        tk.Button(
            ctrl_frame,
            text="📊 Загрузить",
            command=lambda: load_heatmap(),
            **self.action_button_style,
        ).pack(side=tk.LEFT, padx=15)

        canvas = tk.Canvas(parent, bg="white", highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        scrollable = tk.Frame(canvas, bg="white")

        scrollable.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=scrollable, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)

        def load_heatmap(*_):
            """Загружает heatmap."""
            for w in scrollable.winfo_children():
                w.destroy()

            kl = class_cb.get()
            if not kl:
                return

            date_from = self.date_from_var.get()
            date_to = self.date_to_var.get()
            period_info.config(text=f"Период: {date_from} → {date_to}")

            all_students = self._get_all_students_tests()
            current_students = self._get_current_students()


            class_students = {}
            for (c, l, f), tests in all_students.items():
                if c != kl:
                    continue
                if (c, l, f) not in current_students:
                    continue
                has_in_period = any(date_from <= t["date"] <= date_to for t in tests)
                if has_in_period:
                    class_students[(c, l, f)] = tests

            if not class_students:
                tk.Label(
                    scrollable,
                    text="Нет данных по классу за выбранный период",
                    bg="white",
                    font=(Theme.FONT_FAMILY_UI, 14),
                ).pack(pady=50)
                return

            students_skills = {}
            for (c, l, f), tests in class_students.items():
                fio = f"{l} {f}"
                tests_in_period = [
                    t for t in tests if date_from <= t["date"] <= date_to
                ]
                students_skills[fio] = self._calculate_student_skills(tests_in_period)


            skill_info = {}
            try:
                conn = sqlite3.connect(self.db_path)
                c = conn.cursor()
                c.execute("SELECT skill_id, skill_name, priority FROM skills")
                for sid, sname, prio in c.fetchall():
                    skill_info[str(sid)] = {"name": sname, "priority": prio}
                conn.close()
            except Exception:
                pass

            all_skill_ids = sorted(skill_info.keys(), key=lambda x: int(x))


            filtered_skill_ids = set()
            for sid in all_skill_ids:
                vals = [students_skills[fio].get(sid, 0) for fio in students_skills]

                has_partial = any(0 < v < 1.0 for v in vals)
                has_nonzero = any(v > 0 for v in vals)
                all_zero = all(v == 0 for v in vals)
                all_full = all(v == 1.0 for v in vals)


                if has_nonzero and not all_full:
                    filtered_skill_ids.add(sid)

                elif self.heat_show_zero.get() and all_zero:
                    filtered_skill_ids.add(sid)

                elif self.heat_show_full.get() and all_full:
                    filtered_skill_ids.add(sid)

            all_skill_ids = sorted(filtered_skill_ids, key=lambda x: int(x))


            fio_list = sorted(students_skills.keys())
            matrix = []
            for fio in fio_list:
                row = [students_skills[fio].get(sid, 0) for sid in all_skill_ids]
                matrix.append(row)

            priorities = [
                skill_info.get(sid, {}).get("priority", 1) for sid in all_skill_ids
            ]
            labels = [
                skill_info.get(sid, {}).get("name", f"Навык {sid}")[:40]
                for sid in all_skill_ids
            ]


            fig_width = max(14, len(all_skill_ids) * 0.5)
            fig_height = max(6, len(fio_list) * 0.5 + 1)
            fig = Figure(figsize=(fig_width, fig_height), dpi=90)
            fig.patch.set_facecolor("white")
            ax = fig.add_subplot(111)
            ax.set_facecolor("white")


            cmap_high = plt.cm.colors.LinearSegmentedColormap.from_list(
                "high_prio",
                [
                    (0, "#fecaca"),
                    (0.3, "#f97316"),
                    (0.6, "#16a34a"),
                    (0.8, "#15803d"),
                    (1.0, "#052e16"),
                ],
            )
            cmap_med = plt.cm.colors.LinearSegmentedColormap.from_list(
                "med_prio",
                [
                    (0, "#fef3c7"),
                    (0.3, "#fbbf24"),
                    (0.6, "#84cc16"),
                    (0.8, "#22c55e"),
                    (1.0, "#166534"),
                ],
            )
            cmap_low = plt.cm.colors.LinearSegmentedColormap.from_list(
                "low_prio",
                [
                    (0, Theme.BG_BASE),
                    (0.3, "#e2e8f0"),
                    (0.6, "#94a3b8"),
                    (0.8, "#64748b"),
                    (1.0, "#334155"),
                ],
            )


            for row_idx, fio in enumerate(fio_list):
                for col_idx, sid in enumerate(all_skill_ids):
                    val = students_skills[fio].get(sid, 0)
                    prio = priorities[col_idx]

                    if prio == 2:
                        cmap = cmap_high
                    elif prio == 1:
                        cmap = cmap_med
                    else:
                        cmap = cmap_low

                    color = cmap(val)
                    rect = plt.Rectangle(
                        (col_idx - 0.5, row_idx - 0.5),
                        1,
                        1,
                        facecolor=color,
                        edgecolor="white",
                        linewidth=0.5,
                    )
                    ax.add_patch(rect)


                    text_color = "white" if val > 0.5 else Theme.TEXT_PRIMARY
                    ax.text(
                        col_idx,
                        row_idx,
                        f"{val:.1f}",
                        ha="center",
                        va="center",
                        fontsize=8,
                        fontweight="bold",
                        color=text_color,
                    )

            ax.set_xticks(range(len(labels)))
            ax.set_xticklabels(labels, rotation=90, ha="center", fontsize=8)
            ax.set_yticks(range(len(fio_list)))
            ax.set_yticklabels(fio_list, fontsize=15)
            ax.set_xlabel("Навыки", fontsize=13, fontweight="bold")
            ax.set_ylabel("Ученики", fontsize=13, fontweight="bold")
            ax.set_xlim(-0.5, len(all_skill_ids) - 0.5)
            ax.set_ylim(len(fio_list) - 0.5, -0.5)
            ax.tick_params(axis="x", pad=2)


            from matplotlib.patches import Patch

            legend_elements = [
                Patch(facecolor=cmap_high(0.7), label="⭐ Высокий приоритет"),
                Patch(facecolor=cmap_med(0.7), label="🔹 Средний приоритет"),
                Patch(facecolor=cmap_low(0.7), label="🔸 Низкий приоритет"),
            ]
            ax.legend(
                handles=legend_elements, loc="upper right", fontsize=10, framealpha=0.9
            )

            fig.tight_layout()

            fig_canvas = FigureCanvasTkAgg(fig, master=scrollable)
            fig_canvas.draw()
            fig_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        class_cb.bind("<<ComboboxSelected>>", load_heatmap)

        classes = self._get_available_classes()
        class_cb["values"] = classes
        if classes:
            class_cb.set(classes[0])
            load_heatmap()

    def _create_rating_tab(self, parent):
        """Создать вкладку рейтинга проблемных навыков."""
        ctrl_frame = tk.Frame(parent, bg="white")
        ctrl_frame.pack(fill=tk.X, padx=20, pady=15)

        tk.Label(
            ctrl_frame, text="Класс:", bg="white", font=(Theme.FONT_FAMILY_UI, 14, "bold")
        ).pack(side=tk.LEFT, padx=10)
        class_cb = ttk.Combobox(
            ctrl_frame, state="readonly", width=14, font=(Theme.FONT_FAMILY_UI, 13)
        )
        class_cb.pack(side=tk.LEFT, padx=10)

        self.rating_period_info = tk.Label(
            ctrl_frame, text="", bg="white", fg="#666", font=(Theme.FONT_FAMILY_UI, 12)
        )
        self.rating_period_info.pack(side=tk.RIGHT, padx=20)

        tk.Button(
            ctrl_frame,
            text="📊 Построить рейтинг",
            command=lambda: self._build_rating(class_cb.get(), rating_canvas),
            **self.action_button_style,
        ).pack(side=tk.LEFT, padx=15)

        canvas = tk.Canvas(parent, bg="white", highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        rating_canvas = tk.Frame(canvas, bg="white")

        rating_canvas.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=rating_canvas, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)

        classes = self._get_available_classes()
        class_cb["values"] = classes
        if classes:
            class_cb.set(classes[0])

    def _build_rating(self, kl, parent):
        """Построить рейтинг проблемных навыков."""
        for w in parent.winfo_children():
            w.destroy()

        if not kl:
            return

        self.rating_period_info.config(
            text=f"Период: {self.date_from_var.get()} → {self.date_to_var.get()}"
        )

        all_students = self._get_all_students_tests()
        current_students = self._get_current_students()
        date_from = self.date_from_var.get()
        date_to = self.date_to_var.get()

        class_students = {}
        for (c, l, f), tests in all_students.items():
            if c != kl:
                continue
            if (c, l, f) not in current_students:
                continue
            has_in_period = any(date_from <= t["date"] <= date_to for t in tests)
            if has_in_period:
                class_students[(c, l, f)] = tests

        if not class_students:
            tk.Label(
                parent,
                text="Нет данных за выбранный период",
                bg="white",
                font=(Theme.FONT_FAMILY_UI, 14),
            ).pack(pady=50)
            return

        skill_values = {}
        skill_names = {}

        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("SELECT skill_id, skill_name FROM skills")
        for sid, sname in c.fetchall():
            skill_names[str(sid)] = sname
        conn.close()

        for tests in class_students.values():
            sk = self._calculate_student_skills(tests)
            for sid, val in sk.items():
                if sid not in skill_values:
                    skill_values[sid] = []
                skill_values[sid].append(val)

        skill_avgs = [
            (sid, sum(vals) / len(vals)) for sid, vals in skill_values.items()
        ]
        skill_avgs.sort(key=lambda x: x[1])

        tk.Label(
            parent,
            text=f"Рейтинг навыков по классу {kl} (от проблемных к освоенным)",
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
            bg="white",
        ).pack(pady=15)

        for rank, (sid, avg) in enumerate(skill_avgs, 1):
            pct = avg * 100
            if pct < 30:
                color = Theme.DANGER
            elif pct < 60:
                color = "#f59e0b"
            else:
                color = Theme.SUCCESS

            row = tk.Frame(parent, bg="white")
            row.pack(fill=tk.X, padx=30, pady=5)
            tk.Label(
                row,
                text=f"{rank}.",
                width=4,
                anchor=tk.W,
                font=(Theme.FONT_FAMILY_UI, 13, "bold"),
                bg="white",
            ).pack(side=tk.LEFT)
            tk.Label(
                row,
                text=f"{skill_names.get(sid, 'Неизвестно')}",
                width=60,
                anchor=tk.W,
                font=(Theme.FONT_FAMILY_UI, 13),
                bg="white",
            ).pack(side=tk.LEFT)

            bar_bg = tk.Frame(row, bg=Theme.BG_ACTIVE, width=400, height=28)
            bar_bg.pack(side=tk.LEFT, padx=15)
            bar = tk.Frame(bar_bg, bg=color, width=int(pct * 4), height=28)
            bar.pack(side=tk.LEFT)
            tk.Label(
                bar_bg, text=f"{pct:.0f}%", font=(Theme.FONT_FAMILY_UI, 12, "bold"), bg=Theme.BG_ACTIVE
            ).pack(side=tk.RIGHT, padx=10)

    def _create_progress_tab(self, parent):
        """Создать вкладку прогресса освоения."""
        ctrl_frame = tk.Frame(parent, bg="white")
        ctrl_frame.pack(fill=tk.X, padx=20, pady=15)

        tk.Label(
            ctrl_frame, text="Класс:", bg="white", font=(Theme.FONT_FAMILY_UI, 14, "bold")
        ).pack(side=tk.LEFT, padx=10)
        class_cb = ttk.Combobox(
            ctrl_frame, state="readonly", width=14, font=(Theme.FONT_FAMILY_UI, 13)
        )
        class_cb.pack(side=tk.LEFT, padx=10)

        self.progress_period_info = tk.Label(
            ctrl_frame, text="", bg="white", fg="#666", font=(Theme.FONT_FAMILY_UI, 12)
        )
        self.progress_period_info.pack(side=tk.RIGHT, padx=20)

        tk.Button(
            ctrl_frame,
            text="📈 Построить",
            command=lambda: self._build_progress(class_cb.get(), progress_canvas),
            **self.action_button_style,
        ).pack(side=tk.LEFT, padx=15)

        canvas = tk.Canvas(parent, bg="white", highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        progress_canvas = tk.Frame(canvas, bg="white")

        progress_canvas.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=progress_canvas, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)

        classes = self._get_available_classes()
        class_cb["values"] = classes
        if classes:
            class_cb.set(classes[0])

    def _build_progress(self, kl, parent):
        """Построить прогресс освоения навыков."""
        for w in parent.winfo_children():
            w.destroy()

        if not kl:
            return

        self.progress_period_info.config(
            text=f"Период: {self.date_from_var.get()} → {self.date_to_var.get()}"
        )

        all_students = self._get_all_students_tests()
        current_students = self._get_current_students()
        date_from = self.date_from_var.get()
        date_to = self.date_to_var.get()

        class_students = {}
        for (c, l, f), tests in all_students.items():
            if c != kl:
                continue
            if (c, l, f) not in current_students:
                continue
            has_in_period = any(date_from <= t["date"] <= date_to for t in tests)
            if has_in_period:
                class_students[(c, l, f)] = tests

        total_students = len(class_students)

        if total_students == 0:
            tk.Label(
                parent,
                text="Нет данных за выбранный период",
                bg="white",
                font=(Theme.FONT_FAMILY_UI, 14),
            ).pack(pady=50)
            return

        skill_counts = {}
        skill_names = {}

        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("SELECT skill_id, skill_name FROM skills")
        for sid, sname in c.fetchall():
            skill_names[str(sid)] = sname
        conn.close()

        for tests in class_students.values():
            sk = self._calculate_student_skills(tests)
            for sid, val in sk.items():
                if val > 0.6:
                    skill_counts[sid] = skill_counts.get(sid, 0) + 1

        sorted_skills = sorted(skill_counts.items(), key=lambda x: x[1], reverse=True)

        tk.Label(
            parent,
            text=f"Прогресс освоения (класс {kl}, учеников: {total_students})",
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
            bg="white",
        ).pack(pady=15)

        fig = Figure(figsize=(12, 8), dpi=90)
        fig.patch.set_facecolor("white")
        ax = fig.add_subplot(111)
        ax.set_facecolor("white")

        if sorted_skills:
            sids, counts = zip(*sorted_skills[:20])
            labels = [skill_names.get(sid, str(sid))[:30] for sid in sids]
            pcts = [c / total_students * 100 for c in counts]

            colors = [
                Theme.SUCCESS if p > 70 else "#f59e0b" if p > 40 else Theme.DANGER
                for p in pcts
            ]
            ax.barh(range(len(labels)), pcts, color=colors, height=0.7)

            ax.set_yticks(range(len(labels)))
            ax.set_yticklabels(labels, fontsize=15)
            ax.set_xlabel("% учеников, освоивших навык", fontsize=13)
            ax.set_xlim(0, 100)
            ax.grid(axis="x", alpha=0.3)
            ax.invert_yaxis()

        fig.tight_layout()
        fig_canvas = FigureCanvasTkAgg(fig, master=parent)
        fig_canvas.draw()
        fig_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    def _create_compare_tab(self, parent):
        """Создать вкладку сравнения учеников."""
        ctrl_frame = tk.Frame(parent, bg="white")
        ctrl_frame.pack(fill=tk.X, padx=20, pady=15)

        tk.Label(
            ctrl_frame, text="Класс:", bg="white", font=(Theme.FONT_FAMILY_UI, 14, "bold")
        ).pack(side=tk.LEFT, padx=10)
        class_cb = ttk.Combobox(
            ctrl_frame, state="readonly", width=14, font=(Theme.FONT_FAMILY_UI, 13)
        )
        class_cb.pack(side=tk.LEFT, padx=10)

        tk.Label(ctrl_frame, text="Ученик 1:", bg="white", font=(Theme.FONT_FAMILY_UI, 12)).pack(
            side=tk.LEFT, padx=8
        )
        student1_cb = ttk.Combobox(
            ctrl_frame, state="readonly", width=28, font=(Theme.FONT_FAMILY_UI, 12)
        )
        student1_cb.pack(side=tk.LEFT, padx=8)

        tk.Label(ctrl_frame, text="Ученик 2:", bg="white", font=(Theme.FONT_FAMILY_UI, 12)).pack(
            side=tk.LEFT, padx=8
        )
        student2_cb = ttk.Combobox(
            ctrl_frame, state="readonly", width=28, font=(Theme.FONT_FAMILY_UI, 12)
        )
        student2_cb.pack(side=tk.LEFT, padx=8)

        self.compare_period_info = tk.Label(
            ctrl_frame, text="", bg="white", fg="#666", font=(Theme.FONT_FAMILY_UI, 12)
        )
        self.compare_period_info.pack(side=tk.RIGHT, padx=8)

        tk.Button(
            ctrl_frame,
            text="⚖️ Сравнить",
            command=lambda: self._compare_students(
                class_cb.get(), student1_cb.get(), student2_cb.get(), compare_canvas
            ),
            **self.action_button_style,
        ).pack(side=tk.LEFT, padx=15)

        canvas = tk.Canvas(parent, bg="white", highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        compare_canvas = tk.Frame(canvas, bg="white")

        compare_canvas.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=compare_canvas, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)

        def update_students(*_):
            """Обновляет students."""
            kl = class_cb.get()
            all_students = self._get_all_students_tests()
            current_students = self._get_current_students()
            date_from = self.date_from_var.get()
            date_to = self.date_to_var.get()
            students = []
            for (c, l, f), tests in all_students.items():
                if c != kl:
                    continue
                if (c, l, f) not in current_students:
                    continue
                if any(date_from <= t["date"] <= date_to for t in tests):
                    students.append(f"{l} {f}")
            student1_cb["values"] = sorted(students)
            student2_cb["values"] = sorted(students)
            if students:
                student1_cb.set(sorted(students)[0])
                if len(students) > 1:
                    student2_cb.set(sorted(students)[1])

        class_cb.bind("<<ComboboxSelected>>", update_students)
        classes = self._get_available_classes()
        class_cb["values"] = classes
        if classes:
            class_cb.set(classes[0])
            update_students()

    def _compare_students(self, kl, s1, s2, parent):
        """Сравнить навыки двух учеников."""
        for w in parent.winfo_children():
            w.destroy()

        if not s1 or not s2:
            tk.Label(parent, text="Выберите учеников", bg="white").pack(pady=20)
            return

        self.compare_period_info.config(
            text=f"Период: {self.date_from_var.get()} → {self.date_to_var.get()}"
        )

        all_students = self._get_all_students_tests()
        current_students = self._get_current_students()
        date_from = self.date_from_var.get()
        date_to = self.date_to_var.get()

        sk1 = sk2 = {}
        for (c, l, f), tests in all_students.items():
            if c != kl:
                continue
            if (c, l, f) not in current_students:
                continue
            fio = f"{l} {f}"
            if fio == s1:
                tests_in_period = [
                    t for t in tests if date_from <= t["date"] <= date_to
                ]
                sk1 = self._calculate_student_skills(tests_in_period)
            elif fio == s2:
                tests_in_period = [
                    t for t in tests if date_from <= t["date"] <= date_to
                ]
                sk2 = self._calculate_student_skills(tests_in_period)

        all_sids = sorted(
            set(list(sk1.keys()) + list(sk2.keys())), key=lambda x: int(x)
        )

        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("SELECT skill_id, skill_name FROM skills")
        skill_names = {str(s): n for s, n in c.fetchall()}
        conn.close()

        tk.Label(
            parent,
            text=f"Сравнение: {s1} vs {s2}",
            font=(Theme.FONT_FAMILY_UI, 17, "bold"),
            bg="white",
        ).pack(pady=15)

        fig = Figure(figsize=(12, 8), dpi=90)
        fig.patch.set_facecolor("white")
        ax = fig.add_subplot(111)
        ax.set_facecolor("white")

        labels = [skill_names.get(sid, str(sid))[:30] for sid in all_sids[:15]]
        v1 = [sk1.get(sid, 0) for sid in all_sids[:15]]
        v2 = [sk2.get(sid, 0) for sid in all_sids[:15]]

        x = np.arange(len(labels))
        width = 0.35
        ax.barh(x - width / 2, v1, width, label=s1[:25], color=Theme.PRIMARY)
        ax.barh(x + width / 2, v2, width, label=s2[:25], color=Theme.DANGER)
        ax.set_yticks(x)
        ax.set_yticklabels(labels, fontsize=15)
        ax.set_xlabel("Значение навыка", fontsize=13)
        ax.set_xlim(0, 1)
        ax.legend(fontsize=12)
        ax.grid(axis="x", alpha=0.3)
        ax.invert_yaxis()

        fig.tight_layout()
        fig_canvas = FigureCanvasTkAgg(fig, master=parent)
        fig_canvas.draw()
        fig_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    def _save_to_pdf(self):
        """Сохранить текущую вкладку в PDF."""
        from tkinter import filedialog

        tab_idx = self.tab_view.index("current")
        tab_names = [
            "Тепловая_карта",
            "Рейтинг_проблемных",
            "Прогресс_освоения",
            "Сравнение_учеников",
        ]
        tab_name = tab_names[tab_idx] if tab_idx < len(tab_names) else "Отчет"

        filename = filedialog.asksaveasfilename(
            title="Сохранить PDF",
            defaultextension=".pdf",
            filetypes=[("PDF файлы", "*.pdf")],
            initialfilename=f"Аналитика_{tab_name}_{datetime.now().strftime('%Y%m%d')}.pdf",
        )
        if not filename:
            return

        try:
            self.window.update_idletasks()
            x = self.window.winfo_rootx()
            y = self.window.winfo_rooty() + 70
            w = self.window.winfo_width()
            h = self.window.winfo_height() - 80

            img_path = filename.replace(".pdf", "_temp.png")
            screenshot = ImageGrab.grab(bbox=(x, y, x + w, y + h))
            screenshot.save(img_path)


            c = pdf_canvas.Canvas(filename, pagesize=A4)
            pw, ph = A4

            c.setFont("Helvetica", 16)
            c.drawString(30, ph - 40, f"Аналитика - {tab_name}")
            c.setFont("Helvetica", 11)
            c.drawString(
                30,
                ph - 65,
                f"Период: {self.date_from_var.get()} — {self.date_to_var.get()}",
            )
            c.drawString(
                30, ph - 85, f"Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
            )

            c.setStrokeColor("#4a90e2")
            c.setLineWidth(2)
            c.line(30, ph - 95, pw - 30, ph - 95)

            c.drawImage(
                img_path,
                30,
                30,
                width=pw - 60,
                height=ph - 160,
                preserveAspectRatio=True,
                anchor="c",
            )
            c.save()
            if os.path.exists(img_path):
                os.remove(img_path)

            messagebox.showinfo("Готово", f"PDF сохранён:\n{filename}")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить PDF:\n{e}")

    def _print_report(self):
        """Распечатать отчёт."""
        temp_pdf = os.path.abspath("temp_print.pdf")
        try:
            self.window.update_idletasks()
            x = self.window.winfo_rootx()
            y = self.window.winfo_rooty() + 70
            w = self.window.winfo_width()
            h = self.window.winfo_height() - 80

            img_path = temp_pdf.replace(".pdf", "_temp.png")
            screenshot = ImageGrab.grab(bbox=(x, y, x + w, y + h))
            screenshot.save(img_path)

            c = pdf_canvas.Canvas(temp_pdf, pagesize=A4)
            pw, ph = A4

            tab_idx = self.tab_view.index("current")
            tab_names = [
                "Тепловая карта",
                "Рейтинг проблемных",
                "Прогресс освоения",
                "Сравнение учеников",
            ]
            tab_name = tab_names[tab_idx] if tab_idx < len(tab_names) else "Отчет"

            c.setFont("Helvetica", 16)
            c.drawString(30, ph - 40, f"Аналитика - {tab_name}")
            c.setFont("Helvetica", 11)
            c.drawString(
                30,
                ph - 65,
                f"Период: {self.date_from_var.get()} — {self.date_to_var.get()}",
            )
            c.setStrokeColor("#4a90e2")
            c.setLineWidth(2)
            c.line(30, ph - 75, pw - 30, ph - 75)
            c.drawImage(
                img_path,
                30,
                30,
                width=pw - 60,
                height=ph - 160,
                preserveAspectRatio=True,
                anchor="c",
            )
            c.save()
            if os.path.exists(img_path):
                os.remove(img_path)

            if sys.platform == "win32":
                os.startfile(temp_pdf, "print")
                messagebox.showinfo(
                    "Печать", "Документ отправлен на печать.\nВыберите принтер."
                )
            else:
                messagebox.showinfo(
                    "Печать",
                    f"PDF сохранён:\n{temp_pdf}\nОткройте его вручную для печати.",
                )
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось подготовить к печати:\n{e}")
        finally:
            if sys.platform == "win32" and os.path.exists(temp_pdf):
                try:
                    os.remove(temp_pdf)
                except Exception:
                    pass
