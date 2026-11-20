"""Opt-in diagnostics for GUI event-loop stalls and selected timings."""

from __future__ import annotations

import os
import sys
import time
from contextlib import contextmanager

from PySide6.QtCore import QObject, Qt, QTimer, Slot


ENABLED = os.environ.get("OFFLINEOGE_GUI_METRICS", "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
try:
    STALL_THRESHOLD_MS = max(
        50, int(os.environ.get("OFFLINEOGE_GUI_STALL_MS", "500"))
    )
except ValueError:
    STALL_THRESHOLD_MS = 500
REPORT_INTERVAL_SECONDS = 5.0
_MONITOR_INTERVAL_MS = 250
_monitor: "_GuiStallMonitor | None" = None
_last_reports: dict[str, float] = {}


def _report(kind: str, name: str, elapsed_ms: float) -> None:
    """Print at most one message per source every five seconds."""
    now = time.monotonic()
    key = f"{kind}:{name}"
    if now - _last_reports.get(key, 0.0) < REPORT_INTERVAL_SECONDS:
        return
    _last_reports[key] = now
    print(f"[gui-metrics] {kind} {name}: {elapsed_ms:.1f} ms", file=sys.stderr)


class _GuiStallMonitor(QObject):
    """Measure QTimer scheduling delay without intercepting input events."""

    def __init__(self, app) -> None:
        super().__init__(app)
        self._expected = time.monotonic() + _MONITOR_INTERVAL_MS / 1000.0
        self._timer = QTimer(self)
        self._timer.setInterval(_MONITOR_INTERVAL_MS)
        self._timer.timeout.connect(self._check, Qt.ConnectionType.DirectConnection)
        self._timer.start()

    @Slot()
    def _check(self) -> None:
        now = time.monotonic()
        delay_ms = (now - self._expected) * 1000.0
        self._expected = now + _MONITOR_INTERVAL_MS / 1000.0
        if delay_ms >= STALL_THRESHOLD_MS:
            _report("stall", "event-loop", delay_ms)


def install(app) -> None:
    """Install one monitor; without the environment flag this is a no-op."""
    global _monitor
    if not ENABLED or _monitor is not None or app is None:
        return
    _monitor = _GuiStallMonitor(app)


@contextmanager
def measure(name: str, *, threshold_ms: float = 100.0):
    """Time a selected GUI operation; usable as a decorator or context manager."""
    if not ENABLED:
        yield
        return
    started = time.perf_counter()
    try:
        yield
    finally:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if elapsed_ms >= threshold_ms:
            _report("timing", name, elapsed_ms)


__all__ = ["ENABLED", "install", "measure"]
