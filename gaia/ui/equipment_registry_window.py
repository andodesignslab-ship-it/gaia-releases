"""
Equipment Registry modal window.

Launched from the project detail view via a button. Shows all
registered equipment grouped by kind, with a filter toggle to hide
kinds that aren't relevant to the project's assigned tests. Add/edit/
delete actions live here — the inline project detail view only shows
a compact summary row.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QMenu,
    QMessageBox,
    QScrollArea,
    QRadioButton,
    QButtonGroup,
    QSizePolicy,
    QWidget,
)

from ..models import Project, Equipment
from ..equipment_catalog import (
    EQUIPMENT_KINDS,
    EquipmentKindMeta,
    get_kind,
    kinds_by_category,
    relevant_kinds_for_tests,
)
from .. import storage
from .equipment_edit_dialogs import build_dialog


class EquipmentRegistryWindow(QDialog):
    """Full-screen-ish modal for managing equipment.

    Modal against the MainWindow — while open, the main window is
    disabled, keeping focus firmly on equipment management.
    """

    # Emitted whenever equipment changed; ProjectDetailView listens
    # and persists via its own projectChanged signal.
    equipmentChanged = Signal(Project)

    def __init__(self, project: Project, parent=None) -> None:
        super().__init__(parent)
        self._project = project
        self.setWindowTitle("Equipment Registry")
        self.setMinimumSize(720, 620)
        self.setModal(True)

        # Filter state — default to "only relevant."
        self._show_all = False

        self._build_ui()
        self._render_groups()

    # ------------------------------------------------------------------ #
    # UI                                                                 #
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 16)
        outer.setSpacing(16)

        # Header
        head = QVBoxLayout()
        head.setSpacing(6)
        eyebrow = QLabel(f"§ EQUIPMENT · {self._project.code}")
        eyebrow.setObjectName("eyebrow")
        title = QLabel(f"{self._project.name} — equipment registry")
        title.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 22px; color: #1c1a15;"
        )
        title.setWordWrap(True)
        head.addWidget(eyebrow)
        head.addWidget(title)
        outer.addLayout(head)

        # Filter toggle
        toggle_row = QHBoxLayout()
        toggle_row.setSpacing(16)
        self._btn_group = QButtonGroup(self)
        self._radio_relevant = QRadioButton("Only kinds used by this project")
        self._radio_all = QRadioButton("Show all kinds")
        self._radio_relevant.setChecked(True)
        # Qt's default radio indicator is a pale outline circle that
        # fades into the paper background. Explicit styling: filled dark
        # disk with a light inner dot when selected, clean outline when
        # unselected. Values use PNG-free CSS — no asset files needed.
        radio_style = (
            "QRadioButton { "
            "  font-family: 'Segoe UI', sans-serif; font-size: 13px; "
            "  color: #1c1a15; spacing: 8px; padding: 4px 0; "
            "} "
            "QRadioButton::indicator { "
            "  width: 16px; height: 16px; "
            "} "
            "QRadioButton::indicator:unchecked { "
            "  background-color: #f7f2e2; "
            "  border: 2px solid #1c1a15; "
            "  border-radius: 10px; "
            "} "
            "QRadioButton::indicator:unchecked:hover { "
            "  border-color: #a24518; "
            "} "
            "QRadioButton::indicator:checked { "
            "  background-color: #1c1a15; "
            "  border: 2px solid #1c1a15; "
            "  border-radius: 10px; "
            "}"
        )
        self._radio_relevant.setStyleSheet(radio_style)
        self._radio_all.setStyleSheet(radio_style)
        self._btn_group.addButton(self._radio_relevant)
        self._btn_group.addButton(self._radio_all)
        self._radio_relevant.toggled.connect(self._on_filter_toggled)

        toggle_row.addWidget(self._radio_relevant)
        toggle_row.addWidget(self._radio_all)
        toggle_row.addStretch()

        add_btn = QPushButton("+  Add equipment  ▾")
        add_btn.clicked.connect(lambda: self._show_add_menu(add_btn))
        toggle_row.addWidget(add_btn)

        outer.addLayout(toggle_row)

        # Scrollable groups area
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)

        self._groups_host = QWidget()
        self._groups_layout = QVBoxLayout(self._groups_host)
        self._groups_layout.setContentsMargins(0, 0, 0, 0)
        self._groups_layout.setSpacing(12)
        self._groups_layout.setAlignment(Qt.AlignTop)

        self._scroll.setWidget(self._groups_host)
        outer.addWidget(self._scroll, 1)

        # Footer
        footer = QHBoxLayout()
        footer.addStretch()
        close = QPushButton("Close")
        close.setObjectName("secondary")
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        outer.addLayout(footer)

    def _on_filter_toggled(self) -> None:
        self._show_all = self._radio_all.isChecked()
        self._render_groups()

    # ------------------------------------------------------------------ #
    # Groups                                                             #
    # ------------------------------------------------------------------ #

    def _clear_groups(self) -> None:
        while self._groups_layout.count():
            item = self._groups_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _assigned_test_ids(self) -> set[str]:
        tests = set()
        for s in self._project.samples:
            tests.update(s.tests)
        return tests

    def _visible_kinds(self) -> list[EquipmentKindMeta]:
        if self._show_all:
            return list(EQUIPMENT_KINDS)
        relevant = relevant_kinds_for_tests(self._assigned_test_ids())
        return [k for k in EQUIPMENT_KINDS if k.id in relevant]

    def _render_groups(self) -> None:
        self._clear_groups()
        visible = self._visible_kinds()

        # If filter hides everything, give a friendly explanation.
        if not visible:
            empty = QLabel(
                "No equipment kinds are relevant to this project yet. "
                "Assign tests to samples to see their equipment needs, "
                "or switch to “Show all kinds.”"
            )
            empty.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; "
                "font-style: italic; color: #8f8a76; padding: 40px;"
            )
            empty.setWordWrap(True)
            self._groups_layout.addWidget(empty)
            return

        # Separate project vs sample for labelling.
        project_kinds = [k for k in visible if k.category == "project"]
        sample_kinds = [k for k in visible if k.category == "sample"]

        for meta in project_kinds:
            self._groups_layout.addWidget(self._build_group(meta))

        if sample_kinds:
            intro = QLabel(
                "Sample-level equipment — registered here for reuse, but "
                "picked per sample during test data entry."
            )
            intro.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; "
                "font-style: italic; color: #6a6758; padding-top: 8px;"
            )
            intro.setWordWrap(True)
            self._groups_layout.addWidget(intro)
            for meta in sample_kinds:
                self._groups_layout.addWidget(self._build_group(meta))

    def _build_group(self, meta: EquipmentKindMeta) -> QWidget:
        items = [e for e in self._project.equipment if e.kind == meta.id]

        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #f7f2e2; border: 1px solid #c9c0a6; }"
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        head_row = QHBoxLayout()
        title = QLabel(meta.short)
        title.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 14px; "
            "font-weight: 500; color: #1c1a15;"
        )
        badge = QLabel(f"{len(items):02d}")
        badge.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; letter-spacing: 1px; "
            "background-color: #e6dec6; border: 1px solid #ddd5bb; "
            "padding: 2px 6px; color: #6a6758;"
        )

        add = QPushButton("+  Add")
        add.setObjectName("secondary")
        # Wider and taller than the default compact size so the text
        # renders cleanly and the button stays easy to hit.
        add.setFixedSize(110, 30)
        add.setStyleSheet(
            "QPushButton { "
            "  font-family: 'Segoe UI', sans-serif; font-size: 12px; "
            "  background-color: transparent; color: #1c1a15; "
            "  border: 1px solid #1c1a15; padding: 4px 12px; "
            "} "
            "QPushButton:hover { background-color: #1c1a15; color: #efe8d4; }"
        )
        add.clicked.connect(lambda: self._add_for_kind(meta.id))

        head_row.addWidget(title)
        head_row.addWidget(badge)
        head_row.addStretch()
        head_row.addWidget(add)
        layout.addLayout(head_row)

        blurb = QLabel(meta.blurb)
        blurb.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 11px; "
            "font-style: italic; color: #8f8a76;"
        )
        layout.addWidget(blurb)

        if not items:
            empty = QLabel("Nothing registered yet.")
            empty.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 12px; "
                "font-style: italic; color: #c9c0a6; padding: 8px 0;"
            )
            layout.addWidget(empty)
        else:
            for e in items:
                layout.addWidget(self._build_item_row(e, meta))

        return frame

    def _build_item_row(
        self, equipment: Equipment, meta: EquipmentKindMeta
    ) -> QWidget:
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #efe8d4; "
            "border: 1px solid #ddd5bb; border-left: 3px solid #a24518; }"
        )
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 8, 10, 8)
        row.setSpacing(10)

        text_box = QVBoxLayout()
        text_box.setSpacing(2)
        label = QLabel(equipment.label or "(unnamed)")
        label.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 13px; color: #1c1a15;"
        )
        summary = QLabel(self._summarize_specs(equipment, meta))
        summary.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; color: #6a6758;"
        )
        summary.setWordWrap(True)

        text_box.addWidget(label)
        text_box.addWidget(summary)
        # Audit badge if this equipment has any edit history.
        if equipment.edit_history:
            badge = QLabel(f"{len(equipment.edit_history)} edit(s) logged")
            badge.setStyleSheet(
                "font-family: 'JetBrains Mono', 'Consolas', monospace; "
                "font-size: 9px; color: #a24518;"
            )
            text_box.addWidget(badge)
        row.addLayout(text_box, 1)

        edit_btn = QPushButton("Edit")
        edit_btn.setObjectName("secondary")
        edit_btn.setFixedSize(80, 30)
        edit_btn.setStyleSheet(
            "QPushButton { "
            "  font-family: 'Segoe UI', sans-serif; font-size: 12px; "
            "  background-color: transparent; color: #1c1a15; "
            "  border: 1px solid #1c1a15; padding: 4px 12px; "
            "} "
            "QPushButton:hover { background-color: #1c1a15; color: #efe8d4; }"
        )
        edit_btn.clicked.connect(lambda: self._edit_equipment(equipment))

        del_btn = QPushButton("Delete")
        del_btn.setStyleSheet(
            "QPushButton { "
            "  font-family: 'Segoe UI', sans-serif; font-size: 12px; "
            "  background-color: transparent; color: #8a1b1b; "
            "  border: 1px solid #8a1b1b; padding: 4px 12px; "
            "} "
            "QPushButton:hover { background-color: #8a1b1b; color: #efe8d4; }"
        )
        del_btn.setFixedSize(80, 30)
        del_btn.clicked.connect(lambda: self._delete_equipment(equipment))

        row.addWidget(edit_btn)
        row.addWidget(del_btn)
        return frame

    def _summarize_specs(
        self, equipment: Equipment, meta: EquipmentKindMeta
    ) -> str:
        """Kind-aware one-line summary for the row display."""
        specs = equipment.specs
        if not specs:
            return "(no specs recorded)"

        if meta.id == "permeameter_ch":
            parts = [
                f"⌀ {specs.get('inner_diameter_cm', '?')} cm",
                f"L {specs.get('manometer_length_cm', '?')} cm",
            ]
            if specs.get("porous_stones_used"):
                parts.append("with stones")
            return "  ·  ".join(parts)

        if meta.id == "permeameter_fh":
            parts = [
                "flex-wall" if specs.get("flex_wall") else "rigid drip",
                f"⌀ {specs.get('specimen_diameter_cm', '?')} cm",
                f"L {specs.get('specimen_length_cm', '?')} cm",
            ]
            return "  ·  ".join(parts)

        if meta.id == "hydrometer":
            return f"{specs.get('model', 'unknown model')}  ·  cylinder {specs.get('cylinder_capacity_ml', '?')} mL"

        if meta.id == "sieve_set":
            openings = specs.get("openings_mm", [])
            return f"{len(openings)} sieves  ·  stored in mm"

        if meta.id == "balance":
            return f"{specs.get('model', 'unknown')}  ·  ±{specs.get('readability_g', '?')} g"

        if meta.id == "ph_meter":
            return f"{specs.get('model', 'unknown')}  ·  cal {specs.get('last_calibration_date', '—')}"

        if meta.id == "pycnometer":
            return (
                f"Mp {specs.get('mp_g', '?')} g  ·  "
                f"Vp {specs.get('vp_ml', '?')} mL  ·  "
                f"cal {specs.get('calibration_date', '—')}"
            )

        if meta.id == "crucible":
            return f"empty {specs.get('mass_empty_g', '?')} g"

        if meta.id == "vibratory_mold":
            return (
                f"empty {specs.get('mass_empty_g', '?')} g"
                "   ·   volume entered per run"
            )

        # Fallback
        return "  ·  ".join(f"{k}={v}" for k, v in specs.items() if v not in (None, "", [], False))

    # ------------------------------------------------------------------ #
    # Actions                                                            #
    # ------------------------------------------------------------------ #

    def _show_add_menu(self, anchor: QPushButton) -> None:
        menu = QMenu(anchor)
        for meta in self._visible_kinds():
            action = menu.addAction(f"{meta.name}   —   {meta.blurb}")
            action.triggered.connect(
                lambda _checked=False, kid=meta.id: self._add_for_kind(kid)
            )
        if menu.isEmpty():
            info = menu.addAction("(no kinds visible under current filter)")
            info.setEnabled(False)
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _add_for_kind(self, kind_id: str) -> None:
        dlg = build_dialog(kind_id, equipment=None, project=self._project, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_eq = dlg.updated_equipment()
            self._project.equipment.append(new_eq)
            self.equipmentChanged.emit(self._project)
            self._render_groups()

    def _edit_equipment(self, equipment: Equipment) -> None:
        dlg = build_dialog(
            equipment.kind, equipment=equipment, project=self._project, parent=self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            updated = dlg.updated_equipment()
            # Mutate the registered instance in place so references stay intact.
            equipment.label = updated.label
            equipment.specs = updated.specs
            equipment.notes = updated.notes
            equipment.edit_history = updated.edit_history
            self.equipmentChanged.emit(self._project)
            self._render_groups()

    def _delete_equipment(self, equipment: Equipment) -> None:
        referenced = storage.equipment_referenced_in_data(
            self._project, equipment.id
        )
        box = QMessageBox(self)
        box.setWindowTitle("Delete equipment")
        box.setIcon(QMessageBox.Warning)
        box.setText(f"Remove “{equipment.label or '(unnamed)'}” from the registry?")
        if referenced:
            box.setInformativeText(
                "This equipment has been referenced by recorded test "
                "data. Removing it will NOT delete that data, but the "
                "data will point to a missing equipment record.\n\n"
                "Consider editing the equipment instead of deleting it."
            )
        else:
            box.setInformativeText(
                "This equipment hasn't been referenced by any test data. "
                "It can be safely removed."
            )
        box.setStandardButtons(QMessageBox.Cancel | QMessageBox.Yes)
        box.setDefaultButton(QMessageBox.Cancel)
        yes = box.button(QMessageBox.Yes)
        if yes is not None:
            yes.setText("Delete")
        if box.exec() != QMessageBox.Yes:
            return

        self._project.equipment = [
            e for e in self._project.equipment if e.id != equipment.id
        ]
        self.equipmentChanged.emit(self._project)
        self._render_groups()