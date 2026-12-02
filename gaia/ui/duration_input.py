"""
DurationInput — elapsed-time entry that accepts seconds OR hh:mm:ss.

Drop-in replacement for a seconds QDoubleSpinBox:
    .value()        -> float seconds
    .setValue(s)    -> set from float seconds
    .valueChanged   -> Signal(float) emitting seconds

The underlying value is always seconds, so callers' calc/storage code is
unchanged. The mode toggle only changes how the time is typed:

    [ s ]        one spinbox in seconds (0.1 s resolution)
    [ hh:mm:ss ] three spinboxes: hours (0–9999), minutes (0–59),
                 seconds (0–59.9)

Upper limit: MAX_SECONDS (9999 h 59 min 59.9 s ≈ 416 days).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QStackedWidget,
    QWidget,
)

MAX_HOURS: int = 9999
MAX_SECONDS: float = MAX_HOURS * 3600.0 + 59 * 60.0 + 59.9

MODE_SECONDS = "s"
MODE_HMS = "hh:mm:ss"

from ..timefmt import (  # noqa: E402,F401  (re-exported)
    AUTO_HMS_THRESHOLD_S,
    format_hms,
    format_seconds_with_hms,
)


class DurationInput(QWidget):
    """Seconds / hh:mm:ss duration editor. Always reports seconds."""

    #: Width that fits the hh:mm:ss boxes + mode selector without overlap.
    PREFERRED_WIDTH: int = 360

    valueChanged = Signal(float)

    def __init__(
        self,
        seconds: float = 0.0,
        minimum: float = 0.0,
        mode: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._minimum = float(minimum)
        self._syncing = False

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)

        self._mode_combo = QComboBox()
        self._mode_combo.addItems([MODE_SECONDS, MODE_HMS])
        self._mode_combo.setFixedWidth(118)
        self._mode_combo.setToolTip(
            "Enter the time in seconds, or as hours : minutes : seconds "
            "for long tests. The value is stored in seconds either way."
        )

        self._stack = QStackedWidget()

        # --- seconds page --------------------------------------------- #
        self._sec_spin = QDoubleSpinBox()
        self._sec_spin.setDecimals(1)
        self._sec_spin.setRange(self._minimum, MAX_SECONDS)
        self._sec_spin.setSingleStep(5.0)
        self._sec_spin.setSuffix("  s")
        self._sec_spin.setFixedWidth(150)
        sec_page = QWidget()
        sl = QHBoxLayout(sec_page)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(self._sec_spin)
        sl.addStretch()

        # --- hh:mm:ss page -------------------------------------------- #
        # No up/down buttons and slim padding: with the app-wide spinbox
        # padding + arrow buttons, three boxes cannot fit legibly.  Values
        # are typed (mouse wheel / arrow keys still step them).
        def _hms_box(box, width: int, suffix: str, tip: str):
            box.setButtonSymbols(QAbstractSpinBox.NoButtons)
            box.setAlignment(Qt.AlignCenter)
            box.setSuffix(suffix)
            box.setFixedWidth(width)
            box.setToolTip(tip)
            box.setStyleSheet("padding: 8px 4px;")
            return box

        self._h_spin = _hms_box(QSpinBox(), 78, " h", f"Hours (0–{MAX_HOURS})")
        self._h_spin.setRange(0, MAX_HOURS)
        self._m_spin = _hms_box(QSpinBox(), 62, " m", "Minutes (0–59)")
        self._m_spin.setRange(0, 59)
        self._s_spin = _hms_box(QDoubleSpinBox(), 74, " s", "Seconds (0–59.9)")
        self._s_spin.setDecimals(1)
        self._s_spin.setRange(0.0, 59.9)
        hms_page = QWidget()
        hl = QHBoxLayout(hms_page)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(3)
        for i, box in enumerate((self._h_spin, self._m_spin, self._s_spin)):
            if i:
                colon = QLabel(":")
                colon.setFixedWidth(6)
                colon.setAlignment(Qt.AlignCenter)
                colon.setStyleSheet("font-weight: bold; background: transparent;")
                hl.addWidget(colon)
            hl.addWidget(box)
        hl.addStretch()

        self._stack.addWidget(sec_page)
        self._stack.addWidget(hms_page)

        row.addWidget(self._stack)
        row.addWidget(self._mode_combo)

        self._sec_spin.valueChanged.connect(self._on_seconds_edited)
        for sp in (self._h_spin, self._m_spin, self._s_spin):
            sp.valueChanged.connect(self._on_hms_edited)
        self._mode_combo.currentTextChanged.connect(self._on_mode_changed)

        if mode is None:
            mode = MODE_HMS if seconds >= AUTO_HMS_THRESHOLD_S else MODE_SECONDS
        self._set_seconds_silently(seconds)
        self.setMode(mode)

    # ------------------------------------------------------------------ #
    # Public API (QDoubleSpinBox-compatible subset)                       #
    # ------------------------------------------------------------------ #

    def value(self) -> float:
        return float(self._sec_spin.value())

    def setValue(self, seconds: float) -> None:
        old = self.value()
        self._set_seconds_silently(seconds)
        if abs(self.value() - old) > 1e-9:
            self.valueChanged.emit(self.value())

    def mode(self) -> str:
        return self._mode_combo.currentText()

    def setMode(self, mode: str) -> None:
        idx = 1 if mode == MODE_HMS else 0
        self._mode_combo.setCurrentIndex(idx)
        self._stack.setCurrentIndex(idx)

    # ------------------------------------------------------------------ #
    # Internals                                                           #
    # ------------------------------------------------------------------ #

    def _set_seconds_silently(self, seconds: float) -> None:
        seconds = max(self._minimum, min(MAX_SECONDS, float(seconds or 0.0)))
        tenths = int(round(seconds * 10))
        h, rem = divmod(tenths, 36000)
        m, rem = divmod(rem, 600)
        self._syncing = True
        try:
            self._sec_spin.setValue(tenths / 10.0)
            self._h_spin.setValue(min(h, MAX_HOURS))
            self._m_spin.setValue(m)
            self._s_spin.setValue(rem / 10.0)
        finally:
            self._syncing = False

    def _on_seconds_edited(self, _v: float) -> None:
        if self._syncing:
            return
        self._set_seconds_silently(self._sec_spin.value())
        self.valueChanged.emit(self.value())

    def _on_hms_edited(self, _v: float) -> None:
        if self._syncing:
            return
        total = (
            self._h_spin.value() * 3600.0
            + self._m_spin.value() * 60.0
            + self._s_spin.value()
        )
        self._syncing = True
        try:
            self._sec_spin.setValue(max(self._minimum, round(total, 1)))
        finally:
            self._syncing = False
        self.valueChanged.emit(self.value())

    def _on_mode_changed(self, mode: str) -> None:
        self._stack.setCurrentIndex(1 if mode == MODE_HMS else 0)
