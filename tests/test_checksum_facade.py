"""The MSTAR_IMAGE_CORE switch of the checksum facade (mstarfw.core.checksums), the Python input
contract, and that the verifier never imports the native module."""

import importlib.util
from pathlib import Path

import pytest

from mstarfw.core import checksums as core

ALL = ("crc32_boot", "crc16_partition", "sum16")
FACADES = [pytest.param(core, ALL, id="mstarfw")]
FLIPPED = ("crc32_boot", "crc16_partition", "sum16")  # all default to `auto`
HAVE_NATIVE = importlib.util.find_spec("mstar_native") is not None
needs_native = pytest.mark.skipif(not HAVE_NATIVE, reason="mstar_native not built (see mstar-py/README.md)")


@pytest.fixture(autouse=True)
def restore_cores():
    yield
    core.reselect()


@pytest.mark.parametrize(("mod", "names"), FACADES)
def test_default_is_rust_for_flipped_functions_when_the_module_imports(mod, names):
    assert mod.reselect({}) == {n: ("rust" if HAVE_NATIVE and n in FLIPPED else "python") for n in names}
    assert mod.reselect({})["crc32_boot"] == ("rust" if HAVE_NATIVE else "python")


@pytest.mark.parametrize(("mod", "names"), FACADES)
def test_default_without_the_module_is_python_and_silent(mod, names, monkeypatch, recwarn):
    monkeypatch.setattr(core, "_native", None)
    assert mod.reselect({}) == dict.fromkeys(names, "python")
    assert not recwarn.list


@needs_native
def test_rollback_is_one_variable_per_function_or_one_for_all():
    assert core.reselect({"MSTAR_IMAGE_CORE_SUM16": "python"}) == {"crc32_boot": "rust", "crc16_partition": "rust", "sum16": "python"}
    assert core.reselect({"MSTAR_IMAGE_CORE_CRC16_PARTITION": "python"}) == {"crc32_boot": "rust", "crc16_partition": "python", "sum16": "rust"}
    assert core.reselect({"MSTAR_IMAGE_CORE": "python"}) == dict.fromkeys(ALL, "python")
    assert core.reselect({"MSTAR_IMAGE_CORE_CRC32_BOOT": "rust"})["crc32_boot"] == "rust"


@pytest.mark.parametrize(("mod", "names"), FACADES)
def test_python_is_exact_and_independent_of_the_module(mod, names, monkeypatch):
    monkeypatch.setattr(core, "_native", None)
    assert mod.reselect({"MSTAR_IMAGE_CORE": "python"}) == dict.fromkeys(names, "python")
    assert mod.crc32_boot(b"123456789") == 0x89A1897F
    assert mod.crc16_partition(b"123456789") == 0xFEE8


@pytest.mark.parametrize(("mod", "names"), FACADES)
def test_rust_without_the_module_raises_import_error_naming_the_cause(mod, names, monkeypatch):
    monkeypatch.setattr(core, "_native", None)
    monkeypatch.setattr(core, "_NATIVE_ERROR", "ModuleNotFoundError: No module named 'mstar_native'")
    with pytest.raises(ImportError, match="mstar_native is not importable.*ModuleNotFoundError"):
        mod.reselect({"MSTAR_IMAGE_CORE": "rust"})
    with pytest.raises(ImportError):
        mod.reselect({"MSTAR_IMAGE_CORE_CRC16_PARTITION": "rust"})


@pytest.mark.parametrize(("mod", "names"), FACADES)
def test_auto_without_the_module_falls_back_silently(mod, names, monkeypatch, recwarn):
    monkeypatch.setattr(core, "_native", None)
    assert mod.reselect({"MSTAR_IMAGE_CORE": "auto"}) == dict.fromkeys(names, "python")
    assert not recwarn.list


@pytest.mark.parametrize(("mod", "names"), FACADES)
def test_bad_value_is_rejected(mod, names):
    with pytest.raises(ValueError, match="MSTAR_IMAGE_CORE"):
        mod.reselect({"MSTAR_IMAGE_CORE": "fast"})


@needs_native
@pytest.mark.parametrize(("mod", "names"), FACADES)
def test_global_and_per_function_switch(mod, names):
    assert mod.reselect({"MSTAR_IMAGE_CORE": "rust"}) == dict.fromkeys(names, "rust")
    assert mod.reselect({"MSTAR_IMAGE_CORE": "auto"}) == dict.fromkeys(names, "rust")
    mixed = mod.reselect({"MSTAR_IMAGE_CORE": "rust", "MSTAR_IMAGE_CORE_CRC16_PARTITION": "python"})
    assert mixed["crc16_partition"] == "python" and mixed["crc32_boot"] == "rust"
    only = mod.reselect({"MSTAR_IMAGE_CORE": "python", "MSTAR_IMAGE_CORE_CRC32_BOOT": "rust"})
    assert only["crc32_boot"] == "rust" and only["crc16_partition"] == "python"
    assert mod.active_cores() == only


@needs_native
@pytest.mark.parametrize(("mod", "names"), FACADES)
def test_both_cores_agree_through_the_facade(mod, names):
    data = bytes(range(256)) * 9 + b"tail"
    results = {}
    for choice in ("python", "rust"):
        mod.reselect({"MSTAR_IMAGE_CORE": choice})
        results[choice] = {n: getattr(mod, n)(data) for n in names} | {n + "+init": getattr(mod, n)(data, 5) for n in names}
    assert results["python"] == results["rust"]


@pytest.mark.parametrize(("mod", "names"), FACADES)
def test_known_values_and_running_state(mod, names):
    for choice in ("python", "rust") if HAVE_NATIVE else ("python",):
        mod.reselect({"MSTAR_IMAGE_CORE": choice})
        assert mod.crc32_boot(b"123456789") == 0x89A1897F
        assert mod.crc16_partition(b"123456789") == 0xFEE8
        assert mod.crc32_boot(b"56789", mod.crc32_boot(b"1234")) == 0x89A1897F
        assert mod.crc16_partition(b"56789", mod.crc16_partition(b"1234")) == 0xFEE8
    if mod is core:
        assert core.sum16(b"123456789") == 0x01DD and core.sum16(b"6789", core.sum16(b"12345")) == 0x01DD


@pytest.mark.parametrize(("mod", "names"), FACADES)
def test_python_core_input_contract(mod, names):
    mod.reselect({"MSTAR_IMAGE_CORE": "python"})
    for name in names:
        f = getattr(mod, name)
        assert f(bytearray(b"abc")) == f(b"abc") == f(memoryview(b"abc"))
        with pytest.raises(ValueError, match="init"):
            f(b"x", -1)
        with pytest.raises(TypeError, match="init"):
            f(b"x", "1")


def test_verifier_keeps_its_own_crc_and_does_not_use_the_facade_or_native_module():
    """verify.py is the independent check: its CRC functions are defined in it, and it imports neither the checksum
    facade nor mstar_native (importing the mstarfw package itself loads the facade, so look at the source)."""
    import ast  # noqa: PLC0415

    from mstarfw.build import verify  # noqa: PLC0415

    tree = ast.parse(Path(verify.__file__).read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
            imported |= {f"{node.module}.{a.name}" for a in node.names}
    assert not {m for m in imported if "mstar_native" in m or m.endswith("core.checksums") or m.endswith("_pychecksums")}
    for name in ("crc32_msb", "crc16_msb", "crc16_bitwise"):
        assert getattr(verify, name).__module__ == verify.__name__
