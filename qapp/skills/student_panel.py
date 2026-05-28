"""Auto-split from start.py (classes: StudentSkillsPanel)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.skills.reports import SkillReports
from qapp.skills.task_list import TaskListWindow


class StudentSkillsPanel:
    """Встраиваемая панель навыков ученика."""

    STATUS_BG = {"Освоен": "#d1fae5", "В процессе": "#fef3c7", "Не начат": "#fee2e2"}
    STATUS_FG = {"Освоен": "#065f46", "В процессе": "#92400e", "Не начат": "#991b1b"}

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
        """Создание панели выбора ученика."""
        filter_frame = ttk.Frame(self.parent)
        filter_frame.pack(side=tk.TOP, fill=tk.X, padx=10, pady=10)

        ttk.Label(filter_frame, text="Класс:").grid(
            row=0, column=0, sticky=tk.W, padx=5
        )
        self.class_cb = ttk.Combobox(filter_frame, state="readonly", width=12)
        self.class_cb.grid(row=0, column=1, padx=5)

        ttk.Label(filter_frame, text="Фамилия:").grid(
            row=0, column=2, sticky=tk.W, padx=5
        )
        self.surname_cb = ttk.Combobox(filter_frame, state="readonly", width=16)
        self.surname_cb.grid(row=0, column=3, padx=5)

        ttk.Label(filter_frame, text="Имя:").grid(row=0, column=4, sticky=tk.W, padx=5)
        self.name_cb = ttk.Combobox(filter_frame, state="readonly", width=14)
        self.name_cb.grid(row=0, column=5, padx=5)

        ttk.Label(filter_frame, text="Отчество:").grid(
            row=0, column=6, sticky=tk.W, padx=5
        )
        self.patr_cb = ttk.Combobox(filter_frame, state="readonly", width=16)
        self.patr_cb.grid(row=0, column=7, padx=5)

        ttk.Button(filter_frame, text="Показать отчёт", command=self._open_report).grid(
            row=0, column=8, padx=10
        )

        self.class_cb.bind("<<ComboboxSelected>>", self._update_surnames)
        self.surname_cb.bind("<<ComboboxSelected>>", self._on_surname_selected)
        self.name_cb.bind("<<ComboboxSelected>>", self._update_patrs)

    def _create_report_area(self):
        """Создание области для отчёта."""
        self.report_container = tk.Frame(self.parent, bg="white")
        self.report_container.pack(fill="both", expand=True, padx=10, pady=5)

    def _read_classes(self):
        """Чтение классов из таблицы students в database.db."""
        mgr = _state.skill_manager
        if mgr is None:
            mgr = SkillReports(self.filepath)
        classes = mgr._read_classes(self.db_path)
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


        top_bar = tk.Frame(self.report_container, bg="#1e293b", height=50)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)

        tk.Label(
            top_bar,
            text=f"{data['lname']} {data['fname']} {data['och']}",
            bg="#1e293b",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
        ).pack(side="left", padx=20, pady=10)

        ctk.CTkButton(
            top_bar,
            text="Графики",
            command=self._show_graphs_view,
            width=120,
            height=32,
            font=ctk.CTkFont(size=11),
        ).pack(side="right", padx=(10, 5), pady=9)

        ctk.CTkButton(
            top_bar,
            text="Домашняя работа",
            command=self._generate_homework_pdf,
            width=170,
            height=32,
            font=ctk.CTkFont(size=11),
        ).pack(side="right", padx=(5, 10), pady=9)

        self._report_data = data


        fbar = tk.Frame(self.report_container, bg="#f1f5f9")
        fbar.pack(fill="x", pady=8, padx=10)

        tk.Label(fbar, text="Задание:", bg="#f1f5f9", font=(Theme.FONT_FAMILY_UI, 10)).pack(
            side="left", padx=5
        )
        task_types = sorted({v["task_type"] for v in data["skills"].values()})
        self.task_var = StringVar(value="Все")
        ttk.Combobox(
            fbar,
            textvariable=self.task_var,
            values=["Все"] + [str(t) for t in task_types],
            state="readonly",
            width=8,
        ).pack(side="left", padx=5)

        tk.Label(fbar, text="Статус:", bg="#f1f5f9", font=(Theme.FONT_FAMILY_UI, 10)).pack(
            side="left", padx=15
        )
        self.status_var = StringVar(value="Все")
        ttk.Combobox(
            fbar,
            textvariable=self.status_var,
            values=["Все", "Освоен", "В процессе", "Не начат"],
            state="readonly",
            width=12,
        ).pack(side="left", padx=5)


        tree_frame = tk.Frame(self.report_container)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=8)

        cols = ("task_type", "skill_name", "priority", "percent", "status")
        hdrs = ("Задание", "Навык", "Приоритет", "Прогресс", "Статус")
        widths = (70, 450, 110, 100, 130)

        style = ttk.Style()
        style.configure("Skills.Treeview", rowheight=32, font=(Theme.FONT_FAMILY_UI, 11))
        style.configure("Skills.Treeview.Heading", font=(Theme.FONT_FAMILY_UI, 11, "bold"))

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
        self.tree.bind("<Double-Button-1>", self._on_skill_double_click)

        for status, bg in self.STATUS_BG.items():
            self.tree.tag_configure(
                status, background=bg, foreground=self.STATUS_FG[status]
            )

        self.summary_var = StringVar()
        tk.Label(
            self.report_container,
            textvariable=self.summary_var,
            bg="white",
            font=(Theme.FONT_FAMILY_UI, 11),
            fg="#475569",
        ).pack(pady=5)

        def populate(*_):
            """Populate."""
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
                self.tree.insert(
                    "",
                    "end",
                    iid=str(sk_id),
                    values=(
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

        self.task_var.trace_add("write", populate)
        self.status_var.trace_add("write", populate)
        populate()

    def _sort_tree(self, col):
        """Сортировка таблицы по колонке с переключением направления."""

        self._sort_directions[col] = not self._sort_directions[col]
        reverse = self._sort_directions[col]


        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]

        def sort_key(x):
            """Сортируем: для числовых колонок — как числа, для текстовых — как строки"""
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

    def _on_skill_double_click(self, event):
        """Открыть окно с заданиями по двойному клику на навык."""
        selected = self.tree.focus()
        if not selected:
            return
        values = self.tree.item(selected, "values")
        if not values or len(values) < 3:
            return
        task_type, skill_name = values[0], values[1]
        try:
            skill_id = int(selected)
        except (ValueError, TypeError):
            return
        TaskListWindow(
            self.parent,
            skill_id=skill_id,
            task_type=task_type,
            skill_name=skill_name,
        )

    def _generate_homework_pdf(self):
        """Сформировать PDF с заданиями для навыков со статусом 'Не начат'."""
        data = getattr(self, "_report_data", None)
        if data is None:
            return

        not_started = {
            sk_id: sk
            for sk_id, sk in data["skills"].items()
            if sk["status"] == "Не начат"
        }

        if not not_started:
            messagebox.showinfo("Информация", "Нет навыков со статусом 'Не начат'.")
            return

        by_task = {}
        for sk_id, sk in not_started.items():
            by_task.setdefault(sk["task_type"], []).append(sk)

        safe_name = f"{data['lname']}_{data['fname']}_{data['och']}".replace(" ", "_")
        pdf_path = os.path.join(self.filepath, f"homework_{safe_name}.pdf")

        c = pdf_canvas.Canvas(pdf_path, pagesize=A4)
        width, height = A4

        font_path = "C:\\Windows\\Fonts\\arial.ttf"
        has_arial = os.path.exists(font_path)
        if has_arial:
            pdfmetrics.registerFont(TTFont("Arial", font_path))

        def sf(size, bold=False):
            if has_arial:
                c.setFont("Arial", size)
            else:
                c.setFont("Helvetica", size)

        sf(18)
        c.drawString(50, height - 50, "Домашняя работа")
        sf(14)
        c.drawString(50, height - 75, f"{data['lname']} {data['fname']} {data['och']}")
        sf(11)
        c.drawString(50, height - 95, "Выполните задания для навыков, которые ещё не освоены:")

        y = height - 130

        for task_type in sorted(by_task.keys()):
            skills_list = by_task[task_type]

            if y < 200:
                c.showPage()
                y = height - 50

            sf(14)
            c.drawString(50, y, f"Задание {task_type}")
            y -= 22

            sf(10)
            c.drawString(50, y, "Навыки:")
            y -= 16
            for sk in skills_list:
                if y < 100:
                    c.showPage()
                    y = height - 50
                c.drawString(65, y, f"— {sk['skill_name']}")
                y -= 16
            y -= 14

            task_dir = os.path.join(self.filepath, str(task_type))
            img_path = None
            if os.path.isdir(task_dir):
                images = []
                for ext in ("*.jpg", "*.jpeg", "*.png"):
                    images.extend(glob.glob(os.path.join(task_dir, ext)))
                if images:
                    primary = os.path.join(task_dir, f"{task_type}_1.jpg")
                    if os.path.exists(primary):
                        img_path = primary
                    else:
                        images.sort()
                        img_path = images[0]

            if img_path:
                try:
                    pil_img = Image.open(img_path)
                    iw, ih = pil_img.size
                    aspect = ih / iw
                    draw_w = min(450, width - 100)
                    draw_h = draw_w * aspect
                    if draw_h > height - 200:
                        draw_h = height - 200
                        draw_w = draw_h / aspect if aspect > 0 else draw_w

                    if y - draw_h < 100:
                        c.showPage()
                        y = height - 50
                        sf(14)
                        c.drawString(50, y, f"Задание {task_type} (продолжение)")
                        y -= 30

                    c.drawImage(img_path, 50, y - draw_h, width=draw_w, height=draw_h)
                    y -= draw_h + 30
                except Exception:
                    pass

            sf(12)
            c.drawString(50, y, "Ответ: _____________________________________________")
            y -= 40

        c.save()
        os.startfile(pdf_path)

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

