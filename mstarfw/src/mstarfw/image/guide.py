"""What to do next with a file: the one place for this advice. `triage` prints it, and the other first commands show it on
stderr (`commands/_hints.py`), so that machine-readable output does not change.

`look` decides what the file is and picks commands that work on that file. The commands that explore one MStar image are
chosen in `nextsteps.py`; the advice after a command that wrote files is in `guide_after.py`. Nothing is written or run here.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

from mstarfw.codecs import resources
from mstarfw.core import containers, envcheck
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import load, sha256
from mstarfw.image import emulator_only, filekinds, identify as ident_mod
from mstarfw.image import layout as layout_mod
from mstarfw.image.access import closed_ids, closed_spans, masked
from mstarfw.image.guide_parts import RESOURCE_STEPS, START_PAGE, Guide, board_file, emulator, quoted
from mstarfw.image.nextsteps import new_name, out_name
from mstarfw.unpack.walk import Node, classify

NOT_FIRMWARE = "not-firmware"
IMAGE_CASES = ("known-monitor", "unknown-monitor")
FULL_FLASH = 16 << 20
PACKAGES = ("xar", "gzip", "cpio", "7z", "exe-zip", "upg3")  # what `triage` opens, besides ZIP
def monitor_page(repo: Path | None, board: str) -> str | None:
    """The documentation page of an emulator board: the file whose name begins its id."""
    if repo is None:
        return None
    if board.startswith("dell-up2718q"):
        return "docs/dell-up2718q/index.md"
    pages = [p.stem for p in (repo / "docs/monitors").glob("*.md") if p.stem != "index" and f"{board}-".startswith(f"{p.stem}-")]
    return f"docs/monitors/{max(pages, key=len)}.md" if pages else None


def boards_of(data: bytes, repo: Path | None) -> list[str]:
    """Emulator boards that match, looked up as `triage` does: the closed partitions are blanked first."""
    from mstarfw.image import triage_image

    if repo is None:
        return []
    lay = layout_mod.scan(data)
    return triage_image.board_matches(masked(data, closed_spans(lay, closed_ids(data))), repo)


def _image(path: Path, data: bytes, repo: Path | None, after: str, zipped: bool) -> Guide:
    """A whole MStar image, from a file or from the ZIP `path`."""
    from mstarfw.image import facts

    boards = boards_of(data, repo)
    img = containers.parse_image(data)
    dump = len(data) >= FULL_FLASH or len(img.rest) > 1024 and not img.whole_file_crc
    what = "an MStar firmware image as large as a whole flash chip" if dump else "an MStar firmware image"
    file = path
    g = Guide("known-monitor" if boards else "unknown-monitor", "")
    if after != "triage":
        g.add(f"mstarfw triage {quoted(path)}", "how it is put together, and the commands that show its text, pictures and tables")
    if zipped:
        folder = out_name("images")
        file = Path(folder) / f"{sha256(data)[:16]}.bin"
        g.add(f"mstarfw triage {quoted(path)} --out {quoted(folder)}", "copies the image out of the ZIP: the emulator and `board new` do not read ZIP files")
    if boards:
        g.says = f"This is {what} for a monitor the project knows: {', '.join(boards)}."
        if _can_run(repo, boards[0]):
            emulator(g, repo, f"run {quoted(file)} --ticks 2000", "worth trying: runs its program for 2 seconds of monitor time. Nothing is sent to a monitor")
        else:
            emulator(g, repo, f"discover {quoted(file)}", "runs its start-up code and says how far it gets. The main loop of this monitor is not known yet, "
                     "so `emu run` does not run it. Nothing is sent to a monitor")
        g.read += [p for p in (monitor_page(repo, boards[0]),) if p] + ["docs/osd/emulation.md (menus and buttons)"]
    else:
        g.says = f"This is {what} with the layout this tool reads, but no emulator profile matches it: a monitor new to the project."
        if repo is None:
            g.notes.append("Known monitors are recognised only inside a copy of the project's repository, and `board new` needs one too.")
        else:
            into = new_name("my-board")
            g.add(f"mstarfw board new {quoted(file)} --into {quoted(into)}", "drafts a board description from the file, and lists what is still missing")
            emulator(g, repo, f"discover {quoted(file)} --board {quoted(Path(into) / board_file(file))}",
                     "worth trying once `check` finds no failure: runs it with the draft and says what the hardware should answer. "
                     "Reaching the main loop is the real work")
            g.read += ["docs/tools/add-monitor.md", "docs/osd/tools.md (finding the menu)"]
    if _finds_code():
        g.add(f"mstarfw code summary {quoted(file)}", "where its program code is, as a start for finding what uses a text or an address")
    chip = (facts.boot_soc(data[: containers.find_table(data)]) or [None])[0]
    if chip and not chip.startswith("MST9U4"):
        g.notes.append(f"The chip is {chip}. What the documentation says about the hardware was found on the MST9U4 and may not hold for it.")
    if dump:
        g.notes.append("Did you read it from your own monitor? Then it holds that monitor's keys and serial number: do not share it. Read the chip twice and "
                       "compare the two files.")
    if changing := emulator_only.change_note(data):
        g.notes.append(changing)
    g.read.append(START_PAGE)
    return g


def _can_run(repo: Path, board: str) -> bool:
    """Whether `emu run` can run the board: it needs to know the main loop."""
    from mstarfw.image import boardcheck, boardfiles

    return boardcheck.level(boardfiles.load(repo.resolve()), board)[0] not in ("-", "identified")


def _finds_code() -> bool:
    """`mstarfw code` needs the compiled module, and one new enough."""
    from mstarfw.image import codescan

    try:
        return codescan.native() is not None
    except MstarfwError:
        return False


def _partial(path: Path, data: bytes, after: str) -> Guide:
    g = Guide("partial", "")
    lay = layout_mod.scan(data)
    ends = [e.address + e.length for e in lay.entries] + ([lay.desc[3]] if lay.desc else [])
    if lay.desc is None:
        g.says = "This looks like part of an MStar image: its partition table is there, but the start of the flash that belongs before it is missing or damaged."
    elif ends and max(ends) > len(data):
        g.says = f"This is an MStar image that is cut short: it goes on to byte {max(ends):,}, and the file ends at {len(data):,}."
    else:
        g.says = "This is an MStar image with damage in it, or one changed without fixing its checksums."
    if after != "check":
        g.add(f"mstarfw check {quoted(path)}", "names each part that is missing or damaged (exit code 2)")
    if after != "triage":
        g.add(f"mstarfw triage {quoted(path)}", "still lists the parts it can find")
    g.notes.append("Get the file again: download or unpack it once more, or read the chip again and compare. Not worth running in the emulator, "
                   "and never write it to a monitor.")
    g.read.append("docs/tools/inspecting.md")
    return g


def _unpack_yourself(g: Guide, path: Path, data: bytes) -> None:
    tool = shutil.which("7zz") or shutil.which("7z")
    if filekinds.is_dmg(data) and sys.platform == "darwin":
        g.add(f"hdiutil attach -readonly {quoted(path)}", "opens the disk image and prints its folder, /Volumes/NAME")
        g.notes += ["Find the firmware file in it, for example with `find /Volumes/NAME -name '*.dat'`, and copy it out: `mkdir -p out && cp THAT_FILE out/`.",
                    "Then eject the image: `hdiutil detach /Volumes/NAME`. Put a name with spaces in quotes."]
    elif tool:
        folder = out_name("unpacked")
        g.add(f"{Path(tool).name} x {quoted(path)} {quoted('-o' + folder)}", "unpacks it with 7-Zip, without running anything in it")
    else:
        g.notes.append("Unpack it with a program such as 7-Zip. You do not have to run the updater.")
    g.notes.append("Then run `mstarfw triage` on the firmware file inside. Its name often ends in .bin, .dat, .upg, .rom or .hex. It need not be the largest file.")
    g.read.append("docs/firmwares.md")


def _closed(path: Path, data: bytes) -> Guide:
    """A package that another program has to open."""
    g = Guide("package", f"This is {filekinds.closed_package(data)}. `triage` cannot open it, so unpack it first.")
    _unpack_yourself(g, path, data)
    return g


def _other_maker(maker: str, name: str) -> Guide:
    return Guide("other-maker", f"This file names a chip of another maker: {name} ({maker}). These tools read MStar firmware only, so they do not apply to it, "
                 "and neither does the emulator.", notes=["The brand on the monitor says little: the same brand may use an MStar chip in another model."],
                 read=["docs/firmwares.md"])


def _unknown(path: Path, data: bytes, after: str) -> Guide:
    """Not an MStar image, and not a kind of file that rules firmware out."""
    if raw := ident_mod.fingerprint_foreign(data):
        if raw["family"] == "raw-8051":
            return Guide("old-mstar", "This is a program for an 8051 processor in 64 KiB banks: an older scaler, or a helper chip such as a USB controller. "
                         "The tools here read the newer MStar layout, so they and the emulator do not apply.", read=["docs/firmwares.md"])
        if raw["family"] == "8051-fresco-logic":
            says = "This is a program for an 8051 processor. It is not in the MStar layout, so these tools and the emulator do not apply."
            if (raw.get("model") or "").startswith("ES07E2"):
                says = (f"This is firmware of the Dough Spectrum Black ({raw['model']}). It is not in the MStar layout, so these tools and the emulator do not apply. "
                        "Other firmware files of this monitor name a Realtek chip (RTD2739), so this one is probably for a Realtek chip too.")
            return Guide("other-maker", says, notes=["The file names Fresco Logic, a maker of USB chips. That does not say which chip the program runs on."],
                         read=["docs/firmwares.md"])
    if maker := filekinds.other_maker(data):
        return _other_maker(*maker)
    if filekinds.hex_text(data):
        return Guide("unknown", "This is firmware written out as text (Intel HEX or S-records). The tools need the plain bytes.",
                     notes=["Convert it to a binary file first, for example with `objcopy`, then run `mstarfw triage` on the result."])
    g = Guide("unknown", "This file is not recognised. It may be encrypted, be for another maker's chip, or have a layout nobody here has seen.")
    if chip := filekinds.mstar_name(data):
        g.says = f"This file names an MStar chip ({chip}), but the layout these tools read is not in it: only part of an image, or a layout nobody here has seen."
    if len(data) >= 1 << 20 and len(data) & (len(data) - 1) == 0:
        g.notes.append(f"Its size is exactly {len(data) >> 20} MiB, like a copy of a flash chip. Read the chip a second time: if the two copies differ, the read is bad.")
    if after == "identify":
        g.add(f"mstarfw triage {quoted(path)}", "looks for a package or archive around the firmware")
    g.notes.append("The emulator is not worth trying: it needs the MStar layout. Look for the maker's update package for your exact model instead.")
    g.read += ["docs/tools/inspecting.md", "docs/firmwares.md"]
    return g


def _package(path: Path, data: bytes, kind: str, after: str) -> Guide:
    """A package `triage` opens, seen by another command."""
    g = Guide("package", f"This is a package ({kind}), not a firmware image. The firmware has to come out of it first.")
    if kind == "zip":
        try:
            inner = ident_mod.identify(data).details.get("inner", {})
            if "encrypted" in inner.get("note", ""):
                g.says = "This is a ZIP whose firmware files are encrypted. They cannot be read without the maker's password."
        except (MstarfwError, ValueError, OSError):
            g.says = "This is a ZIP that cannot be read: probably cut short. Download it again."
    if after != "triage":
        g.add(f"mstarfw triage {quoted(path)}", "opens it, lists what is inside and says how to copy the firmware out")
    g.read.append("docs/firmwares.md")
    return g


def look(path: Path, *, after: str = "", repo: Path | None = None) -> Guide:
    """The advice for the file `path`, given after the command `after`."""
    data = load(path)
    repo = repo or envcheck.find_repo()
    if what := filekinds.not_firmware(data):
        note = "Choose the update file for your monitor, or a copy of its flash chip."
        if data.startswith(filekinds.LFS_PREFIX):
            note = "Run `git lfs pull` in the repository the file belongs to, then try again."
        return Guide(NOT_FIRMWARE, f"This is not firmware. It looks like {what}.", notes=[note], read=["docs/firmwares.md", START_PAGE])
    if kind := resources.detect(data):
        says, command, why = RESOURCE_STEPS[kind]
        return Guide("resource", f"This is not a whole firmware image, but {says}.", [{"command": f"mstarfw {command} {quoted(path)}", "why": why}],
                     read=["docs/osd/changing.md"])
    inner, zipped = data, False
    if data[:4] == b"PK\x03\x04":
        try:
            inner, zipped = ident_mod.unwrap(data)[0], True
        except (MstarfwError, ValueError, OSError, RuntimeError, NotImplementedError):
            return _package(path, data, "zip", after)
    if filekinds.is_dmg(data):  # first: the partition table of an image inside can be seen in it
        return _closed(path, data)
    try:
        containers.parse_image(inner)
        return _image(path, inner, repo, after, zipped)
    except MstarfwError:
        pass
    if containers.TABLE_MAGIC in inner:
        return _partial(path, inner, after)
    if zipped:
        g = _unknown(path, inner, after)
        return g if g.case != "unknown" else _package(path, data, "zip", after)
    if (kind := classify(data)) in PACKAGES:
        return _package(path, data, kind, after)
    if filekinds.closed_package(data):
        return _closed(path, data)
    return _unknown(path, data, after)


def look_inside(path: Path, tree: Node, images: list[dict[str, Any]], makers: dict[str, tuple[str, str]], out: Path | None = None,
                repo: Path | None = None) -> Guide:
    """The advice after `triage` opened the package `path`. `makers`: member name -> (maker, name) of other makers' firmware in it."""
    mstar = {im["sha256"]: im for im in images if im.get("format") == "mstar-image"}
    if not tree.children or (len(mstar) == 1 and tree.kind == "zip" and out is None):
        g = look(path, after="triage", repo=repo)
        if tree.kind in PACKAGES and not tree.children and tree.refused is None:
            data = load(path)
            if (g := _unknown(path, data, "triage")).case == "unknown":
                g.says = f"This is a package ({tree.kind}), and nothing in it looks like MStar firmware: probably another maker's chip, or encrypted."
            return g
        if tree.children or tree.refused is None:
            return g
        g.says = f"This is a package ({tree.kind}) that could not be opened: {tree.refused}."
        return g
    if mstar:
        folder = out or Path(out_name("images"))
        g = Guide("package", f"This is a package with {len(mstar)} MStar firmware image{'s' if len(mstar) > 1 else ''} in it.")
        if out is None:
            g.add(f"mstarfw triage {quoted(path)} --out {quoted(folder)}", f"copies {'them' if len(mstar) > 1 else 'it'} out of the package")
        for sha, im in mstar.items():
            known = f"for {', '.join(im['boards'])}" if im.get("boards") else "no known monitor matches"
            g.add(f"mstarfw triage {quoted(folder / (sha[:16] + '.bin'))}", f"{im['name']} ({known}): what is in it and what to do next, the emulator included")
        g.read.append(START_PAGE)
        return g
    if makers:
        member, (maker, name) = next(iter(makers.items()))
        g = _other_maker(maker, name)
        g.says = g.says.replace("This file names", f"{member}, inside this package, names", 1)
        return g
    names = sorted((n for n in tree.walk() if not n.children and filekinds.FIRMWARE_NAME.search(n.name)), key=lambda n: -n.size)
    g = Guide("package", "This is a package, and no MStar firmware image was found in it.")
    locked = [n for n in names if n.refused]
    if locked:
        g.says = f"This is a package whose firmware cannot be read: {locked[0].name}: {locked[0].refused}."
    elif images:
        g.says = "This is a package with firmware for an 8051 processor: an older scaler or a helper chip. The tools here read the newer MStar layout, so they do not apply."
    elif names:
        g.says += f" The most likely firmware file is {names[0].name} ({names[0].size:,} bytes), which is not recognised: probably another maker's chip, or encrypted."
    else:
        programs = [n for n in tree.walk() if n.kind in ("pe-exe", "mach-o", "mach-o-universal")]
        g.says += " The firmware may be inside one of its programs." if programs else ""
    g.notes.append("The emulator does not apply: it needs an MStar image.")
    g.read += ["docs/tools/inspecting.md", "docs/firmwares.md"]
    return g
