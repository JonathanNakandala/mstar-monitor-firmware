"""Pages 2 to 6: messages such as "no signal". Each page holds several boxes over the same place; the program shows one.

Drawn from the tables alone. The program may set texts, hide parts and move the box, which is not modelled here.
"""

from __future__ import annotations

from . import paint, state

PAGES = range(2, 7)


def boxes_of(res, page: int) -> list[int]:
    """The boxes on a page: the windows right below its root that have a size."""
    places = res.tables.places[page - 1]
    return [i for i, p in enumerate(places) if i and p.parent == 0 and p.w > 0 and p.h > 0]


def box(res, page: int, window: int, language: int = 0):
    """One box, with the parts that the tables mark as shown at the start."""
    tree, windows = paint.Tree(res.tables.places[page - 1]), res.tables.windows[page - 1]
    x, y, w, h = tree.rect(window)
    visible, stop = set(), -1
    for i in tree.below(window):
        if i <= stop:
            continue
        if windows[i].state & 1 or i == window:
            visible.add(i)
        else:
            stop = tree.places[i].last  # hidden, with everything in it
    scene = paint.Scene(visible)
    for i in visible:
        if windows[i].kind == paint.VALUE_TEXT and tree.places[i].y == y:
            scene.text[i] = state.MODEL
    return paint.paint(res, page, tree, scene, language, (w, h), (-x, -y))
