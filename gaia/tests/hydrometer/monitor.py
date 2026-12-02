"""
Hydrometer Monitor — singleton floating window showing all active sessions.

Shows elapsed time, next due reading, and countdown for every open
HydrometerDataEntryDialog.  Double-click a row to bring that session to front.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .data_entry import ACTIVE_DIALOGS, _fmt_time, _hms

_MONITOR_INSTANCE: "HydrometerMonitorDialog | None" = None


def open_monitor(parent: QWidget | None = None) -> "HydrometerMonitorDialog":
    """Return the singleton monitor, creating it if needed, and bring it to front."""
    global _MONITOR_INSTANCE
    if _MONITOR_INSTANCE is None or not _MONITOR_INSTANCE.isVisible():
        _MONITOR_INSTANCE = HydrometerMonitorDialog(parent=parent)
    _MONITOR_INSTANCE.show()
    _MONITOR_INSTANCE.raise_()
    _MONITOR_INSTANCE.activateWindow()
    return _MONITOR_INSTANCE


class HydrometerMonitorDialog(QDialog):
    """Floating always-on-top window with a live table of all active hydrometer sessions."""

    _COLS = ("Project", "Sample", "Status", "Elapsed", "Next Reading", "Countdown")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.Window | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Hydrometer Monitor — Active Sessions")
        self.setMinimumSize(760, 260)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        title = QLabel("Active Hydrometer Sessions")
        title.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; "
            "font-weight: 600; color: #1c1a15;"
        )
        layout.addWidget(title)

        self._table = QTableWidget(0, len(self._COLS))
        self._table.setHorizontalHeaderLabels(list(self._COLS))
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setAlternatingRowColors(True)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.doubleClicked.connect(self._on_double_click)
        layout.addWidget(self._table, 1)

        hint = QLabel("Double-click a row to bring that session window to front.")
        hint.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 11px; "
            "font-style: italic; color: #8f8a76;"
        )
        layout.addWidget(hint)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(1000)
        self._refresh_timer.timeout.connect(self._refresh)
        self._refresh_timer.start()

        self._refresh()

    def _refresh(self) -> None:
        active = {k: v for k, v in ACTIVE_DIALOGS.items() if v.isVisible()}

        self._table.setRowCount(0)
        for key, dlg in active.items():
            row_idx = self._table.rowCount()
            self._table.insertRow(row_idx)

            proj_code = dlg._project.code
            sample_label = dlg._sample.label

            if dlg._is_edit:
                status = "Edit mode"
                elapsed_str = "—"
                next_str = "—"
                countdown_str = "—"
            elif dlg._is_paused:
                status = "Paused"
                elapsed_s = dlg._paused_elapsed_s
                elapsed_str = _hms(elapsed_s)
                next_due = next(
                    (r for r in dlg._reading_rows
                     if not r.entered and r.time_min * 60 > elapsed_s),
                    None,
                )
                next_str = _fmt_time(next_due.time_min) if next_due else "All done"
                countdown_str = "paused"
            elif dlg._started_at is not None:
                status = "Running"
                elapsed_s = (datetime.now() - dlg._started_at).total_seconds()
                elapsed_str = _hms(elapsed_s)
                next_due = next(
                    (r for r in dlg._reading_rows
                     if not r.entered and r.time_min * 60 > elapsed_s),
                    None,
                )
                if next_due is not None:
                    next_str = _fmt_time(next_due.time_min)
                    due_s = next_due.time_min * 60 - elapsed_s
                    countdown_str = (
                        f"overdue {_hms(abs(due_s))}" if due_s < 0 else _hms(due_s)
                    )
                elif all(r.entered for r in dlg._reading_rows):
                    next_str = "All done"
                    countdown_str = "—"
                else:
                    next_str = "—"
                    countdown_str = "—"
            else:
                status = "Not started"
                elapsed_str = "—"
                next_str = "—"
                countdown_str = "—"

            for col, text in enumerate(
                [proj_code, sample_label, status, elapsed_str, next_str, countdown_str]
            ):
                item = QTableWidgetItem(text)
                item.setData(Qt.UserRole, key)
                self._table.setItem(row_idx, col, item)

    def _on_double_click(self, index: Any) -> None:
        key_item = self._table.item(index.row(), 0)
        if key_item is None:
            return
        key = key_item.data(Qt.UserRole)
        dlg = ACTIVE_DIALOGS.get(key)
        if dlg and dlg.isVisible():
            dlg.raise_()
            dlg.activateWindow()

    def closeEvent(self, event: Any) -> None:
        global _MONITOR_INSTANCE
        self._refresh_timer.stop()
        _MONITOR_INSTANCE = None
        event.accept()
