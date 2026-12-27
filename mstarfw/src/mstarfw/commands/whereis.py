"""`mstarfw where`: find a string, byte sequence or address in firmware images (partition, offset, function). Read only."""

from __future__ import annotations

from pathlib import Path
from typing import Any, List, Optional

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.image import leftout, search
from mstarfw.image.codescan import header_base
from mstarfw.image.model import FirmwareImage
from mstarfw.report import Report, Table

HEX = lambda v: "-" if v is None else f"{v:#x}"  # noqa: E731


def _label(path: Path, taken: set[str]) -> str:
    name, n = path.stem, 2
    while name in taken:
        name, n = f"{path.stem}#{n}", n + 1
    taken.add(name)
    return name


def _function_cell(index, img_kind: str, h: search.Hit) -> str:
    if index is None or h.label is None:
        return "-"
    fn = search.enclosing(index, h.label)
    if fn is None:
        return "(no function)"
    return f"{fn.name}+{h.label - fn.address:#x}" + ("" if img_kind == "dell" else " [I]")


def _is_dell_app(img: FirmwareImage) -> bool:
    return img.has_part(0x109)  # the Dell flash dump carries the Secure R2 firmware; the index describes the Dell application


def _left_out(rep: Report, entry: dict[str, Any], label: str, img: FirmwareImage, areas: list[leftout.Area] | None = None) -> None:
    """Say what of `img` was not searched: `areas`, or everything `where` leaves out."""
    entry["left_out"] = leftout.show(rep, leftout.of_file(img) if areas is None else areas, header_base(img), label)
    if areas is None:
        entry["not_covered"] = leftout.not_covered(img)
        for p in img.loose:
            rep.notes.append(f"{label}: partition {p.label()} was searched. {p.read_only}")
        rep.notes.append(f"{label}: not searched either, for reasons other than protection: " + "; ".join(entry["not_covered"]))


def build_report(query: search.Query, images: list[tuple[str, FirmwareImage]], index=None, encodings=search.ENCODINGS,
                 ignore_case: bool = False, max_hits: int = 200, addr_mode: str = "runtime") -> Report:
    rep = Report("where", f"{query.text!r}", subject=", ".join(label for label, _ in images))
    data: dict[str, Any] = {"query": {"kind": query.kind, "text": query.text}, "images": []}
    total = 0
    rep.notes.append("searched: decoded application, partitions, and boot code and standby program where their key areas are recorded; without the areas that are left out")
    if index is not None:
        rep.notes.append("function = index label (run-time address minus 0x3800); the index describes the Dell application, so other "
                         "images are tagged [I] (same offsets in a different build)")
    first_bytes: bytes | None = None
    for n, (label, img) in enumerate(images):
        entry: dict[str, Any] = {"image": label}
        sec = rep.section(label)
        if query.kind == "address":
            loc = search.locate(img, query.value, addr_mode)  # type: ignore[arg-type]
            entry["location"] = {**loc, "left_out": area.as_dict(header_base(img))} if (area := loc.get("left_out")) else loc
            if area:
                rep.add("warn", "left-out", f"{label}: the address lies in an area that is {area.sentence()}", "[C]")
            if loc["region"] is None:
                sec.text = loc["reason"]
                total += area is not None  # the place is known: it is only not read
                if not area:
                    rep.add("warn", "outside", f"{label}: {loc['reason']}", "[C]")
            else:
                total += 1
                rows = [["region", loc["region"] + f" ({loc['kind']})"], ["offset", HEX(loc.get("offset"))],
                        ["file address", HEX(loc.get("file_address"))], ["stored at", HEX(loc.get("stored_address"))],
                        ["run-time", HEX(loc.get("runtime"))], ["index label", HEX(loc.get("label"))]]
                if index is not None and loc.get("label") is not None:
                    fn = search.enclosing(index, loc["label"])
                    rows.append(["function", "(no function)" if fn is None else f"{fn.name}+{loc['label'] - fn.address:#x}"
                                 + ("" if _is_dell_app(img) else " [I]")])
                    entry["function"] = None if fn is None else {"name": fn.name, "address": fn.address, "offset": loc["label"] - fn.address}
                if area:
                    rows.append(["left out", f"{area.grade}: {area.what}; {area.size} bytes from {area.start + header_base(img):#x} (run-time)"])
                if loc.get("reason"):
                    rows.append(["note", loc["reason"]])
                sec.tables.append(Table(["field", "value"], rows))
                b = search.bytes_at(img, loc)
                if n == 0 and b and loc["region"] == "app":
                    first_bytes = b
                    sec.text = "first image: the 16 bytes at this address are used to look for the same code in the other images [I]"
            data["images"].append(entry)
            continue
        hits = search.search_regions(search.regions(img), query, encodings, ignore_case, max_hits)
        total += len(hits)
        dell = _is_dell_app(img)
        rows = [[h.region, h.kind, HEX(h.offset), HEX(h.file_address), HEX(h.runtime), h.encoding,
                 _function_cell(index, "dell" if dell else "other", h), (h.detail + " " if h.detail else "") + h.context] for h in hits]
        if rows:
            sec.tables.append(Table(["region", "kind", "offset", "file", "run-time", "enc", "function", "context"], rows))
        else:
            sec.text = "no match in what was searched"
        entry["hits"] = [h.as_dict() for h in hits]
        _left_out(rep, entry, label, img)
        data["images"].append(entry)
        if len(hits) >= max_hits:
            rep.add("info", "truncated", f"{label}: stopped at {max_hits} hits", "[C]")
    if query.kind == "address" and first_bytes is not None and len(images) > 1:
        sec = rep.section("same bytes in the other images [I]", "the 16 bytes at the address in the first image, searched as raw bytes (relocated code will not match)")
        probe = search.Query("hex", first_bytes.hex(), first_bytes)
        rows = []
        for label, img in images[1:]:
            for h in search.search_regions([search.regions(img)[0]], probe, max_hits=5):
                rows.append([label, HEX(h.offset), HEX(h.runtime)])
        sec.tables.append(Table(["image", "offset", "run-time"], rows)) if rows else None
        data["same_bytes"] = [r for r in rows]
        for entry, (label, img) in zip(data["images"][1:], images[1:], strict=True):
            _left_out(rep, entry, label, img, leftout.of_image(img))
    if total == 0:
        areas = [a for _, img in images for a in leftout.of_file(img)] if query.kind != "address" else []
        rep.add("warn", "no-match", f"{query.text!r}: no match in {len(images)} image(s)" + leftout.tail(areas), "[C]")
    rep.title = f"{query.text!r}: {total} match(es) in {len(images)} image(s)"
    rep.data = data
    return rep


def where(query: str = typer.Argument(..., help="a string, 'hex:de ad', 'glyph:12,13', or an address (0x... up to 8 digits)"),
          images: List[Path] = typer.Argument(..., help="firmware images (or ZIPs holding one)"),
          as_kind: str = typer.Option("auto", "--as", help="auto, string, hex, glyph or address"),
          addr: str = typer.Option("runtime", "--addr", help="address kind: runtime (load address of the file + 0x3800 + app offset), label (index; run-time - 0x3800), app (offset) or file"),
          index: Optional[Path] = typer.Option(None, "--index", help="function index TSV (columns address, size, name)"),
          enc: str = typer.Option(",".join(search.ENCODINGS), "--enc", help="encodings to try: " + ",".join(search.ENCODINGS)),
          ignore_case: bool = typer.Option(False, "-i", "--ignore-case", help="ASCII and the two kinds of menu text only"),
          max_hits: int = typer.Option(200, "--max-hits", help="stop after this many hits per image"),
          fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Find a string (ASCII, UTF-16, glyph-index or coded menu text), hex bytes or an address in images: partition, offset, function.

    Areas that hold copy protection, or are closed as a precaution, are not searched. The report lists them, and says so when an
    address lies in one.

    Access: reads files only.
    """
    encodings = tuple(e.strip() for e in enc.split(",") if e.strip())
    if any(e not in search.ENCODINGS for e in encodings):
        raise typer.BadParameter(f"--enc takes {', '.join(search.ENCODINGS)}", param_hint="--enc")
    if addr not in ("runtime", "label", "app", "file"):
        raise typer.BadParameter("--addr takes runtime, label, app or file", param_hint="--addr")
    with handled(as_json or fmt == "json"):
        q = search.parse_query(query, as_kind)
        idx = search.load_index(index) if index else None
        taken: set[str] = set()
        loaded = [(_label(p, taken), FirmwareImage.view(p)) for p in images]
        rep = build_report(q, loaded, idx, encodings, ignore_case, max_hits, addr)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("where")(where)
