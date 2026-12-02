"""
Moisture Content (ASTM D2216) — data-entry dialog.

Launched from the Sample Data Hub when the user opens the MC tab for
a sample. Presents the stepwise procedure guidance, the required
masses, optional constant-mass verification, and the optional
volumetric section.

Validation rules (ordered by how the UI surfaces them):
  1. Balance must be selected (from the project's registered balances).
  2. Three required masses must be > 0 and ordered sensibly.
  3. If constant-mass verify is ON, the second reading is required.
  4. If volumetric "enter geometry" is selected, all geometry fields
     for the chosen mode must be > 0.
  5. Technician must be a non-empty string.

On first save:
  - Computes the result via calc.compute_moisture
  - Builds a new record and writes JSON to
        <workspace>/data-processing/moisture-content/<sample>.json
  - Emits recordSaved so the Hub can re-render the tab.

On edit-save (record already exists):
  - Prompts for "edited by" (technician picker) and a ≥ 10-char reason.
  - Appends the previous state to edit_history before overwriting.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, QDateTime, Signal
from PySide6.QtWidgets import (
    QDialog,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QDoubleSpinBox,
    QSpinBox,
    QComboBox,
    QCheckBox,
    QRadioButton,
    QButtonGroup,
    QPushButton,
    QFrame,
    QScrollArea,
    QDateTimeEdit,
    QMessageBox,
    QInputDialog,
    QDialogButtonBox,
    QSizePolicy,
    QFormLayout,
)

from ...models import Project, Sample
from ...equipment_catalog import get_kind
from ...ui.technician_picker import TechnicianPicker

from . import calc, storage as mc_storage
from . import report as mc_report

from .protocol import (
    ASTM_REF,
    MASS_FIELDS,
    CONSTANT_MASS_FIELDS,
    GEOMETRY_MODES,
    GEOMETRY_FIELD_SPECS,
    procedure_guidance,
    MAX_OVEN_TEMP_C,
    BALANCE_READABILITY_G,
    CONSTANT_MASS_TOLERANCE,
)


MIN_EDIT_REASON_LEN = 10


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class MoistureDataEntryDialog(QDialog):
    """Data-entry dialog for Moisture Content on a single sample."""

    # Emitted after a successful save so the Hub can refresh.
    recordSaved = Signal()

    def __init__(
        self,
        project: Project,
        sample: Sample,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._sample = sample
        self._existing = mc_storage.load_record(project, sample.label)
        self._is_edit = self._existing is not None

        self.setWindowTitle(
            f"Moisture Content — {sample.label}"
            + ("  (edit)" if self._is_edit else "")
        )
        self.setMinimumSize(720, 760)
        self.setModal(True)

        # Widget handles we reference from validation / save / toggles.
        self._mass_widgets: dict[str, QDoubleSpinBox] = {}
        self._geometry_widgets: dict[str, QDoubleSpinBox] = {}
        self._geometry_mode_radios: dict[str, QRadioButton] = {}

        self._build_ui()
        if self._existing is not None:
            self._populate_from_record(self._existing)

    # ------------------------------------------------------------------ #
    # UI                                                                 #
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(18)

        layout.addWidget(self._build_header())
        layout.addWidget(self._build_guidance())
        layout.addWidget(self._build_equipment_section())
        layout.addWidget(self._build_session_section())
        layout.addWidget(self._build_masses_section())
        layout.addWidget(self._build_constant_mass_section())
        layout.addWidget(self._build_volumetric_section())

        # Extra notes
        notes_box = self._section_frame("NOTES (optional)")
        notes_body = notes_box.layout()
        self._notes_input = QLineEdit()
        self._notes_input.setPlaceholderText(
            "Observations, anomalies, deviations from the protocol."
        )
        notes_body.addWidget(self._notes_input)
        layout.addWidget(notes_box)

        layout.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        # Action bar
        bar = QFrame()
        bar.setStyleSheet(
            "QFrame { background-color: #e6dec6; border-top: 1px solid #c9c0a6; }"
        )
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(24, 12, 24, 12)
        bar_layout.setSpacing(10)

        cancel = QPushButton("Cancel")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(self.reject)

        save_label = "Save changes" if self._is_edit else "Save & compute"
        save = QPushButton(save_label)
        save.clicked.connect(self._on_save)

        bar_layout.addStretch()
        bar_layout.addWidget(cancel)
        bar_layout.addWidget(save)
        outer.addWidget(bar)

    # ---- Sub-builders ------------------------------------------------- #

    def _build_header(self) -> QWidget:
        head = QFrame()
        layout = QVBoxLayout(head)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        eyebrow = QLabel(f"§ {ASTM_REF}")
        eyebrow.setObjectName("eyebrow")
        title = QLabel(f"Moisture Content — {self._sample.label}")
        title.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 22px; color: #1c1a15;"
        )
        meta = QLabel(
            f"Project {self._project.code} · Sample soil type: "
            f"{self._sample.soil_type}"
            + (
                f" · {len(self._existing.get('edit_history', []))} previous edit(s)"
                if self._is_edit else ""
            )
        )
        meta.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 12px; "
            "font-style: italic; color: #6a6758;"
        )
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(meta)
        return head

    def _build_guidance(self) -> QWidget:
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #f7f2e2; border: 1px solid #c9c0a6; "
            "border-left: 3px solid #a24518; }"
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(6)

        title = QLabel("PROCEDURE")
        title.setStyleSheet(self._small_cap_style())
        layout.addWidget(title)

        for step in procedure_guidance(self._sample.soil_type):
            lbl = QLabel(step)
            lbl.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; "
                "color: #1c1a15;"
            )
            lbl.setWordWrap(True)
            layout.addWidget(lbl)

        reminder = QLabel(
            f"Balance readability: ± {BALANCE_READABILITY_G:.2f} g. "
            "All mass entries are enforced to 2 decimal places."
        )
        reminder.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 12px; "
            "font-style: italic; color: #6a6758; padding-top: 4px;"
        )
        reminder.setWordWrap(True)
        layout.addWidget(reminder)

        return frame

    def _build_equipment_section(self) -> QWidget:
        """Balance selector — populated from project's registered balances."""
        section = self._section_frame("01  ·  BALANCE")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        balances = [
            e for e in self._project.equipment if e.kind == "balance"
        ]
        self._balance_combo = QComboBox()
        if not balances:
            self._balance_combo.addItem(
                "No balances registered — add one in the equipment registry", ""
            )
            self._balance_combo.setEnabled(False)
        else:
            for eq in balances:
                readability = eq.specs.get("readability_g", "?")
                model = eq.specs.get("model", "—")
                self._balance_combo.addItem(
                    f"{eq.label}   ·   {model}   ·   ±{readability} g",
                    eq.id,
                )

        hint = QLabel(
            "Select the balance used. Readability should be 0.01 g or finer."
        )
        hint.setStyleSheet(self._hint_style())
        hint.setWordWrap(True)

        body.addWidget(self._balance_combo)
        body.addWidget(hint)
        return section

    def _build_session_section(self) -> QWidget:
        """Technician + oven temp + drying timestamps."""
        section = self._section_frame("02  ·  SESSION")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        # Technician
        tech_label = QLabel("TECHNICIAN")
        tech_label.setStyleSheet(self._small_cap_style())
        self._tech_picker = TechnicianPicker(
            self._project.technicians,
            initial=self._project.person_in_charge,
        )
        body.addWidget(tech_label)
        body.addWidget(self._tech_picker)

        # Oven temperature
        max_temp = MAX_OVEN_TEMP_C.get(self._sample.soil_type, 110.0)
        temp_label = QLabel("OVEN TEMPERATURE USED  (°C)")
        temp_label.setStyleSheet(self._small_cap_style())
        self._oven_temp = QDoubleSpinBox()
        self._oven_temp.setRange(0.0, 300.0)
        self._oven_temp.setDecimals(1)
        self._oven_temp.setSuffix("  °C")
        self._oven_temp.setValue(max_temp)
        temp_hint = QLabel(
            f"Protocol maximum for {self._sample.soil_type} soil: "
            f"≤ {max_temp:.0f} °C."
        )
        temp_hint.setStyleSheet(self._hint_style())
        body.addWidget(temp_label)
        body.addWidget(self._oven_temp)
        body.addWidget(temp_hint)

        # Drying start / end
        start_label = QLabel("DRYING — START")
        start_label.setStyleSheet(self._small_cap_style())
        self._dry_start = QDateTimeEdit()
        self._dry_start.setCalendarPopup(True)
        self._dry_start.setDisplayFormat("yyyy-MM-dd HH:mm")
        self._dry_start.setDateTime(QDateTime.currentDateTime())

        end_label = QLabel("DRYING — END")
        end_label.setStyleSheet(self._small_cap_style())
        self._dry_end = QDateTimeEdit()
        self._dry_end.setCalendarPopup(True)
        self._dry_end.setDisplayFormat("yyyy-MM-dd HH:mm")
        self._dry_end.setDateTime(QDateTime.currentDateTime())

        body.addWidget(start_label)
        body.addWidget(self._dry_start)
        body.addWidget(end_label)
        body.addWidget(self._dry_end)

        return section

    def _build_masses_section(self) -> QWidget:
        section = self._section_frame("03  ·  MASSES  (to 0.01 g)")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        for spec in MASS_FIELDS:
            box = QVBoxLayout()
            box.setSpacing(3)
            lbl = QLabel(spec.label.upper() + "  (g) *")
            lbl.setStyleSheet(self._small_cap_style())
            spin = QDoubleSpinBox()
            spin.setDecimals(2)
            spin.setRange(0.0, 1_000_000.0)
            spin.setSuffix("  g")
            spin.setSingleStep(0.01)
            box.addWidget(lbl)
            box.addWidget(spin)
            if spec.hint:
                h = QLabel(spec.hint)
                h.setStyleSheet(self._hint_style())
                h.setWordWrap(True)
                box.addWidget(h)
            host = QWidget()
            host.setLayout(box)
            body.addWidget(host)
            self._mass_widgets[spec.key] = spin

        return section

    def _build_constant_mass_section(self) -> QWidget:
        section = self._section_frame("04  ·  CONSTANT-MASS VERIFICATION  (optional)")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        self._verify_check = QCheckBox(
            "Verify constant mass — I took a second dry weighing"
        )
        self._verify_check.stateChanged.connect(self._on_verify_toggled)
        body.addWidget(self._verify_check)

        self._verify_host = QWidget()
        verify_layout = QVBoxLayout(self._verify_host)
        verify_layout.setContentsMargins(0, 8, 0, 0)
        verify_layout.setSpacing(3)

        lbl = QLabel("CONTAINER + DRY SOIL (VERIFICATION)  (g)")
        lbl.setStyleSheet(self._small_cap_style())
        self._verify_spin = QDoubleSpinBox()
        self._verify_spin.setDecimals(2)
        self._verify_spin.setRange(0.0, 1_000_000.0)
        self._verify_spin.setSuffix("  g")
        self._verify_spin.setSingleStep(0.01)
        hint = QLabel(
            f"Must differ from the first dry reading by < "
            f"{CONSTANT_MASS_TOLERANCE * 100:.1f} % to confirm constant mass."
        )
        hint.setStyleSheet(self._hint_style())
        hint.setWordWrap(True)
        verify_layout.addWidget(lbl)
        verify_layout.addWidget(self._verify_spin)
        verify_layout.addWidget(hint)

        self._verify_host.hide()
        body.addWidget(self._verify_host)
        return section

    def _build_volumetric_section(self) -> QWidget:
        section = self._section_frame("05  ·  VOLUMETRIC  (optional)")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        intro = QLabel(
            "Compute volumetric water content by supplying the "
            "specimen geometry — or, if this sample also has a Density "
            "test recorded, pull dry bulk density from there."
        )
        intro.setStyleSheet(self._hint_style())
        intro.setWordWrap(True)
        body.addWidget(intro)

        # Mode radios — same filled-disk styling as the equipment
        # registry filter toggle, for consistency across the app.
        self._vol_none = QRadioButton("Skip — gravimetric only")
        self._vol_geom = QRadioButton("Enter specimen geometry")
        self._vol_pull = QRadioButton("Use dry bulk density from Density test")
        # Enable the pull option only if a Density test result exists.
        # TODO(batch 7 / density): wire to real density storage.
        self._vol_pull.setEnabled(False)
        self._vol_pull.setToolTip(
            "Enabled once this sample has a Density test recorded "
            "(coming in a later batch)."
        )

        radio_style = (
            "QRadioButton { "
            "  font-family: 'Segoe UI', sans-serif; font-size: 13px; "
            "  color: #1c1a15; spacing: 8px; padding: 4px 0; "
            "} "
            "QRadioButton::indicator { width: 16px; height: 16px; } "
            "QRadioButton::indicator:unchecked { "
            "  background-color: #f7f2e2; border: 2px solid #1c1a15; "
            "  border-radius: 10px; "
            "} "
            "QRadioButton::indicator:unchecked:hover { "
            "  border-color: #a24518; "
            "} "
            "QRadioButton::indicator:checked { "
            "  background-color: #1c1a15; border: 2px solid #1c1a15; "
            "  border-radius: 10px; "
            "} "
            "QRadioButton:disabled { color: #8f8a76; }"
        )
        for r in (self._vol_none, self._vol_geom, self._vol_pull):
            r.setStyleSheet(radio_style)

        group = QButtonGroup(self)
        for r in (self._vol_none, self._vol_geom, self._vol_pull):
            group.addButton(r)
            body.addWidget(r)
        self._vol_none.setChecked(True)

        self._vol_none.toggled.connect(self._on_vol_mode_changed)
        self._vol_geom.toggled.connect(self._on_vol_mode_changed)

        # Geometry sub-panel — only visible when "Enter geometry" selected.
        self._geom_host = QWidget()
        geom_layout = QVBoxLayout(self._geom_host)
        geom_layout.setContentsMargins(24, 8, 0, 0)
        geom_layout.setSpacing(8)

        # Geometry-mode selector
        mode_lbl = QLabel("GEOMETRY TYPE")
        mode_lbl.setStyleSheet(self._small_cap_style())
        self._geom_mode_combo = QComboBox()
        for mode in GEOMETRY_MODES:
            self._geom_mode_combo.addItem(mode.label, mode.key)
        self._geom_mode_combo.currentIndexChanged.connect(self._render_geometry_fields)

        geom_layout.addWidget(mode_lbl)
        geom_layout.addWidget(self._geom_mode_combo)

        # Dynamic field host for the selected mode.
        self._geom_fields_host = QWidget()
        self._geom_fields_layout = QVBoxLayout(self._geom_fields_host)
        self._geom_fields_layout.setContentsMargins(0, 4, 0, 0)
        self._geom_fields_layout.setSpacing(6)
        geom_layout.addWidget(self._geom_fields_host)

        self._geom_host.hide()
        body.addWidget(self._geom_host)

        # Trigger initial render
        self._render_geometry_fields()
        return section

    # ---- Styling primitives ------------------------------------------ #

    def _section_frame(self, header_text: str) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #f7f2e2; border: 1px solid #c9c0a6; }"
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        # Section headers: monospace numbering stays compact, but the
        # font size is bumped so the headers are legible at a glance.
        title = QLabel(header_text)
        title.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 13px; font-weight: 600; "
            "letter-spacing: 2px; color: #1c1a15;"
        )
        layout.addWidget(title)
        return frame

    def _small_cap_style(self) -> str:
        return (
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; letter-spacing: 1px; color: #6a6758;"
        )

    def _hint_style(self) -> str:
        return (
            "font-family: 'Cambria', serif; font-size: 11px; "
            "font-style: italic; color: #8f8a76;"
        )

    # ------------------------------------------------------------------ #
    # Toggles                                                            #
    # ------------------------------------------------------------------ #

    def _on_verify_toggled(self) -> None:
        self._verify_host.setVisible(self._verify_check.isChecked())

    def _on_vol_mode_changed(self) -> None:
        self._geom_host.setVisible(self._vol_geom.isChecked())

    def _render_geometry_fields(self) -> None:
        # Clear existing widgets.
        self._geometry_widgets.clear()
        while self._geom_fields_layout.count():
            item = self._geom_fields_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        mode_key = self._geom_mode_combo.currentData()
        mode = next((m for m in GEOMETRY_MODES if m.key == mode_key), None)
        if mode is None:
            return

        for field_key in mode.fields:
            spec = GEOMETRY_FIELD_SPECS.get(field_key)
            if spec is None:
                continue
            box = QVBoxLayout()
            box.setSpacing(3)
            lbl = QLabel(f"{spec.label.upper()}  ({spec.unit})")
            lbl.setStyleSheet(self._small_cap_style())
            spin = QDoubleSpinBox()
            spin.setDecimals(spec.decimals)
            spin.setRange(spec.min_value or 0.0, spec.max_value or 1_000_000.0)
            spin.setSuffix(f"  {spec.unit}")
            box.addWidget(lbl)
            box.addWidget(spin)
            host = QWidget()
            host.setLayout(box)
            self._geom_fields_layout.addWidget(host)
            self._geometry_widgets[field_key] = spin

    # ------------------------------------------------------------------ #
    # Populate (edit mode)                                               #
    # ------------------------------------------------------------------ #

    def _populate_from_record(self, record: dict[str, Any]) -> None:
        inputs = record.get("inputs", {})
        # Masses
        for key, spin in self._mass_widgets.items():
            v = inputs.get(key)
            if isinstance(v, (int, float)):
                spin.setValue(float(v))

        # Constant-mass verify
        verify_val = inputs.get("m_cds_g_verify")
        if verify_val not in (None, ""):
            self._verify_check.setChecked(True)
            try:
                self._verify_spin.setValue(float(verify_val))
            except (TypeError, ValueError):
                pass

        # Oven temp
        oven = inputs.get("oven_temp_c")
        if isinstance(oven, (int, float)):
            self._oven_temp.setValue(float(oven))

        # Drying timestamps
        ds = inputs.get("drying_start")
        de = inputs.get("drying_end")
        if ds:
            self._dry_start.setDateTime(QDateTime.fromString(ds, Qt.ISODate))
        if de:
            self._dry_end.setDateTime(QDateTime.fromString(de, Qt.ISODate))

        # Balance
        bal_id = record.get("balance_equipment_id", "")
        if bal_id:
            for i in range(self._balance_combo.count()):
                if self._balance_combo.itemData(i) == bal_id:
                    self._balance_combo.setCurrentIndex(i)
                    break

        # Technician
        self._tech_picker.set_value(record.get("technician", ""))

        # Notes
        self._notes_input.setText(inputs.get("notes", ""))

        # Geometry
        geom = inputs.get("geometry")
        if isinstance(geom, dict) and geom.get("mode"):
            self._vol_geom.setChecked(True)
            for i in range(self._geom_mode_combo.count()):
                if self._geom_mode_combo.itemData(i) == geom["mode"]:
                    self._geom_mode_combo.setCurrentIndex(i)
                    break
            # After re-rendering fields, fill them in.
            for key, spin in self._geometry_widgets.items():
                v = geom.get(key)
                if isinstance(v, (int, float)):
                    spin.setValue(float(v))

    # ------------------------------------------------------------------ #
    # Save                                                               #
    # ------------------------------------------------------------------ #

    def _on_save(self) -> None:
        # ---- Build inputs and validate ----------------------------------
        errors = self._collect_errors()
        if errors:
            QMessageBox.warning(
                self,
                "Check your entries",
                "Please address the following before saving:\n\n  •  "
                + "\n  •  ".join(errors),
            )
            return

        inputs = self._collect_inputs()

        # ---- Compute -----------------------------------------------------
        try:
            result = calc.compute_moisture(
                inputs,
                soil_type=self._sample.soil_type,
            )
        except ValueError as e:
            QMessageBox.critical(
                self, "Calculation error",
                f"The calculation couldn't complete:\n\n{e}",
            )
            return

        # ---- Edit audit flow --------------------------------------------
        if self._is_edit:
            reason = self._prompt_edit_reason()
            if reason is None:
                return
            edited_by = self._prompt_edited_by()
            if edited_by is None:
                return
            assert self._existing is not None
            mc_storage.append_edit_snapshot(
                self._existing,
                new_inputs=inputs,
                new_results=result.to_dict(),
                new_technician=self._tech_picker.value(),
                edited_at=_now_iso(),
                edited_by=edited_by,
                reason=reason,
            )
            self._existing["balance_equipment_id"] = self._balance_combo.currentData() or ""
            mc_storage.save_record(self._project, self._sample.label, self._existing)
            saved_record = self._existing
        else:
            saved_record = mc_storage.build_new_record(
                sample_label=self._sample.label,
                soil_type=self._sample.soil_type,
                inputs=inputs,
                results=result.to_dict(),
                technician=self._tech_picker.value(),
                saved_at=_now_iso(),
                balance_equipment_id=self._balance_combo.currentData() or "",
            )
            mc_storage.save_record(self._project, self._sample.label, saved_record)

        # ---- Regenerate the per-test PDF report -------------------------
        # The PDF mirrors exactly what was just written to disk — if the
        # write succeeded but the PDF fails (ReportLab error, disk full),
        # we don't want to roll back the data. Instead we surface the
        # error and let the user retry via "Preview PDF" later.
        try:
            mc_report.generate_report(
                self._project, self._sample, saved_record,
            )
        except Exception as e:  # noqa: BLE001 — any ReportLab issue
            QMessageBox.warning(
                self, "Report generation failed",
                "The measurement was saved successfully, but the PDF "
                f"report could not be regenerated:\n\n{e}\n\n"
                "You can retry from the sample's data hub.",
            )

        # ---- Confirm & close --------------------------------------------
        summary = (
            f"Gravimetric water content: "
            f"{result.gravimetric_water_content_pct:.2f} %\n"
            f"Mass of water: {result.mass_water_g:.2f} g\n"
            f"Dry soil mass: {result.mass_dry_soil_g:.2f} g"
        )
        if result.volumetric_water_content_pct is not None:
            summary += (
                f"\nVolumetric water content: "
                f"{result.volumetric_water_content_pct:.2f} %"
            )
        if result.warnings:
            summary += "\n\nWarnings:\n  •  " + "\n  •  ".join(result.warnings)

        QMessageBox.information(self, "Saved", summary)
        self.recordSaved.emit()
        self.accept()

    # ---- Collect & validate ----------------------------------------- #

    def _collect_inputs(self) -> dict[str, Any]:
        inputs: dict[str, Any] = {
            key: round(spin.value(), 2) for key, spin in self._mass_widgets.items()
        }
        inputs["oven_temp_c"] = round(self._oven_temp.value(), 1)
        inputs["drying_start"] = self._dry_start.dateTime().toString(Qt.ISODate)
        inputs["drying_end"] = self._dry_end.dateTime().toString(Qt.ISODate)
        inputs["notes"] = self._notes_input.text().strip()

        if self._verify_check.isChecked():
            inputs["m_cds_g_verify"] = round(self._verify_spin.value(), 2)

        if self._vol_geom.isChecked() and self._geometry_widgets:
            mode_key = self._geom_mode_combo.currentData()
            geom: dict[str, Any] = {"mode": mode_key}
            for key, spin in self._geometry_widgets.items():
                geom[key] = round(spin.value(), spin.decimals())
            inputs["geometry"] = geom
        return inputs

    def _collect_errors(self) -> list[str]:
        errs: list[str] = []

        if not self._balance_combo.currentData():
            errs.append(
                "Select a balance. If none exist, register one in the "
                "project's equipment registry."
            )

        for key, spin in self._mass_widgets.items():
            if spin.value() <= 0:
                spec = next(s for s in MASS_FIELDS if s.key == key)
                errs.append(f"{spec.label} must be > 0.")

        if self._verify_check.isChecked() and self._verify_spin.value() <= 0:
            errs.append("Constant-mass verification value must be > 0.")

        if self._vol_geom.isChecked():
            mode_key = self._geom_mode_combo.currentData()
            mode = next((m for m in GEOMETRY_MODES if m.key == mode_key), None)
            if mode is not None:
                for key in mode.fields:
                    spin = self._geometry_widgets.get(key)
                    if spin is None or spin.value() <= 0:
                        spec = GEOMETRY_FIELD_SPECS.get(key)
                        label = spec.label if spec else key
                        errs.append(f"Geometry field “{label}” must be > 0.")

        if not self._tech_picker.value():
            errs.append("Select or enter a technician.")

        return errs

    # ---- Edit prompts ------------------------------------------------- #

    def _prompt_edit_reason(self) -> str | None:
        reason, ok = QInputDialog.getMultiLineText(
            self,
            "Reason for edit — required",
            "This record already exists. Please explain why it's being "
            "changed. The reason and previous values will be kept in the "
            "record's audit trail.\n\n"
            f"Minimum {MIN_EDIT_REASON_LEN} characters.",
        )
        if not ok:
            return None
        reason = reason.strip()
        if len(reason) < MIN_EDIT_REASON_LEN:
            QMessageBox.warning(
                self, "Reason too short",
                f"Please provide at least {MIN_EDIT_REASON_LEN} characters "
                "explaining the change.",
            )
            return None
        return reason

    def _prompt_edited_by(self) -> str | None:
        """Ask who is making the edit. Uses the same list of technicians."""
        techs = self._project.technicians + ["Other..."]
        if len(techs) == 1 and techs[0] == "Other...":
            name, ok = QInputDialog.getText(
                self, "Edited by", "Your name:"
            )
            name = (name or "").strip()
            return name if (ok and name) else None
        choice, ok = QInputDialog.getItem(
            self, "Edited by",
            "Who is making this edit?",
            techs, 0, False,
        )
        if not ok:
            return None
        if choice == "Other...":
            name, ok2 = QInputDialog.getText(
                self, "Edited by", "Your name:"
            )
            name = (name or "").strip()
            return name if (ok2 and name) else None
        return choice