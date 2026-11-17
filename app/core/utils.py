"""Auto-split from start.py (classes: Utils)."""

from __future__ import annotations

import ctypes
import json
import os
import random
import socket
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime
import getpass

from app import _state

from app.core.data_manager import read_students_from_db
from app.core.db_pool import DEFAULT_TIMEOUT, SCREEN_TIMEOUT, get_connection
from app.core import db_guard
from app.core import ref_cache
from app.core import pending_sessions
from app.core import test_history_repo
from app.core import log_repo
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import active_task_filenames


_HOST_INFO: tuple[str, str, str, str] | None = None

# Потолок числа параметров в SQLite до 3.32 — 999; чанк по 500 укладывается
# в любой сборке и держит запрос коротким для сетевой базы.
_TASK_SKILL_CHUNK = 500


def _load_task_skill_map(conn, task_ids):
    """Словарь ``{task_id: [skill_id, ...]}`` одним запросом на чанк.

    Отдельный SELECT на каждое задание превращал сдачу работы из 10 заданий
    в 10 запросов внутри одной транзакции на сетевой базе — здесь ровно один
    запрос (плюс один на каждые 500 идентификаторов сверху).
    """
    unique_ids = list(dict.fromkeys(task_ids))
    skills_by_task: dict[str, list] = {}
    if not unique_ids:
        return skills_by_task
    cursor = conn.cursor()
    for start in range(0, len(unique_ids), _TASK_SKILL_CHUNK):
        chunk = unique_ids[start : start + _TASK_SKILL_CHUNK]
        placeholders = ",".join("?" for _ in chunk)
        cursor.execute(
            f"SELECT task_id, skill_id FROM task_skills "
            f"WHERE task_id IN ({placeholders})",
            chunk,
        )
        for task_id, skill_id in cursor.fetchall():
            skills_by_task.setdefault(str(task_id), []).append(skill_id)
    return skills_by_task


def _host_info() -> tuple[str, str, str, str]:
    """Компьютер/хост/IP/пользователь — один раз за запуск.

    Обратное разрешение имени через DNS на школьной сети может занимать
    секунды, а ``filelog`` вызывается часто — кэшируем результат.
    """
    global _HOST_INFO
    if _HOST_INFO is not None:
        return _HOST_INFO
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
    _HOST_INFO = (computer_name, hostname, ip_address, username)
    return _HOST_INFO


class Utils:
    """Класс утилитных функций для OfflineOGE."""

    def __init__(self, filepath):
        """Сохраняет путь к данным, с которым будет работать экземпляр."""
        self.filepath = filepath

    def filelog(self, messagelog, *, connection=None):
        """Запись события в журнал (таблица ``app_log`` в database.db).

        В базе сохраняется настоящее имя компьютера (``WIN-...``). Понятное
        виртуальное имя подставляется при чтении журнала, поэтому
        переименование действует и на старые записи.

        ``connection`` — необязательное соединение вызывающего: тогда запись
        входит в его транзакцию и не делает отдельный commit.
        """
        computer_name, hostname, ip_address, username = _host_info()
        log_repo.append_log(
            self.filepath,
            messagelog,
            computer_name=computer_name,
            hostname=hostname,
            ip_address=ip_address,
            username=username,
            connection=connection,
        )

    def oshibki(self, kartinka):
        """Регистрирует одну ошибку ученика (таблица ``task_mistakes``).

        Принимает строку формата ``"/N/img_name.ext\\n"`` (как раньше писалось
        в ``oshibki.txt``); ведущие/завершающие пробелы и переводы строк
        отбрасываются. Несколько токенов в одной строке тоже поддерживаются —
        пишутся одним пакетом, одной транзакцией.
        """
        if not kartinka:
            return
        tokens = str(kartinka).split()
        if tokens:
            log_repo.append_mistakes(self.filepath, tokens)

    def oshibki_many(self, tokens, *, connection=None):
        """Регистрирует несколько ошибок одной транзакцией.

        Удобно при сдаче работы: на сетевой базе один commit вместо N.
        ``connection`` позволяет записать ошибки в общую транзакцию сдачи.
        """
        paths = []
        for token in tokens or []:
            paths.extend(str(token).split())
        log_repo.append_mistakes(self.filepath, paths, connection=connection)

    def open_image(self, image_path):
        """Открывает изображение с помощью стандартного приложения."""
        if os.path.isfile(image_path):
            import webbrowser

            webbrowser.open(image_path)
        else:
            print("Файл не найден")

    def load_sessions(self):
        """Все отложенные тесты (для совместимости со старым API).

        Основной путь — :func:`app.core.pending_sessions.load_session`:
        он читает только файл нужного ученика, а не общий JSON на всех.
        """
        return pending_sessions.load_all(self.filepath)

    def save_sessions(self, data):
        """Сохранение сессий учеников."""
        with db_guard.long_operation("сохранение отложенных тестов"):
            pending_sessions.save_all(self.filepath, data)

    def delete_student_session(self, student_key):
        """Удаление сессии ученика."""
        pending_sessions.delete_session(self.filepath, student_key)

    def load_class_list(self, academic_year=None):
        """Загрузка списка классов из таблицы students в database.db.

        Если ``academic_year`` задан — только классы этого учебного года.
        """
        db_path = self.filepath + "/database.db"
        if not os.path.exists(db_path):
            return ["Нет данных"]
        try:
            # Список классов для экрана: короткий таймаут, занятая база не
            # должна подвешивать выпадающий список.
            conn = get_connection(db_path, timeout=SCREEN_TIMEOUT)
            c = conn.cursor()
            try:
                sql = (
                    "SELECT DISTINCT klass FROM students "
                    "WHERE klass IS NOT NULL AND TRIM(klass) <> ''"
                )
                params: list = []
                if academic_year:
                    sql += " AND academic_year = ?"
                    params.append(academic_year)
                sql += " ORDER BY klass"
                c.execute(sql, params)
            except sqlite3.OperationalError:
                # fallback — старый формат БД
                c.execute(
                    "SELECT DISTINCT klass FROM students "
                    "WHERE klass IS NOT NULL AND TRIM(klass) <> '' "
                    "ORDER BY klass"
                )
            classes = [row[0] for row in c.fetchall()]
            # Соединение остаётся в пуле: close() закрыл бы общий файл базы.
            return classes if classes else ["Нет данных"]
        except Exception as e:
            print(f"Ошибка при чтении классов из database.db: {e}")
            return ["Нет данных"]

    @staticmethod
    def calculate_grade(total_score, thresholds=None):
        """Расчёт оценки по баллам с учётом настраиваемой шкалы."""
        if total_score is None:
            return 2
        try:
            if isinstance(total_score, str):
                total_score = total_score.strip().replace(",", ".")
            score = float(total_score)
        except (ValueError, TypeError):
            return 2

        if thresholds is None:
            cached = getattr(_state, "grade_thresholds", None)
            if cached and isinstance(cached, dict):
                thresholds = cached
            else:
                try:
                    from app.core import settings_repo
                    fp = getattr(_state, "filepath", "")
                    thresholds = settings_repo.get_grade_thresholds(fp)
                    if hasattr(_state, "grade_thresholds"):
                        _state.grade_thresholds = thresholds
                except Exception:
                    thresholds = {"grade_2_min": 0, "grade_3_min": 4, "grade_4_min": 6, "grade_5_min": 9}

        min_5 = thresholds.get("grade_5_min", 9)
        min_4 = thresholds.get("grade_4_min", 6)
        min_3 = thresholds.get("grade_3_min", 4)

        if score >= min_5:
            return 5
        elif score >= min_4:
            return 4
        elif score >= min_3:
            return 3
        else:
            return 2

    def load_student_data(self, academic_year=None):
        """Загрузка данных об учениках из таблицы students в database.db.

        Если ``academic_year`` задан — только ученики этого учебного года.
        """
        db_path = self.filepath + "/database.db"
        students = read_students_from_db(db_path, academic_year=academic_year)
        return [
            [
                s["klass"],
                s["lname"],
                s["fname"],
                s["och"],
                f"{s['avg']:g}",
                str(s["level"]),
                str(s["id"]),
                int(s.get("is_exam", 0) or 0),
            ]
            for s in students
        ]

    def pere_stat(self):
        """Пересчёт среднего балла учеников по test_history и сохранение в students."""
        db_path = self.filepath + "/database.db"
        if not os.path.exists(db_path):
            return
        try:
            # Запись (пересчёт avg): ждём освобождения базы.
            with db_guard.long_operation("пересчёт среднего балла учеников"):
                conn = get_connection(db_path, timeout=DEFAULT_TIMEOUT)
                rows = conn.execute(
                    "SELECT student_id, AVG(COALESCE(grade, 0)), COUNT(*) "
                    "FROM test_history WHERE COALESCE(blocked, 0) = 0 "
                    "GROUP BY student_id"
                ).fetchall()
                averages = {
                    int(student_id): round(float(avg), 2)
                    for student_id, avg, count in rows
                    if count
                }
                student_ids = [
                    int(row[0])
                    for row in conn.execute(
                        "SELECT id FROM students WHERE COALESCE(klass, '') <> ''"
                    )
                ]
                conn.executemany(
                    "UPDATE students SET avg = ? WHERE id = ?",
                    [(averages.get(sid, 3.0), sid) for sid in student_ids],
                )
                conn.commit()
                # Свой запрос не виден кэшу до чужой фиксации — сбрасываем сразу.
                ref_cache.invalidate(db_path)
        except Exception as e:
            print(f"Ошибка при обновлении среднего балла в database.db: {e}")

    def update_uchenik_progress(self):
        """Обновление уровня учеников по среднему баллу в таблице students."""
        db_path = self.filepath + "/database.db"
        if not os.path.exists(db_path):
            return

        try:
            # Запись (UPDATE students): ждём освобождения базы.
            with db_guard.long_operation("обновление уровня учеников"):
                conn = get_connection(db_path, timeout=DEFAULT_TIMEOUT)
                c = conn.cursor()
                c.execute(
                    "UPDATE students SET level = CASE "
                    "WHEN COALESCE(avg, 0) <= 4 THEN 0 "
                    "WHEN COALESCE(avg, 0) <= 4.5 THEN 1 "
                    "ELSE 2 END"
                )
                conn.commit()
                # Свой запрос не виден кэшу до чужой фиксации — сбрасываем сразу.
                ref_cache.invalidate(db_path)
        except Exception as e:
            print(f"Ошибка при обновлении уровня учеников: {e}")

    def refresh_student_progress(self, student_id=None, *, connection=None):
        """Пересчитывает средний балл и динамический уровень учеников.

        Если передан ``student_id``, обновляется только этот ученик — после
        сдачи теста остальные средние не меняются, а на сетевой базе полный
        пересчёт всех учеников заметно медленнее. Без аргумента поведение
        прежнее: пересчитываются все ученики.

        ``connection`` — необязательное соединение вызывающего: тогда
        обновление входит в его транзакцию (один общий commit на сдачу).
        """
        db_path = self.filepath + "/database.db"
        if not os.path.exists(db_path):
            return
        owns_connection = connection is None
        try:
            # Запись (пересчёт avg/level): ждём освобождения базы.
            conn = (
                connection
                if connection is not None
                else get_connection(db_path, timeout=DEFAULT_TIMEOUT)
            )
        except Exception as ex:
            print(f"Ошибка при обновлении среднего балла в database.db: {ex}")
            return
        try:
            with db_guard.long_operation("обновление среднего балла и уровня ученика"):
                if student_id:
                    row = conn.execute(
                        "SELECT AVG(COALESCE(grade, 0)), COUNT(*) "
                        "FROM test_history WHERE student_id = ? "
                        "AND COALESCE(blocked, 0) = 0",
                        (int(student_id),),
                    ).fetchone()
                    avg = round(float(row[0]), 2) if row and row[1] else 3.0
                    level = 0 if avg <= 4 else (1 if avg <= 4.5 else 2)
                    conn.execute(
                        "UPDATE students SET avg = ?, level = ? WHERE id = ?",
                        (avg, level, int(student_id)),
                    )
                else:
                    rows = conn.execute(
                        "SELECT student_id, AVG(COALESCE(grade, 0)), COUNT(*) "
                        "FROM test_history WHERE COALESCE(blocked, 0) = 0 "
                        "GROUP BY student_id"
                    ).fetchall()
                    averages = {
                        int(sid): round(float(avg), 2)
                        for sid, avg, count in rows
                        if count
                    }
                    student_ids = [
                        int(row[0])
                        for row in conn.execute(
                            "SELECT id FROM students WHERE COALESCE(klass, '') <> ''"
                        )
                    ]
                    conn.executemany(
                        "UPDATE students SET avg = ? WHERE id = ?",
                        [(averages.get(sid, 3.0), sid) for sid in student_ids],
                    )
                    conn.execute(
                        "UPDATE students SET level = CASE "
                        "WHEN COALESCE(avg, 0) <= 4 THEN 0 "
                        "WHEN COALESCE(avg, 0) <= 4.5 THEN 1 "
                        "ELSE 2 END"
                    )
                if owns_connection:
                    conn.commit()
                    # Свой запрос не виден кэшу до чужой фиксации — сбрасываем
                    # сразу. При чужом соединении сброс делает вызывающий после
                    # своего commit (см. result_queue).
                    ref_cache.invalidate(db_path)
        except Exception as e:
            print(f"Ошибка при обновлении среднего балла в database.db: {e}")
            if owns_connection:
                try:
                    conn.rollback()
                except sqlite3.Error:
                    pass

    def get_classes_from_statistic(self):
        """Получение списка классов из истории тестов."""
        db_path = self.filepath + "/database.db"
        try:
            return test_history_repo.existing_classes(db_path)
        except Exception:
            return []

    @staticmethod
    def create_scrollable_canvas(parent, vertical_only=True):
        """Создаёт Canvas с прокруткой для использования в разных местах."""
        import tkinter as tk
        import tkinter.ttk as ttk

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
        """Настраивает стиль Stats.Treeview в палитре раздела «Администратор»."""
        import tkinter.ttk as ttk
        from app.ui.theme import Theme

        if style is None:
            style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Stats.Treeview",
            background="#FFFFFF",
            fieldbackground="#FFFFFF",
            foreground="#0F172A",
            rowheight=34,
            borderwidth=0,
            font=Theme.FONT_NORMAL,
        )
        style.configure(
            "Stats.Treeview.Heading",
            background="#2563EB",
            foreground="white",
            relief="flat",
            borderwidth=0,
            padding=(5, 6),
            font=Theme.FONT_NORMAL_BOLD,
        )
        style.map(
            "Stats.Treeview.Heading",
            background=[("active", "#1D4ED8")],
        )
        style.map(
            "Stats.Treeview",
            background=[("selected", "#DBEAFE")],
            foreground=[("selected", "#1D4ED8")],
        )
        return style

    @staticmethod
    def check_single_instance():
        """Проверка, что программа запущена в одном экземпляре."""
        if sys.platform == "win32":
            try:
                from tkinter import messagebox

                _state._mutex = ctypes.windll.kernel32.CreateMutexW(
                    None, False, "Global\\OGE_MATH_MUTEX"
                )
                last_error = ctypes.windll.kernel32.GetLastError()
                if last_error == 183:
                    messagebox.showwarning("Внимание", "Программа уже запущена.")
                    sys.exit(0)
            except Exception:
                pass

    @staticmethod
    def safe_grab_set(win):
        """Безопасный ``grab_set`` с поддержкой Linux.

        На Windows ``grab_set`` срабатывает сразу после создания Toplevel.
        На Linux (X11) окно должно быть уже отрисовано WM, иначе Tk бросает
        ``TclError: grab failed: window not viewable``. Сначала пробуем
        обработать отложенные операции через ``update_idletasks``; если этого
        недостаточно, откладываем установку grab через ``after`` до момента,
        когда окно действительно станет viewable.
        """
        import tkinter as tk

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

    @staticmethod
    def maximize_window(win):
        """Кроссплатформенная максимизация окна tkinter/customtkinter.

        На Windows работает ``state('zoomed')``; на Linux — атрибут ``-zoomed``;
        если оба варианта недоступны, окно растягивается по размеру экрана.
        Тихо возвращает управление при любых ошибках Tk, чтобы не падать
        при недоступном WM (например, в headless-окружении).
        """
        import tkinter as tk

        try:
            win.state("zoomed")
            return
        except tk.TclError:
            pass
        try:
            win.attributes("-zoomed", True)
            return
        except tk.TclError:
            pass
        try:
            win.geometry(
                f"{win.winfo_screenwidth()}x{win.winfo_screenheight()}+0+0"
            )
        except tk.TclError:
            pass

    @staticmethod
    def process_statistics(start_date_str, end_date_str):
        """Process statistics."""
        try:
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d")
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d")
        except ValueError as e:
            print(f"Ошибка: {e}. Проверьте, что введенные даты имеют формат 'ГГГГ-ММ-ДД'.")
            return

        tasks_results = {}

        db_path = os.path.join(_state.filepath, "database.db")
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = line.strip().split("|")

            try:
                date_str = parts[2]
                date = datetime.strptime(date_str, "%Y-%m-%d")
            except ValueError as e:

                print(f"Ошибка в данных: {e}")
                continue

            if start_date <= date <= end_date:
                for i in range(7, 17):
                    task = parts[i]
                    response_index = i + 19
                    try:
                        response = int(float(parts[response_index]))
                    except (ValueError, TypeError):
                        response = 0


                    if task not in tasks_results:
                        tasks_results[task] = [0, 0]

                    if response in [0, 1]:
                        tasks_results[task][response] += 1
                    else:


                        pass

        tasks_summary = []
        for task, results in tasks_results.items():
            tasks_summary.append(f"{task}: 0 - {results[0]}, 1 - {results[1]}")

        return ";".join(tasks_summary) if tasks_summary else None

    @staticmethod
    def generate_variants_batch(
        counts, num_variants, progress_bar, progress_label, done_btn, dlg
    ):
        """Формирует пакет вариантов с прогрессом"""
        from PIL import Image
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfgen import canvas as pdf_canvas

        num_tasks = len(counts)
        all_images = []
        current_date = datetime.now().strftime("%d.%m.%Y")


        progress_bar.set(0)
        progress_label.configure(text="Загрузка изображений...")
        dlg.update()

        storage = TaskStorage(_state.filepath)
        active_names = active_task_filenames(_state.filepath)
        for task_num in range(1, num_tasks + 1):
            need_per_variant = counts[task_num - 1]
            if need_per_variant == 0:
                continue

            # Выключенные задания в пакет вариантов не попадают.
            images = [
                full
                for name, full in storage.task_files(task_num)
                if (active_names is None or name in active_names)
                and full.lower().endswith((".png", ".jpg", ".jpeg"))
            ]

            if images:
                all_images.append((task_num, images))

        if not all_images:
            progress_label.configure(text="Не найдено изображений!")
            done_btn.pack(pady=10)
            done_btn.configure(command=dlg.destroy)
            return

        total_steps = num_variants * 2
        step = 0


        for variant_num in range(1, num_variants + 1):

            random_variant_id = random.randint(100000, 99999999)
            tasks_to_print = []


            for task_num, images_list in all_images:
                need = counts[task_num - 1]
                if need > 0:
                    random.shuffle(images_list)
                    chosen = images_list[:need]
                    for img_path in chosen:
                        tasks_to_print.append((task_num, img_path))


            total_tasks_in_variant = len(tasks_to_print)
            current_page = 1


            pdf_path = os.path.join(_state.filepath, f"variant_{variant_num:02d}.pdf")
            c = pdf_canvas.Canvas(pdf_path, pagesize=A4)
            width, height = A4

            font_path = "C:\\Windows\\Fonts\\arial.ttf"
            if os.path.exists(font_path):
                pdfmetrics.registerFont(TTFont("Arial", font_path))
                c.setFont("Arial", 14)
            else:
                c.setFont("Helvetica", 14)

            y = height - 50

            def draw_header(page_num, total_pages):
                """Шапка каждой страницы"""
                c.setFont("Arial", 12) if os.path.exists(font_path) else c.setFont(
                    "Helvetica", 12
                )
                header_text = f"Вариант №{random_variant_id} от {current_date}. Страница {page_num} из {total_pages}"
                c.drawString(50, height - 30, header_text)

            draw_header(
                current_page, total_tasks_in_variant // 4 + 1
            )

            y -= 60

            for task_idx, (t_num, img_path) in enumerate(tasks_to_print):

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
                except Exception:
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


        step += 1
        progress_bar.set(1.0)
        progress_label.configure(
            text=f"Готово! Созданы файлы variant_01.pdf - variant_{num_variants:02d}.pdf"
        )
        done_btn.pack(pady=10)
        done_btn.configure(command=dlg.destroy)

    @staticmethod
    def update_surname_list(*args):
        """Обновляет surname list."""
        selected_class = _state.class_var.get()
        surnames_map = {}
        for student in _state.students_data:
            if student[0] == selected_class:
                sn = student[1]
                is_ex = int(student[7]) if len(student) > 7 else 0
                if sn not in surnames_map:
                    surnames_map[sn] = False
                if is_ex:
                    surnames_map[sn] = True

        display_surnames = []
        for sn in sorted(surnames_map.keys()):
            display_surnames.append(f"{sn} *" if surnames_map[sn] else sn)

        _state.surname_combobox["values"] = display_surnames if display_surnames else ["Нет данных"]
        _state.surname_var.set("")

    @staticmethod
    def update_name_patronymic_list(*args):
        """Обновляет name patronymic list."""
        selected_class = _state.class_var.get()
        selected_surname = _state.surname_var.get().rstrip(" *").strip()

        names = sorted(
            set(
                student[2]
                for student in _state.students_data
                if student[0] == selected_class and student[1] == selected_surname
            )
        )
        patronymics = sorted(
            set(
                student[3]
                for student in _state.students_data
                if student[0] == selected_class and student[1] == selected_surname
            )
        )

        if len(names) == 1:
            _state.name_var.set(names[0])
        else:
            _state.name_combobox["values"] = names if names else ["Нет данных"]

        if len(patronymics) == 1:
            _state.patronymic_var.set(patronymics[0])
        else:
            _state.patronymic_combobox["values"] = patronymics if patronymics else ["Нет данных"]

    @staticmethod
    def update_student_skills_after_test(
        student_key,
        task_results,
        filepath,
        theory_used_tasks=None,
        student_id=None,
        *,
        connection=None,
        student_skills=None,
    ):
        """
        Обновление микронавыков ученика после сдачи теста.

        Аргументы:
        - student_key: строка вида "class_surname_name_patronymic"
        - task_results: список кортежей [(task_num, filename, is_solved), ...]
        - filepath: путь к папке с данными
        - theory_used_tasks: множество номеров заданий (1-10), где использовалась теория
        - student_skills: уже прочитанный JSON навыков ученика (строка) или
          готовый словарь — тогда лишний SELECT по students не делается

        Логика:
        - Если задание решено: повысить все навыки на 0.2 (но не больше 1.0)
        - Если задание не решено: понизить все навыки на 0.2 (но не меньше 0.0)
        - Если задание решено С теорией: повысить на 0.15 (вместо 0.2)
        """


        if _state.skills_updated_flag:
            print(f"⚠️ Пропуск обновления навыков (уже обновлены для этого теста)")
            return

        db_path = filepath + "/database.db"


        parts = student_key.split("_")
        if len(parts) < 4:
            return

        class_number = parts[0]
        surname = parts[1]
        name = parts[2]
        patronymic = parts[3] if len(parts) > 3 else ""


        owns_connection = connection is None
        # Навыки читаются не больше одного раза: либо их дал вызывающий, либо
        # они забираются тем же запросом, что и id (раньше на поиск ученика и
        # чтение его навыков уходили два SELECT по одной и той же строке).
        skills_raw = student_skills
        if not student_id and os.path.exists(db_path):
            try:
                # Поиск id/навыков — первый шаг записи: ждём как при записи.
                lookup_conn = (
                    connection
                    if connection is not None
                    else get_connection(db_path, timeout=DEFAULT_TIMEOUT)
                )
                lookup_cur = lookup_conn.cursor()
                lookup_cur.execute(
                    "SELECT id, skills FROM students "
                    "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                    "AND COALESCE(och, '') = ? LIMIT 1",
                    (class_number, surname, name, patronymic),
                )
                row = lookup_cur.fetchone()
                if row:
                    student_id = int(row[0])
                    if skills_raw is None:
                        skills_raw = row[1]
            except Exception as e:
                print(f"Ошибка поиска ID ученика {student_key}: {e}")

        if student_id is None:
            print(f"Не удалось найти ID ученика {student_key}")
            return


        if not os.path.exists(db_path):
            return

        try:
            # Запись (UPDATE students.skills): ждём освобождения базы.
            conn = (
                connection
                if connection is not None
                else get_connection(db_path, timeout=DEFAULT_TIMEOUT)
            )
        except Exception as ex:
            print(f"Ошибка обновления навыков ученика: {ex}")
            return
        try:
            with db_guard.long_operation("обновление микронавыков после теста"):
                c = conn.cursor()


                if isinstance(skills_raw, dict):
                    student_skills = dict(skills_raw)
                else:
                    if skills_raw is None:
                        c.execute("SELECT skills FROM students WHERE id = ?", (student_id,))
                        row = c.fetchone()
                        skills_raw = row[0] if row else None
                    if skills_raw:
                        try:
                            student_skills = json.loads(skills_raw)
                        except json.JSONDecodeError:
                            student_skills = {}
                    else:
                        student_skills = {}


                updated_skills_log = {}

                # Один SELECT на все задания вместо SELECT на каждое: наборы
                # навыков по заданию не меняются, меняется только число запросов.
                task_ids = [f"{num}/{filename}" for num, filename, _ in task_results]
                skills_by_task = _load_task_skill_map(conn, task_ids)

                for task_num, filename, is_solved in task_results:

                    task_id = f"{task_num}/{filename}"
                    skill_rows = skills_by_task.get(task_id)

                    if not skill_rows:

                        print(f"Задание {task_num}/{filename} не имеет навыков в базе")
                        continue


                    used_theory = theory_used_tasks and task_num in theory_used_tasks


                    skills_in_this_task = (
                        set()
                    )

                    for skill_id in skill_rows:
                        skill_key = str(skill_id)


                        if skill_key in skills_in_this_task:
                            continue
                        skills_in_this_task.add(skill_key)

                        current_value = student_skills.get(
                            skill_key, 0.0
                        )
                        old_value = current_value

                        if is_solved:
                            if used_theory:

                                new_value = min(1.0, current_value + 0.15)
                                delta = +0.15
                            else:

                                new_value = min(1.0, current_value + 0.2)
                                delta = +0.2
                        else:

                            new_value = current_value
                            delta = 0.0

                        student_skills[skill_key] = round(new_value, 2)


                        if skill_key not in updated_skills_log:
                            updated_skills_log[skill_key] = []
                        updated_skills_log[skill_key].append(
                            (task_num, filename, delta, old_value, new_value)
                        )


                skills_json = json.dumps(student_skills, ensure_ascii=False)
                c.execute(
                    "UPDATE students SET skills = ? WHERE id = ?", (skills_json, student_id)
                )
                if owns_connection:
                    conn.commit()

                _state.skills_updated_flag = True

                print(f"\n=== Обновление навыков ученика {student_key} ===")
                print(f"Результаты заданий: {task_results}")
                print(f"Теория использована в заданиях: {theory_used_tasks}")
                for skill_id, updates in updated_skills_log.items():
                    for task_num, filename, delta, old_val, new_val in updates:
                        print(
                            f"  Навык {skill_id}: задание {task_num}/{filename} | {old_val:.2f} -> {new_val:.2f} (delta={delta:+.2f})"
                        )
                print(f"Итоговые навыки: {student_skills}\n")

        except Exception as ex:
            print(f"Ошибка обновления навыков ученика: {ex}")
            if owns_connection:
                try:
                    conn.rollback()
                except sqlite3.Error:
                    pass

    @staticmethod
    def collect_class_averages(db_path):
        """Возвращает (class_names, class_averages) — средние баллы по классам.

        Источник данных — таблица ``students`` из ``database.db``. Аргумент
        ``db_path`` указывает либо на сам файл базы, либо на каталог,
        содержащий ``database.db``.
        """
        if os.path.isdir(db_path):
            db_path = os.path.join(db_path, "database.db")

        class_scores = defaultdict(list)
        try:
            # Средние по классам — данные отчёта: короткий экранный таймаут.
            conn = get_connection(db_path, timeout=SCREEN_TIMEOUT)
            c = conn.cursor()
            c.execute(
                "SELECT COALESCE(klass, ''), COALESCE(avg, 0.0) FROM students "
                "WHERE klass IS NOT NULL AND TRIM(klass) <> ''"
            )
            for class_name, avg in c.fetchall():
                class_scores[class_name].append(float(avg))
            # Соединение остаётся в пуле: close() закрыл бы общий файл базы.
        except Exception as e:
            print(f"Ошибка при чтении средних баллов из database.db: {e}")
            return [], []

        average_scores = {
            cls: round(sum(scores) / len(scores), 2)
            for cls, scores in class_scores.items()
        }
        keys = sorted(average_scores.keys())
        return keys, [average_scores[k] for k in keys]

