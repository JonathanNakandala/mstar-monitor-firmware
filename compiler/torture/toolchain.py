"""Compile, link and run one program with the AEON clang, ld.lld and the emulator.

This is the only file that knows the command lines. To use another front end, such as a single compile-and-link
command, change `build`.
"""
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUPPORT = HERE / "support"
EMULATOR_BOARD = "bare-aeon"    # a board that exists only in the emulator; it has a console port and an exit port
COMPILER_BOARD = "aeon-r2-generic" # the board of programs that need no firmware (see README.md)
SP = 0x08000000                 # support/link.ld keeps the program below SP - 64 MiB; dg.STACK_BYTES says the same
COMPILE_SECONDS = 120           # only a safety net for a compiler that hangs
RUN_SECONDS = 600               # only a safety net: the instruction limit is what normally ends a long run

PASS, WRONG, REFUSED, CRASH, LINK, TIMEOUT, NOT_APPLICABLE = OUTCOMES = (
    "pass", "wrong-answer", "compiler-refused", "compiler-crash", "link-error", "timeout", "not-applicable")

# The compiler gave up inside itself, as opposed to saying that the program or an instruction is not allowed.
CRASH_SIGNS = re.compile(r"UNREACHABLE executed|Assertion .*failed|due to signal|Cannot select|unable to legalize|"
                         r"ran out of registers|Do not know how to")


class ToolError(Exception):
    """A tool is missing or broken. This says nothing about the test."""


@dataclass
class Step:
    outcome: str
    detail: str = ""
    instructions: int | None = None
    console: str = ""


def first_error(stderr):
    """One line that says what went wrong, without file paths and line numbers."""
    lines = stderr.splitlines()
    for sign in (CRASH_SIGNS, re.compile(r"error: ")):
        for i, line in enumerate(lines):
            if sign.search(line):
                if "UNREACHABLE" in line and i:
                    line = f"{lines[i - 1]} (UNREACHABLE)"
                line = re.sub(r"^.*?\berror: ", "", line)
                line = re.sub(r"0x[0-9a-f]{6,}: ", "", line)
                return re.sub(r"(?<![\w.])(/[^/\s:']+)+/", "", line).strip()[:240]
    return (lines or ["no message"])[0][:240]


class Toolchain:
    def __init__(self, llvm, emu, runtime, board=COMPILER_BOARD):
        # This board decides which instructions the compiler may use and how the runtime rounds. The emulator board is
        # always the same.
        data = HERE.parent / "targets/boards" / f"{board}.json"
        self.ieee = data.is_file() and json.loads(data.read_text()).get("soft_float") == "ieee"
        self.target = ["--target=aeon-unknown-elf", f"-maeon-board={board}", "-mllvm", "-aeon-allow-unconfirmed=T3"]
        self.clang, self.lld, self.emu = Path(llvm) / "clang", Path(llvm) / "ld.lld", Path(emu)
        self.runtime = Path(runtime)
        for path, option in ((self.clang, "--llvm"), (self.lld, "--llvm"), (self.emu, "--emu"),
                             (self.runtime / "aeon_rt.ll", "--runtime")):
            if not path.exists():
                raise ToolError(f"{path} not found; set it with {option}")
        self.objects = []

    def version(self):
        r = subprocess.run([self.clang, "--version"], capture_output=True, text=True)
        return re.sub(r"\s*\(.*", "", r.stdout.splitlines()[0]) if r.stdout else "unknown"

    def compile(self, source, out, flags):
        """None if it worked, else the Step that failed."""
        cmd = [self.clang, *self.target, "-fno-crash-diagnostics", *flags, "-c", source, "-o", out]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=COMPILE_SECONDS)
        except subprocess.TimeoutExpired:
            return Step(TIMEOUT, f"the compiler was still running after {COMPILE_SECONDS} s")
        if r.returncode == 0:
            return None
        crashed = r.returncode < 0 or r.returncode >= 128 or CRASH_SIGNS.search(r.stderr)
        return Step(CRASH if crashed else REFUSED, first_error(r.stderr))

    def build_runtime(self, folder):
        """Our start-up code and small runtime, always at -Os. One set of objects serves every test."""
        library = ["-ffreestanding", "-fno-builtin"]
        # aeon_rt.ll must not pass through the optimiser: it would find the 64-bit multiply that __muldi3 spells out
        # and replace it with a call to __muldi3.
        parts = [(SUPPORT / "start.c", library),
                 (self.runtime / "aeon_rt.ll", ["-Xclang", "-disable-llvm-passes"]),
                 (self.runtime / "memlib.c", [*library, "-Dmemset=memset_byte_loop"]),
                 (self.runtime / "libc_extra.c", library),
                 (self.runtime / "memfill.s", [])]
        if self.ieee:  # the correctly rounded unsigned int to float, see build
            parts.append((self.runtime / "float_ieee.c", library))
        for source, flags in parts:
            out = Path(folder) / f"rt_{source.stem}.o"
            failed = self.compile(source, out, ["-Os", "-w", *flags])
            if failed:
                raise ToolError(f"the runtime file {source.name} does not compile: {failed.detail}")
            self.objects.append(out)

    def build(self, sources, elf, flags):
        """Compile the sources and link them with the runtime. None if it worked, else the Step that failed."""
        objects = []
        for i, source in enumerate(sources):
            out = elf.with_suffix(f".{i}.o")
            failed = self.compile(source, out, ["-isystem", SUPPORT / "include", *flags])
            if failed:
                return failed
            objects.append(out)
        # A test may bring its own strlen or memcpy. It comes first, so its copy is used, as with a library.
        cmd = [self.lld, "-m", "aeonelf", "-nostdlib", "--allow-multiple-definition",
               *(["--wrap=__floatunsisf"] if self.ieee else []), "-T", SUPPORT / "link.ld",
               "-o", elf, *objects, *self.objects]
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
        for o in objects:
            o.unlink()
        if r.returncode == 0:
            return None
        missing = sorted(set(re.findall(r"undefined symbol: (\S+)", r.stderr)))
        return Step(LINK, f"missing: {', '.join(missing)}" if missing else first_error(r.stderr))

    def run(self, elf, limit):
        """Run in the emulator. The program passes if it ends with exit code 0."""
        cmd = [self.emu, "bare", elf, "--json", "--board", EMULATOR_BOARD, "--sp", hex(SP), "--max-insns", str(limit)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=RUN_SECONDS)
        except subprocess.TimeoutExpired:
            return Step(TIMEOUT, f"the emulator was still running after {RUN_SECONDS} s")
        try:
            report = json.loads(r.stdout)
            reason, code = report["end"]["reason"], report["exit_code"]
        except (ValueError, KeyError) as e:
            raise ToolError(f"the emulator gave no report for {elf.name}: {(r.stderr or str(e)).strip()[:300]}") from None
        step = Step(PASS, "", report["instructions"], report["console"]["text"])
        if reason == "max-insns":
            step.outcome, step.detail = TIMEOUT, f"not finished after {limit} instructions"
        elif reason == "fault":
            step.outcome, step.detail = WRONG, f"fault: {report['end']['detail']}"
        elif reason != "exit":
            step.outcome, step.detail = WRONG, f"ended with {reason}"
        elif code:
            step.outcome, step.detail = WRONG, "abort" if code == 134 else f"exit code {code}"
        return step
