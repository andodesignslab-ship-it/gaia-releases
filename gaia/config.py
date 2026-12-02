"""
GAIA configuration — paths, constants, application-wide settings.

All paths are derived from a single workspace root, which is where
GAIA creates per-project folder trees on disk. The registry file
(projects.json) lives alongside those folders.
"""

from pathlib import Path


# -----------------------------------------------------------------------------
# Filesystem
# -----------------------------------------------------------------------------

# Root directory where GAIA stores all project workspaces and the registry.
# Chosen per user: Documents/GAIA keeps everything in user-space (no admin
# rights needed) and surfaces alongside other work files.
WORKSPACE_ROOT: Path = Path.home() / "Documents" / "GAIA"

# Registry file — holds metadata for every project (list of samples,
# assigned tests, team, equipment, etc.). The actual test data/results
# live inside each project's folder on disk.
REGISTRY_FILE: Path = WORKSPACE_ROOT / "registry.json"

# Subfolders created inside every project workspace.
# Order matters: it's the display order in the UI.
PROJECT_SUBFOLDERS: tuple[str, ...] = (
    "data-processing",
    "analysis",
    "results",
    "reports",
)


# -----------------------------------------------------------------------------
# Application
# -----------------------------------------------------------------------------

APP_NAME: str = "GAIA"
APP_TAGLINE: str = "Geotechnical Analysis for Informed Applications"
APP_VERSION: str = "0.2.0"
APP_AUTHOR: str = "Andres Ospina Parra"
APP_LICENSE: str = "MIT"


# -----------------------------------------------------------------------------
# Measurement & calculation constants (shared across tests)
# -----------------------------------------------------------------------------

# Density of water at 20 °C (g/cm³). Used as the reference density for
# specific gravity, volumetric moisture, and density normalizations.
RHO_WATER_20C: float = 0.99821

# Balance readability required by the protocols we're implementing.
# The app enforces input precision to this many decimal places (grams).
BALANCE_READABILITY_G: float = 0.01


def asset_path(filename: str) -> Path:
    """Return the absolute path to a bundled asset (works frozen and in dev)."""
    import sys
    if getattr(sys, "frozen", False):
        base = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    else:
        base = Path(__file__).parent.parent  # repo root (GAIA-base/)
    return base / "assets" / filename


def ensure_workspace_root() -> Path:
    """Create the workspace root if it doesn't exist. Return the path.

    Called once at startup. Safe to call repeatedly — mkdir with
    exist_ok=True is a no-op when the directory already exists.
    """
    WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
    return WORKSPACE_ROOT