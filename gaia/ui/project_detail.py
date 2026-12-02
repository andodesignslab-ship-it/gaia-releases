"""
Project detail view — interactive version with sample management.

Read-only project metadata at the top; interactive samples section
below. Samples can be added, removed, bulk-assigned tests, or edited
individually. Test assignments are toggled inline by clicking the
test-code chip in a sample's row.

The view keeps a *live* reference to the Project model; mutations
happen in place. After every change we emit `projectChanged(project)`
so MainWindow can persist to disk. No mutation escapes this view
without being persisted.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QFrame,
    QMessageBox,
    QInputDialog,
    QMenu,
    QSizePolicy,
    QDialog,
)

from ..models import Project, Sample
from ..tests_catalog import TESTS, get_test
from .. import storage
from .sample_edit_dialog import SampleEditDialog
from .equipment_registry_window import EquipmentRegistryWindow
from ..equipment_catalog import relevant_kinds_for_tests, EQUIPMENT_BY_KIND



class ProjectDetailView(QWidget):
    """Interactive project dashboard."""

    backRequested = Signal()
    deleteRequested = Signal(str)
    restoreRequested = Signal(str)

    # Emitted whenever anything about the project has changed and
    # needs to be persisted. MainWindow listens and calls save_registry.
    projectChanged = Signal(Project)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._project: Project | None = None
        self._build_chrome()

    # ------------------------------------------------------------------ #
    # Public API                                                         #
    # ------------------------------------------------------------------ #

    def set_project(self, project: Project) -> None:
        self._project = project
        self._rebuild_body()

    # ------------------------------------------------------------------ #
    # UI chrome                                                          #
    # ------------------------------------------------------------------ #

    def _build_chrome(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        host = QWidget()
        self._body_layout = QVBoxLayout(host)
        self._body_layout.setContentsMargins(40, 32, 40, 40)
        self._body_layout.setSpacing(24)

        scroll.setWidget(host)
        outer.addWidget(scroll, 1)

    def _rebuild_body(self) -> None:
        while self._body_layout.count():
            item = self._body_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            else:
                sub = item.layout()
                if sub is not None:
                    self._clear_layout(sub)

        if self._project is None:
            return

        self._body_layout.addLayout(self._build_back())

        if not storage.workspace_exists(self._project):
            self._body_layout.addWidget(self._build_missing_workspace_banner())

        self._body_layout.addLayout(self._build_header())
        self._body_layout.addWidget(self._build_workspace_section())
        self._body_layout.addWidget(self._build_equipment_section())
        self._body_layout.addWidget(self._build_samples_section())
        self._body_layout.addWidget(self._build_reports_section())
        self._body_layout.addWidget(self._build_danger_zone())
        self._body_layout.addStretch()

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            else:
                sub = item.layout()
                if sub is not None:
                    self._clear_layout(sub)

    def _build_back(self) -> QHBoxLayout:
        row = QHBoxLayout()
        back = QPushButton("←   Back to registry")
        # Stronger styling than the default #ghost — outlined secondary
        # so it reads as a real navigation control rather than a tiny
        # ancillary link.
        back.setObjectName("secondary")
        back.setStyleSheet(
            "QPushButton { "
            "  background-color: transparent; color: #1c1a15; "
            "  border: 1px solid #1c1a15; padding: 8px 16px; "
            "  font-family: 'Segoe UI', sans-serif; "
            "  font-size: 12px; font-weight: 500; "
            "} "
            "QPushButton:hover { background-color: #1c1a15; color: #efe8d4; }"
        )
        back.clicked.connect(self.backRequested.emit)
        row.addWidget(back)
        row.addStretch()
        return row

    def _build_missing_workspace_banner(self) -> QWidget:
        assert self._project is not None
        p = self._project

        banner = QFrame()
        banner.setStyleSheet(
            "QFrame { background-color: #f3e4d5; "
            "border: 1px solid #a24518; border-left: 4px solid #a24518; }"
        )
        layout = QVBoxLayout(banner)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        title = QLabel("⚠  Workspace folder is missing")
        title.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 15px; "
            "font-weight: 600; color: #7a2e1a;"
        )
        body = QLabel(
            f"The folder for this project no longer exists on disk at "
            f"{storage.project_path(p)}. It may have been moved or "
            "deleted outside GAIA. Restore it empty, or remove the "
            "project from the registry."
        )
        body.setStyleSheet("font-size: 12px; color: #3d3a32;")
        body.setWordWrap(True)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        restore_btn = QPushButton("Restore folder")
        restore_btn.setObjectName("secondary")
        restore_btn.clicked.connect(lambda: self.restoreRequested.emit(p.id))
        delete_btn = QPushButton("Remove from registry")
        delete_btn.clicked.connect(self._confirm_delete_project)
        actions.addStretch()
        actions.addWidget(restore_btn)
        actions.addWidget(delete_btn)

        layout.addWidget(title)
        layout.addWidget(body)
        layout.addLayout(actions)
        return banner

    def _build_header(self) -> QVBoxLayout:
        assert self._project is not None
        p = self._project

        head = QVBoxLayout()
        head.setSpacing(14)

        top = QHBoxLayout()
        code = QLabel(p.code or "—")
        code.setObjectName("projectCode")
        status = QLabel(f"● {p.status}")
        status.setObjectName("statusDot")
        top.addWidget(code)
        top.addWidget(status)
        top.addStretch()
        head.addLayout(top)

        title = QLabel(p.name)
        title.setObjectName("display")
        title.setWordWrap(True)
        head.addWidget(title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(48)
        grid.setVerticalSpacing(8)
        self._add_dl(grid, 0, 0, "LOCATION", p.location or "—")
        self._add_dl(grid, 0, 1, "DATE", p.date or "—")
        self._add_dl(grid, 1, 0, "PERSON IN CHARGE", p.person_in_charge or "—")
        self._add_dl(
            grid, 1, 1, "TECHNICIANS",
            ", ".join(p.technicians) if p.technicians else "None listed",
        )
        head.addLayout(grid)
        return head

    def _add_dl(self, grid: QGridLayout, row: int, col: int, key: str, value: str) -> None:
        box = QVBoxLayout()
        box.setSpacing(4)
        k = QLabel(key)
        k.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 9px; letter-spacing: 1.5px; color: #8f8a76;"
        )
        v = QLabel(value)
        v.setWordWrap(True)
        v.setStyleSheet("font-family: 'Segoe UI', sans-serif; font-size: 13px;")
        box.addWidget(k)
        box.addWidget(v)
        wrapper = QWidget()
        wrapper.setLayout(box)
        grid.addWidget(wrapper, row, col)

    # -- Workspace section --------------------------------------------- #

    def _build_workspace_section(self) -> QWidget:
        assert self._project is not None
        p = self._project
        path = storage.project_path(p)

        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #f7f2e2; border: 1px solid #c9c0a6; }"
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(14)

        eyebrow = QLabel("§ WORKSPACE")
        eyebrow.setObjectName("eyebrow")
        layout.addWidget(eyebrow)

        path_lbl = QLabel(str(path))
        path_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 11px; color: #a24518;"
        )
        path_lbl.setWordWrap(True)
        layout.addWidget(path_lbl)

        from ..config import PROJECT_SUBFOLDERS
        folders = QGridLayout()
        folders.setHorizontalSpacing(12)
        folders.setVerticalSpacing(12)

        for idx, name in enumerate(PROJECT_SUBFOLDERS):
            card = QFrame()
            card.setStyleSheet(
                "QFrame { background-color: #efe8d4; "
                "border: 1px solid #ddd5bb; border-left: 3px solid #a24518; }"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 12, 14, 12)
            cl.setSpacing(4)
            folder_name = QLabel(name.replace("-", " ").title())
            folder_name.setStyleSheet("font-family: 'Cambria', serif; font-size: 14px;")
            folder_path = QLabel(f"{path}\\{name}\\")
            folder_path.setStyleSheet(
                "font-family: 'JetBrains Mono', 'Consolas', monospace; "
                "font-size: 10px; color: #6a6758;"
            )
            folder_path.setWordWrap(True)
            cl.addWidget(folder_name)
            cl.addWidget(folder_path)
            folders.addWidget(card, idx // 2, idx % 2)

        layout.addLayout(folders)
        return frame
    
    def _build_equipment_section(self) -> QWidget:
        """Compact summary row with a button that opens the registry window.

        Replaces Part A's inline grid of always-visible groups. The
        window shows full detail; here we just show a one-liner so the
        project detail page stays scannable.
        """
        assert self._project is not None
        p = self._project

        # Compute how many equipment kinds are relevant given the
        # project's assigned tests, and how many are registered.
        assigned: set[str] = set()
        for s in p.samples:
            assigned.update(s.tests)
        relevant = relevant_kinds_for_tests(assigned)
        registered_kinds = {e.kind for e in p.equipment}
        relevant_registered = registered_kinds & relevant

        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #f7f2e2; border: 1px solid #c9c0a6; }"
        )
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(20)

        # Left — eyebrow + summary
        text_box = QVBoxLayout()
        text_box.setSpacing(4)
        eyebrow = QLabel("§ EQUIPMENT")
        eyebrow.setObjectName("eyebrow")
        summary = QLabel(
            f"{len(p.equipment)} registered  ·  "
            f"{len(relevant_registered)} of {len(relevant)} relevant "
            f"kinds have at least one entry"
        )
        summary.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 13px; color: #3d3a32;"
        )
        text_box.addWidget(eyebrow)
        text_box.addWidget(summary)
        layout.addLayout(text_box, 1)

        open_btn = QPushButton("Manage equipment  →")
        open_btn.clicked.connect(self._open_equipment_window)
        layout.addWidget(open_btn)

        return frame

    def _open_equipment_window(self) -> None:
        """Show the Equipment Registry modal and refresh on close."""
        assert self._project is not None
        dlg = EquipmentRegistryWindow(self._project, parent=self)
        # Propagate changes: the window emits equipmentChanged on every
        # mutation; we re-emit our projectChanged so MainWindow persists.
        dlg.equipmentChanged.connect(
            lambda proj: self.projectChanged.emit(proj)
        )
        dlg.exec()
        # Re-render the detail view so the summary count reflects edits.
        self._rebuild_body()

    # ------------------------------------------------------------------ #
    # Samples section — the interactive part                             #
    # ------------------------------------------------------------------ #

    def _build_samples_section(self) -> QWidget:
        assert self._project is not None
        p = self._project

        frame = QFrame()
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        # Section header
        header_row = QHBoxLayout()
        eyebrow = QLabel("§ SAMPLES")
        eyebrow.setObjectName("eyebrow")
        count = QLabel(f"{len(p.samples)} in registry")
        count.setObjectName("sectionTitle")
        header_row.addWidget(eyebrow)
        header_row.addStretch()
        header_row.addWidget(count)
        layout.addLayout(header_row)

        # Toolbar: add + bulk actions
        layout.addLayout(self._build_samples_toolbar())

        if not p.samples:
            empty = QLabel(
                "No samples yet. Click “+ Add sample” to create the first one."
            )
            empty.setStyleSheet(
                "font-family: 'Cambria', serif; font-size: 13px; "
                "font-style: italic; color: #6a6758; padding: 40px; "
                "background-color: #f7f2e2; border: 1px dashed #c9c0a6;"
            )
            empty.setAlignment(Qt.AlignCenter)
            layout.addWidget(empty)
            return frame

        # Table of samples
        table = QFrame()
        table.setStyleSheet(
            "QFrame { background-color: #f7f2e2; border: 1px solid #1c1a15; }"
        )
        tl = QVBoxLayout(table)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)

        tl.addWidget(self._sample_header_row())
        for idx, s in enumerate(p.samples):
            tl.addWidget(self._sample_data_row(idx, s))

        layout.addWidget(table)
        return frame

    def _build_samples_toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)

        add_btn = QPushButton("+  Add sample")
        add_btn.clicked.connect(self._add_sample)
        row.addWidget(add_btn)

        assign_btn = QPushButton("Assign test to all  ▾")
        assign_btn.setObjectName("secondary")
        assign_btn.clicked.connect(
            lambda: self._show_bulk_menu(assign_btn, assign=True)
        )
        row.addWidget(assign_btn)

        unassign_btn = QPushButton("Unassign test from all  ▾")
        unassign_btn.setObjectName("secondary")
        unassign_btn.clicked.connect(
            lambda: self._show_bulk_menu(unassign_btn, assign=False)
        )
        row.addWidget(unassign_btn)

        row.addStretch()
        return row

    def _show_bulk_menu(self, anchor_btn: QPushButton, *, assign: bool) -> None:
        """Dropdown of tests for bulk assign/unassign."""
        menu = QMenu(anchor_btn)
        for t in TESTS:
            action = menu.addAction(f"{t.code}   —   {t.short}")
            # Default argument captures t.id at definition time so each
            # lambda gets its own value (Python late-binding gotcha).
            action.triggered.connect(
                lambda _checked=False, tid=t.id: self._bulk_toggle(tid, assign)
            )
        menu.exec(anchor_btn.mapToGlobal(anchor_btn.rect().bottomLeft()))

    def _bulk_toggle(self, test_id: str, assign: bool) -> None:
        assert self._project is not None
        changed = 0
        for s in self._project.samples:
            if assign:
                if test_id not in s.tests:
                    s.tests.append(test_id)
                    changed += 1
            else:
                if test_id in s.tests:
                    s.tests.remove(test_id)
                    changed += 1
        if changed > 0:
            self._commit_and_refresh()

    # -- Sample row rendering ----------------------------------------- #

    def _sample_header_row(self) -> QWidget:
        bar = QFrame()
        bar.setStyleSheet(
            "QFrame { background-color: #e6dec6; border-bottom: 1px solid #1c1a15; }"
        )
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(14)

        columns = [
            ("#", 40),
            ("LABEL", 90),
            ("ALIAS", 140),
            ("SOIL", 70),
            ("ASSIGNED TESTS", None),
            ("", 220),  # action column
        ]
        for text, width in columns:
            lbl = QLabel(text)
            lbl.setStyleSheet(
                "font-family: 'JetBrains Mono', 'Consolas', monospace; "
                "font-size: 9px; letter-spacing: 1.5px; color: #6a6758;"
            )
            if width is not None:
                lbl.setFixedWidth(width)
            row.addWidget(lbl)
        row.addStretch()
        return bar

    def _sample_data_row(self, index: int, sample: Sample) -> QWidget:
        row_frame = QFrame()
        row_frame.setStyleSheet(
            "QFrame { border-bottom: 1px solid #ddd5bb; }"
        )
        row = QHBoxLayout(row_frame)
        row.setContentsMargins(16, 8, 16, 8)
        row.setSpacing(14)

        # # (index)
        idx_lbl = QLabel(f"{index + 1:03d}")
        idx_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; color: #8f8a76;"
        )
        idx_lbl.setFixedWidth(40)
        row.addWidget(idx_lbl)

        # LABEL
        label_lbl = QLabel(sample.label)
        label_lbl.setStyleSheet("font-family: 'Cambria', serif; font-size: 14px;")
        label_lbl.setFixedWidth(90)
        row.addWidget(label_lbl)

        # ALIAS
        alias_text = sample.alias if sample.alias else "—"
        alias_lbl = QLabel(alias_text)
        alias_lbl.setStyleSheet(
            "font-family: 'Segoe UI', sans-serif; font-size: 12px; "
            f"color: {'#1c1a15' if sample.alias else '#c9c0a6'};"
        )
        alias_lbl.setFixedWidth(140)
        alias_lbl.setToolTip(alias_text)
        row.addWidget(alias_lbl)

        # SOIL (mineral/organic short form)
        soil_short = "MIN" if sample.soil_type == "mineral" else "ORG"
        soil_lbl = QLabel(soil_short)
        soil_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; color: #6a6758;"
        )
        soil_lbl.setFixedWidth(70)
        soil_lbl.setToolTip(f"Soil type: {sample.soil_type}")
        row.addWidget(soil_lbl)

        # TEST CHIPS — clickable toggles
        chips_host = QWidget()
        chips_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        chips_layout = QHBoxLayout(chips_host)
        chips_layout.setContentsMargins(0, 0, 0, 0)
        chips_layout.setSpacing(4)
        for t in TESTS:
            chip = self._build_test_chip(sample, t.id)
            chips_layout.addWidget(chip)
        chips_layout.addStretch()
        row.addWidget(chips_host, 1)

        # Actions: data (new), edit, delete
        actions = QHBoxLayout()
        actions.setSpacing(6)

        data_btn = QPushButton("▶  Data")
        # Emphasis button — this is the primary per-sample action,
        # since running tests is what the lab actually uses GAIA for.
        data_btn.setStyleSheet(
            "QPushButton { "
            "  background-color: #1c1a15; color: #efe8d4; "
            "  border: 1px solid #1c1a15; padding: 4px 10px; "
            "  font-size: 11px; "
            "} "
            "QPushButton:hover { background-color: #a24518; border-color: #a24518; }"
        )
        data_btn.setFixedSize(72, 28)
        data_btn.setToolTip(f"Open data entry hub for {sample.label}")
        data_btn.clicked.connect(lambda: self._open_data_hub(sample))

        edit_btn = QPushButton("Edit")
        edit_btn.setObjectName("secondary")
        edit_btn.setFixedSize(60, 28)
        edit_btn.clicked.connect(lambda: self._edit_sample(sample))

        del_btn = QPushButton("Delete")
        del_btn.setStyleSheet(
            "QPushButton { "
            "  background-color: transparent; color: #8a1b1b; "
            "  border: 1px solid #8a1b1b; padding: 4px 10px; "
            "  font-size: 11px; "
            "} "
            "QPushButton:hover { background-color: #8a1b1b; color: #efe8d4; }"
        )
        del_btn.setFixedSize(56, 28)
        del_btn.setToolTip(f"Delete sample {sample.label}")
        del_btn.clicked.connect(lambda: self._delete_sample(sample))

        actions.addWidget(data_btn)
        actions.addWidget(edit_btn)
        actions.addWidget(del_btn)

        actions_host = QWidget()
        actions_host.setLayout(actions)
        # Widened to accommodate the new Data button. Keep in sync
        # with the ASSIGNED TESTS column width in _sample_header_row.
        actions_host.setFixedWidth(220)
        row.addWidget(actions_host)

        return row_frame

    def _build_test_chip(self, sample: Sample, test_id: str) -> QPushButton:
        """A toggle button styled like a compact code chip.

        Active (assigned): dark background, paper text.
        Inactive (unassigned): transparent, muted outline and text.
        Clicking flips the state.
        """
        t = get_test(test_id)
        btn = QPushButton(t.code if t else test_id)
        btn.setCursor(Qt.PointingHandCursor)
        active = test_id in sample.tests
        if active:
            btn.setStyleSheet(
                "QPushButton { "
                "  font-family: 'JetBrains Mono', 'Consolas', monospace; "
                "  font-size: 10px; "
                "  background-color: #1c1a15; color: #efe8d4; "
                "  border: 1px solid #1c1a15; padding: 3px 8px; "
                "} "
                "QPushButton:hover { background-color: #8a1b1b; border-color: #8a1b1b; }"
            )
            btn.setToolTip(f"{t.name if t else test_id} — click to unassign")
        else:
            btn.setStyleSheet(
                "QPushButton { "
                "  font-family: 'JetBrains Mono', 'Consolas', monospace; "
                "  font-size: 10px; "
                "  background-color: transparent; color: #8f8a76; "
                "  border: 1px solid #c9c0a6; padding: 3px 8px; "
                "} "
                "QPushButton:hover { color: #1c1a15; border-color: #1c1a15; }"
            )
            btn.setToolTip(f"{t.name if t else test_id} — click to assign")
        btn.clicked.connect(lambda: self._toggle_test(sample, test_id))
        return btn

    # ------------------------------------------------------------------ #
    # Sample mutations                                                   #
    # ------------------------------------------------------------------ #

    def _toggle_test(self, sample: Sample, test_id: str) -> None:
        if test_id in sample.tests:
            sample.tests.remove(test_id)
        else:
            sample.tests.append(test_id)
        self._commit_and_refresh()

    def _add_sample(self) -> None:
        assert self._project is not None
        p = self._project
        prefix = storage.infer_sample_prefix(p)
        new_label = storage.next_sample_label(p, prefix=prefix)
        new_sample = Sample(label=new_label)
        p.samples.append(new_sample)
        self._commit_and_refresh()

    def _edit_sample(self, sample: Sample) -> None:
        assert self._project is not None
        dlg = SampleEditDialog(sample, parent=self)
        # Use QDialog.DialogCode.Accepted rather than dlg.Accepted —
        # in PySide6, dialog codes are scoped on the enum, not the
        # instance. Instance access raises AttributeError.
        if dlg.exec() == QDialog.DialogCode.Accepted:
            updated = dlg.updated_sample()
            sample.alias = updated.alias
            sample.soil_type = updated.soil_type
            sample.notes = updated.notes
            self._commit_and_refresh()

    def _open_data_hub(self, sample: Sample) -> None:
        """Open the sample-level data entry hub for the given sample."""
        # Import locally to avoid a top-of-file cycle: the hub module
        # imports from tests/moisture_content which imports from models.
        from .sample_data_hub import SampleDataHub
        dlg = SampleDataHub(self._project, sample, parent=self)
        # The hub emits dataChanged whenever a test record is written;
        # we re-emit projectChanged so MainWindow persists the registry.
        # Test data lives in its own JSON files on disk (not in the
        # registry), but we still bounce the signal so any derived
        # UI state refreshes cleanly.
        dlg.dataChanged.connect(
            lambda proj: self.projectChanged.emit(proj)
        )
        dlg.exec()
        # Sample rows don't currently show MC status — will in Part C.
        # For now, nothing to rebuild.

    def _delete_sample(self, sample: Sample) -> None:
        """Delete flow with double-confirm when the sample has data."""
        assert self._project is not None
        data_files = storage.sample_data_files(self._project, sample)

        if not data_files:
            # Empty sample — single confirmation.
            box = QMessageBox(self)
            box.setWindowTitle("Delete sample")
            box.setIcon(QMessageBox.Question)
            box.setText(f"Delete sample {sample.label}?")
            box.setInformativeText(
                "This sample has no recorded test data. "
                "It will be removed from the project."
            )
            box.setStandardButtons(QMessageBox.Cancel | QMessageBox.Yes)
            box.setDefaultButton(QMessageBox.Cancel)
            yes = box.button(QMessageBox.Yes)
            if yes is not None:
                yes.setText("Delete")
            if box.exec() != QMessageBox.Yes:
                return
        else:
            # Sample has data — double confirmation.
            first = QMessageBox(self)
            first.setWindowTitle("Sample has recorded data")
            first.setIcon(QMessageBox.Warning)
            first.setText(f"Sample {sample.label} has {len(data_files)} data file(s).")
            first.setInformativeText(
                "Deleting the sample will also delete all its data "
                "from the project workspace.\n\nThis cannot be undone."
            )
            first.setStandardButtons(QMessageBox.Cancel | QMessageBox.Yes)
            first.setDefaultButton(QMessageBox.Cancel)
            yes = first.button(QMessageBox.Yes)
            if yes is not None:
                yes.setText("Continue with deletion")
            if first.exec() != QMessageBox.Yes:
                return

            # Second confirmation — type the label.
            typed, ok = QInputDialog.getText(
                self,
                "Confirm permanent deletion",
                f"To confirm, type the sample label exactly:\n\n{sample.label}",
            )
            if not ok or typed.strip() != sample.label:
                QMessageBox.information(
                    self,
                    "Deletion cancelled",
                    "Label did not match — sample was not deleted.",
                )
                return

            # Delete the on-disk data files.
            for fp in data_files:
                try:
                    fp.unlink()
                except OSError:
                    # Best effort — don't abort the whole delete if one
                    # file is locked. The missing-workspace banner will
                    # surface any leftover inconsistencies.
                    pass

        self._project.samples = [s for s in self._project.samples if s.id != sample.id]
        self._commit_and_refresh()

    def _commit_and_refresh(self) -> None:
        """Persist change and rebuild the view."""
        assert self._project is not None
        self.projectChanged.emit(self._project)
        self._rebuild_body()

    # ------------------------------------------------------------------ #
    # Reports section                                                     #
    # ------------------------------------------------------------------ #

    def _build_reports_section(self) -> QWidget:
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #f7f2e2; border: 1px solid #c9c0a6; }"
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(12)

        eyebrow = QLabel("§ PROJECT REPORTS")
        eyebrow.setObjectName("eyebrow")
        layout.addWidget(eyebrow)

        desc = QLabel(
            "Generate a comprehensive PDF report with equations, summary tables, "
            "and charts for all tests. A CSV data export is also produced so results "
            "can be analysed in spreadsheet software."
        )
        desc.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 12px; color: #3d3a32;"
        )
        desc.setWordWrap(True)
        layout.addWidget(desc)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        gen_btn = QPushButton("Generate Project Report")
        gen_btn.setObjectName("primary")
        gen_btn.clicked.connect(self._on_generate_report)
        btn_row.addStretch()
        btn_row.addWidget(gen_btn)
        layout.addLayout(btn_row)
        return frame

    def _on_generate_report(self) -> None:
        if self._project is None:
            return
        from ..reports import project_csv, project_report
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        # CSV — a failure here must not stop the PDF.
        csv_out = None
        try:
            csv_out = project_csv.generate_csv(self._project)
        except Exception as exc:
            QMessageBox.critical(self, "CSV export failed", f"An error occurred:\n\n{exc}")

        try:
            pdf_out = project_report.generate_report(self._project)
        except Exception as exc:
            QMessageBox.critical(self, "Report generation failed", f"An error occurred:\n\n{exc}")
            return

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(pdf_out)))

        detail = f"PDF report:\n{pdf_out}"
        if csv_out:
            detail += f"\n\nCSV export:\n{csv_out}"
        QMessageBox.information(self, "Reports generated", detail)

    # ------------------------------------------------------------------ #
    # Danger zone                                                        #
    # ------------------------------------------------------------------ #

    def _build_danger_zone(self) -> QWidget:
        frame = QFrame()
        frame.setStyleSheet("QFrame { border-top: 1px dashed #c9c0a6; }")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(0, 24, 0, 0)
        layout.setSpacing(10)

        eyebrow = QLabel("§ DANGER ZONE")
        eyebrow.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; letter-spacing: 2px; color: #8a1b1b;"
        )
        layout.addWidget(eyebrow)

        row = QHBoxLayout()
        row.setSpacing(14)
        hint = QLabel(
            "Deleting a project removes it from the registry and "
            "erases its workspace folder from disk. This cannot be undone."
        )
        hint.setStyleSheet(
            "font-family: 'Cambria', serif; font-size: 12px; "
            "font-style: italic; color: #6a6758;"
        )
        hint.setWordWrap(True)
        delete_btn = QPushButton("🗑  Delete project")
        delete_btn.setStyleSheet(
            "QPushButton { background-color: transparent; color: #8a1b1b; "
            "border: 1px solid #8a1b1b; padding: 8px 18px; } "
            "QPushButton:hover { background-color: #8a1b1b; color: #efe8d4; }"
        )
        delete_btn.clicked.connect(self._confirm_delete_project)
        row.addWidget(hint, 1)
        row.addWidget(delete_btn)
        layout.addLayout(row)
        return frame

    def _confirm_delete_project(self) -> None:
        if self._project is None:
            return
        p = self._project
        box = QMessageBox(self)
        box.setWindowTitle("Delete project")
        box.setIcon(QMessageBox.Warning)
        box.setText(f"Delete {p.code} — {p.name}?")
        box.setInformativeText(
            "The project will be removed from the registry and its "
            f"workspace folder at {storage.project_path(p)} will be "
            "permanently erased.\n\nThis action cannot be undone."
        )
        box.setStandardButtons(QMessageBox.Cancel | QMessageBox.Yes)
        box.setDefaultButton(QMessageBox.Cancel)
        yes_btn = box.button(QMessageBox.Yes)
        if yes_btn is not None:
            yes_btn.setText("Delete permanently")
        if box.exec() == QMessageBox.Yes:
            self.deleteRequested.emit(p.id)