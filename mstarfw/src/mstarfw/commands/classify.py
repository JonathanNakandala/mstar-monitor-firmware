"""`mstarfw classify`: the class and state of every region of an image or family, from metadata only. Read only.

Reads the partition table (the 8-byte magic at a few offsets and the table itself), the file size and the data records
(`data/protected_domains`, `data/classification_baseline.json`). It never opens a partition payload, the boot area or a PM bank,
never hashes the file and never calls `pmdiscover`. A region with no class record is class U (unknown) and is protected.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

import typer

from mstarfw import classification as cl
from mstarfw import protected
from mstarfw.core import tablequirks
from mstarfw.image import rawexplore
from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.report import Report, Table

HEX = lambda v: "-" if v is None else f"{v:#x}"  # noqa: E731
HEAD = ["region", "space", "range", "class", "state", "grade", "R", "H", "M", "basis", "evidence", "decision", "flags"]


def _row(r: cl.Region) -> list:
    ops = r.cls.ops()
    where = f"{HEX(r.start)}..(length unknown: not in the table)" if r.basis == "table-quirk" else f"{HEX(r.start)}..{HEX(r.end)}"
    return [r.id, r.space, where, f"{r.cls.klass} {r.cls.name}", r.cls.state, "".join(sorted({e.grade for e in r.cls.evidence})) or "-",
            ops["R"], ops["H"], ops["M"], r.basis, ",".join(sorted({e.kind for e in r.cls.evidence})) or "-", r.cls.release_decision or "-",
            "-" if r.flags is None else f"{r.flags:#x}"]


def _image_section(rep: Report, path: Path, region: Optional[str], unknown_only: bool) -> dict:
    tr = cl.read_table(path)
    fam, regions = cl.classify_image(tr, path.name)
    shown = [r for r in regions if (region is None or r.id == region or r.nested_in == region) and (not unknown_only or r.klass == "U")]
    counts = cl.region_counts(regions)
    sec = rep.section(path.name, f"family {fam or 'not in the data (id rule and baseline only)'}; table {HEX(tr.table_at)}; {counts['regions']} regions, "
                                 f"{counts['unknown']} unknown (protected); states {counts['by_state']}")
    explore = fam is None and tr.table_at is not None  # not listed: say what the reading commands open
    reading = [rawexplore.exploring(r) or "open" for r in shown] if explore else []
    sec.tables.append(Table(HEAD + (["reading"] if explore else []), [_row(r) + reading[i:i + 1] for i, r in enumerate(shown)]))
    if explore:
        rep.add("info", "not-listed", f"{path.name}: not a listed image. The class, state and R/H/D/M columns are the rules for changing "
                "firmware; the column `reading` says what the reading commands open (`mstarfw triage` shows what is there)", "[C]")
    for q in tr.quirks:
        rep.add("info", "table-quirk", f"{path.name}: {tablequirks.describe(q)}", "[C]")
    if counts["unknown"]:
        rep.add("warn", "unknown-regions", f"{path.name}: {counts['unknown']} region(s) with no class record: " + ", ".join(r.id for r in regions if r.klass == "U")[:200], "[C]")
    if region is not None and not shown:
        rep.add("warn", "no-such-region", f"{path.name}: no region {region!r} (ids: {', '.join(r.id for r in regions)[:200]})", "[C]")
    return {"image": path.name, "family": fam, "table_at": tr.table_at, "size": tr.size, "counts": counts, "regions": [r.as_dict() | ({"reading": reading[i]} if explore else {}) for i, r in enumerate(shown)]}


def _family_section(rep: Report, name: str, region: Optional[str]) -> dict:
    d = protected.load(name)
    rows, recs = [], []
    every = [(im.name, r) for im in d.images for r in im.ranges] + [("*", r) for r in d.family_ranges]
    for img, r in every:
        if region is not None and r.id != region:
            continue
        c = r.classification
        assert c is not None
        o = c.ops()
        rows.append([img[:44], r.id, r.space, f"{HEX(r.start)}..{HEX(r.end)}", r.domain, f"{c.klass} {c.name}", c.state, r.tag, o["R"], o["M"],
                     ",".join(sorted({e.kind for e in c.evidence})) or "-", c.release_decision or "-", "migrated" if c.migrated else "v2"])
        recs.append({"image": img, "id": r.id, "space": r.space, "start": r.start, "end": r.end, "domain": r.domain, **c.as_dict()})
    sec = rep.section(name, f"schema {d.schema}; id rule {', '.join(f'{i:04x}' for i in d.partition_ids)}; {len(rows)} records")
    sec.tables.append(Table(["image", "id", "space", "range", "domain", "class", "state", "tag", "R", "M", "evidence", "decision", "schema"], rows))
    pcs = [{"id": f"{i:04x}", **c.as_dict()} for i, c in d.partition_classes]
    if pcs:
        sec.tables.append(Table(["id", "class", "state", "decision"], [[p["id"], p["class"], p["state"], p["release_decision"]] for p in pcs], caption="family-level partition classes"))
    return {"family": name, "schema": d.schema, "records": recs, "partition_classes": pcs}


def _census(rep: Report, paths: list[Path]) -> dict:
    reads = []
    for p in paths:
        try:
            tr = cl.read_table(p)
        except OSError:
            continue
        if tr.entries:
            reads.append((p.name, tr))
    table = cl.census(reads)
    flags = sorted({f for v in table.values() for f in v["flags"]})
    rep.section("Flags and id census (tables only)", f"{len(reads)} images with a readable table of {len(paths)} files; flag values seen: {', '.join(f'{f:#x}' for f in flags)}").tables.append(
        Table(["id", "images", "flags", "distinct sizes", "baseline class"],
              [[i, v["images"], ",".join(f"{f:#x}" for f in v["flags"]), v["sizes"], (c.klass if (c := cl.baseline().for_id(int(i, 16))) else "-")] for i, v in table.items()]))
    return {"images": len(reads), "files": len(paths), "ids": table}


def classify(targets: List[Path] = typer.Argument(..., help="image files, a folder of images (with --census), or a family name"),
             region: Optional[str] = typer.Option(None, "--region", help="only this region id (a partition id like 010f, or boot-area, a record id)"),
             unknown: bool = typer.Option(False, "--unknown", help="list only the regions with no class record"),
             census: bool = typer.Option(False, "--census", help="flags and id census over the given images or folders (table reads only)"),
             fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Print the class, state, grade, allowed operations and evidence kinds of every region of an image (or family), from metadata only.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        rep = Report("classify", "region classification (metadata only; unknown is protected)", subject=", ".join(str(t) for t in targets))
        rep.notes.append("read: partition table and file size only; no partition payload, boot area or PM bank is opened; unknown regions are protected")
        data: dict = {"images": [], "families": []}
        files: list[Path] = []
        for t in targets:
            if t.is_dir():
                files += sorted(p for p in t.rglob("*") if p.is_file() and p.suffix.lower() in (".bin", ".dat"))
            else:
                files.append(t)
        if census:
            data["census"] = _census(rep, files)
        else:
            for t in targets:
                if t.is_file():
                    data["images"].append(_image_section(rep, t, region, unknown))
                elif t.is_dir():
                    raise typer.BadParameter("a folder needs --census", param_hint="TARGETS")
                elif str(t) in protected.family_names():
                    data["families"].append(_family_section(rep, str(t), region))
                else:
                    raise typer.BadParameter(f"{t}: not a file and not a family ({', '.join(protected.family_names())})", param_hint="TARGETS")
        rep.data = data
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("classify")(classify)
