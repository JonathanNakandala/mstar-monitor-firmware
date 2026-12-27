"""The zone grid: how many backlight zones a simulated monitor has. The default is the Dell UP2718Q's 24 x 16.

The picture is always 3840 x 2160 panel pixels. Zone borders are at `i * size // count`, so a count that does not divide
the picture gives zones that differ by one pixel; statistics divide by each zone's own pixel count.
"""

from dataclasses import dataclass

import numpy as np

PANEL_W, PANEL_H = 3840, 2160
MAX_COLS, MAX_ROWS = 128, 72  # a zone is then at least 30 x 30 pixels (6 x 6 simulation pixels)


@dataclass(frozen=True)
class Layout:
    cols: int = 24
    rows: int = 16

    def __post_init__(self):
        if not (1 <= self.cols <= MAX_COLS and 1 <= self.rows <= MAX_ROWS):
            raise ValueError(f"zones must be 1..{MAX_COLS} across and 1..{MAX_ROWS} down, got {self.cols}x{self.rows}")

    @classmethod
    def parse(cls, text: str) -> "Layout":
        cols, sep, rows = text.lower().partition("x")
        if not (sep and cols.isdigit() and rows.isdigit()):
            raise ValueError(f"zones are written ACROSSxDOWN, such as 32x18, got {text!r}")
        return cls(int(cols), int(rows))

    @property
    def zones(self) -> int:
        return self.cols * self.rows

    @property
    def shape(self) -> tuple:
        return (self.rows, self.cols)

    @property
    def x_edges(self) -> tuple:
        return tuple(i * PANEL_W // self.cols for i in range(self.cols + 1))

    @property
    def y_edges(self) -> tuple:
        return tuple(i * PANEL_H // self.rows for i in range(self.rows + 1))

    @property
    def pitch(self) -> float:
        """Zone size in panel pixels (geometric mean of width and height): the unit of the light-spread sigmas."""
        return ((PANEL_W / self.cols) * (PANEL_H / self.rows)) ** 0.5

    def __str__(self) -> str:
        return f"{self.cols}x{self.rows}"


DELL = Layout()


def reduce_zones(code: np.ndarray, layout: Layout) -> tuple:
    """(sum, maximum, pixel count) per zone of a 2160 x 3840 picture, int64, shape (rows, cols)."""
    xs, ys = np.array(layout.x_edges), np.array(layout.y_edges)
    total = np.add.reduceat(np.add.reduceat(code, ys[:-1], axis=0, dtype=np.int64), xs[:-1], axis=1)
    peak = np.maximum.reduceat(np.maximum.reduceat(code, ys[:-1], axis=0), xs[:-1], axis=1)
    return total, peak.astype(np.int64), np.outer(np.diff(ys), np.diff(xs))
