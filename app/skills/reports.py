"""Auto-split from start.py (classes: SkillReports)."""

from app._deps import *  # noqa: F401,F403
from app.ui.theme import Theme
from app import _state

from app.core.utils import Utils


class SkillReports:
    """Управление отчётами по навыкам учеников."""

    STATUS_BG = {"Освоен": "#d1fae5", "В процессе": "#fef3c7", "Не начат": "#fee2e2"}
    STATUS_FG = {"Освоен": "#065f46", "В процессе": "#92400e", "Не начат": "#991b1b"}

    def __init__(self, filepath: str):
        """Инициализация менеджера отчётов."""
        self.filepath = filepath
        self.db_path = os.path.join(filepath, "database.db")
        self.txt_path = os.path.join(filepath, "ucheniki.txt")

    def _read_ucheniki(self, txt_path: str) -> list:
        """Чтение данных об учениках из файла."""
        result = []
        for enc in ("cp1251", "utf-8", "utf-8-sig"):
            try:
                with open(txt_path, "r", encoding=enc) as f:
                    lines = f.readlines()
                break
            except (UnicodeDecodeError, FileNotFoundError):
                continue
        else:
            return result

        for line in lines:
            line = line.strip()
            if not line:
                continue
            parts = line.split("\t")
            if len(parts) < 7:
                continue
            try:
                result.append(
                    {
                        "klass": parts[0].strip(),
                        "lname": parts[1].strip(),
                        "fname": parts[2].strip(),
                        "och": parts[3].strip(),
                        "avg": float(parts[4].replace(",", ".")),
                        "level": int(parts[5]),
                        "id": int(parts[6]),
                    }
                )
            except (ValueError, IndexError):
                continue
        return result

    def _read_classes(self, txt_path: str) -> dict:
        """Группировка учеников по классам и фамилиям."""
        classes = {}
        for s in self._read_ucheniki(txt_path):
            kl = s["klass"]
            ln = s["lname"]
            if kl not in classes:
                classes[kl] = {}
            if ln not in classes[kl]:
                classes[kl][ln] = []
            classes[kl][ln].append((s["fname"], s["och"], s["id"]))
        return classes

    def sync_ucheniki_to_db(self, txt_path: str, db_path: str) -> tuple:
        """Синхронизация ucheniki.txt с базой данных."""
        students = self._read_ucheniki(txt_path)
        if not students:
            return 0, 0

        conn = sqlite3.connect(db_path)
        c = conn.cursor()

        c.execute("""
			CREATE TABLE IF NOT EXISTS students (
				id     INTEGER PRIMARY KEY AUTOINCREMENT,
				lname  TEXT NOT NULL,
				fname  TEXT NOT NULL,
				och    TEXT,
				avg    REAL    DEFAULT 0.0,
				level  INTEGER DEFAULT 0,
				skills TEXT    DEFAULT '{}'
			)
		""")


        c.execute("""
            CREATE TABLE IF NOT EXISTS test_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                class TEXT NOT NULL,
                lname TEXT NOT NULL,
                fname TEXT NOT NULL,
                och TEXT,
                test_date TEXT NOT NULL,
                variant_number TEXT,
                total_score INTEGER DEFAULT 0,
                grade INTEGER DEFAULT 0,
                skills TEXT DEFAULT '{}',
                FOREIGN KEY (student_id) REFERENCES students(id)
            )
        """)

        conn.commit()

        inserted = updated = 0
        for s in students:
            c.execute("SELECT id FROM students WHERE id = ?", (s["id"],))
            if c.fetchone():
                c.execute(
                    "UPDATE students SET lname=?, fname=?, och=?, avg=?, level=? WHERE id=?",
                    (s["lname"], s["fname"], s["och"], s["avg"], s["level"], s["id"]),
                )
                updated += 1
            else:
                c.execute(
                    "INSERT INTO students (id, lname, fname, och, avg, level, skills) "
                    "VALUES (?, ?, ?, ?, ?, ?, '{}')",
                    (s["id"], s["lname"], s["fname"], s["och"], s["avg"], s["level"]),
                )
                inserted += 1

        conn.commit()
        conn.close()
        return inserted, updated

    def auto_sync_on_start(self, filepath: str):
        """Автоматическая синхронизация при запуске."""
        try:
            self.sync_ucheniki_to_db(
                os.path.join(filepath, "ucheniki.txt"),
                os.path.join(filepath, "database.db"),
            )
        except Exception as e:
            print(f"[skill_report] auto_sync: {e}")

    def sync_and_notify(self, filepath: str, parent=None):
        """Синхронизация с уведомлением пользователя."""
        try:
            ins, upd = self.sync_ucheniki_to_db(
                os.path.join(filepath, "ucheniki.txt"),
                os.path.join(filepath, "database.db"),
            )
            messagebox.showinfo(
                "Синхронизация завершена",
                f"Добавлено новых учеников: {ins}\nОбновлено записей: {upd}",
                parent=parent,
            )
        except Exception as e:
            messagebox.showerror("Ошибка синхронизации", str(e), parent=parent)

    def _get_report_data(self, student_id: int, db_path: str):
        """Получение данных о навыках ученика."""
        conn = sqlite3.connect(db_path)
        c = conn.cursor()

        c.execute(
            "SELECT id, lname, fname, och, avg, level, skills FROM students WHERE id=?",
            (student_id,),
        )
        row = c.fetchone()
        if not row:
            conn.close()
            return None

        sid, lname, fname, och, avg, level, skills_json = row
        try:
            raw_skills = json.loads(skills_json or "{}")
        except json.JSONDecodeError:
            raw_skills = {}

        c.execute("SELECT skill_id, skill_name, task_type, priority FROM skills")
        meta = {
            str(r[0]): {"skill_name": r[1], "task_type": r[2], "priority": r[3]}
            for r in c.fetchall()
        }
        conn.close()

        enriched = {}
        for sk_id, val in raw_skills.items():
            val = float(val)
            m = meta.get(
                str(sk_id),
                {"skill_name": f"Навык {sk_id}", "task_type": 0, "priority": "средний"},
            )
            status = (
                "Освоен"
                if val >= 0.85
                else ("В процессе" if val >= 0.4 else "Не начат")
            )
            enriched[str(sk_id)] = {
                "value": val,
                "percent": round(val * 100, 1),
                "status": status,
                **m,
            }

        for sk_id, m in meta.items():
            if sk_id not in enriched:
                enriched[sk_id] = {
                    "value": 0.0,
                    "percent": 0.0,
                    "status": "Не начат",
                    **m,
                }

        return {
            "id": sid,
            "lname": lname,
            "fname": fname,
            "och": och,
            "avg": avg,
            "level": level,
            "skills": enriched,
        }

    def _on_mouse_wheel(self, event, canvas):
        """Прокрутка контента колесом мыши."""
        canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _show_graphs(self, parent, data: dict):
        """Отображение графиков навыков."""
        gwin = tk.Toplevel(parent)
        gwin.title(f"Графики навыков: {data['lname']} {data['fname']}")
        gwin.geometry("850x800")

        tasks = {}
        for sk in data["skills"].values():
            t_type = sk["task_type"]
            if t_type not in tasks:
                tasks[t_type] = []
            tasks[t_type].append(sk)

        canvas_frame = tk.Frame(gwin)
        canvas_frame.pack(fill="both", expand=True)

        main_canvas = tk.Canvas(canvas_frame, bg="#f1f5f9", highlightthickness=0)
        scrollbar = ttk.Scrollbar(
            canvas_frame, orient="vertical", command=main_canvas.yview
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

        gwin.bind_all("<MouseWheel>", lambda e: self._on_mouse_wheel(e, main_canvas))

        sorted_task_types = sorted(tasks.keys())

        for t_type in sorted_task_types:
            skills_list = sorted(tasks[t_type], key=lambda x: x["skill_name"])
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

    def _sort_tree(self, tree, col, descending):
        """Сортировка данных в таблице."""
        data = [(tree.set(k, col), k) for k in tree.get_children("")]
        try:
            if "%" in data[0][0]:
                data.sort(key=lambda x: float(x[0].rstrip("%")), reverse=descending)
            else:
                data.sort(reverse=descending)
        except (ValueError, IndexError):
            data.sort(reverse=descending)
        for i, (_, k) in enumerate(data):
            tree.move(k, "", i)
        tree.heading(col, command=lambda: self._sort_tree(tree, col, not descending))

    def _show_report_window(self, parent, data: dict):
        """Отображение окна отчёта по навыкам."""
        win = tk.Toplevel(parent)
        win.title(f"Навыки — {data['lname']} {data['fname']}")
        win.geometry("950x700")
        win.configure(bg=Theme.BG_BASE)

        hdr = tk.Frame(win, bg="#1e293b")
        hdr.pack(fill="x")
        tk.Label(
            hdr,
            text=f"  {data['lname']} {data['fname']} {data['och']}",
            bg="#1e293b",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 13, "bold"),
            anchor="w",
        ).pack(side="left", pady=10)

        btn_graph = tk.Button(
            hdr,
            text="Графики по заданиям",
            bg=Theme.PRIMARY,
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            relief="flat",
            padx=15,
            cursor="hand2",
            command=lambda: self._show_graphs(win, data),
        )
        btn_graph.pack(side="right", padx=20, pady=10)

        fbar = tk.Frame(win, bg="#f1f5f9", pady=8)
        fbar.pack(fill="x")

        tk.Label(fbar, text="  Задание:", bg="#f1f5f9", font=(Theme.FONT_FAMILY_UI, 9)).pack(
            side="left"
        )
        task_types = sorted({v["task_type"] for v in data["skills"].values()})
        task_var = tk.StringVar(value="Все")
        ttk.Combobox(
            fbar,
            textvariable=task_var,
            values=["Все"] + [str(t) for t in task_types],
            state="readonly",
            width=8,
        ).pack(side="left", padx=5)

        tk.Label(fbar, text="Статус:", bg="#f1f5f9", font=(Theme.FONT_FAMILY_UI, 9)).pack(
            side="left", padx=(15, 0)
        )
        status_var = tk.StringVar(value="Все")
        ttk.Combobox(
            fbar,
            textvariable=status_var,
            values=["Все", "Освоен", "В процессе", "Не начат"],
            state="readonly",
            width=12,
        ).pack(side="left", padx=5)

        tf = tk.Frame(win)
        tf.pack(fill="both", expand=True, padx=10, pady=6)

        cols = ("task_type", "skill_name", "priority", "percent", "status")
        hdrs = ("Задание", "Навык", "Приоритет", "Прогресс", "Статус")
        widths = (70, 400, 100, 90, 120)

        tree = ttk.Treeview(tf, columns=cols, show="headings")
        for col, h, w in zip(cols, hdrs, widths):
            tree.heading(
                col, text=h, command=lambda c=col: self._sort_tree(tree, c, False)
            )
            tree.column(col, width=w, anchor="w" if col == "skill_name" else "center")

        vsb = ttk.Scrollbar(tf, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)

        for status, bg in self.STATUS_BG.items():
            tree.tag_configure(status, background=bg, foreground=self.STATUS_FG[status])

        summary_var = tk.StringVar()
        tk.Label(
            win,
            textvariable=summary_var,
            bg=Theme.BG_BASE,
            font=(Theme.FONT_FAMILY_UI, 10),
            fg="#475569",
        ).pack(pady=5)

        def populate(*_):
            """Populate."""
            tree.delete(*tree.get_children())
            tf_val = task_var.get()
            sf_val = status_var.get()
            for _, sk in sorted(
                data["skills"].items(),
                key=lambda x: (x[1]["task_type"], x[1]["skill_name"]),
            ):
                if tf_val != "Все" and str(sk["task_type"]) != tf_val:
                    continue
                if sf_val != "Все" and sk["status"] != sf_val:
                    continue
                tree.insert(
                    "",
                    "end",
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
            summary_var.set(
                f"Показано: {len(tree.get_children())} из {total}   |   Освоено: {mastered}   В процессе: {inprog}   Не начато: {total - mastered - inprog}"
            )

        task_var.trace_add("write", populate)
        status_var.trace_add("write", populate)
        populate()

    def show_skill_report(self, parent):
        """Запуск интерфейса выбора ученика для отчёта."""
        if not os.path.exists(self.db_path) or not os.path.exists(self.txt_path):
            messagebox.showerror(
                "Ошибка", "Файлы данных (database.db или ucheniki.txt) не найдены."
            )
            return

        classes = self._read_classes(self.txt_path)
        if not classes:
            messagebox.showinfo("Нет данных", "ucheniki.txt пуст или формат неверный.")
            return

        win = tk.Toplevel(parent)
        win.title("Выбор ученика")
        win.geometry("280x420")
        win.resizable(False, False)

        tk.Label(win, text="Анализ навыков", font=(Theme.FONT_FAMILY_UI, 12, "bold")).pack(
            pady=(15, 5)
        )

        tk.Label(win, text="Класс:").pack()
        class_cb = ttk.Combobox(
            win, values=sorted(classes.keys()), state="readonly", font=(Theme.FONT_FAMILY_UI, 10)
        )
        class_cb.pack(pady=3)

        tk.Label(win, text="Фамилия:").pack()
        surname_cb = ttk.Combobox(win, state="readonly", font=(Theme.FONT_FAMILY_UI, 10))
        surname_cb.pack(pady=3)

        tk.Label(win, text="Имя:").pack()
        name_cb = ttk.Combobox(win, state="readonly", font=(Theme.FONT_FAMILY_UI, 10))
        name_cb.pack(pady=3)

        tk.Label(win, text="Отчество:").pack()
        patr_cb = ttk.Combobox(win, state="readonly", font=(Theme.FONT_FAMILY_UI, 10))
        patr_cb.pack(pady=3)

        def update_surnames(e=None):
            """Обновляет surnames."""
            kl = class_cb.get()
            surnames = sorted(classes.get(kl, {}).keys())
            surname_cb["values"] = surnames
            surname_cb.set("")
            name_cb.set("")
            patr_cb.set("")

        def update_names(e=None):
            """Обновляет names."""
            kl = class_cb.get()
            ln = surname_cb.get()
            names = sorted(set(e[0] for e in classes.get(kl, {}).get(ln, [])))
            name_cb["values"] = names
            name_cb.set("")
            patr_cb.set("")

        def update_patrs(e=None):
            """Обновляет patrs."""
            kl = class_cb.get()
            ln = surname_cb.get()
            fn = name_cb.get()
            patrs = sorted(
                set(e[1] for e in classes.get(kl, {}).get(ln, []) if e[0] == fn)
            )
            patr_cb["values"] = patrs
            patr_cb.set("")

        class_cb.bind("<<ComboboxSelected>>", update_surnames)
        surname_cb.bind("<<ComboboxSelected>>", update_names)
        name_cb.bind("<<ComboboxSelected>>", update_patrs)

        def open_report():
            """Открывает report."""
            kl, ln, fn, oc = (
                class_cb.get(),
                surname_cb.get(),
                name_cb.get(),
                patr_cb.get(),
            )
            if not all([kl, ln, fn, oc]):
                messagebox.showwarning(
                    "Внимание", "Выберите ученика полностью.", parent=win
                )
                return

            entries = classes.get(kl, {}).get(ln, [])
            student_id = next(
                (eid for efn, eoc, eid in entries if efn == fn and eoc == oc), None
            )

            data = self._get_report_data(student_id, self.db_path)
            if data:
                win.destroy()
                self._show_report_window(parent, data)
            else:
                messagebox.showerror(
                    "Ошибка",
                    "ID ученика не найден в БД.",
                    parent=win,
                )

        ttk.Button(win, text="Показать отчёт", command=open_report).pack(pady=20)

