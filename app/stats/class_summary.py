"""Auto-split from start.py (classes: ClassSummaryPanel)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.data_manager import DataManager
from app.ui.image_viewer import TaskImageSelector


class ClassSummaryPanel:
    """Встраиваемая панель статистики класса (работает внутри фрейма)."""

    def __init__(self, parent_frame):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.current_students_data = []
        self._setup_style()
        self._create_widgets()
        self._load_initial_data()

    def _setup_style(self):
        """Настройка стилей."""
        self.style = ttk.Style()
        _state.utils.setup_treeview_style(self.style)

    def _create_widgets(self):
        """Создание виджетов."""

        filter_frame = ttk.Frame(self.parent)
        filter_frame.pack(side=tk.TOP, fill=tk.X, padx=10, pady=10)

        ttk.Label(filter_frame, text="Класс:").grid(
            row=0, column=0, sticky=tk.W, padx=5
        )
        self.class_combobox = ttk.Combobox(
            filter_frame, values=_state.utils.load_class_list(), width=10, state="readonly"
        )
        self.class_combobox.grid(row=0, column=1, padx=5)
        if self.class_combobox["values"]:
            self.class_combobox.set(self.class_combobox["values"][0])

        ttk.Label(filter_frame, text="Период с:").grid(row=0, column=2, padx=5)


        today = datetime.now()
        first_day_of_month = today.replace(day=1)

        self.start_date_entry = DateEntry(
            filter_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start_date_entry.set_date(first_day_of_month.date())
        self.start_date_entry.grid(row=0, column=3, padx=5)

        ttk.Label(filter_frame, text="по:").grid(row=0, column=4, padx=5)
        self.end_date_entry = DateEntry(
            filter_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end_date_entry.set_date(today.date())
        self.end_date_entry.grid(row=0, column=5, padx=5)

        refresh_button = ttk.Button(
            filter_frame, text="Обновить", command=self._refresh_data
        )
        refresh_button.grid(row=0, column=6, padx=5)


        self.journal_btn = tk.Button(
            filter_frame,
            text="Открыть журнал",
            command=self._open_journal,
            bg="#4caf50",
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
            relief="flat",
            padx=10,
        )
        self.journal_btn.grid(row=0, column=7, padx=15)

        self.count_label = ttk.Label(
            filter_frame,
            text="Учеников: 0",
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            foreground="#555",
        )
        self.count_label.grid(row=0, column=9, padx=15)


        bot_frame = ttk.Frame(self.parent)
        bot_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=10)

        ttk.Button(bot_frame, text="CSV", command=self._export_csv).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(
            bot_frame,
            text="Сформировать вариант по проблемам",
            command=self._generate_variant_pdf,
        ).pack(side=tk.LEFT, padx=5)
        ttk.Button(
            bot_frame, text="Подбор варианта", command=self._generate_custom_variant_pdf
        ).pack(side=tk.LEFT, padx=5)


        main_paned = ttk.PanedWindow(self.parent, orient=tk.VERTICAL)
        main_paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        table_frame = ttk.Frame(main_paned)
        main_paned.add(table_frame, weight=5)

        columns = (
            "№",
            "Вариант",
            "ФИО",
            "Оценка",
            "Дата",
            "Зад.1",
            "Зад.2",
            "Зад.3",
            "Зад.4",
            "Зад.5",
            "Зад.6",
            "Зад.7",
            "Зад.8",
            "Зад.9",
            "Зад.10",
            "Сумма",
            "Теория",
        )

        self.tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            style="Stats.Treeview",
            height=15,
        )


        self.tree.column("№", width=40, anchor=tk.CENTER)
        self.tree.column("Вариант", width=80, anchor=tk.CENTER)
        self.tree.column("ФИО", width=250, anchor=tk.W)
        self.tree.column("Оценка", width=60, anchor=tk.CENTER)
        self.tree.column("Дата", width=90, anchor=tk.CENTER)
        self.tree.column("Сумма", width=60, anchor=tk.CENTER)
        self.tree.column("Теория", width=60, anchor=tk.CENTER)

        for col in columns:
            self.tree.heading(col, text=col)
            if col.startswith("Зад"):
                self.tree.column(col, width=50, anchor=tk.CENTER)


        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)


        self.tree.bind(
            "<MouseWheel>",
            lambda e: self.tree.yview_scroll(int(-1 * (e.delta / 120)), "units"),
        )


        self.chart_frame = ttk.Frame(main_paned)
        main_paned.add(self.chart_frame, weight=5)

        self.tree.bind("<Double-1>", self._on_tree_double_click)

    def _load_initial_data(self):
        """Загрузка начальных данных."""
        self._refresh_data()

    def _refresh_data(self):
        """Обновление данных."""
        selected_class = self.class_combobox.get().strip()
        if not selected_class:
            return

        try:
            start_date_str = self.start_date_entry.get()
            end_date_str = self.end_date_entry.get()
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror("Ошибка", "Некорректный формат даты")
            return


        filename = self.filepath + "/variant/statistic.txt"
        raw_data_list = []

        try:
            with open(filename, "r", encoding="cp1251", errors="ignore") as file:
                for line in file:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue

                    data = line.split("|")
                    if len(data) < 49:
                        continue

                    class_name = data[3].strip()
                    try:
                        student_date = datetime.strptime(
                            data[2].strip(), "%Y-%m-%d"
                        ).date()
                    except ValueError:
                        continue

                    if (
                        class_name == selected_class
                        and start_date <= student_date <= end_date
                    ):
                        fio = f"{data[4].strip()} {data[5].strip()} {data[6].strip()}"
                        grade = data[48].strip()
                        if not grade.isdigit():
                            grade = "0"

                        raw_data_list.append(
                            {
                                "fio": fio,
                                "date": student_date,
                                "grade": int(grade),
                                "variant": data[0].strip(),
                                "scores": [
                                    data[27 + i].strip() if len(data) > 27 + i else "0"
                                    for i in range(10)
                                ],
                                "total": data[37].strip() if len(data) > 37 else "0",
                                "images": [
                                    data[7 + i].strip() if len(data) > 7 + i else ""
                                    for i in range(10)
                                ],
                                "answers": [
                                    data[17 + i].strip() if len(data) > 17 + i else "-"
                                    for i in range(10)
                                ],
                                "theory_total": int(data[-1].strip())
                                if len(data) > 50 and data[-1].strip().isdigit()
                                else 0,
                            }
                        )
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка чтения данных: {e}")
            return


        for item in self.tree.get_children():
            self.tree.delete(item)

        if not raw_data_list:
            self.count_label.configure(text="Учеников: 0")
            return


        raw_data_list.sort(key=lambda x: (x["fio"], x["date"]))

        self.current_students_data = raw_data_list


        for idx, item in enumerate(raw_data_list, 1):
            values = (
                (
                    idx,
                    item["variant"],
                    item["fio"],
                    item["grade"],
                    item["date"].strftime("%Y-%m-%d"),
                )
                + tuple(item["scores"])
                + (
                    item["total"],
                    item["theory_total"],
                )
            )


            tag = "evenrow" if idx % 2 == 0 else "oddrow"
            item_id = self.tree.insert("", tk.END, values=values, tags=(tag,))


            if "0" in item["scores"]:
                self.tree.item(item_id, tags=(tag, "has_zero"))


        self.tree.tag_configure("oddrow", background="white")
        self.tree.tag_configure("evenrow", background="#f4f4f4")
        self.tree.tag_configure("has_zero", background="#fff0f0")

        self.count_label.configure(text=f"Учеников: {len(raw_data_list)}")


        self._update_chart()

    def _on_tree_double_click(self, event):
        """Обработка двойного клика - просмотр деталей."""
        selected_item = self.tree.selection()
        if not selected_item:
            return

        item_values = self.tree.item(selected_item[0])["values"]
        try:
            list_idx = int(item_values[0]) - 1
            student_info = self.current_students_data[list_idx]
        except Exception:
            return


        d_win = tk.Toplevel(self.parent)
        d_win.title(f"Работа: {student_info['fio']}")
        d_win.geometry("900x800")

        tk.Label(
            d_win,
            text=f"{student_info['fio']} | Вариант: {student_info['variant']} | Оценка: {student_info['grade']} | Теория: {student_info.get('theory_total', 0)}",
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
            bg="#4a90e2",
            fg="white",
            pady=10,
        ).pack(fill=tk.X)

        canvas = tk.Canvas(d_win)
        sb = ttk.Scrollbar(d_win, orient="vertical", command=canvas.yview)
        fr = ttk.Frame(canvas)

        fr.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=fr, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        d_win.refs = []
        for i in range(10):
            f = ttk.LabelFrame(fr, text=f"Задание {i + 1}", padding=5)
            f.pack(fill=tk.X, padx=10, pady=5)

            img_name = student_info["images"][i]
            path = os.path.join(self.filepath, str(i + 1), img_name)

            if os.path.exists(path):
                try:
                    im = Image.open(path)
                    im.thumbnail((600, 400))
                    tk_im = ImageTk.PhotoImage(im)
                    d_win.refs.append(tk_im)
                    tk.Label(f, image=tk_im).pack()
                except Exception:
                    pass

            ans = student_info["answers"][i]
            score = student_info["scores"][i]
            col = "green" if score == "1" else "red"
            tk.Label(
                f,
                text=f"Ответ: {ans} | Балл: {score}",
                fg=col,
                font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            ).pack()

        d_win.bind_all(
            "<MouseWheel>",
            lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"),
        )

    def _update_chart(self):
        """Обновление графика сумм баллов по заданиям."""

        for widget in self.chart_frame.winfo_children():
            widget.destroy()

        if not self.current_students_data:
            return


        scores = []
        for s in self.current_students_data:
            try:
                scores.append([int(x) for x in s["scores"]])
            except Exception:
                pass

        if not scores:
            return

        sums = np.sum(scores, axis=0)


        fig, ax = plt.subplots(figsize=(10, 2.5))
        bars = ax.bar(range(1, 11), sums, color="#4a90e2", alpha=0.8)
        ax.set_xticks(range(1, 11))
        ax.set_title("Сумма баллов по заданиям", fontsize=10)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)


        for bar in bars:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height(),
                str(int(bar.get_height())),
                ha="center",
                va="bottom",
                fontsize=8,
            )

        fig.tight_layout()
        cv = FigureCanvasTkAgg(fig, master=self.chart_frame)
        cv.draw()
        cv.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def _open_journal(self):
        """Открыть журнал класса."""
        selected_class = self.class_combobox.get().strip()
        if not selected_class:
            messagebox.showwarning("Внимание", "Выберите класс")
            return

        try:
            start_date = datetime.strptime(
                self.start_date_entry.get(), "%Y-%m-%d"
            ).date()
            end_date = datetime.strptime(self.end_date_entry.get(), "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror("Ошибка", "Некорректный формат даты")
            return


        raw_data_list = []
        filename = self.filepath + "/variant/statistic.txt"
        try:
            with open(filename, "r", encoding="cp1251", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    data = line.split("|")
                    if len(data) < 49:
                        continue
                    if data[3].strip() != selected_class:
                        continue
                    try:
                        student_date = datetime.strptime(
                            data[2].strip(), "%Y-%m-%d"
                        ).date()
                    except ValueError:
                        continue
                    if not (start_date <= student_date <= end_date):
                        continue

                    fio = f"{data[4].strip()} {data[5].strip()} {data[6].strip()}"
                    grade = data[48].strip()
                    if not grade.isdigit():
                        grade = "0"
                    raw_data_list.append(
                        {"fio": fio, "date": student_date, "grade": int(grade)}
                    )
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка чтения данных: {e}")
            return

        if not raw_data_list:
            messagebox.showinfo("Информация", "Нет данных за выбранный период")
            return


        lesson_day_of_week = None
        if "8" in selected_class:
            lesson_day_of_week = 4
        elif "9" in selected_class:
            lesson_day_of_week = 2

        journal_data = {}
        all_dates_objs = []
        curr_date = start_date
        while curr_date <= end_date:
            all_dates_objs.append(curr_date)
            curr_date += timedelta(days=1)


        try:
            uch_path = os.path.join(self.filepath, "ucheniki.txt")
            all_classes = {}
            if os.path.exists(uch_path):
                with open(uch_path, "r", encoding="cp1251") as file:
                    for line in file:
                        parts = line.strip().split("\t")
                        if len(parts) >= 6:
                            kl, ln, fn, oc = parts[0], parts[1], parts[2], parts[3]
                            if kl not in all_classes:
                                all_classes[kl] = {}
                            if ln not in all_classes[kl]:
                                all_classes[kl][ln] = []
                            all_classes[kl][ln].append((fn, oc))

            target_students = None
            if selected_class in all_classes:
                target_students = all_classes[selected_class]
            else:
                norm_cls = selected_class.replace(" ", "").lower()
                for key, val in all_classes.items():
                    if key.replace(" ", "").lower() == norm_cls:
                        target_students = val
                        break

            if target_students:
                for surname, details_list in target_students.items():
                    for name, patronymic in details_list:
                        full_name = f"{surname} {name} {patronymic}".strip()
                        journal_data[full_name] = {}
        except Exception as e:
            print(f"Ошибка чтения ucheniki.txt: {e}")


        for item in raw_data_list:
            fio = item["fio"]
            if fio not in journal_data:
                journal_data[fio] = {}
            if start_date <= item["date"] <= end_date:
                if item["date"] not in journal_data[fio]:
                    journal_data[fio][item["date"]] = []
                journal_data[fio][item["date"]].append(item["grade"])


        date_columns_map = {d: d.strftime("%d.%m") for d in all_dates_objs}
        sorted_columns_str = [date_columns_map[d] for d in all_dates_objs]

        j_win = tk.Toplevel(self.parent)
        j_win.title(
            f"Журнал: {selected_class} ({start_date.strftime('%d.%m')} - {end_date.strftime('%d.%m')})"
        )
        j_win.geometry("1100x600")
        j_win.configure(bg=Theme.BG_BASE)

        toolbar = tk.Frame(j_win, bg="#e1e1e1", height=40)
        toolbar.pack(fill=tk.X)

        tree_cont = tk.Frame(j_win)
        tree_cont.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        j_cols = ["fio"] + sorted_columns_str + ["avg"]
        j_style = ttk.Style()
        j_style.configure("Journal.Treeview", rowheight=30, font=(Theme.FONT_FAMILY_UI, 10))
        j_style.configure(
            "Journal.Treeview.Heading", font=(Theme.FONT_FAMILY_UI, 10, "bold"), background="#ddd"
        )

        j_tree = ttk.Treeview(
            tree_cont, columns=j_cols, show="headings", style="Journal.Treeview"
        )
        j_tree.heading("fio", text="Фамилия Имя Отчество")
        j_tree.column("fio", width=250, anchor=tk.W, minwidth=150)

        for d_obj in all_dates_objs:
            col_name = date_columns_map[d_obj]
            if lesson_day_of_week is not None and d_obj.weekday() == lesson_day_of_week:
                header_text = f"{col_name} *"
            else:
                header_text = col_name
            j_tree.heading(col_name, text=header_text)
            j_tree.column(col_name, width=60, anchor=tk.CENTER, minwidth=50)

        j_tree.heading("avg", text="Ср.")
        j_tree.column("avg", width=60, anchor=tk.CENTER, minwidth=50)

        vsb_j = ttk.Scrollbar(tree_cont, orient="vertical", command=j_tree.yview)
        hsb_j = ttk.Scrollbar(tree_cont, orient="horizontal", command=j_tree.xview)
        j_tree.configure(yscrollcommand=vsb_j.set, xscrollcommand=hsb_j.set)
        j_tree.grid(row=0, column=0, sticky="nsew")
        vsb_j.grid(row=0, column=1, sticky="ns")
        hsb_j.grid(row=1, column=0, sticky="ew")
        tree_cont.grid_rowconfigure(0, weight=1)
        tree_cont.grid_columnconfigure(0, weight=1)

        j_tree.tag_configure("oddrow", background=Theme.BG_PANEL)
        j_tree.tag_configure("evenrow", background="#f2f6fc")
        j_tree.tag_configure("few_grades", background="#ffcccb")

        sorted_students = sorted(journal_data.keys())
        for idx, student in enumerate(sorted_students):
            row_vals = [student]
            sum_grades = 0
            count_grades = 0
            for d_obj in all_dates_objs:
                grades = journal_data[student].get(d_obj, [])
                if grades:
                    row_vals.append(", ".join(map(str, grades)))
                    for g in grades:
                        try:
                            sum_grades += int(g)
                            count_grades += 1
                        except Exception:
                            pass
                else:
                    row_vals.append("")
            if count_grades > 0:
                row_vals.append(f"{sum_grades / count_grades:.2f}")
            else:
                row_vals.append("-")
            row_tag = "evenrow" if idx % 2 == 0 else "oddrow"
            j_tree.insert("", "end", values=row_vals, tags=(row_tag,))

        def save_journal_excel():
            """Сохраняет journal excel."""
            default_name = f"{selected_class}_{start_date.strftime('%d.%m')}-{end_date.strftime('%d.%m')}.xlsx"
            filename = filedialog.asksaveasfilename(
                defaultextension=".xlsx",
                filetypes=[("Excel files", "*.xlsx")],
                initialfile=default_name,
            )
            if not filename:
                return
            try:
                excel_data = []
                date_headers = [d.strftime("%d.%m") for d in all_dates_objs]
                for student in sorted_students:
                    row_dict = {"ФИО": student}
                    sum_grades, count_grades = 0, 0
                    for d_obj in all_dates_objs:
                        d_header = d_obj.strftime("%d.%m")
                        grades = journal_data[student].get(d_obj, [])
                        if grades:
                            row_dict[d_header] = ", ".join(map(str, grades))
                            for g in grades:
                                try:
                                    sum_grades += int(g)
                                    count_grades += 1
                                except Exception:
                                    pass
                        else:
                            row_dict[d_header] = ""
                    row_dict["Ср. оценка"] = (
                        round(sum_grades / count_grades, 2) if count_grades > 0 else "-"
                    )
                    excel_data.append(row_dict)

                df = pd.DataFrame(excel_data)
                cols_order = ["ФИО"] + date_headers + ["Ср. оценка"]
                df = df[cols_order]
                with pd.ExcelWriter(filename, engine="openpyxl") as writer:
                    df.to_excel(
                        writer, sheet_name=f"Журнал {selected_class}", index=False
                    )
                messagebox.showinfo("Успех", f"Файл сохранен: {filename}")
            except Exception as e:
                messagebox.showerror("Ошибка", f"Ошибка Excel: {e}")

        btn_excel = tk.Button(
            toolbar,
            text="Скачать Excel",
            command=save_journal_excel,
            bg="white",
            fg="#2e7d32",
            relief="groove",
            padx=10,
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
        )
        btn_excel.pack(side=tk.LEFT, padx=5, pady=5)

        tk.Button(
            toolbar,
            text="Закрыть",
            command=j_win.destroy,
            bg="#555",
            fg="white",
            relief="groove",
            padx=10,
        ).pack(side=tk.RIGHT, padx=10, pady=5)

    def _export_csv(self):
        """Экспорт в CSV."""
        if not self.current_students_data:
            messagebox.showwarning("Внимание", "Сначала загрузите данные")
            return

        fp = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV files", "*.csv")]
        )
        if fp:
            with open(fp, "w", newline="", encoding="utf-8-sig") as f:
                wr = csv.writer(f)
                columns = (
                    ["№", "Вариант", "ФИО", "Оценка", "Дата"]
                    + [f"Зад.{i}" for i in range(1, 11)]
                    + ["Сумма", "Теория"]
                )
                wr.writerow(columns)
                for idx, item in enumerate(self.current_students_data, 1):
                    row = (
                        [
                            idx,
                            item["variant"],
                            item["fio"],
                            item["grade"],
                            item["date"].strftime("%Y-%m-%d"),
                        ]
                        + item["scores"]
                        + [
                            item["total"],
                            item["theory_total"],
                        ]
                    )
                    wr.writerow(row)
            messagebox.showinfo("OK", "Сохранено в CSV")

    def _generate_variant_pdf(self):
        """Генерация PDF варианта по проблемным заданиям."""
        if not self.current_students_data:
            messagebox.showwarning("Внимание", "Сначала загрузите данные")
            return


        num_tasks = 10
        task_sums = [0] * num_tasks
        for student in self.current_students_data:
            for i in range(num_tasks):
                try:
                    task_sums[i] += int(student["scores"][i])
                except (IndexError, ValueError):
                    pass


        avg_solutions = sum(task_sums) / num_tasks

        weak_tasks = [i for i, val in enumerate(task_sums) if val < avg_solutions]


        if not weak_tasks or len(weak_tasks) < 1:
            weak_tasks = sorted(range(num_tasks), key=lambda i: task_sums[i])[:3]


        tasks_to_print = []
        for task_idx in weak_tasks:
            available_imgs = list(
                set(
                    [
                        s["images"][task_idx]
                        for s in self.current_students_data
                        if s["images"][task_idx]
                    ]
                )
            )
            random.shuffle(available_imgs)

            selected_for_task = available_imgs[:3]
            for img_name in selected_for_task:
                img_path = os.path.join(self.filepath, str(task_idx + 1), img_name)
                if os.path.exists(img_path):
                    tasks_to_print.append((task_idx + 1, img_path))

        if not tasks_to_print:
            messagebox.showinfo(
                "Инфо", "Не удалось найти файлы изображений для выбранных заданий"
            )
            return


        pdf_path = os.path.join(self.filepath, "generated_variant.pdf")
        c = pdf_canvas.Canvas(pdf_path, pagesize=A4)
        width, height = A4


        font_path = "C:\\Windows\\Fonts\\arial.ttf"
        if os.path.exists(font_path):
            pdfmetrics.registerFont(TTFont("Arial", font_path))
            c.setFont("Arial", 14)
        else:
            c.setFont("Helvetica", 14)

        y = height - 50
        c.drawString(
            50,
            y,
            f"Вариант для работы над ошибками (Класс: {self.class_combobox.get()})",
        )
        y -= 30

        for t_num, img_path in tasks_to_print:
            if y < 150:
                c.showPage()
                if os.path.exists(font_path):
                    c.setFont("Arial", 12)
                y = height - 50

            c.drawString(50, y, f"Задание №{t_num}:")
            y -= 20

            try:
                img = Image.open(img_path)
                i_w, i_h = img.size
                aspect = i_h / i_w
                draw_w = 500
                draw_h = draw_w * aspect

                if y - draw_h < 50:
                    c.showPage()
                    y = height - 50

                c.drawImage(img_path, 50, y - draw_h, width=draw_w, height=draw_h)
                y -= draw_h + 40
            except Exception as e:
                c.drawString(50, y, f"[Ошибка загрузки изображения: {img_path}]")
                y -= 30

        c.save()


        if os.name == "nt":
            os.startfile(pdf_path)
        else:
            subprocess.run(["xdg-open", pdf_path])

    def _generate_custom_variant_pdf(self):
        """Генерация пользовательского варианта."""
        if not self.current_students_data:
            messagebox.showwarning("Внимание", "Сначала загрузите данные")
            return


        dlg = ctk.CTkToplevel(_state.nachalo)
        dlg.title("Подбор варианта")
        dlg.geometry("500x650")
        dlg.resizable(False, False)
        Utils.safe_grab_set(dlg)

        ctk.CTkLabel(
            dlg,
            text="Пакетное формирование вариантов",
            font=ctk.CTkFont(size=20, weight="bold"),
        ).pack(pady=20)


        scroll_frame = ctk.CTkScrollableFrame(dlg, height=300)
        scroll_frame.pack(fill="both", expand=False, padx=20, pady=(0, 10))

        entries = []

        for i in range(1, 11):
            row = ctk.CTkFrame(scroll_frame)
            row.pack(fill="x", pady=6, padx=10)

            ctk.CTkLabel(
                row,
                text=f"Задание {i}",
                font=ctk.CTkFont(size=14, weight="bold"),
                width=100,
            ).pack(side="left", padx=(10, 15))

            e = ctk.CTkEntry(row, width=80, height=35, font=ctk.CTkFont(size=14))
            e.insert(0, "0")
            e.pack(side="left")
            entries.append(e)


        count_frame = ctk.CTkFrame(dlg)
        count_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(
            count_frame,
            text="Количество вариантов:",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left", padx=(10, 10))

        count_entry = ctk.CTkEntry(
            count_frame, width=100, height=35, font=ctk.CTkFont(size=14)
        )
        count_entry.insert(0, "1")
        count_entry.pack(side="left")


        btn_frame_tasks = ctk.CTkFrame(dlg)
        btn_frame_tasks.pack(fill="x", padx=20, pady=(0, 15))

        def fill_all():
            """Fill all."""
            for e in entries:
                e.delete(0, "end")
                e.insert(0, "1")

        def clear_all():
            """Очищает all."""
            for e in entries:
                e.delete(0, "end")
                e.insert(0, "0")

        ctk.CTkButton(
            btn_frame_tasks,
            text="Заполнить всё (по 1)",
            command=fill_all,
            fg_color="#4CAF50",
            width=180,
        ).pack(side="left", padx=10)
        ctk.CTkButton(
            btn_frame_tasks,
            text="Убрать всё",
            command=clear_all,
            fg_color="#f44336",
            width=150,
        ).pack(side="right", padx=10)

        progress_frame = ctk.CTkFrame(dlg)
        progress_frame.pack(fill="x", padx=20, pady=10)
        progress_frame.pack_forget()

        progress_label = ctk.CTkLabel(
            progress_frame, text="", font=ctk.CTkFont(size=14)
        )
        progress_label.pack(pady=10)

        progress_bar = ctk.CTkProgressBar(progress_frame, height=20)
        progress_bar.pack(fill="x", padx=20, pady=(0, 10))
        progress_bar.set(0)

        done_btn = ctk.CTkButton(progress_frame, text="Закрыть", width=200)
        done_btn.pack(pady=10)
        done_btn.pack_forget()

        def start_generation():
            """Кнопка генерации"""
            try:
                counts = [int(e.get()) for e in entries]
                num_variants = int(count_entry.get())
            except ValueError:
                messagebox.showerror("Ошибка", "Введите корректные числа")
                return

            if sum(counts) == 0:
                messagebox.showwarning("Внимание", "Выберите хотя бы одно задание")
                return


            progress_frame.pack(fill="x", padx=20, pady=10)
            progress_label.configure(text="Генерация вариантов...")
            progress_bar.set(0)
            done_btn.pack_forget()

            def gen_thread():
                """Запуск генерации в отдельном потоке"""
                try:
                    Utils.generate_variants_batch(
                        counts,
                        num_variants,
                        progress_bar,
                        progress_label,
                        done_btn,
                        dlg,
                    )
                except Exception as e:
                    progress_label.configure(text=f"Ошибка: {e}")

            threading.Thread(target=gen_thread, daemon=True).start()

        ctk.CTkButton(
            dlg,
            text="Сформировать",
            command=start_generation,
            fg_color="#4a90e2",
            width=200,
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(pady=10)

