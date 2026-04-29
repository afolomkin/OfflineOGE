"""
Команда "gemini"
---
Команда "omniroute" в отдельной консоли (в любом места)
Команда "opencode" в дерриктории с файлами

Стенькин взял флешку
Вынести в файл критерии выставления оценки
"""

vers = "Версия 3.1.5-290426"
# Добавил отчёт по используемым навыком  и отображением заданий с этим навком.

# ============================================================================
# ОКНО ЗАГРУЗКИ
# ============================================================================
import tkinter as tk
from tkinter import Tk, Label, Canvas

# Создаем окно загрузки
splash = Tk()
splash.overrideredirect(True)
splash_width = 450
splash_height = 230
screen_width = splash.winfo_screenwidth()
screen_height = splash.winfo_screenheight()
x = (screen_width - splash_width) // 2
y = (screen_height - splash_height) // 2
splash.geometry(f"{splash_width}x{splash_height}+{x}+{y}")
splash.configure(bg="#0078D4")

# Заголовок
Label(splash, text="Оффлайн ОГЭ", font=("Segoe UI", 24, "bold"), bg="#0078D4", fg="white").pack(pady=(20, 5))

# Версия программы
Label(splash, text=vers, font=("Segoe UI", 10), bg="#0078D4", fg="#E0E0E0").pack(pady=(0, 10))

# Текст загрузки
loading_label = Label(splash, text="Загрузка библиотек...", font=("Segoe UI", 11), bg="#0078D4", fg="white")
loading_label.pack(pady=(0, 15))

# Прогресс-бар
progress_canvas = Canvas(splash, width=350, height=25, bg="#0078D4", highlightthickness=0)
progress_canvas.pack(pady=(0, 10))

# Фон прогресс-бара
progress_canvas.create_rectangle(0, 0, 350, 25, fill="#005A9E", outline="")
# Полоса прогресса
progress_bar = progress_canvas.create_rectangle(0, 0, 0, 25, fill="white", outline="")

# Процент загрузки
percent_label = Label(splash, text="0%", font=("Segoe UI", 10), bg="#0078D4", fg="white")
percent_label.pack()

def update_progress(value, text="Загрузка библиотек..."):
    """Обновление прогресс-бара"""
    progress_canvas.coords(progress_bar, 0, 0, int(350 * value / 100), 25)
    percent_label.config(text=f"{int(value)}%")
    loading_label.config(text=text)
    splash.update()

splash.update()

# Читаем настройки после создания окна загрузки
update_progress(5, "Чтение настроек...")
filepath = open("set.txt").read().strip()
GRAPH_START_DATE, GRAPH_END_DATE = open(filepath + "/settings.txt").read().split("\n")[0].split(" ")

# ============================================================================
# ИМПОРТЫ
# ============================================================================
update_progress(10, "Загрузка базовых модулей...")
from tkinter import LabelFrame
update_progress(15, "Загрузка системных модулей...")
import textwrap
import sys
import ctypes
import os
import random
import glob
import json
import time
import threading
import socket
import webbrowser
import shutil
import subprocess
import csv
import getpass
update_progress(25, "Загрузка модулей времени и данных...")
from datetime import datetime, timedelta
from collections import Counter, defaultdict
from tkinter import (
    Toplevel,
    Frame,
    Button,
    Entry,
    Canvas,
    StringVar,
    BooleanVar,
    IntVar,
    PhotoImage,
    NW,
    CENTER,
    END,
    LEFT,
    RIGHT,
    TOP,
    BOTTOM,
    BOTH,
    X,
    Y,
    VERTICAL,
    HORIZONTAL,
    EW,
    NS,
    N,
    S,
    E,
    W,
    INSERT,
    FLAT,
    SOLID,
    messagebox,
    simpledialog,
    scrolledtext,
    ttk,
    filedialog,
    Scrollbar,
)
update_progress(40, "Загрузка графических библиотек...")
from PIL import Image, ImageTk, ImageGrab
from tkcalendar import DateEntry
from pandastable import Table
update_progress(50, "Загрузка криптографии...")
from cryptography.fernet import Fernet
update_progress(55, "Загрузка PDF библиотек...")
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
update_progress(65, "Загрузка matplotlib...")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import matplotlib

matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
update_progress(75, "Загрузка numpy и scipy...")
import numpy as np
from scipy.ndimage import gaussian_filter
update_progress(80, "Загрузка pandas и seaborn...")
import pandas as pd
import seaborn as sns
update_progress(85, "Загрузка customtkinter...")
import customtkinter as ctk
update_progress(90, "Загрузка plotly...")
import plotly.graph_objects as go
from plotly.offline import plot
from plotly.subplots import make_subplots
update_progress(95, "Загрузка баз данных...")
import sqlite3
import chardet
import locale

update_progress(100, "Запуск приложения...")
# Перед уничтожением splash отменяем все запланированные after-колбэки.
# Это устраняет предупреждения вида
#   invalid command name "<id>update" / "<id>check_dpi_scaling"
# от customtkinter (трекеры DPI/Appearance), которые регистрируют периодические
# after()-вызовы на корневом окне и не успевают сняться при destroy().
try:
    for _after_id in splash.tk.eval("after info").split():
        try:
            splash.after_cancel(_after_id)
        except Exception:
            pass
except Exception:
    pass
# Закрываем окно загрузки после импорта всех библиотек
splash.destroy()


def _maximize_window(win):
    """Кроссплатформенная максимизация окна tkinter/customtkinter.

    На Windows работает ``state('zoomed')``; на Linux — атрибут ``-zoomed``;
    если оба варианта недоступны, окно растягивается по размеру экрана.
    Тихо возвращает управление при любых ошибках Tk, чтобы не падать
    при недоступном WM (например, в headless-окружении).
    """
    try:
        win.state("zoomed")  # Windows
        return
    except tk.TclError:
        pass
    try:
        win.attributes("-zoomed", True)  # Linux (часть WM)
        return
    except tk.TclError:
        pass
    try:
        win.geometry(
            f"{win.winfo_screenwidth()}x{win.winfo_screenheight()}+0+0"
        )
    except tk.TclError:
        pass


def _safe_grab_set(win):
    """Безопасный ``grab_set`` с поддержкой Linux.

    На Windows ``grab_set`` срабатывает сразу после создания Toplevel.
    На Linux (X11) окно должно быть уже отрисовано WM, иначе Tk бросает
    ``TclError: grab failed: window not viewable``. Сначала пробуем
    обработать отложенные операции через ``update_idletasks``; если этого
    недостаточно, откладываем установку grab через ``after`` до момента,
    когда окно действительно станет viewable.
    """
    try:
        win.update_idletasks()
        win.grab_set()
        return
    except tk.TclError:
        pass

    def _retry():
        try:
            if not win.winfo_exists():
                return
            if win.winfo_viewable():
                win.grab_set()
            else:
                win.after(50, _retry)
        except tk.TclError:
            pass

    try:
        win.after(50, _retry)
    except tk.TclError:
        pass


# ============================================================================
# КЛАСС MESSAGE MANAGER - УПРАВЛЕНИЕ СООБЩЕНИЯМИ
# ============================================================================
class MessageManager:
    """Класс для работы с системой сообщений между учителем и учениками."""

    def __init__(self, db_path):
        self.db_path = db_path

    def get_connection(self):
        """Получение соединения с базой данных."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def send_message(self, student_id, sender_type, message_text, sender_id=None, task_image=None, reply_to_message_id=None):
        """
        Отправка сообщения.

        Args:
            student_id: ID ученика
            sender_type: 'teacher' или 'student'
            message_text: Текст сообщения
            sender_id: ID отправителя (для ученика)
            task_image: Относительный путь к изображению задания (например, "1/1_1234567.jpg")
            reply_to_message_id: ID сообщения, на которое отвечают (опционально)

        Returns:
            ID созданного сообщения
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Проверяем, существует ли колонка reply_to_message_id
        cursor.execute("PRAGMA table_info(messages)")
        columns = [column[1] for column in cursor.fetchall()]

        if 'reply_to_message_id' not in columns:
            # Добавляем колонку, если её нет
            cursor.execute("ALTER TABLE messages ADD COLUMN reply_to_message_id INTEGER")
            conn.commit()

        cursor.execute("""
            INSERT INTO messages (sender_type, sender_id, student_id, message_text, timestamp, is_read, task_image, reply_to_message_id)
            VALUES (?, ?, ?, ?, ?, 0, ?, ?)
        """, (sender_type, sender_id, student_id, message_text, timestamp, task_image, reply_to_message_id))

        conn.commit()
        message_id = cursor.lastrowid
        conn.close()

        return message_id

    def get_messages(self, student_id, limit=100):
        """
        Получение всех сообщений для ученика.

        Args:
            student_id: ID ученика
            limit: Максимальное количество сообщений

        Returns:
            Список словарей с сообщениями
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        # Проверяем, существует ли колонка reply_to_message_id
        cursor.execute("PRAGMA table_info(messages)")
        columns = [column[1] for column in cursor.fetchall()]

        if 'reply_to_message_id' in columns:
            # Получаем сообщения с информацией о цитируемом сообщении
            cursor.execute("""
                SELECT m.message_id, m.sender_type, m.sender_id, m.student_id,
                       m.message_text, m.timestamp, m.is_read, m.task_image, m.reply_to_message_id,
                       r.message_text as reply_to_text, r.sender_type as reply_to_sender_type,
                       r.task_image as reply_to_task_image
                FROM messages m
                LEFT JOIN messages r ON m.reply_to_message_id = r.message_id
                WHERE m.student_id = ?
                ORDER BY m.timestamp ASC
                LIMIT ?
            """, (student_id, limit))
        else:
            # Старый запрос без поддержки ответов
            cursor.execute("""
                SELECT message_id, sender_type, sender_id, student_id,
                       message_text, timestamp, is_read, task_image
                FROM messages
                WHERE student_id = ?
                ORDER BY timestamp ASC
                LIMIT ?
            """, (student_id, limit))

        messages = [dict(row) for row in cursor.fetchall()]
        conn.close()

        return messages

    def get_unread_count(self, student_id, for_student=True):
        """
        Получение количества непрочитанных сообщений.

        Args:
            student_id: ID ученика
            for_student: True - считать сообщения от учителя для ученика,
                        False - считать сообщения от ученика для учителя

        Returns:
            Количество непрочитанных сообщений
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        if for_student:
            # Непрочитанные сообщения от учителя для ученика
            cursor.execute("""
                SELECT COUNT(*) as count
                FROM messages
                WHERE student_id = ? AND sender_type = 'teacher' AND is_read = 0
            """, (student_id,))
        else:
            # Непрочитанные сообщения от ученика для учителя
            cursor.execute("""
                SELECT COUNT(*) as count
                FROM messages
                WHERE student_id = ? AND sender_type = 'student' AND is_read = 0
            """, (student_id,))

        result = cursor.fetchone()
        count = result['count'] if result else 0
        conn.close()

        return count

    def mark_as_read(self, message_id):
        """
        Пометить сообщение как прочитанное.

        Args:
            message_id: ID сообщения
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE messages
            SET is_read = 1
            WHERE message_id = ?
        """, (message_id,))

        conn.commit()
        conn.close()

    def mark_all_as_read(self, student_id, reader_type='student'):
        """
        Пометить все сообщения как прочитанные.

        Args:
            student_id: ID ученика
            reader_type: 'student' - ученик читает сообщения от учителя,
                        'teacher' - учитель читает сообщения от ученика
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        if reader_type == 'student':
            # Ученик читает сообщения от учителя
            cursor.execute("""
                UPDATE messages
                SET is_read = 1
                WHERE student_id = ? AND sender_type = 'teacher' AND is_read = 0
            """, (student_id,))
        else:
            # Учитель читает сообщения от ученика
            cursor.execute("""
                UPDATE messages
                SET is_read = 1
                WHERE student_id = ? AND sender_type = 'student' AND is_read = 0
            """, (student_id,))

        conn.commit()
        conn.close()

    def get_all_student_ids_with_messages(self):
        """
        Получить список всех student_id, у которых есть сообщения.

        Returns:
            list: Список student_id
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT DISTINCT student_id
            FROM messages
            ORDER BY student_id
        """)

        result = [row[0] for row in cursor.fetchall()]
        conn.close()

        return result

    def get_chat_summary(self, student_id):
        """
        Получить сводку по чату с учеником.

        Args:
            student_id: ID ученика

        Returns:
            dict: {
                'student_id': int,
                'last_message': str,
                'last_timestamp': str,
                'last_sender_type': str,
                'unread_count': int,
                'total_messages': int
            }
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        # Последнее сообщение
        cursor.execute("""
            SELECT message_text, timestamp, sender_type
            FROM messages
            WHERE student_id = ?
            ORDER BY timestamp DESC
            LIMIT 1
        """, (student_id,))

        last_msg = cursor.fetchone()

        # Количество непрочитанных от ученика
        unread_count = self.get_unread_count(student_id, for_student=False)

        # Общее количество сообщений
        cursor.execute("""
            SELECT COUNT(*) FROM messages WHERE student_id = ?
        """, (student_id,))
        total = cursor.fetchone()[0]

        conn.close()

        return {
            'student_id': student_id,
            'last_message': last_msg['message_text'] if last_msg else '',
            'last_timestamp': last_msg['timestamp'] if last_msg else '',
            'last_sender_type': last_msg['sender_type'] if last_msg else '',
            'unread_count': unread_count,
            'total_messages': total
        }

    def delete_message(self, message_id):
        """
        Удалить сообщение по ID.

        Args:
            message_id: ID сообщения для удаления
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            DELETE FROM messages
            WHERE message_id = ?
        """, (message_id,))

        conn.commit()
        conn.close()


# ============================================================================
# БАЗОВЫЙ МИКСИН ДЛЯ БЕЗОПАСНОЙ РАБОТЫ С CTkToplevel
# ============================================================================
class SafeCTkToplevelMixin:
    """Миксин для безопасной работы с CTkToplevel окнами."""

    def _init_safe_window(self):
        """Инициализация безопасного окна. Вызывать после создания self.window."""
        if not hasattr(self, '_after_ids'):
            self._after_ids = []

        # Устанавливаем обработчик закрытия окна
        if hasattr(self, 'window') and self.window:
            self.window.protocol("WM_DELETE_WINDOW", self._on_closing)

    def _safe_after(self, ms, func):
        """Безопасное планирование задачи с отслеживанием ID."""
        if hasattr(self, 'window') and self.window:
            after_id = self.window.after(ms, func)
            if hasattr(self, '_after_ids'):
                self._after_ids.append(after_id)
            return after_id
        return None

    def _safe_set_topmost(self, value):
        """Безопасная установка topmost атрибута."""
        try:
            if hasattr(self, 'window') and self.window and self.window.winfo_exists():
                self.window.attributes('-topmost', value)
        except:
            pass

    def _on_closing(self):
        """Обработчик закрытия окна."""
        # Отменяем все запланированные задачи
        if hasattr(self, '_after_ids'):
            for after_id in self._after_ids:
                try:
                    if hasattr(self, 'window') and self.window:
                        self.window.after_cancel(after_id)
                except:
                    pass
            self._after_ids.clear()

        # Уничтожаем окно
        try:
            if hasattr(self, 'window') and self.window:
                self.window.destroy()
        except:
            pass


# ============================================================================
# КЛАСС ImageViewer - ПРОСМОТР ИЗОБРАЖЕНИЙ В ПОЛНОМ РАЗМЕРЕ С РИСОВАНИЕМ
# ============================================================================
class ImageViewer(SafeCTkToplevelMixin):
    """Окно для просмотра изображения задания в полном размере с возможностью рисования."""

    def __init__(self, parent, image_path, title="Просмотр изображения"):
        self.parent = parent
        self.image_path = image_path
        self.title = title
        self.pil_image = None

        # Создаем окно
        self.window = ctk.CTkToplevel(parent)
        self.window.title(f"{title} (ЛКМ - Рисовать, ПКМ - Стереть)")
        self.window.geometry("1200x800")

        # Инициализируем безопасное окно
        self._init_safe_window()

        # Делаем окно поверх всех окон
        self.window.lift()
        self.window.attributes('-topmost', True)
        self._safe_after(100, lambda: self._safe_set_topmost(False))
        self.window.focus_force()

        self._create_widgets()
        self._load_image()

    def _create_widgets(self):
        """Создание виджетов окна."""
        # Верхняя панель
        header_frame = ctk.CTkFrame(self.window, fg_color="#0078D4", height=50, corner_radius=0)
        header_frame.pack(fill="x", side="top")
        header_frame.pack_propagate(False)

        ctk.CTkLabel(
            header_frame,
            text=self.title,
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color="white"
        ).pack(side="left", padx=20, pady=10)

        # Кнопка закрытия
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

        # Кнопка очистки рисунков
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

        # Кнопка сохранения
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

        # Canvas для изображения и рисования
        self.canvas = tk.Canvas(self.window, bg="white", highlightthickness=0, cursor="arrow")
        self.canvas.pack(fill="both", expand=True)

        # Привязываем события для рисования
        self.canvas.bind("<B1-Motion>", self._paint)
        self.canvas.bind("<B3-Motion>", self._erase)
        self.canvas.bind("<Button-3>", self._erase)

    def _load_image(self):
        """Загрузка и отображение изображения."""
        try:
            from PIL import Image, ImageTk

            # Загружаем изображение
            self.pil_image = Image.open(self.image_path)

            # Отрисовываем изображение с масштабированием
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

        # Масштабируем изображение с отступами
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

        # Удаляем старое изображение, если есть
        self.canvas.delete("image")

        # Отображаем новое изображение
        self.canvas.create_image(x_pos, y_pos, anchor="nw", image=self.photo, tags="image")

        # Сохраняем ссылку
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

            # Открываем диалог сохранения
            filename = os.path.basename(self.image_path)
            name_without_ext = os.path.splitext(filename)[0]
            save_path = filedialog.asksaveasfilename(
                defaultextension=".png",
                initialfile=f"{name_without_ext}_annotated.png",
                filetypes=[("PNG files", "*.png"), ("JPEG files", "*.jpg"), ("All files", "*.*")]
            )

            if save_path:
                # Получаем координаты canvas на экране
                x = self.canvas.winfo_rootx()
                y = self.canvas.winfo_rooty()
                w = self.canvas.winfo_width()
                h = self.canvas.winfo_height()

                # Делаем скриншот canvas
                screenshot = ImageGrab.grab(bbox=(x, y, x + w, y + h))
                screenshot.save(save_path)

                messagebox.showinfo("Успех", f"Изображение сохранено:\n{save_path}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка сохранения изображения:\n{e}")


# ============================================================================
# КЛАСС TaskImageSelector - ВЫБОР ИЗОБРАЖЕНИЯ ЗАДАНИЯ
# ============================================================================
class TaskImageSelector(SafeCTkToplevelMixin):
    """Окно для выбора изображения задания из тестов ученика."""

    def __init__(self, parent, student_id, filepath, callback, current_variant=None, active_variant_data=None):
        self.parent = parent
        self.student_id = student_id
        self.filepath = filepath
        self.callback = callback  # Функция, которая будет вызвана при выборе изображения
        self.db_path = os.path.join(filepath, "database.db")
        self.current_variant = current_variant  # Текущий вариант ученика (если задан - показываем только его)
        self.active_variant_data = active_variant_data  # Данные активного варианта (если есть)
        self.task_scores = {}  # Словарь для хранения баллов по заданиям {test_id: [score1, score2, ...]}
        self.task_student_answers = {}  # Словарь для хранения ответов учащегося {test_id: [answer1, answer2, ...]}
        self.task_correct_answers = {}  # Словарь для хранения правильных ответов {test_id: [answer1, answer2, ...]}

        # Создаем окно
        self.window = ctk.CTkToplevel(parent)
        self.window.title("Выбор изображения задания")
        self.window.geometry("1200x700")

        # Инициализируем безопасное окно
        self._init_safe_window()

        # Делаем окно поверх всех окон
        self.window.lift()
        self.window.attributes('-topmost', True)
        self._safe_after(100, lambda: self._safe_set_topmost(False))
        self.window.focus_force()

        self._create_widgets()
        self._load_tests()

    def _create_widgets(self):
        """Создание виджетов окна."""
        # Верхняя панель
        header_frame = ctk.CTkFrame(self.window, fg_color="#0078D4", height=60, corner_radius=0)
        header_frame.pack(fill="x", side="top")
        header_frame.pack_propagate(False)

        ctk.CTkLabel(
            header_frame,
            text="Выберите задание из тестов ученика",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color="white"
        ).pack(side="left", padx=20, pady=15)

        # Кнопка закрытия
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

        # Главный контейнер (горизонтальное разделение)
        main_container = ctk.CTkFrame(self.window, fg_color="white")
        main_container.pack(fill="both", expand=True)

        # ЛЕВАЯ ПАНЕЛЬ - список тестов
        left_panel = ctk.CTkFrame(main_container, fg_color="#F5F5F5", width=300)
        left_panel.pack(side="left", fill="both", padx=0, pady=0)
        left_panel.pack_propagate(False)

        ctk.CTkLabel(
            left_panel,
            text="Тесты ученика",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color="#333333"
        ).pack(padx=15, pady=15, anchor="w")

        # Scrollable список тестов
        self.tests_frame = ctk.CTkScrollableFrame(
            left_panel,
            fg_color="#F5F5F5"
        )
        self.tests_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        # ПРАВАЯ ПАНЕЛЬ - задания выбранного теста
        right_panel = ctk.CTkFrame(main_container, fg_color="white")
        right_panel.pack(side="right", fill="both", expand=True, padx=0, pady=0)

        self.tasks_label = ctk.CTkLabel(
            right_panel,
            text="Выберите тест слева",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color="#333333"
        )
        self.tasks_label.pack(padx=15, pady=15, anchor="w")

        # Scrollable список заданий
        self.tasks_frame = ctk.CTkScrollableFrame(
            right_panel,
            fg_color="white"
        )
        self.tasks_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    def _load_tests(self):
        """Загрузка списка тестов ученика из statistic.txt."""
        # Если есть данные активного варианта - показываем их сразу
        if self.active_variant_data:
            self._show_active_variant()
            return

        try:
            # Загружаем тесты из statistic.txt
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

            # Если задан current_variant - сразу показываем задания
            if self.current_variant and len(tests) > 0:
                self._show_test_tasks(tests[0])
            else:
                # Отображаем тесты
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
            # Получаем информацию об ученике из кэша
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

            # Читаем statistic.txt
            with open(statistic_path, "r", encoding="cp1251", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue

                    parts = line.split("|")
                    if len(parts) < 49:
                        continue

                    # Проверяем, что это тест нашего ученика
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

                        # Если задан current_variant, фильтруем
                        if self.current_variant and variant_number != str(self.current_variant):
                            continue

                        # Создаем объект теста в формате, совместимом с БД
                        test_dict = {
                            'test_id': variant_number,  # Используем номер варианта как ID
                            'variant_number': variant_number,
                            'test_date': test_date,
                        }

                        # Добавляем файлы заданий (индексы 7-16)
                        for i in range(10):
                            task_file = parts[7 + i].strip() if len(parts) > 7 + i else ""
                            test_dict[f'task_file_{i + 1}'] = task_file

                        # Добавляем ответы учащегося (индексы 17-26)
                        student_answers = []
                        for i in range(10):
                            answer_str = parts[17 + i].strip() if len(parts) > 17 + i else ""
                            student_answers.append(answer_str)

                        # Добавляем баллы по заданиям (индексы 27-36)
                        scores = []
                        for i in range(10):
                            score_str = parts[27 + i].strip() if len(parts) > 27 + i else "1"
                            try:
                                score = int(score_str)
                            except ValueError:
                                score = 1
                            scores.append(score)

                        # Сохраняем баллы и ответы учащегося
                        self.task_scores[variant_number] = scores

                        # Сохраняем ответы учащегося в словарь
                        if not hasattr(self, 'task_student_answers'):
                            self.task_student_answers = {}
                        self.task_student_answers[variant_number] = student_answers

                        tests.append(test_dict)

            # Сортируем по дате (новые сверху)
            tests.sort(key=lambda x: x['test_date'], reverse=True)

            # Если задан current_variant, берем только первый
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
            # Загружаем правильные ответы из зашифрованного файла
            answers_dict = {}
            lines = utils.load_encrypted(filename, key)
            for line in lines:
                parts = line.strip().split()
                if len(parts) >= 2:
                    answers_dict[parts[0]] = parts[1].lower()

            # Получаем правильные ответы для каждого задания
            for i in range(1, 11):
                task_file = test.get(f'task_file_{i}', '')
                if task_file:
                    correct_answer = answers_dict.get(task_file, '')
                    correct_answers.append(correct_answer)
                else:
                    correct_answers.append('')

            # Сохраняем правильные ответы
            test_id = test['test_id']
            self.task_correct_answers[test_id] = correct_answers

        except Exception as e:
            print(f"Ошибка загрузки правильных ответов: {e}")
            import traceback
            traceback.print_exc()
            # В случае ошибки возвращаем пустой список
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

        # Информация о тесте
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

        # Кнопка выбора теста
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
        # Очищаем правую панель
        for widget in self.tasks_frame.winfo_children():
            widget.destroy()

        # Обновляем заголовок
        self.tasks_label.configure(text=f"Задания варианта {test['variant_number']}")

        # Получаем баллы для этого теста
        test_id = test['test_id']
        scores = self.task_scores.get(test_id, [0] * 10)

        # Получаем ответы учащегося
        student_answers = self.task_student_answers.get(test_id, [''] * 10)

        # Загружаем правильные ответы
        correct_answers = self._load_correct_answers_for_test(test)

        # Отображаем 10 заданий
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

        # Определяем цвет рамки в зависимости от правильности выполнения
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

        # Контейнер для содержимого
        content_frame = ctk.CTkFrame(task_frame, fg_color="transparent")
        content_frame.pack(fill="x", padx=10, pady=10)

        # Левая часть - информация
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

        # Отображение ответа учащегося
        if student_answer:
            answer_color = "#FF0000" if task_score == 0 else "#28A745"
            ctk.CTkLabel(
                info_frame,
                text=f"Ответ учащегося: {student_answer}",
                font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                text_color=answer_color
            ).pack(anchor="w", pady=(5, 0))

        # Отображение правильного ответа
        if correct_answer:
            ctk.CTkLabel(
                info_frame,
                text=f"Правильный ответ: {correct_answer}",
                font=ctk.CTkFont(family="Segoe UI", size=11),
                text_color="#0078D4"
            ).pack(anchor="w", pady=(2, 0))

        # Кнопка выбора под информацией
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

        # Правая часть - увеличенная миниатюра
        right_frame = ctk.CTkFrame(content_frame, fg_color="transparent")
        right_frame.pack(side="right", padx=(20, 0))

        # Пытаемся загрузить миниатюру
        try:
            image_path = os.path.join(self.filepath, str(task_number), task_file)
            if os.path.exists(image_path):
                img = Image.open(image_path)
                # Увеличиваем размер превью до 750x750 (в 2.5 раза больше чем 300x300)
                img.thumbnail((750, 750), Image.Resampling.LANCZOS)

                # Фрейм для сохранения ссылки на изображение
                img_container = ctk.CTkFrame(right_frame, fg_color="white", corner_radius=8)
                img_container.pack()

                # Canvas для миниатюры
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

                # КРИТИЧЕСКИ ВАЖНО: Создаем PhotoImage с привязкой к окну
                photo = ImageTk.PhotoImage(img, master=self.window)

                canvas.create_image(img.width // 2, img.height // 2, image=photo)

                # Сохраняем ссылки на изображение
                canvas.image = photo
                img_container._photo = photo
                task_frame._photo = photo

                # Клик на изображение тоже выбирает задание
                canvas.bind("<Button-1>", lambda e: self._select_task(task_number, task_file))

        except Exception as e:
            print(f"Ошибка загрузки миниатюры: {e}")
            import traceback
            traceback.print_exc()

    def _show_active_variant(self):
        """Показать задания из активного варианта (который еще не сохранен в БД)."""
        # Обновляем заголовок
        variant_number = self.active_variant_data.get('variant', 'Текущий')
        self.tasks_label.configure(text=f"Задания варианта {variant_number} (активный)")

        # Получаем список изображений из active_variant_data
        images = self.active_variant_data.get('images', [])

        # Получаем баллы по заданиям (если есть)
        scores = self.active_variant_data.get('scores', [1] * 10)

        # Получаем ответы учащегося (если есть)
        student_answers = self.active_variant_data.get('answers', [''] * 10)

        if not images:
            ctk.CTkLabel(
                self.tasks_frame,
                text="В активном варианте нет заданий",
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color="#999999"
            ).pack(pady=20)
            return

        # Загружаем правильные ответы для активного варианта
        try:
            answers_dict = {}
            lines = utils.load_encrypted(filename, key)
            for line in lines:
                parts = line.strip().split()
                if len(parts) >= 2:
                    answers_dict[parts[0]] = parts[1].lower()
        except:
            answers_dict = {}

        # Отображаем задания
        for i, image_path in enumerate(images, start=1):
            if image_path:
                # image_path уже в формате "1/1_12345.jpg"
                task_file = os.path.basename(image_path)
                task_score = scores[i - 1] if i - 1 < len(scores) else 1
                student_answer = student_answers[i - 1] if i - 1 < len(student_answers) else ''
                correct_answer = answers_dict.get(task_file, '')
                self._create_task_item(i, task_file, task_score, student_answer, correct_answer)

    def _select_task(self, task_number, task_file):
        """Выбор задания и закрытие окна."""
        # Формируем относительный путь
        relative_path = f"{task_number}/{task_file}"

        # Вызываем callback с выбранным путем
        self.callback(relative_path)

        # Закрываем окно
        self._on_closing()


# locale.setlocale(locale.LC_ALL, "ru_RU.UTF8")

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")
ctk.DrawEngine.preferred_drawing_method = "polygon_shapes"

# Disable widget scaling to avoid float dimension issues on Windows
try:
    ctk.set_widget_scaling(1.0)
    ctk.set_window_scaling(1.0)
except:
    pass

# ============================================================================
# MAPS - КАРТЫ СИМВОЛОВ (ДЛЯ ЛИНУКС)
# ============================================================================
CYRILLIC_KEYSYM_TO_CHAR = {
    "Cyrillic_a": "а",
    "Cyrillic_be": "б",
    "Cyrillic_ve": "в",
    "Cyrillic_ghe": "г",
    "Cyrillic_de": "д",
    "Cyrillic_ie": "е",
    "Cyrillic_zhe": "ж",
    "Cyrillic_ze": "з",
    "Cyrillic_i": "и",
    "Cyrillic_i_short": "й",
    "Cyrillic_ka": "к",
    "Cyrillic_el": "л",
    "Cyrillic_em": "м",
    "Cyrillic_en": "н",
    "Cyrillic_o": "о",
    "Cyrillic_pe": "п",
    "Cyrillic_er": "р",
    "Cyrillic_es": "с",
    "Cyrillic_te": "т",
    "Cyrillic_u": "у",
    "Cyrillic_ef": "ф",
    "Cyrillic_ha": "х",
    "Cyrillic_tse": "ц",
    "Cyrillic_che": "ч",
    "Cyrillic_sha": "ш",
    "Cyrillic_shcha": "щ",
    "Cyrillic_hardsign": "ъ",
    "Cyrillic_yeru": "ы",
    "Cyrillic_softsign": "ь",
    "Cyrillic_e": "э",
    "Cyrillic_yu": "ю",
    "Cyrillic_ya": "я",
    "Cyrillic_IO": "Ё",
    "Cyrillic_A": "А",
    "Cyrillic_BE": "Б",
    "Cyrillic_VE": "В",
    "Cyrillic_GHE": "Г",
    "Cyrillic_DE": "Д",
    "Cyrillic_IE": "Е",
    "Cyrillic_ZHE": "Ж",
    "Cyrillic_ZE": "З",
    "Cyrillic_I": "И",
    "Cyrillic_I_SHORT": "Й",
    "Cyrillic_KA": "К",
    "Cyrillic_EL": "Л",
    "Cyrillic_EM": "М",
    "Cyrillic_EN": "Н",
    "Cyrillic_O": "О",
    "Cyrillic_PE": "П",
    "Cyrillic_ER": "Р",
    "Cyrillic_ES": "С",
    "Cyrillic_TE": "Т",
    "Cyrillic_U": "У",
    "Cyrillic_EF": "Ф",
    "Cyrillic_HA": "Х",
    "Cyrillic_TSE": "Ц",
    "Cyrillic_CHE": "Ч",
    "Cyrillic_SHA": "Ш",
    "Cyrillic_SHCHA": "Щ",
    "Cyrillic_HARDSIGN": "Ъ",
    "Cyrillic_YERU": "Ы",
    "Cyrillic_SOFTSIGN": "Ь",
    "Cyrillic_E": "Э",
    "Cyrillic_YU": "Ю",
    "Cyrillic_YA": "Я",
}


# ============================================================================
# КЛАСС THEME - ЦЕНТРАЛИЗАЦИЯ СТИЛЕЙ
# ============================================================================
class Theme:
    """
    Централизация настроек стиля (шрифты и цвета) для кросс-платформенности.
    """

    IS_LINUX = sys.platform.startswith("linux")

    FONT_FAMILY_UI = "Segoe UI" if IS_LINUX else "Arial"
    FONT_FAMILY_MONO = "Segoe UI" if IS_LINUX else "Arial"

    # Базовые размеры шрифтов (будут масштабироваться)
    BASE_FONT_SMALL = 9
    BASE_FONT_NORMAL = 11
    BASE_FONT_LARGE = 14
    BASE_FONT_XLARGE = 18
    BASE_FONT_XXLARGE = 42

    FONT_SMALL = (FONT_FAMILY_UI, 9)
    FONT_SMALL_BOLD = (FONT_FAMILY_UI, 9)
    FONT_NORMAL = (FONT_FAMILY_UI, 11)
    FONT_NORMAL_BOLD = (FONT_FAMILY_UI, 11)

    FONT_LARGE = (FONT_FAMILY_UI, 14)
    FONT_XLARGE = (FONT_FAMILY_UI, 18)
    FONT_XXLARGE = (FONT_FAMILY_UI, 42)

    # Цвета
    BG_COLOR = "#f8fafc"
    LEFT_PANEL_COLOR = "#3a3a3a"
    BUTTON_ACTIVE_COLOR = "#3EB489"
    SUCCESS_COLOR = "#10b981"
    ERROR_COLOR = "#ef4444"

    # CTkFont кэш (инициализируется при первом обращении)
    _ctk_fonts_initialized = False
    CTK_SMALL = None
    CTK_SMALL_BOLD = None
    CTK_NORMAL = None
    CTK_NORMAL_BOLD = None
    CTK_LARGE = None
    CTK_XLARGE = None
    CTK_XXLARGE = None

    @classmethod
    def ensure_ctk_fonts(cls):
        """Инициализирует CTkFont при первом обращении (требует Tk root)."""
        if cls._ctk_fonts_initialized:
            return

        # Используем масштабированные размеры шрифтов
        cls.CTK_SMALL = ctk.CTkFont(family=cls.FONT_FAMILY_UI, size=scale_font_size(cls.BASE_FONT_SMALL))
        cls.CTK_SMALL_BOLD = ctk.CTkFont(
            family=cls.FONT_FAMILY_UI, size=scale_font_size(cls.BASE_FONT_SMALL), weight="bold"
        )
        cls.CTK_NORMAL = ctk.CTkFont(family=cls.FONT_FAMILY_UI, size=scale_font_size(cls.BASE_FONT_NORMAL))
        cls.CTK_NORMAL_BOLD = ctk.CTkFont(
            family=cls.FONT_FAMILY_UI, size=scale_font_size(cls.BASE_FONT_NORMAL), weight="bold"
        )
        cls.CTK_LARGE = ctk.CTkFont(family=cls.FONT_FAMILY_UI, size=scale_font_size(cls.BASE_FONT_LARGE), weight="bold")
        cls.CTK_XLARGE = ctk.CTkFont(family=cls.FONT_FAMILY_UI, size=scale_font_size(cls.BASE_FONT_XLARGE), weight="bold")
        cls.CTK_XXLARGE = ctk.CTkFont(family=cls.FONT_FAMILY_UI, size=scale_font_size(24), weight="bold")
        cls._ctk_fonts_initialized = True


# ============================================================================
# ФУНКЦИЯ МАСШТАБИРОВАНИЯ ШРИФТОВ
# ============================================================================
def scale_font_size(base_size):
    """
    Масштабирует размер шрифта на основе глобального коэффициента масштабирования.

    Args:
        base_size: Базовый размер шрифта

    Returns:
        Масштабированный размер шрифта (целое число)
    """
    global SCALE_FACTOR
    return int(base_size * SCALE_FACTOR)


def configure_matplotlib_fonts():
    """
    Настраивает глобальные параметры шрифтов для matplotlib с учетом масштабирования.
    Вызывается один раз при инициализации приложения.
    """
    global SCALE_FACTOR

    # Устанавливаем масштабированные размеры шрифтов для matplotlib
    plt.rcParams['font.size'] = scale_font_size(10)
    plt.rcParams['axes.titlesize'] = scale_font_size(12)
    plt.rcParams['axes.labelsize'] = scale_font_size(10)
    plt.rcParams['xtick.labelsize'] = scale_font_size(9)
    plt.rcParams['ytick.labelsize'] = scale_font_size(9)
    plt.rcParams['legend.fontsize'] = scale_font_size(9)
    plt.rcParams['figure.titlesize'] = scale_font_size(14)


# ============================================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ДЛЯ КИРИЛЛИЦЫ НА LINUX
# ============================================================================
def fix_cyrillic_input(widget):
    """
    Добавляет обработчик для корректного ввода кириллицы в ctk.CTkEntry на Linux.
    """
    if not Theme.IS_LINUX:
        return

    def _on_key_press(event):
        utils.filelog(
            f"Key press char: {event.char!r} | Keycode: {event.keycode} | Keysym: {event.keysym!r}"
        )
        char_to_insert = None

        if event.char and event.char.isprintable():
            char_to_insert = event.char
        elif event.keysym in CYRILLIC_KEYSYM_TO_CHAR:
            char_to_insert = CYRILLIC_KEYSYM_TO_CHAR[event.keysym]

        if char_to_insert:
            event.widget.insert(tk.INSERT, char_to_insert)
            return "break"  # Предотвращаем стандартную обработку

    widget.bind("<KeyPress>", _on_key_press)


# ============================================================================
# ПРОВЕРКА ОДНОГО ЭКЗЕМПЛЯРА
# ============================================================================
if sys.platform == "win32":
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "OGE.MATH.SYSTEM.1.0"
        )
    except Exception:
        pass

_mutex = None


def _check_single_instance():
    """Проверка, что программа запущена в одном экземпляре."""
    global _mutex
    if sys.platform == "win32":
        try:
            _mutex = ctypes.windll.kernel32.CreateMutexW(
                None, False, "Global\\OGE_MATH_MUTEX"
            )
            last_error = ctypes.windll.kernel32.GetLastError()
            if last_error == 183:
                messagebox.showwarning("Внимание", "Программа уже запущена.")
                sys.exit(0)
        except Exception:
            pass


_check_single_instance()


# ============================================================================
# КЛАСС UTILS - УТИЛИТНЫЕ ФУНКЦИИ
# ============================================================================
class Utils:
    """Класс утилитных функций для OfflineOGE."""

    def __init__(self, filepath):
        self.filepath = filepath

    def filelog(self, messagelog):
        """Запись события в лог-файл."""
        computer_name = os.environ.get(
            "COMPUTERNAME", os.uname().nodename if hasattr(os, "uname") else "unknown"
        )
        hostname = socket.gethostname()
        try:
            ip_address = socket.gethostbyname(hostname)
        except socket.gaierror:
            ip_address = "Не удалось определить IP-адрес"
        try:
            username = getpass.getuser()
        except Exception:
            username = "unknown"
        current_time = datetime.now()
        log_message = (
            f"{current_time}: Действие — {messagelog}, "
            f"Имя компьютера — {computer_name}, Сетевое имя — {hostname}, "
            f"IP-адрес — {ip_address}, Учетная запись — {username}\n"
        )
        with open(self.filepath + "/log.txt", "a", encoding="utf-8") as log_file:
            log_file.write(log_message)

    def oshibki(self, kartinka):
        """Запись ошибки в лог-файл."""
        with open(self.filepath + "/oshibki.txt", "a") as log_file:
            log_file.write(kartinka)

    def load_encrypted(self, filename, k_key):
        """Читает файл, расшифровывает в памяти и возвращает список строк."""
        try:
            f = Fernet(k_key)
            with open(filename, "rb") as file:
                encrypted_data = file.read()
            decrypted_text = f.decrypt(encrypted_data).decode("cp1251")
            return decrypted_text.splitlines(keepends=True)
        except Exception as e:
            print(f"Ошибка чтения файла {filename}: {e}")
            return []

    def save_encrypted(self, filename, k_key, lines):
        """Шифрует список строк и сохраняет в файл."""
        try:
            f = Fernet(k_key)
            text_data = "".join(lines)
            encrypted_data = f.encrypt(text_data.encode("cp1251"))
            with open(filename, "wb") as file:
                file.write(encrypted_data)
        except Exception as e:
            print(f"Ошибка записи файла {filename}: {e}")

    def open_image(self, image_path):
        """Открывает изображение с помощью стандартного приложения."""
        if os.path.isfile(image_path):
            webbrowser.open(image_path)
        else:
            print("Файл не найден")

    def load_sessions(self):
        """Загрузка сессий учеников."""
        session_file = self.filepath + "/active_sessions.json"
        if not os.path.exists(session_file):
            return {}
        try:
            with open(session_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return {}

    def save_sessions(self, data):
        """Сохранение сессий учеников."""
        session_file = self.filepath + "/active_sessions.json"
        with open(session_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)

    def delete_student_session(self, student_key):
        """Удаление сессии ученика."""
        sessions = self.load_sessions()
        if student_key in sessions:
            del sessions[student_key]
            self.save_sessions(sessions)

    def load_class_list(self):
        """Загрузка списка классов из файла учеников."""
        try:
            with open(self.filepath + "/ucheniki.txt", "r", encoding="cp1251") as file:
                lines = file.readlines()
                classes = set()
                for line in lines:
                    parts = line.strip().split()
                    if len(parts) > 0:
                        classes.add(parts[0])
                return sorted(list(classes))
        except FileNotFoundError:
            return ["Нет данных"]

    @staticmethod
    def calculate_grade(total_score):
        """Расчёт оценки по баллам."""
        if total_score >= 9:
            return 5
        elif total_score >= 6:
            return 4
        elif total_score >= 4:
            return 3
        else:
            return 2

    def load_student_data(self):
        """Загрузка данных об учениках."""
        try:
            with open(self.filepath + "/ucheniki.txt", "r", encoding="cp1251") as file:
                return [line.strip().split() for line in file if line.strip()]
        except FileNotFoundError:
            return []

    def pere_stat(self):
        """Пересчёт среднего балла учеников."""

        def read_file(filename):
            with open(filename, "r", encoding="cp1251") as file:
                return file.readlines()

        def write_to_file(filename, data):
            with open(filename, "w", encoding="cp1251") as file:
                for line in data:
                    file.write(line)

        ucheniki_data = read_file(self.filepath + "/ucheniki.txt")
        ucheniki_dict = {}
        for line in ucheniki_data:
            fields = line.strip().split("\t")
            if len(fields) >= 5:
                key = f"{fields[0].strip()} {fields[1].strip()} {fields[2].strip()} {fields[3].strip()}"
                ucheniki_dict[key] = {"line": line, "sum": 0, "count": 0}

        statistic_data = read_file(self.filepath + "/variant/statistic.txt")
        for stat_line in statistic_data:
            fields = stat_line.strip().split("|")
            if len(fields) >= 49:
                student_key = f"{fields[3].strip()} {fields[4].strip()} {fields[5].strip()} {fields[6].strip()}"
                try:
                    mark = float(fields[48])
                    if student_key in ucheniki_dict:
                        ucheniki_dict[student_key]["sum"] += mark
                        ucheniki_dict[student_key]["count"] += 1
                except ValueError:
                    pass

        updated_lines = []
        for key, value in ucheniki_dict.items():
            original_line = value["line"].strip().split("\t")
            avg_mark = (
                round(value["sum"] / value["count"], 2) if value["count"] > 0 else 3.0
            )
            original_line[4] = str(avg_mark)
            updated_lines.append("\t".join(original_line) + "\n")

        write_to_file(self.filepath + "/ucheniki.txt", updated_lines)

    def update_uchenik_progress(self):
        """Обновление прогресса учеников (уровень)."""
        filename = self.filepath + "/ucheniki.txt"
        lock_filename = self.filepath + "/ucheniki.lock"
        backup_filename = filename + ".bak"

        if os.path.exists(lock_filename):
            print("Файл занят другим процессом!")
            return

        try:
            with open(lock_filename, "w") as lock:
                lock.write("LOCKED")
        except OSError:
            return

        try:
            if os.path.exists(filename) and os.path.getsize(filename) == 0:
                if (
                    os.path.exists(backup_filename)
                    and os.path.getsize(backup_filename) > 0
                ):
                    shutil.copy(backup_filename, filename)
                else:
                    return

            updated_lines = []
            if os.path.exists(filename):
                with open(filename, "r", encoding="cp1251") as file:
                    for line in file:
                        line_clean = line.strip()
                        if not line_clean:
                            continue
                        parts = line_clean.split("\t")
                        if len(parts) < 6:
                            updated_lines.append(line_clean)
                            continue
                        try:
                            average_score = float(parts[4])
                            level = (
                                0
                                if average_score <= 4
                                else (1 if average_score <= 4.5 else 2)
                            )
                            parts[5] = str(level)
                            updated_lines.append("\t".join(parts))
                        except ValueError:
                            updated_lines.append(line_clean)

            if updated_lines:
                if os.path.exists(filename):
                    shutil.copy(filename, backup_filename)
                with open(filename, "w", encoding="cp1251") as file:
                    for line in updated_lines:
                        file.write(line + "\n")
        except Exception as e:
            print(f"Ошибка при обновлении: {e}")
        finally:
            if os.path.exists(lock_filename):
                os.remove(lock_filename)

    def get_classes_from_statistic(self):
        """Получение списка классов из файла статистики."""
        classes = set()
        filename = self.filepath + "/variant/statistic.txt"
        try:
            with open(filename, "r", encoding="cp1251", errors="ignore") as f:
                for line in f:
                    if line.strip().startswith("#"):
                        continue
                    parts = [p.strip() for p in line.strip().split("|")]
                    if len(parts) >= 4:
                        classes.add(parts[3])
            return sorted(list(classes))
        except:
            return []

    @staticmethod
    def create_scrollable_canvas(parent, vertical_only=True):
        """Создаёт Canvas с прокруткой для использования в разных местах."""
        canvas = tk.Canvas(parent, highlightthickness=0)
        if vertical_only:
            scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
            scrollbar.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)
            canvas.configure(yscrollcommand=scrollbar.set)
        else:
            v_scroll = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
            h_scroll = ttk.Scrollbar(parent, orient="horizontal", command=canvas.xview)
            v_scroll.pack(side="right", fill="y")
            h_scroll.pack(side="bottom", fill="x")
            canvas.pack(side="left", fill="both", expand=True)
            canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)
        canvas.bind("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
        canvas.bind("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))

        return canvas

    @staticmethod
    def setup_treeview_style(style=None):
        """Настраивает стиль Stats.Treeview (общий для всей программы)."""
        if style is None:
            style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Stats.Treeview",
            background="white",
            fieldbackground="white",
            foreground="black",
            rowheight=25,
            font=Theme.FONT_NORMAL,
        )
        style.configure(
            "Stats.Treeview.Heading",
            background="#4a90e2",
            foreground="white",
            font=Theme.FONT_NORMAL_BOLD,
        )
        style.map("Stats.Treeview", background=[("selected", "#357abd")])
        return style


# Глобальный экземпляр Utils
utils = Utils(filepath)


# ============================================================================
# КЛАСС DATA MANAGER - УПРАВЛЕНИЕ ДАННЫМИ
# ============================================================================
class DataManager:
    """Класс для централизованной загрузки и кэширования данных."""

    def __init__(self, base_path):
        self.base_path = base_path
        self._students_df = None
        self._stats_df = None

    def get_students(self, force_reload=False):
        """Загружает ucheniki.txt в DataFrame и кэширует результат."""
        if self._students_df is None or force_reload:
            try:
                file_path = os.path.join(self.base_path, "ucheniki.txt")
                self._students_df = pd.read_csv(
                    file_path,
                    sep="\t",
                    names=[
                        "Класс",
                        "Фамилия",
                        "Имя",
                        "Отчество",
                        "Средний балл",
                        "Уровень",
                    ],
                    encoding="cp1251",
                    on_bad_lines="skip",
                )
            except FileNotFoundError:
                print("Файл ucheniki.txt не найден. Возвращен пустой DataFrame.")
                self._students_df = pd.DataFrame(
                    columns=[
                        "Класс",
                        "Фамилия",
                        "Имя",
                        "Отчество",
                        "Средний балл",
                        "Уровень",
                    ]
                )
            except Exception as e:
                print(f"Ошибка при чтении ucheniki.txt: {e}")
                self._students_df = pd.DataFrame(
                    columns=[
                        "Класс",
                        "Фамилия",
                        "Имя",
                        "Отчество",
                        "Средний балл",
                        "Уровень",
                    ]
                )
        return self._students_df

    def get_statistics(self, force_reload=False):
        """Загружает statistic.txt в DataFrame и кэширует результат."""
        if self._stats_df is None or force_reload:
            try:
                file_path = os.path.join(self.base_path, "variant", "statistic.txt")
                # Определяем количество колонок по первой строке, если возможно
                with open(file_path, "r", encoding="cp1251") as f:
                    first_line = f.readline()
                    num_columns = len(first_line.split("|"))

                self._stats_df = pd.read_csv(
                    file_path,
                    sep="|",
                    header=None,
                    names=[f"col_{i}" for i in range(num_columns)],
                    encoding="cp1251",
                    on_bad_lines="skip",
                )
            except FileNotFoundError:
                print("Файл statistic.txt не найден. Возвращен пустой DataFrame.")
                self._stats_df = pd.DataFrame()
            except Exception as e:
                print(f"Ошибка при чтении statistic.txt: {e}")
                self._stats_df = pd.DataFrame()
        return self._stats_df


# Глобальный экземпляр DataManager
data_manager = DataManager(filepath)

# ============================================================================
# ФУНКЦИИ БЛОКИРОВКИ ИНТЕРНЕТА
# ============================================================================
def block_internet():
    """Блокирует интернет через Windows Firewall, оставляя локальную сеть.

    На не-Windows системах функция корректно завершается без ошибки —
    блокировка через ``netsh`` доступна только в Windows.
    """
    try:
        # Проверяем, нужна ли блокировка
        internet_path = os.path.join(filepath, "internet.txt")
        if os.path.exists(internet_path):
            with open(internet_path, "r", encoding="utf-8") as f:
                value = f.read().strip()
                if value != '1':
                    return  # Контроль отключен
        else:
            return  # Файл не найден, контроль отключен

        if sys.platform != "win32":
            # netsh — Windows-only утилита; на других ОС просто пропускаем.
            try:
                utils.filelog(
                    "Блокировка интернета пропущена: поддерживается только на Windows"
                )
            except Exception:
                pass
            return

        # Блокируем весь исходящий трафик
        subprocess.run([
            'netsh', 'advfirewall', 'firewall', 'add', 'rule',
            'name=OGE_BlockInternet',
            'dir=out',
            'action=block',
            'remoteip=0.0.0.0-255.255.255.255'
        ], check=False, capture_output=True)

        # Разрешаем локальную сеть (частные диапазоны IP)
        subprocess.run([
            'netsh', 'advfirewall', 'firewall', 'add', 'rule',
            'name=OGE_AllowLAN',
            'dir=out',
            'action=allow',
            'remoteip=192.168.0.0/16,10.0.0.0/8,172.16.0.0/12,127.0.0.1'
        ], check=False, capture_output=True)

        utils.filelog("Интернет заблокирован (локальная сеть разрешена)")
    except Exception as e:
        print(f"Ошибка блокировки интернета: {e}")


def unblock_internet():
    """Снимает блокировку интернета.

    На не-Windows системах функция корректно завершается без ошибки —
    снятие блокировки через ``netsh`` доступно только в Windows.
    """
    try:
        if sys.platform != "win32":
            return

        # Удаляем правила блокировки
        subprocess.run([
            'netsh', 'advfirewall', 'firewall', 'delete', 'rule',
            'name=OGE_BlockInternet'
        ], check=False, capture_output=True)

        subprocess.run([
            'netsh', 'advfirewall', 'firewall', 'delete', 'rule',
            'name=OGE_AllowLAN'
        ], check=False, capture_output=True)

        utils.filelog("Блокировка интернета снята")
    except Exception as e:
        print(f"Ошибка снятия блокировки интернета: {e}")


# ============================================================================
# ГЛОБАЛЬНЫЕ ПЕРЕМЕННЫЕ ДЛЯ РАБОТЫ ПРОГРАММЫ
# ============================================================================
# Переменные для шифрования
key = open(filepath + "/key.key", "rb").read()
filename = filepath + "/otvety/Otvet.txt"

# Переменные для тестирования
max_tasks = 10
task_elapsed_time = {}
task_start_times = {}
active_task = None
start_time = None
theory_used_tasks = set()
skills_updated_flag = False

# Переменные для UI
current_image = None
draft_image_label = None
chernovik = None
canvas = None

# Переменные для работы с учениками
students_data = []
selected_student_fio = ""
class_var = None
surname_var = None
name_var = None
patronymic_var = None
surname_combobox = None
name_combobox = None
patronymic_combobox = None
class_combobox = None

# Переменные для статистики
s = None
time_prohojdenye = None
total_score = None
grade = None
total_spent_before = 0

# Переменные для генерации вариантов
selected_student = None
selected_class_for_test = None

# Переменные для окон
nachalo = None
edited = False

# Глобальная переменная для коэффициента масштабирования
SCALE_FACTOR = 1.0


# ============================================================================
# БАЗОВЫЙ КЛАСС ДЛЯ ОКОН
# ============================================================================
class BaseWindow:
    """Базовый класс для всех окон приложения."""

    def __init__(self, title="Окно", geometry=None, parent=None, toplevel=True):
        self.parent = parent
        self.filepath = filepath
        self.utils = utils
        if toplevel:
            self.window = Toplevel(parent) if parent else Tk()
        else:
            self.window = Tk()
        self.window.title(title)
        if geometry:
            self.window.geometry(geometry)

    def center_window(self, width=None, height=None):
        """Центрирование окна на экране."""
        self.window.update_idletasks()
        width = width or self.window.winfo_width()
        height = height or self.window.winfo_height()
        x = (self.window.winfo_screenwidth() // 2) - (width // 2)
        y = (self.window.winfo_screenheight() // 2) - (height // 2)
        self.window.geometry(f"{width}x{height}+{x}+{y}")

    def destroy(self):
        """Закрытие окна."""
        self.window.destroy()


# ============================================================================
# ОКНО ЧАТА ДЛЯ УЧЕНИКА
# ============================================================================
class StudentChatWindow(SafeCTkToplevelMixin):
    """Окно чата ученика с учителем (Telegram-стиль)."""

    def __init__(self, parent, student_id, student_info, filepath):
        self.parent = parent
        self.student_id = student_id
        self.student_info = student_info
        self.filepath = filepath
        self.db_path = os.path.join(filepath, "database.db")
        self.msg_manager = MessageManager(self.db_path)
        self.loaded_message_ids = set()  # ID уже загруженных сообщений
        self.selected_task_image = None  # Выбранное изображение задания для прикрепления
        self.current_variant = None  # Текущий вариант ученика
        self.image_references = []  # Список для хранения ссылок на изображения
        self.reply_to_message = None  # Сообщение, на которое отвечаем

        # Получаем текущий вариант ученика
        self._load_current_variant()

        # Создаем окно
        self.window = ctk.CTkToplevel(parent)
        self.window.title("Чат с учителем")

        # Открываем на весь экран
        screen_width = self.window.winfo_screenwidth()
        screen_height = self.window.winfo_screenheight()
        self.window.geometry(f"{screen_width}x{screen_height}+0+0")
        _maximize_window(self.window)
        self.window.minsize(600, 500)

        # Инициализируем безопасное окно
        self._init_safe_window()

        # Делаем окно поверх всех окон
        self.window.lift()
        self.window.attributes('-topmost', True)
        self._safe_after(100, lambda: self._safe_set_topmost(False))
        self.window.focus_force()

        # Помечаем все сообщения от учителя как прочитанные
        self.msg_manager.mark_all_as_read(student_id, reader_type='student')

        self._create_widgets()
        self._load_messages()

        # Автообновление каждые 5 секунд
        self._schedule_auto_refresh()

    def _load_current_variant(self):
        """Загрузка текущего варианта ученика из saved_data."""
        try:
            # Ищем файл saved_data для ученика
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
        # Верхняя панель (заголовок)
        header_frame = ctk.CTkFrame(self.window, fg_color="#0078D4", height=60, corner_radius=0)
        header_frame.pack(fill="x", side="top")
        header_frame.pack_propagate(False)

        ctk.CTkLabel(
            header_frame,
            text="Чат с учителем",
            font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
            text_color="white"
        ).pack(side="left", padx=20, pady=15)

        # Кнопка закрытия
        close_btn = ctk.CTkButton(
            header_frame,
            text="✕",
            width=40,
            height=40,
            fg_color="transparent",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(size=20),
            command=self.window.destroy
        )
        close_btn.pack(side="right", padx=10, pady=10)

        # Кнопка обновления
        refresh_btn = ctk.CTkButton(
            header_frame,
            text="⟳",
            width=40,
            height=40,
            fg_color="transparent",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(size=20),
            command=self._load_messages
        )
        refresh_btn.pack(side="right", padx=5, pady=10)

        # Область сообщений (scrollable) - занимает большую часть экрана
        self.messages_frame = ctk.CTkScrollableFrame(
            self.window,
            fg_color="#F5F5F5",
            corner_radius=0
        )
        self.messages_frame.pack(fill="both", expand=True, padx=0, pady=0)

        # Нижняя панель (ввод сообщения) - фиксированная высота
        input_frame = ctk.CTkFrame(self.window, fg_color="white", corner_radius=0, height=150)
        input_frame.pack(fill="x", side="bottom", padx=0, pady=0)
        input_frame.pack_propagate(False)

        # Контейнер для отображения цитируемого сообщения - очень компактный
        self.reply_preview_frame = ctk.CTkFrame(input_frame, fg_color="transparent", height=40)
        self.reply_preview_frame.pack(fill="x", padx=15, pady=(5, 0))
        self.reply_preview_frame.pack_propagate(False)

        # Контейнер для превью прикрепленного изображения - компактный
        self.attachment_frame = ctk.CTkFrame(input_frame, fg_color="transparent", height=40)
        self.attachment_frame.pack(fill="x", padx=15, pady=(0, 0))
        self.attachment_frame.pack_propagate(False)

        # Контейнер для ввода и кнопок
        input_container = ctk.CTkFrame(input_frame, fg_color="transparent")
        input_container.pack(fill="both", expand=True, padx=15, pady=(5, 10))

        # Кнопка прикрепления изображения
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

        # Поле ввода (textbox для многострочного текста)
        self.input_textbox = ctk.CTkTextbox(
            input_container,
            height=70,
            fg_color="#F9F9F9",
            border_width=1,
            border_color="#E0E0E0",
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=12)
        )
        self.input_textbox.pack(side="left", fill="both", expand=True)

        # Кнопка отправки
        send_btn = ctk.CTkButton(
            input_container,
            text="Отправить",
            width=100,
            height=70,
            fg_color="#0078D4",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            corner_radius=10,
            command=self._send_message
        )
        send_btn.pack(side="right", padx=(10, 0))

        # Привязка Enter для отправки (Ctrl+Enter для новой строки)
        self.input_textbox.bind("<Return>", self._on_enter_press)

    def _on_enter_press(self, event):
        """Обработка нажатия Enter."""
        # Если нажат Ctrl+Enter - новая строка (по умолчанию)
        # Если просто Enter - отправить сообщение
        if not event.state & 0x4:  # Проверяем, что Ctrl не нажат
            self._send_message()
            return "break"  # Предотвращаем добавление новой строки

    def _load_messages(self):
        """Загрузка сообщений для выбранного чата"""
        # Очищаем область сообщений
        for widget in self.messages_frame.winfo_children():
            widget.destroy()

        # НЕ очищаем список ссылок на изображения - они должны оставаться в памяти
        # self.image_references.clear()

        # Сбрасываем список загруженных ID
        self.loaded_message_ids.clear()

        # Получаем сообщения
        messages = self.msg_manager.get_messages(self.student_id)

        if not messages:
            # Показываем заглушку
            placeholder = ctk.CTkLabel(
                self.messages_frame,
                text="Пока нет сообщений\nНапишите первое сообщение учителю!",
                font=ctk.CTkFont(family="Segoe UI", size=14),
                text_color="#999999"
            )
            placeholder.pack(expand=True, pady=100)
            return

        # Находим первое непрочитанное сообщение
        first_unread_idx = None
        for idx, msg in enumerate(messages):
            if msg['sender_type'] == 'teacher' and msg['is_read'] == 0:
                first_unread_idx = idx
                break

        # Отображаем сообщения и сохраняем их ID
        for idx, msg in enumerate(messages):
            # Разделитель "Новые сообщения"
            if first_unread_idx is not None and idx == first_unread_idx:
                separator_frame = ctk.CTkFrame(self.messages_frame, fg_color="transparent", height=40)
                separator_frame.pack(fill="x", pady=10)

                ctk.CTkLabel(
                    separator_frame,
                    text="— Новые сообщения —",
                    font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                    text_color="#FF3B30"
                ).pack()

            self._create_message_bubble(msg)
            self.loaded_message_ids.add(msg['message_id'])

        # Прокручиваем вниз
        self.messages_frame._parent_canvas.yview_moveto(1.0)

    def _create_message_bubble(self, msg):
        """Создание пузыря сообщения."""
        is_teacher = msg['sender_type'] == 'teacher'

        # Контейнер для сообщения
        msg_container = ctk.CTkFrame(self.messages_frame, fg_color="transparent")
        msg_container.pack(fill="x", padx=10, pady=5)

        # Определяем выравнивание и цвета
        if is_teacher:
            # Сообщение учителя (слева, серое)
            bubble_fg = "#FFFFFF"
            text_color = "#000000"
            anchor = "w"
            padx_left = 10
            padx_right = 100
        else:
            # Сообщение ученика (справа, синее)
            bubble_fg = "#0078D4"
            text_color = "#FFFFFF"
            anchor = "e"
            padx_left = 100
            padx_right = 10

        # Пузырь сообщения
        bubble = ctk.CTkFrame(
            msg_container,
            fg_color=bubble_fg,
            corner_radius=15
        )
        bubble.pack(anchor=anchor, padx=(padx_left, padx_right), pady=2)

        # Если это ответ на другое сообщение, показываем цитату
        if msg.get('reply_to_message_id') and msg.get('reply_to_text'):
            self._add_reply_quote_to_bubble(bubble, msg, is_teacher, text_color)

        # Если есть прикрепленное изображение, показываем его
        if msg.get('task_image'):
            self._add_image_to_bubble(bubble, msg['task_image'], is_teacher)

        # Текст сообщения
        if msg['message_text']:
            message_label = ctk.CTkLabel(
                bubble,
                text=msg['message_text'],
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color=text_color,
                wraplength=400,
                justify="left",
                anchor="w"
            )
            message_label.pack(padx=15, pady=(10, 5), anchor="w")

        # Нижняя панель с временем и кнопкой "Ответить"
        bottom_frame = ctk.CTkFrame(bubble, fg_color="transparent")
        bottom_frame.pack(fill="x", padx=15, pady=(0, 8))

        # Время отправки
        try:
            timestamp = datetime.strptime(msg['timestamp'], "%Y-%m-%d %H:%M:%S")
            time_str = timestamp.strftime("%H:%M")
        except:
            time_str = msg['timestamp']

        time_label = ctk.CTkLabel(
            bottom_frame,
            text=time_str,
            font=ctk.CTkFont(family="Segoe UI", size=9),
            text_color=text_color if not is_teacher else "#999999"
        )
        time_label.pack(side="left")

        # Кнопка "Ответить" (только для сообщений учителя)
        if is_teacher:
            reply_btn = ctk.CTkButton(
                bottom_frame,
                text="Ответить",
                width=70,
                height=20,
                fg_color="#28A745",
                hover_color="#218838",
                text_color="white",
                font=ctk.CTkFont(family="Segoe UI", size=9),
                corner_radius=5,
                command=lambda m=msg: self._set_reply_to_message(m)
            )
            reply_btn.pack(side="right")

    def _add_image_to_bubble(self, bubble, task_image, is_teacher):
        """Добавление миниатюры изображения в пузырь сообщения."""
        try:
            from PIL import Image, ImageTk

            # Полный путь к изображению
            image_path = os.path.join(self.filepath, task_image)

            if not os.path.exists(image_path):
                print(f"Изображение не найдено: {image_path}")
                return

            # Загружаем и создаем миниатюру (увеличиваем до 700x700 для лучшей видимости)
            img = Image.open(image_path)
            img.thumbnail((700, 700), Image.Resampling.LANCZOS)

            # Создаем фрейм для изображения
            img_frame = ctk.CTkFrame(bubble, fg_color="transparent")
            img_frame.pack(padx=10, pady=(10, 5))

            # Canvas для миниатюры
            canvas = tk.Canvas(
                img_frame,
                width=img.width,
                height=img.height,
                bg="#0078D4" if is_teacher else "#FFFFFF",
                highlightthickness=1,
                highlightbackground="#FFFFFF" if is_teacher else "#E0E0E0",
                cursor="hand2"
            )
            canvas.pack()

            # КРИТИЧЕСКИ ВАЖНО: Создаем PhotoImage с привязкой к окну
            photo = ImageTk.PhotoImage(img, master=self.window)

            canvas.create_image(img.width // 2, img.height // 2, image=photo)

            # Сохраняем ссылки на изображение в нескольких местах
            self.image_references.append(photo)
            canvas.image = photo
            img_frame._photo = photo
            bubble._photos = getattr(bubble, '_photos', [])
            bubble._photos.append(photo)

            # Клик для открытия в полном размере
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
        # Определяем цвет фона для цитаты
        quote_bg = "#F0F0F0" if is_teacher else "#005A9E"
        quote_text_color = "#666666" if is_teacher else "#E0E0E0"

        # Фрейм для цитаты
        quote_frame = ctk.CTkFrame(
            bubble,
            fg_color=quote_bg,
            corner_radius=8
        )
        quote_frame.pack(padx=10, pady=(10, 5), fill="x")

        # Полоска слева от цитаты
        left_bar = ctk.CTkFrame(quote_frame, fg_color="#0078D4", width=3)
        left_bar.pack(side="left", fill="y", padx=(5, 0))

        # Контейнер для текста цитаты
        quote_content = ctk.CTkFrame(quote_frame, fg_color="transparent")
        quote_content.pack(side="left", fill="both", expand=True, padx=10, pady=8)

        # Заголовок цитаты (от кого)
        sender_label = "Учитель" if msg.get('reply_to_sender_type') == 'teacher' else "Вы"
        ctk.CTkLabel(
            quote_content,
            text=sender_label,
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            text_color=quote_text_color,
            anchor="w"
        ).pack(anchor="w")

        # Текст цитируемого сообщения (обрезаем, если длинный)
        reply_text = msg.get('reply_to_text', '')
        if len(reply_text) > 100:
            reply_text = reply_text[:100] + "..."

        if reply_text:
            ctk.CTkLabel(
                quote_content,
                text=reply_text,
                font=ctk.CTkFont(family="Segoe UI", size=10),
                text_color=quote_text_color,
                anchor="w",
                wraplength=350
            ).pack(anchor="w")

        # Если в цитируемом сообщении было изображение
        if msg.get('reply_to_task_image'):
            ctk.CTkLabel(
                quote_content,
                text="📎 Изображение",
                font=ctk.CTkFont(family="Segoe UI", size=9),
                text_color=quote_text_color,
                anchor="w"
            ).pack(anchor="w")

    def _set_reply_to_message(self, msg):
        """Установить сообщение, на которое отвечаем."""
        self.reply_to_message = msg
        self._show_reply_preview()

        # Фокусируемся на поле ввода
        self.input_textbox.focus()

    def _show_reply_preview(self):
        """Показать превью сообщения, на которое отвечаем."""
        # Очищаем предыдущее превью
        for widget in self.reply_preview_frame.winfo_children():
            widget.destroy()

        if not self.reply_to_message:
            return

        # Контейнер для превью ответа (очень компактный - одна строка)
        preview_container = ctk.CTkFrame(
            self.reply_preview_frame,
            fg_color="#E8F4F8",
            corner_radius=5,
            border_width=1,
            border_color="#0078D4",
            height=35
        )
        preview_container.pack(fill="x", pady=(0, 3))
        preview_container.pack_propagate(False)

        # Левая полоска
        left_bar = ctk.CTkFrame(preview_container, fg_color="#0078D4", width=3)
        left_bar.pack(side="left", fill="y", padx=(3, 0))

        # Текст сообщения в одну строку
        reply_text = self.reply_to_message.get('message_text', '')
        if len(reply_text) > 80:
            reply_text = reply_text[:80] + "..."

        display_text = f"↩ Ответ на: {reply_text}" if reply_text else "↩ Ответ на сообщение"

        ctk.CTkLabel(
            preview_container,
            text=display_text,
            font=ctk.CTkFont(family="Segoe UI", size=10),
            text_color="#333333",
            anchor="w"
        ).pack(side="left", padx=8, pady=5, fill="x", expand=True)

        # Кнопка отмены
        cancel_btn = ctk.CTkButton(
            preview_container,
            text="✕",
            width=25,
            height=25,
            fg_color="#DC3545",
            hover_color="#C82333",
            text_color="white",
            font=ctk.CTkFont(size=12),
            command=self._cancel_reply
        )
        cancel_btn.pack(side="right", padx=3, pady=5)

    def _cancel_reply(self):
        """Отменить ответ на сообщение."""
        self.reply_to_message = None

        # Очищаем превью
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

        # Показываем превью выбранного изображения
        self._show_attachment_preview()

    def _show_attachment_preview(self):
        """Показать превью прикрепленного изображения."""
        # Очищаем предыдущее превью
        for widget in self.attachment_frame.winfo_children():
            widget.destroy()

        if not self.selected_task_image:
            return

        try:
            from PIL import Image, ImageTk

            # Контейнер для превью (очень компактный - одна строка)
            preview_container = ctk.CTkFrame(
                self.attachment_frame,
                fg_color="#E8F4F8",
                corner_radius=5,
                border_width=1,
                border_color="#0078D4",
                height=35
            )
            preview_container.pack(fill="x", pady=(0, 3))
            preview_container.pack_propagate(False)

            # Левая часть - маленькая миниатюра
            image_path = os.path.join(self.filepath, self.selected_task_image)
            if os.path.exists(image_path):
                img = Image.open(image_path)
                img.thumbnail((25, 25), Image.Resampling.LANCZOS)

                # КРИТИЧЕСКИ ВАЖНО: Создаем PhotoImage с привязкой к окну
                photo = ImageTk.PhotoImage(img, master=self.window)

                # Сохраняем ссылку на изображение
                self.image_references.append(photo)

                canvas = tk.Canvas(
                    preview_container,
                    width=25,
                    height=25,
                    bg="white",
                    highlightthickness=0
                )
                canvas.pack(side="left", padx=5, pady=5)
                canvas.create_image(12, 12, image=photo)
                canvas.image = photo
                preview_container._photo = photo

            # Средняя часть - название файла
            ctk.CTkLabel(
                preview_container,
                text=f"📎 {os.path.basename(self.selected_task_image)}",
                font=ctk.CTkFont(family="Segoe UI", size=10),
                text_color="#333333",
                anchor="w"
            ).pack(side="left", padx=5, pady=5, fill="x", expand=True)

            # Правая часть - кнопка удаления
            remove_btn = ctk.CTkButton(
                preview_container,
                text="✕",
                width=25,
                height=25,
                fg_color="#DC3545",
                hover_color="#C82333",
                text_color="white",
                font=ctk.CTkFont(size=12),
                command=self._remove_attachment
            )
            remove_btn.pack(side="right", padx=3, pady=5)

        except Exception as e:
            print(f"Ошибка отображения превью: {e}")

    def _remove_attachment(self):
        """Удалить прикрепленное изображение."""
        self.selected_task_image = None

        # Очищаем превью
        for widget in self.attachment_frame.winfo_children():
            widget.destroy()

    def _send_message(self):
        """Отправка сообщения."""
        message_text = self.input_textbox.get("1.0", "end-1c").strip()

        # Проверяем, что есть текст или изображение
        if not message_text and not self.selected_task_image:
            return

        # Получаем ID сообщения, на которое отвечаем (если есть)
        reply_to_id = self.reply_to_message.get('message_id') if self.reply_to_message else None

        # Отправляем сообщение
        try:
            self.msg_manager.send_message(
                student_id=self.student_id,
                sender_type='student',
                message_text=message_text,
                sender_id=self.student_id,
                task_image=self.selected_task_image,
                reply_to_message_id=reply_to_id
            )

            # Очищаем поле ввода
            self.input_textbox.delete("1.0", "end")

            # Очищаем прикрепленное изображение
            self.selected_task_image = None
            self._show_attachment_preview()

            # Очищаем ответ на сообщение
            self.reply_to_message = None
            self._show_reply_preview()

            # Перезагружаем сообщения
            self._load_messages()

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось отправить сообщение:\n{e}")

    def _schedule_auto_refresh(self):
        """Автообновление сообщений каждые 5 секунд"""
        try:
            # Проверяем, что окно существует
            if self.window.winfo_exists():
                # Добавляем только новые сообщения без перерисовки
                self._add_new_messages()
                # Повторяем каждые 5 секунд
                self._safe_after(5000, self._schedule_auto_refresh)
        except:
            # Если окно уничтожено, прекращаем обновление
            pass

    def _add_new_messages(self):
        """Добавление только новых сообщений без перерисовки"""
        # Получаем все сообщения
        messages = self.msg_manager.get_messages(self.student_id)

        # Находим новые сообщения
        new_messages = [msg for msg in messages if msg['message_id'] not in self.loaded_message_ids]

        if new_messages:
            # Помечаем новые сообщения от учителя как прочитанные
            self.msg_manager.mark_all_as_read(self.student_id, reader_type='student')

            # Добавляем только новые сообщения
            for msg in new_messages:
                self._create_message_bubble(msg)
                self.loaded_message_ids.add(msg['message_id'])

            # Плавно прокручиваем вниз
            self.messages_frame._parent_canvas.yview_moveto(1.0)


# ============================================================================
# ПАНЕЛЬ ПЕРЕПИСКИ УЧИТЕЛЯ (TELEGRAM-СТИЛЬ)
# ============================================================================
class TeacherMessagesPanel:
    """Панель переписки учителя с учениками (многочатовость как в Telegram)."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = filepath
        self.db_path = os.path.join(filepath, "database.db")
        self.msg_manager = MessageManager(self.db_path)

        self.selected_student_id = None
        self.student_cache = {}  # {student_id: {class, lname, fname, och}}
        self.chat_list_items = {}  # {student_id: widget}
        self.all_chats = []  # Список всех чатов для фильтрации
        self.last_message_count = 0  # Для отслеживания новых сообщений
        self.loaded_message_ids = set()  # ID уже загруженных сообщений
        self.selected_task_image = None  # Выбранное изображение задания для прикрепления
        self.image_references = []  # Список для хранения ссылок на изображения

        self._load_student_cache()
        self._create_widgets()
        self._load_chat_list()

        # Автообновление каждые 5 секунд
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
        # Главный контейнер (горизонтальное разделение)
        main_container = ctk.CTkFrame(self.parent, fg_color="white")
        main_container.pack(fill="both", expand=True)

        # ЛЕВАЯ ПАНЕЛЬ - список чатов
        left_panel = ctk.CTkFrame(main_container, fg_color="#F5F5F5", width=350)
        left_panel.pack(side="left", fill="both", padx=0, pady=0)
        left_panel.pack_propagate(False)

        # Заголовок левой панели
        header_left = ctk.CTkFrame(left_panel, fg_color="#FFFFFF", height=60)
        header_left.pack(fill="x", side="top")
        header_left.pack_propagate(False)

        # Контейнер для заголовка и счетчика
        title_container = ctk.CTkFrame(header_left, fg_color="transparent")
        title_container.pack(side="left", padx=20, pady=15)

        ctk.CTkLabel(
            title_container,
            text="Переписка",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color="#333333"
        ).pack(side="left")

        # Счетчик непрочитанных сообщений
        self.unread_badge = ctk.CTkLabel(
            title_container,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color="white",
            fg_color="#FF3B30",
            width=0,
            height=24,
            corner_radius=12
        )
        self.unread_badge.pack(side="left", padx=(10, 0))

        # Кнопка обновления
        refresh_btn = ctk.CTkButton(
            header_left,
            text="⟳",
            width=40,
            height=40,
            fg_color="transparent",
            hover_color="#EEEEEE",
            text_color="#333333",
            font=ctk.CTkFont(size=18),
            command=self._refresh_all
        )
        refresh_btn.pack(side="right", padx=10, pady=10)

        # Кнопка "Начать переписку"
        new_chat_btn = ctk.CTkButton(
            header_left,
            text="+",
            width=40,
            height=40,
            fg_color="#28A745",
            hover_color="#218838",
            text_color="white",
            font=ctk.CTkFont(size=20, weight="bold"),
            command=self._open_student_selector
        )
        new_chat_btn.pack(side="right", padx=5, pady=10)

        # Поиск
        search_frame = ctk.CTkFrame(left_panel, fg_color="#F5F5F5", height=50)
        search_frame.pack(fill="x", padx=10, pady=10)

        self.search_entry = ctk.CTkEntry(
            search_frame,
            placeholder_text="Поиск по ФИО, классу...",
            height=35,
            font=ctk.CTkFont(family="Segoe UI", size=12)
        )
        self.search_entry.pack(fill="x", padx=5, pady=5)
        self.search_entry.bind("<KeyRelease>", lambda e: self._filter_chat_list())

        # Фильтр по классам
        filter_frame = ctk.CTkFrame(left_panel, fg_color="#F5F5F5", height=40)
        filter_frame.pack(fill="x", padx=10, pady=(0, 10))

        self.class_filter_var = ctk.StringVar(value="Все классы")
        self.class_filter = ctk.CTkComboBox(
            filter_frame,
            variable=self.class_filter_var,
            values=["Все классы"] + self._get_unique_classes(),
            command=lambda _: self._filter_chat_list(),
            height=30,
            font=ctk.CTkFont(family="Segoe UI", size=11)
        )
        self.class_filter.pack(fill="x", padx=5)

        # Список чатов (scrollable)
        self.chat_list_frame = ctk.CTkScrollableFrame(
            left_panel,
            fg_color="#F5F5F5"
        )
        self.chat_list_frame.pack(fill="both", expand=True, padx=0, pady=0)

        # ПРАВАЯ ПАНЕЛЬ - окно чата
        right_panel = ctk.CTkFrame(main_container, fg_color="#FFFFFF")
        right_panel.pack(side="right", fill="both", expand=True, padx=0, pady=0)

        # Заголовок правой панели
        self.header_right = ctk.CTkFrame(right_panel, fg_color="#0078D4", height=60)
        self.header_right.pack(fill="x", side="top")
        self.header_right.pack_propagate(False)

        self.chat_title_label = ctk.CTkLabel(
            self.header_right,
            text="Выберите чат",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color="white"
        )
        self.chat_title_label.pack(side="left", padx=20, pady=15)

        # Кнопка обновления чата
        refresh_chat_btn = ctk.CTkButton(
            self.header_right,
            text="⟳",
            width=40,
            height=40,
            fg_color="transparent",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(size=18),
            command=self._refresh_current_chat
        )
        refresh_chat_btn.pack(side="right", padx=10, pady=10)

        # Область сообщений
        self.messages_frame = ctk.CTkScrollableFrame(
            right_panel,
            fg_color="#F5F5F5"
        )
        self.messages_frame.pack(fill="both", expand=True, padx=0, pady=0)

        # Панель ввода - фиксированная высота
        input_panel = ctk.CTkFrame(right_panel, fg_color="white", height=140)
        input_panel.pack(fill="x", side="bottom")
        input_panel.pack_propagate(False)

        # Контейнер для превью прикрепленного изображения - компактный
        self.attachment_frame = ctk.CTkFrame(input_panel, fg_color="transparent", height=40)
        self.attachment_frame.pack(fill="x", padx=15, pady=(5, 0))
        self.attachment_frame.pack_propagate(False)

        # Контейнер для ввода и кнопок
        input_container = ctk.CTkFrame(input_panel, fg_color="transparent")
        input_container.pack(fill="both", expand=True, padx=15, pady=(5, 10))

        # Кнопка прикрепления изображения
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
            fg_color="#F9F9F9",
            border_width=1,
            border_color="#E0E0E0",
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=12)
        )
        self.input_textbox.pack(side="left", fill="both", expand=True)

        send_btn = ctk.CTkButton(
            input_container,
            text="Отправить",
            width=100,
            height=70,
            fg_color="#0078D4",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            corner_radius=10,
            command=self._send_message
        )
        send_btn.pack(side="right", padx=(10, 0))

        # Привязка Enter
        self.input_textbox.bind("<Return>", self._on_enter_press)

        # Показываем заглушку
        self._show_empty_chat()

    def _get_unique_classes(self):
        """Получить список уникальных классов"""
        classes = set()
        for info in self.student_cache.values():
            classes.add(info['class'])
        return sorted(list(classes))

    def _load_chat_list(self):
        """Загрузка списка чатов"""
        # Очищаем список
        for widget in self.chat_list_frame.winfo_children():
            widget.destroy()
        self.chat_list_items.clear()

        # Получаем всех студентов с сообщениями
        student_ids = self.msg_manager.get_all_student_ids_with_messages()

        if not student_ids:
            # Показываем заглушку
            placeholder = ctk.CTkLabel(
                self.chat_list_frame,
                text="Нет чатов\n\nСообщения появятся здесь,\nкогда ученики напишут вам",
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color="#999999"
            )
            placeholder.pack(expand=True, pady=50)
            self.all_chats = []
            self._update_unread_badge(0)
            return

        # Получаем сводки по чатам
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

        # Обновляем счетчик непрочитанных
        self._update_unread_badge(total_unread)

        # Сортируем по времени последнего сообщения (DESC)
        chats.sort(key=lambda x: x['last_timestamp'], reverse=True)

        # Сохраняем для фильтрации
        self.all_chats = chats

        # Применяем фильтры
        self._filter_chat_list()

    def _filter_chat_list(self):
        """Фильтрация списка чатов по поиску и классу"""
        # Очищаем список
        for widget in self.chat_list_frame.winfo_children():
            widget.destroy()
        self.chat_list_items.clear()

        search_text = self.search_entry.get().lower()
        class_filter = self.class_filter_var.get()

        # Фильтруем чаты
        filtered_chats = []
        for chat in self.all_chats:
            # Фильтр по классу
            if class_filter != "Все классы" and chat['class'] != class_filter:
                continue

            # Фильтр по поиску
            if search_text:
                fio = f"{chat['lname']} {chat['fname']} {chat['och']}".lower()
                class_name = chat['class'].lower()
                if search_text not in fio and search_text not in class_name:
                    continue

            filtered_chats.append(chat)

        # Создаем элементы списка
        if not filtered_chats:
            placeholder = ctk.CTkLabel(
                self.chat_list_frame,
                text="Ничего не найдено",
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color="#999999"
            )
            placeholder.pack(expand=True, pady=50)
        else:
            for chat in filtered_chats:
                self._create_chat_item(chat)

    def _create_chat_item(self, chat):
        """Создание элемента списка чатов"""
        student_id = chat['student_id']

        # Контейнер для чата
        chat_item = ctk.CTkFrame(
            self.chat_list_frame,
            fg_color="#FFFFFF",
            height=100,
            corner_radius=0
        )
        chat_item.pack(fill="x", padx=0, pady=0)
        chat_item.pack_propagate(False)

        # Кликабельность
        chat_item.bind("<Button-1>", lambda e: self._open_chat(student_id))

        # Внутренний контейнер с отступами
        inner_frame = ctk.CTkFrame(chat_item, fg_color="transparent")
        inner_frame.pack(fill="both", expand=True, padx=15, pady=10)
        inner_frame.bind("<Button-1>", lambda e: self._open_chat(student_id))

        # Верхняя строка: ФИО и время
        top_row = ctk.CTkFrame(inner_frame, fg_color="transparent")
        top_row.pack(fill="x")
        top_row.bind("<Button-1>", lambda e: self._open_chat(student_id))

        # ФИО
        fio = f"{chat['lname']} {chat['fname'][0]}. {chat['och'][0]}."
        fio_label = ctk.CTkLabel(
            top_row,
            text=fio,
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color="#333333",
            anchor="w"
        )
        fio_label.pack(side="left")
        fio_label.bind("<Button-1>", lambda e: self._open_chat(student_id))

        # Время
        try:
            dt = datetime.strptime(chat['last_timestamp'], "%Y-%m-%d %H:%M:%S")
            time_str = dt.strftime("%H:%M")
        except:
            time_str = ""

        time_label = ctk.CTkLabel(
            top_row,
            text=time_str,
            font=ctk.CTkFont(family="Segoe UI", size=9),
            text_color="#999999",
            anchor="e"
        )
        time_label.pack(side="right")
        time_label.bind("<Button-1>", lambda e: self._open_chat(student_id))

        # Средняя строка: Класс
        class_label = ctk.CTkLabel(
            inner_frame,
            text=chat['class'],
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color="#666666",
            anchor="w"
        )
        class_label.pack(fill="x", pady=(2, 5))
        class_label.bind("<Button-1>", lambda e: self._open_chat(student_id))

        # Нижняя строка: Превью сообщения и badge
        bottom_row = ctk.CTkFrame(inner_frame, fg_color="transparent")
        bottom_row.pack(fill="x")
        bottom_row.bind("<Button-1>", lambda e: self._open_chat(student_id))

        # Превью сообщения (обрезаем до 40 символов)
        preview = chat['last_message'][:40] + "..." if len(chat['last_message']) > 40 else chat['last_message']
        preview_label = ctk.CTkLabel(
            bottom_row,
            text=preview,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color="#666666",
            anchor="w"
        )
        preview_label.pack(side="left", fill="x", expand=True)
        preview_label.bind("<Button-1>", lambda e: self._open_chat(student_id))

        # Badge непрочитанных
        if chat['unread_count'] > 0:
            badge = ctk.CTkLabel(
                bottom_row,
                text=str(chat['unread_count']),
                font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
                text_color="white",
                fg_color="#FF3B30",
                width=24,
                height=24,
                corner_radius=12
            )
            badge.pack(side="right", padx=(5, 0))

        # Разделитель
        separator = ctk.CTkFrame(self.chat_list_frame, fg_color="#E0E0E0", height=1)
        separator.pack(fill="x", padx=0, pady=0)

        # Сохраняем ссылку
        self.chat_list_items[student_id] = chat_item

    def _open_chat(self, student_id):
        """Открытие чата с учеником"""
        self.selected_student_id = student_id

        # Обновляем заголовок
        student_info = self.student_cache.get(student_id)
        if student_info:
            fio = f"{student_info['lname']} {student_info['fname']} {student_info['och']} ({student_info['class']})"
            self.chat_title_label.configure(text=fio)

        # Помечаем сообщения как прочитанные
        self.msg_manager.mark_all_as_read(student_id, reader_type='teacher')

        # Загружаем сообщения
        self._load_messages()

        # Обновляем список чатов (убираем badge)
        self._load_chat_list()

        # Подсвечиваем активный чат
        for sid, item in self.chat_list_items.items():
            if sid == student_id:
                item.configure(fg_color="#E3F2FD")
            else:
                item.configure(fg_color="#FFFFFF")

    def _load_messages(self):
        """Загрузка сообщений текущего чата"""
        # Очищаем область
        for widget in self.messages_frame.winfo_children():
            widget.destroy()

        # НЕ очищаем список ссылок на изображения - они должны оставаться в памяти
        # self.image_references.clear()

        # Сбрасываем список загруженных ID
        self.loaded_message_ids.clear()

        if not self.selected_student_id:
            self._show_empty_chat()
            return

        # Получаем сообщения
        messages = self.msg_manager.get_messages(self.selected_student_id)

        if not messages:
            placeholder = ctk.CTkLabel(
                self.messages_frame,
                text="Нет сообщений\nНапишите первое сообщение ученику!",
                font=ctk.CTkFont(family="Segoe UI", size=14),
                text_color="#999999"
            )
            placeholder.pack(expand=True, pady=100)
            return

        # Отображаем сообщения и сохраняем их ID
        for msg in messages:
            self._create_message_bubble(msg)
            self.loaded_message_ids.add(msg['message_id'])

        # Прокручиваем вниз
        self.messages_frame._parent_canvas.yview_moveto(1.0)

    def _create_message_bubble(self, msg):
        """Создание пузыря сообщения"""
        is_teacher = msg['sender_type'] == 'teacher'

        # Контейнер
        msg_container = ctk.CTkFrame(self.messages_frame, fg_color="transparent")
        msg_container.pack(fill="x", padx=10, pady=5)

        # Цвета и выравнивание
        if is_teacher:
            # Сообщение учителя (справа, синее)
            bubble_fg = "#0078D4"
            text_color = "#FFFFFF"
            anchor = "e"
            padx_left = 100
            padx_right = 10
        else:
            # Сообщение ученика (слева, белое)
            bubble_fg = "#FFFFFF"
            text_color = "#000000"
            anchor = "w"
            padx_left = 10
            padx_right = 100

        # Пузырь
        bubble = ctk.CTkFrame(
            msg_container,
            fg_color=bubble_fg,
            corner_radius=15
        )
        bubble.pack(anchor=anchor, padx=(padx_left, padx_right), pady=2)

        # Кнопка удаления (для всех сообщений в чате учителя)
        delete_btn = ctk.CTkButton(
            bubble,
            text="🗑",
            width=30,
            height=30,
            fg_color="transparent",
            hover_color="#005A9E" if is_teacher else "#CCCCCC",
            text_color=text_color if is_teacher else "#666666",
            font=ctk.CTkFont(size=14),
            command=lambda: self._delete_message(msg['message_id'])
        )
        delete_btn.pack(anchor="ne", padx=5, pady=5)

        # Если есть прикрепленное изображение, показываем его
        if msg.get('task_image'):
            self._add_image_to_bubble(bubble, msg['task_image'], is_teacher)

        # Текст
        if msg['message_text']:
            message_label = ctk.CTkLabel(
                bubble,
                text=msg['message_text'],
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color=text_color,
                wraplength=400,
                justify="left",
                anchor="w"
            )
            message_label.pack(padx=15, pady=(10, 5), anchor="w")

        # Время
        try:
            timestamp = datetime.strptime(msg['timestamp'], "%Y-%m-%d %H:%M:%S")
            time_str = timestamp.strftime("%H:%M")
        except:
            time_str = msg['timestamp']

        time_label = ctk.CTkLabel(
            bubble,
            text=time_str,
            font=ctk.CTkFont(family="Segoe UI", size=9),
            text_color=text_color if is_teacher else "#999999"
        )
        time_label.pack(padx=15, pady=(0, 8), anchor="e")

    def _add_image_to_bubble(self, bubble, task_image, is_teacher):
        """Добавление миниатюры изображения в пузырь сообщения."""
        try:
            from PIL import Image, ImageTk

            # Полный путь к изображению
            image_path = os.path.join(self.filepath, task_image)

            if not os.path.exists(image_path):
                print(f"Изображение не найдено: {image_path}")
                return

            # Загружаем и создаем миниатюру (увеличиваем до 700x700 для лучшей видимости)
            img = Image.open(image_path)
            img.thumbnail((700, 700), Image.Resampling.LANCZOS)

            # Создаем фрейм для изображения
            img_frame = ctk.CTkFrame(bubble, fg_color="transparent")
            img_frame.pack(padx=10, pady=(10, 5))

            # Canvas для миниатюры
            canvas = tk.Canvas(
                img_frame,
                width=img.width,
                height=img.height,
                bg="#0078D4" if is_teacher else "#FFFFFF",
                highlightthickness=1,
                highlightbackground="#FFFFFF" if is_teacher else "#E0E0E0",
                cursor="hand2"
            )
            canvas.pack()

            # КРИТИЧЕСКИ ВАЖНО: Создаем PhotoImage с привязкой к родительскому окну
            photo = ImageTk.PhotoImage(img, master=self.parent)

            canvas.create_image(img.width // 2, img.height // 2, image=photo)

            # Сохраняем ссылки на изображение в нескольких местах
            self.image_references.append(photo)
            canvas.image = photo
            img_frame._photo = photo
            bubble._photos = getattr(bubble, '_photos', [])
            bubble._photos.append(photo)

            # Клик для открытия в полном размере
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

        # Показываем превью выбранного изображения
        self._show_attachment_preview()

    def _show_attachment_preview(self):
        """Показать превью прикрепленного изображения."""
        # Очищаем предыдущее превью
        for widget in self.attachment_frame.winfo_children():
            widget.destroy()

        if not self.selected_task_image:
            return

        try:
            from PIL import Image, ImageTk

            # Контейнер для превью
            preview_container = ctk.CTkFrame(
                self.attachment_frame,
                fg_color="#E8F4F8",
                corner_radius=8,
                border_width=1,
                border_color="#0078D4"
            )
            preview_container.pack(fill="x", pady=5)

            # Левая часть - миниатюра
            image_path = os.path.join(self.filepath, self.selected_task_image)
            if os.path.exists(image_path):
                img = Image.open(image_path)
                img.thumbnail((40, 40), Image.Resampling.LANCZOS)

                # КРИТИЧЕСКИ ВАЖНО: Создаем PhotoImage с привязкой к родительскому окну
                photo = ImageTk.PhotoImage(img, master=self.parent)

                # Сохраняем ссылку на изображение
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

            # Средняя часть - название файла
            ctk.CTkLabel(
                preview_container,
                text=f"Прикреплено: {self.selected_task_image}",
                font=ctk.CTkFont(family="Segoe UI", size=11),
                text_color="#333333"
            ).pack(side="left", padx=5, pady=5)

            # Правая часть - кнопка удаления
            remove_btn = ctk.CTkButton(
                preview_container,
                text="✕",
                width=30,
                height=30,
                fg_color="#DC3545",
                hover_color="#C82333",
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

        # Очищаем превью
        for widget in self.attachment_frame.winfo_children():
            widget.destroy()

    def _show_empty_chat(self):
        """Показать заглушку пустого чата"""
        for widget in self.messages_frame.winfo_children():
            widget.destroy()

        placeholder = ctk.CTkLabel(
            self.messages_frame,
            text="Выберите чат из списка слева",
            font=ctk.CTkFont(family="Segoe UI", size=14),
            text_color="#999999"
        )
        placeholder.pack(expand=True, pady=100)

    def _send_message(self):
        """Отправка сообщения"""
        if not self.selected_student_id:
            messagebox.showwarning("Предупреждение", "Выберите чат для отправки сообщения")
            return

        message_text = self.input_textbox.get("1.0", "end-1c").strip()

        # Проверяем, что есть текст или изображение
        if not message_text and not self.selected_task_image:
            return

        try:
            # Отправляем сообщение
            self.msg_manager.send_message(
                student_id=self.selected_student_id,
                sender_type='teacher',
                message_text=message_text,
                sender_id=None,
                task_image=self.selected_task_image
            )

            # Очищаем поле ввода
            self.input_textbox.delete("1.0", "end")

            # Очищаем прикрепленное изображение
            self.selected_task_image = None
            self._show_attachment_preview()

            # Перезагружаем сообщения
            self._load_messages()

            # Обновляем список чатов
            self._load_chat_list()

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось отправить сообщение:\n{e}")

    def _on_enter_press(self, event):
        """Обработка Enter"""
        if not event.state & 0x4:  # Если Ctrl не нажат
            self._send_message()
            return "break"

    def _refresh_all(self):
        """Обновление всего интерфейса"""
        # Обновляем список чатов только если есть изменения
        self._update_chat_list_if_needed()

        # Обновляем сообщения текущего чата (добавляем только новые)
        if self.selected_student_id:
            self._add_new_messages()

    def _update_chat_list_if_needed(self):
        """Обновление списка чатов только при наличии изменений"""
        # Получаем текущее количество чатов
        student_ids = self.msg_manager.get_all_student_ids_with_messages()

        # Если количество изменилось или есть новые непрочитанные - обновляем
        if len(student_ids) != len(self.all_chats):
            self._load_chat_list()
        else:
            # Проверяем непрочитанные сообщения для каждого чата
            for chat in self.all_chats:
                summary = self.msg_manager.get_chat_summary(chat['student_id'])
                if summary['unread_count'] != chat.get('unread_count', 0):
                    self._load_chat_list()
                    break

    def _add_new_messages(self):
        """Добавление только новых сообщений без перерисовки"""
        if not self.selected_student_id:
            return

        # Получаем все сообщения
        messages = self.msg_manager.get_messages(self.selected_student_id)

        # Находим новые сообщения
        new_messages = [msg for msg in messages if msg['message_id'] not in self.loaded_message_ids]

        if new_messages:
            # Добавляем только новые сообщения
            for msg in new_messages:
                self._create_message_bubble(msg)
                self.loaded_message_ids.add(msg['message_id'])

            # Плавно прокручиваем вниз
            self.messages_frame._parent_canvas.yview_moveto(1.0)

    def _refresh_current_chat(self):
        """Обновление текущего чата"""
        if self.selected_student_id:
            self._load_messages()

    def _schedule_auto_refresh(self):
        """Планирование автообновления"""
        try:
            # Проверяем, что виджет существует
            if self.parent.winfo_exists():
                self._refresh_all()
                # Повторяем каждые 5 секунд
                self.parent.after(5000, self._schedule_auto_refresh)
        except:
            # Если виджет уничтожен, прекращаем обновление
            pass

    def _open_student_selector(self):
        """Открытие окна выбора ученика для начала переписки"""
        StudentSelectorWindow(self.parent, self._on_student_selected)

    def _on_student_selected(self, student_id):
        """Обработка выбора ученика"""
        # Открываем чат с выбранным учеником
        self._open_chat(student_id)

        # Обновляем список чатов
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
            # Перезагружаем сообщения
            self._load_messages()
            # Обновляем список чатов
            self._load_chat_list()
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось удалить сообщение:\n{e}")


# ============================================================================
# ОКНО ВЫБОРА УЧЕНИКА ДЛЯ ПЕРЕПИСКИ
# ============================================================================
class StudentSelectorWindow(SafeCTkToplevelMixin):
    """Окно для выбора ученика для начала переписки."""

    def __init__(self, parent, callback):
        self.parent = parent
        self.callback = callback
        self.filepath = filepath
        self.students_data = []

        # Создаем окно
        self.window = ctk.CTkToplevel(parent)
        self.window.title("Выбор ученика")
        self.window.geometry("800x600")

        # Инициализируем безопасное окно
        self._init_safe_window()

        # Делаем окно поверх всех окон
        self.window.lift()
        self.window.attributes('-topmost', True)
        self._safe_after(100, lambda: self._safe_set_topmost(False))
        self.window.focus_force()

        self._load_students()
        self._create_widgets()

    def _load_students(self):
        """Загрузка списка учеников из ucheniki.txt"""
        try:
            ucheniki_path = os.path.join(self.filepath, "ucheniki.txt")
            with open(ucheniki_path, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 7:
                        try:
                            student_id = int(parts[6])
                            self.students_data.append({
                                'id': student_id,
                                'class': parts[0].strip(),
                                'lname': parts[1].strip(),
                                'fname': parts[2].strip(),
                                'och': parts[3].strip(),
                                'avg_score': parts[4].strip()
                            })
                        except (ValueError, IndexError):
                            continue
        except Exception as e:
            print(f"Ошибка загрузки учеников: {e}")

    def _create_widgets(self):
        """Создание виджетов окна"""
        # Верхняя панель
        header_frame = ctk.CTkFrame(self.window, fg_color="#0078D4", height=60, corner_radius=0)
        header_frame.pack(fill="x", side="top")
        header_frame.pack_propagate(False)

        ctk.CTkLabel(
            header_frame,
            text="Выберите ученика для переписки",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color="white"
        ).pack(side="left", padx=20, pady=15)

        # Кнопка закрытия
        close_btn = ctk.CTkButton(
            header_frame,
            text="✕",
            width=40,
            height=40,
            fg_color="transparent",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(size=20),
            command=self.window.destroy
        )
        close_btn.pack(side="right", padx=10, pady=10)

        # Панель фильтров
        filter_frame = ctk.CTkFrame(self.window, fg_color="#F5F5F5", height=80)
        filter_frame.pack(fill="x", padx=10, pady=10)
        filter_frame.pack_propagate(False)

        # Фильтр по классу
        ctk.CTkLabel(
            filter_frame,
            text="Класс:",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color="#333333"
        ).pack(side="left", padx=(10, 5), pady=20)

        self.class_filter_var = ctk.StringVar(value="Все классы")
        classes = ["Все классы"] + sorted(list(set([s['class'] for s in self.students_data])))
        self.class_filter = ctk.CTkComboBox(
            filter_frame,
            variable=self.class_filter_var,
            values=classes,
            command=lambda _: self._filter_students(),
            width=150,
            height=35,
            font=ctk.CTkFont(family="Segoe UI", size=12)
        )
        self.class_filter.pack(side="left", padx=5, pady=20)

        # Поиск по ФИО
        ctk.CTkLabel(
            filter_frame,
            text="Поиск:",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color="#333333"
        ).pack(side="left", padx=(20, 5), pady=20)

        self.search_entry = ctk.CTkEntry(
            filter_frame,
            placeholder_text="Введите ФИО...",
            width=300,
            height=35,
            font=ctk.CTkFont(family="Segoe UI", size=12)
        )
        self.search_entry.pack(side="left", padx=5, pady=20)
        self.search_entry.bind("<KeyRelease>", lambda e: self._filter_students())

        # Список учеников
        self.students_frame = ctk.CTkScrollableFrame(
            self.window,
            fg_color="white"
        )
        self.students_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        # Отображаем всех учеников
        self._filter_students()

    def _filter_students(self):
        """Фильтрация списка учеников"""
        # Очищаем список
        for widget in self.students_frame.winfo_children():
            widget.destroy()

        search_text = self.search_entry.get().lower()
        class_filter = self.class_filter_var.get()

        # Фильтруем учеников
        filtered_students = []
        for student in self.students_data:
            # Фильтр по классу - ВАЖНО: сравниваем с учетом регистра и пробелов
            if class_filter != "Все классы":
                if student['class'].strip() != class_filter.strip():
                    continue

            # Фильтр по поиску
            if search_text:
                fio = f"{student['lname']} {student['fname']} {student['och']}".lower()
                if search_text not in fio:
                    continue

            filtered_students.append(student)

        # Сортируем по фамилии (класс уже отфильтрован)
        filtered_students.sort(key=lambda x: x['lname'])

        # Создаем элементы списка
        if not filtered_students:
            placeholder = ctk.CTkLabel(
                self.students_frame,
                text="Ничего не найдено",
                font=ctk.CTkFont(family="Segoe UI", size=14),
                text_color="#999999"
            )
            placeholder.pack(expand=True, pady=50)
        else:
            for student in filtered_students:
                self._create_student_item(student)

    def _create_student_item(self, student):
        """Создание элемента списка ученика"""
        # Контейнер для ученика
        student_frame = ctk.CTkFrame(
            self.students_frame,
            fg_color="#F9F9F9",
            corner_radius=8,
            border_width=1,
            border_color="#E0E0E0"
        )
        student_frame.pack(fill="x", padx=5, pady=5)

        # Внутренний контейнер
        inner_frame = ctk.CTkFrame(student_frame, fg_color="transparent")
        inner_frame.pack(fill="x", padx=15, pady=10)

        # Левая часть - информация
        info_frame = ctk.CTkFrame(inner_frame, fg_color="transparent")
        info_frame.pack(side="left", fill="both", expand=True)

        # ФИО
        fio = f"{student['lname']} {student['fname']} {student['och']}"
        fio_label = ctk.CTkLabel(
            info_frame,
            text=fio,
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color="#333333",
            anchor="w"
        )
        fio_label.pack(anchor="w")

        # Класс и средний балл
        details = f"Класс: {student['class']} | Средний балл: {student['avg_score']}"
        details_label = ctk.CTkLabel(
            info_frame,
            text=details,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color="#666666",
            anchor="w"
        )
        details_label.pack(anchor="w", pady=(5, 0))

        # Правая часть - кнопка выбора
        select_btn = ctk.CTkButton(
            inner_frame,
            text="Выбрать",
            width=120,
            height=40,
            fg_color="#0078D4",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._select_student(student['id'])
        )
        select_btn.pack(side="right", padx=(10, 0))

    def _select_student(self, student_id):
        """Выбор ученика"""
        self.callback(student_id)
        self._on_closing()


# ============================================================================
# ОКНО СТАТИСТИКИ КЛАССА
# ============================================================================
class ClassStatsWindow(BaseWindow):
    """Окно отображения статистики класса."""

    def __init__(self, parent=None):
        super().__init__("Статистика класса", "800x500", parent)
        self.df = None
        self.class_var = StringVar()
        self._load_data()
        self._create_widgets()
        self.center_window()

    def _load_data(self):
        """Загрузка данных из файла."""
        try:
            self.df = pd.read_csv(
                self.filepath + "/ucheniki.txt",
                sep="\t",
                names=[
                    "Класс",
                    "Фамилия",
                    "Имя",
                    "Отчество",
                    "Средний балл",
                    "Уровень",
                ],
                encoding="cp1251",
            )
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить данные:\n{e}")
            self.df = None

    def _create_widgets(self):
        """Создание элементов управления."""
        if self.df is None:
            return

        control_frame = Frame(self.window)
        control_frame.pack(pady=10, fill=X)

        Label(control_frame, text="Выберите класс:").pack(side=LEFT, padx=5)

        classes = sorted(self.df["Класс"].astype(str).str.strip().unique())
        self.class_combobox = ttk.Combobox(
            control_frame, textvariable=self.class_var, values=classes, state="readonly"
        )
        self.class_combobox.pack(side=LEFT, padx=5)
        self.class_combobox.set(classes[0] if classes else "")

        self._create_treeview()
        self._create_buttons()

        self.class_var.trace_add("write", lambda *args: self.update_table())
        self.update_table()

    def _create_treeview(self):
        """Создание таблицы."""
        columns = ("Фамилия", "Имя", "Отчество", "Средний балл", "Уровень")
        self.tree = ttk.Treeview(
            self.window, columns=columns, show="headings", height=20
        )

        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=150, anchor=CENTER)

        scrollbar = ttk.Scrollbar(self.window, orient=VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

    def _create_buttons(self):
        """Создание кнопок."""
        button_frame = Frame(self.window)
        button_frame.pack(fill=X, pady=(10, 0))

        Button(
            button_frame,
            text="Сохранить в Excel",
            command=self.export_to_excel,
            font=("Arial", 14),
            height=2,
        ).pack(side=LEFT, padx=5)
        Button(
            button_frame,
            text="Распечатать",
            command=self.print_table,
            font=("Arial", 14),
            height=2,
        ).pack(side=LEFT, padx=5)
        Button(
            button_frame,
            text="Закрыть",
            command=self.destroy,
            font=("Arial", 14),
            height=2,
        ).pack(side=RIGHT, padx=5)

    def update_table(self):
        """Обновление таблицы при выборе класса."""
        selected_class = self.class_var.get().strip()
        if not selected_class:
            return

        filtered = self.df[
            self.df["Класс"].astype(str).str.strip() == selected_class
        ].sort_values("Фамилия")
        self.tree.delete(*self.tree.get_children())

        for _, row in filtered.iterrows():
            self.tree.insert(
                "",
                END,
                values=(
                    row["Фамилия"],
                    row["Имя"],
                    row["Отчество"],
                    row["Средний балл"],
                    row["Уровень"],
                ),
            )

    def export_to_excel(self):
        """Экспорт в Excel."""
        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        filename = f"ученики_{timestamp}.xlsx"
        writer = pd.ExcelWriter(filename, engine="xlsxwriter")
        self.df.to_excel(
            writer, index=False, sheet_name=f"Класс {self.class_var.get()} статистика"
        )
        writer.close()
        messagebox.showinfo(
            "Информация", f"Таблица успешно экспортирована в файл '{filename}'!"
        )

    def print_table(self):
        """Печать таблицы."""
        messagebox.showinfo(
            "Инструкция", "Команда отправки таблицы на печать выполнена."
        )


# ============================================================================
# ЦЕНТРАЛЬНЫЙ ХАБ СТАТИСТИКИ
# ============================================================================
class StatisticsHubWindow(BaseWindow):
    """Централизованное окно для доступа ко всем видам статистики."""

    def __init__(self, parent=None):
        super().__init__("Центр статистики", "1400x800", parent)
        self.window.minsize(1200, 700)
        _maximize_window(self.window)
        self.current_content_frame = None  # Текущий фрейм с контентом
        self.active_button = None  # Для подсветки активной кнопки
        self._create_widgets()

        # Сразу открываем статистику класса
        self._show_class_stats()

    def _create_widgets(self):
        """Создание элементов управления."""
        # Главный контейнер с двумя колонками
        main_paned = tk.PanedWindow(self.window, orient=tk.HORIZONTAL, sashwidth=3)
        main_paned.pack(fill=BOTH, expand=True)

        # Левая панель - меню (белый фон)
        left_menu_frame = ctk.CTkFrame(
            main_paned, fg_color="white", border_width=0, width=280
        )
        main_paned.add(left_menu_frame, minsize=250)
        left_menu_frame.pack_propagate(False)

        # Заголовок над кнопками
        label_title = ctk.CTkLabel(
            left_menu_frame,
            text="Статистика",
            bg_color="white",
            text_color="#333333",
            height=60,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=20, weight="bold"),
        )
        label_title.pack(side="top", fill="x", padx=0, pady=(20, 10))

        # Кнопки меню (виндовский стиль)
        button_height = 50
        button_color = "white"  # Белый фон
        button_hover_color = "#e5e5e5"  # Светло-серый при наведении
        button_text_color = "#333333"  # Темно-серый текст
        button_active_color = "#cce8ff"  # Светло-голубой для активной кнопки

        menu_buttons = [
            ("Статистика класса", self._show_class_stats),
            ("Статистика по заданиям", self._show_task_stats),
            ("Динамика класса", self._show_class_dynamics),
            ("Индивидуальный анализ", self._show_individual_analysis),
            ("Анализ использования теории", self._show_theory_analysis),
            ("График использования теории", self._show_theory_graph),
            ("Навыки ученика", self._show_student_skills),
            ("Навыки класса", self._show_class_skills),
        ]

        self.menu_buttons = []  # Сохраняем ссылки на кнопки
        self.menu_indicators = []  # Индикаторы для активной кнопки

        for btn_text, btn_cmd in menu_buttons:
            # Контейнер для кнопки и индикатора
            btn_container = tk.Frame(left_menu_frame, bg="white", height=button_height)
            btn_container.pack(fill="x", padx=0, pady=0)
            btn_container.pack_propagate(False)

            # Индикатор слева (голубая полоска)
            indicator = tk.Frame(btn_container, bg="white", width=4)
            indicator.pack(side="left", fill="y")

            # Кнопка
            btn = ctk.CTkButton(
                btn_container,
                text=btn_text.strip(),
                fg_color=button_color,
                hover_color=button_hover_color,
                text_color=button_text_color,
                height=button_height,
                corner_radius=0,
                anchor="w",
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
                command=lambda cmd=btn_cmd, b=None, ind=None: self._on_menu_click(cmd, b, ind),
            )
            btn.pack(side="left", fill="both", expand=True)

            # Сохраняем ссылки
            self.menu_buttons.append(btn)
            self.menu_indicators.append(indicator)

            # Обновляем команду с правильными ссылками
            btn.configure(command=lambda cmd=btn_cmd, b=btn, ind=indicator: self._on_menu_click(cmd, b, ind))

        # Кнопка "Закрыть"
        close_btn = ctk.CTkButton(
            left_menu_frame,
            text="Выход",
            fg_color=button_color,
            hover_color=button_hover_color,
            text_color=button_text_color,
            height=button_height,
            corner_radius=0,
            anchor="w",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
            command=self.window.destroy,
        )
        close_btn.pack(padx=0, pady=0, fill="x")

        # Правая панель - контейнер для контента
        self.content_container = Frame(main_paned, bg="white")
        main_paned.add(self.content_container)

    def _on_menu_click(self, command, button, indicator):
        """Обработка клика по кнопке меню."""
        # Сбрасываем все индикаторы
        for ind in self.menu_indicators:
            ind.configure(bg="white")

        # Устанавливаем индикатор для активной кнопки
        if indicator:
            indicator.configure(bg="#0078d4")  # Голубой цвет Windows

        # Выполняем команду
        command()

    def _clear_content(self):
        """Очистить контейнер контента."""
        if self.current_content_frame is not None:
            self.current_content_frame.destroy()
            self.current_content_frame = None

    def _show_class_stats(self):
        """Показать статистику класса во фрейме."""
        self._clear_content()

        # Создаем фрейм для статистики класса
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        # Встраиваем панель статистики класса
        ClassStatsPanel(self.current_content_frame)

    def _show_class_dynamics(self):
        """Показать динамику класса с линейными графиками оценок."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        # Встраиваем панель динамики класса
        ClassDynamicsPanel(self.current_content_frame)

    def _show_theory_analysis(self):
        """Показать анализ использования теории."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        # Встраиваем панель анализа теории
        TheoryAnalysisPanel(self.current_content_frame)

    def _show_theory_graph(self):
        """Показать график использования теории."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        # Встраиваем график теории (GraphReportWindow встраивается)
        TheoryGraphPanel(self.current_content_frame)

    def _show_task_stats(self):
        """Показать статистику по заданиям."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        # Встраиваем панель статистики по заданиям
        TaskStatisticsPanel(self.current_content_frame)

    def _show_individual_analysis(self):
        """Показать индивидуальный анализ."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        # Встраиваем панель индивидуального анализа
        IndividualAnalysisPanel(self.current_content_frame)

    def _show_student_skills(self):
        """Показать навыки ученика."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        # Встраиваем панель навыков
        SkillsPanel(self.current_content_frame)

    def _show_class_skills(self):
        """Показать навыки класса."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        # Встраиваем панель навыков класса
        ClassSkillsPanel(self.current_content_frame)

    def _show_correspondence(self):
        """Показать переписку."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        # Встраиваем панель сообщений учителя
        TeacherMessagesPanel(self.current_content_frame)

    def _show_time_check(self):
        """Показать проверку времени."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        header = Label(
            self.current_content_frame,
            text="⏱️ Проверка времени",
            font=("Arial", 18, "bold"),
            bg="white",
            fg="#2c3e50",
        )
        header.pack(fill=X, padx=20, pady=(15, 10))

        placeholder = Label(
            self.current_content_frame,
            text="Здесь будет контроль времени тестирования\n\n(В разработке - встраивание user_prov())",
            font=("Arial", 14),
            bg="#f8f9fa",
            fg="#6c757d",
            padx=50,
            pady=100,
        )
        placeholder.pack(fill=BOTH, expand=True, padx=20, pady=20)

    def _show_analytics(self):
        """Показать аналитику."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        header = Label(
            self.current_content_frame,
            text="📊 Аналитика",
            font=("Arial", 18, "bold"),
            bg="white",
            fg="#2c3e50",
        )
        header.pack(fill=X, padx=20, pady=(15, 10))

        placeholder = Label(
            self.current_content_frame,
            text="Здесь будет расширенная аналитика\n\n(В разработке)",
            font=("Arial", 14),
            bg="#f8f9fa",
            fg="#6c757d",
            padx=50,
            pady=100,
        )
        placeholder.pack(fill=BOTH, expand=True, padx=20, pady=20)

    def _show_theory_settings(self):
        """Показать настройки доступа к теории."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        header = Label(
            self.current_content_frame,
            text="⚙️ Настройки доступа к теории",
            font=("Arial", 18, "bold"),
            bg="white",
            fg="#2c3e50",
        )
        header.pack(fill=X, padx=20, pady=(15, 10))

        # Секция настроек теории
        theory_section = ctk.CTkFrame(
            self.current_content_frame,
            fg_color="#f8f9fa",
            corner_radius=15
        )
        theory_section.pack(fill=BOTH, expand=True, padx=20, pady=20)

        # Читаем текущее значение из perm.txt
        current_level = self._read_theory_level()

        # Контейнер для слайдера и информации
        slider_container = ctk.CTkFrame(theory_section, fg_color="white", corner_radius=10)
        slider_container.pack(pady=50, padx=50)

        # Текущий уровень (большой текст)
        self.theory_level_label = ctk.CTkLabel(
            slider_container,
            text=f"Текущий уровень: {current_level}",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=24, weight="bold"),
            text_color="#1976D2"
        )
        self.theory_level_label.pack(pady=(30, 20))

        # Слайдер
        self.theory_slider = ctk.CTkSlider(
            slider_container,
            from_=-1,
            to=2,
            number_of_steps=3,
            width=500,
            height=25,
            button_color="#1976D2",
            button_hover_color="#1565C0",
            progress_color="#64B5F6",
            fg_color="#E3F2FD",
            command=self._on_theory_slider_change
        )
        self.theory_slider.set(current_level)
        self.theory_slider.pack(pady=30, padx=50)

        # Метки под слайдером
        labels_frame = ctk.CTkFrame(slider_container, fg_color="transparent")
        labels_frame.pack(pady=(0, 20))

        label_positions = [
            ("-1", "Отключено"),
            ("0", "Уровень 0"),
            ("1", "Уровень 1"),
            ("2", "Уровень 2")
        ]

        for i, (val, text) in enumerate(label_positions):
            lbl = ctk.CTkLabel(
                labels_frame,
                text=text,
                font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=12, weight="bold"),
                text_color="#6c757d"
            )
            lbl.grid(row=0, column=i, padx=50)

        # Описание текущего уровня
        self.theory_description = ctk.CTkLabel(
            slider_container,
            text=self._get_level_description(current_level),
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=15),
            text_color="#495057",
            wraplength=600
        )
        self.theory_description.pack(pady=(20, 30))

        # Кнопка применить
        apply_button = ctk.CTkButton(
            slider_container,
            text="Применить изменения",
            width=250,
            height=50,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
            fg_color="#28a745",
            hover_color="#218838",
            corner_radius=10,
            command=self._save_theory_level
        )
        apply_button.pack(pady=(20, 40))

    def _show_admin_panel(self):
        """Показать панель администратора."""
        self._clear_content()
        self.current_content_frame = Frame(self.content_container, bg="white")
        self.current_content_frame.pack(fill=BOTH, expand=True)

        header = Label(
            self.current_content_frame,
            text="Панель администратора",
            font=("Arial", 18, "bold"),
            bg="white",
            fg="#2c3e50",
        )
        header.pack(fill=X, padx=20, pady=(15, 10))

        # Контейнер для кнопок администратора
        buttons_frame = Frame(self.current_content_frame, bg="white")
        buttons_frame.pack(fill=BOTH, expand=True, padx=40, pady=40)

        # Кнопка "Переписка с учениками"
        correspondence_btn = ctk.CTkButton(
            buttons_frame,
            text="Переписка с учениками",
            width=300,
            height=80,
            fg_color="#0078D4",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            corner_radius=10,
            command=self._show_correspondence
        )
        correspondence_btn.pack(pady=10)

        # Описание
        desc_label = Label(
            buttons_frame,
            text="Просмотр и управление перепиской с учениками",
            font=("Arial", 11),
            bg="white",
            fg="#666666",
        )
        desc_label.pack(pady=(0, 30))

    def _read_theory_level(self):
        """Читает текущий уровень доступа к теории из perm.txt."""
        try:
            perm_path = os.path.join(filepath, "teoriya", "perm.txt")
            if os.path.exists(perm_path):
                with open(perm_path, "r", encoding="utf-8") as f:
                    return int(f.read().strip())
            return 1  # Значение по умолчанию
        except Exception as e:
            print(f"Ошибка чтения уровня теории: {e}")
            return 1

    def _get_level_description(self, level):
        """Возвращает описание уровня доступа."""
        descriptions = {
            -1: "📛 Теория отключена для всех студентов",
            0: "📚 Доступ только для уровня 0 (средний балл ≤ 4.0)",
            1: "📖 Доступ для уровней 0-1 (средний балл ≤ 4.5)",
            2: "📗 Доступ для всех уровней (все студенты)"
        }
        return descriptions.get(int(level), "Неизвестный уровень")

    def _on_theory_slider_change(self, value):
        """Обработчик изменения слайдера."""
        level = int(round(value))
        self.theory_level_label.configure(text=f"Текущий уровень: {level}")
        self.theory_description.configure(text=self._get_level_description(level))

    def _save_theory_level(self):
        """Сохраняет новый уровень доступа к теории."""
        try:
            new_level = int(round(self.theory_slider.get()))
            old_level = self._read_theory_level()

            # Сохраняем в файл
            perm_path = os.path.join(filepath, "teoriya", "perm.txt")
            with open(perm_path, "w", encoding="utf-8") as f:
                f.write(str(new_level))

            # Логируем изменение
            utils.filelog(f"Изменен уровень доступа к теории: {old_level} → {new_level}")

            # Уведомление об успехе
            messagebox.showinfo(
                "Успешно",
                f"Уровень доступа к теории изменен на {new_level}\n\n{self._get_level_description(new_level)}"
            )

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить настройки:\n{e}")
            print(f"Ошибка сохранения уровня теории: {e}")


# ============================================================================
# ПАНЕЛЬ СТАТИСТИКИ КЛАССА (ВСТРАИВАЕМАЯ)
# ============================================================================
class ClassStatsPanel:
    """Встраиваемая панель статистики класса (работает внутри фрейма)."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = filepath
        self.current_students_data = []
        self._setup_style()
        self._create_widgets()
        self._load_initial_data()

    def _setup_style(self):
        """Настройка стилей."""
        self.style = ttk.Style()
        utils.setup_treeview_style(self.style)

    def _create_widgets(self):
        """Создание виджетов."""
        # Фрейм фильтров
        filter_frame = ttk.Frame(self.parent)
        filter_frame.pack(side=tk.TOP, fill=tk.X, padx=10, pady=10)

        ttk.Label(filter_frame, text="Класс:").grid(
            row=0, column=0, sticky=tk.W, padx=5
        )
        self.class_combobox = ttk.Combobox(
            filter_frame, values=utils.load_class_list(), width=10, state="readonly"
        )
        self.class_combobox.grid(row=0, column=1, padx=5)
        if self.class_combobox["values"]:
            self.class_combobox.set(self.class_combobox["values"][0])

        ttk.Label(filter_frame, text="Период с:").grid(row=0, column=2, padx=5)

        # Устанавливаем период по умолчанию: с 1 числа текущего месяца по текущую дату
        today = datetime.now()
        first_day_of_month = today.replace(day=1)

        self.start_date_entry = DateEntry(
            filter_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start_date_entry.set_date(first_day_of_month.date())
        self.start_date_entry.grid(row=0, column=3, padx=5)

        ttk.Label(filter_frame, text="по:").grid(row=0, column=4, padx=5)
        self.end_date_entry = DateEntry(
            filter_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end_date_entry.set_date(today.date())
        self.end_date_entry.grid(row=0, column=5, padx=5)

        # Кнопка обновления
        refresh_button = ttk.Button(
            filter_frame, text="Обновить", command=self._refresh_data
        )
        refresh_button.grid(row=0, column=6, padx=5)

        # Кнопка журнала
        self.journal_btn = tk.Button(
            filter_frame,
            text="Открыть журнал",
            command=self._open_journal,
            bg="#4caf50",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
        )
        self.journal_btn.grid(row=0, column=7, padx=15)

        self.count_label = ttk.Label(
            filter_frame,
            text="Учеников: 0",
            font=("Segoe UI", 10, "bold"),
            foreground="#555",
        )
        self.count_label.grid(row=0, column=9, padx=15)

        # Нижняя панель с кнопками
        bot_frame = ttk.Frame(self.parent)
        bot_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=10)

        ttk.Button(bot_frame, text="CSV", command=self._export_csv).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(
            bot_frame,
            text="Сформировать вариант по проблемам",
            command=self._generate_variant_pdf,
        ).pack(side=tk.LEFT, padx=5)
        ttk.Button(
            bot_frame, text="Подбор варианта", command=self._generate_custom_variant_pdf
        ).pack(side=tk.LEFT, padx=5)

        # Основная таблица (50% высоты)
        main_paned = ttk.PanedWindow(self.parent, orient=tk.VERTICAL)
        main_paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        table_frame = ttk.Frame(main_paned)
        main_paned.add(table_frame, weight=5)  # 50% высоты

        columns = (
            "№",
            "Вариант",
            "ФИО",
            "Оценка",
            "Дата",
            "Зад.1",
            "Зад.2",
            "Зад.3",
            "Зад.4",
            "Зад.5",
            "Зад.6",
            "Зад.7",
            "Зад.8",
            "Зад.9",
            "Зад.10",
            "Сумма",
            "Теория",
        )

        self.tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            style="Stats.Treeview",
            height=15,
        )

        # Настройка колонок
        self.tree.column("№", width=40, anchor=tk.CENTER)
        self.tree.column("Вариант", width=80, anchor=tk.CENTER)
        self.tree.column("ФИО", width=250, anchor=tk.W)
        self.tree.column("Оценка", width=60, anchor=tk.CENTER)
        self.tree.column("Дата", width=90, anchor=tk.CENTER)
        self.tree.column("Сумма", width=60, anchor=tk.CENTER)
        self.tree.column("Теория", width=60, anchor=tk.CENTER)

        for col in columns:
            self.tree.heading(col, text=col)
            if col.startswith("Зад"):
                self.tree.column(col, width=50, anchor=tk.CENTER)

        # Скроллбары
        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)

        # Обработка колеса мыши
        self.tree.bind(
            "<MouseWheel>",
            lambda e: self.tree.yview_scroll(int(-1 * (e.delta / 120)), "units"),
        )

        # График (50% высоты)
        self.chart_frame = ttk.Frame(main_paned)
        main_paned.add(self.chart_frame, weight=5)  # 50% высоты

        self.tree.bind("<Double-1>", self._on_tree_double_click)

    def _load_initial_data(self):
        """Загрузка начальных данных."""
        self._refresh_data()

    def _refresh_data(self):
        """Обновление данных."""
        selected_class = self.class_combobox.get().strip()
        if not selected_class:
            return

        try:
            start_date_str = self.start_date_entry.get()
            end_date_str = self.end_date_entry.get()
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror("Ошибка", "Некорректный формат даты")
            return

        # Загрузка данных из statistic.txt
        filename = self.filepath + "/variant/statistic.txt"
        raw_data_list = []

        try:
            with open(filename, "r", encoding="cp1251", errors="ignore") as file:
                for line in file:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue

                    data = line.split("|")
                    if len(data) < 49:
                        continue

                    class_name = data[3].strip()
                    try:
                        student_date = datetime.strptime(
                            data[2].strip(), "%Y-%m-%d"
                        ).date()
                    except ValueError:
                        continue

                    if (
                        class_name == selected_class
                        and start_date <= student_date <= end_date
                    ):
                        fio = f"{data[4].strip()} {data[5].strip()} {data[6].strip()}"
                        grade = data[48].strip()
                        if not grade.isdigit():
                            grade = "0"

                        raw_data_list.append(
                            {
                                "fio": fio,
                                "date": student_date,
                                "grade": int(grade),
                                "variant": data[0].strip(),
                                "scores": [
                                    data[27 + i].strip() if len(data) > 27 + i else "0"
                                    for i in range(10)
                                ],
                                "total": data[37].strip() if len(data) > 37 else "0",
                                "images": [
                                    data[7 + i].strip() if len(data) > 7 + i else ""
                                    for i in range(10)
                                ],
                                "answers": [
                                    data[17 + i].strip() if len(data) > 17 + i else "-"
                                    for i in range(10)
                                ],
                                "theory_total": int(data[-1].strip())
                                if len(data) > 50 and data[-1].strip().isdigit()
                                else 0,
                            }
                        )
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка чтения данных: {e}")
            return

        # Заполнение таблицы
        for item in self.tree.get_children():
            self.tree.delete(item)

        if not raw_data_list:
            self.count_label.configure(text="Учеников: 0")
            return

        # Сортировка по ФИО и дате
        raw_data_list.sort(key=lambda x: (x["fio"], x["date"]))

        self.current_students_data = raw_data_list

        # Добавление данных в таблицу с чередованием цветов
        for idx, item in enumerate(raw_data_list, 1):
            values = (
                (
                    idx,
                    item["variant"],
                    item["fio"],
                    item["grade"],
                    item["date"].strftime("%Y-%m-%d"),
                )
                + tuple(item["scores"])
                + (
                    item["total"],
                    item["theory_total"],
                )
            )

            # Чередование цветов
            tag = "evenrow" if idx % 2 == 0 else "oddrow"
            item_id = self.tree.insert("", tk.END, values=values, tags=(tag,))

            # Подсветка如果有 ошибок
            if "0" in item["scores"]:
                self.tree.item(item_id, tags=(tag, "has_zero"))

        # Настройка цветов строк
        self.tree.tag_configure("oddrow", background="white")
        self.tree.tag_configure("evenrow", background="#f4f4f4")
        self.tree.tag_configure("has_zero", background="#fff0f0")

        self.count_label.configure(text=f"Учеников: {len(raw_data_list)}")

        # Обновление графика
        self._update_chart()

    def _on_tree_double_click(self, event):
        """Обработка двойного клика - просмотр деталей."""
        selected_item = self.tree.selection()
        if not selected_item:
            return

        item_values = self.tree.item(selected_item[0])["values"]
        try:
            list_idx = int(item_values[0]) - 1
            student_info = self.current_students_data[list_idx]
        except:
            return

        # Создание окна с деталями
        d_win = tk.Toplevel(self.parent)
        d_win.title(f"Работа: {student_info['fio']}")
        d_win.geometry("900x800")

        tk.Label(
            d_win,
            text=f"{student_info['fio']} | Вариант: {student_info['variant']} | Оценка: {student_info['grade']} | Теория: {student_info.get('theory_total', 0)}",
            font=("Segoe UI", 12, "bold"),
            bg="#4a90e2",
            fg="white",
            pady=10,
        ).pack(fill=tk.X)

        canvas = tk.Canvas(d_win)
        sb = ttk.Scrollbar(d_win, orient="vertical", command=canvas.yview)
        fr = ttk.Frame(canvas)

        fr.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=fr, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        d_win.refs = []
        for i in range(10):
            f = ttk.LabelFrame(fr, text=f"Задание {i + 1}", padding=5)
            f.pack(fill=tk.X, padx=10, pady=5)

            img_name = student_info["images"][i]
            path = os.path.join(self.filepath, str(i + 1), img_name)

            if os.path.exists(path):
                try:
                    im = Image.open(path)
                    im.thumbnail((600, 400))
                    tk_im = ImageTk.PhotoImage(im)
                    d_win.refs.append(tk_im)
                    tk.Label(f, image=tk_im).pack()
                except:
                    pass

            ans = student_info["answers"][i]
            score = student_info["scores"][i]
            col = "green" if score == "1" else "red"
            tk.Label(
                f,
                text=f"Ответ: {ans} | Балл: {score}",
                fg=col,
                font=("Arial", 10, "bold"),
            ).pack()

        d_win.bind_all(
            "<MouseWheel>",
            lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"),
        )

    def _update_chart(self):
        """Обновление графика сумм баллов по заданиям."""
        # Очистка старого графика
        for widget in self.chart_frame.winfo_children():
            widget.destroy()

        if not self.current_students_data:
            return

        # Сбор сумм баллов по каждому заданию
        scores = []
        for s in self.current_students_data:
            try:
                scores.append([int(x) for x in s["scores"]])
            except:
                pass

        if not scores:
            return

        sums = np.sum(scores, axis=0)

        # Создание графика
        fig, ax = plt.subplots(figsize=(10, 2.5))
        bars = ax.bar(range(1, 11), sums, color="#4a90e2", alpha=0.8)
        ax.set_xticks(range(1, 11))
        ax.set_title("Сумма баллов по заданиям", fontsize=10)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

        # Добавление значений на столбцы
        for bar in bars:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height(),
                str(int(bar.get_height())),
                ha="center",
                va="bottom",
                fontsize=8,
            )

        fig.tight_layout()
        cv = FigureCanvasTkAgg(fig, master=self.chart_frame)
        cv.draw()
        cv.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def _open_journal(self):
        """Открыть журнал класса."""
        selected_class = self.class_combobox.get().strip()
        if not selected_class:
            messagebox.showwarning("Внимание", "Выберите класс")
            return

        try:
            start_date = datetime.strptime(
                self.start_date_entry.get(), "%Y-%m-%d"
            ).date()
            end_date = datetime.strptime(self.end_date_entry.get(), "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror("Ошибка", "Некорректный формат даты")
            return

        # Фильтрация данных
        raw_data_list = []
        filename = self.filepath + "/variant/statistic.txt"
        try:
            with open(filename, "r", encoding="cp1251", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    data = line.split("|")
                    if len(data) < 49:
                        continue
                    if data[3].strip() != selected_class:
                        continue
                    try:
                        student_date = datetime.strptime(
                            data[2].strip(), "%Y-%m-%d"
                        ).date()
                    except ValueError:
                        continue
                    if not (start_date <= student_date <= end_date):
                        continue

                    fio = f"{data[4].strip()} {data[5].strip()} {data[6].strip()}"
                    grade = data[48].strip()
                    if not grade.isdigit():
                        grade = "0"
                    raw_data_list.append(
                        {"fio": fio, "date": student_date, "grade": int(grade)}
                    )
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка чтения данных: {e}")
            return

        if not raw_data_list:
            messagebox.showinfo("Информация", "Нет данных за выбранный период")
            return

        # День недели урока
        lesson_day_of_week = None
        if "8" in selected_class:
            lesson_day_of_week = 4
        elif "9" in selected_class:
            lesson_day_of_week = 2

        journal_data = {}
        all_dates_objs = []
        curr_date = start_date
        while curr_date <= end_date:
            all_dates_objs.append(curr_date)
            curr_date += timedelta(days=1)

        # Загрузка учеников
        try:
            uch_path = os.path.join(self.filepath, "ucheniki.txt")
            all_classes = {}
            if os.path.exists(uch_path):
                with open(uch_path, "r", encoding="cp1251") as file:
                    for line in file:
                        parts = line.strip().split("\t")
                        if len(parts) >= 6:
                            kl, ln, fn, oc = parts[0], parts[1], parts[2], parts[3]
                            if kl not in all_classes:
                                all_classes[kl] = {}
                            if ln not in all_classes[kl]:
                                all_classes[kl][ln] = []
                            all_classes[kl][ln].append((fn, oc))

            target_students = None
            if selected_class in all_classes:
                target_students = all_classes[selected_class]
            else:
                norm_cls = selected_class.replace(" ", "").lower()
                for key, val in all_classes.items():
                    if key.replace(" ", "").lower() == norm_cls:
                        target_students = val
                        break

            if target_students:
                for surname, details_list in target_students.items():
                    for name, patronymic in details_list:
                        full_name = f"{surname} {name} {patronymic}".strip()
                        journal_data[full_name] = {}
        except Exception as e:
            print(f"Ошибка чтения ucheniki.txt: {e}")

        # Накладываем оценки
        for item in raw_data_list:
            fio = item["fio"]
            if fio not in journal_data:
                journal_data[fio] = {}
            if start_date <= item["date"] <= end_date:
                if item["date"] not in journal_data[fio]:
                    journal_data[fio][item["date"]] = []
                journal_data[fio][item["date"]].append(item["grade"])

        # Отрисовка журнала
        date_columns_map = {d: d.strftime("%d.%m") for d in all_dates_objs}
        sorted_columns_str = [date_columns_map[d] for d in all_dates_objs]

        j_win = tk.Toplevel(self.parent)
        j_win.title(
            f"Журнал: {selected_class} ({start_date.strftime('%d.%m')} - {end_date.strftime('%d.%m')})"
        )
        j_win.geometry("1100x600")
        j_win.configure(bg="#f0f0f0")

        toolbar = tk.Frame(j_win, bg="#e1e1e1", height=40)
        toolbar.pack(fill=tk.X)

        tree_cont = tk.Frame(j_win)
        tree_cont.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        j_cols = ["fio"] + sorted_columns_str + ["avg"]
        j_style = ttk.Style()
        j_style.configure("Journal.Treeview", rowheight=30, font=("Arial", 10))
        j_style.configure(
            "Journal.Treeview.Heading", font=("Arial", 10, "bold"), background="#ddd"
        )

        j_tree = ttk.Treeview(
            tree_cont, columns=j_cols, show="headings", style="Journal.Treeview"
        )
        j_tree.heading("fio", text="Фамилия Имя Отчество")
        j_tree.column("fio", width=250, anchor=tk.W, minwidth=150)

        for d_obj in all_dates_objs:
            col_name = date_columns_map[d_obj]
            if lesson_day_of_week is not None and d_obj.weekday() == lesson_day_of_week:
                header_text = f"{col_name} *"
            else:
                header_text = col_name
            j_tree.heading(col_name, text=header_text)
            j_tree.column(col_name, width=60, anchor=tk.CENTER, minwidth=50)

        j_tree.heading("avg", text="Ср.")
        j_tree.column("avg", width=60, anchor=tk.CENTER, minwidth=50)

        vsb_j = ttk.Scrollbar(tree_cont, orient="vertical", command=j_tree.yview)
        hsb_j = ttk.Scrollbar(tree_cont, orient="horizontal", command=j_tree.xview)
        j_tree.configure(yscrollcommand=vsb_j.set, xscrollcommand=hsb_j.set)
        j_tree.grid(row=0, column=0, sticky="nsew")
        vsb_j.grid(row=0, column=1, sticky="ns")
        hsb_j.grid(row=1, column=0, sticky="ew")
        tree_cont.grid_rowconfigure(0, weight=1)
        tree_cont.grid_columnconfigure(0, weight=1)

        j_tree.tag_configure("oddrow", background="#ffffff")
        j_tree.tag_configure("evenrow", background="#f2f6fc")
        j_tree.tag_configure("few_grades", background="#ffcccb")

        sorted_students = sorted(journal_data.keys())
        for idx, student in enumerate(sorted_students):
            row_vals = [student]
            sum_grades = 0
            count_grades = 0
            for d_obj in all_dates_objs:
                grades = journal_data[student].get(d_obj, [])
                if grades:
                    row_vals.append(", ".join(map(str, grades)))
                    for g in grades:
                        try:
                            sum_grades += int(g)
                            count_grades += 1
                        except:
                            pass
                else:
                    row_vals.append("")
            if count_grades > 0:
                row_vals.append(f"{sum_grades / count_grades:.2f}")
            else:
                row_vals.append("-")
            row_tag = "evenrow" if idx % 2 == 0 else "oddrow"
            j_tree.insert("", "end", values=row_vals, tags=(row_tag,))

        def save_journal_excel():
            default_name = f"{selected_class}_{start_date.strftime('%d.%m')}-{end_date.strftime('%d.%m')}.xlsx"
            filename = filedialog.asksaveasfilename(
                defaultextension=".xlsx",
                filetypes=[("Excel files", "*.xlsx")],
                initialfile=default_name,
            )
            if not filename:
                return
            try:
                excel_data = []
                date_headers = [d.strftime("%d.%m") for d in all_dates_objs]
                for student in sorted_students:
                    row_dict = {"ФИО": student}
                    sum_grades, count_grades = 0, 0
                    for d_obj in all_dates_objs:
                        d_header = d_obj.strftime("%d.%m")
                        grades = journal_data[student].get(d_obj, [])
                        if grades:
                            row_dict[d_header] = ", ".join(map(str, grades))
                            for g in grades:
                                try:
                                    sum_grades += int(g)
                                    count_grades += 1
                                except:
                                    pass
                        else:
                            row_dict[d_header] = ""
                    row_dict["Ср. оценка"] = (
                        round(sum_grades / count_grades, 2) if count_grades > 0 else "-"
                    )
                    excel_data.append(row_dict)

                df = pd.DataFrame(excel_data)
                cols_order = ["ФИО"] + date_headers + ["Ср. оценка"]
                df = df[cols_order]
                with pd.ExcelWriter(filename, engine="openpyxl") as writer:
                    df.to_excel(
                        writer, sheet_name=f"Журнал {selected_class}", index=False
                    )
                messagebox.showinfo("Успех", f"Файл сохранен: {filename}")
            except Exception as e:
                messagebox.showerror("Ошибка", f"Ошибка Excel: {e}")

        btn_excel = tk.Button(
            toolbar,
            text="Скачать Excel",
            command=save_journal_excel,
            bg="white",
            fg="#2e7d32",
            relief="groove",
            padx=10,
            font=("Segoe UI", 9, "bold"),
        )
        btn_excel.pack(side=tk.LEFT, padx=5, pady=5)

        tk.Button(
            toolbar,
            text="Закрыть",
            command=j_win.destroy,
            bg="#555",
            fg="white",
            relief="groove",
            padx=10,
        ).pack(side=tk.RIGHT, padx=10, pady=5)

    def _export_csv(self):
        """Экспорт в CSV."""
        if not self.current_students_data:
            messagebox.showwarning("Внимание", "Сначала загрузите данные")
            return

        fp = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV files", "*.csv")]
        )
        if fp:
            with open(fp, "w", newline="", encoding="utf-8-sig") as f:
                wr = csv.writer(f)
                columns = (
                    ["№", "Вариант", "ФИО", "Оценка", "Дата"]
                    + [f"Зад.{i}" for i in range(1, 11)]
                    + ["Сумма", "Теория"]
                )
                wr.writerow(columns)
                for idx, item in enumerate(self.current_students_data, 1):
                    row = (
                        [
                            idx,
                            item["variant"],
                            item["fio"],
                            item["grade"],
                            item["date"].strftime("%Y-%m-%d"),
                        ]
                        + item["scores"]
                        + [
                            item["total"],
                            item["theory_total"],
                        ]
                    )
                    wr.writerow(row)
            messagebox.showinfo("OK", "Сохранено в CSV")

    def _generate_variant_pdf(self):
        """Генерация PDF варианта по проблемным заданиям."""
        if not self.current_students_data:
            messagebox.showwarning("Внимание", "Сначала загрузите данные")
            return

        # 1. Определяем задания, в которых меньше всего правильных решений
        num_tasks = 10
        task_sums = [0] * num_tasks
        for student in self.current_students_data:
            for i in range(num_tasks):
                try:
                    task_sums[i] += int(student["scores"][i])
                except (IndexError, ValueError):
                    pass

        # Вычисляем среднее количество решений по всем заданиям
        avg_solutions = sum(task_sums) / num_tasks
        # Выбираем задания, где результат ниже среднего
        weak_tasks = [i for i, val in enumerate(task_sums) if val < avg_solutions]

        # Если все задания решены идеально, возьмем топ-3 по худшим результатам
        if not weak_tasks or len(weak_tasks) < 1:
            weak_tasks = sorted(range(num_tasks), key=lambda i: task_sums[i])[:3]

        # 2. Сбор изображений заданий (по 3 штуки для каждого слабого типа)
        tasks_to_print = []
        for task_idx in weak_tasks:
            available_imgs = list(
                set(
                    [
                        s["images"][task_idx]
                        for s in self.current_students_data
                        if s["images"][task_idx]
                    ]
                )
            )
            random.shuffle(available_imgs)

            selected_for_task = available_imgs[:3]
            for img_name in selected_for_task:
                img_path = os.path.join(self.filepath, str(task_idx + 1), img_name)
                if os.path.exists(img_path):
                    tasks_to_print.append((task_idx + 1, img_path))

        if not tasks_to_print:
            messagebox.showinfo(
                "Инфо", "Не удалось найти файлы изображений для выбранных заданий"
            )
            return

        # 3. Генерация PDF файла
        pdf_path = os.path.join(self.filepath, "generated_variant.pdf")
        c = pdf_canvas.Canvas(pdf_path, pagesize=A4)
        width, height = A4

        # Регистрация шрифта для кириллицы
        font_path = "C:\\Windows\\Fonts\\arial.ttf"
        if os.path.exists(font_path):
            pdfmetrics.registerFont(TTFont("Arial", font_path))
            c.setFont("Arial", 14)
        else:
            c.setFont("Helvetica", 14)

        y = height - 50
        c.drawString(
            50,
            y,
            f"Вариант для работы над ошибками (Класс: {self.class_combobox.get()})",
        )
        y -= 30

        for t_num, img_path in tasks_to_print:
            if y < 150:
                c.showPage()
                if os.path.exists(font_path):
                    c.setFont("Arial", 12)
                y = height - 50

            c.drawString(50, y, f"Задание №{t_num}:")
            y -= 20

            try:
                img = Image.open(img_path)
                i_w, i_h = img.size
                aspect = i_h / i_w
                draw_w = 500
                draw_h = draw_w * aspect

                if y - draw_h < 50:
                    c.showPage()
                    y = height - 50

                c.drawImage(img_path, 50, y - draw_h, width=draw_w, height=draw_h)
                y -= draw_h + 40
            except Exception as e:
                c.drawString(50, y, f"[Ошибка загрузки изображения: {img_path}]")
                y -= 30

        c.save()

        # 4. Открытие файла
        if os.name == "nt":
            os.startfile(pdf_path)
        else:
            subprocess.run(["xdg-open", pdf_path])

    def _generate_custom_variant_pdf(self):
        """Генерация пользовательского варианта."""
        if not self.current_students_data:
            messagebox.showwarning("Внимание", "Сначала загрузите данные")
            return

        # Создаем диалоговое окно для выбора количества заданий
        dlg = ctk.CTkToplevel(nachalo)
        dlg.title("Подбор варианта")
        dlg.geometry("500x650")
        dlg.resizable(False, False)
        _safe_grab_set(dlg)  # Модальное окно

        # Заголовок
        ctk.CTkLabel(
            dlg,
            text="Пакетное формирование вариантов",
            font=ctk.CTkFont(size=20, weight="bold"),
        ).pack(pady=20)

        # Фрейм со скроллом для заданий
        scroll_frame = ctk.CTkScrollableFrame(dlg, height=300)
        scroll_frame.pack(fill="both", expand=False, padx=20, pady=(0, 10))

        entries = []

        for i in range(1, 11):
            row = ctk.CTkFrame(scroll_frame)
            row.pack(fill="x", pady=6, padx=10)

            ctk.CTkLabel(
                row,
                text=f"Задание {i}",
                font=ctk.CTkFont(size=14, weight="bold"),
                width=100,
            ).pack(side="left", padx=(10, 15))

            e = ctk.CTkEntry(row, width=80, height=35, font=ctk.CTkFont(size=14))
            e.insert(0, "0")
            e.pack(side="left")
            entries.append(e)

        # Количество вариантов
        count_frame = ctk.CTkFrame(dlg)
        count_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(
            count_frame,
            text="Количество вариантов:",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left", padx=(10, 10))

        count_entry = ctk.CTkEntry(
            count_frame, width=100, height=35, font=ctk.CTkFont(size=14)
        )
        count_entry.insert(0, "1")
        count_entry.pack(side="left")

        # Кнопки управления заданиями
        btn_frame_tasks = ctk.CTkFrame(dlg)
        btn_frame_tasks.pack(fill="x", padx=20, pady=(0, 15))

        def fill_all():
            for e in entries:
                e.delete(0, "end")
                e.insert(0, "1")

        def clear_all():
            for e in entries:
                e.delete(0, "end")
                e.insert(0, "0")

        ctk.CTkButton(
            btn_frame_tasks,
            text="Заполнить всё (по 1)",
            command=fill_all,
            fg_color="#4CAF50",
            width=180,
        ).pack(side="left", padx=10)
        ctk.CTkButton(
            btn_frame_tasks,
            text="Убрать всё",
            command=clear_all,
            fg_color="#f44336",
            width=150,
        ).pack(side="right", padx=10)

        # Прогресс-бар
        progress_frame = ctk.CTkFrame(dlg)
        progress_frame.pack(fill="x", padx=20, pady=10)
        progress_frame.pack_forget()

        progress_label = ctk.CTkLabel(
            progress_frame, text="", font=ctk.CTkFont(size=14)
        )
        progress_label.pack(pady=10)

        progress_bar = ctk.CTkProgressBar(progress_frame, height=20)
        progress_bar.pack(fill="x", padx=20, pady=(0, 10))
        progress_bar.set(0)

        done_btn = ctk.CTkButton(progress_frame, text="Закрыть", width=200)
        done_btn.pack(pady=10)
        done_btn.pack_forget()

        # Кнопка генерации
        def start_generation():
            try:
                counts = [int(e.get()) for e in entries]
                num_variants = int(count_entry.get())
            except ValueError:
                messagebox.showerror("Ошибка", "Введите корректные числа")
                return

            if sum(counts) == 0:
                messagebox.showwarning("Внимание", "Выберите хотя бы одно задание")
                return

            # Показываем прогресс
            progress_frame.pack(fill="x", padx=20, pady=10)
            progress_label.configure(text="Генерация вариантов...")
            progress_bar.set(0)
            done_btn.pack_forget()

            # Запуск генерации в отдельном потоке
            def gen_thread():
                try:
                    generate_variants_batch(
                        counts,
                        num_variants,
                        progress_bar,
                        progress_label,
                        done_btn,
                        dlg,
                    )
                except Exception as e:
                    progress_label.configure(text=f"Ошибка: {e}")

            threading.Thread(target=gen_thread, daemon=True).start()

        ctk.CTkButton(
            dlg,
            text="Сформировать",
            command=start_generation,
            fg_color="#4a90e2",
            width=200,
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(pady=10)


# ============================================================================
# ПАНЕЛЬ ИНДИВИДУАЛЬНОГО АНАЛИЗА (ВСТРАИВАЕМАЯ)
# ============================================================================
class IndividualAnalysisPanel:
    """Встраиваемая панель индивидуального анализа ученика."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = filepath
        self.students_data = []
        self.combined_data = []
        self.period1_data = []
        self.period2_data = []
        self.tree = None
        self.chart_frame = None
        self.fig = None
        self.canvas = None
        self._setup_style()
        self.students_data = utils.load_student_data()
        self._create_widgets()
        self._set_default_dates()
        self._load_and_display_data()

    def _setup_style(self):
        """Настройка стилей."""
        self.style = ttk.Style()
        self.style.theme_use("clam")
        self.style.configure(
            "Custom.Treeview",
            background="white",
            foreground="black",
            fieldbackground="white",
            rowheight=25,
            font=("Arial", 9),
        )
        self.style.configure(
            "Custom.Treeview.Heading",
            background="#4a90e2",
            foreground="white",
            font=("Arial", 10, "bold"),
        )
        self.style.map(
            "Custom.Treeview",
            background=[("selected", "#e3f2fd")],
            foreground=[("selected", "black")],
        )

    def _get_class_list(self):
        """Получить список классов."""
        try:
            return sorted(set(student[0] for student in self.students_data))
        except:
            return []

    def _get_surnames_for_class(self, class_name):
        """Получить список фамилий для класса."""
        return sorted(
            set(
                student[1]
                for student in self.students_data
                if len(student) > 1 and student[0] == class_name
            )
        )

    def _get_names_patronymics(self, class_name, surname):
        """Получить имена и отчества для класса+фамилии."""
        matching = [
            student
            for student in self.students_data
            if len(student) > 3 and student[0] == class_name and student[1] == surname
        ]
        names = sorted(set(s[2] for s in matching if len(s) > 2))
        patronymics = sorted(set(s[3] for s in matching if len(s) > 3))
        return names, patronymics

    def _on_class_changed(self, event=None):
        """При выборе класса — обновить список фамилий."""
        selected_class = self.class_var.get()
        surnames = self._get_surnames_for_class(selected_class)
        self.surname_combobox["values"] = surnames
        self.surname_var.set("")
        self.name_var.set("")
        self.patronymic_var.set("")
        self.name_combobox["values"] = []
        self.patronymic_combobox["values"] = []
        self._load_and_display_data()

    def _on_surname_changed(self, event=None):
        """При выборе фамилии — обновить имена и отчества."""
        selected_class = self.class_var.get()
        selected_surname = self.surname_var.get()
        if not selected_surname:
            return
        names, patronymics = self._get_names_patronymics(
            selected_class, selected_surname
        )
        self.name_combobox["values"] = names
        self.patronymic_combobox["values"] = patronymics
        self.name_var.set("")
        self.patronymic_var.set("")
        self._load_and_display_data()

    def _on_name_changed(self, event=None):
        """При выборе имени — загрузить данные."""
        self._load_and_display_data()

    def _set_default_dates(self):
        """Установка дат по умолчанию."""
        today = datetime.now().date()
        # Первый период: предыдущий месяц
        if today.month == 1:
            first_month = datetime(today.year - 1, 12, 1).date()
            last_day = (datetime(today.year, 1, 1) - timedelta(days=1)).day
            last_month = datetime(today.year - 1, 12, last_day).date()
        else:
            first_month = datetime(today.year, today.month - 1, 1).date()
            last_day = (datetime(today.year, today.month, 1) - timedelta(days=1)).day
            last_month = datetime(today.year, today.month - 1, last_day).date()

        self.start_date1_entry.set_date(first_month)
        self.end_date1_entry.set_date(last_month)
        # Второй период: текущий месяц
        self.start_date2_entry.set_date(datetime(today.year, today.month, 1).date())
        self.end_date2_entry.set_date(today)

    def _create_widgets(self):
        """Создание виджетов."""
        # Фрейм фильтров
        filter_frame = ttk.Frame(self.parent)
        filter_frame.pack(side=tk.TOP, fill=tk.X, padx=10, pady=10)

        # Переменные
        self.class_var = tk.StringVar()
        self.surname_var = tk.StringVar()
        self.name_var = tk.StringVar()
        self.patronymic_var = tk.StringVar()

        # Первая строка: класс, фамилия, имя, отчество
        ttk.Label(filter_frame, text="Класс:").grid(
            row=0, column=0, sticky=tk.W, padx=5
        )
        class_values = self._get_class_list()
        self.class_combobox = ttk.Combobox(
            filter_frame,
            textvariable=self.class_var,
            width=10,
            values=class_values,
            state="readonly",
        )
        self.class_combobox.grid(row=0, column=1, padx=5)
        if class_values:
            self.class_combobox.set(class_values[0])

        ttk.Label(filter_frame, text="Фамилия:").grid(
            row=0, column=2, sticky=tk.W, padx=5
        )
        self.surname_combobox = ttk.Combobox(
            filter_frame, textvariable=self.surname_var, width=12, state="readonly"
        )
        self.surname_combobox.grid(row=0, column=3, padx=5)

        ttk.Label(filter_frame, text="Имя:").grid(row=0, column=4, sticky=tk.W, padx=5)
        self.name_combobox = ttk.Combobox(
            filter_frame, textvariable=self.name_var, width=12, state="readonly"
        )
        self.name_combobox.grid(row=0, column=5, padx=5)

        ttk.Label(filter_frame, text="Отчество:").grid(
            row=0, column=6, sticky=tk.W, padx=5
        )
        self.patronymic_combobox = ttk.Combobox(
            filter_frame, textvariable=self.patronymic_var, width=12, state="readonly"
        )
        self.patronymic_combobox.grid(row=0, column=7, padx=5)

        # Привязка событий обновления списков
        self.class_combobox.bind("<<ComboboxSelected>>", self._on_class_changed)
        self.surname_combobox.bind("<<ComboboxSelected>>", self._on_surname_changed)
        self.name_combobox.bind("<<ComboboxSelected>>", self._on_name_changed)
        self.patronymic_combobox.bind(
            "<<ComboboxSelected>>", self._load_and_display_data
        )

        # Вторая строка: периоды
        period_font = ("Arial", 8)

        ttk.Label(filter_frame, text="Период 1:", font=period_font).grid(
            row=1, column=0, sticky=tk.W, padx=2, pady=5
        )
        ttk.Label(filter_frame, text="с:", font=period_font).grid(
            row=1, column=1, sticky=tk.W, padx=2
        )
        self.start_date1_entry = DateEntry(
            filter_frame,
            width=10,
            background="darkblue",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start_date1_entry.grid(row=1, column=2, padx=2, pady=5)

        ttk.Label(filter_frame, text="по:", font=period_font).grid(
            row=1, column=3, sticky=tk.W, padx=2
        )
        self.end_date1_entry = DateEntry(
            filter_frame,
            width=10,
            background="darkblue",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end_date1_entry.grid(row=1, column=4, padx=2, pady=5)

        ttk.Label(filter_frame, text="Период 2:", font=period_font).grid(
            row=1, column=5, sticky=tk.W, padx=5, pady=5
        )
        ttk.Label(filter_frame, text="с:", font=period_font).grid(
            row=1, column=6, sticky=tk.W, padx=2
        )
        self.start_date2_entry = DateEntry(
            filter_frame,
            width=10,
            background="darkblue",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start_date2_entry.grid(row=1, column=7, padx=2, pady=5)

        ttk.Label(filter_frame, text="по:", font=period_font).grid(
            row=1, column=8, sticky=tk.W, padx=2
        )
        self.end_date2_entry = DateEntry(
            filter_frame,
            width=10,
            background="darkblue",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end_date2_entry.grid(row=1, column=8, padx=2, pady=5)

        # Кнопка обновления
        self.refresh_button = ttk.Button(filter_frame, text="Обновить", width=12)
        self.refresh_button.grid(row=1, column=10, padx=5, pady=5)

        # Метки количества записей
        self.count_label1 = ttk.Label(filter_frame, text="П1: 0", font=("Arial", 8))
        self.count_label1.grid(row=1, column=11, padx=5, pady=5)
        self.count_label2 = ttk.Label(filter_frame, text="П2: 0", font=("Arial", 8))
        self.count_label2.grid(row=1, column=12, padx=5, pady=5)

        # Таблица
        table_frame = ttk.Frame(self.parent)
        table_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=10)

        columns = (
            "№",
            "Вариант",
            "ФИО",
            "Дата",
            "Класс",
            "Оценка",
            "Зад.1",
            "Зад.2",
            "Зад.3",
            "Зад.4",
            "Зад.5",
            "Зад.6",
            "Зад.7",
            "Зад.8",
            "Зад.9",
            "Зад.10",
            "Сумма",
            "Теория",
        )

        self.tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            style="Custom.Treeview",
            height=20,
        )

        column_widths = {
            "№": 40,
            "Вариант": 60,
            "ФИО": 200,
            "Дата": 90,
            "Класс": 60,
            "Оценка": 60,
            "Сумма": 60,
        }

        for col in columns:
            self.tree.heading(col, text=col)
            if col in column_widths:
                self.tree.column(col, width=column_widths[col], anchor=tk.CENTER)
            elif col.startswith("Зад."):
                self.tree.column(col, width=80, anchor=tk.CENTER)
            else:
                self.tree.column(col, width=100, anchor=tk.CENTER)

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        hsb = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

        table_frame.grid_rowconfigure(0, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)

        # График
        bottom_container = ttk.Frame(self.parent)
        bottom_container.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=10)

        self.chart_frame = ttk.Frame(bottom_container, height=300)
        self.chart_frame.pack(side=tk.TOP, fill=tk.X, padx=0, pady=(0, 10))
        self.chart_frame.pack_propagate(False)

        # Кнопки
        button_frame = ttk.Frame(bottom_container)
        button_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=0, pady=0)

        export_button = ttk.Button(
            button_frame, text="Экспорт в CSV", command=self._export_to_csv
        )
        export_button.pack(side=tk.LEFT, padx=10, pady=10)

        clear_button = ttk.Button(
            button_frame, text="Очистить фильтры", command=self._clear_filters
        )
        clear_button.pack(side=tk.LEFT, padx=10, pady=10)

        # Привязки событий
        self.class_combobox.bind("<<ComboboxSelected>>", self._update_surname_list)
        self.surname_combobox.bind(
            "<<ComboboxSelected>>", self._update_name_patronymic_list
        )
        self.name_combobox.bind(
            "<<ComboboxSelected>>", self._on_name_or_patronymic_change
        )
        self.patronymic_combobox.bind(
            "<<ComboboxSelected>>", self._on_name_or_patronymic_change
        )
        self.start_date1_entry.bind("<<DateEntrySelected>>", self._on_period_change)
        self.end_date1_entry.bind("<<DateEntrySelected>>", self._on_period_change)
        self.start_date2_entry.bind("<<DateEntrySelected>>", self._on_period_change)
        self.end_date2_entry.bind("<<DateEntrySelected>>", self._on_period_change)
        self.refresh_button.config(command=self._load_and_display_data)

    def _update_surname_list(self, event=None):
        """Обновить список фамилий при выборе класса."""
        selected_class = self.class_var.get()
        surnames = sorted(
            set(
                student[1]
                for student in self.students_data
                if student[0] == selected_class
            )
        )
        self.surname_combobox["values"] = surnames
        self.surname_var.set("")
        self.name_var.set("")
        self.patronymic_var.set("")
        self._load_and_display_data()

    def _update_name_patronymic_list(self, event=None):
        """Обновить список имен и отчеств."""
        selected_class = self.class_var.get()
        selected_surname = self.surname_var.get()

        matching_students = [
            student
            for student in self.students_data
            if student[0] == selected_class and student[1] == selected_surname
        ]

        names = sorted(set(student[2] for student in matching_students))
        patronymics = sorted(set(student[3] for student in matching_students))

        self.name_combobox["values"] = names
        self.patronymic_combobox["values"] = patronymics
        self.name_var.set("")
        self.patronymic_var.set("")
        self._load_and_display_data()

    def _on_name_or_patronymic_change(self, event=None):
        """При выборе имени или отчества."""
        self._load_and_display_data()

    def _on_period_change(self, event=None):
        """При изменении периода."""
        self._load_and_display_data()

    def _clear_filters(self):
        """Очистить фильтры."""
        self.class_var.set("")
        self.surname_var.set("")
        self.name_var.set("")
        self.patronymic_var.set("")
        self._load_and_display_data()

    def _export_to_csv(self):
        """Экспорт в CSV."""
        file_path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV файлы", "*.csv"), ("Все файлы", "*.*")],
        )
        if file_path:
            with open(file_path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                headers = [
                    self.tree.heading(col)["text"] for col in self.tree["columns"]
                ]
                writer.writerow(headers)
                for item in self.tree.get_children():
                    writer.writerow(self.tree.item(item)["values"])
            messagebox.showinfo("Успех", f"Данные экспортированы в {file_path}")

    def _load_and_display_data(self):
        """Загрузка и отображение данных."""
        for item in self.tree.get_children():
            self.tree.delete(item)

        filename = self.filepath + "/variant/statistic.txt"
        selected_class = self.class_var.get()
        selected_student_fio = f"{self.surname_var.get()} {self.name_var.get()} {self.patronymic_var.get()} ".strip()

        try:
            start1 = datetime.strptime(self.start_date1_entry.get(), "%Y-%m-%d").date()
            end1 = datetime.strptime(self.end_date1_entry.get(), "%Y-%m-%d").date()
            start2 = datetime.strptime(self.start_date2_entry.get(), "%Y-%m-%d").date()
            end2 = datetime.strptime(self.end_date2_entry.get(), "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror(
                "Ошибка", "Некорректный формат даты в одном из периодов"
            )
            return

        combined_start = min(start1, start2)
        combined_end = max(end1, end2)

        # Чтение файла
        try:
            encodings = ["utf-8", "cp1251", "windows-1251", "utf-8-sig"]
            file_content = None
            for encoding in encodings:
                try:
                    with open(filename, "r", encoding=encoding) as file:
                        file_content = file.readlines()
                    break
                except (UnicodeDecodeError, UnicodeError):
                    continue
            if file_content is None:
                with open(filename, "r", encoding="utf-8", errors="ignore") as file:
                    file_content = file.readlines()
        except FileNotFoundError:
            messagebox.showerror("Ошибка", f"Файл не найден: {filename}")
            return
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка при чтении файла: {str(e)}")
            return

        def parse_student(line):
            """Парсит строку в словарь."""
            if not line.strip() or line.startswith("#"):
                return None
            data = line.split("|")
            if len(data) < 49:
                return None

            class_name = data[3].strip()
            try:
                student_date = datetime.strptime(data[2].strip(), "%Y-%m-%d").date()
            except ValueError:
                return None

            if selected_class and class_name != selected_class:
                return None

            fio = f"{data[4].strip()} {data[5].strip()} {data[6].strip()} "
            if selected_student_fio and selected_student_fio.lower() not in fio.lower():
                return None

            scores_with_time = []
            for i in range(10):
                score = data[27 + i].strip() if len(data) > 27 + i else "0"
                time_val = data[38 + i].strip() if len(data) > 38 + i else "00:00"
                scores_with_time.append(f"{score} ({time_val})")

            total_score = data[37].strip() if len(data) > 37 else "0"
            grade = data[48].strip() if len(data) > 48 else "-"
            theory = data[50].strip() if len(data) > 50 else "0"

            return {
                "variant": data[0].strip(),
                "fio": fio,
                "date": student_date.strftime("%Y-%m-%d"),
                "class": class_name,
                "grade": grade,
                "scores": scores_with_time,
                "total": total_score,
                "raw_scores": [
                    data[27 + i].strip() if len(data) > 27 + i else "0"
                    for i in range(10)
                ],
                "theory_total": theory,
                "date_obj": student_date,
            }

        combined = []
        p1 = []
        p2 = []

        for line in file_content:
            student = parse_student(line)
            if student is None:
                continue

            if combined_start <= student["date_obj"] <= combined_end:
                combined.append(student)

            if start1 <= student["date_obj"] <= end1:
                p1.append(student)
            if start2 <= student["date_obj"] <= end2:
                p2.append(student)

        self.combined_data = combined
        self.period1_data = p1
        self.period2_data = p2

        self.count_label1.config(text=f"П1: {len(p1)}")
        self.count_label2.config(text=f"П2: {len(p2)}")

        # Заполняем таблицу
        for idx, student in enumerate(combined, start=1):
            row_data = (
                [
                    idx,
                    student["variant"],
                    student["fio"],
                    student["date"],
                    student["class"],
                    student["grade"],
                ]
                + student["scores"]
                + [student["total"], student["theory_total"]]
            )

            tag = "evenrow" if idx % 2 == 0 else "oddrow"
            item_id = self.tree.insert("", "end", values=row_data, tags=(tag,))

            if any(score == "0" for score in student["raw_scores"]):
                self.tree.item(item_id, tags=(tag, "has_zero"))

        self.tree.tag_configure("oddrow", background="#f9f9f9")
        self.tree.tag_configure("evenrow", background="white")
        self.tree.tag_configure("has_zero", background="#ffebee")

        # Обновляем график
        self._update_task_histogram()

    def _update_task_histogram(self):
        """Обновляет гистограмму: накопленные столбцы в синей гамме."""
        for widget in self.chart_frame.winfo_children():
            widget.destroy()

        if not self.period1_data and not self.period2_data:
            ttk.Label(
                self.chart_frame,
                text="Нет данных для отображения графика",
                font=("Arial", 12),
            ).pack(expand=True)
            return

        def calc_correct_incorrect(data):
            correct = [0] * 10
            incorrect = [0] * 10
            for student in data:
                for i in range(10):
                    try:
                        score = int(student["raw_scores"][i])
                        if score == 1:
                            correct[i] += 1
                        else:
                            incorrect[i] += 1
                    except (IndexError, ValueError):
                        incorrect[i] += 1
            return correct, incorrect

        correct1, incorrect1 = calc_correct_incorrect(self.period1_data)
        correct2, incorrect2 = calc_correct_incorrect(self.period2_data)

        fig, ax = plt.subplots(figsize=(10, 3.5), dpi=100)
        fig.patch.set_facecolor("white")
        ax.set_facecolor("white")

        task_numbers = np.arange(1, 11)
        bar_width = 0.35

        # --- ПАЛИТРА ЦВЕТОВ (Blue Theme) ---
        color_correct1 = "#4a90e2"
        color_correct2 = "#1976D2"
        color_incorrect = "#E0E0E0"

        # Рисуем накопленные столбцы (Stacked Bar)
        # Период 1: Верные (снизу) + Ошибки (сверху)
        ax.bar(
            task_numbers - bar_width / 2,
            correct1,
            bar_width,
            color=color_correct1,
            label="П1: Верно",
            edgecolor="white",
            linewidth=0.5,
        )
        ax.bar(
            task_numbers - bar_width / 2,
            incorrect1,
            bar_width,
            bottom=correct1,
            color=color_incorrect,
            label="П1: Ошибка",
            edgecolor="white",
            linewidth=0.5,
        )

        # Период 2: Верные (снизу) + Ошибки (сверху)
        ax.bar(
            task_numbers + bar_width / 2,
            correct2,
            bar_width,
            color=color_correct2,
            label="П2: Верно",
            edgecolor="white",
            linewidth=0.5,
        )
        ax.bar(
            task_numbers + bar_width / 2,
            incorrect2,
            bar_width,
            bottom=correct2,
            color=color_incorrect,
            label="П2: Ошибка",
            edgecolor="white",
            linewidth=0.5,
        )

        # Добавляем подписи итогового количества сверху
        for i in range(10):
            total1 = correct1[i] + incorrect1[i]
            total2 = correct2[i] + incorrect2[i]
            if total1 > 0:
                ax.text(
                    task_numbers[i] - bar_width / 2,
                    total1 + 0.1,
                    str(total1),
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color="#666",
                )
            if total2 > 0:
                ax.text(
                    task_numbers[i] + bar_width / 2,
                    total2 + 0.1,
                    str(total2),
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color="#666",
                )

        # Оформление осей
        ax.set_xticks(task_numbers)
        ax.set_xticklabels([f"№{i}" for i in task_numbers], fontsize=9)
        ax.set_ylabel("Ученики", fontsize=10, fontweight="bold", color="#333")

        # Сетка (только горизонтальная, очень бледная)
        ax.yaxis.grid(True, linestyle="--", alpha=0.3, color="gray")
        ax.set_axisbelow(True)

        # Убираем лишние рамки (как в современных дашбордах)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#DDDDDD")
        ax.spines["bottom"].set_color("#DDDDDD")

        # Легенда
        ax.legend(loc="upper right", fontsize=8, frameon=False)

        fig.tight_layout()

        self.canvas = FigureCanvasTkAgg(fig, master=self.chart_frame)
        self.canvas.draw()
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

        # Обновляем заголовки столбцов заданий (* при наличии ошибок)
        self._update_column_headings()

    def _update_column_headings(self):
        """Обновляет заголовки столбцов заданий: добавляет * если в данных есть ошибки."""
        # Сначала проверяем, есть ли ошибки в общем периоде для каждого задания
        has_errors = [False] * 10
        for student in self.combined_data:
            for i in range(10):
                try:
                    score = int(student["raw_scores"][i])
                    if score == 0:
                        has_errors[i] = True
                except:
                    pass
        # Обновляем заголовки
        for i in range(10):
            col_name = f"Зад.{i + 1}"
            if has_errors[i]:
                self.tree.heading(col_name, text=f"{col_name}*")
            else:
                self.tree.heading(col_name, text=col_name)


# ============================================================================
# ПАНЕЛЬ СТАТИСТИКИ ПО ЗАДАНИЯМ (ВСТРАИВАЕМАЯ)
# ============================================================================
class TaskStatisticsPanel:
    """Встраиваемая панель статистики по заданиям (heatmap, по ученику, рост класса)."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = filepath
        self._create_widgets()

    def _get_stats_dataframe(self, selected_class=None, start_date=None, end_date=None):
        """Читает statistic.txt и возвращает список словарей."""
        data_list = []
        filename = self.filepath + "/variant/statistic.txt"

        if not os.path.exists(filename):
            return []

        try:
            lines = []
            try:
                with open(filename, "r", encoding="cp1251") as f:
                    lines = f.readlines()
            except:
                with open(filename, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()

            for line in lines:
                parts = line.strip().split("|")
                if len(parts) < 37:
                    continue

                if parts[0].startswith("#"):
                    continue

                # Фильтр по классу
                row_class = parts[3].strip()
                if selected_class and row_class != selected_class:
                    continue

                # Фильтр по дате
                try:
                    row_date = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                except:
                    continue

                if start_date and row_date < start_date:
                    continue
                if end_date and row_date > end_date:
                    continue

                # Сбор данных
                fio = f"{parts[4].strip()} {parts[5].strip()} {parts[6].strip()}"

                # Результаты заданий
                task_results = {}
                for i in range(10):
                    val = parts[27 + i].strip()
                    task_results[i + 1] = int(val) if val in ["0", "1"] else 0

                data_list.append(
                    {
                        "date": row_date,
                        "class": row_class,
                        "fio": fio,
                        "tasks": task_results,
                    }
                )
            return data_list
        except Exception as e:
            print(f"Ошибка чтения статистики: {e}")
            return []

    def _create_widgets(self):
        """Создание виджетов."""
        # Создаем вкладки
        self.tabview = ctk.CTkTabview(self.parent)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=10)

        self.tab_heatmap = self.tabview.add("Карта проблем")
        self.tab_student = self.tabview.add("По ученику")
        self.tab_class = self.tabview.add("Рост класса")

        self._build_heatmap_tab()
        self._build_student_tab()
        self._build_class_tab()

    def _build_heatmap_tab(self):
        """Вкладка: Карта проблем."""
        frame = self.tab_heatmap

        ctrl_frame = ctk.CTkFrame(frame)
        ctrl_frame.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(ctrl_frame, text="Класс:").pack(side="left", padx=5)
        self.cb_class_heatmap = ctk.CTkComboBox(
            ctrl_frame, values=utils.load_class_list()
        )
        self.cb_class_heatmap.pack(side="left", padx=5)
        heatmap_classes = utils.load_class_list()
        if heatmap_classes:
            self.cb_class_heatmap.set(heatmap_classes[0])

        ctk.CTkLabel(ctrl_frame, text="С:").pack(side="left", padx=5)
        self.de_start_heatmap = DateEntry(
            ctrl_frame, width=12, date_pattern="yyyy-mm-dd"
        )
        self.de_start_heatmap.pack(side="left", padx=5)

        ctk.CTkLabel(ctrl_frame, text="По:").pack(side="left", padx=5)
        self.de_end_heatmap = DateEntry(ctrl_frame, width=12, date_pattern="yyyy-mm-dd")
        self.de_end_heatmap.pack(side="left", padx=5)

        self.plot_frame_heatmap = ctk.CTkFrame(frame, fg_color="white")
        self.plot_frame_heatmap.pack(fill="both", expand=True, padx=10, pady=5)

        ctk.CTkButton(
            ctrl_frame, text="Построить карту", command=self._draw_heatmap
        ).pack(side="left", padx=20)

    def _draw_heatmap(self):
        """Построить тепловую карту."""
        for widget in self.plot_frame_heatmap.winfo_children():
            widget.destroy()

        sel_class = self.cb_class_heatmap.get()
        s_date = self.de_start_heatmap.get_date()
        e_date = self.de_end_heatmap.get_date()

        data = self._get_stats_dataframe(sel_class, s_date, e_date)
        if not data:
            ctk.CTkLabel(
                self.plot_frame_heatmap, text="Нет данных за период", text_color="black"
            ).pack(pady=20)
            return

        daily_stats = {}
        for row in data:
            d = row["date"]
            scores = [row["tasks"][i] for i in range(1, 11)]
            if d not in daily_stats:
                daily_stats[d] = []
            daily_stats[d].append(scores)

        sorted_dates = sorted(daily_stats.keys())
        matrix = []
        for d in sorted_dates:
            day_avg = np.mean(daily_stats[d], axis=0)
            matrix.append(1 - day_avg)

        fig = Figure(figsize=(10, 6), dpi=100)
        ax = fig.add_subplot(111)

        data_array = np.array(matrix)
        if len(matrix) < 5:
            data_array = np.repeat(data_array, 3, axis=0)
            display_dates = []
            for d in sorted_dates:
                display_dates.extend([d.strftime("%d.%m"), "", ""])
        else:
            display_dates = [d.strftime("%d.%m") for d in sorted_dates]

        smoothed = gaussian_filter(data_array, sigma=(0.8, 0.5))

        im = ax.imshow(smoothed, aspect="auto", cmap="YlOrRd", interpolation="bicubic")

        ax.set_xticks(range(10))
        ax.set_xticklabels([f"#{i + 1}" for i in range(10)])
        ax.set_yticks(range(len(display_dates)))
        ax.set_yticklabels(display_dates, fontsize=8)

        ax.set_title(f"Карта ошибок: {sel_class}")
        fig.colorbar(im, ax=ax, label="Концентрация ошибок")

        canvas = FigureCanvasTkAgg(fig, master=self.plot_frame_heatmap)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)

    def _build_student_tab(self):
        """Вкладка: По ученику."""
        frame = self.tab_student

        # Левая панель фильтров
        filter_panel = ctk.CTkFrame(frame, width=250)
        filter_panel.pack(side="left", fill="y", padx=10, pady=10)

        ctk.CTkLabel(
            filter_panel, text="1. Выберите класс:", font=("Arial", 12, "bold")
        ).pack(anchor="w", padx=10, pady=(10, 0))
        self.cb_class_student = ctk.CTkComboBox(
            filter_panel, values=utils.load_class_list()
        )
        self.cb_class_student.pack(fill="x", padx=10, pady=5)
        student_classes = utils.load_class_list()
        if student_classes:
            self.cb_class_student.set(student_classes[0])

        ctk.CTkLabel(
            filter_panel, text="2. Выберите ученика:", font=("Arial", 12, "bold")
        ).pack(anchor="w", padx=10, pady=(10, 0))
        self.cb_student = ctk.CTkComboBox(
            filter_panel, values=["Сначала выберите класс"]
        )
        self.cb_student.pack(fill="x", padx=10, pady=5)

        self.cb_class_student.configure(command=self._update_students_list)

        ctk.CTkLabel(
            filter_panel, text="3. Задания (через запятую):", font=("Arial", 12, "bold")
        ).pack(anchor="w", padx=10, pady=(10, 0))
        self.entry_tasks_student = ctk.CTkEntry(
            filter_panel, placeholder_text="Например: 1, 5, 8"
        )
        self.entry_tasks_student.pack(fill="x", padx=10, pady=5)
        fix_cyrillic_input(self.entry_tasks_student)

        ctk.CTkLabel(filter_panel, text="4. Период:", font=("Arial", 12, "bold")).pack(
            anchor="w", padx=10, pady=(10, 0)
        )
        self.de_s_student = DateEntry(filter_panel, width=12, date_pattern="yyyy-mm-dd")
        self.de_s_student.pack(padx=10, pady=5)
        self.de_e_student = DateEntry(filter_panel, width=12, date_pattern="yyyy-mm-dd")
        self.de_e_student.pack(padx=10, pady=5)

        # Правая часть - скролл для графиков
        self.scroll_charts = ctk.CTkScrollableFrame(frame, fg_color="transparent")
        self.scroll_charts.pack(
            side="right", fill="both", expand=True, padx=10, pady=10
        )

        ctk.CTkButton(
            filter_panel, text="Построить графики", command=self._draw_student_chart
        ).pack(fill="x", padx=10, pady=10)

    def _update_students_list(self, choice):
        """Обновить список учеников."""
        cls = self.cb_class_student.get()
        s_list = []
        try:
            with open(self.filepath + "/ucheniki.txt", "r", encoding="cp1251") as f:
                for line in f:
                    p = line.split("\t")
                    if len(p) >= 3 and p[0] == cls:
                        s_list.append(f"{p[1]} {p[2]} {p[3]}")
        except:
            pass

        if not s_list:
            try:
                with open(self.filepath + "/ucheniki.txt", "r", encoding="cp1251") as f:
                    for line in f:
                        p = line.split()
                        if len(p) > 3 and p[0] == cls:
                            s_list.append(f"{p[1]} {p[2]} {p[3]}")
            except:
                pass

        self.cb_student.configure(values=sorted(s_list))
        if s_list:
            self.cb_student.set(s_list[0])

    def _draw_student_chart(self):
        """Построить графики по ученику."""
        for widget in self.scroll_charts.winfo_children():
            widget.destroy()

        sel_class = self.cb_class_student.get()
        sel_student = self.cb_student.get()

        # Парсинг номеров заданий
        t_str = self.entry_tasks_student.get().strip()
        if not t_str:
            target_tasks = list(range(1, 11))
        else:
            try:
                target_tasks = [
                    int(x.strip()) for x in t_str.split(",") if x.strip().isdigit()
                ]
                target_tasks = [t for t in target_tasks if 1 <= t <= 10]
            except:
                target_tasks = list(range(1, 11))

        # Получаем все данные
        data = self._get_stats_dataframe(
            sel_class, self.de_s_student.get_date(), self.de_e_student.get_date()
        )

        # Фильтр по конкретному ученику
        student_data = [d for d in data if d["fio"] == sel_student]

        if not student_data:
            ctk.CTkLabel(
                self.scroll_charts,
                text="Нет данных по этому ученику за выбранный период",
                font=("Arial", 16),
            ).pack(pady=20)
            return

        # Генерация графиков по заданиям
        for task_num in target_tasks:
            # Собираем результаты по датам
            date_results = {}

            for row in student_data:
                d = row["date"]
                res = row["tasks"].get(task_num, 0)
                if d not in date_results:
                    date_results[d] = []
                date_results[d].append(res)

            if not date_results:
                continue

            sorted_dates = sorted(date_results.keys())

            # Создание графика
            task_frame = ctk.CTkFrame(self.scroll_charts, fg_color="#f8f9fa")
            task_frame.pack(fill="x", pady=10, padx=5)

            fig, ax = plt.subplots(figsize=(10, 4), dpi=80)
            fig.patch.set_facecolor("#f8f9fa")
            ax.set_facecolor("#f0f0f0")

            # Рисуем столбцы по датам
            x_pos = range(len(sorted_dates))
            display_dates = [d.strftime("%d.%m") for d in sorted_dates]

            # Для каждой даты рисуем столбец (зелёный = верно, красный = ошибка)
            for i, d in enumerate(sorted_dates):
                results = date_results[d]
                # Берём первый результат (или среднее если несколько)
                avg_result = sum(results) / len(results) if results else 0

                # Цвет: зелёный если верно (>= 0.5), красный если ошибка
                if avg_result >= 0.5:
                    color = "#4CAF50"  # Зелёный
                    label_text = "1"
                else:
                    color = "#F44336"  # Красный
                    label_text = "0"

                ax.bar(
                    i,
                    1.0,
                    color=color,
                    edgecolor="white",
                    linewidth=0.5,
                    width=0.8,
                )
                # Подпись результата внутри столбца
                ax.text(
                    i,
                    0.5,
                    label_text,
                    ha="center",
                    va="center",
                    fontsize=10,
                    color="white",
                    fontweight="bold",
                )

            # Оформление
            ax.set_xticks(list(x_pos))
            ax.set_xticklabels(display_dates, rotation=45, ha="right", fontsize=9)
            ax.set_ylabel("Попытки", fontsize=10, fontweight="bold")
            ax.set_ylim(0, 1.1)
            ax.set_title(f"Задание №{task_num}", fontsize=12, fontweight="bold")

            # Легенда
            from matplotlib.patches import Patch

            legend_elements = [
                Patch(facecolor="#4CAF50", label="Верно"),
                Patch(facecolor="#F44336", label="Ошибка"),
            ]
            ax.legend(
                handles=legend_elements, loc="upper right", fontsize=8, frameon=False
            )

            # Сетка
            ax.yaxis.grid(True, linestyle="--", alpha=0.5, color="gray")
            ax.set_axisbelow(True)

            # Рамки
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)

            fig.tight_layout()

            chart_container = ctk.CTkFrame(task_frame, fg_color="white")
            chart_container.pack(fill="both", expand=True, padx=5, pady=5)

            canvas = FigureCanvasTkAgg(fig, master=chart_container)
            canvas.draw()
            canvas.get_tk_widget().pack(fill="both", expand=True)

    def _build_class_tab(self):
        """Вкладка: Рост класса."""
        frame = self.tab_class

        ctrl_frame = ctk.CTkFrame(frame)
        ctrl_frame.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(ctrl_frame, text="Класс:").pack(side="left", padx=5)
        self.cb_class_growth = ctk.CTkComboBox(
            ctrl_frame, values=utils.load_class_list()
        )
        self.cb_class_growth.pack(side="left", padx=5)
        growth_classes = utils.load_class_list()
        if growth_classes:
            self.cb_class_growth.set(growth_classes[0])

        ctk.CTkLabel(ctrl_frame, text="С:").pack(side="left", padx=5)
        self.de_start_growth = DateEntry(
            ctrl_frame, width=12, date_pattern="yyyy-mm-dd"
        )
        self.de_start_growth.pack(side="left", padx=5)

        ctk.CTkLabel(ctrl_frame, text="По:").pack(side="left", padx=5)
        self.de_end_growth = DateEntry(ctrl_frame, width=12, date_pattern="yyyy-mm-dd")
        self.de_end_growth.pack(side="left", padx=5)

        self.plot_frame_growth = ctk.CTkFrame(frame, fg_color="white")
        self.plot_frame_growth.pack(fill="both", expand=True, padx=10, pady=5)

        ctk.CTkButton(
            ctrl_frame, text="Показать рост", command=self._draw_class_growth
        ).pack(side="left", padx=20)

    def _draw_class_growth(self):
        """Построить график роста класса."""
        for widget in self.plot_frame_growth.winfo_children():
            widget.destroy()

        sel_class = self.cb_class_growth.get()
        s_date = self.de_start_growth.get_date()
        e_date = self.de_end_growth.get_date()

        data = self._get_stats_dataframe(sel_class, s_date, e_date)
        if not data:
            ctk.CTkLabel(
                self.plot_frame_growth, text="Нет данных за период", text_color="black"
            ).pack(pady=20)
            return

        # Группируем данные по датам
        daily_scores = {}
        for row in data:
            d = row["date"]
            if d not in daily_scores:
                daily_scores[d] = []
            total = sum(row["tasks"].values())
            daily_scores[d].append(total)

        sorted_dates = sorted(daily_scores.keys())
        averages = [np.mean(daily_scores[d]) for d in sorted_dates]

        fig, ax = plt.subplots(figsize=(10, 6), dpi=100)
        fig.patch.set_facecolor("white")
        ax.set_facecolor("white")

        display_dates = [d.strftime("%d.%m") for d in sorted_dates]
        ax.plot(
            display_dates,
            averages,
            "g-o",
            linewidth=2,
            markersize=6,
            label="Средний балл",
        )

        ax.set_title(f"Рост класса: {sel_class}", fontsize=14, fontweight="bold")
        ax.set_xlabel("Дата")
        ax.set_ylabel("Средний балл")
        ax.set_ylim(0, 11)
        ax.grid(True, alpha=0.3)
        ax.legend()

        fig.autofmt_xdate()
        fig.tight_layout()

        canvas = FigureCanvasTkAgg(fig, master=self.plot_frame_growth)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)


# ============================================================================
# ПАНЕЛЬ ДИНАМИКИ КЛАССА (ВСТРАИВАЕМАЯ)
# ============================================================================
class ClassDynamicsPanel:
    """Встраиваемая панель динамики оценок класса за период."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = filepath
        self.student_data = {}
        self._create_widgets()

    def _create_widgets(self):
        """Создание виджетов."""
        # Фрейм фильтров
        filter_frame = ttk.Frame(self.parent)
        filter_frame.pack(side=tk.TOP, fill=tk.X, padx=10, pady=10)

        ttk.Label(filter_frame, text="Класс:").grid(
            row=0, column=0, sticky=tk.W, padx=5
        )
        self.class_combobox = ttk.Combobox(
            filter_frame, values=utils.load_class_list(), width=10, state="readonly"
        )
        self.class_combobox.grid(row=0, column=1, padx=5)
        if self.class_combobox["values"]:
            self.class_combobox.set(self.class_combobox["values"][0])

        ttk.Label(filter_frame, text="Период с:").grid(row=0, column=2, padx=5)
        today = datetime.now()
        first_day = today.replace(day=1)

        self.start_date_entry = DateEntry(
            filter_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start_date_entry.set_date(first_day.date())
        self.start_date_entry.grid(row=0, column=3, padx=5)

        ttk.Label(filter_frame, text="по:").grid(row=0, column=4, padx=5)
        self.end_date_entry = DateEntry(
            filter_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end_date_entry.set_date(today.date())
        self.end_date_entry.grid(row=0, column=5, padx=5)

        ttk.Button(filter_frame, text="Показать", command=self._show_dynamics).grid(
            row=0, column=6, padx=5
        )

        # Контейнер для графика (фиксированная высота для скролла)
        self.chart_container = ttk.Frame(self.parent)
        self.chart_container.pack(fill=BOTH, expand=True, padx=10, pady=5)

        # Фиксированная высота контейнера (скролл будет внутри)
        self.chart_container.configure(height=700)
        self.chart_container.pack_propagate(False)

    def _show_dynamics(self):
        """Показать динамику класса."""
        selected_class = self.class_combobox.get().strip()
        if not selected_class:
            return

        try:
            start_date = datetime.strptime(
                self.start_date_entry.get(), "%Y-%m-%d"
            ).date()
            end_date = datetime.strptime(self.end_date_entry.get(), "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror("Ошибка", "Некорректный формат даты")
            return

        # Очистка контейнера
        for widget in self.chart_container.winfo_children():
            widget.destroy()

        # Загрузка данных
        self.student_data = {}
        filename = self.filepath + "/variant/statistic.txt"

        try:
            with open(filename, "r", encoding="cp1251", errors="ignore") as f:
                for line in f:
                    parts = line.strip().split("|")
                    if len(parts) < 49:
                        continue

                    class_name = parts[3].strip()
                    if class_name != selected_class:
                        continue

                    try:
                        record_date = datetime.strptime(
                            parts[2].strip(), "%Y-%m-%d"
                        ).date()
                    except ValueError:
                        continue

                    if record_date < start_date or record_date > end_date:
                        continue

                    surname = parts[4].strip()
                    name = parts[5].strip()
                    full_name = f"{surname} {name}"

                    try:
                        score = int(parts[37].strip())
                    except:
                        score = 0

                    if full_name not in self.student_data:
                        self.student_data[full_name] = []
                    self.student_data[full_name].append((record_date, score))
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить данные: {e}")
            return

        if not self.student_data:
            Label(
                self.chart_container,
                text=f"Нет данных для класса {selected_class} за выбранный период",
                font=("Arial", 14),
                bg="white",
                fg="#6c757d",
            ).pack(pady=50)
            return

        # Сортировка по датам
        for student in self.student_data:
            self.student_data[student].sort(key=lambda x: x[0])

        # Заголовок
        period_str = (
            f"{start_date.strftime('%d.%m.%Y')} - {end_date.strftime('%d.%m.%Y')}"
        )
        header = Label(
            self.chart_container,
            text=f"Динамика оценок: {selected_class} класс ({period_str})",
            font=("Arial", 16, "bold"),
            bg="white",
            fg="#2c3e50",
        )
        header.pack(fill=X, pady=(10, 5))

        info = Label(
            self.chart_container,
            text=f"Количество учеников: {len(self.student_data)}",
            font=("Arial", 11),
            bg="white",
            fg="#7f8c8d",
        )
        info.pack()

        # Создание графика
        num_students = len(self.student_data)

        # Рассчитываем высоту с запасом, чтобы текст не накладывался
        # Фиксированная высота на ученика, без растягивания
        fig_width = 16
        fig_height_per_student = 2.8  # Фиксированная высота на ученика
        fig_height = max(num_students * fig_height_per_student + 2, 8)  # Минимум 8

        fig = Figure(
            figsize=(fig_width, fig_height),
            facecolor="#f8f9fa",
            dpi=90,
        )
        fig.suptitle(
            f"Динамика баллов: {selected_class} класс",
            fontsize=16,
            fontweight="bold",
            color="#2c3e50",
            y=0.995,
        )

        colors = [
            "#3498db",
            "#e74c3c",
            "#2ecc71",
            "#f39c12",
            "#9b59b6",
            "#1abc9c",
            "#e67e22",
            "#34495e",
            "#16a085",
            "#c0392b",
        ]

        for idx, (student_name, scores) in enumerate(
            sorted(self.student_data.items()), 1
        ):
            ax = fig.add_subplot(num_students, 1, idx)
            ax.set_facecolor("#ffffff")

            dates = [item[0].strftime("%d.%m") for item in scores]
            score_values = [item[1] for item in scores]
            color = colors[(idx - 1) % len(colors)]

            avg_score = sum(score_values) / len(score_values)
            avg_grade = utils.calculate_grade(avg_score)

            ax.plot(
                dates,
                score_values,
                marker="o",
                linestyle="-",
                linewidth=3,
                color=color,
                markersize=9,
                label=student_name,
            )
            ax.fill_between(range(len(dates)), score_values, alpha=0.15, color=color)

            for i, (date_str, sc) in enumerate(zip(dates, score_values)):
                grade = utils.calculate_grade(sc)
                ax.annotate(
                    f"{grade} ({sc})",
                    (i, sc),
                    textcoords="offset points",
                    xytext=(0, 15),
                    ha="center",
                    fontsize=10,
                    fontweight="bold",
                    color=color,
                )

            ax.axhline(
                y=avg_score, color="gray", linestyle="--", linewidth=1.5, alpha=0.7
            )
            ax.set_title(
                f"{student_name} | Ср. балл: {avg_score:.1f} | Ср. оценка: {avg_grade}",
                fontsize=12,
                fontweight="bold",
                pad=10,
            )
            ax.set_ylabel("Баллы", fontsize=11, labelpad=8)
            ax.set_xlabel("Дата", fontsize=11, labelpad=8)
            ax.set_ylim(-1, 13)
            ax.set_yticks(range(0, 13))
            ax.set_yticklabels(range(0, 13), fontsize=10)
            ax.tick_params(axis="x", rotation=30, labelsize=9, pad=5)
            ax.grid(True, alpha=0.3)
            ax.legend(loc="upper right", fontsize=10)

        # Ручная настройка отступов вместо tight_layout
        fig.subplots_adjust(
            left=0.1,
            right=0.95,
            top=0.95,
            bottom=0.05,
            hspace=0.45,  # Увеличенный отступ между графиками
        )

        # Контейнер с прокруткой для графиков
        scroll_main = Frame(self.chart_container)
        scroll_main.pack(fill=BOTH, expand=True, padx=10, pady=10)

        canvas_outer = tk.Canvas(scroll_main, bg="#f8f9fa", highlightthickness=0)
        scrollbar = ttk.Scrollbar(
            scroll_main, orient="vertical", command=canvas_outer.yview
        )
        scroll_inner = Frame(canvas_outer)

        scroll_inner.bind(
            "<Configure>",
            lambda e: canvas_outer.configure(scrollregion=canvas_outer.bbox("all")),
        )

        canvas_outer.create_window((0, 0), window=scroll_inner, anchor="nw")
        canvas_outer.configure(yscrollcommand=scrollbar.set)

        canvas_outer.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        canvas = FigureCanvasTkAgg(fig, master=scroll_inner)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="x", expand=False)

        # Прокрутка колёсиком
        def _on_mousewheel(event):
            canvas_outer.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas_outer.bind("<MouseWheel>", _on_mousewheel)
        scroll_inner.bind("<MouseWheel>", _on_mousewheel)


# ============================================================================
# ПАНЕЛЬ АНАЛИЗА ИСПОЛЬЗОВАНИЯ ТЕОРИИ (ВСТРАИВАЕМАЯ)
# ============================================================================
class TheoryAnalysisPanel:
    """Встраиваемая панель анализа использования теории за 2 периода."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = filepath
        self._create_widgets()

    def _create_widgets(self):
        """Создание виджетов."""
        # Заголовок
        header = Label(
            self.parent,
            text="Анализ использования теории",
            font=("Arial", 18, "bold"),
            bg="white",
            fg="#2c3e50",
        )
        header.pack(fill=X, padx=20, pady=(15, 10))

        # Фрейм фильтров
        filter_frame = ttk.Frame(self.parent)
        filter_frame.pack(side=tk.TOP, fill=tk.X, padx=20, pady=10)

        ttk.Label(filter_frame, text="Класс:").grid(
            row=0, column=0, sticky=tk.W, padx=5
        )
        self.class_combobox = ttk.Combobox(
            filter_frame, values=utils.load_class_list(), width=10, state="readonly"
        )
        self.class_combobox.grid(row=0, column=1, padx=5)
        if self.class_combobox["values"]:
            self.class_combobox.set(self.class_combobox["values"][0])

        ttk.Label(filter_frame, text="Период 1 с:").grid(row=0, column=2, padx=5)
        today = datetime.now()
        month_ago = today - timedelta(days=30)

        self.period1_start = DateEntry(
            filter_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.period1_start.set_date(month_ago.date())
        self.period1_start.grid(row=0, column=3, padx=5)

        ttk.Label(filter_frame, text="по:").grid(row=0, column=4, padx=5)
        self.period1_end = DateEntry(
            filter_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        two_weeks_ago = today - timedelta(days=15)
        self.period1_end.set_date(two_weeks_ago.date())
        self.period1_end.grid(row=0, column=5, padx=5)

        ttk.Label(filter_frame, text="Период 2 с:").grid(row=0, column=6, padx=5)
        self.period2_start = DateEntry(
            filter_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.period2_start.set_date(two_weeks_ago.date())
        self.period2_start.grid(row=0, column=7, padx=5)

        ttk.Label(filter_frame, text="по:").grid(row=0, column=8, padx=5)
        self.period2_end = DateEntry(
            filter_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.period2_end.set_date(today.date())
        self.period2_end.grid(row=0, column=9, padx=5)

        ttk.Button(
            filter_frame, text="Анализировать", command=self._analyze_theory, width=15
        ).grid(row=0, column=10, padx=10)

        # Контейнер для результатов
        self.results_container = ttk.Frame(self.parent)
        self.results_container.pack(fill=BOTH, expand=True, padx=20, pady=10)

    def _analyze_theory(self):
        """Анализ использования теории за 2 периода."""
        selected_class = self.class_combobox.get().strip()
        if not selected_class:
            return

        try:
            p1_start = datetime.strptime(self.period1_start.get(), "%Y-%m-%d").date()
            p1_end = datetime.strptime(self.period1_end.get(), "%Y-%m-%d").date()
            p2_start = datetime.strptime(self.period2_start.get(), "%Y-%m-%d").date()
            p2_end = datetime.strptime(self.period2_end.get(), "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror("Ошибка", "Некорректный формат даты")
            return

        # Очистка
        for widget in self.results_container.winfo_children():
            widget.destroy()

        # Загрузка данных
        student_theory = {}  # {fio: {period1: count, period2: count}}
        filename = self.filepath + "/variant/statistic.txt"

        try:
            with open(filename, "r", encoding="cp1251", errors="ignore") as f:
                for line in f:
                    parts = line.strip().split("|")
                    if len(parts) < 50:
                        continue

                    class_name = parts[3].strip()
                    if class_name != selected_class:
                        continue

                    try:
                        record_date = datetime.strptime(
                            parts[2].strip(), "%Y-%m-%d"
                        ).date()
                    except ValueError:
                        continue

                    fio = f"{parts[4].strip()} {parts[5].strip()}"

                    # theory_total - последнее поле
                    try:
                        theory_count = int(parts[-1].strip())
                    except:
                        theory_count = 0

                    if fio not in student_theory:
                        student_theory[fio] = {
                            "period1": 0,
                            "period2": 0,
                            "p1_sessions": 0,
                            "p2_sessions": 0,
                        }

                    if p1_start <= record_date <= p1_end:
                        student_theory[fio]["period1"] += theory_count
                        student_theory[fio]["p1_sessions"] += 1
                    elif p2_start <= record_date <= p2_end:
                        student_theory[fio]["period2"] += theory_count
                        student_theory[fio]["p2_sessions"] += 1
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить данные: {e}")
            return

        if not student_theory:
            Label(
                self.results_container,
                text=f"Нет данных для класса {selected_class}",
                font=("Arial", 14),
                bg="white",
                fg="#6c757d",
            ).pack(pady=50)
            return

        # Создание таблицы
        table_frame = ttk.Frame(self.results_container)
        table_frame.pack(fill=BOTH, expand=True)

        columns = ("ФИО", "Период 1 (откр.)", "Период 2 (откр.)", "Изменение", "Тренд")
        tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=20)

        style = ttk.Style()
        style.configure("Theory.Treeview", font=("Segoe UI", 12), rowheight=35)
        style.configure("Theory.Treeview.Heading", font=("Segoe UI", 12, "bold"))

        tree.configure(style="Theory.Treeview")

        tree.heading("ФИО", text="ФИО")
        tree.heading("Период 1 (откр.)", text="Период 1 (открытий)")
        tree.heading("Период 2 (откр.)", text="Период 2 (открытий)")
        tree.heading("Изменение", text="Изменение")
        tree.heading("Тренд", text="Тренд")

        tree.column("ФИО", width=300, anchor=tk.W)
        for col in columns[1:]:
            tree.column(col, width=180, anchor=tk.CENTER)

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)

        # Заполнение таблицы
        for fio, data in sorted(student_theory.items()):
            p1 = data["period1"]
            p2 = data["period2"]
            change = p2 - p1

            if change > 0:
                trend = "↑ Рост"
                tag = "growth"
            elif change < 0:
                trend = "↓ Снижение"
                tag = "decline"
            else:
                trend = "→ Без изменений"
                tag = "stable"

            tree.insert(
                "", tk.END, values=(fio, p1, p2, f"{change:+d}", trend), tags=(tag,)
            )

        tree.tag_configure("growth", foreground="green")
        tree.tag_configure("decline", foreground="red")
        tree.tag_configure("stable", foreground="gray")

        # Итоговая статистика
        total_p1 = sum(d["period1"] for d in student_theory.values())
        total_p2 = sum(d["period2"] for d in student_theory.values())
        growth_count = sum(
            1 for d in student_theory.values() if d["period2"] > d["period1"]
        )
        decline_count = sum(
            1 for d in student_theory.values() if d["period2"] < d["period1"]
        )

        summary = Label(
            self.results_container,
            text=(
                f"Итого: Период 1 — {total_p1} открытий, Период 2 — {total_p2} открытий | "
                f"Рост: {growth_count}, Снижение: {decline_count}, Без изменений: {len(student_theory) - growth_count - decline_count}"
            ),
            font=("Arial", 13, "bold"),
            bg="white",
            fg="#2c3e50",
            pady=15,
        )
        summary.pack(fill=X)


# ============================================================================
# ПАНЕЛЬ ГРАФИКА ИСПОЛЬЗОВАНИЯ ТЕОРИИ (ВСТРАИВАЕМАЯ)
# ============================================================================
class TheoryGraphPanel:
    """Встраиваемая панель графика использования теории (сравнение 2 периодов)."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = filepath
        self.graph_type_var = StringVar(value="smooth")
        self.show_sum_var = BooleanVar(value=True)
        self.class_vars = {}
        self.plot_container = None
        self._create_widgets()

    def _create_widgets(self):
        """Создание элементов управления (ctk стиль)."""
        # Чекбоксы классов
        checkbox_frame = ctk.CTkFrame(self.parent)
        checkbox_frame.pack(fill="x", padx=20, pady=10)

        classes_list = self._get_classes_from_statistic()

        ctk.CTkLabel(
            checkbox_frame,
            text="Выбери классы:",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(side="left", padx=10)

        for cls in classes_list[:10]:
            var = BooleanVar()
            cb = ctk.CTkCheckBox(
                checkbox_frame,
                text=f"Класс {cls}",
                variable=var,
                font=ctk.CTkFont(size=14, weight="bold"),
            )
            cb.pack(side="left", padx=8)
            self.class_vars[cls] = var

        # Периоды
        self._create_period_frames()

        # Управление графиками
        self._create_control_frame()

        # Контейнер графика
        self.plot_container = ctk.CTkFrame(self.parent, fg_color="white")
        self.plot_container.pack(fill="both", expand=True, padx=20, pady=10)

    def _get_classes_from_statistic(self):
        """Получение списка классов из statistic.txt."""
        classes = set()
        filename = self.filepath + "/variant/statistic.txt"
        try:
            with open(filename, "r", encoding="cp1251", errors="ignore") as f:
                for line in f:
                    if line.strip().startswith("#"):
                        continue
                    parts = [p.strip() for p in line.strip().split("|")]
                    if len(parts) >= 4:
                        classes.add(parts[3])
            return sorted(list(classes))
        except:
            return []

    def _create_period_frames(self):
        """Создание фреймов периодов (ctk стиль)."""
        periods_frame = ctk.CTkFrame(self.parent)
        periods_frame.pack(fill="x", padx=20, pady=10)

        today = datetime.now().date()
        self.first_month = today.replace(day=1)

        period1_frame = ctk.CTkFrame(periods_frame, fg_color="transparent")
        period1_frame.pack(side="left", padx=20)
        ctk.CTkLabel(
            period1_frame,
            text="Период 1:",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left", padx=5)

        self.start1_entry = DateEntry(
            period1_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start1_entry.set_date(
            today.replace(month=max(1, today.month - 3)).replace(day=1)
        )
        self.start1_entry.pack(side="left", padx=5)

        ctk.CTkLabel(period1_frame, text="по", font=ctk.CTkFont(size=13)).pack(
            side="left", padx=5
        )
        self.end1_entry = DateEntry(
            period1_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end1_entry.set_date(self.first_month - timedelta(days=1))
        self.end1_entry.pack(side="left", padx=5)

        period2_frame = ctk.CTkFrame(periods_frame, fg_color="transparent")
        period2_frame.pack(side="left", padx=20)
        ctk.CTkLabel(
            period2_frame,
            text="Период 2:",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left", padx=5)

        self.start2_entry = DateEntry(
            period2_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start2_entry.set_date(self.first_month)
        self.start2_entry.pack(side="left", padx=5)

        ctk.CTkLabel(period2_frame, text="по", font=ctk.CTkFont(size=13)).pack(
            side="left", padx=5
        )
        self.end2_entry = DateEntry(
            period2_frame,
            width=12,
            background="#4a90e2",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end2_entry.set_date(today)
        self.end2_entry.pack(side="left", padx=5)

    def _create_control_frame(self):
        """Фрейм с кнопками управления (ctk стиль)."""
        control_frame = ctk.CTkFrame(self.parent, fg_color="transparent")
        control_frame.pack(fill="x", padx=20, pady=5)

        ctk.CTkRadioButton(
            control_frame,
            text="Гладкие кривые",
            variable=self.graph_type_var,
            value="smooth",
            font=ctk.CTkFont(size=13),
        ).pack(side="left", padx=10)

        ctk.CTkRadioButton(
            control_frame,
            text="Гистограмма",
            variable=self.graph_type_var,
            value="bar",
            font=ctk.CTkFont(size=13),
        ).pack(side="left", padx=10)

        ctk.CTkCheckBox(
            control_frame,
            text="Сумма нажатий",
            variable=self.show_sum_var,
            font=ctk.CTkFont(size=13),
        ).pack(side="left", padx=10)

        ctk.CTkButton(
            control_frame,
            text="Построить график",
            command=self.draw_graphs,
            width=180,
            height=35,
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(side="left", padx=10)

    def draw_graphs(self):
        """Построение графиков."""
        for widget in self.plot_container.winfo_children():
            widget.destroy()

        try:
            selected_classes = [
                cls for cls, var in self.class_vars.items() if var.get()
            ]
            if not selected_classes:
                ctk.CTkLabel(
                    self.plot_container,
                    text="Выбери классы!",
                    font=ctk.CTkFont(size=24),
                ).pack(expand=True)
                return

            start1 = datetime.strptime(self.start1_entry.get(), "%Y-%m-%d").date()
            end1 = datetime.strptime(self.end1_entry.get(), "%Y-%m-%d").date()
            start2 = datetime.strptime(self.start2_entry.get(), "%Y-%m-%d").date()
            end2 = datetime.strptime(self.end2_entry.get(), "%Y-%m-%d").date()
        except ValueError as e:
            ctk.CTkLabel(
                self.plot_container,
                text=f"Ошибка даты: {e}",
                font=ctk.CTkFont(size=18),
            ).pack(pady=50)
            return

        # 2 строки (периоды) × N столбцов (классы)
        cols = len(selected_classes)
        fig, axes = plt.subplots(2, cols, figsize=(5 * cols, 10))
        if cols == 1:
            axes = axes.reshape(2, 1)

        for idx, selected_class in enumerate(selected_classes):
            for row, (start_date, end_date, title) in enumerate(
                [
                    (
                        start1,
                        end1,
                        f"Период 1: {start1.strftime('%d.%m')}-{end1.strftime('%d.%m')}",
                    ),
                    (
                        start2,
                        end2,
                        f"Период 2: {start2.strftime('%d.%m')}-{end2.strftime('%d.%m')}",
                    ),
                ]
            ):
                ax = axes[row, idx]
                ax.set_facecolor("#f8f9fa")
                self._draw_class_data(ax, selected_class, start_date, end_date, title)

        plt.tight_layout()

        canvas = FigureCanvasTkAgg(fig, master=self.plot_container)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True, pady=15)

        ctk.CTkLabel(
            self.plot_container,
            text=f"Классов: {len(selected_classes)} | Сумма {'вкл' if self.show_sum_var.get() else 'выкл'}",
            font=ctk.CTkFont(size=18, weight="bold"),
        ).pack(pady=10)

        ctk.CTkButton(
            self.plot_container,
            text="Сохранить PNG",
            fg_color="#17a2b8",
            height=35,
            command=lambda: fig.savefig(
                f"2периода_{len(selected_classes)}_классов.png",
                dpi=300,
                bbox_inches="tight",
            ),
        ).pack(pady=10)

    def _draw_class_data(self, ax, selected_class, start_date, end_date, title):
        """Отрисовка данных для класса."""
        from collections import defaultdict

        date_nohints = defaultdict(int)
        date_used_hints_count = defaultdict(int)
        date_used_hints_sum = defaultdict(int)

        filename = self.filepath + "/variant/statistic.txt"
        with open(filename, "r", encoding="cp1251", errors="ignore") as f:
            for line in f:
                parts = [p.strip() for p in line.strip().split("|")]
                if len(parts) < 51:
                    continue
                if parts[3] != selected_class:
                    continue

                try:
                    test_date = datetime.strptime(parts[2], "%Y-%m-%d").date()
                    if not (start_date <= test_date <= end_date):
                        continue

                    hints = int(parts[50]) if parts[50].isdigit() else 0

                    if hints == 0:
                        date_nohints[test_date] += 1
                    else:
                        date_used_hints_count[test_date] += 1
                        date_used_hints_sum[test_date] += hints
                except ValueError:
                    continue

        dates = sorted(
            set(
                list(date_nohints)
                + list(date_used_hints_count)
                + list(date_used_hints_sum)
            )
        )
        if not dates:
            ax.text(
                0.5,
                0.5,
                "Нет данных",
                ha="center",
                va="center",
                transform=ax.transAxes,
                fontsize=14,
                fontweight="bold",
            )
            ax.set_title(f"{selected_class}\n{title}", fontsize=12)
            return

        nohints_y = [date_nohints[d] for d in dates]
        hints_count_y = [date_used_hints_count[d] for d in dates]
        hints_sum_y = [date_used_hints_sum[d] for d in dates]

        date_labels = [d.strftime("%d.%m") for d in dates]
        ax.set_xticks(range(len(dates)))
        ax.set_xticklabels(date_labels, rotation=45, ha="right")

        total_nohints = sum(nohints_y)
        total_hints_count = sum(hints_count_y)
        total_hints_sum = sum(hints_sum_y)

        if self.graph_type_var.get() == "smooth":
            self._draw_smooth_lines(
                ax,
                dates,
                nohints_y,
                hints_count_y,
                hints_sum_y,
                total_nohints,
                total_hints_count,
                total_hints_sum,
            )
        else:
            self._draw_bars(
                ax,
                dates,
                nohints_y,
                hints_count_y,
                hints_sum_y,
                total_nohints,
                total_hints_count,
                total_hints_sum,
            )

    def _draw_smooth_lines(
        self,
        ax,
        dates,
        nohints_y,
        hints_count_y,
        hints_sum_y,
        total_nohints,
        total_hints_count,
        total_hints_sum,
    ):
        """Гладкие линейные графики."""
        show_sum = self.show_sum_var.get()
        x_range = range(len(dates))

        if total_hints_count > 0:
            ax.plot(
                x_range,
                hints_count_y,
                "o-",
                color="#f39c12",
                linewidth=2.5,
                label=f"Нажали ({total_hints_count})",
                markersize=7,
            )
            if show_sum and total_hints_sum > 0:
                ax.plot(
                    x_range,
                    hints_sum_y,
                    "s-",
                    color="#e74c3c",
                    linewidth=2.5,
                    label=f"Сумма ({total_hints_sum})",
                    markersize=6,
                )

        if total_nohints > 0:
            ax.plot(
                x_range,
                nohints_y,
                "D-",
                color="#2ecc71",
                linewidth=2.5,
                label=f"Без ({total_nohints})",
                markersize=7,
            )

        ax.legend(fontsize=9)
        ax.set_ylabel("Кол-во учеников", fontsize=10)

    def _draw_bars(
        self,
        ax,
        dates,
        nohints_y,
        hints_count_y,
        hints_sum_y,
        total_nohints,
        total_hints_count,
        total_hints_sum,
    ):
        """Столбчатая диаграмма."""
        import numpy as np

        show_sum = self.show_sum_var.get()
        x = np.arange(len(dates))
        width = 0.25

        if total_hints_count > 0:
            ax.bar(
                x,
                hints_count_y,
                width,
                label=f"Нажали ({total_hints_count})",
                color="#f39c12",
                alpha=0.8,
            )
            if show_sum and total_hints_sum > 0:
                ax.bar(
                    x + width,
                    hints_sum_y,
                    width,
                    label=f"Сумма ({total_hints_sum})",
                    color="#e74c3c",
                    alpha=0.8,
                )

        if total_nohints > 0:
            ax.bar(
                x + (width if show_sum and total_hints_sum > 0 else 0),
                nohints_y,
                width,
                label=f"Без ({total_nohints})",
                color="#2ecc71",
                alpha=0.8,
            )

        ax.set_xticks(x + width / 2 if show_sum else x)
        ax.legend(fontsize=9)

    def _safe_clear_container(self, container):
        """Безопасная очистка контейнера."""
        for widget in container.winfo_children():
            try:
                widget.destroy()
            except:
                pass


# ============================================================================
# ОКНО СРАВНЕНИЯ КЛАССОВ (2 ПЕРИОДА)
# ============================================================================
class GraphReportWindow(BaseWindow):
    """Окно сравнения классов: Теория (2 периода)."""

    def __init__(self, parent=None):
        super().__init__("Сравнение классов: Теория (2 периода)", None, parent)

        self.graph_type_var = StringVar(value="smooth")
        self.show_sum_var = BooleanVar(value=True)
        self.class_vars = {}
        self.plot_container = None

        today = datetime.now().date()
        self.first_month = today.replace(day=1)

        self._create_widgets()

    def _create_widgets(self):
        """Создание элементов управления."""
        checkbox_frame = ctk.CTkFrame(self.window)
        checkbox_frame.pack(fill="x", padx=20, pady=10)

        classes_list = self.utils.get_classes_from_statistic()
        for cls in classes_list:
            var = BooleanVar()
            cb = ctk.CTkCheckBox(
                checkbox_frame,
                text=f"Класс {cls}",
                variable=var,
                font=ctk.CTkFont(size=14, weight="bold"),
            )
            cb.pack(side="left", padx=10)
            self.class_vars[cls] = var

        self._create_period_frames()
        self._create_control_frame()

        self.plot_container = ctk.CTkFrame(self.window, fg_color="white")
        self.plot_container.pack(fill="both", expand=True, padx=20, pady=10)

    def _create_period_frames(self):
        """Создание фреймов периодов."""
        periods_frame = ctk.CTkFrame(self.window)
        periods_frame.pack(fill="x", padx=20, pady=10)

        period1_frame = ctk.CTkFrame(periods_frame)
        period1_frame.pack(side="left", padx=20)
        ctk.CTkLabel(
            period1_frame, text="Период 1:", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(side="left", padx=5)

        self.start1_entry = DateEntry(
            period1_frame,
            width=12,
            background="darkblue",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start1_entry.set_date(self.first_month)
        self.start1_entry.pack(side="left", padx=5)

        ctk.CTkLabel(period1_frame, text="-").pack(side="left", padx=5)
        self.end1_entry = DateEntry(
            period1_frame,
            width=12,
            background="darkblue",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end1_entry.set_date(datetime.now().date())
        self.end1_entry.pack(side="left", padx=5)

        period2_frame = ctk.CTkFrame(periods_frame)
        period2_frame.pack(side="left", padx=20)
        ctk.CTkLabel(
            period2_frame, text="Период 2:", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(side="left", padx=5)

        self.start2_entry = DateEntry(
            period2_frame,
            width=12,
            background="darkblue",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.start2_entry.set_date(datetime(2026, 2, 1).date())
        self.start2_entry.pack(side="left", padx=5)

        ctk.CTkLabel(period2_frame, text="-").pack(side="left", padx=5)
        self.end2_entry = DateEntry(
            period2_frame,
            width=12,
            background="darkblue",
            foreground="white",
            borderwidth=2,
            date_pattern="yyyy-mm-dd",
        )
        self.end2_entry.set_date(datetime(2026, 2, 28).date())
        self.end2_entry.pack(side="left", padx=5)

    def _create_control_frame(self):
        """Создание панели управления."""
        ctrl_frame = ctk.CTkFrame(self.window)
        ctrl_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(ctrl_frame, text="График:").pack(side="left", padx=(20, 5))
        ctk.CTkRadioButton(
            ctrl_frame,
            text="Гладкие кривые",
            variable=self.graph_type_var,
            value="smooth",
        ).pack(side="left", padx=5)
        ctk.CTkRadioButton(
            ctrl_frame, text="Гистограмма", variable=self.graph_type_var, value="bar"
        ).pack(side="left", padx=5)

        ctk.CTkCheckBox(
            ctrl_frame, text="Показывать сумму >0", variable=self.show_sum_var
        ).pack(side="left", padx=20)

        btn_draw = ctk.CTkButton(
            ctrl_frame,
            text="Построить графики",
            height=35,
            fg_color="#28a745",
            width=150,
            command=self.draw_graphs,
        )
        btn_draw.pack(side="right", padx=20)

    def _safe_clear_container(self, container):
        """Безопасное удаление виджетов."""
        children = container.winfo_children()
        for child in children[:]:
            try:
                child.destroy()
            except Exception:
                pass

    def draw_graphs(self):
        """Построение графиков."""
        self._safe_clear_container(self.plot_container)

        try:
            selected_classes = [
                cls for cls, var in self.class_vars.items() if var.get()
            ]
            if not selected_classes:
                ctk.CTkLabel(
                    self.plot_container,
                    text="Выбери классы!",
                    font=ctk.CTkFont(size=24),
                ).pack(expand=True)
                return

            start1, end1 = self.start1_entry.get_date(), self.end1_entry.get_date()
            start2, end2 = self.start2_entry.get_date(), self.end2_entry.get_date()

            cols = len(selected_classes)
            fig, axes = plt.subplots(2, cols, figsize=(5 * cols, 10))
            if cols == 1:
                axes = axes.reshape(2, 1)

            for idx, selected_class in enumerate(selected_classes):
                for row, (start_date, end_date, title) in enumerate(
                    [
                        (
                            start1,
                            end1,
                            f"Период 1: {start1.strftime('%d.%m')}-{end1.strftime('%d.%m')}",
                        ),
                        (
                            start2,
                            end2,
                            f"Период 2: {start2.strftime('%d.%m')}-{end2.strftime('%d.%m')}",
                        ),
                    ]
                ):
                    ax = axes[row, idx]
                    ax.set_facecolor("#f8f9fa")
                    self._draw_class_data(
                        ax, selected_class, start_date, end_date, title
                    )

            plt.tight_layout()

            canvas = FigureCanvasTkAgg(fig, master=self.plot_container)
            canvas.draw()
            canvas.get_tk_widget().pack(fill="both", expand=True, pady=15)

            ctk.CTkLabel(
                self.plot_container,
                text=f"Классов: {len(selected_classes)} | Сумма {'вкл' if self.show_sum_var.get() else 'выкл'}",
                font=ctk.CTkFont(size=18, weight="bold"),
            ).pack(pady=10)

            ctk.CTkButton(
                self.plot_container,
                text="Сохранить PNG",
                fg_color="#17a2b8",
                height=35,
                command=lambda: fig.savefig(
                    f"2периода_{len(selected_classes)}_классов.png",
                    dpi=300,
                    bbox_inches="tight",
                ),
            ).pack(pady=10)

        except Exception as e:
            ctk.CTkLabel(
                self.plot_container, text=f"Ошибка: {str(e)}", font=ctk.CTkFont(size=18)
            ).pack(pady=50)

    def _draw_class_data(self, ax, selected_class, start_date, end_date, title):
        """Отрисовка данных для класса."""
        date_nohints = defaultdict(int)
        date_used_hints_count = defaultdict(int)
        date_used_hints_sum = defaultdict(int)

        filename = self.filepath + "/variant/statistic.txt"
        with open(filename, "r", encoding="cp1251", errors="ignore") as f:
            for line in f:
                parts = [p.strip() for p in line.strip().split("|")]
                if len(parts) < 51:
                    continue
                if parts[3] != selected_class:
                    continue

                try:
                    test_date = datetime.strptime(parts[2], "%Y-%m-%d").date()
                    if not (start_date <= test_date <= end_date):
                        continue

                    hints = int(parts[50]) if parts[50].isdigit() else 0

                    if hints == 0:
                        date_nohints[test_date] += 1
                    else:
                        date_used_hints_count[test_date] += 1
                        date_used_hints_sum[test_date] += hints
                except ValueError:
                    continue

        dates = sorted(
            set(
                list(date_nohints)
                + list(date_used_hints_count)
                + list(date_used_hints_sum)
            )
        )
        if not dates:
            ax.text(
                0.5,
                0.5,
                "Нет данных",
                ha="center",
                va="center",
                transform=ax.transAxes,
                fontsize=14,
                fontweight="bold",
            )
            ax.set_title(f"{selected_class}\n{title}", fontsize=12)
            return

        nohints_y = [date_nohints[d] for d in dates]
        hints_count_y = [date_used_hints_count[d] for d in dates]
        hints_sum_y = [date_used_hints_sum[d] for d in dates]

        date_labels = [d.strftime("%d.%m") for d in dates]
        ax.set_xticks(range(len(dates)))
        ax.set_xticklabels(date_labels, rotation=45, ha="right")

        total_nohints = sum(nohints_y)
        total_hints_count = sum(hints_count_y)
        total_hints_sum = sum(hints_sum_y)

        if self.graph_type_var.get() == "smooth":
            self._draw_smooth_lines(
                ax,
                dates,
                nohints_y,
                hints_count_y,
                hints_sum_y,
                total_nohints,
                total_hints_count,
                total_hints_sum,
            )
        else:
            self._draw_bars(
                ax,
                dates,
                nohints_y,
                hints_count_y,
                hints_sum_y,
                total_nohints,
                total_hints_count,
                total_hints_sum,
            )

        ax.set_title(f"{selected_class}\n{title}", fontsize=12, fontweight="bold")
        ax.legend(fontsize=9)
        ax.grid(True, alpha=0.3)

    def _draw_smooth_lines(
        self,
        ax,
        dates,
        nohints_y,
        hints_count_y,
        hints_sum_y,
        total_nohints,
        total_hints_count,
        total_hints_sum,
    ):
        """Отрисовка гладких линий."""
        if any(nohints_y):
            ax.plot(
                range(len(dates)),
                nohints_y,
                "s-",
                linewidth=3,
                markersize=8,
                label=f"Без: {total_nohints}",
                color="green",
            )
        if any(hints_count_y):
            ax.plot(
                range(len(dates)),
                hints_count_y,
                "D-",
                linewidth=3,
                markersize=8,
                label=f"Нажали: {total_hints_count}",
                color="orange",
            )
        if self.show_sum_var.get() and any(hints_sum_y):
            ax.plot(
                range(len(dates)),
                hints_sum_y,
                "o-",
                linewidth=3,
                markersize=8,
                label=f"Сумма: {total_hints_sum}",
                color="red",
            )

    def _draw_bars(
        self,
        ax,
        dates,
        nohints_y,
        hints_count_y,
        hints_sum_y,
        total_nohints,
        total_hints_count,
        total_hints_sum,
    ):
        """Отрисовка столбцов."""
        if any(nohints_y):
            ax.bar(
                range(len(dates)),
                nohints_y,
                width=0.25,
                alpha=0.8,
                label=f"Без: {total_nohints}",
                color="lightgreen",
            )
        if any(hints_count_y):
            ax.bar(
                [x + 0.25 for x in range(len(dates))],
                hints_count_y,
                width=0.25,
                alpha=0.8,
                label=f"Нажали: {total_hints_count}",
                color="orange",
            )
        if self.show_sum_var.get() and any(hints_sum_y):
            ax.bar(
                [x + 0.5 for x in range(len(dates))],
                hints_sum_y,
                width=0.25,
                alpha=0.8,
                label=f"Сумма: {total_hints_sum}",
                color="salmon",
            )


# ============================================================================
# ОКНО РЕДАКТИРОВАНИЯ ТАБЛИЦЫ УЧЕНИКОВ
# ============================================================================
class EditStudentsTableWindow:
    """Окно редактирования таблицы учеников."""

    def __init__(self, parent=None):
        self.parent = parent
        self.filepath = filepath
        self.utils = utils
        self.df = None
        self.table = None
        self.root = None
        self._request_password()

    def _request_password(self):
        """Запрос пароля."""
        password = simpledialog.askstring("Пароль", "Введите пароль:", show="*")
        if password == "1":
            self._show_table()
        else:
            messagebox.showerror("Ошибка", "Неверный пароль")

    def _load_data(self):
        """Загрузка данных."""
        self.df = pd.read_csv(
            self.filepath + "/ucheniki.txt", sep="\t", encoding="cp1251"
        )

    def _save_data(self):
        """Сохранение данных."""
        self.df.to_csv(
            self.filepath + "/ucheniki.txt", index=False, sep="\t", encoding="cp1251"
        )

    def _update_table(self):
        """Обновление таблицы."""
        self.table.model.df = self.df
        self.table.redraw()

    def _add_entry(self):
        """Диалог добавления записи."""
        dialog = Tk()
        dialog.title("Добавить новую запись")

        Label(dialog, text="Класс:").grid(row=0, column=0)
        class_entry = Entry(dialog)
        class_entry.grid(row=0, column=1)
        fix_cyrillic_input(class_entry)

        Label(dialog, text="Фамилия:").grid(row=1, column=0)
        surname_entry = Entry(dialog)
        surname_entry.grid(row=1, column=1)
        fix_cyrillic_input(surname_entry)

        Label(dialog, text="Имя:").grid(row=2, column=0)
        name_entry = Entry(dialog)
        name_entry.grid(row=2, column=1)
        fix_cyrillic_input(name_entry)

        Label(dialog, text="Отчество:").grid(row=3, column=0)
        patronymic_entry = Entry(dialog)
        patronymic_entry.grid(row=3, column=1)
        fix_cyrillic_input(patronymic_entry)

        Label(dialog, text="Средний балл:").grid(row=4, column=0)
        grade_entry = Entry(dialog)
        grade_entry.grid(row=4, column=1)

        def on_confirm():
            new_record = {
                "Класс": class_entry.get(),
                "Фамилия": surname_entry.get(),
                "Имя": name_entry.get(),
                "Отчество": patronymic_entry.get(),
                "Средний балл": grade_entry.get(),
            }
            if all(value != "" for value in new_record.values()):
                new_df = pd.DataFrame([new_record], columns=self.df.columns)
                self.df = pd.concat([self.df, new_df], ignore_index=True)
                self._update_table()
                dialog.destroy()
            else:
                messagebox.showwarning(
                    "Предупреждение", "Все поля должны быть заполнены!"
                )

        Button(dialog, text="Добавить", command=on_confirm).grid(
            row=5, column=0, columnspan=2
        )
        dialog.mainloop()

    def _show_table(self):
        """Отображение таблицы."""
        self.root = Tk()
        self.root.title("Редактор таблицы")
        _maximize_window(self.root)

        self._load_data()

        frame = Frame(self.root)
        frame.pack(fill="both", expand=True)

        self.table = Table(
            frame, dataframe=self.df, showtoolbar=False, showstatusbar=False
        )
        self.table.show()

        Button(self.root, text="Добавить запись", command=self._add_entry).pack(
            side=LEFT, padx=10, pady=10
        )
        Button(self.root, text="Сохранить изменения", command=self._save_data).pack(
            side=LEFT, padx=10, pady=10
        )
        Button(self.root, text="Выйти без сохранения", command=self.root.destroy).pack(
            side=LEFT, padx=10, pady=10
        )
        Button(
            self.root, text="Ручной пересчёт ср.балла", command=self.utils.pere_stat
        ).pack(side=LEFT, padx=10, pady=10)

        self.root.mainloop()


# ============================================================================
# ДОПОЛНИТЕЛЬНЫЕ КЛАССЫ ОКОН
# ============================================================================
class UserProvWindow(BaseWindow):
    """Окно контроля времени выполнения заданий."""

    def __init__(self, parent=None, app=None):
        super().__init__(
            "Контроль времени выполнения заданий ОГЭ", "1200x800", parent, app
        )
        self.window.protocol("WM_DELETE_WINDOW", self.window.destroy)
        self._create_widgets()

    def _create_widgets(self):
        """Создание интерфейса."""
        # Панель управления
        ctrl = Frame(self.window, bg="#34495E", pady=10)
        ctrl.pack(side=TOP, fill=X)

        Label(ctrl, text="КЛАСС:", bg="#34495E", fg="white", font=("Arial", 10)).pack(
            side=LEFT, padx=(20, 5)
        )
        self.class_combobox = ttk.Combobox(
            ctrl,
            values=self.utils.load_class_list() if self.utils else [],
            width=12,
            state="readonly",
        )
        self.class_combobox.pack(side=LEFT, padx=5)
        self.class_combobox.set(
            self.class_combobox["values"][0] if self.class_combobox["values"] else ""
        )

        Label(
            ctrl, text="С:", bg="#34495E", fg="white", font=("Arial", 10, "bold")
        ).pack(side=LEFT, padx=(20, 5))
        self.start_date_entry = DateEntry(ctrl, width=12, date_pattern="yyyy-mm-dd")
        self.start_date_entry.pack(side=LEFT, padx=5)

        Label(
            ctrl, text="ПО:", bg="#34495E", fg="white", font=("Arial", 10, "bold")
        ).pack(side=LEFT, padx=(5, 5))
        self.end_date_entry = DateEntry(ctrl, width=12, date_pattern="yyyy-mm-dd")
        self.end_date_entry.pack(side=LEFT, padx=5)

        Label(
            ctrl,
            text="ПОРОГ (МИН):",
            bg="#34495E",
            fg="white",
            font=("Arial", 10, "bold"),
        ).pack(side=LEFT, padx=(20, 5))
        self.threshold_entry = Entry(ctrl, width=6, font=("Arial", 10))
        self.threshold_entry.insert(0, "1.0")
        self.threshold_entry.pack(side=LEFT, padx=5)
        fix_cyrillic_input(self.threshold_entry)

        Button(
            ctrl,
            text="ПОКАЗАТЬ ТАБЛИЦУ",
            command=self._show_statistics_grid,
            bg="#2ECC71",
            fg="white",
            font=("Arial", 10, "bold"),
            padx=15,
        ).pack(side=LEFT, padx=20)

        Button(
            ctrl, text="ЗАКРЫТЬ", command=self.window.destroy, bg="#E74C3C", fg="white"
        ).pack(side=RIGHT, padx=20)

        # Область таблицы
        main_container = Frame(self.window)
        main_container.pack(fill=BOTH, expand=True)

        self.canvas = Canvas(main_container, bg="white", highlightthickness=0)
        v_scroll = Scrollbar(
            main_container, orient="vertical", command=self.canvas.yview
        )
        h_scroll = Scrollbar(
            self.window, orient="horizontal", command=self.canvas.xview
        )

        self.scrollable_frame = Frame(self.canvas, bg="white")

        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )

        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        v_scroll.pack(side="right", fill="y")
        h_scroll.pack(side="bottom", fill="x")

        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _show_statistics_grid(self):
        """Показать таблицу статистики."""
        # Очищаем старые данные
        for widget in self.scrollable_frame.winfo_children():
            widget.destroy()

        selected_class = self.class_combobox.get()
        start_date_str = self.start_date_entry.get()
        end_date_str = self.end_date_entry.get()

        try:
            threshold = float(self.threshold_entry.get())
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror(
                "Ошибка", "Проверьте формат даты (ГГГГ-ММ-ДД) и число порога."
            )
            return

        filename = self.filepath + "/variant/statistic.txt"
        if not os.path.exists(filename):
            messagebox.showerror("Ошибка", "Файл статистики не найден")
            return

        try:
            with open(filename, "r", encoding="cp1251", errors="ignore") as file:
                lines = file.readlines()

            # Сортировка по ФИО
            lines.sort(key=lambda x: x.split("|")[4] if len(x.split("|")) > 4 else "")

            row_idx = 0
            # Заголовки
            task_headers = [str(i) for i in range(1, 11)]
            headers = (
                ["№", "Вариант", "Фамилия Имя", "Оценка", "Дата"]
                + task_headers
                + ["Общее время", "Сумма", "Теория"]
            )

            # Ширина колонок
            widths = [5, 12, 30, 8, 12] + [6] * 10 + [12, 8, 8]

            # Рисуем "шапку"
            for col_idx, text in enumerate(headers):
                lbl = Label(
                    self.scrollable_frame,
                    text=text,
                    width=widths[col_idx],
                    relief="raised",
                    bg="#4A90E2",
                    fg="white",
                    font=("Arial", 10, "bold"),
                    pady=5,
                )
                lbl.grid(row=0, column=col_idx, sticky="nsew")

            count = 0
            for line in lines:
                data = line.strip().split("|")
                if len(data) < 50:
                    continue
                if data[0].startswith("#"):
                    continue

                class_name = data[3].strip()
                try:
                    student_date = datetime.strptime(data[2].strip(), "%Y-%m-%d").date()
                except:
                    continue

                if (
                    class_name == selected_class
                    and start_date <= student_date <= end_date
                ):
                    count += 1
                    row_idx += 1

                    # Основная информация
                    full_fio = f"{data[4]} {data[5]}"
                    base_info = [count, data[0].strip(), full_fio, data[48], data[2]]

                    bg_row = "white" if row_idx % 2 == 0 else "#F2F2F2"

                    for col_idx, text in enumerate(base_info):
                        Label(
                            self.scrollable_frame,
                            text=text,
                            width=widths[col_idx],
                            bg=bg_row,
                            relief="groove",
                            pady=3,
                        ).grid(row=row_idx, column=col_idx, sticky="nsew")

                    # Ячейки времени и расчет суммы
                    total_time_sum = 0.0
                    for i in range(10):
                        time_field = data[38 + i]
                        val_str = (
                            time_field.split("-")[-1] if "-" in time_field else "0"
                        )

                        try:
                            val_float = float(val_str)
                            total_time_sum += val_float

                            is_too_fast = val_float < threshold
                            cell_bg = "#E74C3C" if is_too_fast else bg_row
                            cell_fg = "white" if is_too_fast else "black"
                            font_weight = "bold" if is_too_fast else "normal"
                        except:
                            val_str = "0"
                            cell_bg = bg_row
                            cell_fg = "black"
                            font_weight = "normal"

                        Label(
                            self.scrollable_frame,
                            text=val_str,
                            width=widths[5 + i],
                            bg=cell_bg,
                            fg=cell_fg,
                            relief="groove",
                            font=("Arial", 9, font_weight),
                        ).grid(row=row_idx, column=5 + i, sticky="nsew")

                    # Общее время
                    Label(
                        self.scrollable_frame,
                        text=f"{total_time_sum:.2f}",
                        width=widths[15],
                        bg=bg_row,
                        relief="groove",
                        font=("Arial", 9, "bold"),
                    ).grid(row=row_idx, column=15, sticky="nsew")

                    # Сумма баллов и Теория
                    final_info = [data[37], data[50] if len(data) > 50 else "0"]
                    for col_idx, text in enumerate(final_info):
                        Label(
                            self.scrollable_frame,
                            text=text,
                            width=widths[16 + col_idx],
                            bg=bg_row,
                            relief="groove",
                        ).grid(row=row_idx, column=16 + col_idx, sticky="nsew")

            if count == 0:
                messagebox.showinfo("Инфо", "Записей не найдено.")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить данные: {e}")


# ============================================================================
# КЛАСС РЕДАКТОРА ОТВЕТОВ
# ============================================================================
class EditAnswersWindow(BaseWindow):
    """Окно редактора ответов с парольной защитой."""

    def __init__(self, parent=None, app=None):
        super().__init__("Редактор ответов", None, parent, app)
        self.key = open(self.filepath + "/key.key", "rb").read()
        self.fernet = Fernet(self.key)
        self._show_password_dialog()

    def _show_password_dialog(self):
        """Показать диалог ввода пароля."""
        dialog = Toplevel(self.window)
        dialog.title("Вход в систему")
        dialog.transient(self.window)
        _safe_grab_set(dialog)

        Label(dialog, text="Введите пароль:").pack(pady=5)
        password_entry = Entry(dialog, show="*")
        password_entry.pack(pady=5)
        fix_cyrillic_input(password_entry)

        def check_password():
            if password_entry.get() == "oCG9NA":
                dialog.destroy()
                self._open_editor()
            else:
                messagebox.showerror("Ошибка", "Пароль неверный!")
                password_entry.delete(0, END)

        Button(dialog, text="Войти", command=check_password).pack(pady=5)
        self.window.wait_window(dialog)

    def _open_editor(self):
        """Открыть редактор файла Otvet.txt."""
        # Здесь будет код редактора
        pass


# ============================================================================
# КЛАСС АНАЛИТИКИ
# ============================================================================
class AnalyticsWindow(BaseWindow):
    """Окно аналитики заданий ОГЭ."""

    def __init__(self, parent=None, app=None):
        super().__init__("Аналитика заданий ОГЭ", "1200x800", parent, app)
        self._create_widgets()

    def _create_widgets(self):
        """Создание интерфейса с вкладками."""
        # Создаем вкладки
        self.tabview = ctk.CTkTabview(self.window)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=10)

        self.tab_heatmap = self.tabview.add("Карта проблем")
        self.tab_student = self.tabview.add("По ученику")
        self.tab_class = self.tabview.add("Рост класса")

        # Инициализация вкладок
        self._init_heatmap_tab()
        self._init_student_tab()
        self._init_class_tab()

    def _init_heatmap_tab(self):
        """Инициализация вкладки тепловой карты."""
        # Будет реализовано в следующем этапе
        Label(self.tab_heatmap, text="Тепловая карта проблем").pack(pady=20)

    def _init_student_tab(self):
        """Инициализация вкладки ученика."""
        # Будет реализовано в следующем этапе
        Label(self.tab_student, text="Статистика по ученику").pack(pady=20)

    def _init_class_tab(self):
        """Инициализация вкладки класса."""
        # Будет реализовано в следующем этапе
        Label(self.tab_class, text="Рост класса").pack(pady=20)


# ============================================================================
# ОБЁРТКИ ДЛЯ ОБРАТНОЙ СОВМЕСТИМОСТИ
# ============================================================================
def show_class_stats():
    """Обёртка для ClassStatsWindow."""
    ClassStatsWindow()


def show_graph_report(parent=None):
    """Обёртка для GraphReportWindow."""
    GraphReportWindow(parent)


def edit_students_table():
    """Обёртка для EditStudentsTableWindow."""
    EditStudentsTableWindow()


def delete_student_session(student_key):
    """Обёртка для utils.delete_student_session()."""
    utils.delete_student_session(student_key)


# ============================================================================
# НОВЫЕ ОБЁРТКИ (используют классы)
# ============================================================================
def user_prov_new():
    """Обёртка для UserProvWindow."""
    UserProvWindow(app=None)


# ============================================================================
# СТАРЫЕ ФУНКЦИИ (для обратной совместимости)
# ============================================================================
def user_prov():
    def show_statistics_grid():
        # Очищаем старые данные из контейнера
        for widget in scrollable_frame.winfo_children():
            widget.destroy()

        selected_class = class_combobox.get()
        start_date_str = start_date_entry.get()
        end_date_str = end_date_entry.get()

        try:
            threshold = float(threshold_entry.get())
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror(
                "Ошибка", "Проверьте формат даты (ГГГГ-ММ-ДД) и число порога."
            )
            return

        filename = filepath + "/variant/statistic.txt"
        if not os.path.exists(filename):
            messagebox.showerror("Ошибка", "Файл статистики не найден")
            return

        try:
            with open(filename, "r", encoding="cp1251", errors="ignore") as file:
                lines = file.readlines()

            # Сортировка по ФИО
            lines.sort(key=lambda x: x.split("|")[4] if len(x.split("|")) > 4 else "")

            row_idx = 0
            # Заголовки
            task_headers = [str(i) for i in range(1, 11)]
            headers = (
                ["№", "Вариант", "Фамилия Имя", "Оценка", "Дата"]
                + task_headers
                + ["Общее время", "Сумма", "Теория"]
            )

            # Ширина колонок (5 базовых + 10 заданий + 1 время + 2 финал = 18 колонок)
            widths = [5, 12, 30, 8, 12] + [6] * 10 + [12, 8, 8]

            # Рисуем "шапку"
            for col_idx, text in enumerate(headers):
                lbl = tk.Label(
                    scrollable_frame,
                    text=text,
                    width=widths[col_idx],
                    relief="raised",
                    bg="#4A90E2",
                    fg="white",
                    font=("Arial", 10, "bold"),
                    pady=5,
                )
                lbl.grid(row=0, column=col_idx, sticky="nsew")

            count = 0
            for line in lines:
                data = line.strip().split("|")
                if len(data) < 50:
                    continue
                if data[0].startswith("#"):
                    continue

                class_name = data[3].strip()
                try:
                    student_date = datetime.strptime(data[2].strip(), "%Y-%m-%d").date()
                except:
                    continue

                if (
                    class_name == selected_class
                    and start_date <= student_date <= end_date
                ):
                    count += 1
                    row_idx += 1

                    # 1. Основная информация
                    full_fio = f"{data[4]} {data[5]}"
                    base_info = [count, data[0].strip(), full_fio, data[48], data[2]]

                    bg_row = "white" if row_idx % 2 == 0 else "#F2F2F2"

                    for col_idx, text in enumerate(base_info):
                        tk.Label(
                            scrollable_frame,
                            text=text,
                            width=widths[col_idx],
                            bg=bg_row,
                            relief="groove",
                            pady=3,
                        ).grid(row=row_idx, column=col_idx, sticky="nsew")

                    # 2. Ячейки времени (1-10) и расчет суммы
                    total_time_sum = 0.0
                    for i in range(10):
                        time_field = data[38 + i]
                        val_str = (
                            time_field.split("-")[-1] if "-" in time_field else "0"
                        )

                        try:
                            val_float = float(val_str)
                            total_time_sum += val_float  # Прибавляем к общей сумме

                            is_too_fast = val_float < threshold
                            cell_bg = "#E74C3C" if is_too_fast else bg_row
                            cell_fg = "white" if is_too_fast else "black"
                            font_weight = "bold" if is_too_fast else "normal"
                        except:
                            val_str = "0"
                            cell_bg = bg_row
                            cell_fg = "black"
                            font_weight = "normal"

                        tk.Label(
                            scrollable_frame,
                            text=val_str,
                            width=widths[5 + i],
                            bg=cell_bg,
                            fg=cell_fg,
                            relief="groove",
                            font=("Arial", 9, font_weight),
                        ).grid(row=row_idx, column=5 + i, sticky="nsew")

                    # 3. Новая колонка: Общее время
                    tk.Label(
                        scrollable_frame,
                        text=f"{total_time_sum:.2f}",
                        width=widths[15],
                        bg=bg_row,
                        relief="groove",
                        font=("Arial", 9, "bold"),
                    ).grid(row=row_idx, column=15, sticky="nsew")

                    # 4. Сумма баллов и Теория (сдвигаем колонки на 1 вправо)
                    final_info = [data[37], data[50] if len(data) > 50 else "0"]
                    for col_idx, text in enumerate(final_info):
                        tk.Label(
                            scrollable_frame,
                            text=text,
                            width=widths[16 + col_idx],
                            bg=bg_row,
                            relief="groove",
                        ).grid(row=row_idx, column=16 + col_idx, sticky="nsew")

            if count == 0:
                messagebox.showinfo("Инфо", "Записей не найдено.")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить данные: {e}")

    # Создание окна
    window = tk.Toplevel()
    window.title("Контроль времени выполнения заданий ОГЭ")
    # window.state('zoomed')

    # Панель инструментов
    ctrl = tk.Frame(window, bg="#34495E", pady=10)
    ctrl.pack(side=tk.TOP, fill=tk.X)

    tk.Label(
        ctrl, text="КЛАСС:", bg="#34495E", fg="white", font=("Arial", 10, "bold")
    ).pack(side=tk.LEFT, padx=(20, 5))
    class_combobox = ttk.Combobox(
        ctrl, values=utils.load_class_list(), width=12, state="readonly"
    )
    class_combobox.pack(side=tk.LEFT, padx=5)

    tk.Label(
        ctrl, text="С:", bg="#34495E", fg="white", font=("Arial", 10, "bold")
    ).pack(side=tk.LEFT, padx=(20, 5))
    start_date_entry = DateEntry(ctrl, width=12, date_pattern="yyyy-mm-dd")
    start_date_entry.pack(side=tk.LEFT, padx=5)

    tk.Label(
        ctrl, text="ПО:", bg="#34495E", fg="white", font=("Arial", 10, "bold")
    ).pack(side=tk.LEFT, padx=(5, 5))
    end_date_entry = DateEntry(ctrl, width=12, date_pattern="yyyy-mm-dd")
    end_date_entry.pack(side=tk.LEFT, padx=5)

    tk.Label(
        ctrl, text="ПОРОГ (МИН):", bg="#34495E", fg="white", font=("Arial", 10, "bold")
    ).pack(side=tk.LEFT, padx=(20, 5))
    threshold_entry = tk.Entry(ctrl, width=6, font=("Arial", 10))
    threshold_entry.insert(0, "1.0")
    threshold_entry.pack(side=tk.LEFT, padx=5)

    tk.Button(
        ctrl,
        text="ПОКАЗАТЬ ТАБЛИЦУ",
        command=show_statistics_grid,
        bg="#2ECC71",
        fg="white",
        font=("Arial", 10, "bold"),
        padx=15,
    ).pack(side=tk.LEFT, padx=20)

    tk.Button(
        ctrl, text="ЗАКРЫТЬ", command=window.destroy, bg="#E74C3C", fg="white"
    ).pack(side=tk.RIGHT, padx=20)

    # Область таблицы
    main_container = tk.Frame(window)
    main_container.pack(fill=tk.BOTH, expand=True)

    canvas = tk.Canvas(main_container, bg="white", highlightthickness=0)
    v_scroll = tk.Scrollbar(main_container, orient="vertical", command=canvas.yview)
    h_scroll = tk.Scrollbar(window, orient="horizontal", command=canvas.xview)

    scrollable_frame = tk.Frame(canvas, bg="white")

    scrollable_frame.bind(
        "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
    )

    canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
    canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

    canvas.pack(side="left", fill="both", expand=True)
    v_scroll.pack(side="right", fill="y")
    h_scroll.pack(side="bottom", fill="x")

    def _on_mousewheel(event):
        canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    canvas.bind_all("<MouseWheel>", _on_mousewheel)


def edit_answers():
    """Запуск редактора ответов с парольной защитой."""
    key = open(filepath + "/key.key", "rb").read()

    fernet = Fernet(key)

    def check_password():
        """Проверка пароля."""
        if password_entry.get() == "oCG9NA":
            password_entry.delete(0, tk.END)
            open_editor_window()
            root.withdraw()
        else:
            messagebox.showerror("Ошибка", "Пароль неверный!")

    def open_editor_window():
        """Открытие редактора файла Otvet.txt."""
        filename = filepath + "/otvety/Otvet.txt"

        def load_data():
            try:
                with open(filename, "rb") as file:
                    encrypted_data = file.read()
                return (
                    fernet.decrypt(encrypted_data).decode("cp1251")
                    if encrypted_data
                    else " "
                )
            except FileNotFoundError:
                return " "

        editor_window = tk.Toplevel(root)
        editor_window.title("Редактирование файла Otvet.txt")

        def on_closing():
            for child in editor_window.winfo_children():
                if isinstance(child, tk.Toplevel):
                    child.destroy()
            editor_window.destroy()

        editor_window.protocol("WM_DELETE_WINDOW", on_closing)

        text_area = scrolledtext.ScrolledText(editor_window, undo=True)
        text_area.pack(expand=True, fill="both")
        text_area.insert("1.0", load_data())

        def refresh_text_area():
            text_area.delete("1.0", tk.END)
            text_area.insert("1.0", load_data())

        def close_without_saving():
            on_closing()

        def add_task_dialog():
            """Диалог добавления новой задачи с выбором приоритета навыков и номера задания."""
            try:
                with open("set.txt", "r", encoding="utf-8") as f:
                    base_path = f.read().strip()
                key_path = os.path.join(base_path, "key.key")
                otvet_path = os.path.join(base_path, "otvety", "Otvet.txt")
            except Exception as e:
                messagebox.showerror(
                    "Ошибка", f"Не удалось прочитать структуру папок:\n{e}"
                )
                return

            try:
                with open(key_path, "rb") as f:
                    fernet_key = f.read()
                fernet_task = Fernet(fernet_key)
            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось загрузить ключ:\n{e}")
                return

            # 🔧 УВЕЛИЧЕНО: размер окна и отступы
            dialog = tk.Toplevel(editor_window)
            dialog.title("Добавить задачу")
            dialog.geometry("1400x900")
            dialog.transient(editor_window)
            _safe_grab_set(dialog)

            CANVAS_WIDTH = 600
            CANVAS_HEIGHT = 500

            main_container = tk.Frame(dialog)
            main_container.pack(fill="both", expand=True, padx=15, pady=15)

            # ================= ЛЕВАЯ ЧАСТЬ =================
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

            # 🔧 УВЕЛИЧЕНО: шрифты и размеры полей
            tk.Label(input_frame, text="Префикс: ", font=("Arial", 12)).grid(
                row=0, column=0, sticky="w", pady=6
            )
            ent1 = tk.Entry(input_frame, width=40, font=("Arial", 12))
            ent1.grid(row=0, column=1, padx=(10, 0), pady=6)

            tk.Label(input_frame, text="Ответ: ", font=("Arial", 12)).grid(
                row=1, column=0, sticky="w", pady=6
            )
            ent2 = tk.Entry(input_frame, width=40, font=("Arial", 12))
            ent2.grid(row=1, column=1, padx=(10, 0), pady=6)

            tk.Label(input_frame, text="Сложность (0-2): ", font=("Arial", 12)).grid(
                row=2, column=0, sticky="w", pady=6
            )
            difficulty_var = tk.StringVar(value="0")
            difficulty_combo = ttk.Combobox(
                input_frame,
                textvariable=difficulty_var,
                values=["0", "1", "2"],
                state="readonly",
                width=8,
                font=("Arial", 12),
            )
            difficulty_combo.grid(row=2, column=1, sticky="w", padx=(10, 0), pady=6)

            tk.Label(input_frame, text="Задание (1-10): ", font=("Arial", 12)).grid(
                row=3, column=0, sticky="w", pady=6
            )
            task_num_var = tk.StringVar(value="1")
            task_num_combo = ttk.Combobox(
                input_frame,
                textvariable=task_num_var,
                values=[str(i) for i in range(1, 11)],
                state="readonly",
                width=8,
                font=("Arial", 12),
            )
            task_num_combo.grid(row=3, column=1, sticky="w", padx=(10, 0), pady=6)

            # ================= ПРАВАЯ ЧАСТЬ =================
            right_frame = tk.Frame(main_container)
            right_frame.pack(side="right", fill="both", expand=True, padx=(10, 0))

            tk.Label(
                right_frame, text="Доступные микронавыки:", font=("Arial", 13, "bold")
            ).pack(anchor="w", pady=(0, 8))

            # 🔧 exportselection=False запрещает снятие выделения при клике на приоритет
            skills_listbox = tk.Listbox(
                right_frame,
                height=10,
                selectmode=tk.SINGLE,
                font=("Segoe UI", 12),
                exportselection=False,
            )
            skills_listbox.pack(fill="both", expand=True, pady=5)

            # 🔧 Двойной клик для быстрого добавления
            skills_listbox.bind("<Double-1>", lambda event: add_selected_skill())

            skill_ids_map = []

            db_path = os.path.join(base_path, "database.db")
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
                    font=("Arial", 11),
                ).pack()

            prio_frame = tk.Frame(right_frame)
            prio_frame.pack(fill="x", pady=5)
            tk.Label(prio_frame, text="Приоритет: ", font=("Arial", 12)).pack(
                side="left"
            )
            priority_var = tk.StringVar(value="средний")
            priority_combo = ttk.Combobox(
                prio_frame,
                textvariable=priority_var,
                values=["низкий", "средний", "высокий"],
                state="readonly",
                width=12,
                font=("Arial", 12),
            )
            priority_combo.pack(side="left", padx=5)
            # 🔧 Явная установка значения по умолчанию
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

            # =================================================================
            # 🔧 ВСЕ ФУНКЦИИ ОПРЕДЕЛЕНЫ ЗДЕСЬ, ДО СОЗДАНИЯ КНОПОК
            # =================================================================
            def insert_image():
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
                sel = skills_listbox.curselection()
                if not sel:
                    messagebox.showwarning(
                        "Внимание", "Сначала выберите микронавык из списка!"
                    )
                    return

                idx = sel[0]
                skill_id = skill_ids_map[idx]
                display_name = skills_listbox.get(idx)

                # 🔧 Надёжное чтение приоритета напрямую из виджета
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
                sel = selected_skills_tree.selection()
                if not sel:
                    return
                idx = selected_skills_tree.index(sel[0])
                selected_skills_tree.delete(sel[0])
                del selected_skills_data[idx]

            def save_data():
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
                task_dir = os.path.join(base_path, task_num)
                os.makedirs(task_dir, exist_ok=True)
                image_path = os.path.join(task_dir, task_filename)

                try:
                    current_image_pil.convert("L").save(image_path, "JPEG", quality=95)

                    try:
                        with open(otvet_path, "rb") as f:
                            encrypted_data = f.read()
                        decrypted_data = (
                            fernet_task.decrypt(encrypted_data).decode("cp1251")
                            if encrypted_data
                            else ""
                        )
                    except FileNotFoundError:
                        decrypted_data = ""

                    new_line = f"\n{task_filename} {answer} {difficulty}"
                    updated_data = decrypted_data + new_line
                    encrypted_updated = fernet_task.encrypt(
                        updated_data.encode("cp1251")
                    )

                    with open(otvet_path, "wb") as f:
                        f.write(encrypted_updated)

                    # 🔧 Сохранение навыков с приоритетами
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

                    # 🔧 Очистка только изображения и ответа, остальные поля сохраняются
                    canvas.delete("all")
                    current_image_pil = None
                    ent2.delete(0, tk.END)
                    # Оставляем: prefix (ent1), difficulty (difficulty_var), task_num (task_num_var), selected_skills_data

                except Exception as e:
                    messagebox.showerror("Ошибка", f"Не удалось сохранить:\n{e}")

            # =================================================================
            # 🔧 КНОПКИ СОЗДАЮТСЯ ТЕПЕРЬ, КОГДА ФУНКЦИИ УЖЕ СУЩЕСТВУЮТ
            # =================================================================
            btn_frame = tk.Frame(left_frame)
            btn_frame.pack(fill="x", pady=15)

            tk.Button(
                btn_frame,
                text="Вставить изображение",
                command=insert_image,
                font=("Arial", 13, "bold"),
                height=2,
            ).pack(side="top", pady=8, fill="x")
            tk.Button(
                btn_frame,
                text="Сохранить",
                command=save_data,
                font=("Arial", 14, "bold"),
                bg="#4CAF50",
                fg="white",
                height=2,
            ).pack(side="top", pady=8, fill="x")

            tk.Button(
                right_frame,
                text="➕ Добавить к задаче",
                bg="#4a90e2",
                fg="white",
                font=("Arial", 11, "bold"),
                command=add_selected_skill,
            ).pack(fill="x", pady=5)
            tk.Button(
                right_frame,
                text="❌ Убрать выделенный",
                bg="#ef4444",
                fg="white",
                font=("Arial", 10),
                command=remove_selected_skill,
            ).pack(fill="x", pady=5)

            return dialog

        def refresh_text_area():
            text_area.delete("1.0", tk.END)
            text_area.insert("1.0", load_data())

        def close_without_saving():
            on_closing()

        def open_errors_window():
            """Окно управления ошибками."""
            errors_window = tk.Toplevel(editor_window)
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

            ttk.Label(edit_frame, text="Имя файла:").grid(
                row=0, column=0, sticky=tk.W, pady=5
            )
            filename_display = ttk.Label(
                edit_frame, textvariable=current_filename, font=("Arial", 10, "bold")
            )
            filename_display.grid(row=0, column=1, sticky=tk.W, pady=5, padx=5)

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

            def load_answers():
                try:
                    otvet_file = filepath + "/otvety/Otvet.txt"
                    encrypted_data = open(otvet_file, "rb").read()
                    return (
                        fernet.decrypt(encrypted_data).decode("cp1251")
                        if encrypted_data
                        else " "
                    )
                except FileNotFoundError:
                    return " "

            def save_answers(answers_text):
                """Сохранение зашифрованных ответов."""
                try:
                    otvet_file = filepath + "/otvety/Otvet.txt"
                    encrypted_data = fernet.encrypt(answers_text.encode("cp1251"))
                    with open(otvet_file, "wb") as f:
                        f.write(encrypted_data)
                    return True
                except Exception as e:
                    messagebox.showerror("Ошибка", f"Не удалось сохранить файл:\n{e}")
                    return False

            def find_all_students(filename_val, new_answer):
                """Поиск учеников для каскадного обновления."""
                affected_update = []
                affected_no_update = []
                stat_file = filepath + "/variant/statistic.txt"
                if not os.path.exists(stat_file):
                    return affected_update, affected_no_update

                base_name = os.path.basename(filename_val)
                try:
                    with open(stat_file, "r", encoding="cp1251") as f:
                        for line in f:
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
                                                utils.calculate_grade(new_total)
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
                _safe_grab_set(preview_win)

                result = {"confirmed": False}

                main_frame = ttk.Frame(preview_win)
                main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

                if affected_update:
                    ttk.Label(
                        main_frame,
                        text=f"Будут обновлены: {len(affected_update)} учеников",
                        font=("Arial", 11, "bold"),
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

                    tree_update.tag_configure("will_update", background="#d4edda")
                    tree_update.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

                if affected_no_update:
                    ttk.Label(
                        main_frame,
                        text=f"⚠️ Не будут обновлены: {len(affected_no_update)} учеников",
                        font=("Arial", 11, "bold"),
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

                    tree_no_update.tag_configure("no_update", background="#f8f9fa")
                    tree_no_update.pack(fill=tk.BOTH, expand=True)

                btn_frame = ttk.Frame(preview_win)
                btn_frame.pack(pady=15)

                def on_confirm():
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
                stat_file = filepath + "/variant/statistic.txt"

                if not affected_update:
                    return True

                try:
                    with open(stat_file, "r", encoding="cp1251") as f:
                        lines = f.readlines()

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
                                                utils.calculate_grade(new_total)
                                            )

                                        new_lines.append("|".join(parts) + "\n")
                                        modified = True
                                        break
                        if not modified:
                            new_lines.append(line)

                    with open(stat_file, "w", encoding="cp1251") as f:
                        f.writelines(new_lines)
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

                answers = load_answers()
                key_name = os.path.basename(filename_val)
                found = False
                new_lines = []

                for line in answers.splitlines():
                    vals = line.strip().split()
                    if len(vals) >= 1 and vals[0] == key_name:
                        new_lines.append(f"{key_name} {answer} {difficulty}")
                        found = True
                    else:
                        new_lines.append(line)

                if not found:
                    new_lines.append(f"{key_name} {answer} {difficulty}")

                new_answers = "\n".join([ln for ln in new_lines if ln.strip() != ""])
                if save_answers(new_answers):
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

                answers = load_answers()
                key_name = os.path.basename(filename_val)
                found = False
                new_lines = []

                for line in answers.splitlines():
                    vals = line.strip().split()
                    if len(vals) >= 1 and vals[0] == key_name:
                        new_lines.append(f"{key_name} {answer} {difficulty}")
                        found = True
                    else:
                        new_lines.append(line)

                if not found:
                    new_lines.append(f"{key_name} {answer} {difficulty}")

                new_answers = "\n".join([ln for ln in new_lines if ln.strip() != ""])
                if save_answers(new_answers):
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
                oshibki_file = filepath + "/oshibki.txt"

                try:
                    if not os.path.exists(oshibki_file):
                        return

                    with open(oshibki_file, "r", encoding="cp1251") as f:
                        errors = f.read()

                    error_list = errors.split()
                    new_error_list = [err for err in error_list if err != filename_val]

                    with open(oshibki_file, "w", encoding="cp1251") as f:
                        f.write("  ".join(new_error_list))

                    update_tree()
                    current_filename.set("")
                    current_answer.set("")
                    current_difficulty.set("")
                    image_label.config(image="", text="")

                except Exception as e:
                    messagebox.showerror("Ошибка", f"Не удалось сохранить:\n{e}")

            def remove_all_errors_global():
                """Удаление всех ошибок из отчёта."""
                oshibki_file = filepath + "/oshibki.txt"
                if not os.path.exists(oshibki_file):
                    return

                if not messagebox.askyesno("Подтверждение", "Удалить ВСЕ ошибки?"):
                    return

                try:
                    with open(oshibki_file, "w", encoding="cp1251") as f:
                        f.write("")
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

                oshibki_file = filepath + "/oshibki.txt"
                try:
                    errors = open(oshibki_file).read()
                except FileNotFoundError:
                    errors = " "

                answers = load_answers()
                ans_map = {}
                for line in answers.splitlines():
                    vals = line.strip().split()
                    if len(vals) >= 3:
                        ans_map[vals[0]] = (vals[1], vals[2])
                    elif len(vals) >= 2:
                        ans_map[vals[0]] = (vals[1], "0")

                data_list = []
                unique_files = set(errors.split())
                for filename_val in unique_files:
                    base = os.path.basename(filename_val)
                    answer = ans_map.get(base, ("Данного файла нет в ответах", " "))[0]
                    count_errors = errors.split().count(filename_val)
                    data_list.append((filename_val, answer, count_errors))

                data_list.sort(key=lambda x: x[2], reverse=True)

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

                answers = load_answers()
                base = os.path.basename(filename_val)
                answer = " "
                difficulty = "0"

                for line in answers.splitlines():
                    vals = line.strip().split()
                    if len(vals) >= 2 and vals[0] == base:
                        answer = vals[1]
                        if len(vals) >= 3:
                            difficulty = vals[2]
                        break

                current_answer.set(answer)
                current_difficulty.set(difficulty)
                errors_window.update_idletasks()

                image_path = filepath + filename_val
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
                image_path = filepath + filename_val

                if not os.path.exists(image_path):
                    messagebox.showerror("Ошибка", f"Файл не найден:\n{image_path}")
                    return

                open_drawing_window(image_path, filename_val)

            def open_drawing_window(image_path, filename_display):
                """Открывает окно с изображением и возможностью рисования."""
                draw_window = tk.Toplevel(errors_window)
                draw_window.title(f"Черновик - {os.path.basename(filename_display)}")
                draw_window.geometry("1200x800")

                # Загрузка изображения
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
                        # Window was destroyed or canvas no longer exists
                        pass

                draw_window.after(100, draw_scaled_image)

                def paint(event):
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
                    x, y = event.x, event.y
                    items = canv.find_overlapping(x - 15, y - 15, x + 15, y + 15)
                    for item in items:
                        if "drawing" in canv.gettags(item):
                            canv.delete(item)

                canv.bind("<B1-Motion>", paint)
                canv.bind("<B3-Motion>", erase)
                canv.bind("<Button-3>", erase)

            ttk.Button(
                edit_frame, text="Каскадный пересчёт", command=save_changes_errors
            ).grid(row=3, column=0, columnspan=2, pady=(15, 5), sticky=tk.EW, padx=5)
            ttk.Button(
                edit_frame,
                text="Сохранить ответ (без пересчёта)",
                command=save_answer_only,
            ).grid(row=4, column=0, columnspan=2, pady=(5, 5), sticky=tk.EW, padx=5)
            ttk.Button(
                edit_frame, text="Убрать из отчёта", command=remove_selected_from_report
            ).grid(row=5, column=0, columnspan=2, pady=(5, 5), sticky=tk.EW, padx=5)
            ttk.Button(
                edit_frame, text="Убрать все ошибки", command=remove_all_errors_global
            ).grid(row=6, column=0, columnspan=2, pady=(5, 15), sticky=tk.EW, padx=5)

            tree.bind("<<TreeviewSelect>>", on_select)
            tree.bind("<Double-1>", on_double_click)
            update_tree()

        button_frame = tk.Frame(editor_window)
        button_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=20)

        tk.Button(button_frame, text="Сохранить изменения", command=lambda: None).pack(
            side=tk.LEFT, padx=(0, 10)
        )
        tk.Button(button_frame, text="Добавить задачу", command=add_task_dialog).pack(
            side=tk.LEFT, padx=(0, 10)
        )
        tk.Button(
            button_frame, text="Управление ошибками", command=open_errors_window
        ).pack(side=tk.LEFT, padx=(0, 10))
        tk.Button(
            button_frame, text="Обновить содержимое", command=refresh_text_area
        ).pack(side=tk.LEFT, padx=(0, 10))
        tk.Button(
            button_frame, text="Закрыть без изменений", command=close_without_saving
        ).pack(side=tk.RIGHT)

    root = tk.Tk()
    root.title("Вход в систему")

    tk.Label(root, text="Введите пароль:").pack(pady=5)
    password_entry = tk.Entry(root, show="*")
    password_entry.pack(pady=5)
    fix_cyrillic_input(password_entry)

    tk.Button(root, text="Войти", command=check_password).pack(pady=5)
    root.mainloop()


def generate_custom_variant_pdf():
    """Пакетное формирование вариантов с прогресс-баром"""
    num_tasks = 10

    # Стильное окно
    dlg = ctk.CTkToplevel()
    dlg.title("Пакетный подбор вариантов")
    dlg.geometry("500x650")
    dlg.resizable(False, False)

    # Заголовок
    ctk.CTkLabel(
        dlg,
        text="Пакетное формирование вариантов",
        font=ctk.CTkFont(size=20, weight="bold"),
    ).pack(pady=20)

    # Фрейм со скроллом для заданий
    scroll_frame = ctk.CTkScrollableFrame(dlg, height=300)
    scroll_frame.pack(fill="both", expand=False, padx=20, pady=(0, 10))

    entries = []

    for i in range(1, num_tasks + 1):
        row = ctk.CTkFrame(scroll_frame)
        row.pack(fill="x", pady=6, padx=10)

        ctk.CTkLabel(
            row,
            text=f"Задание {i}",
            font=ctk.CTkFont(size=14, weight="bold"),
            width=100,
        ).pack(side="left", padx=(10, 15))

        e = ctk.CTkEntry(row, width=80, height=35, font=ctk.CTkFont(size=14))
        e.insert(0, "0")
        e.pack(side="left")
        fix_cyrillic_input(e)
        entries.append(e)

    # Количество вариантов
    count_frame = ctk.CTkFrame(dlg)
    count_frame.pack(fill="x", padx=20, pady=10)

    ctk.CTkLabel(
        count_frame,
        text="Количество вариантов:",
        font=ctk.CTkFont(size=14, weight="bold"),
    ).pack(side="left", padx=(10, 10))

    count_entry = ctk.CTkEntry(
        count_frame, width=100, height=35, font=ctk.CTkFont(size=14)
    )
    count_entry.insert(0, "1")
    count_entry.pack(side="left")
    fix_cyrillic_input(count_entry)

    # Кнопки управления заданиями
    btn_frame_tasks = ctk.CTkFrame(dlg)
    btn_frame_tasks.pack(fill="x", padx=20, pady=(0, 15))

    def fill_all():
        for e in entries:
            e.delete(0, "end")
            e.insert(0, "1")

    def clear_all():
        for e in entries:
            e.delete(0, "end")
            e.insert(0, "0")

    ctk.CTkButton(
        btn_frame_tasks,
        text="Заполнить всё (по 1)",
        command=fill_all,
        fg_color="#4CAF50",
        width=180,
    ).pack(side="left", padx=10)
    ctk.CTkButton(
        btn_frame_tasks,
        text="Убрать всё",
        command=clear_all,
        fg_color="#f44336",
        width=150,
    ).pack(side="right", padx=10)

    # Скрытый прогресс-бар и статус
    progress_frame = ctk.CTkFrame(dlg)
    progress_frame.pack(fill="x", padx=20, pady=10)
    progress_frame.pack_forget()  # Скрываем изначально

    progress_label = ctk.CTkLabel(progress_frame, text="", font=ctk.CTkFont(size=14))
    progress_label.pack(pady=10)

    progress_bar = ctk.CTkProgressBar(progress_frame, height=20)
    progress_bar.pack(fill="x", padx=20, pady=(0, 10))
    progress_bar.set(0)

    done_btn = ctk.CTkButton(progress_frame, text="Закрыть", width=200)
    done_btn.pack(pady=10)
    done_btn.pack_forget()

    # Главная кнопка
    def do_generate():
        # Проверяем входные данные
        try:
            counts = []
            total_tasks = 0
            for i, e in enumerate(entries, start=1):
                val = e.get().strip()
                if val == "":
                    val = "0"
                n = int(val)
                if n < 0:
                    raise ValueError
                counts.append(n)
                total_tasks += n

            num_variants = int(count_entry.get().strip())
            if num_variants <= 0:
                raise ValueError("Количество вариантов должно быть > 0")
            if total_tasks == 0:
                messagebox.showwarning(
                    "Внимание", "Нужно указать хотя бы одно задание."
                )
                return

        except ValueError as e:
            messagebox.showerror("Ошибка", f"Некорректные данные: {e}")
            return

        # Скрываем основную панель, показываем прогресс
        for widget in dlg.winfo_children():
            if widget != progress_frame:
                widget.pack_forget()
        progress_frame.pack(fill="x", padx=20, pady=20)

        # Запускаем в отдельном потоке
        threading.Thread(
            target=lambda: generate_variants_batch(
                counts, num_variants, progress_bar, progress_label, done_btn, dlg
            ),
            daemon=True,
        ).start()

    # Нижняя панель с кнопками бок о бок
    bottom_frame = ctk.CTkFrame(dlg)
    bottom_frame.pack(fill="x", padx=30, pady=20)

    ctk.CTkButton(
        bottom_frame,
        text="Сформировать варианты",
        command=do_generate,
        height=45,
        font=ctk.CTkFont(size=16, weight="bold"),
        fg_color="#2196F3",
    ).pack(side="left", fill="x", expand=True, padx=(0, 10))

    ctk.CTkButton(
        bottom_frame,
        text="Отмена",
        command=dlg.destroy,
        height=45,
        fg_color="#f44336",
    ).pack(side="right")

    dlg.transient()
    _safe_grab_set(dlg)


def generate_variants_batch(
    counts, num_variants, progress_bar, progress_label, done_btn, dlg
):
    """Формирует пакет вариантов с прогрессом"""
    num_tasks = 10
    all_images = []
    current_date = datetime.now().strftime("%d.%m.%Y")

    # Собираем ВСЕ доступные изображения заранее
    progress_bar.set(0)
    progress_label.configure(text="Загрузка изображений...")
    dlg.update()

    for task_num in range(1, num_tasks + 1):
        need_per_variant = counts[task_num - 1]
        if need_per_variant == 0:
            continue

        task_dir = os.path.join(filepath, str(task_num))
        if not os.path.isdir(task_dir):
            continue

        images = []
        for ext in ("*.png", "*.jpg", "*.jpeg"):
            images.extend(glob.glob(os.path.join(task_dir, ext)))

        if images:
            all_images.append((task_num, images))

    if not all_images:
        progress_label.configure(text="Не найдено изображений!")
        done_btn.pack(pady=10)
        done_btn.configure(command=dlg.destroy)
        return

    total_steps = num_variants * 2  # По шагу на вариант + финал
    step = 0

    # Генерируем варианты
    for variant_num in range(1, num_variants + 1):
        # Генерируем случайный номер варианта (6-8 цифр)
        random_variant_id = random.randint(100000, 99999999)
        tasks_to_print = []

        # Выбираем случайные задания для этого варианта
        for task_num, images_list in all_images:
            need = counts[task_num - 1]
            if need > 0:
                random.shuffle(images_list)
                chosen = images_list[:need]
                for img_path in chosen:
                    tasks_to_print.append((task_num, img_path))

        # Считаем общее количество заданий для страниц
        total_tasks_in_variant = len(tasks_to_print)
        current_page = 1

        # Создаём PDF
        pdf_path = os.path.join(filepath, f"variant_{variant_num:02d}.pdf")
        c = pdf_canvas.Canvas(pdf_path, pagesize=A4)
        width, height = A4

        font_path = "C:\\Windows\\Fonts\\arial.ttf"
        if os.path.exists(font_path):
            pdfmetrics.registerFont(TTFont("Arial", font_path))
            c.setFont("Arial", 14)
        else:
            c.setFont("Helvetica", 14)

        y = height - 50

        # Шапка каждой страницы
        def draw_header(page_num, total_pages):
            c.setFont("Arial", 12) if os.path.exists(font_path) else c.setFont(
                "Helvetica", 12
            )
            header_text = f"Вариант №{random_variant_id} от {current_date}. Страница {page_num} из {total_pages}"
            c.drawString(50, height - 30, header_text)

        draw_header(
            current_page, total_tasks_in_variant // 4 + 1
        )  # ~4 задания на страницу

        y -= 60  # Отступ после шапки

        for task_idx, (t_num, img_path) in enumerate(tasks_to_print):
            # Новая страница если нужно
            if y < 150 or (task_idx > 0 and task_idx % 4 == 0):
                c.showPage()
                current_page += 1
                draw_header(current_page, total_tasks_in_variant // 4 + 1)
                y = height - 100

            c.setFont("Arial", 12) if os.path.exists(font_path) else c.setFont(
                "Helvetica", 12
            )
            c.drawString(50, y, f"Задание №{t_num}:")
            y -= 20

            try:
                img = Image.open(img_path)
                i_w, i_h = img.size
                aspect = i_h / i_w
                draw_w = 500
                draw_h = draw_w * aspect
                if y - draw_h < 50:
                    c.showPage()
                    current_page += 1
                    draw_header(current_page, total_tasks_in_variant // 4 + 1)
                    y = height - 100
                c.drawImage(img_path, 50, y - draw_h, width=draw_w, height=draw_h)
                y -= draw_h + 40
            except:
                c.drawString(50, y, f"[Ошибка: {os.path.basename(img_path)}]")
                y -= 30

        c.save()

        step += 1
        progress = step / total_steps
        progress_bar.set(progress)
        progress_label.configure(
            text=f"Создано {variant_num}/{num_variants} вариантов..."
        )
        dlg.update()

    # Финальный шаг
    step += 1
    progress_bar.set(1.0)
    progress_label.configure(
        text=f"Готово! Созданы файлы variant_01.pdf - variant_{num_variants:02d}.pdf"
    )
    done_btn.pack(pady=10)
    done_btn.configure(command=dlg.destroy)


def navikis():
    app = SkillLabeler(parent=nachalo, base_path=filepath)
    app.run()


def uch():
    global selected_student_fio, students_data
    students_data = []
    combined_data = []  # данные для таблицы (объединённый диапазон)
    period1_data = []  # данные для гистограммы (период 1)
    period2_data = []  # данные для гистограммы (период 2)
    global class_var, surname_var, name_var, patronymic_var
    global surname_combobox, name_combobox, patronymic_combobox

    window = tk.Toplevel()
    window.title("Статистика одного ученика")
    # window.state('zoomed')		  # разворачиваем на весь экран

    utils.load_student_data()  # заполняет students_data списком (класс, фамилия, имя, отчество)

    # =========================================================================
    # НАСТРОЙКА СТИЛЕЙ
    # =========================================================================
    style = ttk.Style()
    style.theme_use("clam")

    style.configure(
        "Custom.Treeview",
        background="white",
        foreground="black",
        fieldbackground="white",
        rowheight=25,
        font=("Arial", 9),
    )
    style.configure(
        "Custom.Treeview.Heading",
        background="#4a90e2",
        foreground="white",
        font=("Arial", 10, "bold"),
    )
    style.map(
        "Custom.Treeview",
        background=[("selected", "#e3f2fd")],
        foreground=[("selected", "black")],
    )

    # =========================================================================
    # НИЖНИЙ КОНТЕЙНЕР (график + кнопки)
    # =========================================================================
    bottom_container = ttk.Frame(window)
    bottom_container.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=10)

    chart_frame = ttk.Frame(bottom_container, height=300)
    chart_frame.pack(side=tk.TOP, fill=tk.X, padx=0, pady=(0, 10))
    chart_frame.pack_propagate(False)

    button_frame = ttk.Frame(bottom_container)
    button_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=0, pady=0)

    # =========================================================================
    # ФРЕЙМ ФИЛЬТРОВ (TOP)
    # =========================================================================
    filter_frame = ttk.Frame(window)
    filter_frame.pack(side=tk.TOP, fill=tk.X, padx=10, pady=10)

    class_var = tk.StringVar()
    surname_var = tk.StringVar()
    name_var = tk.StringVar()
    patronymic_var = tk.StringVar()

    # Первая строка: класс, фамилия, имя, отчество
    ttk.Label(filter_frame, text="Класс:").grid(row=0, column=0, sticky=tk.W, padx=5)
    class_combobox = ttk.Combobox(filter_frame, textvariable=class_var, width=10)
    class_combobox["values"] = sorted(set(student[0] for student in students_data))
    class_combobox.grid(row=0, column=1, padx=5)

    ttk.Label(filter_frame, text="Фамилия:").grid(row=0, column=2, sticky=tk.W, padx=5)
    surname_combobox = ttk.Combobox(filter_frame, textvariable=surname_var, width=12)
    surname_combobox.grid(row=0, column=3, padx=5)

    ttk.Label(filter_frame, text="Имя:").grid(row=0, column=4, sticky=tk.W, padx=5)
    name_combobox = ttk.Combobox(filter_frame, textvariable=name_var, width=12)
    name_combobox.grid(row=0, column=5, padx=5)

    ttk.Label(filter_frame, text="Отчество:").grid(row=0, column=6, sticky=tk.W, padx=5)
    patronymic_combobox = ttk.Combobox(
        filter_frame, textvariable=patronymic_var, width=12
    )
    patronymic_combobox.grid(row=0, column=7, padx=5)

    # Вторая строка: два периода на одной строке
    period_font = ("Arial", 8)

    # Период 1
    ttk.Label(filter_frame, text="Период 1:", font=period_font).grid(
        row=1, column=0, sticky=tk.W, padx=2, pady=5
    )
    ttk.Label(filter_frame, text="с:", font=period_font).grid(
        row=1, column=1, sticky=tk.W, padx=2
    )
    start_date1_entry = DateEntry(
        filter_frame,
        width=10,
        background="darkblue",
        foreground="white",
        borderwidth=2,
        date_pattern="yyyy-mm-dd",
    )
    start_date1_entry.grid(row=1, column=2, padx=2, pady=5)

    ttk.Label(filter_frame, text="по:", font=period_font).grid(
        row=1, column=3, sticky=tk.W, padx=2
    )
    end_date1_entry = DateEntry(
        filter_frame,
        width=10,
        background="darkblue",
        foreground="white",
        borderwidth=2,
        date_pattern="yyyy-mm-dd",
    )
    end_date1_entry.grid(row=1, column=4, padx=2, pady=5)

    # Период 2
    ttk.Label(filter_frame, text="Период 2:", font=period_font).grid(
        row=1, column=5, sticky=tk.W, padx=5, pady=5
    )
    ttk.Label(filter_frame, text="с:", font=period_font).grid(
        row=1, column=6, sticky=tk.W, padx=2
    )
    start_date2_entry = DateEntry(
        filter_frame,
        width=10,
        background="darkblue",
        foreground="white",
        borderwidth=2,
        date_pattern="yyyy-mm-dd",
    )
    start_date2_entry.grid(row=1, column=7, padx=2, pady=5)

    ttk.Label(filter_frame, text="по:", font=period_font).grid(
        row=1, column=8, sticky=tk.W, padx=2
    )
    end_date2_entry = DateEntry(
        filter_frame,
        width=10,
        background="darkblue",
        foreground="white",
        borderwidth=2,
        date_pattern="yyyy-mm-dd",
    )
    end_date2_entry.grid(row=1, column=9, padx=2, pady=5)

    # Кнопка обновления
    refresh_button = ttk.Button(filter_frame, text="Обновить", width=12)
    refresh_button.grid(row=1, column=10, padx=5, pady=5)

    # Метки количества записей
    count_label1 = ttk.Label(filter_frame, text="П1: 0", font=("Arial", 8))
    count_label1.grid(row=1, column=11, padx=5, pady=5)
    count_label2 = ttk.Label(filter_frame, text="П2: 0", font=("Arial", 8))
    count_label2.grid(row=1, column=12, padx=5, pady=5)

    # Установка дат по умолчанию
    def set_default_dates():
        today = datetime.now().date()
        # Первый период: предыдущий месяц (с 1 по последний день)
        if today.month == 1:
            first_month = datetime(today.year - 1, 12, 1).date()
            last_day = (datetime(today.year, 1, 1) - timedelta(days=1)).day
            last_month = datetime(today.year - 1, 12, last_day).date()
        else:
            first_month = datetime(today.year, today.month - 1, 1).date()
            last_day = (datetime(today.year, today.month, 1) - timedelta(days=1)).day
            last_month = datetime(today.year, today.month - 1, last_day).date()
        start_date1_entry.set_date(first_month)
        end_date1_entry.set_date(last_month)

        # Второй период: текущий месяц с 1 по сегодня
        start_date2_entry.set_date(datetime(today.year, today.month, 1).date())
        end_date2_entry.set_date(today)

    set_default_dates()

    # =========================================================================
    # ФРЕЙМ ДЛЯ ТАБЛИЦЫ
    # =========================================================================
    table_frame = ttk.Frame(window)
    table_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=10)

    # =========================================================================
    # TREEVIEW (ТАБЛИЦА)
    # =========================================================================
    columns = (
        "№",
        "Вариант",
        "ФИО",
        "Дата",
        "Класс",
        "Оценка",
        "Зад.1",
        "Зад.2",
        "Зад.3",
        "Зад.4",
        "Зад.5",
        "Зад.6",
        "Зад.7",
        "Зад.8",
        "Зад.9",
        "Зад.10",
        "Сумма",
        "Теория",
    )

    tree = ttk.Treeview(
        table_frame,
        columns=columns,
        show="headings",
        style="Custom.Treeview",
        height=20,
    )

    column_widths = {
        "№": 40,
        "Вариант": 60,
        "ФИО": 200,
        "Дата": 90,
        "Класс": 60,
        "Оценка": 60,
        "Сумма": 60,
    }

    # Инициализация заголовков (без параметра font)
    for col in columns:
        tree.heading(col, text=col)
        if col in column_widths:
            tree.column(col, width=column_widths[col], anchor=tk.CENTER)
        elif col.startswith("Зад."):
            tree.column(col, width=80, anchor=tk.CENTER)
        else:
            tree.column(col, width=100, anchor=tk.CENTER)

    vsb = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    hsb = ttk.Scrollbar(table_frame, orient="horizontal", command=tree.xview)
    tree.configure(xscrollcommand=hsb.set)

    tree.grid(row=0, column=0, sticky="nsew")
    vsb.grid(row=0, column=1, sticky="ns")
    hsb.grid(row=1, column=0, sticky="ew")

    table_frame.grid_rowconfigure(0, weight=1)
    table_frame.grid_columnconfigure(0, weight=1)

    # =========================================================================
    # ОБНОВЛЕННАЯ ФУНКЦИЯ ПОСТРОЕНИЯ ГИСТОГРАММЫ (в стиле начального экрана)
    # =========================================================================
    def update_task_histogram():
        """Обновляет гистограмму: накопленные столбцы в синей гамме"""
        for widget in chart_frame.winfo_children():
            widget.destroy()

        if not period1_data and not period2_data:
            ttk.Label(
                chart_frame,
                text="Нет данных для отображения графика",
                font=("Arial", 12),
            ).pack(expand=True)
            return

        def calc_correct_incorrect(data):
            correct = [0] * 10
            incorrect = [0] * 10
            for student in data:
                for i in range(10):
                    try:
                        score = int(student["raw_scores"][i])
                        if score == 1:
                            correct[i] += 1
                        else:
                            incorrect[i] += 1
                    except (IndexError, ValueError):
                        incorrect[i] += 1
            return correct, incorrect

        correct1, incorrect1 = calc_correct_incorrect(period1_data)
        correct2, incorrect2 = calc_correct_incorrect(period2_data)

        # Создаем фигуру с белым фоном, как на главном экране
        fig, ax = plt.subplots(figsize=(10, 3.5), dpi=100)
        fig.patch.set_facecolor("white")  # Фон всей фигуры
        ax.set_facecolor("white")  # Фон области рисования

        task_numbers = np.arange(1, 11)
        bar_width = 0.35

        # --- ПАЛИТРА ЦВЕТОВ (Blue Theme) ---
        color_correct1 = "#4a90e2"  # Небесно-синий (Период 1)
        color_correct2 = "#1976D2"  # Насыщенный синий (Период 2)
        color_incorrect = "#E0E0E0"  # Светло-серый для ошибок (не отвлекает)

        # Рисуем накопленные столбцы (Stacked Bar)
        # Период 1: Верные (снизу) + Ошибки (сверху)
        ax.bar(
            task_numbers - bar_width / 2,
            correct1,
            bar_width,
            color=color_correct1,
            label="П1: Верно",
            edgecolor="white",
            linewidth=0.5,
        )
        ax.bar(
            task_numbers - bar_width / 2,
            incorrect1,
            bar_width,
            bottom=correct1,
            color=color_incorrect,
            label="П1: Ошибка",
            edgecolor="white",
            linewidth=0.5,
        )

        # Период 2: Верные (снизу) + Ошибки (сверху)
        ax.bar(
            task_numbers + bar_width / 2,
            correct2,
            bar_width,
            color=color_correct2,
            label="П2: Верно",
            edgecolor="white",
            linewidth=0.5,
        )
        ax.bar(
            task_numbers + bar_width / 2,
            incorrect2,
            bar_width,
            bottom=correct2,
            color=color_incorrect,
            label="П2: Ошибка",
            edgecolor="white",
            linewidth=0.5,
        )

        # Добавляем подписи итогового количества сверху
        for i in range(10):
            total1 = correct1[i] + incorrect1[i]
            total2 = correct2[i] + incorrect2[i]
            if total1 > 0:
                ax.text(
                    task_numbers[i] - bar_width / 2,
                    total1 + 0.1,
                    str(total1),
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color="#666",
                )
            if total2 > 0:
                ax.text(
                    task_numbers[i] + bar_width / 2,
                    total2 + 0.1,
                    str(total2),
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color="#666",
                )

        # Оформление осей
        ax.set_xticks(task_numbers)
        ax.set_xticklabels([f"№{i}" for i in task_numbers], fontsize=9)
        ax.set_ylabel("Ученики", fontsize=10, fontweight="bold", color="#333")

        # Сетка (только горизонтальная, очень бледная)
        ax.yaxis.grid(True, linestyle="--", alpha=0.3, color="gray")
        ax.set_axisbelow(True)

        # Убираем лишние рамки (как в современных дашбордах)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#DDDDDD")
        ax.spines["bottom"].set_color("#DDDDDD")

        # Легенда
        ax.legend(loc="upper right", fontsize=8, frameon=False)

        fig.tight_layout()

        canvas = FigureCanvasTkAgg(fig, master=chart_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    # =========================================================================
    # ФУНКЦИЯ ОБНОВЛЕНИЯ ЗАГОЛОВКОВ СТОЛБЦОВ (добавляем * если есть ошибки)
    # =========================================================================
    def update_column_headings():
        """Обновляет заголовки столбцов заданий: добавляет * если в данных есть ошибки"""
        # Сначала проверяем, есть ли ошибки в общем периоде для каждого задания
        has_errors = [False] * 10
        for student in combined_data:
            for i in range(10):
                try:
                    score = int(student["raw_scores"][i])
                    if score == 0:
                        has_errors[i] = True
                except:
                    pass
        # Обновляем заголовки
        for i in range(10):
            col_name = f"Зад.{i + 1}"
            if has_errors[i]:
                tree.heading(col_name, text=f"{col_name}*")
            else:
                tree.heading(col_name, text=col_name)

    # =========================================================================
    # ФУНКЦИЯ ЗАГРУЗКИ ДАННЫХ
    # =========================================================================
    def load_and_display_data():
        nonlocal combined_data, period1_data, period2_data
        for item in tree.get_children():
            tree.delete(item)

        # Проверка, что filepath определён глобально
        if "filepath" not in globals():
            messagebox.showerror("Ошибка", "Переменная filepath не определена")
            return
        filename = filepath + "/variant/statistic.txt"
        selected_class = class_var.get()
        selected_student_fio = (
            f"{surname_var.get()} {name_var.get()} {patronymic_var.get()} ".strip()
        )

        # Получаем даты
        try:
            start1 = datetime.strptime(start_date1_entry.get(), "%Y-%m-%d").date()
            end1 = datetime.strptime(end_date1_entry.get(), "%Y-%m-%d").date()
            start2 = datetime.strptime(start_date2_entry.get(), "%Y-%m-%d").date()
            end2 = datetime.strptime(end_date2_entry.get(), "%Y-%m-%d").date()
        except ValueError:
            messagebox.showerror(
                "Ошибка", "Некорректный формат даты в одном из периодов"
            )
            return

        # Объединённый диапазон для таблицы (от минимальной даты до максимальной)
        combined_start = min(start1, start2)
        combined_end = max(end1, end2)

        # Читаем файл один раз
        try:
            encodings = ["utf-8", "cp1251", "windows-1251", "utf-8-sig"]
            file_content = None
            for encoding in encodings:
                try:
                    with open(filename, "r", encoding=encoding) as file:
                        file_content = file.readlines()
                    break
                except (UnicodeDecodeError, UnicodeError):
                    continue
            if file_content is None:
                with open(filename, "r", encoding="utf-8", errors="ignore") as file:
                    file_content = file.readlines()
        except FileNotFoundError:
            messagebox.showerror("Ошибка", f"Файл не найден: {filename}")
            return
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка при чтении файла: {str(e)}")
            return

        def parse_student(line):
            """Парсит строку в словарь, если она удовлетворяет фильтрам класса и ФИО, иначе None"""
            if not line.strip() or line.startswith("#"):
                return None
            data = line.split("|")
            if len(data) < 49:
                return None

            class_name = data[3].strip()
            try:
                student_date = datetime.strptime(data[2].strip(), "%Y-%m-%d").date()
            except ValueError:
                return None

            if selected_class and class_name != selected_class:
                return None

            fio = f"{data[4].strip()} {data[5].strip()} {data[6].strip()} "
            if selected_student_fio and selected_student_fio.lower() not in fio.lower():
                return None

            scores_with_time = []
            for i in range(10):
                score = data[27 + i].strip() if len(data) > 27 + i else "0"
                time_val = data[38 + i].strip() if len(data) > 38 + i else "00:00"
                scores_with_time.append(f"{score} ({time_val})")

            total_score = data[37].strip() if len(data) > 37 else "0"
            grade = data[48].strip() if len(data) > 48 else "-"
            theory = data[50].strip() if len(data) > 50 else "0"

            return {
                "variant": data[0].strip(),
                "fio": fio,
                "date": student_date.strftime("%Y-%m-%d"),
                "class": class_name,
                "grade": grade,
                "scores": scores_with_time,
                "total": total_score,
                "raw_scores": [
                    data[27 + i].strip() if len(data) > 27 + i else "0"
                    for i in range(10)
                ],
                "theory_total": theory,
                "date_obj": student_date,
            }

        combined = []
        p1 = []
        p2 = []

        for line in file_content:
            student = parse_student(line)
            if student is None:
                continue

            # Для таблицы: попадает ли в объединённый диапазон
            if combined_start <= student["date_obj"] <= combined_end:
                combined.append(student)

            # Для периодов
            if start1 <= student["date_obj"] <= end1:
                p1.append(student)
            if start2 <= student["date_obj"] <= end2:
                p2.append(student)

        combined_data = combined
        period1_data = p1
        period2_data = p2

        count_label1.config(text=f"П1: {len(p1)}")
        count_label2.config(text=f"П2: {len(p2)}")

        # Заполняем таблицу объединёнными данными
        for idx, student in enumerate(combined, start=1):
            row_data = (
                [
                    idx,
                    student["variant"],
                    student["fio"],
                    student["date"],
                    student["class"],
                    student["grade"],
                ]
                + student["scores"]
                + [student["total"], student["theory_total"]]
            )

            tag = "evenrow" if idx % 2 == 0 else "oddrow"
            item_id = tree.insert("", "end", values=row_data, tags=(tag,))

            if any(score == "0" for score in student["raw_scores"]):
                tree.item(item_id, tags=(tag, "has_zero"))

        tree.tag_configure("oddrow", background="#f9f9f9")
        tree.tag_configure("evenrow", background="white")
        tree.tag_configure("has_zero", background="#ffebee")

        # Обновляем заголовки столбцов заданий (* при наличии ошибок)
        update_column_headings()

        update_task_histogram()

    # =========================================================================
    # ФУНКЦИИ ОБНОВЛЕНИЯ СПИСКОВ
    # =========================================================================
    def update_surname_list(event=None):
        selected_class = class_var.get()
        surnames = sorted(
            set(student[1] for student in students_data if student[0] == selected_class)
        )
        surname_combobox["values"] = surnames
        surname_var.set("")
        name_var.set("")
        patronymic_var.set("")
        load_and_display_data()

    def update_name_patronymic_list(event=None):
        selected_class = class_var.get()
        selected_surname = surname_var.get()

        matching_students = [
            student
            for student in students_data
            if student[0] == selected_class and student[1] == selected_surname
        ]

        names = sorted(set(student[2] for student in matching_students))
        patronymics = sorted(set(student[3] for student in matching_students))

        name_combobox["values"] = names
        patronymic_combobox["values"] = patronymics
        name_var.set("")
        patronymic_var.set("")
        load_and_display_data()

    def on_name_or_patronymic_change(event=None):
        load_and_display_data()

    def on_period_change(event=None):
        load_and_display_data()

    # Привязка событий
    class_combobox.bind("<<ComboboxSelected>>", update_surname_list)
    surname_combobox.bind("<<ComboboxSelected>>", update_name_patronymic_list)
    name_combobox.bind("<<ComboboxSelected>>", on_name_or_patronymic_change)
    patronymic_combobox.bind("<<ComboboxSelected>>", on_name_or_patronymic_change)
    start_date1_entry.bind("<<DateEntrySelected>>", on_period_change)
    end_date1_entry.bind("<<DateEntrySelected>>", on_period_change)
    start_date2_entry.bind("<<DateEntrySelected>>", on_period_change)
    end_date2_entry.bind("<<DateEntrySelected>>", on_period_change)

    refresh_button.config(command=load_and_display_data)

    def export_to_csv():
        file_path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV файлы", "*.csv"), ("Все файлы", "*.*")],
        )

        if file_path:
            with open(file_path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                headers = [tree.heading(col)["text"] for col in tree["columns"]]
                writer.writerow(headers)
                for item in tree.get_children():
                    writer.writerow(tree.item(item)["values"])
            messagebox.showinfo("Успех", f"Данные экспортированы в {file_path}")

    def exit_stat():
        window.destroy()
        nachalo.deiconify()

    # =========================================================================
    # КНОПКИ
    # =========================================================================
    export_button = ttk.Button(
        button_frame, text="Экспорт в CSV", command=export_to_csv
    )
    export_button.pack(side=tk.LEFT, padx=10, pady=10)

    clear_button = ttk.Button(
        button_frame,
        text="Очистить фильтры",
        command=lambda: [
            class_var.set(""),
            surname_var.set(""),
            name_var.set(""),
            patronymic_var.set(""),
            load_and_display_data(),
        ],
    )
    clear_button.pack(side=tk.LEFT, padx=10, pady=10)

    exit_button = ttk.Button(button_frame, text="Выход", command=exit_stat)
    exit_button.pack(side=tk.RIGHT, padx=10, pady=10)

    window.after(100, load_and_display_data)
    window.protocol("WM_DELETE_WINDOW", exit_stat)


# Функции обновления выпадающих списков
def update_surname_list(*args):
    selected_class = class_var.get()
    surnames = sorted(
        set(student[1] for student in students_data if student[0] == selected_class)
    )
    surname_combobox["values"] = surnames if surnames else ["Нет данных"]
    surname_var.set("")  # Сбрасываем значение фамилии, если класс изменен


def update_name_patronymic_list(*args):
    selected_class = class_var.get()
    selected_surname = surname_var.get()

    # Получение списка имен и отчеств на основе выбранного класса и фамилии
    names = sorted(
        set(
            student[2]
            for student in students_data
            if student[0] == selected_class and student[1] == selected_surname
        )
    )
    patronymics = sorted(
        set(
            student[3]
            for student in students_data
            if student[0] == selected_class and student[1] == selected_surname
        )
    )

    # Если для выбранной фамилии только одна запись, автоматически заполняем имя и отчество
    if len(names) == 1:
        name_var.set(names[0])
    else:
        name_combobox["values"] = names if names else ["Нет данных"]

    if len(patronymics) == 1:
        patronymic_var.set(patronymics[0])
    else:
        patronymic_combobox["values"] = patronymics if patronymics else ["Нет данных"]


def update_class_list():
    class_combobox["values"] = utils.load_class_list()  # Загрузка классов из файла
    class_combobox.set("")  # Сбрасываем выбранный вариант класса


# =========================================================================
# НОВЫЙ МОДУЛЬ АНАЛИТИКИ ЗАДАНИЙ
def statistick():
    """
    Главное окно аналитики по заданиям.
    Вкладка 2 (Ученик) полностью переработана под отображение динамики по датам для каждого задания.
    """

    # --- Вспомогательные функции загрузки данных ---
    def get_stats_dataframe(selected_class=None, start_date=None, end_date=None):
        """Читает statistic.txt и возвращает список словарей"""
        data_list = []
        filename = filepath + "/variant/statistic.txt"

        if not os.path.exists(filename):
            return []

        try:
            lines = []
            try:
                with open(filename, "r", encoding="cp1251") as f:
                    lines = f.readlines()
            except:
                with open(filename, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()

            for line in lines:
                parts = line.strip().split("|")
                if len(parts) < 37:
                    continue

                if parts[0].startswith("#"):
                    continue

                # Фильтр по классу
                row_class = parts[3].strip()
                if selected_class and row_class != selected_class:
                    continue

                # Фильтр по дате
                try:
                    row_date = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                except:
                    continue

                if start_date and row_date < start_date:
                    continue
                if end_date and row_date > end_date:
                    continue

                # Сбор данных
                fio = f"{parts[4].strip()} {parts[5].strip()} {parts[6].strip()}"

                # Результаты заданий
                task_results = {}
                for i in range(10):
                    val = parts[27 + i].strip()
                    task_results[i + 1] = int(val) if val in ["0", "1"] else 0

                data_list.append(
                    {
                        "date": row_date,
                        "class": row_class,
                        "fio": fio,
                        "tasks": task_results,
                    }
                )
            return data_list
        except Exception as e:
            print(f"Ошибка чтения статистики: {e}")
            return []

    # --- Создание окна ---
    anal_win = ctk.CTkToplevel()
    anal_win.title("Аналитика заданий ОГЭ")
    anal_win.geometry("1200x800")
    # anal_win.state('zoomed')

    # Создаем вкладки
    tabview = ctk.CTkTabview(anal_win)
    tabview.pack(fill="both", expand=True, padx=10, pady=10)

    tab_heatmap = tabview.add("Карта проблем")
    tab_student = tabview.add("По ученику")
    tab_class = tabview.add("Рост класса")

    # =====================================================================
    # ВКЛАДКА 1: КАРТА ПРОБЛЕМ (Тепловая карта)
    # =====================================================================
    def build_heatmap_tab():
        frame = tab_heatmap

        ctrl_frame = ctk.CTkFrame(frame)
        ctrl_frame.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(ctrl_frame, text="Класс:").pack(side="left", padx=5)
        cb_class = ctk.CTkComboBox(ctrl_frame, values=utils.load_class_list())
        cb_class.pack(side="left", padx=5)

        ctk.CTkLabel(ctrl_frame, text="С:").pack(side="left", padx=5)
        de_start = DateEntry(ctrl_frame, width=12, date_pattern="yyyy-mm-dd")
        de_start.pack(side="left", padx=5)

        ctk.CTkLabel(ctrl_frame, text="По:").pack(side="left", padx=5)
        de_end = DateEntry(ctrl_frame, width=12, date_pattern="yyyy-mm-dd")
        de_end.pack(side="left", padx=5)

        plot_frame = ctk.CTkFrame(frame, fg_color="white")
        plot_frame.pack(fill="both", expand=True, padx=10, pady=5)

        def draw_heatmap():
            for widget in plot_frame.winfo_children():
                widget.destroy()

            sel_class = cb_class.get()
            s_date = de_start.get_date()
            e_date = de_end.get_date()

            data = get_stats_dataframe(sel_class, s_date, e_date)
            if not data:
                ctk.CTkLabel(
                    plot_frame, text="Нет данных за период", text_color="black"
                ).pack(pady=20)
                return

            daily_stats = {}
            for row in data:
                d = row["date"]
                scores = [row["tasks"][i] for i in range(1, 11)]
                if d not in daily_stats:
                    daily_stats[d] = []
                daily_stats[d].append(scores)

            sorted_dates = sorted(daily_stats.keys())
            matrix = []
            for d in sorted_dates:
                day_avg = np.mean(daily_stats[d], axis=0)
                matrix.append(1 - day_avg)

            fig = Figure(figsize=(10, 6), dpi=100)
            ax = fig.add_subplot(111)

            data_array = np.array(matrix)
            if len(matrix) < 5:
                data_array = np.repeat(data_array, 3, axis=0)
                display_dates = []
                for d in sorted_dates:
                    display_dates.extend([d.strftime("%d.%m"), "", ""])
            else:
                display_dates = [d.strftime("%d.%m") for d in sorted_dates]

            smoothed = gaussian_filter(data_array, sigma=(0.8, 0.5))

            im = ax.imshow(
                smoothed, aspect="auto", cmap="YlOrRd", interpolation="bicubic"
            )

            ax.set_xticks(range(10))
            ax.set_xticklabels([f"#{i + 1}" for i in range(10)])
            ax.set_yticks(range(len(display_dates)))
            ax.set_yticklabels(display_dates, fontsize=8)

            ax.set_title(f"Карта ошибок: {sel_class}")
            plt.colorbar(im, ax=ax, label="Концентрация ошибок")

            canvas = FigureCanvasTkAgg(fig, master=plot_frame)
            canvas.draw()
            canvas.get_tk_widget().pack(fill="both", expand=True)

        ctk.CTkButton(ctrl_frame, text="Построить карту", command=draw_heatmap).pack(
            side="left", padx=20
        )

    build_heatmap_tab()

    # =====================================================================
    # ВКЛАДКА 2: ПО УЧЕНИКУ (ОБНОВЛЕННАЯ: ГРАФИКИ ПО ДАТАМ)
    # =====================================================================
    def build_student_tab():
        frame = tab_student

        # Левая панель фильтров (фиксированная)
        filter_panel = ctk.CTkFrame(frame, width=250)
        filter_panel.pack(side="left", fill="y", padx=10, pady=10)

        ctk.CTkLabel(
            filter_panel, text="1. Выберите класс:", font=("Arial", 12, "bold")
        ).pack(anchor="w", padx=10, pady=(10, 0))
        cb_class = ctk.CTkComboBox(filter_panel, values=utils.load_class_list())
        cb_class.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(
            filter_panel, text="2. Выберите ученика:", font=("Arial", 12, "bold")
        ).pack(anchor="w", padx=10, pady=(10, 0))
        cb_student = ctk.CTkComboBox(filter_panel, values=["Сначала выберите класс"])
        cb_student.pack(fill="x", padx=10, pady=5)

        # Логика обновления списка учеников
        def update_students(choice):
            cls = cb_class.get()
            s_list = []
            try:
                with open(filepath + "/ucheniki.txt", "r", encoding="cp1251") as f:
                    for line in f:
                        p = line.split("\t")
                        if len(p) >= 3 and p[0] == cls:
                            # Фамилия Имя Отчество
                            s_list.append(f"{p[1]} {p[2]} {p[3]}")
            except:
                pass

            # Если не получилось прочитать нормально (запасной вариант с пробелами)
            if not s_list:
                try:
                    with open(filepath + "/ucheniki.txt", "r", encoding="cp1251") as f:
                        for line in f:
                            p = line.split()
                            if len(p) > 3 and p[0] == cls:
                                s_list.append(f"{p[1]} {p[2]} {p[3]}")
                except:
                    pass

            cb_student.configure(values=sorted(s_list))
            if s_list:
                cb_student.set(s_list[0])

        cb_class.configure(command=update_students)

        ctk.CTkLabel(
            filter_panel, text="3. Задания (через запятую):", font=("Arial", 12, "bold")
        ).pack(anchor="w", padx=10, pady=(10, 0))
        entry_tasks = ctk.CTkEntry(filter_panel, placeholder_text="Например: 1, 5, 8")
        entry_tasks.pack(fill="x", padx=10, pady=5)
        fix_cyrillic_input(entry_tasks)

        ctk.CTkLabel(filter_panel, text="4. Период:", font=("Arial", 12, "bold")).pack(
            anchor="w", padx=10, pady=(10, 0)
        )
        de_s = DateEntry(filter_panel, width=12, date_pattern="yyyy-mm-dd")
        de_s.pack(padx=10, pady=5)
        de_e = DateEntry(filter_panel, width=12, date_pattern="yyyy-mm-dd")
        de_e.pack(padx=10, pady=5)

        # Правая часть - СКРОЛЛ для графиков
        scroll_charts = ctk.CTkScrollableFrame(frame, fg_color="transparent")
        scroll_charts.pack(side="right", fill="both", expand=True, padx=10, pady=10)

        def draw_student_chart():
            # Очистка старых графиков
            for widget in scroll_charts.winfo_children():
                widget.destroy()

            sel_class = cb_class.get()
            sel_student = cb_student.get()

            # Парсинг номеров заданий
            t_str = entry_tasks.get().strip()
            if not t_str:
                target_tasks = list(range(1, 11))
            else:
                try:
                    target_tasks = [
                        int(x.strip()) for x in t_str.split(",") if x.strip().isdigit()
                    ]
                    target_tasks = [t for t in target_tasks if 1 <= t <= 10]
                except:
                    target_tasks = list(range(1, 11))

            # Получаем все данные
            data = get_stats_dataframe(sel_class, de_s.get_date(), de_e.get_date())

            # Фильтр по конкретному ученику
            student_data = [d for d in data if d["fio"] == sel_student]

            if not student_data:
                ctk.CTkLabel(
                    scroll_charts,
                    text="Нет данных по этому ученику за выбранный период",
                    font=("Arial", 16),
                ).pack(pady=20)
                return

            # ГЕНЕРАЦИЯ ГРАФИКОВ ПО ЗАДАНИЯМ
            for task_num in target_tasks:
                # Группируем данные по датам для конкретного задания
                # Структура: { дата: [1, 0, 1] }  (список результатов попыток)
                date_results = {}

                for row in student_data:
                    d = row["date"]
                    res = row["tasks"].get(task_num, 0)
                    if d not in date_results:
                        date_results[d] = []
                    date_results[d].append(res)

                # Если ученик не решал это задание вообще - пропускаем или пишем сообщение
                if not date_results:
                    continue

                # Сортируем даты
                sorted_dates = sorted(date_results.keys())

                # Подготовка данных для matplotlib
                labels_date = [d.strftime("%d.%m") for d in sorted_dates]
                corrects = []
                wrongs = []

                for d in sorted_dates:
                    attempts = date_results[d]
                    c = sum(attempts)  # сумма единиц = кол-во верных
                    w = len(attempts) - c  # всего - верные = ошибки
                    corrects.append(c)
                    wrongs.append(w)

                # Создаем контейнер для одного графика (карточка)
                card_frame = ctk.CTkFrame(
                    scroll_charts, fg_color="white", corner_radius=10
                )
                card_frame.pack(fill="x", pady=10, padx=5)

                # Создаем фигуру Matplotlib
                fig = Figure(figsize=(8, 3), dpi=100)  # Широкий и невысокий график
                ax = fig.add_subplot(111)

                indices = np.arange(len(sorted_dates))
                width = 0.5

                # Рисуем столбцы (Stacked Bar)
                p1 = ax.bar(indices, corrects, width, color="#4CAF50", label="Верно")
                p2 = ax.bar(
                    indices,
                    wrongs,
                    width,
                    bottom=corrects,
                    color="#F44336",
                    label="Ошибка",
                )

                ax.set_title(
                    f"Задание №{task_num}", fontsize=12, fontweight="bold", pad=10
                )
                ax.set_xticks(indices)
                ax.set_xticklabels(labels_date, rotation=0, fontsize=9)
                ax.set_ylabel("Попытки")

                # Легенда только если есть оба типа данных, чтобы не загромождать
                if sum(wrongs) > 0:
                    ax.legend(loc="upper right", fontsize="small", frameon=False)

                # Сетка по Y
                ax.grid(axis="y", linestyle="--", alpha=0.5)

                # Убираем рамки
                ax.spines["top"].set_visible(False)
                ax.spines["right"].set_visible(False)

                # Добавляем цифры внутрь столбцов
                ax.bar_label(p1, label_type="center", color="white", fontsize=8)
                ax.bar_label(p2, label_type="center", color="white", fontsize=8)

                # Встраиваем
                canvas = FigureCanvasTkAgg(fig, master=card_frame)
                canvas.draw()
                canvas.get_tk_widget().pack(fill="both", expand=True, padx=5, pady=5)

        ctk.CTkButton(
            filter_panel,
            text="Построить графики",
            command=draw_student_chart,
            fg_color="green",
            hover_color="darkgreen",
            height=40,
        ).pack(pady=20, padx=10, fill="x")

    build_student_tab()

    # =====================================================================
    # ВКЛАДКА 3: РОСТ КЛАССА
    # =====================================================================
    def build_class_growth_tab():
        frame = tab_class

        top_panel = ctk.CTkFrame(frame)
        top_panel.pack(fill="x", padx=10, pady=10)

        ctk.CTkLabel(top_panel, text="Класс:").pack(side="left", padx=5)
        cb_cls = ctk.CTkComboBox(top_panel, values=utils.load_class_list())
        cb_cls.pack(side="left", padx=5)

        ctk.CTkLabel(top_panel, text="Задания (напр. 8,9):").pack(side="left", padx=5)
        ent_t = ctk.CTkEntry(top_panel, width=100, placeholder_text="8")
        ent_t.pack(side="left", padx=5)
        fix_cyrillic_input(ent_t)

        ctk.CTkLabel(top_panel, text="Период:").pack(side="left", padx=5)
        d_s = DateEntry(top_panel, width=10)
        d_s.pack(side="left", padx=2)
        d_e = DateEntry(top_panel, width=10)
        d_e.pack(side="left", padx=2)

        d_s.set_date(datetime.now() - timedelta(days=60))

        chart_box = ctk.CTkFrame(frame, fg_color="white")
        chart_box.pack(fill="both", expand=True, padx=10, pady=5)

        def draw_growth():
            sel_cls = cb_cls.get()
            raw_t = ent_t.get()
            if not raw_t:
                ts = [8]
            else:
                try:
                    ts = [int(x) for x in raw_t.split(",") if x.strip().isdigit()]
                except:
                    ts = [8]

            raw_data = get_stats_dataframe(sel_cls, d_s.get_date(), d_e.get_date())

            if not raw_data:
                for w in chart_box.winfo_children():
                    w.destroy()
                ctk.CTkLabel(chart_box, text="Нет данных", text_color="black").pack()
                return

            growth_data = {t: {} for t in ts}
            all_weeks = set()

            for row in raw_data:
                year, week, _ = row["date"].isocalendar()
                time_key = f"{year}-{week:02d}"
                all_weeks.add(time_key)

                for t in ts:
                    if row["tasks"].get(t) == 1:
                        growth_data[t][time_key] = growth_data[t].get(time_key, 0) + 1

            sorted_weeks = sorted(list(all_weeks))

            for w in chart_box.winfo_children():
                w.destroy()
            fig = Figure(figsize=(10, 5), dpi=100)
            ax = fig.add_subplot(111)

            x = np.arange(len(sorted_weeks))
            width = 0.8 / len(ts)

            for i, t in enumerate(ts):
                y_vals = [growth_data[t].get(w, 0) for w in sorted_weeks]
                pos = x + i * width - (len(ts) * width) / 2 + width / 2
                ax.bar(pos, y_vals, width, label=f"Задание {t}")

            labels_x = []
            for wk in sorted_weeks:
                y, w = map(int, wk.split("-"))
                d = datetime.strptime(f"{y}-W{w}-1", "%Y-W%W-%w").strftime("%d.%m")
                labels_x.append(d)

            ax.set_xticks(x)
            ax.set_xticklabels(labels_x)
            ax.set_xlabel("Начало недели")
            ax.set_ylabel("Кол-во решивших верно")
            ax.set_title(f"Динамика успеваемости класса {sel_cls}")
            ax.legend()
            ax.grid(axis="y", alpha=0.3)

            canvas = FigureCanvasTkAgg(fig, master=chart_box)
            canvas.draw()
            canvas.get_tk_widget().pack(fill="both", expand=True)

        ctk.CTkButton(top_panel, text="Показать динамику", command=draw_growth).pack(
            side="left", padx=20
        )

    build_class_growth_tab()


def start_oge():
    ctk.set_appearance_mode("Light")
    ctk.set_default_color_theme("blue")

    if not os.path.exists(filepath + "/test_uchenik.txt"):
        return

    utils.filelog("Формирую вариант")
    global students_data
    students_data = []
    s = []
    p = []

    with open(filepath + "/test_uchenik.txt", "r", encoding="cp1251") as file:
        first_line = file.readline().strip()
        second_line = file.readline().strip()
        m = first_line.split(",")
        p = second_line.split(",")
        m = [x.strip() for x in m]

    if os.path.exists(filepath + "/test_uchenik.txt"):
        os.remove(filepath + "/test_uchenik.txt")

    nvar = m[4].strip()

    student_key = f"{m[0]}_{m[1]}_{m[2]}_{m[3]}"
    sessions = utils.load_sessions()
    theory_total = 0
    is_restoring = False
    saved_data = {}

    # Сбрасываем tracking использования теории для нового теста
    theory_used_tasks.clear()

    # Сбрасываем флаг обновления навыков
    global skills_updated_flag
    skills_updated_flag = False

    # --- ИЗМЕНЕНИЕ 1: Добавляем переменную для накопленного времени ---
    global total_spent_before
    total_spent_before = 0

    if student_key in sessions:
        if str(sessions[student_key]["variant"]) == str(nvar):
            saved_data = sessions[student_key]
            is_restoring = True
            p = saved_data["images"]
            theory_total = saved_data.get("theory_total", 0)

            # Восстанавливаем время из предыдущих заходов
            total_spent_before = saved_data.get("total_spent_before", 0)

            global task_elapsed_time
            task_elapsed_time = {
                int(k): v for k, v in saved_data["elapsed_times"].items()
            }

    global start_time
    start_time = time.perf_counter()

    nachalo.withdraw()

    glavnoe = ctk.CTkToplevel()
    glavnoe.title(f"ОГЭ Информатика | Вариант №{nvar}")
    _maximize_window(glavnoe)
    glavnoe.minsize(1000, 600)

    # Показываем окно сразу с индикатором загрузки
    loading_label = ctk.CTkLabel(
        glavnoe, text="Загрузка теста...", font=("Segoe UI", 24)
    )
    loading_label.pack(expand=True)
    glavnoe.update()

    def build_test_interface():
        nonlocal glavnoe, loading_label
        loading_label.destroy()

        glavnoe.grid_columnconfigure(0, weight=1)
        glavnoe.grid_columnconfigure(1, weight=0)
        glavnoe.grid_rowconfigure(0, weight=1)

        # --- ЛЕВАЯ ПАНЕЛЬ ---
        left_frame = ctk.CTkFrame(glavnoe, fg_color="#FAFAFA")
        left_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)

        task_header = ctk.CTkFrame(
            left_frame, fg_color="white", height=60, corner_radius=10
        )
        task_header.pack(fill="x", pady=(0, 10))
        task_header.pack_propagate(False)

        task_title_label = ctk.CTkLabel(
            task_header, text="Задание № 1", font=Theme.CTK_LARGE, text_color="#333"
        )
        task_title_label.pack(side="left", padx=20, pady=10)

        timer_frame = ctk.CTkFrame(
            task_header,
            fg_color="#F5F5F5",
            corner_radius=12,
            border_width=2,
            border_color="#E0E0E0",
        )
        timer_frame.pack(side="left", padx=40)

        timer_label = ctk.CTkLabel(
            timer_frame,
            text="00:00",
            font=("Segoe UI", 28, "bold"),
            text_color="#333",
        )
        timer_label.pack(padx=15, pady=8)

        draft_btn_top = ctk.CTkButton(
            task_header,
            text="Черновик",
            width=120,
            height=40,
            fg_color="#D32F2F",
            hover_color="#B71C1C",
            text_color="white",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
            corner_radius=10,
            command=lambda: painting(),
        )
        draft_btn_top.pack(side="right", padx=20, pady=10)

        # --- КНОПКА ПОЧТА ---
        def open_messages_window():
            """Открытие окна чата с учителем."""
            # Получаем student_id
            student_id = None
            try:
                with open(filepath + "/ucheniki.txt", "r", encoding="cp1251") as u_file:
                    for line in u_file:
                        parts = line.strip().split("\t")
                        if (
                            len(parts) >= 7
                            and parts[0] == m[0]
                            and parts[1] == m[1]
                            and parts[2] == m[2]
                            and parts[3] == m[3]
                        ):
                            # Используем ID из ucheniki.txt (колонка 7)
                            student_id = int(parts[6])
                            break
            except Exception as e:
                print(f"Ошибка получения student_id: {e}")
                messagebox.showerror("Ошибка", "Не удалось определить ученика")
                return

            if student_id is None:
                messagebox.showerror("Ошибка", "Не удалось определить ученика")
                return

            # Открываем окно чата
            StudentChatWindow(glavnoe, student_id, m, filepath)

            # Обновляем индикатор после открытия чата
            update_message_badge()

        def update_message_badge():
            """Обновление индикатора непрочитанных сообщений."""
            try:
                # Получаем student_id
                student_id = None
                with open(filepath + "/ucheniki.txt", "r", encoding="cp1251") as u_file:
                    for line in u_file:
                        parts = line.strip().split("\t")
                        if (
                            len(parts) >= 7
                            and parts[0] == m[0]
                            and parts[1] == m[1]
                            and parts[2] == m[2]
                            and parts[3] == m[3]
                        ):
                            # Используем ID из ucheniki.txt (колонка 7)
                            student_id = int(parts[6])
                            break

                if student_id:
                    db_path = os.path.join(filepath, "database.db")
                    msg_manager = MessageManager(db_path)
                    unread_count = msg_manager.get_unread_count(student_id, for_student=True)

                    if unread_count > 0:
                        messages_btn.configure(text=f"Почта ({unread_count})")
                    else:
                        messages_btn.configure(text="Почта")
            except Exception as e:
                print(f"Ошибка обновления индикатора: {e}")

        # Создаем кнопку Почта
        messages_btn = ctk.CTkButton(
            task_header,
            text="Почта",
            width=120,
            height=40,
            fg_color="#0078D4",
            hover_color="#005A9E",
            text_color="white",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
            corner_radius=10,
            command=open_messages_window,
        )
        messages_btn.pack(side="right", padx=10, pady=10)

        # Обновляем индикатор при загрузке
        update_message_badge()

        def open_theory_window():
            nonlocal theory_total
            theory_total += 1
            current_task_idx = active_task if active_task is not None else 0
            task_num = current_task_idx + 1
            theory_used_tasks.add(
                task_num
            )  # Запоминаем что теория использована для этого задания
            theory_img_path = os.path.join(filepath, "teoriya", f"{task_num}.jpg")

            if not os.path.exists(theory_img_path):
                messagebox.showinfo(
                    "Теория",
                    f"Теоретический материал для задания №{task_num} пока отсутствует.",
                )
                return

            theory_win = tk.Toplevel()
            theory_win.title(f"Теория к заданию №{task_num}")
            theory_win.geometry("1000x800")
            # theory_win.state('zoomed')

            t_canv = tk.Canvas(theory_win, bg="white")
            t_canv.pack(fill="both", expand=True)

            try:
                original_image = Image.open(theory_img_path)
                theory_win.image_ref = original_image

                def resize_theory_image(event=None):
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
        try:
            with open(filepath + "/ucheniki.txt", "r", encoding="cp1251") as u_file:
                for line in u_file:
                    parts = line.strip().split("\t")
                    if (
                        len(parts) >= 6
                        and parts[0] == m[0]
                        and parts[1] == m[1]
                        and parts[2] == m[2]
                        and parts[3] == m[3]
                    ):
                        current_user_level = int(parts[5])
                        break
        except Exception as e:
            print(f"Ошибка определения уровня ученика: {e}")

        permission_level = -1
        try:
            perm_path = os.path.join(filepath, "teoriya", "perm.txt")
            if os.path.exists(perm_path):
                with open(perm_path, "r", encoding="utf-8") as p_file:
                    permission_level = int(p_file.read().strip())
        except:
            permission_level = -1

        if permission_level != -1 and current_user_level <= permission_level:
            theory_btn = ctk.CTkButton(
                task_header,
                text="Теория",
                width=120,
                height=40,
                fg_color="#1976D2",
                hover_color="#1565C0",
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

        # --- ПРАВАЯ ПАНЕЛЬ ---
        right_sidebar = ctk.CTkFrame(
            glavnoe, width=320, fg_color="#F5F5F5", corner_radius=0
        )
        right_sidebar.grid(row=0, column=1, sticky="nsew")
        right_sidebar.grid_propagate(False)

        info_frame = ctk.CTkFrame(right_sidebar, fg_color="white", corner_radius=10)
        info_frame.pack(fill="x", padx=10, pady=10)

        ctk.CTkLabel(
            info_frame, text=f"{m[1]} {m[2]}", font=Theme.CTK_LARGE, text_color="#333"
        ).pack(anchor="w", padx=15, pady=(10, 0))
        ctk.CTkLabel(
            info_frame,
            text=f"Класс: {m[0]} | Вариант: {nvar}",
            font=Theme.CTK_NORMAL,
            text_color="#666",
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
                fg_color="#E0E0E0",
                text_color="#333",
                hover_color="#D6D6D6",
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
                fg_color="#F9F9F9",
            )
            entry.pack(side="left", fill="x", expand=True, padx=5, pady=5)
            fix_cyrillic_input(entry)
            inputs.append(entry)

        bottom_frame = ctk.CTkFrame(right_sidebar, fg_color="#F5F5F5")
        bottom_frame.pack(side="bottom", fill="x", padx=10, pady=15)

        btn_later = ctk.CTkButton(
            bottom_frame,
            text="Отложить",
            command=lambda: save_for_later(),
            fg_color="#FF9800",
            hover_color="#FB8C00",
            height=45,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=16, weight="bold"),
            corner_radius=10,
        )
        btn_later.pack(fill="x", pady=5)

        btn_finish = ctk.CTkButton(
            bottom_frame,
            text="Сдать работу",
            command=lambda: (save_to_file(), check_answers()),
            fg_color="#43A047",
            hover_color="#388E3C",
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
        }

        global class_combobox, surname_combobox, name_combobox, patronymic_combobox
        class_combobox = type("obj", (object,), {"get": lambda: m[0]})
        surname_combobox = type("obj", (object,), {"get": lambda: m[1]})
        name_combobox = type("obj", (object,), {"get": lambda: m[2]})
        patronymic_combobox = type("obj", (object,), {"get": lambda: m[3]})
        data = m[5]

        def resize_image(event=None):
            if not state["current_pil_image"]:
                return
            image_canvas.update_idletasks()
            canvas_w = image_canvas.winfo_width()
            canvas_h = image_canvas.winfo_height()
            if canvas_w < 100 or canvas_h < 100:
                return

            try:
                img_w, img_h = state["current_pil_image"].size
                img_ratio = img_w / img_h
                canvas_ratio = canvas_w / canvas_h
                padding = 40
                if canvas_ratio > img_ratio:
                    new_h = canvas_h - padding
                    new_w = int(new_h * img_ratio)
                else:
                    new_w = canvas_w - padding
                    new_h = int(new_w / img_ratio)

                if new_w < 50 or new_h < 50:
                    return

                resized = state["current_pil_image"].resize(
                    (new_w, new_h), Image.Resampling.LANCZOS
                )
                state["current_photo_image"] = ImageTk.PhotoImage(resized)
                x_pos = canvas_w // 2
                y_pos = 10
                if state["canvas_image_id"]:
                    image_canvas.delete(state["canvas_image_id"])
                state["canvas_image_id"] = image_canvas.create_image(
                    x_pos, y_pos, anchor="n", image=state["current_photo_image"]
                )
            except Exception as e:
                print(f"Ошибка ресайза: {e}")

        image_canvas.bind("<Configure>", resize_image)

        def img(fle, n):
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
                        btn.configure(fg_color="#2196F3", text_color="white")
                    elif inputs[i].get().strip():
                        btn.configure(fg_color="#C8E6C9", text_color="#2E7D32")
                    else:
                        btn.configure(fg_color="#E0E0E0", text_color="#333")
            except:
                pass
            resize_image()

        def switch_task(task_number):
            global active_task, task_start_times, task_elapsed_time
            curr_t = time.perf_counter()
            if active_task is not None:
                elapsed = curr_t - task_start_times[active_task]
                task_elapsed_time[active_task] = (
                    task_elapsed_time.get(active_task, 0) + elapsed
                )
            active_task = task_number
            task_start_times[task_number] = curr_t

        for i in range(10):
            cmd = lambda x=i: (img(p[x], str(x + 1)), switch_task(x))
            buttons_ui[i].configure(command=cmd)

        def update_timer():
            elapsed = time.perf_counter() - start_time + total_spent_before
            minutes = int(elapsed // 60)
            seconds = int(elapsed % 60)
            timer_text = f"{minutes:02d}:{seconds:02d}"
            timer_label.configure(text=timer_text)

            if elapsed >= 3000:
                timer_label.configure(text_color="#D32F2F")
            elif elapsed >= 1800:
                timer_label.configure(text_color="#FF9800")
            else:
                timer_label.configure(text_color="#333")

            glavnoe.after(1000, update_timer)

        update_timer()

        def painting():
            global chernovik
            if chernovik is None:
                chernovik = tk.Toplevel()
                chernovik.title("Черновик (ЛКМ - Рисовать, ПКМ - Стереть)")
                chernovik.geometry("1200x800")
                # chernovik.state('zoomed')
                canv = tk.Canvas(chernovik, bg="white", cursor="arrow")
                canv.pack(fill="both", expand=True)

                def draw_scaled_image():
                    if not state["current_pil_image"]:
                        return
                    canv.update()
                    canvas_w = canv.winfo_width()
                    canvas_h = canv.winfo_height()
                    if canvas_w < 50 or canvas_h < 50:
                        return
                    img_w, img_h = state["current_pil_image"].size
                    img_ratio = img_w / img_h
                    max_img_height = int(canvas_h * 0.55)
                    max_img_width = canvas_w - 100
                    if max_img_width / img_ratio <= max_img_height:
                        new_w = max_img_width
                        new_h = int(new_w / img_ratio)
                    else:
                        new_h = max_img_height
                        new_w = int(new_h * img_ratio)
                    resized_img = state["current_pil_image"].resize(
                        (new_w, new_h), Image.Resampling.LANCZOS
                    )
                    chernovik.scaled_img = ImageTk.PhotoImage(resized_img)
                    x_pos = (canvas_w - new_w) // 2
                    y_pos = 30
                    canv.create_image(
                        x_pos, y_pos, anchor="nw", image=chernovik.scaled_img
                    )
                    line_y = y_pos + new_h + 20
                    canv.create_line(
                        50,
                        line_y,
                        canvas_w - 50,
                        line_y,
                        fill="#CCCCCC",
                        width=2,
                        dash=(5, 5),
                    )
                    canv.create_text(
                        canvas_w // 2,
                        line_y + 15,
                        text="↓ Место для вашей рекламы ↓",
                        fill="#999999",
                        font=("Segoe UI", 12),
                    )

                chernovik.after(100, draw_scaled_image)

                def paint(event):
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
                    x, y = event.x, event.y
                    items = canv.find_overlapping(x - 15, y - 15, x + 15, y + 15)
                    for item in items:
                        if "drawing" in canv.gettags(item):
                            canv.delete(item)

                canv.bind("<B1-Motion>", paint)
                canv.bind("<B3-Motion>", erase)
                canv.bind("<Button-3>", erase)

                def on_close():
                    global chernovik
                    chernovik.destroy()
                    chernovik = None

                chernovik.protocol("WM_DELETE_WINDOW", on_close)

        # --- ИЗМЕНЕНИЕ 2: Сохранение накопленного времени ---
        def save_for_later():
            global active_task, task_start_times, task_elapsed_time, total_spent_before
            if active_task is not None:
                current_t = time.perf_counter()
                elapsed = current_t - task_start_times[active_task]
                task_elapsed_time[active_task] = (
                    task_elapsed_time.get(active_task, 0) + elapsed
                )

            # Считаем длительность текущей сессии
            session_duration = time.perf_counter() - start_time

            current_answers = [entry.get() for entry in inputs]
            session_data = {
                "variant": nvar,
                "date": data,
                "images": p,
                "answers": current_answers,
                "elapsed_times": task_elapsed_time,
                "theory_total": theory_total,
                # Плюсуем текущее время к тому что было
                "total_spent_before": total_spent_before + session_duration,
            }
            all_sessions = utils.load_sessions()
            all_sessions[student_key] = session_data
            utils.save_sessions(all_sessions)
            glavnoe.destroy()
            nachalo.deiconify()

        def save_times():
            global active_task, task_start_times, task_elapsed_time
            if active_task is not None:
                current_t = time.perf_counter()
                elapsed = current_t - task_start_times[active_task]
                task_elapsed_time[active_task] = (
                    task_elapsed_time.get(active_task, 0) + elapsed
                )
                active_task = None
            all_tasks_times = [task_elapsed_time.get(task, 0) for task in range(10)]
            return "|".join(
                [
                    f"{t + 1}-{int(e // 60)}.{int(e % 60):02d}"
                    for t, e in enumerate(all_tasks_times)
                ]
            )

        # --- ИЗМЕНЕНИЕ 3: Расчет финального времени с учетом всех заходов ---
        def save_to_file():
            for e in inputs:
                e.configure(state="disabled")
            btn_finish.configure(state="disabled")

            time_str = save_times()
            global s, time_prohojdenye, total_score, grade, total_spent_before

            # Финальное время = (текущий сеанс) + (предыдущие сеансы)
            final_seconds = (time.perf_counter() - start_time) + total_spent_before
            time_prohojdenye = (
                f"{int(final_seconds // 60):02d}:{int(final_seconds % 60):02d}"
            )

            image_names = [os.path.basename(path) for path in p[:10]]
            correct_answers = {}
            try:
                lines = utils.load_encrypted(filename, key)
                for line in lines:
                    parts = line.strip().split()
                    if len(parts) >= 2:
                        correct_answers[parts[0]] = parts[1].lower()
            except:
                pass

            total_score = 0
            s = []
            bally_list = []

            # Проверка ответов и обновление микронавыков
            task_results = []  # [(task_num, filename, is_solved), ...]

            for i in range(10):
                user_ans = inputs[i].get().strip().lower()
                img_name = image_names[i]
                right_ans = correct_answers.get(img_name)
                is_solved = right_ans and user_ans == right_ans
                if is_solved:
                    bally_list.append("1")
                    s.append(1)
                    total_score += 1
                else:
                    bally_list.append("0")
                    s.append(0)
                    utils.oshibki(f"/{i + 1}/{img_name}\n")
                task_results.append((i + 1, img_name, is_solved))

            # Обновление микронавыков ученика после теста
            update_student_skills_after_test(
                student_key, task_results, filepath, theory_used_tasks
            )

            grade = utils.calculate_grade(total_score)
            user_ans_log = [
                inp.get().strip() if inp.get().strip() else "0" for inp in inputs
            ]
            comp_name = os.environ.get("COMPUTERNAME", socket.gethostname())

            u = (
                "|".join(
                    [
                        str(nvar),
                        str(time_prohojdenye),
                        str(data).strip(),
                        m[0],
                        m[1],
                        m[2],
                        m[3],
                        *image_names,
                        *user_ans_log,
                        *bally_list,
                        str(total_score),
                        str(time_str),
                        str(grade),
                        str(comp_name),
                    ]
                )
                + "|"
                + str(theory_total)
            )

            delete_student_session(student_key)
            try:
                with open(
                    filepath + "/variant/statistic.txt", "a", encoding="cp1251"
                ) as f:
                    f.write(u + "\n")
            except Exception as e:
                print(e)

            utils.update_uchenik_progress()

        def check_answers():
            global s, total_score, grade
            res_win = ctk.CTkToplevel()
            res_win.title("Результат тестирования")
            res_win.geometry("750x650")
            res_win.resizable(False, False)
            res_win.attributes("-topmost", True)
            res_win.lift()
            res_win.focus_force()
            color = "#43A047" if grade >= 4 else "#D32F2F"
            header_frame = ctk.CTkFrame(res_win, fg_color="white")
            header_frame.pack(fill="x", pady=(0, 10))
            ctk.CTkLabel(
                header_frame,
                text=f"Оценка: {grade}",
                font=("Segoe UI", 42, "bold"),
                text_color=color,
            ).pack(pady=(25, 5))
            ctk.CTkLabel(
                header_frame,
                text=f"Правильных ответов: {total_score} из 10",
                font=("Segoe UI", 16),
                text_color="#555",
            ).pack(pady=(0, 5))
            ctk.CTkLabel(
                header_frame,
                text=f"Время: {time_prohojdenye}",
                font=("Segoe UI", 12),
                text_color="#777",
            ).pack(pady=(0, 15))

            fig = Figure(figsize=(7, 3.5), dpi=100, facecolor="white")
            ax = fig.add_subplot(111)
            ax.set_facecolor("white")
            display_s = s if (s and len(s) == 10) else [0] * 10
            colors = ["#4CAF50" if val == 1 else "#F44336" for val in display_s]
            x_positions = list(range(1, 11))
            bars = ax.bar(
                x_positions,
                [1] * 10,
                width=0.7,
                color=colors,
                edgecolor="#333",
                linewidth=2,
                alpha=0.85,
            )
            for i, (bar, val) in enumerate(zip(bars, display_s)):
                symbol = "✓" if val == 1 else "✗"
                color_text = "#2E7D32" if val == 1 else "#C62828"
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
                res_win.destroy()
                glavnoe.destroy()
                nachalo.deiconify()

            ctk.CTkButton(
                res_win,
                text="Вернуться в меню",
                command=close_all,
                fg_color="#333",
                height=50,
                font=("Segoe UI", 14, "bold"),
                corner_radius=10,
            ).pack(pady=(0, 20), padx=40, fill="x")
            res_win.protocol("WM_DELETE_WINDOW", close_all)

        def exit_file():
            if messagebox.askyesno("Выход", "Завершить тестирование без сохранения?"):
                glavnoe.destroy()
                nachalo.deiconify()

        glavnoe.protocol("WM_DELETE_WINDOW", exit_file)
        if is_restoring:
            saved_ans = saved_data.get("answers", [])
            for i, ans in enumerate(saved_ans):
                if i < len(inputs):
                    inputs[i].insert(0, ans)

        glavnoe.after(100, lambda: (img(p[0], "1"), switch_task(0)))

    # Загружаем интерфейс асинхронно - окно появится мгновенно
    glavnoe.after(50, build_test_interface)


# ******************************************


def update_student_skills_after_test(
    student_key, task_results, filepath, theory_used_tasks=None
):
    """
    Обновление микронавыков ученика после сдачи теста.

    Аргументы:
    - student_key: строка вида "class_surname_name_patronymic"
    - task_results: список кортежей [(task_num, filename, is_solved), ...]
    - filepath: путь к папке с данными
    - theory_used_tasks: множество номеров заданий (1-10), где использовалась теория

    Логика:
    - Если задание решено: повысить все навыки на 0.2 (но не больше 1.0)
    - Если задание не решено: понизить все навыки на 0.2 (но не меньше 0.0)
    - Если задание решено С теорией: повысить на 0.15 (вместо 0.2)
    """
    global skills_updated_flag

    # Защита от повторного вызова
    if skills_updated_flag:
        print(f"⚠️ Пропуск обновления навыков (уже обновлены для этого теста)")
        return

    db_path = filepath + "/database.db"

    # Получаем ID ученика из student_key
    parts = student_key.split("_")
    if len(parts) < 4:
        return

    class_number = parts[0]
    surname = parts[1]
    name = parts[2]
    patronymic = parts[3] if len(parts) > 3 else ""

    # Находим ID ученика в ucheniki.txt
    student_id = None
    ucheniki_path = filepath + "/ucheniki.txt"
    if os.path.exists(ucheniki_path):
        with open(ucheniki_path, "r", encoding="cp1251") as f:
            for line in f:
                line_parts = line.strip().split("\t")
                if len(line_parts) >= 7:
                    if (
                        line_parts[0] == class_number
                        and line_parts[1] == surname
                        and line_parts[2] == name
                        and line_parts[3] == patronymic
                    ):
                        try:
                            student_id = int(line_parts[6])
                            break
                        except ValueError:
                            continue

    if student_id is None:
        print(f"Не удалось найти ID ученика {student_key}")
        return

    # Подключаемся к БД
    if not os.path.exists(db_path):
        return

    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()

        # Получаем текущие навыки ученика
        c.execute("SELECT skills FROM students WHERE id = ?", (student_id,))
        row = c.fetchone()

        if row and row[0]:
            try:
                student_skills = json.loads(row[0])
            except json.JSONDecodeError:
                student_skills = {}
        else:
            student_skills = {}

        # Обрабатываем каждое задание
        updated_skills_log = {}  # Для логирования: skill_id -> [(task_num, filename, delta), ...]

        for task_num, filename, is_solved in task_results:
            # Получаем навыки для этого файла задания
            task_id = f"{task_num}/{filename}"
            c.execute("SELECT skill_id FROM task_skills WHERE task_id = ?", (task_id,))
            skill_rows = c.fetchall()

            if not skill_rows:
                # У задания нет навыков в базе - пропускаем
                print(f"Задание {task_num}/{filename} не имеет навыков в базе")
                continue

            # Проверяем использовал ли ученик теорию для этого задания
            used_theory = theory_used_tasks and task_num in theory_used_tasks

            # Обновляем каждый навык (с защитой от дублирования в пределах одного задания)
            skills_in_this_task = (
                set()
            )  # Чтобы не обновлять один навык дважды в одном задании

            for (skill_id,) in skill_rows:
                skill_key = str(skill_id)

                # Пропускаем если этот навык уже обновляли в этом задании
                if skill_key in skills_in_this_task:
                    continue
                skills_in_this_task.add(skill_key)

                current_value = student_skills.get(
                    skill_key, 0.0
                )  # По умолчанию 0.0 если навык не найден
                old_value = current_value

                if is_solved:
                    if used_theory:
                        # Решил С теорией: повышаем на 0.15
                        new_value = min(1.0, current_value + 0.15)
                        delta = +0.15
                    else:
                        # Решил БЕЗ теории: повышаем на 0.2
                        new_value = min(1.0, current_value + 0.2)
                        delta = +0.2
                else:
                    # Не решил: не изменяем)
                    new_value = current_value
                    delta = 0.0

                student_skills[skill_key] = round(new_value, 2)

                # Логирование
                if skill_key not in updated_skills_log:
                    updated_skills_log[skill_key] = []
                updated_skills_log[skill_key].append(
                    (task_num, filename, delta, old_value, new_value)
                )

        # Сохраняем обновлённые навыки в БД
        skills_json = json.dumps(student_skills, ensure_ascii=False)
        c.execute(
            "UPDATE students SET skills = ? WHERE id = ?", (skills_json, student_id)
        )
        conn.commit()
        conn.close()

        # Устанавливаем флаг чтобы предотвратить повторное обновление
        skills_updated_flag = True

        # Подробный лог обновления
        print(f"\n=== Обновление навыков ученика {student_key} ===")
        print(f"Результаты заданий: {task_results}")
        print(f"Теория использована в заданиях: {theory_used_tasks}")
        for skill_id, updates in updated_skills_log.items():
            for task_num, filename, delta, old_val, new_val in updates:
                print(
                    f"  Навык {skill_id}: задание {task_num}/{filename} | {old_val:.2f} → {new_val:.2f} (Δ={delta:+.2f})"
                )
        print(f"Итоговые навыки: {student_skills}\n")

    except Exception as ex:
        print(f"Ошибка обновления навыков ученика: {ex}")


# ******************************************


def tren():
    def generate_variant_number():
        used_numbers = set()
        filename = filepath + "/variant/statistic.txt"

        if os.path.exists(filename):
            with open(filename, "r", encoding="cp1251") as file:
                for line in file:
                    parts = line.strip().split("|")
                    if len(parts) > 0:
                        try:
                            number = int(parts[0].strip())
                            used_numbers.add(number)
                        except ValueError:
                            pass

        while True:
            new_number = random.randint(1000000, 9999999)
            if new_number not in used_numbers:
                break
        return new_number

    def show_selected_info():
        selected_class = class_combobox.get()
        selected_surname = surname_combobox.get()
        selected_name = name_combobox.get()
        selected_patronymic = patronymic_combobox.get()
        selected_date = calendar.get_date()
        variant_number = generate_variant_number()

        ty(
            selected_class,
            selected_surname,
            selected_name,
            selected_patronymic,
            variant_number,
            selected_date,
        )

    def read_classes_from_file(file_path):
        classes = {}
        if os.path.exists(file_path):
            with open(file_path, "r", encoding="cp1251") as file:
                for line in file:
                    parts = line.strip().split("\t")
                    if len(parts) >= 6:
                        class_number, surname, name, patronymic = (
                            parts[0],
                            parts[1],
                            parts[2],
                            parts[3],
                        )
                        if class_number not in classes:
                            classes[class_number] = {}
                        if surname not in classes[class_number]:
                            classes[class_number][surname] = []
                        classes[class_number][surname].append((name, patronymic))
        return classes

    vibor = tk.Toplevel()
    vibor.title("Выбор класса, фамилии, имени и отчества")
    vibor.geometry("250x550")

    classes = read_classes_from_file(filepath + "/ucheniki.txt")

    def update_surname_list(event):
        selected_class = class_combobox.get()
        if selected_class in classes:
            surnames = sorted(set(classes[selected_class].keys()))
            surname_combobox["values"] = surnames
        else:
            surname_combobox["values"] = []
        surname_combobox.set("")
        name_combobox.set("")
        patronymic_combobox.set("")

        if len(surname_combobox["values"]) == 1:
            surname_combobox.set(surname_combobox["values"][0])
            update_student_info(surname_combobox["values"][0])

    def update_name_list(event):
        selected_class = class_combobox.get()
        selected_surname = surname_combobox.get()
        if selected_class in classes and selected_surname in classes[selected_class]:
            names = sorted(
                set(name for name, _ in classes[selected_class][selected_surname])
            )
            name_combobox["values"] = names
            name_combobox.set("")

            if len(names) == 1 and len(classes[selected_class][selected_surname]) == 1:
                update_student_info(selected_surname)
        else:
            name_combobox.set("")
            patronymic_combobox.set("")

    def update_patronymic_list(event):
        selected_class = class_combobox.get()
        selected_surname = surname_combobox.get()
        selected_name = name_combobox.get()
        if (
            selected_class in classes
            and selected_surname in classes[selected_class]
            and selected_name
        ):
            patronymics = sorted(
                patronymic
                for name, patronymic in classes[selected_class][selected_surname]
                if name == selected_name
            )
            patronymic_combobox["values"] = patronymics
            patronymic_combobox.set("")
        else:
            patronymic_combobox.set("")

    def update_student_info(surname):
        selected_class = class_combobox.get()
        if selected_class in classes and surname in classes[selected_class]:
            students = classes[selected_class][surname]
            if len(students) == 1:
                name, patronymic = students[0]
                name_combobox.set(name)
                patronymic_combobox.set(patronymic)
                name_combobox["values"] = [name]
                patronymic_combobox["values"] = [patronymic]

    def clos():
        # --- Блокируем кнопку, чтобы избежать двойного клика ---
        info_btn.config(state="disabled")
        # -----------------------------------------------------

        s_class = class_combobox.get()
        s_fam = surname_combobox.get()
        s_name = name_combobox.get()
        s_otch = patronymic_combobox.get()

        student_key = f"{s_class}_{s_fam}_{s_name}_{s_otch}"

        sessions = utils.load_sessions()

        if student_key in sessions:
            if messagebox.askyesno(
                "Найден черновик",
                f"У ученика {s_fam} есть незавершенный тест.\nПродолжить его выполнение?",
            ):
                saved = sessions[student_key]

                line1 = f"{s_class}, {s_fam}, {s_name}, {s_otch}, {saved['variant']}, {saved['date']}\n"
                line2 = ",".join(saved["images"]) + ","

                with open(
                    filepath + "/test_uchenik.txt", "w", encoding="cp1251"
                ) as file:
                    file.write(line1)
                    file.write(line2)

                utils.filelog(f"Возобновление теста для {student_key}")
                vibor.withdraw()
                start_oge()
                return
            else:
                delete_student_session(student_key)

        show_selected_info()
        vibor.withdraw()
        start_oge()

    def ty(a, b, c, d, e, f):
        def find_uch_level(uch_info, ucheniki_file_path):
            if os.path.exists(ucheniki_file_path):
                with open(ucheniki_file_path, "r", encoding="cp1251") as file:
                    for line in file:
                        parts = line.strip().split("\t")
                        if len(parts) == 7:
                            (
                                class_number,
                                last_name,
                                first_name,
                                middle_name,
                                avg_grade,
                                level,
                                _id,
                            ) = parts
                            curr_uch_info = (
                                class_number,
                                last_name,
                                first_name,
                                middle_name,
                            )
                            if uch_info == curr_uch_info:
                                return level
            return None

        def get_student_skills(student_id, db_path):
            """Получить навыки ученика из БД в формате {skill_id: value}"""
            if not os.path.exists(db_path):
                return {}
            try:
                conn = sqlite3.connect(db_path)
                c = conn.cursor()
                c.execute("SELECT skills FROM students WHERE id = ?", (student_id,))
                row = c.fetchone()
                conn.close()
                if row and row[0]:
                    return json.loads(row[0])
            except Exception as ex:
                print(f"Ошибка получения навыков ученика: {ex}")
            return {}

        def get_task_skills_for_file(filename, task_type, db_path):
            """Получить навыки для конкретного файла задания с приоритетами"""
            if not os.path.exists(db_path):
                return {}
            try:
                conn = sqlite3.connect(db_path)
                c = conn.cursor()
                task_id = f"{task_type}/{filename}"
                # Получаем skill_id, weight и priority из таблицы skills
                c.execute(
                    """
					SELECT ts.skill_id, ts.weight, s.priority
					FROM task_skills ts
					JOIN skills s ON ts.skill_id = s.skill_id
					WHERE ts.task_id = ?
				""",
                    (task_id,),
                )
                rows = c.fetchall()
                conn.close()
                # Возвращаем список кортежей: (skill_id, weight, priority)
                return rows
            except Exception as ex:
                print(f"Ошибка получения навыков задания: {ex}")
            return {}

        # Коэффициенты для приоритетов навыков
        PRIORITY_COEFFICIENTS = {
            "высокий": 1.5,  # Высокий приоритет - увеличиваем важность
            "средний": 1.0,  # Средний приоритет - базовое значение
            "низкий": 0.5,  # Низкий приоритет - уменьшаем важность
        }

        def weighted_choice_with_skills(
            files_with_weights, student_skills, db_path, task_type
        ):
            """
            Взвешенный выбор файла задания с учётом микронавыков ученика и приоритета.
            Чем меньше прокачан навык + выше приоритет → тем выше шанс попадания задания.
            """
            if not files_with_weights:
                return None

            # Если навыков нет или файл не найден - случайный выбор
            if not os.path.exists(db_path):
                return random.choice(files_with_weights)

            file_scores = []
            for filepath_item, filename in files_with_weights:
                # Получаем навыки для этого файла: [(skill_id, weight, priority), ...]
                task_skills = get_task_skills_for_file(filename, task_type, db_path)

                if not task_skills:
                    # Если у задания нет навыков - базовый вес 1.0
                    file_scores.append((filepath_item, 1.0))
                    continue

                # Рассчитываем приоритет задания на основе навыков ученика и приоритета
                total_priority = 0.0
                for skill_id, skill_weight, skill_priority in task_skills:
                    student_skill_value = student_skills.get(str(skill_id), 0.0)

                    # Получаем коэффициент приоритета (по умолчанию 1.0 если неизвестный приоритет)
                    priority_coeff = PRIORITY_COEFFICIENTS.get(skill_priority, 1.0)

                    # Приоритет = (1 - уровень_навыка) * вес_навыка * коэффициент_приоритета
                    # Если навык не прокачан (0) → приоритет 1.0 * weight * priority_coeff
                    # Если навык прокачан (1) → приоритет 0.0 * weight * priority_coeff = 0
                    priority = (
                        (1.0 - student_skill_value) * skill_weight * priority_coeff
                    )
                    total_priority += priority

                # Нормализуем приоритет: если все навыки прокачаны, будет 0 → ставим минимальный шанс
                final_weight = (
                    max(0.1, total_priority / len(task_skills)) if task_skills else 1.0
                )
                file_scores.append((filepath_item, final_weight))

            # Взвешенный случайный выбор
            total_weight = sum(w for _, w in file_scores)
            if total_weight == 0:
                return random.choice([f for f, _ in file_scores])

            r = random.uniform(0, total_weight)
            cumulative = 0
            for filepath_item, weight in file_scores:
                cumulative += weight
                if r <= cumulative:
                    return filepath_item

            return file_scores[-1][0]

        uch_info = (a, b, c, d)
        ucheniki_file_path = filepath + "/ucheniki.txt"
        otvety_file_path = filepath + "/otvety/Otvet.txt"
        db_path = filepath + "/database.db"

        uch_level = find_uch_level(uch_info, ucheniki_file_path)
        print(ucheniki_file_path, otvety_file_path, uch_level, sep="\n")

        # Получаем ID ученика для загрузки навыков
        student_id = None
        if os.path.exists(ucheniki_file_path):
            with open(ucheniki_file_path, "r", encoding="cp1251") as file:
                for line in file:
                    parts = line.strip().split("\t")
                    if len(parts) == 7:
                        (
                            class_number,
                            last_name,
                            first_name,
                            middle_name,
                            avg_grade,
                            level,
                            _id,
                        ) = parts
                        curr_uch_info = (
                            class_number,
                            last_name,
                            first_name,
                            middle_name,
                        )
                        if uch_info == curr_uch_info:
                            student_id = int(_id)
                            break

        # Загружаем навыки ученика
        student_skills = {}
        if student_id is not None:
            student_skills = get_student_skills(student_id, db_path)
            print(f"Навыки ученика {student_id}: {student_skills}")

        if uch_level is not None:
            utils.filelog("Читаем файл otvet.txt (в памяти) для формирования варианта")
            f_otv = utils.load_encrypted(otvety_file_path, key)

            level = uch_level
            f_zad = []
            p = []

            for i in f_otv:
                t = i.split()
                if len(t) >= 3 and t[2] == level:
                    f_zad.append(t[0])

            def list_files_in_directory(dir_path):
                if os.path.exists(dir_path):
                    return [
                        f
                        for f in os.listdir(dir_path)
                        if os.path.isfile(os.path.join(dir_path, f))
                    ]
                return []

            for i in range(1, 11):
                directory_path = os.path.join(filepath, str(i))
                files_list = list_files_in_directory(directory_path)
                z1 = list(set(f_zad) & set(files_list))

                if not z1:
                    if files_list:
                        # Случайный выбор если нет подходящих по уровню
                        p.append(
                            os.path.join(directory_path, random.choice(files_list))
                        )
                    continue

                # Подготовка файлов с весами для выбора с учётом навыков
                files_with_weights = []
                for filename in z1:
                    filepath_item = os.path.join(directory_path, filename)
                    files_with_weights.append((filepath_item, filename))

                # Взвешенный выбор с учётом микронавыков
                selected_file = weighted_choice_with_skills(
                    files_with_weights, student_skills, db_path, i
                )
                if selected_file:
                    p.append(selected_file)

            temp_filename_compat = filepath + "/test_uchenik.txt"

            with open(temp_filename_compat, "w", encoding="cp1251") as file:
                file.write(f"{a}, {b}, {c}, {d}, {e}, {f}\n")
                for item in p:
                    file.write(item + ",")
        else:
            print(f"Ученик {' '.join(uch_info[1:])} не найден.")

    class_label = tk.Label(vibor, text="Выберите класс:", font=("Arial", 10))
    class_label.pack(pady=5)

    class_combobox = ttk.Combobox(
        vibor, values=list(classes.keys()), state="readonly", font=("Arial", 10)
    )
    class_combobox.pack(pady=5)
    class_combobox.bind("<<ComboboxSelected>>", update_surname_list)

    surname_label = tk.Label(vibor, text="Фамилия:", font=("Arial", 10))
    surname_label.pack(pady=5)

    surname_combobox = ttk.Combobox(vibor, state="readonly", font=("Arial", 10))
    surname_combobox.pack(pady=5)
    surname_combobox.bind("<<ComboboxSelected>>", update_name_list)

    name_label = tk.Label(vibor, text="Имя:", font=("Arial", 10))
    name_label.pack(pady=5)

    name_combobox = ttk.Combobox(vibor, state="readonly", font=("Arial", 10))
    name_combobox.pack(pady=5)
    name_combobox.bind("<<ComboboxSelected>>", update_patronymic_list)

    patronymic_label = tk.Label(vibor, text="Отчество:", font=("Arial", 10))
    patronymic_label.pack(pady=5)

    patronymic_combobox = ttk.Combobox(vibor, state="readonly", font=("Arial", 10))
    patronymic_combobox.pack(pady=5)

    calendar_label = tk.Label(vibor, text="Дата теста:", font=("Arial", 10))
    calendar_label.pack(pady=5)

    calendar = DateEntry(
        vibor, width=12, background="darkblue", foreground="white", borderwidth=2
    )
    calendar.pack(pady=5)

    info_btn = ttk.Button(vibor, text="Приступить к тесту", command=clos)
    info_btn.pack(pady=10)
    # vibor.mainloop() # mainloop тут не нужен, так как это Toplevel


# ***********************************


def show_var():
    name = name_entry.get()
    surname = surname_entry.get()
    var_listbox.delete(0, tk.END)
    Found = False
    with open(filepath + "/variant/statistic.txt", "r", encoding="cp1251") as file:
        for line in file:
            data = line.split("|")
            if (
                len(data) >= 4
                and data[3].strip() == surname
                and data[4].strip() == name
            ):
                Found = True
                information = f" Номер варианта: {data[0]}, Дата выполнения работы: {data[2]}, Фамилия: {data[3]}, Имя: {data[4]}, Отчество: {data[5]}"
                var_listbox.insert(tk.END, information)
    if not Found:
        messagebox.showinfo("Информация", "Решенные варианты не найдены")


def prodolzhenie():
    global name_entry, surname_entry, var_listbox
    nachalo.withdraw()
    window = tk.Tk()
    window.geometry("900x800")
    window.title("Выбор варианта")

    frame = LabelFrame(window, width=230, height=300)
    frame.place(x=10, y=9)

    surname_label = tk.Label(window, text="Введите вашу фамилию:")
    surname_label.place(x=30, y=20)
    surname_entry = tk.Entry(window)
    surname_entry.place(x=30, y=60)
    fix_cyrillic_input(surname_entry)

    name_label = tk.Label(window, text="Введите ваше имя:")
    name_label.place(x=30, y=100)
    name_entry = tk.Entry(window)
    name_entry.place(x=30, y=140)
    fix_cyrillic_input(name_entry)

    show_button = tk.Button(window, text="Показать решенные варианты", command=show_var)
    show_button.place(x=30, y=180)

    var_listbox = tk.Listbox(window, height=47, width=106)
    var_listbox.place(x=250, y=10)

    Choose_button = tk.Button(window, text="Продолжить", command=start_oge)
    Choose_button.place(x=130, y=230)

    def exit_prodolzhenie():
        window.destroy()
        nachalo.deiconify()

    exit_button = tk.Button(window, text="Выход", command=exit_prodolzhenie)
    exit_button.place(x=30, y=230)


class SkillLabeler:
    """Редактор для маркировки навыков заданий с визуальной аналитикой."""

    COLORS = {
        "solved": "#10b981",
        "not_solved": "#ef4444",
        "partial": "#f59e0b",
        "primary": "#3b82f6",
        "secondary": "#8b5cf6",
        "accent": "#f59e0b",
        "success": "#10b981",
        "danger": "#ef4444",
        "warning": "#f59e0b",
        "info": "#3b82f6",
        "task_colors": [
            "#3b82f6",
            "#8b5cf6",
            "#ec4899",
            "#f59e0b",
            "#10b981",
            "#06b6d4",
            "#6366f1",
            "#f97316",
            "#84cc16",
            "#14b8a6",
        ],
        "success_gradient": ["#fef3c7", "#fde68a", "#fbbf24", "#f59e0b"],
        "fail_gradient": ["#fee2e2", "#fca5a5", "#f87171", "#ef4444"],
    }

    WEIGHT_MAP = {"низкий": 0.3, "средний": 0.6, "высокий": 0.9}

    def __init__(self, parent=None, base_path=None):
        """Инициализация редактора."""
        # Определение путей
        if getattr(sys, "frozen", False):
            base_dir = os.path.dirname(sys.executable)
        else:
            base_dir = os.path.dirname(__file__)

        if base_path:
            self.image_base = base_path.rstrip("/") + "/"
        else:
            try:
                self.image_base = (
                    open(os.path.join(base_dir, "set.txt")).read().strip() + "/"
                )
            except:
                self.image_base = ""

        self.statistic_file = os.path.join(self.image_base, "variant", "statistic.txt")
        self.db_file = os.path.join(self.image_base, "database.db")
        self.skill_stats_output = os.path.join(base_dir, "skill_stats.json")

        # Создание окна
        if parent is not None:
            self.root = tk.Toplevel(parent)
            self.is_standalone = False
        else:
            self.root = tk.Tk()
            self.is_standalone = True

        self.root.title("Редактор навыков заданий v.4.0")
        self.root.geometry("1200x850")
        self.root.configure(bg="#f8fafc")

        # Переменные состояния
        self.current_task_type = tk.StringVar()
        self.current_file = None
        self.task_files = []
        self.file_index = -1
        self.unsaved_changes = False
        self.auto_copy = tk.BooleanVar(value=False)

        self.init_db()
        self.create_widgets()

        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.root.bind("<Control-s>", lambda e: self.save_current())
        self.root.bind(
            "<Control-c>", lambda e: self.copy_skills_from_previous(quiet=True)
        )
        self.root.bind("<Control-v>", lambda e: self.copy_skills_from_any())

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

    def create_widgets(self):
        """Создание интерфейса приложения."""
        top_frame = tk.Frame(self.root, bg="#ffffff", relief=tk.FLAT, bd=0)
        top_frame.pack(fill="x", padx=15, pady=10)

        tk.Label(
            top_frame,
            text="№ задания:",
            bg="#ffffff",
            fg="#64748b",
            font=("Segoe UI", 9),
        ).pack(side="left", padx=5)

        self.type_combo = ttk.Combobox(
            top_frame,
            textvariable=self.current_task_type,
            values=list(range(1, 11)),
            width=5,
            state="readonly",
        )
        self.type_combo.pack(side="left", padx=5)
        self.type_combo.bind("<<ComboboxSelected>>", self.on_task_type_selected)

        tk.Label(
            top_frame, text="Файл:", bg="#ffffff", fg="#64748b", font=("Segoe UI", 9)
        ).pack(side="left", padx=(20, 5))

        self.file_combo = ttk.Combobox(top_frame, width=35, state="readonly")
        self.file_combo.pack(side="left", padx=5)
        self.file_combo.bind("<<ComboboxSelected>>", self.on_file_selected)

        ttk.Button(top_frame, text="◀", command=self.prev_file, width=3).pack(
            side="left", padx=5
        )
        ttk.Button(top_frame, text="▶", command=self.next_file, width=3).pack(
            side="left", padx=5
        )

        ttk.Button(top_frame, text="Сохранить", command=self.save_current).pack(
            side="left", padx=10
        )
        ttk.Button(
            top_frame,
            text="📋 Копировать",
            command=lambda: self.copy_skills_from_previous(quiet=True),
        ).pack(side="left", padx=5)
        ttk.Button(
            top_frame, text="📂 Из файла...", command=self.copy_skills_from_any
        ).pack(side="left", padx=5)

        ttk.Checkbutton(
            top_frame, text="Автокопирование", variable=self.auto_copy
        ).pack(side="left", padx=15)
        ttk.Button(top_frame, text="🚪 Выход", command=self.on_closing).pack(
            side="right", padx=5
        )

        # Основная область
        main_frame = tk.Frame(self.root, bg="#ffffff")
        main_frame.pack(fill="both", expand=True, padx=15, pady=10)

        # Картинка с тенью
        self.image_label = tk.Label(main_frame, bg="#ffffff", relief=tk.FLAT, bd=1)
        self.image_label.pack(expand=True, fill="both", pady=10)

        # Панель управления
        control_frame = tk.Frame(main_frame, bg="#ffffff")
        control_frame.pack(fill="x", pady=5)

        tk.Label(
            control_frame,
            text="📚 Навыки задания",
            bg="#ffffff",
            font=("Segoe UI", 11, "bold"),
            fg="#1e293b",
        ).pack(side="left")

        ttk.Button(
            control_frame, text="➕ Добавить", command=self.add_skill_dialog
        ).pack(side="left", padx=5)
        ttk.Button(
            control_frame, text="Удалить", command=self.delete_selected_skill
        ).pack(side="left", padx=5)

        # Таблица
        columns = ("skill_id", "skill_name", "weight")
        self.tree = ttk.Treeview(main_frame, columns=columns, show="headings", height=8)
        self.tree.heading("skill_id", text="ID")
        self.tree.heading("skill_name", text="Навык")
        self.tree.heading("weight", text="Приоритет")
        self.tree.column("skill_id", width=60, anchor=tk.CENTER)
        self.tree.column("skill_name", width=350)
        self.tree.column("weight", width=120, anchor=tk.CENTER)
        self.tree.pack(fill="both", expand=True)

        ttk.Button(
            main_frame, text="Сохранить изменения", command=self.save_current
        ).pack(pady=5)
        self.tree.bind("<Double-1>", self.edit_weight_dialog)

        self.type_combo.current(0)
        self.root.after(100, lambda: self.on_task_type_selected())

        # Статусная строка с кнопками
        status_frame = tk.Frame(self.root, bg="#1e293b", height=35)
        status_frame.pack(fill="x", side="bottom")

        self.status_label = tk.Label(
            status_frame,
            bg="#1e293b",
            fg="#ffffff",
            anchor="w",
            padx=15,
            font=("Segoe UI", 9),
        )
        self.status_label.pack(side="left", fill="x", expand=True)

        ttk.Button(
            status_frame,
            text="Расчёт статистики",
            command=self.show_calculation_dialog,
            style="Accent.TButton",
        ).pack(side="right", padx=5)
        ttk.Button(
            status_frame,
            text="🎨 ВИЗУАЛИЗАЦИЯ",
            command=self.show_visualization_dialog,
            style="Accent.TButton",
        ).pack(side="right", padx=5)

    def show_calculation_dialog(self):
        """Диалог настройки расчёта статистики."""
        dlg = tk.Toplevel(self.root)
        dlg.title("Параметры расчёта")
        dlg.geometry("550x450")
        dlg.transient(self.root)
        _safe_grab_set(dlg)

        print(self.statistic_file)
        classes = ["Все классы"]
        if os.path.exists(self.statistic_file):
            try:
                with open(self.statistic_file, "r", encoding="cp1251") as f:
                    for line in f:
                        parts = line.strip().split("|")
                        if len(parts) >= 4:
                            cls = parts[3].strip()
                            if cls and cls not in classes:
                                classes.append(cls)
            except:
                pass

        main_frame = ttk.Frame(dlg, padding="25")
        main_frame.pack(fill="both", expand=True)

        ttk.Label(
            main_frame, text="📅 Период анализа", font=("Segoe UI", 11, "bold")
        ).pack(anchor="w", pady=(0, 10))

        ttk.Label(main_frame, text="Дата начала (ГГГГ-ММ-ДД):").pack(anchor="w", pady=5)
        start_date_var = tk.StringVar()
        ttk.Entry(main_frame, textvariable=start_date_var, width=35).pack(
            anchor="w", pady=2
        )
        ttk.Label(
            main_frame,
            text="(пусто = начало периода)",
            font=("Segoe UI", 8),
            foreground="#64748b",
        ).pack(anchor="w")

        ttk.Label(main_frame, text="Дата конца (ГГГГ-ММ-ДД):").pack(
            anchor="w", pady=(15, 5)
        )
        end_date_var = tk.StringVar()
        ttk.Entry(main_frame, textvariable=end_date_var, width=35).pack(
            anchor="w", pady=2
        )
        ttk.Label(
            main_frame,
            text="(пусто = конец периода)",
            font=("Segoe UI", 8),
            foreground="#64748b",
        ).pack(anchor="w")

        ttk.Label(main_frame, text="🎓 Класс:", font=("Segoe UI", 10, "bold")).pack(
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

        ttk.Label(main_frame, text="📁 Имя файла:", font=("Segoe UI", 10, "bold")).pack(
            anchor="w", pady=(15, 5)
        )
        filename_var = tk.StringVar(value=self.skill_stats_output)
        ttk.Entry(main_frame, textvariable=filename_var, width=45).pack(
            anchor="w", pady=2
        )

        def start_calculation():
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

        if not os.path.exists(self.statistic_file):
            messagebox.showerror("Ошибка", f"Файл {self.statistic_file} не найден")
            return

        stats = {i: {} for i in range(1, 11)}
        processed_lines = 0
        skipped_files = 0
        filtered_count = 0

        try:
            encodings = ["cp1251", "utf-8", "latin-1"]
            lines = None
            for encoding in encodings:
                try:
                    with open(self.statistic_file, "r", encoding=encoding) as f:
                        lines = f.readlines()
                    break
                except UnicodeDecodeError:
                    continue

            if lines is None:
                raise Exception("Не удалось определить кодировку файла")

            for line in lines:
                line = line.strip()
                if not line:
                    continue

                parts = line.split("|")
                if len(parts) < 37:
                    continue

                record_date = parts[2].strip() if len(parts) > 2 else ""
                record_class = parts[3].strip() if len(parts) > 3 else ""

                # Фильтрация по дате и классу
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

                for task_num in range(1, 11):
                    file_col_idx = 7 + (task_num - 1)
                    status_col_idx = 27 + (task_num - 1)

                    filename = (
                        parts[file_col_idx].strip() if file_col_idx < len(parts) else ""
                    )
                    solved_status = (
                        parts[status_col_idx].strip()
                        if status_col_idx < len(parts)
                        else "0"
                    )

                    if not filename:
                        continue

                    try:
                        task_type = int(filename.split("_")[0])
                        if task_type < 1 or task_type > 10:
                            continue
                    except (ValueError, IndexError):
                        continue

                    task_id = f"{task_type}/{filename}"

                    # Получаем навыки для этого задания
                    self.c.execute(
                        "SELECT skill_id FROM task_skills WHERE task_id = ?", (task_id,)
                    )
                    skill_rows = self.c.fetchall()

                    if not skill_rows:
                        skipped_files += 1
                        continue

                    is_solved = solved_status == "1"

                    for (skill_id,) in skill_rows:
                        if skill_id not in stats[task_type]:
                            stats[task_type][skill_id] = [0, 0]

                        if is_solved:
                            stats[task_type][skill_id][0] += 1
                        else:
                            stats[task_type][skill_id][1] += 1

            # Сохраняем статистику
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
        dlg.transient(self.root)
        _safe_grab_set(dlg)

        main_frame = ttk.Frame(dlg, padding="25")
        main_frame.pack(fill="both", expand=True)

        ttk.Label(
            main_frame, text="Параметры визуализации", font=("Segoe UI", 12, "bold")
        ).pack(anchor="w", pady=(0, 15))

        # Выбор заданий
        ttk.Label(main_frame, text="Типы заданий:", font=("Segoe UI", 10, "bold")).pack(
            anchor="w", pady=5
        )
        task_frame = ttk.Frame(main_frame)
        task_frame.pack(anchor="w", pady=5)

        task_vars = {}
        for i in range(1, 11):
            var = tk.BooleanVar(value=True)
            task_vars[i] = var
            ttk.Checkbutton(task_frame, text=f"{i}", variable=var, width=3).pack(
                side="left", padx=3
            )

        # Тип графика - ОБНОВЛЁННЫЙ СПИСОК
        ttk.Label(
            main_frame, text="🎨 Тип визуализации:", font=("Segoe UI", 10, "bold")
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

        # Опции
        ttk.Label(
            main_frame, text="⚙️ Дополнительно:", font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(15, 5))

        show_percent_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            main_frame, text="Показывать проценты", variable=show_percent_var
        ).pack(anchor="w")

        def create_viz():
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
            messagebox.showerror("Ошибка", f"Не удалось загрузить статистику: {e}")
            return

        # Получаем все навыки для выбранных заданий
        all_skills = set()
        for task_type in task_types:
            if str(task_type) in data:
                all_skills.update(data[str(task_type)].keys())

        # Фильтруем навыки: оставляем только те, что привязаны к картинкам (task_type != 0)
        filtered_skills = set()
        for skill in all_skills:
            if self.has_image_association(skill):
                filtered_skills.add(skill)

        all_skills = sorted(filtered_skills)

        # Получаем названия навыков
        skill_names = {}
        for skill in all_skills:
            name = self.get_skill_name_by_id(skill)
            skill_names[skill] = name if name else f"Навык {skill}"

        # Вызываем соответствующую функцию визуализации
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

            # Второй уровень: навыки для этого задания
            for skill_id in sorted(data[str(task_type)].keys()):
                skill_data = data[str(task_type)][skill_id]
                skill_total = skill_data[0] + skill_data[1]
                if skill_total == 0:
                    continue

                skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")
                labels.append(f"{skill_name}")
                parents.append(f"Задание {task_type}")
                values.append(skill_total)

                # Цвет зависит от успешности
                success_rate = skill_data[0] / skill_total if skill_total > 0 else 0
                if success_rate >= 0.75:
                    colors.append("#10b981")  # зелёный - отлично
                elif success_rate >= 0.5:
                    colors.append("#f59e0b")  # оранжевый - нормально
                else:
                    colors.append("#ef4444")  # красный - плохо

        values.insert(0, total_all)
        colors.insert(0, "#3b82f6")  # синий для корня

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
                font=dict(size=18, family="Segoe UI"),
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

            # Уровень: Задание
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

            # Уровень: Решено / Не решено
            if task_solved > 0:
                labels.append(f"Решено")
                parents.append(f"Задание {task_type}")
                values.append(task_solved)
                colors.append("#10b981")

                # Навыки в решенных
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
                colors.append("#ef4444")

                # Навыки в нерешенных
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
                font=dict(size=18, family="Segoe UI"),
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

                # Цвет по успешности
                if success_rate >= 0.75:
                    colors_list.append("#10b981")
                elif success_rate >= 0.5:
                    colors_list.append("#f59e0b")
                else:
                    colors_list.append("#ef4444")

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
            colors = ["#3b82f6"]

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

                # Разделяем на решено/не решено
                if skill_data[0] > 0:
                    labels.append(f"Решено - {skill_name}")
                    parents.append(f"{skill_name}")
                    values.append(skill_data[0])
                    colors.append("#10b981")

                if skill_data[1] > 0:
                    labels.append(f"Не решено - {skill_name}")
                    parents.append(f"{skill_name}")
                    values.append(skill_data[1])
                    colors.append("#ef4444")

                # Удаляем родительский навык из colors (заменяем на прозрачный)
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

        messagebox.showinfo("Готово", f"Создано sunburst графиков: {len(task_types)}")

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
                    colors_list.append("#10b981")
                elif success_rate >= 50:
                    colors_list.append("#f59e0b")
                else:
                    colors_list.append("#ef4444")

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

        # Обновляем все x axis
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

            # Замыкаем круг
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

        # Корень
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

            # Задание
            labels.append(f"Задание {task_type}")
            parents.append("Все задания")
            values.append(task_total)
            colors.append(
                self.COLORS["task_colors"][
                    (task_type - 1) % len(self.COLORS["task_colors"])
                ]
            )

            # Навыки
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

                # Цвет по успешности
                if success_rate >= 0.75:
                    colors.append("#10b981")
                elif success_rate >= 0.5:
                    colors.append("#f59e0b")
                else:
                    colors.append("#ef4444")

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

        # 1. Sunburst (упрощённый)
        sb_labels = ["Все"]
        sb_parents = [""]
        sb_values = []
        sb_colors = ["#3b82f6"]
        total_all = 0

        for task_type in task_types[:3]:  # Только первые 3 задания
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

        # 2. Топ навыков по успешности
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
            "#10b981" if v >= 75 else "#f59e0b" if v >= 50 else "#ef4444"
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

        # 3. Тепловая карта (упрощённая)
        if skills and task_types:
            heatmap_data = []
            y_labels = []
            for skill in skills[:5]:  # Только первые 5 навыков
                row = []
                for task_type in task_types[:4]:  # Только первые 4 задания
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

        # 4. Индикатор общей успешности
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
                        "color": "#10b981"
                        if overall_percent >= 75
                        else "#f59e0b"
                        if overall_percent >= 50
                        else "#ef4444"
                    },
                    "steps": [
                        {"range": [0, 50], "color": "#fee2e2"},
                        {"range": [50, 75], "color": "#fef3c7"},
                        {"range": [75, 100], "color": "#d1fae5"},
                    ],
                    "threshold": {
                        "line": {"color": "#ef4444", "width": 4},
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
                font=dict(size=20, family="Segoe UI"),
            ),
            height=800,
            showlegend=False,
            template="plotly_white",
            paper_bgcolor="white",
            plot_bgcolor="white",
            margin=dict(t=100, l=40, r=40, b=40),
        )

        # Обновляем оси
        fig.update_xaxes(title_text="Навыки", row=1, col=2)
        fig.update_yaxes(title_text="Успешность, %", row=1, col=2, range=[0, 100])

        self._save_and_show_html(fig, "summary_dashboard_new.html")

    def _save_and_show_html(self, fig, filename):
        """Сохранение графика в HTML и открытие в браузере."""
        try:
            plot(fig, filename=filename, auto_open=False, include_plotlyjs="cdn")

            result = messagebox.askyesno(
                "Готово", f"График сохранён: {filename}\n\nОткрыть в браузере?"
            )
            if result:
                webbrowser.open(filename)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось создать график: {e}")

    def update_status(self):
        """Обновление статусной строки."""
        if self.current_file and self.task_files:
            text = f"📁 {self.current_file} | Файл {self.file_index + 1}/{len(self.task_files)} | Навыков: {len(self.tree.get_children())}"
        else:
            text = "Нет файлов"
        self.status_label.config(text=text)

    def on_task_type_selected(self, event=None):
        """Обработка выбора типа задания."""
        task_type = self.current_task_type.get()
        if not task_type:
            return

        path = os.path.join(self.image_base, task_type)

        if not os.path.exists(path):
            messagebox.showerror("Ошибка", f"Папка {path} не найдена")
            return

        files = [
            f
            for f in os.listdir(path)
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".bmp"))
        ]
        self.task_files = sorted(files)
        self.file_combo["values"] = self.task_files

        if self.task_files:
            self.file_combo.current(0)
            self.on_file_selected()
        else:
            self.file_combo.set("")
            self.clear_image()

        self.update_status()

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

    def display_image(self):
        """Отображение изображения задания."""
        if not self.current_file:
            return

        task_type = self.current_task_type.get()
        path = os.path.join(self.image_base, task_type, self.current_file)

        try:
            img = Image.open(path)
            img.thumbnail((900, 450), Image.Resampling.LANCZOS)
            self.photo = ImageTk.PhotoImage(img)
            self.image_label.config(image=self.photo, text="")
            self.image_label.image = self.photo
        except Exception as e:
            self.image_label.config(image="", text=f"Ошибка: {e}")

    def clear_image(self):
        """Очистка изображения."""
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
            self.tree.insert("", "end", values=(skill_id, skill_name, cat))

        self.unsaved_changes = False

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
        self.unsaved_changes = False

        if not quiet:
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
        dlg.transient(self.root)
        _safe_grab_set(dlg)

        header_frame = ttk.Frame(dlg)
        header_frame.pack(fill="x", padx=15, pady=10)
        ttk.Label(
            header_frame, text="Выберите навыки:", font=("Segoe UI", 11, "bold")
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
                value=default_priority if default_priority else "средний"
            )
            ttk.Combobox(
                frame,
                textvariable=priority_var,
                values=["низкий", "средний", "высокий"],
                width=12,
                state="readonly",
            ).pack(side="right", padx=5)

            self.skill_vars[skill_id] = (var_selected, priority_var)

        if not all_skills:
            ttk.Label(scrollable_frame, text="Нет навыков. Создайте новый.").pack(
                pady=20
            )

        bottom_frame = ttk.Frame(dlg)
        bottom_frame.pack(fill="x", padx=15, pady=10)

        def select_all():
            for var, _ in self.skill_vars.values():
                var.set(True)

        def deselect_all():
            for var, _ in self.skill_vars.values():
                var.set(False)

        ttk.Button(bottom_frame, text="Все", command=select_all).pack(
            side="left", padx=5
        )
        ttk.Button(bottom_frame, text="Снять все", command=deselect_all).pack(
            side="left", padx=5
        )
        ttk.Button(
            bottom_frame,
            text="➕ Новый",
            command=lambda: self.new_skill_dialog(dlg, current_type),
        ).pack(side="left", padx=20)

        def add_selected():
            added = 0
            existing = {
                int(self.tree.item(c)["values"][0]) for c in self.tree.get_children()
            }

            for skill_id, (var_sel, prio_var) in self.skill_vars.items():
                if var_sel.get() and skill_id not in existing:
                    name = self.get_skill_name_by_id(skill_id)
                    self.tree.insert("", "end", values=(skill_id, name, prio_var.get()))
                    existing.add(skill_id)
                    added += 1

            if added > 0:
                self.unsaved_changes = True
                messagebox.showinfo("Готово", f"Добавлено: {added}")
                dlg.destroy()

        ttk.Button(bottom_frame, text="Добавить", command=add_selected).pack(
            side="right", padx=5
        )
        ttk.Button(bottom_frame, text="Отмена", command=dlg.destroy).pack(
            side="right", padx=5
        )

    def new_skill_dialog(self, parent, task_type):
        """Диалог создания нового навыка."""
        ndlg = tk.Toplevel(parent)
        ndlg.title("Новый навык")
        ndlg.geometry("450x220")
        ndlg.transient(parent)
        _safe_grab_set(ndlg)

        ttk.Label(ndlg, text="Название:").pack(pady=10)
        name_entry = ttk.Entry(ndlg, width=50)
        name_entry.pack(pady=5)

        ttk.Label(ndlg, text="Приоритет:").pack(pady=10)
        priority_var = tk.StringVar(value="средний")
        ttk.Combobox(
            ndlg,
            textvariable=priority_var,
            values=["низкий", "средний", "высокий"],
            width=20,
            state="readonly",
        ).pack(pady=5)

        def do_create():
            name = name_entry.get().strip()
            if not name:
                messagebox.showwarning("Внимание", "Введите название")
                return

            self.c.execute(
                "SELECT skill_id FROM skills WHERE task_type = ? AND skill_name = ?",
                (task_type, name),
            )
            if self.c.fetchone():
                messagebox.showerror("Ошибка", "Уже существует")
                return

            self.c.execute(
                "INSERT INTO skills (task_type, skill_name, priority) VALUES (?, ?, ?)",
                (task_type, name, priority_var.get()),
            )
            self.conn.commit()

            messagebox.showinfo("Готово", "Создан! Откройте диалог снова.")
            ndlg.destroy()
            parent.destroy()
            self.add_skill_dialog()

        ttk.Button(ndlg, text="Создать", command=do_create).pack(pady=15)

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
        dlg.transient(self.root)
        _safe_grab_set(dlg)

        ttk.Label(dlg, text=f"Навык: {skill_name}", font=("Segoe UI", 10)).pack(pady=10)

        weight_var = tk.StringVar(value=current_cat)
        for cat in ["низкий", "средний", "высокий"]:
            ttk.Radiobutton(
                dlg, text=cat.capitalize(), variable=weight_var, value=cat
            ).pack(anchor="w", padx=40, pady=3)

        def save():
            self.tree.item(item, values=(skill_id, skill_name, weight_var.get()))
            self.unsaved_changes = True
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
            self.tree.insert("", "end", values=(skill_id, skill_name, cat))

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

        path = os.path.join(self.image_base, current_type)
        all_files = [
            f
            for f in os.listdir(path)
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".bmp"))
        ]
        all_files.sort(
            key=lambda f: os.path.getmtime(os.path.join(path, f)), reverse=True
        )

        dlg = tk.Toplevel(self.root)
        dlg.title("Выберите файл")
        dlg.geometry("1000x650")
        dlg.transient(self.root)
        _safe_grab_set(dlg)

        main_frame = ttk.Frame(dlg)
        main_frame.pack(fill="both", expand=True, padx=15, pady=15)

        left_frame = ttk.Frame(main_frame)
        left_frame.pack(side="left", fill="y", padx=(0, 15))

        ttk.Label(
            left_frame, text="Файлы (новые сверху):", font=("Segoe UI", 10, "bold")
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

        preview_label = tk.Label(right_frame, bg="#f8fafc", relief=tk.FLAT, bd=1)
        preview_label.pack(fill="both", expand=True)

        def on_select(event):
            sel = listbox.curselection()
            if not sel:
                return

            fname = (
                listbox.get(sel[0]).split(". ", 1)[1]
                if ". " in listbox.get(sel[0])
                else listbox.get(sel[0])
            )
            path_file = os.path.join(self.image_base, current_type, fname)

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
                self.tree.insert("", "end", values=(skill_id, skill_name, cat))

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
            if messagebox.askyesno("Несохранённые изменения", "Сохранить?"):
                self.save_current()

        self.conn.close()
        self.root.destroy()

    def run(self):
        """Запуск главного цикла приложения."""
        if self.is_standalone:
            self.root.mainloop()


def uroven_uchenik():
    pass


_drag_state = {"x": 0, "y": 0}


def start_move(event):
    _drag_state["x"] = event.x
    _drag_state["y"] = event.y


def on_move(event):
    deltax = event.x - _drag_state["x"]
    deltay = event.y - _drag_state["y"]
    x = nachalo.winfo_x() + deltax
    y = nachalo.winfo_y() + deltay
    nachalo.geometry(f"+{x}+{y}")


def on_button_click(number):
    if number == 1:
        print("Выбрали 1 пункт")
    else:
        print(f"Button {number} Clicked")


# Соберём данные для диаграмм. Здесь получаем список из фамилий и список из средних баллов.
def get_top_students(filename):
    with open(filename, "r", encoding="cp1251") as file:
        student_data = file.readlines()

    # Создаем список для хранения данных о студентах
    students = []

    # Разбираем каждую строку и извлекаем фамилии и средние баллы
    for line in student_data:
        parts = line.strip().split(
            "\t"
        )  # предполагаем, что данные разделены табуляцией

        if len(parts) >= 5:  # проверяем есть ли достаточно элементов в строке
            surname, name, patronymic, klass, avg_score = parts[:5]
            try:
                avg_score = float(
                    avg_score.replace(",", ".")
                )  # учитываем, что в русской локали дробные числа могут разделяться запятой
                students.append((name + " " + patronymic, avg_score))
            except ValueError:  # на случай, если в данных ошибка и средний балл не преобразуется в число
                print(
                    f"Ошибка в данных: {line.strip()} - средний балл не является числом."
                )

    # Сортируем список студентов по среднему баллу в убывающем порядке
    students.sort(key=lambda x: x[1], reverse=True)

    # Получаем пять фамилий студентов и пять наивысших средних баллов
    top_students = students[:5]
    top_surnames = [student[0] for student in top_students]
    top_scores = [student[1] for student in top_students]

    return top_surnames, top_scores


# Соберём данные по классам и среднему баллу по классу.
def collect_class_averages(filename):
    with open(filename, "r", encoding="cp1251") as file:
        lines = file.readlines()

    class_scores = {}
    for line in lines:
        parts = line.strip().split("\t")

        if len(parts) >= 5:
            class_name = parts[0].strip()
            try:
                score = float(parts[4].replace(",", "."))
                if class_name in class_scores:
                    class_scores[class_name].append(score)
                else:
                    class_scores[class_name] = [score]
            except ValueError:
                print(
                    f"Ошибка в данных: строка '{line.strip()}' содержит неверный средний балл."
                )

    # Вычисление среднего балла для каждого класса
    average_scores = {
        class_name: round(sum(scores) / len(scores), 2)
        for class_name, scores in class_scores.items()
    }

    # Создание двух списков для названий классов и их средних баллов
    class_names = list(average_scores.keys())
    class_averages = list(average_scores.values())

    # Возвращение списков названий и средних баллов
    return class_names, class_averages


def collect_class_test_counts(stat_filepath, db_path, date_from=None, date_to=None):
    """Собирает количество пройденных тестов по классам с учётом фильтрации по датам и только для учеников из БД."""
    class_counts = {}

    # Получаем список ID учеников из базы данных
    valid_student_ids = set()
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM students")
        valid_student_ids = {row[0] for row in cursor.fetchall()}
        conn.close()
    except Exception as e:
        print(f"Ошибка при чтении базы данных: {e}")
        return class_counts

    if not valid_student_ids:
        return class_counts

    # Загружаем соответствие ФИО -> student_id из ucheniki.txt
    student_id_map = {}
    ucheniki_path = os.path.join(os.path.dirname(stat_filepath), "..", "ucheniki.txt")
    try:
        with open(ucheniki_path, "r", encoding="cp1251") as f:
            for line in f:
                parts = line.strip().split("\t")
                if len(parts) >= 7:
                    try:
                        class_name = parts[0].strip()
                        lname = parts[1].strip()
                        fname = parts[2].strip()
                        och = parts[3].strip()
                        student_id = int(parts[6].strip())
                        key = f"{class_name}|{lname}|{fname}|{och}"
                        student_id_map[key] = student_id
                    except (ValueError, IndexError):
                        continue
    except Exception as e:
        print(f"Ошибка при чтении ucheniki.txt: {e}")
        return class_counts

    if os.path.exists(stat_filepath):
        try:
            with open(stat_filepath, "r", encoding="cp1251", errors="ignore") as file:
                for line in file:
                    parts = line.strip().split("|")
                    if len(parts) > 6:
                        if parts[0].startswith("#"):
                            continue

                        # Фильтрация по датам
                        if date_from or date_to:
                            try:
                                record_date = datetime.strptime(
                                    parts[2].strip(), "%Y-%m-%d"
                                ).date()
                                if date_from and record_date < date_from:
                                    continue
                                if date_to and record_date > date_to:
                                    continue
                            except:
                                continue

                        class_name = parts[3].strip()
                        lname = parts[4].strip()
                        fname = parts[5].strip()
                        och = parts[6].strip()

                        # Проверяем, есть ли этот ученик в базе данных
                        key = f"{class_name}|{lname}|{fname}|{och}"
                        student_id = student_id_map.get(key)

                        if student_id and student_id in valid_student_ids:
                            if class_name:
                                class_counts[class_name] = class_counts.get(class_name, 0) + 1
        except Exception as e:
            print(f"Ошибка при чтении statistic.txt: {e}")

    return class_counts


# ============================================
# НАСТРОЙКИ ВРЕМЕННОГО ПЕРИОДА ДЛЯ ГРАФИКОВ
# ============================================
# Добавьте эти строки в начало файла (после импортов)


# ============================================
# МОДИФИЦИРОВАННАЯ ФУНКЦИЯ show_graph()
# ============================================


def show_graph():
    # --- НАСТРОЙКИ ЦВЕТА ---
    bg_color = "white"
    banner_color = "#E6F2FF"

    # Определяем правый фрейм (с явными целочисленными размерами для Windows)
    right_frame = ctk.CTkFrame(
        master=nachalo,
        fg_color=bg_color,
        border_width=0,
        width=int(800),
        height=int(600),
    )
    right_frame.grid(row=0, column=1, sticky="nsew")

    # Очистка перед обновлением
    for widget in right_frame.winfo_children():
        widget.destroy()

    # Заголовок-отступ
    text_label = ctk.CTkLabel(master=right_frame, text="", fg_color=bg_color, height=5)
    text_label.pack(side="top", fill="x")

    # Создание фигуры для графиков
    fig, ((ax1, ax2, ax3), (ax4, ax5, ax6)) = plt.subplots(2, 3, figsize=(15, 10))
    fig.patch.set_facecolor(bg_color)
    # Добавляем отступы между графиками
    fig.subplots_adjust(left=0.06, right=0.97, top=0.95, bottom=0.06, hspace=0.35, wspace=0.3)

    # ==========================================
    # ПАРСИНГ ДАТ ДЛЯ ФИЛЬТРАЦИИ
    # ==========================================
    filter_start = None
    filter_end = None

    if GRAPH_START_DATE:
        try:
            filter_start = datetime.strptime(GRAPH_START_DATE, "%Y-%m-%d").date()
        except:
            pass

    if GRAPH_END_DATE:
        try:
            filter_end = datetime.strptime(GRAPH_END_DATE, "%Y-%m-%d").date()
        except:
            pass

    # ==========================================
    # ГРАФИК 1: Решаемость (С ФИЛЬТРАЦИЕЙ)
    # ==========================================
    def gather_solutions_statistics(filepath, date_from=None, date_to=None):
        solved_count = [0] * 10
        if os.path.exists(filepath):
            try:
                with open(filepath, "r", encoding="cp1251", errors="ignore") as file:
                    for line in file:
                        parts = line.strip().split("|")
                        if len(parts) > 37:
                            if parts[0].startswith("#"):
                                continue
                            # Фильтрация по датам
                            if date_from or date_to:
                                try:
                                    record_date = datetime.strptime(
                                        parts[2].strip(), "%Y-%m-%d"
                                    ).date()
                                    if date_from and record_date < date_from:
                                        continue
                                    if date_to and record_date > date_to:
                                        continue
                                except:
                                    continue

                            answers = parts[27:37]
                            for i, answer in enumerate(answers):
                                if answer == "1":
                                    solved_count[i] += 1
            except Exception:
                pass
        return list(range(1, 11)), solved_count

    task_numbers, solved_count = gather_solutions_statistics(
        filepath + "/variant/statistic.txt", filter_start, filter_end
    )

    gradient_fill = lambda p: [
        (v / max(p) if max(p) > 0 else 0, 0, 1 - (v / max(p) if max(p) > 0 else 0), 0.8)
        for v in p
    ]
    ax1.bar(task_numbers, solved_count, color=gradient_fill(solved_count))
    ax1.set_xlabel("Номер задания", fontsize=scale_font_size(10))
    ax1.set_ylabel("Количество задач", fontsize=scale_font_size(10))
    ax1.set_title("Решаемость заданий", fontsize=scale_font_size(12))
    ax1.set_xticks(task_numbers)
    ax1.tick_params(axis='both', labelsize=scale_font_size(9))
    ax1.set_facecolor(bg_color)

    # ==========================================
    # ГРАФИК 2: Лидеры (С ФИЛЬТРАЦИЕЙ)
    # ==========================================
    test_counts = Counter()
    try:
        if os.path.exists(filepath + "/variant/statistic.txt"):
            with open(
                filepath + "/variant/statistic.txt",
                "r",
                encoding="cp1251",
                errors="ignore",
            ) as f:
                for line in f:
                    parts = line.strip().split("|")
                    if len(parts) > 6:
                        if parts[0].startswith("#"):
                            continue
                        # Фильтрация по датам
                        if filter_start or filter_end:
                            try:
                                record_date = datetime.strptime(
                                    parts[2].strip(), "%Y-%m-%d"
                                ).date()
                                if filter_start and record_date < filter_start:
                                    continue
                                if filter_end and record_date > filter_end:
                                    continue
                            except:
                                continue

                        full_name_key = (
                            f"{parts[4].strip()} {parts[5].strip()} {parts[6].strip()}"
                        )
                        test_counts[full_name_key] += 1
    except Exception:
        pass

    students = []
    try:
        if os.path.exists(filepath + "/ucheniki.txt"):
            with open(filepath + "/ucheniki.txt", "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 5:
                        full_name_key = (
                            f"{parts[1].strip()} {parts[2].strip()} {parts[3].strip()}"
                        )
                        short_name = f"{parts[1]} {parts[2]}"
                        class_name = parts[0].strip()
                        try:
                            avg_score = float(parts[4].replace(",", "."))
                        except ValueError:
                            avg_score = 0.0
                        try:
                            level = int(parts[5])
                        except (ValueError, IndexError):
                            level = 0
                        cnt = test_counts.get(full_name_key, 0)
                        students.append(
                            {"name": short_name, "class": class_name, "avg": avg_score, "count": cnt, "level": level}
                        )
    except Exception:
        pass

    # Новая формула: уровень 50% + количество тестов 25% + средний балл 25%
    # Нормализуем значения для корректного расчёта
    max_level = max((s.get("level", 0) for s in students), default=2)
    max_count = max((s["count"] for s in students), default=1)
    max_avg = max((s["avg"] for s in students), default=5.0)

    for s in students:
        level_norm = s.get("level", 0) / max_level if max_level > 0 else 0
        count_norm = s["count"] / max_count if max_count > 0 else 0
        avg_norm = s["avg"] / max_avg if max_avg > 0 else 0
        s["score"] = level_norm * 0.5 + count_norm * 0.25 + avg_norm * 0.25

    students.sort(key=lambda x: x["score"], reverse=True)
    top_students = students[:5]

    uch_labels = [f"{i + 1} место" for i in range(len(top_students))]
    scores = [s["score"] for s in top_students]
    names = [s["name"] for s in top_students]
    classes = [s.get("class", "") for s in top_students]
    counts = [s["count"] for s in top_students]
    levels = [s.get("level", 0) for s in top_students]

    bar_colors_2 = ["#ADD8E6", "#90EE90", "#FFB6C1", "#9370DB", "#FFDAB9"]
    bars2 = ax2.bar(uch_labels, scores, color=bar_colors_2[: len(scores)])

    for bar, score, name, class_name, count, level in zip(bars2, scores, names, classes, counts, levels):
        # Фамилия и имя крупно с классом в скобках
        display_text = f"{name} ({class_name})"
        ax2.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() / 2,
            display_text,
            ha="center",
            va="center",
            rotation="vertical",
            color="black",
            fontsize=scale_font_size(12),
        )
        # Уровень и количество тестов сверху
        ax2.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.01,
            f"Ур.{level}\n({count} шт.)",
            ha="center",
            va="bottom",
            color="black",
            fontsize=scale_font_size(8),
        )

    ax2.set_xlabel("Лидеры обучения", fontsize=scale_font_size(10))
    ax2.set_ylabel("Комплексный рейтинг", fontsize=scale_font_size(10))
    ax2.set_title("Топ учеников", fontsize=scale_font_size(12))
    ax2.set_ylim(0, 1.1)
    ax2.tick_params(axis='both', labelsize=scale_font_size(9))
    ax2.set_facecolor(bg_color)

    # ==========================================
    # ГРАФИК 5: Топ по среднему баллу (НОВЫЙ)
    # ==========================================
    students_by_avg = sorted(students, key=lambda x: x["avg"], reverse=True)
    top_students_avg = students_by_avg[:5]

    avg_labels = [f"{i + 1} место" for i in range(len(top_students_avg))]
    avg_grades = [s["avg"] for s in top_students_avg]
    avg_names = [s["name"] for s in top_students_avg]
    avg_classes = [s.get("class", "") for s in top_students_avg]
    avg_counts = [s["count"] for s in top_students_avg]

    bar_colors_5 = ["#a8c5e6", "#a3dcc1", "#ffb3b3", "#ffe89d", "#c9c4f0"]
    bars5 = ax5.bar(avg_labels, avg_grades, color=bar_colors_5[: len(avg_grades)])

    for bar, grade, name, class_name, count in zip(bars5, avg_grades, avg_names, avg_classes, avg_counts):
        # Фамилия и имя крупно с классом в скобках
        display_text = f"{name} ({class_name})"
        ax5.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() / 2,
            display_text,
            ha="center",
            va="center",
            rotation="vertical",
            color="black",
            fontsize=scale_font_size(12),
        )
        # Средний балл и количество тестов сверху
        ax5.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.05,
            f"{grade}\n({count} шт.)",
            ha="center",
            va="bottom",
            color="black",
            fontsize=scale_font_size(8),
        )

    ax5.set_xlabel("Лидеры по среднему баллу", fontsize=scale_font_size(10))
    ax5.set_ylabel("Средний балл", fontsize=scale_font_size(10))
    ax5.set_title("Топ учеников (Средний балл)", fontsize=scale_font_size(12))
    ax5.set_ylim(0, 5.5)
    ax5.tick_params(axis='both', labelsize=scale_font_size(9))
    ax5.set_facecolor(bg_color)

    # ==========================================
    # ГРАФИК 3: По классам (РАЗДЕЛЁН НА ДВА ПОДГРАФИКА)
    # ==========================================
    class_names, class_averages = collect_class_averages(filepath + "/ucheniki.txt")

    # Получаем позицию ax3 для разделения
    pos3 = ax3.get_position()

    # Очищаем ax3
    ax3.clear()
    ax3.axis('off')

    # Верхний подграфик - Средний балл по классам (сжат по Y)
    ax3_top = fig.add_axes([pos3.x0, pos3.y0 + pos3.height * 0.52, pos3.width, pos3.height * 0.46])
    ax3_top.plot(class_names, class_averages, marker="o", color='#0078D4', linewidth=2)
    ax3_top.set_title("Средний балл по классам", fontsize=scale_font_size(12), pad=3)
    ax3_top.set_ylabel("Средний балл", fontsize=scale_font_size(10))
    ax3_top.tick_params(axis='both', labelsize=scale_font_size(9))
    ax3_top.tick_params(axis='x', labelbottom=False)
    ax3_top.grid(True, alpha=0.3)
    ax3_top.set_facecolor(bg_color)

    # Добавляем подписи с точным значением среднего балла у каждой точки
    for i, avg in enumerate(class_averages):
        ax3_top.text(i, avg + 0.04, f"{avg:.2f}", ha='center', va='bottom', fontsize=scale_font_size(9), color='black')

    # Нижний подграфик - Количество пройденных тестов по классам
    db_path = os.path.join(filepath, "database.db")
    class_test_counts = collect_class_test_counts(filepath + "/variant/statistic.txt", db_path, filter_start, filter_end)
    if class_test_counts:
        sorted_classes = sorted(class_test_counts.items(), key=lambda x: x[0])
        class_names_tests = [x[0] for x in sorted_classes]
        test_counts_by_class = [x[1] for x in sorted_classes]

        ax3_bottom = fig.add_axes([pos3.x0, pos3.y0, pos3.width, pos3.height * 0.46])
        ax3_bottom.plot(class_names_tests, test_counts_by_class, marker="o", color='#28A745', linewidth=2)
        ax3_bottom.set_xlabel("Класс", fontsize=scale_font_size(10))
        ax3_bottom.set_ylabel("Количество тестов", fontsize=scale_font_size(10))
        ax3_bottom.set_title("Пройдено тестов по классам", fontsize=scale_font_size(12), pad=3)
        ax3_bottom.tick_params(axis='both', labelsize=scale_font_size(9))
        ax3_bottom.grid(True, alpha=0.3)
        ax3_bottom.set_facecolor(bg_color)

        # Устанавливаем метки по оси Y: 100, 200, 300, 400, 500
        ax3_bottom.set_yticks([100, 200, 300, 400, 500])
        ax3_bottom.set_ylim(0, 500)

        # Добавляем подписи с точным количеством у каждой точки
        for i, count in enumerate(test_counts_by_class):
            ax3_bottom.text(i, count + 8, str(count), ha='center', va='bottom', fontsize=scale_font_size(9), color='black')
    else:
        ax3_bottom = fig.add_axes([pos3.x0, pos3.y0, pos3.width, pos3.height * 0.46])
        ax3_bottom.text(0.5, 0.5, 'Нет данных о тестах',
                       ha='center', va='center', transform=ax3_bottom.transAxes, fontsize=scale_font_size(10))
        ax3_bottom.set_facecolor(bg_color)
        ax3_bottom.axis('off')

    # ==========================================
    # ГРАФИК 4: Навыки по классам (НОВЫЙ)
    # ==========================================
    def collect_class_skills_data():
        """Собирает данные о навыках по классам."""
        class_skills = {}
        try:
            db_path = os.path.join(filepath, "database.db")
            txt_path = os.path.join(filepath, "ucheniki.txt")

            # Загружаем учеников по классам
            all_students = {}
            with open(txt_path, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 7:
                        class_name = parts[0].strip()
                        try:
                            student_id = int(parts[6].strip())
                        except (ValueError, IndexError):
                            continue
                        if class_name not in all_students:
                            all_students[class_name] = []
                        all_students[class_name].append(student_id)

            # Подключаемся к БД и собираем статистику
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()

            for class_name, student_ids in all_students.items():
                total_percent = 0
                count = 0

                for student_id in student_ids:
                    cursor.execute(
                        "SELECT skills FROM students WHERE id = ?", (student_id,)
                    )
                    result = cursor.fetchone()

                    if result and result[0]:
                        try:
                            skills_data = json.loads(result[0])
                            active_skills = {
                                skill_id: progress
                                for skill_id, progress in skills_data.items()
                                if progress > 0
                            }
                            if active_skills:
                                avg_percent = sum(active_skills.values()) / len(active_skills) * 100
                                total_percent += avg_percent
                                count += 1
                        except (json.JSONDecodeError, TypeError):
                            pass

                if count > 0:
                    class_skills[class_name] = total_percent / count

            conn.close()
        except Exception as e:
            print(f"Ошибка сбора данных о навыках: {e}")

        return class_skills

    class_skills = collect_class_skills_data()
    if class_skills:
        sorted_classes = sorted(class_skills.items(), key=lambda x: x[0])
        class_names_skills = [x[0] for x in sorted_classes]
        class_percents = [x[1] for x in sorted_classes]

        bars4 = ax4.bar(class_names_skills, class_percents, color='#6366f1', alpha=0.8)
        ax4.set_xlabel("Класс", fontsize=scale_font_size(10))
        ax4.set_ylabel("Средний процент прогресса (%)", fontsize=scale_font_size(10))
        ax4.set_title("Навыки по классам", fontsize=scale_font_size(12))
        ax4.set_ylim(0, 100)
        ax4.tick_params(axis='both', labelsize=scale_font_size(9))
        ax4.set_facecolor(bg_color)

        # Добавляем значения на столбцы
        for bar in bars4:
            height = bar.get_height()
            ax4.text(
                bar.get_x() + bar.get_width() / 2,
                height,
                f'{height:.1f}%',
                ha='center',
                va='bottom',
                fontsize=scale_font_size(8)
            )
    else:
        ax4.text(0.5, 0.5, 'Нет данных о навыках',
                ha='center', va='center', transform=ax4.transAxes, fontsize=scale_font_size(10))
        ax4.set_facecolor(bg_color)

    # ==========================================
    # ГРАФИК 6: Динамика тестирования + Использование теории по классам (РАЗДЕЛЁННЫЙ)
    # ==========================================
    def collect_testing_and_theory_by_class():
        """Собирает данные о динамике тестирования и использования теории по классам на текущую дату."""
        daily_tests = {}
        class_theory = {}
        try:
            # Определяем диапазон последнего месяца (30 дней)
            today = datetime.now().date()
            month_ago = today - timedelta(days=29)  # 29 дней назад + сегодня = 30 дней

            stat_file = filepath + "/variant/statistic.txt"
            if os.path.exists(stat_file):
                with open(stat_file, "r", encoding="cp1251", errors="ignore") as f:
                    for line in f:
                        parts = line.strip().split("|")
                        if len(parts) > 50 and not parts[0].startswith("#"):
                            try:
                                test_date = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                                class_name = parts[3].strip()

                                # Для верхнего графика - динамика за месяц
                                if month_ago <= test_date <= today:
                                    date_str = test_date.strftime("%d.%m")
                                    daily_tests[date_str] = daily_tests.get(date_str, 0) + 1

                                # Для нижнего графика - теория по классам за текущий месяц
                                if month_ago <= test_date <= today:
                                    try:
                                        theory_count = int(parts[50].strip()) if parts[50].strip().isdigit() else 0
                                        if class_name not in class_theory:
                                            class_theory[class_name] = 0
                                        class_theory[class_name] += theory_count
                                    except:
                                        pass
                            except:
                                pass

            # Создаем список дат с шагом (берём каждую 3-ю дату для оптимизации)
            all_dates = []
            for i in range(0, 30, 3):  # Шаг 3 дня
                date = month_ago + timedelta(days=i)
                date_str = date.strftime("%d.%m")
                all_dates.append((date_str, daily_tests.get(date_str, 0)))

            if all_dates or class_theory:
                # Получаем позицию ax6 для разделения
                pos = ax6.get_position()

                # Очищаем ax6
                ax6.clear()
                ax6.axis('off')

                # Верхний график - динамика тестирования (уменьшен)
                if all_dates:
                    dates = [x[0] for x in all_dates]
                    test_counts = [x[1] for x in all_dates]

                    ax6_top = fig.add_axes([pos.x0, pos.y0 + pos.height * 0.58, pos.width, pos.height * 0.40])
                    ax6_top.plot(dates, test_counts, marker='o', linewidth=1.5, markersize=4, color='#10b981')
                    ax6_top.fill_between(range(len(dates)), test_counts, alpha=0.3, color='#10b981')
                    ax6_top.set_ylabel("Тесты", fontsize=scale_font_size(10))
                    ax6_top.set_title("Динамика тестирования", fontsize=scale_font_size(12), pad=3)
                    ax6_top.grid(True, alpha=0.3)
                    ax6_top.set_facecolor(bg_color)
                    ax6_top.tick_params(axis='x', labelbottom=False, labelsize=scale_font_size(9))
                    ax6_top.tick_params(axis='y', labelsize=scale_font_size(9))

                    # Добавляем значения на точки
                    for i, count in enumerate(test_counts):
                        if count > 0:
                            ax6_top.text(i, count, str(count), ha='center', va='bottom', fontsize=scale_font_size(9))

                # Нижний график - использование теории по классам (увеличен)
                if class_theory:
                    sorted_classes = sorted(class_theory.items(), key=lambda x: x[0])
                    class_names = [x[0] for x in sorted_classes]
                    theory_counts = [x[1] for x in sorted_classes]

                    ax6_bottom = fig.add_axes([pos.x0, pos.y0, pos.width, pos.height * 0.52])
                    ax6_bottom.plot(range(len(class_names)), theory_counts, marker='s', linewidth=1.5, markersize=4, color='#3b82f6')
                    ax6_bottom.fill_between(range(len(class_names)), theory_counts, alpha=0.3, color='#93c5fd')
                    ax6_bottom.set_xlabel("Класс", fontsize=scale_font_size(10))
                    ax6_bottom.set_ylabel("Теория", fontsize=scale_font_size(10))
                    ax6_bottom.set_title(f"Использование теории (текущий месяц)", fontsize=scale_font_size(12), pad=3)
                    ax6_bottom.grid(True, alpha=0.3)
                    ax6_bottom.set_facecolor(bg_color)
                    ax6_bottom.set_xticks(range(len(class_names)))
                    ax6_bottom.set_xticklabels(class_names, fontsize=scale_font_size(10))
                    ax6_bottom.tick_params(axis='y', labelsize=scale_font_size(9))

                    # Увеличиваем верхний предел оси Y на 15% для размещения цифр
                    if theory_counts:
                        max_count = max(theory_counts)
                        ax6_bottom.set_ylim(bottom=0, top=max_count * 1.15)

                    # Добавляем значения на точки (смещены вниз от точки)
                    for i, count in enumerate(theory_counts):
                        if count > 0:
                            ax6_bottom.text(i, count * 0.95, str(count), ha='center', va='top', fontsize=scale_font_size(9))
                else:
                    ax6_bottom = fig.add_axes([pos.x0, pos.y0, pos.width, pos.height * 0.52])
                    ax6_bottom.text(0.5, 0.5, 'Нет данных о теории на сегодня',
                                   ha='center', va='center', transform=ax6_bottom.transAxes, fontsize=scale_font_size(11))
                    ax6_bottom.set_facecolor(bg_color)
                    ax6_bottom.axis('off')
            else:
                ax6.text(0.5, 0.5, 'Нет данных',
                        ha='center', va='center', transform=ax6.transAxes, fontsize=scale_font_size(10))
                ax6.set_facecolor(bg_color)
        except Exception as e:
            print(f"Ошибка сбора динамики: {e}")
            ax6.text(0.5, 0.5, 'Ошибка загрузки данных',
                    ha='center', va='center', transform=ax6.transAxes, fontsize=scale_font_size(10))
            ax6.set_facecolor(bg_color)

    collect_testing_and_theory_by_class()

    # ==========================================
    # ИНФОРМАЦИОННАЯ ПЛАШКА (С ФИЛЬТРАЦИЕЙ)
    # ==========================================
    student_name_stat = "Нет данных"
    test_count_stat = 0
    try:
        if test_counts:
            most_common = test_counts.most_common(1)[0]
            parts_n = most_common[0].split()
            student_name_stat = (
                f"{parts_n[0]} {parts_n[1]}" if len(parts_n) >= 2 else most_common[0]
            )
            test_count_stat = most_common[1]
    except Exception:
        pass

    count_f = 0
    try:
        lines = utils.load_encrypted(filepath + "/otvety/Otvet.txt", key)
        count_f = len(lines)
    except Exception:
        count_f = 1

    # Подсчёт тестов за всё время (для информационной плашки)
    count_z_total = 0
    try:
        with open(filepath + "/variant/statistic.txt", "r", encoding="cp1251") as file:
            for line in file:
                if line.strip() and not line.strip().startswith("#"):
                    count_z_total += 1
    except Exception:
        pass

    # Подсчёт тестов за период (для графиков)
    count_z = 0
    try:
        with open(filepath + "/variant/statistic.txt", "r", encoding="cp1251") as file:
            for line in file:
                if line.strip():
                    # Фильтрация по датам
                    if filter_start or filter_end:
                        try:
                            parts = line.split("|")
                            if parts[0].startswith("#"):
                                continue
                            if len(parts) > 2:
                                record_date = datetime.strptime(
                                    parts[2].strip(), "%Y-%m-%d"
                                ).date()
                                if filter_start and record_date < filter_start:
                                    continue
                                if filter_end and record_date > filter_end:
                                    continue
                        except:
                            continue
                    count_z += 1
    except Exception:
        pass

    utils.filelog("Статистика на главном экране обновлена")

    # Добавляем информацию о периоде в плашку
    period_info = ""
    if filter_start or filter_end:
        period_parts = []
        if filter_start:
            period_parts.append(f"с {filter_start.strftime('%d.%m.%Y')}")
        if filter_end:
            period_parts.append(f"по {filter_end.strftime('%d.%m.%Y')}")
        period_info = f" (Период: {' '.join(period_parts)})"

    info_text = f"Заданий в тренажёре: {count_f - 1}. Самый трудолюбивый: {student_name_stat} ({test_count_stat} шт). Тестов пройдено: {count_z_total}{period_info}. {vers}"

    info_label = tk.Label(
        right_frame, text=info_text, bg=banner_color, font=("Arial", scale_font_size(10))
    )
    info_label.pack(side="top", pady=5, fill="x", ipady=5)

    # ВЫВОД ГРАФИКОВ
    canvas = FigureCanvasTkAgg(fig, master=right_frame)
    canvas.draw()
    canvas.get_tk_widget().pack(fill="both", expand=True)


def izm_ur():
    # Процедура для обновления уровня заданий на заложенный учителем.

    # Проверка пароля и запуск процедуры izm, если пароль верный
    def check_password():
        if password_entry.get() == "oCG9NA":
            izm()
        else:
            messagebox.showwarning(
                "Неверный пароль", "Пароль неверный. Доступ запрещен."
            )

    # Создание основного окна
    root = tk.Tk()
    root.title("Проверка пароля")

    # Создание метки для поля ввода пароля
    password_label = tk.Label(root, text="Введите пароль:")
    password_label.pack()

    # Создание поля ввода пароля
    password_entry = tk.Entry(root, show="*")
    password_entry.pack()

    # Создание кнопки для отправки пароля
    submit_button = tk.Button(root, text="Отправить", command=check_password)
    submit_button.pack()

    # Запуск основного цикла

    root.mainloop()


class SkillReportManager:
    """Управление отчётами по навыкам учеников."""

    STATUS_BG = {"Освоен": "#d1fae5", "В процессе": "#fef3c7", "Не начат": "#fee2e2"}
    STATUS_FG = {"Освоен": "#065f46", "В процессе": "#92400e", "Не начат": "#991b1b"}

    def __init__(self, filepath: str):
        """Инициализация менеджера отчётов."""
        self.filepath = filepath
        self.db_path = os.path.join(filepath, "database.db")
        self.txt_path = os.path.join(filepath, "ucheniki.txt")

    def _read_ucheniki(self, txt_path: str) -> list:
        """Чтение данных об учениках из файла."""
        result = []
        for enc in ("cp1251", "utf-8", "utf-8-sig"):
            try:
                with open(txt_path, "r", encoding=enc) as f:
                    lines = f.readlines()
                break
            except (UnicodeDecodeError, FileNotFoundError):
                continue
        else:
            return result

        for line in lines:
            line = line.strip()
            if not line:
                continue
            parts = line.split("\t")
            if len(parts) < 7:
                continue
            try:
                result.append(
                    {
                        "klass": parts[0].strip(),
                        "lname": parts[1].strip(),
                        "fname": parts[2].strip(),
                        "och": parts[3].strip(),
                        "avg": float(parts[4].replace(",", ".")),
                        "level": int(parts[5]),
                        "id": int(parts[6]),
                    }
                )
            except (ValueError, IndexError):
                continue
        return result

    def _read_classes(self, txt_path: str) -> dict:
        """Группировка учеников по классам и фамилиям."""
        classes = {}
        for s in self._read_ucheniki(txt_path):
            kl = s["klass"]
            ln = s["lname"]
            if kl not in classes:
                classes[kl] = {}
            if ln not in classes[kl]:
                classes[kl][ln] = []
            classes[kl][ln].append((s["fname"], s["och"], s["id"]))
        return classes

    def sync_ucheniki_to_db(self, txt_path: str, db_path: str) -> tuple:
        """Синхронизация ucheniki.txt с базой данных."""
        students = self._read_ucheniki(txt_path)
        if not students:
            return 0, 0

        conn = sqlite3.connect(db_path)
        c = conn.cursor()

        c.execute("""
			CREATE TABLE IF NOT EXISTS students (
				id     INTEGER PRIMARY KEY AUTOINCREMENT,
				lname  TEXT NOT NULL,
				fname  TEXT NOT NULL,
				och    TEXT,
				avg    REAL    DEFAULT 0.0,
				level  INTEGER DEFAULT 0,
				skills TEXT    DEFAULT '{}'
			)
		""")

        # Создаем таблицу истории тестов, если её ещё нет
        c.execute("""
            CREATE TABLE IF NOT EXISTS test_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                class TEXT NOT NULL,
                lname TEXT NOT NULL,
                fname TEXT NOT NULL,
                och TEXT,
                test_date TEXT NOT NULL,
                variant_number TEXT,
                total_score INTEGER DEFAULT 0,
                grade INTEGER DEFAULT 0,
                skills TEXT DEFAULT '{}',
                FOREIGN KEY (student_id) REFERENCES students(id)
            )
        """)

        conn.commit()

        inserted = updated = 0
        for s in students:
            c.execute("SELECT id FROM students WHERE id = ?", (s["id"],))
            if c.fetchone():
                c.execute(
                    "UPDATE students SET lname=?, fname=?, och=?, avg=?, level=? WHERE id=?",
                    (s["lname"], s["fname"], s["och"], s["avg"], s["level"], s["id"]),
                )
                updated += 1
            else:
                c.execute(
                    "INSERT INTO students (id, lname, fname, och, avg, level, skills) "
                    "VALUES (?, ?, ?, ?, ?, ?, '{}')",
                    (s["id"], s["lname"], s["fname"], s["och"], s["avg"], s["level"]),
                )
                inserted += 1

        conn.commit()
        conn.close()
        return inserted, updated

    def auto_sync_on_start(self, filepath: str):
        """Автоматическая синхронизация при запуске."""
        try:
            self.sync_ucheniki_to_db(
                os.path.join(filepath, "ucheniki.txt"),
                os.path.join(filepath, "database.db"),
            )
        except Exception as e:
            print(f"[skill_report] auto_sync: {e}")

    def sync_and_notify(self, filepath: str, parent=None):
        """Синхронизация с уведомлением пользователя."""
        try:
            ins, upd = self.sync_ucheniki_to_db(
                os.path.join(filepath, "ucheniki.txt"),
                os.path.join(filepath, "database.db"),
            )
            messagebox.showinfo(
                "Синхронизация завершена",
                f"Добавлено новых учеников: {ins}\nОбновлено записей: {upd}",
                parent=parent,
            )
        except Exception as e:
            messagebox.showerror("Ошибка синхронизации", str(e), parent=parent)

    def _get_report_data(self, student_id: int, db_path: str):
        """Получение данных о навыках ученика."""
        conn = sqlite3.connect(db_path)
        c = conn.cursor()

        c.execute(
            "SELECT id, lname, fname, och, avg, level, skills FROM students WHERE id=?",
            (student_id,),
        )
        row = c.fetchone()
        if not row:
            conn.close()
            return None

        sid, lname, fname, och, avg, level, skills_json = row
        try:
            raw_skills = json.loads(skills_json or "{}")
        except json.JSONDecodeError:
            raw_skills = {}

        c.execute("SELECT skill_id, skill_name, task_type, priority FROM skills")
        meta = {
            str(r[0]): {"skill_name": r[1], "task_type": r[2], "priority": r[3]}
            for r in c.fetchall()
        }
        conn.close()

        enriched = {}
        for sk_id, val in raw_skills.items():
            val = float(val)
            m = meta.get(
                str(sk_id),
                {"skill_name": f"Навык {sk_id}", "task_type": 0, "priority": "средний"},
            )
            status = (
                "Освоен"
                if val >= 0.85
                else ("В процессе" if val >= 0.4 else "Не начат")
            )
            enriched[str(sk_id)] = {
                "value": val,
                "percent": round(val * 100, 1),
                "status": status,
                **m,
            }

        for sk_id, m in meta.items():
            if sk_id not in enriched:
                enriched[sk_id] = {
                    "value": 0.0,
                    "percent": 0.0,
                    "status": "Не начат",
                    **m,
                }

        return {
            "id": sid,
            "lname": lname,
            "fname": fname,
            "och": och,
            "avg": avg,
            "level": level,
            "skills": enriched,
        }

    def _on_mouse_wheel(self, event, canvas):
        """Прокрутка контента колесом мыши."""
        canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _show_graphs(self, parent, data: dict):
        """Отображение графиков навыков."""
        gwin = tk.Toplevel(parent)
        gwin.title(f"Графики навыков: {data['lname']} {data['fname']}")
        gwin.geometry("850x800")

        tasks = {}
        for sk in data["skills"].values():
            t_type = sk["task_type"]
            if t_type not in tasks:
                tasks[t_type] = []
            tasks[t_type].append(sk)

        canvas_frame = tk.Frame(gwin)
        canvas_frame.pack(fill="both", expand=True)

        main_canvas = tk.Canvas(canvas_frame, bg="#f1f5f9", highlightthickness=0)
        scrollbar = ttk.Scrollbar(
            canvas_frame, orient="vertical", command=main_canvas.yview
        )
        scrollable_frame = tk.Frame(main_canvas, bg="#f1f5f9")

        scrollable_frame.bind(
            "<Configure>",
            lambda e: main_canvas.configure(scrollregion=main_canvas.bbox("all")),
        )
        main_canvas.create_window((425, 0), window=scrollable_frame, anchor="n")
        main_canvas.configure(yscrollcommand=scrollbar.set)

        main_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        gwin.bind_all("<MouseWheel>", lambda e: self._on_mouse_wheel(e, main_canvas))

        sorted_task_types = sorted(tasks.keys())

        for t_type in sorted_task_types:
            skills_list = sorted(tasks[t_type], key=lambda x: x["skill_name"])
            if not skills_list:
                continue

            labels = [textwrap.fill(s["skill_name"], width=18) for s in skills_list]
            values = [s["percent"] for s in skills_list]

            num_vars = len(labels)
            angles = np.linspace(0, 2 * np.pi, num_vars, endpoint=False).tolist()

            plot_values = values + values[:1]
            plot_angles = angles + angles[:1]

            fig, ax = plt.subplots(figsize=(7, 6), subplot_kw=dict(polar=True), dpi=90)
            fig.patch.set_facecolor("#f1f5f9")

            ax.fill(plot_angles, plot_values, color="#3b82f6", alpha=0.3)
            ax.plot(plot_angles, plot_values, color="#2563eb", linewidth=2)

            ax.set_xticks(angles)
            ax.set_xticklabels(labels, fontsize=9)

            for i, label_obj in enumerate(ax.get_xticklabels()):
                prio = str(skills_list[i].get("priority", "")).lower()
                if "высок" in prio:
                    label_obj.set_color("#ef4444")
                    label_obj.set_fontweight("bold")
                else:
                    label_obj.set_color("#1e293b")

            ax.set_ylim(0, 100)
            ax.set_yticks([25, 50, 75, 100])
            ax.set_yticklabels(["25%", "50%", "75%", "100%"], color="#94a3b8", size=8)

            ax.set_title(
                f"Задание {t_type}", size=14, color="#1e293b", fontweight="bold", pad=30
            )

            canvas = FigureCanvasTkAgg(fig, master=scrollable_frame)
            canvas.get_tk_widget().pack(side="top", pady=20, padx=10)
            plt.close(fig)

    def _sort_tree(self, tree, col, descending):
        """Сортировка данных в таблице."""
        data = [(tree.set(k, col), k) for k in tree.get_children("")]
        try:
            if "%" in data[0][0]:
                data.sort(key=lambda x: float(x[0].rstrip("%")), reverse=descending)
            else:
                data.sort(reverse=descending)
        except (ValueError, IndexError):
            data.sort(reverse=descending)
        for i, (_, k) in enumerate(data):
            tree.move(k, "", i)
        tree.heading(col, command=lambda: self._sort_tree(tree, col, not descending))

    def _show_report_window(self, parent, data: dict):
        """Отображение окна отчёта по навыкам."""
        win = tk.Toplevel(parent)
        win.title(f"Навыки — {data['lname']} {data['fname']}")
        win.geometry("950x700")
        win.configure(bg="#f8fafc")

        hdr = tk.Frame(win, bg="#1e293b")
        hdr.pack(fill="x")
        tk.Label(
            hdr,
            text=f"  {data['lname']} {data['fname']} {data['och']}",
            bg="#1e293b",
            fg="white",
            font=("Segoe UI", 13, "bold"),
            anchor="w",
        ).pack(side="left", pady=10)

        btn_graph = tk.Button(
            hdr,
            text="Графики по заданиям",
            bg="#3b82f6",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=15,
            cursor="hand2",
            command=lambda: self._show_graphs(win, data),
        )
        btn_graph.pack(side="right", padx=20, pady=10)

        fbar = tk.Frame(win, bg="#f1f5f9", pady=8)
        fbar.pack(fill="x")

        tk.Label(fbar, text="  Задание:", bg="#f1f5f9", font=("Segoe UI", 9)).pack(
            side="left"
        )
        task_types = sorted({v["task_type"] for v in data["skills"].values()})
        task_var = tk.StringVar(value="Все")
        ttk.Combobox(
            fbar,
            textvariable=task_var,
            values=["Все"] + [str(t) for t in task_types],
            state="readonly",
            width=8,
        ).pack(side="left", padx=5)

        tk.Label(fbar, text="Статус:", bg="#f1f5f9", font=("Segoe UI", 9)).pack(
            side="left", padx=(15, 0)
        )
        status_var = tk.StringVar(value="Все")
        ttk.Combobox(
            fbar,
            textvariable=status_var,
            values=["Все", "Освоен", "В процессе", "Не начат"],
            state="readonly",
            width=12,
        ).pack(side="left", padx=5)

        tf = tk.Frame(win)
        tf.pack(fill="both", expand=True, padx=10, pady=6)

        cols = ("task_type", "skill_name", "priority", "percent", "status")
        hdrs = ("Задание", "Навык", "Приоритет", "Прогресс", "Статус")
        widths = (70, 400, 100, 90, 120)

        tree = ttk.Treeview(tf, columns=cols, show="headings")
        for col, h, w in zip(cols, hdrs, widths):
            tree.heading(
                col, text=h, command=lambda c=col: self._sort_tree(tree, c, False)
            )
            tree.column(col, width=w, anchor="w" if col == "skill_name" else "center")

        vsb = ttk.Scrollbar(tf, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)

        for status, bg in self.STATUS_BG.items():
            tree.tag_configure(status, background=bg, foreground=self.STATUS_FG[status])

        summary_var = tk.StringVar()
        tk.Label(
            win,
            textvariable=summary_var,
            bg="#f8fafc",
            font=("Segoe UI", 10),
            fg="#475569",
        ).pack(pady=5)

        def populate(*_):
            tree.delete(*tree.get_children())
            tf_val = task_var.get()
            sf_val = status_var.get()
            for _, sk in sorted(
                data["skills"].items(),
                key=lambda x: (x[1]["task_type"], x[1]["skill_name"]),
            ):
                if tf_val != "Все" and str(sk["task_type"]) != tf_val:
                    continue
                if sf_val != "Все" and sk["status"] != sf_val:
                    continue
                tree.insert(
                    "",
                    "end",
                    values=(
                        sk["task_type"],
                        sk["skill_name"],
                        sk["priority"],
                        f"{sk['percent']:.0f}%",
                        sk["status"],
                    ),
                    tags=(sk["status"],),
                )

            total = len(data["skills"])
            mastered = sum(
                1 for s in data["skills"].values() if s["status"] == "Освоен"
            )
            inprog = sum(
                1 for s in data["skills"].values() if s["status"] == "В процессе"
            )
            summary_var.set(
                f"Показано: {len(tree.get_children())} из {total}   |   Освоено: {mastered}   В процессе: {inprog}   Не начато: {total - mastered - inprog}"
            )

        task_var.trace_add("write", populate)
        status_var.trace_add("write", populate)
        populate()

    def show_skill_report(self, parent):
        """Запуск интерфейса выбора ученика для отчёта."""
        if not os.path.exists(self.db_path) or not os.path.exists(self.txt_path):
            messagebox.showerror(
                "Ошибка", "Файлы данных (database.db или ucheniki.txt) не найдены."
            )
            return

        classes = self._read_classes(self.txt_path)
        if not classes:
            messagebox.showinfo("Нет данных", "ucheniki.txt пуст или формат неверный.")
            return

        win = tk.Toplevel(parent)
        win.title("Выбор ученика")
        win.geometry("280x420")
        win.resizable(False, False)

        tk.Label(win, text="Анализ навыков", font=("Arial", 12, "bold")).pack(
            pady=(15, 5)
        )

        tk.Label(win, text="Класс:").pack()
        class_cb = ttk.Combobox(
            win, values=sorted(classes.keys()), state="readonly", font=("Arial", 10)
        )
        class_cb.pack(pady=3)

        tk.Label(win, text="Фамилия:").pack()
        surname_cb = ttk.Combobox(win, state="readonly", font=("Arial", 10))
        surname_cb.pack(pady=3)

        tk.Label(win, text="Имя:").pack()
        name_cb = ttk.Combobox(win, state="readonly", font=("Arial", 10))
        name_cb.pack(pady=3)

        tk.Label(win, text="Отчество:").pack()
        patr_cb = ttk.Combobox(win, state="readonly", font=("Arial", 10))
        patr_cb.pack(pady=3)

        def update_surnames(e=None):
            kl = class_cb.get()
            surnames = sorted(classes.get(kl, {}).keys())
            surname_cb["values"] = surnames
            surname_cb.set("")
            name_cb.set("")
            patr_cb.set("")

        def update_names(e=None):
            kl = class_cb.get()
            ln = surname_cb.get()
            names = sorted(set(e[0] for e in classes.get(kl, {}).get(ln, [])))
            name_cb["values"] = names
            name_cb.set("")
            patr_cb.set("")

        def update_patrs(e=None):
            kl = class_cb.get()
            ln = surname_cb.get()
            fn = name_cb.get()
            patrs = sorted(
                set(e[1] for e in classes.get(kl, {}).get(ln, []) if e[0] == fn)
            )
            patr_cb["values"] = patrs
            patr_cb.set("")

        class_cb.bind("<<ComboboxSelected>>", update_surnames)
        surname_cb.bind("<<ComboboxSelected>>", update_names)
        name_cb.bind("<<ComboboxSelected>>", update_patrs)

        def open_report():
            kl, ln, fn, oc = (
                class_cb.get(),
                surname_cb.get(),
                name_cb.get(),
                patr_cb.get(),
            )
            if not all([kl, ln, fn, oc]):
                messagebox.showwarning(
                    "Внимание", "Выберите ученика полностью.", parent=win
                )
                return

            entries = classes.get(kl, {}).get(ln, [])
            student_id = next(
                (eid for efn, eoc, eid in entries if efn == fn and eoc == oc), None
            )

            data = self._get_report_data(student_id, self.db_path)
            if data:
                win.destroy()
                self._show_report_window(parent, data)
            else:
                messagebox.showerror(
                    "Ошибка",
                    "ID ученика не найден в БД.",
                    parent=win,
                )

        ttk.Button(win, text="Показать отчёт", command=open_report).pack(pady=20)


# ============================================================================
# ПАНЕЛЬ НАВЫКОВ УЧЕНИКА (ВСТРАИВАЕМАЯ)
# ============================================================================
class SkillsPanel:
    """Встраиваемая панель навыков ученика."""

    STATUS_BG = {"Освоен": "#d1fae5", "В процессе": "#fef3c7", "Не начат": "#fee2e2"}
    STATUS_FG = {"Освоен": "#065f46", "В процессе": "#92400e", "Не начат": "#991b1b"}

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = filepath
        self.db_path = os.path.join(filepath, "database.db")
        self.txt_path = os.path.join(filepath, "ucheniki.txt")
        self.all_classes = {}
        self.report_container = None
        self._report_data = None
        self._sort_directions = {}
        self._create_filter_bar()
        self._create_report_area()
        self._load_classes()

    def _create_filter_bar(self):
        """Создание панели выбора ученика."""
        filter_frame = ttk.Frame(self.parent)
        filter_frame.pack(side=tk.TOP, fill=tk.X, padx=10, pady=10)

        ttk.Label(filter_frame, text="Класс:").grid(
            row=0, column=0, sticky=tk.W, padx=5
        )
        self.class_cb = ttk.Combobox(filter_frame, state="readonly", width=12)
        self.class_cb.grid(row=0, column=1, padx=5)

        ttk.Label(filter_frame, text="Фамилия:").grid(
            row=0, column=2, sticky=tk.W, padx=5
        )
        self.surname_cb = ttk.Combobox(filter_frame, state="readonly", width=16)
        self.surname_cb.grid(row=0, column=3, padx=5)

        ttk.Label(filter_frame, text="Имя:").grid(row=0, column=4, sticky=tk.W, padx=5)
        self.name_cb = ttk.Combobox(filter_frame, state="readonly", width=14)
        self.name_cb.grid(row=0, column=5, padx=5)

        ttk.Label(filter_frame, text="Отчество:").grid(
            row=0, column=6, sticky=tk.W, padx=5
        )
        self.patr_cb = ttk.Combobox(filter_frame, state="readonly", width=16)
        self.patr_cb.grid(row=0, column=7, padx=5)

        ttk.Button(filter_frame, text="Показать отчёт", command=self._open_report).grid(
            row=0, column=8, padx=10
        )

        self.class_cb.bind("<<ComboboxSelected>>", self._update_surnames)
        self.surname_cb.bind("<<ComboboxSelected>>", self._on_surname_selected)
        self.name_cb.bind("<<ComboboxSelected>>", self._update_patrs)

    def _create_report_area(self):
        """Создание области для отчёта."""
        self.report_container = tk.Frame(self.parent, bg="white")
        self.report_container.pack(fill="both", expand=True, padx=10, pady=5)

    def _read_classes(self):
        """Чтение классов."""
        classes = skill_manager._read_classes(self.txt_path)
        if classes:
            return classes

        # Fallback
        classes = {}
        try:
            with open(self.txt_path, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 6:
                        kl = parts[0].strip()
                        ln = parts[1].strip()
                        fn = parts[2].strip()
                        oc = parts[3].strip()
                        try:
                            eid = int(parts[5])
                        except:
                            eid = None
                        if kl not in classes:
                            classes[kl] = {}
                        if ln not in classes[kl]:
                            classes[kl][ln] = []
                        classes[kl][ln].append((fn, oc, eid))
        except:
            pass
        return classes

    def _load_classes(self):
        """Загрузка классов и установка значений."""
        self.all_classes = self._read_classes()
        self.class_cb["values"] = sorted(self.all_classes.keys())
        if self.all_classes:
            self.class_cb.set(sorted(self.all_classes.keys())[0])
            self._update_surnames()

    def _update_surnames(self, e=None):
        """Обновление списка фамилий."""
        kl = self.class_cb.get()
        surnames = sorted(self.all_classes.get(kl, {}).keys())
        self.surname_cb["values"] = surnames
        self.surname_cb.set("")
        self.name_cb.set("")
        self.patr_cb.set("")
        self.name_cb["values"] = []
        self.patr_cb["values"] = []

    def _on_surname_selected(self, e=None):
        """При выборе фамилии — автоподстановка имени/отчества."""
        kl = self.class_cb.get()
        ln = self.surname_cb.get()
        entries = self.all_classes.get(kl, {}).get(ln, [])

        if len(entries) == 1:
            # Один ученик — автоподстановка
            fn, oc, _ = entries[0]
            self.name_cb["values"] = [fn]
            self.name_cb.set(fn)
            self.patr_cb["values"] = [oc]
            self.patr_cb.set(oc)
        else:
            # Несколько — список имён
            names = sorted(set(entry[0] for entry in entries))
            self.name_cb["values"] = names
            self.name_cb.set("")
            self.patr_cb.set("")
            self.patr_cb["values"] = []

    def _update_patrs(self, e=None):
        """Обновление отчеств при выборе имени."""
        kl = self.class_cb.get()
        ln = self.surname_cb.get()
        fn = self.name_cb.get()
        entries = self.all_classes.get(kl, {}).get(ln, [])
        patrs = sorted(set(entry[1] for entry in entries if entry[0] == fn))
        self.patr_cb["values"] = patrs
        if len(patrs) == 1:
            self.patr_cb.set(patrs[0])
        else:
            self.patr_cb.set("")

    def _open_report(self):
        """Показать отчёт."""
        kl = self.class_cb.get()
        ln = self.surname_cb.get()
        fn = self.name_cb.get()
        oc = self.patr_cb.get()

        if not all([kl, ln, fn, oc]):
            messagebox.showwarning("Внимание", "Выберите ученика полностью")
            return

        entries = self.all_classes.get(kl, {}).get(ln, [])
        student_id = next(
            (eid for efn, eoc, eid in entries if efn == fn and eoc == oc), None
        )

        if student_id is None:
            messagebox.showerror("Ошибка", "Ученик не найден в БД.")
            return

        data = skill_manager._get_report_data(student_id, self.db_path)
        if data:
            self._show_report(data)
        else:
            messagebox.showerror("Ошибка", "Данные не найдены.")

    def _show_report(self, data):
        """Отображение отчёта."""
        for widget in self.report_container.winfo_children():
            widget.destroy()

        # Шапка с ФИО
        top_bar = tk.Frame(self.report_container, bg="#1e293b", height=50)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)

        tk.Label(
            top_bar,
            text=f"{data['lname']} {data['fname']} {data['och']}",
            bg="#1e293b",
            fg="white",
            font=("Segoe UI", 12, "bold"),
        ).pack(side="left", padx=20, pady=10)

        ctk.CTkButton(
            top_bar,
            text="Графики",
            command=self._show_graphs_view,
            width=120,
            height=32,
            font=ctk.CTkFont(size=11),
        ).pack(side="right", padx=10, pady=9)

        self._report_data = data

        # Фильтры
        fbar = tk.Frame(self.report_container, bg="#f1f5f9")
        fbar.pack(fill="x", pady=8, padx=10)

        tk.Label(fbar, text="Задание:", bg="#f1f5f9", font=("Segoe UI", 10)).pack(
            side="left", padx=5
        )
        task_types = sorted({v["task_type"] for v in data["skills"].values()})
        self.task_var = StringVar(value="Все")
        ttk.Combobox(
            fbar,
            textvariable=self.task_var,
            values=["Все"] + [str(t) for t in task_types],
            state="readonly",
            width=8,
        ).pack(side="left", padx=5)

        tk.Label(fbar, text="Статус:", bg="#f1f5f9", font=("Segoe UI", 10)).pack(
            side="left", padx=15
        )
        self.status_var = StringVar(value="Все")
        ttk.Combobox(
            fbar,
            textvariable=self.status_var,
            values=["Все", "Освоен", "В процессе", "Не начат"],
            state="readonly",
            width=12,
        ).pack(side="left", padx=5)

        # Таблица
        tree_frame = tk.Frame(self.report_container)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=8)

        cols = ("task_type", "skill_name", "priority", "percent", "status")
        hdrs = ("Задание", "Навык", "Приоритет", "Прогресс", "Статус")
        widths = (70, 450, 110, 100, 130)

        style = ttk.Style()
        style.configure("Skills.Treeview", rowheight=32, font=("Segoe UI", 11))
        style.configure("Skills.Treeview.Heading", font=("Segoe UI", 11, "bold"))

        self.tree = ttk.Treeview(
            tree_frame, columns=cols, show="headings", style="Skills.Treeview"
        )

        self._sort_directions = {col: True for col in cols}

        for col, h, w in zip(cols, hdrs, widths):
            self.tree.heading(col, text=h, command=lambda c=col: self._sort_tree(c))
            self.tree.column(
                col, width=w, anchor="w" if col == "skill_name" else "center"
            )

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        for status, bg in self.STATUS_BG.items():
            self.tree.tag_configure(
                status, background=bg, foreground=self.STATUS_FG[status]
            )

        self.summary_var = StringVar()
        tk.Label(
            self.report_container,
            textvariable=self.summary_var,
            bg="white",
            font=("Segoe UI", 11),
            fg="#475569",
        ).pack(pady=5)

        def populate(*_):
            for item in self.tree.get_children():
                self.tree.delete(item)

            tf_val = self.task_var.get()
            sf_val = self.status_var.get()

            for _, sk in sorted(
                data["skills"].items(),
                key=lambda x: (x[1]["task_type"], x[1]["skill_name"]),
            ):
                if tf_val != "Все" and str(sk["task_type"]) != tf_val:
                    continue
                if sf_val != "Все" and sk["status"] != sf_val:
                    continue
                self.tree.insert(
                    "",
                    "end",
                    values=(
                        sk["task_type"],
                        sk["skill_name"],
                        sk["priority"],
                        f"{sk['percent']:.0f}%",
                        sk["status"],
                    ),
                    tags=(sk["status"],),
                )

            total = len(data["skills"])
            mastered = sum(
                1 for s in data["skills"].values() if s["status"] == "Освоен"
            )
            inprog = sum(
                1 for s in data["skills"].values() if s["status"] == "В процессе"
            )
            self.summary_var.set(
                f"Показано: {len(self.tree.get_children())} из {total}  |  "
                f"Освоено: {mastered}  В процессе: {inprog}  Не начато: {total - mastered - inprog}"
            )

        self.task_var.trace_add("write", populate)
        self.status_var.trace_add("write", populate)
        populate()

    def _sort_tree(self, col):
        """Сортировка таблицы по колонке с переключением направления."""
        # Переключаем направление
        self._sort_directions[col] = not self._sort_directions[col]
        reverse = self._sort_directions[col]

        # Получаем все элементы
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]

        # Сортируем: для числовых колонок — как числа, для текстовых — как строки
        def sort_key(x):
            val = x[0]
            # Пробуем числовую сортировку
            try:
                # Убираем % если есть
                val_clean = val.replace("%", "").replace(",", ".")
                return (0, float(val_clean))
            except (ValueError, AttributeError):
                return (1, val.lower())

        items.sort(key=sort_key, reverse=reverse)

        # Переставляем элементы
        for index, (_, k) in enumerate(items):
            self.tree.move(k, "", index)

        # Обновляем заголовок с индикатором
        hdrs = {
            "task_type": "Задание",
            "skill_name": "Навык",
            "priority": "Приоритет",
            "percent": "Прогресс",
            "status": "Статус",
        }
        arrow = " ▼" if reverse else " ▲"
        for c in self._sort_directions:
            base_name = hdrs.get(c, c)
            if c == col:
                self.tree.heading(c, text=base_name + arrow)
            else:
                self.tree.heading(c, text=base_name)

    def _show_graphs_view(self):
        """Показать графики навыков."""
        if not hasattr(self, "_report_data"):
            return

        for widget in self.report_container.winfo_children():
            widget.destroy()

        data = self._report_data

        # Шапка
        top_bar = tk.Frame(self.report_container, bg="#1e293b", height=50)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)

        tk.Label(
            top_bar,
            text=f"Графики: {data['lname']} {data['fname']}",
            bg="#1e293b",
            fg="white",
            font=("Segoe UI", 12, "bold"),
        ).pack(side="left", padx=20, pady=10)

        ctk.CTkButton(
            top_bar,
            text="К таблице",
            command=self._show_table_view,
            width=120,
            height=32,
            font=ctk.CTkFont(size=11),
        ).pack(side="right", padx=10, pady=9)

        # Прокручиваемый контейнер
        main_canvas = tk.Canvas(
            self.report_container, bg="#f1f5f9", highlightthickness=0
        )
        scrollbar = ttk.Scrollbar(
            self.report_container, orient="vertical", command=main_canvas.yview
        )
        scrollable_frame = tk.Frame(main_canvas, bg="#f1f5f9")

        scrollable_frame.bind(
            "<Configure>",
            lambda e: main_canvas.configure(scrollregion=main_canvas.bbox("all")),
        )
        main_canvas.create_window((425, 0), window=scrollable_frame, anchor="n")
        main_canvas.configure(yscrollcommand=scrollbar.set)
        main_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        def _on_mousewheel(event):
            main_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        main_canvas.bind("<MouseWheel>", _on_mousewheel)
        scrollable_frame.bind("<MouseWheel>", _on_mousewheel)

        # Графики по заданиям
        tasks = {}
        for sk in data["skills"].values():
            t_type = sk["task_type"]
            if t_type not in tasks:
                tasks[t_type] = []
            tasks[t_type].append(sk)

        for t_type in sorted(tasks.keys()):
            skills_list = sorted(tasks[t_type], key=lambda x: x["skill_name"])
            # Убираем навыки с нулевым значением из графиков
            skills_list = [s for s in skills_list if s["percent"] != 0]
            if not skills_list:
                continue

            labels = [textwrap.fill(s["skill_name"], width=18) for s in skills_list]
            values = [s["percent"] for s in skills_list]
            num_vars = len(labels)
            angles = np.linspace(0, 2 * np.pi, num_vars, endpoint=False).tolist()
            plot_values = values + values[:1]
            plot_angles = angles + angles[:1]

            fig, ax = plt.subplots(figsize=(7, 6), subplot_kw=dict(polar=True), dpi=90)
            fig.patch.set_facecolor("#f1f5f9")
            ax.fill(plot_angles, plot_values, color="#3b82f6", alpha=0.3)
            ax.plot(plot_angles, plot_values, color="#2563eb", linewidth=2)
            ax.set_xticks(angles)
            ax.set_xticklabels(labels, fontsize=9)

            for i, label_obj in enumerate(ax.get_xticklabels()):
                prio = str(skills_list[i].get("priority", "")).lower()
                if "высок" in prio:
                    label_obj.set_color("#ef4444")
                    label_obj.set_fontweight("bold")
                else:
                    label_obj.set_color("#1e293b")

            ax.set_ylim(0, 100)
            ax.set_yticks([25, 50, 75, 100])
            ax.set_yticklabels(["25%", "50%", "75%", "100%"], color="#94a3b8", size=8)
            ax.set_title(
                f"Задание {t_type}", size=14, color="#1e293b", fontweight="bold", pad=30
            )

            canvas = FigureCanvasTkAgg(fig, master=scrollable_frame)
            canvas.get_tk_widget().pack(side="top", pady=20, padx=10)
            plt.close(fig)

    def _show_table_view(self):
        """Вернуться к табличному виду."""
        if not hasattr(self, "_report_data"):
            return
        # Просто показываем отчёт заново (без кнопки "Назад")
        self._show_report(self._report_data)


# ============================================================================
# ПАНЕЛЬ ОТЧЁТА ПО ИСПОЛЬЗОВАНИЮ МИКРОНАВЫКОВ
# ============================================================================
class SkillsUsageReportPanel:
    """Встраиваемая панель отчёта по использованию микронавыков в базе."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = filepath
        self.db_path = os.path.join(filepath, "database.db")
        self._sort_directions = {}
        self._max_count = 1
        self._create_widgets()
        self._load_report()

    def _create_widgets(self):
        """Создание виджетов."""
        # Верхняя панель с кнопками
        top_bar = tk.Frame(self.parent, bg="#475569", height=60)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)

        tk.Label(
            top_bar,
            text="Отчёт по использованию микронавыков",
            bg="#475569",
            fg="white",
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left", padx=20, pady=15)

        tk.Button(
            top_bar,
            text="Обновить",
            command=self._load_report,
            bg="#60a5fa",
            fg="white",
            font=("Segoe UI", 12, "bold"),
            relief="flat",
            padx=15,
            cursor="hand2",
        ).pack(side="right", padx=20, pady=10)

        tk.Button(
            top_bar,
            text="Экспорт CSV",
            command=self._export_csv,
            bg="#34d399",
            fg="white",
            font=("Segoe UI", 12, "bold"),
            relief="flat",
            padx=15,
            cursor="hand2",
        ).pack(side="right", padx=10, pady=10)

        # Контейнер для отчёта
        self.container = tk.Frame(self.parent, bg="#f8fafc")
        self.container.pack(fill="both", expand=True, padx=10, pady=10)

    def _load_report(self):
        """Загрузка и отображение отчёта."""
        # Очистка
        for widget in self.container.winfo_children():
            widget.destroy()

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            # Получаем все навыки из таблицы skills
            c.execute("""
                SELECT s.skill_id, s.skill_name, s.task_type, s.priority,
                       COUNT(ts.task_id) as usage_count
                FROM skills s
                LEFT JOIN task_skills ts ON s.skill_id = ts.skill_id
                GROUP BY s.skill_id, s.skill_name, s.task_type, s.priority
                ORDER BY usage_count ASC, s.skill_id ASC
            """)

            skills_data = c.fetchall()
            conn.close()

            if not skills_data:
                tk.Label(
                    self.container,
                    text="Нет данных о навыках в базе",
                    bg="#f8fafc",
                    fg="#ef4444",
                    font=("Segoe UI", 14),
                ).pack(pady=50)
                return

            # Находим максимальное значение для нормализации цветов
            self._max_count = max(row[4] for row in skills_data) if skills_data else 1
            if self._max_count == 0:
                self._max_count = 1

            # Создаём таблицу Treeview
            self._create_table(skills_data)

        except Exception as e:
            tk.Label(
                self.container,
                text=f"Ошибка загрузки данных: {e}",
                bg="#f8fafc",
                fg="#ef4444",
                font=("Segoe UI", 12),
            ).pack(pady=50)
            import traceback

            traceback.print_exc()

    def _create_table(self, skills_data):
        """Создание таблицы с цветовой индикацией."""
        # Фрейм для таблицы
        tree_frame = tk.Frame(self.container)
        tree_frame.pack(fill="both", expand=True)

        # Колонки
        cols = ("skill_id", "task_type", "skill_name", "usage_count")
        hdrs = ("ID", "Тип задания", "Название навыка", "Кол-во использований")
        widths = (80, 130, 650, 200)

        # Настройка стиля
        style = ttk.Style()
        style.configure("Report.Treeview", rowheight=32, font=("Segoe UI", 12))
        style.configure("Report.Treeview.Heading", font=("Segoe UI", 12, "bold"))

        # Создаём Treeview
        self.tree = ttk.Treeview(
            tree_frame, columns=cols, show="headings", style="Report.Treeview"
        )

        # Инициализируем направления сортировки
        self._sort_directions = {col: True for col in cols}

        # Настраиваем колонки
        for col, h, w in zip(cols, hdrs, widths):
            self.tree.heading(col, text=h, command=lambda c=col: self._sort_tree(c))
            if col == "skill_name":
                self.tree.column(col, width=w, anchor="w")
            else:
                self.tree.column(col, width=w, anchor="center")

        # Вертикальная прокрутка
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        # Привязка колёсика мыши
        def _on_mousewheel(event):
            self.tree.yview_scroll(int(-1 * (event.delta / 120)), "units")

        self.tree.bind("<MouseWheel>", _on_mousewheel)
        self.container.bind("<MouseWheel>", _on_mousewheel)

        # Заполняем таблицу данными с цветовой индикацией
        for idx, row in enumerate(skills_data):
            skill_id, skill_name, task_type, priority, usage_count = row

            # Определяем цвет на основе usage_count
            if usage_count == 0:
                bg_color = "#fecdd3"  # Пастельный розовый
            else:
                bg_color = self._get_color(usage_count, self._max_count)

            # Создаём тег для цвета
            tag_name = f"row_{idx}"
            self.tree.tag_configure(tag_name, background=bg_color)

            # Вставляем строку
            self.tree.insert(
                "",
                "end",
                values=(
                    skill_id,
                    task_type if task_type else "-",
                    skill_name,
                    usage_count,
                ),
                tags=(tag_name,),
            )

        # Добавляем обработчик двойного клика
        self.tree.bind("<Double-Button-1>", self._on_skill_double_click)

    def _sort_tree(self, col):
        """Сортировка таблицы по колонке с переключением направления."""
        # Переключаем направление
        self._sort_directions[col] = not self._sort_directions[col]
        reverse = self._sort_directions[col]

        # Получаем все элементы
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]

        # Сортируем: для числовых колонок — как числа, для текстовых — как строки
        def sort_key(x):
            val = x[0]
            try:
                return (0, float(val))
            except (ValueError, TypeError):
                return (1, str(val).lower())

        items.sort(key=sort_key, reverse=reverse)

        # Переставляем элементы
        for index, (_, k) in enumerate(items):
            self.tree.move(k, "", index)

        # Обновляем заголовок с индикатором
        hdrs = {
            "skill_id": "ID",
            "task_type": "Тип задания",
            "skill_name": "Название навыка",
            "usage_count": "Кол-во использований",
        }
        arrow = " ▼" if reverse else " ▲"
        for c in self._sort_directions:
            base_name = hdrs.get(c, c)
            if c == col:
                self.tree.heading(c, text=base_name + arrow)
            else:
                self.tree.heading(c, text=base_name)

    def _get_color(self, value, max_value):
        """Получение пастельного цвета для тепловой карты.

        Градиент: пастельный оранжевый → жёлтый → зелёный
        """
        if max_value == 0:
            return "#fed7aa"

        ratio = min(value / max_value, 1.0)

        # Используем простой градиент между фиксированными пастельными цветами
        if ratio < 0.5:
            # Оранжевый (#fed7aa) → Жёлтый (#fef08a)
            r = int(254 * (1 - ratio * 2) + 254 * ratio * 2)
            g = int(215 * (1 - ratio * 2) + 240 * ratio * 2)
            b = int(170 * (1 - ratio * 2) + 138 * ratio * 2)
        else:
            # Жёлтый (#fef08a) → Зелёный (#86efac)
            r = int(254 * (1 - (ratio - 0.5) * 2) + 134 * (ratio - 0.5) * 2)
            g = int(240 * (1 - (ratio - 0.5) * 2) + 239 * (ratio - 0.5) * 2)
            b = int(138 * (1 - (ratio - 0.5) * 2) + 172 * (ratio - 0.5) * 2)

        # Ограничиваем значения в диапазоне 0-255
        r = max(0, min(255, r))
        g = max(0, min(255, g))
        b = max(0, min(255, b))

        return f"#{r:02x}{g:02x}{b:02x}"

    def _export_csv(self):
        """Экспорт отчёта в CSV."""
        try:
            from tkinter import filedialog

            filename = filedialog.asksaveasfilename(
                defaultextension=".csv",
                filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
                initialfile=f"skills_usage_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            )

            if not filename:
                return

            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            c.execute("""
                SELECT s.skill_id, s.skill_name, s.task_type, s.priority,
                       COUNT(ts.task_id) as usage_count
                FROM skills s
                LEFT JOIN task_skills ts ON s.skill_id = ts.skill_id
                GROUP BY s.skill_id, s.skill_name, s.task_type, s.priority
                ORDER BY usage_count ASC, s.skill_id ASC
            """)

            skills_data = c.fetchall()
            conn.close()

            with open(filename, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(
                    [
                        "ID навыка",
                        "Название",
                        "Тип задания",
                        "Приоритет",
                        "Кол-во использований",
                    ]
                )

                for idx, row in enumerate(skills_data, 1):
                    skill_id, skill_name, task_type, priority, usage_count = row
                    writer.writerow(
                        [
                            skill_id,
                            skill_name,
                            task_type,
                            priority if priority else "-",
                            usage_count,
                        ]
                    )

            messagebox.showinfo("Успех", f"Отчёт экспортирован в:\n{filename}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка экспорта: {e}")
            import traceback

            traceback.print_exc()

    def _on_skill_double_click(self, event):
        """Обработка двойного клика по строке с навыком."""
        # Получаем выбранную строку
        selected_item = self.tree.focus()
        if not selected_item:
            return

        # Получаем данные из строки
        values = self.tree.item(selected_item, "values")
        if not values or len(values) < 4:
            return

        skill_id = values[0]  # ID навыка (первая колонка)
        task_type = values[1]  # Тип задания (колонка "Тип задания")
        skill_name = values[2]  # Название навыка

        # Проверяем, что skill_id - это число
        try:
            skill_id_int = int(skill_id)
        except (ValueError, TypeError):
            messagebox.showwarning("Внимание", f"Некорректный ID навыка: {skill_id}")
            return

        # Открываем окно со списком заданий этого навыка
        TaskListViewWindow(
            self.parent,
            skill_id=skill_id_int,
            task_type=task_type,
            skill_name=skill_name,
        )


# ============================================================================
# ПАНЕЛЬ ОТЧЁТА ПО ПРОБЛЕМНЫМ МИКРОНАВЫКАМ
# ============================================================================
class LowCoverageSkillsReportPanel:
    """Панель навыков с малым количеством заданий.

    Порог N задаётся пользователем. Навык считается «проблемным», если
    количество привязанных к нему заданий ``task_count <= N``. Если N == 0,
    в списке окажутся только навыки без заданий вовсе (task_count == 0).
    """

    MAX_TASKS = 5

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.db_path = os.path.join(filepath, "database.db")
        self.max_tasks_var = tk.IntVar(value=self.MAX_TASKS)
        self.only_problem_var = tk.BooleanVar(value=True)
        self._sort_directions = {}
        self._create_widgets()
        self._load_report()

    def _create_widgets(self):
        header_frame = tk.Frame(self.parent, bg="#475569", height=60)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)

        tk.Label(
            header_frame,
            text="Проблемные микронавыки",
            bg="#475569",
            fg="white",
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left", padx=20, pady=15)

        tk.Button(
            header_frame,
            text="Экспорт CSV",
            command=self._export_csv,
            bg="#34d399",
            fg="white",
            font=("Segoe UI", 12, "bold"),
            relief="flat",
            padx=15,
            cursor="hand2",
        ).pack(side="right", padx=10, pady=10)

        tk.Button(
            header_frame,
            text="Обновить",
            command=self._load_report,
            bg="#60a5fa",
            fg="white",
            font=("Segoe UI", 12, "bold"),
            relief="flat",
            padx=15,
            cursor="hand2",
        ).pack(side="right", padx=20, pady=10)

        filter_frame = tk.Frame(self.parent, bg="#f8fafc")
        filter_frame.pack(fill="x", padx=10, pady=(10, 0))

        tk.Label(
            filter_frame,
            text="Не более заданий:",
            bg="#f8fafc",
            fg="#334155",
            font=("Segoe UI", 11, "bold"),
        ).pack(side="left", padx=(0, 8))

        threshold_spinbox = tk.Spinbox(
            filter_frame,
            from_=0,
            to=99,
            width=5,
            textvariable=self.max_tasks_var,
            command=self._load_report,
            font=("Segoe UI", 11),
        )
        threshold_spinbox.pack(side="left")

        # Также перезагружаем отчёт при ручном редактировании числа в поле.
        self.max_tasks_var.trace_add("write", lambda *_: self._load_report())

        tk.Checkbutton(
            filter_frame,
            text="Показывать только проблемные",
            variable=self.only_problem_var,
            command=self._load_report,
            bg="#f8fafc",
            fg="#334155",
            font=("Segoe UI", 11),
        ).pack(side="left", padx=20)

        self.summary_label = tk.Label(
            filter_frame,
            text="",
            bg="#f8fafc",
            fg="#475569",
            font=("Segoe UI", 11),
        )
        self.summary_label.pack(side="left", padx=10)

        self.container = tk.Frame(self.parent, bg="#f8fafc")
        self.container.pack(fill="both", expand=True, padx=10, pady=10)

    def _load_report(self):
        for widget in self.container.winfo_children():
            widget.destroy()

        try:
            max_tasks = max(0, int(self.max_tasks_var.get()))
        except (tk.TclError, ValueError):
            max_tasks = self.MAX_TASKS
            self.max_tasks_var.set(max_tasks)

        try:
            rows = self._fetch_rows()
        except Exception as e:
            tk.Label(
                self.container,
                text=f"Ошибка загрузки данных: {e}",
                bg="#f8fafc",
                fg="#ef4444",
                font=("Segoe UI", 12),
            ).pack(pady=50)
            import traceback

            traceback.print_exc()
            return

        problem_rows = [row for row in rows if row[4] <= max_tasks]
        display_rows = problem_rows if self.only_problem_var.get() else rows
        without_tasks = sum(1 for row in rows if row[4] == 0)

        self.summary_label.configure(
            text=(
                f"Всего навыков: {len(rows)} | Без заданий: {without_tasks} | "
                f"Не более {max_tasks}: {len(problem_rows)}"
            )
        )

        if not display_rows:
            tk.Label(
                self.container,
                text="Проблемные микронавыки не найдены",
                bg="#f8fafc",
                fg="#16a34a",
                font=("Segoe UI", 14, "bold"),
            ).pack(pady=50)
            return

        self._create_table(display_rows, max_tasks)

    def _fetch_rows(self):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("""
            SELECT s.skill_id, s.task_type, s.skill_name, s.priority,
                   COUNT(ts.task_id) AS task_count
            FROM skills s
            LEFT JOIN task_skills ts ON s.skill_id = ts.skill_id
            GROUP BY s.skill_id, s.task_type, s.skill_name, s.priority
            ORDER BY task_count ASC, s.task_type ASC, s.skill_id ASC
        """)
        rows = c.fetchall()
        conn.close()
        return rows

    def _create_table(self, rows, max_tasks):
        tree_frame = tk.Frame(self.container)
        tree_frame.pack(fill="both", expand=True)

        cols = ("task_count", "skill_id", "task_type", "skill_name", "priority")
        hdrs = ("Кол-во заданий", "ID", "Тип задания", "Название навыка", "Приоритет")
        widths = (140, 80, 120, 650, 130)

        style = ttk.Style()
        style.configure("LowCoverage.Treeview", rowheight=32, font=("Segoe UI", 12))
        style.configure("LowCoverage.Treeview.Heading", font=("Segoe UI", 12, "bold"))

        self.tree = ttk.Treeview(
            tree_frame, columns=cols, show="headings", style="LowCoverage.Treeview"
        )
        self._sort_directions = {col: True for col in cols}

        for col, h, w in zip(cols, hdrs, widths):
            self.tree.heading(col, text=h, command=lambda c=col: self._sort_tree(c))
            anchor = "w" if col == "skill_name" else "center"
            self.tree.column(col, width=w, anchor=anchor)

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        self.tree.tag_configure("missing", background="#fecdd3")
        self.tree.tag_configure("low", background="#fed7aa")
        self.tree.tag_configure("ok", background="#dcfce7")

        # task_count == 0 всегда подсвечивается как "missing" (красный) —
        # навык совсем без заданий, отдельный «жирный» сигнал. Остальные
        # с task_count <= max_tasks помечаются как "low" (оранжевый),
        # выше порога — "ok" (зелёный, виден только если снят чекбокс
        # «Показывать только проблемные»).
        for skill_id, task_type, skill_name, priority, task_count in rows:
            if task_count == 0:
                tag = "missing"
            elif task_count <= max_tasks:
                tag = "low"
            else:
                tag = "ok"

            self.tree.insert(
                "",
                "end",
                values=(
                    task_count,
                    skill_id,
                    task_type if task_type else "-",
                    skill_name,
                    priority if priority else "-",
                ),
                tags=(tag,),
            )

        self.tree.bind("<Double-Button-1>", self._on_skill_double_click)

    def _sort_tree(self, col):
        self._sort_directions[col] = not self._sort_directions[col]
        reverse = self._sort_directions[col]
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]

        def sort_key(item):
            val = item[0]
            try:
                return (0, float(val))
            except (ValueError, TypeError):
                return (1, str(val).lower())

        items.sort(key=sort_key, reverse=reverse)
        for index, (_, k) in enumerate(items):
            self.tree.move(k, "", index)

        hdrs = {
            "task_count": "Кол-во заданий",
            "skill_id": "ID",
            "task_type": "Тип задания",
            "skill_name": "Название навыка",
            "priority": "Приоритет",
        }
        arrow = " ▼" if reverse else " ▲"
        for c in self._sort_directions:
            text = hdrs.get(c, c)
            self.tree.heading(c, text=text + arrow if c == col else text)

    def _export_csv(self):
        try:
            max_tasks = max(0, int(self.max_tasks_var.get()))
        except (tk.TclError, ValueError):
            max_tasks = self.MAX_TASKS

        try:
            filename = filedialog.asksaveasfilename(
                defaultextension=".csv",
                filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
                initialfile=f"low_coverage_skills_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            )
            if not filename:
                return

            rows = self._fetch_rows()
            if self.only_problem_var.get():
                rows = [row for row in rows if row[4] <= max_tasks]

            with open(filename, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(
                    [
                        "Количество заданий",
                        "ID навыка",
                        "Тип задания",
                        "Название навыка",
                        "Приоритет",
                    ]
                )
                for skill_id, task_type, skill_name, priority, task_count in rows:
                    writer.writerow(
                        [
                            task_count,
                            skill_id,
                            task_type if task_type else "-",
                            skill_name,
                            priority if priority else "-",
                        ]
                    )

            messagebox.showinfo("Успех", f"Отчёт экспортирован в:\n{filename}")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка экспорта: {e}")
            import traceback

            traceback.print_exc()

    def _on_skill_double_click(self, event):
        selected_item = self.tree.focus()
        if not selected_item:
            return

        values = self.tree.item(selected_item, "values")
        if not values or len(values) < 4:
            return

        try:
            skill_id = int(values[1])
        except (ValueError, TypeError):
            messagebox.showwarning("Внимание", f"Некорректный ID навыка: {values[1]}")
            return

        TaskListViewWindow(
            self.parent,
            skill_id=skill_id,
            task_type=values[2],
            skill_name=values[3],
        )


# ============================================================================
# ОКНО ПРОСМОТРА ЗАДАНИЙ ПО ТИПУ
# ============================================================================
class TaskListViewWindow:
    """Окно для просмотра всех заданий выбранного типа (task_type)."""

    def __init__(self, parent, skill_id, task_type, skill_name):
        self.parent = parent
        self.skill_id = skill_id  # ID конкретного навыка
        self.task_type = task_type
        self.skill_name = skill_name
        self.filepath = filepath
        self.db_path = os.path.join(filepath, "database.db")
        self.tasks = []

        self.window = Toplevel(parent)
        self.window.title(f"Задания навыка: {skill_name}")
        self.window.geometry("1000x900")
        self.window.transient(parent)
        _safe_grab_set(self.window)

        # Центрируем окно
        self.window.geometry(
            f"+{parent.winfo_screenwidth() // 2 - 450}+{parent.winfo_screenheight() // 2 - 350}"
        )

        self._create_widgets()
        self._load_tasks()

    def _create_widgets(self):
        """Создание виджетов окна."""
        # Заголовок
        header_frame = tk.Frame(self.window, bg="#475569", height=60)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)

        tk.Label(
            header_frame,
            text=f"Навык: {self.skill_name} (ID: {self.skill_id})",
            bg="#475569",
            fg="white",
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left", padx=20, pady=15)

        tk.Label(
            header_frame,
            text=f"Всего заданий: ",
            bg="#475569",
            fg="white",
            font=("Segoe UI", 12),
        ).pack(side="right", padx=(0, 5), pady=15)

        self.count_label = tk.Label(
            header_frame,
            text="0",
            bg="#475569",
            fg="#60a5fa",
            font=("Segoe UI", 12, "bold"),
        )
        self.count_label.pack(side="right", padx=(0, 20), pady=15)

        # Контейнер для списка заданий
        self.container = tk.Frame(self.window, bg="#f8fafc")
        self.container.pack(fill="both", expand=True, padx=10, pady=10)

        # Canvas для прокрутки
        self.canvas = tk.Canvas(self.container, bg="#f8fafc", highlightthickness=0)
        scrollbar = ttk.Scrollbar(
            self.container, orient="vertical", command=self.canvas.yview
        )
        self.scrollable_frame = tk.Frame(self.canvas, bg="#f8fafc")

        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )

        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)

        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        # Привязка колёсика мыши
        def _on_mousewheel(event):
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        self.canvas.bind("<MouseWheel>", _on_mousewheel)
        self.container.bind("<MouseWheel>", _on_mousewheel)

    def _load_tasks(self):
        """Загрузка списка заданий из базы данных."""
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            # Получаем все уникальные task_id для данного skill_id (конкретного навыка)
            c.execute(
                """
                SELECT DISTINCT ts.task_id
                FROM task_skills ts
                WHERE ts.skill_id = ?
                ORDER BY ts.task_id
            """,
                (self.skill_id,),
            )

            self.tasks = [row[0] for row in c.fetchall()]
            conn.close()

            self.count_label.config(text=str(len(self.tasks)))

            if not self.tasks:
                tk.Label(
                    self.scrollable_frame,
                    text="Нет заданий этого типа",
                    bg="#f8fafc",
                    fg="#ef4444",
                    font=("Segoe UI", 14),
                ).pack(pady=50)
                return

            # Отображаем задания
            self._display_tasks()

        except Exception as e:
            tk.Label(
                self.scrollable_frame,
                text=f"Ошибка загрузки данных: {e}",
                bg="#f8fafc",
                fg="#ef4444",
                font=("Segoe UI", 12),
            ).pack(pady=50)
            import traceback

            traceback.print_exc()

    def _display_tasks(self):
        """Отображение списка заданий с изображениями."""
        for widget in self.scrollable_frame.winfo_children():
            widget.destroy()

        # Отображаем в 1 колонку на всю ширину окна
        num_columns = 1

        # Создаём сетку для размещения изображений
        row_num = 0
        col_num = 0

        for idx, task_id in enumerate(self.tasks):
            # Формируем полный путь к файлу
            # task_id уже содержит путь типа "1/1_1.jpg", добавляем только filepath
            task_path = os.path.join(self.filepath, task_id)

            # Создаём фрейм для одного задания
            task_container = tk.Frame(
                self.scrollable_frame,
                bg="white",
                relief="ridge",
                bd=1,
                highlightthickness=1,
                highlightbackground="#e2e8f0",
            )
            task_container.grid(
                row=row_num, column=col_num, padx=5, pady=5, sticky="nsew"
            )

            # Пытаемся загрузить и отобразить изображение
            try:
                if os.path.isfile(task_path):
                    # Открываем изображение
                    img = Image.open(task_path)

                    # Масштабируем изображение до большого размера (на всю ширину окна)
                    max_width = 800
                    max_height = 1000
                    img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)

                    # Конвертируем для Tkinter (указываем master для предотвращения TclError)
                    photo = ImageTk.PhotoImage(img, master=task_container)

                    # Отображаем изображение
                    img_label = tk.Label(
                        task_container,
                        image=photo,
                        bg="white",
                    )
                    img_label.image = (
                        photo  # Сохраняем ссылку для предотвращения сборщика мусора
                    )
                    img_label.pack(padx=5, pady=5)
                else:
                    # Если файл не найден, показываем заглушку
                    tk.Label(
                        task_container,
                        text="❌ Файл не найден",
                        bg="white",
                        fg="#ef4444",
                        font=("Segoe UI", 10),
                    ).pack(padx=10, pady=20)
            except Exception as e:
                error_msg = f"⚠️ {type(e).__name__}\n{str(e)[:30]}"
                tk.Label(
                    task_container,
                    text=error_msg,
                    bg="white",
                    fg="#f59e0b",
                    font=("Segoe UI", 8),
                    justify="center",
                ).pack(padx=10, pady=20)
                print(f"Ошибка загрузки {task_path}: {e}")
                import traceback

                traceback.print_exc()

            # Подпись с названием файла
            tk.Label(
                task_container,
                text=task_id,
                bg="white",
                fg="#334155",
                font=("Segoe UI", 11),
                wraplength=900,
            ).pack(padx=5, pady=(0, 10))

            # Переходим к следующей колонке/строке
            col_num += 1
            if col_num >= num_columns:
                col_num = 0
                row_num += 1

        # Настраиваем веса колонок
        for col in range(num_columns):
            self.scrollable_frame.grid_columnconfigure(col, weight=1)


# ============================================================================
# ПАНЕЛЬ НАВЫКОВ КЛАССА
# ============================================================================
class ClassSkillsPanel:
    """Встраиваемая панель для отображения навыков класса."""

    def __init__(self, parent_frame):
        self.parent = parent_frame
        self.filepath = filepath
        self.db_path = os.path.join(filepath, "database.db")
        self.txt_path = os.path.join(filepath, "ucheniki.txt")
        self.all_students = {}
        self._sort_directions = {}
        self.showing_graphs = False  # Флаг состояния отображения
        self.graph_frame = None  # Контейнер для графиков
        self.tree_frame = None  # Контейнер для таблицы
        self._create_widgets()
        self._load_data()

    def _create_widgets(self):
        """Создание элементов интерфейса."""
        # Заголовок
        header_frame = tk.Frame(self.parent, bg="#475569", height=60)
        header_frame.pack(fill="x")
        header_frame.pack_propagate(False)

        tk.Label(
            header_frame,
            text="Навыки класса",
            bg="#475569",
            fg="white",
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left", padx=20, pady=15)

        # Панель фильтров
        filter_frame = tk.Frame(self.parent, bg="#f1f5f9")
        filter_frame.pack(fill="x", pady=10, padx=10)

        tk.Label(
            filter_frame, text="Класс:", bg="#f1f5f9", font=("Segoe UI", 11)
        ).pack(side="left", padx=5)

        self.class_cb = ttk.Combobox(filter_frame, state="readonly", width=15)
        self.class_cb.pack(side="left", padx=5)
        self.class_cb.bind("<<ComboboxSelected>>", self._on_class_selected)

        ttk.Button(
            filter_frame, text="Обновить", command=self._load_data
        ).pack(side="left", padx=10)

        ttk.Button(
            filter_frame, text="Экспорт CSV", command=self._export_csv
        ).pack(side="left", padx=5)

        # Кнопка для переключения на графики
        self.graph_btn = ttk.Button(
            filter_frame, text="График", command=self._toggle_view
        )
        self.graph_btn.pack(side="left", padx=5)

        # Таблица
        self.tree_frame = tk.Frame(self.parent)
        self.tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

        cols = ("fio", "level", "grade", "mastered", "in_progress", "avg_percent")
        hdrs = ("Фамилия Имя", "Уровень", "Оценка", "Освоено", "В процессе", "Средний процент прогресса")
        widths = (250, 100, 100, 120, 120, 180)

        style = ttk.Style()
        style.configure("ClassSkills.Treeview", rowheight=32, font=("Segoe UI", 11))
        style.configure(
            "ClassSkills.Treeview.Heading", font=("Segoe UI", 11, "bold")
        )

        self.tree = ttk.Treeview(
            self.tree_frame, columns=cols, show="headings", style="ClassSkills.Treeview"
        )

        self._sort_directions = {col: True for col in cols}

        for col, h, w in zip(cols, hdrs, widths):
            self.tree.heading(col, text=h, command=lambda c=col: self._sort_tree(c))
            self.tree.column(col, width=w, anchor="w" if col == "fio" else "center")

        vsb = ttk.Scrollbar(self.tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        # Создаем контейнер для графиков (изначально скрыт)
        self.graph_frame = tk.Frame(self.parent)
        # НЕ pack() - будет показан при нажатии кнопки

        # Итоговая информация
        self.summary_var = StringVar()
        tk.Label(
            self.parent,
            textvariable=self.summary_var,
            bg="white",
            font=("Segoe UI", 11),
            fg="#475569",
        ).pack(pady=5)

    def _load_data(self):
        """Загрузка данных учеников и классов."""
        try:
            # Загружаем список классов из ucheniki.txt
            classes = set()
            self.all_students = {}

            with open(self.txt_path, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 7:
                        class_name = parts[0].strip()
                        last_name = parts[1].strip()
                        first_name = parts[2].strip()
                        middle_name = parts[3].strip()
                        try:
                            student_id = int(parts[6].strip())
                        except (ValueError, IndexError):
                            continue

                        classes.add(class_name)
                        if class_name not in self.all_students:
                            self.all_students[class_name] = []
                        self.all_students[class_name].append(
                            {
                                "id": student_id,
                                "last_name": last_name,
                                "first_name": first_name,
                                "middle_name": middle_name,
                            }
                        )

            # Обновляем combobox с классами
            self.class_cb["values"] = sorted(classes)
            if classes:
                self.class_cb.set(sorted(classes)[0])
                self._on_class_selected()

        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка загрузки данных: {e}")
            import traceback
            traceback.print_exc()

    def _on_class_selected(self, event=None):
        """Обработка выбора класса."""
        selected_class = self.class_cb.get()
        if not selected_class:
            return

        # Очищаем таблицу
        for item in self.tree.get_children():
            self.tree.delete(item)

        students = self.all_students.get(selected_class, [])
        if not students:
            self.summary_var.set("Нет учеников в выбранном классе")
            return

        # Загружаем навыки для каждого ученика
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            table_data = []

            for student in students:
                student_id = student["id"]
                fio = f"{student['last_name']} {student['first_name']}"

                # Получаем навыки, уровень и оценку ученика из БД
                cursor.execute(
                    "SELECT skills, level, avg FROM students WHERE id = ?", (student_id,)
                )
                result = cursor.fetchone()

                if result:
                    skills_json = result[0]
                    level = result[1] if result[1] is not None else 0
                    avg_grade = result[2] if result[2] is not None else 0.0

                    try:
                        skills_data = json.loads(skills_json) if skills_json else {}
                    except (json.JSONDecodeError, TypeError):
                        skills_data = {}
                else:
                    skills_data = {}
                    level = 0
                    avg_grade = 0.0

                # Фильтруем навыки с прогрессом > 0
                active_skills = {
                    skill_id: progress
                    for skill_id, progress in skills_data.items()
                    if progress > 0
                }

                if not active_skills:
                    # Пропускаем учеников без начатых навыков
                    continue

                # Подсчитываем статистику
                mastered = sum(1 for p in active_skills.values() if p >= 0.8)
                in_progress = sum(
                    1 for p in active_skills.values() if 0 < p < 0.8
                )
                avg_percent = (
                    sum(active_skills.values()) / len(active_skills) * 100
                    if active_skills
                    else 0
                )

                table_data.append(
                    {
                        "fio": fio,
                        "level": level,
                        "grade": avg_grade,
                        "mastered": mastered,
                        "in_progress": in_progress,
                        "avg_percent": avg_percent,
                    }
                )

            conn.close()

            # Заполняем таблицу
            for data in table_data:
                self.tree.insert(
                    "",
                    "end",
                    values=(
                        data["fio"],
                        data["level"],
                        f"{data['grade']:.1f}",
                        data["mastered"],
                        data["in_progress"],
                        f"{data['avg_percent']:.1f}%",
                    ),
                )

            # Обновляем итоговую информацию
            total_students = len(table_data)
            self.summary_var.set(f"Всего учеников с начатыми навыками: {total_students}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка загрузки навыков: {e}")
            import traceback
            traceback.print_exc()

    def _sort_tree(self, col):
        """Сортировка таблицы по колонке."""
        self._sort_directions[col] = not self._sort_directions[col]
        reverse = self._sort_directions[col]

        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]

        def sort_key(x):
            val = x[0]
            try:
                val_clean = val.replace("%", "").replace(",", ".")
                return (0, float(val_clean))
            except (ValueError, AttributeError):
                return (1, val.lower())

        items.sort(key=sort_key, reverse=reverse)

        for index, (_, k) in enumerate(items):
            self.tree.move(k, "", index)

        hdrs = {
            "fio": "Фамилия Имя",
            "level": "Уровень",
            "grade": "Оценка",
            "mastered": "Освоено",
            "in_progress": "В процессе",
            "avg_percent": "Средний процент прогресса",
        }
        arrow = " ▼" if reverse else " ▲"
        for c in self._sort_directions:
            base_name = hdrs.get(c, c)
            if c == col:
                self.tree.heading(c, text=base_name + arrow)
            else:
                self.tree.heading(c, text=base_name)

    def _export_csv(self):
        """Экспорт данных в CSV."""
        try:
            from tkinter import filedialog
            import csv

            filename = filedialog.asksaveasfilename(
                defaultextension=".csv",
                filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
                initialfile=f"class_skills_{self.class_cb.get()}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            )

            if not filename:
                return

            with open(filename, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(
                    ["Фамилия Имя", "Уровень", "Оценка", "Освоено", "В процессе", "Средний процент прогресса"]
                )

                for item in self.tree.get_children():
                    values = self.tree.item(item, "values")
                    writer.writerow(values)

            messagebox.showinfo("Успех", f"Данные экспортированы в:\n{filename}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка экспорта: {e}")
            import traceback
            traceback.print_exc()

    def _toggle_view(self):
        """Переключение между таблицей и графиками."""
        if self.showing_graphs:
            # Показать таблицу, скрыть графики
            self.graph_frame.pack_forget()
            self.tree_frame.pack(fill="both", expand=True, padx=10, pady=10)
            self.graph_btn.configure(text="График")
            self.showing_graphs = False
        else:
            # Скрыть таблицу, показать графики
            self.tree_frame.pack_forget()
            self._show_heatmaps()
            self.graph_frame.pack(fill="both", expand=True, padx=10, pady=10)
            self.graph_btn.configure(text="Показать таблицу")
            self.showing_graphs = True

    def _prepare_heatmap_data(self):
        """Подготовка данных для тепловой карты."""
        selected_class = self.class_cb.get()
        if not selected_class:
            return None, None

        students = self.all_students.get(selected_class, [])
        if not students:
            return None, None

        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            # Собираем данные: {student_fio: {skill_id: progress}}
            student_skills = {}
            all_skill_ids = set()

            for student in students:
                student_id = student["id"]
                fio = f"{student['last_name']} {student['first_name']}"

                cursor.execute("SELECT skills FROM students WHERE id = ?", (student_id,))
                result = cursor.fetchone()

                if result and result[0]:
                    try:
                        skills_data = json.loads(result[0])
                        # Фильтруем навыки с прогрессом > 0
                        active_skills = {k: v for k, v in skills_data.items() if v > 0}
                        if active_skills:
                            student_skills[fio] = active_skills
                            all_skill_ids.update(active_skills.keys())
                    except (json.JSONDecodeError, TypeError):
                        continue

            if not student_skills or not all_skill_ids:
                conn.close()
                return None, None

            # Получаем названия навыков
            skill_names = {}
            for skill_id in all_skill_ids:
                cursor.execute("SELECT skill_name FROM skills WHERE skill_id = ?", (skill_id,))
                row = cursor.fetchone()
                skill_names[skill_id] = row[0] if row else f"Навык {skill_id}"

            conn.close()

            return student_skills, skill_names

        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка подготовки данных: {e}")
            import traceback
            traceback.print_exc()
            return None, None

    def _show_heatmaps(self):
        """Отображение столбчатой диаграммы по навыкам."""
        # Очищаем предыдущие графики
        for widget in self.graph_frame.winfo_children():
            widget.destroy()

        # Получаем данные
        student_skills, skill_names = self._prepare_heatmap_data()

        if not student_skills or not skill_names:
            tk.Label(
                self.graph_frame,
                text="Нет данных для отображения графиков.\nВыберите класс с учениками, у которых есть начатые навыки.",
                font=("Segoe UI", 14),
                fg="#666"
            ).pack(pady=50)
            return

        # Создаем Canvas с прокруткой
        canvas = tk.Canvas(self.graph_frame, bg="white")
        scrollbar = ttk.Scrollbar(self.graph_frame, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg="white")

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        # Обработка прокрутки колесом мыши
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind_all("<MouseWheel>", _on_mousewheel)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Строим диаграмму
        try:
            self._create_skills_histogram(scrollable_frame, student_skills, skill_names)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка построения графика: {e}")
            import traceback
            traceback.print_exc()

    def _create_skills_histogram(self, parent, student_skills, skill_names):
        """Создание столбчатой гистограммы по всем навыкам с прогрессом > 0."""
        try:
            # Собираем все навыки с прогрессом > 0
            skills = sorted(skill_names.keys())

            # Вычисляем средний прогресс по каждому навыку
            skill_data = []
            for skill_id in skills:
                total = 0
                count = 0
                for student_data in student_skills.values():
                    if skill_id in student_data and student_data[skill_id] > 0:
                        total += student_data[skill_id]
                        count += 1

                if count > 0:
                    avg_progress = total / count
                    skill_data.append({
                        'id': skill_id,
                        'name': skill_names[skill_id],
                        'progress': avg_progress,
                        'count': count
                    })

            if not skill_data:
                tk.Label(
                    parent,
                    text="Нет навыков с прогрессом > 0",
                    font=("Segoe UI", 14),
                    fg="#666"
                ).pack(pady=50)
                return

            # Создаем график
            fig_height = max(4, len(skill_data) * 0.12)
            fig = Figure(figsize=(10, fig_height), dpi=100)
            ax = fig.add_subplot(111)

            # Данные для графика - только номера навыков
            skill_labels = [f"#{i+1}" for i in range(len(skill_data))]
            progress_values = [s['progress'] * 100 for s in skill_data]

            # Цветовая кодировка по уровню прогресса
            colors = plt.cm.RdYlGn([p / 100 for p in progress_values])

            # Создаем горизонтальную столбчатую диаграмму с более широкими столбцами
            bars = ax.barh(range(len(skill_labels)), progress_values, height=0.8, color=colors, edgecolor='black', linewidth=0.5)

            # Настройка осей
            ax.set_yticks(range(len(skill_labels)))
            ax.set_yticklabels(skill_labels, fontsize=8)
            ax.set_xlabel("Средний прогресс (%)", fontsize=10, weight='bold')
            ax.set_title(f"Прогресс по микронавыкам класса ({len(skill_data)} навыков)",
                        fontsize=12, weight='bold', pad=10)
            ax.set_xlim(0, 100)

            # Добавляем значения на столбцы
            for i, (bar, val, data) in enumerate(zip(bars, progress_values, skill_data)):
                ax.text(val + 1, i, f"{val:.1f}% ({data['count']} уч.)",
                       va='center', fontsize=7, weight='bold')

            # Добавляем сетку
            ax.grid(axis='x', alpha=0.3, linestyle='--')
            ax.set_axisbelow(True)

            # Убираем лишние отступы
            fig.tight_layout(pad=1.0)

            # Встраиваем в tkinter
            frame = tk.LabelFrame(
                parent,
                text=f"📊 Столбчатая диаграмма прогресса по навыкам",
                font=("Segoe UI", 12, "bold"),
                bg="white",
                fg="#2c3e50"
            )
            frame.pack(fill="both", expand=True, padx=10, pady=10)

            canvas_widget = FigureCanvasTkAgg(fig, master=frame)
            canvas_widget.draw()
            canvas_widget.get_tk_widget().pack(fill="both", expand=True, padx=5, pady=5)

            plt.close(fig)

        except Exception as e:
            print(f"Ошибка создания гистограммы: {e}")
            import traceback
            traceback.print_exc()


# ============================================================================
# ГЛАВНОЕ ОКНО (в будущем заменить на класс MainWindow)
# ============================================================================
# ГЛАВНОЕ ОКНО (в будущем заменить на класс MainWindow)
# ============================================================================
# TODO: Рефакторинг - использовать класс MainWindow вместо глобального кода

# Инициализируем CTkFont шрифты (требует Tk root, но ctk.CTk() создаёт его)
# Сначала создаём временный root для инициализации шрифтов

nachalo = ctk.CTk()
nachalo.overrideredirect(True)  # Убираем заголовок окна

# Блокируем интернет при запуске программы (если включен контроль)
block_internet()

# Вычисляем коэффициент масштабирования на основе размера экрана
screen_width = nachalo.winfo_screenwidth()
screen_height = nachalo.winfo_screenheight()

# Базовое разрешение для масштабирования (1920x1080)
BASE_WIDTH = 1920
BASE_HEIGHT = 1080

# Вычисляем коэффициент масштабирования (берем минимум по ширине и высоте)
scale_x = screen_width / BASE_WIDTH
scale_y = screen_height / BASE_HEIGHT
SCALE_FACTOR = min(scale_x, scale_y)

# Ограничиваем коэффициент масштабирования разумными пределами
SCALE_FACTOR = max(0.7, min(SCALE_FACTOR, 1.5))

print(f"Разрешение экрана: {screen_width}x{screen_height}")
print(f"Коэффициент масштабирования: {SCALE_FACTOR:.2f}")

# Настраиваем шрифты matplotlib с учетом масштабирования
configure_matplotlib_fonts()

# Используем шрифты из Theme для кросс-платформенности
large_font = Theme.FONT_NORMAL
nachalo.option_add("*Font", large_font)

try:
    style = ttk.Style()
    # Общий шрифт для всех элементов ttk с масштабированием
    scaled_normal_size = scale_font_size(Theme.BASE_FONT_NORMAL)
    style.configure(".", font=(Theme.FONT_FAMILY_UI, scaled_normal_size))
    # Увеличиваем высоту строк в таблицах, чтобы шрифт влезал
    style.configure("Treeview", font=(Theme.FONT_FAMILY_UI, scaled_normal_size), rowheight=int(30 * SCALE_FACTOR))
    style.configure("Treeview.Heading", font=(Theme.FONT_FAMILY_UI, scaled_normal_size, "bold"))
    style.configure("TCombobox", font=(Theme.FONT_FAMILY_UI, scaled_normal_size))
    style.configure("TButton", font=(Theme.FONT_FAMILY_UI, scaled_normal_size))
    style.configure("TLabel", font=(Theme.FONT_FAMILY_UI, scaled_normal_size))
except Exception:
    pass

show_graph()

window_width = int(screen_width * 0.9)
window_height = int(screen_height * 0.85)
nachalo.geometry(
    f"{window_width}x{window_height}+{int((screen_width - window_width) / 2)}+{int((screen_height - window_height) / 2)}"
)

nachalo.bind("<Button-1>", start_move)
nachalo.bind("<B1-Motion>", on_move)

left_panel_color = "#3a3a3a"
button_hover_color = "#42a5f5"
button_text_color = "#ffffff"
menu_indicator_color = "#0078D4"

left_frame = ctk.CTkFrame(
    master=nachalo,
    fg_color=left_panel_color,
    border_width=0,
)
left_frame.grid(row=0, column=0, sticky="ns", rowspan=2)
left_frame.grid_columnconfigure(0, weight=1)


nachalo.grid_columnconfigure(1, weight=1)
nachalo.grid_rowconfigure(0, weight=1)


# Добавляем логотип над кнопками
try:
    logo_path = filepath + "/logo.png"
    if os.path.exists(logo_path):
        logo_image = Image.open(logo_path)
        # Изменяем размер логотипа (квадратный)
        logo_image = logo_image.resize((200, 200), Image.LANCZOS)
        logo_photo = ImageTk.PhotoImage(logo_image)

        # Контейнер для логотипа и текста
        logo_container = tk.Frame(left_frame, bg=left_panel_color)
        logo_container.pack(side="top", fill="x", pady=(15, 5))

        # Логотип (кликабельный)
        label_logo = tk.Label(
            logo_container,
            image=logo_photo,
            bg=left_panel_color,
            cursor="hand2",
        )
        label_logo.image = logo_photo  # Сохраняем ссылку
        label_logo.pack(pady=(0, 0))

        # Текст под логотипом (ближе к картинке и меньше размер)
        label_text = ctk.CTkLabel(
            logo_container,
            text="Оффлайн ОГЭ",
            bg_color=left_panel_color,
            text_color="#707070",
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=15, weight="bold"),
        )
        label_text.pack(pady=(0, 0))

        # Функция для показа окна "От автора"
        def show_about():
            about_win = tk.Toplevel(nachalo)
            about_win.title("Оффлайн ОГЭ")
            about_win.geometry("600x350")
            about_win.resizable(False, False)
            about_win.configure(bg="white")

            # Центрируем окно
            about_win.update_idletasks()
            x = (about_win.winfo_screenwidth() // 2) - (600 // 2)
            y = (about_win.winfo_screenheight() // 2) - (350 // 2)
            about_win.geometry(f"600x350+{x}+{y}")

            # Название программы сверху
            title_label = tk.Label(
                about_win,
                text="Оффлайн ОГЭ",
                font=("Arial", 20, "bold"),
                bg="white",
                fg="#333333"
            )
            title_label.pack(pady=(20, 10))

            # Описание программы
            desc_label = tk.Label(
                about_win,
                text="Адаптивная система персонализированной\nподготовки к ОГЭ по информатике",
                font=("Arial", 11),
                bg="white",
                fg="#555555",
                justify="center"
            )
            desc_label.pack(pady=(0, 20))

            # Контейнер для логотипа и авторов
            content_frame = tk.Frame(about_win, bg="white")
            content_frame.pack(pady=10, padx=40)

            # Логотип слева
            try:
                logo_img = Image.open(logo_path)
                logo_img = logo_img.resize((120, 120), Image.LANCZOS)
                logo_tk = ImageTk.PhotoImage(logo_img)
                logo_label = tk.Label(content_frame, image=logo_tk, bg="white")
                logo_label.image = logo_tk  # Сохраняем ссылку
                logo_label.pack(side="left", padx=(0, 30))
            except:
                pass

            # Авторы справа
            authors_frame = tk.Frame(content_frame, bg="white")
            authors_frame.pack(side="left", anchor="w")

            tk.Label(
                authors_frame,
                text="Авторы:",
                font=("Arial", 13, "bold"),
                bg="white",
                fg="#333333",
                anchor="w"
            ).pack(anchor="w", pady=(0, 10))

            authors = ["Синицын В.", "Сарычев С.", "Фоломкин А.И."]
            for author in authors:
                tk.Label(
                    authors_frame,
                    text=author,
                    font=("Arial", 12),
                    bg="white",
                    fg="#555555",
                    anchor="w"
                ).pack(anchor="w", pady=3)

            # Кнопка закрытия
            close_btn = tk.Button(
                about_win,
                text="Закрыть",
                command=about_win.destroy,
                bg="#4a90e2",
                fg="white",
                font=("Arial", 11, "bold"),
                relief="flat",
                padx=20,
                pady=5,
                cursor="hand2"
            )
            close_btn.pack(pady=(20, 20))

        # Привязываем клик к логотипу
        label_logo.bind("<Button-1>", lambda e: show_about())
    else:
        # Если файл не найден, показываем текст
        label_title = ctk.CTkLabel(
            left_frame,
            text="Offline OGE",
            bg_color=left_panel_color,
            text_color="#333333",
            height=60,
            font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=20, weight="bold"),
        )
        label_title.pack(side="top", fill="x")
except Exception as e:
    # В случае ошибки показываем текст
    label_title = ctk.CTkLabel(
        left_frame,
        text="Offline OGE",
        bg_color=left_panel_color,
        text_color="#333333",
        height=60,
        font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=20, weight="bold"),
    )
    label_title.pack(side="top", fill="x")

# Масштабируемая высота кнопок
button_height = int(55 * SCALE_FACTOR)

button_names = [
    "Тестирование									",
    "Статистика									  ",
    "Пользователи									",
    "Задания для тестов							",
    "Проверка времени						 ",
    "Пересчёт уровня заданий				",
    "Администратор							  ",
    "Выход",
]  # Пример списка с названиями кнопок

# 1. tren() Тестирование
# 2. StatisticsHubWindow(nachalo) Статистика класса
# 3. edit_students_table() Пользователи
# 4. edit_answers() Задания для тестов
# 5. user_prov() Проверка времени
# 6. izm_ur() Пересчёт уровня заданий
# 7. stat25() Администратор
# 8. Выход отдельно.


def on_button_click(number):
    if number == 2:
        # Открываем Центр статистики
        StatisticsHubWindow(nachalo)
    elif number == 3:
        edit_students_table()
    elif number == 1:
        tren()
    elif number == 4:
        edit_answers()
    elif number == 5:
        user_prov()
    elif number == 7:
        stat25()
    elif number == 6:
        izm_ur()


def close_window():
    try:
        # Снимаем блокировку интернета перед выходом
        unblock_internet()

        # Удаляем файл проверки запуска
        if os.path.exists("started.txt"):
            os.remove("started.txt")

        # Записываем лог
        utils.filelog("Файл проверки на запуск нескольких копий удалён")
        utils.filelog("Выход из программы")
    except Exception as e:
        print(f"Ошибка при удалении файла: {e}")

    # Уничтожаем главное окно (для порядка)
    nachalo.destroy()

    # Жёсткое завершение процесса (убивает все фоновые потоки мгновенно)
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
                nachalo.after(180, lambda: ind.configure(bg=left_panel_color)),
            ),
            font=ctk.CTkFont(
                family=Theme.FONT_FAMILY_UI,
                size=scale_font_size(16),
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
                size=scale_font_size(16),
                weight="bold",
            ),
        )
        button.pack(side="left", fill="both", expand=True, padx=(0, 15))

# Добавляем название организации в самый низ левой панели
def load_organization_name():
    """Загрузка названия организации из БД."""
    try:
        db_path = os.path.join(filepath, "database.db")
        if os.path.exists(db_path):
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM settings WHERE key = 'organization_name'")
            result = cursor.fetchone()
            conn.close()
            return result[0] if result else ""
        return ""
    except:
        return ""

org_name = load_organization_name()
if org_name:
    org_label = ctk.CTkLabel(
        left_frame,
        text=org_name,
        bg_color=left_panel_color,
        text_color="#666666",
        font=ctk.CTkFont(family=Theme.FONT_FAMILY_UI, size=scale_font_size(9)),
        wraplength=int(250 * SCALE_FACTOR)
    )
    org_label.pack(side="bottom", padx=10, pady=10)


def process_statistics(start_date_str, end_date_str):
    try:
        start_date = datetime.strptime(start_date_str, "%Y-%m-%d")
        end_date = datetime.strptime(end_date_str, "%Y-%m-%d")
    except ValueError as e:
        print(f"Ошибка: {e}. Проверьте, что введенные даты имеют формат 'ГГГГ-ММ-ДД'.")
        return  # или return None

    tasks_results = {}

    with open(filepath + "/variant/statistic.txt", "r", encoding="cp1251") as file:
        for line in file:
            parts = line.strip().split("|")

            try:
                date_str = parts[2]  # Проверяемая дата
                date = datetime.strptime(date_str, "%Y-%m-%d")
            except ValueError as e:
                # Сюда попадем если строка даты неправильная, в этом случае мы просто пропускаем эту строку
                print(f"Ошибка в данных: {e}")
                continue

            if start_date <= date <= end_date:
                for i in range(7, 17):
                    task = parts[i]
                    response_index = i + 19  # Соответствует вашему смещению для ответов
                    try:
                        response = int(parts[response_index])
                    except ValueError as e:
                        # Ошибка конвертации значения ответа в целое число, пропускаем данную итерацию
                        print(f"Ошибка в данных ответа: {e}")
                        continue

                    # Проверяем, есть ли уже запись для задания
                    if task not in tasks_results:
                        tasks_results[task] = [0, 0]

                    if response in [0, 1]:
                        tasks_results[task][response] += 1
                    else:
                        # Если ответ не 0 и не 1, что-то пошло не так,
                        # возможно, стоит добавить здесь логику обработки такой ситуации
                        # print(f"Некорректное значение ответа: {response}")
                        pass

    tasks_summary = []
    for task, results in tasks_results.items():
        tasks_summary.append(f"{task}: 0 - {results[0]}, 1 - {results[1]}")

    return ";".join(tasks_summary) if tasks_summary else None


def stat25():
    class PasswordDialog:
        def __init__(self, parent):
            self.parent = parent
            self.result = None

            self.top = tk.Toplevel(parent)
            self.top.title("Введите пароль")
            self.top.geometry("300x150")
            self.top.resizable(False, False)
            self.top.protocol("WM_DELETE_WINDOW", self.cancel)

            # Центрируем окно пароля
            self.top.geometry(
                f"+{parent.winfo_screenwidth() // 2 - 150}+{parent.winfo_screenheight() // 2 - 75}"
            )

            # Сначала показываем окно, потом делаем grab_set()
            self.top.update_idletasks()
            _safe_grab_set(self.top)
            self.top.focus_set()

            # Добавляем элементы интерфейса
            ttk.Label(self.top, text="Введите пароль для доступа:").pack(pady=10)

            self.password_entry = ttk.Entry(self.top, show="*")
            self.password_entry.pack(pady=5, padx=20, fill=tk.X)
            self.password_entry.bind("<Return>", self.check_password)

            # Исправление для ввода кириллицы на Linux
            if Theme.IS_LINUX:

                def _on_key_press(event):
                    utils.filelog(
                        f"Key press char (PasswordDialog): {event.char!r} | Keycode: {event.keycode} | Keysym: {event.keysym!r}"
                    )
                    char_to_insert = None

                    if event.char and event.char.isprintable():
                        char_to_insert = event.char
                    elif event.keysym in CYRILLIC_KEYSYM_TO_CHAR:
                        char_to_insert = CYRILLIC_KEYSYM_TO_CHAR[event.keysym]

                    if char_to_insert:
                        event.widget.insert(tk.INSERT, char_to_insert)
                        return "break"

                self.password_entry.bind("<KeyPress>", _on_key_press)

            btn_frame = ttk.Frame(self.top)
            btn_frame.pack(pady=10)

            ttk.Button(btn_frame, text="Войти", command=self.check_password).pack(
                side=tk.LEFT, padx=5
            )
            ttk.Button(btn_frame, text="Отмена", command=self.cancel).pack(
                side=tk.LEFT, padx=5
            )

            # Ждем, пока окно не закроется
            self.parent.wait_window(self.top)

        def check_password(self, event=None):
            if self.password_entry.get() == "oCG9NA":
                self.result = True
                self.top.destroy()
            else:
                messagebox.showerror("Ошибка", "Неверный пароль")
                self.password_entry.delete(0, tk.END)
                self.password_entry.focus_set()

        def cancel(self):
            self.result = False
            self.top.destroy()

    class RecordEditor:
        def __init__(self, root):
            self.root = root
            self.root.title("Редактор записей")
            _maximize_window(self.root)

            self.filepath = open("set.txt").read().strip()

            self.filename = self.filepath + "/variant/statistic.txt"
            self.records = []
            self.current_record_index = -1
            self.edited = False
            self.delimiter = "|"

            self.computer_colors = [
                "#FFE6E6",
                "#E6F3FF",
                "#E6FFE6",
                "#FFF9E6",
                "#F0E6FF",
                "#FFE6F5",
                "#E6FFFF",
                "#FFE6CC",
                "#F5F5DC",
                "#E6E6FA",
                "#FFE4E1",
                "#E0FFE0",
            ]
            self.computer_tags = {}

            self.create_widgets()
            self.load_records()
            self.configure_computer_tags()
            self.update_display()

        def detect_encoding(self, filename):
            with open(filename, "rb") as f:
                rawdata = f.read(1024)
            return chardet.detect(rawdata)["encoding"]

        def load_records(self):
            self.records = []
            if os.path.exists(self.filename):
                try:
                    encoding = self.detect_encoding(self.filename)
                    with open(self.filename, "r", encoding=encoding) as f:
                        for line in f:
                            record = [
                                field.strip()
                                for field in line.strip().split(self.delimiter)
                            ]
                            if record:
                                self.records.append(record)
                except Exception as e:
                    messagebox.showerror(
                        "Ошибка", f"Не удалось загрузить файл: {str(e)}"
                    )
            else:
                messagebox.showwarning(
                    "Файл не найден",
                    f"Файл {self.filename} не найден. Будет создан новый при сохранении.",
                )

        def configure_computer_tags(self):
            """Настраивает теги для каждого уникального имени компьютера"""
            computer_names = set()
            for record in self.records:
                if len(record) > 49:  # Поле 50 = индекс 49
                    comp_name = record[49].strip()
                    if comp_name:
                        computer_names.add(comp_name)

            # Назначаем цвет каждому компьютеру
            for idx, comp_name in enumerate(sorted(computer_names)):
                tag_name = f"comp_{idx}"
                color = self.computer_colors[idx % len(self.computer_colors)]
                self.tree.tag_configure(tag_name, background=color)
                self.computer_tags[comp_name] = tag_name

        def toggle_block(self):
            if self.current_record_index == -1:
                return

            record = self.records[self.current_record_index]
            if record[0].startswith("#"):
                record[0] = record[0].lstrip("#")  # Разблокировать
                messagebox.showinfo("Инфо", "Запись разблокирована")
            else:
                record[0] = "#" + record[0]  # Заблокировать
                messagebox.showinfo(
                    "Инфо", "Запись заблокирована (не учитывается в статистике)"
                )

            self.edited = True
            self.save_btn.config(state=tk.NORMAL)  # Активируем кнопку сохранения
            self.update_display()

        def create_widgets(self):
            # ============ ОСНОВНОЙ КОНТЕЙНЕР: САЙДБАР | КОНТЕНТ ============
            main_paned = tk.PanedWindow(
                self.root, orient=tk.HORIZONTAL, sashwidth=3, bg="#e5e7eb"
            )
            main_paned.pack(fill=tk.BOTH, expand=True)

            # ============ САЙДБАР ============
            sidebar = ctk.CTkFrame(
                main_paned, fg_color="#3a3a3a", border_width=0, width=260
            )
            main_paned.add(sidebar, minsize=230)
            sidebar.pack_propagate(False)

            # Заголовок сайдбара
            ctk.CTkLabel(
                sidebar,
                text="Администратор",
                bg_color="#3a3a3a",
                text_color="#ffffff",
                height=60,
                font=ctk.CTkFont(
                    family=Theme.FONT_FAMILY_UI, size=20, weight="bold"
                ),
            ).pack(side="top", fill="x", pady=(20, 10))

            # --- Кэши/состояние навигации ---
            self._nav_indicators = {}  # name -> tk.Frame (синяя полоска)
            self._nav_buttons = {}     # name -> ctk.CTkButton
            self._active_section = None
            self._other_view = None    # frame для не-Записей

            # --- Хелперы построения сайдбара ---
            def add_section_label(text):
                tk.Label(
                    sidebar,
                    text=text.upper(),
                    bg="#3a3a3a",
                    fg="#9ca3af",
                    font=(Theme.FONT_FAMILY_UI, 9, "bold"),
                    anchor="w",
                ).pack(fill="x", padx=18, pady=(15, 5))

            def add_nav_button(name, text, command, opens_window=False):
                btn_container = tk.Frame(sidebar, bg="#3a3a3a", height=46)
                btn_container.pack(fill="x")
                btn_container.pack_propagate(False)
                # Полоска-индикатор слева (синяя у активного раздела)
                indicator = tk.Frame(btn_container, bg="#3a3a3a", width=4)
                indicator.pack(side="left", fill="y")
                self._nav_indicators[name] = indicator
                btn = ctk.CTkButton(
                    btn_container,
                    text=text + ("  ↗" if opens_window else ""),
                    fg_color="#3a3a3a",
                    hover_color="#42a5f5",
                    text_color="#ffffff",
                    height=46,
                    corner_radius=0,
                    anchor="w",
                    font=ctk.CTkFont(
                        family=Theme.FONT_FAMILY_UI, size=15
                    ),
                    command=command,
                )
                btn.pack(side="left", fill="both", expand=True, padx=(8, 0))
                self._nav_buttons[name] = btn

            # --- Основные ---
            add_section_label("Основные")
            add_nav_button("records", "Записи", self._show_records_view)

            # --- Навыки ---
            add_section_label("Навыки")
            add_nav_button(
                "skills", "Навыки ученика", self._show_skills_panel_view
            )
            add_nav_button(
                "skills_report", "Отчёт навыков", self._show_skills_usage_view
            )
            add_nav_button(
                "problem_skills",
                "Проблемные навыки",
                self._show_low_coverage_view,
            )

            # --- Аналитика ---
            add_section_label("Аналитика")
            add_nav_button("dynamics", "Динамика", self._show_dynamics_view)
            add_nav_button(
                "analytics", "Аналитика навыков", self._show_analytics_view
            )
            add_nav_button(
                "class_history", "История класса", self._show_class_history_view
            )
            add_nav_button(
                "student_history",
                "История ученика",
                self._show_student_history_view,
            )

            # --- Прочее ---
            add_section_label("Прочее")
            add_nav_button(
                "messages", "Переписка", self._show_correspondence_view
            )
            add_nav_button(
                "skill_labeler",
                "Редактор навыков",
                navikis,
                opens_window=True,
            )
            add_nav_button(
                "settings",
                "Настройка",
                self._open_settings,
                opens_window=True,
            )

            # --- Выход: тот же стиль, сразу под остальными пунктами ---
            add_nav_button("exit", "Выход", self.exit_app)
            self.exit_btn = self._nav_buttons["exit"]

            # ============ ПРАВАЯ ПАНЕЛЬ КОНТЕНТА ============
            self.content_container = tk.Frame(main_paned, bg="#f8fafc")
            main_paned.add(self.content_container)

            # ============ РАБОЧЕЕ ПРОСТРАНСТВО «ЗАПИСИ» ============
            # Создаётся один раз; pack/forget при переключении разделов сайдбара
            self.records_workspace = tk.Frame(
                self.content_container, bg="#f8fafc"
            )

            # --- Панель действий над записью (компактная, над редактором) ---
            action_bar = tk.Frame(
                self.records_workspace, bg="#ffffff", bd=0, highlightthickness=0
            )
            action_bar.pack(fill="x", padx=5, pady=(5, 0))

            # Save - акцентная кнопка (основное действие); остальные нейтральные.
            self.save_btn = tk.Button(
                action_bar,
                text="💾 Сохранить  (Ctrl+S)",
                command=self.save_to_file,
                state=tk.DISABLED,
                bg="#2563eb",
                fg="white",
                activebackground="#1d4ed8",
                activeforeground="white",
                disabledforeground="#cbd5e1",
                relief="flat",
                bd=0,
                cursor="hand2",
                padx=14,
                pady=6,
                font=(Theme.FONT_FAMILY_UI, 10, "bold"),
            )
            self.save_btn.pack(side="left", padx=(2, 6), pady=4)

            self.delete_btn = tk.Button(
                action_bar,
                text="🗑 Удалить",
                command=self.delete_record,
                state=tk.DISABLED,
                bg="#f3f4f6",
                fg="#374151",
                activebackground="#e5e7eb",
                disabledforeground="#9ca3af",
                relief="flat",
                bd=0,
                cursor="hand2",
                padx=12,
                pady=6,
                font=(Theme.FONT_FAMILY_UI, 10),
            )
            self.delete_btn.pack(side="left", padx=4, pady=4)

            self.block_btn = tk.Button(
                action_bar,
                text="⚠ Подозрительная",
                command=self.toggle_block,
                state=tk.DISABLED,
                bg="#f3f4f6",
                fg="#374151",
                activebackground="#e5e7eb",
                disabledforeground="#9ca3af",
                relief="flat",
                bd=0,
                cursor="hand2",
                padx=12,
                pady=6,
                font=(Theme.FONT_FAMILY_UI, 10),
            )
            self.block_btn.pack(side="left", padx=4, pady=4)

            self.cancel_btn = tk.Button(
                action_bar,
                text="↶ Отмена",
                command=self.cancel_changes,
                state=tk.DISABLED,
                bg="#f3f4f6",
                fg="#374151",
                activebackground="#e5e7eb",
                disabledforeground="#9ca3af",
                relief="flat",
                bd=0,
                cursor="hand2",
                padx=12,
                pady=6,
                font=(Theme.FONT_FAMILY_UI, 10),
            )
            self.cancel_btn.pack(side="left", padx=4, pady=4)

            # Подсказка по хоткеям справа
            tk.Label(
                action_bar,
                text="Ctrl+S — сохранить · Ctrl+F — фильтр · F5 — обновить",
                bg="#ffffff",
                fg="#9ca3af",
                font=(Theme.FONT_FAMILY_UI, 9),
            ).pack(side="right", padx=8)

            # Панель фильтрации - компактная
            filter_frame = ttk.LabelFrame(
                self.records_workspace, text="Фильтр по ученику"
            )
            filter_frame.pack(fill=tk.X, padx=5, pady=5)

            ttk.Label(filter_frame, text="Фамилия:").grid(
                row=0, column=0, padx=5, pady=2
            )
            self.last_name_filter = ttk.Entry(filter_frame)
            self.last_name_filter.grid(row=0, column=1, padx=5, pady=2)

            ttk.Label(filter_frame, text="Имя:").grid(row=0, column=2, padx=5, pady=2)
            self.first_name_filter = ttk.Entry(filter_frame)
            self.first_name_filter.grid(row=0, column=3, padx=5, pady=2)

            ttk.Label(filter_frame, text="Класс:").grid(row=0, column=4, padx=5, pady=2)
            self.class_filter = ttk.Entry(filter_frame)
            self.class_filter.grid(row=0, column=5, padx=5, pady=2)

            filter_btn = ttk.Button(
                filter_frame, text="Применить фильтр", command=self.apply_filter
            )
            filter_btn.grid(row=0, column=6, padx=5, pady=2)

            clear_filter_btn = ttk.Button(
                filter_frame, text="Сбросить фильтр", command=self.clear_filter
            )
            clear_filter_btn.grid(row=0, column=7, padx=5, pady=2)

            # Список записей с горизонтальной прокруткой
            list_frame = ttk.Frame(self.records_workspace)
            list_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

            # Создаем Treeview с основными колонками
            self.tree = ttk.Treeview(
                list_frame,
                columns=(
                    "variant",
                    "time",
                    "date",
                    "class",
                    "last_name",
                    "first_name",
                    "total",
                    "grade",
                ),
                selectmode="browse",
            )

            # Настраиваем заголовки колонок
            columns_info = [
                ("variant", "Вариант", 80),
                ("time", "Время", 80),
                ("date", "Дата", 100),
                ("class", "Класс", 80),
                ("last_name", "Фамилия", 120),
                ("first_name", "Имя", 120),
                ("total", "Баллы", 60),
                ("grade", "Оценка", 60),
            ]

            for col_id, col_text, width in columns_info:
                self.tree.heading(col_id, text=col_text)
                self.tree.column(col_id, width=width, anchor=tk.CENTER)

            self.tree.heading("#0", text="№")
            self.tree.column("#0", width=50, anchor=tk.CENTER)

            # Добавляем прокрутки
            vsb = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
            hsb = ttk.Scrollbar(
                list_frame, orient="horizontal", command=self.tree.xview
            )
            self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

            self.tree.grid(row=0, column=0, sticky="nsew")
            vsb.grid(row=0, column=1, sticky="ns")
            hsb.grid(row=1, column=0, sticky="ew")

            list_frame.grid_rowconfigure(0, weight=1)
            list_frame.grid_columnconfigure(0, weight=1)

            self.tree.bind("<<TreeviewSelect>>", self.on_record_select)

            # Панель редактирования с прокруткой
            edit_frame = ttk.LabelFrame(
                self.records_workspace,
                text="Редактирование записи (все 58 полей)",
            )
            edit_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

            # Создаем Canvas и две Scrollbar для прокрутки
            canvas = tk.Canvas(edit_frame, borderwidth=0)
            v_scroll = ttk.Scrollbar(
                edit_frame, orient="vertical", command=canvas.yview
            )
            h_scroll = ttk.Scrollbar(
                edit_frame, orient="horizontal", command=canvas.xview
            )
            canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

            v_scroll.pack(side="right", fill="y")
            h_scroll.pack(side="bottom", fill="x")
            canvas.pack(side="left", fill="both", expand=True)

            # Создаем фрейм внутри Canvas для полей редактирования
            self.inner_edit_frame = ttk.Frame(canvas)
            canvas.create_window((0, 0), window=self.inner_edit_frame, anchor="nw")

            # Привязываем изменение размера внутреннего фрейма к прокрутке
            self.inner_edit_frame.bind(
                "<Configure>",
                lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
            )

            self.field_labels = []
            self.field_entries = []

            # Описания полей для подписей
            field_descriptions = [
                "1. Номер варианта",
                "2. Время записи (ЧЧ:ММ)",
                "3. Дата записи (ГГГГ-ММ-ДД)",
                "4. Класс",
                "5. Фамилия",
                "6. Имя",
                "7. Отчество",
                "8. Файл задания 1",
                "9. Файл задания 2",
                "10. Файл задания 3",
                "11. Файл задания 4",
                "12. Файл задания 5",
                "13. Файл задания 6",
                "14. Файл задания 7",
                "15. Файл задания 8",
                "16. Файл задания 9",
                "17. Файл задания 10",
                "18. Ответ на задание 1",
                "19. Ответ на задание 2",
                "20. Ответ на задание 3",
                "21. Ответ на задание 4",
                "22. Ответ на задание 5",
                "23. Ответ на задание 6",
                "24. Ответ на задание 7",
                "25. Ответ на задание 8",
                "26. Ответ на задание 9",
                "27. Ответ на задание 10",
                "28. Балл за задание 1",
                "29. Балл за задание 2",
                "30. Балл за задание 3",
                "31. Балл за задание 4",
                "32. Балл за задание 5",
                "33. Балл за задание 6",
                "34. Балл за задание 7",
                "35. Балл за задание 8",
                "36. Балл за задание 9",
                "37. Балл за задание 10",
                "38. Всего баллов",
                "39. Время задания 1",
                "40. Время задания 2",
                "41. Время задания 3",
                "42. Время задания 4",
                "43. Время задания 5",
                "44. Время задания 6",
                "45. Время задания 7",
                "46. Время задания 8",
                "47. Время задания 9",
                "48. Время задания 10",
                "49. Оценка",
                "50. Имя компьютера",
                "51. Подсказки",
                "52. Пустое поле 3",
                "53. Пустое поле 4",
                "54. Пустое поле 5",
                "55. Пустое поле 6",
                "56. Пустое поле 7",
                "57. Пустое поле 8",
                "58. Пустое поле 9",
            ]

            # Создаем поля для редактирования (все 58 полей)
            for i in range(58):
                # Создаем фрейм для каждого поля
                field_frame = ttk.Frame(self.inner_edit_frame)
                field_frame.grid(row=i // 3, column=i % 3, padx=5, pady=2, sticky="we")

                lbl = ttk.Label(field_frame, text=field_descriptions[i], width=25)
                lbl.pack(side=tk.LEFT, padx=2)

                ent = ttk.Entry(field_frame, width=30)
                ent.pack(side=tk.LEFT, fill=tk.X, expand=True)

                # Добавляем обработчик двойного клика для полей с файлами заданий (индексы 7-16)
                if 7 <= i <= 16:
                    ent.bind(
                        "<Double-Button-1>",
                        lambda e, idx=i: self.show_image_for_task(idx),
                    )

                self.field_labels.append(lbl)
                self.field_entries.append(ent)

            # Фрейм для просмотра изображений - компактный
            self.current_image = None
            self.current_image_path = None  # Путь к текущему изображению

            image_frame = ttk.LabelFrame(
                self.records_workspace,
                text="🖼 Просмотр задания",
                height=300,
            )
            image_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=3)
            image_frame.pack_propagate(False)

            # Левая панель с кнопкой отправки
            left_toolbar = ttk.Frame(image_frame, width=200)
            left_toolbar.pack(side=tk.LEFT, fill=tk.Y, padx=5, pady=5)
            left_toolbar.pack_propagate(False)

            self.send_image_btn = ttk.Button(
                left_toolbar,
                text="📤 Отправить\nизображение\nученику",
                command=self._send_current_image_to_student,
                state=tk.DISABLED
            )
            self.send_image_btn.pack(side=tk.TOP, padx=5, pady=5, fill=tk.X)

            # Canvas для изображения с прокруткой
            self.image_canvas = tk.Canvas(image_frame, bg="gray95")
            image_scrollbar_v = ttk.Scrollbar(
                image_frame, orient=tk.VERTICAL, command=self.image_canvas.yview
            )
            image_scrollbar_h = ttk.Scrollbar(
                image_frame, orient=tk.HORIZONTAL, command=self.image_canvas.xview
            )

            self.image_canvas.configure(
                yscrollcommand=image_scrollbar_v.set,
                xscrollcommand=image_scrollbar_h.set,
            )
            image_scrollbar_v.pack(side=tk.RIGHT, fill=tk.Y)
            image_scrollbar_h.pack(side=tk.BOTTOM, fill=tk.X)
            self.image_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

            # Метка для изображения
            self.image_label = tk.Label(
                self.image_canvas,
                bg="gray95",
                text="Двойной клик на поле задания → просмотр изображения",
                fg="gray60",
                font=("Arial", 10),
            )
            self.image_label_window = self.image_canvas.create_window(
                0, 0, window=self.image_label, anchor="nw"
            )

            def configure_image_scroll(event):
                self.image_canvas.configure(scrollregion=self.image_canvas.bbox("all"))

            self.image_label.bind("<Configure>", configure_image_scroll)

            # ============ ХОТКЕИ ============
            def _hk_save(event=None):
                if str(self.save_btn.cget("state")) == tk.NORMAL:
                    self.save_to_file()
                return "break"

            def _hk_focus_filter(event=None):
                try:
                    self.last_name_filter.focus_set()
                except Exception:
                    pass
                return "break"

            def _hk_refresh(event=None):
                try:
                    self.load_records()
                    self.update_display()
                except Exception as e:
                    utils.filelog(f"F5 refresh error: {e}")
                return "break"

            self.root.bind_all("<Control-s>", _hk_save)
            self.root.bind_all("<Control-S>", _hk_save)
            self.root.bind_all("<Control-f>", _hk_focus_filter)
            self.root.bind_all("<Control-F>", _hk_focus_filter)
            self.root.bind_all("<F5>", _hk_refresh)

            # Обработка закрытия окна
            self.root.protocol("WM_DELETE_WINDOW", self.exit_app)

            # Показываем рабочее пространство «Записи» по умолчанию
            self._show_records_view()

        # ====================================================================
        # ПЕРЕКЛЮЧЕНИЕ РАЗДЕЛОВ САЙДБАРА (контент сменяется внутри окна)
        # ====================================================================
        def _set_active_section(self, name):
            """Подсветить активный пункт сайдбара только полоской слева.

            Ни фон, ни цвет текста кнопок не меняются — единственный
            визуальный индикатор активности это синяя полоска у левого края.
            """
            self._active_section = name
            for n, indicator in self._nav_indicators.items():
                try:
                    indicator.configure(bg="#3b82f6" if n == name else "white")
                except Exception:
                    pass

        def _hide_records_workspace(self):
            """Скрыть «Записи» (без уничтожения, чтобы сохранить состояние)."""
            try:
                if self.records_workspace.winfo_manager():
                    self.records_workspace.pack_forget()
            except Exception:
                pass

        def _destroy_other_view(self):
            """Уничтожить текущий встроенный раздел (не-Записи)."""
            if self._other_view is not None:
                try:
                    if self._other_view.winfo_exists():
                        self._other_view.destroy()
                except Exception:
                    pass
                self._other_view = None

        def _make_other_view_container(self):
            """Создать чистый контейнер для встраивания раздела."""
            self._destroy_other_view()
            self._hide_records_workspace()
            self._other_view = tk.Frame(self.content_container, bg="white")
            self._other_view.pack(fill=tk.BOTH, expand=True)
            return self._other_view

        def _show_records_view(self):
            """Вернуться к рабочему пространству «Записи»."""
            self._destroy_other_view()
            try:
                self.records_workspace.pack(fill=tk.BOTH, expand=True)
            except Exception:
                pass
            self._set_active_section("records")

        def _show_skills_panel_view(self):
            container = self._make_other_view_container()
            try:
                SkillsPanel(container)
            except Exception as e:
                self._show_view_error(container, "Навыки ученика", e)
            self._set_active_section("skills")

        def _show_skills_usage_view(self):
            container = self._make_other_view_container()
            try:
                SkillsUsageReportPanel(container)
            except Exception as e:
                self._show_view_error(container, "Отчёт навыков", e)
            self._set_active_section("skills_report")

        def _show_low_coverage_view(self):
            container = self._make_other_view_container()
            try:
                LowCoverageSkillsReportPanel(container)
            except Exception as e:
                self._show_view_error(container, "Проблемные навыки", e)
            self._set_active_section("problem_skills")

        def _show_dynamics_view(self):
            container = self._make_other_view_container()
            try:
                SkillDynamicsWindow(parent_frame=container)
            except Exception as e:
                self._show_view_error(container, "Динамика навыков", e)
            self._set_active_section("dynamics")

        def _show_analytics_view(self):
            container = self._make_other_view_container()
            try:
                SkillAnalyticsWindow(parent_frame=container)
            except Exception as e:
                self._show_view_error(container, "Аналитика навыков", e)
            self._set_active_section("analytics")

        def _show_class_history_view(self):
            """История навыков класса с встраиваемым выбором класса."""
            container = self._make_other_view_container()
            self._set_active_section("class_history")
            classes = utils.get_classes_from_statistic()
            if not classes:
                self._show_view_message(
                    container,
                    "История навыков класса",
                    "Нет данных о классах в statistic.txt.",
                )
                return

            picker = tk.Frame(container, bg="white")
            picker.pack(fill="x", padx=20, pady=20)
            tk.Label(
                picker,
                text="Выберите класс:",
                bg="white",
                font=(Theme.FONT_FAMILY_UI, 12, "bold"),
            ).pack(side="left", padx=(0, 10))
            class_var = tk.StringVar(value=classes[0])
            class_cb = ttk.Combobox(
                picker,
                textvariable=class_var,
                values=classes,
                state="readonly",
                width=12,
            )
            class_cb.pack(side="left")

            history_holder = tk.Frame(container, bg="white")
            history_holder.pack(fill="both", expand=True)

            def _load(*_):
                for w in history_holder.winfo_children():
                    w.destroy()
                inner = tk.Frame(history_holder, bg="white")
                inner.pack(fill="both", expand=True)
                try:
                    ClassSkillHistoryWindow(
                        parent_frame=inner, class_name=class_var.get()
                    )
                except Exception as e:
                    self._show_view_error(inner, "История класса", e)

            ttk.Button(picker, text="Показать", command=_load).pack(
                side="left", padx=10
            )
            _load()

        def _show_student_history_view(self):
            """История навыков ученика с встраиваемым выбором ученика."""
            container = self._make_other_view_container()
            self._set_active_section("student_history")

            picker = tk.Frame(container, bg="white")
            picker.pack(fill="x", padx=20, pady=20)
            tk.Label(
                picker,
                text="Класс:",
                bg="white",
                font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            ).pack(side="left", padx=(0, 6))
            class_var = tk.StringVar()
            class_cb = ttk.Combobox(
                picker, textvariable=class_var, state="readonly", width=10
            )
            class_cb.pack(side="left", padx=(0, 12))

            tk.Label(
                picker,
                text="Ученик:",
                bg="white",
                font=(Theme.FONT_FAMILY_UI, 11, "bold"),
            ).pack(side="left", padx=(0, 6))
            student_var = tk.StringVar()
            student_cb = ttk.Combobox(
                picker, textvariable=student_var, state="readonly", width=40
            )
            student_cb.pack(side="left")

            holder = tk.Frame(container, bg="white")
            holder.pack(fill="both", expand=True)

            # Грузим список учеников из ucheniki.txt
            students_by_class = {}  # class -> list of (display, sid, lname, fname, och)
            ucheniki_path = filepath + "/ucheniki.txt"
            try:
                if os.path.exists(ucheniki_path):
                    with open(ucheniki_path, "r", encoding="cp1251") as f:
                        for line in f:
                            parts = line.strip().split("\t")
                            if len(parts) >= 7:
                                cls = parts[0].strip()
                                lname = parts[1].strip()
                                fname = parts[2].strip()
                                och = parts[3].strip()
                                try:
                                    sid = int(parts[6])
                                except ValueError:
                                    continue
                                disp = f"{lname} {fname} {och}".strip()
                                students_by_class.setdefault(cls, []).append(
                                    (disp, sid, lname, fname, och)
                                )
            except Exception as e:
                utils.filelog(f"Student history loader: {e}")

            classes = sorted(students_by_class.keys())
            class_cb["values"] = classes

            def _on_class_change(*_):
                cls = class_var.get()
                items = students_by_class.get(cls, [])
                student_cb["values"] = [it[0] for it in items]
                if items:
                    student_var.set(items[0][0])

            def _load(*_):
                for w in holder.winfo_children():
                    w.destroy()
                cls = class_var.get()
                disp = student_var.get()
                items = students_by_class.get(cls, [])
                match = next((it for it in items if it[0] == disp), None)
                if not match:
                    self._show_view_message(
                        holder,
                        "История ученика",
                        "Выберите класс и ученика, затем нажмите «Показать».",
                    )
                    return
                _disp, sid, lname, fname, och = match
                inner = tk.Frame(holder, bg="white")
                inner.pack(fill="both", expand=True)
                try:
                    StudentSkillHistoryWindow(
                        parent_frame=inner,
                        student_id=sid,
                        student_name=f"{lname} {fname} {och}".strip(),
                        class_name=cls,
                    )
                except Exception as e:
                    self._show_view_error(inner, "История ученика", e)

            class_cb.bind("<<ComboboxSelected>>", _on_class_change)
            ttk.Button(picker, text="Показать", command=_load).pack(
                side="left", padx=10
            )

            if classes:
                class_var.set(classes[0])
                _on_class_change()
                # Авто-загрузка для первого ученика
                if students_by_class[classes[0]]:
                    _load()
            else:
                self._show_view_message(
                    holder,
                    "История ученика",
                    "В ucheniki.txt не найдено учеников.",
                )

        def _show_correspondence_view(self):
            container = self._make_other_view_container()
            try:
                TeacherMessagesPanel(container)
            except Exception as e:
                self._show_view_error(container, "Переписка с учениками", e)
            self._set_active_section("messages")

        def _show_view_message(self, container, title, text):
            tk.Label(
                container,
                text=title,
                bg="white",
                fg="#1f2937",
                font=(Theme.FONT_FAMILY_UI, 16, "bold"),
            ).pack(anchor="w", padx=20, pady=(20, 5))
            tk.Label(
                container,
                text=text,
                bg="white",
                fg="#6b7280",
                font=(Theme.FONT_FAMILY_UI, 11),
                wraplength=600,
                justify="left",
            ).pack(anchor="w", padx=20, pady=(0, 20))

        def _show_view_error(self, container, title, exc):
            utils.filelog(f"Admin view '{title}' failed: {exc}")
            self._show_view_message(
                container,
                f"Не удалось открыть: {title}",
                f"Ошибка: {exc}\n\nПопробуйте обновить данные (F5) или вернуться в «Записи».",
            )

        # ====================================================================
        # СТАРЫЕ HELPER-Ы (оставлены как тонкие алиасы для совместимости)
        # ====================================================================
        def _show_skills_usage_report(self):
            self._show_skills_usage_view()

        def _show_low_coverage_skills_report(self):
            self._show_low_coverage_view()

        def _show_skill_dynamics(self):
            self._show_dynamics_view()

        def _show_skill_analytics(self):
            self._show_analytics_view()

        def _show_class_skill_history(self):
            self._show_class_history_view()

        def _show_student_skill_history(self):
            self._show_student_history_view()

        def _open_correspondence(self):
            self._show_correspondence_view()

        def update_display(self, filtered_indices=None):
            self.tree.delete(*self.tree.get_children())

            # Настройка цвета для заблокированных строк
            self.tree.tag_configure(
                "blocked", background="#e0e0e0", foreground="#999999"
            )

            # Получаем записи для отображения в ОБРАТНОМ порядке (последние сверху)
            if filtered_indices is not None:
                # При фильтрации - берём оригинальные индексы и переворачиваем
                display_records = [(i, self.records[i]) for i in filtered_indices]
                display_records.reverse()  # Переворачиваем: последние сверху
            else:
                # Без фильтрации - переворачиваем весь список
                display_records = list(enumerate(self.records))
                display_records.reverse()  # Переворачиваем: последние сверху

            # Сохраняем для on_record_select
            self.current_display_records = display_records

            for display_idx, (original_idx, record) in enumerate(display_records):
                variant = record[0] if len(record) > 0 else ""
                # ПРОВЕРКА: заблокирована ли запись?
                is_blocked = variant.startswith("#")

                time = record[1] if len(record) > 1 else ""
                date = record[2] if len(record) > 2 else ""
                class_name = record[3] if len(record) > 3 else ""
                last_name = record[4] if len(record) > 4 else ""
                first_name = record[5] if len(record) > 5 else ""

                total = "0"
                if len(record) > 37:
                    try:
                        total = str(
                            sum(
                                int(record[i])
                                for i in range(27, 37)
                                if record[i].isdigit()
                            )
                        )
                    except:
                        total = "0"

                grade = record[48] if len(record) > 48 else ""

                comp_tag = ""
                if len(record) > 49:
                    comp_name = record[49].strip()
                    if comp_name and comp_name in self.computer_tags:
                        comp_tag = self.computer_tags[comp_name]

                # ОПРЕДЕЛЯЕМ ТЕГИ (для цвета)
                row_tags = []
                if is_blocked:
                    row_tags.append("blocked")
                elif comp_tag:
                    row_tags.append(comp_tag)

                self.tree.insert(
                    "",
                    "end",
                    text=str(
                        display_idx + 1
                    ),  # Порядковый номер, а не оригинальный индекс
                    values=(
                        variant,
                        time,
                        date,
                        class_name,
                        last_name,
                        first_name,
                        total,
                        grade,
                    ),
                    tags=tuple(row_tags),
                )

        def on_record_select(self, event):
            selected_item = self.tree.focus()
            if not selected_item:
                return

            # Получаем все элементы дерева
            all_items = self.tree.get_children()
            if not all_items:
                return

            # Находим индекс выбранного элемента
            try:
                selected_index = all_items.index(selected_item)
            except ValueError:
                return

            # Получаем оригинальный индекс из сохранённого списка
            if hasattr(self, "current_display_records"):
                if selected_index < len(self.current_display_records):
                    original_idx = self.current_display_records[selected_index][0]
                    self.current_record_index = original_idx
                else:
                    return
            else:
                self.current_record_index = selected_index

            self.display_record(self.current_record_index)
            self.save_btn.config(state=tk.NORMAL)
            self.delete_btn.config(state=tk.NORMAL)
            self.block_btn.config(state=tk.NORMAL)
            self.cancel_btn.config(state=tk.NORMAL)

        def display_record(self, record_index):
            if record_index < 0 or record_index >= len(self.records):
                return

            record = self.records[record_index]

            for entry in self.field_entries:
                entry.delete(0, tk.END)
                # Сбрасываем цвет фона на белый, текст на черный и шрифт на обычный
                entry.config(background="white", foreground="black", font=("Arial", 10))

            for idx in range(58):
                if idx < len(record):
                    self.field_entries[idx].insert(0, record[idx])
                else:
                    self.field_entries[idx].insert(0, "")

            # Выделяем красным цветом названия изображений заданий, если балл за задание = 0
            # Индексы 7-16: файлы заданий 1-10
            # Индексы 27-36: баллы за задания 1-10
            for task_num in range(10):
                image_idx = 7 + task_num    # Индекс файла задания
                score_idx = 27 + task_num   # Индекс балла за задание

                # Проверяем, что балл равен 0
                if score_idx < len(record):
                    try:
                        score_str = record[score_idx].strip()
                        score = int(score_str)
                        if score == 0:
                            # Выделяем название изображения красным цветом и жирным шрифтом
                            self.field_entries[image_idx].config(foreground="red", font=("Arial", 10, "bold"))
                            print(f"Выделено задание {task_num + 1}: файл='{record[image_idx]}', балл={score}")
                    except (ValueError, IndexError) as e:
                        # Если балл не является числом, пропускаем
                        print(f"Ошибка обработки задания {task_num + 1}: {e}, значение='{record[score_idx] if score_idx < len(record) else 'N/A'}'")
                        pass

        def apply_filter(self):
            last_name = self.last_name_filter.get().strip().lower()
            first_name = self.first_name_filter.get().strip().lower()
            class_name = self.class_filter.get().strip().lower()

            filtered_indices = []

            for idx, record in enumerate(self.records):
                match = True

                if last_name:
                    if len(record) <= 4 or last_name not in record[4].lower():
                        match = False

                if match and first_name:
                    if len(record) <= 5 or first_name not in record[5].lower():
                        match = False

                if match and class_name:
                    if len(record) <= 3 or class_name not in record[3].lower():
                        match = False

                if match:
                    filtered_indices.append(idx)

            self.filtered_indices = filtered_indices
            self.update_display(filtered_indices)

            if not filtered_indices:
                messagebox.showinfo("Фильтр", "Записи не найдены")

        def clear_filter(self):
            self.last_name_filter.delete(0, tk.END)
            self.first_name_filter.delete(0, tk.END)
            self.class_filter.delete(0, tk.END)

            if hasattr(self, "filtered_indices"):
                del self.filtered_indices

            self.update_display()

        def save_changes(self):
            if self.current_record_index == -1:
                return

            record = self.records[self.current_record_index]
            changes_for_cascade = []

            # Собираем ручные изменения баллов (индексы 27-36)
            for idx in range(27, 37):
                old_score = record[idx] if idx < len(record) else "0"
                new_score = self.field_entries[idx].get()

                if old_score != new_score:
                    img_idx, ans_idx = idx - 20, idx - 10
                    changes_for_cascade.append(
                        {
                            "task_idx": idx,
                            "task_num": idx - 26,
                            "image": self.field_entries[img_idx].get(),
                            "answer": self.field_entries[ans_idx].get(),
                            "new_score": new_score,
                        }
                    )

            # Обновляем текущую запись данными из полей ввода
            for idx in range(58):
                value = self.field_entries[idx].get()
                if idx < len(record):
                    record[idx] = value
                else:
                    while len(record) <= idx:
                        record.append("")
                    record[idx] = value

            self._recalculate_single_row(record)

            # Поиск совпадений в других записях для каскада
            affected_data = []
            if changes_for_cascade:
                for r in self.records:
                    if r is record:
                        continue
                    student_changes = []
                    for c in changes_for_cascade:
                        # Условие: та же картинка, тот же ответ, но старый балл отличается от нового
                        if (
                            len(r) > c["task_idx"]
                            and r[c["task_idx"] - 20] == c["image"]
                            and r[c["task_idx"] - 10] == c["answer"]
                            and r[c["task_idx"]] != c["new_score"]
                        ):
                            student_changes.append(
                                {
                                    "idx": c["task_idx"],
                                    "val": c["new_score"],
                                    "num": c["task_num"],
                                }
                            )

                    if student_changes:
                        affected_data.append(
                            {
                                "record": r,
                                "name": f"{r[4] if len(r) > 4 else ''} {r[5] if len(r) > 5 else ''}",
                                "class": r[3] if len(r) > 3 else "",
                                "date": r[2] if len(r) > 2 else "",
                                "changes": student_changes,
                            }
                        )

            if affected_data and self._show_cascade_dialog(affected_data):
                for data in affected_data:
                    for ch in data["changes"]:
                        data["record"][ch["idx"]] = ch["val"]
                    self._recalculate_single_row(data["record"])
                messagebox.showinfo(
                    "Каскад", f"Обновлено записей: {len(affected_data)}"
                )

            self.edited = True
            self.save_btn.config(state=tk.NORMAL)  # Активируем кнопку "Сохранить"
            self.update_display()

        def _show_cascade_dialog(self, affected_data):
            """Отрисовывает окно с таблицей кого затронут изменения и ждет решения пользователя"""
            dialog = tk.Toplevel(self.root)
            dialog.title("Подтверждение каскадного обновления")
            dialog.geometry("800x400")
            dialog.transient(self.root)
            _safe_grab_set(dialog)

            self.cascade_result = False

            lbl = ttk.Label(
                dialog,
                text=f"Найдено {len(affected_data)} совпадений у других учеников. Применить изменения ко всем?",
                font=("Arial", 11, "bold"),
            )
            lbl.pack(pady=10)

            # Таблица для отображения изменений
            columns = ("name", "class", "date", "task", "old", "new")
            tree = ttk.Treeview(dialog, columns=columns, show="headings")
            tree.heading("name", text="Ученик")
            tree.heading("class", text="Класс")
            tree.heading("date", text="Дата")
            tree.heading("task", text="Задание")
            tree.heading("old", text="Был балл")
            tree.heading("new", text="Станет балл")

            tree.column("name", width=250)
            tree.column("class", width=80, anchor="center")
            tree.column("date", width=100, anchor="center")
            tree.column("task", width=80, anchor="center")
            tree.column("old", width=80, anchor="center")
            tree.column("new", width=80, anchor="center")

            # Заполняем таблицу данными
            for data in affected_data:
                name = data["name"]
                cls = data["class"]
                date = data["date"]
                for ch in data["changes"]:
                    tree.insert(
                        "",
                        "end",
                        values=(
                            name,
                            cls,
                            date,
                            f"№{ch['task']}",
                            ch["old"],
                            ch["new"],
                        ),
                    )

            # Скроллбар для таблицы
            vsb = ttk.Scrollbar(dialog, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=vsb.set)

            tree.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=15, pady=5)
            vsb.place(in_=tree, relx=1.0, rely=0, relheight=1.0, anchor="ne")

            # Кнопки
            btn_frame = ttk.Frame(dialog)
            btn_frame.pack(pady=15)

            def on_yes():
                self.cascade_result = True
                dialog.destroy()

            def on_no():
                self.cascade_result = False
                dialog.destroy()

            ttk.Button(
                btn_frame, text="Применить ко всем найденным", command=on_yes
            ).pack(side=tk.LEFT, padx=10)
            ttk.Button(
                btn_frame, text="Отмена (изменить только текущего)", command=on_no
            ).pack(side=tk.LEFT, padx=10)

            self.root.wait_window(dialog)
            return self.cascade_result

        def _recalculate_total_and_grade(self, record):
            """Вспомогательная функция для пересчета суммы баллов и итоговой оценки"""
            total_score = 0
            # Суммируем баллы (индексы 27-36)
            for i in range(27, 37):
                if i < len(record):
                    try:
                        total_score += int(record[i])
                    except ValueError:
                        pass

            # Записываем итог (индекс 37)
            if 37 < len(record):
                record[37] = str(total_score)
            else:
                while len(record) < 38:
                    record.append("")
                record[37] = str(total_score)

            # Считаем оценку по стандартам ОГЭ (согласовано с функцией calculate_grade из start_oge)
            if total_score >= 9:
                grade = "5"
            elif total_score >= 6:
                grade = "4"
            elif total_score >= 4:
                grade = "3"
            else:
                grade = "2"

            # Записываем оценку (индекс 48)
            if 48 < len(record):
                record[48] = grade
            else:
                while len(record) < 49:
                    record.append("")
                record[48] = grade

        def delete_record(self):
            if self.current_record_index == -1:
                return

            del self.records[self.current_record_index]
            self.edited = True
            self.current_record_index = -1

            # Отключаем кнопки
            self.save_btn.config(state=tk.DISABLED)
            self.delete_btn.config(state=tk.DISABLED)
            self.block_btn.config(state=tk.DISABLED)
            self.cancel_btn.config(state=tk.DISABLED)

            for entry in self.field_entries:
                entry.delete(0, tk.END)

            if hasattr(self, "filtered_indices"):
                self.apply_filter()
            else:
                self.update_display()

        def cancel_changes(self):
            if self.current_record_index != -1:
                self.display_record(self.current_record_index)

            # Отключаем кнопки
            self.save_btn.config(state=tk.DISABLED)
            self.delete_btn.config(state=tk.DISABLED)
            self.block_btn.config(state=tk.DISABLED)
            self.cancel_btn.config(state=tk.DISABLED)

        def show_image_for_task(self, field_index):
            """Отображает изображение для выбранного поля задания"""
            if self.current_record_index == -1:
                messagebox.showwarning("Внимание", "Сначала выберите запись!")
                return

            # Получаем имя файла из поля
            filename_val = self.field_entries[field_index].get().strip()
            if not filename_val:
                messagebox.showinfo("Информация", "Поле файла задания пустое")
                return

            # Определяем номер задания (field_index 7-16 соответствуют заданиям 1-10)
            task_number = field_index - 6  # 7 -> 1, 8 -> 2, ..., 16 -> 10

            # Формируем путь к файлу: filepath/<номер_задания>/<имя_файла>
            image_path = os.path.join(filepath, str(task_number), filename_val)

            # Проверяем существование файла
            if not os.path.exists(image_path):
                messagebox.showwarning(
                    "Файл не найден", f"Файл не найден:\n{image_path}"
                )
                return

            try:
                # Загружаем изображение
                img = Image.open(image_path)

                # Получаем размеры canvas
                canvas_width = self.image_canvas.winfo_width()
                canvas_height = self.image_canvas.winfo_height()

                # Если размеры canvas еще не определены, используем начальные значения
                if canvas_width < 100:
                    canvas_width = 1400
                if canvas_height < 100:
                    canvas_height = 380

                # Масштабируем изображение под размер canvas, сохраняя пропорции
                img_width, img_height = img.size
                img_ratio = img_width / img_height
                canvas_ratio = canvas_width / canvas_height

                if img_ratio > canvas_ratio:
                    # Изображение шире canvas - масштабируем по ширине
                    new_width = canvas_width - 40  # Отступы
                    new_height = int(new_width / img_ratio)
                else:
                    # Изображение выше canvas - масштабируем по высоте
                    new_height = canvas_height - 40  # Отступы
                    new_width = int(new_height * img_ratio)

                # Убеждаемся, что размеры положительные
                if new_width > 0 and new_height > 0:
                    img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)

                # Сохраняем ссылку на изображение, чтобы оно не удалялось сборщиком мусора
                self.current_image = ImageTk.PhotoImage(img, master=self.image_canvas)

                # Сохраняем путь к изображению и номер задания
                self.current_image_path = image_path
                self.current_task_number = task_number

                # Обновляем метку с изображением
                self.image_label.config(image=self.current_image, text="")

                # Активируем кнопку отправки изображения
                self.send_image_btn.config(state=tk.NORMAL)

                # Обновляем окно прокрутки
                self.image_canvas.configure(scrollregion=self.image_canvas.bbox("all"))

            except Exception as e:
                messagebox.showerror(
                    "Ошибка", f"Не удалось загрузить изображение:\n{e}"
                )
                self.image_label.config(image="", text=f"Ошибка загрузки:\n{e}")

        def _send_current_image_to_student(self):
            """Отправляет текущее изображение ученику через систему сообщений."""
            if self.current_record_index == -1:
                return

            if not self.current_image_path:
                return

            try:
                # Получаем данные ученика из текущей записи
                record = self.records[self.current_record_index]

                if len(record) < 7:
                    return

                class_name = record[3].strip()
                lname = record[4].strip()
                fname = record[5].strip()
                och = record[6].strip()

                # Находим student_id по данным ученика
                student_id = None
                ucheniki_path = os.path.join(self.filepath, "ucheniki.txt")

                if os.path.exists(ucheniki_path):
                    with open(ucheniki_path, "r", encoding="cp1251") as f:
                        for line in f:
                            parts = line.strip().split("\t")
                            if len(parts) >= 7:
                                if (parts[0].strip() == class_name and
                                    parts[1].strip() == lname and
                                    parts[2].strip() == fname and
                                    parts[3].strip() == och):
                                    try:
                                        student_id = int(parts[6])
                                        break
                                    except ValueError:
                                        continue

                if student_id is None:
                    return

                # Формируем относительный путь к изображению
                # current_image_path имеет вид: filepath/task_number/filename
                # Нужно получить: task_number/filename
                relative_path = f"{self.current_task_number}/{os.path.basename(self.current_image_path)}"

                # Отправляем сообщение через MessageManager
                db_path = os.path.join(self.filepath, "database.db")
                msg_manager = MessageManager(db_path)

                # Отправляем изображение с заданием
                message_text = f"Задание {self.current_task_number}"
                msg_manager.send_message(
                    student_id=student_id,
                    sender_type='teacher',
                    message_text=message_text,
                    task_image=relative_path
                )

                # Отправляем текстовое сообщение
                text_message = f"Здравствуй, {fname}. Перерешай это задание и отправь мне письмо с новым ответом."
                msg_manager.send_message(
                    student_id=student_id,
                    sender_type='teacher',
                    message_text=text_message,
                    task_image=None
                )

                print(f"Изображение и сообщение отправлены ученику {lname} {fname}")

                # Визуальная индикация успешной отправки - мигание кнопки
                self._flash_button_success()

            except Exception as e:
                print(f"Ошибка отправки изображения: {e}")
                # Визуальная индикация ошибки - мигание кнопки красным
                self._flash_button_error()
                import traceback
                traceback.print_exc()

        def _flash_button_success(self):
            """Мигание кнопки зеленым цветом при успешной отправке."""
            original_color = self.send_image_btn.cget("style")

            # Создаем стиль для зеленой кнопки
            style = ttk.Style()
            style.configure("Success.TButton", background="#28A745", foreground="white")

            def flash(count=0):
                if count < 6:  # 3 мигания (вкл/выкл)
                    if count % 2 == 0:
                        self.send_image_btn.configure(style="Success.TButton")
                    else:
                        self.send_image_btn.configure(style="TButton")
                    self.root.after(200, lambda: flash(count + 1))

            flash()

        def _flash_button_error(self):
            """Мигание кнопки красным цветом при ошибке."""
            original_color = self.send_image_btn.cget("style")

            # Создаем стиль для красной кнопки
            style = ttk.Style()
            style.configure("Error.TButton", background="#DC3545", foreground="white")

            def flash(count=0):
                if count < 6:  # 3 мигания (вкл/выкл)
                    if count % 2 == 0:
                        self.send_image_btn.configure(style="Error.TButton")
                    else:
                        self.send_image_btn.configure(style="TButton")
                    self.root.after(200, lambda: flash(count + 1))

            flash()

        def show_class_stats_dialog(self):
            """Показывает диалог выбора класса и периода, затем открывает окно статистики"""
            class_selector = tk.Toplevel()
            class_selector.title("Выбор класса и периода")
            class_selector.geometry("400x300")

            # Выбор класса
            tk.Label(
                class_selector, text="Выберите класс:", font=("Arial", 10, "bold")
            ).pack(pady=10)

            class_var = tk.StringVar()
            class_combo = ttk.Combobox(
                class_selector,
                textvariable=class_var,
                values=utils.load_class_list(),
                state="readonly",
                width=30,
            )
            class_combo.pack(pady=5)

            # Период
            period_frame = ttk.LabelFrame(class_selector, text="Период", padding=10)
            period_frame.pack(pady=15, padx=20, fill=tk.BOTH)

            # Дата "С"
            from_frame = ttk.Frame(period_frame)
            from_frame.pack(fill=tk.X, pady=5)
            tk.Label(from_frame, text="С:", width=5).pack(side=tk.LEFT)
            date_from = DateEntry(
                from_frame,
                width=25,
                background="darkblue",
                foreground="white",
                borderwidth=2,
                date_pattern="dd.mm.yyyy",
            )
            date_from.pack(side=tk.LEFT, padx=5)

            # Дата "По"
            to_frame = ttk.Frame(period_frame)
            to_frame.pack(fill=tk.X, pady=5)
            tk.Label(to_frame, text="По:", width=5).pack(side=tk.LEFT)
            date_to = DateEntry(
                to_frame,
                width=25,
                background="darkblue",
                foreground="white",
                borderwidth=2,
                date_pattern="dd.mm.yyyy",
            )
            date_to.pack(side=tk.LEFT, padx=5)

            # Устанавливаем дату "С" на месяц назад, а "По" на сегодня
            date_to.set_date(datetime.now())
            date_from.set_date(
                datetime.now().replace(
                    month=datetime.now().month - 1 if datetime.now().month > 1 else 12
                )
            )

            def on_select():
                selected_class = class_var.get()
                if not selected_class:
                    messagebox.showwarning("Внимание", "Выберите класс")
                    return

                date_from_val = date_from.get_date()
                date_to_val = date_to.get_date()

                if date_from_val > date_to_val:
                    messagebox.showwarning(
                        "Внимание", "Дата 'С' не может быть больше даты 'По'"
                    )
                    return

                class_selector.destroy()
                self.show_student_dynamics(selected_class, date_from_val, date_to_val)

            ttk.Button(
                class_selector, text="Показать статистику", command=on_select
            ).pack(pady=15)

        def show_student_dynamics(self, selected_class, date_from, date_to):
            """Показывает окно с динамикой баллов учеников выбранного класса за выбранный период"""

            # Форматируем период для отображения
            period_str = (
                f"{date_from.strftime('%d.%m.%Y')} - {date_to.strftime('%d.%m.%Y')}"
            )

            dynamics_window = tk.Toplevel()
            dynamics_window.title(
                f"Динамика баллов - {selected_class} класс ({period_str})"
            )
            dynamics_window.geometry("1400x800")
            dynamics_window.configure(bg="#f0f0f0")

            # Собираем данные по ученикам
            student_data = {}

            try:
                encodings = ["utf-8", "cp1251", "windows-1251", "latin-1"]
                file_content = None

                for encoding in encodings:
                    try:
                        with open(
                            filepath + "/variant/statistic.txt", "r", encoding=encoding
                        ) as file:
                            file_content = file.readlines()
                            break
                    except (UnicodeDecodeError, UnicodeError):
                        continue

                if file_content is None:
                    messagebox.showerror(
                        "Ошибка", "Не удалось прочитать файл statistic.txt"
                    )
                    dynamics_window.destroy()
                    return

                for line in file_content:
                    parts = line.strip().split("|")
                    if len(parts) < 49:
                        continue

                    class_name = parts[3].strip()
                    if class_name != selected_class:
                        continue

                    surname = parts[4].strip()
                    name = parts[5].strip()
                    full_name = f"{surname} {name}"
                    date_str = parts[2].strip()

                    # Фильтруем по периоду
                    try:
                        # Пробуем разные форматы даты
                        date_formats = ["%d.%m.%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y.%m.%d"]
                        record_date = None
                        for fmt in date_formats:
                            try:
                                record_date = datetime.strptime(date_str, fmt).date()
                                break
                            except ValueError:
                                continue

                        if (
                            record_date is None
                            or record_date < date_from
                            or record_date > date_to
                        ):
                            continue
                    except:
                        continue

                    try:
                        score = int(parts[37].strip())
                    except:
                        score = 0

                    if full_name not in student_data:
                        student_data[full_name] = []
                    student_data[full_name].append((date_str, score))

            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось загрузить данные: {e}")
                dynamics_window.destroy()
                return

            if not student_data:
                messagebox.showinfo(
                    "Информация",
                    f"Нет данных для класса {selected_class} за период {period_str}",
                )
                dynamics_window.destroy()
                return

            # Сортируем данные по датам
            for student in student_data:
                student_data[student].sort(key=lambda x: x[0])

            # Заголовок
            header_frame = ttk.Frame(dynamics_window)
            header_frame.pack(fill=tk.X, padx=20, pady=15)

            title_label = tk.Label(
                header_frame,
                text=f"Статистика по классу {selected_class}",
                font=("Arial", 18, "bold"),
                bg="#f0f0f0",
                fg="#2c3e50",
            )
            title_label.pack()

            info_label = tk.Label(
                header_frame,
                text=f"Период: {period_str} | Количество учеников: {len(student_data)}",
                font=("Arial", 11),
                bg="#f0f0f0",
                fg="#7f8c8d",
            )
            info_label.pack()

            # Создаем фрейм с прокруткой
            main_frame = ttk.Frame(dynamics_window)
            main_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)

            canvas = tk.Canvas(main_frame, bg="#f0f0f0", highlightthickness=0)
            scrollbar = ttk.Scrollbar(
                main_frame, orient="vertical", command=canvas.yview
            )
            scrollable_frame = ttk.Frame(canvas)

            scrollable_frame.bind(
                "<Configure>",
                lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
            )

            canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
            canvas.configure(yscrollcommand=scrollbar.set)

            # Цветовая палитра для графиков
            colors = [
                "#3498db",
                "#e74c3c",
                "#2ecc71",
                "#f39c12",
                "#9b59b6",
                "#1abc9c",
                "#e67e22",
                "#34495e",
                "#16a085",
                "#c0392b",
            ]

            # Создаем график для каждого ученика
            num_students = len(student_data)
            fig = Figure(
                figsize=(14, max(num_students * 1.8 + 1, 7)), facecolor="#f0f0f0"
            )

            # Добавляем общий заголовок для PDF
            fig.suptitle(
                f"Статистика по классу {selected_class} ({period_str})\nКоличество учеников: {len(student_data)}",
                fontsize=16,
                fontweight="bold",
                color="#2c3e50",
                y=0.995,
            )

            for idx, (student_name, scores) in enumerate(
                sorted(student_data.items()), 1
            ):
                ax = fig.add_subplot(num_students, 1, idx)
                ax.set_facecolor("#ffffff")

                dates = [item[0] for item in scores]
                score_values = [item[1] for item in scores]

                color = colors[(idx - 1) % len(colors)]

                # Средний балл и средняя оценка
                avg_score = sum(score_values) / len(score_values)
                avg_grade = utils.calculate_grade(avg_score)

                # График с заливкой под линией
                ax.plot(
                    dates,
                    score_values,
                    marker="o",
                    linestyle="-",
                    linewidth=2.5,
                    markersize=9,
                    color=color,
                    markerfacecolor=color,
                    markeredgecolor="white",
                    markeredgewidth=2,
                )

                ax.fill_between(range(len(dates)), score_values, alpha=0.2, color=color)

                # Добавляем значения на точки с рамкой (оценка и балл в скобках)
                for i, score in enumerate(score_values):
                    grade = utils.calculate_grade(score)
                    label_text = f"{grade} ({score})"
                    ax.annotate(
                        label_text,
                        (i, score),
                        textcoords="offset points",
                        xytext=(0, 8),
                        ha="center",
                        fontsize=9,
                        fontweight="bold",
                        bbox=dict(
                            boxstyle="round,pad=0.4",
                            facecolor=color,
                            alpha=0.7,
                            edgecolor="white",
                            linewidth=1.5,
                        ),
                        color="white",
                    )

                # Стилизация графика - заголовок с фамилией и средней оценкой
                ax.set_ylabel("Баллы", fontsize=10, fontweight="bold", color="#2c3e50")
                ax.set_title(
                    f"{student_name} | Средняя оценка: {avg_grade} ({avg_score:.1f})",
                    fontsize=12,
                    fontweight="bold",
                    color="#2c3e50",
                    pad=10,
                )
                ax.grid(True, alpha=0.3, linestyle="--", linewidth=0.8)
                ax.set_ylim(-0.5, 11)
                ax.set_xlim(-0.5, len(dates) - 0.5)

                # Убираем рамку сверху и справа
                ax.spines["top"].set_visible(False)
                ax.spines["right"].set_visible(False)
                ax.spines["left"].set_color("#bdc3c7")
                ax.spines["bottom"].set_color("#bdc3c7")

                # Настройка осей
                ax.set_xticks(range(len(dates)))
                ax.set_xticklabels(dates, rotation=30, ha="right", fontsize=8)
                ax.tick_params(colors="#7f8c8d", labelsize=9)

                # Средняя линия (пунктирная)
                ax.axhline(
                    y=avg_score, color=color, linestyle=":", linewidth=1.5, alpha=0.5
                )

            fig.tight_layout(pad=2.0, rect=[0, 0, 1, 0.98])

            # Встраиваем график в окно
            canvas_plot = FigureCanvasTkAgg(fig, master=scrollable_frame)
            canvas_plot.draw()
            canvas_plot.get_tk_widget().pack(fill=tk.BOTH, expand=True)

            canvas.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # Функция сохранения в PDF
            def save_to_pdf():
                default_filename = f"Статистика_{selected_class}_класс_{date_from.strftime('%d%m%Y')}-{date_to.strftime('%d%m%Y')}.pdf"

                pdf_path = filedialog.asksaveasfilename(
                    defaultextension=".pdf",
                    initialfile=default_filename,
                    filetypes=[("PDF файлы", "*.pdf"), ("Все файлы", "*.*")],
                    title="Сохранить статистику в PDF",
                )

                if pdf_path:
                    try:
                        fig.savefig(
                            pdf_path, format="pdf", bbox_inches="tight", dpi=300
                        )
                        messagebox.showinfo(
                            "Успех", f"Статистика сохранена в:\n{pdf_path}"
                        )
                    except Exception as e:
                        messagebox.showerror(
                            "Ошибка", f"Не удалось сохранить PDF:\n{e}"
                        )

            # Кнопки внизу
            button_frame = ttk.Frame(dynamics_window)
            button_frame.pack(fill=tk.X, padx=20, pady=15)

            save_btn = ttk.Button(
                button_frame, text="Сохранить в PDF", command=save_to_pdf
            )
            save_btn.pack(side=tk.LEFT, padx=5)

            close_btn = ttk.Button(
                button_frame, text="✖ Закрыть", command=dynamics_window.destroy
            )
            close_btn.pack(side=tk.RIGHT, padx=5)

        def _show_theory_settings(self):
            """Показать окно настроек доступа к теории."""
            settings_window = tk.Toplevel(self.root)
            settings_window.title("Уровень теории")
            settings_window.geometry("800x550")
            settings_window.resizable(False, False)
            _safe_grab_set(settings_window)
            settings_window.configure(bg="#f0f0f0")

            # Центрируем окно
            settings_window.update_idletasks()
            x = (settings_window.winfo_screenwidth() // 2) - (800 // 2)
            y = (settings_window.winfo_screenheight() // 2) - (550 // 2)
            settings_window.geometry(f"+{x}+{y}")

            # Заголовок
            header_frame = tk.Frame(settings_window, bg="#0078D7", height=70)
            header_frame.pack(fill=tk.X)
            header_frame.pack_propagate(False)

            header_label = tk.Label(
                header_frame,
                text="Настройки уровня доступа к теории",
                font=("Segoe UI", 18, "bold"),
                bg="#0078D7",
                fg="white"
            )
            header_label.pack(expand=True)

            # Основной контейнер с белым фоном
            main_container = tk.Frame(settings_window, bg="#f0f0f0")
            main_container.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

            # Белая карточка
            card_frame = tk.Frame(main_container, bg="white", relief=tk.RAISED, bd=1)
            card_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

            # Читаем текущее значение
            current_level = self._read_theory_level()

            # Текущий уровень
            current_label = tk.Label(
                card_frame,
                text=f"Текущий уровень: {current_level}",
                font=("Segoe UI", 22, "bold"),
                bg="white",
                fg="#0078D7"
            )
            current_label.pack(pady=(30, 20))

            # Контейнер для слайдера с фиксированной шириной
            slider_container = tk.Frame(card_frame, bg="white")
            slider_container.pack(pady=20)

            slider_var = tk.IntVar(value=current_level)

            # Обработчик изменения слайдера
            def on_slider_move(value):
                level = int(float(value))
                slider_var.set(level)
                current_label.config(text=f"Текущий уровень: {level}")
                description_label.config(text=self._get_level_description(level))

            slider = tk.Scale(
                slider_container,
                from_=-1,
                to=2,
                orient=tk.HORIZONTAL,
                variable=slider_var,
                length=500,
                width=30,
                sliderlength=50,
                bg="white",
                fg="#0078D7",
                troughcolor="#E1E1E1",
                activebackground="#005A9E",
                highlightthickness=0,
                font=("Segoe UI", 13, "bold"),
                resolution=1,
                showvalue=0,
                command=on_slider_move
            )
            slider.set(current_level)  # Устанавливаем начальную позицию
            slider.pack()

            # Метки под слайдером - фиксированное позиционирование
            labels_container = tk.Frame(card_frame, bg="white", width=500, height=30)
            labels_container.pack(pady=(5, 20))
            labels_container.pack_propagate(False)

            label_texts = ["Отключено", "Уровень 0", "Уровень 1", "Уровень 2"]
            label_positions = [0, 167, 334, 500]  # Фиксированные позиции для 4 меток

            for i, (text, pos) in enumerate(zip(label_texts, label_positions)):
                lbl = tk.Label(
                    labels_container,
                    text=text,
                    font=("Segoe UI", 10, "bold"),
                    bg="white",
                    fg="#666666"
                )
                lbl.place(x=pos, y=0, anchor="n" if i == 0 else "n" if i == 3 else "n")

            # Описание в сером блоке
            desc_frame = tk.Frame(card_frame, bg="#f8f9fa", relief=tk.FLAT, bd=1)
            desc_frame.pack(fill=tk.X, padx=40, pady=(10, 30))

            description_label = tk.Label(
                desc_frame,
                text=self._get_level_description(current_level),
                font=("Segoe UI", 13),
                bg="#f8f9fa",
                fg="#333333",
                wraplength=650,
                justify=tk.CENTER,
                pady=15
            )
            description_label.pack()

            # Кнопки
            button_frame = tk.Frame(card_frame, bg="white")
            button_frame.pack(pady=(10, 30))

            def save_settings():
                try:
                    new_level = slider_var.get()

                    # Сохраняем в файл
                    perm_path = os.path.join(self.filepath, "teoriya", "perm.txt")

                    # Читаем старое значение для лога
                    old_level = -999
                    if os.path.exists(perm_path):
                        with open(perm_path, "r", encoding="utf-8") as f:
                            old_level = int(f.read().strip())

                    # Записываем новое значение
                    with open(perm_path, "w", encoding="utf-8") as f:
                        f.write(str(new_level))

                    # Проверяем что записалось
                    with open(perm_path, "r", encoding="utf-8") as f:
                        saved_value = int(f.read().strip())

                    if saved_value != new_level:
                        raise Exception(f"Ошибка записи: сохранено {saved_value}, ожидалось {new_level}")

                    # Логируем изменение
                    utils.filelog(f"Изменен уровень доступа к теории: {old_level} -> {new_level}")

                    # Уведомление
                    messagebox.showinfo(
                        "Успешно",
                        f"Уровень доступа к теории изменен на {new_level}\n\n{self._get_level_description(new_level)}",
                        parent=settings_window
                    )
                    settings_window.destroy()

                except Exception as e:
                    messagebox.showerror("Ошибка", f"Не удалось сохранить настройки:\n{e}", parent=settings_window)

            save_btn = tk.Button(
                button_frame,
                text="Применить",
                font=("Segoe UI", 13, "bold"),
                bg="#0078D7",
                fg="white",
                activebackground="#005A9E",
                activeforeground="white",
                relief=tk.FLAT,
                padx=40,
                pady=12,
                cursor="hand2",
                command=save_settings
            )
            save_btn.pack(side=tk.LEFT, padx=10)

            cancel_btn = tk.Button(
                button_frame,
                text="Отмена",
                font=("Segoe UI", 13, "bold"),
                bg="#E1E1E1",
                fg="#333333",
                activebackground="#D0D0D0",
                activeforeground="#333333",
                relief=tk.FLAT,
                padx=40,
                pady=12,
                cursor="hand2",
                command=settings_window.destroy
            )
            cancel_btn.pack(side=tk.LEFT, padx=10)

        def _read_theory_level(self):
            """Читает текущий уровень доступа к теории из perm.txt."""
            try:
                perm_path = os.path.join(self.filepath, "teoriya", "perm.txt")
                if os.path.exists(perm_path):
                    with open(perm_path, "r", encoding="utf-8") as f:
                        return int(f.read().strip())
                return 1
            except Exception as e:
                print(f"Ошибка чтения уровня теории: {e}")
                return 1

        def _get_level_description(self, level):
            """Возвращает описание уровня доступа."""
            descriptions = {
                -1: "Теория отключена для всех студентов",
                0: "Доступ только для уровня 0 (средний балл ≤ 4.0)",
                1: "Доступ для уровней 0-1 (средний балл ≤ 4.5)",
                2: "Доступ для всех уровней (все студенты)"
            }
            return descriptions.get(int(level), "Неизвестный уровень")

        def _open_settings(self):
            """Открыть окно настроек."""
            settings_window = tk.Toplevel(self.root)
            settings_window.title("Настройки программы")
            settings_window.geometry("900x700")

            # Центрируем окно
            settings_window.update_idletasks()
            width = 900
            height = 700
            x = (settings_window.winfo_screenwidth() // 2) - (width // 2)
            y = (settings_window.winfo_screenheight() // 2) - (height // 2)
            settings_window.geometry(f"{width}x{height}+{x}+{y}")

            # Делаем окно поверх всех окон
            settings_window.lift()
            settings_window.attributes('-topmost', True)
            settings_window.after(100, lambda: settings_window.attributes('-topmost', False))
            settings_window.focus_force()

            # Заголовок
            header_frame = tk.Frame(settings_window, bg="#0078D4", height=60)
            header_frame.pack(fill="x", side="top")
            header_frame.pack_propagate(False)

            tk.Label(
                header_frame,
                text="Настройки программы",
                font=("Segoe UI", 18, "bold"),
                bg="#0078D4",
                fg="white"
            ).pack(side="left", padx=20, pady=15)

            # Создаем таблицу настроек в БД, если её нет
            self._init_settings_table()

            # Создаем Notebook (вкладки в стиле Windows)
            notebook = ttk.Notebook(settings_window)
            notebook.pack(fill="both", expand=True, padx=10, pady=10)

            # === ВКЛАДКА 1: Название организации ===
            tab1 = ttk.Frame(notebook)
            notebook.add(tab1, text="Название организации")

            tk.Label(
                tab1,
                text="Название организации",
                font=("Segoe UI", 16, "bold"),
                fg="#333333"
            ).pack(pady=20, padx=20, anchor="w")

            tk.Label(
                tab1,
                text="Введите название вашей организации:",
                font=("Segoe UI", 12),
                fg="#666666"
            ).pack(pady=(0, 10), padx=20, anchor="w")

            org_name_entry = ttk.Entry(
                tab1,
                width=60,
                font=("Segoe UI", 14)
            )
            org_name_entry.pack(pady=10, padx=20, anchor="w")

            # Загружаем текущее название организации из БД
            current_org_name = self._load_organization_name()
            if current_org_name:
                org_name_entry.insert(0, current_org_name)

            # === ВКЛАДКА 2: Настройка пути ===
            tab2 = ttk.Frame(notebook)
            notebook.add(tab2, text="Настройка пути")

            tk.Label(
                tab2,
                text="Настройка пути к данным",
                font=("Segoe UI", 16, "bold"),
                fg="#333333"
            ).pack(pady=20, padx=20, anchor="w")

            tk.Label(
                tab2,
                text="Путь к рабочей директории:",
                font=("Segoe UI", 12),
                fg="#666666"
            ).pack(pady=(0, 10), padx=20, anchor="w")

            path_frame = tk.Frame(tab2)
            path_frame.pack(pady=10, padx=20, anchor="w", fill="x")

            path_entry = ttk.Entry(
                path_frame,
                width=60,
                font=("Segoe UI", 14)
            )
            path_entry.pack(side="left", padx=(0, 10))

            browse_btn = ttk.Button(
                path_frame,
                text="Обзор...",
                command=lambda: self._browse_folder(path_entry)
            )
            browse_btn.pack(side="left")

            # === ВКЛАДКА 3: Интервал вывода данных ===
            tab3 = ttk.Frame(notebook)
            notebook.add(tab3, text="Интервал вывода данных")

            tk.Label(
                tab3,
                text="Интервал вывода данных",
                font=("Segoe UI", 16, "bold"),
                fg="#333333"
            ).pack(pady=20, padx=20, anchor="w")

            tk.Label(
                tab3,
                text="Выберите период для отображения статистики:",
                font=("Segoe UI", 12),
                fg="#666666"
            ).pack(pady=(0, 20), padx=20, anchor="w")

            # Загружаем текущие даты из settings.txt
            start_date, end_date = self._load_date_interval()

            # Дата начала
            date_start_frame = tk.Frame(tab3)
            date_start_frame.pack(pady=10, padx=40, anchor="w", fill="x")

            tk.Label(
                date_start_frame,
                text="Дата начала:",
                font=("Segoe UI", 12, "bold"),
                fg="#333333",
                width=15,
                anchor="w"
            ).pack(side="left", padx=(0, 10))

            start_date_var = tk.StringVar(master=settings_window)
            start_date_str = start_date.strftime("%Y-%m-%d")

            start_date_entry = ttk.Entry(
                date_start_frame,
                textvariable=start_date_var,
                width=15,
                font=("Segoe UI", 11)
            )
            start_date_entry.pack(side="left", padx=(0, 10))
            start_date_entry.insert(0, start_date_str)  # Явно вставляем текст

            start_cal_btn = ttk.Button(
                date_start_frame,
                text="📅 Выбрать",
                command=lambda: self._open_calendar(start_date_var, start_date),
                width=12
            )
            start_cal_btn.pack(side="left")

            # Дата окончания
            date_end_frame = tk.Frame(tab3)
            date_end_frame.pack(pady=10, padx=40, anchor="w", fill="x")

            tk.Label(
                date_end_frame,
                text="Дата окончания:",
                font=("Segoe UI", 12, "bold"),
                fg="#333333",
                width=15,
                anchor="w"
            ).pack(side="left", padx=(0, 10))

            end_date_var = tk.StringVar(master=settings_window)
            end_date_str = end_date.strftime("%Y-%m-%d")

            end_date_entry = ttk.Entry(
                date_end_frame,
                textvariable=end_date_var,
                width=15,
                font=("Segoe UI", 11)
            )
            end_date_entry.pack(side="left", padx=(0, 10))
            end_date_entry.insert(0, end_date_str)  # Явно вставляем текст

            end_cal_btn = ttk.Button(
                date_end_frame,
                text="📅 Выбрать",
                command=lambda: self._open_calendar(end_date_var, end_date),
                width=12
            )
            end_cal_btn.pack(side="left")

            # Информация
            tk.Label(
                tab3,
                text="Эти даты используются для фильтрации данных в статистике и отчетах.\nФормат даты: ГГГГ-ММ-ДД (например: 2026-04-24)",
                font=("Segoe UI", 10),
                fg="#999999",
                wraplength=700,
                justify="left"
            ).pack(pady=(30, 10), padx=40, anchor="w")

            # === ВКЛАДКА 4: Настройка вывода теории ===
            tab4 = ttk.Frame(notebook)
            notebook.add(tab4, text="Настройка вывода теории")

            # Основной контейнер с белым фоном
            main_container = tk.Frame(tab4, bg="white")
            main_container.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

            # Заголовок
            header_label = tk.Label(
                main_container,
                text="Настройки уровня доступа к теории",
                font=("Segoe UI", 18, "bold"),
                bg="white",
                fg="#0078D7"
            )
            header_label.pack(pady=(20, 10))

            # Читаем текущее значение
            current_level = self._read_theory_level()

            # Текущий уровень
            current_label = tk.Label(
                main_container,
                text=f"Текущий уровень: {current_level}",
                font=("Segoe UI", 22, "bold"),
                bg="white",
                fg="#0078D7"
            )
            current_label.pack(pady=(20, 20))

            # Контейнер для слайдера
            slider_container = tk.Frame(main_container, bg="white")
            slider_container.pack(pady=20)

            theory_level_var = tk.IntVar(value=current_level)

            # Обработчик изменения слайдера
            def on_slider_move(value):
                level = int(float(value))
                theory_level_var.set(level)
                current_label.config(text=f"Текущий уровень: {level}")
                description_label.config(text=self._get_level_description(level))

            slider = tk.Scale(
                slider_container,
                from_=-1,
                to=2,
                orient=tk.HORIZONTAL,
                variable=theory_level_var,
                length=500,
                width=30,
                sliderlength=50,
                bg="white",
                fg="#0078D7",
                troughcolor="#E1E1E1",
                activebackground="#005A9E",
                highlightthickness=0,
                font=("Segoe UI", 13, "bold"),
                resolution=1,
                showvalue=0,
                command=on_slider_move
            )
            slider.set(current_level)
            slider.pack()

            # Метки под слайдером
            labels_container = tk.Frame(main_container, bg="white", width=500, height=30)
            labels_container.pack(pady=(5, 20))
            labels_container.pack_propagate(False)

            label_texts = ["Отключено", "Уровень 0", "Уровень 1", "Уровень 2"]
            label_positions = [0, 167, 334, 500]

            for i, (text, pos) in enumerate(zip(label_texts, label_positions)):
                lbl = tk.Label(
                    labels_container,
                    text=text,
                    font=("Segoe UI", 10, "bold"),
                    bg="white",
                    fg="#666666"
                )
                lbl.place(x=pos, y=0, anchor="n")

            # Описание в сером блоке
            desc_frame = tk.Frame(main_container, bg="#f8f9fa", relief=tk.FLAT, bd=1)
            desc_frame.pack(fill=tk.X, padx=40, pady=(10, 30))

            description_label = tk.Label(
                desc_frame,
                text=self._get_level_description(current_level),
                font=("Segoe UI", 13),
                bg="#f8f9fa",
                fg="#333333",
                wraplength=650,
                justify=tk.CENTER,
                pady=15
            )
            description_label.pack()

            # === ВКЛАДКА 5: Контроль интернета ===
            tab5 = ttk.Frame(notebook)
            notebook.add(tab5, text="Контроль интернета")

            tk.Label(
                tab5,
                text="Контроль подключения к интернету",
                font=("Segoe UI", 16, "bold"),
                fg="#333333"
            ).pack(pady=20, padx=20, anchor="w")

            tk.Label(
                tab5,
                text="Управление проверкой наличия интернет-соединения во время тестирования:",
                font=("Segoe UI", 12),
                fg="#666666"
            ).pack(pady=(0, 20), padx=20, anchor="w")

            # Загружаем текущее значение из internet.txt
            internet_control = self._load_internet_control()

            # Переменная для хранения состояния
            internet_var = tk.IntVar(master=settings_window)

            # Информационный блок
            info_frame = tk.Frame(tab5, bg="#E8F4F8", relief=tk.SOLID, bd=1)
            info_frame.pack(fill="x", padx=40, pady=(0, 20))

            tk.Label(
                info_frame,
                text="ℹ️ Информация",
                font=("Segoe UI", 12, "bold"),
                bg="#E8F4F8",
                fg="#0078D4"
            ).pack(pady=(10, 5), padx=15, anchor="w")

            tk.Label(
                info_frame,
                text="Когда контроль включен, программа будет отслеживать наличие интернет-соединения.\nПри обнаружении подключения к интернету программа выдаст предупреждение\nи будет ожидать отключения интернета для продолжения работы.",
                font=("Segoe UI", 10),
                bg="#E8F4F8",
                fg="#333333",
                justify="left"
            ).pack(pady=(0, 10), padx=15, anchor="w")

            # Описание текущего состояния (загруженного из файла)
            current_status_frame = tk.Frame(tab5, bg="#FFF3CD", relief=tk.SOLID, bd=1)
            current_status_frame.pack(fill="x", padx=40, pady=(0, 20))

            tk.Label(
                current_status_frame,
                text=f"📁 Текущее значение в файле: {'1 (Контроль включен)' if internet_control == 1 else '0 (Контроль отключен)'}",
                font=("Segoe UI", 11, "bold"),
                bg="#FFF3CD",
                fg="#856404"
            ).pack(pady=10, padx=15, anchor="w")

            # Радиокнопки для выбора режима
            control_frame = tk.Frame(tab5)
            control_frame.pack(pady=20, padx=40, anchor="w")

            ttk.Radiobutton(
                control_frame,
                text="🔴 Контроль отключен (интернет разрешен) - значение 0",
                variable=internet_var,
                value=0
            ).pack(pady=10, anchor="w")

            ttk.Radiobutton(
                control_frame,
                text="🟢 Контроль включен (интернет запрещен) - значение 1",
                variable=internet_var,
                value=1
            ).pack(pady=10, anchor="w")

            # Явно устанавливаем значение после создания радиокнопок
            internet_var.set(internet_control)

            # Нижняя панель с кнопками
            bottom_frame = tk.Frame(settings_window, bg="#F5F5F5", height=80)
            bottom_frame.pack(fill="x", side="bottom")
            bottom_frame.pack_propagate(False)

            # Кнопки справа
            buttons_frame = tk.Frame(bottom_frame, bg="#F5F5F5")
            buttons_frame.pack(side="right", padx=20, pady=20)

            save_btn = tk.Button(
                buttons_frame,
                text="Сохранить",
                width=15,
                height=2,
                font=("Segoe UI", 12, "bold"),
                bg="#28A745",
                fg="white",
                relief="flat",
                cursor="hand2",
                command=lambda: self._save_settings(settings_window, org_name_entry, path_entry, start_date_var, end_date_var, theory_level_var, internet_var)
            )
            save_btn.pack(side="left", padx=5)

            exit_btn = tk.Button(
                buttons_frame,
                text="Выход",
                width=15,
                height=2,
                font=("Segoe UI", 12, "bold"),
                bg="#DC3545",
                fg="white",
                relief="flat",
                cursor="hand2",
                command=settings_window.destroy
            )
            exit_btn.pack(side="left", padx=5)

            utils.filelog("Открыто окно настроек из раздела Администратор")

        def _open_calendar(self, date_var, initial_date):
            """Открыть окно календаря для выбора даты."""
            cal_window = tk.Toplevel(self.root)
            cal_window.title("Выбор даты")
            cal_window.geometry("300x300")
            cal_window.resizable(False, False)
            _safe_grab_set(cal_window)

            # Центрируем окно
            cal_window.update_idletasks()
            x = (cal_window.winfo_screenwidth() // 2) - (300 // 2)
            y = (cal_window.winfo_screenheight() // 2) - (300 // 2)
            cal_window.geometry(f"300x300+{x}+{y}")

            from tkcalendar import Calendar

            # Парсим текущую дату из поля, если она там есть
            try:
                current_date_str = date_var.get()
                if current_date_str:
                    current_date = datetime.strptime(current_date_str, "%Y-%m-%d")
                    year, month, day = current_date.year, current_date.month, current_date.day
                else:
                    year, month, day = initial_date.year, initial_date.month, initial_date.day
            except:
                year, month, day = initial_date.year, initial_date.month, initial_date.day

            cal = Calendar(
                cal_window,
                selectmode='day',
                year=year,
                month=month,
                day=day,
                date_pattern="y-mm-dd"
            )
            cal.pack(pady=20, padx=20)

            def select_date():
                # Получаем выбранную дату
                selected_date = cal.selection_get()
                if selected_date:
                    # Форматируем в нужный формат
                    formatted_date = selected_date.strftime("%Y-%m-%d")
                    date_var.set(formatted_date)
                cal_window.destroy()

            btn_frame = tk.Frame(cal_window)
            btn_frame.pack(pady=10)

            ttk.Button(btn_frame, text="Выбрать", command=select_date).pack(side="left", padx=5)
            ttk.Button(btn_frame, text="Отмена", command=cal_window.destroy).pack(side="left", padx=5)

        def _load_internet_control(self):
            """Загрузка настройки контроля интернета из internet.txt."""
            try:
                internet_path = os.path.join(self.filepath, "internet.txt")
                if os.path.exists(internet_path):
                    with open(internet_path, "r", encoding="utf-8") as f:
                        value = f.read().strip()
                        return int(value) if value in ['0', '1'] else 0
                return 0  # По умолчанию контроль отключен
            except Exception as e:
                print(f"Ошибка загрузки настройки контроля интернета: {e}")
                return 0

        def _save_internet_control(self, value):
            """Сохранение настройки контроля интернета в internet.txt."""
            try:
                internet_path = os.path.join(self.filepath, "internet.txt")
                with open(internet_path, "w", encoding="utf-8") as f:
                    f.write(str(value))
            except Exception as e:
                raise Exception(f"Не удалось сохранить настройку контроля интернета: {e}")

        def _load_date_interval(self):
            """Загрузка интервала дат из settings.txt."""
            try:
                settings_path = os.path.join(self.filepath, "settings.txt")
                if os.path.exists(settings_path):
                    with open(settings_path, "r", encoding="utf-8") as f:
                        content = f.read().strip()
                        dates = content.split()
                        if len(dates) >= 2:
                            start_date = datetime.strptime(dates[0], "%Y-%m-%d").date()
                            end_date = datetime.strptime(dates[1], "%Y-%m-%d").date()
                            return start_date, end_date
                # Значения по умолчанию
                return datetime(2023, 9, 1).date(), datetime(2026, 12, 31).date()
            except Exception as e:
                print(f"Ошибка загрузки интервала дат: {e}")
                return datetime(2023, 9, 1).date(), datetime(2026, 12, 31).date()

        def _save_date_interval(self, start_date, end_date):
            """Сохранение интервала дат в settings.txt."""
            try:
                settings_path = os.path.join(self.filepath, "settings.txt")
                with open(settings_path, "w", encoding="utf-8") as f:
                    f.write(f"{start_date} {end_date}")
            except Exception as e:
                raise Exception(f"Не удалось сохранить интервал дат: {e}")

        def _init_settings_table(self):
            """Создание таблицы настроек в БД, если её нет."""
            try:
                db_path = os.path.join(self.filepath, "database.db")
                conn = sqlite3.connect(db_path)
                cursor = conn.cursor()

                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS settings (
                        key TEXT PRIMARY KEY,
                        value TEXT
                    )
                """)

                conn.commit()
                conn.close()
            except Exception as e:
                print(f"Ошибка создания таблицы настроек: {e}")

        def _load_organization_name(self):
            """Загрузка названия организации из БД."""
            try:
                db_path = os.path.join(self.filepath, "database.db")
                conn = sqlite3.connect(db_path)
                cursor = conn.cursor()

                cursor.execute("SELECT value FROM settings WHERE key = 'organization_name'")
                result = cursor.fetchone()
                conn.close()

                return result[0] if result else ""
            except Exception as e:
                print(f"Ошибка загрузки названия организации: {e}")
                return ""

        def _save_organization_name(self, org_name):
            """Сохранение названия организации в БД."""
            try:
                db_path = os.path.join(self.filepath, "database.db")
                conn = sqlite3.connect(db_path)
                cursor = conn.cursor()

                cursor.execute("""
                    INSERT OR REPLACE INTO settings (key, value)
                    VALUES ('organization_name', ?)
                """, (org_name,))

                conn.commit()
                conn.close()
            except Exception as e:
                print(f"Ошибка сохранения названия организации: {e}")

        def _read_theory_level(self):
            """Читает текущий уровень доступа к теории из perm.txt."""
            try:
                perm_path = os.path.join(self.filepath, "teoriya", "perm.txt")
                if os.path.exists(perm_path):
                    with open(perm_path, "r", encoding="utf-8") as f:
                        return int(f.read().strip())
                return 1  # Значение по умолчанию
            except Exception as e:
                print(f"Ошибка чтения уровня теории: {e}")
                return 1

        def _save_theory_level(self, level):
            """Сохраняет уровень доступа к теории в perm.txt."""
            try:
                perm_path = os.path.join(self.filepath, "teoriya", "perm.txt")
                os.makedirs(os.path.dirname(perm_path), exist_ok=True)
                with open(perm_path, "w", encoding="utf-8") as f:
                    f.write(str(level))
            except Exception as e:
                print(f"Ошибка сохранения уровня теории: {e}")

        def _get_level_description(self, level):
            """Возвращает описание уровня доступа."""
            descriptions = {
                -1: "📛 Теория отключена для всех студентов",
                0: "📚 Доступ только для уровня 0 (средний балл ≤ 4.0)",
                1: "📖 Доступ для уровней 0-1 (средний балл ≤ 4.5)",
                2: "📗 Доступ для всех уровней (все студенты)"
            }
            return descriptions.get(int(level), "Неизвестный уровень")

        def _browse_folder(self, entry_widget):
            """Открыть диалог выбора папки."""
            folder_path = filedialog.askdirectory(title="Выберите папку")
            if folder_path:
                entry_widget.delete(0, tk.END)
                entry_widget.insert(0, folder_path)

        def _save_settings(self, window, org_entry, path_entry, start_date_var, end_date_var, theory_level_var, internet_var):
            """Сохранение настроек."""
            try:
                org_name = org_entry.get()
                path = path_entry.get()
                start_date = start_date_var.get()
                end_date = end_date_var.get()
                theory_level = theory_level_var.get()
                internet_control = internet_var.get()

                # Проверяем формат дат
                try:
                    datetime.strptime(start_date, "%Y-%m-%d")
                    datetime.strptime(end_date, "%Y-%m-%d")
                except ValueError:
                    raise Exception("Неверный формат даты. Используйте формат ГГГГ-ММ-ДД")

                # Сохраняем название организации в БД
                self._save_organization_name(org_name)

                # Сохраняем интервал дат
                self._save_date_interval(start_date, end_date)

                # Сохраняем уровень теории
                self._save_theory_level(theory_level)

                # Сохраняем настройку контроля интернета
                self._save_internet_control(internet_control)

                utils.filelog(f"Сохранены настройки: {org_name}, {path}, даты: {start_date} - {end_date}, теория: {theory_level}, интернет: {internet_control}")
                # Окно НЕ закрываем, чтобы можно было продолжить редактирование
            except Exception as e:
                messagebox.showerror("Ошибка сохранения", f"Не удалось сохранить настройки:\n{e}")
                utils.filelog(f"Ошибка сохранения настроек: {e}")

        def exit_app(self):
            if self.edited:
                response = messagebox.askyesnocancel(
                    "Выход", "Есть несохранённые изменения. Сохранить перед выходом?"
                )
                if response is None:  # Cancel
                    return
                elif response:  # Yes
                    self.save_to_file()

            self.root.destroy()

        def save_to_file(self):
            try:
                encoding = (
                    self.detect_encoding(self.filename)
                    if os.path.exists(self.filename)
                    else "utf-8"
                )
                with open(self.filename, "w", encoding=encoding) as f:
                    for record in self.records:
                        f.write(self.delimiter.join(record) + "\n")
                self.edited = False
                messagebox.showinfo("Сохранение", "Файл успешно сохранен")
            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось сохранить файл: {str(e)}")

        def _recalculate_single_row(self, row):
            try:
                total = sum(
                    int(row[i])
                    for i in range(27, 37)
                    if i < len(row) and row[i].isdigit()
                )
                if len(row) > 37:
                    row[37] = str(total)
                if len(row) > 48:
                    row[48] = str(utils.calculate_grade(total))
            except:
                pass

        def _show_cascade_dialog(self, affected_data):
            dialog = tk.Toplevel(self.root)
            dialog.title("Каскадное обновление")
            dialog.geometry("900x450")
            _safe_grab_set(dialog)
            self.cascade_res = False

            ttk.Label(
                dialog,
                text=f"Найдено {len(affected_data)} совпадений по ответам. Обновить их баллы автоматически?",
                font=("Arial", 10, "bold"),
            ).pack(pady=10)

            cols = ("name", "class", "date", "change")
            tree = ttk.Treeview(dialog, columns=cols, show="headings")
            tree.heading("name", text="Ученик")
            tree.heading("class", text="Класс")
            tree.heading("date", text="Дата")
            tree.heading("change", text="Изменения")

            for data in affected_data:
                ch_text = ", ".join(
                    [f"Зад.{c['num']}:→{c['val']}" for c in data["changes"]]
                )
                tree.insert(
                    "",
                    "end",
                    values=(data["name"], data["class"], data["date"], ch_text),
                )

            tree.pack(fill="both", expand=True, padx=10, pady=5)

            btn_fr = ttk.Frame(dialog)
            btn_fr.pack(pady=10)

            def confirm(res):
                self.cascade_res = res
                dialog.destroy()

            ttk.Button(
                btn_fr, text="Да, применить ко всем", command=lambda: confirm(True)
            ).pack(side="left", padx=10)
            ttk.Button(
                btn_fr, text="Нет, только к текущей", command=lambda: confirm(False)
            ).pack(side="left", padx=10)

            self.root.wait_window(dialog)
            return self.cascade_res

    if __name__ == "__main__":
        root = tk.Tk()
        root.withdraw()  # Скрываем основное окно до проверки пароля

        # Проверяем пароль перед созданием основного окна
        dialog = PasswordDialog(root)
        if dialog.result:
            root.deiconify()  # Показываем основное окно
            app = RecordEditor(root)
            root.mainloop()
        else:
            root.destroy()  # Закрываем программу, если пароль неверный


# ============================================================================
# ОКНО ПРОСМОТРА ИСТОРИИ НАВЫКОВ УЧЕНИКА
# ============================================================================
class StudentSkillHistoryWindow:
    """Окно отображения истории навыков конкретного ученика."""

    def __init__(
        self,
        parent=None,
        student_id=None,
        student_name="",
        class_name="",
        parent_frame=None,
    ):
        self.parent = parent
        self.filepath = filepath
        self.student_id = student_id
        self.student_name = student_name
        self.class_name = class_name
        self.db_path = filepath + "/database.db"
        self._embedded = parent_frame is not None

        if self._embedded:
            self.window = parent_frame
        else:
            self.window = tk.Toplevel(parent) if parent else tk.Tk()
            self.window.title(
                f"История навыков: {student_name} ({class_name} класс)"
            )
            self.window.geometry("1200x700")

        self.skill_vars = {}  # Чекбоксы для выбора навыков
        self.selected_skills = []

        self._create_widgets()
        self._load_skills_list()
        self._load_history_data()

    def _create_widgets(self):
        """Создание элементов управления."""
        # Панель управления
        control_frame = ttk.LabelFrame(
            self.window, text="Настройка отображения", padding=10
        )
        control_frame.pack(fill=tk.X, padx=10, pady=5)

        # Выбор навыков
        ttk.Label(
            control_frame,
            text="Выберите навыки для отображения:",
            font=("Arial", 10, "bold"),
        ).pack(anchor=tk.W)

        skills_frame = ttk.Frame(control_frame)
        skills_frame.pack(fill=tk.X, pady=5)

        self.skills_checkboxes = {}
        self._create_skills_checkboxes(skills_frame)

        # Кнопки
        btn_frame = ttk.Frame(control_frame)
        btn_frame.pack(fill=tk.X, pady=5)

        ttk.Button(
            btn_frame, text="Обновить график", command=self._load_history_data
        ).pack(side=tk.LEFT, padx=5)
        ttk.Button(
            btn_frame, text="Экспорт в Excel", command=self._export_to_excel
        ).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Закрыть", command=self.window.destroy).pack(
            side=tk.RIGHT, padx=5
        )

        # Область для графика
        self.chart_frame = ttk.Frame(self.window)
        self.chart_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    def _create_skills_checkboxes(self, parent):
        """Создание чекбоксов для выбора навыков."""
        self.skills_canvas = tk.Canvas(parent, height=120)
        scrollbar = ttk.Scrollbar(
            parent, orient="vertical", command=self.skills_canvas.yview
        )
        self.skills_scrollable_frame = ttk.Frame(self.skills_canvas)

        self.skills_scrollable_frame.bind(
            "<Configure>",
            lambda e: self.skills_canvas.configure(
                scrollregion=self.skills_canvas.bbox("all")
            ),
        )

        self.skills_canvas.create_window(
            (0, 0), window=self.skills_scrollable_frame, anchor="nw"
        )
        self.skills_canvas.configure(yscrollcommand=scrollbar.set)

        self.skills_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    def _load_skills_list(self):
        """Загрузка списка навыков из БД."""
        if not os.path.exists(self.db_path):
            messagebox.showerror("Ошибка", "База данных не найдена")
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            c.execute(
                "SELECT skill_id, skill_name, task_type FROM skills ORDER BY task_type, skill_id"
            )
            skills = c.fetchall()

            # Создаем чекбоксы в сетке 3xN
            row, col = 0, 0
            for skill_id, skill_name, task_type in skills:
                var = tk.BooleanVar(value=True)  # По умолчанию все выбраны
                cb = ttk.Checkbutton(
                    self.skills_scrollable_frame,
                    text=f"Зад.{task_type}: {skill_name}",
                    variable=var,
                )
                cb.grid(row=row, column=col, sticky=tk.W, padx=5, pady=2)
                self.skill_vars[skill_id] = {
                    "var": var,
                    "name": skill_name,
                    "task_type": task_type,
                }

                col += 1
                if col >= 3:
                    col = 0
                    row += 1

            conn.close()

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить навыки: {e}")

    def _load_history_data(self):
        """Загрузка и отображение истории навыков."""
        if not os.path.exists(self.db_path):
            messagebox.showerror("Ошибка", "База данных не найдена")
            return

        if self.student_id is None:
            return

        # Получаем выбранные навыки
        selected_skill_ids = [
            skill_id for skill_id, data in self.skill_vars.items() if data["var"].get()
        ]

        if not selected_skill_ids:
            messagebox.showwarning("Внимание", "Выберите хотя бы один навык")
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            # Получаем историю тестов
            c.execute(
                """
                SELECT test_date, total_score, grade, skills
                FROM test_history
                WHERE student_id = ?
                ORDER BY test_date
            """,
                (self.student_id,),
            )

            history_rows = c.fetchall()
            conn.close()

            if not history_rows:
                messagebox.showinfo("Информация", "Нет данных о пройденных тестах")
                return

            # Парсим навыки и строим график
            self._plot_skills_chart(history_rows, selected_skill_ids)

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить историю: {e}")

    def _plot_skills_chart(self, history_rows, selected_skill_ids):
        """Построение графика изменения навыков."""
        # Очищаем предыдущий график
        for widget in self.chart_frame.winfo_children():
            widget.destroy()

        # Подготовка данных
        dates = []
        skills_data = {skill_id: [] for skill_id in selected_skill_ids}
        scores = []

        for test_date, total_score, grade, skills_json in history_rows:
            dates.append(test_date)
            scores.append(total_score)

            try:
                skills = json.loads(skills_json) if skills_json else {}
                for skill_id in selected_skill_ids:
                    skill_value = float(skills.get(str(skill_id), 0.0))
                    skills_data[skill_id].append(
                        skill_value * 10
                    )  # Преобразуем 0-1 в 0-10 для наглядности
            except:
                for skill_id in selected_skill_ids:
                    skills_data[skill_id].append(0)

        # Создаем график
        fig = Figure(figsize=(11, 5), facecolor="white")

        # График баллов
        ax1 = fig.add_subplot(211)
        ax1.plot(dates, scores, "g-", linewidth=2, marker="o", label="Баллы")
        ax1.set_ylabel("Баллы", fontsize=10, fontweight="bold")
        ax1.set_title(
            f"{self.student_name} ({self.class_name} класс) - История результатов",
            fontsize=12,
            fontweight="bold",
            color="blue",
        )
        ax1.legend(loc="upper left")
        ax1.grid(True, alpha=0.3)
        ax1.set_xticks(range(len(dates)))
        ax1.set_xticklabels(dates, rotation=45, ha="right", fontsize=8)

        # График навыков
        ax2 = fig.add_subplot(212)
        colors = [
            "red",
            "blue",
            "orange",
            "purple",
            "brown",
            "pink",
            "gray",
            "olive",
            "cyan",
            "yellow",
        ]

        for idx, skill_id in enumerate(selected_skill_ids):
            color = colors[idx % len(colors)]
            skill_name = self.skill_vars[skill_id]["name"]
            ax2.plot(
                dates,
                skills_data[skill_id],
                color=color,
                linewidth=2,
                marker="o",
                label=f"Навык: {skill_name}",
            )

        ax2.set_ylabel("Уровень навыка (0-10)", fontsize=10, fontweight="bold")
        ax2.set_xlabel("Дата", fontsize=10, fontweight="bold")
        ax2.legend(loc="upper left", fontsize=8)
        ax2.grid(True, alpha=0.3)
        ax2.set_xticks(range(len(dates)))
        ax2.set_xticklabels(dates, rotation=45, ha="right", fontsize=8)
        ax2.set_ylim(0, 10)

        fig.tight_layout()

        # Встраиваем график
        canvas = FigureCanvasTkAgg(fig, master=self.chart_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def _export_to_excel(self):
        """Экспорт данных в Excel."""
        if not os.path.exists(self.db_path):
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            c.execute(
                """
                SELECT test_date, variant_number, total_score, grade
                FROM test_history
                WHERE student_id = ?
                ORDER BY test_date
            """,
                (self.student_id,),
            )

            history_rows = c.fetchall()
            conn.close()

            if not history_rows:
                messagebox.showinfo("Информация", "Нет данных для экспорта")
                return

            # Создаем DataFrame
            df = pd.DataFrame(
                history_rows, columns=["Дата", "Вариант", "Баллы", "Оценка"]
            )
            df.insert(0, "Ученик", f"{self.student_name} ({self.class_name} класс)")

            # Сохраняем в Excel
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"история_{self.student_name.replace(' ', '_')}_{timestamp}.xlsx"
            df.to_excel(filename, index=False, sheet_name="История тестов")

            messagebox.showinfo("Успех", f"Данные экспортированы в {filename}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось экспортировать данные: {e}")


# ============================================================================
# ОКНО ПРОСМОТРА ИСТОРИИ НАВЫКОВ КЛАССА
# ============================================================================
class ClassSkillHistoryWindow:
    """Окно отображения истории навыков всего класса."""

    def __init__(self, parent=None, class_name="", parent_frame=None):
        self.parent = parent
        self.filepath = filepath
        self.class_name = class_name
        self.db_path = filepath + "/database.db"
        self._embedded = parent_frame is not None

        if self._embedded:
            self.window = parent_frame
        else:
            self.window = tk.Toplevel(parent) if parent else tk.Tk()
            self.window.title(f"История навыков класса: {class_name}")
            self.window.geometry("1400x800")

        self.student_var = tk.StringVar()
        self.date_from_var = tk.StringVar()
        self.date_to_var = tk.StringVar()

        self._create_widgets()
        self._load_students_list()
        self._load_history_data()

    def _create_widgets(self):
        """Создание элементов управления."""
        # Панель фильтров
        filter_frame = ttk.LabelFrame(self.window, text="Фильтры", padding=10)
        filter_frame.pack(fill=tk.X, padx=10, pady=5)

        # Выбор ученика
        ttk.Label(filter_frame, text="Ученик:").grid(
            row=0, column=0, sticky=tk.W, padx=5, pady=5
        )
        self.student_combo = ttk.Combobox(
            filter_frame, textvariable=self.student_var, width=40, state="readonly"
        )
        self.student_combo.grid(row=0, column=1, sticky=tk.W, padx=5, pady=5)
        self.student_combo.bind(
            "<<ComboboxSelected>>", lambda e: self._load_history_data()
        )

        # Дата "С"
        ttk.Label(filter_frame, text="Дата (с):").grid(
            row=0, column=2, sticky=tk.W, padx=20, pady=5
        )
        self.date_from_entry = DateEntry(
            filter_frame,
            textvariable=self.date_from_var,
            width=12,
            date_pattern="yyyy-mm-dd",
        )
        self.date_from_entry.grid(row=0, column=3, padx=5, pady=5)

        # Дата "По"
        ttk.Label(filter_frame, text="Дата (по):").grid(
            row=0, column=4, sticky=tk.W, padx=10, pady=5
        )
        self.date_to_entry = DateEntry(
            filter_frame,
            textvariable=self.date_to_var,
            width=12,
            date_pattern="yyyy-mm-dd",
        )
        self.date_to_entry.grid(row=0, column=5, padx=5, pady=5)

        # Кнопки
        btn_frame = ttk.Frame(filter_frame)
        btn_frame.grid(row=0, column=6, padx=20)
        ttk.Button(btn_frame, text="Применить", command=self._load_history_data).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(
            btn_frame, text="Экспорт в Excel", command=self._export_to_excel
        ).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Закрыть", command=self.window.destroy).pack(
            side=tk.LEFT, padx=5
        )

        # Таблица с историей
        table_frame = ttk.LabelFrame(self.window, text="История тестов", padding=10)
        table_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        # Treeview
        columns = ("Дата", "Вариант", "Баллы", "Оценка", "Навыки")
        self.tree = ttk.Treeview(
            table_frame, columns=columns, show="headings", height=20
        )

        for col in columns:
            self.tree.heading(col, text=col)
            if col == "Навыки":
                self.tree.column(col, width=600)
            else:
                self.tree.column(col, width=100, anchor=tk.CENTER)

        scrollbar = ttk.Scrollbar(
            table_frame, orient=tk.VERTICAL, command=self.tree.yview
        )
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # Кнопка для просмотра графика ученика
        ttk.Button(
            self.window,
            text="Показать график выбранного ученика",
            command=self._show_student_chart,
        ).pack(pady=5)

    def _load_students_list(self):
        """Загрузка списка учеников класса."""
        if not os.path.exists(self.db_path):
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            c.execute(
                """
                SELECT DISTINCT th.student_id, th.lname, th.fname, th.och
                FROM test_history th
                WHERE th.class = ?
                ORDER BY th.lname, th.fname
            """,
                (self.class_name,),
            )

            students = c.fetchall()
            conn.close()

            students_list = [f"{row[1]} {row[2]} {row[3]}".strip() for row in students]
            self.student_combo["values"] = students_list
            if students_list:
                self.student_combo.set(students_list[0])

        except Exception as e:
            print(f"Ошибка загрузки учеников: {e}")

    def _load_history_data(self):
        """Загрузка и отображение истории тестов."""
        if not os.path.exists(self.db_path):
            return

        # Очищаем таблицу
        for item in self.tree.get_children():
            self.tree.delete(item)

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            # Фильтры
            selected_student = self.student_var.get()
            date_from = self.date_from_var.get()
            date_to = self.date_to_var.get()

            query = "SELECT test_date, variant_number, total_score, grade, skills, student_id, lname, fname, och FROM test_history WHERE class = ?"
            params = [self.class_name]

            if selected_student:
                # Разбиваем ФИО на части
                parts = selected_student.strip().split()
                if len(parts) >= 2:
                    lname = parts[0]
                    fname = parts[1]
                    query += " AND lname = ? AND fname = ?"
                    params.extend([lname, fname])

            if date_from:
                query += " AND test_date >= ?"
                params.append(date_from)

            if date_to:
                query += " AND test_date <= ?"
                params.append(date_to)

            query += " ORDER BY test_date DESC"

            c.execute(query, params)
            rows = c.fetchall()
            conn.close()

            # Загружаем навыки
            c_skills = sqlite3.connect(self.db_path)
            cur = c_skills.cursor()
            cur.execute("SELECT skill_id, skill_name FROM skills ORDER BY skill_id")
            skills_list = cur.fetchall()
            c_skills.close()

            for row in rows:
                (
                    test_date,
                    variant,
                    score,
                    grade,
                    skills_json,
                    student_id,
                    lname,
                    fname,
                    och,
                ) = row

                # Формируем строку с навыками
                skills_str = ""
                try:
                    skills = json.loads(skills_json) if skills_json else {}
                    skills_parts = []
                    for skill_id, skill_name in skills_list:
                        if str(skill_id) in skills:
                            val = (
                                float(skills[str(skill_id)]) * 10
                            )  # Преобразуем в 0-10
                            skills_parts.append(f"{skill_name}: {val:.1f}")
                    skills_str = " | ".join(skills_parts)
                except:
                    skills_str = "Ошибка загрузки"

                self.tree.insert(
                    "", tk.END, values=(test_date, variant, score, grade, skills_str)
                )

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить историю: {e}")

    def _show_student_chart(self):
        """Показать график выбранного ученика."""
        selected_item = self.tree.focus()
        if not selected_item:
            messagebox.showwarning("Внимание", "Выберите запись в таблице")
            return

        # Получаем данные выбранной записи
        values = self.tree.item(selected_item, "values")
        if not values:
            return

        # Находим ученика по ФИО
        selected_student = self.student_var.get()
        if not selected_student:
            messagebox.showwarning("Внимание", "Выберите ученика")
            return

        # Получаем ID ученика
        if not os.path.exists(self.db_path):
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            parts = selected_student.strip().split()
            lname = parts[0]
            fname = parts[1] if len(parts) > 1 else ""

            c.execute(
                """
                SELECT DISTINCT student_id, class
                FROM test_history
                WHERE lname = ? AND fname = ? AND class = ?
            """,
                (lname, fname, self.class_name),
            )

            row = c.fetchone()
            conn.close()

            if row:
                student_id, class_name = row
                # Открываем окно с графиком
                StudentSkillHistoryWindow(
                    parent=self.window,
                    student_id=student_id,
                    student_name=selected_student,
                    class_name=class_name,
                )
            else:
                messagebox.showerror("Ошибка", "Не удалось найти ученика в базе данных")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось открыть график: {e}")

    def _export_to_excel(self):
        """Экспорт данных в Excel."""
        if not os.path.exists(self.db_path):
            return

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            query = "SELECT test_date, lname, fname, och, variant_number, total_score, grade FROM test_history WHERE class = ? ORDER BY test_date"
            params = [self.class_name]

            c.execute(query, params)
            rows = c.fetchall()
            conn.close()

            if not rows:
                messagebox.showinfo("Информация", "Нет данных для экспорта")
                return

            # Создаем DataFrame
            df = pd.DataFrame(
                rows,
                columns=[
                    "Дата",
                    "Фамилия",
                    "Имя",
                    "Отчество",
                    "Вариант",
                    "Баллы",
                    "Оценка",
                ],
            )
            df.insert(0, "Класс", self.class_name)

            # Сохраняем в Excel
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"класс_{self.class_name}_история_{timestamp}.xlsx"
            df.to_excel(filename, index=False, sheet_name=f"Класс {self.class_name}")

            messagebox.showinfo("Успех", f"Данные экспортированы в {filename}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось экспортировать данные: {e}")


# ============================================================================
# ОКНО ПРОСМОТРА ДИНАМИКИ НАВЫКОВ УЧЕНИКА
# ============================================================================
class SkillDynamicsWindow:
    """Окно отображения динамики навыков ученика между двумя датами."""

    def __init__(self, parent=None, parent_frame=None):
        self.parent = parent
        self.filepath = filepath
        self.db_path = filepath + "/database.db"
        self.txt_path = filepath + "/ucheniki.txt"
        self._embedded = parent_frame is not None

        if self._embedded:
            self.window = parent_frame
        else:
            self.window = tk.Toplevel(parent) if parent else tk.Tk()
            self.window.title("Динамика навыков ученика")
            self.window.geometry("1400x900")
            _maximize_window(self.window)

        self.all_classes = {}
        self.date_from_var = tk.StringVar()
        self.date_to_var = tk.StringVar()

        # Устанавливаем даты по умолчанию: месяц назад и сегодня
        today = datetime.now()
        month_ago = today - timedelta(days=30)
        self.date_to_var.set(today.strftime("%Y-%m-%d"))
        self.date_from_var.set(month_ago.strftime("%Y-%m-%d"))

        self._create_filter_bar()
        self._create_content_area()
        self._load_classes()

    def _create_filter_bar(self):
        """Создание панели выбора ученика и дат."""
        filter_frame = ttk.LabelFrame(self.window, text="Фильтры", padding=10)
        filter_frame.pack(fill=tk.X, padx=10, pady=5)

        # Первая строка: выбор ученика
        ttk.Label(filter_frame, text="Класс:").grid(
            row=0, column=0, sticky=tk.W, padx=5, pady=5
        )
        self.class_cb = ttk.Combobox(filter_frame, state="readonly", width=12)
        self.class_cb.grid(row=0, column=1, padx=5, pady=5)

        ttk.Label(filter_frame, text="Фамилия:").grid(
            row=0, column=2, sticky=tk.W, padx=5, pady=5
        )
        self.surname_cb = ttk.Combobox(filter_frame, state="readonly", width=16)
        self.surname_cb.grid(row=0, column=3, padx=5, pady=5)

        ttk.Label(filter_frame, text="Имя:").grid(
            row=0, column=4, sticky=tk.W, padx=5, pady=5
        )
        self.name_cb = ttk.Combobox(filter_frame, state="readonly", width=14)
        self.name_cb.grid(row=0, column=5, padx=5, pady=5)

        ttk.Label(filter_frame, text="Отчество:").grid(
            row=0, column=6, sticky=tk.W, padx=5, pady=5
        )
        self.patr_cb = ttk.Combobox(filter_frame, state="readonly", width=16)
        self.patr_cb.grid(row=0, column=7, padx=5, pady=5)

        # Вторая строка: даты и кнопки
        ttk.Label(filter_frame, text="Дата (с):", font=("Arial", 10, "bold")).grid(
            row=1, column=0, sticky=tk.W, padx=5, pady=5
        )
        self.date_from_entry = DateEntry(
            filter_frame,
            textvariable=self.date_from_var,
            width=12,
            date_pattern="yyyy-mm-dd",
        )
        self.date_from_entry.grid(row=1, column=1, padx=5, pady=5)

        ttk.Label(filter_frame, text="Дата (по):", font=("Arial", 10, "bold")).grid(
            row=1, column=2, sticky=tk.W, padx=10, pady=5
        )
        self.date_to_entry = DateEntry(
            filter_frame,
            textvariable=self.date_to_var,
            width=12,
            date_pattern="yyyy-mm-dd",
        )
        self.date_to_entry.grid(row=1, column=3, padx=5, pady=5)

        # Кнопки
        btn_frame = ttk.Frame(filter_frame)
        btn_frame.grid(row=1, column=4, columnspan=4, padx=10)
        ttk.Button(
            btn_frame,
            text="Показать динамику",
            command=self._load_history_data,
            width=20,
        ).pack(side=tk.LEFT, padx=5)
        ttk.Button(
            btn_frame, text="Закрыть", command=self.window.destroy, width=12
        ).pack(side=tk.LEFT, padx=5)

        # Привязка событий
        self.class_cb.bind("<<ComboboxSelected>>", self._update_surnames)
        self.surname_cb.bind("<<ComboboxSelected>>", self._on_surname_selected)
        self.name_cb.bind("<<ComboboxSelected>>", self._update_patrs)

    def _create_content_area(self):
        """Создание области для отображения динамики навыков."""
        self.content_frame = ttk.Frame(self.window)
        self.content_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    def _read_classes(self):
        """Чтение классов из файла учеников."""
        classes = {}
        try:
            with open(self.txt_path, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 6:
                        kl = parts[0].strip()
                        ln = parts[1].strip()
                        fn = parts[2].strip()
                        oc = parts[3].strip()
                        try:
                            eid = int(parts[5])
                        except:
                            eid = None
                        if kl not in classes:
                            classes[kl] = {}
                        if ln not in classes[kl]:
                            classes[kl][ln] = []
                        classes[kl][ln].append((fn, oc, eid))
        except Exception as e:
            print(f"Ошибка чтения файла учеников: {e}")
        return classes

    def _load_classes(self):
        """Загрузка классов и установка значений."""
        self.all_classes = self._read_classes()
        self.class_cb["values"] = sorted(self.all_classes.keys())
        if self.all_classes:
            self.class_cb.set(sorted(self.all_classes.keys())[0])
            self._update_surnames()

    def _update_surnames(self, e=None):
        """Обновление списка фамилий."""
        kl = self.class_cb.get()
        surnames = sorted(self.all_classes.get(kl, {}).keys())
        self.surname_cb["values"] = surnames
        self.surname_cb.set("")
        self.name_cb.set("")
        self.patr_cb.set("")
        self.name_cb["values"] = []
        self.patr_cb["values"] = []

    def _on_surname_selected(self, e=None):
        """При выборе фамилии — автоподстановка имени/отчества."""
        kl = self.class_cb.get()
        ln = self.surname_cb.get()
        entries = self.all_classes.get(kl, {}).get(ln, [])

        if len(entries) == 1:
            # Один ученик — автоподстановка
            fn, oc, _ = entries[0]
            self.name_cb["values"] = [fn]
            self.name_cb.set(fn)
            self.patr_cb["values"] = [oc]
            self.patr_cb.set(oc)
        else:
            # Несколько — список имён
            names = sorted(set(entry[0] for entry in entries))
            self.name_cb["values"] = names
            self.name_cb.set("")
            self.patr_cb.set("")
            self.patr_cb["values"] = []

    def _update_patrs(self, e=None):
        """Обновление отчеств при выборе имени."""
        kl = self.class_cb.get()
        ln = self.surname_cb.get()
        fn = self.name_cb.get()
        entries = self.all_classes.get(kl, {}).get(ln, [])
        patrs = sorted(set(entry[1] for entry in entries if entry[0] == fn))
        self.patr_cb["values"] = patrs
        if len(patrs) == 1:
            self.patr_cb.set(patrs[0])
        else:
            self.patr_cb.set("")

    def _get_selected_student_data(self):
        """Получить данные выбранного ученика из statistic.txt."""
        kl = self.class_cb.get()
        ln = self.surname_cb.get()
        fn = self.name_cb.get()
        oc = self.patr_cb.get()

        if not all([kl, ln, fn]):
            return None, None, None

        # Ищем данные ученика в statistic.txt
        statistic_file = self.filepath + "/variant/statistic.txt"
        if not os.path.exists(statistic_file):
            return None, None, None

        try:
            student_tests = []

            with open(statistic_file, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("|")
                    if len(parts) < 50:
                        continue

                    # Пропускаем заблокированные записи
                    if parts[0].startswith("#"):
                        continue

                    # Проверяем класс
                    record_class = parts[3].strip()
                    record_lname = parts[4].strip()
                    record_fname = parts[5].strip()

                    if record_class != kl or record_lname != ln or record_fname != fn:
                        continue

                    # Это наш ученик - сохраняем данные
                    test_date = parts[2].strip()

                    # Результаты заданий (поля 27-36, задания 1-10)
                    task_results = {}
                    for i in range(10):
                        val = parts[27 + i].strip()
                        task_results[i + 1] = int(val) if val in ["0", "1"] else 0

                    # Поле 51: номера заданий, где использовалась теория (через запятую или пробел)
                    theory_used_tasks = set()
                    if len(parts) > 51:
                        theory_field = parts[51].strip()
                        if theory_field:
                            # Разбираем формат "1,3,5" или "1 3 5" или "1;3;5"
                            for sep in [",", ";", " "]:
                                if sep in theory_field:
                                    try:
                                        theory_used_tasks = set(
                                            int(x.strip())
                                            for x in theory_field.split(sep)
                                            if x.strip().isdigit()
                                        )
                                        break
                                    except:
                                        pass
                            # Если не разобралось, пробуем одно число
                            if not theory_used_tasks and theory_field.isdigit():
                                theory_used_tasks.add(int(theory_field))

                    # DEBUG: покажем сырые данные первого найденного теста
                    if len(student_tests) == 0:
                        print(f"DEBUG: ПЕРВЫЙ ТЕСТ - date: {test_date}")
                        print(f"DEBUG: ПЕРВЫЙ ТЕСТ - parts[27:37]: {parts[27:37]}")
                        print(
                            f"DEBUG: ПЕРВЫЙ ТЕСТ - parts[51] (теория): {parts[51] if len(parts) > 51 else 'НЕТ'}"
                        )
                        print(f"DEBUG: ПЕРВЫЙ ТЕСТ - task_results: {task_results}")
                        print(
                            f"DEBUG: ПЕРВЫЙ ТЕСТ - theory_used_tasks: {theory_used_tasks}"
                        )
                        print(f"DEBUG: ПЕРВЫЙ ТЕСТ - variant: {parts[0].strip()}")

                    total_score = parts[48].strip() if len(parts) > 48 else "0"
                    grade = parts[49].strip() if len(parts) > 49 else ""
                    variant = parts[0].strip()

                    student_tests.append(
                        {
                            "date": test_date,
                            "tasks": task_results,
                            "theory_used": theory_used_tasks,
                            "score": total_score,
                            "grade": grade,
                            "variant": variant,
                        }
                    )

            # Сортируем по дате
            student_tests.sort(key=lambda x: x["date"])

            # ОТЛАДКА: выводим информацию о найденных тестах
            print(f"DEBUG: Найдено тестов у ученика: {len(student_tests)}")
            if student_tests:
                print(f"DEBUG: Первый тест: {student_tests[0]['date']}")
                print(f"DEBUG: Последний тест: {student_tests[-1]['date']}")
                print(f"DEBUG: Пример tasks: {student_tests[-1]['tasks']}")

            return student_tests, ln, fn

        except Exception as e:
            print(f"Ошибка чтения statistic.txt: {e}")
            return None, None, None

    def _calculate_cumulative_skills(self, all_tests, up_to_date=None):
        """
        Вычислить кумулятивные навыки ученика по всем тестам до определённой даты.

        Логика:
        - Начинаем с 0
        - Проходим все тесты по порядку
        - Для каждого теста применяем +0.2/-0.15/-0.2 к текущим навыкам
        - up_to_date: если указано, считаем только тесты до этой даты
        """
        import sys

        if not os.path.exists(self.db_path):
            print(f"DEBUG: База данных НЕ найдена: {self.db_path}", flush=True)
            sys.stdout.flush()
            return {}

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()

            # Проверяем таблицу task_skills
            c.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='task_skills'"
            )
            if not c.fetchone():
                print("DEBUG: Таблица task_skills НЕ существует в БД!", flush=True)
                sys.stdout.flush()
                conn.close()
                return {}

            c.execute("SELECT COUNT(*) FROM task_skills")
            count = c.fetchone()[0]
            print(f"DEBUG: task_skills количество записей: {count}", flush=True)

            if count == 0:
                print("DEBUG: Таблица task_skills ПУСТАЯ!", flush=True)
                sys.stdout.flush()
                conn.close()
                return {}

            # Получаем все навыки для каждого задания
            c.execute("""
                SELECT ts.task_id, ts.skill_id, s.skill_name, s.task_type
                FROM task_skills ts
                JOIN skills s ON ts.skill_id = s.skill_id
                ORDER BY s.task_type, s.skill_id
            """)

            task_skills_map = c.fetchall()

            # Создаём маппинг: номер задания → список (skill_id, skill_name, task_type)
            task_to_skills = {}
            for task_id, skill_id, skill_name, task_type in task_skills_map:
                try:
                    task_num = int(task_id.split("/")[0])
                except:
                    continue

                if task_num not in task_to_skills:
                    task_to_skills[task_num] = []
                task_to_skills[task_num].append((skill_id, skill_name, task_type))

            print(
                f"DEBUG: task_to_skills содержит {len(task_to_skills)} заданий с навыками",
                flush=True,
            )
            sys.stdout.flush()

            # Фильтруем тесты по дате, если указано
            if up_to_date:
                tests_to_process = [t for t in all_tests if t["date"] <= up_to_date]
                print(
                    f"DEBUG: Обрабатываем {len(tests_to_process)} тестов до {up_to_date}",
                    flush=True,
                )
            else:
                tests_to_process = all_tests
                print(
                    f"DEBUG: Обрабатываем все {len(tests_to_process)} тестов",
                    flush=True,
                )

            # Начинаем с 0 и последовательно применяем изменения
            student_skills = {}

            for test in tests_to_process:
                task_results = test["tasks"]
                theory_used = test.get("theory_used", set())

                for task_num, is_solved in task_results.items():
                    if task_num not in task_to_skills:
                        continue

                    used_theory = task_num in theory_used

                    for skill_id, skill_name, task_type in task_to_skills[task_num]:
                        skill_key = str(skill_id)

                        if skill_key not in student_skills:
                            student_skills[skill_key] = 0.0

                        if is_solved == 1:
                            if used_theory:
                                delta = +0.15
                            else:
                                delta = +0.2
                        else:
                            delta = 0.0

                        student_skills[skill_key] += delta
                        # Ограничиваем [0, 1]
                        student_skills[skill_key] = max(
                            0.0, min(1.0, student_skills[skill_key])
                        )

            print(
                f"DEBUG: Кумулятивные навыки: {len(student_skills)} навыков", flush=True
            )
            if student_skills:
                # Показываем навыки с ненулевыми значениями
                nonzero = {k: v for k, v in student_skills.items() if v > 0}
                print(
                    f"DEBUG: Ненулевые навыки (first 5): {dict(list(nonzero.items())[:5])}",
                    flush=True,
                )

            conn.close()
            return student_skills

        except Exception as e:
            print(f"Ошибка вычисления кумулятивных навыков: {e}", flush=True)
            import traceback

            traceback.print_exc()
            sys.stdout.flush()
            return {}

    def _load_history_data(self):
        """Загрузка и отображение динамики навыков из statistic.txt."""
        student_tests, lname, fname = self._get_selected_student_data()

        if student_tests is None or len(student_tests) == 0:
            messagebox.showinfo(
                "Информация",
                "У ученика нет пройденных тестов в statistic.txt\n\n"
                "Возможно, ученик еще не проходил тестирование.",
            )
            return

        date_from = self.date_from_var.get()
        date_to = self.date_to_var.get()

        if not date_from or not date_to:
            messagebox.showwarning("Внимание", "Выберите обе даты")
            return

        try:
            datetime.strptime(date_from, "%Y-%m-%d")
            datetime.strptime(date_to, "%Y-%m-%d")
        except ValueError:
            messagebox.showerror("Ошибка", "Неверный формат даты")
            return

        if date_from > date_to:
            messagebox.showwarning(
                "Внимание", "Начальная дата должна быть меньше конечной"
            )
            return

        # Фильтруем тесты по периоду
        tests_in_period = []
        for test in student_tests:
            test_date = test["date"]
            if date_from <= test_date <= date_to:
                tests_in_period.append(test)

        if len(tests_in_period) == 0:
            messagebox.showinfo(
                "Информация",
                f"Нет пройденных тестов в период с {date_from} по {date_to}.\n"
                f"Всего тестов у ученика: {len(student_tests)}\n"
                f"Попробуйте расширить период.",
            )
            return

        print(f"DEBUG: Найдено тестов в период: {len(tests_in_period)}")
        print(f"DEBUG: Первый тест: {tests_in_period[0]['date']}")
        print(f"DEBUG: Последний тест: {tests_in_period[-1]['date']}")

        # Вычисляем кумулятивные навыки:
        # "Начало" = навыки до date_from (все тесты ДО начальной даты)
        # "Конец" = навыки до date_to (все тесты ДО конечной даты включительно)

        print(
            f"DEBUG: Вычисляем кумулятивные навыки НАЧАЛО (все тесты до {date_from})..."
        )
        skills_start = self._calculate_cumulative_skills(
            student_tests, up_to_date=date_from
        )

        print(f"DEBUG: Вычисляем кумулятивные навыки КОНЕЦ (все тесты до {date_to})...")
        skills_end = self._calculate_cumulative_skills(
            student_tests, up_to_date=date_to
        )

        print(f"DEBUG: skills_start keys (first 5): {list(skills_start.keys())[:5]}")
        print(
            f"DEBUG: skills_start values (first 5): {list(skills_start.values())[:5]}"
        )
        print(f"DEBUG: skills_end keys (first 5): {list(skills_end.keys())[:5]}")
        print(f"DEBUG: skills_end values (first 5): {list(skills_end.values())[:5]}")

        # Получаем ФИО для заголовка
        student_name = (
            f"{self.surname_cb.get()} {self.name_cb.get()} {self.patr_cb.get()}"
        )
        class_name = self.class_cb.get()

        # Получаем список всех навыков из БД
        skills_list = []
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute(
                "SELECT skill_id, skill_name, task_type FROM skills ORDER BY task_type, skill_id"
            )
            skills_list = c.fetchall()
            conn.close()
        except Exception as e:
            print(f"Ошибка чтения списка навыков: {e}")
            messagebox.showerror("Ошибка", f"Не удалось загрузить список навыков: {e}")
            return

        if not skills_list:
            messagebox.showinfo(
                "Информация", "В базе данных нет навыков. Проверьте базу database.db"
            )
            return

        # Собираем данные о динамике каждого навыка по всем тестам
        skills_timeline = {}  # skill_id -> { 'name': str, 'type': str, 'values': [(date, value), ...] }

        # Проходим все тесты ученика последовательно и считаем кумулятивные навыки
        running_skills = {}
        for test in student_tests:
            test_date = test["date"]
            task_results = test["tasks"]
            theory_used = test.get("theory_used", set())

            # Получаем навыки для заданий этого теста
            if not os.path.exists(self.db_path):
                continue

            try:
                conn = sqlite3.connect(self.db_path)
                c = conn.cursor()
                c.execute("""
                    SELECT ts.task_id, ts.skill_id, s.skill_name, s.task_type
                    FROM task_skills ts JOIN skills s ON ts.skill_id = s.skill_id
                """)
                task_skills = c.fetchall()
                conn.close()

                # Применяем изменения за этот тест
                for task_id, skill_id, skill_name, task_type in task_skills:
                    try:
                        task_num = int(task_id.split("/")[0])
                    except:
                        continue

                    if task_num not in task_results:
                        continue

                    skill_key = str(skill_id)
                    if skill_key not in running_skills:
                        running_skills[skill_key] = 0.0

                    is_solved = task_results[task_num]
                    if is_solved == 1:
                        delta = 0.15 if task_num in theory_used else 0.2
                    else:
                        delta = 0.0

                    running_skills[skill_key] = max(
                        0.0, min(1.0, running_skills[skill_key] + delta)
                    )

                # Записываем состояние на эту дату
                for sid, val in running_skills.items():
                    if sid not in skills_timeline:
                        name = next(
                            (n for _, s, n, _ in task_skills if str(s) == sid),
                            "Неизвестно",
                        )
                        ttype = next(
                            (t for _, s, _, t in task_skills if str(s) == sid), 0
                        )
                        skills_timeline[sid] = {
                            "name": name,
                            "type": ttype,
                            "values": [],
                        }
                    skills_timeline[sid]["values"].append((test_date, round(val, 2)))

            except Exception as e:
                print(f"Ошибка сбора таймлайна: {e}")

        # Фильтруем только ненулевые навыки
        nonzero_skills = {
            sid: data
            for sid, data in skills_timeline.items()
            if any(v > 0 for _, v in data["values"])
        }

        print(f"DEBUG: Ненулевых навыков: {len(nonzero_skills)}")

        # Очищаем предыдущий контент
        for widget in self.content_frame.winfo_children():
            widget.destroy()

        # Создаем Canvas с прокруткой (мышкой + колёсиком)
        canvas = tk.Canvas(self.content_frame, highlightthickness=0, bg="white")
        scrollbar = ttk.Scrollbar(
            self.content_frame, orient="vertical", command=canvas.yview
        )
        scrollable_frame = tk.Frame(canvas, bg="white")

        scrollable_frame.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas_window = canvas.create_window(
            (0, 0), window=scrollable_frame, anchor="nw"
        )
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # Привязка колёсика мыши
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)
        canvas.bind("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
        canvas.bind("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))

        # Заголовок
        title_label = tk.Label(
            scrollable_frame,
            text=f"Динамика навыков: {student_name} ({class_name} класс)",
            font=("Arial", 16, "bold"),
            bg="white",
        )
        title_label.pack(pady=(10, 5))

        period_label = tk.Label(
            scrollable_frame,
            text=f"Период: {date_from} → {date_to}  |  Пройдено тестов: {len(tests_in_period)}  |  Навыков с изменениями: {len(nonzero_skills)}",
            font=("Arial", 12),
            bg="white",
        )
        period_label.pack(pady=(0, 15))

        # Сортируем навыки по типу и имени, фильтруем только изменившиеся
        sorted_skills = sorted(
            nonzero_skills.items(), key=lambda x: (x[1]["type"], x[1]["name"])
        )
        sorted_skills = [
            (sid, data)
            for sid, data in sorted_skills
            if abs(skills_end.get(sid, 0) - skills_start.get(sid, 0)) > 0.01
        ]

        print(f"DEBUG: Навыков с изменениями: {len(sorted_skills)}")

        # Для каждого навыка рисуем мини-график
        for idx, (skill_id, skill_data) in enumerate(sorted_skills):
            card = tk.Frame(scrollable_frame, bg="#f8fafc", relief=tk.RAISED, bd=1)
            card.pack(fill=tk.X, padx=15, pady=4)

            # Заголовок карточки
            header = tk.Frame(card, bg="#f8fafc")
            header.pack(fill=tk.X, padx=8, pady=4)

            tk.Label(
                header,
                text=f"Зад.{skill_data['type']}: {skill_data['name']}",
                font=("Arial", 11, "bold"),
                bg="#f8fafc",
                anchor=tk.W,
            ).pack(side=tk.LEFT, fill=tk.X, expand=True)

            start_val = skills_start.get(skill_id, 0)
            end_val = skills_end.get(skill_id, 0)
            diff = end_val - start_val

            if diff > 0.01:
                color, arrow_s = "#10b981", "▲"
            elif diff < -0.01:
                color, arrow_s = "#ef4444", "▼"
            else:
                color, arrow_s = "#6b7280", "▶"

            tk.Label(
                header,
                text=f"{start_val:.2f} → {end_val:.2f} ({arrow_s}{diff:+.2f})",
                font=("Arial", 11, "bold"),
                fg=color,
                bg="#f8fafc",
            ).pack(side=tk.RIGHT)

            # График
            fig = Figure(figsize=(8.5, 1.6), dpi=85)
            fig.patch.set_facecolor("#f8fafc")
            ax = fig.add_subplot(111)
            ax.set_facecolor("#f8fafc")

            dates = [d for d, v in skill_data["values"]]
            values = [v for d, v in skill_data["values"]]

            # Фильтруем по периоду
            in_period = [
                (d, v) for d, v in zip(dates, values) if date_from <= d <= date_to
            ]
            if in_period:
                p_dates, p_values = zip(*in_period)
                ax.plot(
                    p_dates,
                    p_values,
                    marker="o",
                    linewidth=2,
                    color=color,
                    markersize=5,
                )
                ax.fill_between(p_dates, p_values, alpha=0.15, color=color)
            else:
                ax.plot(
                    dates, values, marker="o", linewidth=2, color="#999", markersize=4
                )

            ax.set_ylim(-0.05, 1.05)
            ax.grid(True, alpha=0.3)
            ax.tick_params(axis="x", rotation=45, labelsize=7)
            ax.tick_params(axis="y", labelsize=8)
            ax.set_ylabel("Значение", fontsize=8, color="#666")

            for spine in ax.spines.values():
                spine.set_color("#ddd")

            fig.tight_layout(pad=0.5)
            fig_canvas = FigureCanvasTkAgg(fig, master=card)
            fig_canvas.draw()
            fig_canvas.get_tk_widget().pack(fill=tk.X, padx=5, pady=(0, 5))

        # Итоговая статистика
        stats_frame = tk.Frame(scrollable_frame, bg="white")
        stats_frame.pack(fill=tk.X, padx=20, pady=15)

        improved = sum(
            1
            for sid, data in sorted_skills
            if skills_end.get(sid, 0) - skills_start.get(sid, 0) > 0.01
        )
        declined = sum(
            1
            for sid, data in sorted_skills
            if skills_end.get(sid, 0) - skills_start.get(sid, 0) < -0.01
        )
        unchanged = len(sorted_skills) - improved - declined

        tk.Label(
            stats_frame,
            text=f"Улучшено: {improved}  |  Ухудшено: {declined}  |  Без изменений: {unchanged}",
            font=("Arial", 13, "bold"),
            fg="#2c3e50",
            bg="white",
        ).pack(pady=10)

        print(f"DEBUG: Динамика успешно отображена!")


# ============================================================================
# АНАЛИТИКА НАВЫКОВ ДЛЯ УЧИТЕЛЯ/АДМИНИСТРАТОРА
# ============================================================================
class SkillAnalyticsWindow:
    """Окно аналитики навыков для учителя/администратора."""

    def __init__(self, parent=None, parent_frame=None):
        self.parent = parent
        self.filepath = filepath
        self.db_path = filepath + "/database.db"
        self.txt_path = filepath + "/ucheniki.txt"
        self._embedded = parent_frame is not None

        if self._embedded:
            self.window = parent_frame
        else:
            self.window = tk.Toplevel(parent) if parent else tk.Tk()
            self.window.title("Аналитика навыков")
            _maximize_window(self.window)

        # Главный контейнер
        self.main_container = tk.Frame(self.window, bg="white")
        self.main_container.pack(fill=tk.BOTH, expand=True)

        # Панель управления
        ctrl_panel = self._create_control_panel()
        ctrl_panel.pack(fill=tk.X, side=tk.TOP)

        # Вкладки
        self.tab_view = ttk.Notebook(self.main_container)
        self.tab_view.pack(fill=tk.BOTH, expand=True, padx=8, pady=5)

        self.heat_tab = ttk.Frame(self.tab_view)
        self.tab_view.add(self.heat_tab, text="🔥 Тепловая карта")

        self.rating_tab = ttk.Frame(self.tab_view)
        self.tab_view.add(self.rating_tab, text="📊 Рейтинг проблемных")

        self.progress_tab = ttk.Frame(self.tab_view)
        self.tab_view.add(self.progress_tab, text="✅ Прогресс освоения")

        self.compare_tab = ttk.Frame(self.tab_view)
        self.tab_view.add(self.compare_tab, text="👥 Сравнение учеников")

        self._create_heatmap_tab(self.heat_tab)
        self._create_rating_tab(self.rating_tab)
        self._create_progress_tab(self.progress_tab)
        self._create_compare_tab(self.compare_tab)

    def _create_control_panel(self):
        """Создать панель управления с периодом и кнопками."""
        panel = tk.Frame(self.main_container, bg="#1e293b", height=65)
        panel.pack_propagate(False)

        # Левая часть - фильтр
        left_frame = tk.Frame(panel, bg="#1e293b")
        left_frame.pack(side=tk.LEFT, fill=tk.Y, padx=15)

        tk.Label(
            left_frame,
            text="📅 Период:",
            bg="#1e293b",
            fg="white",
            font=("Segoe UI", 13, "bold"),
        ).pack(side=tk.LEFT, padx=12)

        self.date_from_var = tk.StringVar()
        self.date_to_var = tk.StringVar()

        today = datetime.now()
        year_ago = today - timedelta(days=365)
        self.date_from_var.set(year_ago.strftime("%Y-%m-%d"))
        self.date_to_var.set(today.strftime("%Y-%m-%d"))

        tk.Label(
            left_frame, text="С:", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 12)
        ).pack(side=tk.LEFT, padx=8)
        self.date_from_entry = DateEntry(
            left_frame,
            textvariable=self.date_from_var,
            width=12,
            date_pattern="yyyy-mm-dd",
            font=("Segoe UI", 12),
        )
        self.date_from_entry.pack(side=tk.LEFT, padx=4)

        tk.Label(
            left_frame, text="По:", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 12)
        ).pack(side=tk.LEFT, padx=8)
        self.date_to_entry = DateEntry(
            left_frame,
            textvariable=self.date_to_var,
            width=12,
            date_pattern="yyyy-mm-dd",
            font=("Segoe UI", 12),
        )
        self.date_to_entry.pack(side=tk.LEFT, padx=4)

        tk.Button(
            left_frame,
            text="✅ Применить",
            command=self._refresh_all,
            bg="#4a90e2",
            fg="white",
            font=("Segoe UI", 12, "bold"),
            relief=tk.FLAT,
            padx=20,
            pady=5,
        ).pack(side=tk.LEFT, padx=20)

        # Правая часть - кнопки экспорта
        right_frame = tk.Frame(panel, bg="#1e293b")
        right_frame.pack(side=tk.RIGHT, fill=tk.Y, padx=15)

        tk.Button(
            right_frame,
            text="💾 Сохранить PDF",
            command=self._save_to_pdf,
            bg="#10b981",
            fg="white",
            font=("Segoe UI", 12, "bold"),
            relief=tk.FLAT,
            padx=20,
            pady=5,
        ).pack(side=tk.LEFT, padx=8)
        tk.Button(
            right_frame,
            text="🖨 Печать",
            command=self._print_report,
            bg="#8b5cf6",
            fg="white",
            font=("Segoe UI", 12, "bold"),
            relief=tk.FLAT,
            padx=20,
            pady=5,
        ).pack(side=tk.LEFT, padx=8)

        return panel

    def _get_current_students(self):
        """Получить множество текущих учеников из ucheniki.txt."""
        current = set()
        try:
            with open(self.txt_path, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 3:
                        current.add(
                            (parts[0].strip(), parts[1].strip(), parts[2].strip())
                        )
        except:
            pass
        return current

    def _refresh_all(self):
        """Обновить все вкладки при изменении периода."""
        for tab in [
            self.heat_tab,
            self.rating_tab,
            self.progress_tab,
            self.compare_tab,
        ]:
            for w in tab.winfo_children():
                w.destroy()

        self._create_heatmap_tab(self.heat_tab)
        self._create_rating_tab(self.rating_tab)
        self._create_progress_tab(self.progress_tab)
        self._create_compare_tab(self.compare_tab)

    def _get_all_students_tests(self):
        """Загрузить все тесты всех учеников из statistic.txt (с фильтрацией по периоду)."""
        statistic_file = self.filepath + "/variant/statistic.txt"
        students_data = {}

        # Получаем период
        date_from = self.date_from_var.get()
        date_to = self.date_to_var.get()

        if not os.path.exists(statistic_file):
            return students_data

        try:
            with open(statistic_file, "r", encoding="cp1251") as f:
                for line in f:
                    parts = line.strip().split("|")
                    if len(parts) < 50:
                        continue
                    if parts[0].startswith("#"):
                        continue

                    kl = parts[3].strip()
                    lname = parts[4].strip()
                    fname = parts[5].strip()
                    test_date = parts[2].strip()

                    # Фильтрация по периоду
                    if date_from and test_date < date_from:
                        continue
                    if date_to and test_date > date_to:
                        continue

                    task_results = {}
                    for i in range(10):
                        val = parts[27 + i].strip()
                        task_results[i + 1] = int(val) if val in ["0", "1"] else 0

                    theory_used = set()
                    if len(parts) > 51:
                        theory_field = parts[51].strip()
                        if theory_field:
                            for sep in [",", ";", " "]:
                                if sep in theory_field:
                                    try:
                                        theory_used = set(
                                            int(x.strip())
                                            for x in theory_field.split(sep)
                                            if x.strip().isdigit()
                                        )
                                        break
                                    except:
                                        pass
                            if not theory_used and theory_field.isdigit():
                                theory_used.add(int(theory_field))

                    key = (kl, lname, fname)
                    if key not in students_data:
                        students_data[key] = []

                    students_data[key].append(
                        {
                            "date": test_date,
                            "tasks": task_results,
                            "theory_used": theory_used,
                            "score": parts[48].strip() if len(parts) > 48 else "0",
                        }
                    )

            for key in students_data:
                students_data[key].sort(key=lambda x: x["date"])

        except Exception as e:
            print(f"Ошибка чтения statistic.txt: {e}")

        return students_data

    def _calculate_student_skills(self, tests):
        """Вычислить навыки ученика по всем тестам."""
        if not os.path.exists(self.db_path):
            return {}

        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute(
                "SELECT ts.task_id, ts.skill_id FROM task_skills ts JOIN skills s ON ts.skill_id = s.skill_id"
            )
            task_skills = c.fetchall()
            conn.close()

            task_to_skills = {}
            for task_id, skill_id in task_skills:
                try:
                    task_num = int(task_id.split("/")[0])
                except:
                    continue
                if task_num not in task_to_skills:
                    task_to_skills[task_num] = []
                task_to_skills[task_num].append(str(skill_id))

            running_skills = {}
            for test in tests:
                for task_num, is_solved in test["tasks"].items():
                    if task_num not in task_to_skills:
                        continue
                    used_theory = task_num in test.get("theory_used", set())
                    for skill_id in task_to_skills[task_num]:
                        if skill_id not in running_skills:
                            running_skills[skill_id] = 0.0
                        if is_solved == 1:
                            delta = 0.15 if used_theory else 0.2
                        else:
                            delta = 0.0
                        running_skills[skill_id] = max(
                            0.0, min(1.0, running_skills[skill_id] + delta)
                        )

            return running_skills
        except:
            return {}

    def _create_heatmap_tab(self, parent):
        """Создать вкладку тепловой карты."""
        ctrl_frame = tk.Frame(parent, bg="white")
        ctrl_frame.pack(fill=tk.X, padx=20, pady=15)

        tk.Label(
            ctrl_frame, text="Класс:", bg="white", font=("Segoe UI", 14, "bold")
        ).pack(side=tk.LEFT, padx=10)
        class_cb = ttk.Combobox(
            ctrl_frame, state="readonly", width=14, font=("Segoe UI", 13)
        )
        class_cb.pack(side=tk.LEFT, padx=10)

        period_info = tk.Label(
            ctrl_frame, text="", bg="white", fg="#666", font=("Segoe UI", 12)
        )
        period_info.pack(side=tk.LEFT, padx=20)

        # Чекбоксы фильтрации
        self.heat_show_zero = tk.BooleanVar(value=False)
        self.heat_show_full = tk.BooleanVar(value=False)

        tk.Checkbutton(
            ctrl_frame,
            text="Показать неосвоенные (0)",
            variable=self.heat_show_zero,
            bg="white",
            font=("Segoe UI", 11),
            command=lambda: load_heatmap(),
        ).pack(side=tk.LEFT, padx=10)
        tk.Checkbutton(
            ctrl_frame,
            text="Показать освоенные (1)",
            variable=self.heat_show_full,
            bg="white",
            font=("Segoe UI", 11),
            command=lambda: load_heatmap(),
        ).pack(side=tk.LEFT, padx=10)

        tk.Button(
            ctrl_frame,
            text="📊 Загрузить",
            command=lambda: load_heatmap(),
            bg="#4a90e2",
            fg="white",
            font=("Segoe UI", 13, "bold"),
            relief=tk.FLAT,
            padx=20,
            pady=5,
        ).pack(side=tk.LEFT, padx=15)

        canvas = tk.Canvas(parent, bg="white", highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        scrollable = tk.Frame(canvas, bg="white")

        scrollable.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=scrollable, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)

        def load_heatmap(*_):
            for w in scrollable.winfo_children():
                w.destroy()

            kl = class_cb.get()
            if not kl:
                return

            date_from = self.date_from_var.get()
            date_to = self.date_to_var.get()
            period_info.config(text=f"Период: {date_from} → {date_to}")

            all_students = self._get_all_students_tests()
            current_students = self._get_current_students()

            # Фильтруем: только текущие ученики И с тестами в периоде
            class_students = {}
            for (c, l, f), tests in all_students.items():
                if c != kl:
                    continue
                if (c, l, f) not in current_students:
                    continue
                has_in_period = any(date_from <= t["date"] <= date_to for t in tests)
                if has_in_period:
                    class_students[(c, l, f)] = tests

            if not class_students:
                tk.Label(
                    scrollable,
                    text="Нет данных по классу за выбранный период",
                    bg="white",
                    font=("Segoe UI", 14),
                ).pack(pady=50)
                return

            students_skills = {}
            for (c, l, f), tests in class_students.items():
                fio = f"{l} {f}"
                tests_in_period = [
                    t for t in tests if date_from <= t["date"] <= date_to
                ]
                students_skills[fio] = self._calculate_student_skills(tests_in_period)

            # Получаем ВСЕ навыки из базы
            skill_info = {}
            try:
                conn = sqlite3.connect(self.db_path)
                c = conn.cursor()
                c.execute("SELECT skill_id, skill_name, priority FROM skills")
                for sid, sname, prio in c.fetchall():
                    skill_info[str(sid)] = {"name": sname, "priority": prio}
                conn.close()
            except:
                pass

            all_skill_ids = sorted(skill_info.keys(), key=lambda x: int(x))

            # Фильтрация навыков по чекбоксам
            filtered_skill_ids = set()
            for sid in all_skill_ids:
                vals = [students_skills[fio].get(sid, 0) for fio in students_skills]

                has_partial = any(0 < v < 1.0 for v in vals)
                has_nonzero = any(v > 0 for v in vals)
                all_zero = all(v == 0 for v in vals)
                all_full = all(v == 1.0 for v in vals)

                # По умолчанию: показываем, если есть прогресс (хотя бы у одного > 0 и не все 1.0)
                if has_nonzero and not all_full:
                    filtered_skill_ids.add(sid)
                # Чекбокс "Показать неосвоенные (0)" — все ученики = 0
                elif self.heat_show_zero.get() and all_zero:
                    filtered_skill_ids.add(sid)
                # Чекбокс "Показать освоенные (1)" — все ученики = 1.0
                elif self.heat_show_full.get() and all_full:
                    filtered_skill_ids.add(sid)

            all_skill_ids = sorted(filtered_skill_ids, key=lambda x: int(x))

            # Формируем матрицу и метки приоритетов
            fio_list = sorted(students_skills.keys())
            matrix = []
            for fio in fio_list:
                row = [students_skills[fio].get(sid, 0) for sid in all_skill_ids]
                matrix.append(row)

            priorities = [
                skill_info.get(sid, {}).get("priority", 1) for sid in all_skill_ids
            ]
            labels = [
                skill_info.get(sid, {}).get("name", f"Навык {sid}")[:40]
                for sid in all_skill_ids
            ]

            # Создаём тепловую карту с учётом приоритетов
            fig_width = max(14, len(all_skill_ids) * 0.5)
            fig_height = max(6, len(fio_list) * 0.5 + 1)
            fig = Figure(figsize=(fig_width, fig_height), dpi=90)
            fig.patch.set_facecolor("white")
            ax = fig.add_subplot(111)
            ax.set_facecolor("white")

            # Создаём 3 colormap для разных приоритетов
            # Приоритет 2 (высокий) — яркие/насыщенные, 1 (средний) — обычные, 0 (низкий) — бледные
            cmap_high = plt.cm.colors.LinearSegmentedColormap.from_list(
                "high_prio",
                [
                    (0, "#fecaca"),
                    (0.3, "#f97316"),
                    (0.6, "#16a34a"),
                    (0.8, "#15803d"),
                    (1.0, "#052e16"),
                ],
            )
            cmap_med = plt.cm.colors.LinearSegmentedColormap.from_list(
                "med_prio",
                [
                    (0, "#fef3c7"),
                    (0.3, "#fbbf24"),
                    (0.6, "#84cc16"),
                    (0.8, "#22c55e"),
                    (1.0, "#166534"),
                ],
            )
            cmap_low = plt.cm.colors.LinearSegmentedColormap.from_list(
                "low_prio",
                [
                    (0, "#f8fafc"),
                    (0.3, "#e2e8f0"),
                    (0.6, "#94a3b8"),
                    (0.8, "#64748b"),
                    (1.0, "#334155"),
                ],
            )

            # Рисуем построчно с разными цветами по приоритетам
            for row_idx, fio in enumerate(fio_list):
                for col_idx, sid in enumerate(all_skill_ids):
                    val = students_skills[fio].get(sid, 0)
                    prio = priorities[col_idx]

                    if prio == 2:
                        cmap = cmap_high
                    elif prio == 1:
                        cmap = cmap_med
                    else:
                        cmap = cmap_low

                    color = cmap(val)
                    rect = plt.Rectangle(
                        (col_idx - 0.5, row_idx - 0.5),
                        1,
                        1,
                        facecolor=color,
                        edgecolor="white",
                        linewidth=0.5,
                    )
                    ax.add_patch(rect)

                    # Текст значения
                    text_color = "white" if val > 0.5 else "#333"
                    ax.text(
                        col_idx,
                        row_idx,
                        f"{val:.1f}",
                        ha="center",
                        va="center",
                        fontsize=8,
                        fontweight="bold",
                        color=text_color,
                    )

            ax.set_xticks(range(len(labels)))
            ax.set_xticklabels(labels, rotation=90, ha="center", fontsize=8)
            ax.set_yticks(range(len(fio_list)))
            ax.set_yticklabels(fio_list, fontsize=15)
            ax.set_xlabel("Навыки", fontsize=13, fontweight="bold")
            ax.set_ylabel("Ученики", fontsize=13, fontweight="bold")
            ax.set_xlim(-0.5, len(all_skill_ids) - 0.5)
            ax.set_ylim(len(fio_list) - 0.5, -0.5)
            ax.tick_params(axis="x", pad=2)

            # Легенда приоритетов
            from matplotlib.patches import Patch

            legend_elements = [
                Patch(facecolor=cmap_high(0.7), label="⭐ Высокий приоритет"),
                Patch(facecolor=cmap_med(0.7), label="🔹 Средний приоритет"),
                Patch(facecolor=cmap_low(0.7), label="🔸 Низкий приоритет"),
            ]
            ax.legend(
                handles=legend_elements, loc="upper right", fontsize=10, framealpha=0.9
            )

            fig.tight_layout()

            fig_canvas = FigureCanvasTkAgg(fig, master=scrollable)
            fig_canvas.draw()
            fig_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        class_cb.bind("<<ComboboxSelected>>", load_heatmap)

        classes = sorted(set(k[0] for k in self._get_all_students_tests().keys()))
        class_cb["values"] = classes
        if classes:
            class_cb.set(classes[0])
            load_heatmap()

    def _create_rating_tab(self, parent):
        """Создать вкладку рейтинга проблемных навыков."""
        ctrl_frame = tk.Frame(parent, bg="white")
        ctrl_frame.pack(fill=tk.X, padx=20, pady=15)

        tk.Label(
            ctrl_frame, text="Класс:", bg="white", font=("Segoe UI", 14, "bold")
        ).pack(side=tk.LEFT, padx=10)
        class_cb = ttk.Combobox(
            ctrl_frame, state="readonly", width=14, font=("Segoe UI", 13)
        )
        class_cb.pack(side=tk.LEFT, padx=10)

        self.rating_period_info = tk.Label(
            ctrl_frame, text="", bg="white", fg="#666", font=("Segoe UI", 12)
        )
        self.rating_period_info.pack(side=tk.RIGHT, padx=20)

        tk.Button(
            ctrl_frame,
            text="📊 Построить рейтинг",
            command=lambda: self._build_rating(class_cb.get(), rating_canvas),
            bg="#4a90e2",
            fg="white",
            font=("Segoe UI", 13, "bold"),
            relief=tk.FLAT,
            padx=20,
            pady=5,
        ).pack(side=tk.LEFT, padx=15)

        canvas = tk.Canvas(parent, bg="white", highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        rating_canvas = tk.Frame(canvas, bg="white")

        rating_canvas.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=rating_canvas, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)

        classes = sorted(set(k[0] for k in self._get_all_students_tests().keys()))
        class_cb["values"] = classes
        if classes:
            class_cb.set(classes[0])

    def _build_rating(self, kl, parent):
        """Построить рейтинг проблемных навыков."""
        for w in parent.winfo_children():
            w.destroy()

        if not kl:
            return

        self.rating_period_info.config(
            text=f"Период: {self.date_from_var.get()} → {self.date_to_var.get()}"
        )

        all_students = self._get_all_students_tests()
        current_students = self._get_current_students()
        date_from = self.date_from_var.get()
        date_to = self.date_to_var.get()

        class_students = {}
        for (c, l, f), tests in all_students.items():
            if c != kl:
                continue
            if (c, l, f) not in current_students:
                continue
            has_in_period = any(date_from <= t["date"] <= date_to for t in tests)
            if has_in_period:
                class_students[(c, l, f)] = tests

        if not class_students:
            tk.Label(
                parent,
                text="Нет данных за выбранный период",
                bg="white",
                font=("Segoe UI", 14),
            ).pack(pady=50)
            return

        skill_values = {}
        skill_names = {}

        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("SELECT skill_id, skill_name FROM skills")
        for sid, sname in c.fetchall():
            skill_names[str(sid)] = sname
        conn.close()

        for tests in class_students.values():
            sk = self._calculate_student_skills(tests)
            for sid, val in sk.items():
                if sid not in skill_values:
                    skill_values[sid] = []
                skill_values[sid].append(val)

        skill_avgs = [
            (sid, sum(vals) / len(vals)) for sid, vals in skill_values.items()
        ]
        skill_avgs.sort(key=lambda x: x[1])

        tk.Label(
            parent,
            text=f"Рейтинг навыков по классу {kl} (от проблемных к освоенным)",
            font=("Segoe UI", 16, "bold"),
            bg="white",
        ).pack(pady=15)

        for rank, (sid, avg) in enumerate(skill_avgs, 1):
            pct = avg * 100
            if pct < 30:
                color = "#ef4444"
            elif pct < 60:
                color = "#f59e0b"
            else:
                color = "#10b981"

            row = tk.Frame(parent, bg="white")
            row.pack(fill=tk.X, padx=30, pady=5)
            tk.Label(
                row,
                text=f"{rank}.",
                width=4,
                anchor=tk.W,
                font=("Segoe UI", 13, "bold"),
                bg="white",
            ).pack(side=tk.LEFT)
            tk.Label(
                row,
                text=f"{skill_names.get(sid, 'Неизвестно')}",
                width=60,
                anchor=tk.W,
                font=("Segoe UI", 13),
                bg="white",
            ).pack(side=tk.LEFT)

            bar_bg = tk.Frame(row, bg="#e5e7eb", width=400, height=28)
            bar_bg.pack(side=tk.LEFT, padx=15)
            bar = tk.Frame(bar_bg, bg=color, width=int(pct * 4), height=28)
            bar.pack(side=tk.LEFT)
            tk.Label(
                bar_bg, text=f"{pct:.0f}%", font=("Segoe UI", 12, "bold"), bg="#e5e7eb"
            ).pack(side=tk.RIGHT, padx=10)

    def _create_progress_tab(self, parent):
        """Создать вкладку прогресса освоения."""
        ctrl_frame = tk.Frame(parent, bg="white")
        ctrl_frame.pack(fill=tk.X, padx=20, pady=15)

        tk.Label(
            ctrl_frame, text="Класс:", bg="white", font=("Segoe UI", 14, "bold")
        ).pack(side=tk.LEFT, padx=10)
        class_cb = ttk.Combobox(
            ctrl_frame, state="readonly", width=14, font=("Segoe UI", 13)
        )
        class_cb.pack(side=tk.LEFT, padx=10)

        self.progress_period_info = tk.Label(
            ctrl_frame, text="", bg="white", fg="#666", font=("Segoe UI", 12)
        )
        self.progress_period_info.pack(side=tk.RIGHT, padx=20)

        tk.Button(
            ctrl_frame,
            text="📈 Построить",
            command=lambda: self._build_progress(class_cb.get(), progress_canvas),
            bg="#10b981",
            fg="white",
            font=("Segoe UI", 13, "bold"),
            relief=tk.FLAT,
            padx=20,
            pady=5,
        ).pack(side=tk.LEFT, padx=15)

        canvas = tk.Canvas(parent, bg="white", highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        progress_canvas = tk.Frame(canvas, bg="white")

        progress_canvas.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=progress_canvas, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)

        classes = sorted(set(k[0] for k in self._get_all_students_tests().keys()))
        class_cb["values"] = classes
        if classes:
            class_cb.set(classes[0])

    def _build_progress(self, kl, parent):
        """Построить прогресс освоения навыков."""
        for w in parent.winfo_children():
            w.destroy()

        if not kl:
            return

        self.progress_period_info.config(
            text=f"Период: {self.date_from_var.get()} → {self.date_to_var.get()}"
        )

        all_students = self._get_all_students_tests()
        current_students = self._get_current_students()
        date_from = self.date_from_var.get()
        date_to = self.date_to_var.get()

        class_students = {}
        for (c, l, f), tests in all_students.items():
            if c != kl:
                continue
            if (c, l, f) not in current_students:
                continue
            has_in_period = any(date_from <= t["date"] <= date_to for t in tests)
            if has_in_period:
                class_students[(c, l, f)] = tests

        total_students = len(class_students)

        if total_students == 0:
            tk.Label(
                parent,
                text="Нет данных за выбранный период",
                bg="white",
                font=("Segoe UI", 14),
            ).pack(pady=50)
            return

        skill_counts = {}
        skill_names = {}

        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("SELECT skill_id, skill_name FROM skills")
        for sid, sname in c.fetchall():
            skill_names[str(sid)] = sname
        conn.close()

        for tests in class_students.values():
            sk = self._calculate_student_skills(tests)
            for sid, val in sk.items():
                if val > 0.6:
                    skill_counts[sid] = skill_counts.get(sid, 0) + 1

        sorted_skills = sorted(skill_counts.items(), key=lambda x: x[1], reverse=True)

        tk.Label(
            parent,
            text=f"Прогресс освоения (класс {kl}, учеников: {total_students})",
            font=("Segoe UI", 16, "bold"),
            bg="white",
        ).pack(pady=15)

        fig = Figure(figsize=(12, 8), dpi=90)
        fig.patch.set_facecolor("white")
        ax = fig.add_subplot(111)
        ax.set_facecolor("white")

        if sorted_skills:
            sids, counts = zip(*sorted_skills[:20])
            labels = [skill_names.get(sid, str(sid))[:30] for sid in sids]
            pcts = [c / total_students * 100 for c in counts]

            colors = [
                "#10b981" if p > 70 else "#f59e0b" if p > 40 else "#ef4444"
                for p in pcts
            ]
            ax.barh(range(len(labels)), pcts, color=colors, height=0.7)

            ax.set_yticks(range(len(labels)))
            ax.set_yticklabels(labels, fontsize=15)
            ax.set_xlabel("% учеников, освоивших навык", fontsize=13)
            ax.set_xlim(0, 100)
            ax.grid(axis="x", alpha=0.3)
            ax.invert_yaxis()

        fig.tight_layout()
        fig_canvas = FigureCanvasTkAgg(fig, master=parent)
        fig_canvas.draw()
        fig_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    def _create_compare_tab(self, parent):
        """Создать вкладку сравнения учеников."""
        ctrl_frame = tk.Frame(parent, bg="white")
        ctrl_frame.pack(fill=tk.X, padx=20, pady=15)

        tk.Label(
            ctrl_frame, text="Класс:", bg="white", font=("Segoe UI", 14, "bold")
        ).pack(side=tk.LEFT, padx=10)
        class_cb = ttk.Combobox(
            ctrl_frame, state="readonly", width=14, font=("Segoe UI", 13)
        )
        class_cb.pack(side=tk.LEFT, padx=10)

        tk.Label(ctrl_frame, text="Ученик 1:", bg="white", font=("Segoe UI", 12)).pack(
            side=tk.LEFT, padx=8
        )
        student1_cb = ttk.Combobox(
            ctrl_frame, state="readonly", width=28, font=("Segoe UI", 12)
        )
        student1_cb.pack(side=tk.LEFT, padx=8)

        tk.Label(ctrl_frame, text="Ученик 2:", bg="white", font=("Segoe UI", 12)).pack(
            side=tk.LEFT, padx=8
        )
        student2_cb = ttk.Combobox(
            ctrl_frame, state="readonly", width=28, font=("Segoe UI", 12)
        )
        student2_cb.pack(side=tk.LEFT, padx=8)

        self.compare_period_info = tk.Label(
            ctrl_frame, text="", bg="white", fg="#666", font=("Segoe UI", 12)
        )
        self.compare_period_info.pack(side=tk.RIGHT, padx=8)

        tk.Button(
            ctrl_frame,
            text="⚖️ Сравнить",
            command=lambda: self._compare_students(
                class_cb.get(), student1_cb.get(), student2_cb.get(), compare_canvas
            ),
            bg="#8b5cf6",
            fg="white",
            font=("Segoe UI", 13, "bold"),
            relief=tk.FLAT,
            padx=20,
            pady=5,
        ).pack(side=tk.LEFT, padx=15)

        canvas = tk.Canvas(parent, bg="white", highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        compare_canvas = tk.Frame(canvas, bg="white")

        compare_canvas.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=compare_canvas, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)

        def update_students(*_):
            kl = class_cb.get()
            all_students = self._get_all_students_tests()
            current_students = self._get_current_students()
            date_from = self.date_from_var.get()
            date_to = self.date_to_var.get()
            students = []
            for (c, l, f), tests in all_students.items():
                if c != kl:
                    continue
                if (c, l, f) not in current_students:
                    continue
                if any(date_from <= t["date"] <= date_to for t in tests):
                    students.append(f"{l} {f}")
            student1_cb["values"] = sorted(students)
            student2_cb["values"] = sorted(students)
            if students:
                student1_cb.set(sorted(students)[0])
                if len(students) > 1:
                    student2_cb.set(sorted(students)[1])

        class_cb.bind("<<ComboboxSelected>>", update_students)
        classes = sorted(set(k[0] for k in self._get_all_students_tests().keys()))
        class_cb["values"] = classes
        if classes:
            class_cb.set(classes[0])
            update_students()

    def _compare_students(self, kl, s1, s2, parent):
        """Сравнить навыки двух учеников."""
        for w in parent.winfo_children():
            w.destroy()

        if not s1 or not s2:
            tk.Label(parent, text="Выберите учеников", bg="white").pack(pady=20)
            return

        self.compare_period_info.config(
            text=f"Период: {self.date_from_var.get()} → {self.date_to_var.get()}"
        )

        all_students = self._get_all_students_tests()
        current_students = self._get_current_students()
        date_from = self.date_from_var.get()
        date_to = self.date_to_var.get()

        sk1 = sk2 = {}
        for (c, l, f), tests in all_students.items():
            if c != kl:
                continue
            if (c, l, f) not in current_students:
                continue
            fio = f"{l} {f}"
            if fio == s1:
                tests_in_period = [
                    t for t in tests if date_from <= t["date"] <= date_to
                ]
                sk1 = self._calculate_student_skills(tests_in_period)
            elif fio == s2:
                tests_in_period = [
                    t for t in tests if date_from <= t["date"] <= date_to
                ]
                sk2 = self._calculate_student_skills(tests_in_period)

        all_sids = sorted(
            set(list(sk1.keys()) + list(sk2.keys())), key=lambda x: int(x)
        )

        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("SELECT skill_id, skill_name FROM skills")
        skill_names = {str(s): n for s, n in c.fetchall()}
        conn.close()

        tk.Label(
            parent,
            text=f"Сравнение: {s1} vs {s2}",
            font=("Segoe UI", 17, "bold"),
            bg="white",
        ).pack(pady=15)

        fig = Figure(figsize=(12, 8), dpi=90)
        fig.patch.set_facecolor("white")
        ax = fig.add_subplot(111)
        ax.set_facecolor("white")

        labels = [skill_names.get(sid, str(sid))[:30] for sid in all_sids[:15]]
        v1 = [sk1.get(sid, 0) for sid in all_sids[:15]]
        v2 = [sk2.get(sid, 0) for sid in all_sids[:15]]

        x = np.arange(len(labels))
        width = 0.35
        ax.barh(x - width / 2, v1, width, label=s1[:25], color="#3b82f6")
        ax.barh(x + width / 2, v2, width, label=s2[:25], color="#ef4444")
        ax.set_yticks(x)
        ax.set_yticklabels(labels, fontsize=15)
        ax.set_xlabel("Значение навыка", fontsize=13)
        ax.set_xlim(0, 1)
        ax.legend(fontsize=12)
        ax.grid(axis="x", alpha=0.3)
        ax.invert_yaxis()

        fig.tight_layout()
        fig_canvas = FigureCanvasTkAgg(fig, master=parent)
        fig_canvas.draw()
        fig_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    def _save_to_pdf(self):
        """Сохранить текущую вкладку в PDF."""
        from tkinter import filedialog

        tab_idx = self.tab_view.index("current")
        tab_names = [
            "Тепловая_карта",
            "Рейтинг_проблемных",
            "Прогресс_освоения",
            "Сравнение_учеников",
        ]
        tab_name = tab_names[tab_idx] if tab_idx < len(tab_names) else "Отчет"

        filename = filedialog.asksaveasfilename(
            title="Сохранить PDF",
            defaultextension=".pdf",
            filetypes=[("PDF файлы", "*.pdf")],
            initialfilename=f"Аналитика_{tab_name}_{datetime.now().strftime('%Y%m%d')}.pdf",
        )
        if not filename:
            return

        try:
            self.window.update_idletasks()
            x = self.window.winfo_rootx()
            y = self.window.winfo_rooty() + 70
            w = self.window.winfo_width()
            h = self.window.winfo_height() - 80

            img_path = filename.replace(".pdf", "_temp.png")
            screenshot = ImageGrab.grab(bbox=(x, y, x + w, y + h))
            screenshot.save(img_path)

            # PDF
            c = pdf_canvas.Canvas(filename, pagesize=A4)
            pw, ph = A4

            c.setFont("Helvetica", 16)
            c.drawString(30, ph - 40, f"Аналитика - {tab_name}")
            c.setFont("Helvetica", 11)
            c.drawString(
                30,
                ph - 65,
                f"Период: {self.date_from_var.get()} — {self.date_to_var.get()}",
            )
            c.drawString(
                30, ph - 85, f"Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
            )

            c.setStrokeColor("#4a90e2")
            c.setLineWidth(2)
            c.line(30, ph - 95, pw - 30, ph - 95)

            c.drawImage(
                img_path,
                30,
                30,
                width=pw - 60,
                height=ph - 160,
                preserveAspectRatio=True,
                anchor="c",
            )
            c.save()
            if os.path.exists(img_path):
                os.remove(img_path)

            messagebox.showinfo("Готово", f"PDF сохранён:\n{filename}")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить PDF:\n{e}")

    def _print_report(self):
        """Распечатать отчёт."""
        temp_pdf = os.path.join(filepath, "temp_print.pdf")
        try:
            self.window.update_idletasks()
            x = self.window.winfo_rootx()
            y = self.window.winfo_rooty() + 70
            w = self.window.winfo_width()
            h = self.window.winfo_height() - 80

            img_path = temp_pdf.replace(".pdf", "_temp.png")
            screenshot = ImageGrab.grab(bbox=(x, y, x + w, y + h))
            screenshot.save(img_path)

            c = pdf_canvas.Canvas(temp_pdf, pagesize=A4)
            pw, ph = A4

            tab_idx = self.tab_view.index("current")
            tab_names = [
                "Тепловая карта",
                "Рейтинг проблемных",
                "Прогресс освоения",
                "Сравнение учеников",
            ]
            tab_name = tab_names[tab_idx] if tab_idx < len(tab_names) else "Отчет"

            c.setFont("Helvetica", 16)
            c.drawString(30, ph - 40, f"Аналитика - {tab_name}")
            c.setFont("Helvetica", 11)
            c.drawString(
                30,
                ph - 65,
                f"Период: {self.date_from_var.get()} — {self.date_to_var.get()}",
            )
            c.setStrokeColor("#4a90e2")
            c.setLineWidth(2)
            c.line(30, ph - 75, pw - 30, ph - 75)
            c.drawImage(
                img_path,
                30,
                30,
                width=pw - 60,
                height=ph - 160,
                preserveAspectRatio=True,
                anchor="c",
            )
            c.save()
            if os.path.exists(img_path):
                os.remove(img_path)

            if sys.platform == "win32":
                os.startfile(temp_pdf, "print")
                messagebox.showinfo(
                    "Печать", "Документ отправлен на печать.\nВыберите принтер."
                )
            else:
                messagebox.showinfo(
                    "Печать",
                    f"PDF сохранён:\n{temp_pdf}\nОткройте его вручную для печати.",
                )
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось подготовить к печати:\n{e}")
        finally:
            if os.path.exists(temp_pdf):
                try:
                    os.remove(temp_pdf)
                except:
                    pass


def izm():
    def call_recalculate():
        start_date = start_date_entry.get()
        end_date = end_date_entry.get()

        statistic_results = process_statistics(start_date, end_date)

        if not statistic_results:
            messagebox.showinfo("Инфо", "Нет данных за выбранный период")
            return

        # Разделяем строку по ";", затем фильтруем и объединяем обратно
        filtered_results_parts = [
            part for part in statistic_results.split(";") if "0 - 0" not in part
        ]

        # Списки для категорий
        list_bad_performance = []
        list_good_performance = []
        list_other = []

        # Анализ каждого значения
        for result in filtered_results_parts:
            # Извлечение данных
            try:
                parts = result.split(": ")
                image_name = parts[0]
                counts = parts[1].split(", ")
                count_0 = int(counts[0].split(" - ")[1])
                count_1 = int(counts[1].split(" - ")[1])
                total = count_0 + count_1

                if total > 0:
                    # Расчёт процентного соотношения
                    if count_0 > 0 and ((count_0 / total) > 0.85):
                        list_bad_performance.append(image_name)
                    elif count_1 > 0 and ((count_1 / total) > 0.85):
                        list_good_performance.append(image_name)
                    else:
                        list_other.append(image_name)
            except Exception as e:
                print(f"Ошибка парсинга статистики: {e}")

        # --- ИСПРАВЛЕНИЕ: ЛОГИКА ОБНОВЛЕНИЯ ФАЙЛА ---
        file_path = filepath + "/otvety/Otvet.txt"
        updated_lines = []

        try:
            # 1. Читаем зашифрованный файл в память
            lines = utils.load_encrypted(file_path, key)

            if not lines:
                messagebox.showerror("Ошибка", "Не удалось прочитать файл ответов")
                return

            # 2. Строим обновлённые строки
            for line in lines:
                parts = line.strip().split()
                if len(parts) < 3:
                    updated_lines.append(line)  # Сохраняем некорректные строки как есть
                    continue

                task_name = parts[0]
                task_response = parts[1]
                try:
                    task_difficulty = int(parts[2])
                except ValueError:
                    updated_lines.append(line)
                    continue

                if task_name in list_bad_performance and task_difficulty > 0:
                    task_difficulty -= 1  # Понижаем уровень сложности (слишком сложно)
                elif task_name in list_good_performance and task_difficulty < 2:
                    task_difficulty += 1  # Повышаем уровень сложности (слишком легко)

                # Добавляем обновлённую строку в список
                updated_line = f"{task_name} {task_response} {task_difficulty}\n"
                updated_lines.append(updated_line)

            # 3. Сохраняем (шифруем) обратно в файл
            utils.save_encrypted(file_path, key, updated_lines)

            messagebox.showinfo("Успех", "Уровни сложности успешно пересчитаны!")
            exit_app()

        except Exception as e:
            messagebox.showerror(
                "Ошибка", f"Произошла ошибка при обновлении файла: {e}"
            )

    def exit_app():
        utils.filelog("Выход из меню пересчета.")
        root.destroy()

    root = tk.Tk()
    root.title("Выбор периода для пересчета")
    root.geometry("300x250")

    tk.Label(root, text="Выберите начальную дату:").pack(pady=5)
    start_date_entry = DateEntry(
        root,
        width=12,
        background="darkblue",
        foreground="white",
        borderwidth=2,
        date_pattern="yyyy-mm-dd",
    )
    start_date_entry.pack(pady=5)

    tk.Label(root, text="Выберите конечную дату:").pack(pady=5)
    end_date_entry = DateEntry(
        root,
        width=12,
        background="darkblue",
        foreground="white",
        borderwidth=2,
        date_pattern="yyyy-mm-dd",
    )
    end_date_entry.pack(pady=5)

    recalculate_button = tk.Button(
        root, text="Пересчитать сложность", command=call_recalculate, bg="#dddddd"
    )
    recalculate_button.pack(pady=20)

    exit_button = tk.Button(root, text="Закрыть", command=exit_app)
    exit_button.pack()

    root.mainloop()


def check_internet():
    while True:
        try:
            host = socket.gethostbyname("ya.ru")
            s = socket.create_connection((host, 80), 2)
            s.close()
            print("Интернет появился! Остановка программы.")
            os._exit(1)  # Немедленное завершение работы программы с кодом выхода 1
        except socket.error:
            print("Интернет отсутствует. Повторная проверка через 5 секунд.")  #
            time.sleep(5)


# Считаем значение из файла internet.txt, если там 1 - то проверяем на наличие интернета, если 0 - не проверяем.
inet = open(filepath + "/internet.txt", "r", encoding="utf-8").read()
if int(inet) == 1:
    # Создаем поток как дочерний (daemon)
    thread = threading.Thread(target=check_internet)
    thread.daemon = True
    thread.start()


skill_manager = SkillReportManager(filepath)
skill_manager.auto_sync_on_start(filepath)
Theme.ensure_ctk_fonts()

nachalo.mainloop()

# izm() - процедура пересчёта уровней заданий в зависимости от % выполнения. По умолчанию - 85% выполненных или нет.


# --- Гарантируем корректное закрытие ---
try:
    if "nachalo" in globals():
        nachalo.protocol("WM_DELETE_WINDOW", lambda: (nachalo.destroy(), os._exit(0)))
except Exception:
    pass
