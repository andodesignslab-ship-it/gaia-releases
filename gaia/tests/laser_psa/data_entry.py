"""
Laser PSA (Laser Refractometry) — data-entry dialog.

Flow:
  01 SESSION    — technician
  02 DATA FILES — browse + load one or more instrument CSVs; auto-recalculate on change
  03 RESULTS    — D-values table, USDA fractions, Cu/Cc/sorting (read-only, auto-filled)
  04 HYDRAULIC  — porosity + k estimates (shown only when Density + SG records exist)
  05 NOTES      — free text

Multiple files for the same sample are averaged channel-by-channel before calculation.
Edit-with-audit: second save requires >= 10-char reason and edited-by name.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ...models import Project, Sample
from ...ui.technician_picker import TechnicianPicker
from . import calc as _calc, storage as _storage
from .calc import parse_csv

MIN_EDIT_REASON_LEN = 10


class LaserPSADataEntryDialog(QDialog):
    """Modal dialog for entering / editing a Laser PSA record."""

    def __init__(
        self,
        project: Project,
        sample: Sample,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._sample = sample
        self._is_edit = False
        self._loaded_files: list[dict[str, Any]] = []   # [{filename, content}, ...]
        self._last_result: _calc.LaserPSACalcResult | None = None

        # Cross-test pull
        self._rho_d: float | None = None
        self._gs: float | None = None
        self._density_pulled = False
        self._sg_pulled = False
        self._pull_cross_test_data()
        self._gs_spinbox: QDoubleSpinBox | None = None

        self.setWindowTitle(f"Laser PSA — {sample.label}")
        self.setMinimumSize(740, 820)
        self.setWindowModality(Qt.WindowModal)

        self._build_ui()

        existing = _storage.load_record(project, sample.label)
        if existing:
            self._is_edit = True
            self._populate_from_record(existing)

    # ------------------------------------------------------------------ #
    # Cross-pull                                                         #
    # ------------------------------------------------------------------ #

    def _pull_cross_test_data(self) -> None:
        try:
            from ..density import storage as density_storage
            rec = density_storage.load_record(self._project, self._sample.label)
            if rec:
                self._rho_d = rec.get("results", {}).get("dry_bulk_density_g_cm3")
                self._density_pulled = True
        except Exception:
            pass
        try:
            from ..specific_gravity import storage as sg_storage
            rec = sg_storage.load_record(self._project, self._sample.label)
            if rec:
                self._gs = rec.get("results", {}).get("gs_at_20c_reported")
                self._sg_pulled = True
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # UI                                                                 #
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 16)
        outer.setSpacing(14)

        eyebrow = QLabel(f"§ LASER-PSA · {self._project.code}")
        eyebrow.setObjectName("eyebrow")
        title = QLabel(f"{self._sample.label} — particle size data entry")
        title.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 22px; color: #1c1a15;"
        )
        outer.addWidget(eyebrow)
        outer.addWidget(title)

        if self._is_edit:
            warn = QLabel("EDIT MODE — saving will append an audit entry.")
            warn.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; "
                "color: #a24518; font-style: italic;"
            )
            outer.addWidget(warn)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body_widget = QWidget()
        body = QVBoxLayout(body_widget)
        body.setSpacing(16)
        body.setContentsMargins(0, 0, 8, 0)
        scroll.setWidget(body_widget)
        outer.addWidget(scroll, 1)

        self._build_session_section(body)
        self._build_files_section(body)
        self._build_results_section(body)
        self._build_hydraulic_section(body)
        self._build_notes_section(body)
        body.addStretch()

        footer = QHBoxLayout()
        self._save_btn = QPushButton("Save record")
        self._save_btn.clicked.connect(self._on_save)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("secondary")
        cancel_btn.clicked.connect(self.reject)
        footer.addStretch()
        footer.addWidget(cancel_btn)
        footer.addWidget(self._save_btn)
        outer.addLayout(footer)

    # ---- 01 SESSION -----------------------------------------------------

    def _build_session_section(self, parent: QVBoxLayout) -> None:
        parent.addWidget(self._section_label("01 · SESSION"))
        self._tech_picker = TechnicianPicker(self._project.technicians, parent=self)
        parent.addWidget(self._tech_picker)

    # ---- 02 DATA FILES --------------------------------------------------

    def _build_files_section(self, parent: QVBoxLayout) -> None:
        parent.addWidget(self._section_label("02 · DATA FILES"))

        hint = QLabel(
            "Add one or more CSV files exported from the laser particle-size analyser. "
            "If multiple files are loaded, their differential volume distributions are "
            "averaged channel-by-channel before calculation."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 12px; "
            "font-style: italic; color: #6a6758;"
        )
        parent.addWidget(hint)

        self._file_list = QListWidget()
        self._file_list.setSelectionMode(QListWidget.SingleSelection)
        self._file_list.setFixedHeight(120)
        parent.addWidget(self._file_list)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("Add Files…")
        add_btn.clicked.connect(self._on_add_files)
        remove_btn = QPushButton("Remove Selected")
        remove_btn.setObjectName("secondary")
        remove_btn.clicked.connect(self._on_remove_file)
        btn_row.addWidget(add_btn)
        btn_row.addWidget(remove_btn)
        btn_row.addStretch()
        parent.addLayout(btn_row)

        self._file_status_lbl = QLabel("")
        self._file_status_lbl.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 11px; color: #6a6758;"
        )
        parent.addWidget(self._file_status_lbl)

    # ---- 03 RESULTS -----------------------------------------------------

    def _build_results_section(self, parent: QVBoxLayout) -> None:
        parent.addWidget(self._section_label("03 · GRAIN SIZE RESULTS"))

        self._results_frame = QFrame()
        self._results_frame.setStyleSheet(
            "QFrame { background: #f7f2e2; border: 1px solid #c9c0a6; "
            "border-left: 3px solid #2a4a33; }"
        )
        fl = QVBoxLayout(self._results_frame)
        fl.setContentsMargins(16, 12, 16, 12)
        fl.setSpacing(4)
        self._results_lbl = QLabel("Load at least one CSV file to see results.")
        self._results_lbl.setWordWrap(True)
        self._results_lbl.setTextFormat(Qt.RichText)
        self._results_lbl.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 12px; color: #1c1a15;"
        )
        fl.addWidget(self._results_lbl)
        parent.addWidget(self._results_frame)

    # ---- 04 HYDRAULIC ---------------------------------------------------

    def _build_hydraulic_section(self, parent: QVBoxLayout) -> None:
        parent.addWidget(self._section_label("04 · HYDRAULIC PROPERTIES  (estimated)"))

        self._hydraulic_frame = QFrame()
        self._hydraulic_frame.setStyleSheet(
            "QFrame { background: #f7f2e2; border: 1px solid #c9c0a6; "
            "border-left: 3px solid #6a6758; }"
        )
        hl = QVBoxLayout(self._hydraulic_frame)
        hl.setContentsMargins(16, 12, 16, 12)
        hl.setSpacing(6)

        if self._gs is None:
            gs_row = QHBoxLayout()
            gs_lbl = QLabel("Gs  (estimated — SG test recommended):")
            gs_lbl.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; color: #a24518;"
            )
            self._gs_spinbox = QDoubleSpinBox()
            self._gs_spinbox.setRange(2.0, 3.0)
            self._gs_spinbox.setDecimals(4)
            self._gs_spinbox.setSingleStep(0.01)
            self._gs_spinbox.setValue(2.65)
            self._gs_spinbox.setFixedWidth(100)
            self._gs_spinbox.valueChanged.connect(self._recalculate)
            gs_row.addWidget(gs_lbl)
            gs_row.addWidget(self._gs_spinbox)
            gs_row.addStretch()
            hl.addLayout(gs_row)

        self._hydraulic_lbl = QLabel(self._hydraulic_pending_text())
        self._hydraulic_lbl.setWordWrap(True)
        self._hydraulic_lbl.setTextFormat(Qt.RichText)
        self._hydraulic_lbl.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 12px; color: #6a6758;"
        )
        hl.addWidget(self._hydraulic_lbl)
        parent.addWidget(self._hydraulic_frame)

    def _hydraulic_pending_text(self) -> str:
        if not self._density_pulled or self._rho_d is None:
            return "Requires: Density test (ρ_d) — run that test first."
        return "Calculated after loading CSV files."

    def _effective_gs(self) -> float | None:
        if self._gs is not None:
            return self._gs
        if self._gs_spinbox is not None:
            return self._gs_spinbox.value()
        return None

    # ---- 05 NOTES -------------------------------------------------------

    def _build_notes_section(self, parent: QVBoxLayout) -> None:
        parent.addWidget(self._section_label("05 · NOTES"))
        self._notes_edit = QTextEdit()
        self._notes_edit.setFixedHeight(80)
        self._notes_edit.setPlaceholderText("Optional free-text notes…")
        parent.addWidget(self._notes_edit)

    # ------------------------------------------------------------------ #
    # File handling                                                      #
    # ------------------------------------------------------------------ #

    def _on_add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select laser PSA CSV file(s)",
            "",
            "CSV / Text files (*.csv *.txt);;All files (*)",
        )
        if not paths:
            return
        added = 0
        for path in paths:
            fname = path.replace("\\", "/").split("/")[-1]
            if any(f["filename"] == fname for f in self._loaded_files):
                QMessageBox.information(
                    self, "Duplicate file",
                    f"{fname} is already in the list — skipped.",
                )
                continue
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    content = fh.read()
                channels = parse_csv(content)
                if not channels:
                    raise ValueError("No data rows found after the header.")
            except Exception as exc:
                QMessageBox.warning(self, "Parse error", f"Could not read {fname}:\n\n{exc}")
                continue
            self._loaded_files.append({"filename": fname, "content": content})
            self._file_list.addItem(QListWidgetItem(f"{fname}  ({len(channels)} channels)"))
            added += 1
        if added:
            self._recalculate()

    def _on_remove_file(self) -> None:
        row = self._file_list.currentRow()
        if row < 0:
            return
        self._file_list.takeItem(row)
        del self._loaded_files[row]
        self._recalculate()

    # ------------------------------------------------------------------ #
    # Calculation + display                                              #
    # ------------------------------------------------------------------ #

    def _recalculate(self) -> None:
        n = len(self._loaded_files)
        if n == 0:
            self._file_status_lbl.setText("")
            self._last_result = None
            self._results_lbl.setText("Load at least one CSV file to see results.")
            self._hydraulic_lbl.setText(self._hydraulic_pending_text())
            return

        self._file_status_lbl.setText(
            "1 file loaded." if n == 1 else f"{n} files loaded — results will be averaged."
        )
        try:
            result = _calc.calc_laser_psa(
                {"files": self._loaded_files}, self._rho_d, self._effective_gs()
            )
        except Exception as exc:
            self._results_lbl.setText(f"<i>Calculation error: {exc}</i>")
            self._last_result = None
            return

        self._last_result = result
        self._refresh_results_display(result)
        self._refresh_hydraulic_display(result)

    def _refresh_results_display(self, r: _calc.LaserPSACalcResult) -> None:
        def dv(p: int) -> str:
            v = r.d_values.get(p)
            return f"{v:.2f} µm" if v is not None else "—"

        def fv(v: float | None, dec: int = 2, sfx: str = "") -> str:
            return f"{v:.{dec}f}{sfx}" if v is not None else "—"

        lines = [
            "<b>D-values (cumulative volume percentiles)</b>",
            f"&nbsp;&nbsp;D3&nbsp;=&nbsp;{dv(3)}&nbsp;&nbsp;&nbsp;"
            f"D10&nbsp;=&nbsp;{dv(10)}&nbsp;&nbsp;&nbsp;"
            f"D16&nbsp;=&nbsp;{dv(16)}",
            f"&nbsp;&nbsp;D25&nbsp;=&nbsp;{dv(25)}&nbsp;&nbsp;&nbsp;"
            f"D30&nbsp;=&nbsp;{dv(30)}&nbsp;&nbsp;&nbsp;"
            f"D50&nbsp;=&nbsp;{dv(50)}",
            f"&nbsp;&nbsp;D60&nbsp;=&nbsp;{dv(60)}&nbsp;&nbsp;&nbsp;"
            f"D75&nbsp;=&nbsp;{dv(75)}&nbsp;&nbsp;&nbsp;"
            f"D84&nbsp;=&nbsp;{dv(84)}",
            f"&nbsp;&nbsp;D90&nbsp;=&nbsp;{dv(90)}&nbsp;&nbsp;&nbsp;"
            f"D97&nbsp;=&nbsp;{dv(97)}",
            "",
            "<b>Derived indices</b>",
            f"&nbsp;&nbsp;Cu = {fv(r.cu, 2)}&nbsp;&nbsp;&nbsp;"
            f"Cc = {fv(r.cc, 3)}&nbsp;&nbsp;&nbsp;"
            f"Sorting σ = {fv(r.sorting, 1, ' µm')}",
            "",
            "<b>USDA fractions</b>",
            f"&nbsp;&nbsp;Clay  (&lt;2 µm)&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;= {r.pct_clay:.1f} %",
            f"&nbsp;&nbsp;Silt  (2–50 µm)&nbsp;&nbsp;= {r.pct_silt:.1f} %",
            f"&nbsp;&nbsp;Sand  (&gt;50 µm)&nbsp;&nbsp;&nbsp;= {r.pct_sand:.1f} %",
        ]
        if r.warnings:
            lines += ["", "<b>Warnings</b>"] + [f"&nbsp;&nbsp;• {w}" for w in r.warnings]
        self._results_lbl.setText("<br/>".join(lines))

    def _refresh_hydraulic_display(self, r: _calc.LaserPSACalcResult) -> None:
        if r.porosity is None:
            self._hydraulic_lbl.setText(self._hydraulic_pending_text())
            return

        def sci(v: float | None) -> str:
            return f"{v:.3e}" if v is not None else "—"

        lines = [
            f"&nbsp;&nbsp;Porosity <i>n</i> = {r.porosity:.4f}"
            f"&nbsp;&nbsp;&nbsp;Void ratio <i>e</i> = {r.void_ratio:.4f}",
            "",
            "<b>k estimates</b>",
            f"&nbsp;&nbsp;Kozeny-Carman&nbsp;&nbsp;{sci(r.k_kozeny_carman_cm_s)} cm/s",
            f"&nbsp;&nbsp;Hazen&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{sci(r.k_hazen_m_s)} m/s",
            f"&nbsp;&nbsp;Terzaghi&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{sci(r.k_terzaghi_cm_s)} cm/s",
            "",
            "<i>ρ_d = "
            + (f"{self._rho_d:.3f} g/cm³" if self._rho_d else "—")
            + "&nbsp;&nbsp;Gs = "
            + (f"{self._effective_gs():.4f}" if self._effective_gs() is not None else "—")
            + ("&nbsp;<span style='color:#a24518'>(estimated)</span>" if self._gs is None else "")
            + "</i>",
        ]
        self._hydraulic_lbl.setText("<br/>".join(lines))

    # ------------------------------------------------------------------ #
    # Populate from existing record                                      #
    # ------------------------------------------------------------------ #

    def _populate_from_record(self, record: dict[str, Any]) -> None:
        tech = record.get("technician", "")
        if tech:
            self._tech_picker.set_value(tech)
        self._notes_edit.setPlainText(record.get("inputs", {}).get("notes", ""))
        for f in record.get("inputs", {}).get("files") or []:
            fname = f.get("filename", "unknown.csv")
            content = f.get("content", "")
            try:
                channels = parse_csv(content)
            except Exception:
                channels = []
            self._loaded_files.append({"filename": fname, "content": content})
            self._file_list.addItem(
                QListWidgetItem(f"{fname}  ({len(channels)} channels)")
            )
        gs_source = (record.get("results") or {}).get("gs_source")
        if gs_source == "manual_estimate" and self._gs_spinbox is not None:
            gs_used = (record.get("results") or {}).get("gs_used")
            if gs_used is not None:
                self._gs_spinbox.setValue(float(gs_used))
        if self._loaded_files:
            self._recalculate()

    # ------------------------------------------------------------------ #
    # Save                                                               #
    # ------------------------------------------------------------------ #

    def _on_save(self) -> None:
        if not self._loaded_files:
            QMessageBox.warning(self, "No data", "Add at least one CSV file before saving.")
            return
        if self._last_result is None:
            QMessageBox.warning(self, "No results", "Calculation did not complete.")
            return
        tech = self._tech_picker.value()
        if not tech:
            QMessageBox.warning(self, "Technician required", "Select or enter a technician.")
            return

        edited_by = ""
        reason = ""
        existing: dict[str, Any] | None = None
        if self._is_edit:
            existing = _storage.load_record(self._project, self._sample.label)
            result = self._collect_audit_info()
            if result is None:
                return
            edited_by, reason = result

        record = self._build_record(tech)
        if self._is_edit and existing:
            snapshot = {
                "edited_at": datetime.now().isoformat(timespec="seconds"),
                "edited_by": edited_by,
                "reason":    reason,
                "previous":  {k: v for k, v in existing.items() if k != "edit_history"},
            }
            record["edit_history"] = list(existing.get("edit_history") or []) + [snapshot]

        _storage.save_record(self._project, self._sample.label, record)

        try:
            from . import report as _report
            _report.generate_report(self._project, self._sample, record)
        except Exception:
            pass

        self.accept()

    def _build_record(self, tech: str) -> dict[str, Any]:
        r = self._last_result
        return {
            "test_id":      "laser_psa",
            "sample_label": self._sample.label,
            "technician":   tech,
            "saved_at":     datetime.now().isoformat(timespec="seconds"),
            "inputs": {
                "files": list(self._loaded_files),
                "notes": self._notes_edit.toPlainText().strip(),
            },
            "results": {
                "channels":             r.channels,
                "cumulative":           r.cumulative,
                "d_values":             {str(k): v for k, v in r.d_values.items()},
                "cu":                   r.cu,
                "cc":                   r.cc,
                "sorting":              r.sorting,
                "pct_clay":             r.pct_clay,
                "pct_silt":             r.pct_silt,
                "pct_sand":             r.pct_sand,
                "porosity":             r.porosity,
                "void_ratio":           r.void_ratio,
                "k_kozeny_carman_cm_s": r.k_kozeny_carman_cm_s,
                "k_hazen_m_s":          r.k_hazen_m_s,
                "k_terzaghi_cm_s":      r.k_terzaghi_cm_s,
                "rho_d_used":           self._rho_d,
                "gs_used":              self._effective_gs(),
                "gs_source":            "sg_record" if self._gs is not None else "manual_estimate",
                "warnings":             r.warnings,
            },
            "edit_history": [],
        }

    def _collect_audit_info(self) -> tuple[str, str] | None:
        dlg = _AuditDialog(self._project, parent=self)
        if dlg.exec() != QDialog.Accepted:
            return None
        return dlg.edited_by(), dlg.reason()

    @staticmethod
    def _section_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            "font-family: 'Segoe UI', sans-serif; font-size: 11px; font-weight: 600; "
            "color: #6a6758; letter-spacing: 1px; margin-top: 6px;"
        )
        return lbl


# ---------------------------------------------------------------------------
# Audit dialog
# ---------------------------------------------------------------------------

class _AuditDialog(QDialog):
    def __init__(self, project: Project, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit record — audit entry required")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(QLabel(
            "This sample already has a Laser PSA record. "
            "Provide a reason and confirm who is making the change."
        ))
        layout.addWidget(QLabel("Edited by:"))
        self._tech_picker = TechnicianPicker(project.technicians, parent=self)
        layout.addWidget(self._tech_picker)
        layout.addWidget(QLabel(f"Reason for edit (min {MIN_EDIT_REASON_LEN} characters):"))
        self._reason_edit = QLineEdit()
        self._reason_edit.setPlaceholderText("Describe what changed and why…")
        layout.addWidget(self._reason_edit)

        btns = QHBoxLayout()
        ok = QPushButton("Confirm edit")
        ok.clicked.connect(self._on_confirm)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def _on_confirm(self) -> None:
        if len(self._reason_edit.text().strip()) < MIN_EDIT_REASON_LEN:
            QMessageBox.warning(
                self, "Reason too short",
                f"Please provide at least {MIN_EDIT_REASON_LEN} characters.",
            )
            return
        if not self._tech_picker.value():
            QMessageBox.warning(self, "Name required", "Select or enter who is editing.")
            return
        self.accept()

    def edited_by(self) -> str:
        return self._tech_picker.value()

    def reason(self) -> str:
        return self._reason_edit.text().strip()
