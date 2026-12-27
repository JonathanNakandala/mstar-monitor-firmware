import sys
from pathlib import Path

TARGETS = Path(__file__).resolve().parents[1]
if str(TARGETS) not in sys.path:
    sys.path.insert(0, str(TARGETS))
