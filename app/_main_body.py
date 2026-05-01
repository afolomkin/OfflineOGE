"""Entry-point body extracted from start.py::main."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.ui.main_panel import MainPanel
from app.core.network_guard import NetworkGuard
from app.stats.hub import StatisticsHubWindow
from app.editors.students_editor import StudentsEditorWindow
from app.editors.time_check import TimeCheckWindow
from app.editors.answers_editor import AnswersEditorDialog
from app.testing.training import TrainingWindow
from app.admin.panel import AdminPanelWindow
from app.admin.level_recalc import RecalcPasswordWindow
from app.skills.reports import SkillReports


def _cancel_pending_after_callbacks(window):
    try:
        after_ids = window.tk.eval("after info").split()
    except Exception:
        return

    for after_id in after_ids:
        try:
            window.after_cancel(after_id)
        except Exception:
            pass


def main():
    """Точка входа: создаёт главное окно и запускает mainloop."""

    _drag_state = {"x": 0, "y": 0}

    def start_move(event):
        _drag_state["x"] = event.x
        _drag_state["y"] = event.y

    def on_move(event):
        deltax = event.x - _drag_state["x"]
        deltay = event.y - _drag_state["y"]
        x = _state.nachalo.winfo_x() + deltax
        y = _state.nachalo.winfo_y() + deltay
        _state.nachalo.geometry(f"+{x}+{y}")


    _state.nachalo = ctk.CTk()
    _state.nachalo.overrideredirect(True)


    NetworkGuard.block_internet()


    screen_width = _state.nachalo.winfo_screenwidth()
    screen_height = _state.nachalo.winfo_screenheight()


    BASE_WIDTH = 1920
    BASE_HEIGHT = 1080


    scale_x = screen_width / BASE_WIDTH
    scale_y = screen_height / BASE_HEIGHT
    _state.SCALE_FACTOR = min(scale_x, scale_y)


    _state.SCALE_FACTOR = max(0.7, min(_state.SCALE_FACTOR, 1.5))

    print(f"Разрешение экрана: {screen_width}x{screen_height}")
    print(f"Коэффициент масштабирования: {_state.SCALE_FACTOR:.2f}")


    Theme.apply_global_style(_state.nachalo)
    _state.nachalo.configure(fg_color=Theme.BG_BASE)

    _state.skill_manager = SkillReports(_state.filepath)
    _state.skill_manager.auto_sync_on_start(_state.filepath)

    MainPanel()

    window_width = int(screen_width * 0.9)
    window_height = int(screen_height * 0.85)
    _state.nachalo.geometry(
        f"{window_width}x{window_height}+{int((screen_width - window_width) / 2)}+{int((screen_height - window_height) / 2)}"
    )

    _state.nachalo.bind("<Button-1>", start_move)
    _state.nachalo.bind("<B1-Motion>", on_move)

    left_panel_color = Theme.SIDEBAR
    button_hover_color = Theme.SIDEBAR_HOVER
    button_text_color = Theme.SIDEBAR_TEXT
    menu_indicator_color = Theme.SIDEBAR_INDICATOR

    left_frame = ctk.CTkFrame(
        master=_state.nachalo,
        fg_color=left_panel_color,
        border_width=0,
    )
    left_frame.grid(row=0, column=0, sticky="ns", rowspan=2)
    left_frame.grid_columnconfigure(0, weight=1)

    _state.nachalo.grid_columnconfigure(1, weight=1)
    _state.nachalo.grid_rowconfigure(0, weight=1)


    try:
        logo_path = _state.filepath + "/logo.png"
        if os.path.exists(logo_path):
            logo_image = Image.open(logo_path)

            logo_image = logo_image.resize((200, 200), Image.LANCZOS)
            logo_photo = ImageTk.PhotoImage(logo_image)


            logo_container = tk.Frame(left_frame, bg=left_panel_color)
            logo_container.pack(side="top", fill="x", pady=(15, 5))


            label_logo = tk.Label(
                logo_container,
                image=logo_photo,
                bg=left_panel_color,
                cursor="hand2",
            )
            label_logo.image = logo_photo
            label_logo.pack(pady=(0, 0))


            label_text = ctk.CTkLabel(
                logo_container,
                text="Оффлайн ОГЭ",
                bg_color=left_panel_color,
                text_color=Theme.SIDEBAR_TEXT,
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=Theme.scale_font_size(15), weight="bold"),
            )
            label_text.pack(pady=(0, 0))


            def show_about():
                about_win = tk.Toplevel(_state.nachalo)
                about_win.title("Оффлайн ОГЭ")
                about_win.geometry("600x360")
                about_win.resizable(False, False)
                about_win.configure(bg=Theme.BG_PANEL)

                about_win.update_idletasks()
                x = (about_win.winfo_screenwidth() // 2) - (600 // 2)
                y = (about_win.winfo_screenheight() // 2) - (360 // 2)
                about_win.geometry(f"600x360+{x}+{y}")

                header = tk.Frame(about_win, bg=Theme.PRIMARY, height=64)
                header.pack(fill="x", side="top")
                header.pack_propagate(False)
                tk.Label(
                    header,
                    text="Оффлайн ОГЭ",
                    font=(Theme.FONT_FAMILY_UI, 18, "bold"),
                    bg=Theme.PRIMARY,
                    fg=Theme.TEXT_ON_PRIMARY,
                ).pack(side="left", padx=20, pady=14)

                desc_label = tk.Label(
                    about_win,
                    text="Адаптивная система персонализированной\nподготовки к ОГЭ по информатике",
                    font=(Theme.FONT_FAMILY_UI, 11),
                    bg=Theme.BG_PANEL,
                    fg=Theme.TEXT_SECONDARY,
                    justify="center",
                )
                desc_label.pack(pady=(20, 20))

                content_frame = tk.Frame(about_win, bg=Theme.BG_PANEL)
                content_frame.pack(pady=4, padx=40)

                try:
                    logo_img = Image.open(logo_path)
                    logo_img = logo_img.resize((120, 120), Image.LANCZOS)
                    logo_tk = ImageTk.PhotoImage(logo_img)
                    logo_label = tk.Label(content_frame, image=logo_tk, bg=Theme.BG_PANEL)
                    logo_label.image = logo_tk
                    logo_label.pack(side="left", padx=(0, 30))
                except Exception:
                    pass

                authors_frame = tk.Frame(content_frame, bg=Theme.BG_PANEL)
                authors_frame.pack(side="left", anchor="w")

                tk.Label(
                    authors_frame,
                    text="Авторы:",
                    font=(Theme.FONT_FAMILY_UI, 13, "bold"),
                    bg=Theme.BG_PANEL,
                    fg=Theme.TEXT_PRIMARY,
                    anchor="w",
                ).pack(anchor="w", pady=(0, 10))

                authors = ["Синицын В.", "Сарычев С.", "Фоломкин А.И."]
                for author in authors:
                    tk.Label(
                        authors_frame,
                        text=author,
                        font=(Theme.FONT_FAMILY_UI, 12),
                        bg=Theme.BG_PANEL,
                        fg=Theme.TEXT_SECONDARY,
                        anchor="w",
                    ).pack(anchor="w", pady=3)

                close_btn = tk.Button(
                    about_win,
                    text="Закрыть",
                    command=about_win.destroy,
                    bg=Theme.PRIMARY,
                    fg=Theme.TEXT_ON_PRIMARY,
                    activebackground=Theme.PRIMARY_HOVER,
                    activeforeground=Theme.TEXT_ON_PRIMARY,
                    font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                    relief="flat",
                    padx=24,
                    pady=6,
                    cursor="hand2",
                    bd=0,
                )
                close_btn.pack(pady=(16, 16))


            label_logo.bind("<Button-1>", lambda e: show_about())
        else:

            label_title = ctk.CTkLabel(
                left_frame,
                text="Offline OGE",
                bg_color=left_panel_color,
                text_color=Theme.SIDEBAR_TEXT,
                height=60,
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=Theme.scale_font_size(20), weight="bold"),
            )
            label_title.pack(side="top", fill="x")
    except Exception as e:

        label_title = ctk.CTkLabel(
            left_frame,
            text="Offline OGE",
            bg_color=left_panel_color,
            text_color=Theme.SIDEBAR_TEXT,
            height=60,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=Theme.scale_font_size(20), weight="bold"),
        )
        label_title.pack(side="top", fill="x")


    button_height = int(55 * _state.SCALE_FACTOR)

    button_names = [
        "Тестирование									",
        "Статистика									  ",
        "Пользователи									",
        "Задания для тестов							",
        "Проверка времени						 ",
        "Пересчёт уровня заданий				",
        "Администратор							  ",
        "Выход",
    ]


    def on_button_click(number):
        if number == 2:
            StatisticsHubWindow(_state.nachalo)
        elif number == 3:
            StudentsEditorWindow()
        elif number == 1:
            TrainingWindow()
        elif number == 4:
            AnswersEditorDialog()
        elif number == 5:
            TimeCheckWindow()
        elif number == 7:
            AdminPanelWindow()
        elif number == 6:
            RecalcPasswordWindow()

    def close_window():
        try:
            NetworkGuard.unblock_internet()

            if os.path.exists("started.txt"):
                os.remove("started.txt")

            _state.utils.filelog("Файл проверки на запуск нескольких копий удалён")
            _state.utils.filelog("Выход из программы")
        except Exception as e:
            print(f"Ошибка при удалении файла: {e}")

        try:
            _cancel_pending_after_callbacks(_state.nachalo)
            _state.nachalo.quit()
            _state.nachalo.destroy()
        except Exception:
            pass


        os._exit(0)

    for i in range(len(button_names)):
        btn_container = tk.Frame(left_frame, bg=left_panel_color)
        btn_container.pack(fill="x", padx=0, pady=4)

        indicator = tk.Frame(btn_container, bg=left_panel_color, width=4)
        indicator.pack(side="left", fill="y")

        if i != len(button_names) - 1:
            button = ctk.CTkButton(
                btn_container,
                text=f"  {button_names[i].strip()}",
                anchor="w",
                corner_radius=0,
                fg_color=left_panel_color,
                hover_color=button_hover_color,
                text_color=button_text_color,
                height=button_height,
                command=lambda i=i, ind=indicator: (
                    ind.configure(bg=menu_indicator_color),
                    on_button_click(i + 1),
                    _state.nachalo.after(180, lambda: ind.configure(bg=left_panel_color)),
                ),
                font=ctk.CTkFont(
                    family=Theme.FONT_FAMILY_UI,
                    size=Theme.scale_font_size(16),
                    weight="bold",
                ),
            )
            button.pack(side="left", fill="both", expand=True, padx=(0, 15))
        else:
            button = ctk.CTkButton(
                btn_container,
                text="  Выход",
                command=close_window,
                fg_color=left_panel_color,
                hover_color=button_hover_color,
                text_color=button_text_color,
                height=button_height,
                corner_radius=0,
                anchor="w",
                font=ctk.CTkFont(
                    family=Theme.FONT_FAMILY_UI,
                    size=Theme.scale_font_size(16),
                    weight="bold",
                ),
            )
            button.pack(side="left", fill="both", expand=True, padx=(0, 15))


    def load_organization_name():
        """Загрузка названия организации из БД."""
        try:
            db_path = os.path.join(_state.filepath, "database.db")
            if os.path.exists(db_path):
                conn = sqlite3.connect(db_path)
                cursor = conn.cursor()
                cursor.execute("SELECT value FROM settings WHERE key = 'organization_name'")
                result = cursor.fetchone()
                conn.close()
                return result[0] if result else ""
            return ""
        except Exception:
            return ""

    org_name = load_organization_name()
    if org_name:
        org_label = ctk.CTkLabel(
            left_frame,
            text=org_name,
            bg_color=left_panel_color,
            text_color=Theme.SIDEBAR_TEXT_MUTED,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=Theme.scale_font_size(9)),
            wraplength=int(250 * _state.SCALE_FACTOR)
        )
        org_label.pack(side="bottom", padx=10, pady=10)


    inet = open(_state.filepath + "/internet.txt", "r", encoding="utf-8").read()
    if int(inet) == 1:
        thread = threading.Thread(target=NetworkGuard.check_internet)
        thread.daemon = True
        thread.start()

    Theme.ensure_ctk_fonts()
    _state.nachalo.protocol("WM_DELETE_WINDOW", close_window)

    _state.nachalo.mainloop()
