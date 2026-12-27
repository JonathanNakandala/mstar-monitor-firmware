"""Read fresh colours through a 3D table on the monitor. Working memory only; the menu's settings are put back at the end.

The table is sent beside the data and chosen by message, so nothing stored is touched and a power cycle forgets it."""

import json
import subprocess
from pathlib import Path

import numpy as np
from liveloop import cube
from liveloop.__main__ import CONFIRM, SECONDS_PER_PATCH, driven_to
from liveloop.cube_axis import GridTable
from liveloop.guard import Guard, Log
from liveloop.link import Link, Stop, ctl, format2
from liveloop.mac import check as check_display
from liveloop.settings import Panel
from liveloop.stock_path import StockPath

from . import common


def run(link: Link, read, log: Log, mode: str, gain: float, words: cube.Words, stock: cube.Words, seed: int) -> tuple[common.Run, list[dict]]:
    """(the run, for building the next table; its readings with labels, for the score)."""
    near, rest = common.run_patches(mode, seed)
    patches = near + rest
    block = common.controls(StockPath.load(), gain).into(format2.block({}), mode)
    guard, table = Guard(link, read, log), cube.Cube(link)
    guard.block, guard.mask, guard.strength, guard.mode = block, common.MASK, common.STRENGTH, mode
    with Panel(link).driven(log, driven_to(mode)):
        link.send(block)
        if not link.confirm():
            raise Stop("the monitor holds the data but does not show it")
        table.send(words, stock)
        try:
            table.select("sent", with_mode=True)
            page = table.confirm("sent")
            if page.reason != "applied" or page.taken != cube.HELD[6]:
                raise Stop(f"the table is not in use: {page.reason}")
            link.switch(guard.mask, guard.strength)
            link.sleep(2)
            guard.check()
            XYZ = np.array([guard.read(p, round=0, through="3D table") for p in patches])
            guard.check()
            if table.status().taken != cube.HELD[6]:
                raise Stop("the table went out of use during the readings; they do not count")
        finally:
            table.select("off")
    asked = np.array([p.wire for p in patches])
    sent = GridTable.of(words, stock).apply(asked)
    rows = [{"label": p.label, "asked": list(p.wire), "XYZ": xyz.tolist()} for p, xyz in zip(patches, XYZ, strict=True)]
    return common.Run(f"seed {seed}", asked, sent, XYZ, gain), rows


def main(args, gain: float, transport_factory, open_meter, ask, display) -> int:
    near, rest = common.run_patches(args.mode, args.seed)
    count = len(near) + len(rest)
    if not args.execute:
        print(f"{count} patches through {args.table}, about {count * SECONDS_PER_PATCH / 60:.0f} min")
        print("DRY RUN: nothing opened, nothing sent.")
        return 0
    if not (args.ccss and args.out):
        print("--ccss and --out are needed")
        return 2
    stock, real = common.identity(args.app)
    if not real:
        print(f"{args.app} is not there: a table can only be sent with stock's own beside it")
        return 2
    words = cube.check(cube.from_bytes(args.table.read_bytes()), stock)
    if ask(f"Type {CONFIRM} to continue: ") != CONFIRM:
        print("not confirmed")
        return 2
    awake = transport = close = log = None
    try:
        if display:
            check_display(args.host_scale, args.slider, display)
        transport = transport_factory()
        if transport_factory is ctl.HidTransport:
            awake = subprocess.Popen(["caffeinate", "-d"])
        read, close = open_meter(args.ccss)
        args.out.mkdir(parents=True, exist_ok=True)
        log = Log(args.out / "readings.jsonl")
        result, rows = run(Link(transport), read, log, args.mode, gain, words, stock, args.seed)
    except Stop as e:
        print(f"STOPPED: {e}")
        return 1
    finally:
        if close:
            close()
        if log:
            log.close()
        if awake:
            awake.terminate()
        if transport:
            transport.close()
    path = Path(args.out) / "run.json"
    path.write_text(json.dumps({"runs": [result.data()], "check": rows}) + "\n")
    print(f"{path}: add it to the next table with --run, or score it with `score {args.mode} --run`")
    return 0
