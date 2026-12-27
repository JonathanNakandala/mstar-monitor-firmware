"""Python side of the checksum differential: the golden vectors of mstar-py/vectors/checksums.tsv (also read by
`cargo test -p mstar-checksums`) against the Python implementations (mstarfw core and the independent
verifier build/verify.py)."""

from pathlib import Path

import pytest

from mstarfw.build import verify
from mstarfw.core import checksums as core
from mstarfw.image import lint

REPO = Path(__file__).resolve().parent.parent
VECTORS = REPO / "mstar-py" / "vectors" / "checksums.tsv"

IMPLS = {
    "crc32_boot": {"core": core.crc32_boot, "verify": verify.crc32_msb},
    "crc16_partition": {"core": core.crc16_partition, "verify": verify.crc16_msb,
                        "verify_bitwise": verify.crc16_bitwise},
    "sum16": {"core": lint.sum16},
}


def _pattern(spec: str) -> bytes:
    kind, *rest = spec.split(":")
    if kind == "zero":
        return bytes(int(rest[0]))
    if kind == "ff":
        return b"\xff" * int(rest[0])
    if kind == "ramp":
        return bytes(i & 0xFF for i in range(int(rest[0])))
    x, out = int(rest[0]), bytearray()
    for _ in range(int(rest[1])):
        x = (x * 1664525 + 1013904223) & 0xFFFFFFFF
        out.append(x >> 24)
    return bytes(out)


def _rows():
    for line in VECTORS.read_text().splitlines():
        if line and not line.startswith("#"):
            yield tuple(line.split("\t"))


def _data(spec: str) -> bytes:
    kind, _, rest = spec.partition(":")
    if kind == "hex":
        return bytes.fromhex(rest)
    assert kind == "pat", spec
    return _pattern(rest)


def test_vector_file_is_populated():
    rows = list(_rows())
    assert len(rows) >= 200
    assert {r[0] for r in rows} == set(IMPLS)


@pytest.mark.parametrize(("fn", "spec", "expected"), list(_rows()), ids=lambda v: str(v)[:48])
def test_python_implementations_match_vector(fn, spec, expected):
    data = _data(spec)
    for name, impl in IMPLS[fn].items():
        assert f"{impl(data):0{len(expected)}x}" == expected, name


def test_check_values():
    assert core.crc32_boot(b"123456789") == 0x89A1897F
    assert core.crc16_partition(b"123456789") == 0xFEE8
    assert lint.sum16(b"123456789") == 0x01DD


@pytest.mark.parametrize(("fn", "spec", "expected"), list(_rows()), ids=lambda v: str(v)[:48])
def test_native_module_matches_vector(fn, spec, expected):
    native = pytest.importorskip("mstar_native", reason="mstar_native not built (see mstar-py/README.md)")
    data = _data(spec)
    assert f"{getattr(native, fn)(data):0{len(expected)}x}" == expected
