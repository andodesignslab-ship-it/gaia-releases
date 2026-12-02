"""
Specific Gravity (ASTM D854 Method B) — data-entry dialog.

Sections:
  01 SESSION        — balance picker, technician picker
  02 PYCNOMETER     — sample-level pycnometer picker
  03 SOIL PREP      — dry vs moist; if moist, w from MC or manual entry
  04 DE-AIRING      — vacuum and/or boiling checkboxes (session-level)
  05 REPLICATES     — 1-N runs, dynamically added or removed
  06 NOTES          — free text

Cross-test pull:
  w from this sample's MC record when soil_prep == "moist" and
  w_source == "mc_record". Falls back to manual entry when MC is absent.

Edit flow mirrors Density: reason >= 10 chars + edited-by, snapshot of
previous record appended to edit_history before overwriting.

PDF report is generated in Batch 8 Part C (report.py pending).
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
from ..moisture_content import storage as mc_storage
from . import calc, storage as sg_storage
from . import report as sg_report
from .protocol import BALANCE_READABILITY_G, procedure_guidance


MIN_EDIT_REASON_LEN = 10


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class SpecificGravityDataEntryDialog(QDialog):
    """Dialog for Specific Gravity (D854 Method B) data entry."""

    def __init__(
        self,
        project: Project,
        sample: Sample,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._sample = sample
        self._existing = sg_storage.load_record(project, sample.label)
        self._is_edit = self._existing is not None

        self._w_pulled = self._lookup_w_from_mc()
        self._run_data: list[dict[str, Any]] = []

        self.setWindowTitle(
            f"Specific Gravity — {sample.label}"
            + ("  (edit)" if self._is_edit else "")
        )
        self.setMinimumSize(760, 840)
        self.setModal(True)

        self._build_ui()

        if self._existing is not None:
            self._populate_from_record(self._existing)
        else:
            self._add_run_frame()
            self._refresh_remove_buttons()

    # ------------------------------------------------------------------ #
    # UI                                                                  #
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
        layout.addWidget(self._build_pycnometer_section())
        layout.addWidget(self._build_soil_prep_section())
        layout.addWidget(self._build_deairing_section())
        layout.addWidget(self._build_replicates_section())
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
        title = QLabel(f"Specific Gravity — {self._sample.label}")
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

        bal_lbl = QLabel("BALANCE")
        bal_lbl.setStyleSheet(self._small_cap_style())
        balances = [e for e in self._project.equipment if e.kind == "balance"]
        self._balance_combo = QComboBox()
        if not balances:
            self._balance_combo.addItem(
                "No balances registered — add one in the equipment registry", ""
            )
            self._balance_combo.setEnabled(False)
        else:
            for eq in balances:
                self._balance_combo.addItem(
                    f"{eq.label}   ·   "
                    f"{eq.specs.get('model', '—')}   ·   "
                    f"±{eq.specs.get('readability_g', '?')} g",
                    eq.id,
                )
        body.addWidget(bal_lbl)
        body.addWidget(self._balance_combo)

        tech_lbl = QLabel("TECHNICIAN")
        tech_lbl.setStyleSheet(self._small_cap_style())
        self._tech_picker = TechnicianPicker(
            self._project.technicians,
            initial=self._project.person_in_charge,
        )
        body.addWidget(tech_lbl)
        body.addWidget(self._tech_picker)

        reminder = QLabel(
            f"Balance readability: ± {BALANCE_READABILITY_G:.2f} g. "
            "All mass entries are enforced to 2 decimal places."
        )
        reminder.setStyleSheet(self._hint_style())
        reminder.setWordWrap(True)
        body.addWidget(reminder)

        return section

    def _build_pycnometer_section(self) -> QFrame:
        section = self._section_frame("02  ·  PYCNOMETER")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        pyc_lbl = QLabel("PYCNOMETER")
        pyc_lbl.setStyleSheet(self._small_cap_style())
        pycnometers = [
            e for e in self._project.equipment if e.kind == "pycnometer"
        ]
        self._pyc_combo = QComboBox()
        if not pycnometers:
            self._pyc_combo.addItem(
                "No pycnometers registered — add one in the equipment registry",
                "",
            )
            self._pyc_combo.setEnabled(False)
        else:
            for eq in pycnometers:
                specs = eq.specs or {}
                mp = specs.get("mp_g", "?")
                vp = specs.get("vp_ml", "?")
                cal = specs.get("calibration_date", "—")
                self._pyc_combo.addItem(
                    f"{eq.label}   ·   Mp {mp} g   ·   "
                    f"Vp {vp} mL   ·   cal {cal}",
                    eq.id,
                )
        body.addWidget(pyc_lbl)
        body.addWidget(self._pyc_combo)

        hint = QLabel(
            "The pycnometer must be calibrated (Mp and Vp on record). "
            "Register it in the equipment registry before data entry."
        )
        hint.setStyleSheet(self._hint_style())
        hint.setWordWrap(True)
        body.addWidget(hint)

        return section

    def _build_soil_prep_section(self) -> QFrame:
        section = self._section_frame("03  ·  SOIL PREPARATION")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        prep_lbl = QLabel("SPECIMEN TYPE")
        prep_lbl.setStyleSheet(self._small_cap_style())
        body.addWidget(prep_lbl)

        radio_style = self._radio_style()

        self._prep_dry_radio = QRadioButton(
            "Oven-dried soil (default — D854 §6.4)"
        )
        self._prep_moist_radio = QRadioButton(
            "Moist soil — natural water content (w required)"
        )
        self._prep_dry_radio.setChecked(True)
        for r in (self._prep_dry_radio, self._prep_moist_radio):
            r.setStyleSheet(radio_style)

        prep_group = QButtonGroup(self)
        prep_group.addButton(self._prep_dry_radio)
        prep_group.addButton(self._prep_moist_radio)
        self._prep_moist_radio.toggled.connect(self._on_prep_changed)

        body.addWidget(self._prep_dry_radio)
        body.addWidget(self._prep_moist_radio)

        # w source sub-panel (shown only for moist prep)
        self._w_host = QWidget()
        w_layout = QVBoxLayout(self._w_host)
        w_layout.setContentsMargins(24, 8, 0, 4)
        w_layout.setSpacing(8)

        w_src_lbl = QLabel("WATER CONTENT SOURCE")
        w_src_lbl.setStyleSheet(self._small_cap_style())
        w_layout.addWidget(w_src_lbl)

        if self._w_pulled is not None:
            w_val, w_meta = self._w_pulled
            mc_text = (
                f"Use MC record: w = {w_val:.2f} %   ·   "
                f"recorded {w_meta.get('saved_at', '—')} by "
                f"{w_meta.get('technician', '—')}"
            )
        else:
            mc_text = "MC record not available for this sample"

        self._w_source_mc_radio = QRadioButton(mc_text)
        self._w_source_manual_radio = QRadioButton(
            "Enter w manually"
            + (" (overrides MC)" if self._w_pulled is not None else "")
        )

        if self._w_pulled is not None:
            self._w_source_mc_radio.setChecked(True)
        else:
            self._w_source_mc_radio.setEnabled(False)
            self._w_source_manual_radio.setChecked(True)

        for r in (self._w_source_mc_radio, self._w_source_manual_radio):
            r.setStyleSheet(radio_style)

        w_src_group = QButtonGroup(self)
        w_src_group.addButton(self._w_source_mc_radio)
        w_src_group.addButton(self._w_source_manual_radio)
        self._w_source_manual_radio.toggled.connect(self._on_w_source_changed)

        w_layout.addWidget(self._w_source_mc_radio)
        w_layout.addWidget(self._w_source_manual_radio)

        # Manual w entry widget
        self._w_manual_host = QWidget()
        wm_layout = QVBoxLayout(self._w_manual_host)
        wm_layout.setContentsMargins(0, 4, 0, 0)
        wm_layout.setSpacing(4)
        self._w_manual_spin = QDoubleSpinBox()
        self._w_manual_spin.setDecimals(2)
        self._w_manual_spin.setRange(0.0, 500.0)
        self._w_manual_spin.setSuffix("  %")
        self._w_manual_spin.setSingleStep(0.1)
        wm_layout.addLayout(
            self._labeled_field(
                "Gravimetric water content w", "%", self._w_manual_spin,
                hint="Enter the measured w (%) for this specimen.",
            )
        )
        w_layout.addWidget(self._w_manual_host)

        # Initial visibility: manual host shown only when manual radio is checked
        self._w_manual_host.setVisible(self._w_source_manual_radio.isChecked())
        self._w_host.hide()

        body.addWidget(self._w_host)
        return section

    def _build_deairing_section(self) -> QFrame:
        section = self._section_frame("04  ·  DE-AIRING")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        deair_lbl = QLabel("METHODS USED  (check all that apply)")
        deair_lbl.setStyleSheet(self._small_cap_style())
        body.addWidget(deair_lbl)

        check_style = self._checkbox_style()
        self._vacuum_check = QCheckBox(
            "Vacuum (≥ 2 hours, with periodic agitation)"
        )
        self._boiling_check = QCheckBox(
            "Boiling (≥ 2 hours gentle boil, cooled before measurement)"
        )
        for cb in (self._vacuum_check, self._boiling_check):
            cb.setStyleSheet(check_style)
            body.addWidget(cb)

        warn_lbl = QLabel(
            "D854 Method B requires at least one de-airing method. "
            "If neither is checked, GAIA will save the record and flag a warning."
        )
        warn_lbl.setStyleSheet(self._hint_style())
        warn_lbl.setWordWrap(True)
        body.addWidget(warn_lbl)

        return section

    def _build_replicates_section(self) -> QFrame:
        section = self._section_frame("05  ·  REPLICATE RUNS")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        info_lbl = QLabel(
            "Enter at least one run. D854 §11.5 requires duplicates to agree "
            "within 0.06 Gs units — add a second run to verify replication."
        )
        info_lbl.setStyleSheet(self._hint_style())
        info_lbl.setWordWrap(True)
        body.addWidget(info_lbl)

        self._runs_host = QWidget()
        self._runs_layout = QVBoxLayout(self._runs_host)
        self._runs_layout.setContentsMargins(0, 4, 0, 4)
        self._runs_layout.setSpacing(12)
        body.addWidget(self._runs_host)

        add_btn = QPushButton("+ Add replicate")
        add_btn.setObjectName("secondary")
        add_btn.clicked.connect(self._on_add_run)
        add_row = QHBoxLayout()
        add_row.addStretch()
        add_row.addWidget(add_btn)
        body.addLayout(add_row)

        return section

    def _build_notes_section(self) -> QFrame:
        section = self._section_frame("06  ·  NOTES  (optional)")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]
        self._notes_input = QLineEdit()
        self._notes_input.setPlaceholderText(
            "Observations, anomalies, deviations from the protocol."
        )
        body.addWidget(self._notes_input)
        return section

    # ---- Run frame management ----------------------------------------- #

    def _add_run_frame(self, run_inputs: dict[str, Any] | None = None) -> None:
        idx = len(self._run_data)
        is_moist = self._prep_moist_radio.isChecked()

        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #efe8d4; "
            "border: 1px solid #ddd5bb; border-radius: 4px; }"
        )
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(14, 12, 14, 12)
        fl.setSpacing(10)

        header_row = QHBoxLayout()
        run_num_lbl = QLabel(f"RUN {idx + 1}")
        run_num_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 12px; font-weight: 600; letter-spacing: 2px; "
            "color: #1c1a15;"
        )
        remove_btn = QPushButton("Remove")
        remove_btn.setObjectName("secondary")
        remove_btn.setFixedWidth(80)
        header_row.addWidget(run_num_lbl)
        header_row.addStretch()
        header_row.addWidget(remove_btn)
        fl.addLayout(header_row)

        # Dry soil mass (shown for dry prep)
        m_s_host = QWidget()
        m_s_lay = QVBoxLayout(m_s_host)
        m_s_lay.setContentsMargins(0, 0, 0, 0)
        m_s_spin = self._make_mass_spin()
        m_s_lay.addLayout(
            self._labeled_field(
                "Mass of dry soil (M_s)", "g", m_s_spin,
                hint="Oven-dried specimen mass placed in the pycnometer.",
            )
        )

        # Moist soil mass (shown for moist prep)
        m_moist_host = QWidget()
        m_moist_lay = QVBoxLayout(m_moist_host)
        m_moist_lay.setContentsMargins(0, 0, 0, 0)
        m_moist_spin = self._make_mass_spin()
        m_moist_lay.addLayout(
            self._labeled_field(
                "Mass of moist soil (M_moist)", "g", m_moist_spin,
                hint="Mass of the moist soil placed in the pycnometer.",
            )
        )

        fl.addWidget(m_s_host)
        fl.addWidget(m_moist_host)
        m_s_host.setVisible(not is_moist)
        m_moist_host.setVisible(is_moist)

        # Common fields
        m_pw_spin = self._make_mass_spin()
        fl.addLayout(
            self._labeled_field(
                "Mass of pycnometer + water at test temp (M_pw,t)", "g", m_pw_spin,
                hint=(
                    "Read from the pycnometer calibration curve, or "
                    "computed from calibrated Mp + Vp × ρ_water(t)."
                ),
            )
        )

        m_pws_spin = self._make_mass_spin()
        fl.addLayout(
            self._labeled_field(
                "Mass of pycnometer + water + soil at test temp (M_pws,t)", "g",
                m_pws_spin,
                hint="Weigh after de-airing and after temperature has stabilised.",
            )
        )

        temp_start_spin = self._make_temp_spin()
        fl.addLayout(
            self._labeled_field(
                "Temperature at start of test", "°C", temp_start_spin,
                hint=(
                    "Temperature of the pycnometer-water-soil mixture "
                    "before mass measurement."
                ),
            )
        )

        temp_end_spin = self._make_temp_spin()
        fl.addLayout(
            self._labeled_field(
                "Temperature at end of test", "°C", temp_end_spin,
                hint="Used for the K-factor lookup. D854 K-table covers 15–30 °C.",
            )
        )

        run_dict: dict[str, Any] = {
            "frame": frame,
            "run_num_lbl": run_num_lbl,
            "remove_btn": remove_btn,
            "m_s_host": m_s_host,
            "m_s_spin": m_s_spin,
            "m_moist_host": m_moist_host,
            "m_moist_spin": m_moist_spin,
            "m_pw_spin": m_pw_spin,
            "m_pws_spin": m_pws_spin,
            "temp_start_spin": temp_start_spin,
            "temp_end_spin": temp_end_spin,
        }
        remove_btn.clicked.connect(
            lambda _, rd=run_dict: self._on_remove_run(rd)
        )

        self._run_data.append(run_dict)
        self._runs_layout.addWidget(frame)

        if run_inputs:
            self._populate_run_frame(run_dict, run_inputs)

    def _on_add_run(self) -> None:
        self._add_run_frame()
        self._refresh_remove_buttons()

    def _on_remove_run(self, run_dict: dict[str, Any]) -> None:
        if len(self._run_data) <= 1:
            return
        self._run_data.remove(run_dict)
        run_dict["frame"].deleteLater()
        self._refresh_remove_buttons()
        self._refresh_run_numbers()

    def _refresh_remove_buttons(self) -> None:
        many = len(self._run_data) > 1
        for rd in self._run_data:
            rd["remove_btn"].setVisible(many)

    def _refresh_run_numbers(self) -> None:
        for i, rd in enumerate(self._run_data):
            rd["run_num_lbl"].setText(f"RUN {i + 1}")

    def _populate_run_frame(
        self, run_dict: dict[str, Any], run_in: dict[str, Any]
    ) -> None:
        for src_key, widget_key in (
            ("m_s_g",        "m_s_spin"),
            ("m_moist_g",    "m_moist_spin"),
            ("m_pw_t_g",     "m_pw_spin"),
            ("m_pws_t_g",    "m_pws_spin"),
            ("temp_start_c", "temp_start_spin"),
            ("temp_end_c",   "temp_end_spin"),
        ):
            v = run_in.get(src_key)
            if isinstance(v, (int, float)):
                run_dict[widget_key].setValue(float(v))

    # ---- Toggles ------------------------------------------------------ #

    def _on_prep_changed(self) -> None:
        is_moist = self._prep_moist_radio.isChecked()
        self._w_host.setVisible(is_moist)
        for rd in self._run_data:
            rd["m_s_host"].setVisible(not is_moist)
            rd["m_moist_host"].setVisible(is_moist)

    def _on_w_source_changed(self) -> None:
        self._w_manual_host.setVisible(self._w_source_manual_radio.isChecked())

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
        lbl = QLabel(f"{label.upper()}   ({unit})")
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
        spin.setRange(0.0, 1_000_000.0)
        spin.setSuffix("  g")
        spin.setSingleStep(0.01)
        return spin

    def _make_temp_spin(self) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setDecimals(1)
        spin.setRange(15.0, 30.0)
        spin.setSuffix("  °C")
        spin.setSingleStep(0.1)
        spin.setValue(20.0)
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
            "QRadioButton:disabled { color: #8f8a76; }"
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
    # Cross-test pull                                                     #
    # ------------------------------------------------------------------ #

    def _lookup_w_from_mc(self) -> tuple[float, dict[str, Any]] | None:
        rec = mc_storage.load_record(self._project, self._sample.label)
        if rec is None:
            return None
        results = rec.get("results", {})
        w = results.get("gravimetric_water_content_pct")
        if not isinstance(w, (int, float)):
            return None
        return float(w), {
            "saved_at": rec.get("saved_at"),
            "technician": rec.get("technician"),
        }

    # ------------------------------------------------------------------ #
    # Populate (edit mode)                                               #
    # ------------------------------------------------------------------ #

    def _populate_from_record(self, record: dict[str, Any]) -> None:
        inputs = record.get("inputs", {})

        # Balance
        bal_id = record.get("balance_equipment_id", "")
        if bal_id:
            for i in range(self._balance_combo.count()):
                if self._balance_combo.itemData(i) == bal_id:
                    self._balance_combo.setCurrentIndex(i)
                    break

        # Technician
        self._tech_picker.set_value(record.get("technician", ""))

        # Pycnometer
        pyc_id = inputs.get("pycnometer_equipment_id", "")
        if pyc_id:
            for i in range(self._pyc_combo.count()):
                if self._pyc_combo.itemData(i) == pyc_id:
                    self._pyc_combo.setCurrentIndex(i)
                    break

        # Soil prep (fires _on_prep_changed via toggled signal)
        if inputs.get("soil_prep") == "moist":
            self._prep_moist_radio.setChecked(True)
            w_source = inputs.get("moist_w_pct_source")
            if w_source == "manual" or not self._w_source_mc_radio.isEnabled():
                self._w_source_manual_radio.setChecked(True)
                self._w_manual_host.setVisible(True)
            else:
                self._w_source_mc_radio.setChecked(True)
                self._w_manual_host.setVisible(False)
            w_pct = inputs.get("moist_w_pct")
            if isinstance(w_pct, (int, float)):
                self._w_manual_spin.setValue(float(w_pct))
        else:
            self._prep_dry_radio.setChecked(True)

        # De-airing
        self._vacuum_check.setChecked(bool(inputs.get("deairing_vacuum", False)))
        self._boiling_check.setChecked(bool(inputs.get("deairing_boiling", False)))

        # Runs — clear the initial empty run, then rebuild from record
        for rd in list(self._run_data):
            rd["frame"].deleteLater()
        self._run_data.clear()

        runs = inputs.get("runs") or []
        for run_in in runs:
            self._add_run_frame(run_in)
        if not self._run_data:
            self._add_run_frame()

        self._refresh_remove_buttons()
        self._refresh_run_numbers()

        # Notes
        self._notes_input.setText(inputs.get("notes", ""))

    # ------------------------------------------------------------------ #
    # Validation                                                         #
    # ------------------------------------------------------------------ #

    def _collect_errors(self) -> list[str]:
        errs: list[str] = []

        if not self._balance_combo.currentData():
            errs.append(
                "Select a balance. Add one in the equipment registry if none exist."
            )

        if not self._pyc_combo.currentData():
            errs.append(
                "Select a pycnometer. Register one in the equipment registry "
                "if none exist."
            )

        if not self._tech_picker.value():
            errs.append("Select or enter a technician.")

        is_moist = self._prep_moist_radio.isChecked()
        if is_moist and self._w_source_manual_radio.isChecked():
            if self._w_manual_spin.value() <= 0:
                errs.append("Moist prep: enter a positive water content w (%).")

        if not self._run_data:
            errs.append("At least one replicate run is required.")

        for i, rd in enumerate(self._run_data):
            n = i + 1
            if is_moist:
                if rd["m_moist_spin"].value() <= 0:
                    errs.append(f"Run {n}: M_moist must be > 0.")
            else:
                if rd["m_s_spin"].value() <= 0:
                    errs.append(f"Run {n}: M_s (dry soil mass) must be > 0.")
            if rd["m_pw_spin"].value() <= 0:
                errs.append(f"Run {n}: M_pw,t must be > 0.")
            if rd["m_pws_spin"].value() <= 0:
                errs.append(f"Run {n}: M_pws,t must be > 0.")

        return errs

    # ------------------------------------------------------------------ #
    # Inputs assembly                                                    #
    # ------------------------------------------------------------------ #

    def _collect_inputs(self) -> dict[str, Any]:
        is_moist = self._prep_moist_radio.isChecked()
        vac = self._vacuum_check.isChecked()
        boil = self._boiling_check.isChecked()
        pyc_id = self._pyc_combo.currentData() or ""

        runs: list[dict[str, Any]] = []
        for rd in self._run_data:
            run: dict[str, Any] = {
                "pycnometer_id": pyc_id,
                "m_pw_t_g":      round(rd["m_pw_spin"].value(), 2),
                "m_pws_t_g":     round(rd["m_pws_spin"].value(), 2),
                "temp_start_c":  round(rd["temp_start_spin"].value(), 1),
                "temp_end_c":    round(rd["temp_end_spin"].value(), 1),
                "deairing_vacuum":  vac,
                "deairing_boiling": boil,
            }
            if is_moist:
                run["m_moist_g"] = round(rd["m_moist_spin"].value(), 2)
            else:
                run["m_s_g"] = round(rd["m_s_spin"].value(), 2)
            runs.append(run)

        inputs: dict[str, Any] = {
            "soil_prep": "moist" if is_moist else "dry",
            "pycnometer_equipment_id": pyc_id,
            "deairing_vacuum": vac,
            "deairing_boiling": boil,
            "runs": runs,
            "notes": self._notes_input.text().strip(),
        }

        if is_moist:
            if self._w_source_manual_radio.isChecked():
                inputs["moist_w_pct_source"] = "manual"
                inputs["moist_w_pct"] = round(self._w_manual_spin.value(), 2)
            else:
                inputs["moist_w_pct_source"] = "mc_record"

        return inputs

    def _collect_w_for_calc(self) -> float | None:
        if not self._prep_moist_radio.isChecked():
            return None
        if self._w_source_manual_radio.isChecked():
            v = self._w_manual_spin.value()
            return v if v > 0 else None
        return self._w_pulled[0] if self._w_pulled is not None else None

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
        w_pct = self._collect_w_for_calc()
        result = calc.compute_specific_gravity(inputs, w_pct_from_mc=w_pct)

        balance_id = self._balance_combo.currentData() or ""

        if self._is_edit:
            reason = self._prompt_edit_reason()
            if reason is None:
                return
            edited_by = self._prompt_edited_by()
            if edited_by is None:
                return
            assert self._existing is not None
            sg_storage.append_edit_snapshot(
                self._existing,
                new_inputs=inputs,
                new_results=result.to_dict(),
                new_technician=self._tech_picker.value(),
                edited_at=_now_iso(),
                edited_by=edited_by,
                reason=reason,
                new_balance_equipment_id=balance_id,
            )
            sg_storage.save_record(
                self._project, self._sample.label, self._existing
            )
            saved_record = self._existing
        else:
            saved_record = sg_storage.build_new_record(
                sample_label=self._sample.label,
                soil_type=self._sample.soil_type,
                inputs=inputs,
                results=result.to_dict(),
                technician=self._tech_picker.value(),
                saved_at=_now_iso(),
                balance_equipment_id=balance_id,
            )
            sg_storage.save_record(
                self._project, self._sample.label, saved_record
            )

        try:
            sg_report.generate_report(self._project, self._sample, saved_record)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(
                self, "Report generation failed",
                "The measurement was saved successfully, but the PDF "
                f"report could not be regenerated:\n\n{e}\n\n"
                "You can retry from the sample's data hub.",
            )

        QMessageBox.information(self, "Saved", self._format_summary(result))
        self.accept()

    def _format_summary(self, r: calc.SpecificGravityResult) -> str:
        lines: list[str] = []

        if r.gs_at_20c_reported is not None:
            lines.append(f"Gs(20°C) reported = {r.gs_at_20c_reported:.4f}")
        else:
            lines.append(
                "Gs(20°C) = could not be computed — check run inputs"
            )

        if r.n_runs_total > 1:
            lines.append(f"Replicates: {r.n_runs_valid}/{r.n_runs_total} valid")
            if r.gs_at_20c_range is not None:
                lines.append(f"Range:      {r.gs_at_20c_range:.4f}")
            if r.gs_at_20c_stddev is not None:
                lines.append(f"Std dev:    {r.gs_at_20c_stddev:.4f}")
            if r.range_exceeds_tolerance:
                lines.append(
                    "Warning: range > 0.06 — replicates exceed D854 tolerance"
                )

        if r.w_source == "mc_record" and r.w_used_pct is not None:
            lines.append(f"w used: {r.w_used_pct:.2f} %  (from MC record)")
        elif r.w_source == "manual" and r.w_used_pct is not None:
            lines.append(f"w used: {r.w_used_pct:.2f} %  (manual entry)")

        all_warnings: list[str] = list(r.warnings)
        for run_r in r.runs:
            all_warnings.extend(run_r.warnings)

        if all_warnings:
            lines.append("")
            lines.append("Warnings:")
            for w in all_warnings:
                lines.append(f"  •  {w}")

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
