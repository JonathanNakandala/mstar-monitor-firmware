"""Copy the files `python3 fwtool hdmi` needs into a folder, keeping their places. Source code only.

    python3 fwtool hdmi bundle DEST      # on the Linux computer then: python3 DEST/fwtool hdmi check
    python3 fwtool hdmi bundle --list
"""

from __future__ import annotations

import ast
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HDMI = ("__init__", "cli", "linux_i2c", "ddc_isp", "dump", "recover", "recover_core", "recover_flash", "recover_guard",
        "recover_reuse", "recover_bundle")
FWTOOL = ("__init__", "__main__", "builder", "checksums", "chipcmds", "dell_dump", "firmware", "flash", "flasher",
          "flashcopy", "guard", "health", "holes", "identity", "inputs", "isp", "layout", "loader_emu", "model", "power",
          "private", "readonly", "usb_bridge")
DATA = "mstarfw/src/mstarfw/data"


def _imported(path: Path, source: Path) -> set[str]:
    """The dotted names below `mstarfw` that a file imports, lazy imports included."""
    package = path.relative_to(source).parent.parts if source in path.parents else ()
    out = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level and not package:
                continue  # fwtool's own files are listed above
            start = package[: len(package) - node.level + 1] if node.level else ()
            base = ".".join([*start, *([node.module] if node.module else [])])
            out |= {base, *(f"{base}.{a.name}" for a in node.names)}
    return {name for name in out if name.split(".")[0] == "mstarfw"}


def library(names: list[str], root: Path = ROOT) -> list[str]:
    """The files of mstarfw that these fwtool files need, found by following the imports."""
    source = root / "mstarfw" / "src"
    todo, found = [root / name for name in names], set()
    while todo:
        path = todo.pop()
        for name in _imported(path, source):
            parts = name.split(".")
            for n in range(1, len(parts) + 1):
                for file in (source.joinpath(*parts[:n], "__init__.py"), source.joinpath(*parts[:n]).with_suffix(".py")):
                    if file.is_file() and file not in found:
                        found.add(file)
                        todo.append(file)
    return sorted(str(f.relative_to(root)) for f in found)


def files(root: Path = ROOT) -> list[str]:
    out = [f"fwtool/hdmi/{n}.py" for n in HDMI] + [f"fwtool/{n}.py" for n in FWTOOL]
    out += library(out, root)
    out += [f"{DATA}/layout_policy/dell-up2718q.json"]
    out += sorted(f"{DATA}/profiles/{p.name}" for p in (root / DATA / "profiles").glob("*.json"))
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2 if len(argv) != 1 else 0
    if argv[0] == "--list":
        print("\n".join(files()))
        return 0
    destination = Path(argv[0])
    for name in files():
        (destination / name).parent.mkdir(parents=True, exist_ok=True)
        if (destination / name).exists() and (destination / name).read_bytes() != (ROOT / name).read_bytes():
            print(f"{destination / name} exists and is different: use a new folder")
            return 1
        shutil.copyfile(ROOT / name, destination / name)
    print(f"{len(files())} files copied to {destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
