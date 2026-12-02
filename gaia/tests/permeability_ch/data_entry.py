"""
Permeability — Constant Head — data-entry dialog.

Sections:
  01 SESSION   — technician; specimen geometry: diameter, total length,
                 distance between manometer taps, tap-to-edge distances
  02 TRIALS    — dynamic rows: Q / h / t / temperature per trial + live k
  03 LIVE SUMMARY — mean k_T and k₂₀, updated on every change
  04 NOTES     — free text (optional)

Edit flow mirrors WHC / LOI: reason ≥ 10 chars + edited-by name,
snapshot appended to edit_history before overwriting live fields.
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
    QPushButton,
    QFrame,
    QScrollArea,
    QMessageBox,
    QInputDialog,
)

from ...models import Project, Sample
from ...ui.technician_picker import TechnicianPicker
from ...ui.duration_input import DurationInput
from . import calc, storage as perm_ch_storage
from . import report as perm_ch_report
from .protocol import procedure_guidance, DEFAULT_TEMP_C, TEST_CODE, ASTM_REF
from ... import storage as _root_storage


MIN_EDIT_REASON_LEN = 10

# (vol_spin, head_spin, time_spin, temp_spin, k_lbl, row_widget)
_TrialRow = tuple[
    QDoubleSpinBox, QDoubleSpinBox, DurationInput, QDoubleSpinBox, QLabel, QWidget
]


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class PermCHDataEntryDialog(QDialog):
    """Dialog for Constant Head Permeability data entry."""

    def __init__(
        self,
        project: Project,
        sample: Sample,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project  = project
        self._sample   = sample
        self._existing = perm_ch_storage.load_record(project, sample.label)
        self._is_edit  = self._existing is not None

        self._trial_rows: list[_TrialRow] = []

        self.setWindowTitle(
            f"Permeability — Constant Head — {sample.label}"
            + ("  (edit)" if self._is_edit else "")
        )
        self.setMinimumSize(760, 580)
        self.setModal(True)
        self.setWindowFlags(
            Qt.Window
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowCloseButtonHint
        )

        self._build_ui()

        if self._existing is not None:
            self._populate_from_record(self._existing)
        else:
            self._add_trial_row()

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
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(24, 24, 24, 24)
        body_layout.setSpacing(18)

        # Guidance
        guide_frame = self._section_frame("PROCEDURE  ·  ASTM D2434")
        guide_body: QVBoxLayout = guide_frame.layout()  # type: ignore[assignment]
        for step in procedure_guidance():
            lbl = QLabel(step)
            lbl.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; color: #4a4438;"
            )
            lbl.setWordWrap(True)
            guide_body.addWidget(lbl)
        body_layout.addWidget(guide_frame)

        body_layout.addWidget(self._build_session_section())
        body_layout.addWidget(self._build_trials_section())
        body_layout.addWidget(self._build_summary_section())
        body_layout.addWidget(self._build_notes_section())
        body_layout.addStretch()

        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        bar = QFrame()
        bar.setStyleSheet(
            "QFrame { background-color: #e6dec6; border-top: 1px solid #c9c0a6; }"
        )
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(24, 12, 24, 12)
        bar_layout.setSpacing(10)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("secondary")
        cancel_btn.clicked.connect(self.reject)
        save_label = "Save changes" if self._is_edit else "Calculate & Save"
        save_btn = QPushButton(save_label)
        save_btn.clicked.connect(self._on_save)
        bar_layout.addStretch()
        bar_layout.addWidget(cancel_btn)
        bar_layout.addWidget(save_btn)
        outer.addWidget(bar)

    def _build_session_section(self) -> QFrame:
        section = self._section_frame("01  ·  SESSION & SPECIMEN GEOMETRY")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        tech_lbl = QLabel("TECHNICIAN")
        tech_lbl.setStyleSheet(self._small_cap_style())
        self._tech_picker = TechnicianPicker(
            self._project.technicians,
            initial=self._project.person_in_charge,
        )
        body.addWidget(tech_lbl)
        body.addWidget(self._tech_picker)

        # Specimen diameter
        self._diam_spin = QDoubleSpinBox()
        self._diam_spin.setDecimals(2)
        self._diam_spin.setRange(0.01, 30.0)
        self._diam_spin.setSuffix("  cm")
        self._diam_spin.setSingleStep(0.1)
        self._diam_spin.setFixedWidth(120)
        body.addLayout(self._labeled_field(
            "Specimen diameter (d)", "cm", self._diam_spin,
            hint="Internal diameter of the permeameter mold.",
        ))

        # Total specimen length
        self._total_len_spin = QDoubleSpinBox()
        self._total_len_spin.setDecimals(2)
        self._total_len_spin.setRange(0.0, 100.0)
        self._total_len_spin.setSuffix("  cm")
        self._total_len_spin.setSingleStep(0.5)
        self._total_len_spin.setFixedWidth(120)
        body.addLayout(self._labeled_field(
            "Total specimen length", "cm", self._total_len_spin,
            hint="Full height of the compacted specimen (for documentation only).",
        ))

        # Distance between manometer taps — THIS is L in Darcy's law
        self._mano_dist_spin = QDoubleSpinBox()
        self._mano_dist_spin.setDecimals(2)
        self._mano_dist_spin.setRange(0.01, 100.0)
        self._mano_dist_spin.setSuffix("  cm")
        self._mano_dist_spin.setSingleStep(0.5)
        self._mano_dist_spin.setFixedWidth(120)
        body.addLayout(self._labeled_field(
            "Distance between manometer taps (L)", "cm", self._mano_dist_spin,
            hint="Separation between the two manometer ports — used in Darcy's law: k = Q·L / (A·h·t).",
        ))

        # Top tap to top edge of specimen
        self._mano_top_spin = QDoubleSpinBox()
        self._mano_top_spin.setDecimals(2)
        self._mano_top_spin.setRange(0.0, 50.0)
        self._mano_top_spin.setSuffix("  cm")
        self._mano_top_spin.setSingleStep(0.5)
        self._mano_top_spin.setFixedWidth(120)
        body.addLayout(self._labeled_field(
            "Top tap → top edge of specimen", "cm", self._mano_top_spin,
            hint="Distance from the upper manometer port to the top boundary of the specimen.",
        ))

        # Bottom tap to bottom edge of specimen
        self._mano_bot_spin = QDoubleSpinBox()
        self._mano_bot_spin.setDecimals(2)
        self._mano_bot_spin.setRange(0.0, 50.0)
        self._mano_bot_spin.setSuffix("  cm")
        self._mano_bot_spin.setSingleStep(0.5)
        self._mano_bot_spin.setFixedWidth(120)
        body.addLayout(self._labeled_field(
            "Bottom tap → bottom edge of specimen", "cm", self._mano_bot_spin,
            hint="Distance from the lower manometer port to the bottom boundary of the specimen.",
        ))

        for spin in (self._diam_spin, self._mano_dist_spin):
            spin.valueChanged.connect(lambda _: self._refresh_summary())

        return section

    def _build_trials_section(self) -> QFrame:
        section = self._section_frame("02  ·  TRIALS")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        hint = QLabel(
            "Each row is one trial. Temperature is recorded per trial for individual "
            "viscosity correction. k (cm/s) updates live as you type."
        )
        hint.setStyleSheet(self._hint_style())
        hint.setWordWrap(True)
        body.addWidget(hint)

        self._trials_host = QWidget()
        self._trials_layout = QVBoxLayout(self._trials_host)
        self._trials_layout.setContentsMargins(0, 4, 0, 4)
        self._trials_layout.setSpacing(10)
        body.addWidget(self._trials_host)

        add_btn = QPushButton("+ Add trial")
        add_btn.setObjectName("secondary")
        add_btn.clicked.connect(lambda: self._add_trial_row())
        body.addWidget(add_btn)

        return section

    def _build_summary_section(self) -> QFrame:
        section = self._section_frame("03  ·  LIVE SUMMARY")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        self._summary_lbl = QLabel("—")
        self._summary_lbl.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 13px; color: #1c1a15;"
        )
        self._summary_lbl.setWordWrap(True)
        body.addWidget(self._summary_lbl)

        return section

    def _build_notes_section(self) -> QFrame:
        section = self._section_frame("04  ·  NOTES  (optional)")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        self._notes_input = QLineEdit()
        self._notes_input.setPlaceholderText(
            "Observations, anomalies, deviations from the protocol."
        )
        body.addWidget(self._notes_input)
        return section

    # ------------------------------------------------------------------ #
    # Trial row management                                                #
    # ------------------------------------------------------------------ #

    def _add_trial_row(
        self,
        volume_cm3:    float = 0.0,
        head_cm:       float = 0.0,
        time_s:        float = 0.0,
        temperature_c: float = DEFAULT_TEMP_C,
        time_mode:     str | None = None,
    ) -> None:
        idx = len(self._trial_rows)

        row_widget = QFrame()
        row_widget.setStyleSheet(
            "QFrame { background-color: #efe8d4; "
            "border: 1px solid #ddd5bb; border-radius: 4px; }"
        )
        row_layout = QVBoxLayout(row_widget)
        row_layout.setContentsMargins(14, 12, 14, 12)
        row_layout.setSpacing(10)

        header_row = QHBoxLayout()
        trial_lbl = QLabel(f"TRIAL {idx + 1}")
        trial_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 12px; font-weight: 600; letter-spacing: 2px; "
            "color: #1c1a15;"
        )
        remove_btn = QPushButton("Remove")
        remove_btn.setObjectName("secondary")
        remove_btn.setMinimumWidth(90)
        header_row.addWidget(trial_lbl)
        header_row.addStretch()
        header_row.addWidget(remove_btn)
        row_layout.addLayout(header_row)

        vol_spin = QDoubleSpinBox()
        vol_spin.setDecimals(2)
        vol_spin.setRange(0.0, 2000.0)
        vol_spin.setSuffix("  cm³")
        vol_spin.setSingleStep(5.0)
        vol_spin.setFixedWidth(130)
        vol_spin.setValue(volume_cm3)
        row_layout.addLayout(
            self._labeled_field("Volume collected (Q)", "cm³", vol_spin,
                                hint="mL = cm³; measure in graduated cylinder.")
        )

        head_spin = QDoubleSpinBox()
        head_spin.setDecimals(2)
        head_spin.setRange(0.0, 500.0)
        head_spin.setSuffix("  cm")
        head_spin.setSingleStep(1.0)
        head_spin.setFixedWidth(130)
        head_spin.setValue(head_cm)
        row_layout.addLayout(
            self._labeled_field("Hydraulic head (h)", "cm", head_spin,
                                hint="Constant head difference across the specimen.")
        )

        time_spin = DurationInput(time_s, minimum=0.0, mode=time_mode)
        time_spin.setFixedWidth(DurationInput.PREFERRED_WIDTH)
        row_layout.addLayout(
            self._labeled_field("Collection time (t)", "s", time_spin,
                                hint="Switch to hh:mm:ss for long collections.")
        )

        temp_spin = QDoubleSpinBox()
        temp_spin.setDecimals(1)
        temp_spin.setRange(1.0, 40.0)
        temp_spin.setSuffix("  °C")
        temp_spin.setSingleStep(0.5)
        temp_spin.setFixedWidth(130)
        temp_spin.setValue(temperature_c)
        row_layout.addLayout(
            self._labeled_field("Water temperature", "°C", temp_spin,
                                hint="Corrects this trial's k to 20 °C reference.")
        )

        k_lbl = QLabel("k: —")
        k_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 12px; color: #2a4a33;"
        )
        row_layout.addWidget(k_lbl)

        self._trials_layout.addWidget(row_widget)

        row_tuple: _TrialRow = (vol_spin, head_spin, time_spin, temp_spin, k_lbl, row_widget)
        self._trial_rows.append(row_tuple)

        def _changed(_val: float, _row=row_tuple) -> None:
            self._refresh_summary()

        for spin in (vol_spin, head_spin, time_spin, temp_spin):
            spin.valueChanged.connect(_changed)

        def _remove(_checked: bool = False, _row=row_tuple) -> None:
            self._remove_trial_row(_row)

        remove_btn.clicked.connect(_remove)

        self._update_remove_buttons()
        self._refresh_summary()

    def _remove_trial_row(self, row: _TrialRow) -> None:
        if len(self._trial_rows) <= 1:
            return
        *_, widget = row
        self._trial_rows.remove(row)
        widget.setParent(None)  # type: ignore[call-overload]
        widget.deleteLater()
        for i, (*_, rw) in enumerate(self._trial_rows):
            lbl = rw.findChild(QLabel)
            if lbl is not None:
                lbl.setText(f"TRIAL {i + 1}")
        self._update_remove_buttons()
        self._refresh_summary()

    def _update_remove_buttons(self) -> None:
        only_one = len(self._trial_rows) == 1
        for *_, rw in self._trial_rows:
            for btn in rw.findChildren(QPushButton):
                if btn.text() == "Remove":
                    btn.setEnabled(not only_one)

    # ------------------------------------------------------------------ #
    # Live refresh                                                        #
    # ------------------------------------------------------------------ #

    def _refresh_summary(self) -> None:
        import math
        diameter  = self._diam_spin.value()       if hasattr(self, "_diam_spin")      else 0.0
        mano_dist = self._mano_dist_spin.value()  if hasattr(self, "_mano_dist_spin") else 0.0

        area = math.pi / 4.0 * diameter ** 2 if diameter > 0 else 0.0

        for vol_spin, head_spin, time_spin, temp_spin, k_lbl, _ in self._trial_rows:
            try:
                v = vol_spin.value()
                h = head_spin.value()
                t = time_spin.value()
                T = temp_spin.value()
                if v > 0 and h > 0 and t > 0 and area > 0 and mano_dist > 0:
                    k_t = (v * mano_dist) / (area * h * t)
                    r_t = calc.viscosity_ratio(T)
                    k_lbl.setText(
                        f"k_T: {k_t:.2e} cm/s   →   k₂₀: {k_t * r_t:.2e} cm/s"
                        f"   (T={T:.1f} °C, μ ratio={r_t:.4f})"
                    )
                else:
                    k_lbl.setText("k: —")
            except Exception:  # noqa: BLE001
                k_lbl.setText("k: —")

        try:
            inputs = self._collect_inputs()
            result = calc.compute_perm_ch(inputs)
            n = len(result.trials)
            parts = [
                f"Mean k_T: {result.mean_k_t:.2e} cm/s",
                f"Mean k₂₀: {result.mean_k_20:.2e} cm/s",
            ]
            if result.std_k_20 is not None:
                parts.append(f"Std dev k₂₀: {result.std_k_20:.2e} cm/s")
            if n > 1:
                parts.append(f"({n} trials)")
            self._summary_lbl.setText("   ·   ".join(parts))
        except Exception:  # noqa: BLE001
            self._summary_lbl.setText("—")

    # ------------------------------------------------------------------ #
    # Field helpers                                                       #
    # ------------------------------------------------------------------ #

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

    # ------------------------------------------------------------------ #
    # Populate (edit mode)                                               #
    # ------------------------------------------------------------------ #

    def _populate_from_record(self, record: dict[str, Any]) -> None:
        inputs = record.get("inputs", {})
        spec   = inputs.get("specimen", {})

        self._tech_picker.set_value(record.get("technician", ""))
        if spec.get("diameter_cm"):
            self._diam_spin.setValue(float(spec["diameter_cm"]))
        if spec.get("total_length_cm"):
            self._total_len_spin.setValue(float(spec["total_length_cm"]))
        if spec.get("manometer_dist_cm"):
            self._mano_dist_spin.setValue(float(spec["manometer_dist_cm"]))
        if spec.get("manometer_top_cm") is not None:
            self._mano_top_spin.setValue(float(spec["manometer_top_cm"]))
        if spec.get("manometer_bot_cm") is not None:
            self._mano_bot_spin.setValue(float(spec["manometer_bot_cm"]))

        for tr in (inputs.get("trials") or []):
            self._add_trial_row(
                volume_cm3=float(tr.get("volume_cm3",    0.0)),
                head_cm=float(tr.get("head_cm",          0.0)),
                time_s=float(tr.get("time_s",            0.0)),
                temperature_c=float(tr.get("temperature_c", DEFAULT_TEMP_C)),
                time_mode=tr.get("time_entry_mode"),
            )

        self._notes_input.setText(inputs.get("notes", ""))

    # ------------------------------------------------------------------ #
    # Validation & input assembly                                        #
    # ------------------------------------------------------------------ #

    def _collect_inputs(self) -> dict[str, Any]:
        trials: list[dict[str, Any]] = []
        for vol_spin, head_spin, time_spin, temp_spin, _lbl, _w in self._trial_rows:
            trials.append({
                "volume_cm3":    round(vol_spin.value(),  2),
                "head_cm":       round(head_spin.value(), 2),
                "time_s":        round(time_spin.value(), 1),
                "time_entry_mode": time_spin.mode(),
                "temperature_c": round(temp_spin.value(), 1),
            })
        return {
            "specimen": {
                "diameter_cm":       round(self._diam_spin.value(),      2),
                "total_length_cm":   round(self._total_len_spin.value(), 2),
                "manometer_dist_cm": round(self._mano_dist_spin.value(), 2),
                "manometer_top_cm":  round(self._mano_top_spin.value(),  2),
                "manometer_bot_cm":  round(self._mano_bot_spin.value(),  2),
            },
            "trials": trials,
            "notes":  self._notes_input.text().strip(),
        }

    def _collect_errors(self) -> list[str]:
        errs: list[str] = []

        if not self._tech_picker.value():
            errs.append("Select or enter a technician.")
        if self._diam_spin.value() <= 0:
            errs.append("Specimen diameter must be > 0 cm.")
        if self._mano_dist_spin.value() <= 0:
            errs.append("Distance between manometer taps must be > 0 cm.")

        if not self._trial_rows:
            errs.append("At least one trial is required.")
            return errs

        for i, (vol_spin, head_spin, time_spin, temp_spin, _lbl, _w) in enumerate(self._trial_rows, 1):
            if vol_spin.value() <= 0:
                errs.append(f"Trial {i}: volume collected must be > 0 cm³.")
            if head_spin.value() <= 0:
                errs.append(f"Trial {i}: hydraulic head must be > 0 cm.")
            if time_spin.value() <= 0:
                errs.append(f"Trial {i}: collection time must be > 0 s.")
            if temp_spin.value() <= 0:
                errs.append(f"Trial {i}: water temperature must be > 0 °C.")

        return errs

    # ------------------------------------------------------------------ #
    # Edit reason prompts                                                #
    # ------------------------------------------------------------------ #

    def _prompt_edit_reason(self) -> str | None:
        text, ok = QInputDialog.getText(
            self, "Edit reason",
            f"Reason for this edit (min {MIN_EDIT_REASON_LEN} characters):",
        )
        if not ok:
            return None
        text = text.strip()
        if len(text) < MIN_EDIT_REASON_LEN:
            QMessageBox.warning(
                self, "Reason too short",
                f"Please provide at least {MIN_EDIT_REASON_LEN} characters.",
            )
            return None
        return text

    def _prompt_edited_by(self) -> str | None:
        text, ok = QInputDialog.getText(
            self, "Edited by", "Your name (for the audit trail):"
        )
        if not ok:
            return None
        text = text.strip()
        if not text:
            QMessageBox.warning(self, "Name required", "Please enter your name.")
            return None
        return text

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
        result = calc.compute_perm_ch(inputs)

        if self._is_edit:
            reason = self._prompt_edit_reason()
            if reason is None:
                return
            edited_by = self._prompt_edited_by()
            if edited_by is None:
                return
            assert self._existing is not None
            perm_ch_storage.append_edit_snapshot(
                self._existing,
                new_inputs=inputs,
                new_results=result.to_dict(),
                new_technician=self._tech_picker.value(),
                edited_at=_now_iso(),
                edited_by=edited_by,
                reason=reason,
            )
            perm_ch_storage.save_record(
                self._project, self._sample.label, self._existing
            )
            saved_record = self._existing
        else:
            record = perm_ch_storage.build_new_record(
                sample_label=self._sample.label,
                soil_type=self._sample.soil_type,
                inputs=inputs,
                results=result.to_dict(),
                technician=self._tech_picker.value(),
                saved_at=_now_iso(),
            )
            perm_ch_storage.save_record(self._project, self._sample.label, record)
            saved_record = record

        try:
            perm_ch_report.generate_report(self._project, self._sample, saved_record)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(
                self, "Report generation failed",
                "The measurement was saved successfully, but the PDF "
                f"report could not be regenerated:\n\n{e}\n\n"
                "You can retry from the sample's data hub.",
            )

        n = len(result.trials)
        summary = (
            f"Saved {n} trial(s).\n"
            f"Mean k_T  = {result.mean_k_t:.2e} cm/s\n"
            f"Mean k₂₀  = {result.mean_k_20:.2e} cm/s"
        )
        QMessageBox.information(self, "Saved", summary)
        self.accept()
