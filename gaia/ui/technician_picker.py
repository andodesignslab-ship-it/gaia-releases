"""
Technician picker — combo box populated from project.technicians with
an "Other..." escape hatch that reveals a free-text field.

Used on every data-entry form and every edit-audit dialog so naming
is consistent and typos don't multiply across records.
"""

from __future__ import annotations

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (
    QWidget,
    QHBoxLayout,
    QComboBox,
    QLineEdit,
)


OTHER_LABEL = "Other..."


class TechnicianPicker(QWidget):
    """Combo populated from project.technicians + Other... escape hatch."""

    valueChanged = Signal(str)

    def __init__(
        self,
        technicians: list[str],
        initial: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._technicians = [t for t in technicians if t.strip()]

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._combo = QComboBox()
        self._combo.addItems(self._technicians)
        self._combo.addItem(OTHER_LABEL)
        self._combo.currentIndexChanged.connect(self._on_combo_changed)

        self._other_edit = QLineEdit()
        self._other_edit.setPlaceholderText("Name")
        self._other_edit.textChanged.connect(
            lambda t: self.valueChanged.emit(t.strip())
        )
        self._other_edit.hide()

        layout.addWidget(self._combo, 1)
        layout.addWidget(self._other_edit, 1)

        # Initialize state — if `initial` matches a known technician
        # select it; otherwise drop into "Other..." with it prefilled.
        self.set_value(initial)

    # ------------------------------------------------------------------ #
    # Public API                                                         #
    # ------------------------------------------------------------------ #

    def value(self) -> str:
        """Return the current technician name, stripped."""
        if self._combo.currentText() == OTHER_LABEL:
            return self._other_edit.text().strip()
        return self._combo.currentText().strip()

    def set_value(self, name: str) -> None:
        name = (name or "").strip()
        if name in self._technicians:
            self._combo.setCurrentText(name)
            self._other_edit.hide()
            self._other_edit.clear()
        elif name:
            # Name isn't in the known list — show Other... with prefill.
            self._combo.setCurrentText(OTHER_LABEL)
            self._other_edit.setText(name)
            self._other_edit.show()
        else:
            # Leave combo on its first item (or Other if empty list).
            if self._technicians:
                self._combo.setCurrentIndex(0)
                self._other_edit.hide()
            else:
                self._combo.setCurrentText(OTHER_LABEL)
                self._other_edit.show()

    # ------------------------------------------------------------------ #
    # Internal                                                           #
    # ------------------------------------------------------------------ #

    def _on_combo_changed(self) -> None:
        if self._combo.currentText() == OTHER_LABEL:
            self._other_edit.show()
            self._other_edit.setFocus()
        else:
            self._other_edit.hide()
            self._other_edit.clear()
        self.valueChanged.emit(self.value())