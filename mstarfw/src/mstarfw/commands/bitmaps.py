"""`mstarfw bitmaps ...`: batch export and import of the pictures in an MST bitmap container (e.g. extracted parts/0810.bin).

Pixel formats in the container are all direct colour (ARGB1555, ARGB4444, I8 = 8-bit grey, ARGB8888) [C]; none is palettised,
so PNG files are written as 8-bit RGBA and an indexed PNG or a BMP is accepted on import (Pillow converts it). Unchanged
pictures keep their original bytes: a picture is only re-encoded when its decoded pixels differ from the export, so an
import of an untouched export reproduces the container byte for byte. New files only; flashes nothing.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import typer

from mstarfw.commands._adapt import report_command

from mstarfw.formats import images
from mstarfw.codecs.resources import FMT_NAMES, Bitmap, BitmapContainer
from mstarfw.core.errors import FormatError, MstarfwError

bitmaps_app = typer.Typer(help="List, batch export and batch import the pictures of a bitmap container. New files only.", no_args_is_help=True)

MANIFEST = "manifest.json"


def _fail(e: Exception) -> None:
    typer.echo(f"error: {e}", err=True)
    raise typer.Exit(2)


def _load(path: Path) -> tuple[BitmapContainer, bytes]:
    try:
        data = path.read_bytes()
        return BitmapContainer.parse(data), data
    except (MstarfwError, OSError) as e:
        _fail(e)


def describe(c: BitmapContainer) -> list[dict]:
    return [{"index": i, "width": b.width, "height": b.height, "format": b.fmt, "format_name": FMT_NAMES[b.fmt], "bytes": len(b.data),
             "sha256": hashlib.sha256(b.data).hexdigest()} for i, b in enumerate(c.bitmaps)]


def export_folder(c: BitmapContainer, source_sha: str, out: Path) -> dict:
    """Write bmp_NNN_WxH_FORMAT.png for every bitmap and manifest.json into the new folder `out`."""
    if out.exists() and any(out.iterdir()):
        raise FormatError(f"{out} exists and is not empty")
    out.mkdir(parents=True, exist_ok=True)
    rows = describe(c)
    for r, b in zip(rows, c.bitmaps):
        r["file"] = f"bmp_{r['index']:03d}_{b.width}x{b.height}_{FMT_NAMES[b.fmt]}.png"
        (out / r["file"]).write_bytes(images.bitmap_to_png(b))
    manifest = {"tool": "mstarfw", "kind": "mst-bitmaps", "source_sha256": source_sha, "count": len(rows), "align": c.align,
                "tail_bytes": len(c.tail), "bitmaps": rows}
    (out / MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def import_folder(c: BitmapContainer, folder: Path, allow_resize: bool = False) -> dict:
    """Update `c` in place from the PNG/BMP files named in the folder's manifest. Returns a report."""
    try:
        man = json.loads((folder / MANIFEST).read_text())
    except (OSError, ValueError) as e:
        raise FormatError(f"{folder / MANIFEST}: {e}") from e
    if man.get("kind") != "mst-bitmaps" or not isinstance(man.get("bitmaps"), list):
        raise FormatError("manifest.json is not an mstarfw bitmap manifest")
    if man.get("count") != len(c.bitmaps) or len(man["bitmaps"]) != len(c.bitmaps):
        raise FormatError(f"the manifest lists {man.get('count')} bitmaps, the container has {len(c.bitmaps)}")
    rep: dict = {"changed": [], "unchanged": [], "missing": [], "problems": []}
    for ent in man["bitmaps"]:
        i = ent.get("index")
        if not isinstance(i, int) or not 0 <= i < len(c.bitmaps):
            raise FormatError(f"manifest index {i!r} is out of range")
        old = c.bitmaps[i]
        if (ent.get("width"), ent.get("height"), ent.get("format")) != (old.width, old.height, old.fmt):
            raise FormatError(f"manifest entry {i} does not describe this container's bitmap {i} (was it exported from another container?)")
        name = Path(str(ent.get("file", ""))).name  # never follow a path out of the folder
        f = folder / name
        if not f.is_file():
            rep["missing"].append(i)
            continue
        try:
            w, h, rgba = images.png_decode(f.read_bytes())
        except Exception as e:  # Pillow raises several types for a bad picture
            rep["problems"].append({"index": i, "file": name, "why": f"cannot read picture: {e}"})
            continue
        if rgba == old.pixels_rgba() and (w, h) == (old.width, old.height):
            rep["unchanged"].append(i)
            continue
        if (w, h) != (old.width, old.height) and not allow_resize:
            rep["problems"].append({"index": i, "file": name, "why": f"picture is {w}x{h}, the slot is {old.width}x{old.height} (--allow-resize overrides)"})
            continue
        c.bitmaps[i] = Bitmap.from_rgba(w, h, old.fmt, rgba)
        rep["changed"].append({"index": i, "file": name, "size": f"{w}x{h}", "format": FMT_NAMES[old.fmt]})
    return rep


@bitmaps_app.command("list")
@report_command("bitmaps list")
def list_cmd(container: Path = typer.Argument(..., help="a decoded bitmap container file"), as_json: bool = typer.Option(False, "--json")) -> None:
    """Index, size, pixel format of every bitmap.

    Access: reads files only.
    """
    c, _ = _load(container)
    rows = describe(c)
    if as_json:
        typer.echo(json.dumps({"align": c.align, "tail_bytes": len(c.tail), "bitmaps": rows}, indent=1))
        return
    typer.echo(f"{len(rows)} bitmaps, align {c.align}, {len(c.tail)} tail bytes")
    for r in rows:
        typer.echo(f"{r['index']:>4}  {r['width']:>4}x{r['height']:<4} {r['format_name']:<9} {r['bytes']:>8} bytes")


@bitmaps_app.command("export")
@report_command("bitmaps export")
def export_cmd(container: Path = typer.Argument(..., help="a decoded bitmap container file"), out: Path = typer.Option(..., "--out", help="new or empty folder")) -> None:
    """Write every bitmap as a PNG plus manifest.json.

    Access: reads files; writes PNG files and manifest.json into the --out folder.
    """
    c, data = _load(container)
    try:
        m = export_folder(c, hashlib.sha256(data).hexdigest(), out)
    except (MstarfwError, OSError) as e:
        _fail(e)
    typer.echo(f"wrote {m['count']} PNG files and {MANIFEST} to {out}")


@bitmaps_app.command("import")
@report_command("bitmaps import")
def import_cmd(container: Path = typer.Argument(..., help="a decoded bitmap container file"),
               folder: Path = typer.Argument(..., help="folder written by `bitmaps export`, pictures edited"),
               out: Path = typer.Option(..., "--out", help="new container file; never overwritten"),
               allow_resize: bool = typer.Option(False, "--allow-resize", help="accept pictures of another size (code that draws them may not expect it)"),
               report: Path = typer.Option(None, "--report", help="new JSON file")) -> None:
    """Rebuild the container from the folder. Unchanged pictures keep their bytes; the result is re-parsed.

    Access: reads files; writes a new container to --out, and --report if given.
    """
    if out.exists() or (report and report.exists()):
        _fail(FileExistsError("output exists; never overwritten"))
    c, data = _load(container)
    try:
        rep = import_folder(c, folder, allow_resize)
        if rep["problems"]:
            typer.echo(json.dumps(rep, indent=1))
            raise FormatError("refused to write: fix the problems above")
        new = c.serialise()
        if BitmapContainer.parse(new).serialise() != new:
            raise FormatError("the rebuilt container does not re-serialise")
    except (MstarfwError, OSError) as e:
        _fail(e)
    out.write_bytes(new)
    rep.update(identical_to_source=new == data, bytes=len(new))
    if report:
        report.write_text(json.dumps(rep, indent=1) + "\n")
    typer.echo(json.dumps({k: (len(v) if isinstance(v, list) and k != "changed" else v) for k, v in rep.items()}, indent=1))
    typer.echo(f"wrote {out}; put it into an image with: mstarfw replace --part <id> --content {out}")


def register(app: typer.Typer) -> None:
    app.add_typer(bitmaps_app, name="bitmaps")
