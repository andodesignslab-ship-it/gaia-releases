"""
The 10 tests GAIA supports, registered centrally.

This module is intentionally data-only — no UI, no calculations. Each
test's actual logic lives in its own subpackage under gaia/tests/, and
those modules register themselves as they're implemented. For now
we only need the catalog so the UI can display test names, codes,
and colors.

Ordering matters: it's the display order everywhere tests are listed.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TestMeta:
    """Static metadata for a test. Calculations live elsewhere."""
    id: str              # stable internal key, used in storage
    name: str            # long form for reports and detail views
    short: str           # short form for narrow columns
    code: str            # compact code for chips/badges, e.g. "PSA·L"
    blurb: str           # one-line description
    accent: str          # palette key — used by styles.py


TESTS: tuple[TestMeta, ...] = (
    TestMeta(
        id="laser_psa",
        name="Particle Size — Laser Refractometry",
        short="Laser PSA",
        code="PSA·L",
        blurb="Laser diffraction particle-size analysis",
        accent="clay",
    ),
    TestMeta(
        id="hydrometer",
        name="Particle Size — Hydrometer",
        short="Hydrometer",
        code="PSA·H",
        blurb="Sedimentation-based particle-size analysis (ASTM D7928)",
        accent="bronze",
    ),
    TestMeta(
        id="sieve_analysis",
        name="Particle Size — Sieve Analysis",
        short="Sieve",
        code="PSA·S",
        blurb="Mechanical sieve gradation and combined PSD curve (ASTM D422)",
        accent="clay",
    ),
    TestMeta(
        id="whc",
        name="Water Holding Capacity",
        short="WHC",
        code="WHC",
        blurb="Maximum water retention measurement",
        accent="moss",
    ),
    TestMeta(
        id="moisture",
        name="Moisture Content",
        short="Moisture",
        code="MC",
        blurb="Gravimetric water content (ASTM D2216)",
        accent="slate",
    ),
    TestMeta(
        id="perm_ch",
        name="Permeability — Constant Head",
        short="Perm · CH",
        code="PERM·CH",
        blurb="Type 1 — coarse-grained soils, steady flow (ASTM D2434)",
        accent="ochre",
    ),
    TestMeta(
        id="perm_fh",
        name="Permeability — Falling Head",
        short="Perm · FH",
        code="PERM·FH",
        blurb="Type 2 — fine-grained soils, timed drop (ASTM D5084)",
        accent="sand",
    ),
    TestMeta(
        id="loi",
        name="Loss of Ignition",
        short="LOI",
        code="LOI",
        blurb="Organic matter by combustion at 550 °C",
        accent="rust",
    ),
    TestMeta(
        id="density",
        name="Density — Dry & Wet",
        short="Density",
        code="DEN",
        blurb="Bulk density · min · max · theoretical max (ASTM D7263-21)",
        accent="forest",
    ),
    TestMeta(
        id="specific_gravity",
        name="Specific Gravity",
        short="Specific Gravity",
        code="SG",
        blurb="Pycnometer-based true particle density (ASTM D854)",
        accent="ink",
    ),
    TestMeta(
        id="ph",
        name="pH",
        short="pH",
        code="pH",
        blurb="Acidity in water and 0.01 M CaCl₂ (ASTM D4972)",
        accent="clay",
    ),
)


# Fast lookup by id — tests are referenced by id almost everywhere.
TESTS_BY_ID: dict[str, TestMeta] = {t.id: t for t in TESTS}


def get_test(test_id: str) -> TestMeta | None:
    """Return the TestMeta for a given id, or None if unknown."""
    return TESTS_BY_ID.get(test_id)