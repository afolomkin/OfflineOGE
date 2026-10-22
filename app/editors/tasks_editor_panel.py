"""Встроенная панель «Задания для тестов» для админ-панели.

Панель повторяет основные сценарии редактора заданий, но живёт внутри
администраторского окна: список заданий слева, изображение и карточка
задания справа, отдельная вкладка с текстовым представлением таблицы
``tasks``. Все изменения пишутся в ту же ``database.db``, что и остальные
разделы (путь берётся из ``_state.filepath``).
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime as _datetime

from app._deps import *  # noqa: F401,F403
from app import _state
from app.ui.theme import Theme
from app.core.tasks_repository import (
    delete_tasks_without_files,
    format_tasks_text,
    get_task_file_mtime,
    list_tasks,
    replace_tasks_from_text,
    resolve_existing_task_path,
    scan_task_files,
    upsert_task,
)
from app.editors.old_tk_dialogs import (
    show_add_task_dialog,
    show_error_management_dialog,
)


class TasksEditorPanel:
    """Встраиваемый редактор банка заданий."""

    BG = "#EEF2FF"
    SURFACE = "#FFFFFF"
    BORDER = "#E2E8F0"
    TEXT = "#0F172A"
    MUTED = "#64748B"
    MUTED_LIGHT = "#94A3B8"
    PRIMARY = "#2563EB"
    PRIMARY_HOVER = "#1D4ED8"
    SOFT = "#DBEAFE"
    PALE = "#EFF6FF"
    BLUE_BORDER = "#BFDBFE"
    SUCCESS = "#16A34A"
    SUCCESS_HOVER = "#15803D"
    WARNING = "#D97706"
    DANGER = "#DC2626"
    DANGER_HOVER = "#B91C1C"

    def __init__(self, parent):
        """Создаёт панель внутри ``parent``."""
        self.parent = parent
        self.filepath = _state.filepath
        self.db_path = (
            os.path.join(self.filepath, "database.db") if self.filepath else ""
        )

        self.all_tasks = []
        self.tasks = []
        self._task_by_iid = {}
        self._current_task = None
        self._current_path = ""
        self._image_source = None
        self._image_resize_job = None
        self._photo = None
        self._last_image_size = None
        self._text_dirty = False
        self._toast_job = None
        self._shortcut_target = None
        self._shortcut_bindings = []
        self.task_filter = None
        self.sort_mode = "date_desc"

        try:
            self.parent.configure(bg=self.BG)
        except Exception:
            pass

        self._setup_styles()
        self._build_ui()

        # Ctrl+S сохраняет текущую карточку или текст, не проваливаясь
        # в глобальный обработчик «Записей».
        try:
            self._shortcut_target = self.parent.winfo_toplevel()
            for sequence in ("<Control-s>", "<Control-S>"):
                funcid = self._shortcut_target.bind(
                    sequence, self._on_ctrl_s, add="+"
                )
                self._shortcut_bindings.append((sequence, funcid))
        except Exception:
            self._shortcut_target = None

        self.parent.after(60, self._load_tasks)

    # ------------------------------------------------------------------
    # Стили и небольшие фабрики
    # ------------------------------------------------------------------
    def _setup_styles(self):
        """Настраивает таблицы и вкладки в палитре админ-панели."""
        style = ttk.Style(self.parent)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure(
            "TasksEditor.Treeview",
            rowheight=34,
            font=(Theme.FONT_FAMILY_UI, 11),
            background=self.SURFACE,
            fieldbackground=self.SURFACE,
            foreground=self.TEXT,
            borderwidth=0,
        )
        style.map(
            "TasksEditor.Treeview",
            background=[("selected", self.SOFT)],
            foreground=[("selected", self.PRIMARY_HOVER)],
        )
        style.configure(
            "TasksEditor.Treeview.Heading",
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            background=self.PALE,
            foreground=self.PRIMARY,
            relief="flat",
            borderwidth=0,
            padding=(6, 8),
        )
        style.map(
            "TasksEditor.Treeview.Heading",
            background=[("active", self.SOFT)],
            foreground=[("active", self.PRIMARY_HOVER)],
        )

        style.configure(
            "TasksEditor.TNotebook",
            background=self.SURFACE,
            borderwidth=0,
            tabmargins=(0, 4, 0, 0),
        )
        style.configure(
            "TasksEditor.TNotebook.Tab",
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            padding=(16, 7),
            background="#F1F5F9",
            foreground=self.MUTED,
        )
        style.map(
            "TasksEditor.TNotebook.Tab",
            background=[("selected", self.SURFACE)],
            foreground=[("selected", self.PRIMARY)],
        )

        style.configure(
            "TasksEditor.Vertical.TScrollbar",
            background="#CBD5E1",
            troughcolor="#F1F5F9",
            bordercolor="#F1F5F9",
            arrowcolor=self.MUTED,
        )
        style.configure(
            "TasksEditor.Horizontal.TScrollbar",
            background="#CBD5E1",
            troughcolor="#F1F5F9",
            bordercolor="#F1F5F9",
            arrowcolor=self.MUTED,
        )

    def _button(
        self,
        parent,
        text,
        command,
        *,
        primary=False,
        danger=False,
        compact=False,
    ):
        """Создаёт плоскую кнопку в стиле остальных разделов."""
        bg = self.PRIMARY if primary else self.SURFACE
        fg = "white" if primary else (self.DANGER if danger else self.TEXT)
        active_bg = (
            self.PRIMARY_HOVER if primary else ("#FEF2F2" if danger else self.PALE)
        )
        active_fg = "white" if primary else (self.DANGER_HOVER if danger else self.PRIMARY)
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=active_bg,
            activeforeground=active_fg,
            disabledforeground=self.MUTED_LIGHT,
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=10 if compact else 14,
            pady=5 if compact else 7,
            font=(
                Theme.FONT_FAMILY_UI,
                10 if compact else 11,
                "bold" if primary else "normal",
            ),
        )

    def _summary_chip(self, parent, title):
        """Создаёт компактный счётчик в шапке."""
        chip = tk.Frame(
            parent,
            bg=self.PALE,
            highlightbackground=self.SOFT,
            highlightthickness=1,
        )
        chip.pack(side=tk.LEFT, padx=(0, 6))
        value = tk.Label(
            chip,
            text="0",
            bg=self.PALE,
            fg=self.PRIMARY,
            font=(Theme.FONT_FAMILY_UI, 14, "bold"),
        )
        value.pack(anchor="w", padx=10, pady=(5, 0))
        tk.Label(
            chip,
            text=title,
            bg=self.PALE,
            fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 9),
        ).pack(anchor="w", padx=10, pady=(0, 5))
        return value

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self):
        """Создаёт шапку, фильтры, список, карточку и текстовую вкладку."""
        # ---- Шапка ----
        header_card = tk.Frame(
            self.parent,
            bg=self.SURFACE,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        header_card.pack(fill=tk.X, padx=16, pady=(14, 10))

        header_inner = tk.Frame(header_card, bg=self.SURFACE)
        header_inner.pack(fill=tk.X, padx=18, pady=12)

        icon_box = tk.Frame(header_inner, bg=self.SOFT, width=46, height=46)
        icon_box.pack(side=tk.LEFT, padx=(0, 12))
        icon_box.pack_propagate(False)
        tk.Label(
            icon_box,
            text="📚",
            font=("Segoe UI Emoji", 22),
            bg=self.SOFT,
            fg=self.PRIMARY,
        ).pack(expand=True)

        title_col = tk.Frame(header_inner, bg=self.SURFACE)
        title_col.pack(side=tk.LEFT, fill=tk.Y)

        title_row = tk.Frame(title_col, bg=self.SURFACE)
        title_row.pack(anchor="w")
        tk.Label(
            title_row,
            text="Задания для тестов",
            font=(Theme.FONT_FAMILY_UI, 18, "bold"),
            bg=self.SURFACE,
            fg=self.TEXT,
        ).pack(side=tk.LEFT)
        tk.Label(
            title_row,
            text="Банк заданий",
            font=(Theme.FONT_FAMILY_UI, 9, "bold"),
            bg=self.SOFT,
            fg=self.PRIMARY,
            padx=8,
            pady=2,
        ).pack(side=tk.LEFT, padx=(8, 0))

        tk.Label(
            title_col,
            text="Изображения, ответы, уровни и перемещение между номерами",
            font=(Theme.FONT_FAMILY_UI, 11),
            bg=self.SURFACE,
            fg=self.MUTED,
        ).pack(anchor="w", pady=(3, 0))

        header_summary = tk.Frame(header_inner, bg=self.SURFACE)
        header_summary.pack(side=tk.RIGHT, fill=tk.Y)
        self.total_chip = self._summary_chip(header_summary, "Всего")
        self.visible_chip = self._summary_chip(header_summary, "Показано")
        self.missing_chip = self._summary_chip(header_summary, "Без файлов")

        # ---- Фильтры ----
        toolbar_card = tk.Frame(
            self.parent,
            bg=self.SURFACE,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        toolbar_card.pack(fill=tk.X, padx=16, pady=(0, 10))

        filters = tk.Frame(toolbar_card, bg=self.SURFACE)
        filters.pack(fill=tk.X, padx=12, pady=9)

        tk.Label(
            filters,
            text="Номер:",
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.filter_buttons = {}
        filter_row = tk.Frame(filters, bg=self.SURFACE)
        filter_row.pack(side=tk.LEFT, padx=(0, 14))
        for value in ["Все"] + [str(i) for i in range(1, 11)]:
            btn = tk.Button(
                filter_row,
                text=value,
                command=lambda v=value: self._set_task_filter(v),
                bg=self.PRIMARY if value == "Все" else self.SURFACE,
                fg="white" if value == "Все" else self.TEXT,
                activebackground=self.PRIMARY_HOVER,
                activeforeground="white",
                relief="flat",
                bd=0,
                cursor="hand2",
                padx=7,
                pady=3,
                font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            )
            btn.pack(side=tk.LEFT, padx=(0, 2))
            self.filter_buttons[value] = btn

        tk.Label(
            filters,
            text="Поиск:",
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 5))

        self.search_var = tk.StringVar()
        search_entry = ttk.Entry(
            filters,
            textvariable=self.search_var,
            width=24,
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        search_entry.pack(side=tk.LEFT, padx=(0, 14))
        Theme.fix_cyrillic_input(search_entry)
        self.search_var.trace_add("write", lambda *_: self._populate_tree(self._current_path))

        tk.Label(
            filters,
            text="Сортировка:",
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 5))

        self.sort_combo = ttk.Combobox(
            filters,
            state="readonly",
            width=23,
            values=[
                "Сначала новые",
                "Сначала старые",
                "По номеру задания",
                "По имени файла",
            ],
            font=(Theme.FONT_FAMILY_UI, 10),
        )
        self.sort_combo.set("Сначала новые")
        self.sort_combo.pack(side=tk.LEFT, padx=(0, 12))
        self.sort_combo.bind("<<ComboboxSelected>>", self._on_sort_changed)

        self.cleanup_btn = self._button(
            filters,
            "🧹 Удалить без файлов",
            self._delete_missing,
            danger=True,
            compact=True,
        )
        self.cleanup_btn.pack(side=tk.RIGHT)

        refresh_btn = self._button(
            filters,
            "↻ Обновить",
            self._reload_all,
            compact=True,
        )
        refresh_btn.pack(side=tk.RIGHT, padx=(0, 6))

        # ---- Основная область ----
        content = tk.Frame(self.parent, bg=self.BG)
        content.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 8))
        content.grid_rowconfigure(0, weight=1)
        content.grid_columnconfigure(0, weight=5, uniform="tasks")
        content.grid_columnconfigure(1, weight=7, uniform="tasks")

        # Левая карточка со списком
        left_card = tk.Frame(
            content,
            bg=self.SURFACE,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        left_inner = tk.Frame(left_card, bg=self.SURFACE)
        left_inner.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        list_header = tk.Frame(left_inner, bg=self.SURFACE)
        list_header.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            list_header,
            text="Список заданий",
            bg=self.SURFACE,
            fg=self.TEXT,
            font=(Theme.FONT_FAMILY_UI, 13, "bold"),
        ).pack(side=tk.LEFT)
        self.list_count_label = tk.Label(
            list_header,
            text="0",
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10),
        )
        self.list_count_label.pack(side=tk.RIGHT)

        tree_frame = tk.Frame(left_inner, bg=self.SURFACE)
        tree_frame.pack(fill=tk.BOTH, expand=True)

        columns = ("num", "file", "answer", "level", "date")
        self.tree = ttk.Treeview(
            tree_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
            style="TasksEditor.Treeview",
        )
        headings = {
            "num": "№",
            "file": "Файл",
            "answer": "Ответ",
            "level": "Ур.",
            "date": "Дата файла",
        }
        for column, text in headings.items():
            self.tree.heading(column, text=text)
        self.tree.column("num", width=45, minwidth=40, anchor="center", stretch=False)
        self.tree.column("file", width=250, minwidth=150, anchor="w", stretch=True)
        self.tree.column("answer", width=105, minwidth=80, anchor="w", stretch=False)
        self.tree.column("level", width=55, minwidth=45, anchor="center", stretch=False)
        self.tree.column("date", width=125, minwidth=105, anchor="center", stretch=False)

        self.tree.tag_configure("missing", foreground=self.DANGER)
        self.tree.tag_configure("odd", background="#F8FAFC")

        vsb = ttk.Scrollbar(
            tree_frame,
            orient=tk.VERTICAL,
            command=self.tree.yview,
            style="TasksEditor.Vertical.TScrollbar",
        )
        hsb = ttk.Scrollbar(
            tree_frame,
            orient=tk.HORIZONTAL,
            command=self.tree.xview,
            style="TasksEditor.Horizontal.TScrollbar",
        )
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        hsb.pack(side=tk.BOTTOM, fill=tk.X)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)

        # Правая карточка с вкладками
        right_card = tk.Frame(
            content,
            bg=self.SURFACE,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        right_card.grid(row=0, column=1, sticky="nsew")

        right_inner = tk.Frame(right_card, bg=self.SURFACE)
        right_inner.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        self.notebook = ttk.Notebook(
            right_inner, style="TasksEditor.TNotebook"
        )
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self.view_tab = tk.Frame(self.notebook, bg=self.SURFACE)
        self.text_tab = tk.Frame(self.notebook, bg=self.SURFACE)
        self.notebook.add(self.view_tab, text="🖼 Просмотр")
        self.notebook.add(self.text_tab, text="📄 Текст")
        self.notebook.select(self.view_tab)

        self._build_view_tab()
        self._build_text_tab()

        # ---- Статусная строка ----
        status_card = tk.Frame(
            self.parent,
            bg=self.SURFACE,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        status_card.pack(fill=tk.X, padx=16, pady=(0, 14))

        status_inner = tk.Frame(status_card, bg=self.SURFACE)
        status_inner.pack(fill=tk.X, padx=12, pady=6)

        self.status_label = tk.Label(
            status_inner,
            text="Загрузка заданий…",
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10),
            anchor="w",
        )
        self.status_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.toast_label = tk.Label(
            status_inner,
            text="",
            bg=self.SUCCESS,
            fg="white",
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            padx=10,
            pady=3,
        )

    def _build_view_tab(self):
        """Создаёт вкладку просмотра изображения и параметров задания."""
        self.view_tab.grid_rowconfigure(0, weight=1)
        self.view_tab.grid_columnconfigure(0, weight=1)

        image_card = tk.Frame(
            self.view_tab,
            bg="#F8FAFC",
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        image_card.grid(row=0, column=0, sticky="nsew", pady=(8, 8))

        image_header = tk.Frame(image_card, bg="#F8FAFC")
        image_header.pack(fill=tk.X, padx=12, pady=(8, 4))
        tk.Label(
            image_header,
            text="Изображение задания",
            bg="#F8FAFC",
            fg=self.TEXT,
            font=(Theme.FONT_FAMILY_UI, 11, "bold"),
        ).pack(side=tk.LEFT)
        self.image_meta_label = tk.Label(
            image_header,
            text="—",
            bg="#F8FAFC",
            fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 9),
        )
        self.image_meta_label.pack(side=tk.RIGHT)

        self.image_label = tk.Label(
            image_card,
            text="Выберите задание в списке",
            bg="#F8FAFC",
            fg=self.MUTED_LIGHT,
            font=(Theme.FONT_FAMILY_UI, 12),
            justify="center",
        )
        self.image_label.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))
        self.image_label.bind("<Configure>", self._schedule_image_resize)

        info_card = tk.Frame(
            self.view_tab,
            bg=self.SURFACE,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        info_card.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        info = tk.Frame(info_card, bg=self.SURFACE)
        info.pack(fill=tk.X, padx=14, pady=10)
        info.grid_columnconfigure(1, weight=1)

        def field_label(row, text):
            tk.Label(
                info,
                text=text,
                bg=self.SURFACE,
                fg=self.MUTED,
                font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                anchor="w",
            ).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=3)

        field_label(0, "Путь:")
        self.path_var = tk.StringVar(value="—")
        tk.Label(
            info,
            textvariable=self.path_var,
            bg=self.SURFACE,
            fg=self.TEXT,
            font=(Theme.FONT_FAMILY_UI, 10),
            anchor="w",
            justify="left",
            wraplength=540,
        ).grid(row=0, column=1, sticky="ew", pady=3)

        field_label(1, "Дата файла:")
        self.date_var = tk.StringVar(value="—")
        tk.Label(
            info,
            textvariable=self.date_var,
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10),
            anchor="w",
        ).grid(row=1, column=1, sticky="w", pady=3)

        field_label(2, "Ответ:")
        self.answer_var = tk.StringVar()
        self.answer_entry = ttk.Entry(
            info,
            textvariable=self.answer_var,
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        self.answer_entry.grid(row=2, column=1, sticky="ew", pady=3)
        Theme.fix_cyrillic_input(self.answer_entry)

        levels_row = tk.Frame(info, bg=self.SURFACE)
        levels_row.grid(row=3, column=1, sticky="w", pady=3)

        tk.Label(
            levels_row,
            text="Уровень:",
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 5))
        self.level_var = tk.StringVar(value="0")
        self.level_combo = ttk.Combobox(
            levels_row,
            textvariable=self.level_var,
            values=["0", "1", "2"],
            state="readonly",
            width=4,
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        self.level_combo.pack(side=tk.LEFT, padx=(0, 18))

        tk.Label(
            levels_row,
            text="Эталон:",
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 5))
        self.ref_var = tk.StringVar(value="0")
        self.ref_combo = ttk.Combobox(
            levels_row,
            textvariable=self.ref_var,
            values=["0", "1", "2"],
            state="readonly",
            width=4,
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        self.ref_combo.pack(side=tk.LEFT)

        field_label(4, "Переместить:")
        move_row = tk.Frame(info, bg=self.SURFACE)
        move_row.grid(row=4, column=1, sticky="w", pady=3)

        self.move_var = tk.StringVar(value="1")
        self.move_combo = ttk.Combobox(
            move_row,
            textvariable=self.move_var,
            values=[str(i) for i in range(1, 11)],
            state="readonly",
            width=5,
            font=(Theme.FONT_FAMILY_UI, 11),
        )
        self.move_combo.pack(side=tk.LEFT, padx=(0, 8))
        self.move_btn = self._button(
            move_row,
            "Переместить",
            self._move_task,
            compact=True,
        )
        self.move_btn.pack(side=tk.LEFT)

        actions = tk.Frame(info, bg=self.SURFACE)
        actions.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        self.save_btn = self._button(
            actions,
            "💾 Сохранить изменения",
            self._save_task,
            primary=True,
        )
        self.save_btn.pack(side=tk.LEFT)

        self.save_status_label = tk.Label(
            actions,
            text="",
            bg=self.SURFACE,
            fg=self.SUCCESS,
            font=(Theme.FONT_FAMILY_UI, 10),
        )
        self.save_status_label.pack(side=tk.LEFT, padx=(10, 0))

        errors_btn = self._button(
            actions,
            "⚠ Ошибки",
            self._open_error_manager,
            compact=True,
        )
        errors_btn.pack(side=tk.RIGHT)
        add_btn = self._button(
            actions,
            "➕ Добавить",
            self._add_task,
            compact=True,
        )
        add_btn.pack(side=tk.RIGHT, padx=(0, 6))

        self._set_task_controls(False)

    def _build_text_tab(self):
        """Создаёт вкладку текстового представления таблицы tasks."""
        self.text_tab.grid_columnconfigure(0, weight=1)
        self.text_tab.grid_rowconfigure(1, weight=1)

        tk.Label(
            self.text_tab,
            text=(
                "Формат строки: путь_к_файлу ответ уровень эталонный_уровень. "
                "Строки без существующего файла при сохранении пропускаются."
            ),
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10),
            anchor="w",
            justify="left",
            wraplength=800,
        ).grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 6))

        self.text_edit = scrolledtext.ScrolledText(
            self.text_tab,
            font=(Theme.FONT_FAMILY_MONO, 12),
            wrap="word",
            undo=True,
            bg="#FFFFFF",
            fg=self.TEXT,
            insertbackground=self.TEXT,
            relief="flat",
            bd=0,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        self.text_edit.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 8))
        self.text_edit.bind("<<Modified>>", self._on_text_modified)
        self.text_edit.bind("<Control-s>", self._on_text_ctrl_s)
        self.text_edit.bind("<Control-S>", self._on_text_ctrl_s)

        actions = tk.Frame(self.text_tab, bg=self.SURFACE)
        actions.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 10))

        self.save_text_btn = self._button(
            actions,
            "💾 Сохранить текст",
            self._save_text_changes,
            primary=True,
        )
        self.save_text_btn.pack(side=tk.LEFT)

        refresh_btn = self._button(
            actions,
            "↻ Обновить",
            self._refresh_text,
            compact=True,
        )
        refresh_btn.pack(side=tk.LEFT, padx=(6, 0))

        add_btn = self._button(
            actions,
            "➕ Добавить задание",
            self._add_task,
            compact=True,
        )
        add_btn.pack(side=tk.LEFT, padx=(6, 0))

        errors_btn = self._button(
            actions,
            "⚠ Ошибки",
            self._open_error_manager,
            compact=True,
        )
        errors_btn.pack(side=tk.LEFT, padx=(6, 0))

        self.text_status_label = tk.Label(
            actions,
            text="",
            bg=self.SURFACE,
            fg=self.MUTED,
            font=(Theme.FONT_FAMILY_UI, 10),
        )
        self.text_status_label.pack(side=tk.LEFT, padx=(12, 0))

    # ------------------------------------------------------------------
    # Загрузка и фильтрация
    # ------------------------------------------------------------------
    def _reload_all(self):
        """Перечитывает задания и текстовое представление."""
        self._load_tasks(selected_path=self._current_path)
        self._show_toast("Список обновлён")

    def _load_tasks(self, selected_path=None):
        """Загружает задания и данные файлов, затем заполняет список."""
        try:
            all_tasks = list_tasks(self.filepath)
            task_files = scan_task_files(self.filepath)
        except Exception as exc:
            self.status_label.config(
                text=f"Не удалось загрузить задания: {exc}", fg=self.DANGER
            )
            return

        for task in all_tasks:
            path = task.get("image_path", "")
            file_mtime = get_task_file_mtime(task_files, path)
            task["mtime"] = file_mtime if file_mtime is not None else 0.0
            task["file_exists"] = file_mtime is not None
            task["date_str"] = (
                _datetime.fromtimestamp(task["mtime"]).strftime(
                    "%d.%m.%Y %H:%M"
                )
                if task["mtime"] > 0
                else "—"
            )
            num_part = path.split("/")[0] if "/" in path else ""
            task["task_num"] = num_part if num_part.isdigit() else "?"
            task["task_num_int"] = int(num_part) if num_part.isdigit() else 999
            task["filename"] = os.path.basename(path) if path else ""

        self.all_tasks = all_tasks
        self._update_cleanup_button()
        self._populate_tree(selected_path)
        self._refresh_text()

    def _apply_filter_sort(self):
        """Возвращает отфильтрованный и отсортированный список."""
        tasks = list(self.all_tasks)

        if self.task_filter:
            tasks = [
                task
                for task in tasks
                if task.get("image_path", "").startswith(
                    f"{self.task_filter}/"
                )
            ]

        query = self.search_var.get().strip().lower()
        if query:
            tasks = [
                task
                for task in tasks
                if query in str(task.get("filename", "")).lower()
                or query in str(task.get("image_path", "")).lower()
                or query in str(task.get("answer", "")).lower()
            ]

        if self.sort_mode == "date_desc":
            tasks.sort(
                key=lambda task: (task.get("mtime", 0.0), task.get("id", 0)),
                reverse=True,
            )
        elif self.sort_mode == "date_asc":
            tasks.sort(
                key=lambda task: (
                    task.get("mtime", 0.0)
                    if task.get("mtime", 0.0) > 0
                    else float("inf"),
                    task.get("id", 0),
                )
            )
        elif self.sort_mode == "task_num":
            tasks.sort(
                key=lambda task: (
                    task.get("task_num_int", 999),
                    -task.get("mtime", 0.0),
                )
            )
        elif self.sort_mode == "name":
            tasks.sort(key=lambda task: str(task.get("filename", "")).lower())

        return tasks

    def _populate_tree(self, selected_path=None):
        """Перестраивает таблицу и восстанавливает выделение."""
        if not hasattr(self, "tree"):
            return

        self.tasks = self._apply_filter_sort()
        self._task_by_iid = {}

        for item in self.tree.get_children():
            self.tree.delete(item)

        selected_iid = None
        for index, task in enumerate(self.tasks):
            iid = str(task.get("id", index))
            self._task_by_iid[iid] = task
            filename = task.get("filename") or "(без файла)"
            display_name = f"⚠ {filename}" if not task.get("file_exists") else filename
            tags = []
            if not task.get("file_exists"):
                tags.append("missing")
            elif index % 2:
                tags.append("odd")

            self.tree.insert(
                "",
                tk.END,
                iid=iid,
                values=(
                    task.get("task_num", "?"),
                    display_name,
                    str(task.get("answer", "")) or "—",
                    task.get("level", 0),
                    task.get("date_str", "—"),
                ),
                tags=tags,
            )
            if selected_path and task.get("image_path") == selected_path:
                selected_iid = iid

        if selected_iid is None and self.tasks:
            selected_iid = self.tree.get_children()[0]

        if selected_iid:
            self.tree.selection_set(selected_iid)
            self.tree.focus(selected_iid)
            self.tree.see(selected_iid)
            self._show_task(self._task_by_iid[selected_iid])
        else:
            self._show_empty()

        self._update_summary()
        self.list_count_label.config(
            text=f"{len(self.tasks)} из {len(self.all_tasks)}"
        )

    def _on_sort_changed(self, _event=None):
        """Обрабатывает смену режима сортировки."""
        mapping = {
            "Сначала новые": "date_desc",
            "Сначала старые": "date_asc",
            "По номеру задания": "task_num",
            "По имени файла": "name",
        }
        self.sort_mode = mapping.get(self.sort_combo.get(), "date_desc")
        self._populate_tree(self._current_path)

    def _set_task_filter(self, value):
        """Включает фильтр по номеру задания."""
        self.task_filter = None if value == "Все" else value
        for key, button in self.filter_buttons.items():
            active = key == value
            button.configure(
                bg=self.PRIMARY if active else self.SURFACE,
                fg="white" if active else self.TEXT,
                activebackground=self.PRIMARY_HOVER,
                activeforeground="white",
            )
        self._populate_tree(None)

    def _update_summary(self):
        """Обновляет счётчики в шапке."""
        missing = sum(
            1 for task in self.all_tasks if not task.get("file_exists", True)
        )
        if hasattr(self, "total_chip"):
            self.total_chip.config(text=str(len(self.all_tasks)))
            self.visible_chip.config(text=str(len(self.tasks)))
            self.missing_chip.config(text=str(missing))

    def _update_cleanup_button(self):
        """Показывает количество заданий без файлов на кнопке очистки."""
        if not hasattr(self, "cleanup_btn"):
            return
        missing = sum(
            1 for task in self.all_tasks if not task.get("file_exists", True)
        )
        if missing:
            self.cleanup_btn.config(
                text=f"🧹 Удалить без файлов ({missing})",
                state=tk.NORMAL,
            )
        else:
            self.cleanup_btn.config(
                text="🧹 Удалить без файлов",
                state=tk.DISABLED,
            )

    # ------------------------------------------------------------------
    # Выбранное задание
    # ------------------------------------------------------------------
    def _on_tree_select(self, _event=None):
        """Показывает выбранное задание."""
        selection = self.tree.selection()
        if not selection:
            return
        task = self._task_by_iid.get(selection[0])
        if task is not None:
            self._show_task(task)

    def _show_task(self, task):
        """Заполняет карточку данными задания."""
        self._current_task = task
        self._current_path = task.get("image_path", "")
        self.path_var.set(self._current_path or "—")
        self.date_var.set(task.get("date_str", "—"))
        self.answer_var.set(str(task.get("answer", "")))
        self.level_var.set(str(task.get("level", 0)))
        self.ref_var.set(str(task.get("reference_level", 0)))
        self.move_var.set(str(task.get("task_num", "1")))
        self._set_task_controls(True)
        self.save_status_label.config(text="")
        self.status_label.config(
            text=(
                f"Выбрано: {self._current_path}  •  файл "
                + ("найден" if task.get("file_exists") else "не найден")
            ),
            fg=self.MUTED,
        )
        self._load_image(self._current_path)

    def _show_empty(self):
        """Сбрасывает карточку, если заданий нет."""
        self._current_task = None
        self._current_path = ""
        self.path_var.set("—")
        self.date_var.set("—")
        self.answer_var.set("")
        self.level_var.set("0")
        self.ref_var.set("0")
        self._photo = None
        self._image_source = None
        self._last_image_size = None
        self.image_label.config(image="", text="Заданий не найдено")
        self.image_meta_label.config(text="—")
        self._set_task_controls(False)
        self.status_label.config(
            text="По выбранным фильтрам заданий не найдено", fg=self.MUTED
        )

    def _set_task_controls(self, enabled):
        """Включает или выключает поля карточки задания."""
        state = tk.NORMAL if enabled else tk.DISABLED
        for widget in (
            self.answer_entry,
            self.level_combo,
            self.ref_combo,
            self.move_combo,
            self.move_btn,
            self.save_btn,
        ):
            try:
                widget.configure(state=state)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Изображение
    # ------------------------------------------------------------------
    def _load_image(self, image_path):
        """Загружает изображение задания и готовит его к масштабированию."""
        self._image_source = None
        self._photo = None
        self._last_image_size = None
        self.image_label.config(image="", text="Загрузка изображения…")

        if not image_path or not self.filepath:
            self.image_label.config(text="Файл задания не найден")
            self.image_meta_label.config(text="—")
            return

        resolved = resolve_existing_task_path(self.filepath, image_path)
        full_path = (
            os.path.join(self.filepath, resolved.replace("/", os.sep))
            if resolved
            else ""
        )

        if not full_path or not os.path.exists(full_path):
            self.image_label.config(
                text=f"Файл не найден:\n{full_path or image_path}"
            )
            self.image_meta_label.config(text="файл отсутствует")
            return

        try:
            with Image.open(full_path) as image:
                image.load()
                self._image_source = image.copy()
            self.image_meta_label.config(text=os.path.basename(full_path))
            self._schedule_image_resize()
        except Exception as exc:
            self.image_label.config(text=f"Не удалось открыть изображение:\n{exc}")
            self.image_meta_label.config(text="ошибка чтения")

    def _schedule_image_resize(self, _event=None):
        """Откладывает перерисовку, чтобы не дёргать её на каждый пиксель."""
        if self._image_resize_job:
            try:
                self.parent.after_cancel(self._image_resize_job)
            except Exception:
                pass
        self._image_resize_job = self.parent.after(100, self._render_image)

    def _render_image(self):
        """Вписывает изображение в доступную область с ограничением 2.5×."""
        self._image_resize_job = None
        source = self._image_source
        if source is None:
            return

        width = self.image_label.winfo_width() - 24
        height = self.image_label.winfo_height() - 24
        if width < 60 or height < 60:
            self._image_resize_job = self.parent.after(150, self._render_image)
            return

        scale = min(width / source.width, height / source.height)
        scale = min(scale, 2.5)
        new_size = (
            max(1, int(source.width * scale)),
            max(1, int(source.height * scale)),
        )
        if new_size == self._last_image_size and self._photo is not None:
            return

        try:
            resized = source.resize(new_size, Image.Resampling.LANCZOS)
            self._photo = ImageTk.PhotoImage(resized)
            self._last_image_size = new_size
            self.image_label.config(image=self._photo, text="")
        except Exception as exc:
            self.image_label.config(
                image="", text=f"Не удалось показать изображение:\n{exc}"
            )

    # ------------------------------------------------------------------
    # Сохранение задания
    # ------------------------------------------------------------------
    def _save_task(self):
        """Сохраняет ответ и уровни выбранного задания."""
        task = self._current_task
        if task is None:
            self._show_toast("Сначала выберите задание", error=True)
            return

        try:
            answer = self.answer_var.get().strip()
            level = int(self.level_var.get() or 0)
            reference_level = int(self.ref_var.get() or 0)
            upsert_task(
                self.filepath,
                task.get("image_path", ""),
                answer,
                level,
                reference_level,
            )
        except Exception as exc:
            self._show_toast(f"Ошибка сохранения: {exc}", error=True)
            return

        task["answer"] = answer
        task["level"] = level
        task["reference_level"] = reference_level

        iid = str(task.get("id", ""))
        if self.tree.exists(iid):
            values = list(self.tree.item(iid, "values"))
            if len(values) >= 5:
                values[2] = answer or "—"
                values[3] = level
                self.tree.item(iid, values=values)

        self.save_status_label.config(
            text="Сохранено", fg=self.SUCCESS
        )
        self._show_toast("Изменения сохранены")

    def _move_task(self):
        """Перемещает файл задания в папку другого номера и обновляет БД."""
        task = self._current_task
        if task is None:
            self._show_toast("Сначала выберите задание", error=True)
            return

        old_path = str(task.get("image_path", "")).strip()
        norm_old_path = old_path.replace("\\", "/").lstrip("/")
        if "/" not in norm_old_path:
            self._show_toast("Некорректный путь задания", error=True)
            return

        old_num, filename = norm_old_path.split("/", 1)
        new_num = self.move_var.get().strip()
        if new_num == old_num:
            self._show_toast("Номер задания не изменился")
            return

        if not messagebox.askyesno(
            "Перемещение задания",
            f"Переместить задание из папки {old_num} в {new_num}?\n"
            f"Файл: {filename}",
            parent=self.parent.winfo_toplevel(),
        ):
            return

        base_dir = (
            os.path.abspath(self.filepath) if self.filepath else os.getcwd()
        )
        new_path = f"{new_num}/{filename}"
        new_dir = os.path.normpath(os.path.join(base_dir, new_num))
        new_full = os.path.normpath(os.path.join(new_dir, filename))

        # Освобождаем файл перед перемещением (важно для Windows).
        self._image_source = None
        self._photo = None
        self._last_image_size = None
        self.image_label.config(image="", text="Перемещение…")
        try:
            self.parent.update_idletasks()
        except Exception:
            pass

        old_full = os.path.normpath(os.path.join(base_dir, norm_old_path))
        actual_source = old_full if os.path.isfile(old_full) else None
        if actual_source is None:
            for candidate_num in range(1, 11):
                candidate = os.path.normpath(
                    os.path.join(base_dir, str(candidate_num), filename)
                )
                if os.path.isfile(candidate):
                    actual_source = candidate
                    break

        try:
            os.makedirs(new_dir, exist_ok=True)

            if actual_source and os.path.normpath(actual_source) == new_full:
                pass
            elif actual_source:
                if os.path.exists(new_full):
                    if not messagebox.askyesno(
                        "Файл уже существует",
                        f"В папке {new_num} уже есть файл {filename}.\n"
                        "Заменить его?",
                        parent=self.parent.winfo_toplevel(),
                    ):
                        self._load_tasks(selected_path=old_path)
                        return
                    try:
                        os.remove(new_full)
                    except OSError:
                        pass
                shutil.move(actual_source, new_full)
            else:
                if not messagebox.askyesno(
                    "Файл не найден",
                    f"Файл {filename} не найден в рабочей папке.\n"
                    "Обновить номер задания только в базе данных?",
                    parent=self.parent.winfo_toplevel(),
                ):
                    self._load_tasks(selected_path=old_path)
                    return

            self._update_task_path_in_db(old_path, new_path)
        except Exception as exc:
            self._load_tasks(selected_path=old_path)
            self._show_toast(f"Ошибка перемещения: {exc}", error=True)
            return

        self._current_path = new_path
        self._load_tasks(selected_path=new_path)
        self._show_toast(
            f"Перемещено: {old_num}/{filename} → {new_num}/{filename}"
        )

    def _update_task_path_in_db(self, old_path, new_path):
        """Обновляет image_path и связанные навыки после перемещения."""
        conn = sqlite3.connect(self.db_path)
        try:
            cursor = conn.cursor()
            duplicate = cursor.execute(
                "SELECT id FROM tasks WHERE image_path = ? AND image_path != ?",
                (new_path, old_path),
            ).fetchone()
            if duplicate:
                cursor.execute("DELETE FROM tasks WHERE id = ?", (duplicate[0],))
            cursor.execute(
                "UPDATE tasks SET image_path = ? WHERE image_path = ?",
                (new_path, old_path),
            )

            tables = {
                row[0]
                for row in cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            if "task_skills" in tables:
                cursor.execute(
                    "UPDATE task_skills SET task_id = ? WHERE task_id = ?",
                    (new_path, old_path),
                )
            conn.commit()
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Текстовый редактор
    # ------------------------------------------------------------------
    def _refresh_text(self):
        """Перечитывает текстовое представление из базы."""
        if not hasattr(self, "text_edit"):
            return
        try:
            text = format_tasks_text(self.filepath)
        except Exception as exc:
            self.text_edit.delete("1.0", tk.END)
            self.text_edit.insert("1.0", f"Ошибка чтения: {exc}")
            self._text_dirty = False
            self.text_status_label.config(
                text="Ошибка чтения", fg=self.DANGER
            )
            return

        self.text_edit.delete("1.0", tk.END)
        self.text_edit.insert("1.0", text)
        self.text_edit.edit_modified(False)
        self._text_dirty = False
        self.text_status_label.config(text="", fg=self.MUTED)

    def _on_text_modified(self, _event=None):
        """Помечает текстовое представление изменённым."""
        if self.text_edit.edit_modified():
            self._text_dirty = True
            self.text_status_label.config(
                text="Есть несохранённые изменения", fg=self.WARNING
            )
            self.text_edit.edit_modified(False)

    def _on_ctrl_s(self, _event=None):
        """Сохраняет активную вкладку по Ctrl+S."""
        try:
            current = self.notebook.select()
            if current == str(self.text_tab):
                self._save_text_changes()
            else:
                self._save_task()
        except Exception as exc:
            self._show_toast(f"Ошибка сохранения: {exc}", error=True)
        return "break"

    def _on_text_ctrl_s(self, _event=None):
        """Сохраняет текст по Ctrl+S."""
        self._save_text_changes()
        return "break"

    def _save_text_changes(self):
        """Сохраняет текстовое представление в таблицу tasks."""
        try:
            skipped = replace_tasks_from_text(
                self.filepath, self.text_edit.get("1.0", tk.END)
            )
        except Exception as exc:
            self._show_toast(f"Ошибка сохранения: {exc}", error=True)
            self.text_status_label.config(text="Не сохранено", fg=self.DANGER)
            return

        self._load_tasks(selected_path=self._current_path)
        if skipped:
            self._show_toast(f"Сохранено. Пропущено строк без файлов: {skipped}")
        else:
            self._show_toast("Текст сохранён в database.db")

    def _add_task(self):
        """Открывает существующий диалог добавления задания."""
        task_type = self.move_var.get() if self.move_var.get().isdigit() else 1
        show_add_task_dialog(
            task_type=task_type,
            on_save_callback=self._on_task_added,
        )

    def _on_task_added(self):
        """Обновляет панель после добавления задания."""
        self._load_tasks()
        self._show_toast("Задание добавлено")

    def _open_error_manager(self):
        """Открывает управление ошибками и обновляет данные после закрытия."""
        show_error_management_dialog(parent_callback=self._on_errors_changed)

    def _on_errors_changed(self):
        """Обновляет список заданий после изменения ошибок."""
        self._load_tasks(selected_path=self._current_path)

    # ------------------------------------------------------------------
    # Очистка и уведомления
    # ------------------------------------------------------------------
    def _delete_missing(self):
        """Удаляет из базы задания, для которых нет файлов."""
        missing = [
            task for task in self.all_tasks if not task.get("file_exists", True)
        ]
        if not missing:
            self._show_toast("Заданий без файлов нет")
            return

        preview = "\n".join(
            task.get("image_path", "") for task in missing[:10]
        )
        if len(missing) > 10:
            preview += f"\n… и ещё {len(missing) - 10}"

        if not messagebox.askyesno(
            "Удалить задания без файлов",
            f"Найдено заданий без файлов: {len(missing)}.\n\n"
            f"{preview}\n\nУдалить их из базы?",
            parent=self.parent.winfo_toplevel(),
        ):
            return

        try:
            deleted = delete_tasks_without_files(self.filepath)
        except Exception as exc:
            self._show_toast(f"Ошибка удаления: {exc}", error=True)
            return

        self._current_path = ""
        self._load_tasks()
        self._show_toast(f"Удалено заданий: {len(deleted)}")

    def _show_toast(self, text, error=False):
        """Показывает короткое уведомление в статусной строке."""
        self.toast_label.config(
            text=text,
            bg=self.DANGER if error else self.SUCCESS,
        )
        self.toast_label.pack(side=tk.RIGHT, padx=(8, 0))
        if self._toast_job:
            try:
                self.parent.after_cancel(self._toast_job)
            except Exception:
                pass
        self._toast_job = self.parent.after(3500, self._hide_toast)

    def _hide_toast(self):
        """Скрывает уведомление."""
        self._toast_job = None
        try:
            self.toast_label.pack_forget()
        except Exception:
            pass

    def close(self):
        """Освобождает ссылки и снимает горячие клавиши панели."""
        if self._shortcut_target is not None:
            for sequence, funcid in self._shortcut_bindings:
                try:
                    self._shortcut_target.unbind(sequence, funcid)
                except Exception:
                    pass
            self._shortcut_bindings = []
            self._shortcut_target = None

        self._image_source = None
        self._photo = None
        if self._image_resize_job:
            try:
                self.parent.after_cancel(self._image_resize_job)
            except Exception:
                pass
            self._image_resize_job = None
