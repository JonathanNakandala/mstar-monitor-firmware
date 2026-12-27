"""Show, read, correct, send, confirm, repeat: the rounds and their stop rules.

The first tables are the best ones for the stored model of the monitor (stock_path.py). Each round's readings then say
what is still wrong, the model, fitted again to them, says what a change of the tables does about it (solve.py). The
status is asked every few patches, so that readings of a monitor that lost the data do not count."""

import secrets
import time
from dataclasses import dataclass, replace

import numpy as np

from . import patches as sets
from .colour import itp, pq_nits
from .controls import Controls
from .guard import Guard, Log, TimeUp, take
from .link import SWITCHES, Link, Stop, format2
from .model import delta_e_2000_abs, delta_e_itp
from .record import WEIGHT, Earlier
from .settings import Panel
from .solve import around, choose, open_controls
from .stock_path import Condition, Group, StockPath, errors, fit

MAX_CORRECTIONS = 5
DRIFT = 0.03
GREY_WEIGHT = 12.0
SHARE = 0.8  # of what the readings say is wrong
WHITE_2000 = 203  # cd/m2: HDR reference white
EDGE_RANK = 0.2  # of the colours outside the panel in the choice of the best round
NOISE = 0.5  # a round worse by less than this is not counted as worse
PASS = "pass"
GOOD_ENOUGH = "good enough"
GAVE_UP = "gave up"
OUT_OF_TIME = "out of time"


@dataclass(frozen=True)
class Score:
    average: float  # over everything that counts: colours and greys (from 5 cd/m2) the panel can show
    grey: float
    grey_worst: float
    colour: float
    colour_worst: float
    # colours outside what the panel can show: delta E to the colour itself, and to the nearest one the panel can show
    edge: float = 0.0
    edge_worst: float = 0.0
    edge_left: float = 0.0
    dark: float = 0.0  # below 4.5 cd/m2: delta E to the nearest the panel can show; no limit
    # delta E 2000 beside it, white at 203 cd/m2: less strict with black under dark colours
    colour_2000: float = 0.0
    edge_2000: float = 0.0

    @property
    def passed(self) -> bool:
        return self.grey <= 3 and self.grey_worst <= 5 and self.colour <= 5 and self.colour_worst <= 10

    def rank(self, grey_weight: float) -> float:
        """Smaller is better."""
        return self.average + EDGE_RANK * self.edge_left + (self.grey + 0.3 * self.grey_worst if grey_weight > 4 else 0)


@dataclass(frozen=True)
class Round:
    block: bytes
    controls: Controls
    score: Score


@dataclass(frozen=True)
class Result:
    verdict: str
    best: Round
    rounds: list[Round]
    final: Score | None  # None: no time for it
    windows: dict[str, float]  # share of the white at 10 %
    peak: float  # asked for

    @property
    def usable(self) -> bool:
        return self.final is not None and self.final.passed


class Loop:
    """`read(patch)` shows a patch and returns its XYZ. `base` keeps the other modes' entries, sequence and start mode.

    `held`: switches set by message after every send, for a build whose data carries none; `held_strength` with them.
    `minutes`: no patch is started after that long. `earlier`: the rounds of an earlier run (record.earlier)."""

    def __init__(self, link: Link, read, log: Log, base: bytes, mode: str = "reference", peak: float = 330,
                 scale: float = sets.HOST_SCALE, *, model: StockPath | None = None, held: tuple[str, ...] = (),
                 held_strength: int | None = None, grey_weight: float = GREY_WEIGHT, minutes: float | None = None,
                 earlier: Earlier | None = None, check_seed: int | None = None, clock=time.monotonic):
        if mode not in ("reference", "zoned"):
            raise Stop("the loop knows the two Reference modes; Pleasing is a look, not a target")
        self.link, self.log, self.base = link, log, base
        self.mode, self.peak, self.scale = mode, peak, scale
        self.stored = model or StockPath.load()
        self.grey_weight, self.earlier = grey_weight, earlier
        self.menu = Panel(link)
        self.check_seed = secrets.randbelow(1_000_000) if check_seed is None else check_seed
        self.number = 0
        self.guard = Guard(link, read, log)
        self.guard.mode, self.guard.clock = mode, clock
        names = set(held) | ({"strength"} if held_strength else set())
        self.guard.mask = sum(SWITCHES[n] for n in names)
        self.guard.strength = held_strength or 40
        self.guard.deadline = clock() + 60 * minutes if minutes else None

    # ---- one step each

    def read(self, patch: sets.Patch) -> tuple[float, float, float]:
        return self.guard.read(patch, round=self.number)

    def condition(self) -> Condition:
        """What the model has to know about the switches in force."""
        of = getattr(format2, "switches_of", None)
        names, strength = of(self.guard.block, self.mode) if of else ((), 0)
        held = {n for n, bit in SWITCHES.items() if self.guard.mask & bit}
        if "strength" in held:
            strength = self.guard.strength
        return Condition(strength if "strength" in held | set(names) else 50, "curve" in held | set(names))

    def load(self, block: bytes, why: str) -> None:
        """Sends `block` and waits until stock's tables carry it; whole and once more if they do not."""
        self.guard.block = block
        for attempt in ("changes", "whole"):
            if attempt == "whole":
                self.link.drop()
            messages = self.link.send(block)
            status = self.link.confirm()
            if status:
                self.switches_on(block)
            self.log.write("sent", round=self.number, why=why, what=attempt, messages=messages,
                           crc=f"{format2.crc_of(block):08x}", applied=status is not None)
            if status:
                if self.guard.mask:  # by hand replaces the data's own, so those are named too
                    self.link.switch(self.guard.mask | self.guard.data_switches(), self.guard.strength)
                return
        raise Stop("the monitor holds the data but does not show it")

    def switches_on(self, block: bytes) -> None:
        """The registers carry the switches the block asks for."""
        wanted = format2.switches_of(block, self.mode)[0]
        now = self.link.status()
        have = tuple(n for n, bit in SWITCHES.items() if now.switches & bit)
        if have != wanted:
            raise Stop(f"the switches on the monitor are {have or 'off'}, the data says {wanted or 'none'}")

    def put(self, controls: Controls, why: str) -> bytes:
        """Loads `controls` for this round and writes the block to the run's folder."""
        block = controls.into(self.base, self.mode)
        name = f"round{self.number}.hdr2"
        (self.log.folder / name).write_bytes(block)
        self.load(block, why)
        c = self.condition()
        self.log.write("tables", round=self.number, file=name, mode=self.mode, strength=c.strength, curve_off=c.curve_off,
                       matrix=controls.matrix.tolist())
        return block

    def readings(self, block: bytes, patches: list[sets.Patch]) -> np.ndarray:
        """The round's patches between two whites. A white that moved means a drift: load again once."""
        self.menu.note(self.log, f"round {self.number}")
        for attempt in (1, 2):
            first = self.guard.count + 1
            before = self.read(sets.white(self.scale))
            seen = [self.read(p) for p in patches]
            after = self.read(sets.white(self.scale))
            self.guard.check()
            moved = max(abs(a / b - 1) for a, b in zip(after, before, strict=True))
            if moved <= DRIFT:
                return np.array(seen)
            self.log.write("white moved", round=self.number, moved=moved, attempt=attempt)
            self.log.write("invalid", readings=list(range(first, self.guard.count + 1)), error="the white moved")
            if attempt == 1:
                self.link.current = None
                self.link.drop()
                self.load(block, "white moved")
        raise Stop(f"twice in a round the white moved ({moved:.1%})")

    def score(self, patches: list[sets.Patch], seen) -> Score:
        wanted = np.array([p.wanted for p in patches])
        error = delta_e_itp(np.asarray(seen), wanted)
        grey = np.array([p.grey for p in patches])
        inside = self.panel.reach(wanted, below=0.002, above=1.002)
        dark = pq_nits(np.array([p.wire for p in patches])).max(axis=1) < sets.DARK
        counts, out = inside & ~dark, ~grey & ~inside & ~dark
        g, c, edge = error[grey & counts], error[~grey & counts], error[out]
        left = delta_e_itp(np.asarray(seen), self.panel.nearest(wanted))
        other = delta_e_2000_abs(np.asarray(seen), wanted, WHITE_2000)
        mean, worst = (lambda v, f=f: float(f(v)) if len(v) else 0.0 for f in (np.mean, np.max))
        return Score(float(error[counts].mean()), *(f(v) for v in (g, c, edge) for f in (mean, worst)),
                     mean(left[out]), mean(left[dark]), mean(other[~grey & counts]), mean(other[out]))

    # ---- the tables

    def corrected(self, model: StockPath, last: Group, others: list[sets.Patch], train: list[sets.Patch]) -> Controls:
        """From the tables that were measured: what was read, and the model only for the change."""
        miss = itp(last.XYZ) - itp(model.show(last.codes, last.controls, last.condition))
        codes = np.array([p.wire for p in train + others])
        shift = around(codes, last.codes, miss)
        if train:
            shift[: len(train)] = miss  # read as they are: exact
        controls, expected = choose(model, last.controls, codes, [p.wanted for p in train + others], last.condition,
                                    shift=SHARE * shift, grey_weight=self.grey_weight, hold=0.7, peak=self.peak)
        self.log.write("solved", round=self.number, expected=float(np.mean(expected)))
        return controls

    # ---- the whole

    def start(self) -> None:
        if format2.switches_of(self.base, self.mode)[0] and self.menu.identity().build != "live":
            raise Stop("switches in the data need build C3: this monitor's firmware would refuse the block")
        status = self.link.status()
        if status.state == "disarmed":
            raise Stop("not armed")
        if status.mode != self.mode or not status.shown:
            raise Stop(f"choose {self.mode} in the menu, with an HDR picture on (now {status.mode}, HDR {status.hdr})")
        if status.uniform != (self.mode == "reference"):
            raise Stop(f"the backlight is {'uniform' if status.uniform else 'dimming by zones'}: set Backlight > Dimming "
                       "to Auto in the menu")

    def run(self) -> Result:
        self.start()
        train = sets.tuning(self.scale)
        others = sets.mixes(self.scale, 90, 5)
        wide = sets.round_set(self.scale) + others
        groups = list(self.earlier.groups) if self.earlier else []
        # the block is loaded before the black reading, so its first tables come from the stored black
        self.guard.block = self.base
        self.panel = model = self.stored
        if groups:
            model = fit(groups, self.stored, self.stored.p, steps=25)
            last = groups[self.earlier.best]
            self.guard.block = last.controls.into(self.base, self.mode)
            controls = self.corrected(model, replace(last, condition=self.condition()), wide, [])
        else:
            controls, expected = choose(model, open_controls(model), [p.wire for p in wide], [p.wanted for p in wide],
                                        self.condition(), grey_weight=self.grey_weight, hold=0.2, peak=self.peak)
            self.log.write("solved", round=0, expected=float(np.mean(expected)))
        block = self.put(controls, "the stored model's best" if not groups else "from the earlier run")
        black = self.read(sets.setup(self.scale)[0])
        self.stored = self.stored.with_black(black)
        self.panel = model = model.with_black(black)
        rounds, worse, verdict, took = [], 0, GAVE_UP, 0.0
        while True:
            began = self.guard.clock()
            try:
                seen = self.readings(block, train)
            except TimeUp:
                if not rounds:
                    raise
                verdict = OUT_OF_TIME
                break
            took = self.guard.clock() - began
            group = Group(np.array([p.wire for p in train]), controls, seen, self.condition(), WEIGHT)
            groups.append(group)
            model = fit(groups, replace(model, black=self.stored.black), self.stored.p, steps=25)
            score = self.score(train, seen)
            rounds.append(Round(block, controls, score))
            rank = score.rank(self.grey_weight)
            self.log.write("round", round=self.number, crc=f"{format2.crc_of(block):08x}", rank=rank,
                           unexplained=float(errors(model, group).mean()), **vars(score), passed=score.passed)
            if rank == min(r.score.rank(self.grey_weight) for r in rounds):
                (self.log.folder / "best.hdr2").write_bytes(block)
            if score.passed:
                verdict = PASS
                break
            if len(rounds) > 1:
                gain = min(r.score.rank(self.grey_weight) for r in rounds[:-1]) - rank
                worse = worse + 1 if gain < -NOISE else 0
                if -NOISE <= gain < 0.5 and len(rounds) > 2:
                    verdict = GOOD_ENOUGH
                    break
                if worse == 2:
                    break
            if self.number == MAX_CORRECTIONS:
                break
            if self.guard.deadline is not None and self.guard.clock() + 2 * took > self.guard.deadline:
                verdict = OUT_OF_TIME  # no room for another round and the final check
                break
            self.number += 1
            controls = self.corrected(model, group, others, train)
            block = self.put(controls, "correction")
        best = min(rounds, key=lambda r: r.score.rank(self.grey_weight))
        if best.block != block:
            self.load(best.block, "back to the best round")
        return self.finish(verdict, best, rounds)

    def finish(self, verdict: str, best: Round, rounds: list[Round]) -> Result:
        self.number = -1  # the final check
        final, windows = None, {}
        try:
            self.menu.note(self.log, "final check")
            patches = sets.fresh_check(self.scale, self.check_seed)
            final = self.score(patches, [self.read(p) for p in patches])
            whites = {p.label: self.read(p)[1] for p in sets.window_whites(self.scale)}
            windows = {k: v / whites["white 10 %"] for k, v in whites.items()}
        except TimeUp:
            final = None
        self.guard.check()
        self.log.write("final", verdict=verdict, **(vars(final) if final else {}), passed=bool(final and final.passed),
                       windows=windows, peak=self.peak, check_seed=self.check_seed)
        return Result(verdict, best, rounds, final, windows, self.peak)


def _grey_check(scale: float) -> list[sets.Patch]:
    """Greys between the loop's own levels."""
    return [sets.patch(f"between{n}", (1, 1, 1), n, scale) for n in (8, 20, 48, 100, 180, 280)]


__all__ = ["DRIFT", "GAVE_UP", "GOOD_ENOUGH", "OUT_OF_TIME", "PASS", "Guard", "Log", "Loop", "Result", "Score", "TimeUp", "take"]
