"""Where a whole flash dump of your own UP2718Q is looked for. None is shipped; tests that need it are skipped without it."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILDS = Path(os.environ.get("UP2718Q_BUILDS", ROOT / "firmware"))  # what the loader and menu builds make: see below
MANAGER = BUILDS / "loader" / "out" / "manager" / "manager-ab.module"
MENU = BUILDS / "menu"
STOCK_APP = Path(os.environ.get("UP2718Q_APP", ROOT / "firmware-library" / "aeon_main_app.bin"))  # unpacked application
PATH = Path(os.environ.get("UP2718Q_DUMP", ROOT / "firmware-library" / "UP2718Q-full-1.bin"))
