"""Where the menu, the shortcut boxes and the questions sit on the 3840 x 2160 screen. Read in the program's code.

The menu and the shortcut boxes keep to the lower right corner, above the row of button labels; questions are in the middle.
With the menu turned for a monitor on its side the screen counts as 2160 x 3840. The code knows two more directions, which
nothing was seen to select.
"""

from __future__ import annotations

from . import canvas

UPRIGHT, TURNED = "upright", "turned"
SCREEN = {UPRIGHT: (3840, 2160), TURNED: (2160, 3840)}
FAR, LOW, LABEL_GAP = 3735, 2050, 40
LABELS = 2  # window with the button labels
MENU_PARTS = (0x1F, 0x20)  # category column and panel, side by side
FIRST_QUESTION = 0x438
OPACITY = 55 / 63  # of the menu over the video, at the default Transparency


def _corner(tree, w: int, h: int, direction: str) -> tuple[int, int]:
    labels = tree.rect(LABELS)[3]
    return (FAR - w, LOW - h - labels) if direction == UPRIGHT else (labels + LABEL_GAP, FAR - h)


def of_menu(tree, direction: str = UPRIGHT) -> tuple[int, int]:
    left, right = (tree.rect(i) for i in MENU_PARTS)
    return _corner(tree, left[2] + right[2], left[3], direction)


def of_box(tree, box: int, direction: str = UPRIGHT) -> tuple[int, int]:
    _, _, w, h = tree.rect(box)
    if tree.places[box].parent == 0 and box >= FIRST_QUESTION:
        sw, sh = SCREEN[direction]
        return (sw - w) // 2, (sh - h) // 2
    return _corner(tree, w, h, direction)


def on_screen(blocks, direction: str = UPRIGHT, shrink: int = 4) -> canvas.Canvas:
    """The whole screen, reduced: each (picture, (x, y)) over a stand-in for the video."""
    w, h = SCREEN[direction]
    out = canvas.placeholder_video(w // shrink, h // shrink)
    for picture, (x, y) in blocks:
        out.paste(picture.smaller(shrink), x // shrink, y // shrink, int(255 * OPACITY))
    return out
