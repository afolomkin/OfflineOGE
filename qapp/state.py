from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AppState:
    vers: str = ""
    filepath: str = ""
    organization_name: str = ""
    task_count: int = 0
    active_student: str = "Не выбран"
    total_tests: int = 0
    graph_start_date: str = ""
    graph_end_date: str = ""
    extra: dict[str, Any] = field(default_factory=dict)
