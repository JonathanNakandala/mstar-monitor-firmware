"""Shared fixtures. Nothing here, or in any test, may reach a monitor.

The `hid` library is replaced before anything can import it: opening or enumerating a device raises.
"""

import hashlib
import sys
import types

import pytest


def _refuse(*_args, **_kwargs):
    raise AssertionError("a test tried to open real USB HID hardware")


_hid = types.ModuleType("hid")
_hid.Device = _hid.enumerate = _refuse
sys.modules["hid"] = _hid

SYNTHETIC_0109 = 0x20008  # length of the mstarfw synthetic images' first partition
SYNTHETIC_END = 0x100000  # and it starts below this; a real Dell layout has one of that length far above
# application offsets the build tests keep: they zero or cut off nearly all of the application to shrink its stream
SYNTHETIC_DANGEROUS = (0, 4)


def _synthetic_family():
    """The test record of the mstarfw synthetic images: one hashed dangerous range of their application."""
    from mstarfw import protected, synthetic

    lo, hi = SYNTHETIC_DANGEROUS
    digest = hashlib.sha256(synthetic._compressible(6000, 9)[lo:hi]).hexdigest()[:16]
    table = protected.Range("synthetic", "synthetic", "dangerous", "image", "app-offset", "synthetic-table", lo, hi, "synthetic",
                            sha256_16=digest)
    image = protected.ImageEntry("synthetic", None, 0x30080, 0x32080, (table,))
    return protected.FamilyData("synthetic", (), "", (image,), (), ())


@pytest.fixture(autouse=True, scope="session")
def _synthetic_protected_layout():
    """`mstarfw.protected` cannot change an image that is not listed and has no listed layout; list the synthetic ones. Their
    writer moves the partitions when the application changes size, so this one record is matched by table and 0109."""
    from mstarfw import protected_layout

    docs, same, record = protected_layout.layout_docs, protected_layout._same_layout, _synthetic_family()

    def matches(table_at, entries, im):
        if im.name != "synthetic":
            return same(table_at, entries, im)
        return table_at == im.table and any(i == 0x109 and n == SYNTHETIC_0109 and a < SYNTHETIC_END for i, a, n in entries)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(protected_layout, "layout_docs", lambda: (*docs(), record))
        patch.setattr(protected_layout, "_same_layout", matches)
        yield


def pytest_collection_modifyitems(config, items):
    if "slow" in (config.getoption("-m") or ""):
        return
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(pytest.mark.skip(reason="slow: run with -m slow"))
