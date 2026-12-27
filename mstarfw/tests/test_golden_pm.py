"""Golden snapshots for `pm info` and `pm diff` (an image against itself). Offsets, lengths and bank hashes only; no key bytes."""

import pytest

from test_golden import each

pytestmark = pytest.mark.golden


def test_pm_info(golden, tmp_path):
    each(golden, tmp_path, "pm-info", lambda label, p: ["pm", "info", p, "--no-color"])


def test_pm_diff_self(golden, tmp_path):
    each(golden, tmp_path, "pm-diff", lambda label, p: ["pm", "diff", p, p, "--no-color"])
