"""Auto-split from start.py (classes: StudentSkillsPanel)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.skills.reports import SkillReports
from app.core.messaging import MessageManager
from app.skills.task_list import TaskListWindow


class StudentSkillsPanel:
    """Встраиваемая панель навыков ученика."""

    # Цвета статусов в стиле Dashboard
    STATUS_BG = {"Освоен": "#DCFCE7", "В процессе": "#FEF3C7", "Не начат": "#FEE2E2"}
    STATUS_FG = {"Освоен": "#15803D", "В процессе": "#B45309", "Не начат": "#B91C1C"}

    def __init__(self, parent_frame):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.db_path = os.path.join(_state.filepath, "database.db")
        self.all_classes = {}
        self.report_container = None
        self._report_data = None
        self._sort_directions = {}
        self._create_filter_bar()
        self._create_report_area()
        self._load_classes()

    def _create_filter_bar(self):
        """Создание панели выбора ученика в стиле Dashboard."""
        filter_card = tk.Frame(self.parent, bg=Theme.BG_PANEL, bd=1, relief="solid", highlightbackground=Theme.BORDER, highlightthickness=1)
        filter_card.pack(side=tk.TOP, fill=tk.X, padx=12, pady=(10, 6))

        inner = tk.Frame(filter_card, bg=Theme.BG_PANEL)
        inner.pack(fill=tk.X, padx=12, pady=10)

        tk.Label(inner, text="Класс:", bg=Theme.BG_PANEL, fg=Theme.TEXT_SECONDARY, font=(Theme.FONT_FAMILY_UI, 10, "bold")).grid(
            row=0, column=0, sticky=tk.W, padx=(0, 6)
        )
        self.class_cb = ttk.Combobox(inner, state="readonly", width=12)
        self.class_cb.grid(row=0, column=1, padx=(0, 14))

        tk.Label(inner, text="Фамилия:", bg=Theme.BG_PANEL, fg=Theme.TEXT_SECONDARY, font=(Theme.FONT_FAMILY_UI, 10, "bold")).grid(
            row=0, column=2, sticky=tk.W, padx=(0, 6)
        )
        self.surname_cb = ttk.Combobox(inner, state="readonly", width=16)
        self.surname_cb.grid(row=0, column=3, padx=(0, 14))

        tk.Label(inner, text="Имя:", bg=Theme.BG_PANEL, fg=Theme.TEXT_SECONDARY, font=(Theme.FONT_FAMILY_UI, 10, "bold")).grid(
            row=0, column=4, sticky=tk.W, padx=(0, 6)
        )
        self.name_cb = ttk.Combobox(inner, state="readonly", width=14)
        self.name_cb.grid(row=0, column=5, padx=(0, 14))

        tk.Label(inner, text="Отчество:", bg=Theme.BG_PANEL, fg=Theme.TEXT_SECONDARY, font=(Theme.FONT_FAMILY_UI, 10, "bold")).grid(
            row=0, column=6, sticky=tk.W, padx=(0, 6)
        )
        self.patr_cb = ttk.Combobox(inner, state="readonly", width=16)
        self.patr_cb.grid(row=0, column=7, padx=(0, 18))

        ctk.CTkButton(
            inner,
            text="Показать отчёт",
            command=self._open_report,
            width=130,
            height=32,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11, weight="bold"),
            fg_color=Theme.PRIMARY,
            hover_color=Theme.PRIMARY_HOVER,
            corner_radius=6,
        ).grid(row=0, column=8, padx=4)

        self.class_cb.bind("<<ComboboxSelected>>", self._update_surnames)
        self.surname_cb.bind("<<ComboboxSelected>>", self._on_surname_selected)
        self.name_cb.bind("<<ComboboxSelected>>", self._update_patrs)

    def _create_report_area(self):
        """Создание области для отчёта."""
        self.report_container = tk.Frame(self.parent, bg=Theme.BG_BASE)
        self.report_container.pack(fill="both", expand=True, padx=12, pady=(0, 10))

    def _read_classes(self):
        """Чтение классов из таблицы students в database.db."""
        mgr = _state.skill_manager
        if mgr is None:
            mgr = SkillReports(self.filepath)
        ay = getattr(_state, "current_academic_year", None) or None
        classes = mgr._read_classes(self.db_path, academic_year=ay)
        return classes if classes else {}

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

    def _open_report(self):
        """Показать отчёт."""
        kl = self.class_cb.get()
        ln = self.surname_cb.get()
        fn = self.name_cb.get()
        oc = self.patr_cb.get()

        if not all([kl, ln, fn, oc]):
            messagebox.showwarning("Внимание", "Выберите ученика полностью")
            return

        entries = self.all_classes.get(kl, {}).get(ln, [])
        student_id = next(
            (eid for efn, eoc, eid in entries if efn == fn and eoc == oc), None
        )

        if student_id is None:
            messagebox.showerror("Ошибка", "Ученик не найден в БД.")
            return

        mgr = _state.skill_manager
        if mgr is None:
            mgr = SkillReports(self.filepath)
        data = mgr._get_report_data(student_id, self.db_path)
        if data:
            self._show_report(data)
        else:
            messagebox.showerror("Ошибка", "Данные не найдены.")

    def _show_report(self, data):
        """Отображение отчёта."""
        for widget in self.report_container.winfo_children():
            widget.destroy()

        self._report_data = data
        self.selected_skills = set()
        self.custom_tasks = {}  # {task_type: (task_id, skill_id)} - конкретные выбранные учителем задания

        # 1. Верхняя панель: ФИО ученика + кнопка Графики
        top_bar = tk.Frame(self.report_container, bg=Theme.SIDEBAR, height=52)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)

        tk.Label(
            top_bar,
            text=f"👤 {data['lname']} {data['fname']} {data['och']}",
            bg=Theme.SIDEBAR,
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 13, "bold"),
        ).pack(side="left", padx=20, pady=10)

        ctk.CTkButton(
            top_bar,
            text="📊 Графики",
            command=self._show_graphs_view,
            width=110,
            height=32,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11, weight="bold"),
            fg_color=Theme.PRIMARY,
            hover_color=Theme.PRIMARY_HOVER,
            corner_radius=6,
        ).pack(side="right", padx=(10, 16), pady=10)

        # 2. Панель управления Домашней работой (в стиле карточки дашборда)
        hw_card = tk.Frame(self.report_container, bg=Theme.BG_PANEL, bd=1, relief="solid", highlightbackground=Theme.BORDER, highlightthickness=1)
        hw_card.pack(fill="x", padx=0, pady=(8, 6))

        hw_info = tk.Frame(hw_card, bg=Theme.BG_PANEL)
        hw_info.pack(side="left", padx=16, pady=8)
        tk.Label(
            hw_info,
            text="📋 Домашняя работа:",
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
        ).pack(anchor="w")
        self.hw_counter_lbl = tk.Label(
            hw_info,
            text="Выбрано: 0 навыков",
            bg=Theme.BG_PANEL,
            fg=Theme.PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
        )
        self.hw_counter_lbl.pack(anchor="w", pady=(2, 0))

        # Колонки действий с кнопками и пояснениями
        # Колонка 1: ДЗ по умолчанию
        col1 = tk.Frame(hw_card, bg=Theme.BG_PANEL)
        col1.pack(side="left", padx=(10, 6), pady=8)
        ctk.CTkButton(
            col1,
            text="⭐ ДЗ по умолчанию",
            command=self._select_default_homework,
            width=145,
            height=32,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11, weight="bold"),
            fg_color=Theme.PRIMARY,
            hover_color=Theme.PRIMARY_HOVER,
            corner_radius=6,
        ).pack()
        tk.Label(
            col1,
            text="Автоподбор (< 100%, приоритеты)",
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_MUTED,
            font=(Theme.FONT_FAMILY_UI, 8),
        ).pack(pady=(3, 0))

        # Колонка 2: Подбор с выбором задания (ручной выбор конкретной задачи)
        col_pick = tk.Frame(hw_card, bg=Theme.BG_PANEL)
        col_pick.pack(side="left", padx=6, pady=8)
        ctk.CTkButton(
            col_pick,
            text="🎯 Выбор задания",
            command=self._open_selected_skill_tasks,
            width=140,
            height=32,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11, weight="bold"),
            fg_color="#0284c7",
            hover_color="#0369a1",
            corner_radius=6,
        ).pack()
        tk.Label(
            col_pick,
            text="Выбрать задачу из списка вручную",
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_MUTED,
            font=(Theme.FONT_FAMILY_UI, 8),
        ).pack(pady=(3, 0))

        # Колонка 3: По почте (короткое название с комментарием под кнопкой)
        col2 = tk.Frame(hw_card, bg=Theme.BG_PANEL)
        col2.pack(side="left", padx=6, pady=8)
        ctk.CTkButton(
            col2,
            text="✉ По почте",
            command=self._send_homework_by_mail,
            width=135,
            height=32,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11, weight="bold"),
            fg_color=Theme.SUCCESS,
            hover_color="#0e6e0e",
            corner_radius=6,
        ).pack()
        tk.Label(
            col2,
            text="Отправить задания в ЛС ученику",
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_MUTED,
            font=(Theme.FONT_FAMILY_UI, 8),
        ).pack(pady=(3, 0))

        # Колонка 4: Сформировать PDF
        col3 = tk.Frame(hw_card, bg=Theme.BG_PANEL)
        col3.pack(side="left", padx=6, pady=8)
        ctk.CTkButton(
            col3,
            text="📄 Сформировать PDF",
            command=self._generate_homework_pdf,
            width=155,
            height=32,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11, weight="bold"),
            fg_color="#6366f1",
            hover_color="#4f46e5",
            corner_radius=6,
        ).pack()
        tk.Label(
            col3,
            text="Создать PDF (по 1 заданию)",
            bg=Theme.BG_PANEL,
            fg=Theme.TEXT_MUTED,
            font=(Theme.FONT_FAMILY_UI, 8),
        ).pack(pady=(3, 0))

        # 3. Панель фильтров и быстрого выбора (стиль панели карточки)
        fbar = tk.Frame(self.report_container, bg=Theme.BG_CARD, bd=1, relief="solid", highlightbackground=Theme.BORDER, highlightthickness=1)
        fbar.pack(fill="x", pady=(2, 6), padx=0)

        fbar_inner = tk.Frame(fbar, bg=Theme.BG_CARD)
        fbar_inner.pack(fill="x", padx=12, pady=6)

        tk.Label(fbar_inner, text="Задание:", bg=Theme.BG_CARD, fg=Theme.TEXT_SECONDARY, font=(Theme.FONT_FAMILY_UI, 10, "bold")).pack(
            side="left", padx=(0, 6)
        )
        task_types = sorted({v["task_type"] for v in data["skills"].values()})
        self.task_var = StringVar(value="Все")
        ttk.Combobox(
            fbar_inner,
            textvariable=self.task_var,
            values=["Все"] + [str(t) for t in task_types],
            state="readonly",
            width=8,
        ).pack(side="left", padx=(0, 16))

        tk.Label(fbar_inner, text="Статус:", bg=Theme.BG_CARD, fg=Theme.TEXT_SECONDARY, font=(Theme.FONT_FAMILY_UI, 10, "bold")).pack(
            side="left", padx=(0, 6)
        )
        self.status_var = StringVar(value="Все")
        ttk.Combobox(
            fbar_inner,
            textvariable=self.status_var,
            values=["Все", "Освоен", "В процессе", "Не начат"],
            state="readonly",
            width=12,
        ).pack(side="left", padx=(0, 20))

        ttk.Button(fbar_inner, text="☑ Выбрать все", command=self._select_all_visible).pack(
            side="left", padx=4
        )
        ttk.Button(fbar_inner, text="☐ Снять все", command=self._deselect_all).pack(
            side="left", padx=4
        )

        # 4. Таблица навыков с колонкой чекбоксов (ДЗ)
        tree_frame = tk.Frame(self.report_container, bg=Theme.BG_PANEL, bd=1, relief="solid", highlightbackground=Theme.BORDER, highlightthickness=1)
        tree_frame.pack(fill="both", expand=True, padx=0, pady=(2, 6))

        cols = ("check", "task_type", "skill_name", "priority", "percent", "status")
        hdrs = ("ДЗ", "Задание", "Навык", "Приоритет", "Прогресс", "Статус")
        widths = (55, 75, 450, 110, 100, 120)

        style = ttk.Style()
        style.configure(
            "Skills.Treeview",
            rowheight=34,
            font=(Theme.FONT_FAMILY_UI, 11),
            background=Theme.BG_PANEL,
            fieldbackground=Theme.BG_PANEL,
            foreground=Theme.TEXT_PRIMARY,
            borderwidth=0,
        )
        style.configure(
            "Skills.Treeview.Heading",
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            background="#2563EB",
            foreground="white",
            relief="flat",
            borderwidth=0,
            padding=(6, 6),
        )
        style.map(
            "Skills.Treeview.Heading",
            background=[("active", "#1D4ED8")],
        )

        self.tree = ttk.Treeview(
            tree_frame, columns=cols, show="headings", style="Skills.Treeview"
        )

        self._sort_directions = {col: True for col in cols}

        for col, h, w in zip(cols, hdrs, widths):
            self.tree.heading(col, text=h, command=lambda c=col: self._sort_tree(c))
            self.tree.column(
                col, width=w, anchor="w" if col == "skill_name" else "center"
            )

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<space>", self._on_tree_space)
        self.tree.bind("<Double-Button-1>", self._on_skill_double_click)

        for status, bg in self.STATUS_BG.items():
            self.tree.tag_configure(
                status, background=bg, foreground=self.STATUS_FG[status]
            )

        self.summary_var = StringVar()
        tk.Label(
            self.report_container,
            textvariable=self.summary_var,
            bg=Theme.BG_BASE,
            font=(Theme.FONT_FAMILY_UI, 10),
            fg=Theme.TEXT_SECONDARY,
        ).pack(pady=(2, 4))

        def populate(*_):
            """Заполнение таблицы навыков."""
            for item in self.tree.get_children():
                self.tree.delete(item)

            tf_val = self.task_var.get()
            sf_val = self.status_var.get()

            for sk_id, sk in sorted(
                data["skills"].items(),
                key=lambda x: (x[1]["task_type"], x[1]["skill_name"]),
            ):
                if tf_val != "Все" and str(sk["task_type"]) != tf_val:
                    continue
                if sf_val != "Все" and sk["status"] != sf_val:
                    continue
                sid_str = str(sk_id)
                tt = sk["task_type"]
                if sid_str in self.selected_skills:
                    if tt in self.custom_tasks and self.custom_tasks[tt][1] == sid_str:
                        check_mark = "☑ 🎯"
                    else:
                        check_mark = "☑"
                else:
                    check_mark = "☐"
                self.tree.insert(
                    "",
                    "end",
                    iid=sid_str,
                    values=(
                        check_mark,
                        sk["task_type"],
                        sk["skill_name"],
                        sk["priority"],
                        f"{sk['percent']:.0f}%",
                        sk["status"],
                    ),
                    tags=(sk["status"],),
                )

            total = len(data["skills"])
            mastered = sum(
                1 for s in data["skills"].values() if s["status"] == "Освоен"
            )
            inprog = sum(
                1 for s in data["skills"].values() if s["status"] == "В процессе"
            )
            self.summary_var.set(
                f"Показано: {len(self.tree.get_children())} из {total}  |  "
                f"Освоено: {mastered}  В процессе: {inprog}  Не начато: {total - mastered - inprog}"
            )
            self._update_selection_counter()

        self._populate_tree = populate
        self.task_var.trace_add("write", populate)
        self.status_var.trace_add("write", populate)

        # По умолчанию выбираем рекомендуемые навыки для ДЗ
        self._select_default_homework()
        populate()

    def _update_selection_counter(self):
        """Обновление бейджа с количеством выбранных навыков."""
        if hasattr(self, "hw_counter_lbl"):
            cnt = len(self.selected_skills)
            custom_cnt = len(self.custom_tasks)
            extra = f" (вручную: {custom_cnt})" if custom_cnt > 0 else ""
            self.hw_counter_lbl.config(text=f"Выбрано: {cnt} навыков{extra}")

    def _on_tree_click(self, event):
        """Обработка клика по строке таблицы: переключение чекбокса в первой колонке."""
        region = self.tree.identify_region(event.x, event.y)
        if region == "heading":
            col = self.tree.identify_column(event.x)
            if col == "#1":
                self._toggle_select_all()
                return "break"
            return
        if region in ("cell", "tree", "item"):
            item_id = self.tree.identify_row(event.y)
            col = self.tree.identify_column(event.x)
            if item_id and col == "#1":
                self._toggle_skill_selection(item_id)
                return "break"

    def _on_tree_space(self, event):
        """Переключение чекбокса по нажатию пробела на выделенной строке."""
        selected = self.tree.focus()
        if selected:
            self._toggle_skill_selection(selected)
            return "break"

    def _toggle_skill_selection(self, item_id):
        """Переключение выбора одного навыка."""
        sid_str = str(item_id)
        data = getattr(self, "_report_data", None)
        task_type = None
        if data and "skills" in data and sid_str in data["skills"]:
            task_type = data["skills"][sid_str].get("task_type")

        if sid_str in self.selected_skills:
            self.selected_skills.remove(sid_str)
            if task_type and task_type in self.custom_tasks and self.custom_tasks[task_type][1] == sid_str:
                del self.custom_tasks[task_type]
            new_val = "☐"
        else:
            self.selected_skills.add(sid_str)
            if task_type and task_type in self.custom_tasks and self.custom_tasks[task_type][1] == sid_str:
                new_val = "☑ 🎯"
            else:
                new_val = "☑"
        try:
            self.tree.set(item_id, "check", new_val)
        except Exception:
            pass
        self._update_selection_counter()

    def _toggle_select_all(self):
        """Переключение выбора всех видимых строк."""
        visible_ids = [k for k in self.tree.get_children("")]
        if not visible_ids:
            return
        all_checked = all(k in self.selected_skills for k in visible_ids)
        if all_checked:
            for k in visible_ids:
                self.selected_skills.discard(k)
                self.tree.set(k, "check", "☐")
            self.custom_tasks.clear()
        else:
            for k in visible_ids:
                self.selected_skills.add(k)
                self.tree.set(k, "check", "☑")
        self._update_selection_counter()

    def _select_all_visible(self):
        """Выбрать все отображаемые в таблице навыки."""
        for k in self.tree.get_children(""):
            self.selected_skills.add(k)
            self.tree.set(k, "check", "☑")
        self._update_selection_counter()

    def _deselect_all(self):
        """Снять выбор со всех навыков."""
        self.selected_skills.clear()
        self.custom_tasks.clear()
        for k in self.tree.get_children(""):
            self.tree.set(k, "check", "☐")
        self._update_selection_counter()

    def _get_default_homework_skills(self):
        """
        Подбор навыков для ДЗ по умолчанию:
        Берём навыки, которые не сформированы до конца (percent < 100%).
        Для каждого номера задания (task_type 1..10) отбираем по 1 навыку:
        Сначала с высоким приоритетом, если нет — средний, если нет — низкий.
        Среди кандидатов с одинаковым приоритетом выбираем с наименьшим % прогресса.
        Если прогресс 100% — задание не включается.
        """
        data = getattr(self, "_report_data", None)
        if not data or "skills" not in data:
            return []

        priority_order = {
            "высокий": 1, "высокая": 1, "high": 1,
            "средний": 2, "средняя": 2, "medium": 2,
            "низкий": 3, "низкая": 3, "low": 3,
        }

        by_task = {}
        for sk_id, sk in data["skills"].items():
            percent = float(sk.get("percent", 0.0))
            if percent >= 100.0 or (sk.get("status") == "Освоен" and percent >= 100.0):
                continue
            tt = sk.get("task_type", 0)
            by_task.setdefault(tt, []).append((str(sk_id), sk))

        picked_skills = []
        for tt in sorted(by_task.keys()):
            candidates = by_task[tt]
            if not candidates:
                continue
            candidates.sort(
                key=lambda item: (
                    priority_order.get(str(item[1].get("priority", "")).lower().strip(), 4),
                    float(item[1].get("percent", 0.0)),
                    str(item[0])
                )
            )
            picked_skills.append(candidates[0])

        return picked_skills

    def _select_default_homework(self):
        """Установить выбор ДЗ по умолчанию (автоподбор). Сохраняет вручную выбранные задачи, если они есть."""
        default_items = self._get_default_homework_skills()
        self.selected_skills = {sk_id for sk_id, _ in default_items}
        # Сохраняем также навыки, к которым вручную привязаны задачи
        for _, (_, sid) in self.custom_tasks.items():
            self.selected_skills.add(str(sid))

        for k in self.tree.get_children(""):
            if k in self.selected_skills:
                # Проверяем, есть ли ручная привязка
                is_pinned = any(sid == k for _, (_, sid) in self.custom_tasks.items())
                mark = "☑ 🎯" if is_pinned else "☑"
            else:
                mark = "☐"
            self.tree.set(k, "check", mark)
        self._update_selection_counter()

    def _sort_tree(self, col):
        """Сортировка таблицы по колонке с переключением направления."""
        self._sort_directions[col] = not self._sort_directions[col]
        reverse = self._sort_directions[col]

        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]

        priority_rank = {
            "высокий": 1, "высокая": 1, "high": 1,
            "средний": 2, "средняя": 2, "medium": 2,
            "низкий": 3, "низкая": 3, "low": 3,
        }

        def sort_key(x):
            val = x[0]
            if col == "check":
                return (0, 0 if val == "☑" else 1)
            if col == "priority":
                return (0, priority_rank.get(str(val).lower().strip(), 4))
            try:
                val_clean = val.replace("%", "").replace(",", ".")
                return (0, float(val_clean))
            except (ValueError, AttributeError):
                return (1, val.lower())

        items.sort(key=sort_key, reverse=reverse)

        for index, (_, k) in enumerate(items):
            self.tree.move(k, "", index)

        hdrs = {
            "check": "ДЗ",
            "task_type": "Задание",
            "skill_name": "Навык",
            "priority": "Приоритет",
            "percent": "Прогресс",
            "status": "Статус",
        }
        arrow = " ▼" if reverse else " ▲"
        for c in self._sort_directions:
            base_name = hdrs.get(c, c)
            if c == col:
                self.tree.heading(c, text=base_name + arrow)
            else:
                self.tree.heading(c, text=base_name)

    def _open_selected_skill_tasks(self):
        """Открыть окно заданий для текущего выделенного в таблице навыка."""
        selected = self.tree.focus()
        if not selected:
            messagebox.showinfo(
                "Выбор задания",
                "Выберите (выделите строку) навык в таблице ниже, для которого хотите вручную подобрать задачу."
            )
            return
        self._open_task_picker_for_skill(selected)

    def _on_skill_double_click(self, event):
        """Открыть окно с заданиями по двойному клику на навык."""
        selected = self.tree.focus()
        if not selected:
            return
        self._open_task_picker_for_skill(selected)

    def _open_task_picker_for_skill(self, item_id):
        """Открытие TaskListWindow с возможностью выбора задачи для конкретного навыка."""
        values = self.tree.item(item_id, "values")
        if not values or len(values) < 3:
            return
        task_type, skill_name = values[1], values[2]
        try:
            skill_id = int(item_id)
        except (ValueError, TypeError):
            return

        current_chosen_task = None
        if task_type in self.custom_tasks:
            current_chosen_task = self.custom_tasks[task_type][0]

        TaskListWindow(
            self.parent,
            skill_id=skill_id,
            task_type=task_type,
            skill_name=skill_name,
            on_task_select=lambda tid, sid=item_id, tt=task_type: self._on_custom_task_selected(sid, tt, tid),
            current_selected_task=current_chosen_task,
        )

    def _on_custom_task_selected(self, skill_id_str, task_type, task_id):
        """Коллбэк при выборе/снятии задачи в окне TaskListWindow."""
        if task_id:
            # Назначаем конкретную задачу
            self.custom_tasks[task_type] = (task_id, str(skill_id_str))
            self.selected_skills.add(str(skill_id_str))
            try:
                self.tree.set(str(skill_id_str), "check", "☑ 🎯")
            except Exception:
                pass
        else:
            # Сняли выбор конкретной задачи
            if task_type in self.custom_tasks:
                del self.custom_tasks[task_type]
            try:
                mark = "☑" if str(skill_id_str) in self.selected_skills else "☐"
                self.tree.set(str(skill_id_str), "check", mark)
            except Exception:
                pass
        self._update_selection_counter()

    def _find_task_image(self, task_type, skill_id=None):
        """
        Находит изображение задания для данного номера (task_type) и навыка (skill_id).
        В первую очередь учитывает задачу, выбранную учителем вручную.
        Возвращает кортеж (rel_path, full_path) или (None, None).
        rel_path имеет вид '1/1_1.jpg'.
        """
        # 1. Приоритет: задача, выбранная вручную для этого номера
        if task_type in self.custom_tasks:
            custom_tid, _ = self.custom_tasks[task_type]
            norm_custom = str(custom_tid).replace("\\", "/").lstrip("/")
            full = os.path.normpath(os.path.join(self.filepath, norm_custom))
            if os.path.isfile(full):
                return norm_custom, full

        # 2. Поиск по навыку из БД
        if skill_id:
            try:
                conn = sqlite3.connect(self.db_path)
                c = conn.cursor()
                rows = c.execute(
                    """
                    SELECT ts.task_id
                    FROM task_skills ts
                    WHERE ts.skill_id = ?
                    ORDER BY ts.weight DESC
                    """,
                    (int(skill_id),)
                ).fetchall()
                conn.close()
                for (t_id,) in rows:
                    if t_id:
                        norm_tid = str(t_id).replace("\\", "/").lstrip("/")
                        full = os.path.normpath(os.path.join(self.filepath, norm_tid))
                        if os.path.isfile(full):
                            return norm_tid, full
            except Exception:
                pass

        task_dir = os.path.normpath(os.path.join(self.filepath, str(task_type)))
        if os.path.isdir(task_dir):
            for candidate in (f"{task_type}_1.jpg", f"{task_type}_1.png", f"{task_type}_2.jpg"):
                full = os.path.join(task_dir, candidate)
                if os.path.isfile(full):
                    return f"{task_type}/{candidate}", full

            for ext in ("*.jpg", "*.jpeg", "*.png"):
                images = glob.glob(os.path.join(task_dir, ext))
                if images:
                    images.sort()
                    chosen = images[0]
                    return f"{task_type}/{os.path.basename(chosen)}", chosen

        return None, None

    def _send_homework_by_mail(self):
        """Отправить каждое задание отдельно по внутренней почте ученику."""
        data = getattr(self, "_report_data", None)
        if data is None or "skills" not in data:
            messagebox.showwarning("Внимание", "Нет данных ученика.")
            return

        # Если галочки не были выставлены, применяем ДЗ по умолчанию
        if not self.selected_skills:
            self._select_default_homework()

        if not self.selected_skills:
            messagebox.showinfo("Информация", "Ученик уже освоил все навыки на 100% (нет несформированных заданий).")
            return

        by_task = {}
        for sk_id in self.selected_skills:
            sk = data["skills"].get(str(sk_id))
            if sk:
                by_task.setdefault(sk["task_type"], []).append((sk_id, sk))

        if not by_task:
            messagebox.showinfo("Информация", "Не выбрано ни одного задания для отправки.")
            return

        task_count = len(by_task)
        fio = f"{data['lname']} {data['fname']} {data['och']}".strip()
        confirm = messagebox.askyesno(
            "Подтверждение отправки",
            f"Отправить {task_count} заданий ученику {fio} во внутреннюю почту отдельными сообщениями?"
        )
        if not confirm:
            return

        msg_mgr = MessageManager(self.db_path)
        sent_count = 0

        for task_type in sorted(by_task.keys()):
            skills_tuples = by_task[task_type]
            primary_sk_id, primary_sk = skills_tuples[0]

            rel_path, _ = self._find_task_image(task_type, primary_sk_id)

            skills_lines = "\n".join(
                f"• {sk['skill_name']} (приоритет: {sk['priority']}, текущий прогресс: {sk['percent']}%)"
                for _, sk in skills_tuples
            )
            msg_text = (
                f"Домашнее задание: Задание №{task_type}\n\n"
                f"Отрабатываемые навыки:\n{skills_lines}\n\n"
                f"Пожалуйста, решите задание и отправьте ваш ответ в сообщении."
            )

            try:
                msg_mgr.send_message(
                    student_id=data["id"],
                    sender_type="teacher",
                    message_text=msg_text,
                    sender_id=None,
                    task_image=rel_path
                )
                sent_count += 1
            except Exception as e:
                print(f"[send_homework_by_mail] error sending task {task_type}: {e}")

        messagebox.showinfo(
            "Успешно отправлено",
            f"Успешно отправлено {sent_count} из {task_count} заданий ученику {fio} во внутреннюю почту."
        )

    def _generate_homework_pdf(self):
        """Сформировать PDF с заданиями по выбранным/несформированным навыкам (по 1 для каждой задачи)."""
        data = getattr(self, "_report_data", None)
        if data is None or "skills" not in data:
            messagebox.showwarning("Внимание", "Нет данных ученика.")
            return

        # Если галочки не были выставлены, применяем ДЗ по умолчанию
        if not self.selected_skills:
            self._select_default_homework()

        if not self.selected_skills:
            messagebox.showinfo("Информация", "Ученик уже освоил все навыки на 100% (нет несформированных заданий).")
            return

        by_task = {}
        for sk_id in self.selected_skills:
            sk = data["skills"].get(str(sk_id))
            if sk:
                by_task.setdefault(sk["task_type"], []).append((sk_id, sk))

        if not by_task:
            messagebox.showinfo("Информация", "Не выбрано ни одного задания.")
            return

        safe_name = f"{data['lname']}_{data['fname']}_{data['och']}".replace(" ", "_")
        pdf_path = os.path.join(self.filepath, f"homework_{safe_name}.pdf")

        c = pdf_canvas.Canvas(pdf_path, pagesize=A4)
        width, height = A4

        font_path = "C:\\Windows\\Fonts\\arial.ttf"
        font_bold_path = "C:\\Windows\\Fonts\\arialbd.ttf"
        has_arial = os.path.exists(font_path)
        if has_arial:
            try:
                pdfmetrics.registerFont(TTFont("Arial", font_path))
            except Exception:
                pass
        has_arial_bold = os.path.exists(font_bold_path)
        if has_arial_bold:
            try:
                pdfmetrics.registerFont(TTFont("Arial-Bold", font_bold_path))
            except Exception:
                pass

        def sf(size, bold=False):
            if bold and has_arial_bold:
                c.setFont("Arial-Bold", size)
            elif has_arial:
                c.setFont("Arial", size)
            elif bold:
                c.setFont("Helvetica-Bold", size)
            else:
                c.setFont("Helvetica", size)

        # Шапка документа
        sf(18, bold=True)
        c.drawString(50, height - 50, "Домашняя работа")
        sf(13, bold=True)
        c.drawString(50, height - 73, f"Ученик: {data['lname']} {data['fname']} {data['och']}")
        sf(10)
        c.drawString(50, height - 90, f"Дата формирования: {datetime.now().strftime('%d.%m.%Y %H:%M')}")
        c.drawString(50, height - 105, "Задания подобраны по отрабатываемым навыкам:")

        y = height - 135

        for task_type in sorted(by_task.keys()):
            skills_tuples = by_task[task_type]

            if y < 220:
                c.showPage()
                y = height - 50

            sf(14, bold=True)
            c.drawString(50, y, f"Задание №{task_type}")
            y -= 20

            sf(10)
            c.drawString(50, y, "Навыки:")
            y -= 14
            for _, sk in skills_tuples:
                if y < 120:
                    c.showPage()
                    y = height - 50
                p_text = f" (прогресс: {sk['percent']}%, приоритет: {sk['priority']})"
                c.drawString(65, y, f"— {sk['skill_name']}{p_text}")
                y -= 14
            y -= 10

            primary_sk_id, primary_sk = skills_tuples[0]
            _, img_path = self._find_task_image(task_type, primary_sk_id)

            if img_path and os.path.exists(img_path):
                try:
                    pil_img = Image.open(img_path)
                    iw, ih = pil_img.size
                    aspect = ih / iw
                    draw_w = min(460, width - 100)
                    draw_h = draw_w * aspect
                    if draw_h > height - 220:
                        draw_h = height - 220
                        draw_w = draw_h / aspect if aspect > 0 else draw_w

                    if y - draw_h < 90:
                        c.showPage()
                        y = height - 50
                        sf(13, bold=True)
                        c.drawString(50, y, f"Задание №{task_type} (продолжение)")
                        y -= 25

                    c.drawImage(img_path, 50, y - draw_h, width=draw_w, height=draw_h)
                    y -= draw_h + 20
                except Exception as e:
                    print(f"[generate_pdf] image draw error: {e}")

            if y < 60:
                c.showPage()
                y = height - 50

            sf(11)
            c.drawString(50, y, "Ответ: _____________________________________________")
            y -= 35

        c.save()
        try:
            os.startfile(pdf_path)
        except Exception:
            pass
        messagebox.showinfo("Успешно", f"PDF-файл сформирован:\n{pdf_path}")

    def _show_graphs_view(self):
        """Показать графики навыков."""
        if not hasattr(self, "_report_data"):
            return

        for widget in self.report_container.winfo_children():
            widget.destroy()

        data = self._report_data


        top_bar = tk.Frame(self.report_container, bg="#1e293b", height=50)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)

        tk.Label(
            top_bar,
            text=f"Графики: {data['lname']} {data['fname']}",
            bg="#1e293b",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
        ).pack(side="left", padx=20, pady=10)

        ctk.CTkButton(
            top_bar,
            text="К таблице",
            command=self._show_table_view,
            width=120,
            height=32,
            font=ctk.CTkFont(size=11),
        ).pack(side="right", padx=10, pady=9)


        main_canvas = tk.Canvas(
            self.report_container, bg="#f1f5f9", highlightthickness=0
        )
        scrollbar = ttk.Scrollbar(
            self.report_container, orient="vertical", command=main_canvas.yview
        )
        scrollable_frame = tk.Frame(main_canvas, bg="#f1f5f9")

        scrollable_frame.bind(
            "<Configure>",
            lambda e: main_canvas.configure(scrollregion=main_canvas.bbox("all")),
        )
        main_canvas.create_window((425, 0), window=scrollable_frame, anchor="n")
        main_canvas.configure(yscrollcommand=scrollbar.set)
        main_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        def _on_mousewheel(event):
            main_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        main_canvas.bind("<MouseWheel>", _on_mousewheel)
        scrollable_frame.bind("<MouseWheel>", _on_mousewheel)


        tasks = {}
        for sk in data["skills"].values():
            t_type = sk["task_type"]
            if t_type not in tasks:
                tasks[t_type] = []
            tasks[t_type].append(sk)

        for t_type in sorted(tasks.keys()):
            skills_list = sorted(tasks[t_type], key=lambda x: x["skill_name"])

            skills_list = [s for s in skills_list if s["percent"] != 0]
            if not skills_list:
                continue

            labels = [textwrap.fill(s["skill_name"], width=18) for s in skills_list]
            values = [s["percent"] for s in skills_list]
            num_vars = len(labels)
            angles = np.linspace(0, 2 * np.pi, num_vars, endpoint=False).tolist()
            plot_values = values + values[:1]
            plot_angles = angles + angles[:1]

            fig, ax = plt.subplots(figsize=(7, 6), subplot_kw=dict(polar=True), dpi=90)
            fig.patch.set_facecolor("#f1f5f9")
            ax.fill(plot_angles, plot_values, color=Theme.PRIMARY, alpha=0.3)
            ax.plot(plot_angles, plot_values, color=Theme.PRIMARY, linewidth=2)
            ax.set_xticks(angles)
            ax.set_xticklabels(labels, fontsize=9)

            for i, label_obj in enumerate(ax.get_xticklabels()):
                prio = str(skills_list[i].get("priority", "")).lower()
                if "высок" in prio:
                    label_obj.set_color(Theme.DANGER)
                    label_obj.set_fontweight("bold")
                else:
                    label_obj.set_color("#1e293b")

            ax.set_ylim(0, 100)
            ax.set_yticks([25, 50, 75, 100])
            ax.set_yticklabels(["25%", "50%", "75%", "100%"], color="#94a3b8", size=8)
            ax.set_title(
                f"Задание {t_type}", size=14, color="#1e293b", fontweight="bold", pad=30
            )

            canvas = FigureCanvasTkAgg(fig, master=scrollable_frame)
            canvas.get_tk_widget().pack(side="top", pady=20, padx=10)
            plt.close(fig)

    def _show_table_view(self):
        """Вернуться к табличному виду."""
        if not hasattr(self, "_report_data"):
            return

        self._show_report(self._report_data)

