"""Load picture sets from the three places they live.

1. a picture-set JSON document (the canonical form, schema/picture_set.schema.json);
2. a directory written by `mstarfw tables extract --format json` (manifest.json + tables/*.json);
3. a firmware image, decoded through the mstarfw table finders.
Everything is validated against the schemas before a model is built.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from mstarfw.formats import tables as T, tables_io as TIO
from mstarfw.image import identify

from . import schema
from .model import Firmware, PictureSet, make_table

SET_KIND = "picture-viewer.picture_set"


class LoadError(Exception):
    pass


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "fw"


def guess_label(path: Path) -> tuple[str, str]:
    """(label, family) from a file name: the firmwares it knows, else the stem."""
    n = path.name.lower()
    for key, label, fam in (("up2718q", "Dell UP2718Q", "dell"), ("28mq780", "LG 28MQ780", "lg"), ("gp27u", "Cooler Master GP27U", "ktc-line"),
                            ("m27p20", "KTC M27P20 Pro", "ktc-line"), ("es07d0", "Dough ES07", "dough"), ("es07dc", "Dough ES07", "dough")):
        if key in n:
            m = re.search(r"fw[_-]?(\d{3,4})", n)
            return (f"{label} v{m.group(1)}" if key.startswith("es07") and m else label), fam
    return path.stem, ""


def from_document(doc: dict, check: bool = True) -> PictureSet:
    if check:
        errs = schema.validate(doc)
        if errs:
            raise LoadError("picture set does not match the schema:\n  " + "\n  ".join(errs[:10]))
    fw = doc["firmware"]
    fields = {k: fw[k] for k in ("id", "label", "family", "image_name", "application_sha256", "application_size") if k in fw}
    tabs = {}
    for t in doc["tables"]:
        tab = make_table(t)
        tabs[tab.id] = tab
    return PictureSet(Firmware(**fields), tabs, dict(doc["not_found"]))


def _pack(fw: dict, tables: list[dict], not_found: dict, extractor: str) -> dict:
    return {"schema_version": 1, "kind": SET_KIND, "firmware": {**fw, "extractor": extractor}, "tables": tables, "not_found": not_found}


def from_mstarfw_dir(d: Path, label: str | None = None, family: str = "") -> dict:
    """Pack an `mstarfw tables extract --format json` directory into a picture-set document."""
    man = d / "manifest.json"
    if not man.is_file():
        raise LoadError(f"{d} has no manifest.json (not an mstarfw extraction)")
    m = json.loads(man.read_text())
    tabs = [json.loads(f.read_text()) for f in sorted((d / "tables").glob("*.json"))]
    if not tabs:
        raise LoadError(f"{d}/tables has no JSON tables; extract with --format json")
    lab, fam = guess_label(d)
    fw = {"id": slugify(label or lab), "label": label or lab, "family": family or fam, "image_name": d.name,
          "application_sha256": m["image_sha256"], "application_size": m.get("application_size", 1)}
    return _pack(fw, tabs, m.get("not_found", {}), f"mstarfw tables extract (manifest kind {m.get('kind')})")


def from_image(path: Path, label: str | None = None, member: str | None = None) -> dict:
    """Decode a firmware image with the mstarfw table finders and pack the tables into a picture-set document."""
    data = identify.read_firmware(path, member)
    app = T.application_for_reading(data)
    digest = hashlib.sha256(app.data).hexdigest()
    ts = T.find_tables(app.clean, app.base)
    lab, fam = guess_label(path)
    fw = {"id": slugify(label or lab), "label": label or lab, "family": fam, "image_name": path.name,
          "application_sha256": digest, "application_size": len(app.data)}
    docs = [TIO.to_json_obj(t, digest) for t in ts.tables.values()]
    return _pack(fw, docs, dict(ts.missing), "mstarfw (library)")


def load_document(path: Path, label: str | None = None, member: str | None = None) -> dict:
    """Any supported input to a picture-set document (not yet validated)."""
    if path.is_dir():
        return from_mstarfw_dir(path, label)
    head = path.read_bytes()[:1].lstrip()
    if head == b"{" and path.suffix == ".json":
        doc = json.loads(path.read_text())
        if doc.get("kind") != SET_KIND:
            raise LoadError(f"{path} is JSON but not a picture set (kind {doc.get('kind')!r})")
        if label:
            doc["firmware"]["label"] = label
        return doc
    return from_image(path, label, member)


def load(path: Path | str, label: str | None = None, member: str | None = None) -> PictureSet:
    return from_document(load_document(Path(path), label, member))
