"""
Catalog of equipment kinds GAIA supports.

Each kind is metadata only — it tells the UI how to present equipment
(name, icon, category, which test(s) consume it) and hints at its
schema. Actual field validation and editing happens in per-kind
dialogs under gaia/ui/equipment_edit_dialogs.py.

Categories:
  - "project"  → registered once per project, reused across samples.
  - "sample"   → calibration varies per specimen/run; picked during
                 test data entry. Registered here for reuse.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EquipmentKindMeta:
    """Static metadata for one kind of equipment."""
    id: str                   # stable internal key — stored on Equipment.kind
    name: str                 # long form, e.g. "Permeameter — Constant Head"
    short: str                # short form for group headers
    category: str             # "project" | "sample"
    blurb: str                # one-line description
    accent: str               # palette key, used by styles


# Order here is the order they appear in the UI's "Add equipment" menu
# and the order their groups appear in the registry panel.
EQUIPMENT_KINDS: tuple[EquipmentKindMeta, ...] = (
    EquipmentKindMeta(
        id="permeameter_ch",
        name="Permeameter — Constant Head",
        short="Permeameters · Constant Head",
        category="project",
        blurb="Rigid cylinder with manometer taps (ASTM D2434-style)",
        accent="ochre",
    ),
    EquipmentKindMeta(
        id="permeameter_fh",
        name="Permeameter — Falling Head",
        short="Permeameters · Falling Head",
        category="project",
        blurb="Flexible-wall cell or rigid drip setup (ASTM D5084-style)",
        accent="sand",
    ),
    EquipmentKindMeta(
        id="hydrometer",
        name="Hydrometer",
        short="Hydrometers",
        category="project",
        blurb="Sedimentation hydrometer (151H or 152H) for ASTM D7928",
        accent="bronze",
    ),
    EquipmentKindMeta(
        id="sed_cylinder",
        name="Sedimentation Cylinder",
        short="Sed. Cylinders",
        category="project",
        blurb="1000 mL glass sedimentation cylinder used with hydrometer (ASTM D7928)",
        accent="bronze",
    ),
    EquipmentKindMeta(
        id="sieve_set",
        name="Sieve Set",
        short="Sieve Sets",
        category="project",
        blurb="Stack of test sieves with declared openings",
        accent="clay",
    ),
    EquipmentKindMeta(
        id="balance",
        name="Balance",
        short="Balances",
        category="project",
        blurb="Analytical or precision balance with declared readability",
        accent="slate",
    ),
    EquipmentKindMeta(
        id="ph_meter",
        name="pH Meter",
        short="pH Meters",
        category="project",
        blurb="Potentiometer with electrode (ASTM D4972)",
        accent="forest",
    ),
    EquipmentKindMeta(
        id="vibratory_mold",
        name="Vibratory Mold",
        short="Vibratory Molds",
        category="project",
        blurb="Vibrating-table mold for max/min dry density (ASTM D4253/D4254)",
        accent="bronze_light",
    ),
    EquipmentKindMeta(
        id="pycnometer",
        name="Pycnometer",
        short="Pycnometers",
        category="sample",
        blurb="Water pycnometer — calibration varies per bottle (ASTM D854)",
        accent="moss",
    ),
    EquipmentKindMeta(
        id="crucible",
        name="Crucible",
        short="Crucibles",
        category="sample",
        blurb="Pre-weighed ignition crucible for LOI",
        accent="rust",
    ),
)

EQUIPMENT_BY_KIND: dict[str, EquipmentKindMeta] = {k.id: k for k in EQUIPMENT_KINDS}


def get_kind(kind_id: str) -> EquipmentKindMeta | None:
    return EQUIPMENT_BY_KIND.get(kind_id)


def kinds_by_category(category: str) -> list[EquipmentKindMeta]:
    return [k for k in EQUIPMENT_KINDS if k.category == category]


# -----------------------------------------------------------------------------
# Test -> equipment dependency map
# -----------------------------------------------------------------------------

# Tells the registry filter which equipment kinds are relevant given
# the tests a project's samples have been assigned. A balance is
# universal — every test weighs something — so balance is implied,
# not listed here.
#
# Keys use ids from tests_catalog.py.
TEST_EQUIPMENT_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "moisture":         (),                        # balance implied
    "density":          ("vibratory_mold",),                        # balance implied, ring ad-hoc
    "specific_gravity": ("pycnometer",),
    "ph":               ("ph_meter",),
    "hydrometer":       ("hydrometer", "sed_cylinder", "sieve_set"),
    "sieve_analysis":   ("sieve_set",),
    "laser_psa":        (),
    "perm_ch":          ("permeameter_ch",),
    "perm_fh":          ("permeameter_fh",),
    "loi":              ("crucible",),
    "whc":              (),
}

# Balance is always shown in the "relevant" view.
UNIVERSAL_KINDS: tuple[str, ...] = ("balance",)


def relevant_kinds_for_tests(assigned_tests: set[str]) -> set[str]:
    """Return the set of equipment kind ids relevant to a project.

    Universal kinds (balance) are always included. Other kinds are
    included only if at least one sample has the corresponding test
    assigned.
    """
    relevant: set[str] = set(UNIVERSAL_KINDS)
    for test_id in assigned_tests:
        for kind_id in TEST_EQUIPMENT_REQUIREMENTS.get(test_id, ()):
            relevant.add(kind_id)
    return relevant