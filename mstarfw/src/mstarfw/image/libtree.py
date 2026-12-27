"""The organised firmware tree: `firmware-library/<scaler-vendor>/<soc>/<monitor>/<file>` (`mstarfw library organise`).

Layout rule (also in firmware-library/README.md):

    <scaler-vendor>/<soc>/<monitor-id>/<monitor-id>_<board->version_<kind>_<sha256-first-12><ext>

* scaler-vendor: the scaler chip's vendor, lower case (`mstar`, `realtek`; later others). soc: the chip (`mst9u4`, `rtd2739`).
* kind: `full-dump` (whole SPI flash), `update-image` (the bare image an updater writes), `update-package` (vendor ZIP/DMG/EXE that carries
  images), `<role>-image` for a non-scaler chip's firmware (`hub-image`, `pd-image`, `hid-image`), `usb-update-package`.
* Files are COPIES. Originals are never moved, changed or deleted. Every copy is re-hashed after writing. Identical bytes are stored once;
  every original location stays in catalog.json as provenance.
* Binaries are git-ignored; each monitor folder also holds MONITOR.md and versions.json, which are committed.

Which records are copied: firmware images (full dumps, update images, component firmware) always; a container (ZIP, DMG, EXE) when it carries
catalogued firmware (or is a USB-updater ZIP) and is at most 64 MiB. Calibration tools, driver and display-manager installers, Dough's ISP
tool installers and the project's own loader modules are not firmware and stay catalogue-only.
"""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mstarfw.core.errors import MstarfwError
from mstarfw.image.library import LIB_DIR, Catalog, LibraryError, _slug

MANUAL_NAME = "monitors_manual.json"
MANUAL_SCHEMA = "mstarfw.monitors-manual/1"
MAX_PACKAGE = 64 << 20
FIRMWARE_KINDS = ("full-flash-dump", "update-package", "firmware-image")
ROLES = {"genesys-gl3523-hub": "hub", "realtek-rts5450-pd": "pd", "nxp-lpc11u68-hid": "hid"}


@dataclass
class Item:
    sha256: str
    monitor: dict[str, Any]
    board: str | None
    role: str
    kind: str
    path: str  # relative to firmware-library/
    name: str
    size: int
    status: str  # copy | present | missing-source | no-copy (a published record, and you do not have the file)
    note: str = ""


def load_manual(repo: Path) -> dict[str, Any]:
    p = repo / LIB_DIR / MANUAL_NAME
    if not p.exists():
        raise LibraryError(f"{p} not found (the curated monitor list)")
    doc = json.loads(p.read_text(encoding="utf-8"))
    if doc.get("schema") != MANUAL_SCHEMA:
        raise LibraryError(f"{p}: unexpected schema {doc.get('schema')!r}")
    return doc


def board_of(rec: dict, cat: Catalog) -> str | None:
    """The scaler board code (Dough ES07xxx): the parent ZIP's single model wins when the record's own model names it."""
    par = cat.records.get(rec.get("parent") or "")
    own = (rec.get("model") or (rec.get("models") or [None])[0] or "")
    pm = (par or {}).get("models") or []
    if pm and (not own or pm[0] in own):
        return pm[0]
    return own.split("/")[0] or None


def monitor_for(rec: dict, cat: Catalog, manual: dict) -> dict | None:
    par = cat.records.get(rec.get("parent") or "") or {}
    names = {x.lower() for r in (rec, par) for x in [r.get("model"), *(r.get("models") or [])] if x}
    names.add((board_of(rec, cat) or "").lower())
    for m in manual["monitors"]:
        mt = m["match"]
        if (rec.get("vendor") or par.get("vendor") or "").lower() != mt["vendor"].lower():
            continue
        if names & {x.lower() for x in [*mt.get("models", []), *mt.get("boards", [])]}:
            return m
    return None


def role_of(rec: dict) -> str:
    fam = rec.get("family") or ""
    if fam.startswith("mstar") or fam.startswith("realtek-rtd") or fam == "8051-fresco-logic":
        return "scaler"
    if fam in ROLES:
        return ROLES[fam]
    return "usb" if re.search(r"usb_fw", rec["name"], re.I) else "package"


def kind_of(rec: dict, role: str) -> str:
    if rec["kind"] == "full-flash-dump":
        return "full-dump"
    if rec["kind"] in ("update-package", "firmware-image"):
        return "update-image" if role == "scaler" else f"{role}-image"
    return "usb-update-package" if role == "usb" else "update-package"


def _vslug(v: str | None) -> str:
    return _slug(re.sub(r"^[vV]\.?(?=\d)", "", (v or "unversioned")).replace("/", "-").replace(" ", "-"))


def file_name(rec: dict, mon: dict, board: str | None, kind: str) -> str:
    ver = _vslug(rec.get("version"))
    if mon.get("board_in_name") and board:
        ver = f"{board.lower()}-{ver}"
    return f"{mon['id']}_{ver}_{kind}_{rec['sha256'][:12]}{Path(rec['name']).suffix.lower()}"


def tree_dir(mon: dict) -> str:
    return f"{mon['scaler_vendor']}/{mon['soc']}/{mon['id']}"


def children_of(cat: Catalog, sha: str) -> list[dict]:
    return [r for r in cat.records.values() if r.get("parent") == sha]


def included(rec: dict, cat: Catalog) -> tuple[bool, str]:
    if rec["kind"] in FIRMWARE_KINDS:
        return True, ""
    if rec["kind"] in ("vendor-package", "installer"):
        carries = any(c["kind"] in FIRMWARE_KINDS for c in children_of(cat, rec["sha256"])) or bool(re.search(r"usb_fw|\.bin\.7z$", rec["name"], re.I))
        if not carries:
            return False, "carries no catalogued firmware (tool, driver or installer)"
        if rec["size"] > MAX_PACKAGE:
            return False, f"container larger than {MAX_PACKAGE >> 20} MiB; its firmware members are copied instead"
        return True, ""
    return False, f"kind {rec['kind']} is not firmware"


def source_of(repo: Path, cat: Catalog, rec: dict) -> tuple[Path, str | None] | None:
    """Where the bytes can be read now: a file, or (ZIP file, member name)."""
    for L in rec["locations"]:
        if not L.get("member_of") and (repo / L["path"]).is_file():
            return repo / L["path"], None
    for L in rec["locations"]:
        if L.get("member_of"):
            cont = cat.records.get(L["member_of"], {})
            for c in cont.get("locations", []):
                if not c.get("member_of") and (repo / c["path"]).is_file() and zipfile.is_zipfile(repo / c["path"]):
                    return repo / c["path"], L["member"]
    return None


def plan(repo: Path, cat: Catalog, manual: dict) -> tuple[list[Item], list[tuple[str, str, str]]]:
    """(items to organise, skipped as (sha256, name, reason)). Deterministic order. Touches nothing."""
    items: list[Item] = []
    skipped: list[tuple[str, str, str]] = []
    for sha in sorted(cat.records):
        rec = cat.records[sha]
        ok, why = included(rec, cat)
        if not ok:
            skipped.append((sha, rec["name"], why))
            continue
        mon = monitor_for(rec, cat, manual)
        if mon is None:
            skipped.append((sha, rec["name"], "no monitor in monitors_manual.json matches it"))
            continue
        role = role_of(rec)
        kind = kind_of(rec, role)
        board = board_of(rec, cat) if mon.get("board_in_name") else None
        name = file_name(rec, mon, board, kind)
        rel = f"{tree_dir(mon)}/{name}"
        dest = repo / LIB_DIR / rel
        src = source_of(repo, cat, rec)
        status = "present" if dest.is_file() else "copy" if src else "missing-source" if rec["locations"] else "no-copy"
        items.append(Item(sha, mon, board, role, kind, rel, name, rec["size"], status))
    return items, skipped


def _sha_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def copy_one(repo: Path, cat: Catalog, item: Item) -> str:
    """Copy (never move) the bytes to the library path, then re-hash the copy. Returns 'copied' or 'present'. Raises on a hash mismatch."""
    dest = repo / LIB_DIR / item.path
    if dest.is_file():
        if _sha_of(dest) != item.sha256:
            raise LibraryError(f"{dest} exists with other bytes; refusing to overwrite")
        return "present"
    src = source_of(repo, cat, cat.records[item.sha256])
    if src is None:
        raise LibraryError(f"{item.name}: no readable source for {item.sha256[:12]}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    h = hashlib.sha256()
    try:
        with tmp.open("wb") as out:
            opener = zipfile.ZipFile(src[0]).open(src[1]) if src[1] else src[0].open("rb")
            with opener as fh:
                while chunk := fh.read(1 << 20):
                    h.update(chunk)
                    out.write(chunk)
        if h.hexdigest() != item.sha256 or _sha_of(tmp) != item.sha256:
            raise LibraryError(f"{item.name}: copied bytes do not hash to {item.sha256[:12]}")
        tmp.replace(dest)
    except (OSError, MstarfwError, zipfile.BadZipFile, KeyError):
        tmp.unlink(missing_ok=True)
        raise
    return "copied"


def library_field(item: Item, copied: bool) -> dict[str, Any]:
    f = {"path": item.path, "filename": item.name, "monitor": item.monitor["id"], "scaler_vendor": item.monitor["scaler_vendor"],
         "soc": item.monitor["soc"], "role": item.role, "kind": item.kind, "copied": copied}
    if item.board:
        f["board"] = item.board
    return f


def apply(repo: Path, cat: Catalog, items: list[Item], skipped: list[tuple[str, str, str]], *, write: bool) -> dict[str, list[str]]:
    """Copy and re-hash each item (when `write`), then record `library` on the records. Originals are never touched."""
    done: dict[str, list[str]] = {"copied": [], "present": [], "missing-source": [], "no-copy": [], "planned": []}
    for it in items:
        rec = cat.records[it.sha256]
        if not write:
            done["planned" if it.status == "copy" else it.status].append(it.name)
            continue
        if it.status == "no-copy":
            done["no-copy"].append(it.name)
            continue
        if it.status == "missing-source":
            done["missing-source"].append(it.name)
            rec["library"] = {**library_field(it, bool((rec.get("library") or {}).get("copied"))), "note": "no readable source in this checkout"}
            continue
        done[copy_one(repo, cat, it)].append(it.name)
        rec["library"] = library_field(it, True)
    if write:
        for sha, _, why in skipped:
            cat.records[sha].pop("library", None)
            cat.records[sha]["library_skip"] = why
    return done
