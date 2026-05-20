from __future__ import annotations

from app.core import db_pool, settings_repo

try:
    from app.core import data_manager
except ModuleNotFoundError:
    data_manager = None

try:
    DataManager = data_manager.DataManager if data_manager is not None else None
    read_students_from_db = (
        data_manager.read_students_from_db if data_manager is not None else None
    )
except AttributeError:
    DataManager = None
    read_students_from_db = None

__all__ = [
    "DataManager",
    "data_manager",
    "db_pool",
    "read_students_from_db",
    "settings_repo",
]
