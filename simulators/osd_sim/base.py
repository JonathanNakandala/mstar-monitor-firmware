"""What the menu and the shortcut boxes share: page 1 of the tables, the buttons, the focus and the values."""

from __future__ import annotations

from . import bars, paint, state
from .rows import CHOICES, FACTORY, NAMES
from .tables import PART_TEXT

BUTTONS = {"up": 14, "down": 18, "ok": 36, "back": 17, "power": 15, "shortcut": 67}
# Action numbers in the key tables, as far as their meaning is known.
CLOSE, ENTER, BACK, OPEN, RAISE, LOWER, CHOOSE, POWER = 1, 0x2A7, 0x2AA, 0x2AB, 0x2AC, 0x2AD, 0x2B2, 0x2C5
PREVIOUS, NEXT = (0x2A8, 0x2AF), (0x2A9, 0x2B0, 0x2C8)
CAN_FOCUS = 2
PRESET_ROW, SPACE_ROW, PIP_ROW, LANGUAGE_ROW = 0x9C, 0x17C, 0xC8, 0xEC
TEMPERATURE_BARS = (0x291, 0x313)  # in the menu, in the shortcut box
TEMPERATURES = ["5000K", "5700K", "6500K", "7500K", "9300K", "10000K"]


class PageOne:
    focus: int | None = None

    def __init__(self, res, monitor: state.Monitor | None = None, language: int = 0) -> None:
        self.res, self.language = res, language
        self.monitor = monitor or state.Monitor()
        self.windows, self.places = res.tables.windows[0], res.tables.places[0]
        self.tree = paint.Tree(self.places)

    def action(self, window: int, button: str) -> int | None:
        return self.res.tables.actions(1, window).get(BUTTONS[button])

    def label(self, window: int) -> str:
        """The first text in a window, as on the screen."""
        if self.language == 0 and window in NAMES:
            return NAMES[window]
        tables = self.res.tables
        for i in list(self.tree.below(window))[:6]:
            for part, number in tables.style_lists.get(tables.styles[0][i][0], ()):
                if part == PART_TEXT:
                    text = self.res.text(self.language, tables.texts[number].string)
                    if text and text != "--":
                        return text
        return f"window {window:#x}"

    def all_below(self, windows) -> set[int]:
        return {i for w in windows if w < len(self.tree) for i in self.tree.below(w)}

    def disabled(self) -> set[int]:
        return self.all_below(state.windows_that_are(state.GREYED, self.monitor))

    def usable(self, window: int) -> bool:
        raise NotImplementedError

    def move(self, direction: int) -> bool:
        """Follow the table of neighbours (0 up, 1 down) to the next window that can have the focus."""
        w = self.focus
        for _ in range(len(self.tree)):
            near = self.res.tables.neighbours(1, w)
            if not near or near[direction] == w:
                return False
            w = near[direction]
            if self.usable(w):
                self.focus = w
                return True
        return False

    # ---- values

    def has_bar(self, window: int) -> bool:
        return any(self.windows[i].kind in paint.BARS for i in self.tree.below(window))

    def owner(self, window: int) -> int:
        """The window that takes the buttons for a bar or a number."""
        w = window
        while w and not self.windows[w].keys:
            w = self.places[w].parent
        return w or window

    def value(self, window: int) -> int:
        if window in TEMPERATURE_BARS:
            return self.monitor.temperature
        return self.monitor.levels.get(window, bars.start_value(window))

    def number(self, window: int) -> str:
        """The text beside a bar."""
        owner = self.owner(window)
        if owner in TEMPERATURE_BARS:
            return TEMPERATURES[self.monitor.temperature]
        return bars.shown(owner, self.value(owner))

    def change(self, step: int) -> str:
        """Move the bar with the focus."""
        value = bars.changed(self.focus, self.value(self.focus), step)
        if self.focus in TEMPERATURE_BARS:
            self.monitor.temperature = value
        else:
            self.monitor.levels[self.focus] = value
        return self.number(self.focus)

    def current(self, row: int) -> int:
        """The number of the choice a row has now."""
        held = {PRESET_ROW: self.monitor.preset, SPACE_ROW: self.monitor.space, LANGUAGE_ROW: self.language}
        if row in held:
            return held[row]
        return self.monitor.chosen.get(row, FACTORY.get(row, 0))

    def choose(self, row: int, number: int) -> None:
        self.monitor.chosen[row] = number
        if row == PRESET_ROW:
            self.monitor.preset = number
        elif row == SPACE_ROW:
            self.monitor.space = number
        elif row == LANGUAGE_ROW:
            self.language = number
        elif row == PIP_ROW:
            self.monitor.pip = "off" if number == 0 else "pbp" if number == len(CHOICES[row]) - 1 else "pip"

    def numbers(self, visible) -> dict[int, str]:
        return {w: self.number(w) for w in visible
                if self.windows[w].kind == paint.VALUE_TEXT and self.has_bar(self.owner(w))}

    def bar_painter(self, scene):
        return bars.painter(self.res, self.windows, self.tree, scene,
                            lambda w: bars.percent(self.owner(w), self.value(self.owner(w))))
