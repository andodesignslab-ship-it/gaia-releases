"""
Water Holding Capacity — data-entry dialog.

Sections:
  01 SESSION      — technician picker
  02 REPLICATES   — dynamic rows (1–6), each with soil_g / V1 / V2 spinboxes
                    and a live per-row WHC (%) label
  03 LIVE SUMMARY — mean WHC and 60 % WHC, updated on every spinbox change
  04 NOTES        — free text (optional)

Edit flow mirrors pH / SG: reason ≥ 10 chars + edited-by name, snapshot
appended to edit_history before overwriting live fields.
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
from . import calc, storage as whc_storage
from . import report as whc_report
from .protocol import procedure_guidance, DEFAULT_V1_ML, TEST_CODE, ASTM_REF
from ... import storage as _root_storage


MIN_EDIT_REASON_LEN = 10
MAX_REPLICATES = 6


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


# Type alias for a replicate row tuple:
# (soil_spin, v1_spin, v2_spin, whc_lbl, row_widget)
_RepRow = tuple[QDoubleSpinBox, QDoubleSpinBox, QDoubleSpinBox, QLabel, QWidget]


class WHCDataEntryDialog(QDialog):
    """Dialog for Water Holding Capacity data entry."""

    def __init__(
        self,
        project: Project,
        sample: Sample,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._sample  = sample
        self._existing = whc_storage.load_record(project, sample.label)
        self._is_edit  = self._existing is not None

        # List of replicate rows: (soil_spin, v1_spin, v2_spin, whc_lbl, row_widget)
        self._rep_rows: list[_RepRow] = []

        self.setWindowTitle(
            f"Water Holding Capacity — {sample.label}"
            + ("  (edit)" if self._is_edit else "")
        )
        self.setMinimumSize(680, 780)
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
            self._add_replicate_row()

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
        layout.addWidget(self._build_replicates_section())
        layout.addWidget(self._build_summary_section())
        layout.addWidget(self._build_notes_section())

        layout.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        # Bottom action bar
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

        save_label = "Save changes" if self._is_edit else "Calculate & Save"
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

        title = QLabel(f"Water Holding Capacity — {self._sample.label}")
        title.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 22px; color: #1c1a15;"
        )

        meta_parts = [
            f"Project {self._project.name}",
            ASTM_REF,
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

        tech_lbl = QLabel("TECHNICIAN")
        tech_lbl.setStyleSheet(self._small_cap_style())
        self._tech_picker = TechnicianPicker(
            self._project.technicians,
            initial=self._project.person_in_charge,
        )
        body.addWidget(tech_lbl)
        body.addWidget(self._tech_picker)

        return section

    def _build_replicates_section(self) -> QFrame:
        section = self._section_frame("02  ·  REPLICATES")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        hint = QLabel(
            "Each row is one replicate. Add up to 6 replicates. "
            "WHC (%) updates live as you type."
        )
        hint.setStyleSheet(self._hint_style())
        hint.setWordWrap(True)
        body.addWidget(hint)

        # Host widget for dynamic rows
        self._reps_host = QWidget()
        self._reps_layout = QVBoxLayout(self._reps_host)
        self._reps_layout.setContentsMargins(0, 4, 0, 4)
        self._reps_layout.setSpacing(10)
        body.addWidget(self._reps_host)

        add_btn = QPushButton("+ Add replicate")
        add_btn.setObjectName("secondary")
        add_btn.clicked.connect(lambda: self._add_replicate_row())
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

    # ---- Replicate row management ------------------------------------- #

    def _add_replicate_row(
        self,
        soil_g: float = 0.0,
        v1_ml: float = DEFAULT_V1_ML,
        v2_ml: float = 0.0,
    ) -> None:
        if len(self._rep_rows) >= MAX_REPLICATES:
            return

        idx = len(self._rep_rows)

        row_widget = QFrame()
        row_widget.setStyleSheet(
            "QFrame { background-color: #efe8d4; "
            "border: 1px solid #ddd5bb; border-radius: 4px; }"
        )
        row_layout = QVBoxLayout(row_widget)
        row_layout.setContentsMargins(14, 12, 14, 12)
        row_layout.setSpacing(10)

        # Row header: "REP N" + remove button
        header_row = QHBoxLayout()
        rep_lbl = QLabel(f"REP {idx + 1}")
        rep_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 12px; font-weight: 600; letter-spacing: 2px; "
            "color: #1c1a15;"
        )
        remove_btn = QPushButton("Remove")
        remove_btn.setObjectName("secondary")
        remove_btn.setMinimumWidth(90)
        header_row.addWidget(rep_lbl)
        header_row.addStretch()
        header_row.addWidget(remove_btn)
        row_layout.addLayout(header_row)

        # Spinboxes
        soil_spin = QDoubleSpinBox()
        soil_spin.setDecimals(2)
        soil_spin.setRange(0.01, 500.0)
        soil_spin.setSuffix("  g")
        soil_spin.setSingleStep(0.1)
        soil_spin.setValue(soil_g)
        row_layout.addLayout(
            self._labeled_field("Soil mass (oven-dried)", "g", soil_spin)
        )

        v1_spin = QDoubleSpinBox()
        v1_spin.setDecimals(2)
        v1_spin.setRange(0.01, 500.0)
        v1_spin.setSuffix("  mL")
        v1_spin.setSingleStep(1.0)
        v1_spin.setValue(v1_ml)
        row_layout.addLayout(
            self._labeled_field("V1 — water added", "mL", v1_spin,
                                hint=f"Default {DEFAULT_V1_ML:.0f} mL distilled water.")
        )

        v2_spin = QDoubleSpinBox()
        v2_spin.setDecimals(2)
        v2_spin.setRange(0.0, 500.0)
        v2_spin.setSuffix("  mL")
        v2_spin.setSingleStep(0.5)
        v2_spin.setValue(v2_ml)
        row_layout.addLayout(
            self._labeled_field("V2 — water collected (next morning)", "mL", v2_spin)
        )

        # Live WHC label
        whc_lbl = QLabel("WHC: —")
        whc_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 12px; color: #2a4a33;"
        )
        row_layout.addWidget(whc_lbl)

        self._reps_layout.addWidget(row_widget)

        # Build the row tuple and store it
        row_tuple: _RepRow = (soil_spin, v1_spin, v2_spin, whc_lbl, row_widget)
        self._rep_rows.append(row_tuple)

        # Wire signals — capture current index via default arg
        def _changed(_val: float, _row=row_tuple) -> None:
            self._refresh_summary()

        soil_spin.valueChanged.connect(_changed)
        v1_spin.valueChanged.connect(_changed)
        v2_spin.valueChanged.connect(_changed)

        # Wire remove button — capture row_tuple
        def _remove(_checked: bool = False, _row=row_tuple) -> None:
            self._remove_replicate_row(_row)

        remove_btn.clicked.connect(_remove)

        self._update_remove_buttons()
        self._refresh_summary()

    def _remove_replicate_row(self, row: _RepRow) -> None:
        if len(self._rep_rows) <= 1:
            return
        _soil, _v1, _v2, _lbl, widget = row
        self._rep_rows.remove(row)
        widget.setParent(None)  # type: ignore[call-overload]
        widget.deleteLater()
        # Renumber remaining row labels
        for i, (_, _, _, _, rw) in enumerate(self._rep_rows):
            lbl = rw.findChild(QLabel)
            if lbl is not None:
                lbl.setText(f"REP {i + 1}")
        self._update_remove_buttons()
        self._refresh_summary()

    def _update_remove_buttons(self) -> None:
        """Disable the Remove button when only one replicate row remains."""
        only_one = len(self._rep_rows) == 1
        for _, _, _, _, rw in self._rep_rows:
            for btn in rw.findChildren(QPushButton):
                if btn.text() == "Remove":
                    btn.setEnabled(not only_one)

    # ---- Live refresh ------------------------------------------------- #

    def _refresh_summary(self) -> None:
        """Update per-row WHC labels and the session summary label."""
        # Per-row labels
        for i, (soil_spin, v1_spin, v2_spin, whc_lbl, _) in enumerate(self._rep_rows):
            try:
                soil_g = soil_spin.value()
                v1     = v1_spin.value()
                v2     = v2_spin.value()
                if soil_g > 0 and v1 > 0 and v2 >= 0 and v2 <= v1:
                    v_ret  = v1 - v2
                    whc    = v_ret / soil_g * 100
                    whc_60 = whc * 0.6
                    whc_lbl.setText(
                        f"WHC: {whc:.2f} %   ·   60% WHC: {whc_60:.2f} %"
                    )
                else:
                    whc_lbl.setText("WHC: —")
            except Exception:  # noqa: BLE001
                whc_lbl.setText("WHC: —")

        # Session summary
        try:
            inputs = self._collect_inputs()
            result = calc.compute_whc(inputs)
            n = len(result.replicates)
            parts = [
                f"Mean WHC: {result.mean_whc_pct:.2f} %",
                f"60% WHC:  {result.whc_60_pct:.2f} %",
            ]
            if result.std_whc_pct is not None:
                parts.insert(1, f"Std dev:  {result.std_whc_pct:.2f} %")
            if n > 1:
                parts.append(f"({n} replicates)")
            self._summary_lbl.setText("   ·   ".join(parts))
        except Exception:  # noqa: BLE001
            self._summary_lbl.setText("—")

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

        self._tech_picker.set_value(record.get("technician", ""))

        for rep in (inputs.get("replicates") or []):
            self._add_replicate_row(
                soil_g=float(rep.get("soil_g", 0.0)),
                v1_ml=float(rep.get("v1_ml", DEFAULT_V1_ML)),
                v2_ml=float(rep.get("v2_ml", 0.0)),
            )

        self._notes_input.setText(inputs.get("notes", ""))

    # ------------------------------------------------------------------ #
    # Validation & inputs assembly                                       #
    # ------------------------------------------------------------------ #

    def _collect_inputs(self) -> dict[str, Any]:
        reps: list[dict[str, Any]] = []
        for soil_spin, v1_spin, v2_spin, _lbl, _w in self._rep_rows:
            reps.append({
                "soil_g": round(soil_spin.value(), 2),
                "v1_ml":  round(v1_spin.value(), 2),
                "v2_ml":  round(v2_spin.value(), 2),
            })
        return {
            "replicates": reps,
            "notes":      self._notes_input.text().strip(),
        }

    def _collect_errors(self) -> list[str]:
        errs: list[str] = []

        if not self._tech_picker.value():
            errs.append("Select or enter a technician.")

        if not self._rep_rows:
            errs.append("At least one replicate is required.")
            return errs

        for i, (soil_spin, v1_spin, v2_spin, _lbl, _w) in enumerate(self._rep_rows, 1):
            if soil_spin.value() <= 0:
                errs.append(f"Replicate {i}: soil mass must be > 0 g.")
            if v1_spin.value() <= 0:
                errs.append(f"Replicate {i}: V1 must be > 0 mL.")
            if v2_spin.value() > v1_spin.value():
                errs.append(
                    f"Replicate {i}: V2 ({v2_spin.value():.2f} mL) "
                    f"cannot exceed V1 ({v1_spin.value():.2f} mL)."
                )

        return errs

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
        result = calc.compute_whc(inputs)

        if self._is_edit:
            reason = self._prompt_edit_reason()
            if reason is None:
                return
            edited_by = self._prompt_edited_by()
            if edited_by is None:
                return
            assert self._existing is not None
            whc_storage.append_edit_snapshot(
                self._existing,
                new_inputs=inputs,
                new_results=result.to_dict(),
                new_technician=self._tech_picker.value(),
                edited_at=_now_iso(),
                edited_by=edited_by,
                reason=reason,
            )
            whc_storage.save_record(
                self._project, self._sample.label, self._existing
            )
            saved_record = self._existing
        else:
            record = whc_storage.build_new_record(
                sample_label=self._sample.label,
                soil_type=self._sample.soil_type,
                inputs=inputs,
                results=result.to_dict(),
                technician=self._tech_picker.value(),
                saved_at=_now_iso(),
            )
            whc_storage.save_record(self._project, self._sample.label, record)
            saved_record = record

        try:
            whc_report.generate_report(self._project, self._sample, saved_record)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(
                self, "Report generation failed",
                "The measurement was saved successfully, but the PDF "
                f"report could not be regenerated:\n\n{e}\n\n"
                "You can retry from the sample's data hub.",
            )

        QMessageBox.information(self, "Saved", self._format_summary(result))
        self.accept()

    def _format_summary(self, r: "calc.WHCResult") -> str:
        lines: list[str] = []
        for rep in r.replicates:
            lines.append(
                f"Rep {rep.rep_id}: soil {rep.soil_g:.2f} g  "
                f"V1 {rep.v1_ml:.2f} mL  V2 {rep.v2_ml:.2f} mL  "
                f"→ WHC {rep.whc_pct:.2f} %"
            )
        lines.append("")
        lines.append(f"Mean WHC:  {r.mean_whc_pct:.2f} %")
        if r.std_whc_pct is not None:
            lines.append(f"Std dev:   {r.std_whc_pct:.2f} %")
        lines.append(f"60% WHC:   {r.whc_60_pct:.2f} %")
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
