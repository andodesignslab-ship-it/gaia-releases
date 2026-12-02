"""
Persistence layer for GAIA.

Two responsibilities:
  1. Read/write the registry.json file holding all Project metadata.
  2. Create and manage per-project workspace folders on disk.

The registry is loaded fully into memory on startup (fine for hundreds
of projects; we'd revisit if it grew to thousands). Writes happen on
every mutation — we take the small perf hit in exchange for crash safety.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from .config import (
    REGISTRY_FILE,
    WORKSPACE_ROOT,
    PROJECT_SUBFOLDERS,
    ensure_workspace_root,
)
from .models import Project


# -----------------------------------------------------------------------------
# Registry I/O
# -----------------------------------------------------------------------------

def load_registry() -> list[Project]:
    """Load all projects from registry.json.

    Returns an empty list if the registry doesn't exist yet (first run)
    or if it's malformed (we log and refuse to guess at corrupt data).
    """
    ensure_workspace_root()
    if not REGISTRY_FILE.exists():
        return []
    try:
        raw = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        # A corrupt registry is a serious problem — don't silently
        # start from scratch and lose the user's work. The UI layer
        # will surface this; for now just fail loud.
        raise RuntimeError(
            f"registry.json is corrupt ({e}). Please inspect manually."
        ) from e
    projects_raw = raw.get("projects", [])
    return [Project.from_dict(p) for p in projects_raw]


def save_registry(projects: list[Project]) -> None:
    """Atomically write the registry to disk.

    We write to a temp file first and rename over the real one. On
    Windows, os.replace is atomic when source and dest are on the
    same filesystem, so a crash mid-write leaves the old file intact.
    """
    ensure_workspace_root()
    payload = {
        "version": 1,
        "projects": [p.to_dict() for p in projects],
    }
    tmp = REGISTRY_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(REGISTRY_FILE)


# -----------------------------------------------------------------------------
# Project workspace (folders on disk)
# -----------------------------------------------------------------------------

def project_path(project: Project) -> Path:
    """Absolute path to a project's workspace folder."""
    return WORKSPACE_ROOT / project.slug

def workspace_exists(project: Project) -> bool:
    """Check whether the project's folder tree still exists on disk.

    Registry and filesystem can drift out of sync — a user may have
    deleted a folder in File Explorer, or a folder may have been moved
    to external storage. We don't silently recreate or auto-delete;
    the UI surfaces the discrepancy and lets the user decide.
    """
    return project_path(project).is_dir()

def create_project_workspace(project: Project) -> Path:
    """Create the folder tree for a newly-registered project.

    Creates the project folder plus all configured subfolders. Safe
    to call on an existing workspace — missing subfolders are created,
    existing ones left alone.
    """
    root = project_path(project)
    root.mkdir(parents=True, exist_ok=True)
    for sub in PROJECT_SUBFOLDERS:
        (root / sub).mkdir(exist_ok=True)
    return root


def delete_project_workspace(project: Project) -> None:
    """Remove a project's entire folder tree from disk.

    This is destructive — the caller must have confirmed with the user
    and is responsible for also removing the project from the registry.
    If the folder doesn't exist (already gone, or never created),
    this is a silent no-op.
    """
    root = project_path(project)
    if root.exists():
        shutil.rmtree(root)


# -----------------------------------------------------------------------------
# Project code assignment
# -----------------------------------------------------------------------------

def next_project_code(projects: list[Project]) -> str:
    """Generate the next sequential project code, e.g. 'P-007'.

    Parses existing codes like 'P-###' and picks max+1. Codes that
    don't match the pattern (imported, renamed, etc.) are ignored for
    the purpose of numbering.
    """
    max_n = 0
    for p in projects:
        if p.code.startswith("P-"):
            try:
                n = int(p.code[2:])
                if n > max_n:
                    max_n = n
            except ValueError:
                pass
    return f"P-{max_n + 1:03d}"


def slug_is_unique(slug: str, projects: list[Project], exclude_id: str | None = None) -> bool:
    """Check whether `slug` is free to use.

    `exclude_id` lets a project's rename operation ignore its own
    current slug when checking for collisions.
    """
    for p in projects:
        if p.id == exclude_id:
            continue
        if p.slug == slug:
            return False
    return True
# -----------------------------------------------------------------------------
# Sample utilities
# -----------------------------------------------------------------------------

def next_sample_label(project: Project, prefix: str = "S") -> str:
    """Generate the next sample label for a project.

    Strategy: max existing sequence number + 1. Gaps from deletions
    remain permanent — if a project has S-001, S-002, S-004, the next
    one is S-005 rather than refilling S-003. This preserves
    traceability; a given label always refers to one specific sample,
    never recycled.

    Labels that don't match the "PREFIX-NNN" pattern (imported,
    renamed, custom) are ignored for numbering purposes.
    """
    max_n = 0
    marker = f"{prefix}-"
    for s in project.samples:
        if not s.label.startswith(marker):
            continue
        suffix = s.label[len(marker):]
        try:
            n = int(suffix)
            if n > max_n:
                max_n = n
        except ValueError:
            continue
    return f"{prefix}-{max_n + 1:03d}"


def infer_sample_prefix(project: Project, fallback: str = "S") -> str:
    """Best guess at the prefix used for a project's sample labels.

    Looks at existing labels in the form 'PREFIX-NNN' and returns the
    most common prefix. Falls back to the given default when there
    are no parseable labels yet (e.g. empty project).
    """
    from collections import Counter
    counts: Counter[str] = Counter()
    for s in project.samples:
        if "-" in s.label:
            head, _, tail = s.label.rpartition("-")
            if head and tail.isdigit():
                counts[head] += 1
    if not counts:
        return fallback
    return counts.most_common(1)[0][0]


def sample_data_files(project: Project, sample) -> list[Path]:
    """Return all files on disk recorded for this sample.

    Searches the project's data-processing, analysis, results, and
    reports folders for files whose names contain the sample's label.
    Used by the UI to detect "sample has data" when deciding whether
    a delete needs double-confirmation.

    Returns an empty list if the workspace doesn't exist yet or no
    matching files are found.
    """
    root = project_path(project)
    if not root.is_dir():
        return []
    label = sample.label
    if not label:
        return []
    matches: list[Path] = []
    # Simple glob match on label being a substring of the filename.
    # Precise enough for now — we'll tighten this when the data-entry
    # modules start writing structured paths like
    # data-processing/moisture-content/<label>.json
    for path in root.rglob("*"):
        if path.is_file() and label in path.name:
            matches.append(path)
    return matches

# -----------------------------------------------------------------------------
# Equipment utilities
# -----------------------------------------------------------------------------

def equipment_referenced_in_data(project: Project, equipment_id: str) -> bool:
    """Whether this equipment has been referenced in any recorded test data.

    Until test-data-entry modules are implemented, this always returns
    False — nothing is written anywhere that references equipment yet.
    Once those modules exist, they'll write JSON files in the project's
    workspace that name the equipment id they used; this function will
    scan for those references.

    The UI uses this to decide whether editing equipment requires the
    "reason for change" audit log. Before first reference, edits are
    unrestricted; after, every edit is logged.
    """
    root = project_path(project)
    if not root.is_dir() or not equipment_id:
        return False
    # Naive scan: any JSON file in data-processing/ containing the
    # equipment id is a reference. Precise enough until the data-entry
    # modules land with structured file paths and a stricter check.
    data_dir = root / "data-processing"
    if not data_dir.is_dir():
        return False
    needle = f'"{equipment_id}"'
    try:
        for path in data_dir.rglob("*.json"):
            try:
                if needle in path.read_text(encoding="utf-8"):
                    return True
            except OSError:
                continue
    except OSError:
        return False
    return False