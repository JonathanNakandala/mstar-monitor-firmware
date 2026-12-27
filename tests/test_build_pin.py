"""The pin pass keeps the stock boot and trailer CRC-32 words on shrinking edits, and refuses the rest."""
import random
import sys
import zlib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mstarfw" / "tests"))
import imagelib  # noqa: E402

from mstarfw import build  # noqa: E402
from mstarfw.build import pin as pinmod  # noqa: E402
from mstarfw.codecs import deflate  # noqa: E402
from mstarfw.core import containers  # noqa: E402
from mstarfw.core.checksums import crc32_boot  # noqa: E402
from mstarfw.core.errors import FormatError  # noqa: E402
from mstarfw.image import identify  # noqa: E402

SECTOR = 0x1000
TRAILER_CRC_AT = 0x2C2260  # in the Dell image: CRC-32 of everything before it


@pytest.fixture(scope="module")
def dell():
    p = imagelib.real_image_paths().get("dell")
    if p is None:
        pytest.skip("dell image absent")
    try:
        return identify.read_firmware(p)
    except FormatError:
        pytest.skip("Git LFS pointer")


def _pack(content: bytes) -> bytes:
    best = None
    for level, mem, strat in ((9, 8, 0), (9, 9, 0), (9, 7, 1), (9, 8, 1), (8, 8, 0)):
        c = zlib.compressobj(level, zlib.DEFLATED, -15, mem, strat)
        out = c.compress(content) + c.flush()
        best = out if best is None or len(out) < len(best) else best
    return best


def _pack1(content: bytes) -> bytes:
    c = zlib.compressobj(9, zlib.DEFLATED, -15, 8, 0)
    return c.compress(content) + c.flush()


def _edit_partition(stock: bytes, ident: int, shrink: bool = True) -> bytes:
    plan = build.plan_of(stock)
    e = next(x for x in plan.entries if x.ident == ident)
    content, _ = deflate.inflate(stock[e.address:e.end])
    new = bytearray(content)
    new[:(1500 if shrink else 30000)] = bytes((1500 if shrink else 30000)) if shrink else random.Random(3).randbytes(30000)
    stream = _pack(bytes(new))
    out = bytearray(stock)
    out[e.address:e.address + len(stream)] = stream
    return bytes(out)


def _edit_app(stock: bytes, zero: int = 2000) -> bytes:
    plan = build.plan_of(stock)
    content, used = deflate.inflate(stock[plan.app_start:plan.app_end])
    new = bytearray(content)
    new[0x4000:0x4000 + zero] = bytes(zero)
    stream = _pack(bytes(new))
    assert len(stream) < used
    out = bytearray(stock)
    out[plan.app_start:plan.app_start + len(stream)] = stream
    return bytes(out)


def _sectors(a: bytes, b: bytes) -> set[int]:
    return {o for o in range(0, len(a), SECTOR) if a[o:o + SECTOR] != b[o:o + SECTOR]}


def _crc_words(img: bytes):
    plan = build.plan_of(img)
    d = plan.descriptor_at
    return (crc32_boot(img[plan.prefix:int.from_bytes(img[d + 12:d + 16], "little")]), crc32_boot(img[:TRAILER_CRC_AT]))


def _check_pinned(stock: bytes, result: pinmod.PinResult):
    img = result.image
    assert len(img) == len(stock)
    assert img[0x10000:0x11000] == stock[0x10000:0x11000]
    assert img[0x2C2000:0x2C3000] == stock[0x2C2000:0x2C3000]
    d = build.plan_of(stock).descriptor_at
    assert _crc_words(img) == (int.from_bytes(stock[d + 20:d + 24], "little"), int.from_bytes(stock[TRAILER_CRC_AT:][:4], "big"))
    assert "signature" in result.statement and "stale" in result.statement


def test_partition_0820_shrinking_edit_is_pinned(dell):
    cand = _edit_partition(dell, 0x0820)
    assert cand != dell and _crc_words(cand)[1] != _crc_words(dell)[1]
    r = pinmod.pin(cand, dell, opt_in=True)
    _check_pinned(dell, r)
    assert r.crc16_rewritten == (0x0820,) and len(r.used) == 1 and r.used[0][0] == "partition-pad"
    assert all(len(sha) == 16 for _, _, sha in r.changed)


def test_application_shrinking_edit_is_pinned(dell):
    r = pinmod.pin(_edit_app(dell), dell, opt_in=True)
    _check_pinned(dell, r)
    assert len(r.used) == 2 and {k for k, _, _ in r.used} == {"app-slot-tail"}


def test_pin_is_deterministic(dell):
    cand = _edit_app(dell)
    assert pinmod.pin(cand, dell, opt_in=True).image == pinmod.pin(cand, dell, opt_in=True).image


def test_opt_in_is_required(dell):
    with pytest.raises(pinmod.PinError, match="explicit opt-in"):
        pinmod.pin(_edit_app(dell), dell)
    with pytest.raises(TypeError):
        pinmod.pin(_edit_app(dell), dell, True)  # type: ignore[misc]


def test_non_shrinking_edit_fails_with_exact_shortfall(dell):
    plan = build.plan_of(dell)
    e = next(x for x in plan.entries if x.ident == 0x0820)
    content, used = deflate.inflate(dell[e.address:e.end])
    for i in range(1, 60):  # a one-byte content change that keeps the stream length (the vendor stream is plain zlib)
        new = bytearray(content)
        new[0x4000 + i] ^= 0x55
        stream = _pack1(bytes(new))
        if len(stream) == used and stream != dell[e.address:e.address + used]:
            break
    else:
        pytest.skip("no same-length edit found")
    cand = bytearray(dell)
    cand[e.address:e.address + used] = stream
    with pytest.raises(pinmod.PinError, match=r"pin needs 4 free bytes .* ledger has 0 .* short by 4 byte"):
        pinmod.pin(bytes(cand), dell, opt_in=True)


def test_one_spare_window_for_two_stale_crcs_reports_shortfall(dell, monkeypatch):
    # Both CRC-32 words are stale after an application edit (8 bytes needed); a ledger of one 4-byte window falls short by 4.
    real = pinmod.ledger_of
    monkeypatch.setattr(pinmod, "ledger_of", lambda *a, **k: real(*a, **k)[:1] and [pinmod.Site(real(*a, **k)[0].kind, "one window", real(*a, **k)[0].start, 4, "[I]")])
    with pytest.raises(pinmod.PinError, match=r"needs 8 free bytes .* ledger has 4 .* short by 4 byte"):
        pinmod.pin(_edit_app(dell), dell, opt_in=True)


def test_unchanged_image_writes_nothing(dell):
    r = pinmod.pin(dell, dell, opt_in=True)
    assert r.image == dell and r.used == () and r.changed == ()


def test_rejects_layout_change_and_unknown_site(dell):
    with pytest.raises(pinmod.PinError, match="keep-layout"):
        pinmod.pin(dell[:-4096], dell, opt_in=True)
    bad = bytearray(dell)
    d = build.plan_of(dell).descriptor_at
    bad[d + 20] ^= 1
    with pytest.raises(pinmod.PinError, match="differs from stock"):
        pinmod.pin(bytes(bad), dell, opt_in=True)
    with pytest.raises(pinmod.PinError, match="unknown extra site"):
        pinmod.pin(dell, dell, opt_in=True, extra_sites=("boot",))


def test_never_touches_sealed_regions_or_signature(dell):
    r = pinmod.pin(_edit_app(dell), dell, opt_in=True)
    kinds = {x.id: x for x in build.regions_of(dell)}
    for start, length, _ in r.changed:
        for reg_ in kinds.values():
            if reg_.start < start + length and start < reg_.end:
                assert reg_.kind in ("payload",) or reg_.id == "prefix-app", reg_.id
    t = build.plan_of(dell).trailer_at
    assert r.image[t:] == dell[t:]
    assert r.image[:build.plan_of(dell).prefix] == dell[:build.plan_of(dell).prefix]
    for e in build.plan_of(dell).entries:
        if e.ident in containers.OPAQUE_IDS:
            assert r.image[e.address:e.end] == dell[e.address:e.end]


def test_report_has_no_bytes(dell):
    r = pinmod.pin(_edit_app(dell), dell, opt_in=True)
    assert all(isinstance(v, int) for v in (o for o, _, _ in r.changed)) and "0x" in r.statement


def test_zero_fill_application_edit_sectors_recorded(dell):
    """[I] measurement: a keep-layout application edit padded with zeros instead of the stock tail rewrites more sectors."""
    plan = build.plan_of(dell)
    keep = _edit_app(dell)
    used_new = deflate.inflate(keep[plan.app_start:plan.app_end])[1]
    zeroed = bytearray(keep)
    stock_used = deflate.inflate(dell[plan.app_start:plan.app_end])[1]
    zeroed[plan.app_start + used_new:plan.app_start + stock_used] = bytes(stock_used - used_new)
    keep_sectors = _sectors(dell, pinmod.pin(keep, dell, opt_in=True).image)
    zero_sectors = _sectors(dell, bytes(zeroed))
    # measured: zero fill rewrites the sectors that hold the end of the old stream (0x15d000, 0x15e000); keep-stock-tail does not
    assert {0x15D000, 0x15E000} <= zero_sectors and not {0x15D000, 0x15E000} & keep_sectors
    assert 0x10000 not in keep_sectors and 0x2C2000 not in keep_sectors


# ---- the pin pass and the independent verifier agree on a shrunk or same-size application (synthetic image, no vendor file) ----

from mstarfw import synthetic  # noqa: E402
from mstarfw.build import verify  # noqa: E402


@pytest.fixture(scope="module")
def syn():
    stock = build.apply(synthetic.build_image())
    plan = build.plan_of(stock)
    content, used = deflate.inflate(stock[plan.app_start:plan.app_end])
    assert _pack1(content) == stock[plan.app_start:plan.app_start + used]  # the synthetic stream is the zlib 9/8/0 form
    return stock, plan, content, used


def _put(stock: bytes, plan, stream: bytes) -> bytes:
    out = bytearray(stock)
    out[plan.app_start:plan.app_start + len(stream)] = stream
    return bytes(out)


def _agree(stock: bytes, img: bytes, dead: int) -> None:
    """The independent verifier accepts the pinned image (V01 structure, V02 every field)."""
    got = {c["id"]: c for c in verify.verify(img, stock=stock)["checks"]}
    assert got["V01-structure"]["status"] == "pass", got["V01-structure"]["summary"]
    assert got["V02-fields"]["status"] == "pass", got["V02-fields"]["summary"]
    assert got["V01-structure"]["evidence"].get("application_dead_bytes_before_tail", 0) == dead


def _same_size_edit(syn):
    stock, plan, content, used = syn
    for i in range(300, 700):
        new = bytearray(content)
        new[i] ^= 0x55
        stream = _pack1(bytes(new))
        if len(stream) == used and stream != stock[plan.app_start:plan.app_start + used]:
            return _put(stock, plan, stream)
    pytest.skip("no same-length edit found")


def test_shrunk_application_pin_and_verifier_agree(syn):
    """The deliberately shrunk case: stock descriptor, length word, size word and trailer stay;
    stage 2 reads the size word at the slot end (listing 0x5403..0x5450), so the dead bytes before it are legal."""
    stock, plan, content, used = syn
    new = bytearray(content)
    new[100:1600] = bytes(1500)
    stream = _pack1(bytes(new))
    assert len(stream) < used
    r = pinmod.pin(_put(stock, plan, stream), stock, opt_in=True)
    assert {k for k, _, _ in r.used} == {"app-slot-tail"}
    assert r.image[0x10000:0x11000] == stock[0x10000:0x11000]
    t = plan.trailer_at
    assert r.image[t:t + 4] == stock[t:t + 4]
    _agree(stock, r.image, used - len(stream))


def test_same_size_recompress_short_of_slack_needs_the_extra_sites(syn):
    """A same-size recompress has no stream remainder (8 bytes short, 4 with prefix-gap)."""
    stock, plan, _, _ = syn
    cand = _same_size_edit(syn)
    with pytest.raises(pinmod.PinError, match=r"needs 8 free bytes .* ledger has 0 .* short by 8 byte"):
        pinmod.pin(cand, stock, opt_in=True)
    with pytest.raises(pinmod.PinError, match=r"needs 8 free bytes .* ledger has 4 .* short by 4 byte"):
        pinmod.pin(cand, stock, opt_in=True, extra_sites=("prefix-gap",))
    for extra, kinds in ((("prefix-zero-run",), {"prefix-zero-run"}), (("prefix-gap", "post-app-gap"), {"prefix-gap", "post-app-gap"})):
        r = pinmod.pin(cand, stock, opt_in=True, extra_sites=extra)
        assert {k for k, _, _ in r.used} == kinds
        assert _sectors(stock, r.image) <= _sectors(stock, cand) | {0x30000, 0x32000, 0x33000, 0x34000}
        assert r.image[0x10000:0x11000] == stock[0x10000:0x11000]
        assert r.image[plan.trailer_at:plan.trailer_at + 4] == stock[plan.trailer_at:plan.trailer_at + 4]
        _agree(stock, r.image, 0)
        assert pinmod.pin(cand, stock, opt_in=True, extra_sites=extra).image == r.image  # deterministic


def test_extra_sites_are_dead_zero_bytes_only(syn):
    stock, plan, _, _ = syn
    cand = _same_size_edit(syn)
    zero = next(s for s in pinmod.ledger_of(cand, stock, plan, ("prefix-zero-run",)) if s.kind == "prefix-zero-run")
    count = int.from_bytes(stock[plan.table_at + 12:plan.table_at + 14], "big")
    assert zero.start >= plan.table_at + 14 + 11 * count and zero.start + zero.length == plan.app_start
    assert not any(stock[zero.start:zero.start + zero.length]) and zero.length >= 4
    assert zero.windows[0][0] == plan.app_start - 4  # nearest the application first
    gap = next(s for s in pinmod.ledger_of(cand, stock, plan, ("post-app-gap",)) if s.kind == "post-app-gap")
    assert (gap.start, gap.length) == (plan.app_end, plan.gap)
    both = {s.kind for s in pinmod.ledger_of(cand, stock, plan, ("prefix-gap", "prefix-zero-run"))}
    assert "prefix-gap" not in both  # contained in the zero run


def test_inflated_size_change_is_not_pinned(syn):
    """The size word at the slot end is a computed field outside the ledger: a changed INFLATED size cannot be pinned."""
    stock, plan, content, used = syn
    stream = _pack1(content[:-2000])
    assert len(stream) < used
    r = pinmod.pin(_put(stock, plan, stream), stock, opt_in=True, extra_sites=("prefix-zero-run",))
    got = {c["id"]: c for c in verify.verify(r.image, stock=stock)["checks"]}
    assert got["V01-structure"]["status"] == "fail"  # the size word at the slot end still says the stock length


def test_dell_shrunk_application_is_accepted_by_the_verifier(dell):
    r = pinmod.pin(_edit_app(dell), dell, opt_in=True)
    got = {c["id"]: c for c in verify.verify(r.image, stock=dell)["checks"]}
    assert got["V01-structure"]["status"] == "pass" and got["V02-fields"]["status"] == "pass", (got["V01-structure"]["summary"], got["V02-fields"]["summary"])
    assert got["V01-structure"]["evidence"]["application_dead_bytes_before_tail"] > 0


def test_dell_same_size_partition_edit_needs_a_trailer_only_window(dell):
    plan = build.plan_of(dell)
    e = next(x for x in plan.entries if x.ident == 0x0820)
    content, used = deflate.inflate(dell[e.address:e.end])
    for i in range(1, 60):
        new = bytearray(content)
        new[0x4000 + i] ^= 0x55
        stream = _pack1(bytes(new))
        if len(stream) == used and stream != dell[e.address:e.address + used]:
            break
    else:
        pytest.skip("no same-length edit found")
    cand = bytearray(dell)
    cand[e.address:e.address + used] = stream
    # prefix windows move both words in a fixed relation: they cannot restore a trailer-only change (rank argument in pin.py)
    with pytest.raises(pinmod.PinError, match="no joint solution"):
        pinmod.pin(bytes(cand), dell, opt_in=True, extra_sites=("prefix-zero-run",))
    r = pinmod.pin(bytes(cand), dell, opt_in=True, extra_sites=("post-app-gap",))
    _check_pinned(dell, r)
    assert {k for k, _, _ in r.used} == {"post-app-gap"}
    got = {c["id"]: c for c in verify.verify(r.image, stock=dell)["checks"]}
    assert got["V01-structure"]["status"] == "pass" and got["V02-fields"]["status"] == "pass"
