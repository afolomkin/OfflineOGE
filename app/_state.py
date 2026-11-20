"""Shared mutable module-level state for the app package.

The original start.py kept a lot of module-level globals (``filepath``,
``utils``, ``SCALE_FACTOR``, ``task_elapsed_time`` …). After
the split, every module that reads or writes those values references them
through this module:

    from app import _state
    ...
    _state.utils.filelog("hello")

All names start out with safe defaults (``None`` / empty container). They
are populated during application startup by ``app/main_qt.py``.

Splitting storage this way keeps the behaviour identical to start.py: a
single attribute on the ``_state`` module is shared by every importer.
"""
from __future__ import annotations

from collections import Counter


vers: str = ""
filepath: str = ""
GRAPH_START_DATE: str = ""
GRAPH_END_DATE: str = ""
current_academic_year: str = ""
current_school: str = ""
grade_thresholds: dict[str, int] = {
    "grade_2_min": 0,
    "grade_3_min": 4,
    "grade_4_min": 6,
    "grade_5_min": 9,
}


key: bytes = b""
filename: str = ""
max_tasks: int = 10
subject_name: str = "Информатике"
oge_title: str = "ОГЭ по Информатике"
subject_profile = None


CYRILLIC_KEYSYM_TO_CHAR: dict = {}


utils = None
skill_manager = None
logo_photo = None
logo_photo_small = None
_logo_pil = None
_logo_pil_small = None


_mutex = None


SCALE_FACTOR: float = 1.0


task_elapsed_time: dict = {}
task_start_times: dict = {}
active_task = None
start_time = None
theory_used_tasks: Counter = Counter()
skills_updated_flag: bool = False


current_image = None
chernovik = None


students_data: list = []
selected_student_fio: str = ""
class_var = None
surname_var = None
name_var = None
patronymic_var = None
surname_combobox = None
name_combobox = None
patronymic_combobox = None
class_combobox = None


time_prohojdenye = None
total_score = None
grade = None
total_spent_before: int = 0


s = None
plant_stage: int = 0


selected_student = None


pending_test_data: dict | None = None

#: База занята другой копией: старт идёт в «безопасном режиме» — без записи
#: в базу, с быстрыми таймаутами и подсказкой в главном окне.
db_busy: bool = False
#: Когда (``time.monotonic``) последний раз проверяли занятость базы.
db_busy_checked: float = 0.0
