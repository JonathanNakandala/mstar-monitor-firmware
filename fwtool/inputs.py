"""Reading the files a command is given. One kind is refused by name: a program built for the emulator."""

from pathlib import Path


class NotForFlash(Exception):
    """The file is not something that may go near a flash chip."""


def elf_problem(name: str, data: bytes) -> str | None:
    if data[:4] == b"\x7fELF":
        return (f"{name} is an ELF program, as the compiler makes for the emulator. It is no flash image and no menu or "
                "module body: run it in the emulator (`emu`), do not flash it")
    return None


def read(path: Path) -> bytes:
    data = Path(path).read_bytes()
    if reason := elf_problem(str(path), data):
        raise NotForFlash(reason)
    return data
