"""
Modal dialog for editing an existing sample.

Exposes the editable fields: alias, soil type, notes. The label is
shown read-only (immutable by design). Assigned tests are also
read-only here — they're managed via the inline chip toggles and
bulk actions in the project detail view, which is faster for the
common case of reassigning tests across many samples.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QLineEdit,
    QTextEdit,
    QComboBox,
    QPushButton,
    QDialogButtonBox,
    QFrame,
)

from ..models import Sample
from ..tests_catalog import get_test


class SampleEditDialog(QDialog):
    """Edit a single sample's alias, soil type, and notes.

    Usage:
        dlg = SampleEditDialog(sample, parent=self)
        if dlg.exec() == QDialog.Accepted:
            updated = dlg.updated_sample()
            # persist updated into the project
    """

    def __init__(self, sample: Sample, parent=None) -> None:
        super().__init__(parent)
        # Work on a copy so the caller keeps the pristine original if
        # the user cancels. We only mutate `self._draft` on accept.
        self._original = sample
        self._draft = Sample(**sample.to_dict())
        self.setWindowTitle(f"Edit sample — {sample.label}")
        self.setMinimumWidth(520)
        self._build_ui()

    # ------------------------------------------------------------------ #
    # Public API                                                         #
    # ------------------------------------------------------------------ #

    def updated_sample(self) -> Sample:
        """Return the sample with user edits applied."""
        return self._draft

    # ------------------------------------------------------------------ #
    # UI                                                                 #
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(16)

        # Header — label + assigned tests (both read-only)
        layout.addWidget(self._build_header())

        # Editable fields
        layout.addLayout(self._build_editable_fields())

        # Actions
        btns = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _build_header(self) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #f7f2e2; border: 1px solid #c9c0a6; }"
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        # Label (read-only, prominent)
        label_row = QHBoxLayout()
        key = QLabel("SAMPLE LABEL")
        key.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 9px; letter-spacing: 1.5px; color: #8f8a76;"
        )
        value = QLabel(self._original.label)
        value.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        label_row.addWidget(key)
        label_row.addSpacing(14)
        label_row.addWidget(value)
        label_row.addStretch()
        layout.addLayout(label_row)

        immut = QLabel(
            "Label is permanent — used to link test data files on disk."
        )
        immut.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 11px; "
            "font-style: italic; color: #8f8a76;"
        )
        layout.addWidget(immut)

        # Assigned tests (read-only list)
        tests_row = QHBoxLayout()
        tests_row.setSpacing(4)
        tests_label = QLabel("ASSIGNED TESTS")
        tests_label.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 9px; letter-spacing: 1.5px; color: #8f8a76;"
        )
        tests_row.addWidget(tests_label)
        tests_row.addSpacing(14)
        if self._original.tests:
            for tid in self._original.tests:
                t = get_test(tid)
                if t is None:
                    continue
                chip = QLabel(t.code)
                chip.setStyleSheet(
                    "font-family: 'JetBrains Mono', 'Consolas', monospace; "
                    "font-size: 10px; color: #1c1a15; "
                    "background-color: #e6dec6; border: 1px solid #ddd5bb; "
                    "padding: 2px 6px;"
                )
                tests_row.addWidget(chip)
        else:
            none_lbl = QLabel("None")
            none_lbl.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; "
                "font-style: italic; color: #8f8a76;"
            )
            tests_row.addWidget(none_lbl)
        tests_row.addStretch()
        layout.addLayout(tests_row)

        return frame

    def _build_editable_fields(self) -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(14)

        # Alias
        alias_row = QVBoxLayout()
        alias_row.setSpacing(4)
        alias_label = QLabel("ALIAS   (external ID)".upper())
        alias_label.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; letter-spacing: 1px; color: #6a6758;"
        )
        self._alias = QLineEdit(self._draft.alias)
        self._alias.setPlaceholderText(
            "Optional — for linking to field IDs or external databases"
        )
        alias_row.addWidget(alias_label)
        alias_row.addWidget(self._alias)
        box.addLayout(alias_row)

        # Soil type
        soil_row = QVBoxLayout()
        soil_row.setSpacing(4)
        soil_label = QLabel("SOIL TYPE")
        soil_label.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; letter-spacing: 1px; color: #6a6758;"
        )
        self._soil_type = QComboBox()
        self._soil_type.addItem("Mineral   —   dry at ≤ 110 °C", "mineral")
        self._soil_type.addItem("Organic   —   dry at ≤ 80 °C", "organic")
        # Select the current value
        for i in range(self._soil_type.count()):
            if self._soil_type.itemData(i) == self._draft.soil_type:
                self._soil_type.setCurrentIndex(i)
                break
        soil_row.addWidget(soil_label)
        soil_row.addWidget(self._soil_type)
        box.addLayout(soil_row)

        # Notes
        notes_row = QVBoxLayout()
        notes_row.setSpacing(4)
        notes_label = QLabel("NOTES")
        notes_label.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; letter-spacing: 1px; color: #6a6758;"
        )
        self._notes = QTextEdit(self._draft.notes)
        self._notes.setPlaceholderText(
            "Free-text notes: collection context, handling, anomalies…"
        )
        self._notes.setFixedHeight(100)
        notes_row.addWidget(notes_label)
        notes_row.addWidget(self._notes)
        box.addLayout(notes_row)

        return box

    # ------------------------------------------------------------------ #
    # Save                                                               #
    # ------------------------------------------------------------------ #

    def _on_save(self) -> None:
        self._draft.alias = self._alias.text().strip()
        self._draft.soil_type = self._soil_type.currentData()
        self._draft.notes = self._notes.toPlainText().strip()
        self.accept()