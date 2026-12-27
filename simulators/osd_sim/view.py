"""Draws the main menu in the state it is in: the menu alone, or its place on the screen."""

from __future__ import annotations

from . import paint, placement, state
from .menu import BACKGROUND, INFO_PAGE, LISTS, Menu
from .rows import CHOICES

SIZE = (1330, 632)
ROW_HEIGHT = 55
INPUT_ROWS = (0x88, 0x8B, 0x8E, 0x91)
# Texts the program sets. The tables have another model's name at the first place.
FIXED = {0x27: state.MODEL, 0x12F: "M2T102"}
# Display Info: window -> its line, see state.info.
INFO = {0x2E1: "model", 0x2E3: "input", 0x2E5: "main", 0x2E7: "sub", 0x2E9: "current", 0x2EB: "maximum", 0x2ED: "pbp",
        0x2EF: "pip", 0x2F1: "dp", 0x2F3: "usb"}


def _texts(menu: Menu, visible: set[int]) -> dict[int, str]:
    """Texts the program sets while it runs: numbers beside bars, the current choice beside a row, Display Info."""
    out = FIXED | menu.numbers(visible)
    if menu.category is not None and menu.group is None:
        panel = menu.panel_of[menu.category]
        row_at = {menu.places[r].y: r for r in menu.rows_of(panel)}
        for w in menu.values_of(panel):
            row = row_at.get(menu.places[w].y)
            if row in CHOICES and menu.windows[w].kind == paint.VALUE_LABEL:
                first = CHOICES[row][0]
                out[w] = menu.number(first).rstrip("%") if menu.has_bar(first) else menu.label(CHOICES[row][menu.current(row)])
    if menu.group == INFO_PAGE:
        now = state.info(menu.monitor)
        out |= {w: now[line] for w, line in INFO.items()}
    return out


def _marks(menu: Menu, visible: set[int]) -> dict[int, int]:
    """The picture of each mark: a tick beside the current input and the current choice of the open list."""
    current = {INPUT_ROWS[menu.monitor.input]}
    marked = {*INPUT_ROWS, *CHOICES.get(menu.list_of, ())}
    if menu.list_of in CHOICES:
        current.add(CHOICES[menu.list_of][menu.current(menu.list_of)])
    return {w: paint.MARK_PICTURES[p in current, p == menu.focus] for w in visible
            if menu.windows[w].kind == paint.MARK and (p := menu.places[w].parent) in marked}


def _stack(menu: Menu, visible: set[int]) -> dict[int, int]:
    """The program closes the gaps of hidden rows and keeps the block in the middle: window -> pixels to move down."""
    if menu.category is None:
        return {}
    panel = menu.panel_of[menu.category]
    rows = menu.rows_of(panel)
    shown = [r for r in rows if r in visible]
    if len(shown) in (0, len(rows)):
        return {}
    top = (menu.places[rows[0]].y + menu.places[rows[-1]].y - (len(shown) - 1) * ROW_HEIGHT) // 2
    to = {menu.places[r].y: top + i * ROW_HEIGHT for i, r in enumerate(shown)}
    return {w: to[y] - y for w in (*menu.all_below(shown), *menu.values_of(panel)) if (y := menu.places[w].y) in to}


def scene(menu: Menu) -> paint.Scene:
    visible = menu.visible()
    out = paint.Scene(visible, menu.focus, menu.disabled(), _texts(menu, visible))
    out.selected = {menu.category} - {None, menu.focus}
    out.opened = menu.row
    out.beside = {w: w - 1 for w in INFO}
    out.picture, out.down = _marks(menu, visible), _stack(menu, visible)
    out.bars = menu.bar_painter(out)
    return out


def _block(menu: Menu, log=None):
    """(picture, window that gives its place): the menu, or the question or box that takes its place."""
    if menu.box:
        return menu.box.picture(log), menu.box.box
    if menu.question is None:
        return paint.paint(menu.res, 1, menu.tree, scene(menu), menu.language, SIZE, log=log), None
    question = menu.question[0]
    x, y, w, h = menu.tree.rect(question)
    out = paint.Scene({*BACKGROUND, LISTS, *menu.tree.below(question)}, menu.focus)
    for w in menu.tree.below(question):
        if menu.windows[w].kind == paint.VALUE_TEXT:
            out.text[w] = state.MODEL if menu.places[w].y == 0 else state.MODEL_NUMBER
    return paint.paint(menu.res, 1, menu.tree, out, menu.language, (w, h), (-x, -y), log), question


def picture(menu: Menu, log=None):
    """What the menu shows now. A closed menu gives an empty picture."""
    return paint.canvas.Canvas(*SIZE) if menu.level == "closed" else _block(menu, log)[0]


def screen(menu: Menu, direction: str = placement.UPRIGHT):
    """The whole screen, a quarter of its size, with a stand-in for the video."""
    blocks = []
    if menu.level != "closed":
        block, window = _block(menu)
        where = placement.of_menu(menu.tree, direction) if window is None else placement.of_box(menu.tree, window, direction)
        blocks.append((block, where))
    return placement.on_screen(blocks, direction)
