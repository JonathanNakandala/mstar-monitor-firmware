"""The Custom menu's settings over the live build's channel (firmware/livecal/settings.c): read them, set them with a check,
and put them back. Needs the monitor armed; nothing here is saved on the monitor."""

import struct
from contextlib import contextmanager
from dataclasses import asdict, dataclass

from .link import DIMMING_SET, MODES, NEUTRAL, REPLACED, SWITCHES, UNIFORM, Link, Stop, ctl

GET, SET = 7, 8
BUILDS = {2: "live C2", 3: "live", 4: "live"}
# In the numbering of live.h; the names of a row's values in the menu's words.
ROWS = {
    "hdr": MODES,
    "tone": ("stock", "roll-off", "clip"),
    "hlg": ("off", "on"),
    "look": ("natural", "lively", "vivid"),
    "dimming": ("auto", "on", "uniform"),
    "response": ("auto", "stock", "fast"),
    "highlights": ("auto", "stock", "boost"),
}
GREYED = ("", "SDR picture", "backlight is uniform", "not with this mode")
OTHERS = ("low latency", "low latency in use", "overscan off", "pixel compensation", "uniformity in HDR", "heat fallback",
          "test pattern")
SMART_HDR = {0x80: "normal", 0x90: "vivid"}
NEEDS_MENU = 5  # the error of an HDR mode that would make stock save another Smart HDR setting


@dataclass(frozen=True)
class Settings:
    chosen: dict[str, str]  # by ROWS
    greyed: dict[str, str]  # the backlight rows that do nothing now, and why
    hdr: bool
    on_screen: str  # the mode that has an HDR picture now
    loaded: str  # the mode stock's last load of its tables was for
    data: bool  # ... and it carried the data in force
    uniform: bool  # every zone is to be asked full
    zones_full: bool  # the last step of the interrupt did so
    fast: bool
    boost: bool
    switches: tuple[str, ...]
    strength: int
    neutral: bool
    replaced: bool
    others: tuple[str, ...]  # features without a row here

    @property
    def tone(self) -> str:
        """In force: the row does nothing in some modes."""
        if self.on_screen in ("reference", "zoned"):
            return "clip"
        return "roll-off" if self.on_screen == "pleasing" and self.chosen["tone"] == "stock" else self.chosen["tone"]

    def text(self) -> str:
        rows = [f"{name:11} {value}{f'  (no effect: {self.greyed[name]})' if name in self.greyed else ''}"
                for name, value in self.chosen.items()]
        switches = f"{', '.join(self.switches) or 'none'}{f' ({self.strength})' if 'strength' in self.switches else ''}"
        facts = {
            "HDR picture": "yes" if self.hdr else "no", "mode on screen": self.on_screen, "tables loaded for": self.loaded,
            "calibration": "applied" if self.data else "not applied", "tone": self.tone,
            "backlight": f"{'uniform' if self.uniform else 'zones'}; last zone step {'all full' if self.zones_full else 'by the picture'}",
            "response": "fast" if self.fast else "stock", "highlights": "boost" if self.boost else "stock",
            "switches": switches, "hue, saturation": "neutral" if self.neutral else "NOT neutral",
            "other features": ", ".join(self.others) or "none"}
        return "\n".join(["chosen", *(f"  {r}" for r in rows), "in force", *(f"  {k:18} {v}" for k, v in facts.items())])


@dataclass(frozen=True)
class Identity:
    build: str
    copy: str
    sequence: int
    hook_groups: int  # features this build carries
    smart_hdr: str
    preset_type: int  # stock's; 0 Standard
    safe_mode: bool
    other_copy_set_aside: bool


class Panel:
    """The monitor's menu, seen from here."""

    def __init__(self, link: Link):
        self.link = link

    def _page(self, command: int, args: bytes, page: int) -> tuple[int, bytes]:
        self.link.messages += 1
        data = ctl.ask(self.link.transport, ctl.payload(command, args))
        if len(data) != 16 or data[0] != ctl.OPCODE or data[2] != 0xE0 | page:
            raise Stop(f"not an answer with settings: {data.hex(' ')}")
        return data[1], data

    def _settings(self, data: bytes) -> Settings:
        greyed, force, stages, strength, others, modes = data[10:16]
        chosen = {name: values[data[3 + i] % len(values)] for i, (name, values) in enumerate(ROWS.items())}
        return Settings(
            chosen, {name: GREYED[greyed >> 2 * i & 3] for i, name in enumerate(("dimming", "response", "highlights")) if greyed >> 2 * i & 3},
            bool(force & 1), MODES[(modes & 15) % 5], MODES[(modes >> 4) % 5], bool(force & 2), bool(stages & UNIFORM),
            bool(force & 4), bool(force & 8), bool(force & 16), tuple(n for n, bit in SWITCHES.items() if stages & bit), strength,
            bool(stages & NEUTRAL), bool(stages & REPLACED), tuple(n for i, n in enumerate(OTHERS) if others >> i & 1))

    def get(self) -> Settings:
        error, data = self._page(GET, b"\0", 0)
        if error:
            raise Stop(f"reading the settings: {ctl.ERRORS[error % len(ctl.ERRORS)]}")
        settings = self._settings(data)
        if bool(data[12] & DIMMING_SET) != (settings.chosen["dimming"] != "auto"):
            raise Stop("the monitor's settings contradict themselves")
        return settings

    def identity(self) -> Identity:
        error, data = self._page(GET, b"\1", 1)
        if error:
            raise Stop(f"reading the build: {ctl.ERRORS[error % len(ctl.ERRORS)]}")
        build, copy, sequence, groups, smart, preset, flags = struct.unpack(">BBIIBBB", data[3:16])
        return Identity(BUILDS.get(build, f"unknown ({build})"), "AB"[copy & 1], sequence, groups,
                        SMART_HDR.get(smart, "off"), preset, bool(flags & 1), bool(flags & 2))

    def set(self, name: str, value: str) -> Settings:
        """One row, read back with a message of its own."""
        if name not in ROWS or value not in ROWS[name]:
            raise Stop(f"{name} {value}: the settings are " + "; ".join(f"{k} {'|'.join(v)}" for k, v in ROWS.items()))
        error, _ = self._page(SET, bytes([list(ROWS).index(name), ROWS[name].index(value)]), 0)
        if error == NEEDS_MENU:
            wanted = "Vivid" if value == "pleasing" else "Normal"
            raise Stop(f"{value} needs Smart HDR {wanted}, which the monitor would save: choose {value} once in the menu")
        if error:
            raise Stop(f"{name} {value} refused: {ctl.ERRORS[error % len(ctl.ERRORS)]}")
        now = self.get()
        if now.chosen[name] != value:
            raise Stop(f"{name} was set to {value} and reads {now.chosen[name]}")
        return now

    def apply(self, wanted: dict[str, str]) -> Settings:
        """Every row that differs. The HDR mode first: another one is what the rest belongs to."""
        now = self.get()
        for name in ROWS:
            if name in wanted and now.chosen[name] != wanted[name]:
                now = self.set(name, wanted[name])
        return now

    def _by_hand(self) -> bool:
        """Switches of the data stay with the data; a build before C3 has none of those."""
        return self.identity().build == BUILDS[2] or self.link.switches().manual

    def note(self, log, where: str) -> Settings:
        """The settings of a series of readings, on disk beside them."""
        now = self.get()
        log.write("settings", where=where, **asdict(now))
        return now

    @contextmanager
    def driven(self, log, wanted: dict[str, str]):
        """`wanted` while the block runs, and what was there before at its end, however it ends. Switches end off: they are
        a test's, and stock's next load would end them anyway."""
        log.write("monitor", **asdict(self.identity()))
        before = self.note(log, "before")
        try:
            yield self.apply(wanted)
        finally:
            try:
                if self.get().switches and self._by_hand():
                    self.link.switch(0)
                self.apply(before.chosen)
                self.note(log, "put back")
            except (Stop, OSError) as e:
                log.write("not put back", error=str(e), wanted=before.chosen)
                print(f"Could not put the menu's settings back ({e}). They were: "
                      + ", ".join(f"{k} {v}" for k, v in before.chosen.items()))
