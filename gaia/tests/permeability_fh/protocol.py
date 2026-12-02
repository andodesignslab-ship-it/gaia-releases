"""
Permeability — Falling Head (ASTM D5084) — test constants and procedure guidance.
"""

from __future__ import annotations

TEST_ID   = "perm_fh"
TEST_CODE = "PERM·FH"
ASTM_REF  = "ASTM D5084"

DEFAULT_TEMP_C = 20.0

DECIMALS_K    = 6
DECIMALS_LEN  = 2
DECIMALS_TIME = 1


def procedure_guidance() -> list[str]:
    return [
        "1. Prepare specimen: trim to fit mold, record diameter and length.",
        "2. Record standpipe internal diameter (used to compute standpipe area a).",
        "3. Saturate specimen and de-air water lines; back-pressure saturation recommended.",
        "4. Fill standpipe to starting head h1; confirm no leaks.",
        "5. Open outlet valve; start timer simultaneously.",
        "6. Record elapsed time t (s) when head drops to target h2.",
        "7. Record water temperature at the time of measurement.",
        "8. Repeat for additional trials; refill standpipe to same h1 each time.",
        "9. Enter all trial data below. k_20 is automatically corrected for temperature.",
    ]
