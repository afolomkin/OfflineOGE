"""Auto-split from start.py (classes: DataManager)."""

from app._deps import *  # noqa: F401,F403
from app import _state


class DataManager:
    """Класс для централизованной загрузки и кэширования данных."""

    def __init__(self, base_path):
        """Запоминает корень данных, от которого считаются все пути."""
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

