"""
GAIA data models — Project, Sample, Equipment, and workspace records.

Using dataclasses for readability and free JSON serialization via asdict().
Every model has a `.to_dict()` and a `.from_dict()` so storage.py can
round-trip them through JSON without reflection magic.

IDs are short random strings (uid()) rather than UUIDs because they're only
unique within a single registry file and readability matters more here than
global uniqueness.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, date
from typing import Any
import secrets
import re


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

def uid() -> str:
    """Short random identifier, URL-safe, ~7 chars."""
    return secrets.token_urlsafe(5)


def slugify(text: str) -> str:
    """Turn a project name into a filesystem-safe folder name.

    Lowercases, strips accents we can't round-trip, keeps a-z 0-9 and hyphens,
    collapses whitespace to single hyphens, trims length. Never returns an
    empty string — falls back to 'untitled'.
    """
    text = (text or "").lower().strip()
    # Strip any char that's not alphanumeric, whitespace, or hyphen
    text = re.sub(r"[^a-z0-9\s\-]", "", text)
    # Collapse whitespace to single hyphen
    text = re.sub(r"\s+", "-", text)
    # Collapse multiple hyphens
    text = re.sub(r"-+", "-", text).strip("-")
    return text[:60] or "untitled"


def today_iso() -> str:
    """Today's date as YYYY-MM-DD (ISO 8601 short form)."""
    return date.today().isoformat()


def now_iso() -> str:
    """Current timestamp as ISO 8601 with seconds precision."""
    return datetime.now().isoformat(timespec="seconds")


# -----------------------------------------------------------------------------
# Equipment
# -----------------------------------------------------------------------------

@dataclass
class Equipment:
    """A piece of lab apparatus registered to a project.

    `kind` is one of the EQUIPMENT_KINDS ids (e.g. 'permeameter_ch',
    'pycnometer'). Kind decides which edit dialog is used and which
    tests can reference this equipment.

    `specs` holds kind-specific dimensions/calibrations as a flat dict
    of primitive values. Schema varies by kind; the per-kind dialog
    validates fields it cares about.

    `edit_history` is an audit log of changes made after the equipment
    was first referenced by test data. Each entry records the
    timestamp, a user-entered reason, and the before/after specs.
    Empty until the first post-reference edit.
    """
    id: str = field(default_factory=uid)
    kind: str = ""
    label: str = ""
    specs: dict[str, Any] = field(default_factory=dict)
    notes: str = ""
    created_at: str = field(default_factory=now_iso)
    edit_history: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Equipment":
        # Tolerate registry entries written before new fields existed.
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


# -----------------------------------------------------------------------------
# Sample
# -----------------------------------------------------------------------------

@dataclass
class Sample:
    """A single soil sample within a project.

    `label` is GAIA's internal identifier (e.g. "S-001") and is
    immutable once created — test data files are stored on disk using
    the label as part of the filename, so renaming would orphan them.

    `alias` is a free-text optional identifier for linking to external
    databases (field sampling IDs, client codes, etc.). Fully editable.

    `tests` tracks *assignment* only — actual test data lives on disk
    in the project workspace, not in this model.
    """
    id: str = field(default_factory=uid)
    label: str = ""                # immutable after creation, e.g. "S-001"
    alias: str = ""                # external identifier, editable
    tests: list[str] = field(default_factory=list)
    soil_type: str = "mineral"     # "mineral" | "organic" — affects drying temp, etc.
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Sample":
        # Tolerate registry entries written before `alias` existed;
        # default to empty string for any missing field.
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


# -----------------------------------------------------------------------------
# Project
# -----------------------------------------------------------------------------

@dataclass
class Project:
    """A research project — the top-level organizational unit in GAIA.

    `slug` is derived from `name` and used as the folder name on disk.
    Must be unique within the registry (enforced by storage.py on save).

    `code` is a short human-readable identifier like "P-001" auto-assigned
    at creation time, independent of the slug.
    """
    id: str = field(default_factory=uid)
    code: str = ""
    name: str = ""
    slug: str = ""
    location: str = ""
    date: str = field(default_factory=today_iso)
    person_in_charge: str = ""
    technicians: list[str] = field(default_factory=list)
    samples: list[Sample] = field(default_factory=list)
    equipment: list[Equipment] = field(default_factory=list)
    status: str = "active"         # "active" | "archived" | "complete"
    created_at: str = field(default_factory=now_iso)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["samples"] = [s.to_dict() for s in self.samples]
        d["equipment"] = [e.to_dict() for e in self.equipment]
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Project":
        # asdict() on nested dataclasses gave us plain dicts; rebuild them.
        samples = [Sample.from_dict(s) for s in d.get("samples", [])]
        equipment = [Equipment.from_dict(e) for e in d.get("equipment", [])]
        # Copy without the nested lists, then re-attach the typed ones
        core = {k: v for k, v in d.items() if k not in ("samples", "equipment")}
        return cls(**core, samples=samples, equipment=equipment)