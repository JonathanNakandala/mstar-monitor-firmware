"""The Rust shingle matching (`mstar-match`) against the Python oracle: equal results, order and tie-breaks included."""

import random

import pytest

from mstarfw.image import matchcore, shingle
from mstarfw.image import transfer_names as tn

core = getattr(matchcore, "_native", None)
pytestmark = pytest.mark.skipif(not hasattr(core, "shingle_match"), reason="mstar_native without shingle matching")


def blob(seed: int, n: int, firsts: list[int]) -> bytes:
    """AEON-shaped bytes. A small `firsts` alphabet makes many equal shingles, so votes and scores tie."""
    rnd, out = random.Random(seed), bytearray()
    while len(out) < n:
        first = rnd.choice(firsts) | rnd.randrange(4)
        out.append(first)
        out += bytes(rnd.choice((0x21, 0x30, 0x80, 0)) for _ in range(shingle.instruction_length(first) - 1))
    return bytes(out)


def repeated(seed: int, firsts: list[int]) -> bytes:
    """Copies of a few blocks, some with a prologue: several target sites with equal votes and scores."""
    rnd = random.Random(seed)
    blocks = [blob(seed * 31 + i, rnd.randrange(30, 250), firsts) for i in range(5)]
    blocks += [bytes([0x9C, 0x30, 0x0D, 0x21, 0, 0]) + b for b in blocks[:2]]
    return b"".join(rnd.choice(blocks) for _ in range(60))


ALPHABETS = ([0x00, 0x90], [0x0C, 0x1C, 0x9C, 0xED, 0xFC], list(range(0, 256, 4)))


def both(monkeypatch, fn):
    out = []
    for mode in ("python", "rust"):
        monkeypatch.setenv("MSTAR_MATCH_CORE", mode)
        out.append(fn())
    return out


def rows_for(data: bytes, seed: int) -> list[dict]:
    rnd = random.Random(seed)
    bounds, _ = shingle.skeleton_from(data, 0, len(data))
    rows = []
    for i in range(150):
        off = rnd.choice(bounds) if i % 11 else rnd.randrange(-50, len(data) + 50)  # some off a boundary or outside
        size = rnd.choice((0, -4, 10, 40, 90, 200, 2000, 10**30))
        rows.append({"label": tn.LABEL_BASE + off, "size": size, "name": f"f{i}", "subsystem": "osd"})
    rows += [dict(rows[3], size=300), dict(rows[1], size=12)]  # duplicate labels: the later row wins, the place stays
    rows += [{"label": tn.LABEL_BASE, "size": 400, "name": "thunk_x", "subsystem": ""}]
    return rows


@pytest.mark.parametrize("seed", range(12))
def test_match_shingles(monkeypatch, seed):
    firsts = ALPHABETS[seed % 3]
    src = repeated(seed, firsts)
    dst = [src, repeated(seed, firsts)[137:], repeated(seed + 100, firsts), b""][seed // 3]
    py, rs = both(monkeypatch, lambda: tn.match_shingles(src, rows_for(src, seed), dst))
    assert list(py.items()) == list(rs.items())
    assert repr(py) == repr(rs)  # also int/float/bool types


@pytest.mark.parametrize("name,value", [("COMMON", 3), ("CANDIDATES", 1), ("CANDIDATES", 40), ("MAX_WINDOW", 9), ("MIN_INSTR", 1)])
def test_match_shingles_constants_are_honoured(monkeypatch, name, value):
    monkeypatch.setattr(tn, name, value)
    src = repeated(1, ALPHABETS[1])
    py, rs = both(monkeypatch, lambda: tn.match_shingles(src, rows_for(src, 1), src[50:]))
    assert repr(py) == repr(rs)


@pytest.mark.parametrize("seed", range(9))
def test_locate(monkeypatch, seed):
    rnd = random.Random(seed)
    data = repeated(seed, ALPHABETS[seed % 3])
    for _ in range(40):
        fp = shingle.fingerprint(data, rnd.randrange(len(data)), rnd.randrange(1, 9), before=rnd.choice((0, 1, 24)),
                                 after=rnd.choice((0, 2, 24)))
        kw = {"base": rnd.choice((0, 0, 7, len(data), len(data) + 3)),
              "near": rnd.choice((None, 0, -20, rnd.randrange(len(data)), 10**30)),
              "radius": rnd.choice((None, 0, 64, 5000, -1)), "top": rnd.choice((0, 1, 5, 10**6, -2))}
        target = data[rnd.choice((0, 3)):]
        if kw["base"] > len(target):
            kw["base"] = len(target)
        py, rs = both(monkeypatch, lambda: shingle.locate(target, fp, **kw))
        assert py == rs, (fp, kw)


def test_align_and_fingerprint(monkeypatch):
    data = blob(5, 700, ALPHABETS[2])
    for base in (0, 1, 2, 33, 699, 800):
        for off in [*range(0, 80), *range(660, len(data) + 9)]:
            py, rs = both(monkeypatch, lambda: shingle.align(data, off, base))
            assert py == rs, (off, base)
    for off in range(0, len(data) + 3, 13):
        py, rs = both(monkeypatch, lambda: shingle.fingerprint(data, off, 4))
        assert py == rs, off


def test_bytearray_and_bad_mode(monkeypatch):
    data = repeated(2, ALPHABETS[1])
    monkeypatch.setenv("MSTAR_MATCH_CORE", "rust")
    fp = shingle.fingerprint(data, 100, 4)
    assert shingle.locate(bytearray(data), fp) == shingle.locate(data, fp)
    monkeypatch.setenv("MSTAR_MATCH_CORE", "c")
    with pytest.raises(ValueError):
        shingle.locate(data, fp)
