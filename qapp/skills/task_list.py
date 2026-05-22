"""Auto-split from start.py (classes: TaskListWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from qapp.editors.old_tk_dialogs import show_add_task_dialog


class TaskListWindow:
    """Окно для просмотра всех заданий выбранного типа (task_type)."""

    def __init__(self, parent, skill_id, task_type, skill_name):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.skill_id = skill_id
        self.task_type = task_type
        self.skill_name = skill_name
        self.filepath = _state.filepath
        self.db_path = os.path.join(_state.filepath, "database.db")
        self.tasks = []

        self.window = Toplevel(parent)
        self.window.title(f"Задания навыка: {skill_name}")
        self.window.transient(parent)
        Utils.safe_grab_set(self.window)
        Utils.maximize_window(self.window)

        self._create_widgets()
        self._load_tasks()

    def _create_widgets(self):
        """Создание виджетов окна."""
        header_frame = tk.Frame(self.window, bg="#475569", height=60)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)

        tk.Label(
            header_frame,
            text=f"Навык: {self.skill_name} (ID: {self.skill_id})",
            bg="#475569",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 16, "bold"),
        ).pack(side="left", padx=20, pady=15)

        tk.Label(
            header_frame,
            text=f"Всего заданий: ",
            bg="#475569",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 12),
        ).pack(side="right", padx=(0, 5), pady=15)

        self.count_label = tk.Label(
            header_frame,
            text="0",
            bg="#475569",
            fg="#60a5fa",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
        )
        self.count_label.pack(side="right", padx=(0, 5), pady=15)


        tk.Button(
            header_frame,
            text="Добавить задание",
            command=self._open_add_task,
            bg="#34d399",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            relief="flat",
            padx=12,
            cursor="hand2",
        ).pack(side="right", padx=(0, 20), pady=10)


        self.container = tk.Frame(self.window, bg=Theme.BG_BASE)
        self.container.pack(fill="both", expand=True, padx=10, pady=10)


        self.canvas = tk.Canvas(self.container, bg=Theme.BG_BASE, highlightthickness=0)
        scrollbar = ttk.Scrollbar(
            self.container, orient="vertical", command=self.canvas.yview
        )
        self.scrollable_frame = tk.Frame(self.canvas, bg=Theme.BG_BASE)

        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )

        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)

        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        def _on_mousewheel(event):
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        self.canvas.bind("<MouseWheel>", _on_mousewheel)
        self.container.bind("<MouseWheel>", _on_mousewheel)

    def _load_tasks(self):
        """Загрузка списка заданий из базы данных с доп. информацией."""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            c = conn.cursor()


            c.execute(
                """
                SELECT DISTINCT ts.task_id, t.level, t.answer
                FROM task_skills ts
                LEFT JOIN tasks t ON ts.task_id = t.image_path
                WHERE ts.skill_id = ?
                ORDER BY ts.task_id
            """,
                (self.skill_id,),
            )

            task_rows = c.fetchall()
            self.tasks = []


            for row in task_rows:
                task_id = row["task_id"]
                level = row["level"] if row["level"] is not None else 0
                answer = row["answer"] if row["answer"] else ""


                c.execute(
                    """
                    SELECT s.skill_id, s.skill_name, s.task_type
                    FROM skills s
                    JOIN task_skills ts ON s.skill_id = ts.skill_id
                    WHERE ts.task_id = ?
                    ORDER BY s.skill_id
                """,
                    (task_id,),
                )
                skills = [{"id": r["skill_id"], "name": r["skill_name"], "type": r["task_type"]} for r in c.fetchall()]


                self.tasks.append({
                    "task_id": task_id,
                    "level": level,
                    "answer": answer,
                    "skills": skills,
                })

            conn.close()

            self.count_label.config(text=str(len(self.tasks)))

            if not self.tasks:
                tk.Label(
                    self.scrollable_frame,
                    text="Нет заданий этого типа",
                    bg=Theme.BG_BASE,
                    fg=Theme.DANGER,
                    font=(Theme.FONT_FAMILY_UI, 14),
                ).pack(pady=50)
                return


            self._display_tasks()

        except Exception as e:
            tk.Label(
                self.scrollable_frame,
                text=f"Ошибка загрузки данных: {e}",
                bg=Theme.BG_BASE,
                fg=Theme.DANGER,
                font=(Theme.FONT_FAMILY_UI, 12),
            ).pack(pady=50)
            import traceback

            traceback.print_exc()

    def _display_tasks(self):
        """Отображение списка заданий с изображениями и карточкой сводки."""
        for widget in self.scrollable_frame.winfo_children():
            widget.destroy()


        for idx, task in enumerate(self.tasks):
            task_id = task["task_id"]
            task_path = os.path.join(self.filepath, task_id)


            task_container = tk.Frame(
                self.scrollable_frame,
                bg="white",
                relief="ridge",
                bd=1,
                highlightthickness=1,
                highlightbackground="#e2e8f0",
            )
            task_container.pack(fill="x", padx=5, pady=5)


            inner = tk.Frame(task_container, bg="white")
            inner.pack(fill="x", padx=5, pady=5)


            left_frame = tk.Frame(inner, bg="white")
            left_frame.pack(side="left", fill="both", expand=True)


            try:
                if os.path.isfile(task_path):
                    img = Image.open(task_path)


                    max_width = 800
                    max_height = 1000
                    img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)


                    photo = ImageTk.PhotoImage(img, master=left_frame)


                    img_label = tk.Label(
                        left_frame,
                        image=photo,
                        bg="white",
                    )
                    img_label.image = photo
                    img_label.pack(padx=5, pady=5)
                else:
                    tk.Label(
                        left_frame,
                        text="❌ Файл не найден",
                        bg="white",
                        fg=Theme.DANGER,
                        font=(Theme.FONT_FAMILY_UI, 10),
                    ).pack(padx=10, pady=20)
            except Exception as e:
                error_msg = f"⚠️ {type(e).__name__}\n{str(e)[:30]}"
                tk.Label(
                    left_frame,
                    text=error_msg,
                    bg="white",
                    fg="#f59e0b",
                    font=(Theme.FONT_FAMILY_UI, 8),
                    justify="center",
                ).pack(padx=10, pady=20)
                print(f"Ошибка загрузки {task_path}: {e}")
                import traceback
                traceback.print_exc()


            tk.Label(
                left_frame,
                text=task_id,
                bg="white",
                fg="#334155",
                font=(Theme.FONT_FAMILY_UI, 11),
                wraplength=900,
            ).pack(padx=5, pady=(0, 10))


            right_card = tk.Frame(inner, bg="#f8fafc", relief="solid", bd=1, highlightbackground="#cbd5e1", highlightthickness=1, width=280)
            right_card.pack(side="right", fill="x", padx=(10, 0), pady=5, anchor="n")


            content = tk.Frame(right_card, bg="#f8fafc")
            content.pack(fill="both", expand=True, padx=8, pady=6)


            def _add_row(parent, label, value):
                row = tk.Frame(parent, bg="#f8fafc")
                row.pack(fill="x", pady=(0, 2))
                tk.Label(row, text=label, bg="#f8fafc", fg="#64748b", font=(Theme.FONT_FAMILY_UI, 10, "bold"), width=8, anchor="w").pack(side="left")
                tk.Label(row, text=value, bg="#f8fafc", fg="#334155", font=(Theme.FONT_FAMILY_UI, 10), wraplength=180, justify="left").pack(side="left", padx=(3, 0))


            _add_row(content, "Уровень:", str(task["level"]))
            _add_row(content, "Ответ:", task["answer"] if task["answer"] else "—")


            tk.Frame(content, bg="#e2e8f0", height=1).pack(fill="x", pady=(1, 3))


            tk.Label(content, text="Навыки:", bg="#f8fafc", fg="#64748b", font=(Theme.FONT_FAMILY_UI, 10, "bold"), anchor="w").pack(fill="x")

            if task["skills"]:
                for s in task["skills"]:
                    tk.Label(content, text=f"• {s['name']}", bg="#f8fafc", fg="#334155", font=(Theme.FONT_FAMILY_UI, 9), wraplength=250, anchor="w", justify="left").pack(fill="x", padx=(3, 0))
            else:
                tk.Label(content, text="Нет навыков", bg="#f8fafc", fg="#94a3b8", font=(Theme.FONT_FAMILY_UI, 9, "italic")).pack(fill="x", padx=(3, 0))

    def _open_add_task(self):
        show_add_task_dialog(task_type=self.task_type, skill_id=self.skill_id, on_save_callback=self._load_tasks)

