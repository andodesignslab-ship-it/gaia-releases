"""
The main application window.

Owns the header and a QStackedWidget holding the three navigable views
(project list, create form, project detail). Handles loading the
registry on startup, persisting changes on every mutation, and creating
the on-disk workspace folder for each new project.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
)

from .. import config, storage
from ..models import Project
from .project_list import ProjectListView
from .project_create import ProjectCreateView
from .project_detail import ProjectDetailView


class MainWindow(QMainWindow):
    """Top-level GAIA window — holds the header and stacked views."""

    # Stack indices — named for readability.
    VIEW_LIST = 0
    VIEW_CREATE = 1
    VIEW_DETAIL = 2

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{config.APP_NAME} — {config.APP_TAGLINE}")
        self.resize(1180, 780)
        self.setMinimumSize(900, 620)

        # Registry lives in memory; we write through to disk on every change.
        self._projects: list[Project] = storage.load_registry()

        self._build_ui()
        self._refresh_list()

    # ------------------------------------------------------------------ #
    # UI construction                                                    #
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_header())
        layout.addWidget(self._build_stack(), 1)

        self.setCentralWidget(central)

    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("header")
        header.setFixedHeight(64)

        row = QHBoxLayout(header)
        row.setContentsMargins(40, 12, 40, 12)
        row.setSpacing(16)

        # Logo image
        logo_label = QLabel()
        logo_pix = QPixmap(str(config.asset_path("gaia_logo.png")))
        if not logo_pix.isNull():
            logo_label.setPixmap(
                logo_pix.scaledToHeight(44, Qt.SmoothTransformation)
            )
        logo_label.setContentsMargins(0, 0, 8, 0)

        # Wordmark + tagline stacked vertically
        brand = QVBoxLayout()
        brand.setSpacing(2)
        brand.setContentsMargins(0, 0, 0, 0)
        wordmark = QLabel(config.APP_NAME)
        wordmark.setObjectName("wordmark")
        tagline = QLabel(config.APP_TAGLINE.upper())
        tagline.setObjectName("tagline")
        brand.addWidget(wordmark)
        brand.addWidget(tagline)
        brand_text = QWidget()
        brand_text.setLayout(brand)

        # Logo + text side by side, whole thing clickable to go home
        brand_inner = QHBoxLayout()
        brand_inner.setContentsMargins(0, 0, 0, 0)
        brand_inner.setSpacing(0)
        brand_inner.addWidget(logo_label)
        brand_inner.addWidget(brand_text)

        brand_host = QWidget()
        brand_host.setLayout(brand_inner)
        brand_host.setCursor(Qt.PointingHandCursor)
        brand_host.mousePressEvent = lambda _e: self._go_to_list()  # type: ignore[assignment]

        row.addWidget(brand_host)
        row.addStretch()

        date_box = self._meta_cell("LOG", datetime.now().strftime("%a %b %d %Y").upper())
        view_box = self._meta_cell("VIEW", "REGISTRY")
        self._view_label = view_box.findChild(QLabel, "metaVal")
        row.addLayout(date_box)
        row.addSpacing(24)
        row.addLayout(view_box)
        row.addSpacing(24)
        row.addLayout(self._meta_cell("AUTHOR", config.APP_AUTHOR.upper()))
        row.addSpacing(24)
        row.addLayout(self._meta_cell("VERSION", f"v{config.APP_VERSION}"))

        return header

    def _meta_cell(self, key: str, value: str) -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(2)
        box.setContentsMargins(0, 0, 0, 0)
        k = QLabel(key)
        k.setObjectName("metaKey")
        k.setAlignment(Qt.AlignRight)
        v = QLabel(value)
        v.setObjectName("metaVal")
        v.setAlignment(Qt.AlignRight)
        box.addWidget(k)
        box.addWidget(v)
        return box

    def _build_stack(self) -> QWidget:
        self._stack = QStackedWidget()

        self._list_view = ProjectListView()
        self._list_view.createRequested.connect(self._go_to_create)
        self._list_view.openRequested.connect(self._go_to_detail)
        self._stack.addWidget(self._list_view)

        self._create_view = ProjectCreateView()
        self._create_view.submitted.connect(self._on_project_submitted)
        self._create_view.cancelled.connect(self._go_to_list)
        self._stack.addWidget(self._create_view)

        self._detail_view = ProjectDetailView()
        self._detail_view.backRequested.connect(self._go_to_list)
        self._detail_view.deleteRequested.connect(self._on_delete_requested)
        self._detail_view.restoreRequested.connect(self._on_restore_requested)
        self._detail_view.projectChanged.connect(self._on_project_changed)
        self._stack.addWidget(self._detail_view)

        return self._stack

    # ------------------------------------------------------------------ #
    # Navigation                                                         #
    # ------------------------------------------------------------------ #

    def _set_view_label(self, label: str) -> None:
        if self._view_label is not None:
            self._view_label.setText(label)

    def _go_to_list(self) -> None:
        self._stack.setCurrentIndex(self.VIEW_LIST)
        self._set_view_label("REGISTRY")

    def _go_to_create(self) -> None:
        self._create_view.reset()
        self._stack.setCurrentIndex(self.VIEW_CREATE)
        self._set_view_label("NEW PROJECT")

    def _go_to_detail(self, project_id: str) -> None:
        project = next((p for p in self._projects if p.id == project_id), None)
        if project is None:
            return
        self._detail_view.set_project(project)
        self._stack.setCurrentIndex(self.VIEW_DETAIL)
        self._set_view_label("PROJECT")

    # ------------------------------------------------------------------ #
    # Persistence                                                        #
    # ------------------------------------------------------------------ #

    def _refresh_list(self) -> None:
        self._list_view.set_projects(self._projects)

    def _on_project_submitted(self, project: Project) -> None:
        """Finalize, save, and open the detail view for a new project."""
        project.code = storage.next_project_code(self._projects)
        project.slug = self._ensure_unique_slug(project.slug)

        self._projects.insert(0, project)
        storage.save_registry(self._projects)
        storage.create_project_workspace(project)

        self._refresh_list()
        self._go_to_detail(project.id)

    def _ensure_unique_slug(self, base_slug: str) -> str:
        """If `base_slug` is taken, append -2, -3, ... until free."""
        if storage.slug_is_unique(base_slug, self._projects):
            return base_slug
        n = 2
        while True:
            candidate = f"{base_slug}-{n}"
            if storage.slug_is_unique(candidate, self._projects):
                return candidate
            n += 1
            
            
    def _on_delete_requested(self, project_id: str) -> None:
        """Remove a project from the registry and erase its workspace."""
        project = next((p for p in self._projects if p.id == project_id), None)
        if project is None:
            return
        # Order matters: disk first, then registry. If the disk delete
        # raises (locked file, permissions), we keep the registry entry
        # so the user isn't left with orphaned state.
        try:
            storage.delete_project_workspace(project)
        except OSError as e:
            # Non-fatal — inform and bail out. The project stays.
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(
                self,
                "Could not delete workspace",
                f"Failed to remove the folder on disk:\n\n{e}\n\n"
                "The project was not removed from the registry.",
            )
            return

        self._projects = [p for p in self._projects if p.id != project_id]
        storage.save_registry(self._projects)
        self._refresh_list()
        self._go_to_list()

    def _on_restore_requested(self, project_id: str) -> None:
        """Recreate an empty workspace for a project whose folder is missing."""
        project = next((p for p in self._projects if p.id == project_id), None)
        if project is None:
            return
        storage.create_project_workspace(project)
        # Refresh detail so the banner disappears and the workspace
        # section shows the recreated (empty) subfolders.
        self._detail_view.set_project(project)
    
    def _on_project_changed(self, project: Project) -> None:
        """Persist an in-memory mutation made by the detail view."""
        storage.save_registry(self._projects)
        self._refresh_list()

