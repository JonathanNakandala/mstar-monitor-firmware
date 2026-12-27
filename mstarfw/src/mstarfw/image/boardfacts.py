"""The facts `mstarfw board new` can script from an image (read through `boardsafe`, so never the key areas).

Each fact is `{value, source, confidence}`: `measured` is read from the bytes, `derived` follows from them through a
layout rule seen on the boards so far, `missing` was not found. Nothing is executed and nothing is guessed silently.
"""

from __future__ import annotations

import hashlib
import re

from mstarfw.codecs import deflate
from mstarfw.codecs.resources import StringContainer
from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError
from mstarfw.formats import edid, fontmap, menutext
from mstarfw.formats.stringset import lang_names
from mstarfw.image import loaderstamp
from mstarfw.image.boardsafe import SafeImage
from mstarfw.image.facts import STAMP, capability
from mstarfw.image.model import Part

CHIP_RE = re.compile(rb"MST9U\d")
ANY_CHIP_RE = re.compile(rb"MST9U")
TAG_RE = re.compile(rb"\bM\d[A-Z]\d{3}\b")
PREFIX_JUMP = "0x2001c4"


def fact(value, source: str, confidence: str = "measured") -> dict:
    if value in (None, [], {}):
        return {"value": None, "source": source, "confidence": "missing"}
    return {"value": value, "source": source, "confidence": confidence}


def inflate_app(img: SafeImage) -> bytes | None:
    start, end = img.app
    try:
        return deflate.inflate(img.data[start:end])[0]
    except (MstarfwError, ValueError, IndexError):
        return None


def _container(img: SafeImage) -> dict:
    d = img.data
    return {
        "size": fact(img.size, "file length"),
        "container": fact("full-flash-dump" if img.size >= 8 << 20 else "update-image", "file length", "derived"),
        "sha256_bytes_read": fact(hashlib.sha256(d).hexdigest(), "the file with every unread area as zeros; "
                                  "`mstarfw identify` gives the whole-file hash"),
        "sha256_boot_loader": fact(hashlib.sha256(d[: img.boot_end]).hexdigest(), f"bytes 0..{img.boot_end:#x}"),
        "partition_table_offset": fact(img.table_at, "magic at a sector start"),
        "prefix_offset": fact(img.prefix, "table offset minus 0x2000", "derived"),
        "descriptor_offset": fact(img.descriptor_at, "the prefix and load-address word pair"),
        "load_address": fact(img.desc[1] if img.desc else None, "descriptor word 1"),
        "image_end": fact(img.desc[3] if img.desc else None, "descriptor word 3"),
        "partitions": fact([{"id": f"{e.ident:04x}", "address": e.address, "length": e.length, "flags": e.flags}
                            for e in img.entries], "partition table"),
    }


def _boot(img: SafeImage) -> dict:
    boot = img.data[: img.boot_end]
    chip = CHIP_RE.search(boot) or ANY_CHIP_RE.search(boot)
    stamps = list(dict.fromkeys(m.group().decode() for m in STAMP.finditer(boot)))
    first = STAMP.search(boot)
    loader = loaderstamp.find_loader_stamp(boot, img.descriptor_at)
    return {
        "chip_string": fact(chip.group().decode() if chip else None, f"boot loader, offset {chip.start():#x}" if chip else "boot loader"),
        "chip_string_offset": fact(chip.start() if chip else None, "boot loader"),
        "loader_build_date": fact(stamps[0] if stamps else None, "compile stamp in the boot loader"),
        "loader_build_date_offset": fact(first.start() if first else None, "boot loader"),
        "loader_stamp": fact(loader.as_dict()["raw"] if loader else None, "MSVC version record in the boot loader"),
        "standby_processor_banks": fact([img.descriptor_at + 0x80, img.descriptor_at + 0x10080] if img.descriptor_at else None,
                                        "layout rule: descriptor + 0x80 and + 0x10080; the banks are not read", "derived"),
    }


def _monitor_name(app: bytes, rows: list[dict]) -> tuple[str | None, str]:
    """The program's own capability text names the model. EDIDs come second: some are templates of another monitor."""
    if model := (capability(app).get("model") or "").strip():
        return model, "model() in the capability text"
    count: dict[str, int] = {}
    for r in rows:
        if r["name"]:
            count[r["name"]] = count.get(r["name"], 0) + r["count"]
    return max(count, key=count.__getitem__, default=None), "most frequent EDID name"


def _display(app: bytes | None) -> tuple[dict, str | None]:
    if app is None:
        return {"display_modes": fact(None, "application did not inflate")}, None
    rows = edid.summary(edid.find(app))
    rows = [r for r in rows if r["name"] != "MStar Demo"]
    out = [{"name": r["name"], "manufacturer": r["manufacturer"], "product": r["product"], "year": r["year"], "blocks": r["count"],
            "modes": list(dict.fromkeys(t["mode"] for t in r["timings"]))[:8]} for r in rows]
    name, source = _monitor_name(app, rows)
    return {"display_modes": fact(out, "EDID blocks in the application"), "monitor_name": fact(name, source, "derived")}, name


def _languages(img: SafeImage, app: bytes | None) -> dict:
    parts = []
    for e in img.open_parts:
        try:
            p = containers.parse_partition_blob(e, img.data[e.address : e.address + e.length], check_crc=False)
        except (MstarfwError, ValueError, IndexError):
            continue
        content = p.content if e.flags & containers.FLAG_COMPRESSED else p.raw
        parts.append(Part(e.ident, e.flags, e.address, e.length, p.raw, p.stream, content, p.opaque_reason))
    holder = type("Parts", (), {"parts": parts})()
    fonts = fontmap.inventory(holder)
    strings = []
    for p in parts:
        if p.content is None or p.opaque or p.kind != "mst-strings":
            continue
        try:
            n = len(StringContainer.parse(p.content).languages)
        except (MstarfwError, ValueError, IndexError):
            continue
        strings.append({"partition": p.label(), "languages": lang_names(n, None)})
    menu: list[str] = []
    if app is not None:
        try:
            menu = sorted({e["language"] for t in menutext.decode_tables(app, containers.app_base(img.desc))["tables"] for e in t["languages"] if e["language"] != "und"})
        except (MstarfwError, ValueError, IndexError, KeyError):
            menu = []
    why = "partitions" if img.open_parts else "partitions not opened: the table layout is not in the protected-area data"
    return {"fonts": fact(fonts, why), "string_partitions": fact(strings, why),
            "menu_languages": fact(menu, "language tables in the application", "derived")}


def collect(img: SafeImage) -> dict[str, dict]:
    app = inflate_app(img)
    out = {**_container(img), **_boot(img)}
    display, _ = _display(app)
    out.update(display)
    out.update(_languages(img, app))
    out["app_inflated_bytes"] = fact(len(app) if app else None, "application stream")
    out["app_sha256"] = fact(hashlib.sha256(app).hexdigest() if app else None, "inflated application")
    out["version_tags"] = fact(sorted({m.decode() for m in TAG_RE.findall(app or b"")})[:8], "application strings")
    out["prefix_jump"] = fact(PREFIX_JUMP, "layout rule: the prefix jumps to the application from here; the emulator reads the target", "derived")
    return out
