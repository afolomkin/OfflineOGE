"""Auto-split from start.py (classes: TimeCheckWindow)."""

from app._deps import *  # noqa: F401,F403
from app.ui.theme import Theme
from app import _state

from app.core.utils import Utils
from app.core import test_history_repo
from app.stats import scope


class TimeCheckWindow:
    """Классическое окно «Проверка времени» — выводит сводку по времени выполнения тестов и позволяет учителю отметить контрольное окно. Старый имплементационный путь, оставлен для обратной совместимости."""

    def __init__(self):
        """Инициализирует виджет и раскладывает UI."""
        def show_statistics_grid():
            """Показывает statistics grid."""
            for widget in scrollable_frame.winfo_children():
                widget.destroy()

            selected_class = class_combobox.get()
            start_date_str = start_date_entry.get()
            end_date_str = end_date_entry.get()

            try:
                threshold = float(threshold_entry.get())
                start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
                end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
            except ValueError:
                messagebox.showerror(
                    "Ошибка", "Проверьте формат даты (ГГГГ-ММ-ДД) и число порога."
                )
                return

            db_path = os.path.join(_state.filepath, "database.db")
            if not os.path.exists(db_path):
                messagebox.showerror("Ошибка", "База данных не найдена")
                return

            try:
                lines = test_history_repo.read_legacy_lines(db_path)


                lines.sort(key=lambda x: x.split("|")[4] if len(x.split("|")) > 4 else "")

                row_idx = 0

                task_headers = [str(i) for i in range(1, 11)]
                headers = (
                    ["№", "Вариант", "Фамилия Имя", "Оценка", "Дата"]
                    + task_headers
                    + ["Общее время", "Сумма", "Теория"]
                )


                widths = [5, 12, 30, 8, 12] + [6] * 10 + [12, 8, 8]


                for col_idx, text in enumerate(headers):
                    lbl = tk.Label(
                        scrollable_frame,
                        text=text,
                        width=widths[col_idx],
                        relief="raised",
                        bg=Theme.PRIMARY,
                        fg="white",
                        font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                        pady=5,
                    )
                    lbl.grid(row=0, column=col_idx, sticky="nsew")

                count = 0
                for line in lines:
                    data = line.strip().split("|")
                    if len(data) < 50:
                        continue
                    if data[0].startswith("#"):
                        continue

                    class_name = data[3].strip()
                    try:
                        student_date = datetime.strptime(data[2].strip(), "%Y-%m-%d").date()
                    except Exception:
                        continue

                    if (
                        class_name == selected_class
                        and start_date <= student_date <= end_date
                    ):
                        count += 1
                        row_idx += 1


                        full_fio = f"{data[4]} {data[5]}"
                        base_info = [count, data[0].strip(), full_fio, data[48], data[2]]

                        bg_row = Theme.BG_PANEL if row_idx % 2 == 0 else Theme.BG_HOVER

                        for col_idx, text in enumerate(base_info):
                            tk.Label(
                                scrollable_frame,
                                text=text,
                                width=widths[col_idx],
                                bg=bg_row,
                                relief="groove",
                                pady=3,
                            ).grid(row=row_idx, column=col_idx, sticky="nsew")


                        total_time_sum = 0.0
                        for i in range(10):
                            time_field = data[38 + i]
                            val_str = (
                                time_field.split("-")[-1] if "-" in time_field else "0"
                            )

                            try:
                                val_float = float(val_str)
                            except Exception:
                                val_float = 0.0

                            is_wrong = data[27 + i].strip() != "1"
                            is_too_fast = val_float < threshold and val_float > 0

                            if is_wrong and is_too_fast:
                                cell_bg = "#E6B0AA"
                                cell_fg = "black"
                                font_weight = "bold"
                            elif is_too_fast:
                                cell_bg = Theme.DANGER
                                cell_fg = "white"
                                font_weight = "bold"
                            else:
                                cell_bg = bg_row
                                cell_fg = "black"
                                font_weight = "normal"

                            if not is_wrong:
                                total_time_sum += val_float

                            val_str = val_str if val_str != "0" else "0"

                            tk.Label(
                                scrollable_frame,
                                text=val_str,
                                width=widths[5 + i],
                                bg=cell_bg,
                                fg=cell_fg,
                                relief="groove",
                                font=(Theme.FONT_FAMILY_UI, 9, font_weight),
                            ).grid(row=row_idx, column=5 + i, sticky="nsew")


                        tk.Label(
                            scrollable_frame,
                            text=f"{total_time_sum:.2f}",
                            width=widths[15],
                            bg=bg_row,
                            relief="groove",
                            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
                        ).grid(row=row_idx, column=15, sticky="nsew")


                        final_info = [data[37], data[50] if len(data) > 50 else "0"]
                        for col_idx, text in enumerate(final_info):
                            tk.Label(
                                scrollable_frame,
                                text=text,
                                width=widths[16 + col_idx],
                                bg=bg_row,
                                relief="groove",
                            ).grid(row=row_idx, column=16 + col_idx, sticky="nsew")

                if count == 0:
                    messagebox.showinfo("Инфо", "Записей не найдено.")

            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось загрузить данные: {e}")


        window = tk.Toplevel()
        window.title(f"Контроль времени выполнения заданий {_state.oge_title}")


        ctrl = tk.Frame(window, bg=Theme.PRIMARY, pady=10)
        ctrl.pack(side=tk.TOP, fill=tk.X)

        tk.Label(
            ctrl, text="КЛАСС:", bg=Theme.PRIMARY, fg=Theme.TEXT_ON_PRIMARY, font=(Theme.FONT_FAMILY_UI, 10, "bold")
        ).pack(side=tk.LEFT, padx=(20, 5))
        class_values = _state.utils.load_class_list(academic_year=_state.current_academic_year or None)
        class_combobox = ttk.Combobox(
            ctrl, values=class_values, width=12, state="readonly"
        )
        class_combobox.pack(side=tk.LEFT, padx=5)
        scope.set_default_class(class_combobox, class_values)

        tk.Label(
            ctrl, text="С:", bg=Theme.PRIMARY, fg=Theme.TEXT_ON_PRIMARY, font=(Theme.FONT_FAMILY_UI, 10, "bold")
        ).pack(side=tk.LEFT, padx=(20, 5))
        period_start, period_end = scope.admin_period()
        start_date_entry = DateEntry(ctrl, width=12, date_pattern="yyyy-mm-dd")
        start_date_entry.set_date(period_start)
        start_date_entry.pack(side=tk.LEFT, padx=5)

        tk.Label(
            ctrl, text="ПО:", bg=Theme.PRIMARY, fg=Theme.TEXT_ON_PRIMARY, font=(Theme.FONT_FAMILY_UI, 10, "bold")
        ).pack(side=tk.LEFT, padx=(5, 5))
        end_date_entry = DateEntry(ctrl, width=12, date_pattern="yyyy-mm-dd")
        end_date_entry.set_date(period_end)
        end_date_entry.pack(side=tk.LEFT, padx=5)

        tk.Label(
            ctrl, text="ПОРОГ (МИН):", bg=Theme.PRIMARY, fg=Theme.TEXT_ON_PRIMARY, font=(Theme.FONT_FAMILY_UI, 10, "bold")
        ).pack(side=tk.LEFT, padx=(20, 5))
        threshold_entry = tk.Entry(ctrl, width=6, font=(Theme.FONT_FAMILY_UI, 10))
        threshold_entry.insert(0, "1.0")
        threshold_entry.pack(side=tk.LEFT, padx=5)

        tk.Button(
            ctrl,
            text="ПОКАЗАТЬ ТАБЛИЦУ",
            command=show_statistics_grid,
            bg=Theme.SUCCESS,
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            padx=15,
        ).pack(side=tk.LEFT, padx=20)

        legend_frame = tk.Frame(ctrl, bg=Theme.PRIMARY)
        legend_frame.pack(side=tk.LEFT, padx=20)

        tk.Label(legend_frame, text="█", bg=Theme.DANGER, fg=Theme.DANGER, font=(Theme.FONT_FAMILY_UI, 12)).pack(side=tk.LEFT, padx=(0, 3))
        tk.Label(legend_frame, text="быстро верно", bg=Theme.PRIMARY, fg=Theme.TEXT_ON_PRIMARY, font=(Theme.FONT_FAMILY_UI, 9)).pack(side=tk.LEFT, padx=(0, 15))

        tk.Label(legend_frame, text="█", bg="#E6B0AA", fg="#E6B0AA", font=(Theme.FONT_FAMILY_UI, 12)).pack(side=tk.LEFT, padx=(0, 3))
        tk.Label(legend_frame, text="быстро неверно", bg=Theme.PRIMARY, fg=Theme.TEXT_ON_PRIMARY, font=(Theme.FONT_FAMILY_UI, 9)).pack(side=tk.LEFT)

        tk.Button(
            ctrl, text="ЗАКРЫТЬ", command=window.destroy, bg=Theme.DANGER, fg="white"
        ).pack(side=tk.RIGHT, padx=20)


        main_container = tk.Frame(window)
        main_container.pack(fill=tk.BOTH, expand=True)

        canvas = tk.Canvas(main_container, bg="white", highlightthickness=0)
        v_scroll = tk.Scrollbar(main_container, orient="vertical", command=canvas.yview)
        h_scroll = tk.Scrollbar(window, orient="horizontal", command=canvas.xview)

        scrollable_frame = tk.Frame(canvas, bg="white")

        scrollable_frame.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        canvas.pack(side="left", fill="both", expand=True)
        v_scroll.pack(side="right", fill="y")
        h_scroll.pack(side="bottom", fill="x")

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind_all("<MouseWheel>", _on_mousewheel)

