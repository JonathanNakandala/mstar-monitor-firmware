"""The Rust gzip133 core (`mstar_native.gzip133_compress`, crate `mstar-gzip133`) against the pure Python oracle
(`mstarfw.codecs._pygzip133`), the shared golden vectors, the vendor streams of the real images, the facade switch and
the verifier's independence. Skipped (all but the independence test) when `mstar_native` is not built with the core."""

from __future__ import annotations

import ast
import importlib.util
import random
from pathlib import Path

import pytest

from mstarfw.codecs import _pygzip133, gzip133
from mstarfw.core import containers

REPO = Path(__file__).resolve().parents[2]
VECTORS = REPO / "mstar-py" / "vectors" / "gzip133.tsv"
GENERATOR = REPO / "mstar-py" / "scripts" / "gen_gzip133_vectors.py"

native = gzip133._native
needs_native = pytest.mark.skipif(native is None, reason="mstar_native with gzip133_compress is not built")


def _generator():
    spec = importlib.util.spec_from_file_location("gen_gzip133_vectors", GENERATOR)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rust(data, level=9):
    return native.gzip133_compress(data, level)


def mismatches(left, right, cases):
    """The (label, level) of every case on which two compressors disagree: the differential test's core."""
    return [(label, level) for label, data, level in cases if left(data, level) != right(data, level)]


def structured(seed: int, n: int) -> bytes:
    """Runs, copies of earlier text, words and noise mixed: exercises literals, short and long matches."""
    rnd = random.Random(seed)
    out = bytearray()
    while len(out) < n:
        kind = rnd.randrange(5)
        if kind == 0:
            out += bytes([rnd.randrange(256)]) * rnd.randrange(1, 600)
        elif kind == 1 and out:
            start = rnd.randrange(len(out))
            out += out[start:start + rnd.randrange(3, 400)]
        elif kind == 2:
            out += bytes(rnd.randrange(4) for _ in range(rnd.randrange(1, 60)))
        elif kind == 3:
            out += bytes(rnd.randrange(256) for _ in range(rnd.randrange(1, 40)))
        else:
            out += b"the quick brown fox " * rnd.randrange(1, 6)
    return bytes(out[:n])


def edge_cases():
    gen = _generator().pattern
    yield "empty", b"", 9
    yield "one", b"\x00", 9
    yield "two", b"ab", 9
    yield "three", b"abc", 9
    for n in (258, 259, 260, 261, 262, 300, 517, 518, 519, 4096, 40000):
        yield f"zeros{n}", bytes(n), 9  # max match lengths and the nice-length stop
    for n in (3, 4, 258, 259, 260, 261):
        yield f"ab{n}", (b"ab" * n)[:n], 9
    yield "incompressible", gen("pat:lcg:3:30000"), 9  # stored blocks
    yield "ramp", gen("pat:ramp:70000"), 9
    for n in (32767, 32768, 32769, 32768 - 262, 32768 - 261, 32768 + 261, 65535, 65536, 65537):
        yield f"window{n}", gen(f"pat:words:6:{n}:8"), 9  # distances and slides around the 32 KiB window
    yield "far-short-match", gen("pat:noisy:9:50000:40:30"), 9  # 3-byte matches beyond TOO_FAR
    for level in (4, 5, 6, 7, 8):
        yield f"level{level}", structured(level, 20000), level


@needs_native
def test_edge_cases_agree_with_the_oracle():
    cases = list(edge_cases())
    assert mismatches(rust, _pygzip133.compress, cases) == []


@needs_native
def test_fuzzed_inputs_agree_with_the_oracle():
    rnd = random.Random(2026)
    cases = [(f"fuzz{i}", structured(i, rnd.choice((50, 1000, 5000, 20000))), rnd.choice((4, 5, 6, 7, 8, 9, 9, 9)))
             for i in range(30)]
    assert mismatches(rust, _pygzip133.compress, cases) == []


@needs_native
def test_golden_vectors_are_current_and_reproduced():
    import hashlib  # noqa: PLC0415

    gen = _generator()
    assert VECTORS.read_text() == gen.render(), "regenerate: poetry run python mstar-py/scripts/gen_gzip133_vectors.py"
    rows = [line.split("\t") for line in VECTORS.read_text().splitlines() if line and not line.startswith("#")]
    assert len(rows) >= 60
    for level, spec, size, digest in rows:
        out = rust(gen.pattern(spec), int(level))
        assert (str(len(out)), hashlib.sha256(out).hexdigest()[:16]) == (size, digest), (level, spec)


@needs_native
def test_real_image_streams_are_reproduced_by_the_rust_core(real_image):
    """Every decoded partition and the application of every real image: Rust at level 9 gives the vendor stream."""
    label, data = real_image
    img = containers.parse_image(data)
    exact, other = [], []
    for ident, p in img.partitions.items():
        if p.stream is not None and p.content is not None:  # opaque (key, secure) partitions have neither
            (exact if rust(p.content) == p.stream else other).append(f"{ident:04x}")
    (exact if rust(img.app_content) == img.app_stream else other).append("app")
    assert exact, f"{label}: no stream reproduced"
    # a stream the stock compressor does not make (another tool wrote it) must not match in Python either
    for name in other:
        if name == "app" or int(name, 16) not in img.partitions:
            continue
        p = img.partitions[int(name, 16)]
        if len(p.content) <= 200_000:
            assert _pygzip133.compress(p.content, 9) != p.stream, f"{label} {name}: Rust differs from Python"


@needs_native
@pytest.mark.slow
def test_dell_partitions_rust_equals_python(dell_bytes):
    img = containers.parse_image(dell_bytes)
    for ident, p in img.partitions.items():
        if p.content is not None and len(p.content) < 700_000:
            assert rust(p.content) == _pygzip133.compress(p.content, 9), f"{ident:04x}"


# ---- the differential test must catch a bug (mutation tests) -------------------------------------------------

def _mutation_cases():
    gen = _generator().pattern
    return [("noisy", gen("pat:noisy:1:60000:20:64"), 9), ("words", gen("pat:words:1:60000:16"), 9),
            ("far", gen("pat:noisy:9:50000:40:30"), 9), ("lcg", gen("pat:lcg:3:30000"), 9), ("ramp", bytes(i & 255 for i in range(40000)), 9)]


@needs_native
def test_clean_oracle_has_no_mismatch():
    assert mismatches(rust, _pygzip133.compress, _mutation_cases()) == []


@needs_native
@pytest.mark.parametrize("name, patch", [
    ("chain length", lambda mp: mp.setitem(_pygzip133.CONFIGURATION_TABLE, 9, (32, 258, 258, 3))),
    ("too-far rule", lambda mp: mp.setattr(_pygzip133, "TOO_FAR", 64)),
    ("block split", lambda mp: mp.setattr(_pygzip133, "LIT_BUFSIZE", 0x4000)),
    ("lazy limit", lambda mp: mp.setitem(_pygzip133.CONFIGURATION_TABLE, 9, (32, 4, 258, 4096))),
])
def test_a_deliberate_bug_in_the_oracle_is_caught(monkeypatch, name, patch):
    patch(monkeypatch)
    assert mismatches(rust, _pygzip133.compress, _mutation_cases()), f"mutation {name!r} went unnoticed"


@needs_native
@pytest.mark.parametrize("mutate", [
    lambda out: out[:-1],
    lambda out: bytes([out[0] ^ 1]) + out[1:],
    lambda out: out + b"\x00",
], ids=["truncated", "bit-flip", "padded"])
def test_a_deliberate_bug_in_the_rust_output_is_caught(mutate):
    buggy = lambda data, level: mutate(rust(data, level))  # noqa: E731
    assert mismatches(buggy, _pygzip133.compress, _mutation_cases())


# ---- the facade ----------------------------------------------------------------------------------------------

@needs_native
def test_facade_defaults_to_rust_and_the_switch_forces_python(monkeypatch):
    calls = []
    real = _pygzip133.compress
    monkeypatch.setattr(_pygzip133, "compress", lambda d, level=9: calls.append("python") or real(d, level))
    monkeypatch.delenv("MSTAR_GZIP_CORE", raising=False)
    assert gzip133.active_core() == "rust"
    expected = real(b"hello hello hello", 9)
    assert gzip133.compress(b"hello hello hello") == expected and calls == []
    for mode in ("auto", "rust"):
        monkeypatch.setenv("MSTAR_GZIP_CORE", mode)
        assert gzip133.active_core() == "rust" and gzip133.compress(b"hello hello hello") == expected
    monkeypatch.setenv("MSTAR_GZIP_CORE", "python")
    assert gzip133.active_core() == "python"
    assert gzip133.compress(b"hello hello hello") == expected and calls == ["python"]
    assert gzip133.compress_mscompress(b"abc") == real(b"abc", 9) + b"\x03\x00\x00\x00\xbe\xef"


def test_facade_modes_without_the_module(monkeypatch):
    monkeypatch.setattr(gzip133, "_native", None)
    monkeypatch.delenv("MSTAR_GZIP_CORE", raising=False)
    assert gzip133.active_core() == "python"  # auto falls back silently
    assert gzip133.compress(b"abcabcabc") == _pygzip133.compress(b"abcabcabc", 9)
    monkeypatch.setenv("MSTAR_GZIP_CORE", "rust")
    with pytest.raises(ImportError, match="MSTAR_GZIP_CORE=rust"):
        gzip133.compress(b"x")
    monkeypatch.setenv("MSTAR_GZIP_CORE", "fast")
    with pytest.raises(ValueError, match="MSTAR_GZIP_CORE"):
        gzip133.active_core()


@needs_native
@pytest.mark.parametrize("mode", ["python", "rust"])
def test_both_cores_take_the_same_inputs_and_refuse_the_same_levels(monkeypatch, mode):
    monkeypatch.setenv("MSTAR_GZIP_CORE", mode)
    data = structured(1, 3000)
    assert gzip133.compress(bytearray(data)) == gzip133.compress(memoryview(data)) == gzip133.compress(data)
    for level in (0, 3, 10):
        with pytest.raises(KeyError):
            gzip133.compress(data, level)


# ---- the verifier stays independent --------------------------------------------------------------------------

def test_verifier_uses_neither_the_gzip_facade_nor_the_shared_core():
    from mstarfw.build import verify  # noqa: PLC0415

    imported = set()
    for node in ast.walk(ast.parse(Path(verify.__file__).read_text())):
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
            imported |= {f"{node.module}.{a.name}" for a in node.names}
    assert not {m for m in imported if "gzip133" in m or "mstar_native" in m or m.startswith("mstarfw.codecs")}
    assert "gzip133" not in Path(verify.__file__).read_text().replace("gzip133_", "")


def test_the_python_oracle_never_reaches_the_native_module():
    source = Path(_pygzip133.__file__).read_text()
    assert "mstar_native" not in source and "MSTAR_GZIP_CORE" not in source
