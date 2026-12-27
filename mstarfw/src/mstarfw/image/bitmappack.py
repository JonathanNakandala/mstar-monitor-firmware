"""Bitmap packs: every bitmap resource of an image as PNG sheets plus a JSON manifest, and back.

Export writes, per bitmap partition, one or more RGBA sheets (`sheet_<part>_<n>.png`, shelf-packed in index order, never
more than `MAX_SHEET_W` x `MAX_SHEET_H`) and `bitmappack.json` (schema `mstarfw.bitmappack/1`: per bitmap id, sheet and
position, size, pixel format, palette kind, size in bytes, sha256 and whether it round-trips through RGBA). All formats of
the stock containers are direct colour (ARGB1555, ARGB4444, ARGB8888) or an 8-bit grey ramp (I8): there is no indexed
palette [C], so "palette" is a description of the colour model, and an edit is checked against it.

Import re-reads the sheets, refuses a manifest that does not belong to the image, a sheet that changed size or a format
change, and re-encodes ONLY bitmaps whose pixels differ from the export, so an import without edits keeps every byte and
`to_bytes()` of the result equals the input. Edited partitions go through `image.edit.replace_partition`. Opaque partitions
are never read. Sheets use `formats.images` (stdlib zlib to write, Pillow to read).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from mstarfw.codecs import gzip133
from mstarfw.codecs.resources import FMT_NAMES, Bitmap, BitmapContainer
from mstarfw.core.errors import FormatError, MstarfwError, RefusedError
from mstarfw.formats import images
from mstarfw.image import edit, fit
from mstarfw.image.model import FirmwareImage

SCHEMA = "mstarfw.bitmappack/1"
MANIFEST = "bitmappack.json"
MAX_SHEET_W, MAX_SHEET_H = 2048, 4096
PALETTE = {1: "direct colour ARGB1555 (5-5-5, 1-bit alpha)", 2: "direct colour ARGB4444 (4 bits per channel)",
           3: "grey ramp, 8 bits (R=G=B)", 4: "direct colour ARGB8888"}


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def bitmap_partitions(img: FirmwareImage) -> list:
    return [p for p in img.parts if not p.opaque and p.content is not None and p.kind == "mst-bitmaps"]


def round_trips(b: Bitmap) -> bool:
    return Bitmap.from_rgba(b.width, b.height, b.fmt, b.pixels_rgba()).data == b.data


def layout(sizes: list[tuple[int, int]]) -> tuple[list[tuple[int, int, int]], list[tuple[int, int]]]:
    """Shelf packing: ([(sheet, x, y)] per bitmap, [(sheet_w, sheet_h)])."""
    pos, sheets = [], []
    x = y = rowh = sw = 0
    sheet = 0
    for w, h in sizes:
        if x and x + w > MAX_SHEET_W:
            x, y, rowh = 0, y + rowh, 0
        if y and y + h > MAX_SHEET_H:
            sheets.append((sw, y + rowh if rowh else y))
            sheet, x, y, rowh, sw = sheet + 1, 0, 0, 0, 0
        pos.append((sheet, x, y))
        x += w
        sw, rowh = max(sw, x), max(rowh, h)
    sheets.append((sw, y + rowh))
    return pos, sheets


def export_pack(img: FirmwareImage, out: Path, *, source: str = "") -> dict:
    """Write sheets and manifest into the new or empty directory `out`; return the manifest."""
    if out.exists() and any(out.iterdir()):
        raise RefusedError(f"{out} is not empty; refusing to overwrite")
    parts = bitmap_partitions(img)
    if not parts:
        raise FormatError("this image has no bitmap partition")
    out.mkdir(parents=True, exist_ok=True)
    man: dict = {"schema": SCHEMA, "tool": "mstarfw", "source": {"path": source, "sha256": img.sha256()}, "containers": [],
                 "cannot_round_trip": []}
    for p in parts:
        rec: dict = {"part": p.label(), "sha256": _sha(p.content), "bitmaps": []}
        try:
            c = BitmapContainer.parse(p.content)
        except MstarfwError as e:
            rec["error"] = f"cannot parse: {e}"
            man["cannot_round_trip"].append({"id": p.label(), "why": rec["error"]})
            man["containers"].append(rec)
            continue
        pos, sheets = layout([(b.width, b.height) for b in c.bitmaps])
        bufs = [bytearray(sw * sh * 4) for sw, sh in sheets]
        rec.update(align=c.align, tail_bytes=len(c.tail), count=len(c.bitmaps),
                   sheets=[{"file": f"sheet_{p.label()}_{n}.png", "width": sw, "height": sh} for n, (sw, sh) in enumerate(sheets)])
        for i, (b, (n, x, y)) in enumerate(zip(c.bitmaps, pos)):
            rgba = b.pixels_rgba()
            sw = sheets[n][0]
            for row in range(b.height):
                o = ((y + row) * sw + x) * 4
                bufs[n][o : o + b.width * 4] = rgba[row * b.width * 4 : (row + 1) * b.width * 4]
            ok = round_trips(b) if b.width * b.height else False
            ent = {"id": f"{p.label()}:{i}", "index": i, "sheet": n, "x": x, "y": y, "width": b.width, "height": b.height,
                   "format": b.fmt, "format_name": FMT_NAMES[b.fmt], "palette": PALETTE[b.fmt], "bytes": len(b.data),
                   "sha256": _sha(b.data), "rgba_sha256": _sha(rgba), "round_trip": ok}
            rec["bitmaps"].append(ent)
            if not ok:
                why = "empty bitmap" if not b.width * b.height else "re-encoding the decoded pixels gives other bytes: an edit changes unedited detail"
                man["cannot_round_trip"].append({"id": ent["id"], "why": why})
        for n, ((sw, sh), buf) in enumerate(zip(sheets, bufs)):
            (out / rec["sheets"][n]["file"]).write_bytes(images.png_encode(max(sw, 1), max(sh, 1), bytes(buf) if sw and sh else b"\0\0\0\0"))
        man["containers"].append(rec)
    (out / MANIFEST).write_text(json.dumps(man, indent=1) + "\n")
    return man


@dataclass
class PackImport:
    image: FirmwareImage
    changed: list[dict] = field(default_factory=list)
    unchanged: int = 0
    problems: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)
    budgets: list[dict] = field(default_factory=list)  # per edited partition: stream, slot, free bytes, encoder used


def load_manifest(folder: Path) -> dict:
    try:
        man = json.loads((folder / MANIFEST).read_text())
    except (OSError, ValueError) as e:
        raise FormatError(f"{folder / MANIFEST}: {e}") from e
    if man.get("schema") != SCHEMA or not isinstance(man.get("containers"), list):
        raise FormatError(f"{folder / MANIFEST} is not a {SCHEMA} manifest")
    return man


def _crop(rgba: bytes, sw: int, x: int, y: int, w: int, h: int) -> bytes:
    return b"".join(rgba[((y + r) * sw + x) * 4 : ((y + r) * sw + x + w) * 4] for r in range(h))


def _check_colour(new: Bitmap, rgba: bytes, ent: dict, out: list[dict]) -> None:
    """Warn when the edited pixels cannot be represented exactly in the bitmap's own format."""
    back = new.pixels_rgba()
    if back != rgba:
        diff = sum(1 for i in range(0, len(rgba), 4) if back[i : i + 4] != rgba[i : i + 4])
        why = {3: "not grey: converted to luma (palette is a grey ramp)", 1: "quantised to 5 bits per channel and 1-bit alpha",
               2: "quantised to 4 bits per channel"}.get(new.fmt, "not representable")
        out.append({"id": ent["id"], "why": f"{diff} pixel(s) {why}"})


def import_pack(img: FirmwareImage, folder: Path, *, allow_resize: bool = False, acknowledge_possible_signature: bool = False,
                fit_enabled: bool = False) -> PackImport:
    """Apply an edited pack to `img` (a new image; nothing is written). An edited partition stays in its slot; with
    `fit_enabled` a stream that overflows with the stock compressor is re-encoded (image.fit) before giving up."""
    man = load_manifest(folder)
    if man["source"].get("sha256") != img.sha256():
        raise RefusedError("the pack was exported from another image (sha256 differs); import it into that image")
    res = PackImport(img)
    sheets_cache: dict[str, tuple[int, int, bytes]] = {}
    for rec in man["containers"]:
        if "error" in rec:
            continue
        ident = int(rec["part"], 16)
        if not img.has_part(ident) or img.part(ident).kind != "mst-bitmaps" or _sha(img.part(ident).content) != rec["sha256"]:
            raise RefusedError(f"partition {rec['part']} is not what the pack was exported from")
        c = BitmapContainer.parse(img.part(ident).content)
        if rec["count"] != len(c.bitmaps) or len(rec["bitmaps"]) != len(c.bitmaps):
            raise FormatError(f"{rec['part']}: the manifest lists {rec['count']} bitmaps, the container has {len(c.bitmaps)}")
        edited = False
        for ent in rec["bitmaps"]:
            i = ent["index"]
            old = c.bitmaps[i]
            if (ent["width"], ent["height"], ent["format"]) != (old.width, old.height, old.fmt):
                res.problems.append({"id": ent["id"], "why": "the manifest size or format does not match the container (format and size changes are not supported)"})
                continue
            sh = rec["sheets"][ent["sheet"]]
            key = sh["file"]
            if key not in sheets_cache:
                f = (folder / Path(key).name)
                if not f.is_file():
                    res.problems.append({"id": ent["id"], "why": f"sheet {key} is missing"})
                    continue
                try:
                    sheets_cache[key] = images.png_decode(f.read_bytes())
                except Exception as e:  # Pillow raises several types
                    res.problems.append({"id": ent["id"], "why": f"cannot read sheet {key}: {e}"})
                    continue
            sw, shh, sheet = sheets_cache[key]
            if (sw, shh) != (max(sh["width"], 1), max(sh["height"], 1)):
                if not allow_resize:
                    res.problems.append({"id": ent["id"], "why": f"sheet {key} is {sw}x{shh}, the manifest says {sh['width']}x{sh['height']}"})
                    continue
            if ent["x"] + ent["width"] > sw or ent["y"] + ent["height"] > shh:
                res.problems.append({"id": ent["id"], "why": "the bitmap lies outside the sheet"})
                continue
            if not old.width * old.height:
                res.unchanged += 1
                continue
            rgba = _crop(sheet, sw, ent["x"], ent["y"], ent["width"], ent["height"])
            if _sha(rgba) == ent["rgba_sha256"]:
                res.unchanged += 1
                continue
            new = Bitmap.from_rgba(old.width, old.height, old.fmt, rgba)
            if new.data == old.data:
                res.unchanged += 1
                continue
            _check_colour(new, rgba, ent, res.warnings)
            c.bitmaps[i] = new
            edited = True
            res.changed.append({"id": ent["id"], "size": f"{old.width}x{old.height}", "format": FMT_NAMES[old.fmt]})
        if edited and not res.problems:
            data = c.serialise()
            if BitmapContainer.parse(data).serialise() != data:
                raise FormatError(f"{rec['part']}: the rebuilt container does not re-serialise")
            part = res.image.part(ident)
            limit = (part.slot or 0) - fit.OVERHEAD
            f = fit.fit_stream(data, limit) if fit_enabled else fit.Fit(gzip133.compress(data, 9), "gzip133-9", 0, limit)
            if not fit_enabled:
                f.stock_size = len(f.stream)
            res.budgets.append({"part": rec["part"], "stream": len(f.stream), "slot": part.slot, "free": limit - len(f.stream),
                                "old_stream": len(part.stream or b""), "method": f.method})
            if not f.fits:
                raise RefusedError(f"partition {rec['part']} overflows its slot by {len(f.stream) - limit} bytes (stream {len(f.stream)}, "
                                   f"slot {part.slot}, stock stream {f.stock_size})" + ("" if fit_enabled else "; --fit tries other DEFLATE encodings"))
            r = edit.replace_partition(res.image, ident, data, acknowledge_possible_signature=acknowledge_possible_signature, stream=f.stream)
            res.image, res.changes = r.image, res.changes + [x.as_dict() for x in r.changes]
    return res
