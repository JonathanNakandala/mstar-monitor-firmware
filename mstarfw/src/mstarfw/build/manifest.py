"""The build manifest `mstarfw.build/1`: load, validate, and derive from an image.

A manifest holds offsets, lengths, hashes and rule names only. A sealed entry names a blob by sha256 (public, carries
no key information); a payload entry names where its bytes come from (`base` or a file next to the manifest); a computed
region is rebuilt by the field table (`init` is a short public constant, such as the six bytes of d000). Integers are
written as decimal or `0x` strings. Nothing here reads a sealed region's bytes: `from_image` hashes them in memory.
"""

from __future__ import annotations

import hashlib
import json
import re
from importlib import resources
from pathlib import Path

from mstarfw.build import fields as fields_mod
from mstarfw.build import regions as reg
from mstarfw.core.errors import FormatError
from mstarfw.image import emulator_only, flashplan

SCHEMA = "mstarfw.build/1"
SECTOR = 0x1000
PADS = ("none", "ff", "zero", "base")
EXPECT_KEYS = ("changed_sectors", "changed_sectors_max", "forbidden", "usb_flash_class")


def schema() -> dict:
    return json.loads(resources.files("mstarfw").joinpath("schemas/build.manifest.schema.json").read_text(encoding="utf-8"))


def num(v, what: str = "value") -> int:
    if isinstance(v, bool):
        raise FormatError(f"{what}: {v!r} is not an integer")
    if isinstance(v, int):
        return v
    try:
        return int(str(v), 0)
    except ValueError:
        raise FormatError(f"{what}: {v!r} is not an integer") from None


def hx(n: int) -> str:
    return f"{n:#x}"


def _need(obj, key: str, typ, where: str, problems: list[str]):
    if not isinstance(obj, dict) or key not in obj:
        problems.append(f"{where}: missing {key!r}")
        return None
    if not isinstance(obj[key], typ):
        problems.append(f"{where}.{key}: expected {typ.__name__}")
        return None
    return obj[key]


BASE_FIELDS = ("family_id", "version", "sha256_image", "library_id")  # library names, exactly
SHA_HEX = re.compile(r"[0-9a-f]{64}")


def base_problems(base) -> list[str]:
    """Problems of the mandatory `base` entry (every build names the image it is based on). The legacy form
    `{sha256}` is still read (see `base_warnings`); a missing `base` is refused."""
    if not isinstance(base, dict):
        return ["base: required: {family_id, version, sha256_image, library_id} (every build is based on a recorded base image)"]
    if "sha256_image" not in base and "sha256" in base:  # legacy
        return [] if isinstance(base["sha256"], str) and SHA_HEX.fullmatch(base["sha256"]) else ["base.sha256: expected 64 lowercase hex digits"]
    p = [f"base.{k}: required string" for k in BASE_FIELDS if not (isinstance(base.get(k), str) and base[k])]
    if isinstance(base.get("sha256_image"), str) and not SHA_HEX.fullmatch(base["sha256_image"]):
        p.append("base.sha256_image: expected 64 lowercase hex digits")
    if "sha256" in base and base["sha256"] != base.get("sha256_image"):
        p.append("base.sha256 differs from base.sha256_image")
    return p


def base_sha256(doc: dict) -> str:
    """The base image hash a validated manifest names (new or legacy form)."""
    b = doc["base"]
    return b.get("sha256_image") or b["sha256"]


def base_warnings(doc: dict) -> list[str]:
    b = doc.get("base")
    if isinstance(b, dict) and "sha256_image" not in b and "sha256" in b:
        return ["base: legacy form {sha256}: add family_id, version, sha256_image and library_id (rebase writes them)"]
    return []


def validate(doc: dict) -> list[str]:
    """Structural problems of a manifest (empty when well formed). Mirrors schemas/build.manifest.schema.json."""
    p: list[str] = []
    if not isinstance(doc, dict):
        return ["manifest is not a JSON object"]
    if doc.get("schema") != SCHEMA:
        p.append(f"schema must be {SCHEMA!r}, got {doc.get('schema')!r}")
    _need(doc, "name", str, "manifest", p)
    tgt = _need(doc, "target", dict, "manifest", p)
    if tgt is not None:
        _need(tgt, "family", str, "target", p)
        _need(tgt, "flash_bytes", (int, str), "target", p)
    p += base_problems(doc.get("base"))
    for sec, keys in (("sealed", ("id", "hash", "start", "length")), ("payload", ("id", "start", "length", "source")),
                      ("computed", ("id", "start", "length")), ("fill", ("start", "end", "byte"))):
        rows = _need(doc, sec, list, "manifest", p) if sec != "fill" else doc.get("fill", [])
        for i, row in enumerate(rows or []):
            for k in keys:
                if not isinstance(row, dict) or k not in row:
                    p.append(f"{sec}[{i}]: missing {k!r}")
    for i, s in enumerate(doc.get("sealed") or []):
        h = s.get("hash", "") if isinstance(s, dict) else ""
        if not (isinstance(h, str) and h.startswith("sha256:") and len(h) == 71):
            p.append(f"sealed[{i}].hash: expected 'sha256:' and 64 hex digits")
    for i, s in enumerate(doc.get("payload") or []):
        if isinstance(s, dict) and s.get("pad", "none") not in PADS:
            p.append(f"payload[{i}].pad: one of {', '.join(PADS)}")
    ex = doc.get("expect", {})
    if not isinstance(ex, dict) or set(ex) - set(EXPECT_KEYS):
        p.append(f"expect: only {', '.join(EXPECT_KEYS)}")
    if not isinstance(doc.get("pins", []), list):
        p.append("pins: expected a list")
    appr = doc.get("approvals", [])
    if not isinstance(appr, list) or any(not (isinstance(a, dict) and set(a) == {"row", "approval"} and all(isinstance(v, str) for v in a.values())) for a in appr):
        p.append("approvals: expected a list of {row: catalogue row id, approval: approval id OX8-...} (dangerous domains only; hdcp has no override)")
    return p


def load(path: str | Path) -> dict:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    bad = validate(doc)
    if bad:
        raise FormatError(f"{path}: invalid manifest: " + "; ".join(bad))
    return doc


def _overlay(data: bytes, r: reg.Region, specs: list[fields_mod.Spec]) -> list[dict]:
    fv = fields_mod.evaluate(data, specs)
    return [{"field": f.id, "at": hx(f.offset), "width": f.width} for f in fv if r.start <= f.offset and f.offset + f.width <= r.end]


def _family_of(data: bytes) -> str:
    """The monitor of a file, where it is known and has a profile; for every other file the Dell UP2718Q, whose layout the build was made for."""
    family = emulator_only.family_of(data)
    return family if family in flashplan.profiles() else fields_mod.DEFAULT_FAMILY


def from_image(data: bytes, name: str, *, family: str | None = None, source: str = "base", family_id: str | None = None,
               version: str = "unversioned", library_id: str = "unregistered") -> dict:
    """The stock manifest of an image: every region by kind, sealed ones by hash, payloads taken from the base image."""
    digest, table = hashlib.sha256(data).hexdigest(), family or fields_mod.table_of(data)
    family = family or _family_of(data)
    specs = fields_mod.load_table(table)
    out: dict = {"schema": SCHEMA, "name": name, "target": {"family": family, "flash_bytes": len(data)},
                 "base": {"family_id": family_id or family, "version": version, "sha256_image": digest, "library_id": library_id}, "sealed": [], "payload": [], "computed": [], "fill": [],
                 "fields": f"{table}/1", "pins": [], "expect": {"changed_sectors": 0}}
    if family == fields_mod.DEFAULT_FAMILY or flashplan.profiles()[family]["layout_policy"]:
        out["target"]["layout_policy"] = f"{family}/1"
    if (mark := emulator_only.note(data)) is not None:
        out["emulator_only"] = mark
    for r in reg.regions_of(data):
        a, n = hx(r.start), hx(r.length)
        if r.kind == reg.SEALED:
            e = {"id": r.id, "hash": "sha256:" + hashlib.sha256(data[r.start:r.end]).hexdigest(), "start": a, "length": n, "label": r.label}
            ov = _overlay(data, r, specs)
            if ov:
                e["overlay"] = ov
            if r.id == "trailer-text":
                e["signature"] = {"signed_range": ["0x0", a], "status": "carried-unchanged"}
            out["sealed"].append(e)
        elif r.kind == reg.PAYLOAD:
            out["payload"].append({"id": r.id, "kind": "partition" if r.id.startswith("partition-") else "application", "start": a, "length": n, "source": source, "slot": "keep"})
        elif r.kind == reg.COMPUTED:
            c = {"id": r.id, "start": a, "length": n, "label": r.label}
            if r.id.startswith("partition-") and r.length <= 16 and any(data[r.start:r.end]):
                c["init"] = data[r.start:r.end].hex()
            out["computed"].append(c)
        else:
            out["fill"].append({"start": a, "end": hx(r.end), "byte": hx(data[r.start])})
    return out
