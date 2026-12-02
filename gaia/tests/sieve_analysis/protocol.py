"""
Sieve Analysis (ASTM D422-63 reapproved 2007) — protocol metadata.

Single source of truth for constants, labels, and procedure guidance.
No Qt, no I/O — pure data.

Material source options:
  "washed_hydrometer"  — same specimen used in hydrometer, washed through
                         No. 200 (0.075 mm) sieve, oven-dried, then sieved.
  "separate_portion"   — independent portion of the same bulk sample.
  "standalone"         — sieve analysis only, no hydrometer link.
"""

from __future__ import annotations

TEST_ID   = "sieve_analysis"
TEST_CODE = "Sieve"
ASTM_REF  = "ASTM D422"

SIEVE_SET_KIND = "sieve_set"

SOURCE_WASHED_HYDRO = "washed_hydrometer"
SOURCE_SEPARATE     = "separate_portion"
SOURCE_STANDALONE   = "standalone"

MATERIAL_SOURCE_LABELS: dict[str, str] = {
    SOURCE_WASHED_HYDRO: "Washed hydrometer material (same specimen)",
    SOURCE_SEPARATE:     "Separate portion of same bulk sample",
    SOURCE_STANDALONE:   "Standalone — no hydrometer link",
}

NO200_MM: float = 0.075   # No. 200 sieve — junction between hyd. and sieve data

DECIMALS_MASS:  int = 2
DECIMALS_PCT:   int = 1
DECIMALS_D:     int = 4
DECIMALS_COEFF: int = 2


def procedure_guidance() -> list[str]:
    return [
        "1 · SAMPLE PREPARATION",
        "  Washed hydrometer material:",
        "    After hydrometer test, wash the suspension through a No. 200 (0.075 mm)",
        "    sieve using distilled water until wash water runs clear.",
        "    Transfer retained material to a container; oven-dry at 110 deg C.",
        "    Use the oven-dry mass as the specimen dry mass.",
        "  Separate portion:",
        "    Weigh a representative portion from the same bulk sample.",
        "    Oven-dry if moist. Record dry mass.",
        "",
        "2 · SIEVE SETUP",
        "  Arrange sieves in decreasing opening order (largest on top) with pan.",
        "  Transfer dry specimen to the top sieve.",
        "  Shake for 10 minutes on a mechanical shaker (ASTM D422 Sec. 9).",
        "",
        "3 · WEIGHING",
        "  Weigh material retained on each sieve to 0.1 g.",
        "  Weigh material in the pan (< smallest sieve opening).",
        "  Verify: total retained mass within 0.3% of original dry mass.",
        "",
        "4 · CALCULATION",
        "  Compute % retained, cumulative % retained, and % passing per sieve.",
        "  Determine D10, D30, D60 by log-linear interpolation.",
        "  Compute Cu = D60 / D10 and Cc = D30^2 / (D60 x D10).",
        "  If hydrometer data linked (separate portion): scale hydrometer Nm",
        "  values by (% passing No. 200 from sieve / 100) per ASTM D422 Sec. 10.2.",
    ]
