"""The patches of the loop: P3 colours and greys inside the BT.2020 PQ signal, and what each should look like."""

from dataclasses import dataclass

import numpy as np
import p3

HOST_SCALE = 2.01  # macOS sends this many times what is asked for with its brightness slider for the monitor at 0.83
# cd/m2 in the signal. Close together because stock's tone curve has fine steps that eight levels missed.
GREYS = (0.5, 1, 2, 3, 5, 8, 12, 20, 30, 45, 70, 100, 140, 185, 240, 320)
DARK = 4.5  # below this (the strongest channel, cd/m2) the monitor's own black decides the error: reported, no limit
LEVELS = (40, 160)
CORNERS = {"R": (1, 0, 0), "G": (0, 1, 0), "B": (0, 0, 1), "C": (0, 1, 1), "M": (1, 0, 1), "Y": (1, 1, 0)}
WHITE = 140  # the check patch
UNSEEN = 36
# Of the 12 corners and 24 mixes, the 20 that say most about the model beside the greys.
CHOSEN = ("B160", "B40", "G160", "G40", "M160", "M40", "R160", "R40", "Y160", "t0", "t3", "t7", "t8", "t9", "t13", "t14", "t16",
          "t18", "t19", "t23")
WINDOWS = (2, 10, 50, 100)


@dataclass(frozen=True)
class Patch:
    label: str
    code: tuple[float, float, float]  # what the patch program is asked for
    wire: tuple[float, float, float]  # what reaches the monitor
    window: float = 10.0
    grey: bool = False

    @property
    def wanted(self) -> tuple[float, float, float]:
        return p3.decode(self.wire)


def patch(label: str, mix, nits: float, scale: float, window: float = 10.0) -> Patch:
    code = p3.signal(mix, nits / scale)
    wire = tuple(p3.nits_to_pq(min(p3.pq_to_nits(c) * scale, 10000)) for c in code)
    return Patch(label, code, wire, window, len(set(mix)) == 1)


def pure(label: str, mix, nits: float, scale: float, window: float = 10.0) -> Patch:
    """Channels of the BT.2020 signal itself, not P3 colours in it; `nits` is what macOS is asked for."""
    code = tuple(p3.quantise(p3.nits_to_pq(v * nits)) for v in mix)
    return Patch(label, code, tuple(p3.nits_to_pq(min(p3.pq_to_nits(c) * scale, 10000)) for c in code), window, len(set(mix)) == 1)


def setup(scale: float) -> list[Patch]:
    """Black, and all three channels at the top: read once."""
    return [Patch("black", (0.0,) * 3, (0.0,) * 3), Patch("full", (1.0,) * 3, (1.0,) * 3)]


def round_set(scale: float) -> list[Patch]:
    out = [patch(f"grey{n}", (1, 1, 1), n, scale) for n in GREYS]
    return out + [patch(f"{name}{n}", mix, n, scale) for n in LEVELS for name, mix in CORNERS.items()]


def mixes(scale: float, count: int, seed: int) -> list[Patch]:
    """Random mixed colours from 8 to 300 cd/m2, the same for the same seed. The unseen check has its own."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(count):
        mix = rng.uniform(0.0, 1, 3)
        mix /= mix.max()
        nits = float(np.exp(rng.uniform(np.log(8), np.log(300))))
        out.append(patch(f"t{i}", tuple(float(v) for v in mix), nits, scale))
    return out


def tuning(scale: float) -> list[Patch]:
    """What a round reads: every grey and the chosen colours."""
    every = round_set(scale) + mixes(scale, 24, 77)
    return [p for p in every if p.grey or p.label in CHOSEN]


def fresh_check(scale: float, seed: int) -> list[Patch]:
    """Colours for a final check, others for every seed: 22 mixes, 6 dark, 8 saturated (a channel at zero), 8 greys."""
    rng = np.random.default_rng(seed)

    def one(label, low, high, mix):
        return patch(label, tuple(float(v) for v in mix / mix.max()), float(np.exp(rng.uniform(np.log(low), np.log(high)))), scale)

    out = [one(f"check{i}", 8, 300, rng.uniform(0.08, 1, 3)) for i in range(22)]
    out += [one(f"dark{i}", 1, 8, rng.uniform(0.08, 1, 3)) for i in range(6)]
    for i in range(8):
        mix = rng.uniform(0.1, 1, 3)
        mix[i % 3] = 0
        out.append(one(f"saturated{i}", 15, 200, mix))
    # one grey in each eighth of the range, so that no draw leaves a gap
    edges = np.linspace(np.log(0.7), np.log(320), 9)
    return out + [patch(f"between{i}", (1, 1, 1), float(np.exp(rng.uniform(a, b))), scale) for i, (a, b) in enumerate(zip(edges, edges[1:]))]


def compare_set(scale: float) -> list[Patch]:
    """Do the colours add up? The levels are what macOS is asked for, so the signal has `scale` times that."""
    def asked(label, mix, request):
        return patch(label, mix, request * scale, scale)

    ones = {"W": (1, 1, 1), "R": (1, 0, 0), "G": (0, 1, 0), "B": (0, 0, 1)}
    return [Patch("black", (0.0,) * 3, (0.0,) * 3), *(asked(f"{n}{level}", mix, level) for level in (100, 400) for n, mix in ones.items()),
            asked("G200", (0, 1, 0), 200), asked("R50", (1, 0, 0), 50), asked("G200+R50", (0.25, 1, 0), 200)]


def white(scale: float) -> Patch:
    return patch("white check", (1, 1, 1), WHITE, scale)


def unseen(scale: float) -> list[Patch]:
    """Mixed colours the loop never used; always the same ones."""
    rng = np.random.default_rng(2718)
    out = []
    for i in range(UNSEEN):
        mix = rng.uniform(0.08, 1, 3)
        mix /= mix.max()
        out.append(patch(f"mixed{i + 1}", tuple(float(v) for v in mix), (25, 60, 120, 200)[i % 4], scale))
    return out


def pure_check(scale: float) -> list[Patch]:
    """The fully saturated P3 colours at a level the loop does not use; most are outside what the panel can show."""
    return [patch(f"{name}80", mix, 80, scale) for name, mix in CORNERS.items()]


def window_whites(scale: float) -> list[Patch]:
    return [patch(f"white {w} %", (1, 1, 1), 200, scale, w) for w in WINDOWS]
