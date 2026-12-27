"""Build the 3D tables of the Dell UP2718Q from readings, score one, or measure one.

    PYTHONPATH=calibration python -m tables score reference
    PYTHONPATH=calibration python -m tables build reference --out reference.table
    PYTHONPATH=calibration python -m tables measure reference --table reference.table --seed 7 --ccss M.ccss --out RUN [--execute]

`build` and `score` use the recorded readings and open nothing. `measure` is a dry run without --execute; it writes the
monitor's working memory only."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from liveloop import cube, mac
from liveloop.__main__ import meter_of
from liveloop.link import ctl
from liveloop.patches import HOST_SCALE

from . import common, reference, zoned
from . import measure as measuring

MODES = {"reference": reference, "zoned": zoned}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tables", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="a table from the recorded readings and your own")
    build.add_argument("--out", type=Path, help="the table file for the monitor (29,664 bytes); needs --app")
    score = sub.add_parser("score", help="delta E ITP of the readings that checked the published table, or of your own")
    measure = sub.add_parser("measure", help="read 87 new colours through a table")
    for command in (build, score, measure):
        command.add_argument("mode", choices=MODES)
    build.add_argument("--run", type=Path, action="append", default=[], metavar="RUN.json", help="readings of `measure` to add; repeatable")
    build.add_argument("--only", action="store_true", help="use the --run files alone, not the recorded readings")
    score.add_argument("--run", type=Path, metavar="RUN.json")
    measure.add_argument("--table", type=Path, required=True)
    measure.add_argument("--seed", type=int, required=True, help="another number gives other colours")
    measure.add_argument("--ccss", type=Path)
    measure.add_argument("--out", type=Path, help="a new folder for the readings")
    measure.add_argument("--execute", action="store_true", help="talk to the monitor and the meter")
    measure.set_defaults(host_scale=HOST_SCALE)
    mac.add(measure)
    for command in (build, measure):
        command.add_argument("--app", type=Path, default=cube.calblock.APP,
                             help="the unpacked application of your own firmware (stock's identity table)")
    return p


def build(args) -> int:
    runs = [] if args.only else common.recorded(args.mode)[0]
    for path in args.run:
        runs += [common.Run.of(r) for r in json.loads(path.read_text())["runs"]]
    if not runs:
        print("no readings: --only needs --run")
        return 2
    stock, real = common.identity(args.app)
    if args.out and not real:
        print(f"{args.app} is not there. Without it the order of the entries in the monitor is not known: leave out --out "
              "to build the table and see its numbers.")
        return 2
    table, held, front = MODES[args.mode].build(runs, stock)
    print(f"{sum(len(r.asked) for r in runs)} readings of {len(runs)} runs; {held} points held back by the monitor's rule")
    size = np.abs(table.offsets).max(axis=0)
    print("largest change of Y, Cb, Cr: " + ", ".join(f"{v:.3f}" for v in size))
    if args.out:
        args.out.write_bytes(cube.to_bytes(table.words(stock)[0]))
        print(args.out)
    return 0


def score(args) -> int:
    runs, check = common.recorded(args.mode)
    if args.run:
        check = json.loads(args.run.read_text())["check"]
    data = common.scored(check)
    scores = reference.score(*data) if args.mode == "reference" else zoned.score(*data, runs)
    print(f"{args.mode}, delta E ITP\n{common.text(scores)}")
    return 0


def main(argv=None, transport_factory=ctl.HidTransport, open_meter=meter_of, ask=input, display=None) -> int:
    args = parser().parse_args(argv)
    if args.command == "build":
        return build(args)
    if args.command == "score":
        return score(args)
    if display is None and transport_factory is ctl.HidTransport:
        display = mac.read_status
    return measuring.main(args, MODES[args.mode].GAIN, transport_factory, open_meter, ask, display)


if __name__ == "__main__":
    sys.exit(main())
