"""Дизайн-система Qt-интерфейса OfflineOGE.

Реэкспорты сделаны ленивыми: импорт любого подмодуля (например,
``app.ui_qt.design.widgets``) не должен подтягивать matplotlib и остальную
дизайн-систему. Тяжёлые модули загружаются только при обращении к имени.
"""

from __future__ import annotations

import importlib

_EXPORTS = {
    "CHART_COLORS": "app.ui_qt.design.charts",
    "ChartCanvas": "app.ui_qt.design.charts",
    "ChartCard": "app.ui_qt.design.charts",
    "chart_color": "app.ui_qt.design.charts",
    "configure_matplotlib": "app.ui_qt.design.charts",
    "horizontal_bars": "app.ui_qt.design.charts",
    "make_figure": "app.ui_qt.design.charts",
    "polish_axes": "app.ui_qt.design.charts",
    "show_empty": "app.ui_qt.design.charts",
    "truncate_label": "app.ui_qt.design.charts",
    "FlowLayout": "app.ui_qt.design.flow",
    "ResponsiveGrid": "app.ui_qt.design.flow",
    "apply_native_theme": "app.ui_qt.design.native",
    "install_window_title_filter": "app.ui_qt.design.native",
    "build_app_qss": "app.ui_qt.design.qss",
    "NavItem": "app.ui_qt.design.shell",
    "ShellWindow": "app.ui_qt.design.shell",
    "Sidebar": "app.ui_qt.design.shell",
    "Card": "app.ui_qt.design.widgets",
    "FilterBar": "app.ui_qt.design.widgets",
    "ImagePreviewLabel": "app.ui_qt.design.widgets",
    "KpiCard": "app.ui_qt.design.widgets",
    "PageHeader": "app.ui_qt.design.widgets",
    "apply_card": "app.ui_qt.design.widgets",
    "apply_table_style": "app.ui_qt.design.widgets",
    "build_filter_card": "app.ui_qt.design.widgets",
    "build_header": "app.ui_qt.design.widgets",
    "card_style": "app.ui_qt.design.widgets",
    "empty_state": "app.ui_qt.design.widgets",
    "filter_label": "app.ui_qt.design.widgets",
    "make_button": "app.ui_qt.design.widgets",
    "make_icon_button": "app.ui_qt.design.widgets",
    "make_table": "app.ui_qt.design.widgets",
    "page_background": "app.ui_qt.design.widgets",
    "summary_chip": "app.ui_qt.design.widgets",
    "table_style": "app.ui_qt.design.widgets",
}


def __getattr__(name: str):
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(module_name), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_EXPORTS))
