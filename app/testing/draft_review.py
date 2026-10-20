"""Окно просмотра решений и черновиков ученика в режиме тестирования.

Точно такой же интерфейс, как и в окне тестирования, но адаптированный для учителя:
отображает черновики ученика в итоговом виде с возможностью переключения заданий 1..10,
а также позволяет учителю рисовать (ЛКМ) и стирать (ПКМ) прямо поверх задания для объяснения решения.
Изменения учителя не сохраняются в базе данных и остаются только на время текущего сеанса.
"""

from __future__ import annotations

import glob
import json
import os
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable, Dict, List, Optional

import customtkinter as ctk
from PIL import Image, ImageTk

from app._deps import *  # noqa: F401,F403
from app import _state
from app.ui.theme import Theme
from app.core.utils import Utils
from app.core.tasks_repository import get_answer_map
from app.core import drafts_repo


class DraftReviewWindow:
    """Режим просмотра решений и черновиков ученика в точности как окно тестирования."""

    TEACHER_DRAW_COLOR = "#0066FF"  # Синий цвет для пометок учителя при проверке черновика

    def __init__(
        self,
        parent: Any,
        test_info: dict,
        initial_task_idx: int = 0,
        on_close: Optional[Callable[[], None]] = None,
    ):
        """
        Инициализирует окно просмотра черновиков.
        test_info содержит ключи:
        - student_name, klass, variant_num, test_date, test_id, student_id
        - (опционально) tasks: dict { "1": {"image": ..., "answer": ..., "is_solved": ...} }
        - (опционально) drafts: dict { 1: {"strokes": [...], ...} }
        initial_task_idx: номер задания 0..9, с которого открывается просмотр.
        on_close: функция обратного вызова при закрытии окна.
        """
        self.parent = parent
        self.test_info = test_info or {}
        self.initial_task_idx = max(0, min(9, int(initial_task_idx or 0)))
        self.on_close = on_close
        self.filepath = _state.filepath

        # Загружаем черновики: если переданы напрямую в test_info, используем их, иначе из базы drafts.db
        raw_drafts = {}
        if self.test_info.get("drafts") and isinstance(self.test_info["drafts"], dict):
            raw_drafts = dict(self.test_info["drafts"])
        else:
            raw_drafts = drafts_repo.get_drafts_for_test(
                filepath=self.filepath,
                test_id=self.test_info.get("test_id"),
                student_id=self.test_info.get("student_id"),
                test_date=self.test_info.get("test_date"),
                variant_num=str(self.test_info.get("variant_num", "")),
            )

        self.drafts: Dict[int, Dict[str, Any]] = {}
        for k, v in raw_drafts.items():
            try:
                self.drafts[int(k)] = v
            except (ValueError, TypeError):
                pass

        # Карта правильных ответов
        self.correct_answers = {}
        try:
            self.correct_answers = get_answer_map(self.filepath)
        except Exception:
            pass

        # Инициализация окна
        self.window = ctk.CTkToplevel()
        v_num = self.test_info.get("variant_num", "")
        fio = self.test_info.get("student_name", "")
        self.window.title(f"Решения и черновики | Вариант №{v_num} — {fio}")
        Utils.maximize_window(self.window)
        self.window.minsize(1000, 600)
        self.window.protocol("WM_DELETE_WINDOW", self._close_window)
        try:
            self.window.lift()
            self.window.focus_force()
        except Exception:
            pass

        self.current_task_idx = self.initial_task_idx
        self.show_solution_mode = True  # Режим показа черновика
        self.compact_mode = False

        # Временные штрихи сессии учителя: task_idx (0..9) -> [(item_type, coords), ...]
        self.session_strokes: Dict[int, List[tuple]] = {}
        self._prev_draw_pt: Optional[tuple[int, int]] = None

        self.state = {
            "current_image_path": None,
            "current_pil_image": None,
            "current_photo_image": None,
            "canvas_image_id": None,
        }

        self._build_ui()
        self._load_task(self.initial_task_idx)

    def _close_window(self):
        """Закрытие окна с вызовом on_close колбэка."""
        try:
            self.window.destroy()
        except Exception:
            pass
        if callable(self.on_close):
            try:
                self.on_close()
            except Exception:
                pass

    def _build_ui(self):
        """Построение интерфейса в точности как в окне тестирования."""
        self.window.grid_columnconfigure(0, weight=1)
        self.window.grid_columnconfigure(1, weight=0)
        self.window.grid_rowconfigure(0, weight=1)

        # Левая часть — Холст задания
        left_frame = ctk.CTkFrame(self.window, fg_color=Theme.BG_CARD)
        left_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)

        # Шапка над заданием
        task_header = ctk.CTkFrame(left_frame, fg_color="white", height=60, corner_radius=10)
        task_header.pack(fill="x", pady=(0, 10))
        task_header.pack_propagate(False)

        self.task_title_label = ctk.CTkLabel(
            task_header, text=f"Задание № {self.initial_task_idx + 1}", font=Theme.CTK_LARGE, text_color=Theme.TEXT_PRIMARY
        )
        self.task_title_label.pack(side="left", padx=(20, 10), pady=10)

        # Бейдж черновика
        self.draft_badge = ctk.CTkLabel(
            task_header,
            text="✏ Черновик",
            fg_color=Theme.PRIMARY_LIGHT,
            text_color=Theme.PRIMARY,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=13, weight="bold"),
            corner_radius=8,
            padx=12,
            pady=4,
        )
        self.draft_badge.pack(side="left", padx=8, pady=12)

        # Подсказка по рисованию для учителя
        self.draw_hint_label = ctk.CTkLabel(
            task_header,
            text="✏ ЛКМ: Рисовать (синий)  |  ⌫ ПКМ: Стирать",
            text_color=Theme.TEXT_SECONDARY,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=12),
        )
        self.draw_hint_label.pack(side="left", padx=12, pady=12)

        # Кнопка масштаба 🔍
        self.zoom_btn = ctk.CTkButton(
            task_header,
            text="🔍−",
            width=48,
            height=38,
            fg_color=Theme.BORDER,
            hover_color=Theme.BG_ACTIVE,
            text_color=Theme.TEXT_PRIMARY,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=14),
            corner_radius=8,
            command=self._toggle_zoom,
        )
        self.zoom_btn.pack(side="right", padx=(5, 15), pady=11)

        # Главная кнопка — «Скрыть/Показать черновик»
        self.solution_btn = ctk.CTkButton(
            task_header,
            text="👁 Скрыть черновик" if self.show_solution_mode else "👁 Показать черновик",
            width=170,
            height=38,
            fg_color=Theme.SUCCESS if self.show_solution_mode else Theme.PRIMARY,
            hover_color="#0E6E0E" if self.show_solution_mode else Theme.PRIMARY_HOVER,
            text_color="white",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=13, weight="bold"),
            corner_radius=8,
            command=self._toggle_solution,
        )
        self.solution_btn.pack(side="right", padx=5, pady=11)

        # Кнопка «Сброс к исходному черновику»
        self.reset_btn = ctk.CTkButton(
            task_header,
            text="↺ Исходный",
            width=100,
            height=38,
            fg_color="#F1F5F9",
            hover_color="#E2E8F0",
            text_color=Theme.TEXT_PRIMARY,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=12, weight="bold"),
            corner_radius=8,
            command=self._reset_to_original_draft,
        )
        self.reset_btn.pack(side="right", padx=5, pady=11)

        # Кнопка «Очистить холст»
        self.clear_btn = ctk.CTkButton(
            task_header,
            text="🗑 Очистить",
            width=95,
            height=38,
            fg_color="#FEE2E2",
            hover_color="#FECACA",
            text_color="#DC2626",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=12, weight="bold"),
            corner_radius=8,
            command=self._clear_current_drawing,
        )
        self.clear_btn.pack(side="right", padx=5, pady=11)

        # Контейнер изображения задания
        image_container = ctk.CTkFrame(left_frame, fg_color="white", corner_radius=10)
        image_container.pack(fill="both", expand=True)

        self.image_canvas = tk.Canvas(
            image_container, bg="white", highlightthickness=0, cursor="crosshair"
        )
        self.image_canvas.pack(fill="both", expand=True, padx=5, pady=5)
        self.image_canvas.bind("<Configure>", self._resize_image)

        # Интерактивное рисование и стирание для учителя
        self.image_canvas.bind("<Button-1>", self._start_paint)
        self.image_canvas.bind("<B1-Motion>", self._draw_paint)
        self.image_canvas.bind("<ButtonRelease-1>", self._stop_paint)
        self.image_canvas.bind("<Button-3>", self._draw_erase)
        self.image_canvas.bind("<B3-Motion>", self._draw_erase)

        # Правый сайдбар (Список заданий 1..10 и информация)
        right_sidebar = ctk.CTkFrame(self.window, width=320, fg_color=Theme.BG_HOVER, corner_radius=0)
        right_sidebar.grid(row=0, column=1, sticky="nsew")
        right_sidebar.grid_propagate(False)

        # Карточка ученика
        info_card = ctk.CTkFrame(right_sidebar, fg_color="white", corner_radius=10)
        info_card.pack(fill="x", padx=10, pady=(10, 8))

        fio = self.test_info.get("student_name", "Ученик")
        klass = self.test_info.get("klass", "")
        v_num = self.test_info.get("variant_num", "")
        t_date = self.test_info.get("test_date", "")

        ctk.CTkLabel(info_card, text=fio, font=Theme.CTK_LARGE, text_color=Theme.TEXT_PRIMARY).pack(
            anchor="w", padx=15, pady=(10, 2)
        )
        ctk.CTkLabel(
            info_card,
            text=f"Класс: {klass}  |  Вариант №{v_num}",
            font=Theme.CTK_SMALL,
            text_color=Theme.TEXT_TERTIARY,
        ).pack(anchor="w", padx=15, pady=(0, 2))
        ctk.CTkLabel(
            info_card,
            text=f"Дата: {t_date}",
            font=Theme.CTK_SMALL,
            text_color=Theme.TEXT_MUTED,
        ).pack(anchor="w", padx=15, pady=(0, 10))

        # Карточка деталей текущей выбранной задачи
        self.task_detail_card = ctk.CTkFrame(right_sidebar, fg_color="white", corner_radius=10)
        self.task_detail_card.pack(fill="x", padx=10, pady=(0, 8))

        self.detail_task_lbl = ctk.CTkLabel(
            self.task_detail_card,
            text=f"Задание № {self.initial_task_idx + 1}",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=13, weight="bold"),
            text_color=Theme.TEXT_PRIMARY,
        )
        self.detail_task_lbl.pack(anchor="w", padx=15, pady=(8, 2))

        self.detail_status_lbl = ctk.CTkLabel(
            self.task_detail_card,
            text="—",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=12, weight="bold"),
            text_color=Theme.TEXT_SECONDARY,
        )
        self.detail_status_lbl.pack(anchor="w", padx=15, pady=(0, 4))

        self.detail_user_ans_lbl = ctk.CTkLabel(
            self.task_detail_card,
            text="Ответ ученика: —",
            font=Theme.CTK_SMALL,
            text_color=Theme.TEXT_PRIMARY,
        )
        self.detail_user_ans_lbl.pack(anchor="w", padx=15, pady=(0, 2))

        self.detail_correct_ans_lbl = ctk.CTkLabel(
            self.task_detail_card,
            text="Правильный: —",
            font=Theme.CTK_SMALL,
            text_color=Theme.SUCCESS,
        )
        self.detail_correct_ans_lbl.pack(anchor="w", padx=15, pady=(0, 8))

        # Список заданий 1..10
        ctk.CTkLabel(
            right_sidebar, text="Задания варианта:", font=Theme.CTK_LARGE, text_color=Theme.TEXT_PRIMARY
        ).pack(anchor="w", padx=15, pady=(4, 4))

        answers_scroll = ctk.CTkScrollableFrame(right_sidebar, fg_color="transparent")
        answers_scroll.pack(fill="both", expand=True, padx=5, pady=2)

        self.buttons_ui = []
        self.task_rows = []
        self.answer_labels = []

        tasks_dict = self.test_info.get("tasks", {})

        for i in range(10):
            task_num_str = str(i + 1)
            t_data = tasks_dict.get(task_num_str, {})
            has_draft = (i + 1) in self.drafts

            row = ctk.CTkFrame(answers_scroll, fg_color="white", corner_radius=8)
            row.pack(fill="x", pady=3)
            self.task_rows.append(row)

            # Кнопка номера задания
            btn_text = f"{i + 1} ✏" if has_draft else f"{i + 1}"
            btn = ctk.CTkButton(
                row,
                text=btn_text,
                width=55 if has_draft else 44,
                height=38,
                fg_color=Theme.BORDER,
                text_color=Theme.TEXT_PRIMARY,
                hover_color=Theme.BG_ACTIVE,
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=15, weight="bold"),
                corner_radius=8,
                command=lambda idx=i: self._load_task(idx),
            )
            btn.pack(side="left", padx=5, pady=5)
            self.buttons_ui.append(btn)

            # Отображение ответа ученика
            user_ans = t_data.get("answer", "")
            is_solved = t_data.get("is_solved", 0)

            ans_box = tk.Frame(row, bg="white")
            ans_box.pack(side="left", fill="x", expand=True, padx=5, pady=3)

            ans_color = Theme.SUCCESS if is_solved else (Theme.DANGER if user_ans else Theme.TEXT_MUTED)
            status_symbol = "✔" if is_solved else ("✖" if user_ans else "—")

            lbl_ans = tk.Label(
                ans_box,
                text=f"{status_symbol} Ответ: {user_ans if user_ans else 'нет'}",
                bg="white",
                fg=ans_color,
                font=(Theme.FONT_FAMILY_UI, 10, "bold"),
                anchor="w",
            )
            lbl_ans.pack(fill="x")
            self.answer_labels.append(lbl_ans)

        # Нижняя панель с кнопкой закрытия
        bottom_frame = ctk.CTkFrame(right_sidebar, fg_color=Theme.BG_HOVER)
        bottom_frame.pack(side="bottom", fill="x", padx=10, pady=10)

        ctk.CTkButton(
            bottom_frame,
            text="↩ Закрыть просмотр",
            command=self._close_window,
            fg_color="#64748B",
            hover_color="#475569",
            height=44,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=15, weight="bold"),
            corner_radius=10,
        ).pack(fill="x")

    def _toggle_solution(self):
        """Переключение видимости черновика."""
        self.show_solution_mode = not self.show_solution_mode
        if self.show_solution_mode:
            self.solution_btn.configure(
                text="👁 Скрыть черновик", fg_color=Theme.SUCCESS, hover_color="#0E6E0E"
            )
        else:
            self.solution_btn.configure(
                text="👁 Показать черновик", fg_color=Theme.PRIMARY, hover_color=Theme.PRIMARY_HOVER
            )
        self._render_drawings()

    def _toggle_zoom(self):
        """Переключение компактного масштаба."""
        self.compact_mode = not self.compact_mode
        self.zoom_btn.configure(
            text="🔍+" if self.compact_mode else "🔍−",
            fg_color=Theme.PRIMARY if self.compact_mode else Theme.BORDER,
            text_color="white" if self.compact_mode else Theme.TEXT_PRIMARY,
        )
        self._resize_image()

    def _start_paint(self, event):
        """Начало рисования ЛКМ."""
        if not self.show_solution_mode:
            self._toggle_solution()
        self._prev_draw_pt = (event.x, event.y)
        self.image_canvas.create_oval(
            event.x - 2, event.y - 2, event.x + 2, event.y + 2,
            fill=self.TEACHER_DRAW_COLOR, outline=self.TEACHER_DRAW_COLOR, width=2, tags=("drawing",)
        )

    def _draw_paint(self, event):
        """Рисование линии ЛКМ при движении мыши."""
        if not self.show_solution_mode:
            return
        if self._prev_draw_pt:
            self.image_canvas.create_line(
                self._prev_draw_pt[0], self._prev_draw_pt[1],
                event.x, event.y,
                fill=self.TEACHER_DRAW_COLOR, width=3, capstyle=tk.ROUND, smooth=True, tags=("drawing",)
            )
        self.image_canvas.create_oval(
            event.x - 2, event.y - 2, event.x + 2, event.y + 2,
            fill=self.TEACHER_DRAW_COLOR, outline=self.TEACHER_DRAW_COLOR, width=2, tags=("drawing",)
        )
        self._prev_draw_pt = (event.x, event.y)

    def _stop_paint(self, event):
        """Завершение мазка ЛКМ и фиксация в памяти сессии."""
        self._prev_draw_pt = None
        self._save_current_task_session_strokes()
        self._update_badge()

    def _draw_erase(self, event):
        """Стирание штрихов ПКМ."""
        x, y = event.x, event.y
        items = self.image_canvas.find_overlapping(x - 15, y - 15, x + 15, y + 15)
        deleted_any = False
        for item in items:
            if "drawing" in self.image_canvas.gettags(item):
                self.image_canvas.delete(item)
                deleted_any = True
        if deleted_any:
            self._save_current_task_session_strokes()
            self._update_badge()

    def _clear_current_drawing(self):
        """Полная очистка холста от рисунков для текущей задачи."""
        self.image_canvas.delete("drawing")
        self.session_strokes[self.current_task_idx] = []
        self._update_badge()

    def _reset_to_original_draft(self):
        """Сброс рисунка текущей задачи к исходному черновику ученика."""
        if self.current_task_idx in self.session_strokes:
            del self.session_strokes[self.current_task_idx]
        self._render_drawings()
        self._update_badge()

    def _save_current_task_session_strokes(self):
        """Сохраняет текущие элементы рисования с канваса в память сессии учителя."""
        if self.current_task_idx is None:
            return
        items = self.image_canvas.find_withtag("drawing")
        saved = []
        for it in items:
            t = self.image_canvas.type(it)
            c = self.image_canvas.coords(it)
            try:
                col = self.image_canvas.itemcget(it, "fill") or self.TEACHER_DRAW_COLOR
            except Exception:
                col = self.TEACHER_DRAW_COLOR
            if c:
                saved.append((t, c, col))
        self.session_strokes[self.current_task_idx] = saved

    def _update_badge(self):
        """Обновляет индикатор наличия черновика / заметок."""
        task_num = self.current_task_idx + 1
        draft_item = self.drafts.get(task_num) or self.drafts.get(str(task_num))
        has_orig_draft = (draft_item is not None and len(draft_item.get("strokes", [])) > 0)

        if self.current_task_idx in self.session_strokes:
            if len(self.session_strokes[self.current_task_idx]) > 0:
                self.draft_badge.configure(
                    text="✏ Заметки активны", fg_color=Theme.PRIMARY_LIGHT, text_color=Theme.PRIMARY
                )
            else:
                self.draft_badge.configure(
                    text="Черновик очищен", fg_color=Theme.BG_HOVER, text_color=Theme.TEXT_MUTED
                )
        elif has_orig_draft:
            was_erased = bool(draft_item and (draft_item.get("was_erased_by_student") or draft_item.get("was_erased")))
            if was_erased:
                self.draft_badge.configure(
                    text="✏ Черновик (стёрт учеником)", fg_color="#FEF3C7", text_color="#D97706"
                )
            else:
                self.draft_badge.configure(
                    text="✏ Черновик ученика", fg_color=Theme.SUCCESS_LIGHT, text_color=Theme.SUCCESS
                )
        else:
            self.draft_badge.configure(
                text="Черновик отсутствует", fg_color=Theme.BG_HOVER, text_color=Theme.TEXT_MUTED
            )

    def _load_task(self, idx: int):
        """Загрузка выбранного задания (0..9)."""
        # Если учитель вносил изменения в текущее задание, фиксируем их
        if (
            self.current_task_idx is not None
            and self.current_task_idx in self.session_strokes
            and self.current_task_idx != idx
        ):
            self._save_current_task_session_strokes()

        # Полностью очищаем холст от черновиков предыдущего задания
        self.image_canvas.delete("drawing")

        self.current_task_idx = idx
        task_num = idx + 1
        self.task_title_label.configure(text=f"Задание № {task_num}")

        # Подсветка кнопок заданий
        tasks_dict = self.test_info.get("tasks", {})
        for i, btn in enumerate(self.buttons_ui):
            t_data = tasks_dict.get(str(i + 1), {})
            is_solved = t_data.get("is_solved", 0)
            if i == idx:
                btn.configure(fg_color=Theme.PRIMARY, text_color=Theme.TEXT_ON_PRIMARY)
            elif is_solved:
                btn.configure(fg_color=Theme.SUCCESS_LIGHT, text_color=Theme.SUCCESS)
            elif t_data.get("answer"):
                btn.configure(fg_color=Theme.DANGER_LIGHT, text_color=Theme.DANGER)
            else:
                btn.configure(fg_color=Theme.BORDER, text_color=Theme.TEXT_PRIMARY)

        # Определение пути к изображению
        image_name = ""
        if task_num in self.drafts and self.drafts[task_num].get("image_path"):
            image_name = self.drafts[task_num]["image_path"]
        elif str(task_num) in tasks_dict:
            image_name = tasks_dict[str(task_num)].get("image_path") or tasks_dict[str(task_num)].get("image", "")

        full_img_path = self._find_task_image_file(task_num, image_name)
        self.state["current_image_path"] = full_img_path

        # Обновление карточки деталей текущего задания
        t_data = tasks_dict.get(str(task_num), {})
        user_ans = t_data.get("answer", "")
        is_solved = t_data.get("is_solved", 0)
        clean_img_name = os.path.basename(full_img_path or image_name)
        right_ans = self.correct_answers.get(clean_img_name, "—") if clean_img_name else "—"

        self.detail_task_lbl.configure(text=f"Задание № {task_num}")
        if is_solved:
            self.detail_status_lbl.configure(text="✔ Решено верно", text_color=Theme.SUCCESS)
        elif user_ans:
            self.detail_status_lbl.configure(text="✖ Ошибка", text_color=Theme.DANGER)
        else:
            self.detail_status_lbl.configure(text="— Нет ответа", text_color=Theme.TEXT_MUTED)

        self.detail_user_ans_lbl.configure(text=f"Ответ ученика: {user_ans if user_ans else 'нет'}")
        self.detail_correct_ans_lbl.configure(text=f"Правильный ответ: {right_ans if right_ans else '—'}")

        self._update_badge()

        try:
            if full_img_path and os.path.exists(full_img_path):
                self.state["current_pil_image"] = Image.open(full_img_path)
            else:
                self.state["current_pil_image"] = None
        except Exception as e:
            print(f"Ошибка загрузки изображения: {e}")
            self.state["current_pil_image"] = None

        self._resize_image()

    def _find_task_image_file(self, task_num: int, image_name: str) -> str:
        """Находит абсолютный путь к файлу картинки задания."""
        if not image_name:
            image_name = f"{task_num}_1.jpg"

        # 0. Если передан существующий полный путь
        if os.path.isfile(image_name):
            return os.path.abspath(image_name)

        clean_name = os.path.basename(image_name)
        # 1. Проверяем в папке номера задания
        candidate1 = os.path.join(self.filepath, str(task_num), clean_name)
        if os.path.isfile(candidate1):
            return candidate1

        # 2. Проверяем путь как передан относительно filepath
        candidate2 = os.path.join(self.filepath, image_name)
        if os.path.isfile(candidate2):
            return candidate2

        # 3. Ищем первое попавшееся изображение в папке номера
        task_dir = os.path.join(self.filepath, str(task_num))
        if os.path.isdir(task_dir):
            for ext in ("*.jpg", "*.jpeg", "*.png"):
                found = glob.glob(os.path.join(task_dir, ext))
                if found:
                    return found[0]

        return ""

    def _resize_image(self, event=None):
        """Масштабирование изображения под холст с отрисовкой черновика."""
        if not self.state["current_pil_image"]:
            self.image_canvas.delete("all")
            self.image_canvas.create_text(
                self.image_canvas.winfo_width() // 2 or 300,
                self.image_canvas.winfo_height() // 2 or 200,
                text="❌ Изображение задания не найдено",
                fill="#94A3B8",
                font=(Theme.FONT_FAMILY_UI, 16),
            )
            return

        self.image_canvas.update_idletasks()
        canvas_w = self.image_canvas.winfo_width()
        canvas_h = self.image_canvas.winfo_height()
        if canvas_w < 100 or canvas_h < 100:
            return

        try:
            self.image_canvas.delete("drawing")
            img_w, img_h = self.state["current_pil_image"].size
            img_ratio = img_w / img_h

            if self.compact_mode:
                scale = 0.55
                padding = 10
                x_pos = padding
                y_pos = 10
                max_w = int((canvas_w - padding) * scale)
                max_h = int((canvas_h - y_pos - 10) * scale)
                new_w = max_w
                new_h = int(new_w / img_ratio)
                if new_h > max_h:
                    new_h = max_h
                    new_w = int(new_h * img_ratio)
                anchor = "nw"
            else:
                padding = 40
                x_pos = canvas_w // 2
                y_pos = 10
                max_h = canvas_h - y_pos - 20
                new_w = canvas_w - padding
                new_h = int(new_w / img_ratio)
                if new_h > max_h:
                    new_h = max_h
                    new_w = int(new_h * img_ratio)
                anchor = "n"

            if new_w < 50 or new_h < 50:
                return

            resized = self.state["current_pil_image"].resize((new_w, new_h), Image.Resampling.LANCZOS)
            self.state["current_photo_image"] = ImageTk.PhotoImage(resized)

            if self.state["canvas_image_id"]:
                self.image_canvas.delete(self.state["canvas_image_id"])

            self.state["canvas_image_id"] = self.image_canvas.create_image(
                x_pos, y_pos, anchor=anchor, image=self.state["current_photo_image"]
            )

            self._render_drawings()
        except Exception as e:
            print(f"Ошибка ресайза в DraftReviewWindow: {e}")

    def _render_drawings(self):
        """Отрисовка линий черновика: либо из текущей сессии учителя, либо исходного черновика ученика."""
        self.image_canvas.delete("drawing")
        if not self.show_solution_mode:
            return

        # 1. Если для текущей задачи уже есть сохранённые штрихи сессии:
        if self.current_task_idx in self.session_strokes:
            for item_data in self.session_strokes[self.current_task_idx]:
                if len(item_data) == 3:
                    it_type, coords, col = item_data
                elif len(item_data) == 2:
                    it_type, coords = item_data
                    col = self.TEACHER_DRAW_COLOR
                else:
                    continue

                if it_type == "oval" and len(coords) == 4:
                    self.image_canvas.create_oval(
                        coords[0], coords[1], coords[2], coords[3],
                        fill=col, outline=col, width=2, tags=("drawing",)
                    )
                elif it_type == "line" and len(coords) >= 4:
                    self.image_canvas.create_line(
                        *coords,
                        fill=col, width=3, capstyle=tk.ROUND, smooth=True, tags=("drawing",)
                    )
            return

        # 2. Иначе отображаем исходный черновик ученика (если есть):
        task_num = self.current_task_idx + 1
        draft_item = self.drafts.get(task_num) or self.drafts.get(str(task_num))
        if not draft_item:
            return

        strokes = draft_item.get("strokes", [])
        if not strokes:
            return

        orig_w = draft_item.get("canvas_width") or 1000
        orig_h = draft_item.get("canvas_height") or 700
        curr_w = self.image_canvas.winfo_width() or orig_w
        curr_h = self.image_canvas.winfo_height() or orig_h

        # Коэффициенты масштабирования координат
        scale_x = curr_w / orig_w if orig_w > 0 else 1.0
        scale_y = curr_h / orig_h if orig_h > 0 else 1.0

        for pt in strokes:
            if len(pt) == 4:
                x1, y1, x2, y2 = pt
                sx1 = x1 * scale_x
                sy1 = y1 * scale_y
                sx2 = x2 * scale_x
                sy2 = y2 * scale_y
                self.image_canvas.create_oval(
                    sx1, sy1, sx2, sy2, fill="red", outline="red", width=2, tags=("drawing",)
                )
