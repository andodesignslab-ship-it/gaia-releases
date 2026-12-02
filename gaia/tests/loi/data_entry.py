"""
Loss on Ignition — data-entry dialog.

Sections:
  01 SESSION      — technician picker
  02 REPLICATES   — dynamic rows, each with crucible_id / tare / before /
                    after / temp spinboxes and a live per-row LOI (%) label
  03 LIVE SUMMARY — mean LOI and Std Dev, updated on every change
  04 NOTES        — free text (optional)

Edit flow mirrors WHC / pH / SG: reason ≥ 10 chars + edited-by name,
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
from . import calc, storage as loi_storage
from . import report as loi_report
from .protocol import procedure_guidance, DEFAULT_TEMP_C, TEST_CODE, ASTM_REF
from ... import storage as _root_storage


MIN_EDIT_REASON_LEN = 10

# Type alias for a replicate row tuple:
# (crucible_edit, tare_spin, before_spin, after_spin, temp_spin, loi_lbl, row_widget)
_RepRow = tuple[QLineEdit, QDoubleSpinBox, QDoubleSpinBox, QDoubleSpinBox, QDoubleSpinBox, QLabel, QWidget]


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class LOIDataEntryDialog(QDialog):
    """Dialog for Loss on Ignition data entry."""

    def __init__(
        self,
        project: Project,
        sample: Sample,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project  = project
        self._sample   = sample
        self._existing = loi_storage.load_record(project, sample.label)
        self._is_edit  = self._existing is not None

        # List of replicate rows
        self._rep_rows: list[_RepRow] = []

        self.setWindowTitle(
            f"Loss on Ignition — {sample.label}"
            + ("  (edit)" if self._is_edit else "")
        )
        self.setMinimumSize(720, 820)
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

        title = QLabel(f"Loss on Ignition — {self._sample.label}")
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
            "Each row is one replicate. "
            "LOI (%) updates live as you type."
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
        crucible_id: str = "",
        tare_g: float = 0.0,
        before_g: float = 0.0,
        after_g: float = 0.0,
        temp_c: float = DEFAULT_TEMP_C,
    ) -> None:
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

        # Crucible ID line edit
        crucible_edit = QLineEdit()
        crucible_edit.setPlaceholderText("e.g. C-01")
        crucible_edit.setFixedWidth(90)
        crucible_edit.setText(crucible_id)
        row_layout.addLayout(
            self._labeled_field("Crucible ID", "—", crucible_edit)
        )

        # Tare spinbox
        tare_spin = QDoubleSpinBox()
        tare_spin.setDecimals(2)
        tare_spin.setRange(0.0, 500.0)
        tare_spin.setSuffix("  g")
        tare_spin.setSingleStep(0.1)
        tare_spin.setFixedWidth(120)
        tare_spin.setValue(tare_g)
        row_layout.addLayout(
            self._labeled_field("Tare (empty crucible)", "g", tare_spin)
        )

        # Before spinbox
        before_spin = QDoubleSpinBox()
        before_spin.setDecimals(2)
        before_spin.setRange(0.0, 500.0)
        before_spin.setSuffix("  g")
        before_spin.setSingleStep(0.1)
        before_spin.setFixedWidth(120)
        before_spin.setValue(before_g)
        row_layout.addLayout(
            self._labeled_field("Before ignition (crucible + oven-dry soil)", "g", before_spin)
        )

        # After spinbox
        after_spin = QDoubleSpinBox()
        after_spin.setDecimals(2)
        after_spin.setRange(0.0, 500.0)
        after_spin.setSuffix("  g")
        after_spin.setSingleStep(0.1)
        after_spin.setFixedWidth(120)
        after_spin.setValue(after_g)
        row_layout.addLayout(
            self._labeled_field("After ignition (crucible + ash)", "g", after_spin)
        )

        # Temperature spinbox
        temp_spin = QDoubleSpinBox()
        temp_spin.setDecimals(1)
        temp_spin.setRange(1.0, 1200.0)
        temp_spin.setSuffix("  °C")
        temp_spin.setSingleStep(10.0)
        temp_spin.setFixedWidth(110)
        temp_spin.setValue(temp_c)
        row_layout.addLayout(
            self._labeled_field("Ignition temperature", "°C", temp_spin,
                                hint=f"Default {DEFAULT_TEMP_C:.0f} °C (ASTM D2974).")
        )

        # Live LOI label
        loi_lbl = QLabel("LOI: —")
        loi_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 12px; color: #2a4a33;"
        )
        row_layout.addWidget(loi_lbl)

        self._reps_layout.addWidget(row_widget)

        # Build the row tuple and store it
        row_tuple: _RepRow = (
            crucible_edit, tare_spin, before_spin, after_spin, temp_spin,
            loi_lbl, row_widget,
        )
        self._rep_rows.append(row_tuple)

        # Wire signals — capture current row via default arg
        def _changed_spin(_val: float, _row=row_tuple) -> None:
            self._refresh_summary()

        def _changed_text(_text: str, _row=row_tuple) -> None:
            self._refresh_summary()

        tare_spin.valueChanged.connect(_changed_spin)
        before_spin.valueChanged.connect(_changed_spin)
        after_spin.valueChanged.connect(_changed_spin)
        temp_spin.valueChanged.connect(_changed_spin)
        crucible_edit.textChanged.connect(_changed_text)

        # Wire remove button
        def _remove(_checked: bool = False, _row=row_tuple) -> None:
            self._remove_replicate_row(_row)

        remove_btn.clicked.connect(_remove)

        self._update_remove_buttons()
        self._refresh_summary()

    def _remove_replicate_row(self, row: _RepRow) -> None:
        if len(self._rep_rows) <= 1:
            return
        *_, widget = row
        self._rep_rows.remove(row)
        widget.setParent(None)  # type: ignore[call-overload]
        widget.deleteLater()
        # Renumber remaining row labels
        for i, (*_, rw) in enumerate(self._rep_rows):
            lbl = rw.findChild(QLabel)
            if lbl is not None:
                lbl.setText(f"REP {i + 1}")
        self._update_remove_buttons()
        self._refresh_summary()

    def _update_remove_buttons(self) -> None:
        """Disable the Remove button when only one replicate row remains."""
        only_one = len(self._rep_rows) == 1
        for *_, rw in self._rep_rows:
            for btn in rw.findChildren(QPushButton):
                if btn.text() == "Remove":
                    btn.setEnabled(not only_one)

    # ---- Live refresh ------------------------------------------------- #

    def _refresh_summary(self) -> None:
        """Update per-row LOI labels and the session summary label."""
        # Per-row labels
        for _cid_edit, tare_spin, before_spin, after_spin, temp_spin, loi_lbl, _ in self._rep_rows:
            try:
                tare   = tare_spin.value()
                before = before_spin.value()
                after  = after_spin.value()
                temp   = temp_spin.value()
                if (before > tare and after >= tare and after <= before and temp > 0):
                    soil_dry    = before - tare
                    mass_lost   = before - after
                    loi         = mass_lost / soil_dry * 100
                    loi_lbl.setText(f"LOI: {loi:.2f} %")
                else:
                    loi_lbl.setText("LOI: —")
            except Exception:  # noqa: BLE001
                loi_lbl.setText("LOI: —")

        # Session summary
        try:
            inputs = self._collect_inputs()
            result = calc.compute_loi(inputs)
            n = len(result.replicates)
            parts = [f"Mean LOI: {result.mean_loi_pct:.2f} %"]
            if result.std_loi_pct is not None:
                parts.append(f"Std dev:  {result.std_loi_pct:.2f} %")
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
                crucible_id=str(rep.get("crucible_id", "")),
                tare_g=float(rep.get("tare_g", 0.0)),
                before_g=float(rep.get("before_g", 0.0)),
                after_g=float(rep.get("after_g", 0.0)),
                temp_c=float(rep.get("temp_c", DEFAULT_TEMP_C)),
            )

        self._notes_input.setText(inputs.get("notes", ""))

    # ------------------------------------------------------------------ #
    # Validation & inputs assembly                                       #
    # ------------------------------------------------------------------ #

    def _collect_inputs(self) -> dict[str, Any]:
        reps: list[dict[str, Any]] = []
        for cid_edit, tare_spin, before_spin, after_spin, temp_spin, _lbl, _w in self._rep_rows:
            reps.append({
                "crucible_id": cid_edit.text().strip(),
                "tare_g":      round(tare_spin.value(),   2),
                "before_g":    round(before_spin.value(), 2),
                "after_g":     round(after_spin.value(),  2),
                "temp_c":      round(temp_spin.value(),   1),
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

        for i, (cid_edit, tare_spin, before_spin, after_spin, temp_spin, _lbl, _w) in enumerate(self._rep_rows, 1):
            tare   = tare_spin.value()
            before = before_spin.value()
            after  = after_spin.value()
            temp   = temp_spin.value()

            if before <= tare:
                errs.append(
                    f"Replicate {i}: Before ignition ({before:.2f} g) must be "
                    f"greater than tare ({tare:.2f} g)."
                )
            if after < tare:
                errs.append(
                    f"Replicate {i}: After ignition ({after:.2f} g) cannot be "
                    f"less than tare ({tare:.2f} g)."
                )
            if after > before:
                errs.append(
                    f"Replicate {i}: After ignition ({after:.2f} g) cannot exceed "
                    f"Before ignition ({before:.2f} g)."
                )
            if temp <= 0:
                errs.append(f"Replicate {i}: Ignition temperature must be > 0 °C.")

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
        result = calc.compute_loi(inputs)

        if self._is_edit:
            reason = self._prompt_edit_reason()
            if reason is None:
                return
            edited_by = self._prompt_edited_by()
            if edited_by is None:
                return
            assert self._existing is not None
            loi_storage.append_edit_snapshot(
                self._existing,
                new_inputs=inputs,
                new_results=result.to_dict(),
                new_technician=self._tech_picker.value(),
                edited_at=_now_iso(),
                edited_by=edited_by,
                reason=reason,
            )
            loi_storage.save_record(
                self._project, self._sample.label, self._existing
            )
            saved_record = self._existing
        else:
            record = loi_storage.build_new_record(
                sample_label=self._sample.label,
                soil_type=self._sample.soil_type,
                inputs=inputs,
                results=result.to_dict(),
                technician=self._tech_picker.value(),
                saved_at=_now_iso(),
            )
            loi_storage.save_record(self._project, self._sample.label, record)
            saved_record = record

        try:
            loi_report.generate_report(self._project, self._sample, saved_record)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(
                self, "Report generation failed",
                "The measurement was saved successfully, but the PDF "
                f"report could not be regenerated:\n\n{e}\n\n"
                "You can retry from the sample's data hub.",
            )

        QMessageBox.information(self, "Saved", self._format_summary(result))
        self.accept()

    def _format_summary(self, r: "calc.LOIResult") -> str:
        lines: list[str] = []
        for rep in r.replicates:
            cid = f"  [{rep.crucible_id}]" if rep.crucible_id else ""
            lines.append(
                f"Rep {rep.rep_id}{cid}: "
                f"tare {rep.tare_g:.2f} g  "
                f"before {rep.before_g:.2f} g  "
                f"after {rep.after_g:.2f} g  "
                f"→ LOI {rep.loi_pct:.2f} %"
            )
        lines.append("")
        lines.append(f"Mean LOI:  {r.mean_loi_pct:.2f} %")
        if r.std_loi_pct is not None:
            lines.append(f"Std dev:   {r.std_loi_pct:.2f} %")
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
