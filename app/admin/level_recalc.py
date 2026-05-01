"""Auto-split from start.py (classes: RecalcPasswordWindow, LevelRecalcWindow)."""

from app._deps import *  # noqa: F401,F403
from app import _state

from app.ui.theme import Theme
from app.core.utils import Utils


class RecalcPasswordWindow:
    """Маленькое окно ввода пароля; при правильном пароле открывает :class:`LevelRecalcWindow`."""

    def __init__(self):
        """Инициализирует виджет и раскладывает UI."""


        def check_password():
            """Проверить пароль; если верный — запустить пересчёт уровня заданий."""
            if password_entry.get() == "oCG9NA":
                LevelRecalcWindow()
            else:
                messagebox.showwarning(
                    "Неверный пароль", "Пароль неверный. Доступ запрещен."
                )


        root = tk.Tk()
        root.title("Проверка пароля")


        password_label = tk.Label(root, text="Введите пароль:")
        password_label.pack()


        password_entry = tk.Entry(root, show="*")
        password_entry.pack()


        submit_button = tk.Button(root, text="Отправить", command=check_password)
        submit_button.pack()


        root.mainloop()


class LevelRecalcWindow:
    """Процедура пересчёта уровней заданий по статистике решений за период."""

    def __init__(self):
        """Инициализирует виджет и раскладывает UI."""
        def call_recalculate():
            """Call recalculate."""
            start_date = start_date_entry.get()
            end_date = end_date_entry.get()

            statistic_results = Utils.process_statistics(start_date, end_date)

            if not statistic_results:
                messagebox.showinfo("Инфо", "Нет данных за выбранный период")
                return


            filtered_results_parts = [
                part for part in statistic_results.split(";") if "0 - 0" not in part
            ]


            list_bad_performance = []
            list_good_performance = []
            list_other = []


            for result in filtered_results_parts:

                try:
                    parts = result.split(": ")
                    image_name = parts[0]
                    counts = parts[1].split(", ")
                    count_0 = int(counts[0].split(" - ")[1])
                    count_1 = int(counts[1].split(" - ")[1])
                    total = count_0 + count_1

                    if total > 0:

                        if count_0 > 0 and ((count_0 / total) > 0.85):
                            list_bad_performance.append(image_name)
                        elif count_1 > 0 and ((count_1 / total) > 0.85):
                            list_good_performance.append(image_name)
                        else:
                            list_other.append(image_name)
                except Exception as e:
                    print(f"Ошибка парсинга статистики: {e}")


            file_path = _state.filepath + "/otvety/Otvet.txt"
            updated_lines = []

            try:

                lines = _state.utils.load_encrypted(file_path, _state.key)

                if not lines:
                    messagebox.showerror("Ошибка", "Не удалось прочитать файл ответов")
                    return


                for line in lines:
                    parts = line.strip().split()
                    if len(parts) < 3:
                        updated_lines.append(line)
                        continue

                    task_name = parts[0]
                    task_response = parts[1]
                    try:
                        task_difficulty = int(parts[2])
                    except ValueError:
                        updated_lines.append(line)
                        continue

                    if task_name in list_bad_performance and task_difficulty > 0:
                        task_difficulty -= 1
                    elif task_name in list_good_performance and task_difficulty < 2:
                        task_difficulty += 1


                    updated_line = f"{task_name} {task_response} {task_difficulty}\n"
                    updated_lines.append(updated_line)


                _state.utils.save_encrypted(file_path, _state.key, updated_lines)

                messagebox.showinfo("Успех", "Уровни сложности успешно пересчитаны!")
                exit_app()

            except Exception as e:
                messagebox.showerror(
                    "Ошибка", f"Произошла ошибка при обновлении файла: {e}"
                )

        def exit_app():
            """Exit app."""
            _state.utils.filelog("Выход из меню пересчета.")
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
            root, text="Пересчитать сложность", command=call_recalculate, bg=Theme.BG_HOVER
        )
        recalculate_button.pack(pady=20)

        exit_button = tk.Button(root, text="Закрыть", command=exit_app)
        exit_button.pack()

        root.mainloop()

