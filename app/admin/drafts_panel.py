"""Встраиваемая панель для выбора и просмотра вариантов с сохранёнными черновиками."""

from app._deps import *  # noqa: F401,F403
from app import _state
from app.ui.theme import Theme
from app.core import drafts_repo
from app.core import test_history_repo


class DraftsListPanel:
    """Панель списка вариантов с черновиками решений для панели администратора."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.all_sessions = []
        self._sort_directions = {}

        self._build_ui()
        self._load_data()

    def _build_ui(self):
        # 1. Верхняя панель заголовка
        top_bar = tk.Frame(self.parent, bg=Theme.SIDEBAR, height=52)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)

        tk.Label(
            top_bar,
            text="📝 Черновики решений учеников",
            bg=Theme.SIDEBAR,
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 13, "bold"),
        ).pack(side="left", padx=20, pady=10)

        ctk.CTkButton(
            top_bar,
            text="🔄 Обновить список",
            command=self._load_data,
            width=140,
            height=32,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11, weight="bold"),
            fg_color=Theme.PRIMARY,
            hover_color=Theme.PRIMARY_HOVER,
            corner_radius=6,
        ).pack(side="right", padx=(10, 16), pady=10)

        # 2. Карточка быстрых фильтров и действий
        filter_card = tk.Frame(self.parent, bg=Theme.BG_PANEL, bd=1, relief="solid", highlightbackground=Theme.BORDER, highlightthickness=1)
        filter_card.pack(fill="x", padx=12, pady=(10, 6))

        inner = tk.Frame(filter_card, bg=Theme.BG_PANEL)
        inner.pack(fill="x", padx=12, pady=10)

        tk.Label(inner, text="Класс:", bg=Theme.BG_PANEL, fg=Theme.TEXT_SECONDARY, font=(Theme.FONT_FAMILY_UI, 10, "bold")).pack(side="left", padx=(0, 6))
        self.class_var = StringVar(value="Все")
        self.class_cb = ttk.Combobox(inner, textvariable=self.class_var, state="readonly", width=10)
        self.class_cb.pack(side="left", padx=(0, 16))

        tk.Label(inner, text="Поиск по ученику:", bg=Theme.BG_PANEL, fg=Theme.TEXT_SECONDARY, font=(Theme.FONT_FAMILY_UI, 10, "bold")).pack(side="left", padx=(0, 6))
        self.search_var = StringVar()
        self.search_entry = ttk.Entry(inner, textvariable=self.search_var, width=22)
        self.search_entry.pack(side="left", padx=(0, 16))

        ctk.CTkButton(
            inner,
            text="🗑 Удалить черновик",
            command=self._delete_selected_draft,
            width=150,
            height=32,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11, weight="bold"),
            fg_color="#EF4444",
            hover_color="#DC2626",
            corner_radius=6,
        ).pack(side="right", padx=(4, 8))

        ctk.CTkButton(
            inner,
            text="👁 Посмотреть решение",
            command=self._open_selected_draft,
            width=180,
            height=32,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11, weight="bold"),
            fg_color="#10B981",
            hover_color="#059669",
            corner_radius=6,
        ).pack(side="right", padx=4)

        self.class_var.trace_add("write", lambda *_: self._populate_tree())
        self.search_var.trace_add("write", lambda *_: self._populate_tree())

        # 3. Таблица найденных вариантов с черновиками
        tree_card = tk.Frame(self.parent, bg=Theme.BG_PANEL, bd=1, relief="solid", highlightbackground=Theme.BORDER, highlightthickness=1)
        tree_card.pack(fill="both", expand=True, padx=12, pady=(2, 6))

        cols = ("date", "klass", "student", "variant", "drafts_count")
        hdrs = ("Дата сдачи", "Класс", "Ученик", "Номер варианта", "Черновики к заданиям")
        widths = (150, 90, 320, 130, 180)

        style = ttk.Style()
        style.configure(
            "Drafts.Treeview",
            rowheight=34,
            font=(Theme.FONT_FAMILY_UI, 11),
            background=Theme.BG_PANEL,
            fieldbackground=Theme.BG_PANEL,
            foreground=Theme.TEXT_PRIMARY,
            borderwidth=0,
        )
        style.configure(
            "Drafts.Treeview.Heading",
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            background="#2563EB",
            foreground="white",
            relief="flat",
            borderwidth=0,
            padding=(6, 6),
        )

        self.tree = ttk.Treeview(tree_card, columns=cols, show="headings", style="Drafts.Treeview", selectmode="browse")
        for col, h, w in zip(cols, hdrs, widths):
            self.tree.heading(col, text=h)
            self.tree.column(col, width=w, anchor="w" if col == "student" else "center")

        vsb = ttk.Scrollbar(tree_card, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        self.tree.bind("<Double-Button-1>", lambda e: self._open_selected_draft())

        # 4. Статусная строка
        self.status_lbl = tk.Label(
            self.parent,
            text="",
            bg=Theme.BG_BASE,
            font=(Theme.FONT_FAMILY_UI, 10),
            fg=Theme.TEXT_SECONDARY,
        )
        self.status_lbl.pack(pady=(2, 4))

    def _load_data(self):
        """Загрузка списка тестов с черновиками из drafts.db."""
        self.all_sessions = drafts_repo.get_all_test_sessions_with_drafts(self.filepath)
        
        # Обновляем список классов в фильтре
        klasses = sorted({s["klass"] for s in self.all_sessions if s.get("klass")})
        self.class_cb["values"] = ["Все"] + klasses
        if not self.class_var.get() or self.class_var.get() not in self.class_cb["values"]:
            self.class_var.set("Все")

        self._populate_tree()

    def _populate_tree(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        filter_kl = self.class_var.get()
        search_q = self.search_var.get().strip().lower()

        visible_count = 0
        for idx, s in enumerate(self.all_sessions):
            kl = s.get("klass", "")
            fio = s.get("student_name", "")
            if filter_kl != "Все" and kl != filter_kl:
                continue
            if search_q and search_q not in fio.lower():
                continue

            cnt = s.get("drafts_count", 0)
            cnt_text = f"✏ {cnt} из 10 заданий"

            self.tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    s.get("test_date", "—"),
                    kl,
                    fio,
                    f"Вариант №{s.get('variant_num', '—')}",
                    cnt_text,
                ),
            )
            visible_count += 1

        self.status_lbl.config(
            text=f"Всего вариантов с черновиками: {len(self.all_sessions)} | Отобрано: {visible_count}"
        )

    def _open_selected_draft(self):
        """Открытие режима просмотра решения для выбранного теста."""
        selected = self.tree.focus()
        if not selected:
            messagebox.showinfo("Выбор варианта", "Пожалуйста, выделите строку с вариантом в таблице.")
            return

        idx = int(selected)
        if idx < 0 or idx >= len(self.all_sessions):
            return

        session_info = dict(self.all_sessions[idx])

        # Подгружаем детализированные ответы и баллы из test_history если test_id известен
        test_id = session_info.get("test_id")
        if test_id:
            try:
                db_path = os.path.join(self.filepath, "database.db")
                conn = sqlite3.connect(db_path)
                cur = conn.cursor()
                cur.execute("SELECT tasks, total_score, grade FROM test_history WHERE id = ?", (test_id,))
                row = cur.fetchone()
                conn.close()
                if row and row[0]:
                    session_info["tasks"] = json.loads(row[0])
                    session_info["total_score"] = row[1]
                    session_info["grade"] = row[2]
            except Exception as ex:
                print(f"[DraftsListPanel] error loading tasks details: {ex}")

        # Tk-окно черновиков удалено: открываем Qt-версию через мост
        from app.ui_qt.bridge import app_bridge

        app_bridge.open_draft_review.emit(dict(session_info), 0)

    def _delete_selected_draft(self):
        """Удаление сохранённых черновиков для выбранного теста."""
        selected = self.tree.focus()
        if not selected:
            messagebox.showinfo("Выбор варианта", "Пожалуйста, выделите строку с вариантом в таблице.")
            return

        idx = int(selected)
        if idx < 0 or idx >= len(self.all_sessions):
            return

        session = self.all_sessions[idx]
        student_name = session.get("student_name", "Ученик")
        variant_num = session.get("variant_num", "—")
        test_id = session.get("test_id")

        if not messagebox.askyesno(
            "Удаление черновика",
            f"Вы уверены, что хотите удалить черновики решений для:\n\n"
            f"Ученик: {student_name}\n"
            f"Вариант №: {variant_num}?\n\n"
            f"(Результат тестирования в базе останется, удалятся только рукописные рисунки и черновики)",
        ):
            return

        target = test_id if test_id else variant_num
        drafts_repo.delete_drafts_for_test(self.filepath, target)
        self._load_data()

