---
name: python
description: Python project conventions for OfflineOGE. Use when writing or editing Python code in app/, qapp/, or fapp/. Covers imports, naming, state management, bootstrap patterns, and type hints.
---

# Python — OfflineOGE Project Conventions

## Python & style
- Python 3.11+
- `from __future__ import annotations` in newer modules
- Modules: `snake_case.py`, classes: `PascalCase`, functions: `snake_case`
- Private internals prefixed with `_` (files, classes, functions)
- Constants: `UPPER_CASE`
- Russian docstrings for business logic; English for new infrastructure code

## Imports
- Legacy classes use `from app._deps import *` — do NOT change this
- New code (qapp/ui_qt/, fapp/) uses explicit, targeted imports per file
- Side-effect-only imports get `# noqa: F401`
- Never import from `app._deps` in new code

## State management (`app/_state.py`)
- Mutable module-level globals: `from app import _state`, then `_state.X`
- No getters/setters — direct attribute access
- State is duplicated: `app/_state.py` == `qapp/_state.py`
- Add new shared globals there, next to existing ones
- fapp uses `fapp/state.py` with a dataclass `AppState` instead

## Bootstrap sequence
1. `start.py` → `qapp/main_qt.py::main(ver)`
2. `_bootstrap_state()` reads `set.txt` → `_state.filepath`, loads DB settings
3. A hidden `ctk.CTk()` root is created (`_state.nachalo`)
4. A daemon thread runs the Qt event loop
5. Tkinter `root.mainloop()` stays alive for legacy windows
6. Cross-thread bridge (`qapp/ui_qt/bridge.py`) signals Qt thread

## Testing
- No formal test framework (no pytest, no unittest)
- Manual GUI testing only; write defensive `try/except` blocks

## Dependency management
- No `requirements.txt` for main app — implicit via imports
- Qt variant needs: PySide6, qtawesome, matplotlib (FigureCanvasQTAgg)
- Common: customtkinter, Pillow, matplotlib, numpy, pandas, reportlab, cryptography
