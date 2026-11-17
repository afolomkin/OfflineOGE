"""Auto-split from start.py (classes: SkillLabeler)."""

from app._deps import *  # noqa: F401,F403
import tempfile
import tkinter as tk
import tkinter.ttk as ttk
import customtkinter as ctk
from tkinter import messagebox

from app.ui.theme import Theme
from app.ui import icons as ui_icons
from app import _state

from app.core.utils import Utils
from app.core import ref_cache, test_history_repo
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import active_task_filenames


def _chart_output_dir() -> str:
    """Каталог для HTML-графиков редактора навыков.

    Раньше файл писался относительным путём, то есть в текущий рабочий
    каталог процесса: у Qt-редактора и у встроенного Tk-редактора он
    получался разным, а при запуске из ярлыка — непредсказуемым. Складываем
    графики в пользовательский каталог приложения рядом с кэшем графиков.
    """
    base = (
        os.environ.get("LOCALAPPDATA")
        or os.environ.get("APPDATA")
        or tempfile.gettempdir()
    )
    return os.path.join(base, "OfflineOGE", "charts")


def _chart_output_path(filename: str) -> str:
    """Абсолютный путь для HTML-файла графика."""
    return os.path.join(_chart_output_dir(), os.path.basename(filename))


def _message(kind, title, text):
    """Диалог сообщения: Tk в UI-режиме, Qt — когда Tk-рут недоступен."""
    if getattr(_state, "nachalo", None) is not None:
        {"showinfo": messagebox.showinfo,
         "showwarning": messagebox.showwarning,
         "showerror": messagebox.showerror}[kind](title, text)
        return
    from PySide6.QtWidgets import QApplication, QMessageBox
    parent = QApplication.activeWindow()
    if kind == "askyesno":
        box = QMessageBox(parent)
        box.setWindowTitle(title)
        box.setText(text)
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        return box.exec() == QMessageBox.Yes
    qt_kind = {"showinfo": QMessageBox.information,
               "showwarning": QMessageBox.warning,
               "showerror": QMessageBox.critical}[kind]
    qt_kind(parent, title, text)


class SkillLabeler:
    """Редактор для маркировки навыков заданий с визуальной аналитикой."""

    COLORS = {
        "solved": Theme.SUCCESS,
        "not_solved": Theme.DANGER,
        "partial": "#f59e0b",
        "primary": Theme.PRIMARY,
        "secondary": "#8b5cf6",
        "accent": "#f59e0b",
        "success": Theme.SUCCESS,
        "danger": Theme.DANGER,
        "warning": "#f59e0b",
        "info": Theme.PRIMARY,
        "task_colors": [
            Theme.PRIMARY,
            "#8b5cf6",
            "#ec4899",
            "#f59e0b",
            Theme.SUCCESS,
            "#06b6d4",
            "#6366f1",
            "#f97316",
            "#84cc16",
            "#14b8a6",
        ],
        "success_gradient": ["#fef3c7", "#fde68a", "#fbbf24", "#f59e0b"],
        "fail_gradient": ["#fee2e2", "#fca5a5", "#f87171", Theme.DANGER],
    }

    WEIGHT_MAP = {"низкий": 0.3, "средний": 0.6, "высокий": 0.9}
    PRIORITY_VALUES = list(WEIGHT_MAP.keys())
    DEFAULT_PRIORITY = "средний"

    def __init__(self, parent=None, base_path=None, embedded=False, container=None):
        """Инициализация редактора."""
        from app import _state

        if getattr(sys, "frozen", False):
            base_dir = os.path.dirname(sys.executable)
        else:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        if base_path:
            self.image_base = base_path
        elif _state.filepath:
            self.image_base = _state.filepath
        else:
            set_path = os.path.join(base_dir, "set.txt")
            try:
                self.image_base = open(set_path, encoding="utf-8").read().strip()
            except Exception:
                self.image_base = ""

        self.image_base = self.image_base.rstrip("/").rstrip("\\")

        self.db_file = os.path.join(self.image_base, "database.db")
        # Путь к статистике общий с Qt-редактором (см. skill_stats_path):
        # иначе запись и чтение уходили в разные файлы в собранном exe.
        from app.skills.skills_editor_qt import skill_stats_path

        self.skill_stats_output = skill_stats_path()

        self.embedded = bool(embedded)
        self.container = container
        self.parent = parent
        self._image_source = None
        self._image_resize_job = None
        self._shortcut_target = None
        self._shortcut_bindings = []

        if self.embedded:
            self.root = container if container is not None else tk.Frame(parent)
            self.is_standalone = False
            try:
                self.root.configure(bg="#EEF2FF")
            except Exception:
                pass
        elif parent is None and getattr(_state, "nachalo", None) is None:
            # Headless-режим (Qt-приложение): Tk-рут не создаётся, класс
            # используется только ради visualize_statistics (plotly → HTML).
            self.root = None
            self.is_standalone = False
            self.current_task_type = None
            self.current_file = None
            self.task_files = []
            self.file_index = -1
            self.unsaved_changes = False
            self.auto_copy = None
            self.init_db()
            return
        else:
            if parent is not None:
                self.root = tk.Toplevel(parent)
            else:
                self.root = tk.Toplevel(_state.nachalo)
            self.is_standalone = False
            self.root.title("Редактор навыков заданий")
            self.root.geometry("1440x900")
            self.root.configure(bg=Theme.BG_BASE)
            try:
                Utils.maximize_window(self.root)
            except Exception:
                pass

        self.current_task_type = tk.StringVar()
        self.current_file = None
        self.task_files = []
        self.file_index = -1
        self.unsaved_changes = False
        self.auto_copy = tk.BooleanVar(value=False)

        self.init_db()
        self.create_widgets()

        if not self.embedded:
            self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

        # Горячие клавиши привязываем к верхнему окну, а при закрытии снимаем,
        # чтобы встроенный редактор не оставлял «висячих» обработчиков.
        try:
            self._shortcut_target = self.root.winfo_toplevel()
        except Exception:
            self._shortcut_target = self.root
        for sequence, callback in (
            ("<Control-s>", lambda e: self.save_current()),
            (
                "<Control-c>",
                lambda e: self.copy_skills_from_previous(quiet=True),
            ),
            ("<Control-v>", lambda e: self.copy_skills_from_any()),
        ):
            try:
                funcid = self._shortcut_target.bind(sequence, callback, add="+")
                self._shortcut_bindings.append((sequence, funcid))
            except Exception:
                pass

    def init_db(self):
        """Инициализация базы данных."""
        self.conn = sqlite3.connect(self.db_file)
        self.c = self.conn.cursor()

        self.c.execute("""
			CREATE TABLE IF NOT EXISTS skills (
				skill_id INTEGER PRIMARY KEY AUTOINCREMENT,
				task_type INTEGER NOT NULL,
				skill_name TEXT UNIQUE NOT NULL,
				priority TEXT DEFAULT 'средний'
			)
		""")

        self.c.execute("""
			CREATE TABLE IF NOT EXISTS task_skills (
				task_id TEXT NOT NULL,
				skill_id INTEGER NOT NULL,
				weight REAL NOT NULL,
				PRIMARY KEY (task_id, skill_id),
				FOREIGN KEY (skill_id) REFERENCES skills(skill_id)
			)
		""")
        self.conn.commit()
        self.ensure_reference_priority()

    def ensure_reference_priority(self):
        """Программно проверяет наличие колонки reference_priority у микронавыков.

        Если колонки нет — добавляет её и заполняет значением из текущего priority.
        Это гарантирует, что у каждого навыка всегда есть «эталонный» приоритет,
        даже если база создавалась старой версией приложения.
        """
        existing = {
            row[1]
            for row in self.c.execute("PRAGMA table_info(skills)").fetchall()
        }
        if "reference_priority" not in existing:
            self.c.execute(
                "ALTER TABLE skills ADD COLUMN reference_priority TEXT DEFAULT 'средний'"
            )
            # Заполняем эталон из текущего priority для уже существующих навыков
            self.c.execute(
                "UPDATE skills SET reference_priority = priority WHERE reference_priority IS NULL"
            )
            self.conn.commit()

    def create_widgets(self):
        """Создание современного интерфейса редактора навыков."""
        skill_bg = "#EEF2FF" if self.embedded else Theme.BG_BASE
        surface = "#FFFFFF"
        border = "#E2E8F0"
        text = "#0F172A"
        muted = "#64748B"
        primary = "#2563EB"
        primary_hover = "#1D4ED8"
        primary_soft = "#DBEAFE"
        purple = "#8B5CF6"
        purple_soft = "#EDE9FE"
        pale = "#F8FAFC"

        try:
            self.root.configure(bg=skill_bg)
        except Exception:
            pass

        style = ttk.Style()
        try:
            style.configure(
                "SkillEditor.TCombobox",
                font=(Theme.FONT_FAMILY_UI, 11),
                padding=(4, 3),
            )
        except Exception:
            pass

        def skill_button(
            parent,
            title,
            command,
            primary=False,
            danger=False,
            compact=False,
        ):
            """Единый стиль кнопок редактора навыков."""
            bg = "#2563EB" if primary else surface
            fg = "white" if primary else ("#E11D48" if danger else text)
            active_bg = "#1D4ED8" if primary else "#DBEAFE"
            active_fg = "white" if primary else (
                "#E11D48" if danger else "#2563EB"
            )
            return tk.Button(
                parent,
                text=title,
                command=command,
                bg=bg,
                fg=fg,
                activebackground=active_bg,
                activeforeground=active_fg,
                disabledforeground="#94A3B8",
                relief="flat",
                bd=0,
                cursor="hand2",
                padx=10 if compact else 14,
                pady=5 if compact else 7,
                font=(
                    Theme.FONT_FAMILY_UI,
                    10,
                    "bold" if primary else "normal",
                ),
            )

        # ---- Шапка раздела ----
        header_card = tk.Frame(
            self.root,
            bg=surface,
            highlightbackground=border,
            highlightthickness=1,
        )
        header_card.pack(fill=tk.X, padx=12, pady=(12, 8))

        header_inner = tk.Frame(header_card, bg=surface)
        header_inner.pack(fill=tk.X, padx=16, pady=12)

        header_icon = ctk.CTkFrame(
            header_inner,
            width=44,
            height=44,
            corner_radius=12,
            fg_color=purple_soft,
        )
        header_icon.pack(side=tk.LEFT, padx=(0, 12))
        header_icon.pack_propagate(False)
        self._skill_icon_ref = ui_icons.edit_icon(color=purple)
        ctk.CTkLabel(
            header_icon,
            text="",
            image=self._skill_icon_ref,
        ).pack(expand=True)

        header_title = tk.Frame(header_inner, bg=surface)
        header_title.pack(side=tk.LEFT, fill=tk.Y)
        tk.Label(
            header_title,
            text="Редактор навыков",
            bg=surface,
            fg=text,
            font=(Theme.FONT_FAMILY_UI, 17, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            header_title,
            text="Разметка микронавыков: приоритеты, копирование и аналитика",
            bg=surface,
            fg=muted,
            font=(Theme.FONT_FAMILY_UI, 10),
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        header_summary = tk.Frame(header_inner, bg=surface)
        header_summary.pack(side=tk.RIGHT, fill=tk.Y)

        def add_summary_chip(title):
            chip = tk.Frame(
                header_summary,
                bg=pale,
                highlightbackground=primary_soft,
                highlightthickness=1,
            )
            chip.pack(side=tk.LEFT, padx=(0, 6))
            value = tk.Label(
                chip,
                text="—",
                bg=pale,
                fg=purple,
                font=(Theme.FONT_FAMILY_UI, 13, "bold"),
            )
            value.pack(anchor="w", padx=10, pady=(5, 0))
            tk.Label(
                chip,
                text=title,
                bg=pale,
                fg=muted,
                font=(Theme.FONT_FAMILY_UI, 8),
            ).pack(anchor="w", padx=10, pady=(0, 5))
            return value

        self._skill_type_value = add_summary_chip("Задание")
        self._skill_file_value = add_summary_chip("Файл")
        self._skill_count_value = add_summary_chip("Навыков")

        self._skill_dirty_label = tk.Label(
            header_summary,
            text="",
            bg=surface,
            fg=muted,
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
        )
        self._skill_dirty_label.pack(side=tk.LEFT, padx=(4, 8))

        save_button = skill_button(
            header_summary, "💾 Сохранить", self.save_current, primary=True
        )
        save_button.pack(side=tk.LEFT)

        if not self.embedded:
            skill_button(
                header_summary,
                "✕ Закрыть",
                self.on_closing,
                compact=True,
            ).pack(side=tk.LEFT, padx=(6, 0))

        # ---- Панель выбора задания и файла ----
        toolbar_card = tk.Frame(
            self.root,
            bg=surface,
            highlightbackground=border,
            highlightthickness=1,
        )
        toolbar_card.pack(fill=tk.X, padx=12, pady=(0, 8))

        row_primary = tk.Frame(toolbar_card, bg=surface)
        row_primary.pack(fill=tk.X, padx=12, pady=(9, 4))

        tk.Label(
            row_primary,
            text="Задание:",
            bg=surface,
            fg=muted,
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 5))

        self.type_combo = ttk.Combobox(
            row_primary,
            textvariable=self.current_task_type,
            values=[str(number) for number in current_profile().task_numbers()],
            width=5,
            state="readonly",
            style="SkillEditor.TCombobox",
        )
        self.type_combo.pack(side=tk.LEFT, padx=(0, 14))
        self.type_combo.bind("<<ComboboxSelected>>", self.on_task_type_selected)

        tk.Label(
            row_primary,
            text="Файл:",
            bg=surface,
            fg=muted,
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 5))

        self.file_combo = ttk.Combobox(
            row_primary,
            width=52,
            state="readonly",
            style="SkillEditor.TCombobox",
        )
        self.file_combo.pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8)
        )
        self.file_combo.bind("<<ComboboxSelected>>", self.on_file_selected)

        skill_button(
            row_primary, "◀", self.prev_file, compact=True
        ).pack(side=tk.LEFT, padx=(0, 4))
        skill_button(
            row_primary, "▶", self.next_file, compact=True
        ).pack(side=tk.LEFT, padx=(0, 4))

        row_actions = tk.Frame(toolbar_card, bg=surface)
        row_actions.pack(fill=tk.X, padx=12, pady=(0, 9))

        skill_button(
            row_actions,
            "📋 Копировать",
            lambda: self.copy_skills_from_previous(quiet=True),
            compact=True,
        ).pack(side=tk.LEFT, padx=(0, 6))
        skill_button(
            row_actions,
            "📂 Из файла...",
            self.copy_skills_from_any,
            compact=True,
        ).pack(side=tk.LEFT, padx=(0, 12))

        tk.Checkbutton(
            row_actions,
            text="Автокопирование",
            variable=self.auto_copy,
            bg=surface,
            fg=text,
            activebackground=surface,
            activeforeground=primary,
            selectcolor=surface,
            font=(Theme.FONT_FAMILY_UI, 10),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        ).pack(side=tk.LEFT)

        if not self.embedded:
            skill_button(
                row_actions,
                "🧭 Диагностика путей",
                self.show_path_diagnostics,
                compact=True,
            ).pack(side=tk.RIGHT, padx=(6, 0))

        skill_button(
            row_actions,
            "↻ Обновить",
            self.on_task_type_selected,
            compact=True,
        ).pack(side=tk.RIGHT, padx=(6, 0))
        skill_button(
            row_actions,
            "📚 Справочник",
            self.manage_skills_dialog,
            compact=True,
        ).pack(side=tk.RIGHT, padx=(6, 0))

        # ---- Рабочая область: изображение + навыки ----
        content = tk.Frame(self.root, bg=skill_bg)
        content.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))
        content.grid_rowconfigure(0, weight=1)
        content.grid_columnconfigure(0, weight=11, uniform="skill_columns")
        content.grid_columnconfigure(1, weight=9, uniform="skill_columns")

        image_card = tk.Frame(
            content,
            bg=surface,
            highlightbackground=border,
            highlightthickness=1,
        )
        image_card.grid(
            row=0, column=0, sticky="nsew", padx=(0, 6)
        )

        image_head = tk.Frame(image_card, bg=surface)
        image_head.pack(fill=tk.X, padx=12, pady=(10, 6))
        tk.Label(
            image_head,
            text="🖼 Изображение задания",
            bg=surface,
            fg=text,
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
        ).pack(side=tk.LEFT)
        self._image_caption = tk.Label(
            image_head,
            text="",
            bg=surface,
            fg=muted,
            font=(Theme.FONT_FAMILY_UI, 9),
        )
        self._image_caption.pack(side=tk.RIGHT)

        image_holder = tk.Frame(
            image_card,
            bg=pale,
            highlightbackground=border,
            highlightthickness=1,
        )
        image_holder.pack(
            fill=tk.BOTH, expand=True, padx=10, pady=(0, 10)
        )
        self.image_label = tk.Label(
            image_holder,
            bg=pale,
            fg=muted,
            font=(Theme.FONT_FAMILY_UI, 11),
            text="Выберите задание",
            compound="center",
        )
        self.image_label.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)
        self.image_label.bind("<Configure>", self._on_image_configure)

        skills_card = tk.Frame(
            content,
            bg=surface,
            highlightbackground=border,
            highlightthickness=1,
        )
        skills_card.grid(
            row=0, column=1, sticky="nsew", padx=(6, 0)
        )

        skills_head = tk.Frame(skills_card, bg=surface)
        skills_head.pack(fill=tk.X, padx=12, pady=(10, 4))
        tk.Label(
            skills_head,
            text="📚 Навыки задания",
            bg=surface,
            fg=text,
            font=(Theme.FONT_FAMILY_UI, 12, "bold"),
        ).pack(side=tk.LEFT)
        self._skill_count_badge = tk.Label(
            skills_head,
            text="0",
            bg=purple_soft,
            fg=purple,
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            padx=8,
            pady=2,
        )
        self._skill_count_badge.pack(side=tk.RIGHT)

        skills_actions = tk.Frame(skills_card, bg=surface)
        skills_actions.pack(fill=tk.X, padx=12, pady=(0, 6))
        skill_button(
            skills_actions,
            "➕ Добавить",
            self.add_skill_dialog,
            primary=True,
            compact=True,
        ).pack(side=tk.LEFT, padx=(0, 6))
        skill_button(
            skills_actions,
            "🗑 Удалить",
            self.delete_selected_skill,
            danger=True,
            compact=True,
        ).pack(side=tk.LEFT)

        try:
            style.configure(
                "SkillLabeler.Treeview",
                rowheight=36,
                font=(Theme.FONT_FAMILY_UI, 11),
                background=surface,
                fieldbackground=surface,
                foreground=text,
                borderwidth=0,
            )
            style.map(
                "SkillLabeler.Treeview",
                background=[("selected", purple_soft)],
                foreground=[("selected", "#5B21B6")],
            )
            style.configure(
                "SkillLabeler.Treeview.Heading",
                font=(Theme.FONT_FAMILY_UI, 11, "bold"),
                background=primary_soft,
                foreground="#1D4ED8",
                relief="flat",
                borderwidth=0,
                padding=(6, 7),
            )
            style.map(
                "SkillLabeler.Treeview.Heading",
                background=[("active", primary_hover)],
            )
        except Exception:
            pass

        tree_frame = tk.Frame(skills_card, bg=surface)
        tree_frame.pack(
            fill=tk.BOTH, expand=True, padx=10, pady=(0, 4)
        )

        columns = ("skill_id", "skill_name", "weight")
        self.tree = ttk.Treeview(
            tree_frame,
            columns=columns,
            show="headings",
            style="SkillLabeler.Treeview",
            selectmode="browse",
        )
        self.tree.heading("skill_id", text="ID")
        self.tree.heading("skill_name", text="Навык")
        self.tree.heading("weight", text="Приоритет")
        self.tree.column(
            "skill_id", width=55, minwidth=50, anchor=tk.CENTER, stretch=False
        )
        self.tree.column(
            "skill_name", width=400, minwidth=260, anchor="w", stretch=True
        )
        self.tree.column(
            "weight", width=120, minwidth=105, anchor=tk.CENTER, stretch=False
        )
        for category, color in (
            ("низкий", "#64748B"),
            ("средний", "#1D4ED8"),
            ("высокий", "#C2410C"),
        ):
            self.tree.tag_configure(category, foreground=color)

        tree_scroll = ttk.Scrollbar(
            tree_frame, orient="vertical", command=self.tree.yview
        )
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tree_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<Double-1>", self.edit_weight_dialog)

        tk.Label(
            skills_card,
            text="Двойной клик по строке — изменить приоритет",
            bg=surface,
            fg=muted,
            font=(Theme.FONT_FAMILY_UI, 9),
            anchor="w",
        ).pack(fill=tk.X, padx=12, pady=(0, 8))

        # ---- Нижняя строка состояния и аналитика ----
        status_card = tk.Frame(
            self.root,
            bg=surface,
            highlightbackground=border,
            highlightthickness=1,
        )
        status_card.pack(fill=tk.X, padx=12, pady=(0, 12))

        status_inner = tk.Frame(status_card, bg=surface)
        status_inner.pack(fill=tk.X, padx=12, pady=8)

        self.status_label = tk.Label(
            status_inner,
            text="Файл не выбран",
            bg=surface,
            fg=muted,
            anchor="w",
            font=(Theme.FONT_FAMILY_UI, 10),
        )
        self.status_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        skill_button(
            status_inner,
            "🎨 Визуализация",
            self.show_visualization_dialog,
            compact=True,
        ).pack(side=tk.RIGHT, padx=(6, 0))
        skill_button(
            status_inner,
            "📊 Расчёт статистики",
            self.show_calculation_dialog,
            compact=True,
        ).pack(side=tk.RIGHT, padx=(6, 0))
        if self.embedded:
            skill_button(
                status_inner,
                "🧭 Диагностика путей",
                self.show_path_diagnostics,
                compact=True,
            ).pack(side=tk.RIGHT, padx=(6, 0))

        self.type_combo.current(0)
        self.current_task_type.set("1")
        self.on_task_type_selected()

    def _dialog_parent(self):
        """Возвращает окно для модальных диалогов (Frame → Toplevel)."""
        try:
            return self.root.winfo_toplevel()
        except Exception:
            return self.root

    def _unbind_shortcuts(self):
        """Снимает горячие клавиши при закрытии встроенного редактора."""
        for sequence, funcid in getattr(self, "_shortcut_bindings", []):
            try:
                self._shortcut_target.unbind(sequence, funcid)
            except Exception:
                pass
        self._shortcut_bindings = []

    def close(self, save=False):
        """Закрывает соединение с БД и, при необходимости, сохраняет изменения."""
        if save and getattr(self, "unsaved_changes", False):
            try:
                self.save_current(quiet=True)
            except Exception:
                pass
        if getattr(self, "_image_resize_job", None):
            try:
                self.root.after_cancel(self._image_resize_job)
            except Exception:
                pass
            self._image_resize_job = None
        self._unbind_shortcuts()
        try:
            self.conn.close()
        except Exception:
            pass
        if not getattr(self, "embedded", False):
            try:
                self.root.destroy()
            except Exception:
                pass

    def show_calculation_dialog(self):
        """Диалог настройки расчёта статистики."""
        dlg = tk.Toplevel(self.root)
        dlg.title("Параметры расчёта")
        dlg.geometry("550x450")
        dlg.transient(self._dialog_parent())
        Utils.safe_grab_set(dlg)

        classes = ["Все классы"]
        try:
            for cls in test_history_repo.existing_classes(
                self.db_file,
                str(getattr(_state, "current_academic_year", "") or "").strip()
                or None,
            ):
                if cls and cls not in classes:
                    classes.append(cls)
        except Exception:
            pass

        main_frame = ttk.Frame(dlg, padding="25")
        main_frame.pack(fill="both", expand=True)

        ttk.Label(
            main_frame, text="📅 Период анализа", font=(Theme.FONT_FAMILY_UI, 11, "bold")
        ).pack(anchor="w", pady=(0, 10))

        ttk.Label(main_frame, text="Дата начала (ГГГГ-ММ-ДД):").pack(anchor="w", pady=5)
        start_date_var = tk.StringVar(
            value=str(getattr(_state, "GRAPH_START_DATE", "") or "")
        )
        ttk.Entry(main_frame, textvariable=start_date_var, width=35).pack(
            anchor="w", pady=2
        )
        ttk.Label(
            main_frame,
            text="(пусто = начало периода)",
            font=(Theme.FONT_FAMILY_UI, 8),
            foreground="#64748b",
        ).pack(anchor="w")

        ttk.Label(main_frame, text="Дата конца (ГГГГ-ММ-ДД):").pack(
            anchor="w", pady=(15, 5)
        )
        end_date_var = tk.StringVar(
            value=str(getattr(_state, "GRAPH_END_DATE", "") or "")
        )
        ttk.Entry(main_frame, textvariable=end_date_var, width=35).pack(
            anchor="w", pady=2
        )
        ttk.Label(
            main_frame,
            text="(пусто = конец периода)",
            font=(Theme.FONT_FAMILY_UI, 8),
            foreground="#64748b",
        ).pack(anchor="w")

        ttk.Label(main_frame, text="🎓 Класс:", font=(Theme.FONT_FAMILY_UI, 10, "bold")).pack(
            anchor="w", pady=(20, 5)
        )
        class_var = tk.StringVar(value="Все классы")
        ttk.Combobox(
            main_frame,
            textvariable=class_var,
            values=classes,
            state="readonly",
            width=33,
        ).pack(anchor="w", pady=2)

        ttk.Label(main_frame, text="📁 Имя файла:", font=(Theme.FONT_FAMILY_UI, 10, "bold")).pack(
            anchor="w", pady=(15, 5)
        )
        filename_var = tk.StringVar(value=self.skill_stats_output)
        ttk.Entry(main_frame, textvariable=filename_var, width=45).pack(
            anchor="w", pady=2
        )

        def start_calculation():
            """Запускает calculation."""
            start_date = start_date_var.get().strip() or None
            end_date = end_date_var.get().strip() or None
            selected_class = class_var.get()
            output_file = filename_var.get().strip() or self.skill_stats_output

            if start_date:
                try:
                    datetime.strptime(start_date, "%Y-%m-%d")
                except ValueError:
                    messagebox.showerror("Ошибка", "Неверный формат даты начала")
                    return

            if end_date:
                try:
                    datetime.strptime(end_date, "%Y-%m-%d")
                except ValueError:
                    messagebox.showerror("Ошибка", "Неверный формат даты конца")
                    return

            dlg.destroy()
            self.calculate_skill_statistics(
                start_date, end_date, selected_class, output_file
            )

        btn_frame = ttk.Frame(main_frame)
        btn_frame.pack(fill="x", pady=(25, 0))

        ttk.Button(btn_frame, text="Запустить расчёт", command=start_calculation).pack(
            side="left", padx=5
        )
        ttk.Button(btn_frame, text="Отмена", command=dlg.destroy).pack(
            side="left", padx=5
        )

    def calculate_skill_statistics(
        self,
        start_date=None,
        end_date=None,
        selected_class="Все классы",
        output_file=None,
    ):
        """Расчёт статистики навыков."""
        if output_file is None:
            output_file = self.skill_stats_output

        if not os.path.exists(self.db_file):
            messagebox.showerror("Ошибка", f"База {self.db_file} не найдена")
            return

        stats = {i: {} for i in current_profile().task_numbers()}
        processed_lines = 0
        skipped_files = 0
        filtered_count = 0

        try:
            records = list(
                test_history_repo.iter_records(
                    self.db_file,
                    academic_year=str(
                        getattr(_state, "current_academic_year", "") or ""
                    ).strip()
                    or None,
                )
            )
            if not records:
                raise Exception("В test_history нет данных")

            for record in records:
                record_date = str(record.get("test_date", "")).strip()
                record_class = str(record.get("klass", "")).strip()

                if start_date and record_date < start_date:
                    filtered_count += 1
                    continue
                if end_date and record_date > end_date:
                    filtered_count += 1
                    continue
                if selected_class != "Все классы" and record_class != selected_class:
                    filtered_count += 1
                    continue

                processed_lines += 1

                tasks = (
                    record.get("tasks")
                    if isinstance(record.get("tasks"), dict)
                    else {}
                )
                for task_num, task_data in tasks.items():
                    if not isinstance(task_data, dict):
                        continue
                    filename = str(task_data.get("image", "") or "").strip()
                    if not filename:
                        continue

                    try:
                        task_type = int(filename.split("_")[0])
                        if task_type < 1:
                            continue
                    except (ValueError, IndexError):
                        continue

                    task_id = f"{task_type}/{filename}"
                    self.c.execute(
                        "SELECT skill_id FROM task_skills WHERE task_id = ?", (task_id,)
                    )
                    skill_rows = self.c.fetchall()

                    if not skill_rows:
                        skipped_files += 1
                        continue

                    is_solved = int(task_data.get("is_solved", 0) or 0) == 1
                    stats.setdefault(task_type, {})

                    for (skill_id,) in skill_rows:
                        if skill_id not in stats[task_type]:
                            stats[task_type][skill_id] = [0, 0]

                        if is_solved:
                            stats[task_type][skill_id][0] += 1
                        else:
                            stats[task_type][skill_id][1] += 1

            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(stats, f, ensure_ascii=False, indent=2)

            filter_info = (
                f"\nОтфильтровано: {filtered_count}" if filtered_count > 0 else ""
            )
            messagebox.showinfo(
                "Готово",
                f"Обработано: {processed_lines}{filter_info}\n"
                f"Пропущено файлов: {skipped_files}\n"
                f"Сохранено: {output_file}",
            )

        except Exception as e:
            messagebox.showerror("Ошибка", str(e))

    def show_visualization_dialog(self):
        """Диалог выбора параметров визуализации."""
        if not os.path.exists(self.skill_stats_output):
            messagebox.showerror("Ошибка", "Сначала выполните расчёт статистики")
            return

        dlg = tk.Toplevel(self.root)
        dlg.title("🎨 Визуализация данных - НОВЫЙ ДИЗАЙН")
        dlg.geometry("750x700")
        dlg.transient(self._dialog_parent())
        Utils.safe_grab_set(dlg)

        main_frame = ttk.Frame(dlg, padding="25")
        main_frame.pack(fill="both", expand=True)

        ttk.Label(
            main_frame, text="Параметры визуализации", font=(Theme.FONT_FAMILY_UI, 12, "bold")
        ).pack(anchor="w", pady=(0, 15))


        ttk.Label(main_frame, text="Типы заданий:", font=(Theme.FONT_FAMILY_UI, 10, "bold")).pack(
            anchor="w", pady=5
        )
        task_frame = ttk.Frame(main_frame)
        task_frame.pack(anchor="w", pady=5)

        task_vars = {}
        for i in current_profile().task_numbers():
            var = tk.BooleanVar(value=True)
            task_vars[i] = var
            ttk.Checkbutton(task_frame, text=f"{i}", variable=var, width=3).pack(
                side="left", padx=3
            )


        ttk.Label(
            main_frame, text="🎨 Тип визуализации:", font=(Theme.FONT_FAMILY_UI, 10, "bold")
        ).pack(anchor="w", pady=(15, 5))

        viz_type_var = tk.StringVar(value="sunburst_hierarchy")
        viz_types = [
            ("sunburst_hierarchy", "Sunburst - Иерархия заданий и навыков"),
            ("sunburst_success", "Sunburst - Успешность по навыкам"),
            ("multi_donut", "Multi-Donut - Многоуровневые кольца"),
            ("task_skills_sunburst", " Sunburst - Задание → Навыки"),
            ("skills_heatmap", "Heatmap - Тепловая карта навыков"),
            ("progress_bars", "Progress Bars - Прогресс по заданиям"),
            ("radar_success", "Radar - Паутинка успешности"),
            ("treemap_skills", "📦 Treemap - Карта навыков"),
            ("summary_dashboard", "📋 Dashboard - Сводная панель"),
        ]

        for value, text in viz_types:
            ttk.Radiobutton(
                main_frame, text=text, variable=viz_type_var, value=value
            ).pack(anchor="w", pady=2)


        ttk.Label(
            main_frame, text="⚙️ Дополнительно:", font=(Theme.FONT_FAMILY_UI, 10, "bold")
        ).pack(anchor="w", pady=(15, 5))

        show_percent_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            main_frame, text="Показывать проценты", variable=show_percent_var
        ).pack(anchor="w")

        def create_viz():
            """Создаёт viz."""
            selected_tasks = [i for i, var in task_vars.items() if var.get()]
            if not selected_tasks:
                messagebox.showwarning("Внимание", "Выберите хотя бы одно задание")
                return

            dlg.destroy()
            self.visualize_statistics(
                selected_tasks, viz_type_var.get(), show_percent_var.get()
            )

        ttk.Button(
            main_frame,
            text="🎨 ПОСТРОИТЬ КРАСИВЫЙ ГРАФИК",
            command=create_viz,
            style="Accent.TButton",
        ).pack(pady=25, fill="x")

        ttk.Button(main_frame, text="Отмена", command=dlg.destroy).pack()

    def visualize_statistics(self, task_types, viz_type, show_percent):
        """Визуализация статистики навыков."""
        try:
            with open(self.skill_stats_output, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            _message("showerror", "Ошибка", f"Не удалось загрузить статистику: {e}")
            return


        all_skills = set()
        for task_type in task_types:
            if str(task_type) in data:
                all_skills.update(data[str(task_type)].keys())


        filtered_skills = set()
        for skill in all_skills:
            if self.has_image_association(skill):
                filtered_skills.add(skill)

        all_skills = sorted(filtered_skills)


        skill_names = {}
        for skill in all_skills:
            name = self.get_skill_name_by_id(skill)
            skill_names[skill] = name if name else f"Навык {skill}"


        if viz_type == "sunburst_hierarchy":
            self._create_sunburst_hierarchy(data, task_types, all_skills, skill_names)
        elif viz_type == "sunburst_success":
            self._create_sunburst_success(data, task_types, all_skills, skill_names)
        elif viz_type == "multi_donut":
            self._create_multi_donut(data, task_types, all_skills, skill_names)
        elif viz_type == "task_skills_sunburst":
            self._create_task_skills_sunburst(data, task_types, all_skills, skill_names)
        elif viz_type == "skills_heatmap":
            self._create_skills_heatmap(
                data, task_types, all_skills, skill_names, show_percent
            )
        elif viz_type == "progress_bars":
            self._create_progress_bars(data, task_types, all_skills, skill_names)
        elif viz_type == "radar_success":
            self._create_radar_success(data, task_types, all_skills, skill_names)
        elif viz_type == "treemap_skills":
            self._create_treemap_skills(data, task_types, all_skills, skill_names)
        elif viz_type == "summary_dashboard":
            self._create_summary_dashboard_new(
                data, task_types, all_skills, skill_names
            )

    def _create_sunburst_hierarchy(self, data, task_types, skills, skill_names):
        """Sunburst: иерархия заданий и навыков."""
        labels = ["Все задания"]
        parents = [""]
        values = []
        colors = []

        total_all = 0

        for task_type in sorted(task_types):
            if str(task_type) not in data:
                continue

            task_total = sum(v[0] + v[1] for v in data[str(task_type)].values())
            if task_total == 0:
                continue

            labels.append(f"Задание {task_type}")
            parents.append("Все задания")
            values.append(task_total)
            colors.append(
                self.COLORS["task_colors"][
                    (task_type - 1) % len(self.COLORS["task_colors"])
                ]
            )
            total_all += task_total


            for skill_id in sorted(data[str(task_type)].keys()):
                skill_data = data[str(task_type)][skill_id]
                skill_total = skill_data[0] + skill_data[1]
                if skill_total == 0:
                    continue

                skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")
                labels.append(f"{skill_name}")
                parents.append(f"Задание {task_type}")
                values.append(skill_total)


                success_rate = skill_data[0] / skill_total if skill_total > 0 else 0
                if success_rate >= 0.75:
                    colors.append(Theme.SUCCESS)
                elif success_rate >= 0.5:
                    colors.append("#f59e0b")
                else:
                    colors.append(Theme.DANGER)

        values.insert(0, total_all)
        colors.insert(0, Theme.PRIMARY)

        fig = go.Figure(
            go.Sunburst(
                labels=labels,
                parents=parents,
                values=values,
                marker=dict(colors=colors),
                branchvalues="total",
                insidetextorientation="radial",
                textfont=dict(size=11, color="white"),
                hovertemplate="<b>%{label}</b><br>Всего: %{value}<br>Процент от родителя: %{percentParent}<extra></extra>",
            )
        )

        fig.update_layout(
            title=dict(
                text="ИЕРАРХИЯ: Задания -> Навыки<br><sup>Цвет навыка = успешность (Зелёный >75% Жёлтый 50-75% Красный <50%)</sup>",
                x=0.5,
                font=dict(size=18, family=Theme.FONT_FAMILY_UI),
            ),
            margin=dict(t=80, l=0, r=0, b=0),
            paper_bgcolor="white",
            plot_bgcolor="white",
        )

        self._save_and_show_html(fig, "sunburst_hierarchy.html")

    def _create_sunburst_success(self, data, task_types, skills, skill_names):
        """Sunburst: структура решено/не решено."""
        labels = ["Все данные"]
        parents = [""]
        values = []
        colors = []

        total_solved = 0
        total_not_solved = 0

        for task_type in sorted(task_types):
            if str(task_type) not in data:
                continue

            task_solved = sum(v[0] for v in data[str(task_type)].values())
            task_not_solved = sum(v[1] for v in data[str(task_type)].values())

            if task_solved + task_not_solved == 0:
                continue


            labels.append(f"Задание {task_type}")
            parents.append("Все данные")
            values.append(task_solved + task_not_solved)
            colors.append(
                self.COLORS["task_colors"][
                    (task_type - 1) % len(self.COLORS["task_colors"])
                ]
            )

            total_solved += task_solved
            total_not_solved += task_not_solved


            if task_solved > 0:
                labels.append(f"Решено")
                parents.append(f"Задание {task_type}")
                values.append(task_solved)
                colors.append(Theme.SUCCESS)


                for skill_id in sorted(data[str(task_type)].keys()):
                    skill_solved = data[str(task_type)][skill_id][0]
                    if skill_solved > 0:
                        skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")
                        labels.append(f"{skill_name}")
                        parents.append(f"Решено")
                        values.append(skill_solved)
                        colors.append("#34d399")

            if task_not_solved > 0:
                labels.append(f"Не решено")
                parents.append(f"Задание {task_type}")
                values.append(task_not_solved)
                colors.append(Theme.DANGER)


                for skill_id in sorted(data[str(task_type)].keys()):
                    skill_not_solved = data[str(task_type)][skill_id][1]
                    if skill_not_solved > 0:
                        skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")
                        labels.append(f"{skill_name}")
                        parents.append(f"Не решено")
                        values.append(skill_not_solved)
                        colors.append("#f87171")

        values.insert(0, total_solved + total_not_solved)
        colors.insert(0, "#60a5fa")

        fig = go.Figure(
            go.Sunburst(
                labels=labels,
                parents=parents,
                values=values,
                marker=dict(colors=colors),
                branchvalues="total",
                insidetextorientation="radial",
                textfont=dict(size=11, color="white"),
                hovertemplate="<b>%{label}</b><br>Количество: %{value}<extra></extra>",
            )
        )

        fig.update_layout(
            title=dict(
                text="СТРУКТУРА: Решено vs Не решено<br><sup>Зелёный = решено, Красный = не решено</sup>",
                x=0.5,
                font=dict(size=18, family=Theme.FONT_FAMILY_UI),
            ),
            margin=dict(t=80, l=0, r=0, b=0),
            paper_bgcolor="white",
            plot_bgcolor="white",
        )

        self._save_and_show_html(fig, "sunburst_success.html")

    def _create_multi_donut(self, data, task_types, skills, skill_names):
        """Multi-Donut: многоуровневые кольца навыков."""
        fig = make_subplots(
            rows=2,
            cols=2,
            specs=[
                [{"type": "domain"}, {"type": "domain"}],
                [{"type": "domain"}, {"type": "domain"}],
            ],
            subplot_titles=[f"Задание {t}" for t in task_types[:4]],
        )

        positions = [(1, 1), (1, 2), (2, 1), (2, 2)]

        for idx, task_type in enumerate(task_types[:4]):
            if str(task_type) not in data:
                continue

            row, col = positions[idx]
            labels = []
            values = []
            colors_list = []

            for skill_id in sorted(data[str(task_type)].keys()):
                skill_data = data[str(task_type)][skill_id]
                total = skill_data[0] + skill_data[1]
                if total == 0:
                    continue

                skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")[:20]
                success_rate = skill_data[0] / total if total > 0 else 0

                labels.append(f"{skill_name}")
                values.append(total)


                if success_rate >= 0.75:
                    colors_list.append(Theme.SUCCESS)
                elif success_rate >= 0.5:
                    colors_list.append("#f59e0b")
                else:
                    colors_list.append(Theme.DANGER)

            if labels:
                fig.add_trace(
                    go.Pie(
                        labels=labels,
                        values=values,
                        marker=dict(colors=colors_list),
                        hole=0.6,
                        textinfo="percent",
                        insidetextorientation="radial",
                        hovertemplate="<b>%{label}</b><br>Всего: %{value}<extra></extra>",
                    ),
                    row=row,
                    col=col,
                )

        fig.update_layout(
            title=dict(
                text="МНОГОУРОВНЕВЫЕ КОЛЬЦА: Навыки по заданиям<br><sup>Зелёный >75% Жёлтый 50-75% Красный <50%</sup>",
                x=0.5,
                font=dict(size=18),
            ),
            height=700,
            showlegend=False,
            paper_bgcolor="white",
            plot_bgcolor="white",
        )

        self._save_and_show_html(fig, "multi_donut.html")

    def _create_task_skills_sunburst(self, data, task_types, skills, skill_names):
        """Sunburst: детализация навыков для каждого задания."""
        for task_type in task_types:
            if str(task_type) not in data:
                continue

            labels = [f"Задание {task_type}"]
            parents = [""]
            values = []
            colors = [Theme.PRIMARY]

            task_total = 0

            for skill_id in sorted(data[str(task_type)].keys()):
                skill_data = data[str(task_type)][skill_id]
                total = skill_data[0] + skill_data[1]
                if total == 0:
                    continue

                skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")
                labels.append(f"{skill_name}")
                parents.append(f"Задание {task_type}")
                values.append(total)
                task_total += total


                if skill_data[0] > 0:
                    labels.append(f"Решено - {skill_name}")
                    parents.append(f"{skill_name}")
                    values.append(skill_data[0])
                    colors.append(Theme.SUCCESS)

                if skill_data[1] > 0:
                    labels.append(f"Не решено - {skill_name}")
                    parents.append(f"{skill_name}")
                    values.append(skill_data[1])
                    colors.append(Theme.DANGER)


                colors.append("rgba(0,0,0,0)")

            if len(labels) > 1:
                values.insert(0, task_total)

                fig = go.Figure(
                    go.Sunburst(
                        labels=labels,
                        parents=parents,
                        values=values,
                        marker=dict(colors=colors),
                        branchvalues="total",
                        insidetextorientation="radial",
                        textfont=dict(size=11),
                        hovertemplate="<b>%{label}</b><br>Количество: %{value}<extra></extra>",
                    )
                )

                fig.update_layout(
                    title=dict(
                        text=f"Задание {task_type}: Детализация по навыкам",
                        x=0.5,
                        font=dict(size=16),
                    ),
                    margin=dict(t=60, l=0, r=0, b=0),
                    paper_bgcolor="white",
                    plot_bgcolor="white",
                )

                self._save_and_show_html(fig, f"task_{task_type}_sunburst.html")

        _message("showinfo", "Готово", f"Создано sunburst графиков: {len(task_types)}")

    def _create_skills_heatmap(
        self, data, task_types, skills, skill_names, show_percent
    ):
        """Тепловая карта навыков по заданиям"""
        z_values = []
        y_labels = []

        for skill in skills:
            row = []
            skill_name = skill_names.get(str(skill), f"Навык {skill}")

            for task_type in sorted(task_types):
                if str(task_type) in data and str(skill) in data[str(task_type)]:
                    skill_data = data[str(task_type)][str(skill)]
                    total = skill_data[0] + skill_data[1]

                    if show_percent and total > 0:
                        percent = (skill_data[0] / total) * 100
                        row.append(round(percent, 1))
                    else:
                        row.append(skill_data[0])
                else:
                    row.append(0)

            y_labels.append(skill_name[:30])
            z_values.append(row)

        x_labels = [f"З{t}" for t in sorted(task_types)]

        fig = go.Figure(
            data=go.Heatmap(
                z=z_values,
                x=x_labels,
                y=y_labels,
                colorscale="RdYlGn",
                zmin=0,
                zmax=100 if show_percent else None,
                showscale=True,
                text=z_values,
                texttemplate="%{text:.0f}%" if show_percent else "%{text}",
                textfont={"size": 10, "color": "black"},
                hovertemplate="<b>%{y}</b><br>%{x}<br>Значение: %{z:.1f}"
                + ("%" if show_percent else "")
                + "<extra></extra>",
            )
        )

        fig.update_layout(
            title=dict(
                text="ТЕПЛОВАЯ КАРТА: Успешность навыков по заданиям<br><sup>Зелёный = высокая успешность, Красный = низкая</sup>",
                x=0.5,
                font=dict(size=16),
            ),
            xaxis_title="Задания",
            yaxis_title="Навыки",
            height=500 + len(skills) * 25,
            template="plotly_white",
            margin=dict(l=200, r=60, t=80, b=60),
        )

        self._save_and_show_html(fig, "skills_heatmap.html")

    def _create_progress_bars(self, data, task_types, skills, skill_names):
        """Progress bars: успешность навыков по заданиям."""
        fig = make_subplots(
            rows=len(task_types),
            cols=1,
            subplot_titles=[f"Задание {t}" for t in task_types],
            vertical_spacing=0.15,
        )

        for idx, task_type in enumerate(task_types, 1):
            if str(task_type) not in data:
                continue

            y_labels = []
            x_values = []
            colors_list = []

            for skill_id in sorted(data[str(task_type)].keys()):
                skill_data = data[str(task_type)][skill_id]
                total = skill_data[0] + skill_data[1]
                if total == 0:
                    continue

                skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")[:40]
                success_rate = (skill_data[0] / total * 100) if total > 0 else 0

                y_labels.append(skill_name)
                x_values.append(round(success_rate, 1))

                if success_rate >= 75:
                    colors_list.append(Theme.SUCCESS)
                elif success_rate >= 50:
                    colors_list.append("#f59e0b")
                else:
                    colors_list.append(Theme.DANGER)

            if y_labels:
                fig.add_trace(
                    go.Bar(
                        x=x_values,
                        y=y_labels,
                        marker=dict(color=colors_list),
                        orientation="h",
                        text=[f"{v}%" for v in x_values],
                        textposition="outside",
                        hovertemplate="<b>%{y}</b><br>Успешность: %{x:.1f}%<extra></extra>",
                        name=f"Задание {task_type}",
                    ),
                    row=idx,
                    col=1,
                )

        fig.update_layout(
            title=dict(
                text="ПРОГРЕСС: Успешность навыков по заданиям<br><sup>Зелёный >75% Жёлтый 50-75% Красный <50%</sup>",
                x=0.5,
                font=dict(size=16),
            ),
            showlegend=False,
            height=400 + len(task_types) * 200,
            template="plotly_white",
            paper_bgcolor="white",
            plot_bgcolor="white",
            xaxis=dict(range=[0, 100], tickformat=".0f%"),
            margin=dict(l=200, r=60, t=80, b=60),
        )


        for i in range(1, len(task_types) + 1):
            fig.update_xaxes(title_text="Успешность, %", row=i, col=1, range=[0, 100])

        self._save_and_show_html(fig, "progress_bars.html")

    def _create_radar_success(self, data, task_types, skills, skill_names):
        """Radar chart: успешность по навыкам."""
        fig = go.Figure()

        skill_labels = [skill_names.get(str(s), f"Навык {s}")[:20] for s in skills]

        for task_type in task_types:
            if str(task_type) not in data:
                continue

            values = []
            for skill in skills:
                if str(skill) in data[str(task_type)]:
                    skill_data = data[str(task_type)][str(skill)]
                    total = skill_data[0] + skill_data[1]
                    percent = (skill_data[0] / total * 100) if total > 0 else 0
                    values.append(percent)
                else:
                    values.append(0)


            values.append(values[0])
            skill_labels_closed = skill_labels + [skill_labels[0]]

            fig.add_trace(
                go.Scatterpolar(
                    r=values,
                    theta=skill_labels_closed,
                    fill="toself",
                    name=f"Задание {task_type}",
                    line=dict(
                        color=self.COLORS["task_colors"][
                            (task_type - 1) % len(self.COLORS["task_colors"])
                        ],
                        width=2,
                    ),
                    opacity=0.7,
                )
            )

        fig.update_layout(
            polar=dict(
                radialaxis=dict(visible=True, range=[0, 100], tickformat=".0f%")
            ),
            showlegend=True,
            title=dict(text="RADAR: Успешность по навыкам", x=0.5, font=dict(size=16)),
            height=600,
            template="plotly_white",
        )

        self._save_and_show_html(fig, "radar_success.html")

    def _create_treemap_skills(self, data, task_types, skills, skill_names):
        """Treemap: иерархия заданий и навыков."""
        labels = []
        parents = []
        values = []
        colors = []


        labels.append("Все задания")
        parents.append("")
        values.append(0)
        colors.append("#f1f5f9")

        for task_type in sorted(task_types):
            if str(task_type) not in data:
                continue

            task_total = sum(v[0] + v[1] for v in data[str(task_type)].values())
            if task_total == 0:
                continue


            labels.append(f"Задание {task_type}")
            parents.append("Все задания")
            values.append(task_total)
            colors.append(
                self.COLORS["task_colors"][
                    (task_type - 1) % len(self.COLORS["task_colors"])
                ]
            )


            for skill_id in sorted(data[str(task_type)].keys()):
                skill_data = data[str(task_type)][skill_id]
                total = skill_data[0] + skill_data[1]
                if total == 0:
                    continue

                skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")
                success_rate = skill_data[0] / total if total > 0 else 0

                labels.append(f"{skill_name}")
                parents.append(f"Задание {task_type}")
                values.append(total)


                if success_rate >= 0.75:
                    colors.append(Theme.SUCCESS)
                elif success_rate >= 0.5:
                    colors.append("#f59e0b")
                else:
                    colors.append(Theme.DANGER)

        fig = go.Figure(
            go.Treemap(
                labels=labels,
                parents=parents,
                values=values,
                marker=dict(colors=colors),
                textinfo="label+value+percent parent",
                hovertemplate="<b>%{label}</b><br>Всего: %{value}<br>Процент: %{percentParent}<extra></extra>",
            )
        )

        fig.update_layout(
            title=dict(
                text="📦 TREEMAP: Иерархия заданий и навыков<br><sup>Размер = количество, Цвет = успешность</sup>",
                x=0.5,
                font=dict(size=16),
            ),
            margin=dict(t=60, l=0, r=0, b=0),
        )

        self._save_and_show_html(fig, "treemap_skills.html")

    def _create_summary_dashboard_new(self, data, task_types, skills, skill_names):
        """Сводная панель с несколькими визуализациями."""
        fig = make_subplots(
            rows=2,
            cols=2,
            specs=[
                [{"type": "sunburst"}, {"type": "bar"}],
                [{"type": "heatmap"}, {"type": "indicator"}],
            ],
            subplot_titles=(
                "Sunburst иерархия",
                "Топ навыков",
                "Тепловая карта",
                "Общая успешность",
            ),
        )


        sb_labels = ["Все"]
        sb_parents = [""]
        sb_values = []
        sb_colors = [Theme.PRIMARY]
        total_all = 0

        for task_type in task_types[:3]:
            if str(task_type) not in data:
                continue

            task_total = sum(v[0] + v[1] for v in data[str(task_type)].values())
            if task_total == 0:
                continue

            sb_labels.append(f"З{task_type}")
            sb_parents.append("Все")
            sb_values.append(task_total)
            sb_colors.append(
                self.COLORS["task_colors"][
                    (task_type - 1) % len(self.COLORS["task_colors"])
                ]
            )
            total_all += task_total

        sb_values.insert(0, total_all)

        fig.add_trace(
            go.Sunburst(
                labels=sb_labels,
                parents=sb_parents,
                values=sb_values,
                marker=dict(colors=sb_colors),
                branchvalues="total",
                insidetextorientation="radial",
                textfont=dict(size=9),
                hoverinfo="label+value+percent parent",
            ),
            row=1,
            col=1,
        )


        skill_success = {}
        for skill in skills:
            total_solved = 0
            total_all = 0
            for task_type in task_types:
                if str(task_type) in data and str(skill) in data[str(task_type)]:
                    total_solved += data[str(task_type)][str(skill)][0]
                    total_all += (
                        data[str(task_type)][str(skill)][0]
                        + data[str(task_type)][str(skill)][1]
                    )

            if total_all > 0:
                skill_success[skill] = (total_solved / total_all) * 100

        sorted_skills = sorted(skill_success.items(), key=lambda x: x[1], reverse=True)[
            :5
        ]
        skill_labels = [
            skill_names.get(str(k), f"Навык {k}")[:20] for k, v in sorted_skills
        ]
        skill_values = [v for k, v in sorted_skills]
        skill_colors = [
            Theme.SUCCESS if v >= 75 else "#f59e0b" if v >= 50 else Theme.DANGER
            for v in skill_values
        ]

        fig.add_trace(
            go.Bar(
                x=skill_labels,
                y=skill_values,
                marker=dict(color=skill_colors),
                text=[f"{v:.1f}%" for v in skill_values],
                textposition="outside",
                hovertemplate="<b>%{x}</b><br>Успешность: %{y:.1f}%<extra></extra>",
            ),
            row=1,
            col=2,
        )


        if skills and task_types:
            heatmap_data = []
            y_labels = []
            for skill in skills[:5]:
                row = []
                for task_type in task_types[:4]:
                    if str(task_type) in data and str(skill) in data[str(task_type)]:
                        skill_data = data[str(task_type)][str(skill)]
                        total = skill_data[0] + skill_data[1]
                        percent = (skill_data[0] / total * 100) if total > 0 else 0
                        row.append(round(percent, 1))
                    else:
                        row.append(0)
                heatmap_data.append(row)
                y_labels.append(skill_names.get(str(skill), f"Навык {skill}")[:20])

            x_labels = [f"З{t}" for t in task_types[:4]]

            fig.add_trace(
                go.Heatmap(
                    z=heatmap_data,
                    x=x_labels,
                    y=y_labels,
                    colorscale="RdYlGn",
                    zmin=0,
                    zmax=100,
                    showscale=False,
                    text=heatmap_data,
                    texttemplate="%{text:.0f}%",
                    textfont={"size": 9},
                    hoverinfo="x+y+z",
                ),
                row=2,
                col=1,
            )


        total_solved_all = 0
        total_all_all = 0
        for task_type in task_types:
            if str(task_type) in data:
                for skill_data in data[str(task_type)].values():
                    total_solved_all += skill_data[0]
                    total_all_all += skill_data[0] + skill_data[1]

        overall_percent = (
            (total_solved_all / total_all_all * 100) if total_all_all > 0 else 0
        )

        fig.add_trace(
            go.Indicator(
                mode="gauge+number",
                value=overall_percent,
                title={"text": "Успешность<br>всех заданий"},
                gauge={
                    "axis": {"range": [None, 100]},
                    "bar": {
                        "color": Theme.SUCCESS
                        if overall_percent >= 75
                        else "#f59e0b"
                        if overall_percent >= 50
                        else Theme.DANGER
                    },
                    "steps": [
                        {"range": [0, 50], "color": "#fee2e2"},
                        {"range": [50, 75], "color": "#fef3c7"},
                        {"range": [75, 100], "color": "#d1fae5"},
                    ],
                    "threshold": {
                        "line": {"color": Theme.DANGER, "width": 4},
                        "thickness": 0.75,
                        "value": 50,
                    },
                },
            ),
            row=2,
            col=2,
        )

        fig.update_layout(
            title=dict(
                text="СВОДНАЯ ПАНЕЛЬ АНАЛИЗА НАВЫКОВ",
                x=0.5,
                font=dict(size=20, family=Theme.FONT_FAMILY_UI),
            ),
            height=800,
            showlegend=False,
            template="plotly_white",
            paper_bgcolor="white",
            plot_bgcolor="white",
            margin=dict(t=100, l=40, r=40, b=40),
        )


        fig.update_xaxes(title_text="Навыки", row=1, col=2)
        fig.update_yaxes(title_text="Успешность, %", row=1, col=2, range=[0, 100])

        self._save_and_show_html(fig, "summary_dashboard_new.html")

    def _save_and_show_html(self, fig, filename):
        """Сохранение графика в HTML и открытие в браузере.

        Файл кладём в отдельный каталог и открываем по абсолютному пути:
        относительный путь зависел от рабочего каталога процесса.
        """
        path = _chart_output_path(filename)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            plot(fig, filename=path, auto_open=False, include_plotlyjs="cdn")

            result = _message(
                "askyesno", "Готово", f"График сохранён: {path}\n\nОткрыть в браузере?"
            )
            if result:
                webbrowser.open(path)
        except Exception as e:
            _message("showerror", "Ошибка", f"Не удалось создать график: {e}")

    def update_status(self):
        """Обновление статусной строки и сводки в шапке."""
        skills_count = len(self.tree.get_children()) if hasattr(self, "tree") else 0
        if self.current_file and self.task_files:
            text = (
                f"📁 {self.current_file}  •  файл {self.file_index + 1}/"
                f"{len(self.task_files)}  •  навыков: {skills_count}"
            )
        else:
            text = "Файл не выбран"

        if hasattr(self, "status_label"):
            self.status_label.config(text=text)

        if hasattr(self, "_skill_type_value"):
            value = str(self.current_task_type.get() or "—")
            self._skill_type_value.config(text=value)
        if hasattr(self, "_skill_file_value"):
            value = "—"
            if self.current_file and self.task_files:
                value = f"{self.file_index + 1}/{len(self.task_files)}"
            self._skill_file_value.config(text=value)
        if hasattr(self, "_skill_count_value"):
            self._skill_count_value.config(text=str(skills_count))
        if hasattr(self, "_skill_count_badge"):
            self._skill_count_badge.config(text=str(skills_count))

        if hasattr(self, "_skill_dirty_label"):
            if not self.current_file:
                text, color = "", "#64748B"
            elif self.unsaved_changes:
                text, color = "● Не сохранено", "#B45309"
            else:
                text, color = "✓ Сохранено", "#047857"
            self._skill_dirty_label.config(text=text, fg=color)

    IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".bmp")

    def _list_task_images(self, task_type):
        """Прочитать содержимое папок <image_base>/tasks/<n> и <image_base>/<n>.

        Возвращает (path, all_entries_or_None, error_text). При ошибках
        ``all_entries`` равно ``None`` и в ``error_text`` лежит описание.
        """
        storage = TaskStorage(self.image_base)
        path = storage.existing_task_dir(task_type)
        if not os.path.isdir(path):
            return path, None, f"Папка не найдена: {path}"
        entries: list[str] = []
        seen: set[str] = set()
        for layout in (storage.layout, storage.alternate_layout):
            directory = storage.task_dir(task_type, layout)
            if not os.path.isdir(directory):
                continue
            try:
                for name in os.listdir(directory):
                    if name not in seen:
                        seen.add(name)
                        entries.append(name)
            except OSError as exc:
                return path, None, f"Не удалось прочитать папку:\n{directory}\n\n{exc}"
        return path, entries, None

    def on_task_type_selected(self, event=None):
        """Обработка выбора типа задания."""
        task_type = str(self.current_task_type.get()).strip()
        if not task_type:
            return

        path, all_entries, error = self._list_task_images(task_type)
        self.task_files = []
        self.file_combo["values"] = []

        if error is not None:
            self.file_combo.set("")
            self.clear_image()
            self.image_label.config(
                image="",
                text=(
                    f"{error}\n\n"
                    f"Базовый каталог: {self.image_base!r}\n"
                    f"Тип задания: {task_type!r}\n\n"
                    "Откройте «📋 Диагностика путей» сверху, чтобы\n"
                    "увидеть состояние всех папок задания."
                ),
            )
            self.update_status()
            return

        files = [
            f for f in all_entries if f.lower().endswith(self.IMAGE_EXTENSIONS)
        ]
        # В списке файлов задания оставляем только активные: выключенные
        # (active = 0) — старые задания, оставшиеся после импорта.
        active_names = active_task_filenames(self.image_base)
        if active_names is not None:
            files = [f for f in files if f in active_names]
        self.task_files = sorted(files)
        self.file_combo["values"] = self.task_files

        if self.task_files:
            self.file_combo.current(0)
            self.on_file_selected()
        else:
            self.file_combo.set("")
            self.clear_image()
            sample = ", ".join(all_entries[:5]) if all_entries else "(пусто)"
            self.image_label.config(
                image="",
                text=(
                    "В папке нет картинок\n"
                    f"{path}\n"
                    f"всего файлов: {len(all_entries)}\n"
                    f"первые: {sample}\n\n"
                    "Поддерживаемые расширения: "
                    + ", ".join(self.IMAGE_EXTENSIONS)
                ),
            )

        self.update_status()

    def show_path_diagnostics(self):
        """Показать диагностику путей в одном окне (для отладки сетевых шар)."""
        dlg = tk.Toplevel(self.root)
        dlg.title("Диагностика путей SkillLabeler")
        dlg.geometry("900x600")
        dlg.transient(self._dialog_parent())
        Utils.safe_grab_set(dlg)

        text = tk.Text(dlg, wrap="word", font=("Consolas", 10))
        text.pack(fill="both", expand=True, padx=10, pady=10)

        try:
            cwd = os.getcwd()
        except OSError as exc:
            cwd = f"<ошибка: {exc}>"

        info = []
        info.append("=== SkillLabeler — диагностика путей ===\n")
        info.append(f"sys.platform        : {sys.platform}")
        info.append(f"sys.executable      : {sys.executable}")
        info.append(f"os.getcwd()         : {cwd!r}")
        info.append(f"sys.argv[0]         : {sys.argv[0]!r}")
        info.append(f"frozen              : {bool(getattr(sys, 'frozen', False))}")
        info.append("")
        info.append(f"image_base (repr)   : {self.image_base!r}")
        info.append(
            f"image_base (длина)  : {len(self.image_base)} симв."
            f" / {len(self.image_base.encode('utf-8', errors='replace'))} байт UTF-8"
        )
        info.append(
            "image_base (hex 0..16): "
            + " ".join(f"{ord(c):04x}" for c in self.image_base[:16])
        )
        info.append(f"image_base (isabs)  : {os.path.isabs(self.image_base)}")
        info.append(
            f"image_base (isdir)  : {os.path.isdir(self.image_base)}"
        )
        try:
            base_entries = os.listdir(self.image_base)
            info.append(
                f"listdir(image_base) : OK, {len(base_entries)} элементов; "
                f"первые: {base_entries[:8]}"
            )
        except OSError as exc:
            info.append(f"listdir(image_base) : ОШИБКА — {exc}")
        info.append("")

        info.append("=== Папки заданий ===")
        for n in current_profile().task_numbers():
            path, entries, error = self._list_task_images(str(n))
            if error:
                info.append(f"  {n:>2}: {path!r} → {error}")
            else:
                images = [f for f in entries if f.lower().endswith(self.IMAGE_EXTENSIONS)]
                info.append(
                    f"  {n:>2}: {path!r} → "
                    f"всего {len(entries)}, картинок {len(images)}; "
                    f"первые: {entries[:3]}"
                )

        info.append("")
        info.append("=== Что искать ===")
        info.append(
            "• image_base должен начинаться с '\\\\\\\\' (UNC) или 'C:\\\\' (диск)."
        )
        info.append(
            "• Если в (hex 0..16) первый символ ufeff — в set.txt лишний BOM,"
            " пересохраните файл как 'UTF-8 без BOM' или 'ANSI'."
        )
        info.append(
            "• Если listdir(image_base) выдал ошибку или 0 элементов, но"
            " отдельные картинки в тестировании при этом открываются — у вашей"
            " учётной записи нет права 'List folder contents' на сетевой шаре."
        )

        text.insert("1.0", "\n".join(info))
        text.config(state="disabled")

        ttk.Button(dlg, text="Закрыть", command=dlg.destroy).pack(pady=8)

    def on_file_selected(self, event=None):
        """Обработка выбора файла задания."""
        if self.unsaved_changes:
            self.save_current(quiet=True)

        filename = self.file_combo.get()
        if not filename:
            return

        self.current_file = filename
        try:
            self.file_index = self.task_files.index(filename)
        except ValueError:
            self.file_index = -1

        self.display_image()
        self.load_task_skills()
        self.update_status()

        if self.auto_copy.get() and self.file_index > 0:
            self.copy_skills_from_previous(quiet=True)

    def _on_image_configure(self, event=None):
        """Перерисовывает изображение после изменения размера области."""
        if getattr(self, "_image_resize_job", None):
            try:
                self.root.after_cancel(self._image_resize_job)
            except Exception:
                pass
        try:
            self._image_resize_job = self.root.after(120, self._render_image)
        except Exception:
            self._render_image()

    def _render_image(self):
        """Вписывает исходное изображение в текущую область предпросмотра."""
        self._image_resize_job = None
        source = getattr(self, "_image_source", None)
        if source is None:
            return
        try:
            width = max(320, self.image_label.winfo_width() - 8)
            height = max(240, self.image_label.winfo_height() - 8)
            source_width, source_height = source.size
            scale = min(width / source_width, height / source_height)
            # Небольшие изображения заданий увеличиваем, чтобы текст был
            # читаемым, но ограничиваем масштаб, чтобы не было «мыла».
            if scale > 1:
                scale = min(scale, 2.5)
            new_size = (
                max(1, int(source_width * scale)),
                max(1, int(source_height * scale)),
            )
            img = source.resize(new_size, Image.Resampling.LANCZOS)
            self.photo = ImageTk.PhotoImage(img)
            self.image_label.config(image=self.photo, text="")
            self.image_label.image = self.photo
        except Exception as exc:
            try:
                self.image_label.config(image="", text=f"Ошибка: {exc}")
            except Exception:
                pass

    def display_image(self):
        """Отображение изображения задания."""
        if not self.current_file:
            return

        task_type = self.current_task_type.get()
        storage = TaskStorage(self.image_base)
        path = storage.resolve_abs(f"{task_type}/{self.current_file}") or os.path.join(
            storage.existing_task_dir(task_type), self.current_file
        )

        try:
            img = Image.open(path)
            img.load()
            self._image_source = img.copy()
            if hasattr(self, "_image_caption"):
                self._image_caption.config(text=self.current_file)
            self._render_image()
        except Exception as e:
            self._image_source = None
            self.image_label.config(image="", text=f"Ошибка: {e}")

    def clear_image(self):
        """Очистка изображения."""
        self._image_source = None
        if hasattr(self, "_image_caption"):
            self._image_caption.config(text="")
        self.image_label.config(image="", text="Нет изображения")

    def load_task_skills(self):
        """Загрузка навыков для текущего задания из БД."""
        for row in self.tree.get_children():
            self.tree.delete(row)

        if not self.current_file or not self.current_task_type.get():
            return

        task_id = f"{self.current_task_type.get()}/{self.current_file}"

        self.c.execute(
            """
			SELECT s.skill_id, s.skill_name, ts.weight
			FROM task_skills ts
			JOIN skills s ON ts.skill_id = s.skill_id
			WHERE ts.task_id = ?
			ORDER BY s.skill_name
		""",
            (task_id,),
        )

        rows = self.c.fetchall()
        for skill_id, skill_name, weight in rows:
            cat = self.weight_to_category(weight)
            self.tree.insert(
                "",
                "end",
                values=(skill_id, skill_name, cat),
                tags=(cat,),
            )

        self.unsaved_changes = False

    def _apply_priority_tags(self):
        """Подсвечивает строки навыков цветом их приоритета."""
        if not hasattr(self, "tree"):
            return
        for child in self.tree.get_children():
            values = self.tree.item(child)["values"]
            if len(values) >= 3:
                self.tree.item(child, tags=(str(values[2]),))

    def weight_to_category(self, weight):
        """Преобразование веса в категорию приоритета."""
        if weight < 0.4:
            return "низкий"
        elif weight < 0.7:
            return "средний"
        else:
            return "высокий"

    def category_to_weight(self, cat):
        """Преобразование категории приоритета в вес."""
        return self.WEIGHT_MAP.get(cat, 0.6)

    def save_current(self, quiet=False):
        """Сохранение навыков для текущего задания."""
        if not self.current_file or not self.current_task_type.get():
            return

        task_id = f"{self.current_task_type.get()}/{self.current_file}"

        self.c.execute("DELETE FROM task_skills WHERE task_id = ?", (task_id,))

        for child in self.tree.get_children():
            values = self.tree.item(child)["values"]
            if len(values) >= 3:
                skill_id, cat = values[0], values[2]
                weight = self.category_to_weight(cat)
                self.c.execute(
                    "INSERT INTO task_skills (task_id, skill_id, weight) VALUES (?, ?, ?)",
                    (task_id, skill_id, weight),
                )

        self.conn.commit()
        # Связи задания переписаны — снимок набора task_skills устарел.
        ref_cache.invalidate(self.db_file)
        self.unsaved_changes = False
        self._apply_priority_tags()

        if not quiet and not self.embedded:
            messagebox.showinfo("Сохранено", "Навыки успешно сохранены")

        self.update_status()

    def add_skill_dialog(self):
        """Диалог добавления навыков к заданию."""
        if not self.current_file:
            messagebox.showwarning("Внимание", "Сначала выберите файл")
            return

        current_type = self.current_task_type.get()
        if not current_type:
            messagebox.showwarning("Внимание", "Сначала выберите номер задания")
            return

        self.c.execute(
            "SELECT skill_id, skill_name, priority FROM skills WHERE task_type = ? ORDER BY skill_name",
            (current_type,),
        )
        all_skills = self.c.fetchall()

        dlg = tk.Toplevel(self.root)
        dlg.title("Добавить навыки")
        dlg.geometry("1000x500")
        dlg.transient(self._dialog_parent())
        Utils.safe_grab_set(dlg)

        header_frame = ttk.Frame(dlg)
        header_frame.pack(fill="x", padx=15, pady=10)
        ttk.Label(
            header_frame, text="Выберите навыки:", font=(Theme.FONT_FAMILY_UI, 11, "bold")
        ).pack(side="left")

        list_frame = ttk.Frame(dlg)
        list_frame.pack(fill="both", expand=True, padx=15, pady=10)

        canvas = tk.Canvas(list_frame, borderwidth=0, highlightthickness=0, height=320)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)

        scrollable_frame.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.skill_vars = {}
        for skill_id, skill_name, default_priority in all_skills:
            frame = ttk.Frame(scrollable_frame)
            frame.pack(fill="x", pady=3)

            var_selected = tk.BooleanVar(value=False)
            ttk.Checkbutton(frame, variable=var_selected).pack(side="left", padx=5)

            lbl = ttk.Label(frame, text=skill_name, cursor="hand2")
            lbl.pack(side="left", padx=5, fill="x", expand=True)
            lbl.bind("<Button-1>", lambda e, var=var_selected: var.set(not var.get()))

            priority_var = tk.StringVar(
                value=default_priority or self.DEFAULT_PRIORITY
            )
            ttk.Combobox(
                frame,
                textvariable=priority_var,
                values=self.PRIORITY_VALUES,
                width=12,
                state="readonly",
            ).pack(side="right", padx=5)

            self.skill_vars[skill_id] = (var_selected, priority_var, skill_name)

        if not all_skills:
            ttk.Label(scrollable_frame, text="Нет навыков. Создайте новый.").pack(
                pady=20
            )

        bottom_frame = ttk.Frame(dlg)
        bottom_frame.pack(fill="x", padx=15, pady=10)

        def set_all(value):
            for var, _, _ in self.skill_vars.values():
                var.set(value)

        ttk.Button(bottom_frame, text="Все", command=lambda: set_all(True)).pack(
            side="left", padx=5
        )
        ttk.Button(bottom_frame, text="Снять все", command=lambda: set_all(False)).pack(
            side="left", padx=5
        )
        ttk.Button(
            bottom_frame,
            text="➕ Новый",
            command=lambda: self.new_skill_dialog(dlg, current_type),
        ).pack(side="left", padx=20)

        def add_selected():
            """Добавляет выбранные навыки в текущее задание."""
            added = 0
            existing = {
                int(self.tree.item(c)["values"][0]) for c in self.tree.get_children()
            }

            for skill_id, (var_sel, prio_var, name) in self.skill_vars.items():
                if var_sel.get() and skill_id not in existing:
                    self.tree.insert("", "end", values=(skill_id, name, prio_var.get()))
                    existing.add(skill_id)
                    added += 1

            if added > 0:
                self.unsaved_changes = True
                self._apply_priority_tags()
                self.update_status()
                messagebox.showinfo("Готово", f"Добавлено: {added}")
                dlg.destroy()

        ttk.Button(bottom_frame, text="Добавить", command=add_selected).pack(
            side="right", padx=5
        )
        ttk.Button(bottom_frame, text="Отмена", command=dlg.destroy).pack(
            side="right", padx=5
        )

    def new_skill_dialog(self, parent, task_type):
        """Диалог создания нового навыка из add_skill_dialog."""

        def submit(name, priority):
            if self._skill_name_taken(name, task_type=task_type):
                messagebox.showerror("Ошибка", "Уже существует", parent=parent)
                return False
            self.c.execute(
                "INSERT INTO skills (task_type, skill_name, priority) VALUES (?, ?, ?)",
                (task_type, name, priority),
            )
            self.conn.commit()
            parent.destroy()
            self.add_skill_dialog()
            return True

        self._skill_form_dialog(
            parent,
            title="Новый навык",
            button_text="Создать",
            on_submit=submit,
        )

    def get_skill_name_by_id(self, skill_id):
        """Получение названия навыка по ID."""
        self.c.execute("SELECT skill_name FROM skills WHERE skill_id = ?", (skill_id,))
        row = self.c.fetchone()
        return row[0] if row else ""

    def get_skill_task_type(self, skill_id):
        """Возвращает task_type для навыка."""
        self.c.execute("SELECT task_type FROM skills WHERE skill_id = ?", (skill_id,))
        row = self.c.fetchone()
        return row[0] if row else 0

    def has_image_association(self, skill_id):
        """Проверка привязки навыка к заданию."""
        task_type = self.get_skill_task_type(skill_id)
        return task_type is not None and task_type != 0

    def edit_weight_dialog(self, event):
        """Диалог изменения приоритета навыка."""
        selected = self.tree.selection()
        if not selected:
            return

        item = selected[0]
        values = self.tree.item(item)["values"]
        if len(values) < 3:
            return

        skill_id, skill_name, current_cat = values

        dlg = tk.Toplevel(self.root)
        dlg.title("Изменить приоритет")
        dlg.geometry("350x180")
        dlg.transient(self._dialog_parent())
        Utils.safe_grab_set(dlg)

        ttk.Label(dlg, text=f"Навык: {skill_name}", font=(Theme.FONT_FAMILY_UI, 10)).pack(pady=10)

        weight_var = tk.StringVar(value=current_cat)
        for cat in self.PRIORITY_VALUES:
            ttk.Radiobutton(
                dlg, text=cat.capitalize(), variable=weight_var, value=cat
            ).pack(anchor="w", padx=40, pady=3)

        def save():
            """Save."""
            self.tree.item(item, values=(skill_id, skill_name, weight_var.get()))
            self.unsaved_changes = True
            self._apply_priority_tags()
            self.update_status()
            dlg.destroy()

        ttk.Button(dlg, text="Сохранить", command=save).pack(pady=15)

    def delete_selected_skill(self):
        """Удаление выбранного навыка."""
        selected = self.tree.selection()
        if not selected:
            return

        if messagebox.askyesno("Подтверждение", "Удалить навык?"):
            self.tree.delete(selected[0])
            self.unsaved_changes = True
            self.update_status()

    def manage_skills_dialog(self):
        """Справочник навыков: переименование, смена приоритета, удаление."""
        current_type = self.current_task_type.get()
        if not current_type:
            messagebox.showwarning("Внимание", "Сначала выберите номер задания")
            return

        dlg = tk.Toplevel(self.root)
        dlg.title(f"Справочник навыков задания № {current_type}")
        dlg.geometry("780x520")
        dlg.transient(self._dialog_parent())
        Utils.safe_grab_set(dlg)

        info = ttk.Label(
            dlg,
            text=(
                "Здесь можно изменить название навыка, его приоритет по умолчанию "
                "или удалить его из справочника. При удалении навыка он также "
                "будет отвязан от всех заданий."
            ),
            wraplength=740,
            justify="left",
        )
        info.pack(fill="x", padx=15, pady=(15, 5))

        tree_frame = ttk.Frame(dlg)
        tree_frame.pack(fill="both", expand=True, padx=15, pady=10)

        columns = ("skill_id", "skill_name", "priority", "usage")
        skills_tree = ttk.Treeview(
            tree_frame, columns=columns, show="headings", height=14
        )
        skills_tree.heading("skill_id", text="ID")
        skills_tree.heading("skill_name", text="Название")
        skills_tree.heading("priority", text="Приоритет")
        skills_tree.heading("usage", text="В заданиях")
        skills_tree.column("skill_id", width=60, anchor=tk.CENTER)
        skills_tree.column("skill_name", width=420)
        skills_tree.column("priority", width=110, anchor=tk.CENTER)
        skills_tree.column("usage", width=100, anchor=tk.CENTER)
        skills_tree.pack(side="left", fill="both", expand=True)

        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=skills_tree.yview)
        sb.pack(side="right", fill="y")
        skills_tree.configure(yscrollcommand=sb.set)

        def refresh_skills():
            for row in skills_tree.get_children():
                skills_tree.delete(row)
            self.c.execute(
                """
                SELECT s.skill_id, s.skill_name, s.priority,
                    (SELECT COUNT(*) FROM task_skills ts WHERE ts.skill_id = s.skill_id)
                FROM skills s
                WHERE s.task_type = ?
                ORDER BY s.skill_name
                """,
                (current_type,),
            )
            for skill_id, skill_name, priority, usage in self.c.fetchall():
                skills_tree.insert(
                    "",
                    "end",
                    values=(skill_id, skill_name, priority or "средний", usage),
                )

        refresh_skills()

        def edit_selected():
            sel = skills_tree.selection()
            if not sel:
                messagebox.showwarning("Внимание", "Выберите навык", parent=dlg)
                return
            values = skills_tree.item(sel[0])["values"]
            skill_id, skill_name, priority = values[0], values[1], values[2]
            self._edit_skill_dialog(dlg, skill_id, skill_name, priority, refresh_skills)

        def delete_selected():
            sel = skills_tree.selection()
            if not sel:
                messagebox.showwarning("Внимание", "Выберите навык", parent=dlg)
                return
            values = skills_tree.item(sel[0])["values"]
            skill_id, skill_name, _, usage = values
            msg = f"Удалить навык «{skill_name}» из справочника?"
            if usage:
                msg += (
                    f"\n\nОн привязан к {usage} заданиям — связи также будут удалены."
                )
            if not messagebox.askyesno("Подтверждение", msg, parent=dlg):
                return
            self.c.execute(
                "DELETE FROM task_skills WHERE skill_id = ?", (skill_id,)
            )
            self.c.execute(
                "DELETE FROM skills WHERE skill_id = ?", (skill_id,)
            )
            self.conn.commit()
            refresh_skills()
            self.load_task_skills()

        def create_new():
            self._new_skill_in_manager(dlg, current_type, refresh_skills)

        skills_tree.bind("<Double-1>", lambda e: edit_selected())

        btn_frame = ttk.Frame(dlg)
        btn_frame.pack(fill="x", padx=15, pady=10)

        ttk.Button(btn_frame, text="➕ Создать", command=create_new).pack(
            side="left", padx=5
        )
        ttk.Button(btn_frame, text="✏ Изменить", command=edit_selected).pack(
            side="left", padx=5
        )
        ttk.Button(btn_frame, text="🗑 Удалить", command=delete_selected).pack(
            side="left", padx=5
        )
        ttk.Button(btn_frame, text="Закрыть", command=dlg.destroy).pack(
            side="right", padx=5
        )

    def _skill_form_dialog(
        self,
        parent,
        title,
        button_text,
        initial_name="",
        initial_priority=None,
        on_submit=None,
    ):
        """Универсальная форма для создания/редактирования навыка.

        ``on_submit(name, priority)`` должен вернуть ``True``, если запись
        прошла успешно (тогда диалог закрывается); ``False`` — оставить открытым.
        """
        dlg = tk.Toplevel(parent)
        dlg.title(title)
        dlg.geometry("480x230")
        dlg.transient(parent)
        Utils.safe_grab_set(dlg)

        ttk.Label(dlg, text="Название:").pack(anchor="w", padx=20, pady=(15, 0))
        name_var = tk.StringVar(value=initial_name)
        name_entry = ttk.Entry(dlg, textvariable=name_var, width=55)
        name_entry.pack(padx=20, pady=5)
        name_entry.focus_set()

        ttk.Label(dlg, text="Приоритет по умолчанию:").pack(
            anchor="w", padx=20, pady=(10, 0)
        )
        priority_var = tk.StringVar(value=initial_priority or self.DEFAULT_PRIORITY)
        ttk.Combobox(
            dlg,
            textvariable=priority_var,
            values=self.PRIORITY_VALUES,
            width=20,
            state="readonly",
        ).pack(padx=20, pady=5, anchor="w")

        def submit():
            name = name_var.get().strip()
            if not name:
                messagebox.showwarning("Внимание", "Введите название", parent=dlg)
                return
            if on_submit and on_submit(name, priority_var.get()):
                dlg.destroy()

        btns = ttk.Frame(dlg)
        btns.pack(fill="x", pady=15)
        ttk.Button(btns, text=button_text, command=submit).pack(
            side="right", padx=15
        )
        ttk.Button(btns, text="Отмена", command=dlg.destroy).pack(
            side="right", padx=5
        )
        dlg.bind("<Return>", lambda _e: submit())

    def _skill_name_taken(self, name, *, task_type=None, exclude_skill_id=None):
        """Проверка уникальности названия навыка."""
        if task_type is not None:
            query = "SELECT skill_id FROM skills WHERE task_type = ? AND skill_name = ?"
            params = (task_type, name)
        else:
            query = "SELECT skill_id FROM skills WHERE skill_name = ?"
            params = (name,)
        if exclude_skill_id is not None:
            query += " AND skill_id != ?"
            params = params + (exclude_skill_id,)
        self.c.execute(query, params)
        return self.c.fetchone() is not None

    def _edit_skill_dialog(self, parent, skill_id, skill_name, priority, on_saved):
        """Диалог редактирования одного навыка из справочника."""

        def submit(new_name, new_priority):
            if self._skill_name_taken(new_name, exclude_skill_id=skill_id):
                messagebox.showerror(
                    "Ошибка",
                    "Навык с таким названием уже существует",
                    parent=parent,
                )
                return False
            self.c.execute(
                "UPDATE skills SET skill_name = ?, priority = ? WHERE skill_id = ?",
                (new_name, new_priority, skill_id),
            )
            self.conn.commit()
            on_saved()
            self.load_task_skills()
            return True

        self._skill_form_dialog(
            parent,
            title="Изменить навык",
            button_text="Сохранить",
            initial_name=skill_name,
            initial_priority=priority,
            on_submit=submit,
        )

    def _new_skill_in_manager(self, parent, task_type, on_saved):
        """Создание нового навыка из справочника."""

        def submit(name, priority):
            if self._skill_name_taken(name, task_type=task_type):
                messagebox.showerror("Ошибка", "Уже существует", parent=parent)
                return False
            self.c.execute(
                "INSERT INTO skills (task_type, skill_name, priority, reference_priority) VALUES (?, ?, ?, ?)",
                (task_type, name, priority, priority),
            )
            self.conn.commit()
            on_saved()
            return True

        self._skill_form_dialog(
            parent,
            title="Новый навык",
            button_text="Создать",
            on_submit=submit,
        )


    def copy_skills_from_previous(self, quiet=False):
        """Копирование навыков из предыдущего файла."""
        if not self.current_file:
            if not quiet:
                messagebox.showwarning("Внимание", "Выберите файл")
            return

        if self.file_index <= 0:
            if not quiet:
                messagebox.showinfo("Информация", "Это первый файл")
            return

        if self.unsaved_changes:
            self.save_current(quiet=quiet)

        prev_file = self.task_files[self.file_index - 1]
        prev_task_id = f"{self.current_task_type.get()}/{prev_file}"

        self.c.execute(
            """
			SELECT s.skill_id, s.skill_name, ts.weight
			FROM task_skills ts
			JOIN skills s ON ts.skill_id = s.skill_id
			WHERE ts.task_id = ?
			ORDER BY s.skill_name
		""",
            (prev_task_id,),
        )

        rows = self.c.fetchall()
        if not rows:
            if not quiet:
                messagebox.showinfo("Информация", "У предыдущего нет навыков")
            return

        for item in self.tree.get_children():
            self.tree.delete(item)

        for skill_id, skill_name, weight in rows:
            cat = self.weight_to_category(weight)
            self.tree.insert(
                "",
                "end",
                values=(skill_id, skill_name, cat),
                tags=(cat,),
            )

        self.unsaved_changes = True

        if not quiet:
            messagebox.showinfo("Готово", f"Скопировано из {prev_file}")

        self.update_status()

    def copy_skills_from_any(self):
        """Копирование навыков из любого файла задания."""
        if not self.current_file:
            messagebox.showwarning("Внимание", "Выберите файл")
            return

        current_type = self.current_task_type.get()
        if not current_type:
            return

        storage = TaskStorage(self.image_base)
        entries = storage.task_files(current_type)
        # Копировать навыки можно только с активного задания: выключенные
        # строки остались после импорта и в работе не участвуют.
        active_names = active_task_filenames(self.image_base)
        if active_names is not None:
            entries = [
                (name, full) for name, full in entries if name in active_names
            ]
        files_by_name = {name: full for name, full in entries}
        all_files = [
            name
            for name in files_by_name
            if name.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".bmp"))
        ]
        all_files.sort(
            key=lambda f: os.path.getmtime(files_by_name[f]), reverse=True
        )

        dlg = tk.Toplevel(self.root)
        dlg.title("Выберите файл")
        dlg.geometry("1000x650")
        dlg.transient(self._dialog_parent())
        Utils.safe_grab_set(dlg)

        main_frame = ttk.Frame(dlg)
        main_frame.pack(fill="both", expand=True, padx=15, pady=15)

        left_frame = ttk.Frame(main_frame)
        left_frame.pack(side="left", fill="y", padx=(0, 15))

        ttk.Label(
            left_frame, text="Файлы (новые сверху):", font=(Theme.FONT_FAMILY_UI, 10, "bold")
        ).pack(anchor="w")

        listbox = tk.Listbox(left_frame, width=45, height=30)
        listbox.pack(side="left", fill="both", expand=True)

        scrollbar = ttk.Scrollbar(left_frame, orient="vertical", command=listbox.yview)
        scrollbar.pack(side="right", fill="y")
        listbox.config(yscrollcommand=scrollbar.set)

        for idx, fname in enumerate(all_files):
            listbox.insert(tk.END, f"{idx + 1}. {fname}")

        right_frame = ttk.Frame(main_frame)
        right_frame.pack(side="right", fill="both", expand=True)

        preview_label = tk.Label(right_frame, bg=Theme.BG_BASE, relief=tk.FLAT, bd=1)
        preview_label.pack(fill="both", expand=True)

        def on_select(event):
            """Обрабатывает the select event."""
            sel = listbox.curselection()
            if not sel:
                return

            fname = (
                listbox.get(sel[0]).split(". ", 1)[1]
                if ". " in listbox.get(sel[0])
                else listbox.get(sel[0])
            )
            path_file = files_by_name.get(fname, "")

            if os.path.exists(path_file):
                try:
                    img = Image.open(path_file)
                    img.thumbnail((550, 450), Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(img)
                    preview_label.config(image=photo, text="")
                    preview_label.image = photo
                except Exception as e:
                    preview_label.config(image="", text=f"Ошибка: {e}")

        listbox.bind("<<ListboxSelect>>", on_select)

        def do_copy():
            """Do copy."""
            sel = listbox.curselection()
            if not sel:
                messagebox.showwarning("Внимание", "Выберите файл")
                return

            line = listbox.get(sel[0])
            source = line.split(". ", 1)[1] if ". " in line else line

            if source == self.current_file:
                messagebox.showinfo("Информация", "Это текущий файл")
                return

            source_id = f"{current_type}/{source}"

            self.c.execute(
                """
				SELECT s.skill_id, s.skill_name, ts.weight
				FROM task_skills ts JOIN skills s ON ts.skill_id = s.skill_id
				WHERE ts.task_id = ?
			""",
                (source_id,),
            )

            rows = self.c.fetchall()
            if not rows:
                messagebox.showinfo("Информация", "Нет навыков")
                return

            if self.tree.get_children() and not messagebox.askyesno(
                "Подтверждение", "Заменить текущие?"
            ):
                return

            for item in self.tree.get_children():
                self.tree.delete(item)

            for skill_id, skill_name, weight in rows:
                cat = self.weight_to_category(weight)
                self.tree.insert(
                    "",
                    "end",
                    values=(skill_id, skill_name, cat),
                    tags=(cat,),
                )

            self.unsaved_changes = True
            messagebox.showinfo("Готово", f"Скопировано из {source}")
            dlg.destroy()
            self.update_status()

        btn_frame = ttk.Frame(dlg)
        btn_frame.pack(fill="x", pady=10)

        ttk.Button(btn_frame, text="Копировать", command=do_copy).pack(
            side="left", padx=5
        )
        ttk.Button(btn_frame, text="Отмена", command=dlg.destroy).pack(
            side="left", padx=5
        )

        if all_files:
            listbox.selection_set(0)
            on_select(None)

    def prev_file(self):
        """Переход к предыдущему файлу."""
        if self.file_index > 0:
            self.file_combo.current(self.file_index - 1)
            self.on_file_selected()

    def next_file(self):
        """Переход к следующему файлу."""
        if self.file_index < len(self.task_files) - 1:
            self.file_combo.current(self.file_index + 1)
            self.on_file_selected()

    def on_closing(self):
        """Обработка закрытия окна."""
        if self.unsaved_changes:
            if messagebox.askyesno(
                "Несохранённые изменения",
                "Сохранить?",
                parent=self._dialog_parent(),
            ):
                self.save_current(quiet=True)
        self.close()

    def run(self):
        """Запуск главного цикла приложения."""
        if self.is_standalone:
            self.root.mainloop()

