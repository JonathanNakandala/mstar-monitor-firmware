"""Golden snapshots for `fix-crc` (verify mode) and `preflight` (alone and against itself)."""

import pytest

from test_golden import each

pytestmark = pytest.mark.golden


def test_fixcrc(golden, tmp_path):
    each(golden, tmp_path, "fixcrc", lambda label, p: ["fixcrc", p])


def test_preflight(golden, tmp_path):
    each(golden, tmp_path, "preflight", lambda label, p: ["preflight", p])


def test_preflight_reference_self(golden, tmp_path):
    each(golden, tmp_path, "preflight-ref", lambda label, p: ["preflight", p, "--reference", p])
