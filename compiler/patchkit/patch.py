#!/usr/bin/env python3
"""patchkit: from a short description (TOML) and C source to a checked patch of the Dell UP2718Q's program.

    poetry run python -I compiler/patchkit/patch.py --setup                # once, and after a new build of the compiler or emulator
    poetry run python -I compiler/patchkit/patch.py PATCH.toml [--skip-walk] [--skip-vectors] [--skip-flash] [--out DIR]

Emulator only. It compiles with our clang, puts the code into an unused stretch of the program (the "cave"), redirects the functions named
in the description, and compares the patched firmware with the stock one: the same inputs through both versions of each function, and a
walk through nine menus. It writes no flash image and computes no checksum or signature. The format is in README.md.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMPILER = HERE.parent
ROOT = COMPILER.parent
sys.path[:0] = [str(HERE), str(COMPILER)]
import api  # noqa: E402
import flashfit  # noqa: E402
import gen_stock  # noqa: E402
import shapes  # noqa: E402
import source  # noqa: E402
import srclines  # noqa: E402

APP_BASE = 0x203800           # where the program lies in memory
HEAP_WORD, HEAP_BASE, HEAP_END = 0x469CD4, 0x5324F0, 0x800000   # where the heap starts: the word, its stock value, the limit
HEAP_RESERVE = 0x5424F0   # the one value patches may raise it to: what the fail-safe loader reserves
CAVE, CAVE_END = 0x375000, 0x3772B8          # a stretch of zeros that nothing uses
SECTOR = 0x1000
BT_NOP, BN_NOP = bytes([0x80, 0x01]), bytes(3)   # do nothing; 2 and 3 bytes
CRC_WORD_AT = 0x10014          # the stored checksum of the program: its block of flash changes too
WORK = ROOT / ".mstarfw/patchkit"  # git ignores it: the results hold the firmware
DUMP = source.DUMP
# What is read. Only main(), for the emulator, takes Dell's update file when there is no dump. Programs that import this module
# to build something for a monitor (firmware/loader, firmware/menu) keep the full dump.
FIRMWARE = DUMP
KEYS = HERE / "nine-menus.keys"
RUNTIME_LD = HERE / "stock_runtime.ld"
BOARD = "dell-up2718q"
CFLAGS = ["-target", "aeon-unknown-elf", f"-maeon-board={BOARD}", "-ffreestanding", "-fno-builtin", "-fno-unwind-tables",
          "-fno-asynchronous-unwind-tables", "-fno-vectorize", "-fno-slp-vectorize", "-fno-stack-protector", "-fno-pic", "-fdiscard-value-names",
          "-ffunction-sections", "-fdata-sections", "-gline-tables-only", "-fno-jump-tables", "-fno-strict-aliasing", "-Wall", "-Werror=implicit-function-declaration"]


# what setup() copies from the release build of the emulator, and the command that builds it
EMU_EXAMPLES = ("menu_walk", "function_trace", "deflate_opt")
EMU_BUILD = "cargo build --release --locked -p emu-cli --bin emu " + " ".join(f"--example {n}" for n in EMU_EXAMPLES)


NOOP2, NOOP3 = "\tbt.mov r3,r3\n", "\tbn.ori r3,r3,0x0\n"      # no effect, no flag change


class PatchError(Exception):
    pass


def tool(name: str) -> Path:
    """The private copy of a compiler or emulator binary (.mstarfw/patchkit/bin): a rebuild at the same time cannot change it."""
    p = WORK / "bin" / name
    if not p.is_file():
        raise PatchError(f"{p.relative_to(ROOT)} is missing: run patch.py --setup")
    return p


def setup() -> None:
    """Copy the current compiler and emulator binaries (nothing is rebuilt). AEON_LLVM_BIN and EMU_BIN name others than those built here."""
    llvm = Path(os.environ.get("AEON_LLVM_BIN") or ROOT / "toolchain-work/llvm-build/bin").resolve()
    emu = Path(os.environ.get("EMU_BIN") or ROOT / "emulator-rs/target/release/emu").resolve()
    sources = [llvm / n for n in ("clang-23", "lld", "llvm-mc", "llvm-nm", "llvm-objdump")] + [emu] + [
        emu.parent / "examples" / n for n in EMU_EXAMPLES]
    missing = [str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p) for p in sources if not p.is_file()]
    if missing:
        raise PatchError(f"these are not built: {', '.join(missing)}. Compiler: docs/setup.md, or name the folder of a built one in "
                         f"AEON_LLVM_BIN. Emulator, in emulator-rs/: {EMU_BUILD}, or name a built one in EMU_BIN")
    (WORK / "bin").mkdir(parents=True, exist_ok=True)
    for src in sources:
        shutil.copy2(src, WORK / "bin" / src.name)
    shutil.copytree(llvm.parent / "lib/clang", WORK / "lib/clang", dirs_exist_ok=True)


def run(args: list, timeout: int = 3600) -> str:
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, timeout=timeout, cwd=ROOT)
    if r.returncode:
        raise PatchError(f"{Path(str(args[0])).name} failed:\n{(r.stderr or r.stdout).strip()[-2000:]}")
    return r.stdout


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ---- branches of an object ------------------------------------------------------------------------------------------------------
# A branch to a symbol or label always keeps a relocation. One without a relocation has a number as its target, which the
# assembler counts from the start of the section: wherever the linker puts that section, it goes somewhere else.
BRANCH = re.compile(r"\w+\.(?:j|jal|bn?f|b(?:eq|ne|gts|les|gtu|leu)i?)")      # bn.bsl and bn.bsa are not branches
OBJ_INSN = re.compile(r"^\s*([0-9a-f]+):\s+(?:[0-9a-f]{2} )+\s*(\S+)[ \t]*(.*)$")


def unrelocated_branches(dump: str) -> list[str]:
    """The branches of `llvm-objdump -r -d` output that no pc-relative relocation follows."""
    out, pending = [], None
    for line in [*dump.splitlines(), "Disassembly"]:
        m = OBJ_INSN.match(line)
        if m or line.startswith("Disassembly"):
            if pending:
                out.append(pending)
            pending = f"{m[2]} {m[3].strip()} at offset 0x{m[1]}" if m and BRANCH.fullmatch(m[2]) else None
        elif re.match(r"\s*[0-9a-f]+:\s+R_AEON_PCREL", line):
            pending = None
    return out


def check_branches(obj: Path, source: Path) -> None:
    bad = unrelocated_branches(run([tool("llvm-objdump"), "-r", "-d", obj]))
    if bad:
        raise PatchError(f"{source.name}: a branch target is a number, which is taken from the start of the code and not as an address: "
                         f"{'; '.join(bad[:3])}. Name the target: a stock_ name, a label, or `.set name, 0x...`")


# ---- stock knowledge --------------------------------------------------------------------------------------------------------------
def read_dump() -> bytes:
    """The dump without the places flashfit.HOLES names, which are never read and stay 0xFF."""
    if FIRMWARE != DUMP:
        return source.read(FIRMWARE)
    if not DUMP.is_file():
        raise PatchError(f"{DUMP.relative_to(ROOT)} is missing: a full dump of your own Dell UP2718Q (docs/firmware-files.md). Dell's "
                         "update file is not enough here")
    return flashfit.read_dump(DUMP)


def emulator_image() -> Path:
    """The file for the emulator's programs, which want 16 MiB: the dump, or a file of that size made from the update file."""
    if FIRMWARE == DUMP:
        return DUMP
    path, data = WORK / "from-update/flash.bin", read_dump()
    if not path.is_file() or path.read_bytes() != data:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return path


def stock_image() -> Path:
    """The decompressed program. Made once, kept in .mstarfw/; from the update file in a folder of its own, where no build for a
    monitor looks."""
    path = WORK / ("app.bin" if FIRMWARE == DUMP else "from-update/app.bin")
    if not path.is_file():
        app = source.program(FIRMWARE, read_dump())
        try:
            api.check_image(app)
        except api.WrongImageError as e:
            raise PatchError(str(e)) from e
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(app)
    return path


class Stock:
    def __init__(self) -> None:
        self.app_path = stock_image()
        self.app = self.app_path.read_bytes()
        try:
            api.check_image(self.app)
        except api.WrongImageError as e:
            raise PatchError(str(e)) from e
        self.index = {int(r["address"], 16) + gen_stock.SHIFT: r for r in gen_stock.index_rows()}
        with (gen_stock.OUT / "stock_up2718q.tsv").open(newline="") as f:
            self.syms = {r["name"].removeprefix("stock_"): r for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)}
        if any(r.get("image_sha256") != api.image_sha256() for r in self.syms.values()):
            raise PatchError("stock_up2718q.tsv was generated for another image than stock/api.toml names: run gen_stock.py")

    def address(self, ref) -> int:
        if isinstance(ref, int):
            return ref
        row = self.syms.get(ref.removeprefix("stock_"))
        if not row:
            raise PatchError(f"unknown stock name {ref!r} (see patchkit/stock/stock_up2718q.tsv, or give the run-time address)")
        return int(row["address"], 16)

    def containing(self, addr: int) -> tuple[int, int]:
        """(entry, size) of the indexed function around `addr`; refuses functions that are out of scope for patches."""
        starts = [a for a, r in self.index.items() if a <= addr < a + int(r["size"] or 0)]
        if not starts:
            raise PatchError(f"{addr:#x} is not inside an indexed function")
        a = max(starts)
        r = self.index[a]
        if any(gen_stock.BARRED.search(r.get(k) or "") for k in ("name", "subsystem", "detail")):
            raise PatchError(f"the function at {a:#x} is out of scope for patches (security or power-management code)")
        return a, int(r["size"])

    def decode(self, entry: int, size: int) -> list[dict]:
        """The instructions of [entry, entry+size) as the emulator's decoder reads them."""
        txt = run([tool("emu"), "decode", self.app_path, "--offset", hex(entry - APP_BASE), "--pc", hex(entry), "--count", str(size)])
        out = []
        for line in txt.splitlines():
            m = re.match(r"^0x([0-9a-f]+)\s+([0-9a-f]+)\s+(\S+)\s*(.*)$", line)
            if not m or int(m.group(1), 16) >= entry + size:
                continue
            out.append({"addr": int(m.group(1), 16), "len": len(m.group(2)) // 2, "op": m.group(3), "args": m.group(4).strip()})
        return out


def is_pc_relative(op: str) -> bool:
    tail = op.split(".", 1)[-1]
    return tail in ("j", "jal") or (tail.startswith("b") and not tail.startswith("bitrev"))


def branch_target(ins: dict) -> int | None:
    if not is_pc_relative(ins["op"]):
        return None
    last = ins["args"].split(",")[-1]
    return int(last, 16) if re.fullmatch(r"(0x)?[0-9a-f]+", last) else None


def displaced(stock: Stock, entry: int, size: int, at: int, need: int = 4) -> list[dict]:
    """The whole instructions from `at` that cover at least `need` bytes, with no branch of the function landing inside them."""
    code = stock.decode(entry, size)
    i = next((k for k, c in enumerate(code) if c["addr"] == at), None)
    if i is None:
        raise PatchError(f"{at:#x} is not an instruction boundary of the function at {entry:#x}")
    out, n = [], 0
    for c in code[i:]:
        if n >= need:
            break
        out.append(c)
        n += c["len"]
    if n < need:
        raise PatchError(f"fewer than {need} bytes of instructions at {at:#x}")
    return out


def check_landing(stock: Stock, entry: int, size: int, at: int, n: int) -> None:
    for c in stock.decode(entry, size):
        t = branch_target(c)
        lands_inside = t is not None and at < t < at + n
        loops_to_entry = t == at == entry and c["op"].split(".")[-1] != "jal"
        if lands_inside or loops_to_entry:
            raise PatchError(f"the branch at {c['addr']:#x} lands in the displaced bytes {at:#x}..{at + n:#x}; choose another site")


# ---- prototypes and glue ------------------------------------------------------------------------------------------------------------
def prototype(stock: Stock, ref, given: str | None) -> tuple[str, list[tuple[str, str]]]:
    """(return type, [(type, name)]) from `proto = "RET (params)"` in the description or from the stock table."""
    text = given or (stock.syms.get(str(ref).removeprefix("stock_"), {}).get("prototype") or "")
    m = re.fullmatch(r"\s*(.*?)\s*\((.*)\)\s*", text)
    if not m:
        raise PatchError(f"{ref}: no prototype with evidence; give `proto = \"RET (type name, ...)\"` in the description")
    params = []
    raw = m.group(2).strip()
    if raw not in ("", "void"):
        for i, p in enumerate(raw.split(",")):
            pm = re.fullmatch(r"\s*(.*?[\s\*])([A-Za-z_]\w*)\s*", p)
            if pm and pm.group(2) not in gen_stock.TYPES.values():
                params.append((pm.group(1).strip(), pm.group(2)))
            else:
                params.append((p.strip(), f"a{i}"))
    return m.group(1).strip(), params


def glue(name: str, ret: str, params: list, before: str | None, after: str | None) -> str:
    """C wrapper of a `before`/`after` wrap: ours, then the original, then ours again."""
    decl = ", ".join(f"{t} {n}" for t, n in params) or "void"
    args = ", ".join(n for _, n in params)
    lines = [f"{ret} orig_{name}({decl});"]
    if before:
        lines.append(f"void {before}({decl});")
    if after:
        lines.append(f"void {after}({decl});" if ret == "void" else f"{ret} {after}({', '.join([f'{ret} result', *(f'{t} {n}' for t, n in params)])});")
    lines.append(f"{ret} __wrap_{name}({decl}) {{")
    if before:
        lines.append(f"    {before}({args});")
    call = f"orig_{name}({args})"
    if not after:
        lines.append(f"    {'return ' if ret != 'void' else ''}{call};")
    elif ret == "void":
        lines += [f"    {call};", f"    {after}({args});"]
    else:
        lines.append(f"    return {after}({', '.join([call, *(n for _, n in params)])});")
    return "\n".join(lines) + "\n}\n"


def pad(body: bytes, size: int) -> bytes:
    """`body` made `size` bytes long with nops of 2 bytes and, for an odd count, one of 3. A single spare byte becomes 0."""
    n = size - len(body)
    if n < 0:
        raise ValueError(f"{len(body)} bytes do not fit in {size}")
    if n == 1:
        return body + b"\0"
    fill = BN_NOP if n % 2 else b""
    return body + fill + BT_NOP * ((n - len(fill)) // 2)


def encode_bg_j(at: int, target: int) -> bytes:
    """`bg.j target` at address `at`: bits 31..26 = 111001, bits 25..1 the distance in bytes, bit 0 = 1."""
    distance = target - at
    if not -(1 << 24) <= distance < 1 << 24:
        raise PatchError(f"{target:#x} is too far from {at:#x} for a jump")
    return ((0b111001 << 26) | ((distance & 0x1FFFFFF) << 1) | 1).to_bytes(4, "big")


# ---- build --------------------------------------------------------------------------------------------------------------------------
def nm_sizes(obj: Path) -> dict[str, int]:
    txt = run([tool("llvm-nm"), "-S", "--defined-only", obj])
    return {m.group(2): int(m.group(1), 16) for m in re.finditer(r"^[0-9a-f]+ ([0-9a-f]+) [Tt] (\S+)$", txt, re.M)}


def compile_c(src: Path, out: Path, extra: list, include: Path) -> Path:
    obj = out / f"{src.stem}.o"
    if src.suffix == ".ll":  # the runtime: re-optimising its IR turns __umulhisi3 and __muldi3 into calls to themselves
        extra = ["-Xclang", "-disable-llvm-passes", *extra]
    run([tool("clang-23"), *CFLAGS, "-resource-dir", WORK / "lib/clang/23", "-I", gen_stock.OUT, "-I", include, "-Os", *extra, "-c", src, "-o", obj])
    check_branches(obj, src)
    return obj


def check_shapes(sources: list, extra: list, include: Path, hooked: set, every_definition: bool = False) -> None:
    """Refuse calls between our C and stock code whose shape no stock code shows (shapes.py)."""
    units = {}
    for src in sources:
        if src.suffix == ".c":
            text = run([tool("clang-23"), *CFLAGS, "-resource-dir", WORK / "lib/clang/23", "-I", gen_stock.OUT, "-I", include, *extra,
                        "-fsyntax-only", "-Xclang", "-ast-dump=json", src])
            units[src.name] = json.loads(text)
    assembly = "\n".join(s.read_text() for s in sources if s.suffix in (".s", ".S", ".c"))
    if found := shapes.check(units, hooked, assembly, every_definition):
        raise PatchError("calls between this C and the firmware of a kind the firmware never makes (see patchkit/README.md):\n  " + "\n  ".join(found[:12]))


def assemble(text: str, out: Path, stem: str) -> tuple[Path, int]:
    """One stub in its own section; returns (object, section size)."""
    s, obj = out / f"{stem}.s", out / f"{stem}.o"
    s.write_text(f"\t.section .stub.{stem},\"ax\",@progbits\n{text}")
    run([tool("llvm-mc"), "-triple=aeon-unknown-elf", f"-aeon-board={BOARD}", "-filetype=obj", s, "-o", obj])
    check_branches(obj, s)
    dump = run([tool("llvm-objdump"), "-h", obj])
    m = re.search(rf"\.stub\.{stem}\s+([0-9a-f]+)", dump)
    return obj, int(m.group(1), 16)


def emu_text(ins: dict) -> str:
    return re.sub(r"\s+", "", f"{ins['op']}{ins['args']}".lower())


class Build:
    def __init__(self, desc_path: Path, out: Path, stock: Stock) -> None:
        self.dir, self.out, self.stock = desc_path.parent.resolve(), out, stock
        self.desc = tomllib.loads(desc_path.read_text())
        self.name = self.desc.get("name") or desc_path.stem
        self.stubs: list[dict] = []          # {stem, obj, size, sym}
        self.hooks: list[dict] = []          # {addr, n, target symbol, kind, name}
        self.defs: dict[str, int] = {}       # linker symbols for return addresses
        self.targets: dict[int, int] = {}    # patched function entry -> size
        self.rets: dict[int, str] = {}       # patched function entry -> return type ("" unknown)

    def add_stub(self, stem: str, body: str, sym: str | None) -> None:
        obj, size = assemble(body, self.out, stem)
        self.stubs.append({"stem": stem, "obj": obj, "size": size, "sym": sym})

    def function_hook(self, ref, symbol: str, kind: str) -> None:
        """Trampoline at a function entry to `symbol`, and `orig_<name>` = the displaced instructions plus a jump back."""
        entry = self.stock.address(ref)
        a, size = self.stock.containing(entry)
        if a != entry:
            raise PatchError(f"{ref}: {entry:#x} is not a function entry")
        ins = displaced(self.stock, entry, size, entry)
        n = sum(c["len"] for c in ins)
        check_landing(self.stock, entry, size, entry, n)
        name = self.label(ref, entry)
        if any(is_pc_relative(c["op"]) for c in ins):
            body = None                      # the displaced instructions cannot be moved: no orig_ for this function
        else:
            raw = self.stock.app[entry - APP_BASE:entry - APP_BASE + n]
            body = (f"\t.globl orig_{name}\n\t.type orig_{name},@function\norig_{name}:\n\t.byte {', '.join(hex(b) for b in raw)}\n"
                    f"\tbg.j __ret_{entry:x}\n\t.size orig_{name}, .-orig_{name}\n")
        if body:
            self.defs[f"__ret_{entry:x}"] = entry + n
            self.add_stub(f"orig_{name}", body, f"orig_{name}")
        self.hooks.append({"addr": entry, "n": n, "target": symbol, "kind": kind, "name": name})
        self.targets[entry] = size

    def label(self, ref, entry: int) -> str:
        return ref.removeprefix("stock_") if isinstance(ref, str) else f"fn_{entry:x}"

    def site_hook(self, i: int, p: dict) -> None:
        at = p["at"]
        entry, size = self.stock.containing(at)
        code = self.stock.decode(entry, size)
        want = [re.sub(r"\s+", "", x.lower()) for x in re.split(r"[\n;]", p["expect"]) if x.strip()]
        start = next((k for k, c in enumerate(code) if c["addr"] == at), None)
        if start is None:
            raise PatchError(f"{at:#x} is not an instruction boundary")
        old = code[start:start + len(want)]
        if [emu_text(c) for c in old] != want:
            raise PatchError(f"{at:#x}: stock has {[f'{c['op']} {c['args']}' for c in old]}, the description expects {want}")
        n = sum(c["len"] for c in old)
        _, asm_size = assemble(p["asm"].rstrip() + "\n", self.out, f"probe{i}")
        self.targets[entry] = size
        if ret := self.ret_of({"function": self.stock.index[entry]["name"]}):
            self.rets.setdefault(entry, ret)          # so that the vector check compares the result here too
        if asm_size <= n and n - asm_size != 1:      # fits in place (one spare byte cannot be filled with an instruction)
            check_landing(self.stock, entry, size, at, n)
            gap = n - asm_size                        # executed filler: harmless instructions (3 and 2 bytes)
            fill = (NOOP3 if gap % 2 else "") + NOOP2 * ((gap - 3 * (gap % 2)) // 2)
            body, size = assemble(p["asm"].rstrip() + "\n" + fill, self.out, f"inline{i}")
            if size != n:
                raise PatchError(f"{at:#x}: in-place code is {size} bytes, {n} wanted")
            self.hooks.append({"addr": at, "n": n, "inline": body, "kind": "in-place", "name": f"site_{at:x}"})
            return
        if n < 4:
            raise PatchError(f"{at:#x}: replaced instructions are {n} bytes; a jump to the cave needs 4 (include the next instruction in `expect` and repeat it in `asm`)")
        check_landing(self.stock, entry, size, at, n)
        sym = f"site_{at:x}"
        self.defs[f"__ret_{at:x}"] = at + n
        self.add_stub(sym, f"\t.globl {sym}\n\t.type {sym},@function\n{sym}:\n{p['asm'].rstrip()}\n\tbg.j __ret_{at:x}\n\t.size {sym}, .-{sym}\n", sym)
        self.hooks.append({"addr": at, "n": n, "target": sym, "kind": "site", "name": sym})

    def build(self) -> dict:
        d, stock = self.desc, self.stock
        extra = d.get("cflags", [])
        sources = [self.dir / s for s in d.get("sources", [])]
        glue_c = ['#include <stddef.h>', '#include <stdint.h>', ""]
        for r in d.get("replace", []):
            self.function_hook(r["function"], r["with"], "replace")
            self.rets[stock.address(r["function"])] = self.ret_of(r)
        for w in d.get("wrap", []):
            entry = stock.address(w["function"])
            name = self.label(w["function"], entry)
            if w.get("around"):
                if w.get("before") or w.get("after"):
                    raise PatchError("a wrap has either `around` or `before`/`after`")
                self.function_hook(w["function"], w["around"], "wrap-around")
            else:
                if not (w.get("before") or w.get("after")):
                    raise PatchError("a wrap needs `before`, `after` or `around`")
                ret, params = prototype(stock, w["function"], w.get("proto"))
                glue_c.append(glue(name, ret, params, w.get("before"), w.get("after")))
                self.function_hook(w["function"], f"__wrap_{name}", "wrap")
                if not any(s["sym"] == f"orig_{name}" for s in self.stubs):
                    raise PatchError(f"{name}: its first instructions are pc-relative, it cannot be wrapped (use replace)")
            self.rets[entry] = self.ret_of(w)
        for i, p in enumerate(d.get("instructions", [])):
            self.site_hook(i, p)
        if not self.hooks:
            raise PatchError("the description patches nothing")
        if len(glue_c) > 3:
            (self.out / "glue.c").write_text("\n".join(glue_c))
            sources.append(self.out / "glue.c")
        objs = [compile_c(s, self.out, extra, self.dir) for s in sources]
        asm = "\n".join(p["asm"] for p in d.get("instructions", []))
        hooked = {h["target"] for h in self.hooks if h.get("target") and h["kind"] != "site"}
        check_shapes(sources, extra, self.dir, hooked | set(shapes.ASM_CALL.findall(asm)))
        return self.link(objs)

    def ret_of(self, entry: dict) -> str:
        try:
            return prototype(self.stock, entry["function"], entry.get("proto"))[0]
        except PatchError:
            return ""

    def link(self, objs: list[Path]) -> dict:
        lines = [(gen_stock.OUT / "stock_up2718q.ld").read_text(),
                 RUNTIME_LD.read_text(),
                 *(f"{k} = {v:#x};" for k, v in self.defs.items()), "SECTIONS {", f"  . = {CAVE:#x};", "  .text : SUBALIGN(1) {"]
        cur = CAVE
        for s in self.stubs:
            lines.append(f"    KEEP(*{s['obj'].name}(.stub.{s['stem']}))")
            cur += s["size"]
        where = {sym: (o, size) for o in objs for sym, size in nm_sizes(o).items()}
        placed: dict[str, int] = {}
        for h in self.hooks:
            sym = h.get("target")
            if h["kind"] == "site" or "inline" in h:
                continue
            if sym not in where:
                raise PatchError(f"{sym} is not defined (as a global function) by the C sources")
            if sym in placed:
                continue
            lines.append(f"    KEEP(*{where[sym][0].name}(.text.{sym}))")
            placed[sym] = cur
            cur += where[sym][1]
        lines += [*(f"    KEEP(*{o.name}(.text .text.*))" for o in objs), "    *(.text .text.*)", "  }", "  .rodata : ALIGN(4) { *(.rodata .rodata.*) }",
                  "  .data : ALIGN(4) { *(.data .data.*) *(.bss .bss.* COMMON) . = ALIGN(4); BYTE(0) }",
                  "  __cave_end = .;", "  /DISCARD/ : { *(.comment) *(.note.GNU-stack) }", "}"]
        ld, elf, binf = self.out / "cave.ld", self.out / "cave.elf", self.out / "cave.bin"
        ld.write_text("\n".join(lines) + "\n")
        all_objs = [s["obj"] for s in self.stubs] + objs
        for attempt in (0, 1):
            base = [tool("lld"), "-flavor", "gnu", "-m", "aeonelf", "-nostdlib", "-e", "0", "-T", ld, *(["--gc-sections"] if attempt else [])]
            try:
                if all_objs:
                    run([*base, "-o", elf, *all_objs])
                    run([*base, "--oformat=binary", "-o", binf, *all_objs])
                else:
                    binf.write_bytes(b"")
                break
            except PatchError as e:
                if attempt or "undefined symbol: __" not in str(e):
                    raise
                all_objs = [*all_objs, compile_c(COMPILER / "runtime/aeon_rt.ll", self.out, [], self.dir)]
        code = binf.read_bytes() if all_objs else b""
        syms, text_syms = {}, set()
        if all_objs:
            txt = run([tool("llvm-nm"), "--print-size", "--defined-only", elf])
            syms = {m.group(3): (int(m.group(1), 16), int(m.group(2), 16))
                    for m in re.finditer(r"^([0-9a-f]+) ([0-9a-f]+) [TtDdBbRr] (\S+)$", txt, re.M) if CAVE <= int(m.group(1), 16) < CAVE_END}
            text_syms = {m.group(1) for m in re.finditer(r" [Tt] (\S+)$", txt, re.M)}
        for sym, addr in placed.items():
            if syms[sym][0] != addr:
                raise PatchError(f"{sym} landed at {syms[sym][0]:#x}, expected {addr:#x}")
        return {**self.apply(code, syms), "text": text_syms}

    def apply(self, code: bytes, syms: dict) -> dict:
        app = self.stock.app
        coff = CAVE - APP_BASE
        if CAVE + len(code) > CAVE_END:
            raise PatchError(f"cave overflow: {len(code)} bytes, {CAVE_END - CAVE} available")
        if any(app[coff:coff + len(code)]):
            raise PatchError("the cave bytes are not all zero in the stock application")
        new = bytearray(app)
        new[coff:coff + len(code)] = code
        pokes = [{"addr": CAVE, "old": "00" * len(code), "new": code.hex()}] if code else []
        hooks, used = [], []
        for h in self.hooks:
            at, n = h["addr"], h["n"]
            if any(at < b and a < at + n for a, b in used):
                raise PatchError(f"two patches overlap at {at:#x}")
            used.append((at, at + n))
            off = at - APP_BASE
            if "inline" in h:
                raw = self.out / f"{h['name']}.bin"
                (self.out / "inline.ld").write_text("\n".join([(gen_stock.OUT / "stock_up2718q.ld").read_text(),
                                                             f"SECTIONS {{ .text {at:#x} : SUBALIGN(1) {{ *(.stub.*) }} }}", ""]))   # `. = at` rounds up to 4
                run([tool("lld"), "-flavor", "gnu", "-m", "aeonelf", "-nostdlib", "-e", "0", "-T", self.out / "inline.ld", "--oformat=binary", "-o", raw, h["inline"]])
                bytes_new = raw.read_bytes()
                if len(bytes_new) > n and not any(bytes_new[n:]):        # lld pads the flat output; the pad is not code
                    bytes_new = bytes_new[:n]
                if len(bytes_new) != n:
                    raise PatchError(f"{at:#x}: in-place code links to {len(bytes_new)} bytes, {n} wanted")
            else:
                target = syms[h["target"]][0]
                bytes_new = pad(encode_bg_j(at, target), n)
            new[off:off + n] = bytes_new
            hook = {"addr": at, "old": app[off:off + n].hex(), "new": bytes_new.hex()}
            pokes.append(hook)
            hooks.append({**hook, "kind": h["kind"], "name": h["name"], "target": h.get("target")})
        # `reserve_heap = ADDR`: the stock allocator starts at ADDR, so HEAP_BASE..ADDR is ours. A data poke, not a hook.
        if top := self.desc.get("reserve_heap"):
            off, stock_word = HEAP_WORD - APP_BASE, HEAP_BASE.to_bytes(4, "little")
            if top != HEAP_RESERVE:   # one value, so that patches combine and the loader accepts the image
                raise PatchError(f"reserve_heap = {top:#x}: the reservation is {HEAP_RESERVE:#x}, the loader's")
            if app[off:off + 4] != stock_word:
                raise PatchError("the heap break word of this application is not the stock value")
            new[off:off + 4] = top.to_bytes(4, "little")
            pokes.append({"addr": HEAP_WORD, "old": stock_word.hex(), "new": top.to_bytes(4, "little").hex()})
        (self.out / "app.bin").write_bytes(bytes(new))
        (self.out / "cave.bin").write_bytes(code)
        (self.out / "pokes.json").write_text(json.dumps(pokes))
        blob = {"schema": "patchkit.blob/1", "board": BOARD, "app_sha256": sha(app), "patched_app_sha256": sha(bytes(new)),
                "blob": {"addr": CAVE, "file": "cave.bin", "size": len(code), "sha256": sha(code)}, "hooks": hooks, "pokes": "pokes.json"}
        (self.out / "blob.json").write_text(json.dumps(blob, indent=1))
        return {"code": code, "syms": syms, "pokes": pokes, "hooks": hooks, "app": bytes(new)}


# ---- size, flash, stack ----------------------------------------------------------------------------------------------------------
def flash_sectors(new_app: bytes) -> dict:
    """How many 4 KB sectors of the flash image would differ: the application re-encoded into its stock slot (no checksum computed; the
    sector of the stored boot CRC word is counted as differing because that word would have to change)."""
    from mstarfw.codecs import gzip133
    from mstarfw.image.model import FirmwareImage

    cache = WORK / "flash_cache" / f"{sha(new_app)}.json"      # the encoders take minutes
    if cache.is_file():
        return json.loads(cache.read_text())

    stock = read_dump()
    img = FirmwareImage.parse(stock)
    try:  # keeps the stock stream outside a few windows, so only the sectors that must change do
        stream, encoder = flashfit.Fitter(img.app.stream, new_app).fit()[0], "flashfit"
    except flashfit.NoFit:
        stream, encoder = gzip133.compress(new_app, 9), "gzip133 (the stock encoder)"
    if len(stream) > len(img.app.stream):              # zlib: the same stream subset (dynamic blocks, distances up to 32506), seconds
        c = zlib.compressobj(9, zlib.DEFLATED, -15, 8)
        stream, encoder = c.compress(new_app) + c.flush(), "zlib level 9 (the stock encoder output does not fit the slot)"
    if len(stream) > len(img.app.stream):
        stream, encoder = deflate(new_app), "deflate_opt (neither the stock encoder nor zlib fits the slot)"
    if len(stream) > len(img.app.stream):
        raise PatchError(f"the compressed program needs {len(stream)} bytes and its place in flash has {len(img.app.stream)}")
    at = len(img.head)       # the bytes after the stream stay where they are: the loader looks for them there
    flash = stock[:at] + stream.ljust(len(img.app.stream), b"\0") + stock[at + len(img.app.stream):]
    differ = {i // SECTOR for i in range(0, len(stock), SECTOR) if stock[i:i + SECTOR] != flash[i:i + SECTOR]}
    app_stock = stock_image().read_bytes()
    if new_app != app_stock:
        differ.add(CRC_WORD_AT // SECTOR)
    out = {"sectors_differ": len(differ), "sector_bytes": SECTOR, "sectors_in_image": len(stock) // SECTOR, "encoder": encoder,
           "stream_bytes": len(stream), "slot_bytes": len(img.app.stream),
           "decompressed_application_sectors_differ": sum(app_stock[i:i + SECTOR] != new_app[i:i + SECTOR] for i in range(0, len(app_stock), SECTOR))}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out))
    return out


def deflate(data: bytes) -> bytes:
    """The smallest stream our encoder finds (slow), checked with zlib."""
    with tempfile.TemporaryDirectory(dir=WORK) as t:
        src, dst = Path(t) / "in.bin", Path(t) / "out.def"
        src.write_bytes(data)
        run([tool("deflate_opt"), src, dst])
        stream = dst.read_bytes()
    if zlib.decompress(stream, -15) != data:
        raise PatchError("deflate_opt: the stream does not give the program back")
    return stream


def frames(built: dict) -> dict[str, int]:
    """Largest stack adjustment of each cave symbol, read from its instructions."""
    out = {}
    if not built["code"]:
        return out
    tmp = WORK / "cave_decode.bin"
    tmp.write_bytes(built["code"])
    for name, (addr, size) in built["syms"].items():
        if not size or name not in built["text"]:
            continue
        txt = run([tool("emu"), "decode", tmp, "--offset", hex(addr - CAVE), "--pc", hex(addr), "--count", str(size)])
        total = 0
        for line in txt.splitlines():
            m = re.match(r"^0x([0-9a-f]+)\s+[0-9a-f]+\s+b[tng]\.addi\s+r1,(?:r1,)?-(0x[0-9a-f]+|\d+)", line)
            if m and int(m.group(1), 16) < addr + size:
                total = max(total, int(m.group(2), 0))
        out[name] = total
    return out


# ---- register use of the patch ----------------------------------------------------------------------------------------------------
CALLEE_SAVED = range(10, 23)


def written_register(op: str, args: str) -> int | None:
    """The destination register of one decoded instruction, None for stores, branches, jumps and compares."""
    tail = op.split(".", 1)[-1]
    if is_pc_relative(op) or tail in ("jr", "jalr", "sw", "sh", "sb", "nop", "mtspr") or tail.startswith("sf"):
        return None
    m = re.match(r"r(\d+)\b", args)
    return int(m.group(1)) if m else None


def cave_decode(code: bytes, addr: int, size: int) -> list[tuple[str, str]]:
    tmp = WORK / "cave_decode.bin"
    tmp.write_bytes(code)
    txt = run([tool("emu"), "decode", tmp, "--offset", hex(addr - CAVE), "--pc", hex(addr), "--count", str(size)])
    rows = (re.match(r"^0x([0-9a-f]+)\s+[0-9a-f]+\s+(\S+)\s*(.*)$", line) for line in txt.splitlines())
    return [(m.group(2), m.group(3).strip()) for m in rows if m and int(m.group(1), 16) < addr + size]


def register_lint(b: Build, built: dict) -> tuple[list[str], list[str]]:
    """Static, so it also holds for paths no vector runs. A cave function must store every r10..r22 it writes; an instruction
    patch must not write one that the replaced instructions did not (`clobbers = ["r18"]` there if it is dead). Returns
    (problems, notes on other registers newly written by a site)."""
    problems, notes = [], []
    for name, (addr, size) in built["syms"].items():
        if not size or name not in built["text"] or name.startswith(("orig_", "site_")):
            continue
        code = cave_decode(built["code"], addr, size)
        saved = {int(m.group(1)) for op, a in code if op.endswith(".sw") and (m := re.search(r",\s*r(\d+)$", a))}
        lost = sorted({r for op, a in code if (r := written_register(op, a)) in CALLEE_SAVED} - saved)
        problems += [f"{name}: writes r{r} and never saves it" for r in lost]
    for p in b.desc.get("instructions", []):
        at = p["at"]
        entry, size = b.stock.containing(at)
        old = b.stock.decode(entry, size)
        want = len([x for x in re.split(r"[\n;]", p["expect"]) if x.strip()])
        start = next(k for k, c in enumerate(old) if c["addr"] == at)
        before = {written_register(c["op"], c["args"]) for c in old[start:start + want]}
        sym = built["syms"].get(f"site_{at:x}")
        if sym:
            new = cave_decode(built["code"], *sym)[:-1]        # without the jump back
        else:
            hook = next(h for h in built["hooks"] if h["addr"] == at)
            raw = WORK / "cave_decode.bin"
            raw.write_bytes(bytes.fromhex(hook["new"]))
            txt = run([tool("emu"), "decode", raw, "--offset", "0x0", "--pc", hex(at), "--count", str(len(hook["new"]) // 2)])
            new = [(m.group(1), m.group(2)) for m in re.finditer(r"^0x[0-9a-f]+\s+[0-9a-f]+\s+(\S+)[ \t]*(.*)$", txt, re.M)]
        declared = {int(r.removeprefix("r")) for r in p.get("clobbers", [])}
        extra = sorted({r for op, a in new if (r := written_register(op, a)) is not None} - before - declared - {0})
        problems += [f"{at:#x}: the new code writes r{r} (callee-saved), the replaced instructions do not" for r in extra
                     if r in CALLEE_SAVED]
        notes += [f"{at:#x}: r{r}" for r in extra if r not in CALLEE_SAVED]
    return problems, notes


# ---- stock runtime helpers ------------------------------------------------------------------------------------------------------
# What stock_runtime.ld names (libgcc arithmetic, memcpy, memcmp, strlen). The compiler calls these on its own, so the number of
# such calls is no behaviour of its own: whatever a helper does to RAM or registers is still in the trace and compared.
def stock_helpers(stock: Stock, pokes: list[dict]) -> dict[int, str]:
    """{address: name} of the helpers whose bytes the patch leaves alone (a patched one is compared like any other call)."""
    written = [(p["addr"], p["addr"] + len(p["new"]) // 2) for p in pokes]
    out = {}
    for name, hexa in re.findall(r"PROVIDE\((\w+) = (0x[0-9a-f]+)\)", RUNTIME_LD.read_text()):
        a = int(hexa, 16)
        size = int((stock.index.get(a) or {}).get("size") or 0)
        if size and not any(lo < a + size and a < hi for lo, hi in written):
            out[a] = name
    return out


def stack_depth(stock: Stock, addr: int, seen: tuple = ()) -> int:
    """Stack a stock routine can use, read from its instructions and those of the routines it branches to."""
    size = int((stock.index.get(addr) or {}).get("size") or 0)
    if not size or addr in seen:
        return 0
    frame, below = 0, 0
    for c in stock.decode(addr, size):
        if c["op"].endswith(".addi") and (m := re.fullmatch(r"r1,(?:r1,)?-(0x[0-9a-f]+|\d+)", c["args"])):
            frame = max(frame, int(m.group(1), 0))
        target = branch_target(c)
        if target is not None and not addr <= target < addr + size:
            below = max(below, stack_depth(stock, target, (*seen, addr)))
    return frame + below


# ---- vectors -------------------------------------------------------------------------------------------------------------------------
def load_check(desc: dict, directory: Path):
    rel = desc.get("check", {}).get("script")
    if not rel:
        return None
    spec = importlib.util.spec_from_file_location("patch_check", directory / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def census(entries: list[int]) -> dict:
    lst = WORK / "entries.json"
    lst.write_text(json.dumps(entries))
    return json.loads(run([tool("function_trace"), "census", emulator_image(), KEYS, lst]).splitlines()[-1])


def corners(proto: str) -> list[list[int]]:
    """Powers of two, their predecessors and 3 << k in every scalar argument: the random values seldom hit a range of high bits."""
    nargs = 0 if proto.endswith("(void)") else min(proto.count(",") + 1, 6)
    values = sorted({v & 0xFFFFFFFF for k in range(32) for v in (1 << k, (1 << k) - 1, 3 << k)})
    return [[v if i == pos else 0 for i in range(nargs)] for pos in range(nargs) for v in values]


def vectors_of(b: Build, check) -> list[dict]:
    """`{name, entry, args, mem}`: from the description, from its check script, and from the arguments the key walk passes."""
    out = []
    for i, v in enumerate(b.desc.get("vector", [])):
        out.append({"name": f"desc#{i}", "entry": b.stock.address(v["function"]), "args": v.get("args", []),
                    "mem": [{"addr": m["addr"], "hex": m["hex"]} for m in v.get("mem", [])]})
    if check and hasattr(check, "vectors"):
        out += check.vectors()
    missing = sorted(set(b.targets) - {v["entry"] for v in out})
    if missing:
        seen = census(missing)
        r = random.Random(int(sha(b.name.encode())[:8], 16))
        for entry in missing:
            tuples = seen.get(str(entry), {}).get("args", [])
            row = b.stock.index[entry]["name"]
            proto = b.stock.syms.get(row, {}).get("prototype", "")
            scalar = bool(proto) and "*" not in proto
            if scalar:
                nargs = 0 if proto.endswith("(void)") else proto.count(",") + 1
                tuples = tuples + [[r.choice([0, 1, 0xFF, 0x100, 0xFFFF, r.getrandbits(8), r.getrandbits(32)]) for _ in range(min(nargs, 6))] for _ in range(24 if nargs else 1)]
            out += [{"name": f"{row}#{k}", "entry": entry, "args": t, "mem": []} for k, t in enumerate(tuples)]
    # Same behaviour wanted and no script that pairs its cases with the vectors by position: add corner values.
    if check is None and b.desc.get("check", {}).get("behaviour", "same") == "same":
        for entry in sorted(b.targets):
            row = b.stock.index[entry]["name"]
            proto = b.stock.syms.get(row, {}).get("prototype", "")
            if proto and "*" not in proto:
                out += [{"name": f"{row}#corner{k}", "entry": entry, "args": t, "mem": []} for k, t in enumerate(corners(proto))]
    return out


def trace(image_vectors: list, tag: str, out: Path) -> list[dict]:
    p = out / f"vectors_{tag}.json"
    p.write_text(json.dumps(image_vectors))
    return [json.loads(line) for line in run([tool("function_trace"), "run", emulator_image(), p]).splitlines()]


def check_vectors(b: Build, built: dict, check) -> dict:
    vecs = vectors_of(b, check)
    covered = {v["entry"] for v in vecs}
    uncovered = [f"{a:#x}" for a in b.targets if a not in covered]
    if not vecs:
        return {"status": "not checked", "reason": "no vectors: the walk never calls the patched function; add [[vector]] or a check script"}
    sizes = b.targets
    cave = [CAVE, CAVE + len(built["code"])]
    ours = [cave, [HEAP_BASE, b.desc.get("reserve_heap", HEAP_BASE)]]   # our code and the heap we reserve
    # not the heap word: vectors run on a booted machine, where it is the current break and nothing allocates
    pokes = [{"addr": p["addr"], "old": p["old"], "hex": p["new"]} for p in built["pokes"] if p["addr"] != HEAP_WORD]

    helpers = stock_helpers(b.stock, built["pokes"])
    # memcpy writes r5 bytes at r3: allowed where that buffer lies inside the calling function's frame
    writes = {str(a): {"writes": [0, 2]} for a, name in helpers.items() if name == "memcpy"}
    depths: dict[int, int] = {}

    def full(v: dict, patched: bool) -> dict:
        rng = [[v["entry"], v["entry"] + sizes[v["entry"]]]] + ([cave] if patched and built["code"] else [])
        return {**v, "ranges": rng, "pokes": pokes if patched else [], "callees": writes}

    stock = trace([full(v, False) for v in vecs], "stock", b.out)
    new = trace([full(v, True) for v in vecs], "patched", b.out)
    expect = b.desc.get("check", {}).get("behaviour", "same")

    def kinds(row: dict) -> dict:
        ev = [e for e in row["events"] if not (e[0] in ("W", "R") and any(lo <= e[1] < hi for lo, hi in ours))]
        return {"register accesses": [e for e in ev if e[0] in ("MR", "MW")], "RAM stores": [e for e in ev if e[0] == "W"],
                "calls out": [e for e in ev if e[0] in ("C", "C?") and e[1] not in helpers]}

    abi, stack, differ, broken, faults = [], [], [], [], 0
    # The stack may grow by the frames the patch declares (and a little); more means r1 is not put back somewhere.
    allowance = sum(frames(built).values()) + 64
    result_may_differ = b.desc.get("check", {}).get("result") == "differs"
    for v, x, y in zip(vecs, stock, new):
        abi += [f"{v['name']}: {a}" for a in y["abi"] if a not in x["abi"]]
        old_kinds = {s["kind"] for s in x["stack"]}
        stack += [f"{v['name']}: {s['kind']} at {s['pc']:#x}" for s in y["stack"] if s["kind"] not in old_kinds]
        a, c = kinds(x), kinds(y)
        bad = [k for k in a if a[k] != c[k]]
        if b.rets.get(v["entry"]) not in ("void", "") and v["entry"] in b.rets and x["r3"] != y["r3"]:
            bad.append("result")
            if not (result_may_differ or x["fault"] or y["fault"]):
                broken.append(f"{v['name']}: result {x['r3']:#x} -> {y['r3']:#x} (`[check] result = \"differs\"` if meant)")
        if y["fault"] and not x["fault"] and not (v.get("may_not_return") and y["fault"].startswith("no return")):
            broken.append(f"{v['name']}: fault only with the patch ({y['fault']})")
        called = {e[1] for e in y["events"] if e[0] in ("C", "C?") and e[1] in helpers}
        for h in called - depths.keys():
            depths[h] = stack_depth(b.stock, h)
        allowed = allowance + max((depths[h] for h in called), default=0)     # one helper runs at a time
        if y["highwater"] - x["highwater"] > allowed:
            broken.append(f"{v['name']}: stack {y['highwater']} bytes deep, stock {x['highwater']}, patch frames allow {allowed} more")
        if bool(x["fault"]) != bool(y["fault"]):
            bad.append(f"fault (stock {x['fault']}, patched {y['fault']})")
        if bad:
            differ.append(f"{v['name']}: {', '.join(bad)}")
        faults += bool(x["fault"] and y["fault"])
    problems = list(broken)
    if expect == "same":
        problems += differ
    if check and hasattr(check, "judge"):
        problems += check.judge(vecs, stock, new)
    lint, notes = register_lint(b, built)
    problems = lint + problems
    n = len(vecs)
    ok = not (abi or stack or problems or uncovered) and faults < n
    return {"status": "pass" if ok else "FAIL", "vectors": n, "faulted_in_both": faults, "expected_behaviour": expect, "vectors_differing": len(differ),
            "abi_violations": abi[:5], "stack_violations": stack[:5], "problems": problems[:5], "functions_without_vectors": uncovered,
            "site_registers_newly_written": notes,
            "stack_highwater_stock": max(x["highwater"] for x in stock), "stack_highwater_patched": max(y["highwater"] for y in new),
            "instructions_stock": sum(x["steps"] for x in stock), "instructions_patched": sum(y["steps"] for y in new),
            "instructions_per_vector_change": round((sum(y["steps"] for y in new) - sum(x["steps"] for x in stock)) / n, 1)}


# ---- walk ----------------------------------------------------------------------------------------------------------------------------
def walk(b: Build, built: dict) -> dict:
    if not KEYS.is_file():
        return {"status": "not checked", "reason": f"{KEYS.relative_to(ROOT)} is absent"}
    priv = b.out  # everything stays in .mstarfw/
    stock_funcs = [{"name": f"fn_{a:x}", "addr": a, "size": s} for a, s in b.targets.items()]
    cave_funcs = [{"name": "cave", "addr": CAVE, "size": len(built["code"])}] if built["code"] else []
    sites = [{"name": f"hook_{h['addr']:x}", "addr": h["addr"], "size": 1} for h in built["hooks"]]
    # The OSD log hooks some entries itself and refuses a second hook there: count those functions from their second byte on
    # (no instruction starts there) and leave out their site counters; the cave count then says whether the patch ran.
    osd_map = json.loads((ROOT / "emulator-rs/crates/emu-osd/data/dell-up2718q.json").read_text())
    taken = {int(v["pc"], 16) for v in osd_map.values() if isinstance(v, dict) and "pc" in v}
    stock_funcs = [{**f, "addr": f["addr"] + 1, "size": f["size"] - 1} if f["addr"] in taken else f for f in stock_funcs]
    sites = [s for s in sites if s["addr"] not in taken]
    res = {}
    for tag, funcs, pokes in (("stock", stock_funcs + sites, None), ("patched", stock_funcs + sites + cave_funcs, b.out / "pokes.json")):
        fj, log, rend = b.out / f"funcs_{tag}.json", priv / f"{tag}_osd.json", priv / f"{tag}_render"
        fj.write_text(json.dumps(funcs))
        txt = run([tool("menu_walk"), emulator_image(), KEYS, "--funcs", fj, "--osd-log", log, *(["--pokes", pokes] if pokes else [])])
        (b.out / f"walk_{tag}.txt").write_text(txt)
        out = run([tool("emu"), "osd", "render", emulator_image(), "--log", log, "--out", rend, "--osd-frames"])
        res[tag] = {"marks": [line for line in txt.splitlines() if line.startswith("mark ")],
                    "digests": [line.split()[-1] for line in out.splitlines() if "sha256" in line],
                    "pictures": {p.name: sha(p.read_bytes()) for p in sorted(rend.iterdir()) if p.is_file()},
                    "counts": json.loads(next(line for line in txt.splitlines() if line.startswith("counts "))[7:])}
    a, c = res["stock"], res["patched"]

    def menu(lines: list) -> list:
        return [line.split(":", 1)[0] + " " + " ".join(p for p in line.split() if p.split("=")[0] in ("key", "ui", "menu", "page", "focus")) for line in lines]

    same = {"marks": menu(a["marks"]) == menu(c["marks"]), "osd_digests": a["digests"] == c["digests"], "pictures": a["pictures"] == c["pictures"]}
    insn = lambda r: sum(v["instructions"] for k, v in r["counts"].items() if not k.startswith("hook_"))  # noqa: E731
    calls = sum(v["calls"] for k, v in c["counts"].items() if k.startswith("hook_"))
    cave_insns = c["counts"].get("cave", {}).get("instructions", 0)
    want_same = b.desc.get("check", {}).get("walk", "same") == "same"
    ok = bool(a["marks"]) and (all(same.values()) or not want_same)
    return {"status": "pass" if ok else "FAIL", "marks": len(a["marks"]), "osd_digests": len(a["digests"]), "picture_files": len(a["pictures"]), "equal": same,
            "patched_site_executions": calls, "cave_instructions": cave_insns, "patched_code_reached": calls > 0 or cave_insns > 0,
            "instructions_in_patched_code_stock": insn(a), "instructions_in_patched_code_patched": insn(c)}


def cave_base(desc: dict) -> int:
    """`cave = 0x376000` in a description links its code there, to stay clear of another patch's bytes."""
    base = desc.get("cave", CAVE)
    if not 0x375000 <= base < CAVE_END:
        raise PatchError(f"cave = {base:#x} is outside the zero stretch 0x375000..{CAVE_END:#x}")
    return base


def source_lines(out: Path, report: dict) -> dict:
    """The report with C file and line after each address of our code (srclines.py)."""
    if not (out / "cave.elf").is_file():
        return report
    lines = srclines.Lines()
    lines.add_elf(out / "cave.elf", WORK / "bin")
    return lines.annotate_values(report)


def main(argv: list[str]) -> int:
    global FIRMWARE
    before = FIRMWARE
    try:
        return check_patch(argv)
    finally:
        FIRMWARE = before


def check_patch(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("description", type=Path, nargs="?")
    p.add_argument("--out", type=Path)
    p.add_argument("--skip-walk", action="store_true")
    p.add_argument("--skip-vectors", action="store_true")
    p.add_argument("--skip-flash", action="store_true", help="no flash sector count (re-encoding the application takes minutes)")
    p.add_argument("--setup", action="store_true", help="copy the current compiler and emulator programs into .mstarfw/patchkit")
    a = p.parse_args(argv)
    if not a.setup and not a.description:
        p.error("a patch description is needed")
    try:
        global FIRMWARE
        FIRMWARE = source.find()
        stock_image()           # does the file fit? Before anything asks for a compiler, which takes long to build
        if a.setup:
            setup()
            if not a.description:
                return 0
        name = tomllib.loads(a.description.read_text()).get("name") or a.description.stem
        out = (a.out or WORK / "out" / name).resolve()
        if ROOT / ".mstarfw" not in out.parents:
            raise PatchError("--out must be inside .mstarfw/, which git ignores: the results hold the firmware")
        out.mkdir(parents=True, exist_ok=True)
        global CAVE
        CAVE = cave_base(tomllib.loads(a.description.read_text()))
        stock = Stock()
        b = Build(a.description, out, stock)
        built = b.build()
        check = load_check(b.desc, b.dir)
        report = {"name": b.name, "description": b.desc.get("description", ""),
                  "size": {"cave_bytes": len(built["code"]), "cave_free": CAVE_END - CAVE - len(built["code"]),
                           "bytes_changed_in_application": sum(x != y for x, y in zip(stock.app, built["app"])),
                           "cave_symbols": {k: v[1] for k, v in built["syms"].items() if v[1]}},
                  "hooks": [{"at": hex(h["addr"]), "kind": h["kind"], "bytes": len(h["new"]) // 2} for h in built["hooks"]],
                  "stack_frames": frames(built),
                  "flash": "skipped" if a.skip_flash else flash_sectors(built["app"]),
                  "vectors": {"status": "skipped"} if a.skip_vectors else check_vectors(b, built, check),
                  "walk": {"status": "skipped"} if a.skip_walk else walk(b, built)}
        report.update(source_lines(out, {k: report[k] for k in ("vectors", "walk")}))
        statuses = [report["vectors"]["status"], report["walk"]["status"]]
        report["result"] = "FAIL" if "FAIL" in statuses else "pass" if statuses == ["pass", "pass"] else "incomplete"
        (out / "report.json").write_text(json.dumps(report, indent=1))
        print(json.dumps(report, indent=1))
        if report["walk"].get("patched_code_reached") is False:
            print("\nnote: the menu walk never runs the patched code; its result only shows the patch does not disturb the menus")
        print(f"\n{report['result']}: blob and hooks in {out.relative_to(ROOT)}/blob.json")
        return {"pass": 0, "incomplete": 3, "FAIL": 1}[report["result"]]
    except (PatchError, source.SourceError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
