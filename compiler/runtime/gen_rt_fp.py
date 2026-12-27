#!/usr/bin/env python3
"""Write the floating point part of aeon_rt.ll from softfloat.c, with this project's clang.

    poetry run python compiler/runtime/gen_rt_fp.py [--out FILE]   # --out: write the whole file there, leave aeon_rt.ll alone

The result replaces the text between the two markers in aeon_rt.ll. Attributes that name a processor are dropped.
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RT = HERE / "aeon_rt.ll"
BEGIN = "; ==== BEGIN generated from softfloat.c by gen_rt_fp.py (do not edit by hand) ===="
END = "; ==== END generated soft float ===="
ROOT = HERE.parents[1]
CLANG = Path(os.environ.get("AEON_LLVM_BIN") or ROOT / "toolchain-work/llvm-build/bin") / "clang"
FLAGS = ["-target", "aeon-unknown-elf", "-maeon-board=dell-up2718q", "-ffreestanding", "-fno-builtin", "-fno-unwind-tables",
         "-fno-asynchronous-unwind-tables", "-fno-vectorize", "-fno-slp-vectorize", "-fno-stack-protector", "-fno-pic", "-S", "-emit-llvm"]


def generate() -> str:
    text = subprocess.run([str(CLANG), "-Os", *FLAGS, "softfloat.c", "-o", "-"], capture_output=True, text=True, check=True, cwd=HERE).stdout
    keep = []
    for line in text.splitlines():
        if re.match(r"^(target datalayout|target triple|source_filename|; ModuleID|attributes #|!|declare .*@llvm\.lifetime|\s*call void @llvm\.(lifetime|dbg))", line):
            continue
        if "@llvm.lifetime" in line:
            continue
        line = re.sub(r", !(tbaa|llvm\.loop|range|noundef)[\w.]* !\d+", "", line)
        line = re.sub(r" #\d+", " nounwind", line) if line.startswith(("define", "declare")) else re.sub(r" #\d+$", "", line)
        keep.append(line)
    return "\n".join(keep).strip() + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=RT)
    out = ap.parse_args().out
    head = RT.read_text().split(BEGIN)[0].rstrip() + "\n\n"
    out.write_text(head + BEGIN + "\n" + generate() + END + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
