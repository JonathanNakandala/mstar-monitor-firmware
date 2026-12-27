#!/usr/bin/env python3
"""Build clang, lld and the LLVM tools with the AEON target.

    git clone --depth 1 --branch llvmorg-23.1.7 https://github.com/llvm/llvm-project toolchain-work/llvm-project
    poetry run python compiler/llvm_build.py check-pin   # is that checkout the right version?
    poetry run python compiler/llvm_build.py patch       # apply compiler/patches, link this project's files into the checkout
    poetry run python compiler/llvm_build.py configure   # write the instruction tables, run CMake
    poetry run python compiler/llvm_build.py build       # compile; the programs go to toolchain-work/llvm-build/bin
    poetry run python compiler/llvm_build.py status      # what is done, and is the build up to date?

After a change in `compiler/`, run `build` again: it updates the tables and every program. Everything is written to
`toolchain-work/`, which git ignores. This script never uses the network and commits nothing in the checkout.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WORK = ROOT / "toolchain-work"
SRC = WORK / "llvm-project"
BUILD = WORK / "llvm-build"
GEN = WORK / "aeon-llvm-gen"
STAMP = BUILD / "aeon-inputs.sha256"
PATCHES = HERE / "patches"

TAG = "llvmorg-23.1.7"
COMMIT = "6532c21545b74e8dbc62183785d397da73e2442e"

# Our files live here, not in the checkout. `patch` puts links to them there.
LINKS = {
    "llvm/lib/Target/Aeon": HERE / "Aeon",
    "clang/lib/Basic/Targets/Aeon.cpp": HERE / "Clang/Basic/Aeon.cpp",
    "clang/lib/Basic/Targets/Aeon.h": HERE / "Clang/Basic/Aeon.h",
    "clang/lib/CodeGen/Targets/Aeon.cpp": HERE / "Clang/CodeGen/Aeon.cpp",
}
# clang, lld and llc come out of one tree, so they can never disagree about the instruction tables.
PROGRAMS = ["clang", "lld", "llc", "llvm-mc", "llvm-objdump", "llvm-readobj", "llvm-nm", "FileCheck", "not", "count"]
HOST_TARGET = {"arm64": "AArch64", "aarch64": "AArch64", "x86_64": "X86", "AMD64": "X86"}
MIN_FREE_GIB = 10


class Stop(Exception):
    """Something is missing or wrong; the message says what to do."""


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(SRC), *args], capture_output=True, text=True)


def check_pin() -> str:
    if not (SRC / ".git").exists():
        raise Stop(f"{SRC.relative_to(ROOT)} is missing. Get it with:\n  git clone --depth 1 --branch {TAG} "
                   f"https://github.com/llvm/llvm-project {SRC.relative_to(ROOT)}")
    head = git("rev-parse", "HEAD").stdout.strip()
    if head != COMMIT:
        raise Stop(f"the checkout is at {head or 'no commit'}, the patches are for {COMMIT} ({TAG})")
    return f"LLVM {TAG}, commit {COMMIT}"


def patch_states() -> dict[Path, str]:
    """applied, pending or conflict. The patches touch different files, so each one can be checked alone."""
    out = {}
    for p in sorted(PATCHES.glob("*.patch")):
        if git("apply", "--check", "--reverse", str(p)).returncode == 0:
            out[p] = "applied"
        else:
            out[p] = "pending" if git("apply", "--check", str(p)).returncode == 0 else "conflict"
    return out


def link_states() -> dict[str, str]:
    out = {}
    for rel, want in LINKS.items():
        link = SRC / rel
        if link.is_symlink():
            out[rel] = "linked" if link.resolve() == want.resolve() else "links elsewhere"
        else:
            out[rel] = "in the way" if link.exists() else "absent"
    return out


def do_patch() -> None:
    print(check_pin())
    for p, state in patch_states().items():
        if state == "conflict":
            cmd = f"git -C {SRC.relative_to(ROOT)}"
            raise Stop(f"{p.name} does not apply. If the patches or the checkout changed, reset the checkout (this drops every change in it): "
                       f"`{cmd} checkout . && {cmd} clean -fd`. Then run `patch` again")
        if state == "pending":
            r = git("apply", str(p))
            if r.returncode:
                raise Stop(f"{p.name}: {r.stderr.strip()}")
            state = "applied now"
        print(f"{p.name}: {state}")
    for rel, state in link_states().items():
        if state == "in the way":
            raise Stop(f"{rel} exists in the checkout and is not this project's link")
        if state != "linked":
            (SRC / rel).unlink(missing_ok=True)
            (SRC / rel).symlink_to(LINKS[rel])
        print(f"{rel}: linked")


def require_patched() -> None:
    check_pin()
    left = [p.name for p, s in patch_states().items() if s != "applied"] + \
           [rel for rel, s in link_states().items() if s != "linked"]
    if left:
        raise Stop(f"run `patch` first. Not in place: {', '.join(left)}")


def require_disk() -> None:
    free = shutil.disk_usage(WORK).free / 2**30
    if free < MIN_FREE_GIB:
        raise Stop(f"only {free:.1f} GiB of disk space is free, {MIN_FREE_GIB} are needed")


def write_tables() -> None:
    sys.path.insert(0, str(HERE / "aeon-llvm"))
    import gen_td
    gen_td.generate(GEN)


def cmake_command() -> list[str]:
    host = HOST_TARGET.get(platform.machine())
    if host is None:
        raise Stop(f"no LLVM target known for this computer ({platform.machine()}): add it to HOST_TARGET")
    return [
        "cmake", "-G", "Ninja", "-S", str(SRC / "llvm"), "-B", str(BUILD),
        "-DCMAKE_BUILD_TYPE=Release",
        "-DLLVM_ENABLE_ASSERTIONS=ON",  # find mistakes in the back end early
        "-DLLVM_ENABLE_PROJECTS=clang;lld",
        f"-DLLVM_TARGETS_TO_BUILD={host}",
        "-DLLVM_EXPERIMENTAL_TARGETS_TO_BUILD=Aeon",
        "-DLLVM_OPTIMIZED_TABLEGEN=ON",
        # LLVM_OPTIMIZED_TABLEGEN runs CMake a second time for a build inside the build, and that one does not see our
        # variable unless it is passed on here. Without it a fresh build stops.
        f"-DAEON_GEN_DIR={GEN}", f"-DCROSS_TOOLCHAIN_FLAGS_NATIVE=-DAEON_GEN_DIR={GEN}",
        "-DLLVM_INCLUDE_TESTS=OFF", "-DCLANG_INCLUDE_TESTS=OFF", "-DLLVM_INCLUDE_BENCHMARKS=OFF",
        "-DLLVM_INCLUDE_EXAMPLES=OFF", "-DLLVM_INCLUDE_DOCS=OFF", "-DCLANG_INCLUDE_DOCS=OFF",
        "-DCLANG_ENABLE_STATIC_ANALYZER=OFF",
        "-DLLVM_ENABLE_ZSTD=OFF", "-DLLVM_ENABLE_LIBXML2=OFF",
    ]


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    if (code := subprocess.run(cmd, cwd=ROOT).returncode) != 0:
        raise Stop(f"{cmd[0]} failed with exit code {code}")


def inputs_hash() -> str:
    """One hash over everything in `compiler/` that ends up in the programs."""
    files = [p for d in ("Aeon", "Clang", "aeon-llvm/src", "aeon-llvm/td", "patches")
             for p in (HERE / d).rglob("*") if p.is_file() and not p.name.startswith(".")]
    files += [p for p in GEN.glob("*") if p.is_file()]
    h = hashlib.sha256()
    for p in sorted(files):
        h.update(str(p.relative_to(ROOT)).encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def up_to_date() -> bool:
    """False when something in `compiler/` changed after the last build. Writes the tables, builds nothing."""
    if not STAMP.is_file() or not all((BUILD / "bin" / n).exists() for n in PROGRAMS):
        return False
    write_tables()
    return STAMP.read_text().strip() == inputs_hash()


def do_configure() -> None:
    require_patched()
    require_disk()
    write_tables()
    run(cmake_command())


def do_build(jobs: int, programs: list[str]) -> None:
    if not (BUILD / "build.ninja").is_file():
        raise Stop("run `configure` first")
    require_patched()
    require_disk()
    write_tables()
    before = inputs_hash()
    start = time.time()
    run(["ninja", "-C", str(BUILD), f"-j{jobs}", *(programs or PROGRAMS)])
    print(f"built in {time.time() - start:.0f} s: {(BUILD / 'bin').relative_to(ROOT)}")
    if not programs:
        STAMP.write_text(before + "\n")


def status() -> dict:
    s: dict = {"llvm": TAG}
    try:
        check_pin()
    except Stop as e:
        return s | {"checkout": str(e)}
    s |= {"checkout": "ok", "patches": {p.name: v for p, v in patch_states().items()}, "links": link_states()}
    s["built"] = [n for n in PROGRAMS if (BUILD / "bin" / n).exists()]
    s["up_to_date"] = up_to_date()
    return s


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check-pin", "patch", "configure", "status"):
        sub.add_parser(name)
    b = sub.add_parser("build")
    b.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) - 2))
    b.add_argument("programs", nargs="*", help="build only these")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check-pin":
            print(check_pin())
        elif a.cmd == "patch":
            do_patch()
        elif a.cmd == "configure":
            do_configure()
        elif a.cmd == "build":
            do_build(a.jobs, a.programs)
        else:
            print(json.dumps(status(), indent=2))
    except Stop as e:
        print(f"stopped: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
