"""
Shared Particle-Size Distribution (PSD) chart utilities.

PSDCanvas  — QWidget embedding a live-updating matplotlib figure.
             Used in both hydrometer and sieve data-entry dialogs.

render_psd_png_bytes() — renders to PNG bytes for ReportLab PDF embedding.

Chart conventions:
  X: log scale, coarser on LEFT (large diameter on left, decreasing right)
  Y: % finer (passing), 0-100 linear
  Grain-size zones: Clay | Silt | Sand | Gravel
"""

from __future__ import annotations

import io
from typing import Sequence

import matplotlib
matplotlib.use("QtAgg")

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget

# ---------------------------------------------------------------------------
# Grain-size boundary constants (mm)
# ---------------------------------------------------------------------------
_CLAY_SILT_MM   = 0.002
_SILT_SAND_MM   = 0.075
_SAND_GRAVEL_MM = 4.75

_X_MIN = 0.0001
_X_MAX = 100.0

_ZONE_GRAVEL = "#f5ead0"
_ZONE_SAND   = "#faf5e0"
_ZONE_SILT   = "#eeeef6"
_ZONE_CLAY   = "#ddeef6"
_BG          = "#faf8f5"


# ---------------------------------------------------------------------------
# Core drawing helper
# ---------------------------------------------------------------------------

def _draw_psd_axes(
    ax,
    hydro_Ds: Sequence[float] | None,
    hydro_Ns: Sequence[float] | None,
    sieve_Ds: Sequence[float] | None,
    sieve_Ns: Sequence[float] | None,
    laser_Ds: Sequence[float] | None = None,
    laser_Ns: Sequence[float] | None = None,
) -> None:
    """Fill a matplotlib Axes with the PSD chart."""
    ax.set_facecolor(_BG)

    # Zone shading (drawn with x-inverted limits in mind: X_MAX on left)
    ax.axvspan(_X_MAX,          _SAND_GRAVEL_MM, color=_ZONE_GRAVEL, alpha=0.55, zorder=0)
    ax.axvspan(_SAND_GRAVEL_MM, _SILT_SAND_MM,   color=_ZONE_SAND,   alpha=0.55, zorder=0)
    ax.axvspan(_SILT_SAND_MM,   _CLAY_SILT_MM,   color=_ZONE_SILT,   alpha=0.55, zorder=0)
    ax.axvspan(_CLAY_SILT_MM,   _X_MIN,          color=_ZONE_CLAY,   alpha=0.55, zorder=0)

    # Boundary dashed lines
    for b in (_CLAY_SILT_MM, _SILT_SAND_MM, _SAND_GRAVEL_MM):
        ax.axvline(b, color="#aaa", linewidth=0.8, linestyle="--", zorder=1)

    # Zone labels near top
    _zone_labels = [
        (_X_MAX * 0.30,                               "Gravel"),
        ((_SAND_GRAVEL_MM * _X_MAX) ** 0.5 * 0.07,   "Sand"),
        ((_SILT_SAND_MM   * _SAND_GRAVEL_MM) ** 0.5,  "Silt"),
        ((_CLAY_SILT_MM   * _SILT_SAND_MM)  ** 0.5,   "Clay"),
    ]
    for xz, lbl in _zone_labels:
        ax.text(xz, 97, lbl, ha="center", va="top", fontsize=7,
                color="#999", fontstyle="italic", zorder=2)

    # Plot series
    active = 0
    has_data = False
    if hydro_Ds and hydro_Ns and len(hydro_Ds) >= 1:
        pairs = sorted(zip(hydro_Ds, hydro_Ns))
        ax.plot([p[0] for p in pairs], [p[1] for p in pairs],
                "o-", color="#7b6b4a", linewidth=1.8, markersize=5,
                label="Hydrometer", zorder=4)
        has_data = True
        active += 1

    if sieve_Ds and sieve_Ns and len(sieve_Ds) >= 1:
        pairs = sorted(zip(sieve_Ds, sieve_Ns))
        ax.plot([p[0] for p in pairs], [p[1] for p in pairs],
                "s-", color="#3a6b7b", linewidth=1.8, markersize=5,
                label="Sieve", zorder=4)
        has_data = True
        active += 1

    if laser_Ds and laser_Ns and len(laser_Ds) >= 1:
        pairs = sorted(zip(laser_Ds, laser_Ns))
        ax.plot([p[0] for p in pairs], [p[1] for p in pairs],
                "D-", color="#6a4daa", linewidth=1.8, markersize=5,
                label="Laser PSA", zorder=4)
        has_data = True
        active += 1

    if not has_data:
        ax.text(0.5, 0.5, "No data yet", transform=ax.transAxes,
                ha="center", va="center", fontsize=10, color="#ccc",
                fontstyle="italic")

    # Axes config
    ax.set_xscale("log")
    ax.set_xlim(_X_MAX, _X_MIN)   # coarser on left
    ax.set_ylim(0, 100)
    ax.set_xlabel("Particle Diameter (mm)", fontsize=8)
    ax.set_ylabel("% Finer", fontsize=8)
    ax.tick_params(axis="both", labelsize=7)
    ax.grid(True, which="both",  axis="x", color="#ddd", linewidth=0.5, zorder=1)
    ax.grid(True, which="major", axis="y", color="#ddd", linewidth=0.5, zorder=1)

    if has_data and active >= 2:
        ax.legend(fontsize=7, framealpha=0.85, loc="lower left")


# ---------------------------------------------------------------------------
# Static figure for PDF export
# ---------------------------------------------------------------------------

def render_psd_png_bytes(
    hydro_Ds: Sequence[float] | None = None,
    hydro_Ns: Sequence[float] | None = None,
    sieve_Ds: Sequence[float] | None = None,
    sieve_Ns: Sequence[float] | None = None,
    laser_Ds: Sequence[float] | None = None,
    laser_Ns: Sequence[float] | None = None,
    width_in: float = 6.5,
    height_in: float = 3.2,
    dpi: int = 150,
) -> bytes:
    """Render the PSD chart to PNG bytes suitable for ReportLab Image().

    Uses FigureCanvasAgg directly to avoid any conflict with the running
    Qt event loop (matplotlib.pyplot uses global state tied to the active
    GUI backend, which can hang or fail when called from within a Qt app).
    """
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig = Figure(figsize=(width_in, height_in), dpi=dpi)
    fig.patch.set_facecolor(_BG)
    FigureCanvasAgg(fig)  # attaches the Agg renderer without showing a window
    ax = fig.add_subplot(111)
    _draw_psd_axes(ax, hydro_Ds, hydro_Ns, sieve_Ds, sieve_Ns, laser_Ds, laser_Ns)
    fig.tight_layout(pad=0.6)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight", facecolor=_BG)
    buf.seek(0)
    return buf.read()


# ---------------------------------------------------------------------------
# Live Qt widget
# ---------------------------------------------------------------------------

class PSDCanvas(QWidget):
    """Embeddable PSD chart widget with debounced refresh.

    Call refresh() on every data change (debounced 300 ms).
    Call refresh_now() after a confirmed save to draw immediately.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fig = Figure(figsize=(6.5, 3.0), dpi=96)
        self._fig.patch.set_facecolor(_BG)
        self._canvas = FigureCanvasQTAgg(self._fig)
        self._canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._canvas)
        self.setMinimumHeight(240)

        self._pending: tuple | None = None
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(300)
        self._debounce.timeout.connect(self._do_refresh)

        self._draw(None, None, None, None)

    def refresh(
        self,
        hydro_Ds: Sequence[float] | None = None,
        hydro_Ns: Sequence[float] | None = None,
        sieve_Ds: Sequence[float] | None = None,
        sieve_Ns: Sequence[float] | None = None,
        laser_Ds: Sequence[float] | None = None,
        laser_Ns: Sequence[float] | None = None,
    ) -> None:
        """Schedule a debounced redraw (safe to call on every spin change)."""
        self._pending = (hydro_Ds, hydro_Ns, sieve_Ds, sieve_Ns, laser_Ds, laser_Ns)
        self._debounce.start()

    def refresh_now(
        self,
        hydro_Ds: Sequence[float] | None = None,
        hydro_Ns: Sequence[float] | None = None,
        sieve_Ds: Sequence[float] | None = None,
        sieve_Ns: Sequence[float] | None = None,
        laser_Ds: Sequence[float] | None = None,
        laser_Ns: Sequence[float] | None = None,
    ) -> None:
        """Immediate redraw — call after a confirmed Calculate & Save."""
        self._debounce.stop()
        self._pending = None
        self._draw(hydro_Ds, hydro_Ns, sieve_Ds, sieve_Ns, laser_Ds, laser_Ns)

    def _do_refresh(self) -> None:
        if self._pending is not None:
            self._draw(*self._pending)
            self._pending = None

    def _draw(self, hDs, hNs, sDs, sNs, lDs=None, lNs=None) -> None:
        self._fig.clear()
        ax = self._fig.add_subplot(111)
        _draw_psd_axes(ax, hDs, hNs, sDs, sNs, lDs, lNs)
        self._fig.tight_layout(pad=0.5)
        self._canvas.draw_idle()
