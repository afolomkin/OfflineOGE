from __future__ import annotations

from PySide6.QtWidgets import QStackedWidget, QWidget


class Router:
    def __init__(self) -> None:
        self._stack: QStackedWidget | None = None
        self._routes: dict[str, QWidget] = {}

    def install(self, stack: QStackedWidget) -> None:
        self._stack = stack

    def add_route(self, name: str, widget: QWidget) -> None:
        self._routes[name] = widget
        if self._stack is not None:
            self._stack.addWidget(widget)

    def navigate(self, name: str) -> None:
        if self._stack is None:
            return
        widget = self._routes.get(name)
        if widget is not None:
            self._stack.setCurrentWidget(widget)

    @property
    def current_route(self) -> str:
        if self._stack is None:
            return ""
        current = self._stack.currentWidget()
        for name, widget in self._routes.items():
            if widget is current:
                return name
        return ""
