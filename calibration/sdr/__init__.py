"""SDR calibration of the Dell UP2718Q from the computer: measures with a colorimeter and fills the monitor's own CAL1 or
CAL2 preset. Works with Dell's firmware. See README.md."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# The patch programs are plain modules in a folder of their own; fwtool has the model check and the private folder.
for _folder in ("calibration", "calibration/patches", "."):
    if str(ROOT / _folder) not in sys.path:
        sys.path.append(str(ROOT / _folder))
