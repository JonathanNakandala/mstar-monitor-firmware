"""`MSTAR_ISA_CORE`: the Rust instruction walk gives what the Python one gives, over synthetic bytes."""

import random

import pytest

from mstarfw.image import isacore, shingle

DATA = random.Random(7).randbytes(40_000) + bytes([0x80, 0x00, 0xE4, 0x00])


@pytest.fixture
def native(monkeypatch):
    monkeypatch.setenv("MSTAR_ISA_CORE", "auto")
    if isacore.native() is None:
        pytest.skip("mstar_native with the AEON decoder is not built (see mstar-py/README.md)")


@pytest.mark.parametrize(("start", "end"), [(0, len(DATA)), (0, 0), (1, 2), (5, 999), (999, 5), (len(DATA) - 1, len(DATA))])
def test_skeleton_matches_python(native, monkeypatch, start, end):
    rust = shingle.skeleton_from(DATA, start, end)
    monkeypatch.setenv("MSTAR_ISA_CORE", "python")
    assert rust == shingle.skeleton_from(DATA, start, end)


def test_mutable_input_uses_the_python_walk(native):
    assert shingle.skeleton_from(bytearray(DATA), 0, 100) == shingle.skeleton_from(DATA, 0, 100)


def test_rollback_and_bad_value(monkeypatch):
    monkeypatch.setenv("MSTAR_ISA_CORE", "python")
    assert isacore.native() is None
    monkeypatch.setenv("MSTAR_ISA_CORE", "cython")
    with pytest.raises(ValueError, match="MSTAR_ISA_CORE"):
        isacore.native()
