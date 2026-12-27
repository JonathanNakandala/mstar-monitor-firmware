"""The Python flasher still does exactly what the committed traces say."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fwtool_trace import GOLDEN, SCENARIOS, inputs, record

HELD = json.loads(GOLDEN.read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", SCENARIOS)
def test_the_trace_matches_the_baseline(name):
    if inputs() != HELD["base_sha256"]:
        pytest.skip("this zlib builds another synthetic base: the baseline was recorded on other bytes")
    assert record(name) == HELD["scenarios"][name]
