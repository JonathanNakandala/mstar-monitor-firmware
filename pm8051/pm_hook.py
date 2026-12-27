"""Put your own C function in front of one call of your own standby program, and run both versions in the emulator.

    poetry run python pm8051/pm_hook.py --pm private/pm --dump YOUR_DUMP --site 0xAA31 \\
        --source pm8051/examples/hook/hook.c --function on_pass --set 0x0442=0xFF

`--site` is the address of an `lcall`. It is pointed at a few lines that keep the registers, call your function, and go on to
the routine that was called before. `--set ADDRESS=VALUE` puts a byte in xdata before the start, or `@N` after N instructions.

It changes a copy in memory only. It makes no image and writes nothing but the build of your C, in out/pm8051/. No changed
standby program was ever tried on a real monitor.
"""

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import pmfolder
from disasm8051 import decode
from mcu8051 import ROOT, Mcu, McuError
from sdcc8051 import XRAM, XRAM_SIZE, Build, BuildError, build

KEPT = ("acc", "b", "dpl", "dph", "psw", *(f"0x{n:02X}" for n in range(8)))  # 0x00 to 0x07 are R0 to R7
CHUNK = 100_000


class HookError(RuntimeError):
    pass


@dataclass(frozen=True)
class Hook:
    images: list[bytes]
    made: Build
    called_before: int


def entry(function: str, before: int) -> str:
    """The lines between the call and your function."""
    lines = [".module entry", ".globl _" + function, ".area CSEG (CODE)", "_hook_entry::"]
    lines += [f"push {r}" for r in KEPT] + [f"lcall _{function}"] + [f"pop {r}" for r in reversed(KEPT)]
    return "\n".join([*lines, f"ljmp 0x{before:04X}", ""])


def make(program: pmfolder.Program, bank: int, site: int, source: Path, function: str, out: Path, *, code: int = 0xC000,
         xram: int = XRAM) -> Hook:
    here = program.bank(bank)
    if site < program.common_end:
        raise HookError(f"{site:#06x} is in the common code. It runs with either bank switched in, but your code is in one bank only")
    if site + 3 > here.end or here.closed(site, 3):
        raise HookError(f"{site:#06x} is blank, masked or beside a masked range")
    old = decode(here.code, site)
    if old.flow != "call" or old.size != 3:
        raise HookError(f"there is no `lcall` at {site:#06x} but `{old.text}`. Only a 3-byte call can be exchanged without moving code")
    out.mkdir(parents=True, exist_ok=True)
    shim = out / "entry.asm"
    shim.write_text(entry(function, old.target))
    made = build([source, shim], out / "hook", code=code, xram=xram, whole_program=False)
    if not here.free(made.base, len(made.code)):
        raise HookError(f"{len(made.code)} bytes do not fit at {made.base:#06x}: that is not blank")
    if made.areas.get("XSEG", 0) > XRAM_SIZE:
        raise HookError(f"the variables take {made.areas['XSEG']} bytes; {XRAM_SIZE} are set aside")
    call = b"\x12" + made.functions["_hook_entry"].to_bytes(2, "big")
    return Hook(program.images({bank: {site: call, made.base: made.code}}), made, old.target)


@dataclass(frozen=True)
class Seen:
    written: set[tuple[int, int]]  # (address, value) outside our own variables
    touched_ours: bool
    ours: bytes
    highest_stack: int


def watch(images: list[bytes], instructions: int, settings: list[tuple[int, int, int]], xram: int) -> Seen:
    own, written, touched = range(xram, xram + XRAM_SIZE), set(), False
    with Mcu(*images) as m:
        m.record()
        waiting = sorted(settings)
        done = 0
        while done < instructions:
            while waiting and waiting[0][0] <= done:
                _, address, value = waiting.pop(0)
                m.poke(address, value)
            step = min(CHUNK, instructions - done, waiting[0][0] - done if waiting else CHUNK)
            m.run(step)
            done += step
            for kind, address, value in m.recorded():
                if address in own:
                    # clearing all memory at the start is no use of ours
                    touched |= kind == "read" or value != 0
                elif kind == "write":
                    written.add((address, value))
        return Seen(written, touched, m.read(2, xram, XRAM_SIZE), m.highest_stack)


def setting(text: str) -> tuple[int, int, int]:
    pair, _, when = text.partition("@")
    address, _, value = pair.partition("=")
    return int(when or 0), int(address, 0), int(value, 0)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    number = lambda s: int(s, 0)  # noqa: E731
    p.add_argument("--pm", type=Path, required=True, help="folder made by `mstarfw pm extract`")
    p.add_argument("--dump", type=Path, required=True, help="the dump the folder was made from")
    p.add_argument("--bank", type=int, default=0)
    p.add_argument("--site", type=number, required=True)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--function", required=True)
    p.add_argument("--code", type=number, default=0xC000, help="address for your code")
    p.add_argument("--xram", type=number, default=XRAM, help="address for your variables")
    p.add_argument("--set", type=setting, action="append", default=[], metavar="ADDRESS=VALUE[@N]")
    p.add_argument("--run", type=int, default=4_000_000, help="instructions (default 4 million)")
    p.add_argument("--out", type=Path, default=ROOT / "out/pm8051")
    a = p.parse_args()
    try:
        program = pmfolder.load(a.pm, a.dump)
        hook = make(program, a.bank, a.site, a.source, a.function, a.out / "hook", code=a.code, xram=a.xram)
        before = watch(program.images(), a.run, a.set, a.xram)
        after = watch(hook.images, a.run, a.set, a.xram)
    except (HookError, BuildError, McuError, pmfolder.FolderError) as e:
        print(e, file=sys.stderr)
        return 1
    print(f"your code: {len(hook.made.code)} bytes at {hook.made.base:#06x}; the call at {a.site:#06x} went to {hook.called_before:#06x}")
    print(f"highest stack address: {before.highest_stack:#04x} before, {after.highest_stack:#04x} with your code")
    print(f"different (address, value) pairs written: {len(before.written)} before, {len(after.written)} with your code; "
          f"{len(before.written - after.written)} missing, {len(after.written - before.written)} new")
    names = sorted((v - a.xram, k) for k, v in hook.made.symbols.items() if a.xram <= v < a.xram + XRAM_SIZE)
    for (start, name), (end, _) in zip(names, [*names[1:], (hook.made.areas.get("XSEG", 0), "")]):
        print(f"  {name.removeprefix('_'):10} {after.ours[start:end].hex(' ')}")
    if before.touched_ours:
        print("WARNING: the program itself uses the memory of your variables. Choose another place with --xram")
        return 1
    if not any(after.ours):
        print("your function left no trace: was the call ever reached?")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
