"""Auto-split from start.py (classes: DataManager)."""

from app._deps import *  # noqa: F401,F403
from app import _state


STUDENTS_DF_COLUMNS = [
    "Класс",
    "Фамилия",
    "Имя",
    "Отчество",
    "Средний балл",
    "Уровень",
]


def read_students_from_db(db_path):
    """Возвращает список словарей с данными учеников из таблицы students.

    Каждый словарь содержит ключи: ``klass``, ``lname``, ``fname``, ``och``,
    ``avg``, ``level``, ``id``.
    """
    if not os.path.exists(db_path):
        return []
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute(
            "SELECT COALESCE(klass, ''), lname, fname, COALESCE(och, ''), "
            "COALESCE(avg, 0.0), COALESCE(level, 0), id "
            "FROM students ORDER BY klass, lname, fname"
        )
        rows = c.fetchall()
        conn.close()
    except Exception as e:
        print(f"Ошибка при чтении students из database.db: {e}")
        return []

    return [
        {
            "klass": row[0] or "",
            "lname": row[1] or "",
            "fname": row[2] or "",
            "och": row[3] or "",
            "avg": float(row[4]) if row[4] is not None else 0.0,
            "level": int(row[5]) if row[5] is not None else 0,
            "id": int(row[6]),
        }
        for row in rows
    ]


class DataManager:
    """Класс для централизованной загрузки и кэширования данных."""

    def __init__(self, base_path):
        """Запоминает корень данных, от которого считаются все пути."""
        self.base_path = base_path
        self._students_df = None
        self._stats_df = None

    def get_students(self, force_reload=False):
        """Загружает учеников из таблицы students в DataFrame и кэширует результат."""
        if self._students_df is None or force_reload:
            db_path = os.path.join(self.base_path, "database.db")
            try:
                students = read_students_from_db(db_path)
                if students:
                    self._students_df = pd.DataFrame(
                        [
                            [
                                s["klass"],
                                s["lname"],
                                s["fname"],
                                s["och"],
                                s["avg"],
                                s["level"],
                            ]
                            for s in students
                        ],
                        columns=STUDENTS_DF_COLUMNS,
                    )
                else:
                    self._students_df = pd.DataFrame(columns=STUDENTS_DF_COLUMNS)
            except Exception as e:
                print(f"Ошибка при чтении students из database.db: {e}")
                self._students_df = pd.DataFrame(columns=STUDENTS_DF_COLUMNS)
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
