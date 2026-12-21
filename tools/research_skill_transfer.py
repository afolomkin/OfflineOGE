"""CLI-обёртка разведочного исследования переноса микронавыков.

Сам расчёт живёт в :mod:`app.stats.data.skill_transfer` — его использует и
раздел «Перенос навыков» панели администратора. Скрипт только читает базу
и складывает результаты в ``output/skill_transfer/<year>/``.

Запуск::

    python tools/research_skill_transfer.py --year 2025-2026
    python tools/research_skill_transfer.py --year 2026-2027 --min-attempts 5
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.stats.data.skill_transfer import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
