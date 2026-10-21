"""Auto-split from start.py (classes: AnswersEditorDialog)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core import test_history_repo
from app.core import log_repo
from app.core.tasks_repository import (
    format_tasks_text,
    list_tasks,
    replace_tasks_from_text,
    upsert_task,
)


class AnswersEditorDialog:
    """Большой редактор содержимого банка ответов и заданий ОГЭ. Объединяет таблицу ответов, редактор изображений, импорт/экспорт."""

    def __init__(self):
        """Запуск редактора ответов."""
        def open_editor_window():
            """Открытие редактора таблицы tasks."""

            def load_data():
                """Загружает data."""
                try:
                    return format_tasks_text(_state.filepath)
                except Exception:
                    return " "

            def on_closing():
                """Обрабатывает the closing event."""
                for child in root.winfo_children():
                    if isinstance(child, tk.Toplevel):
                        child.destroy()
                try:
                    root.destroy()
                except Exception:
                    pass

            root.protocol("WM_DELETE_WINDOW", on_closing)

            header_frame = tk.Frame(root, bg=Theme.PRIMARY, height=56)
            header_frame.pack(fill="x", side="top")
            header_frame.pack_propagate(False)
            tk.Label(
                header_frame,
                text="Редактор таблицы tasks",
                font=(Theme.FONT_FAMILY_UI, 18, "bold"),
                bg=Theme.PRIMARY,
                fg="white",
            ).pack(expand=True)

            text_area = scrolledtext.ScrolledText(
                root, undo=True,
                bg=Theme.BG_PANEL, fg=Theme.TEXT_PRIMARY,
                insertbackground=Theme.TEXT_PRIMARY,
                font=("Consolas", 12),
                padx=16, pady=16,
                highlightthickness=0, bd=0,
            )
            text_area.pack(expand=True, fill="both")
            text_area.insert("1.0", load_data())

            def refresh_text_area():
                """Обновляет text area."""
                text_area.delete("1.0", tk.END)
                text_area.insert("1.0", load_data())

            def close_without_saving():
                """Закрывает without saving."""
                on_closing()

            def save_text_area_changes():
                """Сохраняет ручные правки таблицы tasks."""
                try:
                    skipped = replace_tasks_from_text(
                        _state.filepath, text_area.get("1.0", tk.END)
                    )
                    refresh_text_area()
                    message = "Изменения сохранены в database.db"
                    if skipped:
                        message += (
                            f"\nПропущено строк без существующих файлов: {skipped}"
                        )
                    messagebox.showinfo("Успех", message)
                except Exception as e:
                    messagebox.showerror("Ошибка", f"Не удалось сохранить:\n{e}")

            def add_task_dialog():
                """Диалог добавления новой задачи с выбором приоритета навыков и номера задания."""
                try:
                    db_path = os.path.join(_state.filepath, "database.db")
                except Exception as e:
                    messagebox.showerror(
                        "Ошибка", f"Не удалось прочитать структуру папок:\n{e}"
                    )
                    return

                dialog = tk.Toplevel(root)
                dialog.title("Добавить задачу")
                dialog.geometry("1400x900")
                dialog.transient(root)
                Utils.safe_grab_set(dialog)

                CANVAS_WIDTH = 600
                CANVAS_HEIGHT = 500

                main_container = tk.Frame(dialog)
                main_container.pack(fill="both", expand=True, padx=15, pady=15)


                left_frame = tk.Frame(main_container)
                left_frame.pack(side="left", fill="both", padx=(0, 10))

                canvas = tk.Canvas(
                    left_frame,
                    width=CANVAS_WIDTH,
                    height=CANVAS_HEIGHT,
                    bg="white",
                    relief="sunken",
                    bd=2,
                )
                canvas.pack(pady=(0, 15))

                current_image_pil = None
                image_references = []

                input_frame = tk.Frame(left_frame)
                input_frame.pack(fill="x", pady=10)


                tk.Label(input_frame, text="Префикс: ", font=(Theme.FONT_FAMILY_UI, 12)).grid(
                    row=0, column=0, sticky="w", pady=6
                )
                ent1 = tk.Entry(input_frame, width=40, font=(Theme.FONT_FAMILY_UI, 12))
                ent1.grid(row=0, column=1, padx=(10, 0), pady=6)

                tk.Label(input_frame, text="Ответ: ", font=(Theme.FONT_FAMILY_UI, 12)).grid(
                    row=1, column=0, sticky="w", pady=6
                )
                ent2 = tk.Entry(input_frame, width=40, font=(Theme.FONT_FAMILY_UI, 12))
                ent2.grid(row=1, column=1, padx=(10, 0), pady=6)

                tk.Label(input_frame, text="Сложность (0-2): ", font=(Theme.FONT_FAMILY_UI, 12)).grid(
                    row=2, column=0, sticky="w", pady=6
                )
                difficulty_var = tk.StringVar(value="0")
                difficulty_combo = ttk.Combobox(
                    input_frame,
                    textvariable=difficulty_var,
                    values=["0", "1", "2"],
                    state="readonly",
                    width=8,
                    font=(Theme.FONT_FAMILY_UI, 12),
                )
                difficulty_combo.grid(row=2, column=1, sticky="w", padx=(10, 0), pady=6)

                tk.Label(input_frame, text="Задание (1-10): ", font=(Theme.FONT_FAMILY_UI, 12)).grid(
                    row=3, column=0, sticky="w", pady=6
                )
                task_num_var = tk.StringVar(value="1")
                task_num_combo = ttk.Combobox(
                    input_frame,
                    textvariable=task_num_var,
                    values=[str(i) for i in range(1, 11)],
                    state="readonly",
                    width=8,
                    font=(Theme.FONT_FAMILY_UI, 12),
                )
                task_num_combo.grid(row=3, column=1, sticky="w", padx=(10, 0), pady=6)


                right_frame = tk.Frame(main_container)
                right_frame.pack(side="right", fill="both", expand=True, padx=(10, 0))

                tk.Label(
                    right_frame, text="Доступные микронавыки:", font=(Theme.FONT_FAMILY_UI, 13, "bold")
                ).pack(anchor="w", pady=(0, 8))


                skills_listbox = tk.Listbox(
                    right_frame,
                    height=10,
                    selectmode=tk.SINGLE,
                    font=(Theme.FONT_FAMILY_UI, 12),
                    exportselection=False,
                )
                skills_listbox.pack(fill="both", expand=True, pady=5)


                skills_listbox.bind("<Double-1>", lambda event: add_selected_skill())

                skill_ids_map = []

                db_path = os.path.join(_state.filepath, "database.db")
                try:
                    conn = sqlite3.connect(db_path)
                    c = conn.cursor()
                    c.execute(
                        "SELECT skill_id, skill_name, task_type, priority FROM skills ORDER BY task_type, skill_name"
                    )
                    skills_data = c.fetchall()
                    conn.close()

                    for skill_id, skill_name, task_type, _ in skills_data:
                        display_text = (
                            f"[Задание {task_type}] {skill_name} (ID: {skill_id})"
                        )
                        skills_listbox.insert(tk.END, display_text)
                        skill_ids_map.append(skill_id)
                except Exception as e:
                    tk.Label(
                        right_frame,
                        text=f"Ошибка загрузки навыков: {e}",
                        fg="red",
                        font=(Theme.FONT_FAMILY_UI, 11),
                    ).pack()

                prio_frame = tk.Frame(right_frame)
                prio_frame.pack(fill="x", pady=5)
                tk.Label(prio_frame, text="Приоритет: ", font=(Theme.FONT_FAMILY_UI, 12)).pack(
                    side="left"
                )
                priority_var = tk.StringVar(value="средний")
                priority_combo = ttk.Combobox(
                    prio_frame,
                    textvariable=priority_var,
                    values=["низкий", "средний", "высокий"],
                    state="readonly",
                    width=12,
                    font=(Theme.FONT_FAMILY_UI, 12),
                )
                priority_combo.pack(side="left", padx=5)

                priority_combo.set("средний")

                selected_skills_data = []
                selected_skills_tree = ttk.Treeview(
                    right_frame, columns=("name", "prio"), show="headings", height=6
                )
                selected_skills_tree.heading("name", text="Навык")
                selected_skills_tree.heading("prio", text="Приоритет")
                selected_skills_tree.column("name", width=280)
                selected_skills_tree.column("prio", width=80, anchor="center")
                selected_skills_tree.pack(fill="both", expand=True, pady=5)

                def insert_image():
                    """Insert image."""
                    nonlocal current_image_pil
                    im = ImageGrab.grabclipboard()
                    if im is not None:
                        current_image_pil = im
                        im_ratio = im.width / im.height
                        canvas_ratio = CANVAS_WIDTH / CANVAS_HEIGHT
                        if im_ratio > canvas_ratio:
                            new_width = CANVAS_WIDTH
                            new_height = int(CANVAS_WIDTH / im_ratio)
                        else:
                            new_height = CANVAS_HEIGHT
                            new_width = int(CANVAS_HEIGHT * im_ratio)

                        resized_im = im.resize((new_width, new_height), Image.LANCZOS)
                        image_tk = ImageTk.PhotoImage(resized_im, master=dialog)
                        image_references.append(image_tk)
                        canvas.image_ref = image_tk
                        canvas.delete("all")
                        x = (CANVAS_WIDTH - new_width) // 2
                        y = (CANVAS_HEIGHT - new_height) // 2
                        canvas.create_image(x, y, image=image_tk, anchor="nw")
                    else:
                        messagebox.showerror(
                            "Ошибка", "Буфер обмена пуст или не содержит изображение"
                        )

                def add_selected_skill():
                    """Добавляет selected skill."""
                    sel = skills_listbox.curselection()
                    if not sel:
                        messagebox.showwarning(
                            "Внимание", "Сначала выберите микронавык из списка!"
                        )
                        return

                    idx = sel[0]
                    skill_id = skill_ids_map[idx]
                    display_name = skills_listbox.get(idx)


                    prio = priority_combo.get().strip()
                    if not prio:
                        prio = "средний"

                    if any(s[0] == skill_id for s in selected_skills_data):
                        messagebox.showinfo("Инфо", "Этот навык уже добавлен к задаче.")
                        return

                    selected_skills_data.append((skill_id, display_name, prio))
                    selected_skills_tree.insert("", tk.END, values=(display_name, prio))
                    skills_listbox.selection_clear(0, tk.END)

                def remove_selected_skill():
                    """Удаляет selected skill."""
                    sel = selected_skills_tree.selection()
                    if not sel:
                        return
                    idx = selected_skills_tree.index(sel[0])
                    selected_skills_tree.delete(sel[0])
                    del selected_skills_data[idx]

                def save_data():
                    """Сохраняет data."""
                    nonlocal current_image_pil
                    if current_image_pil is None:
                        messagebox.showwarning(
                            "Предупреждение", "Сначала вставьте изображение!"
                        )
                        return

                    prefix = ent1.get().strip()
                    answer = ent2.get().strip()
                    difficulty = difficulty_var.get().strip()
                    task_num = task_num_var.get().strip()

                    if not prefix:
                        messagebox.showwarning("Ошибка", "Введите префикс!")
                        return
                    if not answer:
                        messagebox.showwarning("Ошибка", "Введите ответ!")
                        return
                    if not difficulty.isdigit() or int(difficulty) not in (0, 1, 2):
                        messagebox.showwarning("Ошибка", "Сложность должна быть от 0 до 2!")
                        return
                    if not task_num.isdigit() or int(task_num) not in range(1, 11):
                        messagebox.showwarning("Ошибка", "Выберите задание от 1 до 10!")
                        return

                    task_filename = f"{prefix}_{random.randint(1000000, 9999999)}.jpg"
                    task_dir = os.path.join(_state.filepath, task_num)
                    os.makedirs(task_dir, exist_ok=True)
                    image_path = os.path.join(task_dir, task_filename)

                    try:
                        current_image_pil.convert("L").save(image_path, "JPEG", quality=95)
                        upsert_task(
                            _state.filepath,
                            f"{task_num}/{task_filename}",
                            answer,
                            difficulty,
                            difficulty,
                        )

                        if selected_skills_data:
                            try:
                                conn = sqlite3.connect(db_path)
                                c = conn.cursor()
                                weight_map = {"низкий": 0.3, "средний": 0.6, "высокий": 0.9}
                                db_task_id = f"{task_num}/{task_filename}"

                                for skill_id, _, prio in selected_skills_data:
                                    weight = weight_map.get(prio, 0.6)
                                    c.execute(
                                        "INSERT OR IGNORE INTO task_skills (task_id, skill_id, weight) VALUES (?, ?, ?)",
                                        (db_task_id, skill_id, weight),
                                    )
                                conn.commit()
                                conn.close()
                            except Exception as db_error:
                                print(f"Ошибка сохранения связей: {db_error}")


                        canvas.delete("all")
                        current_image_pil = None
                        ent2.delete(0, tk.END)


                    except Exception as e:
                        messagebox.showerror("Ошибка", f"Не удалось сохранить:\n{e}")

                btn_frame = tk.Frame(left_frame, bg=Theme.BG_BASE)
                btn_frame.pack(fill="x", pady=15)

                def _dlg_btn(text, cmd, accent=False):
                    return tk.Button(
                        btn_frame, text=text, command=cmd,
                        font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                        bg=Theme.PRIMARY if accent else Theme.BG_PANEL,
                        fg="white" if accent else Theme.TEXT_PRIMARY,
                        activebackground=Theme.PRIMARY_HOVER if accent else Theme.BG_CARD,
                        activeforeground="white" if accent else Theme.TEXT_PRIMARY,
                        relief="flat", bd=0, cursor="hand2",
                        height=2,
                    )

                _dlg_btn("📋 Вставить изображение", insert_image).pack(side="top", pady=6, fill="x")
                _dlg_btn("💾 Сохранить", save_data, accent=True).pack(side="top", pady=6, fill="x")

                def _rbtn(text, cmd):
                    return tk.Button(
                        right_frame, text=text, command=cmd,
                        font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                        bg=Theme.BG_PANEL, fg=Theme.TEXT_PRIMARY,
                        activebackground=Theme.BG_CARD,
                        relief="flat", bd=0, cursor="hand2",
                        padx=12, pady=6,
                    )

                _rbtn("➕ Добавить к задаче", add_selected_skill).pack(fill="x", pady=4)
                _rbtn("❌ Убрать выделенный", remove_selected_skill).pack(fill="x", pady=4)

                return dialog

            def refresh_text_area():
                """Обновляет text area."""
                text_area.delete("1.0", tk.END)
                text_area.insert("1.0", load_data())

            def close_without_saving():
                """Закрывает without saving."""
                on_closing()

            def open_errors_window():
                """Окно управления ошибками."""
                errors_window = tk.Toplevel(root)
                errors_window.title("Ошибки")
                errors_window.geometry("1400x800")

                list_frame = ttk.Frame(errors_window)
                list_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5, side=tk.TOP)

                tree = ttk.Treeview(
                    list_frame,
                    columns=("filename", "answer", "count_errors"),
                    selectmode="browse",
                )

                for col_id, col_text, col_width in [
                    ("filename", "Имя файла", 120),
                    ("answer", "Верный ответ", 120),
                    ("count_errors", "Кол-во ошибок", 80),
                ]:
                    tree.heading(col_id, text=col_text)
                    tree.column(col_id, width=col_width, anchor=tk.CENTER)
                tree.heading("#0", text="№")
                tree.column("#0", width=50, anchor=tk.CENTER)

                vsb = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=tree.yview)
                hsb = ttk.Scrollbar(list_frame, orient=tk.HORIZONTAL, command=tree.xview)
                tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
                tree.grid(row=0, column=0, sticky="nsew")
                vsb.grid(row=0, column=1, sticky="ns")
                hsb.grid(row=1, column=0, sticky="ew")
                list_frame.grid_rowconfigure(0, weight=1)
                list_frame.grid_columnconfigure(0, weight=1)

                bottom_container = ttk.Frame(errors_window)
                bottom_container.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

                image_frame = ttk.Frame(bottom_container)
                image_frame.pack(fill=tk.BOTH, expand=True, side=tk.LEFT, padx=(0, 5))

                image_label = tk.Label(
                    image_frame, text="Выберите элемент для отображения изображения"
                )
                image_label.pack(expand=True)

                edit_frame = ttk.LabelFrame(
                    bottom_container, text="Редактирование ответа", padding=10
                )
                edit_frame.pack(fill=tk.BOTH, side=tk.RIGHT, padx=(5, 0))

                current_filename = tk.StringVar(errors_window)
                current_answer = tk.StringVar(errors_window)
                current_difficulty = tk.StringVar(errors_window)
                all_error_filenames = []

                ttk.Label(edit_frame, text="Имя файла:").grid(
                    row=0, column=0, sticky=tk.W, pady=5
                )
                filename_combo = ttk.Combobox(
                    edit_frame,
                    textvariable=current_filename,
                    values=[],
                    width=40,
                )
                filename_combo.grid(row=0, column=1, sticky=tk.EW, pady=5, padx=5)

                ttk.Label(edit_frame, text="Верный ответ:").grid(
                    row=1, column=0, sticky=tk.W, pady=5
                )
                answer_entry = ttk.Entry(edit_frame, textvariable=current_answer, width=25)
                answer_entry.grid(row=1, column=1, sticky=tk.EW, pady=5, padx=5)

                ttk.Label(edit_frame, text="Сложность (0,1,2):").grid(
                    row=2, column=0, sticky=tk.W, pady=5
                )
                difficulty_spinbox = ttk.Spinbox(
                    edit_frame, from_=0, to=3, textvariable=current_difficulty, width=23
                )
                difficulty_spinbox.grid(row=2, column=1, sticky=tk.EW, pady=5, padx=5)

                current_image = [None]

                def filter_filenames(event):
                    """Фильтрация списка файлов по введенному тексту."""
                    search_text = current_filename.get().lower()
                    if not search_text:
                        filtered = all_error_filenames
                    else:
                        filtered = [f for f in all_error_filenames if search_text in f.lower()]
                    filename_combo["values"] = filtered

                def on_combo_select(event):
                    """Обработка выбора элемента из выпадающего списка."""
                    filename_val = current_filename.get()
                    if not filename_val:
                        return

                    base = os.path.basename(filename_val)
                    answer = " "
                    difficulty = "0"

                    for task in list_tasks(_state.filepath):
                        if os.path.basename(task["image_path"]) == base:
                            answer = task["answer"]
                            difficulty = str(task["level"])
                            break

                    current_answer.set(answer)
                    current_difficulty.set(difficulty)

                    image_path = _state.filepath + filename_val
                    if os.path.exists(image_path):
                        try:
                            img = Image.open(image_path)
                            img.thumbnail((1000, 300), Image.Resampling.LANCZOS)
                            current_image[0] = ImageTk.PhotoImage(img, master=errors_window)
                            image_label.config(image=current_image[0], text="")
                        except Exception as e:
                            image_label.config(image="", text=f"Ошибка:\n{e}")
                            current_image[0] = None
                    else:
                        image_label.config(image="", text=f"Файл не найден:\n{filename_val}")
                        current_image[0] = None

                filename_combo.bind("<KeyRelease>", filter_filenames)
                filename_combo.bind("<<ComboboxSelected>>", on_combo_select)

                def find_all_students(filename_val, new_answer):
                    """Поиск учеников для каскадного обновления."""
                    affected_update = []
                    affected_no_update = []
                    db_path = os.path.join(_state.filepath, "database.db")
                    if not os.path.exists(db_path):
                        return affected_update, affected_no_update

                    base_name = os.path.basename(filename_val)
                    try:
                        for line in test_history_repo.iter_legacy_lines(db_path):
                            parts = line.strip().split("|")
                            if len(parts) < 50 or parts[0].startswith("#"):
                                continue

                            found_task_idx = -1
                            for i in range(7, 17):
                                if (
                                    i < len(parts)
                                    and os.path.basename(parts[i].strip()) == base_name
                                ):
                                    found_task_idx = i - 7
                                    break

                            if found_task_idx == -1:
                                continue

                            student_answer = (
                                parts[17 + found_task_idx].strip()
                                if 17 + found_task_idx < len(parts)
                                else ""
                            )
                            current_ball = (
                                parts[27 + found_task_idx]
                                if 27 + found_task_idx < len(parts)
                                else "0"
                            )
                            current_total = (
                                int(parts[37])
                                if 37 < len(parts) and parts[37].isdigit()
                                else 0
                            )
                            current_grade = parts[48] if 48 < len(parts) else "2"

                            student_data = {
                                "date": parts[2] if len(parts) > 2 else "",
                                "class": parts[3] if len(parts) > 3 else "",
                                "fio": f"{parts[4]} {parts[5]} {parts[6]}".strip()
                                if len(parts) > 6
                                else "",
                                "variant": parts[0] if len(parts) > 0 else "",
                                "task_num": found_task_idx + 1,
                                "student_answer": student_answer,
                                "old_ball": current_ball,
                                "old_total": str(current_total),
                                "old_grade": current_grade,
                                "line": line,
                            }

                            if student_answer.lower() == new_answer.lower():
                                if current_ball == "0":
                                    new_total = current_total + 1
                                    student_data.update(
                                        {
                                            "new_ball": "1",
                                            "new_total": str(new_total),
                                            "new_grade": str(
                                                _state.utils.calculate_grade(new_total)
                                            ),
                                            "will_update": True,
                                        }
                                    )
                                    affected_update.append(student_data)
                                else:
                                    student_data.update({"will_update": False})
                                    affected_no_update.append(student_data)
                            else:
                                student_data.update({"will_update": False})
                                affected_no_update.append(student_data)
                    except Exception as e:
                        messagebox.showerror(
                            "Ошибка", f"Не удалось прочитать статистику: {e}"
                        )

                    return affected_update, affected_no_update

                def show_cascade_preview(filename_val, new_answer):
                    """Предварительный просмотр каскадного обновления."""
                    affected_update, affected_no_update = find_all_students(
                        filename_val, new_answer
                    )

                    if not affected_update and not affected_no_update:
                        return messagebox.askyesno(
                            "Подтверждение", "Нет записей. Сохранить только ответ?"
                        )

                    preview_win = tk.Toplevel(errors_window)
                    preview_win.title("Каскадный пересчёт")
                    preview_win.geometry("1400x700")
                    preview_win.transient(errors_window)
                    Utils.safe_grab_set(preview_win)

                    result = {"confirmed": False}

                    main_frame = ttk.Frame(preview_win)
                    main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

                    if affected_update:
                        ttk.Label(
                            main_frame,
                            text=f"Будут обновлены: {len(affected_update)} учеников",
                            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                            foreground="green",
                        ).pack(fill=tk.X, pady=(0, 5))

                        tree_update = ttk.Treeview(
                            main_frame,
                            columns=(
                                "date",
                                "class",
                                "fio",
                                "variant",
                                "task",
                                "student_answer",
                                "old_grade",
                                "new_grade",
                            ),
                            show="headings",
                            height=8,
                        )

                        for col_id, col_text, col_width in [
                            ("date", "Дата", 90),
                            ("class", "Класс", 50),
                            ("fio", "ФИО", 200),
                            ("variant", "Вариант", 70),
                            ("task", "Задание", 60),
                            ("student_answer", "Ответ", 100),
                            ("old_grade", "Старая оценка", 90),
                            ("new_grade", "Новая оценка", 90),
                        ]:
                            tree_update.heading(col_id, text=col_text)
                            tree_update.column(col_id, width=col_width, anchor=tk.CENTER)

                        for item in affected_update:
                            tree_update.insert(
                                "",
                                "end",
                                values=(
                                    item["date"],
                                    item["class"],
                                    item["fio"],
                                    item["variant"],
                                    f"№{item['task_num']}",
                                    item["student_answer"],
                                    f"{item['old_grade']} ({item['old_total']} бал.)",
                                    f"{item['new_grade']} ({item['new_total']} бал.)",
                                ),
                                tags=("will_update",),
                            )

                        tree_update.tag_configure("will_update", background=Theme.SUCCESS_LIGHT)
                        tree_update.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

                    if affected_no_update:
                        ttk.Label(
                            main_frame,
                            text=f"⚠️ Не будут обновлены: {len(affected_no_update)} учеников",
                            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                            foreground="orange",
                        ).pack(fill=tk.X, pady=(5, 5))

                        tree_no_update = ttk.Treeview(
                            main_frame,
                            columns=(
                                "date",
                                "class",
                                "fio",
                                "variant",
                                "task",
                                "student_answer",
                                "current_grade",
                            ),
                            show="headings",
                            height=8,
                        )

                        for col_id, col_text, col_width in [
                            ("date", "Дата", 90),
                            ("class", "Класс", 50),
                            ("fio", "ФИО", 200),
                            ("variant", "Вариант", 70),
                            ("task", "Задание", 60),
                            ("student_answer", "Ответ", 100),
                            ("current_grade", "Оценка", 90),
                        ]:
                            tree_no_update.heading(col_id, text=col_text)
                            tree_no_update.column(col_id, width=col_width, anchor=tk.CENTER)

                        for item in affected_no_update:
                            tree_no_update.insert(
                                "",
                                "end",
                                values=(
                                    item["date"],
                                    item["class"],
                                    item["fio"],
                                    item["variant"],
                                    f"№{item['task_num']}",
                                    item["student_answer"],
                                    f"{item['old_grade']} ({item['old_total']} бал.)",
                                ),
                                tags=("no_update",),
                            )

                        tree_no_update.tag_configure("no_update", background=Theme.BG_SUBTLE)
                        tree_no_update.pack(fill=tk.BOTH, expand=True)

                    btn_frame = ttk.Frame(preview_win)
                    btn_frame.pack(pady=15)

                    def on_confirm():
                        """Обрабатывает the confirm event."""
                        result["confirmed"] = True
                        preview_win.destroy()

                    ttk.Button(btn_frame, text="Внести изменения", command=on_confirm).pack(
                        side=tk.LEFT, padx=10
                    )
                    ttk.Button(btn_frame, text="Отмена", command=preview_win.destroy).pack(
                        side=tk.LEFT, padx=10
                    )

                    errors_window.wait_window(preview_win)
                    return result["confirmed"]

                def apply_cascade_update(filename_val, new_answer):
                    """Применение каскадного обновления."""
                    affected_update, _ = find_all_students(filename_val, new_answer)
                    db_path = os.path.join(_state.filepath, "database.db")

                    if not affected_update:
                        return True

                    try:
                        lines = test_history_repo.read_legacy_lines(db_path)

                        new_lines = []
                        for line in lines:
                            modified = False
                            for item in affected_update:
                                if line.strip() == item["line"].strip():
                                    parts = line.strip().split("|")
                                    base_name = os.path.basename(filename_val)

                                    for i in range(7, 17):
                                        if (
                                            i < len(parts)
                                            and os.path.basename(parts[i].strip())
                                            == base_name
                                        ):
                                            ball_idx = 27 + (i - 7)
                                            total_idx = 37
                                            grade_idx = 48

                                            if ball_idx < len(parts):
                                                parts[ball_idx] = "1"
                                            if total_idx < len(parts):
                                                parts[total_idx] = (
                                                    str(int(parts[total_idx]) + 1)
                                                    if parts[total_idx].isdigit()
                                                    else "1"
                                                )
                                            if grade_idx < len(parts):
                                                new_total = (
                                                    int(parts[total_idx])
                                                    if parts[total_idx].isdigit()
                                                    else 0
                                                )
                                                parts[grade_idx] = str(
                                                    _state.utils.calculate_grade(new_total)
                                                )

                                            new_lines.append("|".join(parts))
                                            modified = True
                                            break
                            if not modified:
                                new_lines.append(line)

                        test_history_repo.replace_all_from_legacy_lines(db_path, new_lines)
                        return True

                    except Exception as e:
                        messagebox.showerror(
                            "Ошибка", f"Не удалось обновить статистику: {e}"
                        )
                        return False

                def save_answer_only():
                    """Сохранение ответа без каскадного обновления."""
                    filename_val = current_filename.get()
                    answer = current_answer.get().strip()
                    difficulty = current_difficulty.get().strip()

                    if not filename_val:
                        messagebox.showwarning("Предупреждение", "Файл не выбран")
                        return
                    if not answer:
                        messagebox.showwarning("Предупреждение", "Введите ответ")
                        return
                    if not difficulty.isdigit() or int(difficulty) not in [0, 1, 2, 3]:
                        messagebox.showwarning("Предупреждение", "Сложность: 0, 1, 2 или 3")
                        return

                    key_name = os.path.basename(filename_val)
                    task_path = filename_val.strip().replace("\\", "/").lstrip("/")
                    reference_level = difficulty
                    for task in list_tasks(_state.filepath):
                        if os.path.basename(task["image_path"]) == key_name:
                            task_path = task["image_path"]
                            reference_level = task["reference_level"]
                            break

                    upsert_task(_state.filepath, task_path, answer, difficulty, reference_level)
                    update_tree()
                    refresh_text_area()

                def save_changes_errors():
                    """Сохранение с каскадным обновлением."""
                    filename_val = current_filename.get()
                    answer = current_answer.get().strip()
                    difficulty = current_difficulty.get().strip()

                    if not filename_val:
                        messagebox.showwarning("Предупреждение", "Файл не выбран")
                        return
                    if not answer:
                        messagebox.showwarning("Предупреждение", "Введите ответ")
                        return
                    if not difficulty.isdigit() or int(difficulty) not in [0, 1, 2, 3]:
                        messagebox.showwarning("Предупреждение", "Сложность: 0, 1, 2 или 3")
                        return

                    if not show_cascade_preview(filename_val, answer):
                        return
                    if not apply_cascade_update(filename_val, answer):
                        return

                    key_name = os.path.basename(filename_val)
                    task_path = filename_val.strip().replace("\\", "/").lstrip("/")
                    reference_level = difficulty
                    for task in list_tasks(_state.filepath):
                        if os.path.basename(task["image_path"]) == key_name:
                            task_path = task["image_path"]
                            reference_level = task["reference_level"]
                            break

                    upsert_task(_state.filepath, task_path, answer, difficulty, reference_level)
                    update_tree()
                    refresh_text_area()

                def remove_selected_from_report():
                    """Удаление выбранного файла из отчёта об ошибках."""
                    selected_items = tree.selection()
                    if not selected_items:
                        messagebox.showwarning("Предупреждение", "Выберите строку")
                        return

                    values = tree.item(selected_items[0], "values")
                    if not values:
                        return

                    filename_val = values[0]

                    try:
                        log_repo.delete_mistakes_by_path(_state.filepath, filename_val)

                        update_tree()
                        current_filename.set("")
                        current_answer.set("")
                        current_difficulty.set("")
                        image_label.config(image="", text="")

                    except Exception as e:
                        messagebox.showerror("Ошибка", f"Не удалось сохранить:\n{e}")

                def remove_all_errors_global():
                    """Удаление всех ошибок из отчёта."""
                    if not messagebox.askyesno("Подтверждение", "Удалить ВСЕ ошибки?"):
                        return

                    try:
                        log_repo.delete_all_mistakes(_state.filepath)
                        update_tree()
                        current_filename.set("")
                        current_answer.set("")
                        current_difficulty.set("")
                        image_label.config(image="", text="")
                    except Exception as e:
                        messagebox.showerror("Ошибка", f"Не удалось сохранить:\n{e}")

                def update_tree():
                    """Обновление дерева ошибок."""
                    for item in tree.get_children():
                        tree.delete(item)

                    mistakes = log_repo.count_mistakes_per_task(_state.filepath)

                    ans_map = {}
                    for task in list_tasks(_state.filepath):
                        task_name = os.path.basename(task["image_path"])
                        ans_map[task_name] = (task["answer"], str(task["level"]))

                    data_list = []
                    for filename_val, count_errors in mistakes:
                        base = os.path.basename(filename_val)
                        answer = ans_map.get(base, ("Данного файла нет в ответах", " "))[0]
                        data_list.append((filename_val, answer, count_errors))

                    data_list.sort(key=lambda x: x[2], reverse=True)

                    filenames_sorted = sorted([f[0] for f in data_list])
                    all_error_filenames.clear()
                    all_error_filenames.extend(filenames_sorted)
                    filename_combo["values"] = filenames_sorted

                    for i, (filename_val, answer, count_errors) in enumerate(data_list):
                        tree.insert(
                            "",
                            "end",
                            text=i + 1,
                            values=(filename_val, answer, count_errors),
                        )

                def on_select(event):
                    """Обработка выбора элемента в дереве."""
                    selected_items = tree.selection()
                    if not selected_items:
                        return

                    values = tree.item(selected_items[0], "values")
                    if not values:
                        return

                    filename_val = values[0]
                    current_filename.set(filename_val)

                    base = os.path.basename(filename_val)
                    answer = " "
                    difficulty = "0"

                    for task in list_tasks(_state.filepath):
                        if os.path.basename(task["image_path"]) == base:
                            answer = task["answer"]
                            difficulty = str(task["level"])
                            break

                    current_answer.set(answer)
                    current_difficulty.set(difficulty)
                    errors_window.update_idletasks()

                    image_path = _state.filepath + filename_val
                    if os.path.exists(image_path):
                        try:
                            img = Image.open(image_path)
                            img.thumbnail((1000, 300), Image.Resampling.LANCZOS)
                            current_image[0] = ImageTk.PhotoImage(img, master=errors_window)
                            image_label.config(image=current_image[0], text="")
                        except Exception as e:
                            image_label.config(image="", text=f"Ошибка:\n{e}")
                            current_image[0] = None
                    else:
                        image_label.config(
                            image="", text=f"Файл не найден:\n{filename_val}"
                        )
                        current_image[0] = None

                def on_double_click(event):
                    """Обработка двойного клика - открытие окна рисования."""
                    selected_items = tree.selection()
                    if not selected_items:
                        return

                    values = tree.item(selected_items[0], "values")
                    if not values:
                        return

                    filename_val = values[0]
                    image_path = _state.filepath + filename_val

                    if not os.path.exists(image_path):
                        messagebox.showerror("Ошибка", f"Файл не найден:\n{image_path}")
                        return

                    open_drawing_window(image_path, filename_val)

                def open_drawing_window(image_path, filename_display):
                    """Открывает окно с изображением и возможностью рисования."""
                    draw_window = tk.Toplevel(errors_window)
                    draw_window.title(f"Черновик - {os.path.basename(filename_display)}")
                    draw_window.geometry("1200x800")


                    try:
                        pil_image = Image.open(image_path)
                    except Exception as e:
                        messagebox.showerror(
                            "Ошибка", f"Не удалось загрузить изображение:\n{e}"
                        )
                        draw_window.destroy()
                        return

                    canv = tk.Canvas(draw_window, bg="white", cursor="arrow")
                    canv.pack(fill="both", expand=True)

                    def draw_scaled_image():
                        """Рисует scaled image."""
                        try:
                            if not draw_window.winfo_exists():
                                return

                            canv.update()
                            canvas_w = canv.winfo_width()
                            canvas_h = canv.winfo_height()
                            if canvas_w < 50 or canvas_h < 50:
                                return

                            img_w, img_h = pil_image.size
                            img_ratio = img_w / img_h
                            max_img_height = int(canvas_h * 0.8)
                            max_img_width = int(canvas_w * 0.9)

                            if max_img_width / img_ratio <= max_img_height:
                                new_w = max_img_width
                                new_h = int(new_w / img_ratio)
                            else:
                                new_h = max_img_height
                                new_w = int(new_h * img_ratio)

                            resized_img = pil_image.resize(
                                (new_w, new_h), Image.Resampling.LANCZOS
                            )
                            draw_window.scaled_img = ImageTk.PhotoImage(
                                resized_img, master=draw_window
                            )

                            x_pos = (canvas_w - new_w) // 2
                            y_pos = (canvas_h - new_h) // 2

                            canv.delete("background")
                            canv.create_image(
                                x_pos,
                                y_pos,
                                anchor="nw",
                                image=draw_window.scaled_img,
                                tags=("background",),
                            )
                        except tk.TclError:

                            pass

                    draw_window.after(100, draw_scaled_image)

                    def paint(event):
                        """Paint."""
                        x1, y1 = (event.x - 2), (event.y - 2)
                        x2, y2 = (event.x + 2), (event.y + 2)
                        canv.create_oval(
                            x1,
                            y1,
                            x2,
                            y2,
                            fill="red",
                            outline="red",
                            width=2,
                            tags=("drawing",),
                        )

                    def erase(event):
                        """Erase."""
                        x, y = event.x, event.y
                        items = canv.find_overlapping(x - 15, y - 15, x + 15, y + 15)
                        for item in items:
                            if "drawing" in canv.gettags(item):
                                canv.delete(item)

                    canv.bind("<B1-Motion>", paint)
                    canv.bind("<B3-Motion>", erase)
                    canv.bind("<Button-3>", erase)

                def _ebtn(text, cmd, accent=False):
                    return tk.Button(
                        edit_frame, text=text, command=cmd,
                        font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                        bg=Theme.PRIMARY if accent else Theme.BG_PANEL,
                        fg="white" if accent else Theme.TEXT_PRIMARY,
                        activebackground=Theme.PRIMARY_HOVER if accent else Theme.BG_CARD,
                        activeforeground="white" if accent else Theme.TEXT_PRIMARY,
                        relief="flat", bd=0, cursor="hand2",
                        padx=8, pady=4,
                    )

                _ebtn("🔄 Каскадный пересчёт", save_changes_errors).grid(row=3, column=0, columnspan=2, pady=(15, 5), sticky=tk.EW, padx=5)
                _ebtn("💾 Сохранить ответ (без пересчёта)", save_answer_only).grid(row=4, column=0, columnspan=2, pady=(5, 5), sticky=tk.EW, padx=5)
                _ebtn("🗑 Убрать из отчёта", remove_selected_from_report).grid(row=5, column=0, columnspan=2, pady=(5, 5), sticky=tk.EW, padx=5)
                _ebtn("❌ Убрать все ошибки", remove_all_errors_global).grid(row=6, column=0, columnspan=2, pady=(5, 15), sticky=tk.EW, padx=5)

                tree.bind("<<TreeviewSelect>>", on_select)
                tree.bind("<Double-1>", on_double_click)
                update_tree()

            button_frame = tk.Frame(root, bg=Theme.BG_BASE)
            button_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=16)

            def _make_btn(text, cmd, accent=False):
                return tk.Button(
                    button_frame, text=text, command=cmd,
                    font=(Theme.FONT_FAMILY_UI, 12, "bold"),
                    bg=Theme.PRIMARY if accent else Theme.BG_PANEL,
                    fg="white" if accent else Theme.TEXT_PRIMARY,
                    activebackground=Theme.PRIMARY_HOVER if accent else Theme.BG_CARD,
                    activeforeground="white" if accent else Theme.TEXT_PRIMARY,
                    relief="flat", bd=0, cursor="hand2",
                    padx=20, pady=8, height=1,
                )

            _make_btn("💾 Сохранить изменения", save_text_area_changes, accent=True).pack(side=tk.LEFT, padx=(0, 10))
            _make_btn("➕ Добавить задачу", add_task_dialog).pack(side=tk.LEFT, padx=(0, 10))
            _make_btn("⚠ Управление ошибками", open_errors_window).pack(side=tk.LEFT, padx=(0, 10))
            _make_btn("🔄 Обновить", refresh_text_area).pack(side=tk.LEFT, padx=(0, 10))
            _make_btn("✕ Закрыть", close_without_saving).pack(side=tk.RIGHT)

        root = tk.Tk()
        root.title("Редактирование таблицы tasks")
        root.state("zoomed")
        root.configure(bg=Theme.BG_BASE)
        open_editor_window()
        root.mainloop()
