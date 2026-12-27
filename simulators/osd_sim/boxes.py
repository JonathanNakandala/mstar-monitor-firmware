"""The shortcut boxes: small lists and bars that a shortcut button opens without the menu."""

from __future__ import annotations

from . import base, paint, placement, state
from .base import BACK, CHOOSE, CLOSE, ENTER, LOWER, NEXT, POWER, PREVIOUS, RAISE
from .rows import NAMES

COLOR_SPACE, TEMPERATURE, PRESETS, INPUT, CUSTOM = 0x2F5, 0x313, 0x31E, 0x33C, 0x3B1
GAIN, OFFSET, HUE, SATURATION = 0x3C6, 0x3DB, 0x3F0, 0x411
BOXES = {
    PRESETS: "Preset Modes", TEMPERATURE: "Color Temp.", COLOR_SPACE: "Color Space", 0x355: "Brightness/Contrast",
    INPUT: "Input Source", 0x366: "Aspect Ratio", 0x37B: "PIP/PBP Mode", 0x390: "Language", CUSTOM: "Custom Color",
    GAIN: "Gain", OFFSET: "Offset", HUE: "Hue", SATURATION: "Saturation",
}
# Rows that open another box.
OPENS = {0x333: TEMPERATURE, 0x336: COLOR_SPACE, 0x339: CUSTOM, 0x3BA: GAIN, 0x3BD: OFFSET, 0x3C0: HUE, 0x3C3: SATURATION}
TITLE_AT = (88, 0)


class Box(base.PageOne):
    def __init__(self, res, box: int, monitor: state.Monitor | None = None, language: int = 0) -> None:
        super().__init__(res, monitor, language)
        self.closed = False
        self._from: list[tuple[int, int]] = []
        self._open(box)

    def _open(self, box: int) -> None:
        self.box = box
        rows = self.rows()
        now = self._current()
        bar = next((w for w in self.tree.below(box) if self.windows[w].kind in paint.BARS), box)
        self.focus = rows[0 if box in (INPUT, CUSTOM) else now] if rows else self.owner(bar)

    def rows(self) -> list[int]:
        return [w for w in self.tree.below(self.box) if self.windows[w].neighbours and self.windows[w].keys]

    def _current(self) -> int:
        """The place of the row with the tick."""
        if self.box == INPUT:  # its first row is Auto
            return self.monitor.input + 1
        return {PRESETS: self.monitor.preset, COLOR_SPACE: self.monitor.space}.get(self.box, self.monitor.chosen.get(self.box, 0))

    def usable(self, window: int) -> bool:
        return window in self.rows() and window not in self.disabled()

    def press(self, button: str) -> str:
        if self.closed:
            return "nothing: the box is closed"
        name, action = self.label(self.focus), self.action(self.focus, button)
        if self.has_bar(self.focus):
            name = name if self.focus in NAMES else BOXES[self.box]
        if action is None:
            return f"{name}: nothing, this button has no use here"
        if action in (CLOSE, POWER):
            self.closed = True
            return "the box closes"
        if action == BACK:
            return self._back()
        if self.has_bar(self.focus) and action in (RAISE, LOWER):
            return f"{name}: {self.change(1 if action == RAISE else -1)}"
        if action in (*PREVIOUS, RAISE, *NEXT, LOWER):
            up = button == "up" if action in (RAISE, LOWER) else action in PREVIOUS
            return f"{name}: to {self.label(self.focus)!r}" if self.move(0 if up else 1) else f"{name}: stays"
        if action in (CHOOSE, ENTER):
            return self._choose()
        return f"{name}: action {action:#x}, not modelled"

    def _choose(self) -> str:
        number = self.rows().index(self.focus)
        if self.box == PRESETS:
            self.monitor.preset = number
        elif self.box == COLOR_SPACE:
            self.monitor.space = number
        elif self.box == INPUT and number:
            self.monitor.input = number - 1
        else:
            self.monitor.chosen[self.box] = number
        if self.focus in OPENS:
            self._from.append((self.box, self.focus))
            self._open(OPENS[self.focus])
            return f"opens {BOXES[self.box]!r}"
        self.closed = True
        return f"{self.label(self.focus)} chosen, the box closes"

    def _back(self) -> str:
        if self._from:
            self.box, self.focus = self._from.pop()
            return f"back to {BOXES[self.box]!r}"
        self.closed = True
        return "the box closes"

    def scene(self) -> paint.Scene:
        visible = set(self.tree.below(self.box))
        text = self.numbers(visible)
        for w in visible:
            if self.windows[w].kind == paint.VALUE_TEXT and (self.places[w].x, self.places[w].y) == TITLE_AT:
                text[w] = state.MODEL
        out = paint.Scene(visible, self.focus, self.disabled(), text)
        out.marks_follow_text = True
        rows, now = self.rows(), self._current()
        for i, row in enumerate(rows):
            for w in self.tree.below(row):
                if self.windows[w].kind == paint.MARK:
                    out.picture[w] = paint.MARK_PICTURES[i == now, row == self.focus]
        out.bars = self.bar_painter(out)
        return out

    def picture(self, log=None):
        x, y, w, h = self.tree.rect(self.box)
        return paint.paint(self.res, 1, self.tree, self.scene(), self.language, (w, h), (-x, -y), log)

    def screen(self, direction: str = placement.UPRIGHT):
        return placement.on_screen([(self.picture(), placement.of_box(self.tree, self.box, direction))], direction)
