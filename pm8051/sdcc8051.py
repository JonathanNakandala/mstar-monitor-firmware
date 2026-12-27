"""Compile and link 8051 C with SDCC. As a command:

    poetry run python pm8051/sdcc8051.py program.c -o out/program              a whole program
    poetry run python pm8051/sdcc8051.py part.c --code 0xC000 -o out/part      code to put beside another program

It writes OUT.bin (the bytes, from the first used address), OUT.map and the listings, and prints where everything went.
"""

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# Where our variables go. In the Dell's program these addresses are outside everything the code was seen to use.
XRAM, XRAM_SIZE = 0x7F00, 0x80


class BuildError(RuntimeError):
    pass


@dataclass(frozen=True)
class Build:
    base: int  # address of the first byte
    code: bytes
    symbols: dict[str, int]  # C name with a leading underscore -> address
    functions: dict[str, int]  # the same, only what lies in the code
    areas: dict[str, int]  # linker area -> size


def tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise BuildError(f"{name} is not installed. macOS: brew install sdcc. Debian or Ubuntu: sudo apt install sdcc")
    return path


def _run(command: list[str], folder: Path) -> None:
    done = subprocess.run(command, cwd=folder, capture_output=True, text=True)
    if done.returncode:
        raise BuildError(f"{' '.join(command)}\n{done.stdout}{done.stderr}")
    if done.stderr.strip():  # the compiler's warnings
        print(done.stderr.strip(), file=sys.stderr)


def read_ihx(text: str) -> dict[int, int]:
    """Intel hex to address -> byte. Checks each line's own checksum."""
    memory = {}
    for line in text.split():
        raw = bytes.fromhex(line.removeprefix(":"))
        if sum(raw) & 0xFF:
            raise BuildError(f"damaged hex line {line}")
        if raw[3] == 0:
            memory.update(enumerate(raw[4 : 4 + raw[0]], raw[1] << 8 | raw[2]))
    return memory


def read_map(text: str) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
    """(every symbol, those in the code, size of each area) from the linker's map."""
    found = re.findall(r"^\s*([A-Z]:)?\s*([0-9A-F]{8})\s+(_\w+)", text, re.M)
    symbols = {name: int(address, 16) for _, address, name in found}
    functions = {name: int(address, 16) for space, address, name in found if space == "C:"}
    areas = {m[1]: int(m[2], 16) for m in re.finditer(r"^(\w+)\s+[0-9A-F]{8}\s+([0-9A-F]{8}) =", text, re.M)}
    return symbols, functions, areas


def build(sources: list[Path], out: Path, *, code: int = 0, xram: int = XRAM, xram_size: int = XRAM_SIZE,
          whole_program: bool = True) -> Build:
    """`out` is a path without an ending. The files made beside it are overwritten."""
    out = Path(out).resolve()
    folder = out.parent / f"{out.name}-build"
    folder.mkdir(parents=True, exist_ok=True)
    objects = []
    for source in (Path(s).resolve() for s in sources):
        made = folder / f"{source.stem}.rel"
        if source.suffix == ".asm":
            shutil.copy(source, folder / source.name)
            _run([tool("sdas8051"), "-plosgff", source.name], folder)
        else:
            # --model-large: arguments and variables in xdata, because the internal memory is full
            _run([tool("sdcc"), "-mmcs51", "--model-large", "--opt-code-size", "-c", str(source), "-o", str(made)],
                 folder)
        objects.append(made.name)
    if all(Path(s).suffix == ".asm" for s in sources):  # places itself, and has none of the areas that C code brings
        _run([tool("sdld"), "-muwx", "-i", "linked", *objects], folder)
    else:
        _run([tool("sdcc"), "-mmcs51", "--model-large", "--code-loc", hex(code), "--xram-loc", hex(xram), "--xram-size",
              hex(xram_size), *objects, "-o", "linked.ihx"], folder)
    memory = read_ihx((folder / "linked.ihx").read_text())
    if not memory:
        raise BuildError("nothing was linked")
    symbols, functions, areas = read_map((folder / "linked.map").read_text())
    start_up = {a: areas[a] for a in ("GSINIT", "XINIT") if areas.get(a)}
    if start_up and not whole_program:
        raise BuildError(f"this code has variables with a starting value ({start_up}). Nothing would set them: the program it "
                         "is put into does not run SDCC's start-up code. Set them in a function instead")
    # areas in the internal memory; 8 bytes of DSEG are R0 to R7
    internal = {a: n for a in ("DSEG", "OSEG", "ISEG", "BSEG") if (n := areas.get(a, 0) - (8 if a == "DSEG" else 0)) > 0}
    if internal and not whole_program:
        raise BuildError(f"this code keeps variables in the internal memory ({internal}), which the other program already uses. "
                         "Do not use __data, __idata or __bit variables here")
    base = min(memory)
    data = bytes(memory.get(a, 0xFF) for a in range(base, max(memory) + 1))
    out.with_suffix(".bin").write_bytes(data)
    shutil.copy(folder / "linked.map", out.with_suffix(".map"))
    return Build(base, data, symbols, functions, areas)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sources", nargs="+", type=Path)
    p.add_argument("-o", "--out", type=Path, required=True, help="output path without an ending")
    p.add_argument("--code", type=lambda s: int(s, 0), help="code address. Without it: a whole program, from 0")
    p.add_argument("--xram", type=lambda s: int(s, 0), default=XRAM, help="address of the variables")
    a = p.parse_args()
    try:
        made = build(a.sources, a.out, code=a.code or 0, xram=a.xram, whole_program=a.code is None)
    except BuildError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"{len(made.code)} bytes from {made.base:#06x}: {a.out.with_suffix('.bin')}")
    for name, address in sorted(made.functions.items(), key=lambda s: s[1]):
        print(f"  {address:04X}  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
