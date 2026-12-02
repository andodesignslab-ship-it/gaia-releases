"""
GAIA application entry point.

Keep this file small on purpose — it only wires the app together and
starts the event loop. All real logic lives in the modules it pulls in.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from . import config
from .ui.main_window import MainWindow
from .ui.styles import build_stylesheet


def run() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName(config.APP_NAME)
    app.setApplicationVersion(config.APP_VERSION)
    app.setStyleSheet(build_stylesheet())

    config.ensure_workspace_root()

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
    
