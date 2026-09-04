"""Auto-split from start.py (classes: OgeVariantWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.tasks_repository import get_answer_map
from app.core import test_history_repo
from app.core import settings_repo
from app.skills.labeler import SkillLabeler
from app.core.messaging import MessageManager
from app.chat.student_chat import StudentChatWindow


def _lookup_student_id(m):
    """Возвращает id ученика из таблицы students по (klass, lname, fname, och)."""
    db_path = os.path.join(_state.filepath, "database.db")
    if not os.path.exists(db_path) or len(m) < 4:
        return None
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute(
            "SELECT id FROM students "
            "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
            "AND COALESCE(och, '') = ? LIMIT 1",
            (m[0], m[1], m[2], m[3]),
        )
        row = c.fetchone()
        conn.close()
    except Exception as ex:
        print(f"Ошибка поиска student_id: {ex}")
        return None
    if not row:
        return None
    return int(row[0])


class OgeVariantWindow:
    """Полный сценарий прохождения варианта ОГЭ — от выбора варианта до выставления оценки и сохранения статистики."""

    def __init__(self):
        """Инициализирует виджет и раскладывает UI."""
        ctk.set_appearance_mode("Light")
        ctk.set_default_color_theme("blue")

        pending = _state.pending_test_data
        if not pending:
            return

        _state.utils.filelog("Формирую вариант")
        _state.students_data = []
        s = []

        m = [str(x).strip() for x in pending.get("student", [])]
        p = list(pending.get("images", []))

        _state.pending_test_data = None

        nvar = m[4].strip()

        student_key = f"{m[0]}_{m[1]}_{m[2]}_{m[3]}"
        sessions = _state.utils.load_sessions()
        theory_total = 0
        is_restoring = False
        saved_data = {}


        _state.theory_used_tasks.clear()
        _state.skills_updated_flag = False
        _state.total_spent_before = 0

        if student_key in sessions:
            if str(sessions[student_key]["variant"]) == str(nvar):
                saved_data = sessions[student_key]
                is_restoring = True
                p = saved_data["images"]
                theory_total = saved_data.get("theory_total", 0)


                _state.total_spent_before = saved_data.get("total_spent_before", 0)
                _state.task_elapsed_time = {
                    int(k): v for k, v in saved_data["elapsed_times"].items()
                }
        _state.start_time = time.perf_counter()

        _state.nachalo.withdraw()

        glavnoe = ctk.CTkToplevel()
        glavnoe.title(f"ОГЭ Информатика | Вариант №{nvar}")
        Utils.maximize_window(glavnoe)
        glavnoe.minsize(1000, 600)


        loading_label = ctk.CTkLabel(
            glavnoe, text="Загрузка теста...", font=(Theme.FONT_FAMILY_UI, 24)
        )
        loading_label.pack(expand=True)
        glavnoe.update()

        def build_test_interface():
            """Строит test interface."""
            nonlocal glavnoe, loading_label
            loading_label.destroy()

            glavnoe.grid_columnconfigure(0, weight=1)
            glavnoe.grid_columnconfigure(1, weight=0)
            glavnoe.grid_rowconfigure(0, weight=1)


            left_frame = ctk.CTkFrame(glavnoe, fg_color=Theme.BG_CARD)
            left_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)

            task_header = ctk.CTkFrame(
                left_frame, fg_color="white", height=60, corner_radius=10
            )
            task_header.pack(fill="x", pady=(0, 10))
            task_header.pack_propagate(False)

            task_title_label = ctk.CTkLabel(
                task_header, text="Задание № 1", font=Theme.CTK_LARGE, text_color=Theme.TEXT_PRIMARY
            )
            task_title_label.pack(side="left", padx=20, pady=10)

            timer_frame = ctk.CTkFrame(
                task_header,
                fg_color=Theme.BG_HOVER,
                corner_radius=12,
                border_width=2,
                border_color=Theme.BORDER,
            )
            timer_frame.pack(side="left", padx=40)

            timer_label = ctk.CTkLabel(
                timer_frame,
                text="00:00",
                font=(Theme.FONT_FAMILY_UI, 28, "bold"),
                text_color=Theme.TEXT_PRIMARY,
            )
            timer_label.pack(padx=15, pady=8)

            draft_btn_top = ctk.CTkButton(
                task_header,
                text="Черновик",
                width=120,
                height=40,
                fg_color=Theme.DANGER,
                hover_color=Theme.DANGER_HOVER,
                text_color="white",
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
                corner_radius=10,
                command=lambda: painting(),
            )
            draft_btn_top.pack(side="right", padx=(5, 20), pady=10)

            clear_btn = ctk.CTkButton(
                task_header,
                text="Очистить",
                width=100,
                height=40,
                fg_color=Theme.BORDER,
                hover_color=Theme.TEXT_MUTED,
                text_color=Theme.TEXT_PRIMARY,
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=14, weight="bold"),
                corner_radius=10,
                command=lambda: _clear_drawings(),
            )
            clear_btn.pack(side="right", padx=5, pady=10)


            def open_messages_window():
                """Открытие окна чата с учителем."""

                student_id = _lookup_student_id(m)
                if student_id is None:
                    messagebox.showerror("Ошибка", "Не удалось определить ученика")
                    return

                StudentChatWindow(glavnoe, student_id, m, _state.filepath)


                update_message_badge()

            def update_message_badge():
                """Обновление индикатора непрочитанных сообщений."""
                try:
                    student_id = _lookup_student_id(m)
                    if student_id:
                        db_path = os.path.join(_state.filepath, "database.db")
                        msg_manager = MessageManager(db_path)
                        unread_count = msg_manager.get_unread_count(student_id, for_student=True)

                        if unread_count > 0:
                            messages_btn.configure(text=f"Почта ({unread_count})")
                        else:
                            messages_btn.configure(text="Почта")
                except Exception as e:
                    print(f"Ошибка обновления индикатора: {e}")


            messages_btn = ctk.CTkButton(
                task_header,
                text="Почта",
                width=120,
                height=40,
                fg_color=Theme.PRIMARY,
                hover_color=Theme.PRIMARY_PRESSED,
                text_color="white",
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
                corner_radius=10,
                command=open_messages_window,
            )
            messages_btn.pack(side="right", padx=10, pady=10)


            update_message_badge()

            def open_theory_window():
                """Открывает theory window."""
                nonlocal theory_total
                theory_total += 1
                current_task_idx = _state.active_task if _state.active_task is not None else 0
                task_num = current_task_idx + 1
                _state.theory_used_tasks[task_num] = (
                    _state.theory_used_tasks.get(task_num, 0) + 1
                )
                theory_img_path = os.path.join(_state.filepath, "teoriya", f"{task_num}.jpg")

                if not os.path.exists(theory_img_path):
                    messagebox.showinfo(
                        "Теория",
                        f"Теоретический материал для задания №{task_num} пока отсутствует.",
                    )
                    return

                theory_win = tk.Toplevel()
                theory_win.title(f"Теория к заданию №{task_num}")
                theory_win.geometry("1000x800")


                t_canv = tk.Canvas(theory_win, bg="white")
                t_canv.pack(fill="both", expand=True)

                try:
                    original_image = Image.open(theory_img_path)
                    theory_win.image_ref = original_image

                    def resize_theory_image(event=None):
                        """Resize theory image."""
                        canvas_width = t_canv.winfo_width()
                        canvas_height = t_canv.winfo_height()
                        if canvas_width < 50 or canvas_height < 50:
                            return
                        img_w, img_h = original_image.size
                        ratio = min(canvas_width / img_w, canvas_height / img_h)
                        new_w = int(img_w * ratio * 0.95)
                        new_h = int(img_h * ratio * 0.95)
                        resized = original_image.resize(
                            (new_w, new_h), Image.Resampling.LANCZOS
                        )
                        tk_image = ImageTk.PhotoImage(resized)
                        t_canv.delete("all")
                        t_canv.create_image(
                            canvas_width // 2,
                            canvas_height // 2,
                            anchor="center",
                            image=tk_image,
                        )
                        t_canv.image = tk_image

                    t_canv.bind("<Configure>", resize_theory_image)
                except Exception as e:
                    messagebox.showerror("Ошибка", f"Не удалось открыть изображение: {e}")

            current_user_level = 0
            _state.plant_stage = 0
            try:
                db_path = os.path.join(_state.filepath, "database.db")
                if os.path.exists(db_path):
                    conn = sqlite3.connect(db_path)
                    c = conn.cursor()
                    c.execute(
                        "SELECT COALESCE(level, 0), COALESCE(plant_stage, 0) FROM students "
                        "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                        "AND COALESCE(och, '') = ? LIMIT 1",
                        (m[0], m[1], m[2], m[3]),
                    )
                    row = c.fetchone()
                    conn.close()
                    if row:
                        current_user_level = int(row[0])
                        _state.plant_stage = int(row[1])
            except Exception as e:
                print(f"Ошибка определения уровня ученика: {e}")

            permission_level = -1
            try:
                permission_level = settings_repo.get_int_setting(
                    _state.filepath, "theory_perm_level", -1
                )
            except Exception:
                permission_level = -1

            if permission_level != -1 and current_user_level <= permission_level:
                theory_btn = ctk.CTkButton(
                    task_header,
                    text="Теория",
                    width=120,
                    height=40,
                    fg_color=Theme.PRIMARY,
                    hover_color=Theme.PRIMARY_PRESSED,
                    text_color="white",
                    font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
                    corner_radius=10,
                    command=open_theory_window,
                )
                theory_btn.pack(side="right", padx=20, pady=10)

            image_container = ctk.CTkFrame(left_frame, fg_color="white", corner_radius=10)
            image_container.pack(fill="both", expand=True)

            image_canvas = tk.Canvas(image_container, bg="white", highlightthickness=0)
            image_canvas.pack(fill="both", expand=True, padx=5, pady=5)

            _plant_label = ctk.CTkLabel(left_frame, text="")
            try:
                from app.ui.plant_images import generate
                from customtkinter import CTkImage
                _plant_images = [
                    CTkImage(
                        light_image=generate(i),
                        dark_image=generate(i),
                        size=(100, 240),
                    )
                    for i in range(_state.plant_stage + 1)
                ]
                def _animate_plant(idx=0):
                    if idx <= _state.plant_stage:
                        _plant_label.configure(image=_plant_images[idx])
                        _plant_label.after(250, _animate_plant, idx + 1)
                _animate_plant()
            except Exception:
                pass
            _plant_label.place(x=5, rely=1.0, anchor="sw")
            _plant_label.tkraise()


            right_sidebar = ctk.CTkFrame(
                glavnoe, width=320, fg_color=Theme.BG_HOVER, corner_radius=0
            )
            right_sidebar.grid(row=0, column=1, sticky="nsew")
            right_sidebar.grid_propagate(False)

            info_frame = ctk.CTkFrame(right_sidebar, fg_color="white", corner_radius=10)
            info_frame.pack(fill="x", padx=10, pady=10)

            ctk.CTkLabel(
                info_frame, text=f"{m[1]} {m[2]}", font=Theme.CTK_LARGE, text_color=Theme.TEXT_PRIMARY
            ).pack(anchor="w", padx=15, pady=(10, 0))
            ctk.CTkLabel(
                info_frame,
                text=f"Класс: {m[0]} | Вариант: {nvar}",
                font=Theme.CTK_NORMAL,
                text_color=Theme.TEXT_TERTIARY,
            ).pack(anchor="w", padx=15, pady=(0, 10))

            answers_scroll = ctk.CTkScrollableFrame(right_sidebar, fg_color="transparent")
            answers_scroll.pack(fill="both", expand=True, padx=5, pady=5)

            inputs = []
            buttons_ui = []

            for i in range(10):
                row = ctk.CTkFrame(answers_scroll, fg_color="white", corner_radius=8)
                row.pack(fill="x", pady=3)

                btn = ctk.CTkButton(
                    row,
                    text=f"{i + 1}",
                    width=40,
                    height=40,
                    fg_color=Theme.BORDER,
                    text_color=Theme.TEXT_PRIMARY,
                    hover_color=Theme.BG_ACTIVE,
                    font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
                    corner_radius=10,
                )
                btn.pack(side="left", padx=5, pady=5)
                buttons_ui.append(btn)

                entry = ctk.CTkEntry(
                    row,
                    placeholder_text="Ответ",
                    height=35,
                    border_width=0,
                    fg_color=Theme.BG_CARD,
                )
                entry.pack(side="left", fill="x", expand=True, padx=5, pady=5)
                Theme.fix_cyrillic_input(entry)
                inputs.append(entry)

            bottom_frame = ctk.CTkFrame(right_sidebar, fg_color=Theme.BG_HOVER)
            bottom_frame.pack(side="bottom", fill="x", padx=10, pady=15)

            btn_later = ctk.CTkButton(
                bottom_frame,
                text="Отложить",
                command=lambda: save_for_later(),
                fg_color=Theme.WARNING,
                hover_color=Theme.WARNING_HOVER,
                height=45,
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
                corner_radius=10,
            )
            btn_later.pack(fill="x", pady=5)

            btn_finish = ctk.CTkButton(
                bottom_frame,
                text="Сдать работу",
                command=lambda: (save_to_file(), check_answers()),
                fg_color=Theme.SUCCESS,
                hover_color=Theme.SUCCESS,
                height=55,
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=18, weight="bold"),
                corner_radius=10,
            )
            btn_finish.pack(fill="x", pady=(5, 0))

            state = {
                "current_image_path": None,
                "current_pil_image": None,
                "current_photo_image": None,
                "canvas_image_id": None,
                "drawing_mode": False,
                "drawing_data": {},
            }
            _state.class_combobox = type("obj", (object,), {"get": lambda: m[0]})
            _state.surname_combobox = type("obj", (object,), {"get": lambda: m[1]})
            _state.name_combobox = type("obj", (object,), {"get": lambda: m[2]})
            _state.patronymic_combobox = type("obj", (object,), {"get": lambda: m[3]})
            data = m[5]

            def resize_image(event=None):
                """Resize image."""
                if not state["current_pil_image"]:
                    return
                image_canvas.update_idletasks()
                canvas_w = image_canvas.winfo_width()
                canvas_h = image_canvas.winfo_height()
                if canvas_w < 100 or canvas_h < 100:
                    return

                try:
                    _save_drawings(_state.active_task)
                    image_canvas.delete("drawing")

                    img_w, img_h = state["current_pil_image"].size
                    img_ratio = img_w / img_h
                    padding = 40
                    x_pos = canvas_w // 2
                    y_pos = 10

                    plant_h = 0
                    try:
                        plant_h = _plant_label.winfo_height() or 240
                    except Exception:
                        plant_h = 240
                    max_h = canvas_h - y_pos - plant_h - 5

                    new_w = canvas_w - padding
                    new_h = int(new_w / img_ratio)
                    if new_h > max_h:
                        new_h = max_h
                        new_w = int(new_h * img_ratio)

                    if new_w < 50 or new_h < 50:
                        return

                    resized = state["current_pil_image"].resize(
                        (new_w, new_h), Image.Resampling.LANCZOS
                    )
                    state["current_photo_image"] = ImageTk.PhotoImage(resized)
                    if state["canvas_image_id"]:
                        image_canvas.delete(state["canvas_image_id"])
                    state["canvas_image_id"] = image_canvas.create_image(
                        x_pos, y_pos, anchor="n", image=state["current_photo_image"]
                    )
                    _restore_drawings(_state.active_task)
                except Exception as e:
                    print(f"Ошибка ресайза: {e}")

            image_canvas.bind("<Configure>", resize_image)

            def _save_drawings(task_idx):
                if task_idx is None:
                    return
                items = image_canvas.find_withtag("drawing")
                coords_list = []
                for item in items:
                    coords = image_canvas.coords(item)
                    if len(coords) == 4:
                        coords_list.append(tuple(coords))
                state["drawing_data"][task_idx] = coords_list

            def _restore_drawings(task_idx):
                image_canvas.delete("drawing")
                if not state["drawing_mode"]:
                    return
                coords_list = state["drawing_data"].get(task_idx, [])
                for x1, y1, x2, y2 in coords_list:
                    image_canvas.create_oval(
                        x1, y1, x2, y2,
                        fill="red", outline="red", width=2, tags=("drawing",),
                    )

            def _clear_drawings():
                image_canvas.delete("drawing")
                if _state.active_task is not None:
                    state["drawing_data"][_state.active_task] = []

            def img(fle, n):
                """Img."""
                _save_drawings(_state.active_task)
                state["current_image_path"] = fle
                try:
                    state["current_pil_image"] = Image.open(fle)
                except Exception as e:
                    print(f"Ошибка загрузки {fle}: {e}")
                    return
                task_title_label.configure(text=f"Задание № {n}")
                try:
                    idx = int(n) - 1
                    for i, btn in enumerate(buttons_ui):
                        if i == idx:
                            btn.configure(fg_color=Theme.PRIMARY, text_color=Theme.TEXT_ON_PRIMARY)
                        elif inputs[i].get().strip():
                            btn.configure(fg_color=Theme.SUCCESS_LIGHT, text_color=Theme.SUCCESS)
                        else:
                            btn.configure(fg_color=Theme.BORDER, text_color=Theme.TEXT_PRIMARY)
                except Exception:
                    pass
                resize_image()
                task_idx = int(n) - 1 if n else None
                _restore_drawings(task_idx)

            def switch_task(task_number):
                """Switch task."""
                curr_t = time.perf_counter()
                if _state.active_task is not None:
                    elapsed = curr_t - _state.task_start_times[_state.active_task]
                    _state.task_elapsed_time[_state.active_task] = (
                        _state.task_elapsed_time.get(_state.active_task, 0) + elapsed
                    )
                _state.active_task = task_number
                _state.task_start_times[task_number] = curr_t

            for i in range(10):
                cmd = lambda x=i: (img(p[x], str(x + 1)), switch_task(x))
                buttons_ui[i].configure(command=cmd)

            def update_timer():
                """Обновляет timer."""
                elapsed = time.perf_counter() - _state.start_time + _state.total_spent_before
                minutes = int(elapsed // 60)
                seconds = int(elapsed % 60)
                timer_text = f"{minutes:02d}:{seconds:02d}"
                timer_label.configure(text=timer_text)

                if elapsed >= 3000:
                    timer_label.configure(text_color=Theme.DANGER)
                elif elapsed >= 1800:
                    timer_label.configure(text_color=Theme.WARNING)
                else:
                    timer_label.configure(text_color=Theme.TEXT_PRIMARY)

                glavnoe.after(1000, update_timer)

            update_timer()

            def painting():
                """Переключает режим рисования прямо на задании."""
                state["drawing_mode"] = not state["drawing_mode"]
                if state["drawing_mode"]:
                    draft_btn_top.configure(
                        text="🖊 Рисование",
                        fg_color=Theme.SUCCESS,
                        hover_color=Theme.SUCCESS,
                    )
                    image_canvas.configure(cursor=Utils.get_draw_cursor())
                else:
                    draft_btn_top.configure(
                        text="Черновик",
                        fg_color=Theme.DANGER,
                        hover_color=Theme.DANGER_HOVER,
                    )
                    image_canvas.configure(cursor="arrow")

            def _draw_paint(event):
                if not state["drawing_mode"]:
                    return
                x1, y1 = (event.x - 2), (event.y - 2)
                x2, y2 = (event.x + 2), (event.y + 2)
                image_canvas.create_oval(
                    x1, y1, x2, y2,
                    fill="red", outline="red", width=2,
                    tags=("drawing",),
                )
                if _state.active_task is not None:
                    if _state.active_task not in state["drawing_data"]:
                        state["drawing_data"][_state.active_task] = []
                    state["drawing_data"][_state.active_task].append((x1, y1, x2, y2))

            def _draw_erase(event):
                if not state["drawing_mode"]:
                    return
                x, y = event.x, event.y
                items = image_canvas.find_overlapping(x - 15, y - 15, x + 15, y + 15)
                for item in items:
                    if "drawing" in image_canvas.gettags(item):
                        image_canvas.delete(item)

            image_canvas.bind("<B1-Motion>", _draw_paint)
            image_canvas.bind("<B3-Motion>", _draw_erase)
            image_canvas.bind("<Button-3>", _draw_erase)


            def save_for_later():
                """Сохраняет for later."""
                if _state.active_task is not None:
                    current_t = time.perf_counter()
                    elapsed = current_t - _state.task_start_times[_state.active_task]
                    _state.task_elapsed_time[_state.active_task] = (
                        _state.task_elapsed_time.get(_state.active_task, 0) + elapsed
                    )


                session_duration = time.perf_counter() - _state.start_time

                current_answers = [entry.get() for entry in inputs]
                session_data = {
                    "variant": nvar,
                    "date": data,
                    "images": p,
                    "answers": current_answers,
                    "elapsed_times": _state.task_elapsed_time,
                    "theory_total": theory_total,

                    "total_spent_before": _state.total_spent_before + session_duration,
                }
                all_sessions = _state.utils.load_sessions()
                all_sessions[student_key] = session_data
                _state.utils.save_sessions(all_sessions)
                glavnoe.destroy()
                _state.nachalo.deiconify()

            def save_times():
                """Сохраняет times."""
                if _state.active_task is not None:
                    current_t = time.perf_counter()
                    elapsed = current_t - _state.task_start_times[_state.active_task]
                    _state.task_elapsed_time[_state.active_task] = (
                        _state.task_elapsed_time.get(_state.active_task, 0) + elapsed
                    )
                    _state.active_task = None
                all_tasks_times = [_state.task_elapsed_time.get(task, 0) for task in range(10)]
                return "|".join(
                    [
                        f"{t + 1}-{int(e // 60)}.{int(e % 60):02d}"
                        for t, e in enumerate(all_tasks_times)
                    ]
                )


            def save_to_file():
                """Сохраняет to file."""
                for e in inputs:
                    e.configure(state="disabled")
                btn_finish.configure(state="disabled")

                time_str = save_times()


                final_seconds = (time.perf_counter() - _state.start_time) + _state.total_spent_before
                _state.time_prohojdenye = (
                    f"{int(final_seconds // 60):02d}:{int(final_seconds % 60):02d}"
                )

                image_names = [os.path.basename(path) for path in p[:10]]
                correct_answers = {}
                try:
                    correct_answers = get_answer_map(_state.filepath)
                except Exception:
                    pass

                _state.total_score = 0
                _state.s = []
                bally_list = []


                task_results = []

                for i in range(10):
                    user_ans = inputs[i].get().strip().lower()
                    img_name = image_names[i]
                    right_ans = correct_answers.get(img_name)
                    is_solved = right_ans and user_ans == right_ans
                    if is_solved:
                        bally_list.append("1")
                        _state.s.append(1)
                        _state.total_score += 1
                    else:
                        bally_list.append("0")
                        _state.s.append(0)
                        _state.utils.oshibki(f"/{i + 1}/{img_name}\n")
                    task_results.append((i + 1, img_name, is_solved))


                Utils.update_student_skills_after_test(
                    student_key, task_results, _state.filepath, _state.theory_used_tasks
                )

                _state.grade = _state.utils.calculate_grade(_state.total_score)
                user_ans_log = [
                    inp.get().strip() if inp.get().strip() else "0" for inp in inputs
                ]
                comp_name = os.environ.get("COMPUTERNAME", socket.gethostname())

                per_task_times = []
                for token in str(time_str).split("|"):
                    if "-" in token:
                        per_task_times.append(token.split("-", 1)[1])
                    else:
                        per_task_times.append(token)
                while len(per_task_times) < 10:
                    per_task_times.append("0.00")

                tasks_payload = {}
                for i in range(10):
                    tasks_payload[str(i + 1)] = {
                        "image": image_names[i],
                        "answer": user_ans_log[i],
                        "is_solved": int(bally_list[i]) if bally_list[i].isdigit() else 0,
                        "time": per_task_times[i],
                        "theory_used": int(_state.theory_used_tasks.get(i + 1, 0)),
                    }

                _state.utils.delete_student_session(student_key)
                try:
                    student_id = _lookup_student_id(m) or 0
                    test_history_repo.insert_test_record(
                        os.path.join(_state.filepath, "database.db"),
                        student_id=student_id,
                        test_date=str(data).strip(),
                        duration=str(_state.time_prohojdenye),
                        total_score=_state.total_score,
                        grade=_state.grade,
                        theory_total=theory_total,
                        computer_name=comp_name,
                        tasks=tasks_payload,
                        explicit_id=int(nvar) if str(nvar).isdigit() else None,
                    )
                except Exception as e:
                    print(e)

                _state.utils.update_uchenik_progress()

                student_id = _lookup_student_id(m)
                _state.plant_stage = 0
                if student_id:
                    try:
                        db_path = os.path.join(_state.filepath, "database.db")
                        conn = sqlite3.connect(db_path)
                        c = conn.cursor()
                        c.execute(
                            "SELECT plant_stage FROM students WHERE id = ?",
                            (student_id,),
                        )
                        row = c.fetchone()
                        current_stage = int(row[0]) if row else 0
                        if _state.grade and _state.grade > 2 and current_stage < 7:
                            current_stage += 1
                            c.execute(
                                "UPDATE students SET plant_stage = ? WHERE id = ?",
                                (current_stage, student_id),
                            )
                            conn.commit()
                        _state.plant_stage = current_stage
                        conn.close()
                    except Exception as e:
                        print(f"Ошибка обновления plant_stage: {e}")

            def check_answers():
                """Проверяет answers."""
                res_win = ctk.CTkToplevel()
                res_win.title("Результат тестирования")
                res_win.geometry("750x650")
                res_win.resizable(False, False)
                res_win.attributes("-topmost", True)
                res_win.lift()
                res_win.focus_force()
                color = Theme.SUCCESS if _state.grade >= 4 else Theme.DANGER
                header_frame = ctk.CTkFrame(res_win, fg_color="white")
                header_frame.pack(fill="x", pady=(0, 10))
                ctk.CTkLabel(
                    header_frame,
                    text=f"Оценка: {_state.grade}",
                    font=(Theme.FONT_FAMILY_UI, 42, "bold"),
                    text_color=color,
                ).pack(pady=(25, 5))
                ctk.CTkLabel(
                    header_frame,
                    text=f"Правильных ответов: {_state.total_score} из 10",
                    font=(Theme.FONT_FAMILY_UI, 16),
                    text_color=Theme.TEXT_SECONDARY,
                ).pack(pady=(0, 5))
                ctk.CTkLabel(
                    header_frame,
                    text=f"Время: {_state.time_prohojdenye}",
                    font=(Theme.FONT_FAMILY_UI, 12),
                    text_color=Theme.TEXT_TERTIARY,
                ).pack(pady=(0, 15))

                fig = Figure(figsize=(7, 3.5), dpi=100, facecolor="white")
                ax = fig.add_subplot(111)
                ax.set_facecolor("white")
                display_s = _state.s if (_state.s and len(_state.s) == 10) else [0] * 10
                colors = [Theme.SUCCESS if val == 1 else Theme.DANGER for val in display_s]
                x_positions = list(range(1, 11))
                bars = ax.bar(
                    x_positions,
                    [1] * 10,
                    width=0.7,
                    color=colors,
                    edgecolor=Theme.TEXT_PRIMARY,
                    linewidth=2,
                    alpha=0.85,
                )
                for i, (bar, val) in enumerate(zip(bars, display_s)):
                    symbol = "✓" if val == 1 else "✗"
                    color_text = Theme.SUCCESS_HOVER if val == 1 else Theme.DANGER_HOVER
                    ax.text(
                        bar.get_x() + bar.get_width() / 2,
                        1.15,
                        symbol,
                        ha="center",
                        va="center",
                        fontsize=22,
                        fontweight="bold",
                        color=color_text,
                    )
                ax.set_xticks(x_positions)
                ax.set_ylim(0, 1.4)
                ax.spines["top"].set_visible(False)
                ax.spines["right"].set_visible(False)
                ax.spines["left"].set_visible(False)
                fig.tight_layout(pad=2)
                chart_frame = ctk.CTkFrame(res_win, fg_color="white")
                chart_frame.pack(fill="both", expand=True, padx=25, pady=(5, 15))
                canvas_chart = FigureCanvasTkAgg(fig, master=chart_frame)
                canvas_chart.draw()
                canvas_chart.get_tk_widget().pack(fill="both", expand=True)

                def close_all():
                    """Закрывает all."""
                    res_win.destroy()
                    glavnoe.destroy()
                    _state.nachalo.deiconify()

                ctk.CTkButton(
                    res_win,
                    text="Вернуться в меню",
                    command=close_all,
                    fg_color=Theme.TEXT_PRIMARY,
                    height=50,
                    font=(Theme.FONT_FAMILY_UI, 14, "bold"),
                    corner_radius=10,
                ).pack(pady=(0, 20), padx=40, fill="x")
                res_win.protocol("WM_DELETE_WINDOW", close_all)

            def exit_file():
                """Exit file."""
                if messagebox.askyesno("Выход", "Завершить тестирование без сохранения?"):
                    glavnoe.destroy()
                    _state.nachalo.deiconify()

            glavnoe.protocol("WM_DELETE_WINDOW", exit_file)
            if is_restoring:
                saved_ans = saved_data.get("answers", [])
                for i, ans in enumerate(saved_ans):
                    if i < len(inputs):
                        inputs[i].insert(0, ans)

            glavnoe.after(100, lambda: (img(p[0], "1"), switch_task(0)))


        glavnoe.after(50, build_test_interface)
