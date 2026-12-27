"""`python fwtool ...` from the repository root, or `python -m fwtool ...`."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Started as a folder, Python puts the folder itself first: its module names must not hide others.
sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != ROOT / "fwtool"]
for place in (str(ROOT), str(ROOT / "mstarfw" / "src")):
    if place not in sys.path:
        sys.path.insert(0, place)
os.umask(0o077)  # what this tool writes comes from one monitor and is private

if sys.argv[1:2] == ["hdmi"]:  # Linux, with nothing but Python installed: before anything else is imported
    from fwtool.hdmi.cli import main
    sys.exit(main(sys.argv[2:]))

from fwtool.cli import main  # noqa: E402

sys.exit(main())
