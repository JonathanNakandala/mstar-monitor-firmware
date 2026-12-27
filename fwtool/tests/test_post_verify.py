"""Post-write verification: the read-back is checked as an image, and the user is told
what to do next. Fake chip only."""

import sys
from pathlib import Path

import pytest
import structlog

sys.path.insert(0, str(Path(__file__).parent))

from fwtool import flasher, layout
from fwtool.fake import FakeBridge
from test_write_faults import MODULE, START, engine  # noqa: E402


def applied(tmp_path) -> tuple[flasher.Flasher, FakeBridge]:
    bridge = FakeBridge(START)
    eng = engine(bridge)
    eng.apply(MODULE, START, tmp_path / "s")
    return eng, bridge


def test_apply_records_an_exact_read_back_and_prints_the_next_steps(tmp_path):
    eng, bridge = applied(tmp_path)
    post = eng.post_verify
    assert post is not None and post.exact and post.padding_pages_forgiven == 0
    assert post.readback_sha256 == post.wanted_sha256 == flasher.sha256(MODULE)
    assert post.boot_slot in ("primary", "second") and post.resources_checked
    assert post.steps == flasher.NEXT_STEPS
    text = " ".join(post.steps)
    assert "unplug" in text and "every other cable" in text and "fwtool status" in text
    assert bridge.resets == 0  # the tool never resets


@pytest.fixture
def default_structlog():
    """Several analysis scripts call `structlog.configure(...WARNING)` when imported, and whichever test module imports
    one first in a worker leaves it in place, so an info line printed by the flasher vanished depending on test order.
    This test is about what the flasher logs, so it runs under structlog's defaults and puts the configuration back."""
    saved = structlog.get_config()
    structlog.reset_defaults()
    yield
    structlog.configure(**saved)


def test_the_steps_are_logged_after_the_compare(tmp_path, capsys, default_structlog):
    applied(tmp_path)
    out = capsys.readouterr()
    assert "Next step" in out.out + out.err


def test_padding_damage_is_forgiven_and_reported(tmp_path):
    eng, bridge = applied(tmp_path)
    at = layout.SPILL  # erased (ff) in the image, so a cleared page is forgivable
    bridge.memory[at : at + layout.PAGE] = bytes(layout.PAGE)  # only clears bits: unrepairable, harmless
    eng.post_verify = None
    eng._verify_chip(MODULE)
    assert eng.post_verify is not None
    assert not eng.post_verify.exact and eng.post_verify.padding_pages_forgiven == 1


@pytest.mark.parametrize("address", [0x1000, 0x40000, layout.MODULE_AREA + 0x10, layout.FREE_AREA - 1])
def test_any_other_read_back_difference_fails(tmp_path, address):
    eng, bridge = applied(tmp_path)
    bridge.memory[address] ^= 0x01
    eng.post_verify = None
    with pytest.raises(flasher.WriteFailed):
        eng._verify_chip(MODULE)
    assert eng.post_verify is None


def test_a_seeded_read_error_during_the_final_compare_fails_the_apply(tmp_path):
    """A flip that appears only in the final whole-chip read, in a sector outside the plan."""
    bridge = FakeBridge(START)
    eng = engine(bridge)
    real = eng._verify_chip

    def bad_verify(wanted):
        bridge.memory[0x50000] ^= 0x80
        real(wanted)

    eng._verify_chip = bad_verify
    with pytest.raises(flasher.WriteFailed):
        eng.apply(MODULE, START, tmp_path / "s")
    assert eng.post_verify is None


def test_a_read_back_that_does_not_boot_is_refused_even_if_padding_forgiveness_hides_nothing(tmp_path):
    eng, bridge = applied(tmp_path)
    broken = bytearray(MODULE)
    broken[layout.TRAILER_CRC_AT] ^= 0xFF  # the read-back image fails the trailer CRC
    with pytest.raises(flasher.WriteFailed, match="resource"):
        eng._post_verify(bytes(broken), bytes(broken), MODULE)


def test_a_wanted_image_that_itself_fails_is_not_a_write_error(tmp_path):
    eng, _ = applied(tmp_path)
    broken = bytearray(MODULE)
    broken[layout.TRAILER_CRC_AT] ^= 0xFF
    eng._post_verify(bytes(broken), bytes(broken), bytes(broken))
    assert eng.post_verify is not None and eng.post_verify.exact


def test_resume_and_restore_also_verify_the_read_back(tmp_path):
    eng, bridge = applied(tmp_path)
    eng2 = engine(bridge)
    eng2.restore(tmp_path / "s")
    assert eng2.post_verify is not None and eng2.post_verify.exact
    assert eng2.post_verify.readback_sha256 == flasher.sha256(START)
    eng3 = engine(bridge)
    eng3.resume(tmp_path / "s")  # a session that was being restored never writes the target again
    assert eng3.post_verify is not None and eng3.post_verify.readback_sha256 == flasher.sha256(START)


def test_apply_order_is_unchanged(tmp_path):
    """Verification adds no chip writes: erases and programs are the plan's, nothing after."""
    eng, bridge = applied(tmp_path)
    assert set(bridge.erased) == {layout.MODULE_AREA}
    assert bridge.hazards == []
