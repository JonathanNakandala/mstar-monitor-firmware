#!/usr/bin/env python3
"""Compile and link free-standing C (or assembly) for a fixed address against the stock names, refusing any other firmware image.

    poetry run python -I compiler/patchkit/link.py --base 0x534000 --out .mstarfw/link/mod mod.c [...]
    ... --image APP.bin     # the decompressed application the module will run in (default: the local one)

For loader modules and other code that is not a trampoline patch (patch.py does those). Sources include "stock_up2718q.h". The image
is compared with the fingerprint in stock/api.toml before anything is compiled. Entry code goes first when it is in `.text.entry`.
Emulator and offline use only; needs the tool copies of `patch.py --setup`.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import api  # noqa: E402
import patch  # noqa: E402


def link(sources: list[Path], base: int, out: Path, image: Path | None = None) -> dict:
    """`{"bin": bytes, "symbols": {name: address}, "image_sha256": str}`; raises api.WrongImageError before compiling."""
    sha = api.check_image((image or patch.stock_image()).read_bytes())
    out.mkdir(parents=True, exist_ok=True)
    objs = []
    for src in sources:
        if src.suffix == ".s":
            obj = out / f"{src.stem}.o"
            patch.run([patch.tool("llvm-mc"), "-triple=aeon-unknown-elf", f"-aeon-board={patch.BOARD}", "-filetype=obj", src, "-o", obj])
            patch.check_branches(obj, src)
        else:
            obj = patch.compile_c(src, out, [], src.parent)
        objs.append(obj)
    patch.check_shapes(sources, [], sources[0].parent, set(), every_definition=True)
    script = out / "link.ld"
    script.write_text("\n".join([(patch.gen_stock.OUT / "stock_up2718q.ld").read_text(), patch.RUNTIME_LD.read_text(),
                                 "SECTIONS {", f"  .text {base:#x} : SUBALIGN(1) {{ *(.text.entry) *(.text .text.*) }}",
                                 "  .data ALIGN(16) : { *(.rodata .rodata.*) *(.data .data.*) *(.bss .bss.* COMMON) }",
                                 "  /DISCARD/ : { *(.comment) *(.note.GNU-stack) }", "}", ""]))
    elf, binf = out / "module.elf", out / "module.bin"
    command = [patch.tool("lld"), "-flavor", "gnu", "-m", "aeonelf", "-nostdlib", "-e", "0", "-T", script]
    for attempt in (0, 1):
        try:
            patch.run([*command, "-o", elf, *objs])
            break
        except patch.PatchError as e:
            if attempt or "undefined symbol: __" not in str(e):
                raise
            objs.append(patch.compile_c(patch.COMPILER / "runtime/aeon_rt.ll", out, [], out))
    patch.run([*command, "--oformat=binary", "-o", binf, *objs])
    text = patch.run([patch.tool("llvm-nm"), "--defined-only", elf])
    symbols = {m.group(2): int(m.group(1), 16) for m in re.finditer(r"^([0-9a-f]+) [A-Za-z] (\S+)$", text, re.M)}
    return {"bin": binf.read_bytes(), "symbols": symbols, "image_sha256": sha}


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("sources", nargs="+", type=Path)
    p.add_argument("--base", type=lambda x: int(x, 0), required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--image", type=Path)
    a = p.parse_args(argv)
    try:
        built = link([s.resolve() for s in a.sources], a.base, a.out.resolve(), a.image)
    except (api.WrongImageError, patch.PatchError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"{len(built['bin'])} bytes at {a.base:#x} -> {a.out / 'module.bin'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
