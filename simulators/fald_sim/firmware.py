"""Tables read from the decompressed application image at run time.

No firmware bytes are stored in this package. Put the decompressed application of your own Dell UP2718Q file at
`private/aeon_main_app.bin` (`mstarfw extract` writes it), or name it in the environment variable `DELL_APPLICATION`.
"""

import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
IMAGE = Path(os.environ.get("DELL_APPLICATION") or ROOT / "private/aeon_main_app.bin")
RAM_BASE = 0x203800  # RAM address = file offset + this

CONFIG = 0x3BDF6C
INPUT_CURVES = 0x3BDEEC  # 16 little-endian pointers to 256-byte tables; 0 = identity
OUTPUT_CURVES = 0x3BDF2C
POWER_BUDGET = 0x3BEA78  # u32


@dataclass(frozen=True)
class Firmware:
    config: bytes
    input_curves: tuple
    output_curves: tuple
    power_budget: int


def load(path: Path = IMAGE) -> Firmware:
    if not Path(path).is_file():
        raise SystemExit(f"{path} is missing. It is the decompressed application of a Dell UP2718Q firmware file:\n"
                         "  poetry run mstarfw extract FILE --out mstarfw/out/fald\n"
                         "  mkdir -p private && cp mstarfw/out/fald/application.bin private/aeon_main_app.bin")
    data = Path(path).read_bytes()

    def at(ram: int, size: int) -> bytes:
        chunk = data[ram - RAM_BASE : ram - RAM_BASE + size]
        if ram < RAM_BASE or len(chunk) != size:
            raise ValueError(f"address {ram:#x} is outside {path}")
        return chunk

    def curves(table: int) -> tuple:
        out = []
        for i in range(16):
            ptr = int.from_bytes(at(table + 4 * i, 4), "little")
            out.append(np.frombuffer(at(ptr, 256), np.uint8).astype(np.int64) if ptr else None)
        return tuple(out)

    return Firmware(
        config=at(CONFIG, 0x50),
        input_curves=curves(INPUT_CURVES),
        output_curves=curves(OUTPUT_CURVES),
        power_budget=int.from_bytes(at(POWER_BUDGET, 4), "little"),
    )
