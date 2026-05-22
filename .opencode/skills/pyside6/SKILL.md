---
name: pyside6
description: PySide6 (Qt for Python) patterns used in OfflineOGE's qapp/ overlay. Use when building or editing Qt widgets, signals/slots, stylesheets, or embedding matplotlib charts.
---

# PySide6 — OfflineOGE Qt Patterns

## Widget structure
- **No .ui files** — all UI built programmatically in Python
- `QMainWindow` with `FramelessWindowHint` + custom `_TopBar` for window dragging
- `QStackedWidget` for page navigation; `QSplitter` for resizable panes
- `QFrame#sidebar`, `QFrame#chart-card`, etc. — use `setObjectName()` for QSS selectors
- Custom `_GradientHeader` with `QPainter` gradient + shimmer animation
- `QGraphicsDropShadowEffect` for card elevation
- `QGraphicsOpacityEffect` + `QPropertyAnimation` for fade-in effects

## Layouts
- `QVBoxLayout` / `QHBoxLayout` as primary layout managers
- `QGridLayout` for card grids (setRowStretch/setColumnStretch)
- `QFormLayout` for property rows (editors)
- Always set `setContentsMargins()` and `setSpacing()` explicitly

## Signals & slots
- `btn.clicked.connect(self._handler)` — direct connections
- Cross-thread: `Signal()` on a `QObject` singleton (see `bridge.py`)
- `Qt.QueuedConnection` when crossing thread boundaries
- `QTimer.timeout` for periodic animations; `QTimer.singleShot` for delayed effects
- `QPropertyAnimation` on `b"opacity"` / `b"geometry"` with `QEasingCurve`

## Styling
- Inline `setStyleSheet()` with Theme color f-strings
- `Theme` class (`qapp/ui_qt/theme.py`) — namespace of color constants + `qss()` classmethod
- App-level: `app.setStyleSheet(Theme.qss())`
- Widget-level: per-class QSS with `setObjectName()` selectors
- Custom `paintEvent` only when standard QSS is insufficient

## Matplotlib integration
- `matplotlib.backends.backend_qtagg.FigureCanvasQTAgg` to embed in Qt layouts
- Configure `matplotlib.rcParams` globally to match Theme
- Use inside styled `QFrame#chart-card` containers

## Cross-thread bridge (unique to this project)
- `qapp/ui_qt/bridge.py` defines a `QObject` singleton `app_bridge` with `Signal()`
- Connected in Qt thread: `app_bridge.signal.connect(slot, Qt.QueuedConnection)`
- Emitted from tkinter thread via `_state.nachalo.after(0, ...)`
- Use this pattern whenever a Qt dialog must open from legacy tkinter code

## Stub views
- `qapp/ui_qt/testing_view.py`, `stats_view.py`, `admin_view.py` are stubs
- Replace them with real implementations when migrating those features to Qt
