"""
Batch 1 verification — run me before moving to Batch 2.

Confirms:
  - all modules import cleanly
  - workspace root is created in Documents/GAIA
  - registry loads (empty) without error
  - creating a throwaway Project and its on-disk workspace works
  - deleting the throwaway leaves the registry empty and the disk clean
"""

from pathlib import Path
from gaia import config
from gaia.models import Project, Sample, slugify
from gaia import storage


def main() -> None:
    print(f"GAIA {config.APP_VERSION} — batch 1 verification")
    print(f"Workspace root: {config.WORKSPACE_ROOT}")

    # 1. Ensure workspace root exists
    config.ensure_workspace_root()
    assert config.WORKSPACE_ROOT.exists(), "workspace root was not created"
    print("  [ok] workspace root exists")

    # 2. Load registry (should be empty on first run)
    projects = storage.load_registry()
    print(f"  [ok] registry loaded — {len(projects)} existing project(s)")

    # 3. Create a throwaway project
    name = "Batch 1 Verification Project"
    test_project = Project(
        code=storage.next_project_code(projects),
        name=name,
        slug=slugify(name),
        location="Nowhere",
        person_in_charge="Tester",
        samples=[Sample(label="S-001", tests=["moisture"])],
    )
    projects.append(test_project)
    storage.save_registry(projects)
    workspace = storage.create_project_workspace(test_project)
    print(f"  [ok] created workspace at {workspace}")

    # 4. Verify subfolders exist
    for sub in config.PROJECT_SUBFOLDERS:
        sub_path = workspace / sub
        assert sub_path.exists(), f"missing subfolder: {sub}"
    print(f"  [ok] all {len(config.PROJECT_SUBFOLDERS)} subfolders created")

    # 5. Reload registry and verify round-trip
    reloaded = storage.load_registry()
    assert any(p.id == test_project.id for p in reloaded), "project did not persist"
    print("  [ok] registry round-trip works")

    # 6. Clean up — remove the throwaway
    storage.delete_project_workspace(test_project)
    remaining = [p for p in reloaded if p.id != test_project.id]
    storage.save_registry(remaining)
    assert not workspace.exists(), "workspace was not deleted"
    print("  [ok] cleanup complete")

    print("\nBatch 1 OK — proceed to Batch 2.")


if __name__ == "__main__":
    main()