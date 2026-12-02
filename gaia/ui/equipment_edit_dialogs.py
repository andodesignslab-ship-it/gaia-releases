"""
Per-kind equipment edit dialogs.

Each dialog knows its kind's field schema, validation, and conditional
logic. Common patterns (label field, notes field, OK/Cancel buttons,
audit-log prompt when editing referenced equipment) are factored into
an _EquipmentDialogBase to keep the per-kind code focused on what
actually differs.

Usage:
    dlg = build_dialog("permeameter_ch", equipment=existing_or_none,
                       project=project, parent=self)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        updated = dlg.updated_equipment()
        # persist updated
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, QDate
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QLineEdit,
    QDateEdit,
    QDoubleSpinBox,
    QCheckBox,
    QComboBox,
    QPushButton,
    QTextEdit,
    QDialogButtonBox,
    QFrame,
    QInputDialog,
    QMessageBox,
    QSizePolicy,
    QScrollArea,
    QWidget,
)

from ..models import Equipment, uid, now_iso
from ..equipment_catalog import get_kind
from .. import storage


# -----------------------------------------------------------------------------
# Factory
# -----------------------------------------------------------------------------

def build_dialog(kind_id: str, equipment, project, parent=None):
    """Return the right dialog class for a kind, constructed and ready."""
    cls = _DIALOG_BY_KIND.get(kind_id)
    if cls is None:
        raise ValueError(f"No dialog registered for kind '{kind_id}'")
    return cls(equipment=equipment, project=project, parent=parent)


# -----------------------------------------------------------------------------
# Base dialog
# -----------------------------------------------------------------------------

class _EquipmentDialogBase(QDialog):
    """Shared structure for every equipment edit dialog.

    Subclasses implement `_build_fields()` to add kind-specific inputs
    and `_collect_specs()` to return a dict of their specs.
    """

    KIND_ID: str = ""     # overridden by each subclass

    def __init__(self, *, equipment, project, parent=None) -> None:
        super().__init__(parent)
        self._project = project
        self._is_new = equipment is None
        meta = get_kind(self.KIND_ID)
        kind_name = meta.name if meta else self.KIND_ID

        # Work on a copy so we only commit changes on accept.
        if equipment is None:
            self._original = None
            self._draft = Equipment(kind=self.KIND_ID)
        else:
            self._original = equipment
            self._draft = Equipment.from_dict(equipment.to_dict())

        verb = "Add" if self._is_new else "Edit"
        self.setWindowTitle(f"{verb} — {kind_name}")
        self.setMinimumWidth(560)
        self.setMaximumHeight(720)
        self._build_ui()

    # ------------------------------------------------------------------ #
    # UI scaffolding                                                     #
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- Scrollable body (label + kind fields + notes) ----
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        body_widget = QWidget()
        body = QVBoxLayout(body_widget)
        body.setContentsMargins(20, 16, 20, 8)
        body.setSpacing(14)

        # Label (common to all kinds)
        label_row = QVBoxLayout()
        label_row.setSpacing(4)
        lbl = QLabel("LABEL *")
        lbl.setStyleSheet(self._small_cap_style())
        self._label_input = QLineEdit(self._draft.label)
        self._label_input.setPlaceholderText('Short name (e.g. "Permeameter A")')
        label_row.addWidget(lbl)
        label_row.addWidget(self._label_input)
        body.addLayout(label_row)

        # Kind-specific fields go inside this container.
        self._fields_host = QVBoxLayout()
        self._fields_host.setSpacing(12)
        body.addLayout(self._fields_host)
        self._build_fields(self._fields_host)

        # Notes (common)
        notes_row = QVBoxLayout()
        notes_row.setSpacing(4)
        notes_lbl = QLabel("NOTES")
        notes_lbl.setStyleSheet(self._small_cap_style())
        self._notes_input = QTextEdit(self._draft.notes)
        self._notes_input.setPlaceholderText(
            "Optional -- serial number, purchase date, anything useful."
        )
        self._notes_input.setFixedHeight(72)
        notes_row.addWidget(notes_lbl)
        notes_row.addWidget(self._notes_input)
        body.addLayout(notes_row)
        body.addStretch()

        scroll.setWidget(body_widget)
        outer.addWidget(scroll, 1)

        # ---- Buttons — pinned below scroll area ----
        btn_container = QWidget()
        btn_layout = QHBoxLayout(btn_container)
        btn_layout.setContentsMargins(20, 8, 20, 12)
        btns = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        btn_layout.addWidget(btns)
        outer.addWidget(btn_container)

    def _small_cap_style(self) -> str:
        return (
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; letter-spacing: 1px; color: #6a6758;"
        )

    # ------------------------------------------------------------------ #
    # Helpers subclasses use                                             #
    # ------------------------------------------------------------------ #

    def _add_number_field(
        self,
        host: QVBoxLayout,
        key: str,
        label: str,
        *,
        decimals: int = 3,
        minimum: float = 0.0,
        maximum: float = 1_000_000.0,
        suffix: str = "",
        default: float | None = None,
        hint: str | None = None,
    ) -> QDoubleSpinBox:
        """Add a numeric field tied to self._draft.specs[key]."""
        box = QVBoxLayout()
        box.setSpacing(4)
        lbl = QLabel(label.upper())
        lbl.setStyleSheet(self._small_cap_style())
        spin = QDoubleSpinBox()
        spin.setDecimals(decimals)
        spin.setRange(minimum, maximum)
        if suffix:
            spin.setSuffix(f"  {suffix}")
        # Prefill from draft if present, else default, else leave 0.
        current = self._draft.specs.get(key)
        if current is not None:
            try:
                spin.setValue(float(current))
            except (TypeError, ValueError):
                pass
        elif default is not None:
            spin.setValue(default)
        box.addWidget(lbl)
        box.addWidget(spin)
        if hint:
            h = QLabel(hint)
            h.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 11px; "
                "font-style: italic; color: #8f8a76;"
            )
            h.setWordWrap(True)
            box.addWidget(h)
        host.addLayout(box)
        # Remember the widget so _collect_specs can read it.
        self._widgets[key] = spin
        return spin

    def _add_text_field(
        self,
        host: QVBoxLayout,
        key: str,
        label: str,
        *,
        placeholder: str = "",
        hint: str | None = None,
    ) -> QLineEdit:
        box = QVBoxLayout()
        box.setSpacing(4)
        lbl = QLabel(label.upper())
        lbl.setStyleSheet(self._small_cap_style())
        edit = QLineEdit(str(self._draft.specs.get(key, "")))
        if placeholder:
            edit.setPlaceholderText(placeholder)
        box.addWidget(lbl)
        box.addWidget(edit)
        if hint:
            h = QLabel(hint)
            h.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 11px; "
                "font-style: italic; color: #8f8a76;"
            )
            h.setWordWrap(True)
            box.addWidget(h)
        host.addLayout(box)
        self._widgets[key] = edit
        return edit

    def _add_date_field(
        self,
        host: QVBoxLayout,
        key: str,
        label: str,
        *,
        hint: str | None = None,
    ) -> QDateEdit:
        box = QVBoxLayout()
        box.setSpacing(4)
        lbl = QLabel(label.upper())
        lbl.setStyleSheet(self._small_cap_style())
        edit = QDateEdit()
        edit.setCalendarPopup(True)
        edit.setDisplayFormat("yyyy-MM-dd")
        stored = self._draft.specs.get(key)
        if isinstance(stored, str) and stored:
            edit.setDate(QDate.fromString(stored, "yyyy-MM-dd"))
        else:
            edit.setDate(QDate.currentDate())
        box.addWidget(lbl)
        box.addWidget(edit)
        if hint:
            h = QLabel(hint)
            h.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 11px; "
                "font-style: italic; color: #8f8a76;"
            )
            h.setWordWrap(True)
            box.addWidget(h)
        host.addLayout(box)
        self._widgets[key] = edit
        return edit

    # ------------------------------------------------------------------ #
    # Subclass hooks                                                     #
    # ------------------------------------------------------------------ #

    def _build_fields(self, host: QVBoxLayout) -> None:
        """Subclasses override this to add their kind-specific fields."""
        self._widgets: dict[str, Any] = {}

    def _collect_specs(self) -> dict[str, Any]:
        """Read every widget in self._widgets into a specs dict.

        Default implementation handles QDoubleSpinBox, QLineEdit, and
        QDateEdit. Subclasses with custom widgets (checkboxes, sieve
        lists) override to add their specific handling.
        """
        specs: dict[str, Any] = {}
        for key, w in self._widgets.items():
            if isinstance(w, QDoubleSpinBox):
                specs[key] = round(w.value(), w.decimals())
            elif isinstance(w, QLineEdit):
                specs[key] = w.text().strip()
            elif isinstance(w, QDateEdit):
                specs[key] = w.date().toString("yyyy-MM-dd")
        return specs

    # ------------------------------------------------------------------ #
    # Save with audit trail                                              #
    # ------------------------------------------------------------------ #

    def _on_save(self) -> None:
        label = self._label_input.text().strip()
        if not label:
            QMessageBox.warning(self, "Label required", "Please enter a label.")
            return

        new_specs = self._collect_specs()
        new_notes = self._notes_input.toPlainText().strip()

        # If editing existing equipment that's been referenced by data,
        # require a reason for the change and append to the audit log.
        if (
            not self._is_new
            and self._original is not None
            and storage.equipment_referenced_in_data(self._project, self._original.id)
        ):
            reason, ok = QInputDialog.getMultiLineText(
                self,
                "This equipment has been used in test data",
                "Editing equipment that's been used for recorded tests "
                "may affect result consistency. Please enter a short "
                "reason for this change — it will be stored with the "
                "equipment's history:",
            )
            if not ok or not reason.strip():
                QMessageBox.information(
                    self,
                    "Edit cancelled",
                    "A reason is required to edit referenced equipment.",
                )
                return
            self._draft.edit_history.append({
                "timestamp": now_iso(),
                "reason": reason.strip(),
                "before_specs": dict(self._original.specs),
                "after_specs": dict(new_specs),
                "before_label": self._original.label,
                "after_label": label,
            })

        self._draft.label = label
        self._draft.specs = new_specs
        self._draft.notes = new_notes
        self.accept()

    # ------------------------------------------------------------------ #
    # Public                                                             #
    # ------------------------------------------------------------------ #

    def updated_equipment(self) -> Equipment:
        return self._draft


# -----------------------------------------------------------------------------
# Permeameter — Constant Head
# -----------------------------------------------------------------------------

class _PermeameterCHDialog(_EquipmentDialogBase):
    KIND_ID = "permeameter_ch"

    def _build_fields(self, host: QVBoxLayout) -> None:
        self._widgets = {}
        self._add_number_field(
            host, "inner_diameter_cm", "Inner diameter",
            suffix="cm", decimals=3,
        )
        self._add_number_field(
            host, "manometer_length_cm", "Length between manometer outlets",
            suffix="cm", decimals=3,
            hint="Distance L used in k = (Q·L)/(A·Δh·Δt)",
        )
        self._add_number_field(
            host, "cylinder_length_cm", "Total cylinder length",
            suffix="cm", decimals=3,
        )
        # Conditional: porous stones used?
        self._stones_check = QCheckBox("Porous stones used")
        stored = self._draft.specs.get("porous_stones_used", False)
        self._stones_check.setChecked(bool(stored))
        self._stones_check.stateChanged.connect(self._toggle_stone_fields)
        host.addWidget(self._stones_check)

        self._stone_fields_host = QVBoxLayout()
        self._stone_fields_host.setSpacing(12)
        host.addLayout(self._stone_fields_host)
        self._stone_top_widget = None
        self._stone_bottom_widget = None
        if self._stones_check.isChecked():
            self._add_stone_fields()

    def _add_stone_fields(self) -> None:
        self._stone_top_widget = self._add_number_field(
            self._stone_fields_host, "stone_top_cm", "Top stone thickness",
            suffix="cm", decimals=3,
        )
        self._stone_bottom_widget = self._add_number_field(
            self._stone_fields_host, "stone_bottom_cm", "Bottom stone thickness",
            suffix="cm", decimals=3,
        )

    def _toggle_stone_fields(self) -> None:
        if self._stones_check.isChecked() and self._stone_top_widget is None:
            self._add_stone_fields()
        elif not self._stones_check.isChecked() and self._stone_top_widget is not None:
            # Remove the widgets and drop their entries from _widgets so
            # _collect_specs doesn't include stale stone values.
            self._clear_layout(self._stone_fields_host)
            self._widgets.pop("stone_top_cm", None)
            self._widgets.pop("stone_bottom_cm", None)
            self._stone_top_widget = None
            self._stone_bottom_widget = None

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            else:
                sub = item.layout()
                if sub is not None:
                    self._clear_layout(sub)

    def _collect_specs(self) -> dict[str, Any]:
        specs = super()._collect_specs()
        specs["porous_stones_used"] = self._stones_check.isChecked()
        if not self._stones_check.isChecked():
            specs.pop("stone_top_cm", None)
            specs.pop("stone_bottom_cm", None)
        return specs


# -----------------------------------------------------------------------------
# Permeameter — Falling Head
# -----------------------------------------------------------------------------

class _PermeameterFHDialog(_EquipmentDialogBase):
    KIND_ID = "permeameter_fh"

    def _build_fields(self, host: QVBoxLayout) -> None:
        self._widgets = {}
        self._flex_check = QCheckBox("Flexible-wall setup")
        self._flex_check.setChecked(
            bool(self._draft.specs.get("flex_wall", False))
        )
        self._flex_check.stateChanged.connect(self._toggle_flex_fields)
        host.addWidget(self._flex_check)

        # Always present
        self._add_number_field(
            host, "specimen_diameter_cm", "Specimen diameter",
            suffix="cm", decimals=3,
        )
        self._add_number_field(
            host, "specimen_length_cm", "Specimen length",
            suffix="cm", decimals=3,
        )
        self._add_number_field(
            host, "headwater_tube_diameter_cm", "Headwater tube diameter",
            suffix="cm", decimals=3,
        )

        # Conditional: tailwater tube (flex-wall only)
        self._flex_host = QVBoxLayout()
        self._flex_host.setSpacing(12)
        host.addLayout(self._flex_host)
        self._tail_widget = None
        if self._flex_check.isChecked():
            self._add_flex_fields()

    def _add_flex_fields(self) -> None:
        self._tail_widget = self._add_number_field(
            self._flex_host, "tailwater_tube_diameter_cm",
            "Tailwater tube diameter",
            suffix="cm", decimals=3,
        )

    def _toggle_flex_fields(self) -> None:
        if self._flex_check.isChecked() and self._tail_widget is None:
            self._add_flex_fields()
        elif not self._flex_check.isChecked() and self._tail_widget is not None:
            self._clear_layout(self._flex_host)
            self._widgets.pop("tailwater_tube_diameter_cm", None)
            self._tail_widget = None

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            else:
                sub = item.layout()
                if sub is not None:
                    self._clear_layout(sub)

    def _collect_specs(self) -> dict[str, Any]:
        specs = super()._collect_specs()
        specs["flex_wall"] = self._flex_check.isChecked()
        if not self._flex_check.isChecked():
            specs.pop("tailwater_tube_diameter_cm", None)
        return specs


# -----------------------------------------------------------------------------
# Hydrometer
# -----------------------------------------------------------------------------

class _HydrometerDialog(_EquipmentDialogBase):
    KIND_ID = "hydrometer"

    def _build_fields(self, host: QVBoxLayout) -> None:
        self._widgets = {}

        # Type selector
        type_row = QVBoxLayout()
        type_row.setSpacing(4)
        type_lbl = QLabel("TYPE *")
        type_lbl.setStyleSheet(self._small_cap_style())
        self._type_combo = QComboBox()
        self._type_combo.addItem("ASTM 151H  (specific-gravity scale, 1.000–1.060)", "151H")
        self._type_combo.addItem("ASTM 152H  (g/L scale, 0–60 g/L)", "152H")
        stored_type = self._draft.specs.get("type", "")
        for i in range(self._type_combo.count()):
            if self._type_combo.itemData(i) == stored_type:
                self._type_combo.setCurrentIndex(i)
                break
        self._type_combo.currentIndexChanged.connect(self._on_type_changed)
        type_row.addWidget(type_lbl)
        type_row.addWidget(self._type_combo)
        host.addLayout(type_row)

        # Physical parameters (both types share same ASTM geometry)
        self._add_number_field(
            host, "Vhb_cm3", "Bulb volume Vhb",
            suffix="cm³", decimals=2, default=67.0,
            hint="Standard ASTM 151H / 152H per E100: 67.0 cm³",
        )
        self._add_number_field(
            host, "Hr1_cm", "Scale depth at top of scale Hr1",
            suffix="cm", decimals=2, default=10.5, minimum=0.0,
            hint="L1 at r1 (lowest numeric reading). Standard ASTM: 10.5 cm",
        )
        self._add_number_field(
            host, "Hr2_cm", "Scale depth at bottom of scale Hr2",
            suffix="cm", decimals=2, default=2.3, minimum=0.0,
            hint="L1 at r2 (highest numeric reading). Standard ASTM: 2.3 cm",
        )
        self._add_number_field(
            host, "Cm", "Meniscus correction Cm",
            decimals=4, minimum=-10.0, maximum=10.0,
            hint="Applied to each raw reading before effective-depth calc. "
                 "Measured from blank run. 151H ≈ 0.001; 152H ≈ 1.0 g/L",
        )

        # Calibration constant (conditional on type)
        calib_lbl = QLabel("CALIBRATION CONSTANT")
        calib_lbl.setStyleSheet(self._small_cap_style())
        host.addWidget(calib_lbl)
        calib_hint = QLabel(
            "A (151H) or B (152H): intercept of the blank-correction equation at 0 °C. "
            "Determined from a blank suspension at two temperatures (ASTM D7928 §8). "
            "Use 1.0 (A) or 0.0 (B) as a starting value if not yet calibrated."
        )
        calib_hint.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 11px; "
            "font-style: italic; color: #8f8a76;"
        )
        calib_hint.setWordWrap(True)
        host.addWidget(calib_hint)

        self._a_widget = QWidget()
        a_inner = QVBoxLayout(self._a_widget)
        a_inner.setContentsMargins(0, 0, 0, 0)
        a_inner.setSpacing(4)
        a_lbl = QLabel("A CONSTANT (151H)")
        a_lbl.setStyleSheet(self._small_cap_style())
        a_inner.addWidget(a_lbl)
        self._a_spin = QDoubleSpinBox()
        self._a_spin.setDecimals(6)
        self._a_spin.setRange(0.5, 2.0)
        val_a = self._draft.specs.get("A_constant")
        self._a_spin.setValue(float(val_a) if val_a is not None else 1.0)
        a_inner.addWidget(self._a_spin)
        host.addWidget(self._a_widget)

        self._b_widget = QWidget()
        b_inner = QVBoxLayout(self._b_widget)
        b_inner.setContentsMargins(0, 0, 0, 0)
        b_inner.setSpacing(4)
        b_lbl = QLabel("B CONSTANT (152H)")
        b_lbl.setStyleSheet(self._small_cap_style())
        b_inner.addWidget(b_lbl)
        self._b_spin = QDoubleSpinBox()
        self._b_spin.setDecimals(6)
        self._b_spin.setRange(-100.0, 100.0)
        val_b = self._draft.specs.get("B_constant")
        self._b_spin.setValue(float(val_b) if val_b is not None else 0.0)
        b_inner.addWidget(self._b_spin)
        host.addWidget(self._b_widget)

        self._on_type_changed()

    def _on_type_changed(self) -> None:
        is_151h = self._type_combo.currentData() == "151H"
        self._a_widget.setVisible(is_151h)
        self._b_widget.setVisible(not is_151h)

    def _collect_specs(self) -> dict[str, Any]:
        specs = super()._collect_specs()
        specs["type"] = self._type_combo.currentData()
        if specs["type"] == "151H":
            specs["A_constant"] = round(self._a_spin.value(), 6)
        else:
            specs["B_constant"] = round(self._b_spin.value(), 6)
        return specs


# -----------------------------------------------------------------------------
# Sieve Set
# -----------------------------------------------------------------------------

# ASTM D422 sieve stacks (openings in mm, largest first).
_SIEVE_PRESETS: dict[str, list[float]] = {
    "D422 — Standard full set (coarse + fine)": [
        75.0, 50.0, 37.5, 25.0, 19.0, 9.5,
        4.75, 2.00, 0.850, 0.425, 0.250, 0.106, 0.075,
    ],
    "D422 — Coarse only (retained on No.10 / 2 mm)": [
        75.0, 50.0, 37.5, 25.0, 19.0, 9.5, 4.75, 2.00,
    ],
    "D422 — Uniform-spacing set": [
        75.0, 37.5, 19.0, 9.5, 4.75, 2.36, 2.00,
        1.18, 0.600, 0.300, 0.150, 0.075,
    ],
    "D7928 — Hydrometer subset (post-test wash sieves)": [
        2.00, 0.425, 0.075,
    ],
}

MM_PER_INCH = 25.4


class _SieveSetDialog(_EquipmentDialogBase):
    KIND_ID = "sieve_set"

    def _build_fields(self, host: QVBoxLayout) -> None:
        self._widgets = {}

        # ASTM preset selector
        preset_lbl = QLabel("ASTM PRESET")
        preset_lbl.setStyleSheet(self._small_cap_style())
        host.addWidget(preset_lbl)
        self._preset_combo = QComboBox()
        self._preset_combo.addItem("— custom / manual entry —", None)
        for name in _SIEVE_PRESETS:
            self._preset_combo.addItem(name, name)
        self._preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        host.addWidget(self._preset_combo)
        preset_hint = QLabel(
            "Selecting a preset replaces the current sieve list with the standard ASTM D422 stack."
        )
        preset_hint.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 11px; "
            "font-style: italic; color: #8f8a76;"
        )
        preset_hint.setWordWrap(True)
        host.addWidget(preset_hint)

        # Unit toggle — applies to the whole set
        unit_row = QHBoxLayout()
        unit_label = QLabel("UNITS")
        unit_label.setStyleSheet(self._small_cap_style())
        self._unit_combo = QComboBox()
        self._unit_combo.addItem("millimeters (mm)", "mm")
        self._unit_combo.addItem("inches (in)", "in")
        current_unit = self._draft.specs.get("unit", "mm")
        for i in range(self._unit_combo.count()):
            if self._unit_combo.itemData(i) == current_unit:
                self._unit_combo.setCurrentIndex(i)
                break
        self._unit_combo.currentIndexChanged.connect(self._on_unit_changed)
        unit_row.addWidget(unit_label)
        unit_row.addWidget(self._unit_combo)
        unit_row.addStretch()
        host.addLayout(unit_row)

        hint = QLabel(
            "Values are displayed in the chosen unit but stored "
            "internally as millimetres for all calculations."
        )
        hint.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 11px; "
            "font-style: italic; color: #8f8a76;"
        )
        hint.setWordWrap(True)
        host.addWidget(hint)

        # Sieve rows
        self._sieves_box_label = QLabel("SIEVE OPENINGS")
        self._sieves_box_label.setStyleSheet(self._small_cap_style())
        host.addWidget(self._sieves_box_label)

        self._sieves_host = QVBoxLayout()
        self._sieves_host.setSpacing(6)
        host.addLayout(self._sieves_host)

        self._sieve_rows: list[QDoubleSpinBox] = []
        stored = self._draft.specs.get("openings_mm", [])
        if stored:
            for opening_mm in stored:
                self._add_sieve_row(opening_mm)
        else:
            # Blank slate — one empty row to start.
            self._add_sieve_row(0.0)

        add_btn = QPushButton("+  Add sieve")
        add_btn.setObjectName("secondary")
        add_btn.setFixedWidth(140)
        add_btn.clicked.connect(lambda: self._add_sieve_row(0.0))
        host.addWidget(add_btn, 0, Qt.AlignLeft)

        # Pan checkbox
        self._pan_check = QCheckBox("Pan included in stack")
        self._pan_check.setChecked(bool(self._draft.specs.get("includes_pan", True)))
        host.addWidget(self._pan_check)

    def _add_sieve_row(self, opening_mm: float) -> None:
        row_host = QWidget()
        row = QHBoxLayout(row_host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        num = QLabel(f"{len(self._sieve_rows) + 1:02d}")
        num.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; color: #8f8a76; min-width: 22px;"
        )
        row.addWidget(num)

        spin = QDoubleSpinBox()
        spin.setDecimals(4)
        spin.setRange(0.0, 1000.0)
        # Display in current unit.
        unit = self._current_unit()
        if unit == "in":
            spin.setSuffix("  in")
            spin.setValue(opening_mm / MM_PER_INCH)
        else:
            spin.setSuffix("  mm")
            spin.setValue(opening_mm)
        # Tag for _on_unit_changed to adjust every existing row.
        spin._opening_mm = opening_mm  # type: ignore[attr-defined]
        row.addWidget(spin, 1)

        remove = QPushButton("×")
        remove.setObjectName("secondary")
        remove.setFixedSize(26, 26)
        remove.clicked.connect(lambda: self._remove_sieve_row(spin))
        row.addWidget(remove)

        spin._host = row_host  # type: ignore[attr-defined]
        self._sieve_rows.append(spin)
        self._sieves_host.addWidget(row_host)

    def _remove_sieve_row(self, spin: QDoubleSpinBox) -> None:
        if spin not in self._sieve_rows:
            return
        self._sieve_rows.remove(spin)
        spin._host.deleteLater()  # type: ignore[attr-defined]

    def _current_unit(self) -> str:
        return self._unit_combo.currentData() or "mm"

    def _on_unit_changed(self) -> None:
        """Re-label and re-value every sieve row for the new unit.

        Values stay semantically the same — only the displayed number
        and suffix change. We keep the canonical mm value on each row
        so conversions are lossless.
        """
        unit = self._current_unit()
        for spin in self._sieve_rows:
            current_display = spin.value()
            # If we had a stored mm, prefer it; otherwise convert from
            # the current display value.
            mm = getattr(spin, "_opening_mm", None)
            if mm is None:
                if unit == "in":
                    mm = current_display  # was previously mm
                else:
                    mm = current_display * MM_PER_INCH
            spin.blockSignals(True)
            if unit == "in":
                spin.setSuffix("  in")
                spin.setValue(mm / MM_PER_INCH)
            else:
                spin.setSuffix("  mm")
                spin.setValue(mm)
            spin.blockSignals(False)
            spin._opening_mm = mm  # type: ignore[attr-defined]

    def _on_preset_changed(self) -> None:
        preset_key = self._preset_combo.currentData()
        if preset_key is None:
            return
        openings = _SIEVE_PRESETS[preset_key]
        for spin in list(self._sieve_rows):
            self._remove_sieve_row(spin)
        for opening_mm in sorted(openings, reverse=True):
            self._add_sieve_row(opening_mm)
        # Reset to custom so re-selecting the same preset works next time
        self._preset_combo.blockSignals(True)
        self._preset_combo.setCurrentIndex(0)
        self._preset_combo.blockSignals(False)

    def _collect_specs(self) -> dict[str, Any]:
        unit = self._current_unit()
        openings_mm: list[float] = []
        for spin in self._sieve_rows:
            v = spin.value()
            mm = v if unit == "mm" else v * MM_PER_INCH
            # Skip empty (zero) rows.
            if mm > 0:
                openings_mm.append(round(mm, 4))
        # Store largest-to-smallest — standard sieve analysis convention.
        openings_mm.sort(reverse=True)
        return {
            "unit": unit,
            "openings_mm": openings_mm,
            "includes_pan": self._pan_check.isChecked(),
        }


# -----------------------------------------------------------------------------
# Balance
# -----------------------------------------------------------------------------

class _BalanceDialog(_EquipmentDialogBase):
    KIND_ID = "balance"

    def _build_fields(self, host: QVBoxLayout) -> None:
        self._widgets = {}
        self._add_text_field(
            host, "model", "Model / ID",
            placeholder='e.g. "Mettler XS205", "Lab balance 1"',
        )
        self._add_number_field(
            host, "readability_g", "Readability",
            suffix="g", decimals=4, default=0.01,
            hint="Smallest mass increment the balance can resolve",
        )
        self._add_date_field(
            host, "calibration_date", "Last calibration date",
        )


# -----------------------------------------------------------------------------
# pH Meter
# -----------------------------------------------------------------------------

class _PhMeterDialog(_EquipmentDialogBase):
    KIND_ID = "ph_meter"

    def _build_fields(self, host: QVBoxLayout) -> None:
        self._widgets = {}
        self._add_text_field(
            host, "model", "Model / ID",
            placeholder="Meter make and model",
        )
        self._add_date_field(
            host, "last_calibration_date", "Last calibration date",
        )
        self._add_text_field(
            host, "buffers_used", "Calibration buffers",
            placeholder="Comma-separated pH values, e.g. 4.0, 6.9, 10.1",
            hint="pH values of the buffer solutions used during calibration",
        )


# -----------------------------------------------------------------------------
# Pycnometer (sample-level)
# -----------------------------------------------------------------------------

class _PycnometerDialog(_EquipmentDialogBase):
    KIND_ID = "pycnometer"

    def _build_fields(self, host: QVBoxLayout) -> None:
        self._widgets = {}
        self._add_number_field(
            host, "mp_g", "Calibrated empty mass Mp",
            suffix="g", decimals=2,
            hint="Average of 5 weighings of the clean, dry pycnometer",
        )
        self._add_number_field(
            host, "vp_ml", "Calibrated volume Vp",
            suffix="mL", decimals=3,
            hint="Average of 5 calibration runs",
        )
        self._add_date_field(
            host, "calibration_date", "Calibration date",
        )
        self._add_number_field(
            host, "std_dev_ml", "Calibration std. dev. (optional)",
            suffix="mL", decimals=3, minimum=0.0,
            hint="D854 requires ≤ 0.05 mL",
        )


# -----------------------------------------------------------------------------
# Crucible (sample-level)
# -----------------------------------------------------------------------------

class _CrucibleDialog(_EquipmentDialogBase):
    KIND_ID = "crucible"

    def _build_fields(self, host: QVBoxLayout) -> None:
        self._widgets = {}
        self._add_number_field(
            host, "mass_empty_g", "Mass empty",
            suffix="g", decimals=2,
            hint="Pre-weighed, clean crucible mass",
        )

# -----------------------------------------------------------------------------
# Vibratory Mold (project-level, D4253/D4254)
# -----------------------------------------------------------------------------

class _VibratoryMoldDialog(_EquipmentDialogBase):
    """Per-user decision (Q16 option a): only label + empty mass are
    recorded on the equipment; volume is entered inline each time the
    mold is used for max/min density, since it can vary between runs
    (recalibrated, different mold size loaded, etc.)."""

    KIND_ID = "vibratory_mold"

    def _build_fields(self, host: QVBoxLayout) -> None:
        self._widgets = {}
        self._add_number_field(
            host, "mass_empty_g", "Mass empty",
            suffix="g", decimals=2,
            hint="Pre-weighed, clean mold mass. Volume is entered "
                 "inline per run since it varies.",
        )

# -----------------------------------------------------------------------------
# Sedimentation Cylinder (project-level, D7928)
# -----------------------------------------------------------------------------

class _SedCylinderDialog(_EquipmentDialogBase):
    KIND_ID = "sed_cylinder"

    def _build_fields(self, host: QVBoxLayout) -> None:
        self._widgets = {}
        self._add_text_field(
            host, "model", "Model / ID",
            placeholder='e.g. "Pyrex 1000 mL", "Kimble 1 L"',
        )
        self._add_number_field(
            host, "Ac_cm2", "Cross-sectional area Ac",
            suffix="cm²", decimals=3, minimum=0.001,
            default=31.671,
            hint="Inner cross-section of the cylinder. Standard 1000 mL ASTM cylinder "
                 "(inner ⌀ ≈ 63.5 mm) → Ac ≈ 31.67 cm²",
        )
        self._add_number_field(
            host, "capacity_ml", "Nominal capacity",
            suffix="mL", decimals=0, default=1000.0,
            hint="Fill volume used during the test (typically 1000 mL)",
        )


# -----------------------------------------------------------------------------
# Registry
# -----------------------------------------------------------------------------

_DIALOG_BY_KIND = {
    "permeameter_ch": _PermeameterCHDialog,
    "permeameter_fh": _PermeameterFHDialog,
    "hydrometer":     _HydrometerDialog,
    "sed_cylinder":   _SedCylinderDialog,
    "sieve_set":      _SieveSetDialog,
    "balance":        _BalanceDialog,
    "ph_meter":       _PhMeterDialog,
    "vibratory_mold": _VibratoryMoldDialog,
    "pycnometer":     _PycnometerDialog,
    "crucible":       _CrucibleDialog,
}
