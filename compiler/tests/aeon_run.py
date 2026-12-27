"""Helpers of the tests that run compiled code: compile LLVM IR with llc, link it with the runtime (compiler/runtime/aeon_rt.ll) and run
it in `emu bare`.

A test calls the function under test once per vector and compares the results with a model in Python, so a pass means equal
behaviour on those vectors. Programs with a `_start` of their own write results to the console port instead.

The compiler is taken from AEON_LLVM_BIN or toolchain-work/llvm-build/bin, the emulator from EMU_BIN or the newest build of it.
"""
import glob
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RUNTIME = HERE.parent / "runtime"
RUNTIME_LL = RUNTIME / "aeon_rt.ll"
BOARD = "dell-up2718q"
EXIT_PORT, CONSOLE_PORT = 0xA0FF0004, 0xA0FF0000
BIN = Path(os.environ.get("AEON_LLVM_BIN") or ROOT / "toolchain-work/llvm-build/bin")
FORMS = BIN.parents[1] / "aeon-llvm-gen/AeonGenForms.json"  # what `llvm_build.py` generated for this compiler


def tool(name: str) -> Path | None:
    return BIN / name if (BIN / name).exists() else None


CLANG, LLC, LLD, NM = tool("clang"), tool("llc"), tool("ld.lld"), tool("llvm-nm")


def _emu():
    env = os.environ.get("EMU_BIN")
    cands = [env] if env else sorted(glob.glob(str(ROOT / "emulator-rs/target*/*/emu")), key=os.path.getmtime, reverse=True)
    for c in cands:
        r = subprocess.run([c, "bare", "--help"], capture_output=True, text=True)
        if r.returncode == 0:
            return Path(c)
    return None


EMU = _emu()
needs_all = pytest.mark.skipif(not (LLC and LLD and EMU), reason="the compiler (compiler/llvm_build.py) or the emulator is not built")


LD_SCRIPT = """ENTRY(_start)
SECTIONS {
  . = 0x534000;
  .text : { *(.text .text.*) }
  .rodata : { *(.rodata .rodata.*) }
  .data : { *(.data .data.*) }
  .bss : { *(.bss .bss.* COMMON) }
  /DISCARD/ : { *(.note.GNU-stack) *(.comment) }
}
"""


M32, M64 = 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF


def compile_obj(tmp: Path, ll: Path | str, name: str) -> Path:
    src = tmp / f"{name}.ll"
    if not isinstance(ll, Path):
        src.write_text(ll)
    else:
        src = ll
    out = tmp / f"{name}.o"
    subprocess.run([LLC, "-mtriple=aeon-unknown-elf", f"-aeon-board={BOARD}", "-filetype=obj", str(src), "-o", str(out)], check=True,
                   capture_output=True, text=True)
    return out


def link_run(tmp: Path, objs: list[Path], max_insns: int = 20_000_000) -> dict:
    (tmp / "p.ld").write_text(LD_SCRIPT)
    subprocess.run([LLD, "-flavor", "gnu", "-m", "aeonelf", "-nostdlib", "-T", str(tmp / "p.ld"), "-o", str(tmp / "p.elf"), *map(str, objs)],
                   check=True, capture_output=True, text=True)
    r = subprocess.run([EMU, "bare", str(tmp / "p.elf"), "--json", "--max-insns", str(max_insns)], capture_output=True, text=True)
    return json.loads(r.stdout)


def start_ir(name: str, argtys: list[str], retty: str, vectors: list[tuple], extra: str = "") -> str:
    """`_start`: for each vector call @name and write the result bytes (little endian) to the console port, then exit 0.
    An argument of type `ptr` is an IR constant expression given as a string (it may name globals of `extra`)."""
    lines = [extra, "define void @_start() nounwind {"]
    nbytes = {"i32": 4, "i64": 8}[retty]
    for k, vec in enumerate(vectors):
        args = ", ".join(f"ptr {v}" if t == "ptr" else f"{t} {_signed(v, t)}" for t, v in zip(argtys, vec))
        lines.append(f"  %r{k} = call {retty} @{name}({args})")
        for b in range(nbytes):
            sh = f"%s{k}_{b}"
            lines.append(f"  {sh} = lshr {retty} %r{k}, {8 * b}")
            lines.append(f"  %t{k}_{b} = trunc {retty} {sh} to i8")
            lines.append(f"  store volatile i8 %t{k}_{b}, ptr inttoptr (i32 {CONSOLE_PORT} to ptr)")
    lines.append(f"  store volatile i32 0, ptr inttoptr (i32 {EXIT_PORT} to ptr)")
    lines.append("  ret void\n}")
    return "\n".join(lines)


def _signed(v: int, ty: str) -> int:
    bits = 32 if ty == "i32" else 64
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


_RT = {}


def runtime_obj() -> Path:
    """The runtime, compiled once per process."""
    if "obj" not in _RT:
        _RT["dir"] = tempfile.TemporaryDirectory(prefix="aeon_rt_")
        _RT["obj"] = compile_obj(Path(_RT["dir"].name), RUNTIME_LL, "rt")
    return _RT["obj"]


def run_objects(tmp: Path, objs: list[Path], retty: str, count: int) -> list[int]:
    """Link the objects with the runtime, run, and return the results printed through the console port."""
    out = link_run(tmp, [*objs, runtime_obj()])
    assert out["end"]["reason"] == "exit", out["end"]
    got = bytes.fromhex(out["console"]["hex"])
    n = 4 if retty == "i32" else 8
    assert len(got) == n * count, (len(got), out["end"])
    return [int.from_bytes(got[k * n:(k + 1) * n], "little") for k in range(count)]


# ---- the vectors as data for `emu bare --vectors`: one process, the function is the entry, no `_start` ----

VEC_LOAD = 0x534000
BUF_ADDR = 0x600000   # where a test's data buffer is preloaded; a `ptr` argument given as `getelementptr (i8, ptr @buf, i32 N)` is BUF_ADDR + N
SCHEMA = "emu.vectors/1"


def link_elf(tmp: Path, objs: list[Path], entry: str = "f", name: str = "p", base: int = 0x534000) -> Path:
    """Link the objects into an executable whose entry is the function `entry` (instead of `_start`), at `base`."""
    (tmp / f"{name}.ld").write_text(LD_SCRIPT.replace("ENTRY(_start)", f"ENTRY({entry})").replace("0x534000", hex(base)))
    subprocess.run([LLD, "-flavor", "gnu", "-m", "aeonelf", "-nostdlib", "-T", str(tmp / f"{name}.ld"), "-o", str(tmp / f"{name}.elf"), *map(str, objs)],
                   check=True, capture_output=True, text=True)
    return tmp / f"{name}.elf"


def _words(ty: str, v) -> list[int]:
    if ty == "ptr":
        v = BUF_ADDR + int(re.search(r"i32 (\d+)\)$", v).group(1)) if isinstance(v, str) else v
    if ty == "i64":
        return [v & M32, (v >> 32) & M32]
    return [v & M32]


def vector_doc(argtys: list[str], vectors: list[tuple], preload: dict[int, bytes] | None = None) -> dict:
    """The `emu.vectors/1` document: arguments in r3..r8, the rest as stack words (the first at 0(sp))."""
    out = []
    for k, vec in enumerate(vectors):
        words = [w for t, v in zip(argtys, vec) for w in _words(t, v)]
        out.append({"id": str(k), "args": {f"r{3 + i}": w for i, w in enumerate(words[:6])}, "stack": words[6:]})
    doc = {"schema": SCHEMA, "vectors": out}
    if preload:
        doc["preload"] = [{"addr": a, "hex": b.hex()} for a, b in preload.items()]
    return doc


def run_vector_doc(tmp: Path, program: Path, argtys: list[str], vectors: list[tuple], preload: dict[int, bytes] | None = None,
                   raw: bool = False, max_insns: int = 20_000_000, abi: bool = False) -> dict:
    """One `emu bare --vectors` process over the program (an ELF with entry `f`, or a raw body loaded at VEC_LOAD); the
    `emu.bare.vectors/1` report. With `abi` the monitor (`--abi-check`) watches the entry function."""
    (tmp / "vectors.json").write_text(json.dumps(vector_doc(argtys, vectors, preload)))
    cmd = [EMU, "bare", str(program), "--vectors", str(tmp / "vectors.json"), "--max-insns", str(max_insns)]
    if raw:
        cmd += ["--format", "raw"]
    if abi:
        cmd += ["--abi-check"]
    return json.loads(subprocess.run(cmd, capture_output=True, text=True).stdout)


def run_vector_batch(tmp: Path, program: Path, argtys: list[str], retty: str, vectors: list[tuple], preload: dict[int, bytes] | None = None,
                     raw: bool = False, max_insns: int = 20_000_000) -> list[int]:
    """Results (r3, or r4:r3 for i64) of every vector; every vector must return to the park address."""
    out = run_vector_doc(tmp, program, argtys, vectors, preload, raw, max_insns)
    bad = [v for v in out["vectors"] if v["end"]["reason"] != "park"]
    assert not bad, f"vector {bad[0]['id']} ended {bad[0]['end']}"
    return [(v["r3"] | (v["r4"] << 32)) & M64 if retty == "i64" else v["r3"] for v in out["vectors"]]


def run_vectors(tmp: Path, func_ir: str, name: str, argtys: list[str], retty: str, vectors: list[tuple], model, extra: str = "") -> list[int]:
    """Build, run, and compare every vector against `model(*args)`; asserts with the first differing vector."""
    mask = M32 if retty == "i32" else M64
    if name == "f" and not extra and "ptr" not in argtys:
        results = run_vector_batch(tmp, link_elf(tmp, [compile_obj(tmp, func_ir, "p"), runtime_obj()]), argtys, retty, vectors)
    else:
        obj = compile_obj(tmp, func_ir + "\n" + start_ir(name, argtys, retty, vectors, extra), "p")
        results = run_objects(tmp, [obj], retty, len(vectors))
    for k, (vec, v) in enumerate(zip(vectors, results)):
        exp = model(*vec) & mask
        assert v == exp, f"vector {k} {[hex(x) if isinstance(x, int) else x for x in vec]}: built {v:#x}, model {exp:#x}"
    return results
