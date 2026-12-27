"""The advice after a command that has worked: what to do with the files it wrote (`commands/_hints.py` shows it). Which advice
a firmware file gets is decided in `guide.py`. Nothing is written or run here."""

from __future__ import annotations

from pathlib import Path

from mstarfw.codecs import resources
from mstarfw.core import envcheck
from mstarfw.image.guide_parts import RESOURCE_STEPS, START_PAGE, Guide, board_file, emulator, near, quoted
from mstarfw.image.nextsteps import out_name


def folder(path: Path) -> Guide:
    return Guide("folder", "This is a folder, and the command wants one file.",
                 [{"command": f"mstarfw identify --archive {quoted(path)}", "why": "a table of every .bin and .zip file below it"}])


def extracted(out: Path) -> Guide:
    """After `extract`: commands for the first file of each kind that was written."""
    g = Guide("extracted", f"The parts are in {out}. They are the maker's work: keep them to yourself.")
    seen = set()
    for p in sorted((out / "parts").glob("*.bin")):
        kind = resources.detect(p.read_bytes())
        if kind and kind not in seen:
            seen.add(kind)
            _, command, why = RESOURCE_STEPS[kind]
            g.add(f"mstarfw {command} {quoted(p)}", why)
    if (out / "images").is_dir():
        g.notes.append(f"Pictures and fonts are in {out / 'images'} as PNG files.")
    g.read.append("docs/osd/changing.md")
    return g


def unpacked(image: Path, directory: Path) -> Guide:
    """After `unpack`: how to get from the changed folder to a new image, and test it."""
    new = out_name(f"{image.stem.replace(' ', '_')}_new.bin")
    g = Guide("unpacked", f"Change files in {directory}, then put the image together again. The original is not touched.")
    g.add(f"mstarfw pack {quoted(directory)} {quoted(new)} --base {quoted(image)}", "a new image with sizes and checksums fixed")
    g.add(f"mstarfw check {quoted(new)} --against {quoted(image)}", "is it whole, and what changed")
    g.notes.append("Try the new image in the emulator first (`mstarfw triage` on it says how). A file that passes `check` is not proven safe to write to a monitor.")
    g.read.append("docs/osd/changing.md")
    return g


def drafted(image: Path, into: Path, board_id: str | None, repo: Path | None = None) -> Guide:
    """After `board new --into`: try the draft."""
    from mstarfw.image import boarddraft

    draft = into / (f"{boarddraft.slug(board_id)}.json" if board_id else board_file(image))
    g = Guide("drafted", f"The draft is {draft}. It says how to recognise the image; what the hardware answers has to be found out.")
    repo = repo or envcheck.find_repo()
    emulator(g, repo, f"board validate {quoted(draft)}", "is the draft complete enough to be loaded")
    emulator(g, repo, f"discover {quoted(image)} --board {quoted(draft)}", "runs the image and proposes what the hardware should answer. Changes nothing")
    g.read.append("docs/tools/add-monitor.md")
    return g


def start(files: list[Path]) -> Guide:
    """After `doctor`: the first command, with a file of the user's when there is one."""
    if files:
        g = Guide("start", "")
        g.says = f"You have {len(files)} firmware file{'s' if len(files) > 1 else ''} in firmware-library/. Look at one:"
        g.add(f"mstarfw triage {quoted(near(files[0]))}", "what is in it, and what to run next")
    else:
        g = Guide("start", "You have no firmware file yet. Get the maker's update for your monitor, put it in firmware-library/ and run `mstarfw triage` on it. "
                  "The emulator, the compiler and the backlight simulator also have examples that need no file.")
        g.read += ["docs/firmwares.md", "docs/firmware-files.md"]
    g.read.append(START_PAGE)
    return g
