"""Auto-split from start.py (classes: ImageViewer, TaskImageSelector)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.toplevel_mixin import SafeCTkToplevelMixin


class ImageViewer(SafeCTkToplevelMixin):
    """Окно для просмотра изображения задания в полном размере с возможностью рисования."""

    def __init__(self, parent, image_path, title="Просмотр изображения"):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.image_path = image_path
        self.title = title
        self.pil_image = None

        self.window = ctk.CTkToplevel(parent)
        self.window.title(f"{title} (ЛКМ - Рисовать, ПКМ - Стереть)")
        self.window.geometry("1200x800")

        self._init_safe_window()

        self.window.lift()
        self.window.attributes('-topmost', True)
        self._safe_after(100, lambda: self._safe_set_topmost(False))
        self.window.focus_force()

        self._create_widgets()
        self._load_image()

    def _create_widgets(self):
        """Создание виджетов окна."""

        header_frame = ctk.CTkFrame(self.window, fg_color="#0078D4", height=50, corner_radius=0)
        header_frame.pack(fill="x", side="top")
        header_frame.pack_propagate(False)

        ctk.CTkLabel(
            header_frame,
            text=self.title,
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color="white"
        ).pack(side="left", padx=20, pady=10)

        close_btn = ctk.CTkButton(
            header_frame,
            text="✕",
            width=40,
            height=40,
            fg_color="transparent",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(size=20),
            command=self._on_closing
        )
        close_btn.pack(side="right", padx=10, pady=5)


        clear_btn = ctk.CTkButton(
            header_frame,
            text="Очистить",
            width=100,
            height=40,
            fg_color="#DC3545",
            hover_color="#C82333",
            text_color="white",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._clear_drawings
        )
        clear_btn.pack(side="right", padx=5, pady=5)


        save_btn = ctk.CTkButton(
            header_frame,
            text="Сохранить",
            width=100,
            height=40,
            fg_color="#28A745",
            hover_color="#218838",
            text_color="white",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._save_image
        )
        save_btn.pack(side="right", padx=5, pady=5)


        self.canvas = tk.Canvas(self.window, bg="white", highlightthickness=0, cursor="arrow")
        self.canvas.pack(fill="both", expand=True)


        self.canvas.bind("<B1-Motion>", self._paint)
        self.canvas.bind("<B3-Motion>", self._erase)
        self.canvas.bind("<Button-3>", self._erase)

    def _load_image(self):
        """Загрузка и отображение изображения."""
        try:
            from PIL import Image, ImageTk

            self.pil_image = Image.open(self.image_path)


            self._safe_after(100, self._draw_scaled_image)

        except Exception as e:
            label = tk.Label(
                self.canvas,
                text=f"Ошибка загрузки изображения:\n{str(e)}",
                font=("Segoe UI", 14),
                fg="#FF0000",
                bg="white"
            )
            self.canvas.create_window(
                self.canvas.winfo_width() // 2,
                self.canvas.winfo_height() // 2,
                window=label
            )

    def _draw_scaled_image(self):
        """Отрисовка масштабированного изображения на canvas."""
        if not self.pil_image:
            return

        self.canvas.update()
        canvas_w = self.canvas.winfo_width()
        canvas_h = self.canvas.winfo_height()

        if canvas_w < 50 or canvas_h < 50:
            return

        img_w, img_h = self.pil_image.size
        img_ratio = img_w / img_h


        max_img_width = canvas_w - 100
        max_img_height = canvas_h - 100

        if max_img_width / img_ratio <= max_img_height:
            new_w = max_img_width
            new_h = int(new_w / img_ratio)
        else:
            new_h = max_img_height
            new_w = int(new_h * img_ratio)

        resized_img = self.pil_image.resize((new_w, new_h), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(resized_img, master=self.window)

        x_pos = (canvas_w - new_w) // 2
        y_pos = (canvas_h - new_h) // 2


        self.canvas.delete("image")


        self.canvas.create_image(x_pos, y_pos, anchor="nw", image=self.photo, tags="image")

        self.canvas.image = self.photo

    def _paint(self, event):
        """Рисование на canvas."""
        x1, y1 = (event.x - 2), (event.y - 2)
        x2, y2 = (event.x + 2), (event.y + 2)
        self.canvas.create_oval(
            x1, y1, x2, y2,
            fill="red",
            outline="red",
            width=2,
            tags="drawing"
        )

    def _erase(self, event):
        """Стирание рисунков на canvas."""
        x, y = event.x, event.y
        items = self.canvas.find_overlapping(x - 15, y - 15, x + 15, y + 15)
        for item in items:
            if "drawing" in self.canvas.gettags(item):
                self.canvas.delete(item)

    def _clear_drawings(self):
        """Очистка всех рисунков."""
        self.canvas.delete("drawing")

    def _save_image(self):
        """Сохранение изображения с рисунками на диск."""
        try:
            from tkinter import filedialog
            from PIL import ImageGrab


            filename = os.path.basename(self.image_path)
            name_without_ext = os.path.splitext(filename)[0]
            save_path = filedialog.asksaveasfilename(
                defaultextension=".png",
                initialfile=f"{name_without_ext}_annotated.png",
                filetypes=[("PNG files", "*.png"), ("JPEG files", "*.jpg"), ("All files", "*.*")]
            )

            if save_path:

                x = self.canvas.winfo_rootx()
                y = self.canvas.winfo_rooty()
                w = self.canvas.winfo_width()
                h = self.canvas.winfo_height()


                screenshot = ImageGrab.grab(bbox=(x, y, x + w, y + h))
                screenshot.save(save_path)

                messagebox.showinfo("Успех", f"Изображение сохранено:\n{save_path}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка сохранения изображения:\n{e}")


class TaskImageSelector(SafeCTkToplevelMixin):
    """Окно для выбора изображения задания из тестов ученика."""

    def __init__(self, parent, student_id, filepath, callback, current_variant=None, active_variant_data=None):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.student_id = student_id
        self.filepath = filepath
        self.callback = callback
        self.db_path = os.path.join(filepath, "database.db")
        self.current_variant = current_variant
        self.active_variant_data = active_variant_data
        self.task_scores = {}
        self.task_student_answers = {}
        self.task_correct_answers = {}

        self.window = ctk.CTkToplevel(parent)
        self.window.title("Выбор изображения задания")
        self.window.geometry("1200x700")

        self._init_safe_window()

        self.window.lift()
        self.window.attributes('-topmost', True)
        self._safe_after(100, lambda: self._safe_set_topmost(False))
        self.window.focus_force()

        self._create_widgets()
        self._load_tests()

    def _create_widgets(self):
        """Создание виджетов окна."""

        header_frame = ctk.CTkFrame(self.window, fg_color="#0078D4", height=60, corner_radius=0)
        header_frame.pack(fill="x", side="top")
        header_frame.pack_propagate(False)

        ctk.CTkLabel(
            header_frame,
            text="Выберите задание из тестов ученика",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color="white"
        ).pack(side="left", padx=20, pady=15)

        close_btn = ctk.CTkButton(
            header_frame,
            text="✕",
            width=40,
            height=40,
            fg_color="transparent",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(size=20),
            command=self._on_closing
        )
        close_btn.pack(side="right", padx=10, pady=10)


        main_container = ctk.CTkFrame(self.window, fg_color="white")
        main_container.pack(fill="both", expand=True)


        left_panel = ctk.CTkFrame(main_container, fg_color="#F5F5F5", width=300)
        left_panel.pack(side="left", fill="both", padx=0, pady=0)
        left_panel.pack_propagate(False)

        ctk.CTkLabel(
            left_panel,
            text="Тесты ученика",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color="#333333"
        ).pack(padx=15, pady=15, anchor="w")


        self.tests_frame = ctk.CTkScrollableFrame(
            left_panel,
            fg_color="#F5F5F5"
        )
        self.tests_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))


        right_panel = ctk.CTkFrame(main_container, fg_color="white")
        right_panel.pack(side="right", fill="both", expand=True, padx=0, pady=0)

        self.tasks_label = ctk.CTkLabel(
            right_panel,
            text="Выберите тест слева",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color="#333333"
        )
        self.tasks_label.pack(padx=15, pady=15, anchor="w")


        self.tasks_frame = ctk.CTkScrollableFrame(
            right_panel,
            fg_color="white"
        )
        self.tasks_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    def _load_tests(self):
        """Загрузка списка тестов ученика из statistic.txt."""

        if self.active_variant_data:
            self._show_active_variant()
            return

        try:

            tests = self._load_tests_from_statistic()

            if not tests:
                if self.current_variant:
                    ctk.CTkLabel(
                        self.tests_frame,
                        text=f"Тест с вариантом {self.current_variant} не найден",
                        font=ctk.CTkFont(family="Segoe UI", size=12),
                        text_color="#999999"
                    ).pack(pady=20)
                else:
                    ctk.CTkLabel(
                        self.tests_frame,
                        text="У ученика пока нет пройденных тестов",
                        font=ctk.CTkFont(family="Segoe UI", size=12),
                        text_color="#999999"
                    ).pack(pady=20)
                return


            if self.current_variant and len(tests) > 0:
                self._show_test_tasks(tests[0])
            else:

                for test in tests:
                    self._create_test_item(test)

        except Exception as e:
            ctk.CTkLabel(
                self.tests_frame,
                text=f"Ошибка загрузки тестов:\n{str(e)}",
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color="#FF0000"
            ).pack(pady=20)

    def _load_tests_from_statistic(self):
        """Загрузка тестов из statistic.txt (резервный источник данных)."""
        tests = []
        statistic_path = os.path.join(self.filepath, "variant", "statistic.txt")

        if not os.path.exists(statistic_path):
            return tests

        try:

            student_info = None
            ucheniki_path = os.path.join(self.filepath, "ucheniki.txt")
            with open(ucheniki_path, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 7:
                        try:
                            if int(parts[6]) == self.student_id:
                                student_info = {
                                    'class': parts[0].strip(),
                                    'lname': parts[1].strip(),
                                    'fname': parts[2].strip(),
                                    'och': parts[3].strip()
                                }
                                break
                        except (ValueError, IndexError):
                            continue

            if not student_info:
                return tests

            with open(statistic_path, "r", encoding="cp1251", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue

                    parts = line.split("|")
                    if len(parts) < 49:
                        continue


                    class_name = parts[3].strip()
                    lname = parts[4].strip()
                    fname = parts[5].strip()
                    och = parts[6].strip()

                    if (class_name == student_info['class'] and
                        lname == student_info['lname'] and
                        fname == student_info['fname'] and
                        och == student_info['och']):

                        variant_number = parts[0].strip()
                        test_date = parts[2].strip()


                        if self.current_variant and variant_number != str(self.current_variant):
                            continue


                        test_dict = {
                            'test_id': variant_number,
                            'variant_number': variant_number,
                            'test_date': test_date,
                        }


                        for i in range(10):
                            task_file = parts[7 + i].strip() if len(parts) > 7 + i else ""
                            test_dict[f'task_file_{i + 1}'] = task_file


                        student_answers = []
                        for i in range(10):
                            answer_str = parts[17 + i].strip() if len(parts) > 17 + i else ""
                            student_answers.append(answer_str)


                        scores = []
                        for i in range(10):
                            score_str = parts[27 + i].strip() if len(parts) > 27 + i else "1"
                            try:
                                score = int(score_str)
                            except ValueError:
                                score = 1
                            scores.append(score)


                        self.task_scores[variant_number] = scores


                        if not hasattr(self, 'task_student_answers'):
                            self.task_student_answers = {}
                        self.task_student_answers[variant_number] = student_answers

                        tests.append(test_dict)


            tests.sort(key=lambda x: x['test_date'], reverse=True)


            if self.current_variant and tests:
                tests = [tests[0]]

        except Exception as e:
            print(f"Ошибка загрузки из statistic.txt: {e}")
            import traceback
            traceback.print_exc()

        return tests

    def _load_correct_answers_for_test(self, test):
        """Загрузка правильных ответов для заданий теста из Otvet.txt."""
        correct_answers = []

        try:

            answers_dict = {}
            lines = _state.utils.load_encrypted(_state.filename, _state.key)
            for line in lines:
                parts = line.strip().split()
                if len(parts) >= 2:
                    answers_dict[parts[0]] = parts[1].lower()


            for i in range(1, 11):
                task_file = test.get(f'task_file_{i}', '')
                if task_file:
                    correct_answer = answers_dict.get(task_file, '')
                    correct_answers.append(correct_answer)
                else:
                    correct_answers.append('')


            test_id = test['test_id']
            self.task_correct_answers[test_id] = correct_answers

        except Exception as e:
            print(f"Ошибка загрузки правильных ответов: {e}")
            import traceback
            traceback.print_exc()

            correct_answers = [''] * 10
            test_id = test['test_id']
            self.task_correct_answers[test_id] = correct_answers

        return correct_answers

    def _create_test_item(self, test):
        """Создание элемента списка теста."""
        test_frame = ctk.CTkFrame(
            self.tests_frame,
            fg_color="white",
            corner_radius=8,
            border_width=1,
            border_color="#E0E0E0"
        )
        test_frame.pack(fill="x", padx=5, pady=5)


        info_frame = ctk.CTkFrame(test_frame, fg_color="transparent")
        info_frame.pack(fill="x", padx=10, pady=10)

        ctk.CTkLabel(
            info_frame,
            text=f"Вариант {test['variant_number']}",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color="#333333"
        ).pack(anchor="w")

        ctk.CTkLabel(
            info_frame,
            text=test['test_date'] or "Дата неизвестна",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color="#666666"
        ).pack(anchor="w")


        select_btn = ctk.CTkButton(
            test_frame,
            text="Показать задания",
            width=120,
            height=30,
            fg_color="#0078D4",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=lambda t=test: self._show_test_tasks(t)
        )
        select_btn.pack(padx=10, pady=(0, 10))

    def _show_test_tasks(self, test):
        """Отображение заданий выбранного теста."""
        for widget in self.tasks_frame.winfo_children():
            widget.destroy()

        self.tasks_label.configure(text=f"Задания варианта {test['variant_number']}")


        test_id = test['test_id']
        scores = self.task_scores.get(test_id, [0] * 10)

        student_answers = self.task_student_answers.get(test_id, [''] * 10)


        correct_answers = self._load_correct_answers_for_test(test)


        for i in range(1, 11):
            task_file = test[f'task_file_{i}']
            task_score = scores[i - 1]
            student_answer = student_answers[i - 1] if i - 1 < len(student_answers) else ''
            correct_answer = correct_answers[i - 1] if i - 1 < len(correct_answers) else ''
            if task_file:
                self._create_task_item(i, task_file, task_score, student_answer, correct_answer)

    def _create_task_item(self, task_number, task_file, task_score=1, student_answer='', correct_answer=''):
        """Создание элемента задания с миниатюрой."""
        from PIL import Image, ImageTk


        border_color = "#FF0000" if task_score == 0 else "#E0E0E0"
        border_width = 3 if task_score == 0 else 1

        task_frame = ctk.CTkFrame(
            self.tasks_frame,
            fg_color="#F9F9F9",
            corner_radius=8,
            border_width=border_width,
            border_color=border_color
        )
        task_frame.pack(fill="x", padx=5, pady=5)


        content_frame = ctk.CTkFrame(task_frame, fg_color="transparent")
        content_frame.pack(fill="x", padx=10, pady=10)


        info_frame = ctk.CTkFrame(content_frame, fg_color="transparent")
        info_frame.pack(side="left", fill="y")

        ctk.CTkLabel(
            info_frame,
            text=f"Задание {task_number}",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color="#333333"
        ).pack(anchor="w", pady=(0, 5))

        ctk.CTkLabel(
            info_frame,
            text=task_file,
            font=ctk.CTkFont(family="Segoe UI", size=10),
            text_color="#666666"
        ).pack(anchor="w")


        if student_answer:
            answer_color = "#FF0000" if task_score == 0 else "#28A745"
            ctk.CTkLabel(
                info_frame,
                text=f"Ответ учащегося: {student_answer}",
                font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                text_color=answer_color
            ).pack(anchor="w", pady=(5, 0))


        if correct_answer:
            ctk.CTkLabel(
                info_frame,
                text=f"Правильный ответ: {correct_answer}",
                font=ctk.CTkFont(family="Segoe UI", size=11),
                text_color="#0078D4"
            ).pack(anchor="w", pady=(2, 0))


        select_btn = ctk.CTkButton(
            info_frame,
            text="Выбрать это задание",
            width=150,
            height=35,
            fg_color="#28A745",
            hover_color="#218838",
            text_color="white",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._select_task(task_number, task_file)
        )
        select_btn.pack(anchor="w", pady=(10, 0))


        right_frame = ctk.CTkFrame(content_frame, fg_color="transparent")
        right_frame.pack(side="right", padx=(20, 0))


        try:
            image_path = os.path.join(self.filepath, str(task_number), task_file)
            if os.path.exists(image_path):
                img = Image.open(image_path)

                img.thumbnail((750, 750), Image.Resampling.LANCZOS)


                img_container = ctk.CTkFrame(right_frame, fg_color="white", corner_radius=8)
                img_container.pack()


                canvas = tk.Canvas(
                    img_container,
                    width=img.width,
                    height=img.height,
                    bg="white",
                    highlightthickness=border_width,
                    highlightbackground=border_color,
                    cursor="hand2"
                )
                canvas.pack(padx=5, pady=5)


                photo = ImageTk.PhotoImage(img, master=self.window)

                canvas.create_image(img.width // 2, img.height // 2, image=photo)


                canvas.image = photo
                img_container._photo = photo
                task_frame._photo = photo


                canvas.bind("<Button-1>", lambda e: self._select_task(task_number, task_file))

        except Exception as e:
            print(f"Ошибка загрузки миниатюры: {e}")
            import traceback
            traceback.print_exc()

    def _show_active_variant(self):
        """Показать задания из активного варианта (который еще не сохранен в БД)."""
        variant_number = self.active_variant_data.get('variant', 'Текущий')
        self.tasks_label.configure(text=f"Задания варианта {variant_number} (активный)")

        images = self.active_variant_data.get('images', [])

        scores = self.active_variant_data.get('scores', [1] * 10)

        student_answers = self.active_variant_data.get('answers', [''] * 10)

        if not images:
            ctk.CTkLabel(
                self.tasks_frame,
                text="В активном варианте нет заданий",
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color="#999999"
            ).pack(pady=20)
            return


        try:
            answers_dict = {}
            lines = _state.utils.load_encrypted(_state.filename, _state.key)
            for line in lines:
                parts = line.strip().split()
                if len(parts) >= 2:
                    answers_dict[parts[0]] = parts[1].lower()
        except Exception:
            answers_dict = {}


        for i, image_path in enumerate(images, start=1):
            if image_path:

                task_file = os.path.basename(image_path)
                task_score = scores[i - 1] if i - 1 < len(scores) else 1
                student_answer = student_answers[i - 1] if i - 1 < len(student_answers) else ''
                correct_answer = answers_dict.get(task_file, '')
                self._create_task_item(i, task_file, task_score, student_answer, correct_answer)

    def _select_task(self, task_number, task_file):
        """Выбор задания и закрытие окна."""

        relative_path = f"{task_number}/{task_file}"


        self.callback(relative_path)

        self._on_closing()

