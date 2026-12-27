"""Fault-sweep your candidate image: for every sector a write would touch, what the chip is left holding if
power dies mid-sector, and what the Rust emulator's boot judge does with it (`emu boot`). Offline and read-only: every candidate image is built in memory from two byte strings (the
`base` the chip holds and the `candidate` being written) and handed to a callable boot judge; nothing is written to
a device, nothing is contacted, and the default judge only ever runs the emulator, never a live chip.

The sectors swept are the ones a real write would touch, in the order it would write them: `flashplan.usb_plan`'s
`write_order` (imported read-only) when `family` is given -- which also drops sectors that plan refuses, since
tearing a sector the USB route never writes is not a scenario that route can produce -- or every changed 4 KB sector
in ascending address order otherwise.

For the `index`-th sector of that order, "torn at `cut`" means: every earlier sector already holds `candidate`'s
bytes (the write reached it and moved on), every later sector still holds `base`'s (the write has not reached it
yet), and the sector being written holds `candidate`'s bytes for its first `cut` bytes and `fill` for the rest --
0xFF (erased: the chip's state after an erase-before-program cycle that was cut short before programming the tail)
by default, with one extra 0x00 ("zero fill") case per sector at `zero_fill_cut`, as the emulator's boot-fault
cases do. The two whole-image endpoints (`base`, nothing written yet; `candidate`, the write completed)
are always included, for comparison.

The boot judge classifies `emu boot IMAGE`'s outcome as one of: `app` (reached the application entry: the torn write would still boot), `crc-loop` (the stage 2 CRC loop never
completes: the loader stalls), `assert` (the firmware's own assert trap fired, naming the file and line), or `other`
(anything else the emulator reports -- likely only for a non-firmware synthetic image, not a real torn-write
outcome). `default_boot_judge` shells out to the `emu` binary the same way `image/emurun.py` does; a test or another
caller may supply any other `BootJudge` callable.

Not covered: the 21 module-load, stock-flash-read and no-signal-sleep cases tried separately (they depend on a
specific module-loading firmware mechanism, not on an arbitrary candidate image's sector layout).
"""

from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from mstarfw.core.errors import FormatError
from mstarfw.core.io import sha256
from mstarfw.image import emurun, flashplan
from mstarfw.image.layout import FLASH_SIZE, SECTOR

SCHEMA = "mstarfw.faultsweep/1"

# The loader-sector cut points of the emulator's boot-fault cases,
# used here as the default sweep of any sector, not only the loader's.
CUT_POINTS: tuple[int, ...] = (0x000, 0x200, 0x800, 0xF00, 0xFFC)
DEFAULT_ZERO_FILL_CUT = 0x800
DEFAULT_MAX_SECTORS = 64
DEFAULT_TIMEOUT = 300.0
ERASED_FILL, ZERO_FILL = 0xFF, 0x00
ERASED, ZERO = "erased", "zero"

APP, CRC_LOOP, ASSERT, OTHER = "app", "crc-loop", "assert", "other"
RESULTS = (APP, CRC_LOOP, ASSERT, OTHER)


@dataclass(frozen=True)
class Outcome:
    """One `emu boot` verdict: `result` is one of `RESULTS`."""
    result: str
    detail: str
    instructions: int | None

    def as_dict(self) -> dict[str, Any]:
        return {"result": self.result, "detail": self.detail, "instructions": self.instructions}


BootJudge = Callable[[bytes], Outcome]


@dataclass(frozen=True)
class Case:
    """What image was asked about: the two endpoints (`sector` is `None`) or one torn-write cut of one sector."""
    label: str
    sector: int | None
    position: int | None  # 1-based index of `sector` in the swept write order
    of: int               # sectors actually swept
    cut: int | None
    fill: str | None

    def as_dict(self) -> dict[str, Any]:
        return {"label": self.label, "sector": self.sector, "position": self.position, "of": self.of,
                "cut": self.cut, "fill": self.fill}


@dataclass(frozen=True)
class CaseResult:
    case: Case
    outcome: Outcome

    def as_dict(self) -> dict[str, Any]:
        return {**self.case.as_dict(), **self.outcome.as_dict()}


@dataclass(frozen=True)
class SweepResult:
    base_sha256: str
    candidate_sha256: str
    family: str | None
    changed_sectors: int  # every sector a write would touch, before --max-sectors / --sectors
    swept_sectors: int
    truncated: bool
    cuts: tuple[int, ...]
    results: list[CaseResult]

    @property
    def at_risk(self) -> list[CaseResult]:
        """Cases (excluding the two whole-image endpoints) whose outcome is not a clean boot."""
        return [r for r in self.results if r.case.sector is not None and r.outcome.result != APP]

    def as_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "base_sha256": self.base_sha256, "candidate_sha256": self.candidate_sha256,
                "family": self.family, "changed_sectors": self.changed_sectors, "swept_sectors": self.swept_sectors,
                "truncated": self.truncated, "cuts": list(self.cuts), "results": [r.as_dict() for r in self.results]}


# ---------------------------------------------------------------------------------------------------------------
# Write order and the torn image for one cut (pure byte arithmetic; flashplan is imported read-only).
# ---------------------------------------------------------------------------------------------------------------

def write_order_of(base: bytes, candidate: bytes, family: str | None) -> list[int]:
    """Sectors a write of `candidate` over `base` would touch, in the order it would write them."""
    if family is None:
        return flashplan.changed_sectors(base, candidate)
    view = flashplan.policy_view(family)
    return list(flashplan.usb_plan(base, candidate, view)["write_order"])


def build_case_image(base: bytes, candidate: bytes, order: Sequence[int], index: int, cut: int, fill: int) -> bytes:
    """The chip's content if power died while writing `order[index]`, torn at byte `cut` of that sector (`fill`
    from there to the sector's end). Every sector of `order` before `index` already holds `candidate`'s bytes;
    every one after it still holds `base`'s. `base` and `candidate` must already be the same, full, flash-sized
    length (checked by `sweep`, not here)."""
    if not 0 <= cut <= SECTOR:
        raise FormatError(f"cut must be within one sector (0..{SECTOR:#x}), got {cut:#x}")
    out = bytearray(base)
    for a in order[:index]:
        out[a:a + SECTOR] = candidate[a:a + SECTOR]
    a = order[index]
    out[a:a + cut] = candidate[a:a + cut]
    out[a + cut:a + SECTOR] = bytes([fill]) * (SECTOR - cut)
    return bytes(out)


# ---------------------------------------------------------------------------------------------------------------
# The default boot judge: shells out to `emu boot` (same binary lookup as `image/emurun.py`), classifying exactly
# as `boot_faults.rs` does. A scratch file per call, removed before the call returns.
# ---------------------------------------------------------------------------------------------------------------

_STOP_PREFIX = "emulation stopped: "


def _parse_stop(stderr: str) -> Outcome:
    """`emu: emulation stopped: <message> (pc 0x.., icount N)` on exit 1 (emu-cli's `main.rs`)."""
    line = next((l for l in reversed(stderr.strip().splitlines()) if _STOP_PREFIX in l), "")
    i = line.find(_STOP_PREFIX)
    if i < 0:
        return Outcome(OTHER, stderr.strip()[-400:] or "emu boot exited 1 with no message", None)
    rest = line[i + len(_STOP_PREFIX):]
    icount = None
    if rest.endswith(")") and rest.rfind(" (pc ") >= 0 and ", icount " in rest:
        rest, tail = rest[:rest.rfind(" (pc ")], rest[rest.rfind(" (pc ") + len(" (pc "):-1]
        if ", icount " in tail:
            icount_part = tail.rsplit(", icount ", 1)[1]
            try:
                icount = int(icount_part)
            except ValueError:
                icount = None
    if rest.startswith("crc loop: "):
        return Outcome(CRC_LOOP, rest[len("crc loop: "):], icount)
    if rest.startswith("stuck: FirmwareAssert: "):
        return Outcome(ASSERT, rest[len("stuck: "):], icount)
    return Outcome(OTHER, rest, icount)


def _parse_boot_ok(stdout: str) -> Outcome:
    """`emu boot`'s milestone lines on exit 0; the last one is `app` unless something upstream of this tool is odd."""
    lines = [l for l in stdout.splitlines() if " entry at icount " in l]
    if not lines:
        return Outcome(OTHER, "emu boot exited 0 with no milestone", None)
    name, rest = lines[-1].split(None, 1)
    icount = int(rest.split("icount", 1)[1].split("pc", 1)[0].strip())
    return Outcome(APP, "", icount) if name == "app" else Outcome(OTHER, f"last milestone {name!r}, not app", icount)


def _run_boot(binary: Path, image_path: Path, timeout: float) -> Outcome:
    try:
        r = subprocess.run([str(binary), "boot", str(image_path)], capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, check=False)
    except subprocess.TimeoutExpired:
        raise emurun.EmuError(f"emu boot timed out after {timeout:g} s (raise it with --timeout)") from None
    except OSError as e:
        raise emurun.EmuError(f"cannot run {binary}: {e}") from None
    if r.returncode == 0:
        return _parse_boot_ok(r.stdout)
    if r.returncode == 1:
        return _parse_stop(r.stderr)
    raise emurun.EmuError(f"emu boot exited {r.returncode}: {(r.stderr or r.stdout).strip()[-400:]}")


def default_boot_judge(binary: Path | None = None, timeout: float = DEFAULT_TIMEOUT) -> BootJudge:
    """A `BootJudge` that boots `image` in the real `emu` binary (EMU_BIN, else the newest `emulator-rs/target*/
    release/emu`; `binary` overrides both). Each call writes `image` to a fresh scratch directory and removes it
    (and the directory) before returning."""
    b = binary if binary is not None else emurun.locate()

    def judge(image: bytes) -> Outcome:
        if len(image) != FLASH_SIZE:
            raise FormatError(f"the boot judge needs a {FLASH_SIZE}-byte flash image, got {len(image)}")
        with tempfile.TemporaryDirectory(prefix="mstarfw-faultsweep-") as d:
            p = Path(d) / "flash.bin"
            p.write_bytes(image)
            return _run_boot(b, p, timeout)

    return judge


# ---------------------------------------------------------------------------------------------------------------
# The sweep itself.
# ---------------------------------------------------------------------------------------------------------------

def sweep(base: bytes, candidate: bytes, judge: BootJudge, *, family: str | None = None,
         sectors: Sequence[int] | None = None, cuts: Sequence[int] = CUT_POINTS,
         zero_fill_cut: int | None = DEFAULT_ZERO_FILL_CUT, max_sectors: int = DEFAULT_MAX_SECTORS) -> SweepResult:
    """Boot the two whole images and, for every swept sector in write order, every torn-write cut in `cuts` plus one
    zero-fill case at `zero_fill_cut` (skipped when `None`). `sectors`, given, restricts the sweep to that subset of
    the sectors a write would touch (every other one is left exactly as `base`, as if the write had not reached it);
    it is an error to name a sector the write would not touch. `max_sectors` caps how many of the (remaining) sectors
    are swept, first in write order; `SweepResult.truncated` says whether anything was left out."""
    if len(base) != FLASH_SIZE or len(candidate) != FLASH_SIZE:
        raise FormatError(f"both images must be {FLASH_SIZE}-byte whole-chip dumps (base {len(base)}, candidate {len(candidate)})")
    order_all = write_order_of(base, candidate, family)
    if sectors is not None:
        want = set(sectors)
        missing = sorted(want - set(order_all))
        if missing:
            raise FormatError("not a sector this write would touch: " + ", ".join(f"{a:#x}" for a in missing))
        order = [a for a in order_all if a in want]
    else:
        order = order_all
    truncated = len(order) > max_sectors
    order = order[:max_sectors]
    n = len(order)
    results: list[CaseResult] = [CaseResult(Case("base (nothing written yet)", None, None, n, None, None), judge(base))]
    for i, a in enumerate(order):
        for cut in cuts:
            img = build_case_image(base, candidate, order, i, cut, ERASED_FILL)
            results.append(CaseResult(Case(f"sector {a:#x} torn at {cut:#x}", a, i + 1, n, cut, ERASED), judge(img)))
        if zero_fill_cut is not None:
            img = build_case_image(base, candidate, order, i, zero_fill_cut, ZERO_FILL)
            results.append(CaseResult(Case(f"sector {a:#x} torn at {zero_fill_cut:#x} with zeros", a, i + 1, n, zero_fill_cut, ZERO), judge(img)))
    results.append(CaseResult(Case("candidate (write completed)", None, None, n, None, None), judge(candidate)))
    return SweepResult(sha256(base), sha256(candidate), family, len(order_all), n, truncated, tuple(cuts), results)
