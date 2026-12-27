"""Monitor profiles (`profiles/*.json`, the `sim` part) and grids that no profile has.

Every value of a profile says where it comes from: `firmware` (read from the monitor maker's firmware), `computed`
(arithmetic on other values) or `assumed` (no source). `--zones` puts a profile's behaviour on another grid: then
every value that is not the grid itself is an assumption about that monitor.

The Rust program `fald-sim` has the same files built in (`emulator-rs/crates/fald-sim/src/profile.rs`; a new file is added
to the list there) and prints the names of the assumed sources.
"""

import json
from dataclasses import dataclass, replace
from pathlib import Path

from .algorithm import PWM_FULL, Params
from .layout import Layout
from .optics import Optics

DIR = Path(__file__).resolve().parent / "profiles"
DEFAULT = "dell-up2718q"


@dataclass(frozen=True)
class Profile:
    id: str
    title: str
    layout: Layout
    params: Params
    optics: Optics
    uses_dell_curves: bool
    sources: tuple  # (what, source, note)

    def assumed(self) -> list:
        return [what for what, source, _ in self.sources if source == "assumed"]


def _raw() -> dict:
    out = {}
    for path in sorted(DIR.glob("*.json")):
        sim = json.loads(path.read_text()).get("sim")
        if sim:
            out[sim["id"]] = sim
    return out


def names() -> list:
    return sorted(_raw())


def load(name: str = DEFAULT, mode: str = "normal", layout: Layout | None = None) -> Profile:
    """A profile in a picture mode, on its own grid or on `layout`."""
    table = _raw()
    name = name.replace("_", "-")
    if name not in table:
        raise ValueError(f"unknown profile {name!r}; known: {', '.join(sorted(table))}")
    sim = table[name]
    if mode not in sim["modes"]:
        raise ValueError(f"profile {name} has no mode {mode!r}; known: {', '.join(sim['modes'])}")
    values = dict(sim["params"], **sim["modes"][mode])
    values["weights"] = tuple(values["weights"])
    params = Params(**values)
    own = Layout(*sim["zones"])
    sources = tuple((what, source, note) for what, (source, note) in sim["sources"].items())
    title = sim["title"]
    if layout is not None and layout != own:
        budget = params.budget * layout.zones // own.zones  # the same share of all-zones-full
        params = replace(params, budget=budget)
        title = f"{title} settings on {layout} zones"
        behaviour = tuple((what, "assumed", f"{sim['title']}'s value, assumed for this grid")
                          for what, source, _ in sources if what != "zones" and source == "firmware"
                          and what != "power budget")
        rest = tuple(s for s in sources if s[1] != "firmware" and s[0] != "power budget")
        sources = (("zones", "assumed", "given with --zones"),
                   ("power budget", "assumed", f"{budget}, computed: the profile's share per zone times {layout.zones}"),
                   *behaviour, *rest)
    return Profile(name, title, layout or own, params, Optics(**sim["optics"]), sim["uses_dell_curves"], sources)


def with_power_limit(profile: Profile, share: float) -> Profile:
    """The total light limited to `share` of all zones full (1 = no limit)."""
    if not 0 < share <= 1:
        raise ValueError("--power-limit is above 0 and at most 1")
    budget = int(share * profile.layout.zones * PWM_FULL)
    rest = tuple(s for s in profile.sources if s[0] != "power budget")
    return replace(profile, params=replace(profile.params, budget=budget),
                   sources=(*rest, ("power budget", "assumed", f"{budget}, set with --power-limit")))
