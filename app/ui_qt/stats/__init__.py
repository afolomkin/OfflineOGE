"""Qt-статистика OfflineOGE.

Пакет развивается параллельно с legacy-хабом `app/stats/hub.py`:
непортированные разделы доступны через заглушку и Tk-fallback.
"""

from app.ui_qt.stats.window import StatisticsWindow

__all__ = ["StatisticsWindow"]
