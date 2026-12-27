"""`mstarfw triage <file>`: what is this firmware package, what images are in it, and what is missing to work with them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer

from mstarfw.commands._hints import heading
from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, QUIET, emit, handled
from mstarfw.core.errors import RefusedError
from mstarfw.image import guide, leftout
from mstarfw.image import triage as tri
from mstarfw.report import Report, Table
from mstarfw.report.model import EXIT_NOT_FIRMWARE, Finding
from mstarfw.unpack.walk import Node


def _tree_rows(n: Node, depth: int, rows: list[list], cap: int) -> None:
    summary_kinds = ("file", "xml", "plist", "pdf", "mach-o", "mach-o-universal", "pe-exe", "elf")
    plain = [c for c in n.children if c.kind in summary_kinds and not c.children and not c.refused]
    for c in n.children:
        if c in plain and len(plain) > 6:
            continue
        rows.append(["  " * depth + c.name, c.kind, c.size, (c.sha256 or "-")[:12], c.refused or "; ".join(c.notes)])
        _tree_rows(c, depth + 1, rows, cap)
    if len(plain) > 6:
        kinds = sorted({c.kind for c in plain})
        rows.append(["  " * depth + f"({len(plain)} other members: {', '.join(kinds)}; all in --json)", "", sum(c.size for c in plain), "", ""])


def build_report(doc: dict, subject: str) -> Report:
    rep = Report("triage", f"{doc['input']['name']}: {doc['input']['kind']}, {len(doc['images'])} image(s)", subject=subject)
    rows: list[list] = [[doc["tree"]["name"], doc["tree"]["kind"], doc["tree"]["size"], (doc["tree"]["sha256"] or "")[:12], ""]]

    def rebuild(d: dict) -> Node:
        n = Node(d["name"], d["kind"], d["size"], d.get("sha256"), refused=d.get("refused"), notes=d.get("notes", []))
        n.children = [rebuild(c) for c in d.get("children", [])]
        return n

    root = rebuild(doc["tree"])
    _tree_rows(root, 1, rows, 40)
    rep.section("container chain").tables.append(Table(["member", "kind", "size", "sha256", "note"], rows))
    for im in doc["images"]:
        s = rep.section("image " + "/".join(im["path"].split("/")[-2:]))
        s.text = f"{im['format']}, {im['size']} bytes, sha256 {im['sha256'][:16]}; SoC {im['soc']['guess']} {im['soc']['grade']} ({im['soc']['basis']})"
        p = im.get("protected", {})
        s.findings.append(Finding("info", "protection", f"protected-domain basis: {p.get('basis')}"
                          + (f", family {p['family']}" if p.get("family") else "") + ("; " + p["note"] if p.get("note") else ""), "[C]"))
        if "layout" in im:
            s.tables.append(_layout_table(im))
        if im.get("strings"):
            st = im["strings"]
            s.text += "\n  strings: " + "; ".join(f"{k}={v}" for k, v in st.items() if v)
        if dates := im.get("build_dates"):
            s.text += "".join(f"\n  {k} build date: {', '.join(v)}" for k, v in dates.items() if v)
        if "left_out" in im:
            held = [leftout.Area(a["in"], a["start"], a["end"], a["what"], a["grade"]) for a in im["left_out"]]
            s.findings.append(Finding("info", "left-out", leftout.summary(held), "[C]"))
            if held:
                s.tables.append(leftout.table(held))
        for note in _where_notes(im):
            s.findings.append(Finding("info", "where", note, "[I]"))
        if im.get("nearest"):
            s.tables.append(Table(["nearest", "family", "version", "equal bytes", "equal pages", "equal-length ids"],
                            [[x["sha256"], x["family"], x["version"], x["equal_byte_ratio"], x["equal_page_ratio"], " ".join(x["same_table_lengths"]["equal_length"])] for x in im["nearest"]]))
        s.text += "\n  tools: " + ", ".join(im["tools"]) + "\n  boards: " + (", ".join(im["boards"]) or "none")
        if im.get("library"):
            s.text += f"\n  library: already catalogued as {im['library']['family']} {im['library'].get('version') or ''}"
        for m in im["missing"]:
            s.findings.append(Finding("info", "missing", m, "[C]"))
        if im.get("next_steps"):
            t = rep.section("next steps " + "/".join(im["path"].split("/")[-2:]))
            t.text = "\n".join(f"  {x['command']}\n      {x['why']}" for x in im["next_steps"])
    rep.notes += doc["rules"]
    rep.data = tri.public(doc)
    return rep


def _layout_table(im: dict) -> Table:
    """How the image is put together: every part, with the table's flags where the part is a partition."""
    rows = {r["id"]: r for r in im["table"]["rows"]}
    out = []
    for r in im["layout"]:
        entry = rows.get(r["part"], {})
        extra = [entry.get("quirk", ""), f"length from {entry['length_from']}" if entry.get("length_from") else ""]
        holds = r["holds"] + "".join(f"; {x}" for x in extra if x)
        out.append([r["part"], f"{r['address']:#x}", r["stored"], r["unpacked"] if r["unpacked"] is not None else "-", r["crc16"], entry.get("flags", "-"), holds])
    for q in im["table"]["rows"]:
        if q["id"] not in {r["part"] for r in im["layout"]}:  # a table row with no place in the file
            out.append([q["id"], "-", q.get("length", "-"), "-", "-", q.get("flags", "-"), q.get("quirk", "")])
    return Table(["part", "address", "stored", "unpacked", "crc16", "flags", "holds"], out)


def _where_notes(im: dict) -> list[str]:
    """Where to look for resources that are not in a partition of their own."""
    if "layout" not in im:
        return []
    kinds = {r["kind"] for r in im["layout"] if r["part"] not in ("0817", "0827")}  # not the menu these monitors show
    beside = {r["kind"] for r in im["layout"]} - kinds  # 0817 and 0827, where they may be read
    text = im["text"]
    out = []
    if "mst-strings" not in kinds and (text["coded_strings"] or text["language_tables"]):
        out.append("the menu text is inside the application; partition 0827 is a small second set" if "mst-strings" in beside else
                   "no menu text partition: the menu text is inside the application")
    elif "mst-strings" not in kinds:
        out.append("no menu text partition, and no menu text found inside the application: where it is kept is unknown")
    if "mst-bitmaps" in beside:
        out.append("partition 0817 is a small set of menu pictures, probably the chip maker's samples: the menu is drawn from font characters")
    elif "mst-bitmaps" not in kinds:
        unknown = [r["part"] for r in im["layout"] if r["holds"] == "unknown data"]
        out.append("no menu picture partition in a known format: where the pictures are kept is unknown"
                   + (f" (partitions with unknown data: {', '.join(unknown)})" if unknown else ""))
    return out


def triage_cmd(path: Path = typer.Argument(..., help="a firmware package, installer, archive or image"),
               out: Optional[Path] = typer.Option(None, "--out", help="NEW or empty folder: write triage.json and each image found (named by sha256) there"),
               fmt: str = FORMAT, as_json: bool = JSON, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Triage a package: container chain, images, format, SoC guess, what each part holds, nearest family, next commands, gaps.

    Ends with what to do next for this file. Exit 4 when the file is not firmware at all (a text, a picture, an empty file).

    Access: reads files; writes only with --out: triage.json and the images found.
    """
    with handled(as_json or fmt == "json"):
        if out is not None and out.exists() and any(out.iterdir()):
            raise RefusedError(f"{out} is not empty; triage never overwrites")
        doc = tri.triage(path, out=out)
        if out is not None:
            out.mkdir(parents=True, exist_ok=True)
            (out / "triage.json").write_text(json.dumps(tri.public(doc), indent=1))
            for where, blob in doc["_blobs"].items():
                (out / f"{__import__('hashlib').sha256(blob).hexdigest()[:16]}.bin").write_bytes(blob)
        rep = build_report(doc, str(path))
        if doc["guide"]["case"] == guide.NOT_FIRMWARE:
            rep.exit_override = EXIT_NOT_FIRMWARE
        if not (as_json or fmt == "json"):  # in JSON it is `data.guide`
            g = guide.Guide(**doc["guide"])
            rep.section(heading(g), g.text()).pre = True
    emit(rep, fmt=fmt, as_json=as_json, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("triage")(triage_cmd)
