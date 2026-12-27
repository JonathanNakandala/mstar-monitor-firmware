"""Golden snapshots of `mstarfw components` on every available image (synthetic and real). Strings, offsets and sizes only; no key bytes."""

import pytest

from test_golden import each

pytestmark = pytest.mark.golden


def test_components(golden, tmp_path):
    each(golden, tmp_path, "components", lambda label, p: ["components", p, "--no-color"])
