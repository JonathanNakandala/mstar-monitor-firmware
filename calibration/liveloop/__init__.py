"""The live HDR calibration loop for the custom menu of the Dell UP2718Q: show, read, correct, send, repeat. See README.md."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
# The patch programs, and the data formats that the monitor side shares, are plain modules in folders of their own.
for _folder in ("calibration", "calibration/patches", "firmware/livecal"):
    if str(_ROOT / _folder) not in sys.path:
        sys.path.append(str(_ROOT / _folder))
