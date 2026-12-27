"""The hand-written stubs of `mstar_native` match the compiled module: same public names, same parameter names and
defaults, no extras on either side. Stubs are `_core.pyi` (the module) and `__init__.pyi` (the package re-exports);
both are kept because `__init__.py` re-exports from `_core` and a type checker reads the `.pyi` that sits next to it."""

import ast
import inspect
from pathlib import Path

import pytest

native = pytest.importorskip("mstar_native", reason="mstar_native not built (see mstar-py/README.md)")
from mstar_native import _core  # noqa: E402

PKG = Path(native.__file__).parent


def stub_functions(path: Path) -> dict[str, list[tuple[str, str | None]]]:
    tree = ast.parse(path.read_text())
    out = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            args = node.args
            defaults = [None] * (len(args.args) - len(args.defaults)) + [ast.unparse(d) for d in args.defaults]
            out[node.name] = [(a.arg, d) for a, d in zip(args.args, defaults, strict=True)]
    return out


def compiled_functions(module) -> dict[str, list[tuple[str, str | None]]]:
    out = {}
    for name, obj in vars(module).items():
        if callable(obj) and not isinstance(obj, type) and (not name.startswith("_") or name == "_selftest_panic"):
            sig = inspect.signature(obj)
            out[name] = [(p.name, None if p.default is p.empty else repr(p.default)) for p in sig.parameters.values()]
    return out


def test_package_files_exist():
    for name in ("__init__.py", "__init__.pyi", "_core.pyi", "py.typed"):
        assert (PKG / name).is_file(), name


def test_core_stub_matches_compiled_module():
    assert stub_functions(PKG / "_core.pyi") == compiled_functions(_core)


def test_core_stub_declares_version():
    tree = ast.parse((PKG / "_core.pyi").read_text())
    assert any(isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "__version__" for n in tree.body)
    assert isinstance(_core.__version__, str)


def test_init_stub_reexports_exactly_the_package_all():
    tree = ast.parse((PKG / "__init__.pyi").read_text())
    exported = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "mstar_native._core":
            exported |= {a.asname or a.name for a in node.names}
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "__all__":
            declared = set(ast.literal_eval(node.value))
    assert declared == set(native.__all__) == exported
    for name in declared:
        assert hasattr(native, name), name


def test_checksum_stub_signatures_use_buffer_and_int():
    tree = ast.parse((PKG / "_core.pyi").read_text())
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in ("sum16", "crc32_boot", "crc16_partition"):
            assert ast.unparse(node.args.args[0].annotation) == "Buffer"
            assert ast.unparse(node.args.args[1].annotation) == "int"
            assert ast.unparse(node.returns) == "int"
