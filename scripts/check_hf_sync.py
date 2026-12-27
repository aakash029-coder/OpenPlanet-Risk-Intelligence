#!/usr/bin/env python3
"""
scripts/check_hf_sync.py
────────────────────────
Guards against silent drift between the canonical backend package
(`climate_engine/`) and the Hugging Face deployment mirror
(`hf_space/climate_engine/`).

Every runtime Python module, validation script, and JSON/Parquet data asset under
`climate_engine/` (excluding runtime caches under `climate_engine/data/cache/`
and `__pycache__/`) must exist and be byte-identical in `hf_space/climate_engine/`.

Exit code 0 = in sync, 1 = drift detected.
Pass `--sync` to mirror canonical `climate_engine/` files into `hf_space/climate_engine/`.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED_SUFFIXES = {".py", ".json", ".parquet", ".html", ".css", ".ttf", ".woff2"}
EXCLUDED_PARTS = {"__pycache__", "cache"}
EXCLUDED_FILES = {"cities_11k.parquet", "climate_cube_11k.parquet"}

# Files that must exist in the root physics package (guards against accidental
# deletion of a module after a future refactor).
PHYSICS_PACKAGE_MODULES = [
    "climate_engine/api/physics/__init__.py",
    "climate_engine/api/physics/accuracy_guard.py",
    "climate_engine/api/physics/audit.py",
    "climate_engine/api/physics/climate_intelligence.py",
    "climate_engine/api/physics/climate_zone.py",
    "climate_engine/api/physics/economics.py",
    "climate_engine/api/physics/hex_grid.py",
    "climate_engine/api/physics/koppen.py",
    "climate_engine/api/physics/mortality.py",
    "climate_engine/api/physics/utils.py",
    "climate_engine/api/physics/wetbulb.py",
]


def iter_canonical_files(root: Path = ROOT) -> list[str]:
    """Return sorted relative paths of all runtime climate_engine files to mirror."""
    engine_dir = root / "climate_engine"
    files: list[str] = []
    for path in sorted(engine_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if any(part in EXCLUDED_PARTS for part in rel.parts):
            continue
        if path.name in EXCLUDED_FILES:
            continue
        if path.suffix.lower() not in ALLOWED_SUFFIXES:
            continue
        files.append(rel.as_posix())
    return files


def sync_mirror(root: Path = ROOT) -> int:
    """Copy canonical climate_engine files to hf_space/climate_engine."""
    files = iter_canonical_files(root)
    copied = 0
    for rel in files:
        src = root / rel
        dst = root / "hf_space" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or src.read_bytes() != dst.read_bytes():
            shutil.copy2(src, dst)
            copied += 1
    print(f"Synced {copied} updated file(s) ({len(files)} total tracked) to hf_space/climate_engine/.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if "--sync" in args:
        sync_mirror()

    shared_files = iter_canonical_files()
    drift: list[str] = []
    missing: list[str] = []

    # ── Byte-identity check for full climate_engine tree ─────────────────────
    for rel in shared_files:
        root_file = ROOT / rel
        hf_file = ROOT / "hf_space" / rel

        if not root_file.exists():
            missing.append(f"{rel} (missing in root)")
            continue
        if not hf_file.exists():
            missing.append(f"hf_space/{rel} (missing in mirror)")
            continue

        if root_file.read_bytes() != hf_file.read_bytes():
            drift.append(rel)

    # ── Existence check for physics package modules ──────────────────────────
    for rel in PHYSICS_PACKAGE_MODULES:
        if not (ROOT / rel).exists():
            missing.append(f"{rel} (missing in root — physics package incomplete)")

    if drift or missing:
        print("✗ HF science-core sync check FAILED\n")
        for m in missing:
            print(f"  MISSING  {m}")
        for d in drift:
            print(f"  DRIFT    {d}")
        print(
            "\nThe shared scientific core diverged between climate_engine/ and "
            "hf_space/climate_engine/.\nRun `python scripts/check_hf_sync.py --sync` "
            "so the live HF Space and the audited repo report identical numbers."
        )
        return 1

    print(
        f"✓ HF science-core in sync — {len(shared_files)} shared files identical, "
        f"{len(PHYSICS_PACKAGE_MODULES)} physics package modules present"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
