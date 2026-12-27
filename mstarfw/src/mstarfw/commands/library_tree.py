"""`mstarfw library organise` and `library monitors`: the organised copy tree and the monitor tracker. Copies only; originals are never touched."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.image import libtree, monitors
from mstarfw.image import library as lib
from mstarfw.report import Report, Table

REPO = typer.Option(None, "--repo", help="repository root (default: found from the current folder)")


def _load(repo: Optional[Path]) -> tuple[Path, Path, lib.Catalog, dict]:
    r = (repo or lib.find_repo()).resolve()
    cpath = r / lib.LIB_DIR / lib.CATALOG_NAME
    return r, cpath, lib.Catalog.load(cpath), libtree.load_manual(r)


def organise_cmd(write: bool = typer.Option(False, "--write", help="copy the files, re-hash each copy and record it in catalog.json (default: dry run)"),
                 repo: Optional[Path] = REPO, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """COPY firmware into firmware-library/<scaler-vendor>/<soc>/<monitor>/ under well-formed names; every copy is verified by re-hashing. Never moves or deletes.

    Access: reads files; writes copies, catalog.json and CATALOG.md only with --write.
    """
    with handled(as_json or fmt == "json"):
        r, cpath, cat, manual = _load(repo)
        items, skipped = libtree.plan(r, cat, manual)
        done = libtree.apply(r, cat, items, skipped, write=write)
        if write:
            cat.save(cpath)
            cpath.with_name("CATALOG.md").write_text(lib.render_markdown(cat), encoding="utf-8")
    n = {k: len(v) for k, v in done.items()}
    absent = n.pop("no-copy")
    items = [i for i in items if i.status != "no-copy"]
    rep = Report("library organise", f"{len(items)} files for {len({i.monitor['id'] for i in items})} monitors: " + (", ".join(f"{v} {k}" for k, v in n.items() if v) or "nothing to copy")
                 + ("" if write else " (dry run, nothing written)"), subject=str(cpath))
    for it in items:
        if it.status == "missing-source":
            rep.add("warn", "missing-source", f"{it.name}: no readable source for {it.sha256[:12]} in this checkout", "[C]", it.path)
    if absent:
        rep.notes.append(f"{absent} more files are in the catalogue only by hash: you have no copy of them, and need none")
    rep.section("organised").tables.append(Table(["monitor", "role", "kind", "size", "status", "path"], [[i.monitor["id"], i.role, i.kind, i.size, i.status, i.path] for i in items]))
    rep.section("catalogue only").tables.append(Table(["sha256", "name", "why"], [[s[:12], n_, w] for s, n_, w in skipped]))
    rep.data = {"written": write, "counts": n, "bytes": sum(i.size for i in items), "items": [{"sha256": i.sha256, "path": i.path, "status": i.status} for i in items],
                "skipped": [{"sha256": s, "name": n_, "why": w} for s, n_, w in skipped]}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def monitors_cmd(check: bool = typer.Option(False, "--check", help="write nothing; exit 1 if any generated file differs from what is on disk"),
                 write: bool = typer.Option(False, "--write", help="write the generated files (default: dry run)"),
                 repo: Optional[Path] = REPO, fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Regenerate monitors.json, MONITORS.md and each monitor's MONITOR.md + versions.json from the catalogue, the images and monitors_manual.json. Dry run unless --write.

    Access: reads files; writes the generated monitor files in firmware-library/ only with --write.
    """
    with handled(as_json or fmt == "json"):
        if check and write:
            raise typer.BadParameter("give --check or --write, not both")
        r, _, cat, manual = _load(repo)
        files = monitors.outputs(r, cat, manual)
        base = r / lib.LIB_DIR
        stale = sorted(p for p, t in files.items() if not (base / p).is_file() or (base / p).read_text(encoding="utf-8") != t)
        if write:
            for p in stale:
                (base / p).parent.mkdir(parents=True, exist_ok=True)
                (base / p).write_text(files[p], encoding="utf-8")
    state = "written" if write else "stale" if check else "would-write"
    rep = Report("library monitors", f"{len(files)} generated files, {len(stale)} " + ("written" if write else "out of date" if check else "out of date; dry run, nothing written"), subject=str(base))
    for p in stale if check else []:
        rep.add("warn", "stale", f"{p} differs from the generated text; run `mstarfw library monitors --write`", "[C]", p)
    rep.section("files").tables.append(Table(["file", "state"], [[p, state if p in stale else "current"] for p in sorted(files)]))
    rep.data = {"check": check, "written": write, "files": sorted(files), "stale": stale}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def add_tree_commands(app: typer.Typer) -> None:
    app.command("organise")(organise_cmd)
    app.command("monitors")(monitors_cmd)
