"""
Project creation form.

Presented as a vertically-scrolling "sheet" with four numbered sections:
  1. Project
  2. Team
  3. Samples
  4. Default tests

On submit, we construct a Project + Sample objects in memory and emit
`submitted(project)`. The MainWindow is responsible for persisting and
creating the folder tree — this view knows nothing about storage.

Design goal: the form should never assume a default the user didn't
enter. If a field is optional and blank, it stays blank; we never fill
in guesses (no assumed soil type, no assumed equipment dimensions, etc.).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QDate
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QDateEdit,
    QSpinBox,
    QCheckBox,
    QScrollArea,
    QFrame,
    QMessageBox,
    QSizePolicy,
)

from ..models import Project, Sample, slugify, today_iso
from ..tests_catalog import TESTS


class ProjectCreateView(QWidget):
    """Sheet-style form for registering a new project."""

    # Emitted with a fully-built (but not yet saved) Project instance.
    submitted = Signal(Project)

    # Emitted when the user cancels — parent returns to project list.
    cancelled = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # Dynamic row storage for technicians so we can add/remove.
        self._tech_rows: list[QLineEdit] = []
        # Checkboxes for default-test selection, keyed by test id.
        self._test_checks: dict[str, QCheckBox] = {}
        self._build_ui()

    # ------------------------------------------------------------------ #
    # Public API                                                         #
    # ------------------------------------------------------------------ #

    def reset(self) -> None:
        """Clear every input. Called when the view opens fresh."""
        self._name.clear()
        self._location.clear()
        self._date.setDate(QDate.currentDate())
        self._pic.clear()
        for row in list(self._tech_rows):
            self._remove_tech_row(row)
        self._add_tech_row()
        self._sample_count.setValue(6)
        self._prefix.setText("S")
        for cb in self._test_checks.values():
            cb.setChecked(False)

    # ------------------------------------------------------------------ #
    # UI                                                                 #
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        # The whole form scrolls as a single sheet; the back/submit
        # buttons sit below the scrollable area so they're always visible.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(40, 32, 40, 32)
        inner_layout.setSpacing(24)

        inner_layout.addLayout(self._build_back_link())
        inner_layout.addLayout(self._build_header())
        inner_layout.addWidget(self._build_section_project())
        inner_layout.addWidget(self._build_section_team())
        inner_layout.addWidget(self._build_section_samples())
        inner_layout.addWidget(self._build_section_tests())
        inner_layout.addStretch()

        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        outer.addWidget(self._build_action_bar())

    # ---- Sub-builders ------------------------------------------------- #

    def _build_back_link(self) -> QHBoxLayout:
        row = QHBoxLayout()
        back = QPushButton("←   Back to registry")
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
        back.clicked.connect(self.cancelled.emit)
        row.addWidget(back)
        row.addStretch()
        return row

    def _build_header(self) -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(10)

        eyebrow = QLabel("§ NEW PROJECT")
        eyebrow.setObjectName("eyebrow")

        title = QLabel("Register a project.")
        title.setObjectName("display")

        lede = QLabel(
            "Every field below becomes part of the permanent record. "
            "Samples and test assignments can be edited after creation."
        )
        lede.setObjectName("lede")
        lede.setWordWrap(True)
        lede.setMaximumWidth(560)

        box.addWidget(eyebrow)
        box.addWidget(title)
        box.addWidget(lede)
        return box

    def _build_section_project(self) -> QWidget:
        """Section 1 — name, location, date."""
        section, body = self._section_frame("01", "Project")

        self._name = QLineEdit()
        self._name.setPlaceholderText("e.g. Delaware Basin Soil Survey")

        self._location = QLineEdit()
        self._location.setPlaceholderText("Site, city, region")

        self._date = QDateEdit(QDate.currentDate())
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("yyyy-MM-dd")

        body.addLayout(self._labeled_field("Project name *", self._name))
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addLayout(self._labeled_field("Location *", self._location), 2)
        row.addLayout(self._labeled_field("Date", self._date), 1)
        body.addLayout(row)

        return section

    def _build_section_team(self) -> QWidget:
        """Section 2 — person in charge + list of technicians."""
        section, body = self._section_frame("02", "Team")

        self._pic = QLineEdit()
        self._pic.setPlaceholderText("Lead investigator")
        body.addLayout(self._labeled_field("Person in charge *", self._pic))

        # Technicians — dynamic list. Start with one empty row; users
        # click "Add technician" to add more.
        tech_label = QLabel("Lab technicians")
        tech_label.setObjectName("fieldLabel")
        tech_label.setStyleSheet(self._field_label_style())
        body.addWidget(tech_label)

        self._tech_host = QVBoxLayout()
        self._tech_host.setSpacing(6)
        body.addLayout(self._tech_host)

        add_btn = QPushButton("+  Add technician")
        add_btn.setObjectName("secondary")
        add_btn.setFixedWidth(180)
        add_btn.clicked.connect(self._add_tech_row)
        body.addWidget(add_btn, 0, Qt.AlignLeft)

        self._add_tech_row()
        return section

    def _build_section_samples(self) -> QWidget:
        """Section 3 — how many samples and the ID prefix."""
        section, body = self._section_frame("03", "Samples")

        self._sample_count = QSpinBox()
        self._sample_count.setRange(0, 999)
        self._sample_count.setValue(6)

        self._prefix = QLineEdit("S")
        self._prefix.setMaxLength(5)
        self._prefix.setPlaceholderText("S")

        row = QHBoxLayout()
        row.setSpacing(12)
        row.addLayout(self._labeled_field("Number of samples", self._sample_count), 1)
        row.addLayout(
            self._labeled_field(
                "Sample ID prefix",
                self._prefix,
                hint="Used for auto-naming: PREFIX-001, PREFIX-002, …",
            ),
            1,
        )
        body.addLayout(row)
        return section

    def _build_section_tests(self) -> QWidget:
        """Section 4 — checkboxes for tests to assign to every sample by default."""
        section, body = self._section_frame(
            "04",
            "Default tests",
            sub=(
                "Selected tests will be pre-assigned to every sample. "
                "You can customize per-sample after creation."
            ),
        )

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)

        for idx, t in enumerate(TESTS):
            cb = QCheckBox(f"{t.short}   —   {t.blurb}")
            cb.setStyleSheet(
                "QCheckBox { font-family: 'Segoe UI', sans-serif; font-size: 12px; }"
            )
            self._test_checks[t.id] = cb
            row, col = divmod(idx, 2)
            grid.addWidget(cb, row, col)

        body.addLayout(grid)
        return section

    def _build_action_bar(self) -> QWidget:
        bar = QFrame()
        bar.setStyleSheet(
            "QFrame { background-color: #e6dec6; border-top: 1px solid #c9c0a6; }"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(40, 14, 40, 14)
        layout.setSpacing(10)

        cancel = QPushButton("Cancel")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(self.cancelled.emit)

        submit = QPushButton("✓  Create project")
        submit.clicked.connect(self._on_submit)

        layout.addStretch()
        layout.addWidget(cancel)
        layout.addWidget(submit)
        return bar

    # ---- Primitives --------------------------------------------------- #

    def _section_frame(
        self, number: str, title: str, sub: str | None = None
    ) -> tuple[QFrame, QVBoxLayout]:
        """Build a numbered section frame. Returns (frame, body_layout)
        so the caller can add fields to the body."""
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #f7f2e2; border: 1px solid #c9c0a6; }"
        )
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(28)

        # Left column: number + title + optional subtitle
        head = QVBoxLayout()
        head.setSpacing(6)
        num = QLabel(number)
        num.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; letter-spacing: 2px; color: #8f8a76;"
        )
        t = QLabel(title)
        t.setObjectName("sectionTitle")
        head.addWidget(num)
        head.addWidget(t)
        if sub:
            s = QLabel(sub)
            s.setStyleSheet(
                "font-family: 'Cambria', 'Georgia', serif; "
                "font-size: 12px; font-style: italic; color: #6a6758;"
            )
            s.setWordWrap(True)
            head.addWidget(s)
        head.addStretch()

        head_host = QWidget()
        head_host.setLayout(head)
        head_host.setFixedWidth(220)
        layout.addWidget(head_host)

        # Right column: body the section will populate
        body = QVBoxLayout()
        body.setSpacing(12)
        body_host = QWidget()
        body_host.setLayout(body)
        layout.addWidget(body_host, 1)

        return frame, body

    def _field_label_style(self) -> str:
        return (
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; letter-spacing: 1px; "
            "color: #6a6758; text-transform: uppercase;"
        )

    def _labeled_field(
        self, label: str, widget: QWidget, hint: str | None = None
    ) -> QVBoxLayout:
        """Return a vertical layout with a small caps label above the field."""
        box = QVBoxLayout()
        box.setSpacing(4)
        lbl = QLabel(label.upper())
        lbl.setStyleSheet(self._field_label_style())
        box.addWidget(lbl)
        box.addWidget(widget)
        if hint:
            h = QLabel(hint)
            h.setStyleSheet(
                "font-family: 'Cambria', 'Georgia', serif; "
                "font-size: 11px; font-style: italic; color: #8f8a76;"
            )
            h.setWordWrap(True)
            box.addWidget(h)
        return box

    def _add_tech_row(self) -> None:
        """Append an empty technician input to the list."""
        row_host = QWidget()
        row = QHBoxLayout(row_host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        num = QLabel(f"{len(self._tech_rows) + 1:02d}")
        num.setStyleSheet(
            "font-family: 'JetBrains Mono', 'Consolas', monospace; "
            "font-size: 10px; color: #8f8a76; min-width: 22px;"
        )

        edit = QLineEdit()
        edit.setPlaceholderText("Technician name")

        remove = QPushButton("×")
        remove.setObjectName("secondary")
        remove.setFixedSize(28, 28)
        remove.clicked.connect(lambda: self._remove_tech_row(edit))

        row.addWidget(num)
        row.addWidget(edit, 1)
        row.addWidget(remove)

        # Store both widget references together so we can remove the whole
        # row cleanly when asked.
        edit._host = row_host   # type: ignore[attr-defined]
        self._tech_rows.append(edit)
        self._tech_host.addWidget(row_host)

        # Can't remove the last remaining row — the button is hidden when
        # only one row exists, so users aren't left with zero inputs.
        self._update_tech_remove_buttons()

    def _remove_tech_row(self, edit: QLineEdit) -> None:
        if edit not in self._tech_rows:
            return
        self._tech_rows.remove(edit)
        edit._host.deleteLater()  # type: ignore[attr-defined]
        self._update_tech_remove_buttons()

    def _update_tech_remove_buttons(self) -> None:
        # With a single row, hide its remove button; otherwise show all.
        for i, edit in enumerate(self._tech_rows):
            host = edit._host  # type: ignore[attr-defined]
            # The remove button is the 3rd widget in the row's layout.
            layout = host.layout()
            remove = layout.itemAt(2).widget()
            remove.setVisible(len(self._tech_rows) > 1)

    # ------------------------------------------------------------------ #
    # Submit                                                             #
    # ------------------------------------------------------------------ #

    def _on_submit(self) -> None:
        name = self._name.text().strip()
        location = self._location.text().strip()
        pic = self._pic.text().strip()

        # Lightweight validation — surface the first missing required
        # field and let the user fix it. Don't try to be clever.
        missing = []
        if not name:
            missing.append("Project name")
        if not location:
            missing.append("Location")
        if not pic:
            missing.append("Person in charge")
        if missing:
            QMessageBox.warning(
                self,
                "Missing required fields",
                "Please fill in:\n  • " + "\n  • ".join(missing),
            )
            return

        prefix = self._prefix.text().strip().upper() or "S"
        count = self._sample_count.value()
        default_tests = [tid for tid, cb in self._test_checks.items() if cb.isChecked()]

        samples = [
            Sample(
                label=f"{prefix}-{i + 1:03d}",
                tests=list(default_tests),
            )
            for i in range(count)
        ]

        technicians = [e.text().strip() for e in self._tech_rows if e.text().strip()]

        project = Project(
            name=name,
            slug=slugify(name),
            location=location,
            date=self._date.date().toString("yyyy-MM-dd"),
            person_in_charge=pic,
            technicians=technicians,
            samples=samples,
            # code and id are set by the caller before saving
        )
        self.submitted.emit(project)