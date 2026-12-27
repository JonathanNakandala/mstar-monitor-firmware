"""Draws the visible windows of a page.

How the firmware does it, as far as the tables and its drawing requests in the emulator show:

  * windows are drawn in the order of their numbers, which puts a parent before what lies in it;
  * the rectangles in the tables count from the corner of the menu, not of the parent;
  * a disabled window uses its "disabled" style; the focused window and all below it the "focused" one; others "normal".
    A missing style draws nothing;
  * a fill covers the window, a picture is stretched to it, a text is cut at its edge and ends in "..." if too long.

Text is centred from top to bottom, and a letter is as wide as its box in the font: with that rule centred labels start where
the firmware puts them.
"""

from __future__ import annotations

from . import canvas
from .tables import PART_FILL, PART_PICTURE, PART_TEXT

# Kinds of window with a job of their own.
BAR_ACROSS, BAR_UP, BAR_SIGNAL = 8, 10, 24  # level bars, drawn by bars.py
BARS = (BAR_ACROSS, BAR_UP, BAR_SIGNAL)
VALUE_TEXT, VALUE_LABEL = 5, 7  # text set by the program; the current choice beside a row
MARK = 3  # the tick beside a choice
MARK_LEFT = 60  # in shortcut boxes: from the start of the text it belongs to
BESIDE_GAP = 10
MARK_PICTURES = {(False, False): 20, (False, True): 94, (True, False): 29, (True, True): 28}  # (current choice, focused)
CENTRED = (2, 8)  # alignment numbers in a text record
RIGHT = (4, 0x20)
UNKNOWN_WIDTH = 6
PLACEHOLDER = "--"  # the program puts something else there, or nothing
HIGHLIGHT_TEXT = 2  # the text record with the colour of an open category
NORMAL, FOCUSED, DISABLED = 0, 1, 2


class Tree:
    """The windows of one page and how they hang together."""

    def __init__(self, places) -> None:
        self.places = places
        self.children: dict[int, list[int]] = {}
        for i, p in enumerate(places[1:], 1):
            self.children.setdefault(p.parent, []).append(i)

    def __len__(self) -> int:
        return len(self.places)

    def rect(self, i: int) -> tuple[int, int, int, int]:
        p = self.places[i]
        return p.x, p.y, p.w, p.h

    def below(self, i: int) -> range:
        """The window and everything in it."""
        return range(i, self.places[i].last + 1)

    def above(self, i: int) -> list[int]:
        out = []
        while i:
            i = self.places[i].parent
            out.append(i)
        return out


class Scene:
    """What to draw: the visible windows, the focus, and what the program decides while it runs."""

    def __init__(self, visible, focus=None, disabled=(), text=None) -> None:
        self.visible, self.focus, self.disabled = set(visible), focus, set(disabled)
        self.text: dict[int, str] = dict(text or {})  # window -> text instead of the one in the tables
        self.picture: dict[int, int] = {}  # window -> picture instead of the one in the tables
        self.selected: set[int] = set()  # the open category: what is in it stays lit, its own window does not
        self.opened: int | None = None  # the row whose list is open: normal style, but its text in the highlight colour
        self.down: dict[int, int] = {}  # window -> pixels it is moved down
        self.beside: dict[int, int] = {}  # window -> the one with the text it follows on the same line
        self.marks_follow_text = False
        self.bars = None  # function (canvas, dx, dy), draws the level bars

    def lit(self, tree: Tree) -> set[int]:
        out = set(tree.below(self.focus)) if self.focus is not None else set()
        for w in self.selected:
            out |= set(tree.below(w)) - {w}
        return out


def _letters(res, text: str, font, gap: int) -> list[tuple]:
    """[(font, glyph number, step to the next letter)]; a letter the font lacks comes from another one."""
    out = []
    for ch in text:
        if ord(ch) < 32:
            continue
        for f in (font, *res.fonts.values()):
            i = f.index(ord(ch)) if f.glyphs else None
            if i is not None:
                out.append((f, i, (f.bbox[i][1] or UNKNOWN_WIDTH) + gap))
                break
    return out


def draw_text(cv, res, text, font, rect, colour, align, gap, alpha=255) -> tuple[int, int]:
    """Draw one line of text into its window; returns the x where it starts and ends."""
    x, y, w, h = rect
    letters = _letters(res, text, font, gap)
    width = sum(step for _, _, step in letters)
    if width > w and letters:
        dots = _letters(res, "...", font, gap)
        room, kept = w - sum(step for _, _, step in dots), []
        for letter in letters:
            if room < letter[2]:
                break
            room -= letter[2]
            kept.append(letter)
        letters = kept + dots
        width = sum(step for _, _, step in letters)
    pen = start = x + (w - width) // 2 if align in CENTRED else x + w - width if align in RIGHT else x
    top = y + (h - (letters[0][0].height if letters else 0)) // 2
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, cv.w), min(y + h, cv.h)
    colour = canvas.rgb(colour)
    for font, i, step in letters:
        full = (1 << font.bpp) - 1
        for yy, row in enumerate(font.glyph_pixels(i), top):
            if y0 <= yy < y1:
                for xx, v in enumerate(row, pen):
                    if v and x0 <= xx < x1:
                        cv.blend(xx, yy, colour, 255 * v // full, alpha)
        pen += step
    return start, pen


def paint(res, page: int, tree: Tree, scene: Scene, language: int, size, origin=(0, 0), log=None) -> canvas.Canvas:
    """Draw a scene of page 1 to 6. `origin` is added to every position; `log` collects (window, part, rectangle, number)."""
    t = res.tables
    windows, styles, alphas = t.windows[page - 1], t.styles[page - 1], t.window_alphas(page)
    cv = canvas.Canvas(*size)
    lit, text_at = scene.lit(tree), {}
    opened = tree.below(scene.opened) if scene.opened is not None else ()
    for i in sorted(scene.visible):
        x, y, w, h = tree.rect(i)
        x, y = x + origin[0], y + origin[1] + scene.down.get(i, 0)
        kind, parent = windows[i].kind, tree.places[i].parent
        if kind in BARS:
            continue
        if scene.marks_follow_text and kind == MARK and parent in text_at:
            x = text_at[parent][0] - MARK_LEFT
        elif scene.beside.get(i) in text_at:
            x = text_at[scene.beside[i]][1] + BESIDE_GAP
        rect = (x, y, w, h)
        clip = (x, y, x + w, y + h)
        state = DISABLED if i in scene.disabled else FOCUSED if i in lit else NORMAL
        alpha = alphas[i][state] if i in alphas else 255
        for part, number in t.style_lists.get(styles[i][state], ()):
            if log is not None:
                log.append((i, part, rect, number))
            if part == PART_FILL:
                colour = t.fills[number].colour
                if colour >> 24:
                    cv.fill(*rect, canvas.rgb(colour), clip, alpha)
            elif part == PART_PICTURE:
                got = res.picture(scene.picture.get(i, t.pictures[number].index))
                if got:
                    cv.picture(*got, *rect, clip, alpha)
            elif part == PART_TEXT:
                record = t.texts[number]
                text = scene.text[i] if i in scene.text else res.text(language, record.string)
                if text and (text != PLACEHOLDER or i in scene.text):
                    colour = t.texts[HIGHLIGHT_TEXT].colour if i in opened else record.colour
                    text_at[i] = draw_text(cv, res, text, res.font(record.font, language), rect, colour, record.align,
                                           record.spacing, alpha)
    if scene.bars:
        scene.bars(cv, *origin)
    return cv
