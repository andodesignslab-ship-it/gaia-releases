"""
Duration formatting helpers (pure — no Qt). Shared by the DurationInput
widget and by PDF reports.
"""

from __future__ import annotations

# Durations at or above this are also shown as h:mm:ss.
AUTO_HMS_THRESHOLD_S: float = 3600.0


def format_hms(seconds: float | None) -> str:
    """Format seconds as h:mm:ss(.s), e.g. 3725.5 -> '1:02:05.5'."""
    if seconds is None:
        return "—"
    tenths = int(round(max(0.0, float(seconds)) * 10))
    h, rem = divmod(tenths, 36000)
    m, rem = divmod(rem, 600)
    s_int, s_tenth = divmod(rem, 10)
    s_txt = f"{s_int:02d}" + (f".{s_tenth}" if s_tenth else "")
    return f"{h}:{m:02d}:{s_txt}"


def format_seconds_with_hms(seconds: float | None, sep: str = " ") -> str:
    """'725.0' for short durations; '7265.0 (2:01:05)' once ≥ 1 h.

    Pass sep="\n" to put the h:mm:ss part on its own line (table cells).
    """
    if seconds is None:
        return "—"
    s = float(seconds)
    if s >= AUTO_HMS_THRESHOLD_S:
        return f"{s:.1f}{sep}({format_hms(s)})"
    return f"{s:.1f}"
