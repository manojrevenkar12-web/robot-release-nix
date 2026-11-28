"""Make every monorepo package importable so `pytest` runs their tests too
(inside Nix each package's tests run in its own build instead)."""

import sys
from pathlib import Path

ROOT = Path(__file__).parent
for src in sorted((ROOT / "packages").glob("*/src")):
    sys.path.insert(0, str(src))
