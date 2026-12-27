"""What the loop turns: the matrix, the PQ curve in front of it and the three final tables behind it.

    signal -> curve (65 points, PQ to PQ) -> PQ decode -> stock tone step -> matrix -> 1/2.2 stage -> final table -> panel
"""

from dataclasses import dataclass

import numpy as np

from . import packed_table
from .link import format2
from .model import pq_nits

TOP = 16320  # the firmware's full scale of a final table, not 16383
POINTS = np.linspace(0, 1, 65)
INDEX = np.linspace(0, 1, 256)
UNIT = 0xFF00
NO_CLIP = 10000  # the limit is in the curve; the firmware's own 330 cd/m2 clip would cut a curve that raises levels


@dataclass(frozen=True)
class Controls:
    matrix: np.ndarray  # (3, 3)
    curve: np.ndarray  # (65,) PQ codes
    tables: np.ndarray  # (3, 256) 0..1

    @classmethod
    def neutral(cls) -> "Controls":
        return cls(np.eye(3), POINTS.copy(), np.tile(INDEX, (3, 1))).rounded()

    @classmethod
    def from_block(cls, block: bytes, name: str) -> "Controls":
        """What `into` put there."""
        entry = block[format2.entry_at(name) :][: format2.ENTRY_BYTES]
        matrix = np.frombuffer(entry, "<i2", 9, 8).reshape(3, 3) / 1024
        tables = [packed_table.unpack_channel(entry[28 + 320 * i : 348 + 320 * i]) / TOP for i in range(3)]
        return cls(matrix, np.frombuffer(entry, "<u2", 65, 992) / UNIT, np.array(tables))

    def louder(self, gain: float) -> "Controls":
        return Controls(self.matrix * gain, self.curve, self.tables).rounded()

    def rounded(self) -> "Controls":
        """As the monitor will hold it."""
        matrix = np.rint(np.clip(self.matrix * 1024, -4095, 4095))
        for row in matrix:  # white must not pass full scale by rounding
            if 1024 < row.sum() < 1028:
                row[np.argmax(row)] -= row.sum() - 1024
        curve = np.maximum.accumulate(np.rint(np.clip(self.curve, 0, 1) * UNIT)) / UNIT
        tables = [packed_table.unpack_channel(packed_table.pack_channel(_steps(t))) / TOP for t in self.tables]
        return Controls(matrix / 1024, curve, np.array(tables))

    def towards(self, other: "Controls", share: float) -> "Controls":
        return Controls(*(a + share * (b - a) for a, b in
                          ((self.matrix, other.matrix), (self.curve, other.curve),
                           (self.tables, other.tables)))).rounded()

    def decoded(self, codes) -> np.ndarray:
        """cd/m2 the PQ decoder is given for signal `codes`."""
        return pq_nits(np.interp(codes, POINTS, self.curve))

    def entry(self, name: str) -> bytes:
        return format2.entry(name, {
            "matrix": [int(v) for v in np.rint(self.matrix * 1024).ravel()],
            "table_hex": b"".join(packed_table.pack_channel(_steps(t)) for t in self.tables).hex(),
            "curve": [int(v) for v in np.rint(self.curve * UNIT)],
            "clip_nits": NO_CLIP,
        })

    def into(self, block: bytes, name: str) -> bytes:
        """`block` with this in the entry of mode `name`, sealed."""
        at = format2.entry_at(name)
        return format2.seal(block[:at] + self.entry(name) + block[at + format2.ENTRY_BYTES :])


def _steps(table) -> np.ndarray:
    return np.maximum.accumulate(np.rint(np.clip(table, 0, 1) * TOP)).astype(int)

