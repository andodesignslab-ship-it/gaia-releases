"""
Density (ASTM D7263-21 Method A) — data-entry dialog.

One dialog covers four sections: ρ_wet (always required), Max density
(D4253, toggle), Min density (D4254, toggle), and Theoretical max
(toggle, pulls Gs from SG record when one exists).

Cross-test pulls:
  - w (gravimetric water content) from this sample's MC record →
    drives ρ_d. If missing, ρ_wet still saves and ρ_d shows "Pending."
  - Gs from this sample's SG record → drives ρ_d,tmax. SG module is
    a stub right now, so this pull always reports "not available" until
    SG is built — Density still saves correctly.

Edit flow mirrors MC: reason ≥ 10 chars + edited-by, snapshot of the
previous record appended to edit_history before overwriting.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, QDateTime
from PySide6.QtGui import QFont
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
    QDateTimeEdit,
    QMessageBox,
    QInputDialog,
    QSizePolicy,
)

from ...models import Project, Sample
from ...ui.technician_picker import TechnicianPicker
from ..moisture_content import storage as mc_storage
from ..specific_gravity import storage as sg_storage   # stub returning None

from . import calc, storage as d_storage
from . import report as d_report
from .protocol import (
    GEOMETRY_MODES,
    GEOMETRY_FIELD_SPECS,
    BALANCE_READABILITY_G,
    procedure_guidance,
)


MIN_EDIT_REASON_LEN = 10


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


# -----------------------------------------------------------------------------
# Dialog
# -----------------------------------------------------------------------------

class DensityDataEntryDialog(QDialog):
    """Dialog for the four-section Density form."""

    def __init__(
        self,
        project: Project,
        sample: Sample,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._sample = sample
        self._existing = d_storage.load_record(project, sample.label)
        self._is_edit = self._existing is not None

        # Cross-test pulls — looked up once at open time.
        self._w_pulled = self._lookup_w_from_mc()
        self._gs_pulled = self._lookup_gs_from_sg()
        self._mc_bulk = self._lookup_bulk_from_mc()

        self.setWindowTitle(
            f"Density — {sample.label}"
            + ("  (edit)" if self._is_edit else "")
        )
        self.setMinimumSize(760, 800)
        self.setModal(True)

        # Widget handles
        self._wet_widgets: dict[str, QDoubleSpinBox] = {}
        self._wet_geom_widgets: dict[str, QDoubleSpinBox] = {}
        self._max_widgets: dict[str, QDoubleSpinBox] = {}
        self._min_widgets: dict[str, QDoubleSpinBox] = {}
        self._min_custom_widgets: dict[str, QDoubleSpinBox] = {}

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
        layout.addWidget(self._build_session_section())
        layout.addWidget(self._build_wet_bulk_section())
        layout.addWidget(self._build_dry_bulk_summary())
        layout.addWidget(self._build_max_density_section())
        layout.addWidget(self._build_min_density_section())
        layout.addWidget(self._build_tmax_section())
        layout.addWidget(self._build_notes_section())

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

    # ---- Section builders ------------------------------------------- #

    def _build_header(self) -> QWidget:
        head = QFrame()
        layout = QVBoxLayout(head)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        eyebrow = QLabel(f"§ {self._project.code}")
        eyebrow.setObjectName("eyebrow")
        title = QLabel(f"Density — {self._sample.label}")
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
                "font-family: 'Cambria', serif; font-size: 12px; "
                "color: #1c1a15;"
            )
            lbl.setWordWrap(True)
            layout.addWidget(lbl)

        return frame

    def _build_session_section(self) -> QFrame:
        section = self._section_frame("01  ·  SESSION")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        # Balance picker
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

        # Technician picker
        tech_lbl = QLabel("TECHNICIAN")
        tech_lbl.setStyleSheet(self._small_cap_style())
        self._tech_picker = TechnicianPicker(
            self._project.technicians,
            initial=self._project.person_in_charge,
        )
        body.addWidget(tech_lbl)
        body.addWidget(self._tech_picker)

        # Reminder of balance precision
        reminder = QLabel(
            f"Balance readability: ± {BALANCE_READABILITY_G:.2f} g. "
            "All mass entries are enforced to 2 decimal places."
        )
        reminder.setStyleSheet(self._hint_style())
        reminder.setWordWrap(True)
        body.addWidget(reminder)

        return section

    def _build_wet_bulk_section(self) -> QFrame:
        section = self._section_frame("02  ·  WET BULK DENSITY  (ρ_wet)")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        # Sub-specimen label
        ss_lbl = QLabel("SUB-SPECIMEN LABEL  (optional)")
        ss_lbl.setStyleSheet(self._small_cap_style())
        self._wet_sub_specimen = QLineEdit()
        self._wet_sub_specimen.setPlaceholderText(
            "e.g. 'primary' or 'S-001a' — distinguishes if multiple "
            "ρ_wet runs exist for this sample"
        )
        body.addWidget(ss_lbl)
        body.addWidget(self._wet_sub_specimen)

        # Source of ρ_wet / ρ_d: ring measured here, or the MC record
        # (only when MC measured the specimen volume → volumetric w exists).
        src_lbl = QLabel("WET / DRY DENSITY SOURCE")
        src_lbl.setStyleSheet(self._small_cap_style())
        self._wet_source_combo = QComboBox()
        self._wet_source_combo.addItem("Measured here — ring geometry + masses", "ring")
        self._wet_source_combo.addItem(
            "From Moisture Content record (MC measured volume → volumetric w)",
            "mc_record",
        )
        if self._mc_bulk is None:
            item = self._wet_source_combo.model().item(1)
            item.setEnabled(False)
            self._wet_source_combo.setItemData(
                1, "Not available: the MC record for this sample has no "
                   "measured specimen volume / volumetric water content.",
                Qt.ToolTipRole,
            )
        body.addWidget(src_lbl)
        body.addWidget(self._wet_source_combo)

        self._mc_bulk_lbl = QLabel()
        self._mc_bulk_lbl.setWordWrap(True)
        self._mc_bulk_lbl.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 13px; color: #1c1a15;"
        )
        if self._mc_bulk is not None:
            mb = self._mc_bulk
            self._mc_bulk_lbl.setText(
                f"<b>From MC:</b> ρ_wet = {mb['wet_bulk_density_g_cm3']:.3f} g/cm³   ·   "
                f"ρ_d = {mb['dry_bulk_density_g_cm3']:.3f} g/cm³   ·   "
                f"V = {mb['volume_cm3']:.2f} cm³   ·   "
                f"θv = {mb['volumetric_water_content_pct']:.2f} %"
            )
        body.addWidget(self._mc_bulk_lbl)

        # Everything below belongs to the ring route.
        self._ring_host = QWidget()
        ring_layout = QVBoxLayout(self._ring_host)
        ring_layout.setContentsMargins(0, 0, 0, 0)
        ring_layout.setSpacing(8)

        # Geometry mode picker
        gm_lbl = QLabel("RING GEOMETRY")
        gm_lbl.setStyleSheet(self._small_cap_style())
        self._wet_geom_combo = QComboBox()
        for mode in GEOMETRY_MODES:
            self._wet_geom_combo.addItem(mode.label, mode.key)
        self._wet_geom_combo.currentIndexChanged.connect(
            self._render_wet_geom_fields
        )
        ring_layout.addWidget(gm_lbl)
        ring_layout.addWidget(self._wet_geom_combo)

        # Dynamic geometry fields host
        self._wet_geom_host = QWidget()
        self._wet_geom_layout = QVBoxLayout(self._wet_geom_host)
        self._wet_geom_layout.setContentsMargins(0, 4, 0, 4)
        self._wet_geom_layout.setSpacing(8)
        ring_layout.addWidget(self._wet_geom_host)
        self._render_wet_geom_fields()

        # Masses
        mass_grid = QVBoxLayout()
        mass_grid.setSpacing(8)
        for key, label in (
            ("ring_mass_empty_g", "Ring mass (empty)"),
            ("ring_plus_wet_soil_g", "Ring + wet soil"),
        ):
            spin = self._make_mass_spin()
            box = self._labeled_field(label, "g", spin)
            mass_grid.addLayout(box)
            self._wet_widgets[key] = spin
        ring_layout.addLayout(mass_grid)
        body.addWidget(self._ring_host)

        # Saturation toggle → porosity n = (ρ_wet − ρ_d)/ρ_w
        self._saturated_check = QCheckBox(
            "Wet specimen was 100 % saturated (S = 1) — derive porosity "
            "n = (ρ_wet − ρ_d) / ρ_w"
        )
        self._saturated_check.setToolTip(
            "Tick only if every pore was filled with water when the wet mass "
            "was taken (e.g. specimen saturated from below before weighing). "
            "Porosity is then the volume of water per unit volume of soil."
        )
        body.addWidget(self._saturated_check)

        self._wet_source_combo.currentIndexChanged.connect(self._on_wet_source_changed)
        self._on_wet_source_changed()
        return section

    def _wet_source(self) -> str:
        return self._wet_source_combo.currentData() or "ring"

    def _on_wet_source_changed(self, *_a) -> None:
        from_mc = self._wet_source() == "mc_record"
        self._ring_host.setVisible(not from_mc)
        self._mc_bulk_lbl.setVisible(self._mc_bulk is not None)

    def _build_dry_bulk_summary(self) -> QFrame:
        """Read-only summary panel: shows where w is coming from (or
        not coming from), so the user understands why ρ_d may be blank."""
        section = self._section_frame("03  ·  DRY BULK DENSITY  (ρ_d)")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        if self._w_pulled is not None:
            w_val, w_meta = self._w_pulled
            text = (
                f"<b>w from MC:</b> {w_val:.2f} %   ·   "
                f"<i>recorded {w_meta.get('saved_at', '—')} by "
                f"{w_meta.get('technician', '—')}</i>   ·   "
                "ρ_d will be computed automatically on save."
            )
            color = "#1c1a15"
        else:
            text = (
                "<b>Pending — Moisture Content not yet recorded "
                "for this sample.</b>   ρ_wet will save now; ρ_d will "
                "auto-populate the next time you open Density once MC "
                "has been entered."
            )
            color = "#a24518"

        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"font-family: 'Cambria', serif; font-size: 13px; color: {color};"
        )
        lbl.setWordWrap(True)
        body.addWidget(lbl)
        return section

    def _build_max_density_section(self) -> QFrame:
        section = self._section_frame(
            "04  ·  MAXIMUM DRY DENSITY  (ρ_d,max — D4253)"
        )
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        self._max_check = QCheckBox(
            "Include max-density determination — vibratory (D4253)"
        )
        self._max_check.stateChanged.connect(self._on_max_toggled)
        body.addWidget(self._max_check)

        self._max_host = QWidget()
        max_layout = QVBoxLayout(self._max_host)
        max_layout.setContentsMargins(0, 8, 0, 0)
        max_layout.setSpacing(8)

        # Sub-specimen label
        ss_lbl = QLabel("SUB-SPECIMEN LABEL")
        ss_lbl.setStyleSheet(self._small_cap_style())
        self._max_sub_specimen = QLineEdit()
        self._max_sub_specimen.setPlaceholderText(
            "Required — max density is always run on a separate sub-sample."
        )
        max_layout.addWidget(ss_lbl)
        max_layout.addWidget(self._max_sub_specimen)

        # Mold picker (vibratory_mold equipment)
        mold_lbl = QLabel("VIBRATORY MOLD")
        mold_lbl.setStyleSheet(self._small_cap_style())
        molds = [
            e for e in self._project.equipment
            if e.kind == "vibratory_mold"
        ]
        self._max_mold_combo = QComboBox()
        if not molds:
            self._max_mold_combo.addItem(
                "No vibratory molds registered — add one in the equipment registry", ""
            )
            self._max_mold_combo.setEnabled(False)
        else:
            for eq in molds:
                self._max_mold_combo.addItem(
                    f"{eq.label}   ·   "
                    f"empty {eq.specs.get('mass_empty_g', '?')} g",
                    eq.id,
                )
        max_layout.addWidget(mold_lbl)
        max_layout.addWidget(self._max_mold_combo)

        # Volume entered inline per run
        vol_spin = QDoubleSpinBox()
        vol_spin.setDecimals(3)
        vol_spin.setRange(0.0, 1_000_000.0)
        vol_spin.setSuffix("  cm³")
        max_layout.addLayout(self._labeled_field(
            "Mold volume (this run)", "cm³", vol_spin,
            hint="Standard D4253 molds: 2830 cm³ (0.100 ft³) "
                 "or 14,200 cm³ (0.500 ft³).",
        ))
        self._max_widgets["mold_volume_cm3"] = vol_spin

        mass_spin = self._make_mass_spin()
        max_layout.addLayout(self._labeled_field(
            "Mold + compacted dry soil", "g", mass_spin,
        ))
        self._max_widgets["mass_mold_plus_dry_soil_g"] = mass_spin

        self._max_host.hide()
        body.addWidget(self._max_host)
        return section

    def _build_min_density_section(self) -> QFrame:
        section = self._section_frame(
            "05  ·  MINIMUM DRY DENSITY  (ρ_d,min — D4254)"
        )
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        self._min_check = QCheckBox(
            "Include min-density determination — vibratory (D4254)"
        )
        self._min_check.stateChanged.connect(self._on_min_toggled)
        body.addWidget(self._min_check)

        self._min_host = QWidget()
        min_layout = QVBoxLayout(self._min_host)
        min_layout.setContentsMargins(0, 8, 0, 0)
        min_layout.setSpacing(10)

        # Sub-specimen label
        ss_lbl = QLabel("SUB-SPECIMEN LABEL  (optional)")
        ss_lbl.setStyleSheet(self._small_cap_style())
        self._min_sub_specimen = QLineEdit()
        self._min_sub_specimen.setPlaceholderText(
            "Leave blank if using the same specimen as ρ_wet."
        )
        min_layout.addWidget(ss_lbl)
        min_layout.addWidget(self._min_sub_specimen)

        # Mold-source radio: same as max OR custom
        self._min_same_radio = QRadioButton(
            "Use the same mold as the max-density section"
        )
        self._min_custom_radio = QRadioButton(
            "Use a different (custom) mold — enter its specs below"
        )
        self._min_same_radio.setChecked(True)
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
            "QRadioButton::indicator:checked { "
            "  background-color: #1c1a15; border: 2px solid #1c1a15; "
            "  border-radius: 10px; "
            "} "
            "QRadioButton:disabled { color: #8f8a76; }"
        )
        for r in (self._min_same_radio, self._min_custom_radio):
            r.setStyleSheet(radio_style)
        group = QButtonGroup(self)
        group.addButton(self._min_same_radio)
        group.addButton(self._min_custom_radio)
        self._min_same_radio.toggled.connect(self._on_min_mold_source_changed)
        self._min_custom_radio.toggled.connect(self._on_min_mold_source_changed)
        min_layout.addWidget(self._min_same_radio)
        min_layout.addWidget(self._min_custom_radio)

        # Custom-mold sub-panel
        self._min_custom_host = QWidget()
        cust_layout = QVBoxLayout(self._min_custom_host)
        cust_layout.setContentsMargins(24, 4, 0, 4)
        cust_layout.setSpacing(8)

        for key, label, unit, decimals in (
            ("min_custom_mold_volume_cm3", "Custom mold volume", "cm³", 3),
            ("min_custom_mold_mass_empty_g", "Custom mold mass (empty)", "g", 2),
        ):
            spin = QDoubleSpinBox()
            spin.setDecimals(decimals)
            spin.setRange(0.0, 1_000_000.0)
            spin.setSuffix(f"  {unit}")
            cust_layout.addLayout(self._labeled_field(label, unit, spin))
            self._min_custom_widgets[key] = spin

        self._min_custom_host.hide()
        min_layout.addWidget(self._min_custom_host)

        # Mass reading
        mass_spin = self._make_mass_spin()
        min_layout.addLayout(self._labeled_field(
            "Mold + loosely-placed dry soil", "g", mass_spin,
        ))
        self._min_widgets["mass_mold_plus_loose_soil_g"] = mass_spin

        self._min_host.hide()
        body.addWidget(self._min_host)
        return section

    def _build_tmax_section(self) -> QFrame:
        section = self._section_frame(
            "06  ·  THEORETICAL MAX DRY DENSITY  (ρ_d,tmax)"
        )
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        self._tmax_check = QCheckBox(
            "Include theoretical max — pulled from Specific Gravity test"
        )
        self._tmax_check.stateChanged.connect(self._on_tmax_toggled)
        body.addWidget(self._tmax_check)

        self._tmax_host = QWidget()
        host_layout = QVBoxLayout(self._tmax_host)
        host_layout.setContentsMargins(0, 8, 0, 0)
        host_layout.setSpacing(6)

        if self._gs_pulled is not None:
            gs_val, gs_meta = self._gs_pulled
            text = (
                f"<b>Gs from SG:</b> {gs_val:.4f}   ·   "
                f"<i>recorded {gs_meta.get('saved_at', '—')} by "
                f"{gs_meta.get('technician', '—')}</i>   ·   "
                "ρ_d,tmax will be computed automatically on save."
            )
            color = "#1c1a15"
        else:
            text = (
                "<b>Pending — Specific Gravity not yet recorded for "
                "this sample.</b>   ρ_d,tmax will populate the next "
                "time Density is opened, once SG has been entered."
            )
            color = "#a24518"

        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"font-family: 'Cambria', serif; font-size: 13px; color: {color};"
        )
        lbl.setWordWrap(True)
        host_layout.addWidget(lbl)

        self._tmax_host.hide()
        body.addWidget(self._tmax_host)
        return section

    def _build_notes_section(self) -> QFrame:
        section = self._section_frame("07  ·  NOTES  (optional)")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]
        self._notes_input = QLineEdit()
        self._notes_input.setPlaceholderText(
            "Observations, anomalies, deviations from the protocol."
        )
        body.addWidget(self._notes_input)
        return section

    # ---- Field-level builders --------------------------------------- #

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
    # Toggles                                                            #
    # ------------------------------------------------------------------ #

    def _on_max_toggled(self) -> None:
        on = self._max_check.isChecked()
        self._max_host.setVisible(on)
        # If max gets turned off, force min to "custom mold" since
        # "same as max" doesn't make sense without max.
        if not on:
            if self._min_custom_radio is not None:
                self._min_custom_radio.setChecked(True)
            self._min_same_radio.setEnabled(False)
        else:
            self._min_same_radio.setEnabled(True)

    def _on_min_toggled(self) -> None:
        self._min_host.setVisible(self._min_check.isChecked())

    def _on_min_mold_source_changed(self) -> None:
        self._min_custom_host.setVisible(self._min_custom_radio.isChecked())

    def _on_tmax_toggled(self) -> None:
        self._tmax_host.setVisible(self._tmax_check.isChecked())

    def _render_wet_geom_fields(self) -> None:
        # Clear existing
        self._wet_geom_widgets.clear()
        while self._wet_geom_layout.count():
            item = self._wet_geom_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        mode_key = self._wet_geom_combo.currentData()
        mode = next((m for m in GEOMETRY_MODES if m.key == mode_key), None)
        if mode is None:
            return

        for field_key in mode.fields:
            spec = GEOMETRY_FIELD_SPECS.get(field_key)
            if spec is None:
                continue
            spin = QDoubleSpinBox()
            spin.setDecimals(spec.decimals)
            spin.setRange(spec.min_value or 0.0, spec.max_value or 1_000_000.0)
            spin.setSuffix(f"  {spec.unit}")
            host = QWidget()
            host_layout = self._labeled_field(spec.label, spec.unit, spin)
            host.setLayout(host_layout)
            self._wet_geom_layout.addWidget(host)
            self._wet_geom_widgets[field_key] = spin

    # ------------------------------------------------------------------ #
    # Cross-test pulls                                                   #
    # ------------------------------------------------------------------ #

    def _lookup_w_from_mc(self) -> tuple[float, dict[str, Any]] | None:
        """Pull gravimetric water content from this sample's MC record."""
        rec = mc_storage.load_record(self._project, self._sample.label)
        if rec is None:
            return None
        results = rec.get("results", {})
        w = results.get("gravimetric_water_content_pct")
        if not isinstance(w, (int, float)):
            return None
        meta = {
            "saved_at": rec.get("saved_at"),
            "technician": rec.get("technician"),
        }
        return float(w), meta

    def _lookup_bulk_from_mc(self) -> dict[str, Any] | None:
        """MC's own measured ρ_wet / ρ_d — only when MC measured the
        specimen volume (volumetric w exists). Ignores MC records whose
        ρ_d was itself pulled from Density, to avoid a circular source."""
        rec = mc_storage.load_record(self._project, self._sample.label)
        if rec is None:
            return None
        res = rec.get("results", {}) or {}
        if res.get("bulk_density_source") != "measured":
            return None
        keys = ("wet_bulk_density_g_cm3", "dry_bulk_density_g_cm3",
                "volume_cm3", "volumetric_water_content_pct")
        vals = {k: res.get(k) for k in keys}
        if not all(isinstance(v, (int, float)) and v > 0 for v in vals.values()):
            return None
        out = {k: float(v) for k, v in vals.items()}
        w = res.get("gravimetric_water_content_pct")
        if isinstance(w, (int, float)):
            out["gravimetric_water_content_pct"] = float(w)
        return out

    def _lookup_gs_from_sg(self) -> tuple[float, dict[str, Any]] | None:
        """Pull specific gravity from this sample's SG record.

        SG storage is currently a stub returning None — the function
        always returns None until SG is built in a later batch.
        """
        rec = sg_storage.load_record(self._project, self._sample.label)
        if rec is None:
            return None
        # Future SG schema (to be defined when SG is built):
        # rec["results"]["specific_gravity"]
        results = rec.get("results", {})
        gs = results.get("specific_gravity")
        if not isinstance(gs, (int, float)):
            return None
        meta = {
            "saved_at": rec.get("saved_at"),
            "technician": rec.get("technician"),
        }
        return float(gs), meta

    # ------------------------------------------------------------------ #
    # Populate (edit mode)                                               #
    # ------------------------------------------------------------------ #

    def _populate_from_record(self, record: dict[str, Any]) -> None:
        inputs = record.get("inputs", {})

        # Wet bulk
        wet = inputs.get("wet_bulk", {})
        for key, spin in self._wet_widgets.items():
            v = wet.get(key)
            if isinstance(v, (int, float)):
                spin.setValue(float(v))
        self._wet_sub_specimen.setText(str(wet.get("sub_specimen_label", "")))
        if wet.get("source") == "mc_record" and self._mc_bulk is not None:
            self._wet_source_combo.setCurrentIndex(1)
        self._saturated_check.setChecked(bool(wet.get("saturated")))

        geom = wet.get("geometry") or {}
        if geom.get("mode"):
            for i in range(self._wet_geom_combo.count()):
                if self._wet_geom_combo.itemData(i) == geom["mode"]:
                    self._wet_geom_combo.setCurrentIndex(i)
                    break
            for key, spin in self._wet_geom_widgets.items():
                v = geom.get(key)
                if isinstance(v, (int, float)):
                    spin.setValue(float(v))

        # Max density
        max_section = inputs.get("max_density")
        if isinstance(max_section, dict):
            self._max_check.setChecked(True)
            self._max_sub_specimen.setText(
                str(max_section.get("sub_specimen_label", ""))
            )
            mold_id = record.get("max_mold_equipment_id", "")
            if mold_id:
                for i in range(self._max_mold_combo.count()):
                    if self._max_mold_combo.itemData(i) == mold_id:
                        self._max_mold_combo.setCurrentIndex(i)
                        break
            for key, spin in self._max_widgets.items():
                v = max_section.get(key)
                if isinstance(v, (int, float)):
                    spin.setValue(float(v))

        # Min density
        min_section = inputs.get("min_density")
        if isinstance(min_section, dict):
            self._min_check.setChecked(True)
            self._min_sub_specimen.setText(
                str(min_section.get("sub_specimen_label", ""))
            )
            for key, spin in self._min_widgets.items():
                v = min_section.get(key)
                if isinstance(v, (int, float)):
                    spin.setValue(float(v))
            # Mold source
            source = record.get("min_mold_source", "")
            if source == "custom":
                self._min_custom_radio.setChecked(True)
                for key, spin in self._min_custom_widgets.items():
                    v = min_section.get(key)
                    if isinstance(v, (int, float)):
                        spin.setValue(float(v))
            else:
                self._min_same_radio.setChecked(True)

        # Theoretical max
        if "tmax" in (record.get("sections_included") or []):
            self._tmax_check.setChecked(True)

        # Balance & technician & notes
        bal_id = record.get("balance_equipment_id", "")
        if bal_id:
            for i in range(self._balance_combo.count()):
                if self._balance_combo.itemData(i) == bal_id:
                    self._balance_combo.setCurrentIndex(i)
                    break
        self._tech_picker.set_value(record.get("technician", ""))
        self._notes_input.setText(inputs.get("notes", ""))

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

        inputs, sections_included = self._collect_inputs()

        # Compute, with whatever pulled values we have available.
        w_pct = self._w_pulled[0] if self._w_pulled is not None else None
        gs = self._gs_pulled[0] if (
            self._tmax_check.isChecked() and self._gs_pulled is not None
        ) else None
        result = calc.compute_density(
            inputs,
            w_pct_from_mc=w_pct,
            gs_from_sg=gs,
            mc_bulk=self._mc_bulk,
        )

        balance_id = self._balance_combo.currentData() or ""
        max_mold_id = (
            self._max_mold_combo.currentData()
            if self._max_check.isChecked() else ""
        ) or ""
        min_mold_source = self._compute_min_mold_source()

        if self._is_edit:
            reason = self._prompt_edit_reason()
            if reason is None:
                return
            edited_by = self._prompt_edited_by()
            if edited_by is None:
                return
            assert self._existing is not None
            d_storage.append_edit_snapshot(
                self._existing,
                new_inputs=inputs,
                new_results=result.to_dict(),
                new_technician=self._tech_picker.value(),
                edited_at=_now_iso(),
                edited_by=edited_by,
                reason=reason,
                new_sections_included=sections_included,
                new_balance_equipment_id=balance_id,
                new_max_mold_equipment_id=max_mold_id,
                new_min_mold_source=min_mold_source,
            )
            d_storage.save_record(self._project, self._sample.label, self._existing)
            saved_record = self._existing
        else:
            saved_record = d_storage.build_new_record(
                sample_label=self._sample.label,
                soil_type=self._sample.soil_type,
                inputs=inputs,
                results=result.to_dict(),
                technician=self._tech_picker.value(),
                saved_at=_now_iso(),
                balance_equipment_id=balance_id,
                max_mold_equipment_id=max_mold_id,
                min_mold_source=min_mold_source,
                sections_included=sections_included,
            )
            d_storage.save_record(self._project, self._sample.label, saved_record)

        # ---- Regenerate the per-test PDF report -------------------------
        # If PDF generation fails (ReportLab error, disk full), don't
        # roll back the data — surface the error and let the user retry
        # via "Preview PDF" later.
        try:
            d_report.generate_report(
                self._project, self._sample, saved_record,
            )
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(
                self, "Report generation failed",
                "The measurement was saved successfully, but the PDF "
                f"report could not be regenerated:\n\n{e}\n\n"
                "You can retry from the sample's data hub.",
            )

        # Summary
        summary = self._format_summary(result)
        QMessageBox.information(self, "Saved", summary)
        self.accept()

    def _format_summary(self, r: "calc.DensityResult") -> str:
        lines: list[str] = []
        if r.wet_bulk_density_g_cm3 is not None:
            lines.append(
                f"ρ_wet  = {r.wet_bulk_density_g_cm3:.3f} g/cm³"
            )
        if r.dry_bulk_density_g_cm3 is not None:
            if r.bulk_density_source == "mc_record":
                note = "   (ρ_wet and ρ_d from MC record)"
            else:
                note = (f"   (w from MC = {r.w_used_pct:.2f} %)"
                        if r.w_used_pct is not None else "")
            lines.append(f"ρ_d    = {r.dry_bulk_density_g_cm3:.3f} g/cm³{note}")
        else:
            lines.append("ρ_d    = pending — run MC for this sample")
        if r.porosity is not None:
            lines.append(
                f"n      = {r.porosity:.4f}   ·   e = {r.void_ratio:.4f}"
                "   (100 % saturated: n = (ρ_wet − ρ_d)/ρ_w)"
            )
        if r.max_dry_bulk_density_g_cm3 is not None:
            lines.append(
                f"ρ_d,max = {r.max_dry_bulk_density_g_cm3:.3f} g/cm³"
            )
        if r.min_dry_bulk_density_g_cm3 is not None:
            lines.append(
                f"ρ_d,min = {r.min_dry_bulk_density_g_cm3:.3f} g/cm³"
            )
        if r.theoretical_max_dry_density_g_cm3 is not None:
            lines.append(
                f"ρ_d,tmax = {r.theoretical_max_dry_density_g_cm3:.3f} g/cm³"
                f"   (Gs = {r.gs_used:.4f})"
            )
        if r.relative_density_pct is not None:
            lines.append(f"Dr     = {r.relative_density_pct:.1f} %")
        if r.warnings:
            lines.append("")
            lines.append("Warnings:")
            for w in r.warnings:
                lines.append(f"  •  {w}")
        return "\n".join(lines)

    # ---- Validation -------------------------------------------------- #

    def _collect_errors(self) -> list[str]:
        errs: list[str] = []
        if not self._balance_combo.currentData():
            errs.append(
                "Select a balance. Add one in the equipment registry "
                "if none exist."
            )

        # Wet-bulk required fields (ring route only — MC route has no inputs)
        if self._wet_source() == "mc_record":
            if self._mc_bulk is None:
                errs.append("Wet density source is MC, but the MC record has "
                            "no measured specimen volume.")
        else:
            for key, spin in self._wet_widgets.items():
                if spin.value() <= 0:
                    errs.append(f"Wet bulk: {key} must be > 0.")
            for key, spin in self._wet_geom_widgets.items():
                if spin.value() <= 0:
                    spec = GEOMETRY_FIELD_SPECS.get(key)
                    label = spec.label if spec else key
                    errs.append(f"Ring geometry: {label} must be > 0.")
            # Wet+ must exceed wet-empty
            e = self._wet_widgets["ring_mass_empty_g"].value()
            w = self._wet_widgets["ring_plus_wet_soil_g"].value()
            if e > 0 and w > 0 and w <= e:
                errs.append("Ring + wet soil must be greater than empty ring mass.")

        # Max section
        if self._max_check.isChecked():
            if not self._max_sub_specimen.text().strip():
                errs.append("Max density: sub-specimen label is required.")
            if not self._max_mold_combo.currentData():
                errs.append(
                    "Max density: select a vibratory mold (or register one)."
                )
            for key, spin in self._max_widgets.items():
                if spin.value() <= 0:
                    errs.append(f"Max density: {key} must be > 0.")

        # Min section
        if self._min_check.isChecked():
            for key, spin in self._min_widgets.items():
                if spin.value() <= 0:
                    errs.append(f"Min density: {key} must be > 0.")
            if self._min_custom_radio.isChecked():
                for key, spin in self._min_custom_widgets.items():
                    if spin.value() <= 0:
                        errs.append(
                            f"Min density (custom mold): {key} must be > 0."
                        )
            else:
                # Same as max — needs the max section to be filled.
                if not self._max_check.isChecked():
                    errs.append(
                        "Min density set to 'same mold as max', but the "
                        "max-density section isn't enabled. Enable max "
                        "or switch min to a custom mold."
                    )

        if not self._tech_picker.value():
            errs.append("Select or enter a technician.")

        return errs

    # ---- Inputs assembly --------------------------------------------- #

    def _collect_inputs(self) -> tuple[dict[str, Any], list[str]]:
        """Produce the inputs dict consumed by the calc engine, plus
        a list of section keys for `sections_included`."""
        sections = ["wet_bulk"]

        # Wet bulk
        geom_mode = self._wet_geom_combo.currentData()
        geom: dict[str, Any] = {"mode": geom_mode}
        for key, spin in self._wet_geom_widgets.items():
            geom[key] = round(spin.value(), spin.decimals())

        wet: dict[str, Any] = {
            "sub_specimen_label": self._wet_sub_specimen.text().strip(),
            "source": self._wet_source(),
            "saturated": self._saturated_check.isChecked(),
        }
        if self._wet_source() == "mc_record":
            # Snapshot of what was pulled, for the audit trail.
            wet["mc_values"] = dict(self._mc_bulk or {})
        else:
            wet["geometry"] = geom
            for key, spin in self._wet_widgets.items():
                wet[key] = round(spin.value(), spin.decimals())

        inputs: dict[str, Any] = {"wet_bulk": wet}

        # Max
        if self._max_check.isChecked():
            sections.append("max_density")
            mold_eq = next(
                (e for e in self._project.equipment
                 if e.id == self._max_mold_combo.currentData()),
                None,
            )
            mold_empty = (
                float(mold_eq.specs.get("mass_empty_g", 0.0))
                if mold_eq is not None else 0.0
            )
            inputs["max_density"] = {
                "sub_specimen_label":
                    self._max_sub_specimen.text().strip(),
                "mold_volume_cm3":
                    round(self._max_widgets["mold_volume_cm3"].value(), 3),
                "mold_mass_empty_g": mold_empty,
                "mass_mold_plus_dry_soil_g":
                    round(
                        self._max_widgets["mass_mold_plus_dry_soil_g"].value(),
                        2,
                    ),
            }

        # Min
        if self._min_check.isChecked():
            sections.append("min_density")
            min_dict: dict[str, Any] = {
                "sub_specimen_label":
                    self._min_sub_specimen.text().strip(),
                "mass_mold_plus_loose_soil_g":
                    round(
                        self._min_widgets[
                            "mass_mold_plus_loose_soil_g"].value(),
                        2,
                    ),
            }
            if self._min_custom_radio.isChecked():
                min_dict["mold_volume_cm3"] = round(
                    self._min_custom_widgets[
                        "min_custom_mold_volume_cm3"].value(),
                    3,
                )
                min_dict["mold_mass_empty_g"] = round(
                    self._min_custom_widgets[
                        "min_custom_mold_mass_empty_g"].value(),
                    2,
                )
            else:
                # Same mold as max — copy from the max section we just built.
                max_section = inputs.get("max_density", {})
                min_dict["mold_volume_cm3"] = max_section.get("mold_volume_cm3")
                min_dict["mold_mass_empty_g"] = (
                    max_section.get("mold_mass_empty_g")
                )
            inputs["min_density"] = min_dict

        # Theoretical max — record the user's intent only; calc pulls Gs.
        if self._tmax_check.isChecked():
            sections.append("tmax")

        # Notes
        inputs["notes"] = self._notes_input.text().strip()
        return inputs, sections

    def _compute_min_mold_source(self) -> str:
        if not self._min_check.isChecked():
            return ""
        return "custom" if self._min_custom_radio.isChecked() else "same_as_max"

    # ---- Edit prompts ------------------------------------------------ #

    def _prompt_edit_reason(self) -> str | None:
        reason, ok = QInputDialog.getMultiLineText(
            self,
            "Reason for edit — required",
            "This record already exists. Please explain why it's being "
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