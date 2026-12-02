"""
Sieve Analysis (ASTM D422) — data-entry dialog.

Sections:
  01 SESSION     — technician, sieve set, material source
  02 SAMPLE DATA — dry mass, linked hydrometer record
  03 SIEVE DATA  — mass retained per sieve + pan
  04 CHART       — live PSD curve
  05 NOTES
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QDialog, QDoubleSpinBox, QFrame,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox,
    QPushButton, QRadioButton, QScrollArea, QVBoxLayout, QWidget,
)

from ...models import Project, Sample
from ...ui.psd_chart import PSDCanvas
from ...ui.technician_picker import TechnicianPicker
from ..hydrometer import storage as hyd_storage
from . import calc, storage as sieve_storage
from .calc import _interpolate_pct_at_D, _scale_hydro_to_sieve
from .storage import clear_draft, load_draft, save_draft
from .protocol import (
    MATERIAL_SOURCE_LABELS, NO200_MM, SIEVE_SET_KIND,
    SOURCE_STANDALONE, SOURCE_WASHED_HYDRO, SOURCE_SEPARATE,
    procedure_guidance,
)


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


# ASTM sieve number labels by opening (mm)
_SIEVE_NO: list[tuple[float, str]] = [
    (75.0, "3 in"), (63.0, "2.5 in"), (50.0, "2 in"), (37.5, "1.5 in"),
    (25.0, "1 in"), (19.0, "3/4 in"), (12.5, "1/2 in"), (9.5, "3/8 in"),
    (6.35, "1/4 in"), (4.75, "No. 4"), (2.36, "No. 8"), (2.00, "No. 10"),
    (1.18, "No. 16"), (0.85, "No. 20"), (0.60, "No. 30"), (0.425, "No. 40"),
    (0.30, "No. 50"), (0.25, "No. 60"), (0.18, "No. 80"), (0.15, "No. 100"),
    (0.106, "No. 140"), (0.075, "No. 200"),
]


def _opening_to_sieve_no(opening_mm: float) -> str:
    for d, label in _SIEVE_NO:
        if abs(opening_mm - d) < d * 0.03:
            return label
    return ""


class SieveDataEntryDialog(QDialog):
    """Modal dialog for sieve analysis data entry and editing."""

    def __init__(
        self,
        project: Project,
        sample: Sample,
        existing: dict[str, Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._sample = sample
        self._existing = existing
        self._is_edit = existing is not None
        self._sieve_rows: list[tuple[float, QDoubleSpinBox]] = []
        self._hydro_record: dict[str, Any] | None = None
        self._saved = False

        self.setWindowTitle(
            f"Sieve Analysis — {sample.label}"
            + (" (edit)" if self._is_edit else "")
        )
        self.setWindowFlags(
            Qt.Window
            | Qt.WindowTitleHint
            | Qt.WindowCloseButtonHint
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
        )
        self.setMinimumWidth(720)
        self.resize(780, 800)
        self._build_ui()

        if self._is_edit:
            self._populate_from_record(existing)  # type: ignore[arg-type]
        else:
            self._on_sieve_combo_changed()
            self._on_source_changed()
            self._restore_draft()

    # ------------------------------------------------------------------ #
    # Layout                                                               #
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(18)

        lay.addWidget(self._build_header())
        lay.addWidget(self._build_guidance())
        lay.addWidget(self._build_session_section())
        lay.addWidget(self._build_sample_section())
        lay.addWidget(self._build_sieve_data_section())
        lay.addWidget(self._build_chart_section())
        lay.addWidget(self._build_notes_section())
        lay.addStretch()

        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        bar = QFrame()
        bar.setStyleSheet(
            "QFrame { background-color: #e6dec6; border-top: 1px solid #c9c0a6; }"
        )
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(24, 12, 24, 12)
        bl.setSpacing(10)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(self.reject)
        save_btn = QPushButton("Save changes" if self._is_edit else "Calculate & Save")
        save_btn.clicked.connect(self._on_save)
        bl.addStretch()
        bl.addWidget(cancel)
        bl.addWidget(save_btn)
        outer.addWidget(bar)

    def _build_header(self) -> QWidget:
        head = QFrame()
        lay = QVBoxLayout(head)
        lay.setContentsMargins(0, 0, 0, 4)
        lay.setSpacing(4)
        t = QLabel(f"Sieve Analysis — {self._sample.label}")
        t.setStyleSheet("font-size: 18px; font-weight: 600; color: #3a3028;")
        s = QLabel(f"Project {self._project.code}  ·  {self._project.name}  ·  ASTM D422")
        s.setStyleSheet("font-size: 11px; color: #7a6f5e;")
        lay.addWidget(t)
        lay.addWidget(s)
        return head

    def _build_guidance(self) -> QFrame:
        f = self._section_frame("PROCEDURE GUIDANCE")
        body: QVBoxLayout = f.layout()  # type: ignore[assignment]
        for line in procedure_guidance():
            lbl = QLabel(line)
            lbl.setStyleSheet(
                "font-size: 10px; color: #6a5f4e; font-family: monospace; border: none;"
            )
            lbl.setWordWrap(True)
            body.addWidget(lbl)
        return f

    def _build_session_section(self) -> QFrame:
        f = self._section_frame("01  ·  SESSION")
        body: QVBoxLayout = f.layout()  # type: ignore[assignment]

        body.addWidget(self._cap("TECHNICIAN"))
        self._tech_picker = TechnicianPicker(
            self._project.technicians,
            initial=self._project.person_in_charge,
        )
        body.addWidget(self._tech_picker)

        body.addWidget(self._cap("SIEVE SET"))
        self._sieve_combo = QComboBox()
        for eq in self._project.equipment:
            if eq.kind == SIEVE_SET_KIND:
                self._sieve_combo.addItem(eq.label, userData=eq.id)
        if self._sieve_combo.count() == 0:
            self._sieve_combo.addItem("— no sieve sets registered —", userData=None)
        self._sieve_combo.currentIndexChanged.connect(self._on_sieve_combo_changed)
        body.addWidget(self._sieve_combo)

        body.addWidget(self._cap("MATERIAL SOURCE"))
        self._source_group = QButtonGroup(self)
        _RB_STYLE = """
            QRadioButton {
                font-size: 12px;
                color: #4a3f2e;
                spacing: 8px;
                padding: 4px 6px;
                border-radius: 4px;
            }
            QRadioButton:checked {
                font-weight: 700;
                color: #faf8f5;
                background-color: #7b6b4a;
            }
            QRadioButton::indicator {
                width: 15px;
                height: 15px;
                border: 2px solid #9a8a6e;
                border-radius: 8px;
                background-color: #faf8f5;
            }
            QRadioButton::indicator:checked {
                background-color: #faf8f5;
                border-color: #faf8f5;
            }
        """
        for idx, (src_id, src_lbl) in enumerate(MATERIAL_SOURCE_LABELS.items()):
            rb = QRadioButton(src_lbl)
            rb.setProperty("source_id", src_id)
            rb.setStyleSheet(_RB_STYLE)
            self._source_group.addButton(rb, idx)
            body.addWidget(rb)
            if idx == 0:
                rb.setChecked(True)
        self._source_group.buttonClicked.connect(self._on_source_changed)
        return f

    def _build_sample_section(self) -> QFrame:
        f = self._section_frame("02  ·  SAMPLE DATA")
        body: QVBoxLayout = f.layout()  # type: ignore[assignment]

        body.addWidget(self._cap("SPECIMEN DRY MASS (Md)"))
        md_row = QHBoxLayout()
        self._md_spin = QDoubleSpinBox()
        self._md_spin.setDecimals(2)
        self._md_spin.setRange(0.01, 5000.0)
        self._md_spin.setValue(50.0)
        self._md_spin.setSuffix("  g")
        self._md_spin.setSingleStep(0.1)
        self._md_spin.setFixedWidth(160)
        self._md_spin.valueChanged.connect(self._refresh_chart)
        md_row.addWidget(self._md_spin)
        md_row.addStretch()
        body.addLayout(md_row)

        # Hydrometer link (hidden when standalone)
        self._hydro_link_frame = QFrame()
        self._hydro_link_frame.setStyleSheet("QFrame { border: none; }")
        hlay = QVBoxLayout(self._hydro_link_frame)
        hlay.setContentsMargins(0, 4, 0, 0)
        hlay.setSpacing(4)
        hlay.addWidget(self._cap("LINKED HYDROMETER RECORD"))
        self._hydro_combo = QComboBox()
        self._hydro_combo.addItem("— none —", userData=None)
        hydro_rec = hyd_storage.load_record(self._project, self._sample.label)
        if hydro_rec:
            saved = hydro_rec.get("saved_at", "")[:10]
            tech = hydro_rec.get("technician", "")
            h_type = hydro_rec.get("results", {}).get("hydrometer_type", "")
            self._hydro_combo.addItem(
                f"{h_type}  ·  {saved}  ·  {tech}",
                userData=hydro_rec.get("record_id"),
            )
            self._hydro_combo.setCurrentIndex(1)
            self._hydro_record = hydro_rec
            self._md_spin.setValue(float(hydro_rec.get("inputs", {}).get("Md_g", 50.0)))
        self._hydro_combo.currentIndexChanged.connect(self._on_hydro_combo_changed)
        hlay.addWidget(self._hydro_combo)
        note = QLabel(
            "When linked, hydrometer points extend the PSD curve into the fine fraction (<0.075 mm)."
        )
        note.setStyleSheet("font-size: 10px; color: #7a6f5e; border: none;")
        note.setWordWrap(True)
        hlay.addWidget(note)
        body.addWidget(self._hydro_link_frame)
        return f

    def _build_sieve_data_section(self) -> QFrame:
        f = self._section_frame("03  ·  SIEVE DATA — cumulative mass retained")
        body: QVBoxLayout = f.layout()  # type: ignore[assignment]

        # Column headers
        hdr = QHBoxLayout()
        for txt, w in [("Opening", 100), ("No.", 70), ("", 110), ("Cum. retained", 140)]:
            lbl = QLabel(txt)
            lbl.setFixedWidth(w)
            lbl.setStyleSheet(
                "font-size: 9px; font-weight: 700; letter-spacing: 1px; "
                "color: #9a8a6e; border: none;"
            )
            hdr.addWidget(lbl)
        hdr.addStretch()
        body.addLayout(hdr)

        self._sieve_rows_container = QVBoxLayout()
        self._sieve_rows_container.setSpacing(3)
        body.addLayout(self._sieve_rows_container)

        # Pan row
        pan_row = QHBoxLayout()
        pl = QLabel("Pan  (< smallest sieve)")
        pl.setFixedWidth(290)
        pl.setStyleSheet("font-size: 11px; color: #4a3f2e; font-weight: 600; border: none;")
        self._pan_spin = QDoubleSpinBox()
        self._pan_spin.setDecimals(2)
        self._pan_spin.setRange(0.0, 5000.0)
        self._pan_spin.setValue(0.0)
        self._pan_spin.setSuffix("  g")
        self._pan_spin.setFixedWidth(140)
        self._pan_spin.valueChanged.connect(self._refresh_chart)
        pan_row.addWidget(pl)
        pan_row.addWidget(self._pan_spin)
        pan_row.addStretch()
        body.addLayout(pan_row)
        return f

    def _build_chart_section(self) -> QFrame:
        f = self._section_frame("04  ·  GRAIN-SIZE DISTRIBUTION CURVE")
        body: QVBoxLayout = f.layout()  # type: ignore[assignment]
        self._psd_canvas = PSDCanvas()
        body.addWidget(self._psd_canvas)
        return f

    def _build_notes_section(self) -> QFrame:
        f = self._section_frame("05  ·  NOTES  (optional)")
        body: QVBoxLayout = f.layout()  # type: ignore[assignment]
        self._notes_input = QLineEdit()
        self._notes_input.setPlaceholderText(
            "Observations, anomalies, deviations from protocol."
        )
        body.addWidget(self._notes_input)
        return f

    # ------------------------------------------------------------------ #
    # Helpers                                                              #
    # ------------------------------------------------------------------ #

    def _section_frame(self, title: str) -> QFrame:
        f = QFrame()
        f.setStyleSheet(
            "QFrame { background: #f5f0e8; border-radius: 6px; border: 1px solid #d8cfb8; }"
        )
        lay = QVBoxLayout(f)
        lay.setContentsMargins(16, 12, 16, 14)
        lay.setSpacing(8)
        lbl = QLabel(title)
        lbl.setStyleSheet(
            "font-size: 10px; font-weight: 700; letter-spacing: 1px; "
            "color: #8a7a5e; border: none;"
        )
        lay.addWidget(lbl)
        return f

    def _cap(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            "font-size: 9px; font-weight: 700; letter-spacing: 1px; color: #9a8a6e;"
        )
        return lbl

    def _current_source(self) -> str:
        btn = self._source_group.checkedButton()
        return btn.property("source_id") if btn else SOURCE_STANDALONE

    # ------------------------------------------------------------------ #
    # Sieve rows                                                          #
    # ------------------------------------------------------------------ #

    def _clear_sieve_rows(self) -> None:
        self._sieve_rows.clear()
        while self._sieve_rows_container.count():
            item = self._sieve_rows_container.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _add_sieve_row(self, opening_mm: float, retained_g: float = 0.0) -> None:
        row_w = QWidget()
        row_w.setStyleSheet("QWidget { background: transparent; border: none; }")
        rl = QHBoxLayout(row_w)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)

        d_lbl = QLabel(
            f"{opening_mm:.1f} mm" if opening_mm >= 1.0 else f"{opening_mm:.3f} mm"
        )
        d_lbl.setFixedWidth(100)
        d_lbl.setStyleSheet("font-size: 11px; color: #4a3f2e; font-weight: 600;")

        no_lbl = QLabel(_opening_to_sieve_no(opening_mm))
        no_lbl.setFixedWidth(70)
        no_lbl.setStyleSheet("font-size: 10px; color: #8a7a5e;")

        ret_lbl = QLabel("cum.:")
        ret_lbl.setFixedWidth(60)
        ret_lbl.setStyleSheet("font-size: 10px; color: #6a5f4e;")

        spin = QDoubleSpinBox()
        spin.setDecimals(2)
        spin.setRange(0.0, 5000.0)
        spin.setValue(retained_g)
        spin.setSuffix("  g")
        spin.setFixedWidth(140)
        spin.valueChanged.connect(self._refresh_chart)

        rl.addWidget(d_lbl)
        rl.addWidget(no_lbl)
        rl.addWidget(ret_lbl)
        rl.addWidget(spin)
        rl.addStretch()

        self._sieve_rows_container.addWidget(row_w)
        self._sieve_rows.append((opening_mm, spin))

    # ------------------------------------------------------------------ #
    # Slots                                                               #
    # ------------------------------------------------------------------ #

    def _on_sieve_combo_changed(self) -> None:
        eq_id = self._sieve_combo.currentData()
        self._clear_sieve_rows()
        if not eq_id:
            return
        eq = next((e for e in self._project.equipment if e.id == eq_id), None)
        if eq is None:
            return
        openings: list[float] = (eq.specs or {}).get("openings_mm") or []
        for op in sorted(openings, reverse=True):
            self._add_sieve_row(float(op))
        self._refresh_chart()

    def _on_source_changed(self) -> None:
        src = self._current_source()
        self._hydro_link_frame.setVisible(src != SOURCE_STANDALONE)
        if src == SOURCE_WASHED_HYDRO:
            self._sync_md_from_hydro()
        self._refresh_chart()

    def _sync_md_from_hydro(self) -> None:
        """Copy Md_g from the linked hydrometer record into the dry-mass spin box."""
        if not self._hydro_record:
            return
        md = self._hydro_record.get("inputs", {}).get("Md_g")
        if md is not None and float(md) > 0:
            self._md_spin.setValue(float(md))

    def _on_hydro_combo_changed(self) -> None:
        if self._hydro_combo.currentData() is None:
            self._hydro_record = None
        else:
            self._hydro_record = hyd_storage.load_record(
                self._project, self._sample.label
            )
        if self._current_source() == SOURCE_WASHED_HYDRO:
            self._sync_md_from_hydro()
        self._refresh_chart()

    # ------------------------------------------------------------------ #
    # Cumulative → individual conversion                                   #
    # ------------------------------------------------------------------ #

    def _cum_to_individual(self) -> list[dict]:
        """Convert cumulative spinbox values (coarse→fine order) to individual retained per sieve."""
        result = []
        prev = 0.0
        for op, sp in self._sieve_rows:
            ind = max(0.0, sp.value() - prev)
            result.append({"opening_mm": op, "mass_retained_g": round(ind, 2)})
            prev = sp.value()
        return result

    # ------------------------------------------------------------------ #
    # Live chart                                                           #
    # ------------------------------------------------------------------ #

    def _refresh_chart(self) -> None:
        sDs, sNs = self._live_sieve_curve()
        hDs, hNs = self._live_hydro_curve(sDs, sNs)
        self._psd_canvas.refresh(
            hydro_Ds=hDs or None,
            hydro_Ns=hNs or None,
            sieve_Ds=sDs or None,
            sieve_Ns=sNs or None,
        )

    def _live_sieve_curve(self) -> tuple[list[float], list[float]]:
        if not self._sieve_rows or self._md_spin.value() <= 0:
            return [], []
        try:
            result = calc.compute_sieve(
                {
                    "Md_g": self._md_spin.value(),
                    "sieves": self._cum_to_individual(),
                    "pan_g": self._pan_spin.value(),
                    "material_source": self._current_source(),
                }
            )
            return [r.opening_mm for r in result.rows], [r.pct_passing for r in result.rows]
        except Exception:
            return [], []

    def _live_hydro_curve(
        self, sDs: list[float], sNs: list[float]
    ) -> tuple[list[float], list[float]]:
        if self._current_source() == SOURCE_STANDALONE or not self._hydro_record:
            return [], []
        readings = self._hydro_record.get("results", {}).get("readings") or []
        if not readings:
            return [], []
        pct_no200 = _interpolate_pct_at_D(sDs, sNs, NO200_MM) if sDs else None
        hDs, hNs = _scale_hydro_to_sieve(readings, pct_no200, self._current_source())
        return hDs, hNs

    # ------------------------------------------------------------------ #
    # Validation                                                          #
    # ------------------------------------------------------------------ #

    def _collect_errors(self) -> list[str]:
        errs: list[str] = []
        if not self._tech_picker.value():
            errs.append("Select or enter a technician.")
        if not self._sieve_combo.currentData():
            errs.append("Select a sieve set from the equipment registry.")
        if self._md_spin.value() <= 0:
            errs.append("Specimen dry mass must be > 0.")
        if not self._sieve_rows:
            errs.append("No sieves loaded — select a sieve set with registered openings.")
        has_data = any(sp.value() > 0 for _, sp in self._sieve_rows) or self._pan_spin.value() > 0
        if not has_data:
            errs.append("Enter at least one non-zero cumulative mass retained or pan mass.")
        return errs

    # ------------------------------------------------------------------ #
    # Collect inputs                                                       #
    # ------------------------------------------------------------------ #

    def _collect_inputs(self) -> dict[str, Any]:
        src = self._current_source()
        linked: str | None = (
            self._hydro_record.get("record_id")
            if src != SOURCE_STANDALONE and self._hydro_record
            else None
        )
        return {
            "Md_g":                        round(self._md_spin.value(), 2),
            "material_source":             src,
            "linked_hydrometer_record_id": linked,
            "sieves": self._cum_to_individual(),
            "pan_g":  round(self._pan_spin.value(), 2),
            "notes":  self._notes_input.text().strip(),
        }

    def _hydro_readings_for_calc(self) -> list[dict[str, Any]] | None:
        src = self._current_source()
        if src == SOURCE_STANDALONE or not self._hydro_record:
            return None
        return self._hydro_record.get("results", {}).get("readings") or None

    # ------------------------------------------------------------------ #
    # Save                                                                #
    # ------------------------------------------------------------------ #

    def _on_save(self) -> None:
        errors = self._collect_errors()
        if errors:
            QMessageBox.warning(
                self, "Check your entries",
                "Please address the following:\n\n  •  " + "\n  •  ".join(errors),
            )
            return

        inputs = self._collect_inputs()
        try:
            result = calc.compute_sieve(inputs, hydro_readings=self._hydro_readings_for_calc())
        except Exception as exc:
            QMessageBox.critical(self, "Calculation error", f"Computation failed:\n\n{exc}")
            return

        eq_id = self._sieve_combo.currentData() or ""

        if self._is_edit:
            reason, ok = QInputDialog.getMultiLineText(
                self, "Reason for edit", "Enter a short reason for this change:"
            )
            if not ok or not reason.strip():
                QMessageBox.information(self, "Edit cancelled", "A reason is required.")
                return
            edited_by, ok2 = QInputDialog.getText(self, "Edited by", "Your name:")
            if not ok2:
                return
            assert self._existing is not None
            sieve_storage.append_edit_snapshot(
                self._existing,
                new_inputs=inputs,
                new_results=result.to_dict(),
                new_technician=self._tech_picker.value(),
                edited_at=_now_iso(),
                edited_by=edited_by.strip(),
                reason=reason.strip(),
                new_sieve_set_equipment_id=eq_id,
            )
            sieve_storage.save_record(self._project, self._sample.label, self._existing)
        else:
            record = sieve_storage.build_new_record(
                sample_label=self._sample.label,
                soil_type=self._sample.soil_type,
                inputs=inputs,
                results=result.to_dict(),
                technician=self._tech_picker.value(),
                saved_at=_now_iso(),
                sieve_set_equipment_id=eq_id,
            )
            sieve_storage.save_record(self._project, self._sample.label, record)

        # Immediate chart update with confirmed results
        sDs = [r.opening_mm for r in result.rows]
        sNs = [r.pct_passing for r in result.rows]
        if result.combined_Ds:
            # Show combined curve: sieve points keep their series; hydro scaled
            hDs = result.combined_Ds[len(sDs):]
            hNs = result.combined_Ns[len(sNs):]  # type: ignore[index]
            self._psd_canvas.refresh_now(sieve_Ds=sDs, sieve_Ns=sNs,
                                         hydro_Ds=hDs, hydro_Ns=hNs)
        else:
            self._psd_canvas.refresh_now(sieve_Ds=sDs, sieve_Ns=sNs)

        self._saved = True
        clear_draft(self._project, self._sample.label)
        QMessageBox.information(self, "Saved", self._format_summary(result))
        self.accept()

    def _format_summary(self, r: calc.SieveResult) -> str:
        lines = [
            f"Dry mass: {r.Md_g:.2f} g   Recovery: {r.recovery_pct:.1f}%",
            f"Sieves: {len(r.rows)}   Pan: {r.pan_g:.2f} g",
        ]
        if r.D10 or r.D30 or r.D60:
            lines.append("")
            if r.D10:
                lines.append(f"D10 = {r.D10} mm")
            if r.D30:
                lines.append(f"D30 = {r.D30} mm")
            if r.D60:
                lines.append(f"D60 = {r.D60} mm")
        if r.Cu:
            lines.append(f"Cu = {r.Cu}   Cc = {r.Cc}")
        return "\n".join(lines)

    # ------------------------------------------------------------------ #
    # Draft auto-save / restore                                          #
    # ------------------------------------------------------------------ #

    def _maybe_save_draft(self) -> None:
        if self._is_edit or self._saved:
            return
        has_data = (
            any(sp.value() > 0 for _, sp in self._sieve_rows)
            or self._pan_spin.value() > 0
        )
        if has_data:
            save_draft(self._project, self._sample.label, self._build_draft_state())

    def reject(self) -> None:
        self._maybe_save_draft()
        super().reject()

    def closeEvent(self, event: Any) -> None:
        self._maybe_save_draft()
        event.accept()

    def _build_draft_state(self) -> dict[str, Any]:
        return {
            "material_source": self._current_source(),
            "md_g":   self._md_spin.value(),
            "pan_g":  self._pan_spin.value(),
            "sieves": [
                {"opening_mm": op, "cum_retained_g": sp.value()}
                for op, sp in self._sieve_rows
            ],
            "notes": self._notes_input.text().strip(),
        }

    def _restore_draft(self) -> None:
        draft = load_draft(self._project, self._sample.label)
        if not draft:
            return
        btn = QMessageBox.question(
            self, "Draft found",
            "Unsaved sieve data from a previous session was found.\n\nRestore it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Discard,
            QMessageBox.StandardButton.Yes,
        )
        if btn != QMessageBox.StandardButton.Yes:
            clear_draft(self._project, self._sample.label)
            return
        src = draft.get("material_source", SOURCE_STANDALONE)
        for rb in self._source_group.buttons():
            if rb.property("source_id") == src:
                rb.setChecked(True)
                break
        self._on_source_changed()
        if (md := draft.get("md_g")) is not None:
            self._md_spin.setValue(float(md))
        if (pan := draft.get("pan_g")) is not None:
            self._pan_spin.setValue(float(pan))
        for sd in draft.get("sieves") or []:
            op = float(sd["opening_mm"])
            for (row_op, spin) in self._sieve_rows:
                if abs(row_op - op) < 0.001:
                    spin.setValue(float(sd.get("cum_retained_g", 0.0)))
                    break
        if notes := draft.get("notes"):
            self._notes_input.setText(notes)
        self._refresh_chart()

    # ------------------------------------------------------------------ #
    # Populate from record (edit mode)                                    #
    # ------------------------------------------------------------------ #

    def _populate_from_record(self, record: dict[str, Any]) -> None:
        inputs = record.get("inputs", {})

        if tech := record.get("technician"):
            self._tech_picker.set_value(tech)

        eq_id = record.get("sieve_set_equipment_id")
        if eq_id:
            for i in range(self._sieve_combo.count()):
                if self._sieve_combo.itemData(i) == eq_id:
                    self._sieve_combo.setCurrentIndex(i)
                    break

        src = inputs.get("material_source", SOURCE_STANDALONE)
        for btn in self._source_group.buttons():
            if btn.property("source_id") == src:
                btn.setChecked(True)
                break
        self._on_source_changed()

        if md := inputs.get("Md_g"):
            self._md_spin.setValue(float(md))

        saved_sieves = {
            s["opening_mm"]: s["mass_retained_g"]
            for s in (inputs.get("sieves") or [])
        }
        running_cum = 0.0
        for opening, spin in self._sieve_rows:
            ind = float(saved_sieves.get(opening, 0.0))
            running_cum += ind
            spin.setValue(round(running_cum, 2))

        if pan := inputs.get("pan_g"):
            self._pan_spin.setValue(float(pan))

        if notes := inputs.get("notes"):
            self._notes_input.setText(notes)

        self._refresh_chart()
