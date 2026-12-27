"""Reading back a run of the loop from its folder: the readings that count, and the tables each was taken with."""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .controls import Controls
from .link import Stop, format2
from .stock_path import Condition, Group

READINGS = "readings.jsonl"
WEIGHT = 1.5  # of a session's readings in the fit, beside the stored model's prior


@dataclass(frozen=True)
class Earlier:
    groups: list[Group]  # one a round, in the order measured
    best: int  # index into `groups` of the tables to go on from


def rows(folder: Path) -> list[dict]:
    path = folder / READINGS
    if not path.exists():
        raise Stop(f"{folder}: no {READINGS}")
    return [json.loads(line) for line in path.read_text().splitlines()]


def valid(all_rows: list[dict]) -> list[dict]:
    """The readings no `invalid` line has taken back."""
    gone = {n for r in all_rows if r["kind"] == "invalid" for n in r["readings"]}
    return [r for r in all_rows if r["kind"] == "reading" and r.get("n") not in gone]


def earlier(folder: Path) -> Earlier:
    """Rounds of a run of this loop; the final check's readings stay out, so that its colours remain unseen."""
    everything = rows(folder)
    tables = {r["round"]: r for r in everything if r["kind"] == "tables"}
    ranks = {r["round"]: r["rank"] for r in everything if r["kind"] == "round"}
    readings = [r for r in valid(everything) if r.get("round", -1) >= 0 and r["label"] != "black"]
    groups, numbers = [], []
    for number, held in sorted(tables.items()):
        mine = [r for r in readings if r["round"] == number]
        if number < 0 or len(mine) < 8:
            continue
        block = format2.check((folder / held["file"]).read_bytes()[: format2.LENGTH])
        groups.append(Group(np.array([r["wire"] for r in mine]), Controls.from_block(block, held["mode"]),
                            np.array([r["XYZ"] for r in mine]), Condition(held["strength"], held["curve_off"]), WEIGHT))
        numbers.append(number)
    if not groups:
        raise Stop(f"{folder}: no round to go on from")
    scored = [n for n in numbers if n in ranks]
    return Earlier(groups, numbers.index(min(scored, key=ranks.get)) if scored else len(groups) - 1)
