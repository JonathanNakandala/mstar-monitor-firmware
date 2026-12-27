"""Nothing here, or in any test, may reach a monitor: the `hid` library is replaced before anything can import it."""

import hashlib
import os
import sys
import types
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
for place in (HERE, HERE.parents[1], HERE.parents[1] / "mstarfw" / "src", HERE.parents[1] / "mstarfw" / "tests"):
    if str(place) not in sys.path:
        sys.path.append(str(place))


def _refuse(*_args, **_kwargs):
    raise AssertionError("a test tried to open real USB HID hardware")


_hid = types.ModuleType("hid")
_hid.Device = _hid.enumerate = _refuse
sys.modules["hid"] = _hid


@pytest.fixture(autouse=True)
def _no_private_folder(monkeypatch, tmp_path):
    """No test may see, or make, the real private folder."""
    monkeypatch.delenv("MONITOR_BACKUPS_DIR", raising=False)
    for name, folder in (("RUSTUP_HOME", ".rustup"), ("CARGO_HOME", ".cargo")):  # the slot check builds binlint
        monkeypatch.setenv(name, os.environ.get(name, str(Path.home() / folder)))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


SYNTHETIC_DANGEROUS = (0x30000, 0x30040)  # application offsets of test_fwtool's image that no test patches
SYNTHETIC_DANGEROUS_MSTARFW = (5900, 5964)


def _mstarfw_synthetic() -> dict:
    """The record of `mstarfw.synthetic.build_image` (test_protected_domains), placed by its 0109."""
    from mstarfw import synthetic
    from mstarfw.image import layout

    image = synthetic.build_image()
    lay = layout.scan(image)
    part = next(e for e in lay.entries if e.ident == 0x109)
    lo, hi = SYNTHETIC_DANGEROUS_MSTARFW
    return {"image_sha256": None, "name": "mstarfw-synthetic", "table": hex(lay.table_at),
            "ranges": [{"domain": "hdcp", "kind": "partition", "space": "flash", "id": "0109", "start": hex(part.address),
                        "end": hex(part.address + part.length), "reason": "synthetic"}],
            "dangerous": [{"domain": "dangerous", "kind": "image", "space": "app-offset", "id": "mstarfw-synthetic-table",
                           "start": hex(lo), "end": hex(hi), "reason": "synthetic",
                           "sha256_16": hashlib.sha256(synthetic._compressible(6000, 9)[lo:hi]).hexdigest()[:16]}]}


@pytest.fixture(autouse=True, scope="session")
def _synthetic_protected_domains():
    """List the synthetic image of test_fwtool with protected_guard: it refuses an application change on an image whose
    application it cannot recognise. The record has Dell's table layout, like the image, and one hashed dangerous range."""
    from fwtool import protected_guard
    from test_fwtool import _words

    lo, hi = SYNTHETIC_DANGEROUS
    record = {"family": "synthetic", "images": [{
        "image_sha256": None, "name": "synthetic", "table": "0x32080",
        "ranges": [{"domain": "hdcp", "kind": "partition", "space": "flash", "id": "0109", "start": "0x15e478",
                    "end": "0x17e480", "reason": "synthetic"}],
        "dangerous": [{"domain": "dangerous", "kind": "image", "space": "app-offset", "id": "synthetic-table",
                       "start": hex(lo), "end": hex(hi), "reason": "synthetic",
                       "sha256_16": hashlib.sha256(_words(2, 200_000)[lo:hi]).hexdigest()[:16]}]}]}
    record["images"].append(_mstarfw_synthetic())
    load = protected_guard.load_data
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(protected_guard, "load_data", lambda *a: [*load(*a), record])
        yield


SYNTHETIC_0109 = 0x20008  # length of the mstarfw synthetic images' first partition
SYNTHETIC_END = 0x100000  # and it starts below this; a real Dell layout has one of that length far above
# application offsets the build tests keep: they zero or cut off nearly all of the application to shrink its stream
SYNTHETIC_DANGEROUS_LIBRARY = (0, 4)


def _synthetic_family():
    """The library's test record of the mstarfw synthetic images: one hashed dangerous range of their application."""
    from mstarfw import protected, synthetic

    lo, hi = SYNTHETIC_DANGEROUS_LIBRARY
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
