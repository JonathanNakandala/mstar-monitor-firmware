"""What the advice of `guide.py` and `guide_after.py` is made of: the `Guide` itself, and the steps both of them suggest."""

from __future__ import annotations

import os
import shlex
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from mstarfw.core import envcheck

START_PAGE = "docs/start-with-your-monitor.md"
BUILD_EMU = "cargo build --release --locked -p emu-cli"
RESOURCE_STEPS = {
    "mst-bitmaps": ("menu pictures taken out of an image", "bitmaps list", "the pictures in it"),
    "mst-strings": ("menu text taken out of an image", "strings list", "the text in it"),
    "tnof-font": ("a menu font taken out of an image", "font info", "size and number of the letters"),
}


@dataclass
class Guide:
    case: str  # known-monitor, unknown-monitor, partial, package, resource, old-mstar, other-maker, unknown, not-firmware, start
    says: str  # what the file is, in one sentence
    steps: list[dict[str, str]] = field(default_factory=list)  # {"command", "why"}
    notes: list[str] = field(default_factory=list)
    read: list[str] = field(default_factory=list)  # pages of the documentation

    def add(self, command: str, why: str) -> None:
        self.steps.append({"command": command, "why": why})

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def text(self) -> str:
        out = [self.says]
        for n, s in enumerate(self.steps, 1):
            out += [f"  {n}. {s['command']}", f"       {s['why']}"]
        out += [f"  {n}" for n in self.notes]
        if self.read:
            out.append(f"  Read: {', '.join(self.read)}")
        return "\n".join(out)


def quoted(path: Path | str) -> str:
    return shlex.quote(str(path))


def near(path: Path) -> Path:
    """The path as seen from the current folder when it lies below it."""
    try:
        return path.resolve().relative_to(Path.cwd().resolve())
    except ValueError:
        return path


def emulator(g: Guide, repo: Path | None, args: str, why: str) -> None:
    """A step that runs `emu`, after a step that builds it when it was never built."""
    if repo is None or not (repo / "emulator-rs").is_dir():
        g.notes.append("The emulator is not part of this installation. It is in the project's repository, in emulator-rs/.")
        return
    emu = envcheck.find_emu(repo, os.environ)[0]
    if emu is None:
        if not any(BUILD_EMU in s["command"] for s in g.steps):
            g.add(f"(cd {quoted(near(repo / 'emulator-rs'))} && {BUILD_EMU})", "builds the emulator, once. Needs Rust")
        emu = repo / "emulator-rs/target/release/emu"
    g.add(f"{quoted(near(emu))} {args}", why)


def board_file(image: Path) -> str:
    """The name of the draft `mstarfw board new IMAGE` writes."""
    from mstarfw.image import boarddraft

    return f"{boarddraft.slug(image.stem)}.json"
