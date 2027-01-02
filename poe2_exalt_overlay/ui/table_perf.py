"""Batch update helpers for high-volume PySide6 QTableWidget / QAbstractItemView widgets."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from PySide6.QtWidgets import QTableWidget


@contextmanager
def batch_table_update(table: QTableWidget | None) -> Iterator[None]:
    """Temporarily suspend repaints, sorting, and signals while bulk-populating a QTableWidget.

    Reduces O(N^2) per-cell relayout/sort overhead to a single O(N) pass and safely
    restores the widget's original state even if an exception occurs.
    """
    if table is None:
        yield
        return
    was_updates = table.updatesEnabled()
    was_sorting = table.isSortingEnabled()
    was_blocked = table.signalsBlocked()
    table.setUpdatesEnabled(False)
    if was_sorting:
        table.setSortingEnabled(False)
    table.blockSignals(True)
    try:
        yield
    finally:
        table.blockSignals(was_blocked)
        if was_sorting:
            table.setSortingEnabled(True)
        table.setUpdatesEnabled(was_updates)
