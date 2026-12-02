"""
The project registry view — landing page of the app.

Shows all existing projects as cards in a scrollable grid, plus a toolbar
with a search box and a "New project" button. When there are no projects
yet, shows an empty state inviting the user to create the first one.

This widget is presentational — it emits signals when the user wants to
do something (open a project, create a new one), and the parent
MainWindow decides what to do. Keeps the list view independent of
storage and navigation.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QFrame,
    QSizePolicy,
)

from ..models import Project
from ..tests_catalog import get_test


# Projects per row in the grid. 3 fits most desktop widths comfortably;
# on a narrow window Qt wraps automatically because the QGridLayout
# doesn't enforce this — we'll tune responsiveness in a later pass.
GRID_COLUMNS = 4


class ProjectListView(QWidget):
    """Landing view showing all registered projects."""

    # Emitted when the user wants to create a new project.
    createRequested = Signal()

    # Emitted with a project id when the user clicks a card to open it.
    openRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._projects: list[Project] = []
        self._query: str = ""
        self._build_ui()

    # ------------------------------------------------------------------ #
    # Public API                                                         #
    # ------------------------------------------------------------------ #

    def set_projects(self, projects: list[Project]) -> None:
        """Replace the list of projects and re-render the grid."""
        self._projects = projects
        self._render_grid()

    # ------------------------------------------------------------------ #
    # UI construction                                                    #
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(40, 32, 40, 40)
        outer.setSpacing(24)

        outer.addLayout(self._build_header())
        outer.addLayout(self._build_toolbar())

        # Scrollable area for the grid of project cards.
        # Using a QScrollArea with a viewport widget lets us keep the
        # header and toolbar fixed while the cards scroll.
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)

        self._grid_host = QWidget()
        self._grid_layout = QGridLayout(self._grid_host)
        self._grid_layout.setContentsMargins(0, 0, 0, 0)
        self._grid_layout.setHorizontalSpacing(16)
        self._grid_layout.setVerticalSpacing(16)
        self._grid_layout.setAlignment(Qt.AlignTop)

        self._scroll.setWidget(self._grid_host)
        outer.addWidget(self._scroll, 1)

        self._render_grid()

    def _build_header(self) -> QVBoxLayout:
        """Eyebrow + big display title + lede. Purely decorative."""
        box = QVBoxLayout()
        box.setSpacing(12)

        eyebrow = QLabel("§ 01 · REGISTRY")
        eyebrow.setObjectName("eyebrow")

        title = QLabel("Projects.")
        title.setObjectName("display")

        lede = QLabel(
            "Every sample you analyse begins as a project — a location, "
            "a team, and the tests that will build its record."
        )
        lede.setObjectName("lede")
        lede.setWordWrap(True)
        lede.setMaximumWidth(560)

        box.addWidget(eyebrow)
        box.addWidget(title)
        box.addWidget(lede)
        return box

    def _build_toolbar(self) -> QHBoxLayout:
        """Search field on the left, 'New project' button on the right."""
        row = QHBoxLayout()
        row.setSpacing(12)

        self._search = QLineEdit()
        self._search.setPlaceholderText(
            "Search by name, code, location, or PIC..."
        )
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._on_search_changed)
        self._search.setMaximumWidth(440)

        self._new_btn = QPushButton("+  New project")
        self._new_btn.clicked.connect(self.createRequested.emit)

        row.addWidget(self._search, 1)
        row.addStretch()
        row.addWidget(self._new_btn)
        return row

    # ------------------------------------------------------------------ #
    # Grid rendering                                                      #
    # ------------------------------------------------------------------ #

    def _on_search_changed(self, text: str) -> None:
        self._query = text.strip().lower()
        self._render_grid()

    def _filtered_projects(self) -> list[Project]:
        if not self._query:
            return self._projects
        q = self._query
        result = []
        for p in self._projects:
            haystack = " ".join([
                p.name, p.code, p.location, p.person_in_charge,
            ]).lower()
            if q in haystack:
                result.append(p)
        return result

    def _clear_grid(self) -> None:
        """Remove every widget from the grid before re-rendering.

        Qt doesn't have a one-call "clear layout" method, so we pop
        items one at a time and schedule them for deletion. Without
        deleteLater(), old cards would pile up invisibly.
        """
        while self._grid_layout.count():
            item = self._grid_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _render_grid(self) -> None:
        self._clear_grid()

        projects = self._filtered_projects()

        if not self._projects:
            # First-ever run — no projects at all. Show empty state,
            # don't render a grid.
            self._grid_layout.addWidget(self._build_empty_state(), 0, 0, 1, GRID_COLUMNS)
            return

        # Render each project as a card.
        for idx, project in enumerate(projects):
            row, col = divmod(idx, GRID_COLUMNS)
            card = self._build_project_card(project)
            self._grid_layout.addWidget(card, row, col)

        # Trailing "new project" slot — always visible as long as there's
        # at least one real project, so the action stays reachable.
        row, col = divmod(len(projects), GRID_COLUMNS)
        self._grid_layout.addWidget(self._build_new_card(), row, col)

    def _build_empty_state(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(60, 60, 60, 60)
        layout.setSpacing(14)
        layout.setAlignment(Qt.AlignCenter)

        title = QLabel("No projects in the registry")
        title.setObjectName("emptyTitle")
        title.setAlignment(Qt.AlignCenter)

        lede = QLabel(
            "Begin by registering a project. Record its location, "
            "assemble your team, and declare which tests each sample "
            "will undergo."
        )
        lede.setObjectName("emptyLede")
        lede.setAlignment(Qt.AlignCenter)
        lede.setWordWrap(True)
        lede.setMaximumWidth(460)

        btn = QPushButton("+  Create the first project")
        btn.clicked.connect(self.createRequested.emit)
        btn.setFixedWidth(260)

        layout.addWidget(title, 0, Qt.AlignCenter)
        layout.addWidget(lede, 0, Qt.AlignCenter)
        layout.addSpacing(8)
        layout.addWidget(btn, 0, Qt.AlignCenter)
        return box

    def _build_project_card(self, project: Project) -> QWidget:
        card = ClickableFrame(on_click=lambda: self.openRequested.emit(project.id))
        card.setObjectName("projectCard")
        card.setMinimumHeight(168)
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 22)
        layout.setSpacing(6)

        # Top line: code pill + status dot
        top = QHBoxLayout()
        code = QLabel(project.code or "—")
        code.setObjectName("projectCode")
        status = QLabel(f"● {project.status}")
        status.setObjectName("statusDot")
        top.addWidget(code)
        top.addStretch()
        top.addWidget(status)
        layout.addLayout(top)

        # Title
        title = QLabel(project.name or "Untitled")
        title.setObjectName("projectTitle")
        title.setWordWrap(True)
        layout.addWidget(title)

        # Meta rows
        if project.location:
            layout.addWidget(self._meta_row("◉", project.location))
        if project.date:
            layout.addWidget(self._meta_row("▦", project.date))
        if project.person_in_charge:
            layout.addWidget(self._meta_row("◐", project.person_in_charge))

        layout.addStretch()

        # Footer: sample + test counts — compact single line.
        test_total = sum(len(s.tests) for s in project.samples)
        footer = QLabel(
            f"{len(project.samples)} samples · {test_total} tests"
        )
        footer.setObjectName("projectMeta")
        footer.setStyleSheet("font-size: 11px; color: #6a6758;")
        layout.addWidget(footer)

        return card

    def _meta_row(self, glyph: str, text: str) -> QLabel:
        label = QLabel(f"{glyph}  {text}")
        label.setObjectName("projectMeta")
        return label

    def _build_new_card(self) -> QWidget:
        """Dashed placeholder card inviting the user to create another project."""
        card = ClickableFrame(on_click=self.createRequested.emit)
        card.setObjectName("projectCard")
        card.setMinimumHeight(168)
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        card.setStyleSheet(
            "#projectCard { "
            "  background-color: transparent; "
            "  border: 1px dashed " + "#1c1a15" + "; "
            "}"
        )

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(6)

        plus = QLabel("+")
        plus.setAlignment(Qt.AlignCenter)
        plus.setStyleSheet("font-size: 28px; color: #6a6758;")

        label = QLabel("New project")
        label.setAlignment(Qt.AlignCenter)
        label.setObjectName("projectTitle")

        sub = QLabel("Begin a new sample registry")
        sub.setAlignment(Qt.AlignCenter)
        sub.setObjectName("projectMeta")

        layout.addWidget(plus)
        layout.addWidget(label)
        layout.addWidget(sub)

        return card


class ClickableFrame(QFrame):
    """QFrame that emits a click via a callback — simpler than subclassing
    QPushButton when we want full control over internal layout."""

    def __init__(self, on_click, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._on_click = on_click
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.button() == Qt.LeftButton and self._on_click is not None:
            self._on_click()
        super().mousePressEvent(event)