"""The main menu: what the buttons do and which windows are visible.

From your firmware file: the windows, where the arrow keys lead, what each button does in each window, the styles. From reading the
program: which choices belong to a row (rows.py) and when a row is grey (state.py). Which groups of windows show at each step was
inferred, then compared with the firmware in the emulator (docs/tools/menu-simulator.md).
"""

from __future__ import annotations

from . import base, boxes, state
from .base import BACK, CHOOSE, CLOSE, ENTER, LOWER, NEXT, OPEN, PREVIOUS, RAISE
from .rows import CHOICES, QUESTIONS

BACKGROUND = (0, 28, 29)  # windows everything else lies in
TITLE_BAR, TITLE, CATEGORIES, LISTS = 30, 38, 44, 347
HIDDEN_AT_START = (0x29, 0x2A, 0x2B, 0x2C)
HDR_BADGE = 0x2B
VALUE_COLUMN = (1000, 300)  # where a panel's column of current values starts
INFO_ROW, INFO_PAGE, INFO_FOCUS = 0x118, 0x2DE, 0x2DF
INFO_WITH_PIP, INFO_WITHOUT_PIP = (0x2E4, 0x2E5, 0x2E6, 0x2E7), (0x2E8, 0x2E9, 0x2EA, 0x2EB)
CUSTOM_COLOR = 0x17F  # this choice opens the shortcut box in place of the menu


class Menu(base.PageOne):
    def __init__(self, res, monitor: state.Monitor | None = None, language: int = 0) -> None:
        super().__init__(res, monitor, language)
        below = self.tree.children
        self.categories = [c for c in below.get(CATEGORIES, ()) if self.windows[c].keys and self.windows[c].neighbours]
        panels = [c for c in below.get(BACKGROUND[-1], ()) if c > CATEGORIES]
        self.panel_of = dict(zip(self.categories, panels))
        self.lists = set(below.get(LISTS, ()))
        self._clear()

    def _clear(self) -> None:
        self.level = "closed"  # closed, categories, rows, list
        self.focus = self.category = None
        self.row = None  # the row that is open
        self.list_of = self.group = None  # whose choices are shown, and the windows that show them
        self.box: boxes.Box | None = None  # a box or a question takes the place of the menu
        self.asked_from = None
        self.question: tuple[int, int, int] | None = None

    # ---- what is visible

    def rows_of(self, panel: int) -> list[int]:
        rows = [r for r in self.tree.children.get(panel, ()) if self.windows[r].neighbours]
        return sorted(rows, key=lambda r: self.places[r].y)

    def values_of(self, panel: int) -> set[int]:
        """The column with the current values, right of the rows."""
        return self.all_below(c for c in self.tree.children.get(panel, ())
                              if (self.places[c].x, self.places[c].y) == VALUE_COLUMN and not self.windows[c].keys)

    def group_of(self, row: int) -> int | None:
        """The group of windows that holds a row's choices."""
        if row not in CHOICES:
            return None
        first, last = CHOICES[row][0], CHOICES[row][-1]
        for w in (first, *self.tree.above(first)):
            if last in self.tree.below(w) and (w in self.lists or self.places[w].parent in self.lists):
                return w
        return None

    def visible(self) -> set[int]:
        out = set(BACKGROUND) | self.all_below((TITLE_BAR, TITLE, CATEGORIES)) - set(HIDDEN_AT_START)
        if self.monitor.hdr:
            out.add(HDR_BADGE)
        left_out = state.windows_that_are(state.LEFT_OUT, self.monitor)
        if self.category is not None:
            panel = self.panel_of[self.category]
            out |= self.all_below([panel]) - self.all_below(left_out)
            if self.group is None:
                gone = {self.places[r].y for r in left_out if self.places[r].parent == panel}
                out -= {w for w in self.values_of(panel) if self.places[w].y in gone}
            else:  # only the open row stays, and its list takes the place of the values
                out -= self.all_below(c for c in self.tree.children.get(panel, ()) if c != self.row)
        if self.group is not None:
            out |= {LISTS, self.places[self.group].parent} | set(self.tree.below(self.group))
        if self.group == INFO_PAGE:  # two pairs of lines share a place
            out -= set(INFO_WITHOUT_PIP if self.monitor.pip != "off" else INFO_WITH_PIP)
        if self.question is not None:
            out |= set(self.tree.below(self.question[0]))
        return out

    def usable(self, window: int) -> bool:
        return (bool(self.windows[window].state & base.CAN_FOCUS) and window in self.visible()
                and window not in self.disabled())

    def _first_usable(self, windows) -> int | None:
        return next((w for w in windows if self.usable(w)), None)

    # ---- buttons

    def press(self, button: str) -> str:
        """Press a button; returns what happened, in words."""
        if self.level == "closed":
            if button not in ("ok", "back"):
                return "nothing: the menu is closed"
            self.level = "categories"
            self.category = self.focus = self._first_usable(self.categories)
            return "the menu opens"
        if self.box:
            said = self.box.press(button)
            if self.box.closed:
                self.box = None
            return said
        name = self.label(self.list_of if self.level == "list" and self.has_bar(self.focus) else self.focus)
        action = self.action(self.focus, button)
        if action is None:
            return f"{name}: nothing, this button has no use here"
        return f"{name}: {self._do(action)}"

    def _do(self, action: int) -> str:
        if action == CLOSE:
            self._clear()
            return "the menu closes"
        if action == BACK:
            return self._back()
        if action in (RAISE, LOWER) and self.has_bar(self.focus):
            return self.change(1 if action == RAISE else -1)
        if action in (*PREVIOUS, RAISE, *NEXT, LOWER):
            if not self.move(0 if action in (*PREVIOUS, RAISE) else 1):
                return "stays"
            if self.level == "categories":
                self.category = self.focus
            return f"to {self.label(self.focus)!r}"
        if action in (ENTER, OPEN, CHOOSE):
            return self._enter()
        return f"action {action:#x}, not modelled"

    def _back(self) -> str:
        if self.question is not None:
            self.question, self.focus = None, self.asked_from
        elif self.level == "list" and self.list_of != self.row:  # a list opened from a list
            self.focus, self.list_of = self.list_of, self.row
            self.group = self.group_of(self.row)
        elif self.level == "list":
            self.level, self.focus = "rows", self.row
            self.row = self.list_of = self.group = None
        elif self.level == "rows":
            self.level, self.focus = "categories", self.category
        else:
            self._clear()
            return "the menu closes"
        return f"back to {self.label(self.focus)!r}"

    def _enter(self) -> str:
        f = self.focus
        if self.question is not None:
            asked = self.asked_from
            self._back()
            if f != QUESTIONS[asked][2]:
                return "no"
            if asked in self.rows_of(self.panel_of[self.category]):  # Factory Reset
                self._clear()
                return "yes, the menu closes"
            self.choose(self.list_of, CHOICES[self.list_of].index(asked))
            self._back()
            return "yes"
        if self.level == "categories":
            first = self._first_usable(self.rows_of(self.panel_of[self.category]))
            if first is None:
                return "no row can be chosen"
            self.level, self.focus = "rows", first
            return f"opens, at {self.label(first)!r}"
        if f in QUESTIONS:
            self.question, self.asked_from = QUESTIONS[f], f
            self.focus = self.question[1]
            return "asks first"
        if self.level == "rows":
            self.row = f
            if self._open_list(f):
                return "opens"
            self.row = None
            return "done"
        if f in CHOICES.get(self.list_of, ()):
            self.choose(self.list_of, CHOICES[self.list_of].index(f))
        if f == CUSTOM_COLOR:
            self.box = boxes.Box(self.res, boxes.CUSTOM, self.monitor, self.language)
            return "opens its box"
        if f != self.list_of and self._open_list(f):
            return "opens"
        self._back()
        return "chosen"

    def _open_list(self, row: int) -> bool:
        """Show the choices, or the bar, of a row or of a choice that has some of its own."""
        if row == INFO_ROW:
            self.level, self.list_of, self.group, self.focus = "list", row, INFO_PAGE, INFO_FOCUS
            return True
        group = self.group_of(row)
        if group is None:
            return False
        self.level, self.list_of, self.group = "list", row, group
        if self.has_bar(group):
            self.focus = self.owner(CHOICES[row][0])
        else:
            self.focus = self._first_usable([CHOICES[row][self.current(row)], *CHOICES[row]])
        return True
