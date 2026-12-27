"""List, search and disassemble the functions of your own standby program.

    poetry run mstarfw pm extract YOUR_DUMP private/pm
    poetry run python pm8051/pm_explore.py functions private/pm            all functions, as a table
    poetry run python pm8051/pm_explore.py show private/pm 0x1234          one function, with who calls it
    poetry run python pm8051/pm_explore.py show private/pm 0x9000 --bank 1

The output is made from your dump: keep it to yourself. It only reads files, and leaves out what is masked.
"""

import argparse
import sys
from pathlib import Path

import pmfolder
from mcu8051 import McuError
from pmflow import Explorer, Place


def name(place: Place, common_end: int) -> str:
    return f"{'common' if place[1] < common_end else f'bank{place[0]}'}:{place[1]:04X}"


def functions(e: Explorer) -> list[str]:
    end = e.program.common_end
    called = {}
    for f in e.functions.values():
        for place in f.calls.values():
            called[place] = called.get(place, 0) + 1
    rows = ["function\tbytes\tinstructions\tcalled_from\tcalls"]
    rows += [f"{name(p, end)}\t{f.size}\t{len(f.body)}\t{called.get(p, 0)}\t{len(f.calls)}" for p, f in sorted(e.functions.items())]
    return rows


def show(e: Explorer, place: Place) -> list[str]:
    end, f = e.program.common_end, e.functions[place]
    callers = e.callers(place)
    rows = [f"{name(place, end)}: {f.size} bytes, {len(f.body)} instructions"]
    rows.append("called from: " + (", ".join(f"{name(p, end)} at {site:04X}" for p, site in callers) or "no call found"))
    targets = {i.target for i in f.body.values() if i.flow in ("branch", "jump")}
    expected = None
    for at in sorted(set(f.body) | set(f.notes)):
        if expected is not None and at != expected:
            rows.append("")
        i, note = f.body.get(at), f.notes.get(at, "")
        if i is None:
            rows.append(f"  {at:04X}  ; {note}")
            expected = None
            continue
        comment = [f"-> {name(f.calls[at], end)}"] if at in f.calls else []
        comment += [note] if note else []
        rows.append(f"{'>' if at in targets else ' '} {at:04X}  {i.text:26}{'; ' + ', '.join(comment) if comment else ''}".rstrip())
        expected = at + i.size
    return rows


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=("functions", "show"))
    p.add_argument("folder", type=Path, help="made by `mstarfw pm extract`")
    p.add_argument("address", nargs="?", type=lambda s: int(s, 0))
    p.add_argument("--bank", type=int, default=0)
    a = p.parse_args()
    if a.what == "show" and a.address is None:
        p.error("show needs an address")
    try:
        e = Explorer(pmfolder.load(a.folder))
        e.follow()
    except (pmfolder.FolderError, McuError) as err:
        print(err, file=sys.stderr)
        return 1
    if a.what == "functions":
        print("\n".join(functions(e)))
        print(f"{len(e.functions)} functions" + (f". {e.program.left_out}" if e.program.left_out else ""), file=sys.stderr)
        return 0
    place = e.place(a.bank, a.address)
    if place not in e.functions:
        inside = [name(q, e.program.common_end) for q, f in e.functions.items() if q[0] == place[0] and a.address in f.body]
        hint = f" It is inside {', '.join(sorted(inside)[:5])}" if inside else ""
        print(f"no function found at {a.address:#06x}.{hint}", file=sys.stderr)
        return 1
    print("\n".join(show(e, place)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
