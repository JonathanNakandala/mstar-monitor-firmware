"""Unpack a firmware image to an editable tree and pack it back (library side of `mstarfw unpack` / `pack`).

Tree: `manifest.json`, `application.bin` (inflated AEON application), `parts/<id>.bin` (decoded payload of every
partition that is a recognised resource container). Like `mstarfw extract`, the boot/PM area, the opaque partitions
(Secure R2 0109, HDCP 0817/0827, end marker d000), the trailer and every partition that is not a resource container are
NEVER written to the tree; the manifest records their offset, length and (except HDCP) sha256 only.

Because those bytes are not in the tree, `pack` rebuilds on top of the original image (the base): untouched content is
carried from it byte for byte, edited files flow through `image.edit` (gzip 1.3.3 stream, sizes, BE EF, CRC-16,
descriptor and trailer CRC-32). Signatures are never recomputed. Compressed growth past a partition budget is an error.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from mstarfw.codecs import gzip133, resources
from mstarfw.core.containers import build_partition_blob
from mstarfw.core.errors import FormatError, RefusedError
from mstarfw.core.io import sha256
from mstarfw.image import edit, emulator_only, facts, fit
from mstarfw.image.model import FirmwareImage

SCHEMA = "mstarfw.rebuild/1"
NO_HASH = {0x0817, 0x0827}  # key material: not even a fingerprint is recorded
# Fill byte for space freed between the application and the first partition [I]. Observed in all 17 repository images:
# every inter-section gap byte is 0x00 (one stray 0x01 in the 95 KiB LG gap), every slot pad byte inside a partition is 0x00
# (302 bytes inspected), and the 13.8 MB of flash after the Dell trailer is 0x00 apart from one 0xFF run after the signature.
GAP_FILL = b"\x00"


@dataclass
class PackResult:
    image: FirmwareImage
    changes: list[dict]
    unchanged: list[str]
    notes: list[dict] = field(default_factory=list)  # how an application stream was chosen (method, sizes, gap left)


def _safe_write(root: Path, rel: str, data: bytes) -> None:
    target = (root / rel).resolve()
    if root.resolve() not in target.parents:
        raise RefusedError(f"refusing to write outside {root}: {rel}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def unpack(img: FirmwareImage, out: Path, *, source: str = "", force: bool = False) -> dict:
    """Write the tree under `out` and return the manifest dict."""
    if out.exists() and any(out.iterdir()) and not force:
        raise RefusedError(f"{out} is not empty; refusing to overwrite (use --force)")
    out.mkdir(parents=True, exist_ok=True)
    data = img.to_bytes()
    place = img.layout_of()
    cap = facts.capability(img.app.content)
    man: dict = {
        "schema": SCHEMA, "tool": "mstarfw",
        "source": {"path": source, "sha256": img.sha256(), "length": len(data), "package": img.package},
        "family": {"ddc_family": cap.get("family"), "ddc_model": cap.get("model"), "vcp_codes": len(cap.get("vcp_codes", [])),
                   "possible_signature_hex": img.possible_signature, "trailer_bytes": len(img.rest),
                   "pm_banks": [{**b, "sha256": sha256(data[b["code_start"]:b["code_end"]])} for b in facts.pm_layout(data)]},
        "codec": "gzip133 (gzip 1.3.3 level 9)",
        "application": {"file": "application.bin", "sha256": sha256(img.app.content), "inflated": len(img.app.content),
                        "stored": len(img.app.stream), "offset": img.app_start},
        "partitions": [],
    }
    _safe_write(out, "application.bin", img.app.content)
    for p in img.parts:
        addr, length = place[p.ident]
        rec: dict = {"id": p.label(), "offset": addr, "length": length, "flags": p.flags,
                     "codec": "gzip133" if p.compressed else "raw"}
        if p.opaque:
            rec.update(carried=True, opaque=p.opaque_reason)
            if p.ident not in NO_HASH:
                rec["sha256"] = sha256(p.blob())
        else:
            kind = resources.detect(p.content)
            rec.update(sha256=sha256(p.content), content_length=len(p.content), stored_budget=p.slot)
            if kind is None:
                rec.update(carried=True, opaque="not a recognised resource container (may be code or key material)")
            else:
                rec.update(container=kind, file=f"parts/{p.label()}.bin")
                _safe_write(out, rec["file"], p.content)
        man["partitions"].append(rec)
    if (only := emulator_only.note(data)) is not None:
        man[emulator_only.KEY] = "a file packed from this folder is " + only
    _safe_write(out, "manifest.json", (json.dumps(man, indent=2) + "\n").encode())
    return man


def load_manifest(tree: Path) -> dict:
    try:
        man = json.loads((tree / "manifest.json").read_text())
    except (OSError, ValueError) as e:
        raise FormatError(f"{tree}: no readable manifest.json ({e})") from e
    if man.get("schema") != SCHEMA:
        raise FormatError(f"{tree}: manifest schema {man.get('schema')!r}, expected {SCHEMA}")
    return man


def _read(tree: Path, rel: str) -> bytes:
    f = (tree / rel).resolve()
    if tree.resolve() not in f.parents:
        raise RefusedError(f"manifest names a file outside the tree: {rel}")
    try:
        return f.read_bytes()
    except OSError as e:
        raise FormatError(f"{rel}: missing or unreadable in the tree ({e})") from e


def _budget_check(part, content: bytes, fit_enabled: bool = False) -> bytes | None:
    """Refuse content that cannot stay in the partition's slot. Returns the DEFLATE stream to store (None: raw partition)."""
    if not part.compressed:
        if part.slot is not None and len(content) != part.slot:
            if len(content) > part.slot:
                raise RefusedError(f"partition {part.label()} overflows its budget by {len(content) - part.slot} bytes "
                                   f"(raw size {len(content)}, slot {part.slot})")
            raise RefusedError(f"raw partition {part.label()} must keep its size ({part.slot} bytes, file has {len(content)})")
        return None
    limit = (part.slot if part.slot is not None else 1 << 40) - fit.OVERHEAD
    if fit_enabled:
        return fit.require_fit(content, limit, f"partition {part.label()}").stream
    stream = gzip133.compress(content, 9)
    need = len(build_partition_blob(stream, len(content), None))
    if part.slot is not None and need > part.slot:
        raise RefusedError(f"partition {part.label()} overflows its budget by {need - part.slot} bytes "
                           f"(compressed size {need}, slot {part.slot}); --fit tries other DEFLATE encodings")
    return stream


def _replace_app(base: FirmwareImage, img: FirmwareImage, new_app: bytes, *, in_place: bool, fit_enabled: bool, ack: bool):
    """The application replaced. `in_place` keeps every partition where it is: the stream may use the gap before the first
    partition, and a shorter stream is followed by zero padding [I: fill byte, see GAP_FILL]."""
    stock = gzip133.compress(new_app, 9)
    if not in_place:
        res = edit.replace_application(img, new_app, acknowledge_possible_signature=ack, stream=stock, keep_layout=False)
        return res, {}
    slot = len(base.app.stream) + len(base.gap)
    chosen = stock
    note = {"method": "gzip133-9", "stock_size": len(stock), "slot": slot}
    if len(stock) > slot and fit_enabled:
        f = fit.require_fit(new_app, slot, "application", stock=stock)
        chosen, note["method"] = f.stream, f.method
    if len(chosen) > slot:
        raise RefusedError(f"application overflows its budget by {len(chosen) - slot} bytes (stream {len(chosen)}, slot {slot}): "
                           "the partitions cannot move" + ("" if fit_enabled else "; --fit tries other DEFLATE encodings"))
    res = edit.replace_application(img, new_app, acknowledge_possible_signature=ack, stream=chosen, keep_layout=False)  # tree.pack keeps layout through the gap
    delta = len(chosen) - len(base.app.stream)
    gap = base.gap[:len(base.gap) - delta] if delta > 0 else base.gap + GAP_FILL * -delta
    return type(res)(replace(res.image, gap=gap), res.changes), {**note, "stream": len(chosen), "gap": len(gap)}


def pack(tree: Path, base: FirmwareImage, *, acknowledge_possible_signature: bool = False, fit_enabled: bool = False,
         keep_layout: bool = False) -> PackResult:
    """The base image with every edited tree file applied.

    A full flash dump always keeps its layout (no partition can move); `keep_layout` asks the same of an update package:
    an edit that would shift a partition, the descriptor end markers or the file length is an error. `fit_enabled` lets an
    edit that overflows with the stock compressor try other valid DEFLATE encodings (image.fit)."""
    man = load_manifest(tree)
    if man["source"]["sha256"] != base.sha256():
        raise RefusedError(f"the base image (sha256 {base.sha256()[:16]}...) is not the image this tree was unpacked from "
                           f"({man['source']['sha256'][:16]}...)")
    ack = acknowledge_possible_signature
    in_place = keep_layout or base.keeps_layout
    img, changes, same, notes = base, [], [], []
    new_app = _read(tree, man["application"]["file"])
    if new_app != base.app.content:
        res, note = _replace_app(base, img, new_app, in_place=in_place, fit_enabled=fit_enabled, ack=ack)
        img, changes = res.image, changes + [c.as_dict() for c in res.changes]
        if note:
            notes.append({"target": "application", **note})
    else:
        same.append("application")
    for rec in man["partitions"]:
        if rec.get("carried"):
            continue
        new = _read(tree, rec["file"])
        part = img.part(int(rec["id"], 16))
        if new == part.content:
            same.append(rec["id"])
            continue
        stream = _budget_check(part, new, fit_enabled)
        res = edit.replace_partition(img, part.ident, new, acknowledge_possible_signature=ack, stream=stream)
        img, changes = res.image, changes + [c.as_dict() for c in res.changes]
    if in_place and (img.layout_of() != base.layout_of() or len(img.to_bytes()) != len(base.to_bytes())):
        raise RefusedError("the edit would move a partition or change the file length; nothing written")
    return PackResult(img, changes, same, notes)
