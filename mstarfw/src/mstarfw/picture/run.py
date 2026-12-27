"""Image to picture-set document to exports and report: the logic behind `mstarfw picture export`.

Reuses the library in this package (loader, export, render); nothing here parses firmware itself. Writes only new files
below the output directory and never overwrites. No printing.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from mstarfw.core.errors import MstarfwError, RefusedError

from . import loader
from .export import FORMATS as EXPORT_FORMATS, export
from .model import PictureSet
from .render.page import build_html

FORMATS = (*EXPORT_FORMATS, "html")
MODES = ("all", "reliable")  # reliable: drop tables a finder reports as ambiguous (the not-established ones)


def load_set(image: Path, mode: str = "all", label: str | None = None, member: str | None = None) -> PictureSet:
    if mode not in MODES:
        raise MstarfwError(f"--mode must be one of {', '.join(MODES)}")
    try:
        doc = loader.load_document(Path(image), label, member)
        ps = loader.from_document(doc)
    except loader.LoadError as e:
        raise MstarfwError(str(e)) from e
    if mode == "reliable":
        ps.tables = {k: t for k, t in ps.tables.items() if t.source.confidence != "ambiguous"}
    return ps


def export_set(ps: PictureSet, formats: list[str], out_dir: Path, only: set[str] | None = None, trc: str = "degamma_2.2",
               size: int | None = None, title: str | None = None) -> tuple[list[Path], list[str]]:
    """Write the requested formats into `out_dir`; returns (files written, notes). Refuses to overwrite any file."""
    bad = [f for f in formats if f not in FORMATS]
    if bad:
        raise MstarfwError(f"unknown format {bad[0]!r}; choose from {', '.join(FORMATS)}")
    notes: list[str] = []
    with tempfile.TemporaryDirectory(prefix="picture-export-") as tmp:
        stage = Path(tmp)
        staged: list[Path] = []
        for fmt in formats:
            if fmt == "html":
                p = stage / f"{ps.firmware.id}.report.html"
                p.write_text(build_html([ps], title or f"Picture data: {ps.firmware.label}"), encoding="utf-8")
                staged.append(p)
                continue
            try:
                got = export(ps, fmt, stage, only, trc, size)
            except ValueError as e:  # e.g. no gamma table for the ICC tone curve
                notes.append(f"{fmt}: {e}")
                continue
            if not got:
                notes.append(f"{fmt}: this image has no table the format can carry")
            staged += [g for g in got if g not in staged]
        clash = [p.name for p in staged if (out_dir / p.name).exists()]
        if clash:
            raise RefusedError(f"{out_dir / clash[0]} exists; never overwritten ({len(clash)} clash)")
        out_dir.mkdir(parents=True, exist_ok=True)
        written = []
        for p in sorted(staged):
            dest = out_dir / p.name
            shutil.move(str(p), dest)
            written.append(dest)
    return written, notes
