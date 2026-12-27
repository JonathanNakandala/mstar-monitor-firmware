"""What is installed in a flash image: start-up check, loader, menu manager, menu copies, calibration, and whether they
fit together. Worked out from the bytes. Reads only, and says nothing that belongs to one monitor.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import calstore, flashcopy, identity, ladder, layout, loader_emu, module
from .firmware import Descriptor, ImageError, le32

STOCK_APP = "1a9f57c7d185155d38977fe0568c1621f378e696e208972146a36a69d36bb7be"  # sha256, firmware M2T102, unpacked
STOCK_PREFIX = "15ac6924c3f050d95c1158e17811b9e04a3062d8fde25a2de38e2605a23b2981"  # ladder._prefix of it
# The menus of ladder.LINTED_BODIES, by the name in their Firmware row.
MENUS = {
    "a9a28ed6e9ee73eef3fff516b7f3f8523b343682ff99ff058e66073d1b97bc6c": "M2T102 C1",
    "b09494673519970baa5a3f239fb94dc5f2f9addd0424293019d4b67189c7045d": "M2T102 C2",
    "ed757102dcadd3e6ba82a65bfb790e0255ee225050036516713a2222ba7332b0": "M2T102 C3",
    "3ddd7aab2a0e4a929003df7a40f72dca2c6ce49c2901573b0fd94f5e81a7112c": "M2T102 C4",
}
ERRORS = (ImageError, loader_emu.WouldNotBoot, ValueError, IndexError, OverflowError, KeyError)


@dataclass
class Installed:
    known: bool = False  # a UP2718Q image this tool can judge
    starts: bool | None = None  # None: not known
    stock: bool = False
    loader: bool = False
    manager: bool = False
    runs: str | None = None  # the menu that runs: "copy a (M2T102 C4)", or None for the stock menu
    lines: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


CLOSED = 0x15E478  # Secure R2 begins here, four bytes after the start-up range of M2T102. Never read by `status`


def spans(head: bytes) -> list[tuple[int, int]]:
    """The parts of the chip that `describe` looks at, given its first 128 KB. The start-up range ends where the
    descriptor says; Secure R2 is not in any of them."""
    desc = Descriptor.at(head, layout.DESCRIPTOR)
    if not 0x20000 <= desc.prefix < desc.end <= CLOSED:
        raise ImageError("the start-up descriptor points somewhere unexpected")
    return [(desc.prefix, desc.end), (layout.MODULE_AREA, layout.MODULE_AREA + layout.SECTOR),
            *((at, at + layout.CODE_COPY_BYTES) for at in layout.CODE_COPIES),
            *((at, at + layout.CALIBRATION_BYTES) for at in layout.CALIBRATION_COPIES)]


HEAD = 0x20000


def read_parts(read: Callable[[int, int], bytes], chunk: int = 0x4000) -> bytes:
    """A 16 MB image with the parts that matter read from the chip, twice, and FF elsewhere."""
    image = bytearray(b"\xff" * layout.FLASH_SIZE)

    def fill(start: int, end: int) -> None:
        # Not rounded up to a sector: after the start-up range comes the closed area.
        for at in range(start // layout.SECTOR * layout.SECTOR, end, chunk):
            size = min(chunk, end - at)
            data = read(at, size)
            if len(data) != size or read(at, size) != data:
                raise flashcopy.BackupFailed(f"two reads of {at:#x} differ")
            image[at : at + size] = data

    fill(0, HEAD)
    try:
        parts = spans(bytes(image))
    except ImageError:
        return bytes(image)  # `describe` then says that it is no UP2718Q image
    for start, end in parts:
        fill(start, end)
    return bytes(image)


def _blank(data: bytes) -> bool:
    return not data.strip(b"\xff") or not data.strip(b"\0")


def describe(image: bytes) -> Installed:
    out = Installed()
    if len(image) != layout.FLASH_SIZE:
        return _unknown(out, image, f"it holds {len(image)} bytes, a whole UP2718Q flash {layout.FLASH_SIZE}")
    try:
        identity.Registry().check_images(flashcopy.FAMILY, {"given": image})
    except identity.IdentityRefused as e:
        return _unknown(out, image, str(e))
    out.known = True
    app = b""
    try:
        app = loader_emu.boot(image).app
        out.starts = True
        out.lines.append("start-up check   passes: the boot loader would start this application")
    except ERRORS as e:
        out.starts = False
        out.problems.append(f"the start-up check FAILS ({e}): a monitor with this content would not start")
        out.lines.append("start-up check   FAILS")
        return out
    version, digest = flashcopy.firmware_version(app), ladder.sha256(app)
    kind = {STOCK_APP: "stock", ladder.CLAMP_APP: "stock with the start-up clamp",
            ladder.FIXES_APP: "stock with the start-up clamp and the fixes"}.get(digest)
    out.lines.append(f"application      {version or 'version not found'}, {kind or 'CHANGED in a way this tool does not know'}")
    prefix = ladder._prefix(image)
    out.loader = prefix == ladder.LOADER_PREFIX
    out.lines.append("loader           " + ("installed (starts a module, and leaves it out after a failed start)" if out.loader else
                                            "none" if prefix == STOCK_PREFIX else "CHANGED in a way this tool does not know"))
    sector = image[layout.MODULE_AREA : layout.MODULE_AREA + layout.SECTOR]
    out.manager = ladder._sector_is(image, layout.MODULE_AREA, ladder.MANAGER_SECTOR)
    armed = sector[:4] == module.MAGIC
    out.lines.append("menu manager     " + ("installed" if out.manager else
                                            "another module, which this tool does not know" if armed else
                                            "none" if _blank(sector) else "switched off or damaged: it has no valid header"))
    running = _copies(image, out)
    active = out.loader and out.manager and kind not in (None, "stock")
    _calibration(image, app, running, out)
    if active and running:
        out.runs = f"copy {running[0]} ({running[1]})"
    if out.manager and not out.loader:
        out.problems.append("the manager is there but no loader starts it")
    if running and not active and not armed:
        out.lines.append("                 the menu copies are not used: nothing starts them")
    if out.loader and armed and not out.manager:
        out.problems.append("the loader would start a module that this tool does not know")
    extra = [image[at : at + layout.CODE_COPY_BYTES] for at in (*layout.CODE_COPIES, *layout.CALIBRATION_COPIES)]
    out.stock = digest == STOCK_APP and prefix == STOCK_PREFIX and _blank(sector) and all(map(_blank, extra))
    out.lines.append("menu that runs   " + (out.runs or ("not known" if out.loader and armed and not out.manager
                                                         else "the stock menu")))
    if out.runs:
        out.lines.append("                 (unless the manager set that copy aside after a failed start: that is noted "
                         "in the settings memory, not here)")
    if out.stock:
        out.lines.append("                 STOCK: nothing of this project is installed")
    return out


def _copies(image: bytes, out: Installed) -> tuple[str, str] | None:
    """Describe both menu copies; (letter, menu name) of the one the manager would take."""
    best = None
    for letter, at in zip("ab", layout.CODE_COPIES):
        block = image[at : at + layout.CODE_COPY_BYTES]
        if _blank(block):
            text = "empty"
        elif why := ladder.copy_problem(block, at):
            text = f"not usable ({why})"
            out.problems.append(f"menu copy {letter} is not usable; the manager takes the other one")
        else:
            digest, number = ladder.copy_digest(block), le32(block, 0x18)
            name = MENUS.get(digest, "a menu this tool does not know")
            text = f"{name}, number {number}"
            if best is None or (number, digest) > best[0]:
                best = ((number, digest), letter, name)
        out.lines.append(f"menu copy {letter}      {text}")
    return best and best[1:]


def _calibration(image: bytes, app: bytes, running: tuple[str, str] | None, out: Installed) -> None:
    usable = []
    for letter, at in zip(calstore.NAMES, layout.CALIBRATION_COPIES):
        copy = calstore.block_of(image, at)
        if calstore.blank(copy):
            text = "empty"
        elif why := calstore.problem(copy, app):
            text = f"not usable ({why})"
            out.problems.append(f"calibration copy {letter} is not usable")
        else:
            text = f"HDR calibration, number {calstore.sequence(copy)}"
            usable.append(letter)
        out.lines.append(f"calibration {letter}    {text}")
    if usable and (not running or ladder.running_body(image) not in ladder.CALIBRATION_READERS):
        out.problems.append("there is calibration data, but the menu that runs does not read it")


def _unknown(out: Installed, image: bytes, why: str) -> Installed:
    out.lines += [f"This is not a UP2718Q flash image that this tool knows: {why}", "What can be told:",
                  f"  size            {len(image)} bytes"]
    try:
        registry = identity.Registry()
        shape = identity.shape_of(image, registry.descriptor_candidates())
        names = registry.matching(shape) if shape.descriptor_at is not None or shape.table_at is not None else []
        out.lines += [f"  part table      {'found at ' + hex(shape.table_at) if shape.table_at is not None else 'not found'}",
                      f"  descriptor      {'found at ' + hex(shape.descriptor_at) if shape.descriptor_at is not None else 'not found'}",
                      f"  looks like      {', '.join(names) or 'no monitor this project has data for'}"]
    except ERRORS as e:
        out.lines.append(f"  structure       not readable ({e})")
    out.lines += ["What cannot be told: whether it would start, and whether anything is installed in it.",
                  "More can be read with `mstarfw identify FILE` and `mstarfw list FILE`; this tool will not write it."]
    return out



def report(found: Installed) -> str:
    out = list(found.lines)
    if found.known:
        out.append("fits together    " + ("yes" if not found.problems else "NO"))
    return "\n".join([*out, *(f"  - {p}" for p in found.problems)])


def of_file(path: Path) -> Installed:
    from . import inputs

    return describe(inputs.read(path))
