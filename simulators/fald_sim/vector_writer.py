"""Line writer for the golden vector files (see export_fald_vectors)."""

from pathlib import Path

import numpy as np


class Writer:
    def __init__(self):
        self.lines = []

    def put(self, case: str, field: str, value) -> None:
        arr = np.asarray(value).ravel()
        if arr.dtype.kind == "f":
            toks = [repr(float(v)) for v in arr]
        else:
            toks = [str(int(v)) for v in arr]
        self.lines.append(f"{case}\t{field}\t{' '.join(toks)}")

    def text(self, case: str, field: str, value: str) -> None:
        self.lines.append(f"{case}\t{field}\t{value}")

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(self.lines) + "\n")
