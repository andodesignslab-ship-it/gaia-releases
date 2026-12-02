"""
Permeability — Falling Head — data-entry dialog.

Sections:
  01 SESSION   — technician; specimen geometry: diameter, length, standpipe diameter
  02 TRIALS    — dynamic rows: h1 / h2 / t / temperature per trial + live k
  03 LIVE SUMMARY — mean k_T and k_20, updated on every change
  04 NOTES     — free text (optional)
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
from . import calc, storage as perm_fh_storage
from . import report as perm_fh_report
from .protocol import procedure_guidance, DEFAULT_TEMP_C, TEST_CODE, ASTM_REF
from ... import storage as _root_storage


MIN_EDIT_REASON_LEN = 10

# (h1_spin, h2_spin, time_spin, temp_spin, k_lbl, row_widget)
_TrialRow = tuple[
    QDoubleSpinBox, QDoubleSpinBox, DurationInput, QDoubleSpinBox, QLabel, QWidget
]


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class PermFHDataEntryDialog(QDialog):
    """Dialog for Falling Head Permeability data entry."""

    def __init__(
        self,
        project: Project,
        sample: Sample,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project  = project
        self._sample   = sample
        self._existing = perm_fh_storage.load_record(project, sample.label)
        self._is_edit  = self._existing is not None

        self._trial_rows: list[_TrialRow] = []

        self.setWindowTitle(
            f"Permeability — Falling Head — {sample.label}"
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

        guide_frame = self._section_frame("PROCEDURE  ·  ASTM D5084")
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

        self._tech_picker = TechnicianPicker(self._project.technicians, parent=self)
        body.addWidget(self._tech_picker)

        soil_row = QHBoxLayout()
        soil_row.addWidget(QLabel("Soil type / description:"))
        self._soil_edit = QLineEdit()
        self._soil_edit.setPlaceholderText("e.g. Sandy loam")
        soil_row.addWidget(self._soil_edit, 1)
        body.addLayout(soil_row)

        body.addWidget(self._hsep())

        spec_lbl = QLabel("Specimen geometry")
        spec_lbl.setStyleSheet("font-weight: bold; color: #4a4438;")
        body.addWidget(spec_lbl)

        self._diam_spin = self._geom_spin(
            "Specimen diameter (cm):", 0.01, 30.0, 7.62, 2,
            "Internal diameter of mold/ring", body,
        )
        self._length_spin = self._geom_spin(
            "Specimen length — L (cm):", 0.01, 100.0, 15.0, 2,
            "L used in formula: k = (a·L)/(A·t) · ln(h1/h2)", body,
        )

        body.addWidget(self._hsep())

        pipe_lbl = QLabel("Standpipe geometry")
        pipe_lbl.setStyleSheet("font-weight: bold; color: #4a4438;")
        body.addWidget(pipe_lbl)

        self._standpipe_spin = self._geom_spin(
            "Standpipe internal diameter (cm):", 0.01, 20.0, 1.27, 2,
            "Standpipe area a = pi*d²/4", body,
        )

        for spin in (self._diam_spin, self._length_spin, self._standpipe_spin):
            spin.valueChanged.connect(self._refresh_all_trial_k)
            spin.valueChanged.connect(self._refresh_summary)

        return section

    def _build_trials_section(self) -> QFrame:
        section = self._section_frame("02  ·  TRIALS")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        hdr = QHBoxLayout()
        for col, width in [
            ("Trial", 40), ("h1 (cm)", 110), ("h2 (cm)", 110),
            ("t  (s  or  hh:mm:ss)", DurationInput.PREFERRED_WIDTH), ("T (°C)", 100), ("k_T (cm/s)", 110),
        ]:
            lbl = QLabel(col)
            lbl.setStyleSheet("font-size: 11px; color: #7b6b4a; font-weight: bold;")
            lbl.setFixedWidth(width)
            hdr.addWidget(lbl)
        hdr.addStretch()
        body.addLayout(hdr)

        self._trials_layout = QVBoxLayout()
        self._trials_layout.setSpacing(4)
        body.addLayout(self._trials_layout)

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
            "font-family: 'Courier New', monospace; font-size: 12px; color: #1c1a15;"
        )
        self._summary_lbl.setWordWrap(True)
        body.addWidget(self._summary_lbl)
        return section

    def _build_notes_section(self) -> QFrame:
        section = self._section_frame("04  ·  NOTES  (optional)")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]
        self._notes_edit = QLineEdit()
        self._notes_edit.setPlaceholderText("Optional observations, equipment notes, …")
        body.addWidget(self._notes_edit)
        return section

    # ------------------------------------------------------------------ #
    # Trial rows                                                          #
    # ------------------------------------------------------------------ #

    def _add_trial_row(
        self,
        h1_cm: float = 0.0,
        h2_cm: float = 0.0,
        time_s: float = 0.0,
        temperature_c: float = DEFAULT_TEMP_C,
        time_mode: str | None = None,
    ) -> None:
        n = len(self._trial_rows) + 1
        row_w = QWidget()
        row = QHBoxLayout(row_w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        num_lbl = QLabel(str(n))
        num_lbl.setFixedWidth(40)
        num_lbl.setStyleSheet("color: #7b6b4a; font-weight: bold;")
        row.addWidget(num_lbl)

        def _spin(lo: float, hi: float, val: float, dec: int, w: int) -> QDoubleSpinBox:
            s = QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setDecimals(dec)
            s.setValue(val)
            s.setFixedWidth(w)
            return s

        h1_spin   = _spin(0.01, 500.0,  h1_cm,        2, 110)
        h2_spin   = _spin(0.01, 500.0,  h2_cm,        2, 110)
        time_spin = DurationInput(time_s, minimum=0.0, mode=time_mode)
        time_spin.setFixedWidth(DurationInput.PREFERRED_WIDTH)
        temp_spin = _spin(1.0,  40.0,   temperature_c, 1, 100)

        k_lbl = QLabel("—")
        k_lbl.setFixedWidth(100)
        k_lbl.setStyleSheet("font-family: 'Courier New', monospace; font-size: 11px;")

        for sp in (h1_spin, h2_spin, time_spin, temp_spin):
            row.addWidget(sp)
        row.addWidget(k_lbl)

        rm_btn = QPushButton("Remove")
        rm_btn.setObjectName("secondary")
        rm_btn.setMinimumWidth(90)
        row.addWidget(rm_btn)
        row.addStretch()

        entry: _TrialRow = (h1_spin, h2_spin, time_spin, temp_spin, k_lbl, row_w)
        self._trial_rows.append(entry)
        self._trials_layout.addWidget(row_w)

        rm_btn.clicked.connect(lambda: self._remove_trial_row(entry))

        for sp in (h1_spin, h2_spin, time_spin, temp_spin):
            sp.valueChanged.connect(lambda _v, e=entry: self._update_trial_k(e))
            sp.valueChanged.connect(self._refresh_summary)

        self._update_trial_k(entry)
        self._refresh_summary()

    def _remove_trial_row(self, entry: _TrialRow) -> None:
        if len(self._trial_rows) <= 1:
            QMessageBox.information(self, "Cannot remove", "At least one trial is required.")
            return
        self._trial_rows.remove(entry)
        entry[5].setParent(None)
        self._renumber_trials()
        self._refresh_summary()

    def _renumber_trials(self) -> None:
        for i, (_, _, _, _, _, row_w) in enumerate(self._trial_rows, 1):
            lbl = row_w.layout().itemAt(0).widget()
            if isinstance(lbl, QLabel):
                lbl.setText(str(i))

    def _update_trial_k(self, entry: _TrialRow) -> None:
        import math
        h1_spin, h2_spin, time_spin, temp_spin, k_lbl, _ = entry
        try:
            h1   = h1_spin.value()
            h2   = h2_spin.value()
            time = time_spin.value()
            temp = temp_spin.value()
            d    = self._diam_spin.value()
            L    = self._length_spin.value()
            ds   = self._standpipe_spin.value()
            if h2 >= h1 or time <= 0 or d <= 0 or L <= 0 or ds <= 0:
                k_lbl.setText("—")
                return
            A    = math.pi / 4.0 * d ** 2
            a    = math.pi / 4.0 * ds ** 2
            r_t  = calc.viscosity_ratio(temp)
            k_t  = (a * L) / (A * time) * math.log(h1 / h2)
            k_lbl.setText(f"{k_t * r_t:.2e}")
        except Exception:
            k_lbl.setText("—")

    def _refresh_all_trial_k(self) -> None:
        for entry in self._trial_rows:
            self._update_trial_k(entry)

    def _refresh_summary(self) -> None:
        try:
            inputs = self._collect_inputs()
            result = calc.compute_perm_fh(inputs)
            n = len(result.trials)
            lines = [
                f"Trials: {n}",
                f"Mean k_T  = {result.mean_k_t:.2e} cm/s",
                f"Mean k_20 = {result.mean_k_20:.2e} cm/s",
            ]
            if result.std_k_20 is not None:
                lines.append(f"Std dev k_20 = {result.std_k_20:.2e} cm/s")
            self._summary_lbl.setText("  |  ".join(lines))
        except Exception:
            self._summary_lbl.setText("—  (complete all fields to see live summary)")

    # ------------------------------------------------------------------ #
    # Populate from existing record                                       #
    # ------------------------------------------------------------------ #

    def _populate_from_record(self, record: dict[str, Any]) -> None:
        self._tech_picker.set_value(record.get("technician", ""))
        self._soil_edit.setText(record.get("soil_type", ""))

        spec = record.get("inputs", {}).get("specimen", {})
        self._diam_spin.setValue(float(spec.get("diameter_cm", 7.62)))
        self._length_spin.setValue(float(spec.get("length_cm", 15.0)))
        self._standpipe_spin.setValue(float(spec.get("standpipe_diameter_cm", 1.27)))

        self._notes_edit.setText(record.get("inputs", {}).get("notes", ""))

        for tr in record.get("inputs", {}).get("trials", []):
            self._add_trial_row(
                h1_cm=float(tr.get("h1_cm", 0.0)),
                h2_cm=float(tr.get("h2_cm", 0.0)),
                time_s=float(tr.get("time_s", 0.0)),
                temperature_c=float(tr.get("temperature_c", DEFAULT_TEMP_C)),
                time_mode=tr.get("time_entry_mode"),
            )

    # ------------------------------------------------------------------ #
    # Collect & validate                                                  #
    # ------------------------------------------------------------------ #

    def _collect_inputs(self) -> dict[str, Any]:
        return {
            "specimen": {
                "diameter_cm":           round(self._diam_spin.value(), 2),
                "length_cm":             round(self._length_spin.value(), 2),
                "standpipe_diameter_cm": round(self._standpipe_spin.value(), 2),
            },
            "trials": [
                {
                    "h1_cm":         round(h1.value(), 2),
                    "h2_cm":         round(h2.value(), 2),
                    "time_s":        round(t.value(), 1),
                    "time_entry_mode": t.mode(),
                    "temperature_c": round(temp.value(), 1),
                }
                for h1, h2, t, temp, _, _ in self._trial_rows
            ],
            "notes": self._notes_edit.text().strip(),
        }

    def _collect_errors(self) -> list[str]:
        errs: list[str] = []
        if not self._tech_picker.value().strip():
            errs.append("Technician name is required.")
        try:
            inputs = self._collect_inputs()
            calc.compute_perm_fh(inputs)
        except ValueError as e:
            errs.append(str(e))
        return errs

    # ------------------------------------------------------------------ #
    # Save                                                               #
    # ------------------------------------------------------------------ #

    def _on_save(self) -> None:
        errors = self._collect_errors()
        if errors:
            QMessageBox.warning(
                self, "Cannot save",
                "Please fix the following before saving:\n\n" + "\n".join(f"• {e}" for e in errors),
            )
            return

        inputs = self._collect_inputs()
        result = calc.compute_perm_fh(inputs)

        if self._is_edit:
            assert self._existing is not None
            reason, ok = QInputDialog.getText(
                self, "Edit reason",
                "Reason for edit (min 10 characters):",
            )
            if not ok:
                return
            if len(reason.strip()) < MIN_EDIT_REASON_LEN:
                QMessageBox.warning(self, "Reason too short",
                                    f"Please provide at least {MIN_EDIT_REASON_LEN} characters.")
                return
            edited_by, ok2 = QInputDialog.getText(
                self, "Edited by", "Name of person making this edit:",
            )
            if not ok2 or not edited_by.strip():
                return
            perm_fh_storage.append_edit_snapshot(
                self._existing,
                new_inputs=inputs,
                new_results=result.to_dict(),
                new_technician=self._tech_picker.value(),
                edited_at=_now_iso(),
                edited_by=edited_by.strip(),
                reason=reason.strip(),
            )
            perm_fh_storage.save_record(
                self._project, self._sample.label, self._existing
            )
            saved_record = self._existing
        else:
            record = perm_fh_storage.build_new_record(
                sample_label=self._sample.label,
                soil_type=self._soil_edit.text().strip(),
                inputs=inputs,
                results=result.to_dict(),
                technician=self._tech_picker.value(),
                saved_at=_now_iso(),
            )
            perm_fh_storage.save_record(self._project, self._sample.label, record)
            saved_record = record

        try:
            perm_fh_report.generate_report(self._project, self._sample, saved_record)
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
            f"Mean k_20 = {result.mean_k_20:.2e} cm/s"
        )
        QMessageBox.information(self, "Saved", summary)
        self.accept()

    # ------------------------------------------------------------------ #
    # Helpers                                                             #
    # ------------------------------------------------------------------ #

    def _section_frame(self, title: str) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #faf8f5; border: 1px solid #ddd5bb; }"
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        hdr = QLabel(title)
        hdr.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 13px; "
            "font-weight: bold; color: #7b6b4a; border: none;"
        )
        layout.addWidget(hdr)
        return frame

    def _hsep(self) -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("border: none; border-top: 1px solid #ddd5bb;")
        return line

    def _geom_spin(
        self,
        label: str,
        lo: float,
        hi: float,
        default: float,
        decimals: int,
        hint: str,
        parent_layout: QVBoxLayout,
    ) -> QDoubleSpinBox:
        row = QHBoxLayout()
        lbl = QLabel(label)
        lbl.setFixedWidth(260)
        spin = QDoubleSpinBox()
        spin.setRange(lo, hi)
        spin.setDecimals(decimals)
        spin.setValue(default)
        spin.setFixedWidth(100)
        hint_lbl = QLabel(hint)
        hint_lbl.setStyleSheet("font-size: 11px; color: #9a8f7a;")
        row.addWidget(lbl)
        row.addWidget(spin)
        row.addWidget(hint_lbl)
        row.addStretch()
        parent_layout.addLayout(row)
        return spin
