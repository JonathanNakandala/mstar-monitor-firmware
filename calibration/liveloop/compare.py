"""Which stage of the monitor keeps red, green and blue from adding up to white: twelve patches with every test switch off,
each on alone, and all on (firmware/livecal/stages.c). The switches come back off, whatever happens."""

from . import patches as sets
from .link import SWITCHES, Link, Stop
from .loop import Log, take
from .settings import Panel

CASES = {"all off": 0, **{f"{name} only": bit for name, bit in SWITCHES.items()}, "all on": sum(SWITCHES.values())}


def ratios(Y: dict[str, float]) -> dict[str, float]:
    """1 where light adds up; black is taken off every reading."""
    def light(*labels):
        return sum(Y[label] - Y["black"] for label in labels)

    def over(a, b):
        return a / b if b > 0 else float("nan")

    return {"(R+G+B)/W 100": over(light("R100", "G100", "B100"), light("W100")),
            "(R+G+B)/W 400": over(light("R400", "G400", "B400"), light("W400")),
            "mix/(G+R)": over(light("G200+R50"), light("G200", "R50"))}


def compare(link: Link, meter, log: Log, scale: float = sets.HOST_SCALE, strength: int = 40) -> dict[str, dict[str, float]]:
    """The switches end with every load of stock's tables, so they are read back after each case; one that was lost is
    measured once more."""
    first = link.status()
    if first.state == "disarmed" or not first.shown:
        raise Stop("arm the monitor and choose an HDR mode of the Custom menu, with an HDR picture on")
    log.write("compare", status=vars(first), strength=strength)
    out = {}
    try:
        for name, which in CASES.items():
            for attempt in (1, 2):
                link.switch(which, strength)
                Panel(link).note(log, name)
                Y = {p.label: take(meter, log, p, case=name)[1] for p in sets.compare_set(scale)}
                now = link.status()
                if (now.switches, now.mode, now.shown, now.crc, now.uniform) == (which, first.mode, True, first.crc, first.uniform):
                    break
                log.write("switches lost", case=name, attempt=attempt, status=vars(now))
            else:
                raise Stop(f"{name}: the monitor's mode, data, backlight or switches changed during the readings, twice")
            out[name] = ratios(Y)
            log.write("ratios", case=name, **out[name])
    finally:
        link.switch(0)
    return out


def table(result: dict[str, dict[str, float]]) -> str:
    columns = list(result["all off"])
    return "\n".join([f"{'':16}" + "".join(f"{c:>16}" for c in columns),
                      *(f"{name:16}" + "".join(f"{row[c]:16.3f}" for c in columns) for name, row in result.items())])
