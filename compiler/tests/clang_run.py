"""Helpers of the tests that run clang: compile C given as text or as a file."""
import subprocess
import tempfile
from pathlib import Path

import aeon_run as ar
import pytest

CLANG, NM, BOARD = ar.CLANG, ar.NM, ar.BOARD
BASE = ["-target", "aeon-unknown-elf", f"-maeon-board={BOARD}"]
needs_clang = pytest.mark.skipif(CLANG is None, reason="the compiler is not built (compiler/llvm_build.py)")
available = bool(CLANG and ar.LLC and ar.LLD and ar.EMU)


def clang(args: list[str], src: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
    """`clang BASE args` on a C source given as text (a temporary file); stdout/stderr captured."""
    with tempfile.TemporaryDirectory(prefix="aeon_clang_") as t:
        cmd = [str(CLANG), *BASE, *args]
        if src is not None:
            (Path(t) / "t.c").write_text(src)
            cmd.append(str(Path(t) / "t.c"))
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=t)
    if check and r.returncode:
        raise AssertionError(r.stderr)
    return r


def ir(src: str, opt: str = "-O1") -> str:
    return clang([opt, "-S", "-emit-llvm", "-o", "-"], src).stdout


def defines() -> dict[str, str]:
    out = clang(["-E", "-dM", "-x", "c", "/dev/null"]).stdout
    d = {}
    for line in out.splitlines():
        _, name, *val = line.split(" ", 2)
        d[name] = val[0] if val else ""
    return d


def cc(src: Path, out: Path, level: str, extra: list[str] | None = None) -> subprocess.CompletedProcess:
    """`clang -c` at -<level>; returns the CompletedProcess (returncode, stderr). A negative return code is a crash."""
    cmd = [str(CLANG), *BASE, f"-{level}", "-std=gnu99", *(extra or []), "-c", str(src), "-o", str(out)]
    return subprocess.run(cmd, capture_output=True, text=True)


def functions(obj: Path) -> dict[str, tuple[int, int]]:
    """{name: (address in .text, size)} of the defined functions of an object or executable (llvm-nm -S)."""
    out = subprocess.run([str(NM), "-S", "--defined-only", str(obj)], capture_output=True, text=True, check=True).stdout
    res = {}
    for line in out.splitlines():
        p = line.split()
        if len(p) == 4 and p[2] in "Tt":
            res[p[3]] = (int(p[0], 16), int(p[1], 16))
    return res


def reason(stderr: str) -> str:
    """The first diagnostic line of a failed compile (error: ... or the backend's message), trimmed."""
    for line in stderr.splitlines():
        if "error" in line or "LLVM ERROR" in line or "unsupported" in line.lower() or "Assertion" in line:
            return line.strip().replace(str(ar.ROOT) + "/", "")[:200]
    return (stderr.strip().splitlines() or ["(no message)"])[0][:200]


def crashed(r: subprocess.CompletedProcess) -> bool:
    """A compiler crash (killed by a signal: a failed assertion aborts); a clean `error:` or `fatal error: error in backend` (LLVM prints a stack dump for it too) is a refusal, not a crash."""
    return r.returncode < 0 or "due to signal" in r.stderr


def libc_objs(wd: Path) -> list[Path] | None:
    """The library in compiler/runtime (memcpy, memset, strlen, ...), compiled into `wd`; None if a file fails to build."""
    outs = []
    for src, extra in (("memlib.c", ["-Dmemset=memset_byte_loop"]), ("libc_extra.c", []), ("memfill.s", [])):
        o = wd / (Path(src).stem + ".o")
        if cc(ar.RUNTIME / src, o, "Os", ["-w", *extra]).returncode:
            return None
        outs.append(o)
    return outs
