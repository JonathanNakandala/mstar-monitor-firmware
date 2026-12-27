"""The Dell firmware's own dimming stages, run in the emulator, against the Python model.

Skipped with a reason when the Dell dump or the emulator's library is absent.
Offline; nothing here talks to a monitor.
"""

import pytest
from fald_sim import firmware_stages as fs

REASON = fs.unavailable()
pytestmark = pytest.mark.skipif(bool(REASON), reason=REASON)


@pytest.fixture(scope="module")
def report():
    return fs.run_stage_checks()


def test_every_stage_equals_the_python_model(report):
    assert not report.failures(), "\n".join(report.lines())


def test_temporal_filter_matches_on_every_frame(report):
    assert report.temporal_frames == 90
    assert report.temporal_mismatches == 0


def test_instructions_per_stage_are_reported(report, capsys):
    per = report.instructions_per_stage()
    assert set(per) == {"curve", "blur", "strength", "temporal"}
    assert all(0 < lo <= hi for lo, hi in per.values())
    with capsys.disabled():
        print("\nFALD firmware stages (instructions, min..max):")
        for stage, (lo, hi) in per.items():
            print(f"  {stage:9s} {lo}..{hi}")
