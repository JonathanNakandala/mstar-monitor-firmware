"""Native (Rust, `mstar_native`) checksums against the independent Python implementations: mstarfw core, the bitwise
references below and the verifier `mstarfw.build.verify` (never switched, never imports the native module).

Covers: the golden vectors, seeded random inputs (every length 0..300, boundaries, larger sizes, every start alignment),
streaming (`init`) at random splits, and the error and edge behaviour. The whole module skips when `mstar_native` is not
built (see mstar-py/README.md)."""

import array
import mmap
import random
import sys
from pathlib import Path

import pytest

from mstarfw.build import verify
from mstarfw.core import _pychecksums as py
from mstarfw.core import checksums as core

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_checksum_vectors as vectors  # noqa: E402  (the golden-file readers)

native = pytest.importorskip("mstar_native", reason="mstar_native not built (see mstar-py/README.md)")

ALL = ("crc32_boot", "crc16_partition", "sum16")


class oracle:  # noqa: N801  (bit by bit, straight from the definitions)
    @staticmethod
    def _crc(data: bytes, state: int, width: int, poly: int) -> int:
        top, mask = 1 << (width - 1), (1 << width) - 1
        for byte in data:
            state ^= byte << (width - 8)
            for _ in range(8):
                state = ((state << 1) ^ poly if state & top else state << 1) & mask
        return state

    @staticmethod
    def crc32_boot(data: bytes, init: int = 0) -> int:
        return oracle._crc(data, init, 32, 0x04C11DB7)

    @staticmethod
    def crc16_partition(data: bytes, init: int = 0) -> int:
        return oracle._crc(data, init, 16, 0x8005)

    @staticmethod
    def sum16(data: bytes, init: int = 0) -> int:
        return (init + sum(data)) & 0xFFFF


# independent Python implementations per function (the verifier has no running-state form and no sum16)
PYTHON = {
    "crc32_boot": {"core": py.crc32_boot, "bitwise": oracle.crc32_boot, "verify": verify.crc32_msb},
    "crc16_partition": {"core": py.crc16_partition, "bitwise": oracle.crc16_partition, "verify": verify.crc16_msb},
    "sum16": {"core": py.sum16, "bytes": oracle.sum16},
}
WIDTH = {"crc32_boot": 32, "crc16_partition": 16, "sum16": 16}


def all_python(fn: str, data: bytes) -> dict[str, int]:
    return {name: impl(data) for name, impl in PYTHON[fn].items()}


def assert_equal_everywhere(fn: str, data: bytes, what: str) -> None:
    got = getattr(native, fn)(data)
    for name, value in all_python(fn, data).items():
        assert value == got, f"{fn} {what}: native {got:#x} != {name} {value:#x}"


def rng_bytes(rng: random.Random, n: int) -> bytes:
    return rng.randbytes(n)


# --- golden vectors (the file also read by `cargo test -p mstar-checksums`) ----------------------------------

def test_golden_vectors_native_and_python_agree():
    n = 0
    for fn, spec, expected in vectors._rows():
        data = vectors._data(spec)
        assert f"{getattr(native, fn)(data):0{len(expected)}x}" == expected, (fn, spec[:40])
        for name, value in all_python(fn, data).items():
            assert f"{value:0{len(expected)}x}" == expected, (fn, spec[:40], name)
        n += 1
    assert n >= 200, f"only {n} vectors checked"


# --- random inputs ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("fn", ALL)
def test_every_length_to_300_at_every_alignment(fn):
    rng = random.Random(f"len-{fn}")
    big = rng_bytes(rng, 300 + 16)
    for align in range(16):
        for n in range(301):
            assert_equal_everywhere(fn, big[align : align + n], f"len {n} align {align}")


@pytest.mark.parametrize("fn", ALL)
def test_random_sizes_and_boundaries(fn):
    rng = random.Random(f"rand-{fn}")
    sizes = [511, 512, 513, 1023, 1024, 1025, 4095, 4096, 4097, 65535, 65536, 65537]
    sizes += [rng.randrange(0, 4097) for _ in range(300)] + [rng.randrange(4097, 200_000) for _ in range(6)]
    for n in sizes:
        assert_equal_everywhere(fn, rng_bytes(rng, n), f"size {n}")


@pytest.mark.parametrize("fn", ALL)
@pytest.mark.parametrize("fill", [0x00, 0xFF, 0x80, 0x01])
def test_constant_fill(fn, fill):
    for n in (0, 1, 15, 16, 17, 255, 256, 4096, 70_000):
        assert_equal_everywhere(fn, bytes([fill]) * n, f"fill {fill:#x} size {n}")


@pytest.mark.parametrize("fn", ALL)
def test_streaming_with_init_matches_one_shot(fn):
    rng = random.Random(f"split-{fn}")
    for _ in range(200):
        data = rng_bytes(rng, rng.randrange(0, 700))
        state = 0
        at = 0
        while at < len(data):
            take = min(rng.randrange(0, 41), len(data) - at)  # includes empty and non-multiples of 8 and 16
            state = getattr(native, fn)(data[at : at + take], state)
            at += take
        assert state == getattr(native, fn)(data)
        assert state == getattr(py, fn)(data)


@pytest.mark.parametrize("fn", ALL)
def test_native_init_equals_python_init(fn):
    rng = random.Random(f"init-{fn}")
    for _ in range(300):
        data, init = rng_bytes(rng, rng.randrange(0, 300)), rng.randrange(0, 1 << WIDTH[fn])
        want = getattr(native, fn)(data, init)
        assert want == getattr(py, fn)(data, init)
        assert want == getattr(oracle, fn)(data, init)


def test_crc16_message_plus_crc_is_zero_and_crc32_affine():
    rng = random.Random(5)
    for _ in range(100):
        msg = rng_bytes(rng, rng.randrange(0, 400))
        crc = native.crc16_partition(msg)
        assert native.crc16_partition(msg + crc.to_bytes(2, "big")) == 0
    for _ in range(100):
        a, b = rng_bytes(rng, 64), rng_bytes(rng, 64)
        x = bytes(p ^ q for p, q in zip(a, b, strict=True))
        z = native.crc32_boot(bytes(64))
        assert native.crc32_boot(x) ^ z == (native.crc32_boot(a) ^ z) ^ (native.crc32_boot(b) ^ z)


# --- error and edge behaviour -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("fn", ALL)
def test_empty_input_is_zero(fn):
    assert getattr(native, fn)(b"") == 0
    assert getattr(native, fn)(b"", 0x1234) == 0x1234


@pytest.mark.parametrize("fn", ALL)
def test_buffer_types_give_the_same_value(fn):
    data = random.Random(1).randbytes(1000)
    want = getattr(native, fn)(data)
    f = getattr(native, fn)
    assert f(bytearray(data)) == want
    assert f(memoryview(data)) == want
    assert f(memoryview(bytearray(data))) == want
    assert f(memoryview(data)[10:900]) == f(data[10:900])
    assert f(memoryview(data)[::2]) == f(data[::2])  # non-contiguous view: same as bytes(view)
    assert f(array.array("B", data)) == want
    with mmap.mmap(-1, len(data)) as m:
        m[:] = data
        assert f(m) == want
    assert f(data=data) == want and f(data, init=0) == want  # keyword forms


@pytest.mark.parametrize("fn", ALL)
@pytest.mark.parametrize("bad", ["text", 12, 1.5, None, [1, 2, 3], (1, 2), {1}])
def test_non_bytes_is_type_error(fn, bad):
    with pytest.raises(TypeError, match="bytes-like"):
        getattr(native, fn)(bad)


@pytest.mark.parametrize("fn", ALL)
def test_wrong_buffer_format_is_type_error(fn):
    with pytest.raises(TypeError):
        getattr(native, fn)(array.array("i", [1, 2, 3]))


@pytest.mark.parametrize("fn", ALL)
def test_init_errors_match_the_facades(fn):
    width = WIDTH[fn]
    for bad_value in (-1, 1 << width, 1 << 100):
        with pytest.raises(ValueError, match="init"):
            getattr(native, fn)(b"x", bad_value)
        with pytest.raises(ValueError, match="init"):
            getattr(core, fn)(b"x", bad_value)
    for bad_type in ("1", 1.0, b"1"):
        with pytest.raises(TypeError, match="init"):
            getattr(native, fn)(b"x", bad_type)
        with pytest.raises(TypeError, match="init"):
            getattr(core, fn)(b"x", bad_type)
    assert getattr(native, fn)(b"x", None) == getattr(native, fn)(b"x")


@pytest.mark.parametrize("fn", ALL)
def test_missing_argument_is_type_error(fn):
    with pytest.raises(TypeError):
        getattr(native, fn)()
