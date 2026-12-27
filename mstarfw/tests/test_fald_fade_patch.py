"""The shipped `fald-fade-192-240` patch: two Dell config bytes (local-dimming rise 246 -> 192, fall 246 -> 240).

Needs your own flash dump of a Dell UP2718Q with firmware M2T102; skipped without it. Everything is in memory.
"""

import dataclasses

import pytest

from imagelib import DELL
from mstarfw.commands.patch import PATCH_DIR
from mstarfw.core.errors import RefusedError
from mstarfw.image import fixcrc, patchfile, patchrun
from mstarfw.image.model import FirmwareImage

CONFIG_AT = 0x1BA76C  # LD config block RAM 0x3bdf6c; +0x34 rise k (2E:87), +0x35 fall k (2E:49)


# The config block is a dangerous domain (fald-drive, catalogue row DELL-015). No catalogue is shipped, so the patch is refused unless an
# approval validates; this test-only catalogue stands in for a YES row of your own.
APPROVAL = ("DELL-015", "OX8-TEST-0001")
TEST_CATALOGUE = {"DELL-015": {"row_id": "DELL-015", "firmware": "dell-up2718q", "safe_to_patch": "YES", "evidence": "[C]",
                               "reason": "KE-TEST-1 and approval OX8-TEST-0001 (test fixture, not a real approval)"}}


def approved(pf):
    return dataclasses.replace(pf, approvals=(APPROVAL,))


@pytest.fixture(scope="module")
def stock() -> bytes:
    if not DELL.exists():
        pytest.skip("Dell flash dump absent")
    return DELL.read_bytes()


def fade():
    """The patch without its list of image hashes: every dump of a monitor has its own hash. The CRC-32 of the application still guards it."""
    return dataclasses.replace(patchfile.load(PATCH_DIR / "fald-fade-192-240.toml"), image_sha256=())


def test_patch_parses_and_carries_the_guards():
    pf = patchfile.load(PATCH_DIR / "fald-fade-192-240.toml")
    assert pf.name == "fald-fade-192-240" and pf.evidence == "[C]" and pf.family == "MST9U4"
    assert [(e.target, e.offset, e.old.hex(), e.new.hex()) for e in pf.edits] == [
        ("app", CONFIG_AT + 0x34, "f6", "c0"), ("app", CONFIG_AT + 0x35, "f6", "f0")]


def test_refused_by_default_as_a_dangerous_domain(stock):
    pf = fade()
    with pytest.raises(RefusedError, match=r"refused:protected-domain.*fald-config-struct.*DELL-015"):
        patchrun.run(stock, pf, acknowledge_signature=True)
    with pytest.raises(RefusedError, match="refused:protected-domain"):  # an approval naming a NO row does not help
        patchrun.run(stock, approved(pf), acknowledge_signature=True)


def test_applies_to_stock_and_changes_exactly_two_application_bytes(stock):
    pf = approved(fade())
    o = patchrun.run(stock, pf, acknowledge_signature=True, catalogue=TEST_CATALOGUE)
    old, new = FirmwareImage.parse(stock).app.content, FirmwareImage.parse(o.out).app.content
    assert [i for i in range(len(old)) if old[i] != new[i]] == [CONFIG_AT + 0x34, CONFIG_AT + 0x35]
    assert (new[CONFIG_AT + 0x34], new[CONFIG_AT + 0x35]) == (192, 240)
    assert (old[CONFIG_AT + 0x34], old[CONFIG_AT + 0x35]) == (246, 246)
    assert old[CONFIG_AT + 0x36:CONFIG_AT + 0x38] == new[CONFIG_AT + 0x36:CONFIG_AT + 0x38] == bytes((20, 54))  # thresholds untouched
    assert fixcrc.stale(o.out) == []
    # an honest rebuild changes the boot CRC-32 and the trailer CRC-32: the USB flasher refuses those sectors
    assert o.verdict == "NO-GO" and {f.field for f in o.fixups} >= {"boot-crc32", "trailer-crc32"}


def test_refuses_when_the_stock_bytes_are_not_there(stock):
    pf = approved(fade())
    first = patchrun.run(stock, pf, acknowledge_signature=True, catalogue=TEST_CATALOGUE).out
    with pytest.raises(Exception, match="(?i)nothing changed|mismatch|does not apply"):
        patchrun.run(first, pf, acknowledge_signature=True, catalogue=TEST_CATALOGUE)
