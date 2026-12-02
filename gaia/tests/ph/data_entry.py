"""
pH (ASTM D4972) — data-entry dialog.

Sections:
  01 SESSION         — pH meter picker, technician picker
  02 SOIL SUSPENSION — replicate count (1/2/3 radio), CaCl₂ toggle
  03 pH IN WATER     — 1–3 run frames (soil mass, water vol, pH reading)
  04 pH IN CaCl₂     — same structure, hidden until CaCl₂ is toggled on
  05 NOTES           — free text

Replicate count is set session-wide; both the water and CaCl₂ groups
always have the same number of run frames.

Edit flow mirrors SG: reason ≥ 10 chars + edited-by, snapshot appended
to edit_history before overwriting.

PDF report generated in Batch 9 Part C (report.py).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QDoubleSpinBox,
    QComboBox,
    QCheckBox,
    QRadioButton,
    QButtonGroup,
    QPushButton,
    QFrame,
    QScrollArea,
    QMessageBox,
    QInputDialog,
)

from ...models import Project, Sample
from ...ui.technician_picker import TechnicianPicker
from . import calc, storage as ph_storage
from . import report as ph_report
from .protocol import (
    PH_METER_KIND,
    SUSPENSION_RATIO_LABEL,
    MAX_REPLICATES,
    procedure_guidance,
)


MIN_EDIT_REASON_LEN = 10


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class PHDataEntryDialog(QDialog):
    """Dialog for pH (ASTM D4972) data entry."""

    def __init__(
        self,
        project: Project,
        sample: Sample,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._sample = sample
        self._existing = ph_storage.load_record(project, sample.label)
        self._is_edit = self._existing is not None

        self._water_run_data: list[dict[str, Any]] = []
        self._cacl2_run_data: list[dict[str, Any]] = []

        self.setWindowTitle(
            f"pH — {sample.label}"
            + ("  (edit)" if self._is_edit else "")
        )
        self.setMinimumSize(700, 820)
        self.setModal(True)

        self._build_ui()

        if self._existing is not None:
            self._populate_from_record(self._existing)
        else:
            self._rebuild_run_frames(1)

    # ------------------------------------------------------------------ #
    # UI building                                                         #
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
        layout.addWidget(self._build_session_section())
        layout.addWidget(self._build_suspension_section())
        layout.addWidget(self._build_water_runs_section())
        self._cacl2_section = self._build_cacl2_runs_section()
        layout.addWidget(self._cacl2_section)
        layout.addWidget(self._build_notes_section())

        layout.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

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

    # ---- Section builders --------------------------------------------- #

    def _build_header(self) -> QWidget:
        head = QFrame()
        layout = QVBoxLayout(head)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        eyebrow = QLabel(f"§ {self._project.code}")
        eyebrow.setObjectName("eyebrow")
        title = QLabel(f"pH — {self._sample.label}")
        title.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 22px; color: #1c1a15;"
        )
        meta_parts = [
            f"Project {self._project.name}",
            f"Soil type: {self._sample.soil_type}",
        ]
        if self._is_edit and self._existing is not None:
            n = len(self._existing.get("edit_history") or [])
            if n:
                meta_parts.append(f"{n} previous edit(s)")
        meta = QLabel(" · ".join(meta_parts))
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
        layout.setSpacing(4)

        title = QLabel("PROCEDURE")
        title.setStyleSheet(self._small_cap_style())
        layout.addWidget(title)

        for step in procedure_guidance():
            if step == "":
                layout.addSpacing(4)
                continue
            lbl = QLabel(step)
            lbl.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; color: #1c1a15;"
            )
            lbl.setWordWrap(True)
            layout.addWidget(lbl)

        return frame

    def _build_session_section(self) -> QFrame:
        section = self._section_frame("01  ·  SESSION")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        meter_lbl = QLabel("pH METER")
        meter_lbl.setStyleSheet(self._small_cap_style())
        meters = [e for e in self._project.equipment if e.kind == PH_METER_KIND]
        self._meter_combo = QComboBox()
        if not meters:
            self._meter_combo.addItem(
                "No pH meters registered — add one in the equipment registry", ""
            )
            self._meter_combo.setEnabled(False)
        else:
            for eq in meters:
                specs = eq.specs or {}
                model = specs.get("model", "—")
                acc = specs.get("accuracy", "—")
                cal = specs.get("calibration_date", "—")
                self._meter_combo.addItem(
                    f"{eq.label}   ·   {model}   ·   ±{acc}   ·   cal {cal}",
                    eq.id,
                )
        body.addWidget(meter_lbl)
        body.addWidget(self._meter_combo)

        hint = QLabel(
            "The pH meter must have buffer solutions and calibration date on record. "
            "Register it in the equipment registry before data entry."
        )
        hint.setStyleSheet(self._hint_style())
        hint.setWordWrap(True)
        body.addWidget(hint)

        tech_lbl = QLabel("TECHNICIAN")
        tech_lbl.setStyleSheet(self._small_cap_style())
        self._tech_picker = TechnicianPicker(
            self._project.technicians,
            initial=self._project.person_in_charge,
        )
        body.addWidget(tech_lbl)
        body.addWidget(self._tech_picker)

        return section

    def _build_suspension_section(self) -> QFrame:
        section = self._section_frame("02  ·  SOIL SUSPENSION")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        ratio_lbl = QLabel("SUSPENSION RATIO")
        ratio_lbl.setStyleSheet(self._small_cap_style())
        body.addWidget(ratio_lbl)
        ratio_val = QLabel(SUSPENSION_RATIO_LABEL)
        ratio_val.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 13px; color: #1c1a15;"
        )
        body.addWidget(ratio_val)
        ratio_hint = QLabel(
            "ASTM D4972: equal masses of soil and solution. "
            "E.g. 10 g soil + 10 mL water (or 10 mL 0.01 M CaCl₂)."
        )
        ratio_hint.setStyleSheet(self._hint_style())
        ratio_hint.setWordWrap(True)
        body.addWidget(ratio_hint)

        rep_lbl = QLabel("REPLICATE MEASUREMENTS")
        rep_lbl.setStyleSheet(self._small_cap_style())
        body.addWidget(rep_lbl)

        radio_style = self._radio_style()
        self._rep_1_radio = QRadioButton("Single (1 measurement)")
        self._rep_2_radio = QRadioButton("Duplicate (2 measurements)")
        self._rep_3_radio = QRadioButton("Triplicate (3 measurements)")
        self._rep_1_radio.setChecked(True)
        for r in (self._rep_1_radio, self._rep_2_radio, self._rep_3_radio):
            r.setStyleSheet(radio_style)
            body.addWidget(r)

        self._rep_group = QButtonGroup(self)
        self._rep_group.addButton(self._rep_1_radio, 1)
        self._rep_group.addButton(self._rep_2_radio, 2)
        self._rep_group.addButton(self._rep_3_radio, 3)
        self._rep_group.idToggled.connect(self._on_replicate_count_changed)

        cacl2_lbl = QLabel("OPTIONAL MEASUREMENT")
        cacl2_lbl.setStyleSheet(self._small_cap_style())
        body.addWidget(cacl2_lbl)

        self._cacl2_check = QCheckBox(
            "Also measure pH in 0.01 M CaCl₂ suspension"
        )
        self._cacl2_check.setStyleSheet(self._checkbox_style())
        self._cacl2_check.toggled.connect(self._on_cacl2_toggled)
        body.addWidget(self._cacl2_check)

        cacl2_hint = QLabel(
            "When enabled, a separate CaCl₂ suspension is prepared with the "
            "same number of replicates as the water group."
        )
        cacl2_hint.setStyleSheet(self._hint_style())
        cacl2_hint.setWordWrap(True)
        body.addWidget(cacl2_hint)

        return section

    def _build_water_runs_section(self) -> QFrame:
        section = self._section_frame("03  ·  pH IN WATER")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        info = QLabel(
            "Reagent water suspension. Enter soil mass, water volume "
            "(equal to soil mass for 1:1), and the stabilised pH reading."
        )
        info.setStyleSheet(self._hint_style())
        info.setWordWrap(True)
        body.addWidget(info)

        self._water_runs_host = QWidget()
        self._water_runs_layout = QVBoxLayout(self._water_runs_host)
        self._water_runs_layout.setContentsMargins(0, 4, 0, 4)
        self._water_runs_layout.setSpacing(12)
        body.addWidget(self._water_runs_host)

        return section

    def _build_cacl2_runs_section(self) -> QFrame:
        section = self._section_frame("04  ·  pH IN CaCl₂  (0.01 M)")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        info = QLabel(
            "0.01 M CaCl₂ suspension. Prepare separately from the water group "
            "using the same soil sample and 1:1 mass ratio."
        )
        info.setStyleSheet(self._hint_style())
        info.setWordWrap(True)
        body.addWidget(info)

        self._cacl2_runs_host = QWidget()
        self._cacl2_runs_layout = QVBoxLayout(self._cacl2_runs_host)
        self._cacl2_runs_layout.setContentsMargins(0, 4, 0, 4)
        self._cacl2_runs_layout.setSpacing(12)
        body.addWidget(self._cacl2_runs_host)

        section.hide()
        return section

    def _build_notes_section(self) -> QFrame:
        section = self._section_frame("05  ·  NOTES  (optional)")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]
        self._notes_input = QLineEdit()
        self._notes_input.setPlaceholderText(
            "Observations, anomalies, deviations from the protocol."
        )
        body.addWidget(self._notes_input)
        return section

    # ---- Run frame management ----------------------------------------- #

    def _clear_run_frames(self) -> None:
        for rd in self._water_run_data:
            rd["frame"].deleteLater()
        self._water_run_data.clear()
        for rd in self._cacl2_run_data:
            rd["frame"].deleteLater()
        self._cacl2_run_data.clear()

    def _rebuild_run_frames(
        self,
        n: int,
        water_inputs: list[dict[str, Any]] | None = None,
        cacl2_inputs: list[dict[str, Any]] | None = None,
    ) -> None:
        self._clear_run_frames()
        for i in range(n):
            wi = water_inputs[i] if water_inputs and i < len(water_inputs) else None
            ci = cacl2_inputs[i] if cacl2_inputs and i < len(cacl2_inputs) else None
            self._add_water_run_frame(i, wi)
            self._add_cacl2_run_frame(i, ci)

    def _add_water_run_frame(
        self, idx: int, run_inputs: dict[str, Any] | None = None
    ) -> None:
        frame, rd = self._make_run_frame(
            idx=idx,
            group_label="WATER",
            volume_label="Water volume",
            volume_unit="mL",
            volume_key="water_volume_ml",
            volume_hint=(
                "Reagent water. Should equal soil mass in grams "
                "(e.g. 10 mL for 10 g soil)."
            ),
        )
        self._water_run_data.append(rd)
        self._water_runs_layout.addWidget(frame)
        if run_inputs:
            self._populate_run_frame(rd, run_inputs, volume_key="water_volume_ml")

    def _add_cacl2_run_frame(
        self, idx: int, run_inputs: dict[str, Any] | None = None
    ) -> None:
        frame, rd = self._make_run_frame(
            idx=idx,
            group_label="CaCl₂",
            volume_label="CaCl₂ volume",
            volume_unit="mL",
            volume_key="cacl2_volume_ml",
            volume_hint=(
                "0.01 M CaCl₂ solution. Should equal soil mass in grams."
            ),
        )
        self._cacl2_run_data.append(rd)
        self._cacl2_runs_layout.addWidget(frame)
        if run_inputs:
            self._populate_run_frame(rd, run_inputs, volume_key="cacl2_volume_ml")

    def _make_run_frame(
        self,
        *,
        idx: int,
        group_label: str,
        volume_label: str,
        volume_unit: str,
        volume_key: str,
        volume_hint: str,
    ) -> tuple[QFrame, dict[str, Any]]:
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #efe8d4; "
            "border: 1px solid #ddd5bb; border-radius: 4px; }"
        )
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(14, 12, 14, 12)
        fl.setSpacing(10)

        run_num_lbl = QLabel(f"RUN {idx + 1}  ·  {group_label}")
        run_num_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 12px; font-weight: 600; letter-spacing: 2px; "
            "color: #1c1a15;"
        )
        fl.addWidget(run_num_lbl)

        soil_spin = self._make_mass_spin()
        fl.addLayout(
            self._labeled_field(
                "Soil mass", "g", soil_spin,
                hint="Air-dried, sieved (≤ 2.00 mm) specimen. Typically 10–20 g.",
            )
        )

        vol_spin = QDoubleSpinBox()
        vol_spin.setDecimals(1)
        vol_spin.setRange(0.0, 1_000.0)
        vol_spin.setSuffix(f"  {volume_unit}")
        vol_spin.setSingleStep(0.5)
        fl.addLayout(
            self._labeled_field(volume_label, volume_unit, vol_spin, hint=volume_hint)
        )

        ph_spin = self._make_ph_spin()
        fl.addLayout(
            self._labeled_field(
                "pH reading", "—", ph_spin,
                hint="Read directly from the meter after the reading stabilises.",
            )
        )

        rd: dict[str, Any] = {
            "frame":      frame,
            "soil_spin":  soil_spin,
            "vol_spin":   vol_spin,
            "ph_spin":    ph_spin,
            "volume_key": volume_key,
        }
        return frame, rd

    def _populate_run_frame(
        self, rd: dict[str, Any], run_in: dict[str, Any], *, volume_key: str
    ) -> None:
        for src_key, widget_key in (
            ("soil_mass_g", "soil_spin"),
            (volume_key,   "vol_spin"),
            ("ph_reading",  "ph_spin"),
        ):
            v = run_in.get(src_key)
            if isinstance(v, (int, float)):
                rd[widget_key].setValue(float(v))

    # ---- Toggles ------------------------------------------------------ #

    def _on_replicate_count_changed(self, btn_id: int, checked: bool) -> None:
        if not checked:
            return
        self._rebuild_run_frames(btn_id)

    def _on_cacl2_toggled(self, enabled: bool) -> None:
        self._cacl2_section.setVisible(enabled)

    # ---- Field helpers ------------------------------------------------ #

    def _labeled_field(
        self,
        label: str,
        unit: str,
        widget: QWidget,
        *,
        hint: str | None = None,
    ) -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(3)
        unit_part = f"   ({unit})" if unit and unit != "—" else ""
        lbl = QLabel(f"{label.upper()}{unit_part}")
        lbl.setStyleSheet(self._small_cap_style())
        box.addWidget(lbl)
        box.addWidget(widget)
        if hint:
            h = QLabel(hint)
            h.setStyleSheet(self._hint_style())
            h.setWordWrap(True)
            box.addWidget(h)
        return box

    def _make_mass_spin(self) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setDecimals(2)
        spin.setRange(0.0, 1_000.0)
        spin.setSuffix("  g")
        spin.setSingleStep(0.1)
        return spin

    def _make_ph_spin(self) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setDecimals(2)
        spin.setRange(0.0, 14.0)
        spin.setSingleStep(0.01)
        return spin

    def _section_frame(self, header_text: str) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #f7f2e2; border: 1px solid #c9c0a6; }"
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)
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

    def _radio_style(self) -> str:
        return (
            "QRadioButton { "
            "  font-family: 'Segoe UI', sans-serif; font-size: 13px; "
            "  color: #1c1a15; spacing: 8px; padding: 4px 0; "
            "} "
            "QRadioButton::indicator { width: 16px; height: 16px; } "
            "QRadioButton::indicator:unchecked { "
            "  background-color: #f7f2e2; border: 2px solid #1c1a15; "
            "  border-radius: 10px; "
            "} "
            "QRadioButton::indicator:checked { "
            "  background-color: #1c1a15; border: 2px solid #1c1a15; "
            "  border-radius: 10px; "
            "} "
        )

    def _checkbox_style(self) -> str:
        return (
            "QCheckBox { "
            "  font-family: 'Segoe UI', sans-serif; font-size: 13px; "
            "  color: #1c1a15; spacing: 8px; padding: 3px 0; "
            "} "
            "QCheckBox::indicator { width: 16px; height: 16px; } "
            "QCheckBox::indicator:unchecked { "
            "  background-color: #f7f2e2; border: 2px solid #1c1a15; "
            "} "
            "QCheckBox::indicator:checked { "
            "  background-color: #1c1a15; border: 2px solid #1c1a15; "
            "} "
        )

    # ------------------------------------------------------------------ #
    # Populate (edit mode)                                               #
    # ------------------------------------------------------------------ #

    def _populate_from_record(self, record: dict[str, Any]) -> None:
        inputs = record.get("inputs", {})

        # pH meter
        meter_id = record.get("ph_meter_equipment_id", "")
        if meter_id:
            for i in range(self._meter_combo.count()):
                if self._meter_combo.itemData(i) == meter_id:
                    self._meter_combo.setCurrentIndex(i)
                    break

        # Technician
        self._tech_picker.set_value(record.get("technician", ""))

        # Replicate count — block signals to avoid a premature empty rebuild
        water_runs = inputs.get("water_runs") or []
        n = max(1, min(MAX_REPLICATES, len(water_runs)))
        radio_map = {
            1: self._rep_1_radio,
            2: self._rep_2_radio,
            3: self._rep_3_radio,
        }
        self._rep_group.blockSignals(True)
        radio_map.get(n, self._rep_1_radio).setChecked(True)
        self._rep_group.blockSignals(False)

        # CaCl₂ toggle — block _on_cacl2_toggled so the section visibility
        # is only updated once we have the full state.
        cacl2_enabled = bool(inputs.get("cacl2_enabled", False))
        self._cacl2_check.blockSignals(True)
        self._cacl2_check.setChecked(cacl2_enabled)
        self._cacl2_check.blockSignals(False)
        self._cacl2_section.setVisible(cacl2_enabled)

        # Rebuild run frames with stored data
        cacl2_runs = inputs.get("cacl2_runs") or []
        self._rebuild_run_frames(
            n,
            water_runs,
            cacl2_runs if cacl2_enabled else None,
        )

        # Notes
        self._notes_input.setText(inputs.get("notes", ""))

    # ------------------------------------------------------------------ #
    # Validation                                                         #
    # ------------------------------------------------------------------ #

    def _collect_errors(self) -> list[str]:
        errs: list[str] = []

        if not self._meter_combo.currentData():
            errs.append(
                "Select a pH meter. Add one in the equipment registry if none exist."
            )
        if not self._tech_picker.value():
            errs.append("Select or enter a technician.")

        if not self._water_run_data:
            errs.append("At least one water pH run is required.")

        for i, rd in enumerate(self._water_run_data):
            n = i + 1
            if rd["soil_spin"].value() <= 0:
                errs.append(f"Water run {n}: soil mass must be > 0.")
            if rd["vol_spin"].value() <= 0:
                errs.append(f"Water run {n}: water volume must be > 0.")
            if rd["ph_spin"].value() <= 0:
                errs.append(f"Water run {n}: pH reading must be > 0.")

        if self._cacl2_check.isChecked():
            for i, rd in enumerate(self._cacl2_run_data):
                n = i + 1
                if rd["soil_spin"].value() <= 0:
                    errs.append(f"CaCl₂ run {n}: soil mass must be > 0.")
                if rd["vol_spin"].value() <= 0:
                    errs.append(f"CaCl₂ run {n}: CaCl₂ volume must be > 0.")
                if rd["ph_spin"].value() <= 0:
                    errs.append(f"CaCl₂ run {n}: pH reading must be > 0.")

        return errs

    # ------------------------------------------------------------------ #
    # Inputs assembly                                                    #
    # ------------------------------------------------------------------ #

    def _collect_inputs(self) -> dict[str, Any]:
        water_runs: list[dict[str, Any]] = []
        for rd in self._water_run_data:
            water_runs.append({
                "soil_mass_g":     round(rd["soil_spin"].value(), 2),
                "water_volume_ml": round(rd["vol_spin"].value(), 1),
                "ph_reading":      round(rd["ph_spin"].value(), 2),
            })

        cacl2_enabled = self._cacl2_check.isChecked()
        cacl2_runs: list[dict[str, Any]] = []
        if cacl2_enabled:
            for rd in self._cacl2_run_data:
                cacl2_runs.append({
                    "soil_mass_g":     round(rd["soil_spin"].value(), 2),
                    "cacl2_volume_ml": round(rd["vol_spin"].value(), 1),
                    "ph_reading":      round(rd["ph_spin"].value(), 2),
                })

        return {
            "water_runs":    water_runs,
            "cacl2_enabled": cacl2_enabled,
            "cacl2_runs":    cacl2_runs,
            "notes":         self._notes_input.text().strip(),
        }

    # ------------------------------------------------------------------ #
    # Save                                                               #
    # ------------------------------------------------------------------ #

    def _on_save(self) -> None:
        errors = self._collect_errors()
        if errors:
            QMessageBox.warning(
                self, "Check your entries",
                "Please address the following before saving:\n\n  •  "
                + "\n  •  ".join(errors),
            )
            return

        inputs = self._collect_inputs()
        result = calc.compute_ph(inputs)
        meter_id = self._meter_combo.currentData() or ""

        if self._is_edit:
            reason = self._prompt_edit_reason()
            if reason is None:
                return
            edited_by = self._prompt_edited_by()
            if edited_by is None:
                return
            assert self._existing is not None
            ph_storage.append_edit_snapshot(
                self._existing,
                new_inputs=inputs,
                new_results=result.to_dict(),
                new_technician=self._tech_picker.value(),
                edited_at=_now_iso(),
                edited_by=edited_by,
                reason=reason,
                new_ph_meter_equipment_id=meter_id,
            )
            ph_storage.save_record(
                self._project, self._sample.label, self._existing
            )
            saved_record = self._existing
        else:
            record = ph_storage.build_new_record(
                sample_label=self._sample.label,
                soil_type=self._sample.soil_type,
                inputs=inputs,
                results=result.to_dict(),
                technician=self._tech_picker.value(),
                saved_at=_now_iso(),
                ph_meter_equipment_id=meter_id,
            )
            ph_storage.save_record(self._project, self._sample.label, record)
            saved_record = record

        try:
            ph_report.generate_report(self._project, self._sample, saved_record)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(
                self, "Report generation failed",
                "The measurement was saved successfully, but the PDF "
                f"report could not be regenerated:\n\n{e}\n\n"
                "You can retry from the sample's data hub.",
            )

        QMessageBox.information(self, "Saved", self._format_summary(result))
        self.accept()

    def _format_summary(self, r: calc.PHResult) -> str:
        lines: list[str] = ["pH in Water:"]
        for i, v in enumerate(r.ph_water_runs):
            lines.append(f"  Run {i + 1}:   {v:.2f}")
        lines.append(f"  Average:  {r.ph_water_avg:.2f}")

        if r.ph_cacl2_runs is not None and r.ph_cacl2_avg is not None:
            lines.append("")
            lines.append("pH in CaCl₂:")
            for i, v in enumerate(r.ph_cacl2_runs):
                lines.append(f"  Run {i + 1}:   {v:.2f}")
            lines.append(f"  Average:  {r.ph_cacl2_avg:.2f}")

        return "\n".join(lines)

    # ---- Edit prompts ------------------------------------------------- #

    def _prompt_edit_reason(self) -> str | None:
        reason, ok = QInputDialog.getMultiLineText(
            self,
            "Reason for edit — required",
            "This record already exists. Please explain why it is being "
            "changed. The reason and previous values will be kept in "
            "the record's audit trail.\n\n"
            f"Minimum {MIN_EDIT_REASON_LEN} characters.",
        )
        if not ok:
            return None
        reason = reason.strip()
        if len(reason) < MIN_EDIT_REASON_LEN:
            QMessageBox.warning(
                self, "Reason too short",
                f"Please provide at least {MIN_EDIT_REASON_LEN} "
                "characters explaining the change.",
            )
            return None
        return reason

    def _prompt_edited_by(self) -> str | None:
        techs = self._project.technicians + ["Other..."]
        if len(techs) == 1 and techs[0] == "Other...":
            name, ok = QInputDialog.getText(self, "Edited by", "Your name:")
            name = (name or "").strip()
            return name if (ok and name) else None
        choice, ok = QInputDialog.getItem(
            self, "Edited by", "Who is making this edit?", techs, 0, False,
        )
        if not ok:
            return None
        if choice == "Other...":
            name, ok2 = QInputDialog.getText(self, "Edited by", "Your name:")
            name = (name or "").strip()
            return name if (ok2 and name) else None
        return choice
