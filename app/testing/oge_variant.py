"""Auto-split from start.py (classes: OgeVariantWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.tasks_repository import get_answer_map
from app.core import test_history_repo
from app.core import settings_repo
from app.core import adaptive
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
        glavnoe.title(f"{_state.oge_title} | Вариант №{nvar}")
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

            zoom_btn = ctk.CTkButton(
                task_header,
                text="🔍−",
                width=48,
                height=40,
                fg_color=Theme.BORDER,
                hover_color=Theme.BG_ACTIVE,
                text_color=Theme.TEXT_PRIMARY,
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=15),
                corner_radius=10,
                command=lambda: toggle_compact(),
            )
            zoom_btn.pack(side="right", padx=2, pady=10)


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
                        size=(100, 175),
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

            voice_input_enabled = settings_repo.get_int_setting(
                _state.filepath, "voice_input", 0
            ) == 1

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

                if voice_input_enabled:
                    mic_btn = ctk.CTkButton(
                        row,
                        text="Mic",
                        width=40,
                        height=32,
                        fg_color=Theme.PRIMARY_LIGHT,
                        hover_color=Theme.PRIMARY,
                        text_color=Theme.PRIMARY,
                        font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11, weight="bold"),
                        corner_radius=8,
                    )
                    mic_btn.pack(side="right", padx=(0, 5), pady=5)
                else:
                    mic_btn = None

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

                if mic_btn is not None:
                    def _start_speech(ent=entry, mib=mic_btn):
                        mib.configure(state="disabled", fg_color=Theme.SUCCESS, text_color="white")
                        def _done(text):
                            ent.delete(0, "end")
                            ent.insert(0, text)
                            mib.configure(state="normal", fg_color=Theme.PRIMARY_LIGHT, text_color=Theme.PRIMARY)
                        def _error():
                            mib.configure(state="normal", fg_color=Theme.DANGER, text_color="white")
                            mib.after(500, lambda: mib.configure(fg_color=Theme.PRIMARY_LIGHT, text_color=Theme.PRIMARY))
                        from app.core.speech_input import start_recording
                        start_recording(_done, _error)

                    mic_btn.configure(command=_start_speech)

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
                "drawing_data": {},          # task_idx -> [(x1,y1,x2,y2), ...]
                "backup_drafts": {},         # task_idx -> [(x1,y1,x2,y2), ...] (несгораемый резерв на случай очистки)
                "compact_tasks": {},         # task_idx -> bool (уменьшено ли изображение)
            }
            _state.class_combobox = type("obj", (object,), {"get": lambda: m[0]})
            _state.surname_combobox = type("obj", (object,), {"get": lambda: m[1]})
            _state.name_combobox = type("obj", (object,), {"get": lambda: m[2]})
            _state.patronymic_combobox = type("obj", (object,), {"get": lambda: m[3]})
            data = m[5]

            def _is_compact():
                """Возвращает True, если текущее задание в компактном режиме."""
                return state["compact_tasks"].get(_state.active_task, False)

            def _update_zoom_btn():
                """Обновляет внешний вид кнопки 🔍 под текущее задание."""
                if _is_compact():
                    zoom_btn.configure(text="🔍+", fg_color=Theme.PRIMARY, text_color="white")
                else:
                    zoom_btn.configure(text="🔍−", fg_color=Theme.BORDER, text_color=Theme.TEXT_PRIMARY)

            def resize_image(event=None):
                """Resize image. В компактном режиме — 55%, прижато к верхнему левому углу."""
                if not state["current_pil_image"]:
                    return
                image_canvas.update_idletasks()
                canvas_w = image_canvas.winfo_width()
                canvas_h = image_canvas.winfo_height()
                if canvas_w < 100 or canvas_h < 100:
                    return

                try:
                    # Сохранять рисунки здесь НЕ нужно — вызывающий код делает это сам.
                    # Удаляем, чтобы перерисовать поверх нового положения картинки.
                    image_canvas.delete("drawing")

                    img_w, img_h = state["current_pil_image"].size
                    img_ratio = img_w / img_h

                    plant_h = 0
                    try:
                        plant_h = _plant_label.winfo_height() or 175
                    except Exception:
                        plant_h = 175

                    if _is_compact():
                        # Компактный режим: 55% ширины, верхний левый угол
                        scale = 0.55
                        padding = 10
                        x_pos = padding
                        y_pos = 10
                        max_w = int((canvas_w - padding) * scale)
                        max_h = int((canvas_h - y_pos - plant_h - 5) * scale)
                        new_w = max_w
                        new_h = int(new_w / img_ratio)
                        if new_h > max_h:
                            new_h = max_h
                            new_w = int(new_h * img_ratio)
                        anchor = "nw"
                    else:
                        # Нормальный режим: по центру, на весь экран
                        padding = 40
                        x_pos = canvas_w // 2
                        y_pos = 10
                        max_h = canvas_h - y_pos - plant_h - 5
                        new_w = canvas_w - padding
                        new_h = int(new_w / img_ratio)
                        if new_h > max_h:
                            new_h = max_h
                            new_w = int(new_h * img_ratio)
                        anchor = "n"

                    if new_w < 50 or new_h < 50:
                        return

                    resized = state["current_pil_image"].resize(
                        (new_w, new_h), Image.Resampling.LANCZOS
                    )
                    state["current_photo_image"] = ImageTk.PhotoImage(resized)
                    if state["canvas_image_id"]:
                        image_canvas.delete(state["canvas_image_id"])
                    state["canvas_image_id"] = image_canvas.create_image(
                        x_pos, y_pos, anchor=anchor, image=state["current_photo_image"]
                    )
                    # Восстанавливаем рисунки поверх новой позиции картинки
                    _restore_drawings(_state.active_task)
                except Exception as e:
                    print(f"Ошибка ресайза: {e}")

            image_canvas.bind("<Configure>", resize_image)

            def toggle_compact():
                """Переключает компактный режим только для текущего задания."""
                task_idx = _state.active_task
                if task_idx is None:
                    return
                state["compact_tasks"][task_idx] = not state["compact_tasks"].get(task_idx, False)
                _update_zoom_btn()
                resize_image()

            def _save_drawings(task_idx):
                """Сохраняет координаты рисунков для задачи перед переключением."""
                if task_idx is None:
                    return
                items = image_canvas.find_withtag("drawing")
                coords_list = []
                for item in items:
                    coords = image_canvas.coords(item)
                    if len(coords) == 4:
                        coords_list.append(tuple(coords))
                if coords_list:
                    state["drawing_data"][task_idx] = coords_list
                    state["backup_drafts"][task_idx] = list(coords_list)
                elif state.get("drawing_mode"):
                    # Ученик был в режиме рисования и всё стёр ластиком.
                    # Холст для ученика становится чистым, но в backup_drafts НЕ затираем ранее сделанные штрихи!
                    state["drawing_data"][task_idx] = []
                # Если холст пуст и drawing_mode выключен, ранее сохранённые данные НЕ затираются!

            def _restore_drawings(task_idx):
                """Восстанавливает рисунки для задачи после переключения."""
                image_canvas.delete("drawing")
                if task_idx is None:
                    return
                coords_list = state["drawing_data"].get(task_idx, [])
                if not coords_list:
                    return
                for x1, y1, x2, y2 in coords_list:
                    image_canvas.create_oval(
                        x1, y1, x2, y2,
                        fill="red", outline="red", width=2, tags=("drawing",),
                    )

            def _clear_drawings():
                """Очищает рисунки на текущем задании (холст очищается для ученика, но сохраняется в резерв)."""
                if _state.active_task is not None:
                    items = image_canvas.find_withtag("drawing")
                    coords_list = []
                    for item in items:
                        coords = image_canvas.coords(item)
                        if len(coords) == 4:
                            coords_list.append(tuple(coords))
                    if coords_list:
                        state["backup_drafts"][_state.active_task] = list(coords_list)
                    elif state["drawing_data"].get(_state.active_task):
                        state["backup_drafts"][_state.active_task] = list(state["drawing_data"][_state.active_task])

                    state["drawing_data"][_state.active_task] = []
                image_canvas.delete("drawing")

            def img(fle, n):
                """Img."""
                # 1. Сохраняем рисунки СТАРОГО задания (пока active_task ещё не изменился)
                _save_drawings(_state.active_task)
                # 2. Очищаем рисунки с канваса чтобы они не мешали при смене задания
                image_canvas.delete("drawing")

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
                # 3. Сохраняем время для старого задания, потом переключаем active_task
                curr_t = time.perf_counter()
                if _state.active_task is not None:
                    elapsed = curr_t - _state.task_start_times.get(_state.active_task, curr_t)
                    _state.task_elapsed_time[_state.active_task] = (
                        _state.task_elapsed_time.get(_state.active_task, 0) + elapsed
                    )
                new_task_idx = int(n) - 1 if n else None
                _state.active_task = new_task_idx
                if new_task_idx is not None:
                    _state.task_start_times[new_task_idx] = curr_t
                # 4. Обновляем кнопку зума и рендерим картинку нового задания
                _update_zoom_btn()
                # resize_image внутри себя вызывает _restore_drawings(active_task) —
                # это восстановит рисунки НОВОГО задания поверх картинки
                resize_image()

            def switch_task(task_number):
                """Switch task — время и active_task уже обработаны в img()."""
                pass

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
                if _state.active_task is not None:
                    _save_drawings(_state.active_task)

                state["drawing_mode"] = not state["drawing_mode"]
                if state["drawing_mode"]:
                    draft_btn_top.configure(
                        text="🖊 Рисование",
                        fg_color=Theme.SUCCESS,
                        hover_color=Theme.SUCCESS,
                    )
                    # Если на текущем задании есть черновик, но он ещё не отрисован на холсте
                    if _state.active_task is not None and not image_canvas.find_withtag("drawing"):
                        _restore_drawings(_state.active_task)
                else:
                    draft_btn_top.configure(
                        text="Черновик",
                        fg_color=Theme.DANGER,
                        hover_color=Theme.DANGER_HOVER,
                    )

            def _draw_paint(event):
                """Рисование на канвасе задания."""
                if not state["drawing_mode"]:
                    return
                x1, y1 = (event.x - 2), (event.y - 2)
                x2, y2 = (event.x + 2), (event.y + 2)
                image_canvas.create_oval(
                    x1, y1, x2, y2,
                    fill="red", outline="red", width=2,
                    tags=("drawing",),
                )
                # Сохраняем координаты
                if _state.active_task is not None:
                    if _state.active_task not in state["drawing_data"]:
                        state["drawing_data"][_state.active_task] = []
                    state["drawing_data"][_state.active_task].append((x1, y1, x2, y2))
                    if _state.active_task not in state["backup_drafts"]:
                        state["backup_drafts"][_state.active_task] = []
                    state["backup_drafts"][_state.active_task].append((x1, y1, x2, y2))

            def _draw_erase(event):
                """Стирание рисунков на канвасе задания."""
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
                    _save_drawings(_state.active_task)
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
                    "drawings": state["drawing_data"],
                    "backup_drafts": state["backup_drafts"],
                }
                all_sessions = _state.utils.load_sessions()
                all_sessions[student_key] = session_data
                _state.utils.save_sessions(all_sessions)
                glavnoe.destroy()
                _state.nachalo.withdraw()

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
                if _state.active_task is not None:
                    _save_drawings(_state.active_task)

                for e in inputs:
                    e.configure(state="disabled")
                btn_finish.configure(state="disabled")
                draft_btn_top.configure(state="disabled")
                messages_btn.configure(state="disabled")
                for btn in buttons_ui:
                    btn.configure(state="disabled")
                try:
                    theory_btn.configure(state="disabled")
                except NameError:
                    pass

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
                saved_test_id = None
                current_ay = getattr(_state, "current_academic_year", "") or ""
                try:
                    student_id = _lookup_student_id(m) or 0
                    saved_test_id = test_history_repo.insert_test_record(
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
                        academic_year=current_ay,
                    )
                except Exception as e:
                    print(e)

                # Сохраняем черновики ученика в отдельную базу drafts.db
                try:
                    cw = image_canvas.winfo_width() or 1000
                    ch = image_canvas.winfo_height() or 700
                    student_fio = f"{m[1]} {m[2]} {m[3]}".strip()
                    student_klass = m[0]
                    student_id = _lookup_student_id(m) or 0

                    drafts_to_save = {}
                    for i in range(10):
                        task_strokes = state["drawing_data"].get(i, [])
                        is_restored_from_backup = False
                        if not task_strokes or len(task_strokes) == 0:
                            backup_strokes = state["backup_drafts"].get(i, [])
                            if backup_strokes and len(backup_strokes) > 0:
                                task_strokes = backup_strokes
                                is_restored_from_backup = True

                        if task_strokes and len(task_strokes) > 0:
                            drafts_to_save[i + 1] = {
                                "strokes": task_strokes,
                                "image_path": image_names[i],
                                "student_answer": user_ans_log[i],
                                "is_solved": int(bally_list[i]) if bally_list[i].isdigit() else 0,
                                "canvas_width": cw,
                                "canvas_height": ch,
                                "was_erased_by_student": 1 if is_restored_from_backup else 0,
                            }

                    if drafts_to_save:
                        from app.core import drafts_repo
                        drafts_repo.save_test_drafts(
                            filepath=_state.filepath,
                            test_id=saved_test_id,
                            student_id=student_id,
                            student_name=student_fio,
                            klass=student_klass,
                            variant_num=str(nvar),
                            test_date=str(data).strip(),
                            drafts_by_task=drafts_to_save,
                        )
                except Exception as ex_drafts:
                    print(f"Ошибка сохранения черновиков в drafts.db: {ex_drafts}")

                state["saved_test_id"] = saved_test_id
                state["tasks_payload"] = tasks_payload
                state["drafts_to_save"] = drafts_to_save

                # После теста пересчитываем средний балл и динамический уровень.
                # Без pere_stat() уровень считался по устаревшему avg.
                try:
                    _state.utils.refresh_student_progress()
                except Exception as e:
                    print(f"Ошибка пересчёта среднего балла и уровня: {e}")
                    try:
                        _state.utils.filelog(
                            f"Ошибка пересчёта среднего балла и уровня: {e}"
                        )
                    except Exception:
                        pass

                # Проверяем решаемость заданий из варианта и при необходимости
                # корректируем их динамический уровень для следующих вариантов.
                if saved_test_id:
                    try:
                        changes = adaptive.recalculate_task_levels_after_test(
                            _state.filepath,
                            task_results,
                            academic_year=current_ay,
                        )
                        if changes:
                            summary = ", ".join(
                                f"{c['image_path']}: "
                                f"{c['old_level']}->{c['new_level']}"
                                for c in changes
                            )
                            try:
                                _state.utils.filelog(
                                    f"Автокорректировка уровней заданий: {summary}"
                                )
                            except Exception:
                                pass
                    except Exception as e:
                        print(f"Ошибка автокорректировки уровней заданий: {e}")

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
                Utils.maximize_window(res_win)
                res_win.resizable(True, True)
                res_win.attributes("-topmost", True)
                res_win.lift()
                res_win.focus_force()

                res_win.grid_rowconfigure(0, weight=0)  # header
                res_win.grid_rowconfigure(1, weight=3)  # chart
                res_win.grid_rowconfigure(2, weight=0)  # compliment
                res_win.grid_rowconfigure(3, weight=4)  # extra block
                res_win.grid_rowconfigure(4, weight=0)  # button
                res_win.grid_columnconfigure(0, weight=1)

                color = Theme.SUCCESS if _state.grade >= 4 else Theme.DANGER
                header_frame = ctk.CTkFrame(res_win, fg_color="white")
                header_frame.grid(row=0, column=0, sticky="ew", padx=0, pady=(0, 5))
                header_frame.grid_columnconfigure(0, weight=1)
                ctk.CTkLabel(
                    header_frame,
                    text=f"Оценка: {_state.grade}",
                    font=(Theme.FONT_FAMILY_UI, 42, "bold"),
                    text_color=color,
                ).grid(row=0, column=0, pady=(25, 5))
                ctk.CTkLabel(
                    header_frame,
                    text=f"Правильных ответов: {_state.total_score} из 10",
                    font=(Theme.FONT_FAMILY_UI, 16),
                    text_color=Theme.TEXT_SECONDARY,
                ).grid(row=1, column=0, pady=(0, 5))
                ctk.CTkLabel(
                    header_frame,
                    text=f"Время: {_state.time_prohojdenye}",
                    font=(Theme.FONT_FAMILY_UI, 12),
                    text_color=Theme.TEXT_TERTIARY,
                ).grid(row=2, column=0, pady=(0, 15))

                display_s = _state.s if (_state.s and len(_state.s) == 10) else [0] * 10

                def _interpolate(c1, c2, t):
                    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
                    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
                    r = int(r1 + (r2 - r1) * t)
                    g = int(g1 + (g2 - g1) * t)
                    b = int(b1 + (b2 - b1) * t)
                    return f"#{r:02x}{g:02x}{b:02x}"

                chart_frame = ctk.CTkFrame(res_win, fg_color="white")
                chart_frame.grid(row=1, column=0, sticky="nsew", padx=25, pady=(0, 5))
                chart_frame.grid_rowconfigure(0, weight=1)
                chart_frame.grid_columnconfigure(0, weight=1)

                canv = tk.Canvas(chart_frame, bg="white", highlightthickness=0)
                canv.grid(row=0, column=0, sticky="nsew")

                def _draw_chart():
                    canv.update()
                    cw = canv.winfo_width()
                    ch = canv.winfo_height()
                    if cw < 50 or ch < 50:
                        canv.after(50, _draw_chart)
                        return

                    num_bars = 10
                    bar_w = int(cw * 0.055)
                    gap = int((cw - num_bars * bar_w) / (num_bars + 1))
                    max_h = int(ch * 0.8)
                    base_y = ch - 40

                    green_light = "#DFF6DD"
                    green_dark = "#0E6E0E"
                    red_light = "#FFCCCC"
                    red_dark = "#FF0000"

                    for i in range(num_bars):
                        val = display_s[i]
                        x0 = gap + i * (bar_w + gap)
                        bar_h = int(max_h * (0.5 + 0.5 * (1 if val == 1 else 0.5)))
                        y0 = base_y - bar_h

                        light_c = green_light if val == 1 else red_light
                        dark_c = green_dark if val == 1 else red_dark

                        for step in range(bar_h):
                            t = step / bar_h
                            color = _interpolate(dark_c, light_c, t)
                            canv.create_line(
                                x0, y0 + step, x0 + bar_w, y0 + step,
                                fill=color, width=1,
                                tags=("bar", f"bar_{i}")
                            )

                        symbol = "✓" if val == 1 else "✗"
                        sym_color = green_dark if val == 1 else red_dark
                        canv.create_text(
                            x0 + bar_w // 2, y0 - 8,
                            text=symbol, font=(Theme.FONT_FAMILY_UI, 16, "bold"),
                            fill=sym_color, tags=("bar", f"bar_{i}")
                        )
                        canv.create_text(
                            x0 + bar_w // 2, base_y + 10,
                            text=str(i + 1), font=(Theme.FONT_FAMILY_UI, 11),
                            fill=Theme.TEXT_PRIMARY, tags=("bar", f"bar_{i}")
                        )

                    canv.create_text(
                        cw // 2, base_y + 28,
                        text="💡 Нажмите на любой столбик для просмотра решения и черновика",
                        font=(Theme.FONT_FAMILY_UI, 11),
                        fill=Theme.TEXT_SECONDARY, tags=("chart_hint",)
                    )

                canv.configure(cursor="hand2")
                canv.after(50, _draw_chart)

                def _on_bar_click(event):
                    canv.update()
                    cw = canv.winfo_width()
                    num_bars = 10
                    bar_w = int(cw * 0.055)
                    gap = int((cw - num_bars * bar_w) / (num_bars + 1))
                    for i in range(num_bars):
                        x0 = gap + i * (bar_w + gap)
                        if x0 <= event.x <= x0 + bar_w:
                            _open_draft_review(i)
                            break

                canv.bind("<Button-1>", _on_bar_click)

                compliment_frame = ctk.CTkFrame(res_win, fg_color="white", corner_radius=10)
                compliment_frame.grid(row=2, column=0, sticky="ew", padx=25, pady=(0, 5))
                compliment_frame.grid_columnconfigure(0, weight=1)

                from app.testing.compliments import pick_compliment
                student_firstname = m[2] if len(m) > 2 else ""
                compliment_text = pick_compliment(
                    name=student_firstname,
                    grade=_state.grade,
                    score=_state.total_score,
                    total=10,
                    time_str=_state.time_prohojdenye,
                    scores=display_s,
                )
                ctk.CTkLabel(
                    compliment_frame,
                    text=compliment_text,
                    font=(Theme.FONT_FAMILY_UI, 18),
                    text_color=Theme.TEXT_PRIMARY,
                    wraplength=900,
                    justify="center",
                ).grid(row=0, column=0, padx=25, pady=18)

                from app.testing.recommendations import generate_recommendations

                theory_available = False
                try:
                    from app.core import settings_repo
                    perm_level = settings_repo.get_int_setting(
                        _state.filepath, "theory_perm_level", -1
                    )
                    theory_available = perm_level != -1 and (
                        current_user_level <= perm_level
                    )
                except Exception:
                    pass

                current_tasks: dict[str, dict] = {}
                image_names = [os.path.basename(path) for path in p[:10]]
                for i in range(10):
                    current_tasks[str(i + 1)] = {
                        "image": image_names[i],
                        "is_solved": _state.s[i] if i < len(_state.s) else 0,
                        "theory_used": _state.theory_used_tasks.get(i + 1, 0),
                    }

                student_id = _lookup_student_id(m) or 0
                db_path = os.path.join(_state.filepath, "database.db")
                recommendations = generate_recommendations(
                    db_path=db_path,
                    student_id=student_id,
                    scores=_state.s if _state.s else [0] * 10,
                    grade=_state.grade,
                    time_str=_state.time_prohojdenye,
                    theory_used_tasks=_state.theory_used_tasks,
                    current_tasks=current_tasks,
                    level=current_user_level,
                    theory_available=theory_available,
                )

                extra_frame = ctk.CTkFrame(res_win, fg_color="white", corner_radius=10)
                extra_frame.grid(row=3, column=0, sticky="nsew", padx=25, pady=(0, 5))
                extra_frame.grid_columnconfigure(0, weight=1)
                extra_frame.grid_rowconfigure(0, weight=1)

                extra_canvas = tk.Canvas(extra_frame, bg="white", highlightthickness=0)
                extra_canvas.grid(row=0, column=0, sticky="nsew")

                extra_scroll = ttk.Scrollbar(
                    extra_frame, orient="vertical", command=extra_canvas.yview
                )
                extra_scroll.grid(row=0, column=1, sticky="ns")
                extra_canvas.configure(yscrollcommand=extra_scroll.set)

                scrollable_inner = ctk.CTkFrame(
                    extra_canvas, fg_color="white", corner_radius=0
                )
                scrollable_inner_window = extra_canvas.create_window(
                    (0, 0), window=scrollable_inner, anchor="nw", tags="inner"
                )

                header_label = ctk.CTkLabel(
                    scrollable_inner,
                    text="Рекомендации",
                    font=(Theme.FONT_FAMILY_UI, 16, "bold"),
                    text_color=Theme.TEXT_PRIMARY,
                )
                header_label.grid(row=0, column=0, sticky="w", padx=15, pady=(12, 4))

                sep = ctk.CTkFrame(
                    scrollable_inner, fg_color=Theme.BORDER, height=1
                )
                sep.grid(row=1, column=0, sticky="ew", padx=15, pady=(0, 6))

                for idx, rec_text in enumerate(recommendations):
                    rec_frame = ctk.CTkFrame(
                        scrollable_inner, fg_color=Theme.BG_CARD, corner_radius=8
                    )
                    rec_frame.grid(
                        row=idx + 2, column=0, sticky="ew",
                        padx=15, pady=(0, 4),
                    )
                    rec_frame.grid_columnconfigure(0, weight=1)

                    ctk.CTkLabel(
                        rec_frame,
                        text=f"•  {rec_text}",
                        font=(Theme.FONT_FAMILY_UI, 12),
                        text_color=Theme.TEXT_PRIMARY,
                        wraplength=700,
                        justify="left",
                    ).grid(row=0, column=0, sticky="w", padx=12, pady=6)

                def _configure_inner(event=None):
                    scrollable_inner.update_idletasks()
                    extra_canvas.configure(scrollregion=extra_canvas.bbox("all"))

                scrollable_inner.bind("<Configure>", _configure_inner)

                def _configure_canvas(event=None):
                    extra_canvas.itemconfig(
                        scrollable_inner_window, width=extra_canvas.winfo_width()
                    )

                extra_canvas.bind("<Configure>", _configure_canvas)

                def _on_mousewheel(event):
                    extra_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

                extra_canvas.bind("<MouseWheel>", _on_mousewheel)
                extra_canvas.bind("<Button-4>", lambda e: extra_canvas.yview_scroll(-1, "units"))
                extra_canvas.bind("<Button-5>", lambda e: extra_canvas.yview_scroll(1, "units"))

                def _open_draft_review(task_idx):
                    """Открывает стандартное окно просмотра черновиков (DraftReviewWindow)."""
                    res_win.withdraw()

                    student_fio = f"{m[1]} {m[2]} {m[3]}".strip() if len(m) > 3 else "Ученик"
                    student_klass = m[0] if len(m) > 0 else ""
                    student_id = _lookup_student_id(m) or 0

                    active_tasks = state.get("tasks_payload") or current_tasks
                    active_drafts = state.get("drafts_to_save") or {}
                    test_id = state.get("saved_test_id")

                    test_info = {
                        "test_id": test_id,
                        "student_id": student_id,
                        "student_name": student_fio,
                        "klass": student_klass,
                        "variant_num": str(nvar),
                        "test_date": str(data).strip(),
                        "total_score": _state.total_score,
                        "grade": _state.grade,
                        "tasks": active_tasks,
                        "drafts": active_drafts,
                    }

                    def _on_review_closed():
                        try:
                            res_win.deiconify()
                            res_win.after(50, lambda: Utils.maximize_window(res_win))
                        except Exception:
                            pass

                    try:
                        from app.testing.draft_review import DraftReviewWindow
                    except ImportError:
                        from app.testing.draft_review import DraftReviewWindow

                    DraftReviewWindow(
                        parent=res_win,
                        test_info=test_info,
                        initial_task_idx=task_idx,
                        on_close=_on_review_closed,
                    )

                def _open_retry_review(task_idx):
                    return _open_draft_review(task_idx)

                def close_all():
                    """Закрывает all."""
                    res_win.destroy()
                    glavnoe.destroy()
                    _state.nachalo.withdraw()

                btn_frame = ctk.CTkFrame(res_win, fg_color="transparent")
                btn_frame.grid(row=4, column=0, sticky="ew", padx=40, pady=(0, 25))
                btn_frame.grid_columnconfigure(0, weight=1)
                ctk.CTkButton(
                    btn_frame,
                    text="Вернуться в меню",
                    command=close_all,
                    fg_color=Theme.TEXT_PRIMARY,
                    height=50,
                    font=(Theme.FONT_FAMILY_UI, 14, "bold"),
                    corner_radius=10,
                ).grid(row=0, column=0, sticky="ew")
                res_win.protocol("WM_DELETE_WINDOW", close_all)

            def exit_file():
                """Exit file."""
                if messagebox.askyesno("Выход", "Завершить тестирование без сохранения?"):
                    glavnoe.destroy()
                    _state.nachalo.withdraw()

            glavnoe.protocol("WM_DELETE_WINDOW", exit_file)
            if is_restoring:
                saved_ans = saved_data.get("answers", [])
                for i, ans in enumerate(saved_ans):
                    if i < len(inputs):
                        inputs[i].insert(0, ans)
                if "drawings" in saved_data and isinstance(saved_data["drawings"], dict):
                    state["drawing_data"] = {
                        int(k): v for k, v in saved_data["drawings"].items() if str(k).isdigit()
                    }
                if "backup_drafts" in saved_data and isinstance(saved_data["backup_drafts"], dict):
                    state["backup_drafts"] = {
                        int(k): v for k, v in saved_data["backup_drafts"].items() if str(k).isdigit()
                    }
                elif state["drawing_data"]:
                    state["backup_drafts"] = {k: list(v) for k, v in state["drawing_data"].items()}

            glavnoe.after(100, lambda: (img(p[0], "1"), switch_task(0)))


        glavnoe.after(50, build_test_interface)
