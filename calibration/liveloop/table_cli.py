"""The `table` command: build an input table offline, and measure one with the Mac applying it to the patches."""

import json
import subprocess
from pathlib import Path

import numpy as np
import p3

from . import mac, record
from . import patches as sets
from . import table as tables
from .colour import itp
from .controls import Controls
from .guard import Guard, Log
from .link import SWITCHES, Link, Stop, ctl, format2
from .loop_options import names
from .model import delta_e_itp
from .settings import Panel
from .solve import open_controls
from .stock_path import Condition, StockPath, fit

MODE = "reference"


def add_parser(sub) -> None:
    t = sub.add_parser("table", help="an input table from the model: build (files only), check (measures through it)")
    t.add_argument("action", choices=["build", "check"])
    t.add_argument("source", nargs="?", type=Path, help="build: a run of the loop to fit to; check: the table file")
    t.add_argument("--out", type=Path, help="build: the table file (.npz); check: the folder of the readings")
    t.add_argument("--size", type=int, default=17, help="nodes an axis")
    t.add_argument("--axes", choices=tables.AXES, default="gamma22")
    t.add_argument("--method", choices=tables.METHODS, default="fitted")
    t.add_argument("--interpolation", choices=tables.INTERPOLATIONS, default="tetrahedral")
    t.add_argument("--peak", type=float, default=330)
    t.add_argument("--block", type=Path, help="the tables behind the input table (default: matrix from --saturation, --gain)")
    t.add_argument("--saturation", type=float, default=1.3)
    t.add_argument("--gain", type=float, default=1.35)
    t.add_argument("--hold", type=names, default=("six",), help="switches in force behind the table (default: six)")
    t.add_argument("--hold-strength", type=int, choices=range(35, 51), default=35, metavar="35..50")
    t.add_argument("--ccss", type=Path)
    t.add_argument("--host-scale", type=float, default=sets.HOST_SCALE)
    mac.add(t)


def front_of(args) -> tables.Front:
    """The stored model, fitted to the run if one is given, and the tables behind the input table."""
    model = StockPath.load()
    run = record.earlier(args.source) if args.source else None
    if run:
        model = fit(run.groups, model, model.p)
    if args.block:
        controls = Controls.from_block(format2.check(args.block.read_bytes()[: format2.LENGTH]), MODE)
    else:
        controls = open_controls(model, args.saturation, args.gain)
    condition = Condition(args.hold_strength, "curve" in args.hold)
    same = [g for g in (run.groups if run else []) if g.condition == condition and all(
        np.allclose(a, b, atol=1e-3) for a, b in ((g.controls.matrix, controls.matrix), (g.controls.curve, controls.curve),
                                                  (g.controls.tables, controls.tables)))]
    if not same:
        return tables.Front(model, controls, condition)
    at = np.concatenate([g.codes for g in same])
    miss = np.concatenate([itp(g.XYZ) - itp(model.show(g.codes, controls, condition)) for g in same])
    return tables.Front(model, controls, condition, at, miss)


def summary(e: np.ndarray, grey: np.ndarray) -> str:
    def part(x):
        return f"{x.mean():.2f}/{x.max():.1f}" if len(x) else "-"

    return (f"average/worst: all {part(e)}, greys {part(e[grey])}, colours {part(e[~grey])}; "
            f"95 % under {np.percentile(e, 95):.1f}")


def build(args) -> int:
    if not args.out:
        print("--out is needed")
        return 2
    front = front_of(args)
    table = tables.build(front, args.size, args.axes, args.method, args.interpolation, args.peak)
    patches = tables.check_patches(front.model, args.host_scale)
    expected = tables.predict(table, front, patches)
    grey = np.array([p.grey for p in patches])
    mask = sum(SWITCHES[n] for n in set(args.hold) | {"strength"})
    block = front.controls.into(format2.block({}), MODE)
    with args.out.open("wb") as file:
        np.savez(file, nodes=table.nodes.astype(np.float32), block=np.frombuffer(block, np.uint8), expected=expected,
                 meta=json.dumps({"axes": table.axes, "peak": table.peak, "interpolation": table.interpolation,
                                  "method": args.method, "mask": mask, "strength": args.hold_strength}))
    print(f"{args.out}: {args.size}x{args.size}x{args.size}, axes {args.axes}, {args.method}, {args.interpolation}; "
          f"{'corrected by the run' if front.at is not None else 'the model alone'}")
    print(f"predicted on {len(patches)} colours it was not fitted to, delta E ITP {summary(expected, grey)}")
    return 0


def load(path: Path) -> tuple[tables.InputTable, bytes, dict]:
    data = np.load(path)
    meta = json.loads(str(data["meta"]))
    table = tables.InputTable(data["nodes"].astype(float), meta["axes"], meta["peak"], meta["interpolation"])
    return table, format2.check(data["block"].tobytes()), meta


def through(table: tables.InputTable, patch: sets.Patch, scale: float) -> sets.Patch:
    """What the program is asked for so that the table's signal reaches the monitor."""
    q = table.apply(patch.wire)[0]
    code = tuple(p3.quantise(p3.nits_to_pq(p3.pq_to_nits(float(v)) / scale)) for v in q)
    wire = tuple(p3.nits_to_pq(min(p3.pq_to_nits(c) * scale, 10000)) for c in code)
    return sets.Patch(patch.label, code, wire, patch.window, patch.grey)


def check(args, link: Link, read, patches) -> int:
    table, block, meta = load(args.source)
    args.out.mkdir(parents=True, exist_ok=True)
    log = Log(args.out / record.READINGS)
    try:
        guard = Guard(link, read, log)
        guard.block, guard.mask, guard.strength, guard.mode = block, meta["mask"], meta["strength"], MODE
        with Panel(link).driven(log, {"hdr": MODE, "dimming": "auto", "response": "auto", "highlights": "auto"}):
            link.send(block)
            if not link.confirm():
                raise Stop("the monitor holds the data but does not show it")
            link.switch(guard.mask, guard.strength)
            guard.check()
            seen = np.array([guard.read(through(table, p, args.host_scale), round=0, through="table") for p in patches])
            guard.check()
        e = delta_e_itp(seen, np.array([p.wanted for p in patches]))
        grey = np.array([p.grey for p in patches])
        worst = [(patches[i].label, round(float(e[i]), 1)) for i in np.argsort(-e)[:5]]
        log.write("table", errors=e.tolist(), labels=[p.label for p in patches])
        print(f"read through the table, delta E ITP {summary(e, grey)}; worst {worst}")
    finally:
        log.close()
    return 0


def main(args, transport_factory, open_meter, ask, display=None) -> int:
    from .__main__ import CONFIRM, SECONDS_PER_PATCH

    if args.action == "build":
        return build(args)
    if not args.source:
        print("the table file is needed")
        return 2
    patches = tables.check_patches(StockPath.load(), args.host_scale)
    if not args.execute:
        print(f"{len(patches)} patches through {args.source}, about {len(patches) * SECONDS_PER_PATCH / 60:.0f} min")
        print("DRY RUN: nothing opened, nothing sent.")
        return 0
    if not (args.ccss and args.out):
        print("--ccss and --out are needed")
        return 2
    if ask(f"Type {CONFIRM} to continue: ") != CONFIRM:
        print("not confirmed")
        return 2
    if display:
        try:
            mac.check(args.host_scale, args.slider, display)
        except Stop as e:
            print(f"STOPPED: {e}")
            return 1
    transport = transport_factory()
    awake = subprocess.Popen(["caffeinate", "-d"]) if transport_factory is ctl.HidTransport else None
    close = None
    try:
        link = Link(transport)
        read, close = open_meter(args.ccss)
        return check(args, link, read, patches)
    except Stop as e:
        print(f"STOPPED: {e}")
        return 1
    finally:
        if close:
            close()
        if awake:
            awake.terminate()
        transport.close()
