"""Make fwtool's own write logic usable with the system python3: standard library only.

`fwtool.flasher` and `fwtool.builder` import pydantic, which a plain Linux python3 lacks. The
functions recovery needs do not use it, so they are compiled out of those source files as they are.
Nothing is copied: a change there changes this tool. `structlog` gets a small stand-in when it is
missing.
"""

from __future__ import annotations

import __future__
import ast
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _path in (ROOT / "mstarfw" / "src", ROOT):
    if str(_path) not in sys.path:
        sys.path.append(str(_path))


class PrintLog:
    """The part of a structlog logger that fwtool uses."""

    sink = staticmethod(lambda text: print(text, flush=True))

    def _line(self, event: str, **fields) -> None:
        shown = " ".join(
            f"{k}={v:#x}" if k in ("address", "sector") and isinstance(v, int) else f"{k}={v}"
            for k, v in fields.items()
        )
        self.sink(f"  {event} {shown}".rstrip())

    info = warning = error = _line


try:
    import structlog  # noqa: F401
except ImportError:
    _stand_in = types.ModuleType("structlog")
    _stand_in.get_logger = lambda *_a: PrintLog()
    _stand_in.stdlib = types.SimpleNamespace(get_logger=_stand_in.get_logger)
    sys.modules["structlog"] = _stand_in


def lift(source: str, names: tuple[str, ...], namespace: dict) -> list:
    """The functions `names` of `source` ("name" or "Class.name"), compiled in `namespace`."""
    path = ROOT / source
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            found[node.name] = node
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef):
                    found[f"{node.name}.{item.name}"] = item
    out = []
    for name in names:
        if name not in found:
            raise ImportError(f"{source} no longer has {name}: recovery must be updated with it")
        module = ast.Module(body=[found[name]], type_ignores=[])
        code = compile(module, str(path), "exec", flags=__future__.annotations.compiler_flag,
                       dont_inherit=True)
        scope: dict = {}
        exec(code, namespace, scope)  # noqa: S102  (our own source file)
        namespace[found[name].name] = out_item = scope[found[name].name]
        out.append(out_item)
    return out
