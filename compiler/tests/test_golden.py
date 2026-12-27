"""The output of the assembler and the compiler does not change by accident.

golden.json holds a short hash per instruction form (all lines of asm_lines.py: the bytes, or that the line is refused) and per program
in programs/ and optimisation level (the bytes of the object file's .text). After a change that is meant to change the output, look at
the difference, then run `poetry run python compiler/tests/test_golden.py --write`.
"""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent)]
import aeon_run as ar  # noqa: E402
import asm_lines  # noqa: E402
import clang_run  # noqa: E402
import elfutil  # noqa: E402
import pytest  # noqa: E402
from assembler import NO_POLICY, MC, forms, instructions, errors, run  # noqa: E402

GOLDEN = Path(__file__).resolve().parent / "golden.json"
PROGRAMS = ar.HERE / "programs"
LEVELS = ("O0", "O2", "Os")
REFUSED = {"32_vla_alloca", "35_atomic", "36_label_values"}


def short(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def assembler_hashes() -> dict[str, str]:
    cases = [(name, line) for name, line, label in asm_lines.all_cases(forms()) if not label]
    args = ["-filetype=asm", "-show-encoding", NO_POLICY]
    refused = {n - 1 for n, _ in errors(run(args, "".join(line + "\n" for _, line in cases)).stderr)}
    good = [c for i, c in enumerate(cases) if i not in refused]
    codes = instructions(run(args, "".join(line + "\n" for _, line in good)).stdout)
    assert len(codes) == len(good)
    code = iter(codes)
    out: dict[str, list[str]] = {}
    for i, (name, line) in enumerate(cases):
        out.setdefault(name, []).append(f"{line}\t{'refused' if i in refused else next(code)[0]}")
    return {name: short("\n".join(rows)) for name, rows in out.items()}


def compiler_hashes(tmp: Path) -> dict[str, dict[str, str]]:
    out = {}
    for src in [*sorted(p for p in PROGRAMS.glob("[0-9]*.c") if p.stem not in REFUSED), ar.RUNTIME / "memlib.c", ar.RUNTIME / "libc_extra.c"]:
        row = out[src.stem] = {}
        for level in LEVELS:
            r = clang_run.cc(src, tmp / "o.o", level, ["-I", str(PROGRAMS), "-w", "-ffreestanding"])
            assert r.returncode == 0, clang_run.reason(r.stderr)
            row[level] = short(elfutil.Elf((tmp / "o.o").read_bytes()).section(".text").data.hex())
    return out


def changed(old: dict, new: dict) -> list[str]:
    return [k for k in {**old, **new} if old.get(k) != new.get(k)]


@pytest.mark.skipif(MC is None, reason="the compiler is not built (compiler/llvm_build.py)")
def test_the_assembler_output_is_unchanged():
    assert changed(json.loads(GOLDEN.read_text())["assembler"], assembler_hashes()) == []


@clang_run.needs_clang
def test_the_compiler_output_is_unchanged(tmp_path):
    assert changed(json.loads(GOLDEN.read_text())["compiler"], compiler_hashes(tmp_path)) == []


if __name__ == "__main__":
    if sys.argv[1:] != ["--write"]:
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as t:
        doc = {"schema": "aeon-golden/1", "assembler": assembler_hashes(), "compiler": compiler_hashes(Path(t))}
    GOLDEN.write_text(json.dumps(doc, indent=1) + "\n")
