"""`protected.check_change` on a base that is not listed by its sha256: a patched or later dump keeps
every protected range of the listed images with its layout, and what cannot be placed is refused. Synthetic images only."""

import dataclasses
import hashlib

import pytest

from mstarfw import protected, protected_layout, synthetic
from mstarfw.build import manifest, rebase
from mstarfw.codecs import deflate
from mstarfw.core.errors import RefusedError
from mstarfw.image import layout, patchfile, preflight
from mstarfw.image.model import FirmwareImage

DANGEROUS = (100, 164)  # application offsets
SETTER = (300, 364)  # application offsets of a family range given as a run-time address
PM = (0x12000, 0x12100)

GAP = 64  # room after the application, so a changed stream does not move the partitions (real images keep them fixed)
APP = synthetic._compressible(6000, 9)
SECRET = b"MST9U4 synthetic boot"
STOCK = synthetic.build_image(secret=SECRET, gap=GAP)
STREAM = len(deflate.compress(APP, deflate.ZlibParams(9, 8)))


def build(app: bytes) -> bytes:
    """The synthetic image with `app` as its application, every partition where STOCK has it."""
    gap = GAP + STREAM - len(deflate.compress(app, deflate.ZlibParams(9, 8)))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(synthetic, "_compressible", lambda *_: app)
        return synthetic.build_image(secret=SECRET, gap=gap)


def app_image(at: int, base: bytes = STOCK) -> bytes:
    """`base` with one application byte changed."""
    content = FirmwareImage.parse(base).app.content
    return build(content[:at] + bytes([content[at] ^ 0x5A]) + content[at + 1 :])


def flip(data: bytes, at: int) -> bytes:
    return data[:at] + bytes([data[at] ^ 0x5A]) + data[at + 1 :]


def entry(data: bytes, ident: int):
    return next(e for e in layout.scan(data).entries if e.ident == ident)


def _range(domain, space, ident, lo, hi, kind="image", **more):
    return protected.Range("fam", "stock", domain, kind, space, ident, lo, hi, "test", **more)


def family(name="fam", *, hashed=True, at=None, row=None):
    table = layout.scan(STOCK)
    key = entry(STOCK, 0x109)
    lo = at if at is not None else key.address
    digest = hashlib.sha256(APP[DANGEROUS[0] : DANGEROUS[1]]).hexdigest()[:16] if hashed else None
    ranges = (
        _range("hdcp", "flash", "0109", lo, lo + key.length, "partition"),
        _range("hdcp", "flash", "pm-key", *PM),
        _range("dangerous", "app-offset", "table", *DANGEROUS, sha256_16=digest, catalogue_row=row),
    )
    image = protected.ImageEntry("stock", hashlib.sha256(STOCK).hexdigest(), table.prefix, table.table_at, ranges)
    base = protected.APP_BASE
    setter = _range("dangerous", "ap-code", "setter", SETTER[0] + base, SETTER[1] + base)
    return protected.FamilyData(name, (0x109,), "test", (image,), (setter,), ())


@pytest.fixture()
def listed(monkeypatch):
    """List STOCK (and only it) with the guard; returns a setter for other data."""

    def use(*docs):
        monkeypatch.setattr(protected, "load_all", lambda: docs)
        monkeypatch.setattr(protected_layout, "layout_docs", lambda: docs)

    use(family())
    return use


PATCHED = app_image(1000)  # one earlier write away from stock
assert [e.address for e in layout.scan(PATCHED).entries] == [e.address for e in layout.scan(STOCK).entries]
OSD = flip(STOCK, entry(STOCK, 0xD000).address + 2)  # a raw partition changed


def ids(v):
    return {f.range_id for f in v.refused + v.unapproved}


@pytest.mark.parametrize("base", [OSD, PATCHED], ids=["osd", "app"])
def test_every_range_is_enforced_on_a_patched_base(listed, base):
    assert base != STOCK
    assert "pm-key" in ids(protected.check_change(base, flip(base, PM[0])))
    assert "table" in ids(protected.check_change(base, app_image(DANGEROUS[0], base)))
    assert "setter" in ids(protected.check_change(base, app_image(SETTER[0], base)))
    for span, name in ((DANGEROUS, "table"), (SETTER, "setter")):
        assert name in ids(protected.check_change(base, None, app_spans=[span]))


def test_clean_changes_on_a_patched_base_stay_clean(listed):
    assert protected.check_change(PATCHED, app_image(1100, PATCHED)).ok
    assert protected.check_change(PATCHED, None, app_spans=[(1100, 1101)]).ok
    assert protected.check_change(OSD, STOCK).ok
    v = protected.check_change(PATCHED, PATCHED)
    assert v.ok and v.basis == "rule" and v.family == "fam"


def test_a_layout_of_no_listed_image_is_refused(listed):
    listed(family(at=0x40000))
    for v in (protected.check_change(OSD, flip(OSD, entry(OSD, 0xD000).address + 3)),
              protected.check_change(PATCHED, app_image(1100, PATCHED)),
              protected.check_change(PATCHED, None, app_spans=[(1100, 1101)])):
        assert not v.ok and v.unplaced and "no listed image" in v.message() and v.message().startswith("refused:protected-domain")
    assert protected.check_change(PATCHED, PATCHED).ok
    with pytest.raises(RefusedError, match="^refused:protected-domain"):
        protected.enforce(PATCHED, app_image(1100, PATCHED))


@pytest.mark.parametrize("base", [app_image(DANGEROUS[0]), app_image(DANGEROUS[1] - 1)], ids=["first", "last"])
def test_an_application_without_the_listed_bytes_cannot_be_changed(listed, base):
    for v in (protected.check_change(base, app_image(1100, base)), protected.check_change(base, None, app_spans=[(1100, 1101)])):
        assert v.unplaced and "hashed dangerous ranges" in v.message()
    assert protected.check_change(base, flip(base, entry(base, 0xD000).address + 2)).ok  # the application is untouched


def test_an_image_without_a_hashed_range_cannot_vouch_for_an_application(listed):
    listed(family(hashed=False))
    assert protected.check_change(OSD, app_image(1100, OSD)).unplaced
    assert protected.check_change(STOCK, app_image(1100)).ok  # the listed image itself is placed by its sha256


def test_an_unreadable_application_is_refused(listed, monkeypatch):
    target = app_image(1100, PATCHED)

    def broken(_data):
        raise RefusedError("refused:protected-domain: no stream")

    monkeypatch.setattr(protected, "_app_content", broken)
    for v in (protected.check_change(PATCHED, target), protected.check_change(PATCHED, None, app_spans=[(1100, 1101)])):
        assert not v.ok and v.unplaced


def test_two_families_with_one_layout_accept_no_approval(listed):
    row = "R-1"
    catalogue = {row: {"row_id": row, "firmware": "fam", "safe_to_patch": "YES", "evidence": "[C]", "reason": "OX8-T KE-1"}}
    span = {"app_spans": [DANGEROUS], "approvals": [(row, "OX8-T")], "catalogue": catalogue}
    listed(family(row=row))
    assert protected.check_change(PATCHED, None, **span).approved
    listed(family(row=row), family("other", row=row))
    v = protected.check_change(PATCHED, None, **span)
    assert v.family is None and not v.ok


def test_preflight_fails_on_a_patched_reference(listed):
    assert preflight.protected_check(flip(PATCHED, PM[0]), PATCHED).status == preflight.FAIL
    assert preflight.protected_check(app_image(1100, PATCHED), PATCHED) is None


def test_the_real_data_places_a_dell_layout_and_no_unknown_one():
    dell = next(d for d in protected.load_all() if d.family == "dell-up2718q")
    im = dell.images[0]
    listed_ranges = dataclasses.replace(im, sha256=None)
    entries = {(int(r.id, 16), r.start, r.end - r.start) for r in listed_ranges.ranges if r.kind == "partition"}
    assert protected_layout._same_layout(im.table, entries, im)
    assert not protected_layout._same_layout(im.table + 1, entries, im)
    assert not protected_layout._same_layout(im.table, {(i, a + 1, n) for i, a, n in entries}, im)


@pytest.mark.parametrize(("at", "label"), [(1100, "none"), (DANGEROUS[0], "dangerous:table")], ids=["clean", "protected"])
def test_rebase_of_a_patch_onto_a_patched_base(listed, at, label):
    assert _rebase_row(at)["protected"] == label


@pytest.mark.parametrize("docs", [family(at=0x40000), family(hashed=False)], ids=["unknown-layout", "unvouched"])
def test_rebase_of_a_patch_never_hashes_a_window_it_cannot_place(listed, docs):
    listed(docs)
    row = _rebase_row(1100)
    assert row["protected"] == "hdcp" and row["anchor"]["window_sha256_16_new"] is None


def _rebase_row(at: int) -> dict:
    old = FirmwareImage.parse(PATCHED).app.content[at : at + 4]
    sha = hashlib.sha256(PATCHED).hexdigest()
    pf = patchfile.parse(f'name="p"\nreason="t"\nevidence="[C]"\n[applies-to]\nfamily="MST9U4"\nimage-sha256=["{sha}"]\n'
                         f'[[edit]]\ntarget="app"\noffset={at}\nold="{old.hex()}"\nnew="{bytes(b ^ 0xFF for b in old).hex()}"\n')
    return rebase.rebase_patch(pf, PATCHED, recipe_sha256="0" * 64).report["patches"][0]


def test_rebase_of_a_manifest_onto_an_unplaced_base_refuses_authored_regions(listed):
    listed(family(at=0x40000))
    doc = manifest.from_image(PATCHED, "m", family="dell-up2718q", family_id="fam-a", version="1", library_id="lib-1")
    next(p for p in doc["payload"] if p["id"] == "partition-0820")["source"] = "strings.bin"  # authored, not from the base
    meta = rebase.BaseMeta(version="2", family_id="fam-a", library_id="lib-2")
    report = rebase.rebase_manifest(doc, PATCHED, recipe_sha256="c" * 64, new_meta=meta, catalogue={}).report
    gate = next(g for g in report["gates"] if g["id"] == "protected")
    assert gate["status"] == "fail" and "no listed image" in gate["detail"]
