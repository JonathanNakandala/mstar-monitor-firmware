"""Calibrate HDR live on the live build of the Custom menu. DRY RUN unless --execute.

    PYTHONPATH=calibration poetry run python -m liveloop loop --mode reference --ccss M.ccss --out FOLDER [--execute]
    ... first --ccss M.ccss --out FOLDER [--matched] [--execute]   seven patches per test switch, beside the predictions
    ... compare --ccss M.ccss --out FOLDER [--execute]   twelve patches, every switch alone and all together
    ... settings | set NAME VALUE | stock   the Custom menu's rows (hdr, tone, hlg, look, dimming, response, highlights)
    ... table build [RUN] --out T.npz | table check T.npz --ccss M.ccss --out FOLDER [--execute]   an input table
    ... send FILE.hdr2 | status | drop | switches [six curve matched strength]   each needs --execute
    ... cube test t1|t2a|t2b|t4|off | cube send FILE | cube use | cube status     the 3D table; each needs --execute
    ... cube build FILE --coding ... --position ... --cube F.cube|--function mod:name|--identity     files only

`first`, `compare` and `loop` choose the mode themselves, note all settings with each series of readings, and put the
menu's settings back at the end or after an error.

`loop` starts from the best tables for the stored model of the monitor and writes FOLDER/readings.jsonl (every raw
reading), FOLDER/roundN.hdr2 (every round's block), FOLDER/best.hdr2 (the best round, whatever the verdict) and, only
if the final check passed, FOLDER/sector.bin for the flash step. The monitor must be armed by hand: Custom > Live
calibration, hold SELECT for 3 s. Nothing here writes flash, saves a calibration or touches CAL1 and CAL2."""

import argparse
import dataclasses
import json
import subprocess
import sys
import time
from pathlib import Path

from . import cube_cli, loop_options, mac, series, table_cli
from . import patches as sets
from .compare import CASES, compare, table
from .link import SWITCHES, TO_STOCK, Link, Stop, changes, ctl, format2
from .loop import MAX_CORRECTIONS, Log, Loop
from .settings import ROWS, Panel

CONFIRM = "WRITE HDR"
PEAKS = {"reference": 330, "zoned": 850}  # the firmware's own limits
WINDOWS_OF = {"zoned": 25.0}  # its brightness depends on the patch size; reference's is the patches' own
MEASURED = ("loop", "compare", "first")
SECONDS_PER_MESSAGE = 0.19  # one exchange with the USB bridge; estimated from the tools' waits
SECONDS_PER_PATCH = 6
SETTLE = 3.0
GAP = 1.0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="liveloop", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    table_cli.add_parser(sub)
    loop = sub.add_parser("loop")
    loop.add_argument("--mode", choices=["reference", "zoned"], default="reference")
    loop.add_argument("--peak", type=float, help=f"the signal's limit (default: {PEAKS['reference']} in reference, "
                                                       f"{PEAKS['zoned']} in zoned)")
    loop.add_argument("--window", type=float, metavar="PERCENT",
                      help="patch size for tuning and checking (default 10; zoned: 25); the window checks keep their own")
    loop.add_argument("--base", type=Path, help="a format 2 block whose other modes are kept (default: factory data)")
    loop.add_argument("--sequence", type=int, default=1, help="higher than the copy in flash")
    loop.add_argument("--start", choices=sorted(format2.START), help="the mode after power-on, once stored")
    loop.add_argument("--switches", type=names_of, default=None, metavar="six,curve,matched",
                      help="test switches kept in the mode's data while calibrating (default: those of --base)")
    loop.add_argument("--strength", type=int, choices=range(35, 51), metavar="35..50",
                      help="colour strength kept in the data; with or without --switches")
    loop_options.add(loop)
    send = sub.add_parser("send")
    send.add_argument("block", type=Path)
    send.add_argument("--table", action="append", default=[], metavar="reference=FILE|zoned=FILE", type=table_of,
                      help="a mode's 3D table (29,664 bytes), sent first and named by the block")
    send.add_argument("--app", type=Path, default=cube_cli.cube.calblock.APP, help="for stock's identity table")
    comparison = sub.add_parser("compare", help="twelve patches with every test switch off, each on alone, and all on")
    first = sub.add_parser("first", help="seven patches: nothing switched, then one switch at a time")
    first.add_argument("--matched", action="store_true", help="the matched return conversion too, last")
    for command in (first, comparison):
        command.add_argument("--mode", choices=["reference", "zoned"], default="reference")
    for command in (loop, comparison, first):
        command.add_argument("--host-scale", type=float, default=sets.HOST_SCALE)
        command.add_argument("--ccss", type=Path)
        command.add_argument("--out", type=Path)
        mac.add(command)
    switches = sub.add_parser("switches", help="test switches, until stock's next load; without a name: all off")
    switches.add_argument("on", nargs="*", metavar="|".join(SWITCHES))
    for command in (comparison, switches):
        command.add_argument("--strength", type=int, choices=range(35, 51), default=40, metavar="35..50",
                             help="of the switch `strength`, on stock's saturation slider (50: no change)")
    setting = sub.add_parser("set", help="one row of the Custom menu, read back")
    setting.add_argument("name", choices=ROWS)
    setting.add_argument("value")
    for name in ("status", "drop", "settings", "stock"):
        sub.add_parser(name)
    cube_cli.add_parsers(sub)
    for command in cube_cli.leaves(sub):
        command.add_argument("--execute", action="store_true", help="talk to the monitor (and the meter)")
    return p


def table_of(text: str) -> tuple[str, Path]:
    name, _, path = text.partition("=")
    if name not in format2.TABLE_AT or not path:
        raise argparse.ArgumentTypeError("reference=FILE or zoned=FILE")
    return name, Path(path)


def tables_of(args) -> dict[str, bytes]:
    return {name: path.read_bytes() for name, path in args.table}


def block_to_send(args) -> bytes:
    block = format2.check(args.block.read_bytes()[: format2.LENGTH])
    if not args.table:
        return block
    stock = cube_cli.stock_of(args)
    return format2.with_tables(block, {name: format2.pack_table(data, stock) for name, data in tables_of(args).items()})


def send_tables(args, link: Link) -> None:
    """Each table over, and set aside for its mode. Changes nothing in force."""
    stock = cube_cli.stock_of(args) if args.table else []
    table = cube_cli.cube.Cube(link)
    for name, data in tables_of(args).items():
        print(f"{name}: {table.send(cube_cli.cube.from_bytes(data), stock)} messages")
        table.keep(name)


def sized(read, args):
    """`read` with every patch at the run's size, but for the window checks, which are about size."""
    window = args.window or WINDOWS_OF.get(args.mode)
    if window is None:
        return read
    return lambda patch: read(patch if patch.label.endswith("%") else dataclasses.replace(patch, window=window))


def names_of(text: str) -> tuple[str, ...]:
    names = tuple(n for n in text.split(",") if n)
    wrong = set(names) - {"six", "curve", "matched"}
    if wrong:
        raise argparse.ArgumentTypeError(f"six, curve, matched (and --strength N); not {sorted(wrong)}")
    return names


def base_block(args) -> bytes:
    block = format2.check(args.base.read_bytes()[: format2.LENGTH]) if args.base else format2.block({})
    if args.start:
        block = format2.seal(block[:20] + bytes([format2.START[args.start]]) + block[21:])
    if args.switches is not None or args.strength is not None:
        block = format2.with_switches(block, args.mode, args.switches or (), args.strength)
    return format2.with_sequence(block, args.sequence)


def describe(args) -> str:
    if args.command == "cube":
        return cube_cli.describe(args)
    if args.command == "loop":
        names, strength = format2.switches_of(base_block(args), args.mode)
        patches = sets.tuning(args.host_scale)
        count = len(patches) + 2
        lines = [f"{p.label:>10}  asked {' '.join(f'{c:.4f}' for c in p.code)}  "
                 f"wanted XYZ {' '.join(f'{v:.2f}' for v in p.wanted)}" for p in patches]
        return "\n".join([*lines, loop_options.describe(args),
                          f"switches in the data: {', '.join(names) or 'none'}{f' ({strength})' if strength else ''}",
                          f"each round: {count} readings, about {count * SECONDS_PER_PATCH / 60:.1f} min; at most "
                          f"{MAX_CORRECTIONS} corrections; then {len(sets.fresh_check(args.host_scale, 0)) + len(sets.WINDOWS)} for the final check"])
    if args.command == "compare":
        patches = sets.compare_set(args.host_scale)
        count = len(patches) * len(CASES)
        return "\n".join([*(f"{p.label:>10}  asked {' '.join(f'{c:.4f}' for c in p.code)}" for p in patches),
                          f"for each of: {', '.join(CASES)}; {count} readings, about {count * SECONDS_PER_PATCH / 60:.0f} min"])
    if args.command == "first":
        cases = 4 if args.matched else 3
        count = cases * len(series.PATCHES) + cases
        return "\n".join([*(series.block(c, None) for c in ("none", "six", "curve", "matched")[:cases]),
                          f"{count} readings, about {count * SECONDS_PER_PATCH / 60:.0f} min"])
    if args.command == "send":
        block = block_to_send(args)
        count = len(changes(format2.block({}), block)) + 2
        stock = cube_cli.stock_of(args) if args.table else []
        for data in tables_of(args).values():
            count += len(cube_cli.cube.transfer(cube_cli.cube.from_bytes(data), stock, False)[2]) + 3
        held = "; ".join(f"{e} {', '.join(format2.switches_of(block, e)[0])} {format2.switches_of(block, e)[1] or ''}".strip()
                         for e in format2.ENTRIES if format2.switches_of(block, e)[0])
        return (f"CRC {format2.crc_of(block):08x}: {count} messages on the defaults, about {count * SECONDS_PER_MESSAGE:.0f} s"
                f"\nswitches in the data: {held or 'none'}")
    return "one message"


def print_switches(link: Link) -> None:
    try:
        print(link.switches().text())
    except Stop as e:
        print(e)


def meter_of(ccss: Path):
    """(read(patch), close()) of the real patch window and meter."""
    from measure import Patches, Spotread  # opens nothing at import

    window = Patches("pq")
    try:
        meter = Spotread(ccss)
    except BaseException:
        window.close()
        raise

    def read(patch: sets.Patch):
        window.send("show {} {} {} {}".format(*patch.code, patch.window))
        time.sleep(SETTLE)
        xyz = meter.read()[:3]
        window.send("black")
        time.sleep(GAP)
        return xyz

    def close():
        window.close()
        meter.close()

    return read, close


def driven_to(mode: str) -> dict[str, str]:
    return {"hdr": mode, "dimming": "auto", "response": "auto", "highlights": "auto"}


def calibrate(args, link: Link, open_meter=meter_of) -> int:
    options = loop_options.of(args)  # reads the earlier run before anything is written or sent
    args.out.mkdir(parents=True, exist_ok=True)
    log, read, close = Log(args.out / "readings.jsonl"), None, None
    done = False
    try:
        read, close = open_meter(args.ccss)
        with Panel(link).driven(log, driven_to(args.mode)):
            result = Loop(link, sized(read, args), log, base_block(args), args.mode, args.peak or PEAKS[args.mode],
                          args.host_scale, **options).run()
        done = True
    except BaseException as e:
        log.write("stopped", error=f"{type(e).__name__}: {e}")
        raise
    finally:
        if close:
            close()
        if not done:
            try:
                link.drop()
                print("The live data was dropped: the monitor uses what is stored again.")
            except (Stop, OSError) as e:
                print(f"Could not drop the live data ({e}). Disarm on the monitor, or power-cycle it.")
        log.close()
    (args.out / "best.hdr2").write_bytes(result.best.block)
    (args.out / "report.json").write_text(json.dumps({
        "verdict": result.verdict, "usable": result.usable, "crc": f"{format2.crc_of(result.best.block):08x}",
        "rounds": [vars(r.score) for r in result.rounds], "final": result.final and vars(result.final),
        "windows": result.windows, "peak": result.peak}, indent=1))
    if result.usable:
        (args.out / "sector.bin").write_bytes(format2.sector(result.best.block))
    print(f"{result.verdict}: best round {result.best.score}\nfinal check: {result.final or 'no time for it'}\n"
          f"{'sector.bin is for the flash step' if result.usable else 'NOT for flash: no sector.bin written'}. "
          "The best round stays in the monitor's memory until power-off, disarm or 30 minutes without a message; "
          "the menu's settings are as they were.")
    return 0 if result.usable else 3


def measure_switches(args, link: Link, open_meter) -> int:
    args.out.mkdir(parents=True, exist_ok=True)
    log = Log(args.out / f"{args.command}.jsonl")
    read, close = open_meter(args.ccss)
    try:
        with Panel(link).driven(log, driven_to(args.mode)):
            if args.command == "first":
                series.run(link, read, log, args.host_scale, args.matched)
            else:
                print(table(compare(link, read, log, args.host_scale, args.strength)))
    finally:
        close()
        log.close()
    return 0


def main(argv=None, transport_factory=ctl.HidTransport, open_meter=meter_of, ask=input, display=None) -> int:
    """`display()` gives the state of the Mac's HDR switch and slider; without one it is asked only for the real monitor."""
    args = parser().parse_args(argv)
    if display is None and transport_factory is ctl.HidTransport:
        display = mac.read_status
    if args.command == "table":
        return table_cli.main(args, transport_factory, open_meter, ask, display)
    if args.command == "switches" and not set(args.on) <= SWITCHES.keys():
        print(f"the switches are: {', '.join(SWITCHES)}")
        return 2
    if args.command == "cube" and args.action == "build":
        return cube_cli.build(args)
    if not args.execute:
        print(describe(args))
        print("DRY RUN: nothing opened, nothing sent.")
        return 0
    if args.command in MEASURED and not (args.ccss and args.out):
        print("--ccss and --out are needed")
        return 2
    if (args.command in (*MEASURED, "send", "set", "stock") or cube_cli.writes(args)) and ask(f"Type {CONFIRM} to continue: ") != CONFIRM:
        print("not confirmed")
        return 2
    if args.command in MEASURED and display:
        try:
            mac.check(args.host_scale, args.slider, display)
        except Stop as e:
            print(f"STOPPED: {e}")
            return 1
    transport = transport_factory()
    awake = subprocess.Popen(["caffeinate", "-d"]) if transport_factory is ctl.HidTransport else None
    try:
        link = Link(transport)
        if args.command == "loop":
            return calibrate(args, link, open_meter)
        if args.command == "cube":
            return cube_cli.run(args, link)
        if args.command in MEASURED:
            return measure_switches(args, link, open_meter)
        if args.command == "send":
            block = block_to_send(args)
            new = args.table or any(format2.switches_of(block, e)[0] for e in format2.ENTRIES)
            if new and Panel(link).identity().build != "live":
                raise Stop("switches or tables in the data need build C3: this monitor's firmware would refuse the block")
            send_tables(args, link)
            print(link.send(block), "messages;", link.confirm())
            print_switches(link)
        elif args.command == "switches":
            print(link.switch(sum(SWITCHES[name] for name in set(args.on)), args.strength))
        elif args.command == "settings":
            print(Panel(link).identity(), Panel(link).get().text(), sep="\n")
            print_switches(link)
        elif args.command == "set":
            print(Panel(link).set(args.name, args.value).text())
        elif args.command == "stock":
            link.order(TO_STOCK)
            print(Panel(link).get().text())
        elif args.command == "drop":
            print(link.drop())
        else:
            print(link.status())
            print_switches(link)
        return 0
    except Stop as e:
        print(f"STOPPED: {e}")
        return 1
    finally:
        if awake:
            awake.terminate()
        transport.close()


if __name__ == "__main__":
    sys.exit(main())
