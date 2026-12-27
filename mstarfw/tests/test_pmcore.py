"""The Rust byte loops of the PM bank detectors (`mstar-pmscan`) against the Python reference.

SEALED data: an assertion compares booleans, never the inputs, so a failure cannot print bank bytes."""

from __future__ import annotations

import random

import pytest

from imagelib import real_image_paths
from mstarfw.image import library, pmbank, pmcode, pmcore, pmdiscover

RUST = getattr(pmcore._native, "pmscan_windows", None) is not None
needs_rust = pytest.mark.skipif(not RUST, reason="mstar_native without pmscan_* (see mstar-py/README.md)")


def both(monkeypatch, fn):
    out = []
    for core in ("python", "rust"):
        monkeypatch.setenv("MSTAR_PM_CORE", core)
        out.append(fn())
    return out


def same(monkeypatch, fn) -> bool:
    py, rs = both(monkeypatch, fn)
    return py == rs


def mixed(rng: random.Random, n: int) -> bytes:
    """Stretches of random, repeated, counting and 8051-like bytes, so both outcomes of every filter occur."""
    out = bytearray()
    while len(out) < n:
        ln = rng.randrange(1, 400)
        kind = rng.randrange(5)
        if kind == 0:
            out += rng.randbytes(ln)
        elif kind == 1:
            out += bytes([rng.randrange(256)]) * ln
        elif kind == 2:
            out += bytes((i + ln) & 0xFF for i in range(ln))
        elif kind == 3:
            out += bytes(rng.choice((0x90, 0x75, 0x78, 0x79, 0x7F, 0x80, 0x81, 0x02, 0x12, 0x22, 0x01, 0x11, 0xA5, 0x00, 0x40, 0xD8)) for _ in range(ln))
        else:
            out += bytes(rng.choice((0x0F, 0xF0, 0x55, 0xAA, 0x33, 0xCC, 0x3C, 0xC3)) ^ rng.randrange(2) for _ in range(ln))
    return bytes(out[:n])


@needs_rust
def test_windows_and_xrefs(monkeypatch):
    rng = random.Random(1)
    hit = False
    for n in [0, 1, 5, 6, pmdiscover.W - 1, pmdiscover.W, pmdiscover.W + 1] + [rng.randrange(100, 6000) for _ in range(150)]:
        code = mixed(rng, n)
        assert same(monkeypatch, lambda: pmdiscover.windows(code)), n
        assert same(monkeypatch, lambda: pmdiscover.xrefs(code)), n
        hit |= bool(pmdiscover.windows(code)[0])
    assert hit


@needs_rust
def test_reachable(monkeypatch):
    rng = random.Random(2)
    for case in range(300):
        code = mixed(rng, rng.randrange(1, 2000))
        limit = rng.randrange(0, len(code) + 1)
        seeds = [rng.randrange(-5, len(code) + 5) for _ in range(rng.randrange(1, 9))]
        blocked = bytearray(rng.random() < 0.02 for _ in range(rng.choice((limit, limit // 2))))
        assert same(monkeypatch, lambda: pmbank.reachable(code, seeds, blocked, limit)), case


@needs_rust
def test_reachable_every_opcode_and_step_limit(monkeypatch):
    for op in range(256):
        for tail in (b"\x00\x00", b"\x02\x05", b"\xfe\xfd", b"", b"\x01"):
            code = bytes([op]) + tail + bytes(8) if tail else bytes([op])
            assert same(monkeypatch, lambda: pmbank.reachable(code, [0], bytearray(len(code)), len(code))), (op, len(tail))
    monkeypatch.setattr(pmbank, "MAX_STEPS", 7)
    code = bytes(100)
    assert same(monkeypatch, lambda: pmbank.reachable(code, [0, 50], bytearray(100), 100))


@needs_rust
def test_mirror_runs_and_released(monkeypatch):
    rng = random.Random(3)
    verdicts = set()
    for case in range(300):
        n = rng.randrange(0, 3000)
        w1 = mixed(rng, n)
        w0 = bytearray(w1)
        for _ in range(rng.choice((0, 3, 40, 100, 1500))):
            if n:
                w0[rng.randrange(n)] ^= 1
        if case % 5 == 0:
            w0 = w0[: rng.randrange(n + 1)]
        w0 = None if case % 11 == 0 else bytes(w0)
        masks = tuple((rng.randrange(n + 50), rng.randrange(0, 300), "m") for _ in range(rng.randrange(3)))
        limit = rng.randrange(n + 1)
        assert same(monkeypatch, lambda: pmbank.mirror(w0, w1, masks, limit)), case
        verdicts.add(pmbank.mirror(w0, w1, masks, limit).verdict)
        assert same(monkeypatch, lambda: pmbank.analyse(1, w0, w1, limit, masks)), case
    assert verdicts == {"mirrored", "partial", "diverged", "no-bank0"}


def images():
    return [(label, path) for label, path in sorted(real_image_paths().items()) if path is not None]


@needs_rust
@pytest.mark.parametrize("label,path", images(), ids=[i[0] for i in images()])
def test_real_images(monkeypatch, label, path):
    from mstarfw.image import identify

    data = path.read_bytes()
    if data.startswith(identify.LFS_PREFIX):
        pytest.skip("Git LFS pointer")
    data = identify.read_firmware(path)
    py, rs = both(monkeypatch, lambda: [(b.index, b.flash_start, b.code_end, b.masks, tuple(f.as_dict() for f in b.findings), b.scan,
                                         b.policy and b.policy.as_dict(offsets=True)) for b in pmcode.banks(data)])
    equal = py == rs
    assert equal, label


def test_bad_selection_is_loud_and_not_a_value_error(monkeypatch):
    """A ValueError would be read as "no banks" by preflight's key spans, dropping the masks."""
    monkeypatch.setenv("MSTAR_PM_CORE", "rsut")
    with pytest.raises(RuntimeError):
        pmdiscover.windows(bytes(200))
    with pytest.raises(RuntimeError):
        library._pm_key_regions(bytes(200))


def test_rust_required_but_absent(monkeypatch):
    monkeypatch.setattr(pmcore, "_native", None)
    monkeypatch.setenv("MSTAR_PM_CORE", "rust")
    with pytest.raises(ImportError):
        library._pm_key_regions(bytes(200))
    monkeypatch.setenv("MSTAR_PM_CORE", "auto")
    assert pmcore.native() is None
