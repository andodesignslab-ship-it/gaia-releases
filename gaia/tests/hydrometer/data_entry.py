"""
Hydrometer (ASTM D7928) — data-entry dialog.

Non-modal (Qt.Window) so multiple samples can run simultaneously,
each with an independent countdown timer.

Sections:
  01 SESSION     — technician, hydrometer, sedimentation cylinder
  02 SAMPLE DATA — dry mass + source, specific gravity + source
  03 TIMER       — start/pause/reset, elapsed, next-reading countdown (hidden in edit mode)
  04 READINGS    — 8 rows per ASTM D7928 schedule
  05 NOTES       — free text

Live session auto-save: written on every spinbox change (500 ms debounce).
On crash or restart, reopening the sample restores all collected readings
and the original timer start time so collection can continue.

ACTIVE_DIALOGS: module-level dict prevents duplicate windows and GC for
non-modal instances.  Keys are "{project.id}::{sample_label}".
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ...models import Project, Sample
from ...ui.psd_chart import PSDCanvas
from ...ui.technician_picker import TechnicianPicker
from ..specific_gravity import storage as sg_storage
from . import calc, storage as hyd_storage
from .protocol import HYDROMETER_KIND, READING_TIMES_MIN, SED_CYLINDER_KIND, procedure_guidance

try:
    import winsound as _winsound
    _WINSOUND = True
except ImportError:
    _WINSOUND = False


MIN_EDIT_REASON_LEN = 10

# Module-level registry: prevents duplicate windows and protects from GC.
# Key: "{project.id}::{sample_label}" to avoid collisions across projects.
ACTIVE_DIALOGS: dict[str, "HydrometerDataEntryDialog"] = {}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _hms(total_seconds: float) -> str:
    s = max(0, int(total_seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def _fmt_time(t_min: int) -> str:
    if t_min == 60:
        return "1 h"
    if t_min == 240:
        return "4 h"
    if t_min == 1440:
        return "24 h"
    return f"{t_min} min"


def _play_alarm(sound_type: str) -> None:
    """Play a sound alert in a daemon thread so Qt is not blocked."""
    if not _WINSOUND:
        return

    def _beep() -> None:
        if sound_type == "1min":
            _winsound.Beep(800, 200)
            _winsound.Beep(800, 200)
        else:  # "due"
            _winsound.Beep(1000, 150)
            _winsound.Beep(1200, 150)
            _winsound.Beep(1400, 250)

    threading.Thread(target=_beep, daemon=True).start()


@dataclass
class _ReadingRow:
    time_min: int
    frame: QFrame
    temp_spin: QDoubleSpinBox
    reading_spin: QDoubleSpinBox
    status_label: QLabel
    entered: bool = False
    alarm_1min_played: bool = False
    alarm_due_played: bool = False
    recorded_at: str | None = None  # wall-clock time if entry was >10 s late


# ---------------------------------------------------------------------------
# Dialog
# ---------------------------------------------------------------------------

class HydrometerDataEntryDialog(QDialog):
    """Non-modal data-entry dialog for Hydrometer (ASTM D7928)."""

    def __init__(
        self,
        project: Project,
        sample: Sample,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.Window
            | Qt.WindowTitleHint
            | Qt.WindowCloseButtonHint
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
        )
        self._project = project
        self._sample = sample
        self._dialog_key = f"{project.id}::{sample.label}"

        self._existing = hyd_storage.load_record(project, sample.label)
        self._is_edit = self._existing is not None

        self._live: dict[str, Any] | None = None
        if not self._is_edit:
            self._live = hyd_storage.load_live_session(project, sample.label)

        self._started_at: datetime | None = None
        self._is_paused: bool = False
        self._paused_elapsed_s: float = 0.0
        self._reading_rows: list[_ReadingRow] = []

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._on_tick)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(500)
        self._autosave_timer.timeout.connect(self._do_autosave)

        self._gs_pulled: tuple[float, dict[str, Any]] | None = self._lookup_gs_from_sg()

        self.setWindowTitle(
            f"Hydrometer — {sample.label}"
            + ("  (edit)" if self._is_edit else "")
        )
        self.setMinimumSize(860, 600)

        self._build_ui()

        if self._is_edit:
            self._timer_section.hide()
            self._populate_from_record(self._existing)  # type: ignore[arg-type]
        elif self._live:
            self._populate_from_live_session(self._live)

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
        layout.addWidget(self._build_sample_section())
        self._timer_section = self._build_timer_section()
        layout.addWidget(self._timer_section)
        layout.addWidget(self._build_readings_section())
        layout.addWidget(self._build_chart_section())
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

        save_lbl = "Save changes" if self._is_edit else "Calculate & Save"
        save_btn = QPushButton(save_lbl)
        save_btn.clicked.connect(self._on_save)

        bar_layout.addStretch()
        bar_layout.addWidget(cancel)
        bar_layout.addWidget(save_btn)
        outer.addWidget(bar)

    # ---- Section builders --------------------------------------------- #

    def _build_header(self) -> QWidget:
        head = QFrame()
        layout = QVBoxLayout(head)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        eyebrow = QLabel(f"§ {self._project.code}")
        eyebrow.setObjectName("eyebrow")
        title = QLabel(f"Hydrometer — {self._sample.label}")
        title.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 22px; color: #1c1a15;"
        )
        meta_parts = [
            f"Project {self._project.name}",
            f"Soil type: {self._sample.soil_type}",
            "ASTM D7928",
        ]
        if self._is_edit and self._existing:
            n = len(self._existing.get("edit_history") or [])
            if n:
                meta_parts.append(f"{n} previous edit(s)")
        if self._live and not self._is_edit:
            meta_parts.append("RESUMING LIVE SESSION")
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

        hyd_lbl = QLabel("HYDROMETER")
        hyd_lbl.setStyleSheet(self._small_cap_style())
        hydrometers = [e for e in self._project.equipment if e.kind == HYDROMETER_KIND]
        self._hydro_combo = QComboBox()
        if not hydrometers:
            self._hydro_combo.addItem(
                "No hydrometers registered — add one in the equipment registry", ""
            )
            self._hydro_combo.setEnabled(False)
        else:
            for eq in hydrometers:
                sp = eq.specs or {}
                h_type = sp.get("type", "?")
                sn = sp.get("serial_number", "—")
                cal = sp.get("calibration_date", "—")
                self._hydro_combo.addItem(
                    f"{eq.label}   ·   {h_type}   ·   S/N {sn}   ·   cal {cal}",
                    eq.id,
                )
        self._hydro_combo.currentIndexChanged.connect(self._on_hydrometer_changed)
        body.addWidget(hyd_lbl)
        body.addWidget(self._hydro_combo)

        cyl_lbl = QLabel("SEDIMENTATION CYLINDER")
        cyl_lbl.setStyleSheet(self._small_cap_style())
        cylinders = [e for e in self._project.equipment if e.kind == SED_CYLINDER_KIND]
        self._cyl_combo = QComboBox()
        if not cylinders:
            self._cyl_combo.addItem(
                "No sedimentation cylinders registered — add one in the equipment registry",
                "",
            )
            self._cyl_combo.setEnabled(False)
        else:
            for eq in cylinders:
                sp = eq.specs or {}
                ac = sp.get("Ac_cm2", "—")
                self._cyl_combo.addItem(
                    f"{eq.label}   ·   Ac = {ac} cm²",
                    eq.id,
                )
        self._cyl_combo.currentIndexChanged.connect(self._schedule_autosave)
        body.addWidget(cyl_lbl)
        body.addWidget(self._cyl_combo)

        tech_lbl = QLabel("TECHNICIAN")
        tech_lbl.setStyleSheet(self._small_cap_style())
        self._tech_picker = TechnicianPicker(
            self._project.technicians,
            initial=self._project.person_in_charge,
        )
        body.addWidget(tech_lbl)
        body.addWidget(self._tech_picker)

        return section

    def _build_sample_section(self) -> QFrame:
        section = self._section_frame("02  ·  SAMPLE DATA")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        md_lbl = QLabel("DRY MASS  (g)")
        md_lbl.setStyleSheet(self._small_cap_style())
        body.addWidget(md_lbl)

        self._md_spin = QDoubleSpinBox()
        self._md_spin.setDecimals(2)
        self._md_spin.setRange(0.01, 500.0)
        self._md_spin.setValue(50.0)
        self._md_spin.setSuffix("  g")
        self._md_spin.setSingleStep(0.1)
        self._md_spin.valueChanged.connect(self._schedule_autosave)
        body.addWidget(self._md_spin)

        md_hint = QLabel(
            "Oven-dry mass. Typically 50 g (passing No. 10 sieve). "
            "From companion WC specimen: M_d = M_wet ÷ (1 + w/100)."
        )
        md_hint.setStyleSheet(self._hint_style())
        md_hint.setWordWrap(True)
        body.addWidget(md_hint)

        md_src_lbl = QLabel("DRY MASS SOURCE")
        md_src_lbl.setStyleSheet(self._small_cap_style())
        body.addWidget(md_src_lbl)

        self._md_src_wc = QRadioButton(
            "From companion water-content specimen (M_d computed externally)"
        )
        self._md_src_manual = QRadioButton("Direct measurement / other")
        self._md_src_wc.setChecked(True)
        for r in (self._md_src_wc, self._md_src_manual):
            r.setStyleSheet(self._radio_style())
            body.addWidget(r)
        self._md_src_group = QButtonGroup(self)
        self._md_src_group.addButton(self._md_src_wc, 0)
        self._md_src_group.addButton(self._md_src_manual, 1)
        self._md_src_group.idToggled.connect(self._schedule_autosave)

        body.addSpacing(8)

        gs_lbl = QLabel("SPECIFIC GRAVITY  Gs")
        gs_lbl.setStyleSheet(self._small_cap_style())
        body.addWidget(gs_lbl)

        if self._gs_pulled:
            gs_val, gs_meta = self._gs_pulled
            info = QLabel(
                f"SG record found: Gs = {gs_val:.4f}   ·   "
                f"saved {gs_meta.get('saved_at', '—')} "
                f"by {gs_meta.get('technician', '—')}"
            )
            info.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; color: #2a4a33;"
            )
            info.setWordWrap(True)
            body.addWidget(info)

        gs_src_lbl = QLabel("Gs SOURCE")
        gs_src_lbl.setStyleSheet(self._small_cap_style())
        body.addWidget(gs_src_lbl)

        self._gs_src_sg = QRadioButton("From this sample's SG record (auto-filled)")
        self._gs_src_manual = QRadioButton("Manual entry")
        for r in (self._gs_src_sg, self._gs_src_manual):
            r.setStyleSheet(self._radio_style())
            body.addWidget(r)

        self._gs_src_group = QButtonGroup(self)
        self._gs_src_group.addButton(self._gs_src_sg, 0)
        self._gs_src_group.addButton(self._gs_src_manual, 1)
        self._gs_src_group.idToggled.connect(self._on_gs_source_changed)

        self._gs_spin = QDoubleSpinBox()
        self._gs_spin.setDecimals(4)
        self._gs_spin.setRange(1.5000, 3.5000)
        self._gs_spin.setSingleStep(0.0001)
        self._gs_spin.valueChanged.connect(self._schedule_autosave)

        if self._gs_pulled:
            self._gs_src_sg.setChecked(True)
            self._gs_spin.setValue(self._gs_pulled[0])
            self._gs_spin.setReadOnly(True)
            self._gs_spin.setStyleSheet("QDoubleSpinBox { color: #2a4a33; }")
        else:
            self._gs_src_sg.setEnabled(False)
            self._gs_src_sg.setText("From SG record (none found for this sample)")
            self._gs_src_manual.setChecked(True)
            self._gs_spin.setValue(2.7000)

        body.addWidget(self._gs_spin)

        gs_hint = QLabel("Typical range: 2.60–2.80 for mineral soils.")
        gs_hint.setStyleSheet(self._hint_style())
        body.addWidget(gs_hint)

        return section

    def _build_timer_section(self) -> QFrame:
        section = self._section_frame("03  ·  COLLECTION TIMER")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        info = QLabel(
            "Start the timer immediately after the cylinder is set upright at time zero. "
            "If the app is closed while collection is in progress, the timer resumes "
            "from the saved start time when the dialog is reopened."
        )
        info.setStyleSheet(self._hint_style())
        info.setWordWrap(True)
        body.addWidget(info)

        ctrl = QHBoxLayout()
        ctrl.setSpacing(8)

        self._start_btn = QPushButton("▶  Start Timer")
        self._start_btn.setFixedWidth(150)
        self._start_btn.clicked.connect(self._on_start_timer)

        self._pause_btn = QPushButton("⏸  Pause")
        self._pause_btn.setObjectName("secondary")
        self._pause_btn.setFixedWidth(120)
        self._pause_btn.setEnabled(False)
        self._pause_btn.clicked.connect(self._on_pause_timer)

        self._reset_btn = QPushButton("Reset Timer")
        self._reset_btn.setObjectName("secondary")
        self._reset_btn.setFixedWidth(120)
        self._reset_btn.setEnabled(False)
        self._reset_btn.clicked.connect(self._on_reset_timer)

        self._save_progress_btn = QPushButton("Save Progress")
        self._save_progress_btn.setObjectName("secondary")
        self._save_progress_btn.setFixedWidth(120)
        self._save_progress_btn.clicked.connect(self._on_save_progress)

        monitor_btn = QPushButton("Open Monitor")
        monitor_btn.setObjectName("secondary")
        monitor_btn.setFixedWidth(120)
        monitor_btn.clicked.connect(self._on_open_monitor)

        ctrl.addWidget(self._start_btn)
        ctrl.addWidget(self._pause_btn)
        ctrl.addWidget(self._reset_btn)
        ctrl.addWidget(self._save_progress_btn)
        ctrl.addWidget(monitor_btn)
        ctrl.addStretch()
        body.addLayout(ctrl)

        self._timer_started_lbl = QLabel("Not started")
        self._timer_started_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 12px; color: #6a6758;"
        )
        body.addWidget(self._timer_started_lbl)

        self._timer_elapsed_lbl = QLabel("")
        self._timer_elapsed_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 20px; font-weight: 600; color: #1c1a15;"
        )
        body.addWidget(self._timer_elapsed_lbl)

        self._timer_next_lbl = QLabel("")
        self._timer_next_lbl.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 22px; "
            "font-weight: 700; color: #1c1a15;"
        )
        self._timer_next_lbl.setWordWrap(True)
        body.addWidget(self._timer_next_lbl)

        return section

    def _build_readings_section(self) -> QFrame:
        section = self._section_frame(
            "04  ·  READINGS  (ASTM D7928 — 8 time points)"
        )
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]

        hdr = QFrame()
        hdr.setStyleSheet(
            "QFrame { background-color: transparent; border: none; "
            "border-bottom: 1px solid #c9c0a6; }"
        )
        hdr_layout = QHBoxLayout(hdr)
        hdr_layout.setContentsMargins(8, 0, 8, 6)
        hdr_layout.setSpacing(8)
        for txt, w in (("TIME", 82), ("TEMP (°C)", 122), ("READING", 130), ("STATUS", -1)):
            h = QLabel(txt)
            h.setStyleSheet(self._small_cap_style())
            if w > 0:
                h.setFixedWidth(w)
            hdr_layout.addWidget(h)
        body.addWidget(hdr)

        for t in READING_TIMES_MIN:
            row = self._make_reading_row(t)
            self._reading_rows.append(row)
            body.addWidget(row.frame)

        return section

    def _make_reading_row(self, time_min: int) -> _ReadingRow:
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #efe8d4; "
            "border: 1px solid #ddd5bb; border-radius: 3px; }"
        )
        fl = QHBoxLayout(frame)
        fl.setContentsMargins(8, 8, 8, 8)
        fl.setSpacing(8)

        time_lbl = QLabel(_fmt_time(time_min))
        time_lbl.setFixedWidth(82)
        time_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 13px; font-weight: 600; color: #1c1a15; border: none;"
        )
        fl.addWidget(time_lbl)

        temp_spin = QDoubleSpinBox()
        temp_spin.setDecimals(1)
        temp_spin.setRange(5.0, 40.0)
        temp_spin.setValue(20.0)
        temp_spin.setSuffix(" °C")
        temp_spin.setSingleStep(0.5)
        temp_spin.setFixedWidth(122)
        fl.addWidget(temp_spin)

        reading_spin = QDoubleSpinBox()
        reading_spin.setDecimals(3)
        reading_spin.setRange(0.0, 100.0)
        reading_spin.setValue(0.0)
        reading_spin.setSingleStep(0.001)
        reading_spin.setFixedWidth(130)
        fl.addWidget(reading_spin)

        status_lbl = QLabel("—")
        status_lbl.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 12px; "
            "color: #8f8a76; border: none;"
        )
        fl.addWidget(status_lbl, 1)

        row = _ReadingRow(
            time_min=time_min,
            frame=frame,
            temp_spin=temp_spin,
            reading_spin=reading_spin,
            status_label=status_lbl,
        )

        def _mark_entered(_val: float, r: _ReadingRow = row) -> None:
            first_entry = not r.entered
            r.entered = True
            if first_entry and self._started_at is not None and not self._is_paused:
                elapsed_s = (datetime.now() - self._started_at).total_seconds()
                if elapsed_s > r.time_min * 60 + 10:
                    r.recorded_at = datetime.now().strftime("%H:%M:%S")
            self._update_row_status(r)
            self._schedule_autosave()

        temp_spin.valueChanged.connect(_mark_entered)
        reading_spin.valueChanged.connect(_mark_entered)
        reading_spin.valueChanged.connect(self._refresh_chart)

        return row

    def _build_notes_section(self) -> QFrame:
        section = self._section_frame("05  ·  NOTES  (optional)")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]
        self._notes_input = QLineEdit()
        self._notes_input.setPlaceholderText(
            "Observations, anomalies, deviations from the protocol."
        )
        self._notes_input.textChanged.connect(self._schedule_autosave)
        body.addWidget(self._notes_input)
        return section

    def _build_chart_section(self) -> QFrame:
        section = self._section_frame("06  ·  GRAIN-SIZE DISTRIBUTION CURVE")
        body: QVBoxLayout = section.layout()  # type: ignore[assignment]
        self._psd_canvas = PSDCanvas()
        body.addWidget(self._psd_canvas)
        return section

    def _refresh_chart(self) -> None:
        """Recompute from currently entered readings and refresh the PSD chart."""
        h_params = self._get_hydrometer_params()
        sc_params = self._get_sed_cylinder_params()
        if h_params is None or sc_params is None:
            self._psd_canvas.refresh()
            return

        entered = [
            {
                "time_min": row.time_min,
                "temperature_c": round(row.temp_spin.value(), 1),
                "r_reading": round(row.reading_spin.value(),
                                   row.reading_spin.decimals()),
            }
            for row in self._reading_rows
            if row.entered
        ]
        if not entered:
            self._psd_canvas.refresh()
            return

        gs = round(self._gs_spin.value(), 4)
        md = round(self._md_spin.value(), 2)
        if gs <= 0 or md <= 0:
            self._psd_canvas.refresh()
            return

        try:
            result = calc.compute_hydrometer(
                {"Md_g": md, "Gs": gs, "readings": entered},
                h_params,
                sc_params,
            )
            Ds = [r.Dm_mm for r in result.readings]
            Ns = [r.Nm_pct for r in result.readings]
            self._psd_canvas.refresh(hydro_Ds=Ds, hydro_Ns=Ns)
        except Exception:
            self._psd_canvas.refresh()

    # ------------------------------------------------------------------ #
    # Timer                                                               #
    # ------------------------------------------------------------------ #

    def _on_start_timer(self) -> None:
        self._started_at = datetime.now()
        self._is_paused = False
        self._paused_elapsed_s = 0.0
        self._start_btn.setEnabled(False)
        self._pause_btn.setEnabled(True)
        self._pause_btn.setText("⏸  Pause")
        self._reset_btn.setEnabled(True)
        self._tick_timer.start()
        self._on_tick()
        self._do_autosave()

    def _on_pause_timer(self) -> None:
        if self._started_at is None:
            return
        if not self._is_paused:
            self._paused_elapsed_s = (datetime.now() - self._started_at).total_seconds()
            self._tick_timer.stop()
            self._is_paused = True
            self._pause_btn.setText("▶  Resume")
            self._timer_elapsed_lbl.setText(
                f"Elapsed:  {_hms(self._paused_elapsed_s)}  (paused)"
            )
            self._timer_next_lbl.setText("")
        else:
            self._started_at = datetime.now() - timedelta(seconds=self._paused_elapsed_s)
            self._is_paused = False
            self._paused_elapsed_s = 0.0
            self._pause_btn.setText("⏸  Pause")
            self._tick_timer.start()
            self._on_tick()
        self._do_autosave()

    def _on_reset_timer(self) -> None:
        reply = QMessageBox.question(
            self,
            "Reset timer?",
            "This will clear the timer start time. Row status indicators reset "
            "to 'not started'. Entered readings are NOT cleared.\n\nContinue?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        self._started_at = None
        self._is_paused = False
        self._paused_elapsed_s = 0.0
        self._tick_timer.stop()
        self._start_btn.setEnabled(True)
        self._pause_btn.setEnabled(False)
        self._pause_btn.setText("⏸  Pause")
        self._reset_btn.setEnabled(False)
        self._timer_started_lbl.setText("Not started")
        self._timer_elapsed_lbl.setText("")
        self._timer_next_lbl.setText("")
        for row in self._reading_rows:
            row.alarm_1min_played = False
            row.alarm_due_played = False
            self._update_row_status(row)
        self._do_autosave()

    def _on_tick(self) -> None:
        if self._started_at is None or self._is_paused:
            return
        elapsed_s = (datetime.now() - self._started_at).total_seconds()
        elapsed_min = elapsed_s / 60.0

        self._timer_started_lbl.setText(
            f"Started at  {self._started_at.strftime('%H:%M:%S')}"
        )
        self._timer_elapsed_lbl.setText(f"Elapsed:  {_hms(elapsed_s)}")

        next_row = next(
            (r for r in self._reading_rows if not r.entered and r.time_min > elapsed_min),
            None,
        )
        if next_row is not None:
            due_s = next_row.time_min * 60.0 - elapsed_s

            if 55.0 <= due_s <= 65.0 and not next_row.alarm_1min_played:
                next_row.alarm_1min_played = True
                _play_alarm("1min")

            if abs(due_s) <= 5.0 and not next_row.alarm_due_played:
                next_row.alarm_due_played = True
                _play_alarm("due")

            if due_s < -30:
                color = "#c0392b"
            elif due_s <= 60:
                color = "#d35400"
            else:
                color = "#1c1a15"

            countdown = (
                f"overdue by {_hms(abs(due_s))}" if due_s < 0 else f"in {_hms(due_s)}"
            )
            self._timer_next_lbl.setText(
                f"Next reading: {_fmt_time(next_row.time_min)}  —  {countdown}"
            )
            self._timer_next_lbl.setStyleSheet(
                f"font-family: 'Cambria', serif; font-size: 22px; "
                f"font-weight: 700; color: {color};"
            )
        elif all(r.entered for r in self._reading_rows):
            self._timer_next_lbl.setText("All readings recorded.")
            self._timer_next_lbl.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 22px; "
                "font-weight: 700; color: #2a4a33;"
            )
        else:
            self._timer_next_lbl.setText("")

        for row in self._reading_rows:
            self._update_row_status(row)

    def _update_row_status(self, row: _ReadingRow) -> None:
        if row.entered:
            if row.recorded_at:
                row.status_label.setText(f"Recorded late (at {row.recorded_at})")
            else:
                row.status_label.setText("Recorded")
            row.status_label.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; "
                "font-weight: 600; color: #2a4a33; border: none;"
            )
            row.frame.setStyleSheet(
                "QFrame { background-color: #e2ede5; "
                "border: 1px solid #b5d0ba; border-radius: 3px; }"
            )
            return

        row.frame.setStyleSheet(
            "QFrame { background-color: #efe8d4; "
            "border: 1px solid #ddd5bb; border-radius: 3px; }"
        )

        if self._started_at is None or self._is_paused:
            row.status_label.setText("—")
            row.status_label.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; "
                "color: #8f8a76; border: none;"
            )
            return

        elapsed_s = (datetime.now() - self._started_at).total_seconds()
        elapsed_min = elapsed_s / 60.0
        due_s = row.time_min * 60.0 - elapsed_s

        if abs(due_s) <= 30:
            row.status_label.setText("DUE NOW")
            row.status_label.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; "
                "font-weight: 600; color: #8b4a00; border: none;"
            )
            row.frame.setStyleSheet(
                "QFrame { background-color: #fef3cd; "
                "border: 1px solid #e0c04a; border-radius: 3px; }"
            )
        elif elapsed_min > row.time_min + 0.5:
            row.status_label.setText("Overdue — not recorded")
            row.status_label.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; "
                "color: #a24518; border: none;"
            )
            row.frame.setStyleSheet(
                "QFrame { background-color: #fde8df; "
                "border: 1px solid #e8b4a0; border-radius: 3px; }"
            )
        else:
            row.status_label.setText(f"in {_hms(due_s)}")
            row.status_label.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; "
                "color: #6a6758; border: none;"
            )

    # ------------------------------------------------------------------ #
    # Timer actions                                                       #
    # ------------------------------------------------------------------ #

    def _on_save_progress(self) -> None:
        self._do_autosave()
        self._save_progress_btn.setText("Saved!")
        self._save_progress_btn.setEnabled(False)
        QTimer.singleShot(2000, self._reset_save_progress_btn)

    def _reset_save_progress_btn(self) -> None:
        self._save_progress_btn.setText("Save Progress")
        self._save_progress_btn.setEnabled(True)

    def _on_open_monitor(self) -> None:
        from .monitor import open_monitor
        open_monitor(parent=None)

    # ------------------------------------------------------------------ #
    # Equipment                                                           #
    # ------------------------------------------------------------------ #

    def _on_hydrometer_changed(self, index: int) -> None:
        eq_id = self._hydro_combo.itemData(index)
        if not eq_id:
            return
        eq = next((e for e in self._project.equipment if e.id == eq_id), None)
        if eq is None:
            return
        h_type = (eq.specs or {}).get("type", "")
        if h_type == "151H":
            for row in self._reading_rows:
                row.reading_spin.setDecimals(3)
                row.reading_spin.setRange(0.990, 1.065)
                row.reading_spin.setSingleStep(0.001)
                if not row.entered:
                    row.reading_spin.setValue(1.000)
        elif h_type == "152H":
            for row in self._reading_rows:
                row.reading_spin.setDecimals(1)
                row.reading_spin.setRange(0.0, 65.0)
                row.reading_spin.setSingleStep(0.1)
                if not row.entered:
                    row.reading_spin.setValue(0.0)
        self._schedule_autosave()

    def _get_hydrometer_params(self) -> dict[str, Any] | None:
        eq_id = self._hydro_combo.currentData()
        if not eq_id:
            return None
        eq = next((e for e in self._project.equipment if e.id == eq_id), None)
        if eq is None:
            return None
        specs = eq.specs or {}
        h_type = specs.get("type")
        if h_type not in ("151H", "152H"):
            return None
        params: dict[str, Any] = {
            "type": h_type,
            "Vhb_cm3": float(specs.get("Vhb_cm3", 0)),
            "Hr1_cm": float(specs.get("Hr1_cm", 0)),
            "Hr2_cm": float(specs.get("Hr2_cm", 0)),
            "Cm": float(specs.get("Cm", 0)),
        }
        if h_type == "151H":
            params["A_constant"] = float(specs.get("A_constant", 0))
        else:
            params["B_constant"] = float(specs.get("B_constant", 0))
        return params

    def _get_sed_cylinder_params(self) -> dict[str, Any] | None:
        eq_id = self._cyl_combo.currentData()
        if not eq_id:
            return None
        eq = next((e for e in self._project.equipment if e.id == eq_id), None)
        if eq is None:
            return None
        return {"Ac_cm2": float((eq.specs or {}).get("Ac_cm2", 0))}

    # ------------------------------------------------------------------ #
    # Cross-test pull                                                     #
    # ------------------------------------------------------------------ #

    def _lookup_gs_from_sg(self) -> tuple[float, dict[str, Any]] | None:
        rec = sg_storage.load_record(self._project, self._sample.label)
        if rec is None:
            return None
        gs = rec.get("results", {}).get("gs_at_20c_reported")
        if not isinstance(gs, (int, float)):
            return None
        return float(gs), {
            "saved_at": rec.get("saved_at", "—"),
            "technician": rec.get("technician", "—"),
        }

    # ------------------------------------------------------------------ #
    # Gs source toggle                                                    #
    # ------------------------------------------------------------------ #

    def _on_gs_source_changed(self, btn_id: int, checked: bool) -> None:
        if not checked:
            return
        if btn_id == 0 and self._gs_pulled:
            self._gs_spin.setReadOnly(True)
            self._gs_spin.setStyleSheet("QDoubleSpinBox { color: #2a4a33; }")
            self._gs_spin.setValue(self._gs_pulled[0])
        else:
            self._gs_spin.setReadOnly(False)
            self._gs_spin.setStyleSheet("")
        self._schedule_autosave()

    # ------------------------------------------------------------------ #
    # Auto-save                                                           #
    # ------------------------------------------------------------------ #

    def _schedule_autosave(self, *_args: Any) -> None:
        self._autosave_timer.start()

    def _do_autosave(self) -> None:
        if self._is_edit:
            return
        if self._started_at is None and not any(r.entered for r in self._reading_rows):
            return
        hyd_storage.save_live_session(
            self._project,
            self._sample.label,
            self._build_live_session_dict(),
        )

    def _build_live_session_dict(self) -> dict[str, Any]:
        readings: list[dict[str, Any]] = []
        for row in self._reading_rows:
            entry: dict[str, Any] = {"time_min": row.time_min, "entered": row.entered}
            if row.entered:
                entry["temperature_c"] = round(row.temp_spin.value(), 1)
                entry["r_reading"] = round(
                    row.reading_spin.value(), row.reading_spin.decimals()
                )
                if row.recorded_at:
                    entry["recorded_at"] = row.recorded_at
            readings.append(entry)

        return {
            "started_at": self._started_at.isoformat() if self._started_at else None,
            "is_paused": self._is_paused,
            "paused_elapsed_s": self._paused_elapsed_s if self._is_paused else 0.0,
            "technician": self._tech_picker.value(),
            "hydrometer_equipment_id": self._hydro_combo.currentData() or "",
            "sed_cylinder_equipment_id": self._cyl_combo.currentData() or "",
            "Md_g": round(self._md_spin.value(), 2),
            "Md_method": "wc_companion" if self._md_src_group.checkedId() == 0 else "manual",
            "Gs": round(self._gs_spin.value(), 4),
            "Gs_source": "sg_record" if self._gs_src_group.checkedId() == 0 else "manual",
            "readings": readings,
            "notes": self._notes_input.text().strip(),
        }

    # ------------------------------------------------------------------ #
    # Populate from record (edit mode)                                    #
    # ------------------------------------------------------------------ #

    def _populate_from_record(self, record: dict[str, Any]) -> None:
        inputs = record.get("inputs", {})

        for combo, key in (
            (self._hydro_combo, "hydrometer_equipment_id"),
            (self._cyl_combo, "sed_cylinder_equipment_id"),
        ):
            eq_id = record.get(key, "")
            if eq_id:
                for i in range(combo.count()):
                    if combo.itemData(i) == eq_id:
                        combo.setCurrentIndex(i)
                        break

        self._tech_picker.set_value(record.get("technician", ""))

        md = inputs.get("Md_g")
        if isinstance(md, (int, float)):
            self._md_spin.setValue(float(md))
        self._md_src_group.blockSignals(True)
        if inputs.get("Md_method") == "manual":
            self._md_src_manual.setChecked(True)
        else:
            self._md_src_wc.setChecked(True)
        self._md_src_group.blockSignals(False)

        gs = inputs.get("Gs")
        if isinstance(gs, (int, float)):
            self._gs_spin.setValue(float(gs))
        self._gs_src_group.blockSignals(True)
        if inputs.get("Gs_source") == "sg_record" and self._gs_pulled:
            self._gs_src_sg.setChecked(True)
            self._gs_spin.setReadOnly(True)
        else:
            self._gs_src_manual.setChecked(True)
            self._gs_spin.setReadOnly(False)
        self._gs_src_group.blockSignals(False)

        row_by_time = {row.time_min: row for row in self._reading_rows}
        for rd in inputs.get("readings") or []:
            t = int(rd.get("time_min", 0))
            row = row_by_time.get(t)
            if row is None:
                continue
            row.temp_spin.blockSignals(True)
            row.reading_spin.blockSignals(True)
            row.temp_spin.setValue(float(rd.get("temperature_c", 20.0)))
            row.reading_spin.setValue(float(rd.get("r_reading", 0.0)))
            row.temp_spin.blockSignals(False)
            row.reading_spin.blockSignals(False)
            row.entered = True
            self._update_row_status(row)

        self._notes_input.setText(inputs.get("notes", ""))

    # ------------------------------------------------------------------ #
    # Populate from live session (resume)                                 #
    # ------------------------------------------------------------------ #

    def _populate_from_live_session(self, session: dict[str, Any]) -> None:
        for combo, key in (
            (self._hydro_combo, "hydrometer_equipment_id"),
            (self._cyl_combo, "sed_cylinder_equipment_id"),
        ):
            eq_id = session.get(key, "")
            if eq_id:
                for i in range(combo.count()):
                    if combo.itemData(i) == eq_id:
                        combo.setCurrentIndex(i)
                        break

        tech = session.get("technician", "")
        if tech:
            self._tech_picker.set_value(tech)

        md = session.get("Md_g")
        if isinstance(md, (int, float)):
            self._md_spin.setValue(float(md))
        self._md_src_group.blockSignals(True)
        if session.get("Md_method") == "manual":
            self._md_src_manual.setChecked(True)
        else:
            self._md_src_wc.setChecked(True)
        self._md_src_group.blockSignals(False)

        gs = session.get("Gs")
        if isinstance(gs, (int, float)):
            self._gs_spin.setValue(float(gs))
        self._gs_src_group.blockSignals(True)
        if session.get("Gs_source") == "sg_record" and self._gs_pulled:
            self._gs_src_sg.setChecked(True)
            self._gs_spin.setReadOnly(True)
        else:
            self._gs_src_manual.setChecked(True)
            self._gs_spin.setReadOnly(False)
        self._gs_src_group.blockSignals(False)

        row_by_time = {row.time_min: row for row in self._reading_rows}
        for rd in session.get("readings") or []:
            if not rd.get("entered"):
                continue
            t = int(rd.get("time_min", 0))
            row = row_by_time.get(t)
            if row is None:
                continue
            row.temp_spin.blockSignals(True)
            row.reading_spin.blockSignals(True)
            row.temp_spin.setValue(float(rd.get("temperature_c", 20.0)))
            row.reading_spin.setValue(float(rd.get("r_reading", 0.0)))
            row.temp_spin.blockSignals(False)
            row.reading_spin.blockSignals(False)
            row.entered = True
            if rd.get("recorded_at"):
                row.recorded_at = rd["recorded_at"]
            self._update_row_status(row)

        self._notes_input.setText(session.get("notes", ""))

        started_str = session.get("started_at")
        if not started_str:
            return
        try:
            was_paused = bool(session.get("is_paused"))
            paused_elapsed = float(session.get("paused_elapsed_s", 0.0))

            if was_paused:
                # Reconstruct synthetic start so elapsed = paused_elapsed_s from now.
                self._started_at = datetime.now() - timedelta(seconds=paused_elapsed)
                self._paused_elapsed_s = paused_elapsed
                self._is_paused = True
            else:
                self._started_at = datetime.fromisoformat(started_str)

            # Suppress stale alarms for readings already well past their window.
            now_elapsed = (datetime.now() - self._started_at).total_seconds()
            for row in self._reading_rows:
                if row.time_min * 60 < now_elapsed - 65:
                    row.alarm_1min_played = True
                    row.alarm_due_played = True

            self._start_btn.setEnabled(False)
            self._pause_btn.setEnabled(True)
            self._reset_btn.setEnabled(True)

            if was_paused:
                self._pause_btn.setText("▶  Resume")
                self._timer_elapsed_lbl.setText(
                    f"Elapsed:  {_hms(paused_elapsed)}  (paused)"
                )
                self._timer_started_lbl.setText(
                    f"Started at  {datetime.fromisoformat(started_str).strftime('%H:%M:%S')}"
                )
            else:
                self._tick_timer.start()
                self._on_tick()

        except ValueError:
            pass

    # ------------------------------------------------------------------ #
    # Validation                                                          #
    # ------------------------------------------------------------------ #

    def _collect_errors(self) -> list[str]:
        errs: list[str] = []
        if not self._hydro_combo.currentData():
            errs.append("Select a hydrometer from the equipment registry.")
        if not self._cyl_combo.currentData():
            errs.append("Select a sedimentation cylinder from the equipment registry.")
        if not self._tech_picker.value():
            errs.append("Select or enter a technician.")
        if self._md_spin.value() <= 0:
            errs.append("Dry mass (M_d) must be > 0.")
        if self._gs_spin.value() <= 0:
            errs.append("Specific gravity (Gs) must be > 0.")
        if not any(r.entered for r in self._reading_rows):
            errs.append("At least one hydrometer reading must be entered.")
        if self._hydro_combo.currentData() and self._get_hydrometer_params() is None:
            errs.append(
                "The selected hydrometer is missing required fields "
                "(type, Vhb_cm3, Hr1_cm, Hr2_cm, Cm, A/B constant). "
                "Update it in the equipment registry."
            )
        if self._cyl_combo.currentData():
            sc = self._get_sed_cylinder_params()
            if sc is not None and float(sc.get("Ac_cm2", 0)) <= 0:
                errs.append(
                    "The selected sedimentation cylinder is missing its cross-sectional area (Ac_cm2). "
                    "Edit it in the equipment registry "
                    "(standard ASTM cylinder: Ø63.5 mm → Ac ≈ 31.67 cm²)."
                )
        return errs

    # ------------------------------------------------------------------ #
    # Inputs assembly                                                     #
    # ------------------------------------------------------------------ #

    def _collect_inputs(self) -> dict[str, Any]:
        readings: list[dict[str, Any]] = []
        for row in self._reading_rows:
            if row.entered:
                entry: dict[str, Any] = {
                    "time_min": row.time_min,
                    "temperature_c": round(row.temp_spin.value(), 1),
                    "r_reading": round(
                        row.reading_spin.value(), row.reading_spin.decimals()
                    ),
                }
                if row.recorded_at:
                    entry["actual_entry_time"] = row.recorded_at
                readings.append(entry)
        return {
            "Md_g": round(self._md_spin.value(), 2),
            "Md_method": "wc_companion" if self._md_src_group.checkedId() == 0 else "manual",
            "Gs": round(self._gs_spin.value(), 4),
            "Gs_source": "sg_record" if self._gs_src_group.checkedId() == 0 else "manual",
            "readings": readings,
            "notes": self._notes_input.text().strip(),
        }

    # ------------------------------------------------------------------ #
    # Save                                                                #
    # ------------------------------------------------------------------ #

    def _on_save(self) -> None:
        errors = self._collect_errors()
        if errors:
            QMessageBox.warning(
                self,
                "Check your entries",
                "Please address the following before saving:\n\n  •  "
                + "\n  •  ".join(errors),
            )
            return

        inputs = self._collect_inputs()
        h_params = self._get_hydrometer_params()
        sc_params = self._get_sed_cylinder_params()

        if h_params is None or sc_params is None:
            QMessageBox.critical(
                self,
                "Equipment error",
                "Could not read equipment parameters from the registry. "
                "Check that all required fields are filled for the selected "
                "hydrometer and sedimentation cylinder.",
            )
            return

        try:
            result = calc.compute_hydrometer(inputs, h_params, sc_params)
        except Exception as exc:
            QMessageBox.critical(self, "Calculation error", f"Computation failed:\n\n{exc}")
            return

        hydro_id = self._hydro_combo.currentData() or ""
        cyl_id = self._cyl_combo.currentData() or ""

        if self._is_edit:
            reason = self._prompt_edit_reason()
            if reason is None:
                return
            edited_by = self._prompt_edited_by()
            if edited_by is None:
                return
            assert self._existing is not None
            hyd_storage.append_edit_snapshot(
                self._existing,
                new_inputs=inputs,
                new_results=result.to_dict(),
                new_technician=self._tech_picker.value(),
                edited_at=_now_iso(),
                edited_by=edited_by,
                reason=reason,
                new_hydrometer_equipment_id=hydro_id,
                new_sed_cylinder_equipment_id=cyl_id,
            )
            hyd_storage.save_record(self._project, self._sample.label, self._existing)
        else:
            record = hyd_storage.build_new_record(
                sample_label=self._sample.label,
                soil_type=self._sample.soil_type,
                inputs=inputs,
                results=result.to_dict(),
                technician=self._tech_picker.value(),
                saved_at=_now_iso(),
                hydrometer_equipment_id=hydro_id,
                sed_cylinder_equipment_id=cyl_id,
            )
            hyd_storage.save_record(self._project, self._sample.label, record)
            hyd_storage.delete_live_session(self._project, self._sample.label)

        Ds = [r.Dm_mm for r in result.readings]
        Ns = [r.Nm_pct for r in result.readings]
        self._psd_canvas.refresh_now(hydro_Ds=Ds, hydro_Ns=Ns)
        QMessageBox.information(self, "Saved", self._format_summary(result))
        self._tick_timer.stop()
        self.accept()

    def _format_summary(self, r: calc.HydrometerResult) -> str:
        lines = [
            f"Hydrometer type: {r.hydrometer_type}",
            f"Dry mass: {r.Md_g:.2f} g   ·   Gs: {r.Gs:.4f}",
            "",
            f"Readings computed: {len(r.readings)}",
        ]
        for rr in r.readings:
            lines.append(
                f"  {_fmt_time(rr.time_min):>6s}  "
                f"D = {rr.Dm_mm:.4f} mm   N = {rr.Nm_pct:.1f} %"
            )
        if r.pct_clay is not None:
            lines += [
                "",
                f"Clay:  {r.pct_clay:.1f} %",
                f"Silt:  {r.pct_silt:.1f} %",
                f"Sand:  {r.pct_sand:.1f} %",
                f"USDA class: {r.usda_class or '—'}",
            ]
        return "\n".join(lines)

    # ---- Edit prompts ------------------------------------------------- #

    def _prompt_edit_reason(self) -> str | None:
        reason, ok = QInputDialog.getMultiLineText(
            self,
            "Reason for edit — required",
            "This record already exists. Please explain why it is being changed. "
            "The reason and previous values are kept in the audit trail.\n\n"
            f"Minimum {MIN_EDIT_REASON_LEN} characters.",
        )
        if not ok:
            return None
        reason = reason.strip()
        if len(reason) < MIN_EDIT_REASON_LEN:
            QMessageBox.warning(
                self,
                "Reason too short",
                f"Please provide at least {MIN_EDIT_REASON_LEN} characters.",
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

    # ------------------------------------------------------------------ #
    # Window close                                                        #
    # ------------------------------------------------------------------ #

    def closeEvent(self, event: Any) -> None:
        self._tick_timer.stop()
        self._autosave_timer.stop()
        if not self._is_edit:
            if self._started_at is not None or any(r.entered for r in self._reading_rows):
                self._do_autosave()
        event.accept()

    # ------------------------------------------------------------------ #
    # Style helpers                                                       #
    # ------------------------------------------------------------------ #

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
            "font-size: 13px; font-weight: 600; letter-spacing: 2px; color: #1c1a15;"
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
