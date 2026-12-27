"""The optional PyO3 module `mstar_native`: results, input types, build information and panics.

Skips cleanly when the module is not built. Build it with
`poetry run maturin develop -m mstar-py/Cargo.toml --release --locked`.
"""

import os
import random
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from mstarfw.image.lint import sum16 as py_sum16

native = pytest.importorskip("mstar_native", reason="mstar_native not built (see mstar-py/README.md)")

REPO = Path(__file__).resolve().parent.parent

GOLDEN = [
    (b"", 0x0000),
    (b"123456789", 0x01DD),
    (b"\x00" * 1000, 0x0000),
    (b"\xff", 0x00FF),
    (b"\xff" * 257, (255 * 257) & 0xFFFF),
    (bytes(range(256)) * 256, (sum(range(256)) * 256) & 0xFFFF),
]


@pytest.mark.parametrize(("data", "expected"), GOLDEN)
def test_golden(data, expected):
    assert native.sum16(data) == expected
    assert py_sum16(data) == expected


def test_random_matches_python_reference():
    rng = random.Random(0x5EED)
    for _ in range(400):
        n = rng.choice([0, 1, 2, 3, 15, 16, 17, 255, 256, 257, 4096, rng.randrange(0, 70000)])
        data = rng.randbytes(n)
        assert native.sum16(data) == py_sum16(data), n


def test_wraps_at_16_bits():
    data = b"\xff" * 70000  # 17,850,000 > 0xFFFF
    assert native.sum16(data) == (255 * 70000) & 0xFFFF


@pytest.mark.parametrize("bad", ["text", 5, None, [1, 2, 3]])
def test_wrong_type_is_typeerror(bad):
    with pytest.raises(TypeError):
        native.sum16(bad)


def test_build_info_and_version():
    version, pyo3_version, abi = native.build_info()
    assert native.__version__ == version
    assert pyo3_version == "0.30.1"
    assert abi in {"version-specific", "abi3", "abi3t"}


def test_panic_becomes_exception():
    with pytest.raises(BaseException, match="selftest panic") as info:  # noqa: PT011
        native._selftest_panic()
    assert type(info.value).__name__ == "PanicException"
    assert not isinstance(info.value, Exception)  # BaseException only: `except Exception` does not catch it


@pytest.mark.slow
def test_wheel_tag_abi3(tmp_path):
    """maturin build --release --features abi3 gives a cp312-abi3 wheel (floor 3.12)."""
    if shutil.which("cargo") is None or shutil.which("maturin") is None:
        pytest.skip("cargo or maturin not on PATH (run through `poetry run`)")
    env = {"CARGO_TARGET_DIR": str(REPO / "mstar-py" / "target")}

    subprocess.run(
        ["maturin", "build", "--release", "--locked", "--offline", "-m", str(REPO / "mstar-py" / "Cargo.toml"),
         "--features", "abi3", "-o", str(tmp_path)],
        check=True, env={**os.environ, **env}, capture_output=True,
    )
    (wheel,) = tmp_path.glob("*.whl")
    assert "-cp312-abi3-" in wheel.name
    with zipfile.ZipFile(wheel) as z:
        assert any(n.endswith("_core.abi3.so") for n in z.namelist())
