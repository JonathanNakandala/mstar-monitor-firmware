"""Patch impact: were the changed bytes of a patched image ever executed in the Rust emulator?

Pure functions plus one subprocess helper. `changes` diffs the original and the patched image into byte ranges (inflated
application = code, decoded partitions = data, boot area = not mapped). `trace` runs `emu trace --executed` (offline, the
emulator never touches a device; `EMULATOR_CORE=rust` is set in the child environment) and returns the executed instruction
keys. `judge` overlaps both: a changed application range is `executed` when an executed instruction covers one of its bytes,
otherwise `untested` (the emulated runs never reached it; it can still be data read by code, which the trace cannot tell).

Run-time address of inflated-application byte `o` is the load address of the file + 0x3800 + `o` (`containers.app_base`) [C]. Only the runs listed in the report were made: boot to
the main loop plus ticks (optionally with the DisplayPort 4K60 input signal model). `emu trace` is the only emulator command that
writes the executed set, so menu, DDC and PM runs are not part of the default set; executed-set files from other runs can be
added with `--executed-from` (open item). Opaque partitions are never read and never diffed.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from bisect import bisect_left
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError
from mstarfw.image import emurun, search
from mstarfw.image.emurun import EmuError
from mstarfw.image.model import FirmwareImage

APP_BASE = containers.DEFAULT_APP_BASE
LABEL_SHIFT = containers.PREFIX_LENGTH  # index label = run-time address - 0x3800
MAX_INSN = 4  # longest AEON instruction in bytes (the keys carry at most 4)
EMULATOR_CORE = "rust"
STOPPED = "stopped early, exit "
STOP_PC = re.compile(r"\(pc (0x[0-9a-fA-F]+)")


@dataclass(frozen=True)
class Change:
    """One contiguous changed byte range. kind: code (inflated application), data (decoded partition), boot (flash head)."""
    target: str  # "app", a partition id such as "0820", or "boot"
    kind: str
    offset: int
    length: int
    base: int = APP_BASE  # run-time address of the application's first byte

    @property
    def address(self) -> int | None:
        return self.base + self.offset if self.kind == "code" else None


@dataclass
class Verdict:
    change: Change
    status: str  # executed | untested | data | unmapped
    hits: int = 0  # executed instructions overlapping the range
    covered: int = 0  # changed bytes covered by executed instructions
    runs: list[str] = field(default_factory=list)  # names of the runs that executed it
    function: str = ""

    def as_dict(self) -> dict[str, Any]:
        c = self.change
        return {"target": c.target, "kind": c.kind, "offset": c.offset, "length": c.length,
                "address": c.address, "status": self.status, "instructions": self.hits, "bytes_executed": self.covered,
                "runs": list(self.runs), "function": self.function}


@dataclass(frozen=True)
class RunSpec:
    name: str
    args: tuple[str, ...]


def default_runs(ticks: int = 3, signal: bool = True) -> list[RunSpec]:
    runs = [RunSpec(f"boot+{ticks} ticks", ("--ticks", str(ticks)))]
    if signal:
        runs.append(RunSpec(f"boot+{ticks} ticks, dp4k60 signal", ("--ticks", str(ticks), "--signal", "dp4k60")))
    return runs


def _runs(a: bytes, b: bytes, gap: int = 0) -> list[tuple[int, int]]:
    """Maximal changed ranges (offset, length) of two byte strings; the shorter one is padded (a length change counts as changed)."""
    n = max(len(a), len(b))
    out: list[list[int]] = []
    for i in range(min(len(a), len(b))):
        if a[i] != b[i]:
            if out and i - (out[-1][0] + out[-1][1]) <= gap:
                out[-1][1] = i + 1 - out[-1][0]
            else:
                out.append([i, 1])
    if len(a) != len(b):
        s = min(len(a), len(b))
        if out and out[-1][0] + out[-1][1] == s:
            out[-1][1] = n - out[-1][0]
        else:
            out.append([s, n - s])
    return [(o, l) for o, l in out]


def changes(orig: FirmwareImage, new: FirmwareImage) -> list[Change]:
    """Changed ranges: application (code), decoded non-opaque partitions (data), flash head (boot). Opaque partitions are skipped."""
    base = containers.app_base(orig.desc)
    if containers.app_base(new.desc) != base:
        raise MstarfwError("the two images load their applications at different addresses: they are not a firmware and its patched copy")
    out = [Change("app", "code", o, n, base) for o, n in _runs(orig.app.content, new.app.content)]
    ids = sorted(set(orig.partitions) | set(new.partitions))
    for ident in ids:
        po, pn = orig.partitions.get(ident), new.partitions.get(ident)
        if (po is not None and po.opaque) or (pn is not None and pn.opaque):
            continue
        co, cn = (po.content if po is not None else None) or b"", (pn.content if pn is not None else None) or b""
        out += [Change(f"{ident:04x}", "data", o, n) for o, n in _runs(co, cn)]
    out += [Change("boot", "boot", o, n) for o, n in _runs(orig.head, new.head)]
    return out


def parse_executed(doc: dict[str, Any]) -> list[tuple[int, int]]:
    """Sorted distinct (address, length) of an `emu trace --executed` file (`keys`: [[address, "rawhex"], ...])."""
    try:
        pairs = {(int(a), max(1, len(h) // 2)) for a, h in doc["keys"]}
    except (KeyError, TypeError, ValueError):
        raise EmuError("executed set is not an `emu trace --executed` document (needs keys: [[address, hex], ...])") from None
    return sorted(pairs)


def _overlap(insns: list[tuple[int, int]], lo: int, hi: int) -> list[tuple[int, int]]:
    i = bisect_left(insns, (lo - MAX_INSN + 1, 0))
    out = []
    while i < len(insns) and insns[i][0] < hi:
        a, n = insns[i]
        if a + n > lo:
            out.append((a, n))
        i += 1
    return out


def judge(chs: Iterable[Change], runs: dict[str, list[tuple[int, int]]], index: list[search.Function] | None = None) -> list[Verdict]:
    """One verdict per change; `runs` maps a run name to its executed (address, length) list."""
    out = []
    for c in chs:
        v = Verdict(c, "data" if c.kind == "data" else "unmapped")
        if c.kind == "code":
            lo, hi = c.address, c.address + c.length  # type: ignore[operator]
            seen: set[int] = set()
            insns: set[tuple[int, int]] = set()
            for name, ins in runs.items():
                hit = _overlap(ins, lo, hi)
                if hit:
                    v.runs.append(name)
                    insns.update(hit)
            for a, n in insns:
                seen.update(range(max(a, lo), min(a + n, hi)))
            v.hits, v.covered = len(insns), len(seen)
            v.status = "executed" if insns else "untested"
            if index:
                fn = search.enclosing(index, lo - LABEL_SHIFT)
                v.function = f"{fn.name}+{lo - LABEL_SHIFT - fn.address:#x}" if fn else "(no function)"
        out.append(v)
    return out


def trace(binary: Path, image: Path, spec: RunSpec, st: emurun.Settings) -> tuple[list[tuple[int, int]], str]:
    """`emu trace IMAGE <spec> --executed FILE` in a scratch folder; (executed instructions, the emulator's one-line summary or `stopped early, exit N: reason`)."""
    emurun.check_image(image)
    env = dict(os.environ, EMULATOR_CORE=EMULATOR_CORE)
    with tempfile.TemporaryDirectory(prefix="mstarfw-impact-") as tmp:
        dest = Path(tmp) / "executed.json"
        cmd = [str(binary), "trace", str(image), *spec.args, "--executed", str(dest), *st.common()]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=st.timeout, stdin=subprocess.DEVNULL, check=False, env=env)
        except subprocess.TimeoutExpired:
            raise EmuError(f"emu trace timed out after {st.timeout:g} s (raise it with --timeout)") from None
        except OSError as e:
            raise EmuError(f"cannot run {binary}: {e}") from None
        if not dest.is_file():  # no file when the emulator stops on a fault; the stop pc is the one instruction known to have been reached
            text = r.stderr or r.stdout
            m = STOP_PC.search(text)
            if m is None:
                raise EmuError(f"emu trace exited {r.returncode}: {emurun._tail(text)}")
            return [(int(m.group(1), 16), MAX_INSN)], f"{STOPPED}{r.returncode}: {emurun._tail(text, 200)}; only the stop pc is known (counted as a {MAX_INSN}-byte instruction)"
        if r.returncode != 0:  # the emulator stopped early (for example on an instruction the patch broke); the set up to there is valid
            stop = emurun._tail(r.stderr or r.stdout, 200).replace("\n", " ")
            note = f"{STOPPED}{r.returncode}: {stop}"
        else:
            note = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
        try:
            doc = json.loads(dest.read_text())
        except ValueError as e:
            raise EmuError(f"emu trace: executed set is not JSON ({e})") from None
    return parse_executed(doc), note
