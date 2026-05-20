"""Auto-split from start.py (classes: StudentChatWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.toplevel_mixin import SafeCTkToplevelMixin
from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.messaging import MessageManager
from app.ui.image_viewer import ImageViewer
from app.ui.image_viewer import TaskImageSelector


class StudentChatWindow(SafeCTkToplevelMixin):
    """Окно чата ученика с учителем (Telegram-стиль)."""

    def __init__(self, parent, student_id, student_info, filepath):
        """Инициализирует виджет и раскладывает UI."""
        self.parent = parent
        self.student_id = student_id
        self.student_info = student_info
        self.filepath = filepath
        self.db_path = os.path.join(filepath, "database.db")
        self.msg_manager = MessageManager(self.db_path)
        self.loaded_message_ids = set()
        self.selected_task_image = None
        self.current_variant = None
        self.image_references = []
        self.reply_to_message = None


        self._load_current_variant()

        self.window = ctk.CTkToplevel(parent)
        self.window.title("Чат с учителем")


        screen_width = self.window.winfo_screenwidth()
        screen_height = self.window.winfo_screenheight()
        self.window.geometry(f"{screen_width}x{screen_height}+0+0")
        Utils.maximize_window(self.window)
        self.window.minsize(600, 500)

        self._init_safe_window()

        self.window.lift()
        self.window.attributes('-topmost', True)
        self._safe_after(100, lambda: self._safe_set_topmost(False))
        self.window.focus_force()


        self.msg_manager.mark_all_as_read(student_id, reader_type='student')

        self._create_widgets()
        self._load_messages()


        self._schedule_auto_refresh()

    def _load_current_variant(self):
        """Загрузка текущего варианта ученика из saved_data."""
        try:

            saved_file = os.path.join(self.filepath, f"saved_data_{self.student_id}.json")
            if os.path.exists(saved_file):
                with open(saved_file, 'r', encoding='utf-8') as f:
                    self.saved_data = json.load(f)
                    self.current_variant = self.saved_data.get('variant')
                    print(f"Загружен текущий вариант ученика: {self.current_variant}")
            else:
                self.saved_data = None
                self.current_variant = None
        except Exception as e:
            print(f"Ошибка загрузки текущего варианта: {e}")
            self.saved_data = None
            self.current_variant = None

    def _create_widgets(self):
        """Создание виджетов окна чата."""

        header_frame = Theme.header_frame(self.window, height=60)
        header_frame.pack(fill="x", side="top")
        header_frame.pack_propagate(False)

        Theme.header_title(
            header_frame,
            text="Чат с учителем",
            font=ctk.CTkFont(
                family=Theme.FONT_FAMILY_UI,
                size=Theme.scale_font_size(Theme.BASE_FONT_XLARGE),
                weight="bold",
            ),
        ).pack(side="left", padx=20, pady=15)

        close_btn = Theme.ghost_button(
            header_frame,
            text="✕",
            width=40,
            height=40,
            command=self.window.destroy,
        )
        close_btn.pack(side="right", padx=10, pady=10)

        refresh_btn = Theme.ghost_button(
            header_frame,
            text="⟳",
            width=40,
            height=40,
            command=self._load_messages,
        )
        refresh_btn.pack(side="right", padx=5, pady=10)

        self.messages_frame = ctk.CTkScrollableFrame(
            self.window,
            fg_color=Theme.BG_BASE,
            corner_radius=0,
        )
        self.messages_frame.pack(fill="both", expand=True, padx=0, pady=0)

        input_frame = ctk.CTkFrame(self.window, fg_color=Theme.BG_PANEL, corner_radius=0, height=150)
        input_frame.pack(fill="x", side="bottom", padx=0, pady=0)
        input_frame.pack_propagate(False)


        self.reply_preview_frame = ctk.CTkFrame(input_frame, fg_color="transparent", height=40)
        self.reply_preview_frame.pack(fill="x", padx=15, pady=(5, 0))
        self.reply_preview_frame.pack_propagate(False)


        self.attachment_frame = ctk.CTkFrame(input_frame, fg_color="transparent", height=40)
        self.attachment_frame.pack(fill="x", padx=15, pady=(0, 0))
        self.attachment_frame.pack_propagate(False)


        input_container = ctk.CTkFrame(input_frame, fg_color="transparent")
        input_container.pack(fill="both", expand=True, padx=15, pady=(5, 10))

        attach_btn = Theme.secondary_button(
            input_container,
            text="📎",
            width=45,
            height=70,
            corner_radius=10,
            command=self._open_task_selector,
        )
        attach_btn.pack(side="left", padx=(0, 10))

        self.input_textbox = ctk.CTkTextbox(
            input_container,
            height=70,
            fg_color=Theme.BG_CARD,
            border_width=1,
            border_color=Theme.BORDER,
            corner_radius=10,
            font=Theme.CTK_NORMAL,
        )
        self.input_textbox.pack(side="left", fill="both", expand=True)

        send_btn = Theme.primary_button(
            input_container,
            text="Отправить",
            width=120,
            height=70,
            corner_radius=10,
            command=self._send_message,
        )
        send_btn.pack(side="right", padx=(10, 0))


        self.input_textbox.bind("<Return>", self._on_enter_press)

    def _on_enter_press(self, event):
        """Обработка нажатия Enter."""


        if not event.state & 0x4:
            self._send_message()
            return "break"

    def _load_messages(self):
        """Загрузка сообщений для выбранного чата"""
        for widget in self.messages_frame.winfo_children():
            widget.destroy()


        self.loaded_message_ids.clear()


        messages = self.msg_manager.get_messages(self.student_id)

        if not messages:
            placeholder = ctk.CTkLabel(
                self.messages_frame,
                text="Пока нет сообщений\nНапишите первое сообщение учителю!",
                font=Theme.CTK_LARGE,
                text_color=Theme.TEXT_TERTIARY,
            )
            placeholder.pack(expand=True, pady=100)
            return


        first_unread_idx = None
        for idx, msg in enumerate(messages):
            if msg['sender_type'] == 'teacher' and msg['is_read'] == 0:
                first_unread_idx = idx
                break


        for idx, msg in enumerate(messages):

            if first_unread_idx is not None and idx == first_unread_idx:
                separator_frame = ctk.CTkFrame(self.messages_frame, fg_color="transparent", height=40)
                separator_frame.pack(fill="x", pady=10)

                ctk.CTkLabel(
                    separator_frame,
                    text="— Новые сообщения —",
                    font=Theme.CTK_NORMAL_BOLD,
                    text_color=Theme.DANGER,
                ).pack()

            self._create_message_bubble(msg)
            self.loaded_message_ids.add(msg['message_id'])


        self.messages_frame._parent_canvas.yview_moveto(1.0)

    def _create_message_bubble(self, msg):
        """Создание пузыря сообщения."""
        is_teacher = msg['sender_type'] == 'teacher'


        msg_container = ctk.CTkFrame(self.messages_frame, fg_color="transparent")
        msg_container.pack(fill="x", padx=10, pady=5)


        if is_teacher:

            bubble_fg = Theme.BG_PANEL
            text_color = Theme.TEXT_PRIMARY
            anchor = "w"
            padx_left = 10
            padx_right = 100
        else:

            bubble_fg = Theme.PRIMARY
            text_color = Theme.TEXT_ON_PRIMARY
            anchor = "e"
            padx_left = 100
            padx_right = 10


        bubble = ctk.CTkFrame(
            msg_container,
            fg_color=bubble_fg,
            corner_radius=15
        )
        bubble.pack(anchor=anchor, padx=(padx_left, padx_right), pady=2)


        if msg.get('reply_to_message_id') and msg.get('reply_to_text'):
            self._add_reply_quote_to_bubble(bubble, msg, is_teacher, text_color)


        if msg.get('task_image'):
            self._add_image_to_bubble(bubble, msg['task_image'], is_teacher)


        if msg['message_text']:
            message_label = ctk.CTkLabel(
                bubble,
                text=msg['message_text'],
                font=Theme.CTK_NORMAL,
                text_color=text_color,
                wraplength=400,
                justify="left",
                anchor="w"
            )
            message_label.pack(padx=15, pady=(10, 5), anchor="w")


        bottom_frame = ctk.CTkFrame(bubble, fg_color="transparent")
        bottom_frame.pack(fill="x", padx=15, pady=(0, 8))


        try:
            timestamp = datetime.strptime(msg['timestamp'], "%Y-%m-%d %H:%M:%S")
            time_str = timestamp.strftime("%H:%M")
        except Exception:
            time_str = msg['timestamp']

        time_label = ctk.CTkLabel(
            bottom_frame,
            text=time_str,
            font=Theme.CTK_SMALL,
            text_color=text_color if not is_teacher else Theme.TEXT_TERTIARY,
        )
        time_label.pack(side="left")

        if is_teacher:
            reply_btn = Theme.success_button(
                bottom_frame,
                text="Ответить",
                width=80,
                height=24,
                corner_radius=5,
                font=Theme.CTK_SMALL,
                command=lambda m=msg: self._set_reply_to_message(m),
            )
            reply_btn.pack(side="right")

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
                cursor="hand2",
            )
            canvas.pack()


            photo = ImageTk.PhotoImage(img, master=self.window)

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
        ImageViewer(self.window, image_path, "Изображение задания")

    def _add_reply_quote_to_bubble(self, bubble, msg, is_teacher, text_color):
        """Добавление цитаты сообщения, на которое отвечают."""

        quote_bg = Theme.BG_HOVER if is_teacher else Theme.PRIMARY_PRESSED
        quote_text_color = Theme.TEXT_TERTIARY if is_teacher else "#E0E6F0"

        quote_frame = ctk.CTkFrame(
            bubble,
            fg_color=quote_bg,
            corner_radius=8,
        )
        quote_frame.pack(padx=10, pady=(10, 5), fill="x")

        left_bar = ctk.CTkFrame(quote_frame, fg_color=Theme.PRIMARY, width=3)
        left_bar.pack(side="left", fill="y", padx=(5, 0))


        quote_content = ctk.CTkFrame(quote_frame, fg_color="transparent")
        quote_content.pack(side="left", fill="both", expand=True, padx=10, pady=8)


        sender_label = "Учитель" if msg.get('reply_to_sender_type') == 'teacher' else "Вы"
        ctk.CTkLabel(
            quote_content,
            text=sender_label,
            font=Theme.CTK_SMALL_BOLD,
            text_color=quote_text_color,
            anchor="w",
        ).pack(anchor="w")

        reply_text = msg.get('reply_to_text', '')
        if len(reply_text) > 100:
            reply_text = reply_text[:100] + "..."

        if reply_text:
            ctk.CTkLabel(
                quote_content,
                text=reply_text,
                font=Theme.CTK_SMALL,
                text_color=quote_text_color,
                anchor="w",
                wraplength=350,
            ).pack(anchor="w")

        if msg.get('reply_to_task_image'):
            ctk.CTkLabel(
                quote_content,
                text="📎 Изображение",
                font=Theme.CTK_SMALL,
                text_color=quote_text_color,
                anchor="w",
            ).pack(anchor="w")

    def _set_reply_to_message(self, msg):
        """Установить сообщение, на которое отвечаем."""
        self.reply_to_message = msg
        self._show_reply_preview()


        self.input_textbox.focus()

    def _show_reply_preview(self):
        """Показать превью сообщения, на которое отвечаем."""
        for widget in self.reply_preview_frame.winfo_children():
            widget.destroy()

        if not self.reply_to_message:
            return


        preview_container = ctk.CTkFrame(
            self.reply_preview_frame,
            fg_color=Theme.PRIMARY_LIGHT,
            corner_radius=5,
            border_width=1,
            border_color=Theme.PRIMARY,
            height=35,
        )
        preview_container.pack(fill="x", pady=(0, 3))
        preview_container.pack_propagate(False)

        left_bar = ctk.CTkFrame(preview_container, fg_color=Theme.PRIMARY, width=3)
        left_bar.pack(side="left", fill="y", padx=(3, 0))

        reply_text = self.reply_to_message.get('message_text', '')
        if len(reply_text) > 80:
            reply_text = reply_text[:80] + "..."

        display_text = f"↩ Ответ на: {reply_text}" if reply_text else "↩ Ответ на сообщение"

        ctk.CTkLabel(
            preview_container,
            text=display_text,
            font=Theme.CTK_SMALL,
            text_color=Theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(side="left", padx=8, pady=5, fill="x", expand=True)

        cancel_btn = Theme.danger_button(
            preview_container,
            text="✕",
            width=28,
            height=28,
            corner_radius=4,
            command=self._cancel_reply,
        )
        cancel_btn.pack(side="right", padx=3, pady=5)

    def _cancel_reply(self):
        """Отменить ответ на сообщение."""
        self.reply_to_message = None

        for widget in self.reply_preview_frame.winfo_children():
            widget.destroy()

    def _open_task_selector(self):
        """Открытие окна выбора задания."""
        TaskImageSelector(
            self.window,
            self.student_id,
            self.filepath,
            self._on_task_selected,
            current_variant=self.current_variant,
            active_variant_data=self.saved_data
        )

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
                corner_radius=5,
                border_width=1,
                border_color=Theme.PRIMARY,
                height=35,
            )
            preview_container.pack(fill="x", pady=(0, 3))
            preview_container.pack_propagate(False)


            image_path = os.path.join(self.filepath, self.selected_task_image)
            if os.path.exists(image_path):
                img = Image.open(image_path)
                img.thumbnail((25, 25), Image.Resampling.LANCZOS)


                photo = ImageTk.PhotoImage(img, master=self.window)


                self.image_references.append(photo)

                canvas = tk.Canvas(
                    preview_container,
                    width=25,
                    height=25,
                    bg=Theme.PRIMARY_LIGHT,
                    highlightthickness=0,
                )
                canvas.pack(side="left", padx=5, pady=5)
                canvas.create_image(12, 12, image=photo)
                canvas.image = photo
                preview_container._photo = photo


            ctk.CTkLabel(
                preview_container,
                text=f"📎 {os.path.basename(self.selected_task_image)}",
                font=Theme.CTK_SMALL,
                text_color=Theme.TEXT_PRIMARY,
                anchor="w",
            ).pack(side="left", padx=5, pady=5, fill="x", expand=True)

            remove_btn = Theme.danger_button(
                preview_container,
                text="✕",
                width=28,
                height=28,
                corner_radius=4,
                command=self._remove_attachment,
            )
            remove_btn.pack(side="right", padx=3, pady=5)

        except Exception as e:
            print(f"Ошибка отображения превью: {e}")

    def _remove_attachment(self):
        """Удалить прикрепленное изображение."""
        self.selected_task_image = None

        for widget in self.attachment_frame.winfo_children():
            widget.destroy()

    def _send_message(self):
        """Отправка сообщения."""
        message_text = self.input_textbox.get("1.0", "end-1c").strip()


        if not message_text and not self.selected_task_image:
            return


        reply_to_id = self.reply_to_message.get('message_id') if self.reply_to_message else None


        try:
            self.msg_manager.send_message(
                student_id=self.student_id,
                sender_type='student',
                message_text=message_text,
                sender_id=self.student_id,
                task_image=self.selected_task_image,
                reply_to_message_id=reply_to_id
            )


            self.input_textbox.delete("1.0", "end")


            self.selected_task_image = None
            self._show_attachment_preview()


            self.reply_to_message = None
            self._show_reply_preview()

            self._load_messages()

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось отправить сообщение:\n{e}")

    def _schedule_auto_refresh(self):
        """Автообновление сообщений каждые 5 секунд"""
        try:
            if self.window.winfo_exists():

                self._add_new_messages()

                self._safe_after(5000, self._schedule_auto_refresh)
        except Exception:
            pass

    def _add_new_messages(self):
        """Добавление только новых сообщений без перерисовки"""

        messages = self.msg_manager.get_messages(self.student_id)


        new_messages = [msg for msg in messages if msg['message_id'] not in self.loaded_message_ids]

        if new_messages:

            self.msg_manager.mark_all_as_read(self.student_id, reader_type='student')


            for msg in new_messages:
                self._create_message_bubble(msg)
                self.loaded_message_ids.add(msg['message_id'])


            self.messages_frame._parent_canvas.yview_moveto(1.0)

