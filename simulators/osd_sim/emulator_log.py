"""Draws the menu from the drawing requests the firmware made in the emulator: a check on the emulator's own pictures.

`emu keys --osd-log FILE --osd-full` writes the requests (schema `emu.osd.log/1`), `--osd-render` draws them with the emulator's Rust
code. This is a second renderer, written separately. It takes only the log and the texts, pictures and fonts of your firmware file; the
SHA-256 of each picture must equal the one the emulator prints. For the Dell UP2718Q and UP3218K.

What a request can be: 2 fill, 3 text by number, 4 picture, 5 part of a level bar, 6 text set by the program (its letters are in the log).
A request does not name its window. It goes to the topmost shown window with exactly its rectangle, else to the topmost that
contains it, else to the ground layer. That rule is inferred. The UP3218K's log also says what is copied to the screen (`Copied`).

A colour gradient is approximate: how the chip rounds and dithers is not known. `gradients` counts them.
"""

from __future__ import annotations

import bisect

from . import canvas, paint
from .resources import TextAndPictures

SCHEMA = "emu.osd.log/1"
SCREEN = (3840, 2160)
# State numbers of "no menu" (the picture is wiped after a marker with one), as in the emulator's menu descriptions.
IDLE = {"dell-up2718q": (0x10,), "dell-up3218k": (9, 2), "dell-up3218k-m2t102": (9, 2)}
KEY = (8, 8, 0)  # the menu layer's "see through" colour (inferred): the video shows there
ACROSS, DOWN, BOTH, ACROSS_AND_BACK, DOWN_AND_BACK = GRADIENTS = (2, 4, 0x64, 0x16, 0x32)  # style numbers; any other is plain
MANY = 48  # areas to redraw, before they are joined
PARTITIONS = {"dell-up2718q": (0x810, 0x820), "dell-up3218k": (0x811, 0x821), "dell-up3218k-m2t102": (0x811, 0x821)}


def resources_for(log: dict, image) -> TextAndPictures:
    if log.get("schema") != SCHEMA or log.get("detail") != "full":
        raise ValueError("this is not a full drawing log: run `emu keys` with --osd-log FILE --osd-full")
    board = log.get("board")
    if board not in PARTITIONS:
        raise ValueError(f"only logs of {', '.join(PARTITIONS)} can be drawn, this one is of {board}")
    return TextAndPictures(image, *PARTITIONS[board])


class _Window:
    def __init__(self) -> None:
        self.x = self.y = 0
        self.shown = False
        self.picture: canvas.Canvas | None = None
        self.parent: int | None = None
        self.record: tuple[int, int, int, int] | None = None  # its place in the tables
        self.moved: tuple[int, int] | None = None

    @property
    def area(self):
        p = self.picture
        return (self.x, self.y, self.x + p.w, self.y + p.h) if p else None

    def matches(self, x, y, w, h) -> bool:
        return self.picture is not None and self.area == (x, y, x + w, y + h)

    def holds(self, x, y, w, h) -> bool:
        if self.picture is None:
            return False
        x0, y0, x1, y1 = self.area
        inside = x0 <= x < x1 and y0 <= y < y1
        return inside if self.record is None else inside and x + w <= x1 and y + h <= y1


class Windows:
    """Where each window is, whether it shows, and what was drawn in it."""

    def __init__(self, size) -> None:
        self.ids: list[int] = []
        self.by_id: dict[int, _Window] = {}
        self.ground, self.out = canvas.Canvas(*size), canvas.Canvas(*size)
        self.redraw: list[tuple[int, int, int, int]] = []

    def _get(self, i: int) -> _Window:
        if i not in self.by_id:
            self.by_id[i] = _Window()
            bisect.insort(self.ids, i)
        return self.by_id[i]

    def _touch(self, area) -> None:
        if area and area[2] > area[0] and area[3] > area[1]:
            self.redraw.append(area)
            if len(self.redraw) > MANY:
                x0, y0, x1, y1 = zip(*self.redraw)
                self.redraw = [(min(x0), min(y0), max(x1), max(y1))]

    def show(self, first: int, on: bool, last: int | None) -> None:
        self._get(first)
        for i in self.ids:
            w = self.by_id[i]
            if first <= i <= max(first, last or first) and w.shown != on:
                w.shown = on
                self._touch(w.area)
        if on:
            self._place()

    def record(self, i: int, parent: int, rect) -> None:
        w = self._get(i)
        w.parent, w.record = parent, tuple(rect)
        size = (rect[2], rect[3]) if rect[2] > 0 and rect[3] > 0 else None
        if size != ((w.picture.w, w.picture.h) if w.picture else None):
            if w.shown:
                self._touch(w.area)
            w.picture = canvas.Canvas(*size) if size else None

    def move(self, i: int, x: int, y: int) -> None:
        self._get(i).moved = (x, y)
        self._place()

    def _place(self) -> None:
        """A window that was moved is where it was moved to; the others keep their distance to their parent."""
        root = next((w.moved for w in map(self.by_id.get, self.ids) if w.moved and w.record is None), None)
        for i in self.ids:
            w = self.by_id[i]
            if w.moved:
                at = w.moved
            elif w.record:
                x, y = w.record[:2]
                parent = self.by_id.get(w.parent) if w.parent < i else None
                if parent and (parent.moved or parent.record):
                    px, py = parent.record[:2] if parent.record else (0, 0)
                    at = (parent.x + x - px, parent.y + y - py)
                elif parent is None and w.parent and root:
                    at = (root[0] + x, root[1] + y)  # its parent never appeared in the log
                else:
                    at = (x, y)
            else:
                continue
            if at != (w.x, w.y):
                if w.shown:
                    self._touch(w.area)
                w.x, w.y = at
                if w.shown:
                    self._touch(w.area)

    def _owner(self, x, y, w, h) -> _Window | None:
        if w <= 0 or h <= 0:
            return None
        shown = [win for i in reversed(self.ids) if (win := self.by_id[i]).shown]
        for win in shown:
            if win.matches(x, y, w, h):
                return win
        for win in shown:
            if win.holds(x, y, w, h):
                return win
            if win.picture is None and win.record is None and (win.x, win.y) == (x, y):
                win.picture = canvas.Canvas(w, h)  # the first request at its corner is its background
                return win
        return None

    def draw(self, rect, painter) -> None:
        x, y, w, h = rect
        win = self._owner(x, y, w, h)
        if win:
            painter(win.picture, (x - win.x, y - win.y, w, h))
        else:
            painter(self.ground, (x, y, w, h))
        self._touch((x, y, x + w, y + h))

    def compose(self, see_through: bool = True) -> canvas.Canvas:
        out, areas = self.out, self.redraw
        self.redraw = []
        for x0, y0, x1, y1 in areas:
            x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, out.w), min(y1, out.h)
            if x1 <= x0 or y1 <= y0:
                continue
            piece = self.ground.crop(x0, y0, x1 - x0, y1 - y0)
            for w in map(self.by_id.get, self.ids):
                if w.shown and w.picture:
                    piece.paste(w.picture, w.x - x0, w.y - y0)
            if see_through:
                _hide_key(piece)
            for y in range(piece.h):
                at = 4 * ((y0 + y) * out.w + x0)
                out.buf[at : at + 4 * piece.w] = piece.buf[4 * y * piece.w : 4 * (y + 1) * piece.w]
        return out

    def wipe(self) -> None:
        self.redraw = []
        for c in (self.ground, self.out, *(w.picture for w in self.by_id.values() if w.picture)):
            c.buf[:] = bytes(len(c.buf))
        for w in self.by_id.values():
            w.shown = False


def _hide_key(cv: canvas.Canvas) -> None:
    for o in range(0, len(cv.buf), 4):
        if cv.buf[o + 3] and tuple(cv.buf[o : o + 3]) == KEY:
            cv.buf[o : o + 4] = bytes(4)


class Copied:
    """For firmware that draws into a hidden buffer and then copies areas of it to the screen (the UP3218K). Windows play no part."""

    def __init__(self, size) -> None:
        self.hidden, self.out = canvas.Canvas(*size), canvas.Canvas(*size)

    def draw(self, rect, painter) -> None:
        painter(self.hidden, rect)

    def _area(self, rect) -> tuple[int, int, int, int]:
        x, y, w, h = rect
        x0, y0 = max(x, 0), max(y, 0)
        return x0, y0, max(min(x + w, self.out.w) - x0, 0), max(min(y + h, self.out.h) - y0, 0)

    def _put(self, cv: canvas.Canvas, piece: canvas.Canvas, x: int, y: int) -> None:
        for row in range(piece.h):
            at = 4 * ((y + row) * cv.w + x)
            cv.buf[at : at + 4 * piece.w] = piece.buf[4 * row * piece.w : 4 * (row + 1) * piece.w]

    def copy(self, rect, see_through: bool) -> None:
        x, y, w, h = self._area(rect)
        if w and h:
            piece = self.hidden.crop(x, y, w, h)
            if see_through:
                _hide_key(piece)
            self._put(self.out, piece, x, y)

    def clear(self, buffer: int, colour: int, rect, see_through: bool) -> None:
        """Fill part of a buffer: number 0 is the hidden one, the others are on the screen."""
        x, y, w, h = self._area(rect)
        if w and h:
            piece = canvas.solid(w, h, canvas.rgb(colour)) if colour >> 24 else canvas.Canvas(w, h)
            if buffer and see_through:
                _hide_key(piece)
            self._put(self.hidden if buffer == 0 else self.out, piece, x, y)

    def compose(self, see_through: bool = True) -> canvas.Canvas:
        return self.out

    def wipe(self) -> None:
        self.out.buf[:] = bytes(len(self.out.buf))


def _number(record: bytes, at: int, size: int = 4) -> int:
    return int.from_bytes(record[at : at + size], "little")


def _slope(first: int, last: int, side: int) -> int:
    """Change per pixel in 1/4096, as the firmware works it out for the chip: rounded towards zero."""
    if side < 2:
        return 0
    size = (abs(last - first) << 12) // (side - 1)
    return size if last > first else -size


def _towards(first: int, last: int, part: int, whole: int) -> int:
    change = abs(last - first) * part // whole
    return first + (change if last > first else -change)


def _gradient(cv, x, y, w, h, first: int, last: int, style: int, clip) -> None:
    if style == ACROSS_AND_BACK:
        _gradient(cv, x, y, w // 2, h, first, last, ACROSS, clip)
        _gradient(cv, x + w // 2, y, w // 2, h, last, first, ACROSS, clip)
        return
    if style == DOWN_AND_BACK:
        _gradient(cv, x, y, w, h // 2, first, last, DOWN, clip)
        _gradient(cv, x, y + h // 2, w, h // 2, last, first, DOWN, clip)
        return
    steps = []
    for shift in (16, 8, 0):
        a, b = first >> shift & 255, last >> shift & 255
        middle = {ACROSS: b, DOWN: a}.get(style)  # the colour in the top right corner
        if middle is None:
            middle = _towards(a, b, w * w, max(w * w + h * h, 1))
        steps.append((a, _slope(a, middle, w), _slope(middle, b, h)))
    for row in range(h):
        for column in range(w):
            colour = [min(max(a + (right * column + down * row >> 12), 0), 255) for a, right, down in steps]
            cv.fill(x + column, y + row, 1, 1, tuple(map(canvas.five_bits, colour)), clip)


def _two_colours(record: bytes) -> tuple[int, int, int] | None:
    """First colour, last colour and style, if this fill is a gradient."""
    if len(record) < 12:
        return None
    first, last, style = (_number(record, at) for at in (0, 4, 8))
    return (first, last, style) if first >> 24 and first != last and style in GRADIENTS else None


def _is_block(kind: int, record: bytes) -> bool:
    if kind == 2:
        return len(record) >= 4
    if kind != 5 or len(record) < 8:
        return False
    if record[:4] == record[4:8]:
        return True
    return len(record) >= 24 and not (_number(record, 16) == 1 and record[21])  # two colours and round corners: not drawn


def gradients(entries) -> int:
    """How many requests of a log are colour gradients."""
    fills = ((e["type"], bytes.fromhex(e["rec"])) for e in entries if e.get("op") == "draw" and e["type"] in (2, 5))
    return sum(_is_block(kind, record) and _two_colours(record) is not None for kind, record in fills)


def _paint(cv, res, language: int, entry: dict, rect) -> None:
    record, kind = bytes.fromhex(entry["rec"]), entry["type"]
    x, y, w, h = rect
    clip = (x, y, x + w, y + h)
    if _is_block(kind, record):
        if two := _two_colours(record):
            return _gradient(cv, x, y, w, h, *two, clip)
        colour = _number(record, 0)
        if colour >> 24:
            cv.fill(x, y, w, h, canvas.rgb(colour), clip)
    elif kind == 4 and len(record) >= 2:
        got = res.picture(_number(record, 0, 2))
        if got:
            cv.picture(*got, x, y, w, h, clip)
    elif kind in (3, 6) and len(record) >= (12 if kind == 3 else 16):
        text = res.text(language, _number(record, 2, 2)) if kind == 3 else entry.get("text")
        style = record[4:] if kind == 3 else record[8:]  # colour, alignment, flags, gap
        if text:
            gap = style[6] if style[5] & 0x40 else 0
            paint.draw_text(cv, res, text, res.font(record[0], language), rect, _number(style, 0), style[4], gap)


def play(entries, res, language: int = 0, size=SCREEN, on_mark=None, see_through: bool = True, idle=()) -> canvas.Canvas:
    """Follow the log; calls `on_mark(name, picture)` at each marker and returns the last picture."""
    copied = any(e.get("op") == "present" for e in entries)
    windows = Copied(size) if copied else Windows(size)
    for e in entries:
        match e.get("op"):
            case "mark":
                picture = windows.compose(see_through)
                if on_mark:
                    on_mark(e.get("label", ""), picture)
                if e.get("ui") in idle:
                    windows.wipe()
            case "draw":
                windows.draw(e["rect"], lambda cv, rect, e=e: _paint(cv, res, language, e, rect))
            case "present" if copied:
                windows.copy(e["rect"], see_through)
            case "clear" if copied:
                windows.clear(e["buffer"], e["argb"], e["rect"], see_through)
            case _ if copied:
                pass
            case "show":
                windows.show(e["hwnd"], bool(e["on"]), e.get("last"))
            case "geom":
                windows.record(e["hwnd"], e["parent"], e["rect"])
            case "move":
                windows.move(e["hwnd"], e["x"], e["y"])
    return windows.compose(see_through)
