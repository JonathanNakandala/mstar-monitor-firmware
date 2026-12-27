"""The Dell UP2718Q 16 MiB flash dump as tools and tests read it: Secure R2 and the closed PM code range of both banks
are skipped on disk, never read into memory. Same ranges and same rebuilt stub head as
`emulator-rs/crates/emu-core/src/dump.rs`.

Use `read_image` for any firmware file. `read_whole` is only for a path that builds or checks a flashable image (whole-image
SHA-256, trailer CRC-32): a holed image written to a chip would erase Secure R2 and part of the PM code.
`tests/test_dell_dump_guard.py` lists who may call it.
"""

from pathlib import Path

SIZE = 0x1000000
PM_BANKS = (0x10080, 0x20080)
HOLES = (*((bank + 0x2520, bank + 0x2650) for bank in PM_BANKS), (0x15E478, 0x17E480))


def is_dell_dump(path: str | Path) -> bool:
    """By file name and size: the dump or its firmware-library copy. A renamed copy is not recognised."""
    real = Path(path).resolve()
    name = real.name.lower()
    named = name.startswith("up2718q-full") or ("up2718q" in name and "full-dump" in name)
    return named and real.is_file() and real.stat().st_size == SIZE


def read_skipping(path: str | Path) -> bytes:
    """Any file with `HOLES` never read from disk (0xFF there, nothing rebuilt), whatever its name or size."""
    size = Path(path).stat().st_size
    image = bytearray(b"\xff" * size)
    view = memoryview(image)
    at = 0
    # Unbuffered: a buffered reader would read ahead into the holes.
    with open(path, "rb", buffering=0) as f:
        for start, end in (*HOLES, (size, size)):
            f.seek(at)
            while at < min(start, size):
                got = f.readinto(view[at : min(start, size)])
                if not got:
                    raise ValueError(f"{path}: shorter than its size")
                at += got
            at = min(end, size)
    return bytes(image)


def read_holed(path: str | Path) -> bytes:
    """The 16 MiB dump with the holes as 0xFF, except the head of bank-switch stub 0, rebuilt from stub 1."""
    if Path(path).stat().st_size < SIZE:
        raise ValueError(f"{path}: shorter than 16 MiB")
    image = bytearray(read_skipping(path)[:SIZE])
    for bank in PM_BANKS:
        image[bank + 0x2649 : bank + 0x2650] = image[bank + 0x265B : bank + 0x2662]
    return bytes(image)


def read_scan(path: str | Path) -> bytes:
    """For the leak scanners: a file of flash-chip size is taken for a dump or a copy of one, whatever its name."""
    return read_skipping(path) if Path(path).stat().st_size == SIZE else Path(path).read_bytes()


def read_image(path: str | Path) -> bytes:
    """`Path.read_bytes`, except that the Dell dump comes back holed."""
    return read_holed(path) if is_dell_dump(path) else Path(path).read_bytes()


def read_whole(path: str | Path) -> bytes:
    """Every byte, holes included. See the module docstring."""
    return Path(path).read_bytes()
