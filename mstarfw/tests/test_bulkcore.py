"""The Rust loops of `mstar-bulk` (menu font search, bitmap pixels, shared byte runs) against the Python reference."""

from __future__ import annotations

import random
import struct

import pytest

from imagelib import real_image_paths
from mstarfw.codecs.resources import Bitmap
from mstarfw.core import bulkcore, containers
from mstarfw.formats import menutext
from mstarfw.image import compare_runs, identify

RUST = getattr(bulkcore._native, "bulk_shared_runs", None) is not None
needs_rust = pytest.mark.skipif(not RUST, reason="mstar_native without bulk_* (see mstar-py/README.md)")


def both(monkeypatch, fn):
    out = []
    for core in ("python", "rust"):
        monkeypatch.setenv("MSTAR_BULK_CORE", core)
        try:
            out.append(("ok", fn()))
        except Exception as e:  # noqa: BLE001 - the same failure is part of the contract
            out.append(("raise", type(e), str(e)))
    return out


def font_of(app, min_glyphs):
    f = menutext.find_prop_font(app, min_glyphs)
    return None if f is None else (f.t1_at, f.w_at, f.t1)


def store(rng: random.Random) -> bytes:
    """A glyph store with random runs, a `T1` array behind it and sometimes damage, so that acceptance, trimming and rejection occur."""
    words, t1 = [], []
    for _ in range(rng.randrange(4, 60)):
        t1.append(len(words))
        words.append(rng.randrange(256))
        left = 18
        while left:
            run = rng.randrange(1, min(left, 15) + 1)
            words.append(run << 12 | rng.randrange(4096))
            left -= run
    for _ in range(rng.choice((0, 0, 1, 3))):
        words[rng.randrange(len(words))] = rng.randrange(65536)
    if rng.random() < 0.3:  # the array runs into the next table
        t1 += [t1[-1] + 5 * k for k in range(1, rng.randrange(2, 8))]
    body = rng.randbytes(2 * rng.randrange(20)) + struct.pack(f"<{len(words)}H", *words) + struct.pack(f"<{len(t1)}H", *t1)
    return body + rng.randbytes(rng.randrange(9))


@needs_rust
def test_font_search(monkeypatch):
    rng = random.Random(4)
    found = missed = 0
    for case in range(400):
        app = store(rng)
        min_glyphs = rng.choice((1, 2, 4, 8, 20))
        py, rs = both(monkeypatch, lambda: font_of(app, min_glyphs))
        assert py == rs, case
        found += py[1] is not None
        missed += py[1] is None
    assert found and missed
    for app in (b"", b"\0", b"\0\0\2\0", bytes(4096)):
        py, rs = both(monkeypatch, lambda: font_of(app, 200))
        assert py == rs


@needs_rust
def test_bitmap_codecs(monkeypatch):
    rng = random.Random(5)
    every = struct.pack("<65536H", *range(65536))
    for fmt, data in [(1, every), (2, every), (3, bytes(range(256))), (4, rng.randbytes(64)), (1, b"abc"), (2, b"a"), (9, b"ab"), (1, b"")]:
        py, rs = both(monkeypatch, lambda: Bitmap(0, 0, fmt, data).pixels_rgba())
        assert py == rs, fmt
    values = bytes(range(256))
    rgba = bytes(b for i in range(256) for b in (values[i], values[255 - i], (i * 7) & 0xFF, (i * 13) & 0xFF)) + rng.randbytes(4 * 20000)
    for fmt in (1, 2, 3, 4, 9):
        py, rs = both(monkeypatch, lambda: Bitmap.from_rgba(len(rgba) // 4, 1, fmt, rgba))
        assert py == rs, fmt
    for fmt in (1, 9):
        for size, buf in (((0, 0), b""), ((2, 2), b"short")):
            py, rs = both(monkeypatch, lambda: Bitmap.from_rgba(*size, fmt, buf))
            assert py == rs


@needs_rust
def test_shared_runs(monkeypatch):
    rng = random.Random(6)
    total = 0
    for case in range(200):
        pool = [rng.randbytes(rng.randrange(1, 500)) for _ in range(4)] + [bytes(rng.randrange(100, 600)), b"\xff" * 300, b"ab" * 200]
        a = b"".join(rng.choice(pool) for _ in range(rng.randrange(0, 12)))
        b = b"".join(rng.choice(pool + [rng.randbytes(rng.randrange(1, 40))]) for _ in range(rng.randrange(0, 12)))
        min_run = rng.choice((95, 96, 256, 1000, 94))
        py, rs = both(monkeypatch, lambda: compare_runs.shared_runs(a, b, min_run))
        assert py == rs, case
        total += len(py[1]) if py[0] == "ok" else 0
    assert total > 50


def apps():
    out = {}
    for label, path in sorted(real_image_paths().items()):
        if path is not None and not path.read_bytes()[:64].startswith(identify.LFS_PREFIX):
            out[label] = containers.parse_image(identify.read_firmware(path)).app_content
    return out


@needs_rust
def test_real_applications(monkeypatch):
    found = apps()
    if not found:
        pytest.skip("no real images")
    for label, app in found.items():
        py, rs = both(monkeypatch, lambda: font_of(app, 200))
        assert py == rs, label
    labels = list(found)
    a, b = found[labels[0]], found[labels[-1]]
    py, rs = both(monkeypatch, lambda: compare_runs.shared_runs(a, b))
    assert py == rs


def test_selection(monkeypatch):
    monkeypatch.setenv("MSTAR_BULK_CORE", "no")
    with pytest.raises(RuntimeError):
        compare_runs.shared_runs(b"", b"")
    monkeypatch.setattr(bulkcore, "_native", None)
    monkeypatch.setenv("MSTAR_BULK_CORE", "rust")
    with pytest.raises(ImportError):
        compare_runs.shared_runs(b"", b"")
    monkeypatch.setenv("MSTAR_BULK_CORE", "auto")
    assert compare_runs.shared_runs(b"", b"") == []
