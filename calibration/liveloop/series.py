"""Which stage of stock's HDR path keeps red, green and blue from adding up to white.

Seven patches at request 200 (pure channels of the BT.2020 signal), with nothing switched, then with one switch at a time
and nothing switched in between. Beside each reading stand the predictions of two early models of the path: O is the tone curve on brightness with
the colour taken from before it, N the tone curve looked up on the average of the channels. Both are inferred models."""

from . import patches as sets
from .link import SWITCHES, Link, Stop
from .loop import DRIFT, Log, take
from .settings import Panel

REQUEST = 200
PATCHES = {"W": (1, 1, 1), "R": (1, 0, 0), "G": (0, 1, 0), "B": (0, 0, 1), "Y": (1, 1, 0), "M": (1, 0, 1), "C": (0, 1, 1)}
# cd/m2 for W R G B Y M C. The models say "unchanged" for the six-colour block.
MODEL_O = {"none": (137, 59, 143, 23, 147, 80, 149), "curve": (118, 59, 142, 23, 131, 80, 142),
           "matched": (97, 49, 104, 20, 105, 65, 108)}
MODEL_N = {"none": (140, 53, 134, 20, 150, 59, 123), "curve": (120, 52, 131, 20, 133, 52, 109)}
MODEL_O["six"], MODEL_N["six"] = MODEL_O["none"], MODEL_N["none"]
EXPECTED = {
    "none": "M and C tell O from N",
    "six": "O or N right: nearly unchanged, R, B and C may move a little; this block the cause: R and B fall, the sum goes to 1.0",
    "curve": "W and Y dim, R G B stay; if all dim in step, the curve does not act where expected",
    "matched": "nearly everything dims alike",
}


def patch(label: str, mix, scale: float) -> sets.Patch:
    return sets.pure(f"{label}{REQUEST}", mix, REQUEST, scale)


def added(Y) -> float:
    white, *rgb = (v for v in Y[:4])
    return sum(rgb) / white if white > 0 else float("nan")


def block(case: str, Y) -> str:
    """One case: readings (black taken off) and both predictions."""
    lines = [f"{case}: {EXPECTED[case]}", f"{'':10}" + "".join(f"{k:>7}" for k in PATCHES) + "  (R+G+B)/W"]
    for name, row in (("read", Y), ("model O", MODEL_O.get(case)), ("model N", MODEL_N.get(case))):
        if row:
            lines.append(f"{name:10}" + "".join(f"{v:7.0f}" for v in row) + f"{added(row):11.2f}")
    return "\n".join(lines)


def run(link: Link, meter, log: Log, scale: float = sets.HOST_SCALE, matched: bool = False, say=print) -> dict[str, list[float]]:
    menu, out = Panel(link), {}
    black = take(meter, log, sets.setup(scale)[0], case="black")[1]
    white = patch("W", PATCHES["W"], scale)
    try:
        for case in ("none", "six", "curve", *(("matched",) if matched else ())):
            which = SWITCHES.get(case, 0)
            for attempt in (1, 2):
                link.switch(which)
                state = menu.note(log, case)
                Y = [take(meter, log, patch(k, mix, scale), case=case)[1] - black for k, mix in PATCHES.items()]
                after = menu.get()
                if (after, sum(SWITCHES[s] for s in after.switches)) == (state, which):
                    break
                log.write("changed", case=case, attempt=attempt)
            else:
                raise Stop(f"{case}: the settings or the switches changed during the readings, twice")
            out[case] = Y
            say(block(case, Y))
            if case != "none":  # back to stock, and seen to be
                link.switch(0)
                again = take(meter, log, white, case=f"after {case}")[1] - black
                if abs(again / out["none"][0] - 1) > DRIFT:
                    raise Stop(f"white did not come back after {case}: {again:.0f} instead of {out['none'][0]:.0f} cd/m2")
    finally:
        link.switch(0)
    return out
