"""Auto-split from start.py (classes: SkillDynamicsWindow)."""

from app._deps import *  # noqa: F401,F403
from app.core.data_manager import read_students_from_db
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core import test_history_repo
from app.skills.reports import SkillReports


class SkillDynamicsWindow:
    """Окно отображения динамики навыков ученика между двумя датами."""

    BG = "#EEF2FF"
    SURFACE = "#FFFFFF"
    BORDER = "#E2E8F0"
    TEXT = "#0F172A"
    MUTED = "#64748B"
    PRIMARY = "#2563EB"
    PRIMARY_HOVER = "#1D4ED8"
    SOFT = "#EFF6FF"

    def __init__(self, parent=None, parent_frame=None):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.filepath = _state.filepath
        self.db_path = _state.filepath + "/database.db"
        self._embedded = parent_frame is not None

        if self._embedded:
            self.window = parent_frame
        else:
            self.window = tk.Toplevel(parent) if parent else tk.Toplevel(_state.nachalo)
            self.window.title("Динамика навыков ученика")
            self.window.geometry("1400x900")
            Utils.maximize_window(self.window)

        try:
            self.window.configure(bg=self.BG)
        except Exception:
            pass

        self.all_classes = {}
        self.date_from_var = tk.StringVar()
        self.date_to_var = tk.StringVar()


        today = datetime.now()
        try:
            period_start = datetime.strptime(
                _state.GRAPH_START_DATE, "%Y-%m-%d"
            ).date()
            period_end = datetime.strptime(
                _state.GRAPH_END_DATE, "%Y-%m-%d"
            ).date()
        except (TypeError, ValueError):
            period_start = (today - timedelta(days=30)).date()
            period_end = today.date()
        self.date_to_var.set(period_end.strftime("%Y-%m-%d"))
        self.date_from_var.set(period_start.strftime("%Y-%m-%d"))

        self._create_filter_bar(period_start, period_end)
        self._create_content_area()
        self._load_classes()

    def _create_filter_bar(self, period_start, period_end):
        """Создание панели выбора ученика и дат в стиле админ-панели."""
        outer = tk.Frame(self.window, bg=self.BG)
        outer.pack(fill=tk.X, padx=16, pady=(14, 8))

        header = tk.Frame(
            outer, bg=self.SURFACE,
            highlightthickness=1, highlightbackground=self.BORDER,
        )
        header.pack(fill=tk.X)

        icon_box = tk.Frame(header, bg=self.SOFT, width=48, height=48)
        icon_box.pack(side="left", padx=(16, 12), pady=12)
        icon_box.pack_propagate(False)
        tk.Label(
            icon_box, text="📈", bg=self.SOFT, fg=self.PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 20),
        ).pack(expand=True)

        title_col = tk.Frame(header, bg=self.SURFACE)
        title_col.pack(side="left", pady=12)
        tk.Label(
            title_col, text="Динамика навыков", bg=self.SURFACE, fg=self.TEXT,
            font=(Theme.FONT_FAMILY_UI, 18, "bold"), anchor="w",
        ).pack(anchor="w")
        tk.Label(
            title_col,
            text="Изменение освоения микронавыков ученика за выбранный период",
            bg=self.SURFACE, fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 11), anchor="w",
        ).pack(anchor="w")

        filter_card = tk.Frame(
            outer, bg=self.SURFACE,
            highlightthickness=1, highlightbackground=self.BORDER,
        )
        filter_card.pack(fill=tk.X, pady=(8, 0))

        inner = tk.Frame(filter_card, bg=self.SURFACE)
        inner.pack(fill=tk.X, padx=16, pady=12)

        label_font = (Theme.FONT_FAMILY_UI, 11, "bold")
        combo_font = (Theme.FONT_FAMILY_UI, 11)

        ttk.Label(inner, text="Класс:", font=label_font).grid(
            row=0, column=0, sticky=tk.W, padx=(0, 6), pady=5
        )
        self.class_cb = ttk.Combobox(
            inner, state="readonly", width=12, font=combo_font,
        )
        self.class_cb.grid(row=0, column=1, padx=(0, 18), pady=5, ipady=2)

        ttk.Label(inner, text="Фамилия:", font=label_font).grid(
            row=0, column=2, sticky=tk.W, padx=(0, 6), pady=5
        )
        self.surname_cb = ttk.Combobox(
            inner, state="readonly", width=18, font=combo_font,
        )
        self.surname_cb.grid(row=0, column=3, padx=(0, 18), pady=5, ipady=2)

        ttk.Label(inner, text="Имя:", font=label_font).grid(
            row=0, column=4, sticky=tk.W, padx=(0, 6), pady=5
        )
        self.name_cb = ttk.Combobox(
            inner, state="readonly", width=15, font=combo_font,
        )
        self.name_cb.grid(row=0, column=5, padx=(0, 18), pady=5, ipady=2)

        ttk.Label(inner, text="Отчество:", font=label_font).grid(
            row=0, column=6, sticky=tk.W, padx=(0, 6), pady=5
        )
        self.patr_cb = ttk.Combobox(
            inner, state="readonly", width=18, font=combo_font,
        )
        self.patr_cb.grid(row=0, column=7, padx=(0, 0), pady=5, ipady=2)

        ttk.Label(inner, text="Дата с:", font=label_font).grid(
            row=1, column=0, sticky=tk.W, padx=(0, 6), pady=5
        )
        self.date_from_entry = DateEntry(
            inner,
            textvariable=self.date_from_var,
            width=13,
            date_pattern="yyyy-mm-dd",
            background=self.PRIMARY,
            foreground="white",
            borderwidth=0,
            font=combo_font,
        )
        self.date_from_entry.grid(row=1, column=1, padx=(0, 18), pady=5, ipady=2)

        ttk.Label(inner, text="Дата по:", font=label_font).grid(
            row=1, column=2, sticky=tk.W, padx=(0, 6), pady=5
        )
        self.date_to_entry = DateEntry(
            inner,
            textvariable=self.date_to_var,
            width=13,
            date_pattern="yyyy-mm-dd",
            background=self.PRIMARY,
            foreground="white",
            borderwidth=0,
            font=combo_font,
        )
        self.date_to_entry.grid(row=1, column=3, padx=(0, 18), pady=5, ipady=2)

        # DateEntry при создании выставляет сегодняшнюю дату — возвращаем
        # период из настроек администратора.
        try:
            self.date_from_entry.set_date(period_start)
            self.date_to_entry.set_date(period_end)
        except Exception:
            pass

        btn_frame = tk.Frame(inner, bg=self.SURFACE)
        btn_frame.grid(row=1, column=4, columnspan=4, sticky=tk.W, padx=4, pady=5)

        tk.Button(
            btn_frame,
            text="Показать динамику",
            command=self._load_history_data,
            bg=self.PRIMARY, fg="white",
            activebackground=self.PRIMARY_HOVER, activeforeground="white",
            relief="flat", bd=0, cursor="hand2",
            padx=18, pady=8,
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 8))

        if not self._embedded:
            tk.Button(
                btn_frame,
                text="Закрыть",
                command=self.window.destroy,
                bg="#F1F5F9", fg=self.TEXT,
                activebackground="#E2E8F0", activeforeground=self.TEXT,
                relief="solid", bd=1, cursor="hand2",
                padx=16, pady=7,
                font=(Theme.FONT_FAMILY_UI, 11),
            ).pack(side=tk.LEFT)

        tk.Label(
            inner,
            text="По умолчанию подставлен период из настроек. Данные берутся из активной базы.",
            bg=self.SURFACE, fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10), anchor="w",
        ).grid(row=2, column=0, columnspan=8, sticky=tk.W, pady=(4, 0))

        self.class_cb.bind("<<ComboboxSelected>>", self._update_surnames)
        self.surname_cb.bind("<<ComboboxSelected>>", self._on_surname_selected)
        self.name_cb.bind("<<ComboboxSelected>>", self._update_patrs)

    def _create_content_area(self):
        """Создание области для отображения динамики навыков."""
        self.content_frame = tk.Frame(self.window, bg=self.BG)
        self.content_frame.pack(fill=tk.BOTH, expand=True, padx=16, pady=(8, 16))
        self._show_empty_state()

    def _show_empty_state(self):
        """Показать заглушку до выбора ученика."""
        for widget in self.content_frame.winfo_children():
            widget.destroy()
        card = tk.Frame(
            self.content_frame, bg=self.SURFACE,
            highlightthickness=1, highlightbackground=self.BORDER,
        )
        card.pack(fill=tk.BOTH, expand=True)
        tk.Label(
            card,
            text="📊",
            bg=self.SURFACE, fg=self.PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 36),
        ).pack(pady=(70, 10))
        tk.Label(
            card,
            text="Выберите ученика и период",
            bg=self.SURFACE, fg=self.TEXT,
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
        ).pack()
        tk.Label(
            card,
            text="Затем нажмите «Показать динамику»",
            bg=self.SURFACE, fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 11),
        ).pack(pady=(4, 70))

    def _read_classes(self):
        """Чтение учеников из таблицы students в database.db."""
        classes = {}
        try:
            for s in read_students_from_db(self.db_path):
                kl = s["klass"]
                if not kl:
                    continue
                classes.setdefault(kl, {}).setdefault(s["lname"], []).append(
                    (s["fname"], s["och"], int(s["id"]))
                )
        except Exception as e:
            print(f"Ошибка чтения учеников из database.db: {e}")
        return classes

    def _load_classes(self):
        """Загрузка классов и установка значений."""
        self.all_classes = self._read_classes()
        self.class_cb["values"] = sorted(self.all_classes.keys())
        if self.all_classes:
            self.class_cb.set(sorted(self.all_classes.keys())[0])
            self._update_surnames()

    def _update_surnames(self, e=None):
        """Обновление списка фамилий."""
        kl = self.class_cb.get()
        surnames = sorted(self.all_classes.get(kl, {}).keys())
        self.surname_cb["values"] = surnames
        self.surname_cb.set("")
        self.name_cb.set("")
        self.patr_cb.set("")
        self.name_cb["values"] = []
        self.patr_cb["values"] = []

    def _on_surname_selected(self, e=None):
        """При выборе фамилии — автоподстановка имени/отчества."""
        kl = self.class_cb.get()
        ln = self.surname_cb.get()
        entries = self.all_classes.get(kl, {}).get(ln, [])

        if len(entries) == 1:

            fn, oc, _ = entries[0]
            self.name_cb["values"] = [fn]
            self.name_cb.set(fn)
            self.patr_cb["values"] = [oc]
            self.patr_cb.set(oc)
        else:

            names = sorted(set(entry[0] for entry in entries))
            self.name_cb["values"] = names
            self.name_cb.set("")
            self.patr_cb.set("")
            self.patr_cb["values"] = []

    def _update_patrs(self, e=None):
        """Обновление отчеств при выборе имени."""
        kl = self.class_cb.get()
        ln = self.surname_cb.get()
        fn = self.name_cb.get()
        entries = self.all_classes.get(kl, {}).get(ln, [])
        patrs = sorted(set(entry[1] for entry in entries if entry[0] == fn))
        self.patr_cb["values"] = patrs
        if len(patrs) == 1:
            self.patr_cb.set(patrs[0])
        else:
            self.patr_cb.set("")

    def _get_selected_student_data(self):
        """Получить данные выбранного ученика из test_history."""
        kl = self.class_cb.get()
        ln = self.surname_cb.get()
        fn = self.name_cb.get()
        oc = self.patr_cb.get()

        if not all([kl, ln, fn]):
            return None, None, None


        db_path = os.path.join(self.filepath, "database.db")
        if not os.path.exists(db_path):
            return None, None, None

        try:
            student_tests = []

            for line in test_history_repo.iter_legacy_lines(db_path):
                parts = line.strip().split("|")
                if len(parts) < 50:
                    continue


                if parts[0].startswith("#"):
                    continue


                record_class = parts[3].strip()
                record_lname = parts[4].strip()
                record_fname = parts[5].strip()

                if record_class != kl or record_lname != ln or record_fname != fn:
                    continue


                test_date = parts[2].strip()


                task_results = {}
                for i in range(10):
                    val = parts[27 + i].strip()
                    task_results[i + 1] = int(val) if val in ["0", "1"] else 0


                theory_used_tasks = set()
                if len(parts) > 51:
                    theory_field = parts[51].strip()
                    if theory_field:

                        for sep in [",", ";", " "]:
                            if sep in theory_field:
                                try:
                                    theory_used_tasks = set(
                                        int(x.strip())
                                        for x in theory_field.split(sep)
                                        if x.strip().isdigit()
                                    )
                                    break
                                except Exception:
                                    pass

                        if not theory_used_tasks and theory_field.isdigit():
                            theory_used_tasks.add(int(theory_field))


                if not student_tests:
                    print(f"DEBUG: ПЕРВЫЙ ТЕСТ - date: {test_date}")
                    print(f"DEBUG: ПЕРВЫЙ ТЕСТ - parts[27:37]: {parts[27:37]}")
                    print(
                        f"DEBUG: ПЕРВЫЙ ТЕСТ - parts[51] (теория): {parts[51] if len(parts) > 51 else 'НЕТ'}"
                    )
                    print(f"DEBUG: ПЕРВЫЙ ТЕСТ - task_results: {task_results}")
                    print(
                        f"DEBUG: ПЕРВЫЙ ТЕСТ - theory_used_tasks: {theory_used_tasks}"
                    )
                    print(f"DEBUG: ПЕРВЫЙ ТЕСТ - variant: {parts[0].strip()}")

                total_score = parts[48].strip() if len(parts) > 48 else "0"
                grade = parts[49].strip() if len(parts) > 49 else ""
                variant = parts[0].strip()

                student_tests.append(
                    {
                        "date": test_date,
                        "tasks": task_results,
                        "theory_used": theory_used_tasks,
                        "score": total_score,
                        "grade": grade,
                        "variant": variant,
                    }
                )


            student_tests.sort(key=lambda x: x["date"])


            print(f"DEBUG: Найдено тестов у ученика: {len(student_tests)}")
            if student_tests:
                print(f"DEBUG: Первый тест: {student_tests[0]['date']}")
                print(f"DEBUG: Последний тест: {student_tests[-1]['date']}")
                print(f"DEBUG: Пример tasks: {student_tests[-1]['tasks']}")

            return student_tests, ln, fn

        except Exception as e:
            print(f"Ошибка чтения test_history: {e}")
            return None, None, None

    def _calculate_cumulative_skills(self, all_tests, up_to_date=None):
        """
        Вычислить кумулятивные навыки ученика по всем тестам до определённой даты.

        Логика:
        - Начинаем с 0
        - Проходим все тесты по порядку
        - Для каждого теста применяем +0.2/-0.15/-0.2 к текущим навыкам
        - up_to_date: если указано, считаем только тесты до этой даты
        """
        import sys

        if not os.path.exists(self.db_path):
            print(f"DEBUG: База данных НЕ найдена: {self.db_path}", flush=True)
            sys.stdout.flush()
            return {}

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()


            c.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='task_skills'"
            )
            if not c.fetchone():
                print("DEBUG: Таблица task_skills НЕ существует в БД!", flush=True)
                sys.stdout.flush()
                conn.close()
                return {}

            c.execute("SELECT COUNT(*) FROM task_skills")
            count = c.fetchone()[0]
            print(f"DEBUG: task_skills количество записей: {count}", flush=True)

            if count == 0:
                print("DEBUG: Таблица task_skills ПУСТАЯ!", flush=True)
                sys.stdout.flush()
                conn.close()
                return {}


            c.execute("""
                SELECT ts.task_id, ts.skill_id, s.skill_name, s.task_type
                FROM task_skills ts
                JOIN skills s ON ts.skill_id = s.skill_id
                ORDER BY s.task_type, s.skill_id
            """)

            task_skills_map = c.fetchall()


            task_to_skills = {}
            for task_id, skill_id, skill_name, task_type in task_skills_map:
                try:
                    task_num = int(task_id.split("/")[0])
                except Exception:
                    continue

                if task_num not in task_to_skills:
                    task_to_skills[task_num] = []
                task_to_skills[task_num].append((skill_id, skill_name, task_type))

            print(
                f"DEBUG: task_to_skills содержит {len(task_to_skills)} заданий с навыками",
                flush=True,
            )
            sys.stdout.flush()


            if up_to_date:
                tests_to_process = [t for t in all_tests if t["date"] <= up_to_date]
                print(
                    f"DEBUG: Обрабатываем {len(tests_to_process)} тестов до {up_to_date}",
                    flush=True,
                )
            else:
                tests_to_process = all_tests
                print(
                    f"DEBUG: Обрабатываем все {len(tests_to_process)} тестов",
                    flush=True,
                )


            student_skills = {}

            for test in tests_to_process:
                task_results = test["tasks"]
                theory_used = test.get("theory_used", set())

                for task_num, is_solved in task_results.items():
                    if task_num not in task_to_skills:
                        continue

                    used_theory = task_num in theory_used

                    for skill_id, skill_name, task_type in task_to_skills[task_num]:
                        skill_key = str(skill_id)

                        if skill_key not in student_skills:
                            student_skills[skill_key] = 0.0

                        if is_solved == 1:
                            if used_theory:
                                delta = +0.15
                            else:
                                delta = +0.2
                        else:
                            delta = 0.0

                        student_skills[skill_key] += delta

                        student_skills[skill_key] = max(
                            0.0, min(1.0, student_skills[skill_key])
                        )

            print(
                f"DEBUG: Кумулятивные навыки: {len(student_skills)} навыков", flush=True
            )
            if student_skills:

                nonzero = {k: v for k, v in student_skills.items() if v > 0}
                print(
                    f"DEBUG: Ненулевые навыки (first 5): {dict(list(nonzero.items())[:5])}",
                    flush=True,
                )

            conn.close()
            return student_skills

        except Exception as e:
            print(f"Ошибка вычисления кумулятивных навыков: {e}", flush=True)
            import traceback

            traceback.print_exc()
            sys.stdout.flush()
            return {}

    def _load_history_data(self):
        """Загрузка и отображение динамики навыков из test_history."""
        student_tests, lname, fname = self._get_selected_student_data()

        if student_tests is None or not student_tests:
            self._show_empty_state()
            messagebox.showinfo(
                "Информация",
                "У ученика нет пройденных тестов в истории\n\n"
                "Возможно, ученик еще не проходил тестирование.",
            )
            return

        date_from = self.date_from_var.get()
        date_to = self.date_to_var.get()

        if not date_from or not date_to:
            messagebox.showwarning("Внимание", "Выберите обе даты")
            return

        try:
            datetime.strptime(date_from, "%Y-%m-%d")
            datetime.strptime(date_to, "%Y-%m-%d")
        except ValueError:
            messagebox.showerror("Ошибка", "Неверный формат даты")
            return

        if date_from > date_to:
            messagebox.showwarning(
                "Внимание", "Начальная дата должна быть меньше конечной"
            )
            return


        tests_in_period = []
        for test in student_tests:
            test_date = test["date"]
            if date_from <= test_date <= date_to:
                tests_in_period.append(test)

        if not tests_in_period:
            self._show_empty_state()
            messagebox.showinfo(
                "Информация",
                f"Нет пройденных тестов в период с {date_from} по {date_to}.\n"
                f"Всего тестов у ученика: {len(student_tests)}\n"
                f"Попробуйте расширить период.",
            )
            return

        print(f"DEBUG: Найдено тестов в период: {len(tests_in_period)}")
        print(f"DEBUG: Первый тест: {tests_in_period[0]['date']}")
        print(f"DEBUG: Последний тест: {tests_in_period[-1]['date']}")


        print(
            f"DEBUG: Вычисляем кумулятивные навыки НАЧАЛО (все тесты до {date_from})..."
        )
        skills_start = self._calculate_cumulative_skills(
            student_tests, up_to_date=date_from
        )

        print(f"DEBUG: Вычисляем кумулятивные навыки КОНЕЦ (все тесты до {date_to})...")
        skills_end = self._calculate_cumulative_skills(
            student_tests, up_to_date=date_to
        )

        print(f"DEBUG: skills_start keys (first 5): {list(skills_start.keys())[:5]}")
        print(
            f"DEBUG: skills_start values (first 5): {list(skills_start.values())[:5]}"
        )
        print(f"DEBUG: skills_end keys (first 5): {list(skills_end.keys())[:5]}")
        print(f"DEBUG: skills_end values (first 5): {list(skills_end.values())[:5]}")


        student_name = (
            f"{self.surname_cb.get()} {self.name_cb.get()} {self.patr_cb.get()}"
        )
        class_name = self.class_cb.get()


        skills_list = []
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute(
                "SELECT skill_id, skill_name, task_type FROM skills ORDER BY task_type, skill_id"
            )
            skills_list = c.fetchall()
            conn.close()
        except Exception as e:
            print(f"Ошибка чтения списка навыков: {e}")
            messagebox.showerror("Ошибка", f"Не удалось загрузить список навыков: {e}")
            return

        if not skills_list:
            messagebox.showinfo(
                "Информация", "В базе данных нет навыков. Проверьте базу database.db"
            )
            return


        # Загружаем связи «задание → навык» один раз, а не на каждом тесте:
        # это заметно ускоряет построение динамики.
        task_skills = []
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute("""
                SELECT ts.task_id, ts.skill_id, s.skill_name, s.task_type
                FROM task_skills ts JOIN skills s ON ts.skill_id = s.skill_id
            """)
            task_skills = c.fetchall()
            conn.close()
        except Exception as e:
            print(f"Ошибка чтения связей навыков: {e}")

        skill_meta = {}
        for _task_id, skill_id, skill_name, task_type in task_skills:
            skill_meta[str(skill_id)] = (skill_name, task_type)

        skills_timeline = {}
        running_skills = {}
        for test in student_tests:
            test_date = test["date"]
            task_results = test["tasks"]
            theory_used = test.get("theory_used", set())

            for task_id, skill_id, skill_name, task_type in task_skills:
                try:
                    task_num = int(str(task_id).split("/")[0])
                except Exception:
                    continue

                if task_num not in task_results:
                    continue

                skill_key = str(skill_id)
                running_skills.setdefault(skill_key, 0.0)

                is_solved = task_results[task_num]
                if is_solved == 1:
                    delta = 0.15 if task_num in theory_used else 0.2
                else:
                    delta = 0.0

                running_skills[skill_key] = max(
                    0.0, min(1.0, running_skills[skill_key] + delta)
                )

            for sid, val in running_skills.items():
                if sid not in skills_timeline:
                    name, ttype = skill_meta.get(sid, ("Неизвестно", 0))
                    skills_timeline[sid] = {
                        "name": name,
                        "type": ttype,
                        "values": [],
                    }
                skills_timeline[sid]["values"].append((test_date, round(val, 2)))

        nonzero_skills = {
            sid: data
            for sid, data in skills_timeline.items()
            if any(v > 0 for _, v in data["values"])
        }

        print(f"DEBUG: Ненулевых навыков: {len(nonzero_skills)}")

        sorted_skills = sorted(
            nonzero_skills.items(), key=lambda x: (x[1]["type"], x[1]["name"])
        )
        sorted_skills = [
            (sid, data)
            for sid, data in sorted_skills
            if abs(skills_end.get(sid, 0) - skills_start.get(sid, 0)) > 0.01
        ]

        improved = sum(
            1
            for sid, _data in sorted_skills
            if skills_end.get(sid, 0) - skills_start.get(sid, 0) > 0.01
        )
        declined = sum(
            1
            for sid, _data in sorted_skills
            if skills_end.get(sid, 0) - skills_start.get(sid, 0) < -0.01
        )
        unchanged = max(0, len(nonzero_skills) - improved - declined)

        for widget in self.content_frame.winfo_children():
            widget.destroy()

        canvas = tk.Canvas(
            self.content_frame, highlightthickness=0, bg=self.BG,
        )
        scrollbar = ttk.Scrollbar(
            self.content_frame, orient="vertical", command=canvas.yview,
        )
        scrollable_frame = tk.Frame(canvas, bg=self.BG)

        scrollable_frame.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas_window = canvas.create_window(
            (0, 0), window=scrollable_frame, anchor="nw"
        )
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind(
            "<Configure>",
            lambda e: canvas.itemconfigure(canvas_window, width=e.width),
        )

        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)
        canvas.bind("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
        canvas.bind("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))

        summary = tk.Frame(
            scrollable_frame, bg=self.SURFACE,
            highlightthickness=1, highlightbackground=self.BORDER,
        )
        summary.pack(fill=tk.X, padx=4, pady=(0, 8))

        summary_top = tk.Frame(summary, bg=self.SURFACE)
        summary_top.pack(fill=tk.X, padx=18, pady=(14, 6))

        tk.Label(
            summary_top,
            text=f"Динамика навыков: {student_name} ({class_name} класс)",
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
            bg=self.SURFACE, fg=self.TEXT, anchor="w",
        ).pack(anchor="w")

        tk.Label(
            summary_top,
            text=(
                f"Период: {date_from} → {date_to}   |   "
                f"Пройдено тестов: {len(tests_in_period)}   |   "
                f"Навыков с изменениями: {len(sorted_skills)}"
            ),
            font=(Theme.FONT_FAMILY_UI, 11),
            bg=self.SURFACE, fg=self.MUTED, anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        badges = tk.Frame(summary, bg=self.SURFACE)
        badges.pack(fill=tk.X, padx=14, pady=(0, 14))

        def _summary_badge(title, value, color):
            box = tk.Frame(
                badges, bg=self.SOFT if color == self.PRIMARY else "#F8FAFC",
                padx=14, pady=8,
                highlightthickness=1, highlightbackground=self.BORDER,
            )
            box.pack(side=tk.LEFT, padx=4)
            tk.Label(
                box, text=title, bg=box.cget("bg"), fg=self.MUTED,
                font=(Theme.FONT_FAMILY_UI, 10),
            ).pack(anchor="w")
            tk.Label(
                box, text=str(value), bg=box.cget("bg"), fg=color,
                font=(Theme.FONT_FAMILY_UI, 17, "bold"),
            ).pack(anchor="w")

        _summary_badge("Улучшено", improved, self.PRIMARY)
        _summary_badge("Ухудшено", declined, Theme.DANGER)
        _summary_badge("Без изменений", unchanged, self.MUTED)

        if not sorted_skills:
            empty = tk.Frame(
                scrollable_frame, bg=self.SURFACE,
                highlightthickness=1, highlightbackground=self.BORDER,
            )
            empty.pack(fill=tk.X, padx=4, pady=4)
            tk.Label(
                empty,
                text="За выбранный период значимых изменений навыков нет",
                bg=self.SURFACE, fg=self.MUTED,
                font=(Theme.FONT_FAMILY_UI, 12),
            ).pack(pady=40)
            return

        for skill_id, skill_data in sorted_skills:
            card = tk.Frame(
                scrollable_frame, bg=self.SURFACE,
                highlightthickness=1, highlightbackground=self.BORDER,
            )
            card.pack(fill=tk.X, padx=4, pady=4)

            header = tk.Frame(card, bg=self.SURFACE)
            header.pack(fill=tk.X, padx=16, pady=(12, 4))

            tk.Label(
                header,
                text=f"Зад.{skill_data['type']}: {skill_data['name']}",
                font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                bg=self.SURFACE, fg=self.TEXT, anchor=tk.W,
            ).pack(side=tk.LEFT, fill=tk.X, expand=True)

            start_val = skills_start.get(skill_id, 0)
            end_val = skills_end.get(skill_id, 0)
            diff = end_val - start_val

            if diff > 0.01:
                color, arrow_s = self.PRIMARY, "▲"
            elif diff < -0.01:
                color, arrow_s = Theme.DANGER, "▼"
            else:
                color, arrow_s = self.MUTED, "▶"

            tk.Label(
                header,
                text=f"{start_val:.2f} → {end_val:.2f}  ({arrow_s}{diff:+.2f})",
                font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                fg=color, bg=self.SURFACE,
            ).pack(side=tk.RIGHT)

            fig = Figure(figsize=(8.5, 1.5), dpi=85)
            fig.patch.set_facecolor(self.SURFACE)
            ax = fig.add_subplot(111)
            ax.set_facecolor(self.SURFACE)

            dates = [d for d, v in skill_data["values"]]
            values = [v for d, v in skill_data["values"]]

            in_period = [
                (d, v) for d, v in zip(dates, values) if date_from <= d <= date_to
            ]
            if in_period:
                p_dates, p_values = zip(*in_period)
                ax.plot(
                    p_dates,
                    p_values,
                    marker="o",
                    linewidth=2,
                    color=color,
                    markersize=5,
                )
                ax.fill_between(p_dates, p_values, alpha=0.12, color=color)
            else:
                ax.plot(
                    dates, values, marker="o", linewidth=2,
                    color="#94A3B8", markersize=4,
                )

            ax.set_ylim(-0.05, 1.05)
            ax.grid(True, color=Theme.CHART_GRID, linewidth=0.7)
            ax.tick_params(axis="x", rotation=45, labelsize=8, colors=self.MUTED)
            ax.tick_params(axis="y", labelsize=8, colors=self.MUTED)
            ax.set_ylabel("Освоение", fontsize=9, color=self.MUTED)

            for spine in ax.spines.values():
                spine.set_color(self.BORDER)

            fig.tight_layout(pad=0.6)
            fig_canvas = FigureCanvasTkAgg(fig, master=card)
            fig_canvas.draw()
            fig_canvas.get_tk_widget().pack(fill=tk.X, padx=12, pady=(0, 10))

        print(f"DEBUG: Динамика успешно отображена!")

