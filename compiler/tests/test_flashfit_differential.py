"""flashfit's Rust core against its Python code: the same stream, report, progress lines and refusals, byte for byte.

Synthetic data, so no dump and no emulator. Skipped when `mstar_native` with the flashfit core is not built."""
import random
import zlib

import pytest

import flashfit

pytestmark = pytest.mark.skipif(flashfit._NATIVE is None, reason="mstar_native flashfit core not built")


def sample(r: random.Random, size: int, noise: float) -> bytes:
    words = [bytes(r.randbytes(r.randrange(2, 9))) for _ in range(r.choice((40, 3000)))]
    out = bytearray()
    while len(out) < size:
        x = r.random()
        if x < noise:
            out += r.randbytes(r.randrange(20, 600))
        elif x < noise + 0.01:
            out += bytes([r.randrange(256)]) * r.randrange(3, 900)     # long runs: overlapping matches, length 258
        else:
            out += r.choice(words)
    return bytes(out[:size])


def deflate(data: bytes, level: int = 6, strategy: int = zlib.Z_DEFAULT_STRATEGY) -> bytes:
    c = zlib.compressobj(level, zlib.DEFLATED, -15, 8, strategy)
    return c.compress(data) + c.flush()


def patch(r: random.Random, old: bytes, kind: str) -> bytes:
    new = bytearray(old)
    at = r.randrange(len(old) - 5000)
    if kind == "bit":
        new[at] ^= 1
    elif kind == "word":
        new[at:at + 8] = r.randbytes(8)
    elif kind == "code":                       # compressible new content, as a patch in a zero area
        new[at:at + 1500] = sample(r, 1500, 0.02)
    elif kind == "noise":                      # hard to fit: the window has to grow, or there is none
        new[at:at + 1200] = r.randbytes(1200)
    elif kind == "scatter":
        for _ in range(12):
            new[r.randrange(len(old))] ^= 0x55
    elif kind == "easier":                     # much more compressible than before: many spare bits to use up
        new[at:at + 4000] = bytes(4000)
    elif kind == "end":
        new[-4:] = b"\x01\x02\x03\x04"
    return bytes(new)


def run(monkeypatch, core: str, stream: bytes, new: bytes, base: int, limit: int, max_grow: int) -> tuple:
    monkeypatch.setenv("MSTAR_FLASHFIT_CORE", core)
    log: list[str] = []
    try:
        fitter = flashfit.Fitter(stream, new, base=base, limit=limit)
        assert (fitter.core is None) == (core == "python")
        out, report = fitter.fit(max_grow, say=log.append)
    except flashfit.NoFit as e:
        return "nofit", str(e), log
    return "ok", out, report, log


KINDS = ("bit", "word", "code", "noise", "scatter", "easier", "end")


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("seed", range(4))
def test_same_result(monkeypatch, kind: str, seed: int) -> None:
    r = random.Random(f"{kind}-{seed}")
    old = sample(r, r.choice((20_000, 40_000, 70_000)), r.choice((0.0, 0.03)))
    stream = deflate(old, r.choice((1, 6, 9)))
    new = patch(r, old, kind)
    base = r.choice((0, 0x880))
    limit = base + len(stream) - (4096 if kind == "end" else 0)
    # a change with no window makes the search try every size up to this, minutes each in Python: keep it small
    args = (stream, new, base, limit, r.choice((3, 8)))
    assert run(monkeypatch, "rust", *args) == run(monkeypatch, "python", *args)


@pytest.mark.parametrize("seed", range(3))
def test_fixed_blocks(monkeypatch, seed: int) -> None:
    r = random.Random(seed)
    old = sample(r, 30_000, 0.02)
    stream = deflate(old, strategy=zlib.Z_FIXED)
    args = (stream, patch(r, old, "word"), 0, len(stream), 200)
    assert run(monkeypatch, "rust", *args) == run(monkeypatch, "python", *args)


def test_same_refusals(monkeypatch) -> None:
    data = sample(random.Random(1), 20_000, 0.0)
    for stream, new in ((deflate(data), data + b"\0"), (deflate(data, 0), data), (deflate(data), data)):
        args = (stream, new, 0, len(stream), 200)
        assert run(monkeypatch, "rust", *args) == run(monkeypatch, "python", *args)


def test_switch(monkeypatch) -> None:
    monkeypatch.setenv("MSTAR_FLASHFIT_CORE", "nonsense")
    with pytest.raises(ValueError):
        flashfit.active_core()
    monkeypatch.delenv("MSTAR_FLASHFIT_CORE")
    assert flashfit.active_core() == "rust"


def test_say_exceptions_surface(monkeypatch) -> None:
    monkeypatch.setenv("MSTAR_FLASHFIT_CORE", "rust")
    data = sample(random.Random(2), 50_000, 0.0)
    stream = deflate(data)

    def boom(_line: str) -> None:
        raise KeyError("say")

    with pytest.raises(KeyError):
        flashfit.Fitter(stream, patch(random.Random(3), data, "word"), base=0, limit=len(stream)).fit(say=boom)
