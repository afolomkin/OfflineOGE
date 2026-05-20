"""Auto-split from start.py (classes: TaskListWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils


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
        self.window.geometry("1000x900")
        self.window.transient(parent)
        Utils.safe_grab_set(self.window)

        self.window.geometry(
            f"+{parent.winfo_screenwidth() // 2 - 450}+{parent.winfo_screenheight() // 2 - 350}"
        )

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
        self.count_label.pack(side="right", padx=(0, 20), pady=15)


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
        """Загрузка списка заданий из базы данных."""
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()


            c.execute(
                """
                SELECT DISTINCT ts.task_id
                FROM task_skills ts
                WHERE ts.skill_id = ?
                ORDER BY ts.task_id
            """,
                (self.skill_id,),
            )

            self.tasks = [row[0] for row in c.fetchall()]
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
        """Отображение списка заданий с изображениями."""
        for widget in self.scrollable_frame.winfo_children():
            widget.destroy()


        num_columns = 1


        row_num = 0
        col_num = 0

        for idx, task_id in enumerate(self.tasks):


            task_path = os.path.join(self.filepath, task_id)


            task_container = tk.Frame(
                self.scrollable_frame,
                bg="white",
                relief="ridge",
                bd=1,
                highlightthickness=1,
                highlightbackground="#e2e8f0",
            )
            task_container.grid(
                row=row_num, column=col_num, padx=5, pady=5, sticky="nsew"
            )


            try:
                if os.path.isfile(task_path):
                    img = Image.open(task_path)


                    max_width = 800
                    max_height = 1000
                    img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)


                    photo = ImageTk.PhotoImage(img, master=task_container)


                    img_label = tk.Label(
                        task_container,
                        image=photo,
                        bg="white",
                    )
                    img_label.image = (
                        photo
                    )
                    img_label.pack(padx=5, pady=5)
                else:

                    tk.Label(
                        task_container,
                        text="❌ Файл не найден",
                        bg="white",
                        fg=Theme.DANGER,
                        font=(Theme.FONT_FAMILY_UI, 10),
                    ).pack(padx=10, pady=20)
            except Exception as e:
                error_msg = f"⚠️ {type(e).__name__}\n{str(e)[:30]}"
                tk.Label(
                    task_container,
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
                task_container,
                text=task_id,
                bg="white",
                fg="#334155",
                font=(Theme.FONT_FAMILY_UI, 11),
                wraplength=900,
            ).pack(padx=5, pady=(0, 10))


            col_num += 1
            if col_num >= num_columns:
                col_num = 0
                row_num += 1


        for col in range(num_columns):
            self.scrollable_frame.grid_columnconfigure(col, weight=1)

