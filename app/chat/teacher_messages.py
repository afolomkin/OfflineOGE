"""Auto-split from start.py (classes: TeacherMessagesPanel)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.messaging import MessageManager
from app.ui.image_viewer import ImageViewer
from app.ui.image_viewer import TaskImageSelector
from app.chat.student_picker import StudentPickerWindow


class TeacherMessagesPanel:
    """Панель переписки учителя с учениками (многочатовость как в Telegram)."""

    def __init__(self, parent_frame):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent_frame
        self.filepath = _state.filepath
        self.db_path = os.path.join(_state.filepath, "database.db")
        self.msg_manager = MessageManager(self.db_path)

        self.selected_student_id = None
        self.student_cache = {}
        self.chat_list_items = {}
        self.all_chats = []
        self.last_message_count = 0
        self.loaded_message_ids = set()
        self.selected_task_image = None
        self.image_references = []

        self._load_student_cache()
        self._create_widgets()
        self._load_chat_list()


        self._schedule_auto_refresh()

    def _load_student_cache(self):
        """Загрузка информации об учениках из ucheniki.txt"""
        ucheniki_path = os.path.join(self.filepath, "ucheniki.txt")
        try:
            with open(ucheniki_path, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 7:
                        try:
                            student_id = int(parts[6])
                            self.student_cache[student_id] = {
                                'class': parts[0].strip(),
                                'lname': parts[1].strip(),
                                'fname': parts[2].strip(),
                                'och': parts[3].strip()
                            }
                        except (ValueError, IndexError):
                            continue
        except Exception as e:
            print(f"Ошибка загрузки ucheniki.txt: {e}")

    def _create_widgets(self):
        """Создание виджетов интерфейса"""

        main_container = ctk.CTkFrame(self.parent, fg_color="white")
        main_container.pack(fill="both", expand=True)


        left_panel = ctk.CTkFrame(main_container, fg_color=Theme.BG_HOVER, width=350)
        left_panel.pack(side="left", fill="both", padx=0, pady=0)
        left_panel.pack_propagate(False)


        header_left = ctk.CTkFrame(left_panel, fg_color=Theme.BG_PANEL, height=60)
        header_left.pack(fill="x", side="top")
        header_left.pack_propagate(False)


        title_container = ctk.CTkFrame(header_left, fg_color="transparent")
        title_container.pack(side="left", padx=20, pady=15)

        ctk.CTkLabel(
            title_container,
            text="Переписка",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
            text_color=Theme.TEXT_PRIMARY
        ).pack(side="left")


        self.unread_badge = ctk.CTkLabel(
            title_container,
            text="",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=12, weight="bold"),
            text_color="white",
            fg_color=Theme.DANGER,
            width=0,
            height=24,
            corner_radius=12
        )
        self.unread_badge.pack(side="left", padx=(10, 0))

        refresh_btn = ctk.CTkButton(
            header_left,
            text="⟳",
            width=40,
            height=40,
            fg_color="transparent",
            hover_color="#EEEEEE",
            text_color=Theme.TEXT_PRIMARY,
            font=ctk.CTkFont(size=18),
            command=self._refresh_all
        )
        refresh_btn.pack(side="right", padx=10, pady=10)


        new_chat_btn = ctk.CTkButton(
            header_left,
            text="+",
            width=40,
            height=40,
            fg_color=Theme.SUCCESS,
            hover_color=Theme.SUCCESS_HOVER,
            text_color="white",
            font=ctk.CTkFont(size=20, weight="bold"),
            command=self._open_student_selector
        )
        new_chat_btn.pack(side="right", padx=5, pady=10)


        search_frame = ctk.CTkFrame(left_panel, fg_color=Theme.BG_HOVER, height=50)
        search_frame.pack(fill="x", padx=10, pady=10)

        self.search_entry = ctk.CTkEntry(
            search_frame,
            placeholder_text="Поиск по ФИО, классу...",
            height=35,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=12)
        )
        self.search_entry.pack(fill="x", padx=5, pady=5)
        self.search_entry.bind("<KeyRelease>", lambda e: self._filter_chat_list())


        filter_frame = ctk.CTkFrame(left_panel, fg_color=Theme.BG_HOVER, height=40)
        filter_frame.pack(fill="x", padx=10, pady=(0, 10))

        self.class_filter_var = ctk.StringVar(value="Все классы")
        self.class_filter = ctk.CTkComboBox(
            filter_frame,
            variable=self.class_filter_var,
            values=["Все классы"] + self._get_unique_classes(),
            command=lambda _: self._filter_chat_list(),
            height=30,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11)
        )
        self.class_filter.pack(fill="x", padx=5)


        self.chat_list_frame = ctk.CTkScrollableFrame(
            left_panel,
            fg_color=Theme.BG_HOVER
        )
        self.chat_list_frame.pack(fill="both", expand=True, padx=0, pady=0)


        right_panel = ctk.CTkFrame(main_container, fg_color=Theme.BG_PANEL)
        right_panel.pack(side="right", fill="both", expand=True, padx=0, pady=0)


        self.header_right = ctk.CTkFrame(right_panel, fg_color=Theme.PRIMARY, height=60)
        self.header_right.pack(fill="x", side="top")
        self.header_right.pack_propagate(False)

        self.chat_title_label = ctk.CTkLabel(
            self.header_right,
            text="Выберите чат",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
            text_color="white"
        )
        self.chat_title_label.pack(side="left", padx=20, pady=15)


        refresh_chat_btn = ctk.CTkButton(
            self.header_right,
            text="⟳",
            width=40,
            height=40,
            fg_color="transparent",
            hover_color=Theme.PRIMARY_PRESSED,
            text_color="white",
            font=ctk.CTkFont(size=18),
            command=self._refresh_current_chat
        )
        refresh_chat_btn.pack(side="right", padx=10, pady=10)


        self.messages_frame = ctk.CTkScrollableFrame(
            right_panel,
            fg_color=Theme.BG_HOVER
        )
        self.messages_frame.pack(fill="both", expand=True, padx=0, pady=0)


        input_panel = ctk.CTkFrame(right_panel, fg_color="white", height=140)
        input_panel.pack(fill="x", side="bottom")
        input_panel.pack_propagate(False)


        self.attachment_frame = ctk.CTkFrame(input_panel, fg_color="transparent", height=40)
        self.attachment_frame.pack(fill="x", padx=15, pady=(5, 0))
        self.attachment_frame.pack_propagate(False)


        input_container = ctk.CTkFrame(input_panel, fg_color="transparent")
        input_container.pack(fill="both", expand=True, padx=15, pady=(5, 10))

        attach_btn = ctk.CTkButton(
            input_container,
            text="📎",
            width=45,
            height=70,
            fg_color="#6C757D",
            hover_color="#5A6268",
            text_color="white",
            font=ctk.CTkFont(size=18),
            corner_radius=10,
            command=self._open_task_selector
        )
        attach_btn.pack(side="left", padx=(0, 10))

        self.input_textbox = ctk.CTkTextbox(
            input_container,
            height=70,
            fg_color=Theme.BG_CARD,
            border_width=1,
            border_color=Theme.BORDER,
            corner_radius=10,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=12)
        )
        self.input_textbox.pack(side="left", fill="both", expand=True)

        send_btn = ctk.CTkButton(
            input_container,
            text="Отправить",
            width=100,
            height=70,
            fg_color=Theme.PRIMARY,
            hover_color=Theme.PRIMARY_PRESSED,
            text_color="white",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=13, weight="bold"),
            corner_radius=10,
            command=self._send_message
        )
        send_btn.pack(side="right", padx=(10, 0))


        self.input_textbox.bind("<Return>", self._on_enter_press)

        self._show_empty_chat()

    def _get_unique_classes(self):
        """Получить список уникальных классов"""
        classes = set()
        for info in self.student_cache.values():
            classes.add(info['class'])
        return sorted(list(classes))

    def _load_chat_list(self):
        """Загрузка списка чатов"""
        for widget in self.chat_list_frame.winfo_children():
            widget.destroy()
        self.chat_list_items.clear()


        student_ids = self.msg_manager.get_all_student_ids_with_messages()

        if not student_ids:
            placeholder = ctk.CTkLabel(
                self.chat_list_frame,
                text="Нет чатов\n\nСообщения появятся здесь,\nкогда ученики напишут вам",
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=12),
                text_color=Theme.TEXT_MUTED
            )
            placeholder.pack(expand=True, pady=50)
            self.all_chats = []
            self._update_unread_badge(0)
            return


        chats = []
        total_unread = 0
        for student_id in student_ids:
            summary = self.msg_manager.get_chat_summary(student_id)
            student_info = self.student_cache.get(student_id)

            if student_info:
                chats.append({
                    'student_id': student_id,
                    'class': student_info['class'],
                    'lname': student_info['lname'],
                    'fname': student_info['fname'],
                    'och': student_info['och'],
                    'last_message': summary['last_message'],
                    'last_timestamp': summary['last_timestamp'],
                    'unread_count': summary['unread_count']
                })
                total_unread += summary['unread_count']


        self._update_unread_badge(total_unread)


        chats.sort(key=lambda x: x['last_timestamp'], reverse=True)


        self.all_chats = chats


        self._filter_chat_list()

    def _filter_chat_list(self):
        """Фильтрация списка чатов по поиску и классу"""
        for widget in self.chat_list_frame.winfo_children():
            widget.destroy()
        self.chat_list_items.clear()

        search_text = self.search_entry.get().lower()
        class_filter = self.class_filter_var.get()


        filtered_chats = []
        for chat in self.all_chats:

            if class_filter != "Все классы" and chat['class'] != class_filter:
                continue


            if search_text:
                fio = f"{chat['lname']} {chat['fname']} {chat['och']}".lower()
                class_name = chat['class'].lower()
                if search_text not in fio and search_text not in class_name:
                    continue

            filtered_chats.append(chat)


        if not filtered_chats:
            placeholder = ctk.CTkLabel(
                self.chat_list_frame,
                text="Ничего не найдено",
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=12),
                text_color=Theme.TEXT_MUTED
            )
            placeholder.pack(expand=True, pady=50)
        else:
            for chat in filtered_chats:
                self._create_chat_item(chat)

    def _create_chat_item(self, chat):
        """Создание элемента списка чатов"""
        student_id = chat['student_id']


        chat_item = ctk.CTkFrame(
            self.chat_list_frame,
            fg_color=Theme.BG_PANEL,
            height=100,
            corner_radius=0
        )
        chat_item.pack(fill="x", padx=0, pady=0)
        chat_item.pack_propagate(False)


        chat_item.bind("<Button-1>", lambda e: self._open_chat(student_id))


        inner_frame = ctk.CTkFrame(chat_item, fg_color="transparent")
        inner_frame.pack(fill="both", expand=True, padx=15, pady=10)
        inner_frame.bind("<Button-1>", lambda e: self._open_chat(student_id))


        top_row = ctk.CTkFrame(inner_frame, fg_color="transparent")
        top_row.pack(fill="x")
        top_row.bind("<Button-1>", lambda e: self._open_chat(student_id))


        fio = f"{chat['lname']} {chat['fname'][0]}. {chat['och'][0]}."
        fio_label = ctk.CTkLabel(
            top_row,
            text=fio,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=14, weight="bold"),
            text_color=Theme.TEXT_PRIMARY,
            anchor="w"
        )
        fio_label.pack(side="left")
        fio_label.bind("<Button-1>", lambda e: self._open_chat(student_id))


        try:
            dt = datetime.strptime(chat['last_timestamp'], "%Y-%m-%d %H:%M:%S")
            time_str = dt.strftime("%H:%M")
        except Exception:
            time_str = ""

        time_label = ctk.CTkLabel(
            top_row,
            text=time_str,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=9),
            text_color=Theme.TEXT_MUTED,
            anchor="e"
        )
        time_label.pack(side="right")
        time_label.bind("<Button-1>", lambda e: self._open_chat(student_id))


        class_label = ctk.CTkLabel(
            inner_frame,
            text=chat['class'],
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11),
            text_color=Theme.TEXT_TERTIARY,
            anchor="w"
        )
        class_label.pack(fill="x", pady=(2, 5))
        class_label.bind("<Button-1>", lambda e: self._open_chat(student_id))


        bottom_row = ctk.CTkFrame(inner_frame, fg_color="transparent")
        bottom_row.pack(fill="x")
        bottom_row.bind("<Button-1>", lambda e: self._open_chat(student_id))


        preview = chat['last_message'][:40] + "..." if len(chat['last_message']) > 40 else chat['last_message']
        preview_label = ctk.CTkLabel(
            bottom_row,
            text=preview,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11),
            text_color=Theme.TEXT_TERTIARY,
            anchor="w"
        )
        preview_label.pack(side="left", fill="x", expand=True)
        preview_label.bind("<Button-1>", lambda e: self._open_chat(student_id))


        if chat['unread_count'] > 0:
            badge = ctk.CTkLabel(
                bottom_row,
                text=str(chat['unread_count']),
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=10, weight="bold"),
                text_color="white",
                fg_color=Theme.DANGER,
                width=24,
                height=24,
                corner_radius=12
            )
            badge.pack(side="right", padx=(5, 0))


        separator = ctk.CTkFrame(self.chat_list_frame, fg_color=Theme.BORDER, height=1)
        separator.pack(fill="x", padx=0, pady=0)

        self.chat_list_items[student_id] = chat_item

    def _open_chat(self, student_id):
        """Открытие чата с учеником"""
        self.selected_student_id = student_id

        student_info = self.student_cache.get(student_id)
        if student_info:
            fio = f"{student_info['lname']} {student_info['fname']} {student_info['och']} ({student_info['class']})"
            self.chat_title_label.configure(text=fio)


        self.msg_manager.mark_all_as_read(student_id, reader_type='teacher')


        self._load_messages()


        self._load_chat_list()


        for sid, item in self.chat_list_items.items():
            if sid == student_id:
                item.configure(fg_color=Theme.PRIMARY_LIGHT)
            else:
                item.configure(fg_color=Theme.BG_PANEL)

    def _load_messages(self):
        """Загрузка сообщений текущего чата"""
        for widget in self.messages_frame.winfo_children():
            widget.destroy()


        self.loaded_message_ids.clear()

        if not self.selected_student_id:
            self._show_empty_chat()
            return


        messages = self.msg_manager.get_messages(self.selected_student_id)

        if not messages:
            placeholder = ctk.CTkLabel(
                self.messages_frame,
                text="Нет сообщений\nНапишите первое сообщение ученику!",
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=14),
                text_color=Theme.TEXT_MUTED
            )
            placeholder.pack(expand=True, pady=100)
            return


        for msg in messages:
            self._create_message_bubble(msg)
            self.loaded_message_ids.add(msg['message_id'])


        self.messages_frame._parent_canvas.yview_moveto(1.0)

    def _create_message_bubble(self, msg):
        """Создание пузыря сообщения"""
        is_teacher = msg['sender_type'] == 'teacher'


        msg_container = ctk.CTkFrame(self.messages_frame, fg_color="transparent")
        msg_container.pack(fill="x", padx=10, pady=5)


        if is_teacher:

            bubble_fg = Theme.PRIMARY
            text_color = Theme.BG_PANEL
            anchor = "e"
            padx_left = 100
            padx_right = 10
        else:

            bubble_fg = Theme.BG_PANEL
            text_color = "#000000"
            anchor = "w"
            padx_left = 10
            padx_right = 100


        bubble = ctk.CTkFrame(
            msg_container,
            fg_color=bubble_fg,
            corner_radius=15
        )
        bubble.pack(anchor=anchor, padx=(padx_left, padx_right), pady=2)


        delete_btn = ctk.CTkButton(
            bubble,
            text="🗑",
            width=30,
            height=30,
            fg_color="transparent",
            hover_color=Theme.PRIMARY_PRESSED if is_teacher else "#CCCCCC",
            text_color=text_color if is_teacher else Theme.TEXT_TERTIARY,
            font=ctk.CTkFont(size=14),
            command=lambda: self._delete_message(msg['message_id'])
        )
        delete_btn.pack(anchor="ne", padx=5, pady=5)


        if msg.get('task_image'):
            self._add_image_to_bubble(bubble, msg['task_image'], is_teacher)


        if msg['message_text']:
            message_label = ctk.CTkLabel(
                bubble,
                text=msg['message_text'],
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=12),
                text_color=text_color,
                wraplength=400,
                justify="left",
                anchor="w"
            )
            message_label.pack(padx=15, pady=(10, 5), anchor="w")


        try:
            timestamp = datetime.strptime(msg['timestamp'], "%Y-%m-%d %H:%M:%S")
            time_str = timestamp.strftime("%H:%M")
        except Exception:
            time_str = msg['timestamp']

        time_label = ctk.CTkLabel(
            bubble,
            text=time_str,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=9),
            text_color=text_color if is_teacher else Theme.TEXT_MUTED
        )
        time_label.pack(padx=15, pady=(0, 8), anchor="e")

    def _add_image_to_bubble(self, bubble, task_image, is_teacher):
        """Добавление миниатюры изображения в пузырь сообщения."""
        try:
            from PIL import Image, ImageTk


            image_path = os.path.join(self.filepath, task_image)

            if not os.path.exists(image_path):
                print(f"Изображение не найдено: {image_path}")
                return


            img = Image.open(image_path)
            img.thumbnail((700, 700), Image.Resampling.LANCZOS)


            img_frame = ctk.CTkFrame(bubble, fg_color="transparent")
            img_frame.pack(padx=10, pady=(10, 5))


            canvas = tk.Canvas(
                img_frame,
                width=img.width,
                height=img.height,
                bg=Theme.PRIMARY if is_teacher else Theme.BG_PANEL,
                highlightthickness=1,
                highlightbackground=Theme.BG_PANEL if is_teacher else Theme.BORDER,
                cursor="hand2"
            )
            canvas.pack()


            photo = ImageTk.PhotoImage(img, master=self.parent)

            canvas.create_image(img.width // 2, img.height // 2, image=photo)


            self.image_references.append(photo)
            canvas.image = photo
            img_frame._photo = photo
            bubble._photos = getattr(bubble, '_photos', [])
            bubble._photos.append(photo)


            canvas.bind("<Button-1>", lambda e: self._open_image_viewer(image_path))

        except Exception as e:
            print(f"Ошибка загрузки изображения: {e}")
            import traceback
            traceback.print_exc()

    def _open_image_viewer(self, image_path):
        """Открытие изображения в полном размере."""
        ImageViewer(self.parent, image_path, "Изображение задания")

    def _open_task_selector(self):
        """Открытие окна выбора задания."""
        if not self.selected_student_id:
            messagebox.showwarning("Предупреждение", "Сначала выберите чат ученика")
            return

        TaskImageSelector(self.parent, self.selected_student_id, self.filepath, self._on_task_selected)

    def _on_task_selected(self, task_image_path):
        """Обработка выбора изображения задания."""
        self.selected_task_image = task_image_path


        self._show_attachment_preview()

    def _show_attachment_preview(self):
        """Показать превью прикрепленного изображения."""
        for widget in self.attachment_frame.winfo_children():
            widget.destroy()

        if not self.selected_task_image:
            return

        try:
            from PIL import Image, ImageTk


            preview_container = ctk.CTkFrame(
                self.attachment_frame,
                fg_color=Theme.PRIMARY_LIGHT,
                corner_radius=8,
                border_width=1,
                border_color=Theme.PRIMARY
            )
            preview_container.pack(fill="x", pady=5)


            image_path = os.path.join(self.filepath, self.selected_task_image)
            if os.path.exists(image_path):
                img = Image.open(image_path)
                img.thumbnail((40, 40), Image.Resampling.LANCZOS)


                photo = ImageTk.PhotoImage(img, master=self.parent)


                self.image_references.append(photo)

                canvas = tk.Canvas(
                    preview_container,
                    width=40,
                    height=40,
                    bg="white",
                    highlightthickness=0
                )
                canvas.pack(side="left", padx=10, pady=5)
                canvas.create_image(20, 20, image=photo)
                canvas.image = photo
                preview_container._photo = photo


            ctk.CTkLabel(
                preview_container,
                text=f"Прикреплено: {self.selected_task_image}",
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=11),
                text_color=Theme.TEXT_PRIMARY
            ).pack(side="left", padx=5, pady=5)


            remove_btn = ctk.CTkButton(
                preview_container,
                text="✕",
                width=30,
                height=30,
                fg_color=Theme.DANGER,
                hover_color=Theme.DANGER_HOVER,
                text_color="white",
                font=ctk.CTkFont(size=14),
                command=self._remove_attachment
            )
            remove_btn.pack(side="right", padx=10, pady=5)

        except Exception as e:
            print(f"Ошибка отображения превью: {e}")

    def _remove_attachment(self):
        """Удалить прикрепленное изображение."""
        self.selected_task_image = None

        for widget in self.attachment_frame.winfo_children():
            widget.destroy()

    def _show_empty_chat(self):
        """Показать заглушку пустого чата"""
        for widget in self.messages_frame.winfo_children():
            widget.destroy()

        placeholder = ctk.CTkLabel(
            self.messages_frame,
            text="Выберите чат из списка слева",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=14),
            text_color=Theme.TEXT_MUTED
        )
        placeholder.pack(expand=True, pady=100)

    def _send_message(self):
        """Отправка сообщения"""
        if not self.selected_student_id:
            messagebox.showwarning("Предупреждение", "Выберите чат для отправки сообщения")
            return

        message_text = self.input_textbox.get("1.0", "end-1c").strip()


        if not message_text and not self.selected_task_image:
            return

        try:

            self.msg_manager.send_message(
                student_id=self.selected_student_id,
                sender_type='teacher',
                message_text=message_text,
                sender_id=None,
                task_image=self.selected_task_image
            )


            self.input_textbox.delete("1.0", "end")


            self.selected_task_image = None
            self._show_attachment_preview()

            self._load_messages()

            self._load_chat_list()

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось отправить сообщение:\n{e}")

    def _on_enter_press(self, event):
        """Обработка Enter"""
        if not event.state & 0x4:
            self._send_message()
            return "break"

    def _refresh_all(self):
        """Обновление всего интерфейса"""

        self._update_chat_list_if_needed()


        if self.selected_student_id:
            self._add_new_messages()

    def _update_chat_list_if_needed(self):
        """Обновление списка чатов только при наличии изменений"""

        student_ids = self.msg_manager.get_all_student_ids_with_messages()


        if len(student_ids) != len(self.all_chats):
            self._load_chat_list()
        else:

            for chat in self.all_chats:
                summary = self.msg_manager.get_chat_summary(chat['student_id'])
                if summary['unread_count'] != chat.get('unread_count', 0):
                    self._load_chat_list()
                    break

    def _add_new_messages(self):
        """Добавление только новых сообщений без перерисовки"""
        if not self.selected_student_id:
            return


        messages = self.msg_manager.get_messages(self.selected_student_id)


        new_messages = [msg for msg in messages if msg['message_id'] not in self.loaded_message_ids]

        if new_messages:

            for msg in new_messages:
                self._create_message_bubble(msg)
                self.loaded_message_ids.add(msg['message_id'])


            self.messages_frame._parent_canvas.yview_moveto(1.0)

    def _refresh_current_chat(self):
        """Обновление текущего чата"""
        if self.selected_student_id:
            self._load_messages()

    def _schedule_auto_refresh(self):
        """Планирование автообновления"""
        try:
            if self.parent.winfo_exists():
                self._refresh_all()

                self.parent.after(5000, self._schedule_auto_refresh)
        except Exception:
            pass

    def _open_student_selector(self):
        """Открытие окна выбора ученика для начала переписки"""
        StudentPickerWindow(self.parent, self._on_student_selected)

    def _on_student_selected(self, student_id):
        """Обработка выбора ученика"""

        self._open_chat(student_id)

        self._load_chat_list()

    def _update_unread_badge(self, count):
        """Обновление badge с количеством непрочитанных сообщений"""
        if count > 0:
            self.unread_badge.configure(text=f"  {count}  ", width=0)
        else:
            self.unread_badge.configure(text="", width=0)

    def _delete_message(self, message_id):
        """Удаление сообщения"""
        try:
            self.msg_manager.delete_message(message_id)
            self._load_messages()
            self._load_chat_list()
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось удалить сообщение:\n{e}")

