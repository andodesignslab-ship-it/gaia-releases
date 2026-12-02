"""
Sample Data Hub — per-sample modal with one tab per assigned test.

Opened via the "▶ Data" button on each sample row. Tabs are created
dynamically based on the sample's assigned tests. Only Moisture Content
is wired up in Batch 6 Part B; other tabs show a "Coming soon" note.

Each tab is a lightweight widget that summarizes the test's current
state (no data / recorded on DATE / N previous edits) and offers the
primary action (Run / Re-open / Edit).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QFrame,
    QSizePolicy,
    QMessageBox,
)

from ..models import Project, Sample
from ..tests_catalog import TESTS, get_test
from ..tests.moisture_content import storage as mc_storage
from ..tests.moisture_content import report as mc_report
from ..tests.moisture_content.data_entry import MoistureDataEntryDialog
from ..tests.density import storage as density_storage
from ..tests.density import report as density_report
from ..tests.density.data_entry import DensityDataEntryDialog
from ..tests.specific_gravity import storage as sg_storage
from ..tests.specific_gravity import report as sg_report
from ..tests.specific_gravity.data_entry import SpecificGravityDataEntryDialog
from ..tests.ph import storage as ph_storage
from ..tests.ph import report as ph_report
from ..tests.ph.data_entry import PHDataEntryDialog
from ..tests.hydrometer import storage as hyd_storage
from ..tests.hydrometer import report as hyd_report
from ..tests.hydrometer.data_entry import ACTIVE_DIALOGS as _HYD_ACTIVE, HydrometerDataEntryDialog
from ..tests.laser_psa import storage as laser_storage
from ..tests.laser_psa import report as laser_report
from ..tests.laser_psa.data_entry import LaserPSADataEntryDialog
from ..tests.sieve_analysis import storage as sieve_storage
from ..tests.sieve_analysis import report as sieve_report
from ..tests.sieve_analysis.data_entry import SieveDataEntryDialog
from ..tests.whc import storage as whc_storage
from ..tests.whc import report as whc_report
from ..tests.whc.data_entry import WHCDataEntryDialog
from ..tests.loi import storage as loi_storage
from ..tests.loi import report as loi_report
from ..tests.loi.data_entry import LOIDataEntryDialog
from ..tests.permeability_ch import storage as perm_ch_storage
from ..tests.permeability_ch import report as perm_ch_report
from ..tests.permeability_ch.data_entry import PermCHDataEntryDialog
from ..tests.permeability_fh import storage as perm_fh_storage
from ..tests.permeability_fh import report as perm_fh_report
from ..tests.permeability_fh.data_entry import PermFHDataEntryDialog
from ..tests.kozeny_carman.protocol import TEST_CODE_OM, TEST_CODE_PSD
from .kc_tabs import KCOrganicTab, KCTab

# Derived (no data entry) Kozeny–Carman tabs appear when a PSD test is
# assigned; the organic-corrected one additionally needs LOI assigned.
_PSD_TEST_IDS = {"sieve_analysis", "hydrometer", "laser_psa"}


class SampleDataHub(QDialog):
    """Modal dialog: pick a test tab, run/edit its entry."""

    dataChanged = Signal(Project)

    def __init__(
        self,
        project: Project,
        sample: Sample,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._sample = sample
        self.setWindowTitle(f"Sample Data — {sample.label}")
        self.setMinimumSize(760, 620)
        self.setWindowModality(Qt.WindowModal)

        self._build_ui()
        self._render_tabs()

    # ------------------------------------------------------------------ #
    # UI                                                                 #
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 16)
        outer.setSpacing(14)

        # Header
        head = QVBoxLayout()
        head.setSpacing(4)
        eyebrow = QLabel(f"§ SAMPLE · {self._project.code}")
        eyebrow.setObjectName("eyebrow")
        title = QLabel(f"{self._sample.label} — data entry")
        title.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 22px; color: #1c1a15;"
        )
        meta_parts = [f"Soil type: {self._sample.soil_type}"]
        if self._sample.alias:
            meta_parts.append(f"Alias: {self._sample.alias}")
        meta = QLabel("  ·  ".join(meta_parts))
        meta.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 12px; "
            "font-style: italic; color: #6a6758;"
        )
        head.addWidget(eyebrow)
        head.addWidget(title)
        head.addWidget(meta)
        outer.addLayout(head)

        # Tabs
        self._tabs = QTabWidget()
        self._tabs.setStyleSheet(
            "QTabWidget::pane { background: #f7f2e2; border: 1px solid #c9c0a6; } "
            "QTabBar::tab { "
            "  background: #e6dec6; "
            "  color: #6a6758; "
            "  padding: 8px 16px; "
            "  border: 1px solid #c9c0a6; "
            "  border-bottom: none; "
            "  font-family: 'Segoe UI', sans-serif; font-size: 12px; "
            "} "
            "QTabBar::tab:selected { "
            "  background: #f7f2e2; color: #1c1a15; font-weight: 600; "
            "} "
            "QTabBar::tab:hover { color: #1c1a15; }"
        )
        outer.addWidget(self._tabs, 1)

        # Footer
        footer = QHBoxLayout()
        footer.addStretch()
        close = QPushButton("Close")
        close.setObjectName("secondary")
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        outer.addLayout(footer)

    def _render_tabs(self) -> None:
        self._tabs.clear()

        assigned = list(self._sample.tests)
        if not assigned:
            self._tabs.addTab(
                self._build_empty_tab(),
                "No tests",
            )
            return

        # Preserve catalog order, filter to assigned tests.
        for meta in TESTS:
            if meta.id not in assigned:
                continue
            if meta.id == "moisture":
                tab = self._build_moisture_tab()
            elif meta.id == "density":
                tab = self._build_density_tab()
            elif meta.id == "specific_gravity":
                tab = self._build_specific_gravity_tab()
            elif meta.id == "ph":
                tab = self._build_ph_tab()
            elif meta.id == "hydrometer":
                tab = self._build_hydrometer_tab()
            elif meta.id == "laser_psa":
                tab = self._build_laser_psa_tab()
            elif meta.id == "sieve_analysis":
                tab = self._build_sieve_analysis_tab()
            elif meta.id == "whc":
                tab = self._build_whc_tab()
            elif meta.id == "loi":
                tab = self._build_loi_tab()
            elif meta.id == "perm_ch":
                tab = self._build_perm_ch_tab()
            elif meta.id == "perm_fh":
                tab = self._build_perm_fh_tab()
            else:
                tab = self._build_placeholder_tab(meta.name)
            self._tabs.addTab(tab, meta.code)

        if _PSD_TEST_IDS & set(assigned):
            self._tabs.addTab(KCTab(self._project, self._sample), TEST_CODE_PSD)
            if "loi" in assigned:
                self._tabs.addTab(KCOrganicTab(self._project, self._sample), TEST_CODE_OM)

    # ---- Tabs --------------------------------------------------------- #

    def _build_empty_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setAlignment(Qt.AlignCenter)
        lbl = QLabel(
            "No tests are assigned to this sample. "
            "Use the samples table on the project page to assign tests."
        )
        lbl.setWordWrap(True)
        lbl.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 14px; "
            "font-style: italic; color: #6a6758;"
        )
        lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(lbl)
        return w

    def _build_placeholder_tab(self, test_name: str) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(8)

        title = QLabel(test_name)
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        body = QLabel("Data entry for this test is coming in a later batch.")
        body.setAlignment(Qt.AlignCenter)
        body.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 13px; "
            "font-style: italic; color: #8f8a76;"
        )
        layout.addWidget(title)
        layout.addWidget(body)
        return w

    def _build_moisture_tab(self) -> QWidget:
        """Summary + Run/Preview/Edit actions for Moisture Content."""
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        record = mc_storage.load_record(self._project, self._sample.label)

        head = QLabel("Moisture Content  ·  ASTM D2216")
        head.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        layout.addWidget(head)

        if record is None:
            # No data yet — only Run is available; nothing to preview.
            msg = QLabel(
                "No measurements recorded yet. Click “Run test” to "
                "begin data entry."
            )
            msg.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; "
                "color: #6a6758;"
            )
            msg.setWordWrap(True)
            layout.addWidget(msg)

            actions = QHBoxLayout()
            run_btn = QPushButton("▶  Run test")
            run_btn.clicked.connect(self._launch_moisture_dialog)
            actions.addStretch()
            actions.addWidget(run_btn)
            layout.addLayout(actions)
        else:
            # Existing record — summary, Preview PDF, and Edit-with-audit.
            r = record.get("results", {})
            lines = [
                f"Saved: {record.get('saved_at', '—')}",
                f"Technician: {record.get('technician', '—')}",
            ]
            w_val = r.get("gravimetric_water_content_pct")
            if isinstance(w_val, (int, float)):
                lines.append(f"Gravimetric water content: {w_val:.2f} %")
            else:
                lines.append("Gravimetric water content: —")
            theta_v = r.get("volumetric_water_content_pct")
            if isinstance(theta_v, (int, float)):
                lines.append(f"Volumetric water content: {theta_v:.2f} %")
            if record.get("edit_history"):
                lines.append(
                    f"Previous edits: {len(record['edit_history'])}"
                )

            box = QFrame()
            box.setStyleSheet(
                "QFrame { background-color: #efe8d4; border: 1px solid #ddd5bb; "
                "border-left: 3px solid #2a4a33; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            for s in lines:
                lbl = QLabel(s)
                lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 13px; "
                    "color: #1c1a15;"
                )
                bl.addWidget(lbl)
            layout.addWidget(box)

            warns = r.get("warnings") or []
            if warns:
                warn_lbl = QLabel("Warnings:\n  •  " + "\n  •  ".join(warns))
                warn_lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 12px; "
                    "color: #a24518;"
                )
                warn_lbl.setWordWrap(True)
                layout.addWidget(warn_lbl)

            actions = QHBoxLayout()

            preview_btn = QPushButton("Preview PDF")
            preview_btn.setObjectName("secondary")
            preview_btn.setToolTip(
                "Open the generated report in your default PDF viewer."
            )
            preview_btn.clicked.connect(self._preview_moisture_pdf)

            edit_btn = QPushButton("Edit (with audit)")
            edit_btn.clicked.connect(self._launch_moisture_dialog)

            actions.addStretch()
            actions.addWidget(preview_btn)
            actions.addWidget(edit_btn)
            layout.addLayout(actions)

        layout.addStretch()
        return w
    
    def _build_density_tab(self) -> QWidget:
        """Summary + Run/Edit actions for Density.

        No PDF preview yet — that arrives in Part C.
        """
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        record = density_storage.load_record(self._project, self._sample.label)

        head = QLabel("Density  ·  ASTM D7263-21 Method A")
        head.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        layout.addWidget(head)

        if record is None:
            msg = QLabel(
                "No density measurements recorded yet. Click "
                "“Run test” to begin data entry."
            )
            msg.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; "
                "color: #6a6758;"
            )
            msg.setWordWrap(True)
            layout.addWidget(msg)

            actions = QHBoxLayout()
            run_btn = QPushButton("▶  Run test")
            run_btn.clicked.connect(self._launch_density_dialog)
            actions.addStretch()
            actions.addWidget(run_btn)
            layout.addLayout(actions)
        else:
            r = record.get("results", {})
            lines = [
                f"Saved: {record.get('saved_at', '—')}",
                f"Technician: {record.get('technician', '—')}",
            ]
            for label_text, key, decimals in (
                ("ρ_wet",  "wet_bulk_density_g_cm3",         3),
                ("ρ_d",    "dry_bulk_density_g_cm3",          3),
                ("ρ_d,max","max_dry_bulk_density_g_cm3",      3),
                ("ρ_d,min","min_dry_bulk_density_g_cm3",      3),
                ("ρ_d,tmax","theoretical_max_dry_density_g_cm3", 3),
            ):
                v = r.get(key)
                if isinstance(v, (int, float)):
                    lines.append(
                        f"{label_text}: {v:.{decimals}f} g/cm³"
                    )
            dr = r.get("relative_density_pct")
            if isinstance(dr, (int, float)):
                lines.append(f"Relative density Dr: {dr:.1f} %")
            if record.get("edit_history"):
                lines.append(
                    f"Previous edits: {len(record['edit_history'])}"
                )

            box = QFrame()
            box.setStyleSheet(
                "QFrame { background-color: #efe8d4; border: 1px solid #ddd5bb; "
                "border-left: 3px solid #2a4a33; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            for s in lines:
                lbl = QLabel(s)
                lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 13px; "
                    "color: #1c1a15;"
                )
                bl.addWidget(lbl)
            layout.addWidget(box)

            warns = r.get("warnings") or []
            if warns:
                warn_lbl = QLabel("Warnings:\n  •  " + "\n  •  ".join(warns))
                warn_lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 12px; "
                    "color: #a24518;"
                )
                warn_lbl.setWordWrap(True)
                layout.addWidget(warn_lbl)

            actions = QHBoxLayout()

            preview_btn = QPushButton("Preview PDF")
            preview_btn.setObjectName("secondary")
            preview_btn.setToolTip(
                "Open the generated density report in your default PDF viewer."
            )
            preview_btn.clicked.connect(self._preview_density_pdf)

            edit_btn = QPushButton("Edit (with audit)")
            edit_btn.clicked.connect(self._launch_density_dialog)

            actions.addStretch()
            actions.addWidget(preview_btn)
            actions.addWidget(edit_btn)
            layout.addLayout(actions)

        layout.addStretch()
        return w

    def _launch_density_dialog(self) -> None:
        dlg = DensityDataEntryDialog(
            self._project, self._sample, parent=self,
        )
        dlg.finished.connect(lambda _result: self._on_density_finished())
        dlg.exec()

    def _on_density_finished(self) -> None:
        # Re-render the tab so the new/updated record shows immediately.
        self._render_tabs()
        self.dataChanged.emit(self._project)

    def _preview_density_pdf(self) -> None:
        """Open the Density PDF for this sample in the OS default viewer.

        Mirrors the MC preview helper: if the PDF doesn't exist (e.g.
        was deleted from disk, or earlier generation failed silently),
        regenerate from the current record before opening.
        """
        import os
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        path = density_report.report_path(self._project, self._sample.label)
        record = density_storage.load_record(
            self._project, self._sample.label,
        )
        if record is None:
            QMessageBox.information(
                self, "No data yet",
                "There's no density record for this sample yet.",
            )
            return

        if not path.is_file():
            try:
                density_report.generate_report(
                    self._project, self._sample, record,
                )
            except Exception as e:  # noqa: BLE001
                QMessageBox.critical(
                    self, "Could not generate PDF",
                    f"Report generation failed:\n\n{e}",
                )
                return

        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if not opened:
            try:
                os.startfile(str(path))  # type: ignore[attr-defined]  # Windows
            except OSError as e:
                QMessageBox.warning(
                    self, "Could not open PDF",
                    f"Generated at {path}\n\n"
                    f"Your OS refused to open it automatically: {e}",
                )

    def _build_specific_gravity_tab(self) -> QWidget:
        """Summary + Run/Edit actions for Specific Gravity.

        PDF preview is added in Batch 8 Part C once report.py exists.
        """
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        record = sg_storage.load_record(self._project, self._sample.label)

        head = QLabel("Specific Gravity  ·  ASTM D854 Method B")
        head.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        layout.addWidget(head)

        if record is None:
            msg = QLabel(
                "No specific gravity measurements recorded yet. "
                "Click “Run test” to begin data entry."
            )
            msg.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; color: #6a6758;"
            )
            msg.setWordWrap(True)
            layout.addWidget(msg)

            actions = QHBoxLayout()
            run_btn = QPushButton("▶  Run test")
            run_btn.clicked.connect(self._launch_specific_gravity_dialog)
            actions.addStretch()
            actions.addWidget(run_btn)
            layout.addLayout(actions)
        else:
            r = record.get("results", {})
            lines = [
                f"Saved: {record.get('saved_at', '—')}",
                f"Technician: {record.get('technician', '—')}",
            ]
            gs = r.get("gs_at_20c_reported")
            if isinstance(gs, (int, float)):
                lines.append(f"Gs(20°C) reported: {gs:.4f}")
            else:
                lines.append("Gs(20°C) reported: —")
            n_valid = r.get("n_runs_valid")
            n_total = r.get("n_runs_total")
            if isinstance(n_total, int) and n_total > 0:
                lines.append(
                    f"Replicates: {n_valid}/{n_total} valid"
                    + (
                        f"   ·   range {r['gs_at_20c_range']:.4f}"
                        if isinstance(r.get("gs_at_20c_range"), (int, float))
                        and n_total > 1
                        else ""
                    )
                )
            if r.get("range_exceeds_tolerance"):
                lines.append(
                    "Warning: replicate range > 0.06 (D854 tolerance)"
                )
            if record.get("edit_history"):
                lines.append(f"Previous edits: {len(record['edit_history'])}")

            box = QFrame()
            box.setStyleSheet(
                "QFrame { background-color: #efe8d4; border: 1px solid #ddd5bb; "
                "border-left: 3px solid #2a4a33; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            for s in lines:
                lbl = QLabel(s)
                lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 13px; "
                    "color: #1c1a15;"
                )
                bl.addWidget(lbl)
            layout.addWidget(box)

            # Per-run warnings
            all_warns: list[str] = list(r.get("warnings") or [])
            for run_r in r.get("runs") or []:
                all_warns.extend(run_r.get("warnings") or [])
            if all_warns:
                warn_lbl = QLabel(
                    "Warnings:\n  •  " + "\n  •  ".join(all_warns)
                )
                warn_lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 12px; "
                    "color: #a24518;"
                )
                warn_lbl.setWordWrap(True)
                layout.addWidget(warn_lbl)

            actions = QHBoxLayout()

            preview_btn = QPushButton("Preview PDF")
            preview_btn.setObjectName("secondary")
            preview_btn.setToolTip(
                "Open the generated report in your default PDF viewer."
            )
            preview_btn.clicked.connect(self._preview_specific_gravity_pdf)

            edit_btn = QPushButton("Edit (with audit)")
            edit_btn.clicked.connect(self._launch_specific_gravity_dialog)

            actions.addStretch()
            actions.addWidget(preview_btn)
            actions.addWidget(edit_btn)
            layout.addLayout(actions)

        layout.addStretch()
        return w

    def _launch_specific_gravity_dialog(self) -> None:
        dlg = SpecificGravityDataEntryDialog(
            self._project, self._sample, parent=self,
        )
        dlg.finished.connect(lambda _result: self._on_specific_gravity_finished())
        dlg.exec()

    def _on_specific_gravity_finished(self) -> None:
        self._render_tabs()
        self.dataChanged.emit(self._project)

    def _preview_specific_gravity_pdf(self) -> None:
        """Open the SG PDF for this sample in the OS default viewer.

        Mirrors the MC/Density preview helpers: regenerates the PDF if
        it has been deleted since the last save.
        """
        import os
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        path = sg_report.report_path(self._project, self._sample.label)
        record = sg_storage.load_record(self._project, self._sample.label)
        if record is None:
            QMessageBox.information(
                self, "No data yet",
                "There is no specific gravity record for this sample yet.",
            )
            return

        if not path.is_file():
            try:
                sg_report.generate_report(self._project, self._sample, record)
            except Exception as e:  # noqa: BLE001
                QMessageBox.critical(
                    self, "Could not generate PDF",
                    f"Report generation failed:\n\n{e}",
                )
                return

        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if not opened:
            try:
                os.startfile(str(path))  # type: ignore[attr-defined]  # Windows
            except OSError as e:
                QMessageBox.warning(
                    self, "Could not open PDF",
                    f"Generated at {path}\n\n"
                    f"Your OS refused to open it automatically: {e}",
                )

    def _build_ph_tab(self) -> QWidget:
        """Summary + Run/Edit actions for pH."""
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        record = ph_storage.load_record(self._project, self._sample.label)

        head = QLabel("pH  ·  ASTM D4972")
        head.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        layout.addWidget(head)

        if record is None:
            msg = QLabel(
                "No pH measurements recorded yet. "
                "Click “Run test” to begin data entry."
            )
            msg.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; color: #6a6758;"
            )
            msg.setWordWrap(True)
            layout.addWidget(msg)

            actions = QHBoxLayout()
            run_btn = QPushButton("▶  Run test")
            run_btn.clicked.connect(self._launch_ph_dialog)
            actions.addStretch()
            actions.addWidget(run_btn)
            layout.addLayout(actions)
        else:
            r = record.get("results", {})
            lines = [
                f"Saved: {record.get('saved_at', '—')}",
                f"Technician: {record.get('technician', '—')}",
            ]
            w_avg = r.get("ph_water_avg")
            if isinstance(w_avg, (int, float)):
                n = len(r.get("ph_water_runs") or [])
                rep_str = f"  ({n} run{'s' if n != 1 else ''})" if n > 1 else ""
                lines.append(f"pH (water): {w_avg:.2f}{rep_str}")
            c_avg = r.get("ph_cacl2_avg")
            if isinstance(c_avg, (int, float)):
                n = len(r.get("ph_cacl2_runs") or [])
                rep_str = f"  ({n} run{'s' if n != 1 else ''})" if n > 1 else ""
                lines.append(f"pH (CaCl₂): {c_avg:.2f}{rep_str}")
            if record.get("edit_history"):
                lines.append(f"Previous edits: {len(record['edit_history'])}")

            box = QFrame()
            box.setStyleSheet(
                "QFrame { background-color: #efe8d4; border: 1px solid #ddd5bb; "
                "border-left: 3px solid #2a4a33; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            for s in lines:
                lbl = QLabel(s)
                lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 13px; "
                    "color: #1c1a15;"
                )
                bl.addWidget(lbl)
            layout.addWidget(box)

            actions = QHBoxLayout()

            preview_btn = QPushButton("Preview PDF")
            preview_btn.setObjectName("secondary")
            preview_btn.setToolTip(
                "Open the generated report in your default PDF viewer."
            )
            preview_btn.clicked.connect(self._preview_ph_pdf)

            edit_btn = QPushButton("Edit (with audit)")
            edit_btn.clicked.connect(self._launch_ph_dialog)

            actions.addStretch()
            actions.addWidget(preview_btn)
            actions.addWidget(edit_btn)
            layout.addLayout(actions)

        layout.addStretch()
        return w

    def _launch_ph_dialog(self) -> None:
        dlg = PHDataEntryDialog(self._project, self._sample, parent=self)
        dlg.finished.connect(lambda _result: self._on_ph_finished())
        dlg.exec()

    def _on_ph_finished(self) -> None:
        self._render_tabs()
        self.dataChanged.emit(self._project)

    def _build_whc_tab(self) -> QWidget:
        """Summary + Run/Edit actions for Water Holding Capacity."""
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        record = whc_storage.load_record(self._project, self._sample.label)

        head = QLabel("Water Holding Capacity  ·  Lab Internal Method")
        head.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        layout.addWidget(head)

        if record is None:
            msg = QLabel(
                "No WHC measurements recorded yet. "
                "Click “Run test” to begin data entry."
            )
            msg.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; color: #6a6758;"
            )
            msg.setWordWrap(True)
            layout.addWidget(msg)

            actions = QHBoxLayout()
            run_btn = QPushButton("▶  Run test")
            run_btn.clicked.connect(self._launch_whc_dialog)
            actions.addStretch()
            actions.addWidget(run_btn)
            layout.addLayout(actions)
        else:
            results = record.get("results", {})
            lines = [
                f"Saved: {record.get('saved_at', '—')}",
                f"Technician: {record.get('technician', '—')}",
                f"Replicates: {len(results.get('replicates') or [])}",
                f"Mean WHC: {results.get('mean_whc_pct', '—')} %",
                f"60% WHC: {results.get('whc_60_pct', '—')} %",
            ]
            if record.get("edit_history"):
                lines.append(f"Previous edits: {len(record['edit_history'])}")

            box = QFrame()
            box.setStyleSheet(
                "QFrame { background-color: #efe8d4; border: 1px solid #ddd5bb; "
                "border-left: 3px solid #2a4a33; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            for s in lines:
                lbl = QLabel(s)
                lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 13px; "
                    "color: #1c1a15;"
                )
                bl.addWidget(lbl)
            layout.addWidget(box)

            actions = QHBoxLayout()

            preview_btn = QPushButton("Preview PDF")
            preview_btn.setObjectName("secondary")
            preview_btn.setToolTip(
                "Open the generated WHC report in your default PDF viewer."
            )
            preview_btn.clicked.connect(self._preview_whc_pdf)

            edit_btn = QPushButton("Edit (with audit)")
            edit_btn.clicked.connect(self._launch_whc_dialog)

            actions.addStretch()
            actions.addWidget(preview_btn)
            actions.addWidget(edit_btn)
            layout.addLayout(actions)

        layout.addStretch()
        return w

    def _launch_whc_dialog(self) -> None:
        dlg = WHCDataEntryDialog(self._project, self._sample, parent=self)
        dlg.finished.connect(lambda _result: self._on_whc_finished())
        dlg.exec()

    def _on_whc_finished(self) -> None:
        self._render_tabs()
        self.dataChanged.emit(self._project)

    def _preview_whc_pdf(self) -> None:
        """Open the WHC PDF for this sample in the OS default viewer."""
        import os
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        record = whc_storage.load_record(self._project, self._sample.label)
        if record is None:
            QMessageBox.information(
                self, "No data yet",
                "No WHC record for this sample.",
            )
            return
        try:
            path = whc_report.generate_report(self._project, self._sample, record)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(
                self, "Could not generate PDF",
                f"Report generation failed:\n\n{e}",
            )
            return
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if not opened:
            try:
                os.startfile(str(path))  # type: ignore[attr-defined]  # Windows
            except OSError as e:
                QMessageBox.warning(
                    self, "Could not open PDF",
                    f"Generated at {path}\n\n"
                    f"Your OS refused to open it automatically: {e}",
                )

    def _build_loi_tab(self) -> QWidget:
        """Summary + Run/Edit actions for Loss on Ignition."""
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        record = loi_storage.load_record(self._project, self._sample.label)

        head = QLabel("Loss on Ignition  ·  ASTM D2974")
        head.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        layout.addWidget(head)

        if record is None:
            msg = QLabel(
                "No LOI measurements recorded yet. "
                "Click “Run test” to begin data entry."
            )
            msg.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; color: #6a6758;"
            )
            msg.setWordWrap(True)
            layout.addWidget(msg)

            actions = QHBoxLayout()
            run_btn = QPushButton("▶  Run test")
            run_btn.clicked.connect(self._launch_loi_dialog)
            actions.addStretch()
            actions.addWidget(run_btn)
            layout.addLayout(actions)
        else:
            results = record.get("results", {})
            lines = [
                f"Saved: {record.get('saved_at', '—')}",
                f"Technician: {record.get('technician', '—')}",
                f"Replicates: {len(results.get('replicates') or [])}",
                f"Mean LOI: {results.get('mean_loi_pct', '—')} %",
            ]
            if record.get("edit_history"):
                lines.append(f"Previous edits: {len(record['edit_history'])}")

            box = QFrame()
            box.setStyleSheet(
                "QFrame { background-color: #efe8d4; border: 1px solid #ddd5bb; "
                "border-left: 3px solid #2a4a33; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            for s in lines:
                lbl = QLabel(s)
                lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 13px; "
                    "color: #1c1a15;"
                )
                bl.addWidget(lbl)
            layout.addWidget(box)

            actions = QHBoxLayout()

            preview_btn = QPushButton("Preview PDF")
            preview_btn.setObjectName("secondary")
            preview_btn.setToolTip(
                "Open the generated LOI report in your default PDF viewer."
            )
            preview_btn.clicked.connect(self._preview_loi_pdf)

            edit_btn = QPushButton("Edit (with audit)")
            edit_btn.clicked.connect(self._launch_loi_dialog)

            actions.addStretch()
            actions.addWidget(preview_btn)
            actions.addWidget(edit_btn)
            layout.addLayout(actions)

        layout.addStretch()
        return w

    def _launch_loi_dialog(self) -> None:
        dlg = LOIDataEntryDialog(self._project, self._sample, parent=self)
        dlg.finished.connect(lambda _result: self._on_loi_finished())
        dlg.exec()

    def _on_loi_finished(self) -> None:
        self._render_tabs()
        self.dataChanged.emit(self._project)

    def _preview_loi_pdf(self) -> None:
        """Open the LOI PDF for this sample in the OS default viewer."""
        import os
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        record = loi_storage.load_record(self._project, self._sample.label)
        if record is None:
            QMessageBox.information(
                self, "No data yet",
                "No LOI record for this sample.",
            )
            return
        try:
            path = loi_report.generate_report(self._project, self._sample, record)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(
                self, "Could not generate PDF",
                f"Report generation failed:\n\n{e}",
            )
            return
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if not opened:
            try:
                os.startfile(str(path))  # type: ignore[attr-defined]  # Windows
            except OSError as e:
                QMessageBox.warning(
                    self, "Could not open PDF",
                    f"Generated at {path}\n\n"
                    f"Your OS refused to open it automatically: {e}",
                )

    def _build_perm_ch_tab(self) -> QWidget:
        """Summary + Run/Edit actions for Constant Head Permeability."""
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        record = perm_ch_storage.load_record(self._project, self._sample.label)

        head = QLabel("Permeability — Constant Head  ·  ASTM D2434")
        head.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        layout.addWidget(head)

        if record is None:
            msg = QLabel(
                "No Constant Head measurements recorded yet. "
                "Click “Run test” to begin data entry."
            )
            msg.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; color: #6a6758;"
            )
            msg.setWordWrap(True)
            layout.addWidget(msg)

            actions = QHBoxLayout()
            run_btn = QPushButton("▶  Run test")
            run_btn.clicked.connect(self._launch_perm_ch_dialog)
            actions.addStretch()
            actions.addWidget(run_btn)
            layout.addLayout(actions)
        else:
            results = record.get("results", {})
            lines = [
                f"Saved: {record.get('saved_at', '—')}",
                f"Technician: {record.get('technician', '—')}",
                f"Trials: {len(results.get('trials') or [])}",
                f"Mean k₂₀: {results.get('mean_k_20', '—')} cm/s",
                f"Temp: {results.get('temperature_c', '—')} °C  "
                f"(μ ratio: {results.get('visc_ratio', '—')})",
            ]
            if record.get("edit_history"):
                lines.append(f"Previous edits: {len(record['edit_history'])}")

            box = QFrame()
            box.setStyleSheet(
                "QFrame { background-color: #efe8d4; border: 1px solid #ddd5bb; "
                "border-left: 3px solid #2a4a33; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            for s in lines:
                lbl = QLabel(s)
                lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 13px; color: #1c1a15;"
                )
                bl.addWidget(lbl)
            layout.addWidget(box)

            actions = QHBoxLayout()
            preview_btn = QPushButton("Preview PDF")
            preview_btn.setObjectName("secondary")
            preview_btn.clicked.connect(self._preview_perm_ch_pdf)
            edit_btn = QPushButton("Edit (with audit)")
            edit_btn.clicked.connect(self._launch_perm_ch_dialog)
            actions.addStretch()
            actions.addWidget(preview_btn)
            actions.addWidget(edit_btn)
            layout.addLayout(actions)

        layout.addStretch()
        return w

    def _launch_perm_ch_dialog(self) -> None:
        dlg = PermCHDataEntryDialog(self._project, self._sample, parent=self)
        dlg.finished.connect(lambda _result: self._on_perm_ch_finished())
        dlg.exec()

    def _on_perm_ch_finished(self) -> None:
        self._render_tabs()
        self.dataChanged.emit(self._project)

    def _preview_perm_ch_pdf(self) -> None:
        """Open the Constant Head PDF for this sample in the OS default viewer."""
        import os
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        record = perm_ch_storage.load_record(self._project, self._sample.label)
        if record is None:
            QMessageBox.information(
                self, "No data yet",
                "No Constant Head record for this sample.",
            )
            return
        try:
            path = perm_ch_report.generate_report(self._project, self._sample, record)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(
                self, "Could not generate PDF",
                f"Report generation failed:\n\n{e}",
            )
            return
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if not opened:
            try:
                os.startfile(str(path))  # type: ignore[attr-defined]  # Windows
            except OSError as e:
                QMessageBox.warning(
                    self, "Could not open PDF",
                    f"Generated at {path}\n\n"
                    f"Your OS refused to open it automatically: {e}",
                )

    def _build_perm_fh_tab(self) -> QWidget:
        """Summary + Run/Edit actions for Falling Head Permeability."""
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        record = perm_fh_storage.load_record(self._project, self._sample.label)

        head = QLabel("Permeability — Falling Head  ·  ASTM D5084")
        head.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        layout.addWidget(head)

        if record is None:
            msg = QLabel(
                "No Falling Head measurements recorded yet. "
                "Click “Run test” to begin data entry."
            )
            msg.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; color: #6a6758;"
            )
            msg.setWordWrap(True)
            layout.addWidget(msg)

            actions = QHBoxLayout()
            run_btn = QPushButton("▶  Run test")
            run_btn.clicked.connect(self._launch_perm_fh_dialog)
            actions.addStretch()
            actions.addWidget(run_btn)
            layout.addLayout(actions)
        else:
            results = record.get("results", {})
            trials  = results.get("trials") or []
            lines = [
                f"Saved: {record.get('saved_at', '—')}",
                f"Technician: {record.get('technician', '—')}",
                f"Trials: {len(trials)}",
                f"Mean k_20: {results.get('mean_k_20', '—')} cm/s",
            ]
            if record.get("edit_history"):
                lines.append(f"Previous edits: {len(record['edit_history'])}")

            box = QFrame()
            box.setStyleSheet(
                "QFrame { background-color: #efe8d4; border: 1px solid #ddd5bb; "
                "border-left: 3px solid #2a4a33; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            for s in lines:
                lbl = QLabel(s)
                lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 13px; color: #1c1a15;"
                )
                bl.addWidget(lbl)
            layout.addWidget(box)

            actions = QHBoxLayout()
            preview_btn = QPushButton("Preview PDF")
            preview_btn.setObjectName("secondary")
            preview_btn.clicked.connect(self._preview_perm_fh_pdf)
            edit_btn = QPushButton("Edit (with audit)")
            edit_btn.clicked.connect(self._launch_perm_fh_dialog)
            actions.addStretch()
            actions.addWidget(preview_btn)
            actions.addWidget(edit_btn)
            layout.addLayout(actions)

        layout.addStretch()
        return w

    def _launch_perm_fh_dialog(self) -> None:
        dlg = PermFHDataEntryDialog(self._project, self._sample, parent=self)
        dlg.finished.connect(lambda _result: self._on_perm_fh_finished())
        dlg.exec()

    def _on_perm_fh_finished(self) -> None:
        self._render_tabs()
        self.dataChanged.emit(self._project)

    def _preview_perm_fh_pdf(self) -> None:
        """Open the Falling Head PDF for this sample in the OS default viewer."""
        import os
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        record = perm_fh_storage.load_record(self._project, self._sample.label)
        if record is None:
            QMessageBox.information(
                self, "No data yet",
                "No Falling Head record for this sample.",
            )
            return
        try:
            path = perm_fh_report.generate_report(self._project, self._sample, record)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(
                self, "Could not generate PDF",
                f"Report generation failed:\n\n{e}",
            )
            return
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if not opened:
            try:
                os.startfile(str(path))  # type: ignore[attr-defined]  # Windows
            except OSError as e:
                QMessageBox.warning(
                    self, "Could not open PDF",
                    f"Generated at {path}\n\n"
                    f"Your OS refused to open it automatically: {e}",
                )

    def _preview_ph_pdf(self) -> None:
        """Open the pH PDF for this sample in the OS default viewer."""
        import os
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        path = ph_report.report_path(self._project, self._sample.label)
        record = ph_storage.load_record(self._project, self._sample.label)
        if record is None:
            QMessageBox.information(
                self, "No data yet",
                "There is no pH record for this sample yet.",
            )
            return

        if not path.is_file():
            try:
                ph_report.generate_report(self._project, self._sample, record)
            except Exception as e:  # noqa: BLE001
                QMessageBox.critical(
                    self, "Could not generate PDF",
                    f"Report generation failed:\n\n{e}",
                )
                return

        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if not opened:
            try:
                os.startfile(str(path))  # type: ignore[attr-defined]  # Windows
            except OSError as e:
                QMessageBox.warning(
                    self, "Could not open PDF",
                    f"Generated at {path}\n\n"
                    f"Your OS refused to open it automatically: {e}",
                )

    def _build_hydrometer_tab(self) -> QWidget:
        """Summary + Run/Resume/Edit actions for Hydrometer."""
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        record = hyd_storage.load_record(self._project, self._sample.label)
        live = hyd_storage.load_live_session(self._project, self._sample.label)

        head_row = QHBoxLayout()
        head = QLabel("Hydrometer  ·  ASTM D7928")
        head.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        monitor_btn = QPushButton("Open Monitor")
        monitor_btn.setObjectName("secondary")
        monitor_btn.setFixedWidth(130)
        monitor_btn.clicked.connect(self._open_hydrometer_monitor)
        head_row.addWidget(head)
        head_row.addStretch()
        head_row.addWidget(monitor_btn)
        layout.addLayout(head_row)

        if record is None and live is not None:
            # Live session in progress — no final record yet.
            n_entered = sum(1 for rd in live.get("readings") or [] if rd.get("entered"))
            started = live.get("started_at") or "—"

            live_box = QFrame()
            live_box.setStyleSheet(
                "QFrame { background-color: #fef3cd; border: 1px solid #e0c04a; "
                "border-left: 3px solid #c89a00; }"
            )
            lb = QVBoxLayout(live_box)
            lb.setContentsMargins(16, 12, 16, 12)
            lb.setSpacing(4)
            for s in (
                "LIVE SESSION IN PROGRESS",
                f"Started at: {started}",
                f"Readings collected: {n_entered} / 8",
                "Close the dialog to save progress; reopen to resume.",
            ):
                lbl = QLabel(s)
                lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 13px; color: #1c1a15;"
                )
                lb.addWidget(lbl)
            layout.addWidget(live_box)

            actions = QHBoxLayout()
            resume_btn = QPushButton("▶  Resume Live Session")
            resume_btn.clicked.connect(self._launch_hydrometer_dialog)
            actions.addStretch()
            actions.addWidget(resume_btn)
            layout.addLayout(actions)

        elif record is None:
            # No data at all.
            msg = QLabel(
                "No measurements recorded yet. Click “Run test” to begin data entry."
            )
            msg.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; color: #6a6758;"
            )
            msg.setWordWrap(True)
            layout.addWidget(msg)

            actions = QHBoxLayout()
            run_btn = QPushButton("▶  Run test")
            run_btn.clicked.connect(self._launch_hydrometer_dialog)
            actions.addStretch()
            actions.addWidget(run_btn)
            layout.addLayout(actions)

        else:
            # Final record exists.
            r = record.get("results", {})
            lines = [
                f"Saved: {record.get('saved_at', '—')}",
                f"Technician: {record.get('technician', '—')}",
                f"Hydrometer type: {r.get('hydrometer_type', '—')}",
            ]
            n_r = len(r.get("readings") or [])
            if n_r:
                lines.append(f"Readings: {n_r}")
            for lbl_txt, key in (
                ("Clay", "pct_clay"),
                ("Silt", "pct_silt"),
                ("Sand", "pct_sand"),
            ):
                v = r.get(key)
                if isinstance(v, (int, float)):
                    lines.append(f"{lbl_txt}: {v:.1f} %")
            cls = r.get("usda_class")
            if cls:
                lines.append(f"USDA class: {cls}")
            if record.get("edit_history"):
                lines.append(f"Previous edits: {len(record['edit_history'])}")

            box = QFrame()
            box.setStyleSheet(
                "QFrame { background-color: #efe8d4; border: 1px solid #ddd5bb; "
                "border-left: 3px solid #2a4a33; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            for s in lines:
                lbl = QLabel(s)
                lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 13px; color: #1c1a15;"
                )
                bl.addWidget(lbl)
            layout.addWidget(box)

            actions = QHBoxLayout()

            preview_btn = QPushButton("Preview PDF")
            preview_btn.setObjectName("secondary")
            preview_btn.setToolTip(
                "Open the generated hydrometer report in your default PDF viewer."
            )
            preview_btn.clicked.connect(self._preview_hydrometer_pdf)

            edit_btn = QPushButton("Edit (with audit)")
            edit_btn.clicked.connect(self._launch_hydrometer_dialog)

            actions.addStretch()
            actions.addWidget(preview_btn)
            actions.addWidget(edit_btn)
            layout.addLayout(actions)

        layout.addStretch()
        return w

    def _launch_hydrometer_dialog(self) -> None:
        key = f"{self._project.id}::{self._sample.label}"
        existing = _HYD_ACTIVE.get(key)
        if existing is not None and existing.isVisible():
            existing.raise_()
            existing.activateWindow()
            return
        dlg = HydrometerDataEntryDialog(self._project, self._sample, parent=None)
        _HYD_ACTIVE[key] = dlg

        def _on_done(_result: int) -> None:
            _HYD_ACTIVE.pop(key, None)
            try:
                self._on_hydrometer_finished()
            except RuntimeError:
                pass  # Hub was closed before the dialog finished

        dlg.finished.connect(_on_done)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _on_hydrometer_finished(self) -> None:
        self._render_tabs()
        self.dataChanged.emit(self._project)

    def _open_hydrometer_monitor(self) -> None:
        from ..tests.hydrometer.monitor import open_monitor
        open_monitor(parent=None)

    def _build_laser_psa_tab(self) -> QWidget:
        """Summary + Run/Edit actions for Laser PSA."""
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        record = laser_storage.load_record(self._project, self._sample.label)

        head = QLabel("Particle Size — Laser Refractometry")
        head.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        layout.addWidget(head)

        if record is None:
            msg = QLabel(
                "No laser PSA data recorded yet. "
                "Click “Run test” to load CSV file(s) and compute results."
            )
            msg.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; color: #6a6758;"
            )
            msg.setWordWrap(True)
            layout.addWidget(msg)

            actions = QHBoxLayout()
            run_btn = QPushButton("▶  Run test")
            run_btn.clicked.connect(self._launch_laser_psa_dialog)
            actions.addStretch()
            actions.addWidget(run_btn)
            layout.addLayout(actions)
        else:
            r = record.get("results", {})
            lines = [
                f"Saved: {record.get('saved_at', '—')}",
                f"Technician: {record.get('technician', '—')}",
                f"Source files: {len(record.get('inputs', {}).get('files') or [])}",
            ]
            d = r.get("d_values") or {}
            for key, label in (("10", "D10"), ("50", "D50"), ("90", "D90")):
                v = d.get(key)
                if v is not None:
                    lines.append(f"{label}: {v:.2f} µm")
            for key, label in (("pct_clay", "Clay"), ("pct_silt", "Silt"), ("pct_sand", "Sand")):
                v = r.get(key)
                if isinstance(v, (int, float)):
                    lines.append(f"{label}: {v:.1f} %")
            if r.get("porosity") is not None:
                lines.append(f"Porosity: {r['porosity']:.4f}")
            if record.get("edit_history"):
                lines.append(f"Previous edits: {len(record['edit_history'])}")

            box = QFrame()
            box.setStyleSheet(
                "QFrame { background-color: #efe8d4; border: 1px solid #ddd5bb; "
                "border-left: 3px solid #2a4a33; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            for s in lines:
                lbl = QLabel(s)
                lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 13px; color: #1c1a15;"
                )
                bl.addWidget(lbl)
            layout.addWidget(box)

            actions = QHBoxLayout()
            preview_btn = QPushButton("Preview PDF")
            preview_btn.setObjectName("secondary")
            preview_btn.setToolTip("Open the Laser PSA report in your default PDF viewer.")
            preview_btn.clicked.connect(self._preview_laser_psa_pdf)
            edit_btn = QPushButton("Edit (with audit)")
            edit_btn.clicked.connect(self._launch_laser_psa_dialog)
            actions.addStretch()
            actions.addWidget(preview_btn)
            actions.addWidget(edit_btn)
            layout.addLayout(actions)

        layout.addStretch()
        return w

    def _launch_laser_psa_dialog(self) -> None:
        dlg = LaserPSADataEntryDialog(self._project, self._sample, parent=self)
        dlg.finished.connect(lambda _result: self._on_laser_psa_finished())
        dlg.exec()

    def _on_laser_psa_finished(self) -> None:
        self._render_tabs()
        self.dataChanged.emit(self._project)

    def _preview_laser_psa_pdf(self) -> None:
        import os
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        path = laser_report.report_path(self._project, self._sample.label)
        record = laser_storage.load_record(self._project, self._sample.label)
        if record is None:
            QMessageBox.information(
                self, "No data yet",
                "There is no Laser PSA record for this sample yet.",
            )
            return

        if not path.is_file():
            try:
                laser_report.generate_report(self._project, self._sample, record)
            except Exception as e:  # noqa: BLE001
                QMessageBox.critical(
                    self, "Could not generate PDF",
                    f"Report generation failed:\n\n{e}",
                )
                return

        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if not opened:
            try:
                os.startfile(str(path))  # type: ignore[attr-defined]  # Windows
            except OSError as e:
                QMessageBox.warning(
                    self, "Could not open PDF",
                    f"Generated at {path}\n\nYour OS refused to open it automatically: {e}",
                )

    def _build_sieve_analysis_tab(self) -> QWidget:
        """Summary + Run/Edit actions for Sieve Analysis."""
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        record = sieve_storage.load_record(self._project, self._sample.label)

        head = QLabel("Sieve Analysis  ·  ASTM D422")
        head.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;"
        )
        layout.addWidget(head)

        if record is None:
            msg = QLabel(
                "No sieve data recorded yet. Click “Run test” to begin data entry.\n\n"
                "You may link this test to a hydrometer record (washed material or "
                "separate portion) or run it standalone."
            )
            msg.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; color: #6a6758;"
            )
            msg.setWordWrap(True)
            layout.addWidget(msg)

            actions = QHBoxLayout()
            run_btn = QPushButton("▶  Run test")
            run_btn.clicked.connect(self._launch_sieve_analysis_dialog)
            actions.addStretch()
            actions.addWidget(run_btn)
            layout.addLayout(actions)
        else:
            r = record.get("results", {})
            inp = record.get("inputs", {})
            lines = [
                f"Saved: {record.get('saved_at', '—')}",
                f"Technician: {record.get('technician', '—')}",
            ]
            from ..tests.sieve_analysis.protocol import MATERIAL_SOURCE_LABELS
            src = inp.get("material_source", "standalone")
            lines.append(f"Material source: {MATERIAL_SOURCE_LABELS.get(src, src)}")
            n_rows = len(r.get("rows") or [])
            if n_rows:
                lines.append(f"Sieves: {n_rows}")
            recovery = r.get("recovery_pct")
            if isinstance(recovery, (int, float)):
                lines.append(f"Recovery: {recovery:.1f} %")
            for lbl_txt, key in (("D10", "D10"), ("D60", "D60"), ("Cu", "Cu"), ("Cc", "Cc")):
                v = r.get(key)
                if isinstance(v, (int, float)):
                    lines.append(f"{lbl_txt}: {v}")
            if record.get("edit_history"):
                lines.append(f"Previous edits: {len(record['edit_history'])}")

            box = QFrame()
            box.setStyleSheet(
                "QFrame { background-color: #efe8d4; border: 1px solid #ddd5bb; "
                "border-left: 3px solid #2a4a33; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 12)
            bl.setSpacing(4)
            for s in lines:
                lbl = QLabel(s)
                lbl.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 13px; color: #1c1a15;"
                )
                bl.addWidget(lbl)
            layout.addWidget(box)

            if isinstance(recovery, (int, float)) and abs(recovery - 100) > 0.3:
                warn = QLabel(f"Warning: mass recovery {recovery:.1f}% is outside 99.7–100.3% (ASTM D422).")
                warn.setStyleSheet(
                    "font-family: 'Cambria', serif; font-size: 12px; color: #a24518;"
                )
                warn.setWordWrap(True)
                layout.addWidget(warn)

            actions = QHBoxLayout()
            preview_btn = QPushButton("Preview PDF")
            preview_btn.setObjectName("secondary")
            preview_btn.setToolTip("Open the sieve analysis report in your default PDF viewer.")
            preview_btn.clicked.connect(self._preview_sieve_analysis_pdf)
            edit_btn = QPushButton("Edit (with audit)")
            edit_btn.clicked.connect(self._launch_sieve_analysis_dialog)
            actions.addStretch()
            actions.addWidget(preview_btn)
            actions.addWidget(edit_btn)
            layout.addLayout(actions)

        layout.addStretch()
        return w

    def _launch_sieve_analysis_dialog(self) -> None:
        dlg = SieveDataEntryDialog(self._project, self._sample, parent=self)
        dlg.finished.connect(lambda _result: self._on_sieve_analysis_finished())
        dlg.exec()

    def _on_sieve_analysis_finished(self) -> None:
        self._render_tabs()
        self.dataChanged.emit(self._project)

    def _preview_sieve_analysis_pdf(self) -> None:
        """Open the sieve analysis PDF for this sample in the OS default viewer."""
        import os
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        record = sieve_storage.load_record(self._project, self._sample.label)
        if record is None:
            QMessageBox.information(
                self, "No data yet",
                "There is no sieve analysis record for this sample yet.",
            )
            return

        try:
            path = sieve_report.generate_report(self._project, self._sample, record)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(
                self, "Could not generate PDF",
                f"Report generation failed:\n\n{e}",
            )
            return

        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if not opened:
            try:
                os.startfile(str(path))  # type: ignore[attr-defined]  # Windows
            except OSError as e:
                QMessageBox.warning(
                    self, "Could not open PDF",
                    f"Generated at {path}\n\nYour OS refused to open it automatically: {e}",
                )

    def _preview_hydrometer_pdf(self) -> None:
        """Open the hydrometer PDF for this sample in the OS default viewer."""
        import os
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        record = hyd_storage.load_record(self._project, self._sample.label)
        if record is None:
            QMessageBox.information(
                self, "No data yet",
                "There is no hydrometer record for this sample yet.",
            )
            return

        try:
            path = hyd_report.generate_report(self._project, self._sample, record)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(
                self, "Could not generate PDF",
                f"Report generation failed:\n\n{e}",
            )
            return

        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if not opened:
            try:
                os.startfile(str(path))  # type: ignore[attr-defined]  # Windows
            except OSError as e:
                QMessageBox.warning(
                    self, "Could not open PDF",
                    f"Generated at {path}\n\n"
                    f"Your OS refused to open it automatically: {e}",
                )

    # ------------------------------------------------------------------ #
    # Actions                                                            #
    # ------------------------------------------------------------------ #

    def _launch_moisture_dialog(self) -> None:
        dlg = MoistureDataEntryDialog(
            self._project, self._sample, parent=self,
        )
        dlg.recordSaved.connect(self._on_record_saved)
        dlg.exec()

    def _on_record_saved(self) -> None:
        # Re-render the whole set of tabs (cheap, and keeps state honest).
        self._render_tabs()
        self.dataChanged.emit(self._project)

    def _preview_moisture_pdf(self) -> None:
        """Open the MC PDF for this sample in the OS default viewer.

        If the PDF doesn't exist yet (race with a failed earlier
        generation, or user deleted the file manually), regenerate it
        from the on-disk record before opening.
        """
        import os
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        path = mc_report.report_path(self._project, self._sample.label)
        record = mc_storage.load_record(self._project, self._sample.label)
        if record is None:
            QMessageBox.information(
                self, "No data yet",
                "There's no moisture content record for this sample yet.",
            )
            return

        if not path.is_file():
            # Recover: regenerate the PDF from the current record.
            try:
                mc_report.generate_report(self._project, self._sample, record)
            except Exception as e:  # noqa: BLE001
                QMessageBox.critical(
                    self, "Could not generate PDF",
                    f"Report generation failed:\n\n{e}",
                )
                return

        # QDesktopServices.openUrl handles the "open in default app"
        # dance across Windows / macOS / Linux without shelling out.
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if not opened:
            # Fallback: ask the OS explicitly.
            try:
                os.startfile(str(path))  # type: ignore[attr-defined]  # Windows only
            except OSError as e:
                QMessageBox.warning(
                    self, "Could not open PDF",
                    f"Generated at {path}\n\n"
                    f"Your OS refused to open it automatically: {e}",
                )