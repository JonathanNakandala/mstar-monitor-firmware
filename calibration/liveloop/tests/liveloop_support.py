"""Shared by test_liveloop.py and test_liveloop_loop.py: the made-up monitor, blocks, and one run of the loop."""

import json

from liveloop import fake
from liveloop.controls import Controls
from liveloop.link import Link, format2
from liveloop.loop import Log, Loop

DEFAULT = format2.block({})


def shaped(gain=1000, sequence=0, **more) -> bytes:
    controls = Controls.neutral()
    return format2.with_sequence(
        Controls(controls.matrix * gain / 1024, controls.curve, controls.tables).into(format2.block(more), "reference"),
        sequence)


def link_to(monitor) -> Link:
    return Link(monitor, sleep=lambda s: None)


def run(lib, folder, mode="reference", hand=None, base=None, **panel):
    monitor = fake.Monitor(lib, mode, **panel).arm()
    meter = fake.Meter(monitor)
    if hand:
        hand(monitor, meter)
    log = Log(folder / "log.jsonl")
    try:
        return monitor, Loop(link_to(monitor), meter, log, base or DEFAULT, mode, check_seed=1).run()
    finally:
        log.close()


def entries(folder, kind=None):
    rows = [json.loads(line) for line in (folder / "log.jsonl").read_text().splitlines()]
    return [r for r in rows if kind in (None, r["kind"])]
