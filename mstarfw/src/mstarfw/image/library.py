"""The firmware library: a catalogue of every firmware dump, update package and installer, keyed by SHA-256.

Read only with respect to the firmware: files are hashed and identified, never changed, moved or executed. The only
file this module writes is the catalogue (`firmware-library/catalog.json`) and, on request, the Markdown rendering of it.

Identity of an image is its full SHA-256 (the key), plus SHA-1 and MD5 (to cross-reference other databases) and the size.
A container (installer, ZIP) lists its children by SHA-256 and each child names its parent: the chain of custody.
Content-derived facts come from the existing tooling (`image.identify`, `image.facts`, `image.lint`, `core.containers`).

The catalogue never holds firmware content: partition ids and sizes, offsets, and for protected partitions (Secure R2
0109, key partitions 0817/0827, the PM key blob) only `hash_status: "withheld-by-policy"`: no digest of their bytes is ever
computed or stored, and `check_catalog` fails if one appears.

Schema `mstarfw.library/2`. Migration from /1 (done in memory on load, written as /2 on the next save): locations lose `library_path` and
`move` (the planned in-place move was replaced by copies); records gain `library` (path, monitor, role, kind, copied: where the organised copy
lives under firmware-library/<scaler-vendor>/<soc>/<monitor>/, see image/libtree.py) or `library_skip` (why a record is catalogue-only).
Both are kept across a re-scan.

A record with `published: true` came with the project: it describes a maker's file that need not be on this computer, so its `locations` may be
empty. Scanning your own copy adds a location and what the contents say; the name, maker, version and source of the record stay.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError, RefusedError
from mstarfw.image import derive as derive_mod
from mstarfw.image import facts as facts_mod
from mstarfw.image import identify as ident_mod
from mstarfw.image import lint as lint_mod
from mstarfw.image import pmcore
from mstarfw.image import raw8051 as raw8051_mod

SCHEMA = "mstarfw.library/2"
SCHEMA_V1 = "mstarfw.library/1"
SOURCES_SCHEMA = "mstarfw.library-sources/1"
LIB_DIR = "firmware-library"
CATALOG_NAME = "catalog.json"
SOURCES_NAME = "sources.json"
MIN_PREFIX = 4
FLASH_16M = 16 << 20
DELL_TRAILER_BLOCK = 608  # the Dell updater's tail after the trailer CRC-32 (model, version, stamp, tag, signature): 0x260 bytes [I]
OPAQUE_FINGERPRINT = {0x0109, 0x0817, 0x0827}
HASH_WITHHELD = "withheld-by-policy"  # same convention as mstarfw/data/protected_domains/*.json
FIRMWARE_EXT = {".bin", ".dat", ".rom", ".hex", ".img"}
PACKAGE_EXT = {".zip", ".7z", ".exe", ".dmg", ".pkg", ".msi"}
KINDS = ("full-flash-dump", "update-package", "firmware-image", "vendor-package", "installer", "loader-module-group", "other")
PROVENANCE_KEYS = ("vendor", "source", "url", "obtained", "license", "note")
HEX_RE = re.compile(r"[0-9a-fA-F]{32,}")


class LibraryError(MstarfwError):
    """A catalogue problem (bad file, unknown or ambiguous hash prefix)."""


class NotInCatalog(LibraryError):
    """No record matches."""


# ---- hashing ---------------------------------------------------------------------------------------------------------


def hash_bytes(data: bytes) -> dict[str, Any]:
    return {"sha256": hashlib.sha256(data).hexdigest(), "sha1": hashlib.sha1(data).hexdigest(), "md5": hashlib.md5(data).hexdigest(),
            "size": len(data)}


def hash_file(path: Path) -> dict[str, Any]:
    """Streaming hashes of a file (it may be hundreds of MB)."""
    s256, s1, m5, n = hashlib.sha256(), hashlib.sha1(), hashlib.md5(), 0
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            s256.update(chunk)
            s1.update(chunk)
            m5.update(chunk)
            n += len(chunk)
    return {"sha256": s256.hexdigest(), "sha1": s1.hexdigest(), "md5": m5.hexdigest(), "size": n}


# ---- repository helpers ----------------------------------------------------------------------------------------------


def find_repo(start: Path | None = None) -> Path:
    """The repository root: the nearest folder (from `start` or the cwd upwards) holding firmware-library/, else this checkout."""
    p = (start or Path.cwd()).resolve()
    for d in [p, *p.parents]:
        if (d / LIB_DIR).is_dir():
            return d
    return Path(__file__).resolve().parents[4]


def rel(path: Path, repo: Path) -> str:
    """Repo-relative POSIX path (the catalogue never holds absolute paths); a path outside the repo stays as given."""
    try:
        return path.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _no_resolve_rel(path: Path, repo: Path) -> str:
    """Like `rel` but keeps a symlink as itself (the old path of a moved file is a symlink to the library)."""
    try:
        return (path.absolute().relative_to(repo.absolute())).as_posix()
    except ValueError:
        return rel(path, repo)


def mtime_date(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%d")


# ---- content identification ------------------------------------------------------------------------------------------


def parse_trailer(rest: bytes) -> dict[str, Any]:
    """The Dell update trailer after the CRC-32: model, version, build stamp, 16-bit tag, then a hex signature [C for Dell].

    Returns {} when `rest` does not have that shape. The signature itself is NOT returned, only its length.
    """
    toks = [t for t in re.split(rb"\x00+", rest[:DELL_TRAILER_BLOCK]) if t]
    if len(toks) < 4 or not re.fullmatch(rb"\d{4}-\d\d-\d\d \d\d:\d\d", toks[2]) or not re.fullmatch(rb"[0-9A-F]{4}", toks[3]):
        return {}
    out = {"model": toks[0].decode("latin-1"), "version": toks[1].decode("latin-1"), "stamp": toks[2].decode(), "tag": toks[3].decode()}
    if len(toks) > 4 and re.fullmatch(rb"[0-9A-Fa-f]{64,}", toks[4]):
        out["signature_hex_len"] = len(toks[4])
    return out


def signature_tail(rest: bytes, trailer: dict) -> dict[str, Any]:
    """Shape of whatever follows the trailer CRC-32: type and length only."""
    if trailer.get("signature_hex_len"):
        return {"type": "ecdsa-hex-ascii", "length": trailer["signature_hex_len"]}
    cut = rest.find(b"\xff" * 16)
    s = (rest[:cut] if cut >= 0 else rest).rstrip(b"\x00")
    if not s:
        return {"type": "none", "length": 0}
    printable = sum(32 <= b < 127 for b in s)
    if printable == len(s):
        return {"type": "ascii", "length": len(s)}
    k = next((i for i in range(len(s)) if all(32 <= b < 127 for b in s[i:])), len(s))
    if len(s) - k >= 32 and k >= 64:
        return {"type": "binary-then-ascii", "length": len(s), "binary": k, "ascii": len(s) - k}
    return {"type": "opaque-binary", "length": len(s)}


def name_tags(name: str) -> list[str]:
    return re.findall(r"(?:^|[_\-\s.])([0-9A-F]{4})(?=$|[_\-\s.])", Path(name).stem)


def _partition_summary(img: containers.Image) -> list[dict[str, Any]]:
    out = []
    for p in img.partitions.values():
        row: dict[str, Any] = {"id": f"{p.entry.ident:04x}", "size": p.entry.length}
        if p.entry.ident in OPAQUE_FINGERPRINT or p.opaque_reason:
            row["opaque"] = True
            if p.entry.ident in OPAQUE_FINGERPRINT:
                row["hash_status"] = HASH_WITHHELD  # the bytes are never hashed
        out.append(row)
    for q in img.quirks:  # tolerated table rows: a header-carried partition is listed with its real size, a placeholder is not a partition
        if q["kind"] == "header-length":
            out.append({"id": q["id"], "size": q["stream_length"] + 16, "table_quirk": "length from its 16-byte header"})
    return out


def _pm_key_regions(data: bytes) -> list[dict[str, Any]]:
    """The PM key blob(s): flash offset, length, hash_status. Never the bytes, never a digest of them."""
    pmcore.native()  # a bad MSTAR_PM_CORE is an error, not an empty list
    try:
        from mstarfw.image import pmcode

        out = []
        for b in pmcode.banks(data):
            for off, length, label in b.masks:
                out.append({"bank": b.index, "flash_offset": b.flash_start + off, "length": length, "label": label,
                            "hash_status": HASH_WITHHELD})
        return out
    except Exception:  # noqa: BLE001  (a discovery failure must never stop cataloguing)
        return []


def describe_mstar(data: bytes, name: str) -> dict[str, Any] | None:
    """Content-derived fields of an MStar image, or None when it is not one."""
    try:
        img = containers.parse_image(data)
    except MstarfwError:
        return None
    flash_dump = len(data) >= FLASH_16M or len(img.rest) > 1024 and len(data) >= 8 << 20
    trailer = parse_trailer(img.rest)
    tail = {"type": "none", "length": 0} if img.whole_file_crc else signature_tail(img.rest, trailer)  # a partition and a plain checksum
    try:
        f = facts_mod.gather(data, label="x")
    except MstarfwError:
        f = None
    rep = lint_mod.lint(data)
    levels = [x.level for x in rep.findings]
    span = img.trailer_at + 4 + DELL_TRAILER_BLOCK if trailer and flash_dump else len(data)
    s16 = sum(data[:span]) & 0xFFFF
    cands = name_tags(name)
    tag = None
    if trailer or cands:
        want = f"{s16:04X}"
        tag = {"value": trailer.get("tag"), "name_tag": next((c for c in cands if c == want), None), "sum16": want,
               "sum16_span": span, "matches_sum16": (trailer.get("tag") == want) if trailer.get("tag") else None}
    soc = f.soc if f else None
    version, vsrc = None, None
    if trailer.get("version"):
        version, vsrc = trailer["version"], "trailer"
    elif f and f.fw_version:
        version, vsrc = f.fw_version, "app-string"
    if not version and (m := re.search(rb"\b[A-Z]-[A-Z0-9]{8,14}-(\d{3,5}\.\d{1,3})\x00", img.app_content)):
        version, vsrc = m.group(1).decode(), "app-string"  # Samsung: M-T5534GCPA-1012.1 next to the PANEL TYPE string [C]
    build_date = None
    if trailer.get("stamp"):
        build_date = trailer["stamp"]
    elif f and f.factory_date:
        d = f.factory_date
        build_date = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    rec: dict[str, Any] = {
        "family": f"mstar-{soc.lower()}" if soc else "mstar",
        "kind": "full-flash-dump" if flash_dump else "update-package",
        "model": trailer.get("model") or (f.ddc_model if f else None),
        "version": version, "version_source": vsrc, "build_date": build_date,
        "trailer_tag": tag,
        "boot": {"soc": soc, "build_stamp": f.sdk_build if f else None},
        "panel": list(f.panel) if f else [],
        "sdk_tag": f.sda if f else None,
        "partitions": _partition_summary(img),
        "pm_key_regions": _pm_key_regions(data) if img.desc[1] == containers.LOAD_ADDRESS else [],  # PM discovery knows the Dell layout only
        "checks": {"parse": "ok", **{k: bool(v) for k, v in img.checks.items()},
                   "lint": {"fail": levels.count("FAIL"), "warn": levels.count("WARN")}},
        "signature_tail": tail,
        "flash_size": FLASH_16M if flash_dump else None,
        "app_inflated_size": len(img.app_content),
    }
    return rec


def describe_foreign(data: bytes) -> dict[str, Any]:
    fp = ident_mod.fingerprint_foreign(data)
    if not fp:
        return {"family": "unknown", "kind": "firmware-image", "checks": {"parse": "not-an-mstar-image"}}
    return {"family": fp["family"], "kind": "firmware-image", "model": fp.get("model"), "version": fp.get("version"),
            "version_source": "app-string" if fp.get("version") else None, "checks": {"parse": "fingerprint-only"}}


def describe_blob(data: bytes, name: str) -> dict[str, Any]:
    """Identify one non-container blob: MStar image, foreign fingerprint, PE/7z/other file by magic."""
    m = describe_mstar(data, name)
    if m is not None:
        return m
    if (raw := raw8051_mod.describe(data)) is not None:  # an older MStar 8051 scaler flash image: described, never parsed as an MStar container
        return {"family": "raw-8051", "kind": "firmware-image", "checks": {"parse": "raw-8051", "lint": {"fail": 0, "warn": 0}}, "raw8051": raw}
    ext = Path(name).suffix.lower()
    if data[:2] == b"MZ":
        return {"family": "windows-executable", "kind": "installer", "checks": {"parse": "not-parsed"}}
    if data[:6] == b"7z\xbc\xaf\x27\x1c":
        return {"family": "7z-archive", "kind": "vendor-package", "checks": {"parse": "not-parsed"}}
    if ext in FIRMWARE_EXT:
        return describe_foreign(data)
    return {"family": "unknown", "kind": "other", "checks": {"parse": "not-parsed"}}


# ---- sources (provenance rules) ---------------------------------------------------------------------------------------


@dataclass
class Rule:
    glob: str
    attrs: dict[str, Any]

    def match(self, path: str) -> bool:
        return fnmatch.fnmatchcase(path, self.glob)


def load_sources(repo: Path) -> dict[str, Any]:
    p = repo / LIB_DIR / SOURCES_NAME
    if not p.exists():
        return {"schema": SOURCES_SCHEMA, "roots": [str(LIB_DIR)], "rules": [], "excluded": [], "groups": []}
    doc = json.loads(p.read_text(encoding="utf-8"))
    if doc.get("schema") != SOURCES_SCHEMA:
        raise LibraryError(f"{p}: unexpected schema {doc.get('schema')!r}")
    return doc


def rule_for(path: str, sources: dict[str, Any]) -> dict[str, Any]:
    """Merged attributes of every matching rule; earlier rules win per key."""
    out: dict[str, Any] = {}
    for r in sources.get("rules", []):
        if fnmatch.fnmatchcase(path, r["glob"]):
            for k, v in r.items():
                if k != "glob":
                    out.setdefault(k, v)
    return out


# ---- the catalogue ----------------------------------------------------------------------------------------------------


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s).strip("-") or "unknown"


class Catalog:
    """`records` maps sha256 -> record. Serialisation is deterministic (sorted keys, sorted records, trailing newline)."""

    def __init__(self, records: dict[str, dict] | None = None, excluded: list[dict] | None = None, groups: list[dict] | None = None):
        self.records: dict[str, dict] = records or {}
        self.excluded: list[dict] = excluded or []

    @classmethod
    def load(cls, path: Path) -> "Catalog":
        if not path.exists():
            return cls()
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise LibraryError(f"{path}: not valid JSON ({e})") from e
        if doc.get("schema") not in (SCHEMA, SCHEMA_V1):
            raise LibraryError(f"{path}: unexpected schema {doc.get('schema')!r} (want {SCHEMA})")
        recs = {r["sha256"]: r for r in doc.get("images", [])}
        for r in recs.values():  # /1 -> /2: the planned library_path and move flag are gone
            for L in r.get("locations", []):
                L.pop("library_path", None)
                L.pop("move", None)
        return cls(recs, doc.get("excluded", []))

    def to_doc(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "images": [self.records[k] for k in sorted(self.records)],
                "excluded": sorted(self.excluded, key=lambda e: e["path"])}

    def dumps(self) -> str:
        return json.dumps(self.to_doc(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.dumps(), encoding="utf-8")

    # lookups
    def resolve(self, prefix: str) -> dict:
        """Record by SHA-256 prefix (like git: at least 4 hex characters, unique)."""
        p = prefix.strip().lower()
        if len(p) < MIN_PREFIX or not re.fullmatch(r"[0-9a-f]+", p):
            raise LibraryError(f"{prefix!r}: give at least {MIN_PREFIX} hex characters of a SHA-256")
        hits = [k for k in self.records if k.startswith(p)]
        if not hits:
            raise NotInCatalog(f"no image with SHA-256 starting {p}")
        if len(hits) > 1:
            raise LibraryError(f"{p} is ambiguous ({len(hits)} images): " + ", ".join(h[:12] for h in sorted(hits)))
        return self.records[hits[0]]

    def by_any_hash(self, h: dict[str, Any]) -> dict | None:
        r = self.records.get(h["sha256"])
        if r:
            return r
        for r in self.records.values():
            if r.get("sha1") == h["sha1"] and r.get("md5") == h["md5"] and r["size"] == h["size"]:
                return r
        return None

    def find(self, *, sha256: str | None = None, version: str | None = None, model: str | None = None, family: str | None = None,
             kind: str | None = None) -> list[dict]:
        def has(v, want):
            return want.lower() in str(v or "").lower()

        out = []
        for r in self.records.values():
            if sha256 and not r["sha256"].startswith(sha256.lower()):
                continue
            if version and not has(r.get("version"), version):
                continue
            if model and not any(has(m, model) for m in [r.get("model"), *r.get("models", [])]):
                continue
            if family and not has(r.get("family"), family):
                continue
            if kind and r.get("kind") != kind:
                continue
            out.append(r)
        return sorted(out, key=lambda r: (r.get("family") or "", r.get("model") or "", r.get("version") or "", r["sha256"]))

    def closest(self, probe: dict[str, Any]) -> list[tuple[int, dict, list[str]]]:
        """Records ranked by how much of (family, model, version, size, tag) they share with `probe` (score, record, why)."""
        ranked = []
        for r in self.records.values():
            score, why = 0, []
            if probe.get("family") and probe["family"] == r.get("family"):
                score += 2
                why.append("family")
            pm = {m for m in [probe.get("model"), *probe.get("models", [])] if m}
            rm = {m for m in [r.get("model"), *r.get("models", [])] if m}
            if pm & rm:
                score += 4
                why.append("model")
            if probe.get("version") and probe["version"] == r.get("version"):
                score += 4
                why.append("version")
            ptag = (probe.get("trailer_tag") or {}).get("sum16")
            rtag = (r.get("trailer_tag") or {}).get("sum16")
            if ptag and ptag == rtag:
                score += 1
                why.append("sum16")
            if probe.get("size") and probe["size"] == r.get("size"):
                score += 1
                why.append("size")
            if score:
                ranked.append((score, r, why))
        return sorted(ranked, key=lambda t: (-t[0], t[1]["sha256"]))


# ---- building records -------------------------------------------------------------------------------------------------


def _location(path: str, attrs: dict, *, member_of: str | None = None, member: str | None = None) -> dict[str, Any]:
    loc: dict[str, Any] = {"path": path}
    if member_of:
        loc.update({"member_of": member_of, "member": member})
    if attrs.get("keep_reason"):
        loc["keep_reason"] = attrs["keep_reason"]
    return loc


def build_record(data_hash: dict, name: str, content: dict, attrs: dict, *, loc: dict, acquired: str | None, prior: dict | None) -> dict:
    """One catalogue record from hashes, content-derived fields and curated attributes. `prior` keeps first-seen facts."""
    rec: dict[str, Any] = {**data_hash, "name": name, "kind": content.get("kind", "other"), "family": content.get("family", "unknown")}
    for k in ("model", "version", "version_source", "build_date", "trailer_tag", "boot", "panel", "sdk_tag", "partitions",
              "pm_key_regions", "checks", "signature_tail", "flash_size", "app_inflated_size", "members", "models", "installer", "raw8051"):
        if content.get(k) not in (None, [], {}):
            rec[k] = content[k]
    # curated attributes fill what the content does not say; the content wins for what it does say
    if attrs.get("kind") and rec["kind"] in ("other", "firmware-image", "installer", "vendor-package") and not content.get("partitions"):
        rec["kind"] = attrs["kind"]
    if attrs.get("family") and rec["family"] in ("unknown", "windows-executable", "7z-archive", "raw-8051"):
        rec["family"] = attrs["family"]
    for k in ("model", "models", "version"):
        if attrs.get(k) and k not in rec:
            rec[k] = attrs[k]
            if k == "version":
                rec["version_source"] = "catalogue-source"
    if attrs.get("vendor"):
        rec["vendor"] = attrs["vendor"]
    prov = {k: attrs[k] for k in PROVENANCE_KEYS if attrs.get(k)}
    prov.setdefault("license", "vendor firmware, not redistributable: payload is git-ignored, only this record is committed")
    kept = next((L.get("provenance", {}) for L in (prior or {}).get("locations", []) if L["path"] == loc["path"] and L.get("member") == loc.get("member")), {})
    if kept.get("acquired"):
        prov["acquired"], prov["acquired_basis"] = kept["acquired"], kept.get("acquired_basis", "file-mtime")
    elif attrs.get("acquired"):
        prov["acquired"], prov["acquired_basis"] = attrs["acquired"], "catalogue-source"
    elif acquired:
        prov["acquired"], prov["acquired_basis"] = acquired, "file-mtime"
    loc["provenance"] = prov
    if attrs.get("sensitive"):
        rec["sensitive"] = attrs["sensitive"]
    if attrs.get("notes"):
        rec["notes"] = list(attrs["notes"])
    rec["locations"] = [loc]
    if prior and prior.get("checks", {}).get("rebuild") and rec.get("checks") and "rebuild" not in rec["checks"]:
        rec["checks"]["rebuild"] = prior["checks"]["rebuild"]  # an earlier deep verify of the same bytes survives a plain re-scan
    return rec


def primary_location(rec: dict) -> dict | None:
    """The location shown for a record; None for a published record without a copy on this computer."""
    return next((x for x in rec["locations"] if x.get("primary")), rec["locations"][0] if rec["locations"] else None)


def _merge_location(rec: dict, loc: dict) -> None:
    key = (loc["path"], loc.get("member"))
    for i, ex in enumerate(rec["locations"]):
        if (ex["path"], ex.get("member")) == key:
            rec["locations"][i] = {**ex, **loc}
            return
    rec["locations"].append(loc)


def _finalise_locations(rec: dict) -> None:
    """Order the locations (primary first: the first file location that is not a ZIP member) and set the record name and provenance from it."""
    locs = rec["locations"]
    if not locs:  # published, and no copy on this computer
        return
    locs.sort(key=lambda L: (L.get("member_of") is not None, L["path"]))
    for L in locs:
        L["primary"] = False
    lead = next((L for L in locs if L.get("member_of") is None), locs[0])
    lead["primary"] = True
    if rec.get("published"):
        return
    if lead.get("member_of") is None:
        rec["name"] = Path(lead["path"]).name  # the name follows the primary file, so a re-scan order cannot change it
    rec["provenance"] = dict(lead.get("provenance", {}))


@dataclass
class ScanResult:
    added: list[str] = field(default_factory=list)  # sha256 of records created
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    duplicates: list[tuple[str, list[str]]] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)


def _wanted(path: Path) -> bool:
    return path.suffix.lower() in FIRMWARE_EXT | PACKAGE_EXT


def expand(paths: Iterable[Path]) -> list[Path]:
    out: list[Path] = []
    for p in paths:
        if p.is_dir() and not p.is_symlink():
            out += sorted(q for q in p.rglob("*") if q.is_file() and _wanted(q) and ".git" not in q.parts)
        elif p.exists():
            out.append(p)
        else:
            raise FileNotFoundError(f"{p}: no such file or folder")
    return out


def _deep_check(content: dict, data: bytes) -> None:
    """--deep: rebuild the image from its decoded streams and compare (slow: gzip re-encode search)."""
    if data and content.get("checks", {}).get("parse") == "ok":
        from mstarfw.image import extract as extract_mod

        try:
            content["checks"]["rebuild"] = "identical" if extract_mod.verify_image(data).identical else "differs"
        except MstarfwError as e:
            content["checks"]["rebuild"] = f"error: {e}"


_MANIFESTS: dict[str, dict[str, dict]] = {}


def manifest_attrs(repo: Path, attrs: dict, relp: str) -> dict[str, Any]:
    """Provenance of a file listed in a MANIFEST.csv (the Dough archive): models, version, source page and URL."""
    mf = attrs.get("manifest")
    if not mf:
        return {}
    import csv

    key = str(repo / mf)
    if key not in _MANIFESTS:
        rows: dict[str, dict] = {}
        if (repo / mf).exists():
            with (repo / mf).open(newline="", encoding="utf-8") as fh:
                rows = {r["local_path"]: r for r in csv.DictReader(fh)}
        _MANIFESTS[key] = rows
    base = attrs.get("manifest_base", "")
    row = _MANIFESTS[key].get(relp[len(base) + 1 :] if base and relp.startswith(base + "/") else relp)
    if not row:
        return {}
    note = f"{row['component']} {row['version']}; vendor checksum: {row['vendor_hash_match'] or 'n/a'}"
    return {"models": sorted(row["models"].split("|")), "version": row["version"], "url": row["source_url"],
            "source": f"{row['source_group']}: {row['source_page']}", "note": note}


def _ingest_one(cat: Catalog, repo: Path, sources: dict, path: Path, res: ScanResult, *, deep: bool, parent_hint: dict | None = None) -> str | None:
    relp = _no_resolve_rel(path, repo)
    attrs = rule_for(relp, sources)
    if attrs.get("skip"):
        res.skipped.append((relp, str(attrs["skip"])))
        return None
    if any(fnmatch.fnmatchcase(relp, e["path"] + "*") for e in sources.get("excluded", [])):
        res.skipped.append((relp, "excluded (personal data)"))
        return None
    h = hash_file(path)
    prior = cat.records.get(h["sha256"])
    size_cap = 256 << 20  # ZIP members above this are listed, not hashed
    read_cap = 64 << 20  # whole-file identification above this is skipped
    attrs = {**attrs, **manifest_attrs(repo, attrs, relp)}
    is_zip = path.suffix.lower() == ".zip" and not attrs.get("no_unpack") and zipfile.is_zipfile(path)
    children: list[str] = []
    members: list[dict] = []
    derived: dict | None = None
    if is_zip:
        content: dict[str, Any] = {"family": "zip-package", "kind": "vendor-package", "checks": {"parse": "zip"}}
        with zipfile.ZipFile(path) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            for info in sorted(infos, key=lambda i: i.filename):
                ext = Path(info.filename).suffix.lower()
                role = "firmware" if ext in FIRMWARE_EXT else ("installer" if ext in {".exe", ".msi"} else
                                                                  ("archive" if ext in {".7z", ".zip"} else "doc"))
                row: dict[str, Any] = {"name": info.filename, "size": info.file_size, "role": role}
                if role == "doc":
                    members.append(row)
                    continue
                if info.file_size > size_cap:
                    members.append(row)
                    continue
                if info.flag_bits & 0x1:  # password-protected member: listed, cannot be hashed from the ZIP
                    row["note"] = "encrypted; not hashed from the ZIP"
                    members.append(row)
                    continue
                blob = z.read(info)
                mh = hash_bytes(blob)
                row["sha256"] = mh["sha256"]
                members.append(row)
                mprior = cat.records.get(mh["sha256"])
                mcontent = describe_blob(blob, info.filename)
                if deep and not (mprior or {}).get("checks", {}).get("rebuild"):
                    _deep_check(mcontent, blob)
                mattrs = {k: attrs[k] for k in ("vendor", "source", "url", "obtained", "license", "note", "models", "version", "acquired")
                          if attrs.get(k)} if role == "firmware" else {k: attrs[k] for k in ("vendor", "source", "url", "obtained") if attrs.get(k)}
                for mr in attrs.get("member_rules", []):
                    if fnmatch.fnmatchcase(info.filename, mr["glob"]):
                        mattrs.update({k: v for k, v in mr.items() if k not in ("glob", "note")})
                        if mr.get("note"):
                            mattrs["note"] = mr["note"]
                loc = _location(relp, attrs, member_of=h["sha256"], member=info.filename)
                mrec = build_record(mh, Path(info.filename).name, mcontent, mattrs, loc=loc, acquired=None, prior=mprior)
                mrec["parent"] = h["sha256"]
                if mprior:
                    _absorb(cat, mprior, mrec, loc)
                    res.updated.append(mh["sha256"]) if mh["sha256"] not in res.updated else None
                else:
                    cat.records[mh["sha256"]] = mrec
                    res.added.append(mh["sha256"])
                _finalise_locations(cat.records[mh["sha256"]])
                children.append(mh["sha256"])
        content["members"] = members
    else:
        data = path.read_bytes() if h["size"] <= read_cap else b""
        content = describe_blob(data, path.name) if data else {"family": "unknown", "kind": "other", "checks": {"parse": "not-parsed"}}
        if deep and not (prior or {}).get("checks", {}).get("rebuild"):
            _deep_check(content, data)
        if attrs.get("derive"):  # static extraction of a named member (nothing executed); the written file is ingested below
            try:
                derived = derive_mod.run(path, attrs["derive"], repo)
                content.update(members=derived["members"], installer=derived["installer"])
            except derive_mod.DeriveError as e:
                res.errors.append((relp, f"derive: {e}"))
    loc = _location(relp, attrs)
    rec = build_record(h, path.name, content, attrs, loc=loc, acquired=mtime_date(path), prior=prior)
    if children:
        rec["children"] = sorted(set(children))
    if prior:
        before = json.dumps(prior, sort_keys=True)
        _absorb(cat, prior, rec, loc)
        if cat.records[h["sha256"]].get("children") is None and prior.get("children"):
            cat.records[h["sha256"]]["children"] = prior["children"]
        _finalise_locations(cat.records[h["sha256"]])
        if json.dumps(cat.records[h["sha256"]], sort_keys=True) != before:
            res.updated.append(h["sha256"])
        else:
            res.unchanged.append(h["sha256"])
    else:
        cat.records[h["sha256"]] = rec
        res.added.append(h["sha256"])
    _finalise_locations(cat.records[h["sha256"]])
    for c in children:  # children know their parent
        cat.records[c]["parent"] = h["sha256"]
    for f in (derived or {}).get("files", []):  # derived files are catalogued as their own records; a parent_path rule links them
        _ingest_one(cat, repo, sources, repo / f["path"], res, deep=deep)
    return h["sha256"]


def _absorb(cat: Catalog, prior: dict, fresh: dict, loc: dict) -> None:
    """Replace the content-derived part of `prior` by `fresh`, keep its locations and add `loc`."""
    locs = prior["locations"]
    if prior.get("published"):
        merged = {**fresh, **prior}
        cat.records[fresh["sha256"]] = merged
        _merge_location(merged, loc)
        return
    keep_parent = prior.get("parent") or fresh.get("parent")
    merged = {**fresh, "locations": locs}
    for k in ("library", "library_skip"):  # the organised copy survives a re-scan
        if prior.get(k):
            merged[k] = prior[k]
    if keep_parent:
        merged["parent"] = keep_parent
    if prior.get("children") and not fresh.get("children"):
        merged["children"] = prior["children"]
    cat.records[fresh["sha256"]] = merged
    _merge_location(merged, loc)


def link_parents(cat: Catalog, repo: Path, sources: dict) -> None:
    """Apply `parent_path` rules: a file extracted from another file names that file's record as its parent."""
    by_path = {L["path"]: r for r in cat.records.values() for L in r["locations"] if L.get("member_of") is None}
    for r in list(cat.records.values()):
        for L in r["locations"]:
            pp = rule_for(L["path"], sources).get("parent_path")
            if pp and pp in by_path and by_path[pp]["sha256"] != r["sha256"]:
                par = by_path[pp]
                r["parent"] = par["sha256"]
                par["children"] = sorted(set(par.get("children", [])) | {r["sha256"]})
                r.setdefault("notes", [])
                _finalise_locations(r)


def loader_group(cat: Catalog, repo: Path, sources: dict, res: ScanResult) -> None:
    """One entry for a whole family of tiny loader modules (group digest = SHA-256 of the sorted member hashes)."""
    for g in sources.get("groups", []):
        files = sorted(p for p in (repo / g["root"]).rglob(g["pattern"]) if p.is_file()) if (repo / g["root"]).exists() else []
        if not files:
            continue
        hs = sorted((hash_file(p)["sha256"], rel(p, repo), p.stat().st_size) for p in files)
        digest = hashlib.sha256("\n".join(h for h, _, _ in hs).encode()).hexdigest()
        distinct = sorted({h for h, _, _ in hs})
        rec = {"sha256": digest, "sha1": hashlib.sha1("\n".join(h for h, _, _ in hs).encode()).hexdigest(),
               "md5": hashlib.md5("\n".join(h for h, _, _ in hs).encode()).hexdigest(), "size": sum(s for _, _, s in hs),
               "name": g["name"], "kind": "loader-module-group", "family": "aeon-loader-module", "vendor": g.get("vendor", "project"),
               "group": {"files": len(hs), "distinct": len(distinct), "root": g["root"], "pattern": g["pattern"],
                         "digest_of": "sorted member SHA-256 values joined by newlines"},
               "provenance": {"obtained": g.get("obtained", "built-by-project"), "source": g.get("source", ""),
                              "license": "project build output; not vendor firmware", "note": g.get("note", "")},
               "locations": [{"path": g["root"], "primary": True,
                              "keep_reason": "group entry; modules stay where the build writes them"}]}
        rec["provenance"] = {k: v for k, v in rec["provenance"].items() if v}
        old = cat.records.get(digest)
        cat.records[digest] = rec
        (res.unchanged if old == rec else res.updated if old else res.added).append(digest)


def scan(cat: Catalog, repo: Path, paths: list[Path] | None, *, deep: bool = False) -> ScanResult:
    """Hash and identify `paths` (default: every root named in sources.json, else firmware-library/) into `cat`. Nothing on disk is changed."""
    sources = load_sources(repo)
    res = ScanResult()
    cat.excluded = [{"path": e["path"], "reason": e["reason"]} for e in sources.get("excluded", [])]
    default = not paths
    targets = [repo / r for r in sources.get("roots", [])] if default else list(paths or [])
    seen_hash: dict[str, list[str]] = {}
    for p in expand(targets):
        try:
            sha = _ingest_one(cat, repo, sources, p, res, deep=deep)
        except (OSError, MstarfwError, zipfile.BadZipFile) as e:
            res.errors.append((_no_resolve_rel(p, repo), str(e)))
            continue
        if sha:
            seen_hash.setdefault(sha, []).append(_no_resolve_rel(p, repo))
    if default:
        loader_group(cat, repo, sources, res)
    link_parents(cat, repo, sources)
    res.duplicates = sorted((s, sorted(ps)) for s, ps in seen_hash.items() if len(ps) > 1)
    for r in cat.records.values():
        _finalise_locations(r)
    return res


def add_file(cat: Catalog, repo: Path, path: Path, *, source: str, note: str | None, vendor: str | None = None, model: str | None = None,
             version: str | None = None, obtained: str = "vendor-package", url: str | None = None) -> str:
    """`library add`: catalogue one file with explicit provenance (a rule in sources.json is not needed)."""
    sources = load_sources(repo)
    relp = _no_resolve_rel(path, repo)
    explicit = {"source": source, "obtained": obtained}
    for k, v in (("note", note), ("vendor", vendor), ("model", model), ("version", version), ("url", url)):
        if v:
            explicit[k] = v
    sources = {**sources, "rules": [{"glob": relp, **explicit}, *sources.get("rules", [])]}
    res = ScanResult()
    sha = _ingest_one(cat, repo, sources, path, res, deep=False)
    if sha is None:
        raise RefusedError(f"{relp}: refused ({res.skipped[0][1] if res.skipped else 'excluded'})")
    link_parents(cat, repo, sources)
    return sha


# ---- verify ---------------------------------------------------------------------------------------------


@dataclass
class LocationCheck:
    sha256: str
    name: str
    path: str
    state: str  # ok | missing | changed | skipped
    where: str = ""  # which path was read: the recorded one or the library one
    detail: str = ""


def verify(cat: Catalog, repo: Path) -> list[LocationCheck]:
    """Re-hash every file location (at its recorded path, or at its library path if that is where it is now)."""
    out: list[LocationCheck] = []
    for sha in sorted(cat.records):
        r = cat.records[sha]
        for L in r["locations"]:
            if L.get("member_of"):
                cont = cat.records.get(L["member_of"])
                cp = next((repo / c["path"] for c in (cont or {}).get("locations", []) if not c.get("member_of") and (repo / c["path"]).exists()), None)
                if cp is None:
                    out.append(LocationCheck(sha, r["name"], f"{L['path']}::{L['member']}", "missing", "", "container file not found"))
                    continue
                try:
                    with zipfile.ZipFile(cp) as z:
                        got = hashlib.sha256(z.read(L["member"])).hexdigest()
                except (KeyError, zipfile.BadZipFile, OSError) as e:
                    out.append(LocationCheck(sha, r["name"], f"{L['path']}::{L['member']}", "missing", L["path"], str(e)))
                    continue
                out.append(LocationCheck(sha, r["name"], f"{L['path']}::{L['member']}", "ok" if got == sha else "changed",
                                         L["path"], "" if got == sha else f"now {got[:12]}"))
                continue
            if r["kind"] == "loader-module-group":
                out.append(LocationCheck(sha, r["name"], L["path"], "skipped", "", "group entry: use scan to refresh"))
                continue
            cands = [(L["path"], repo / L["path"])]
            if (r.get("library") or {}).get("path"):
                cands.append((f"{LIB_DIR}/{r['library']['path']}", repo / LIB_DIR / r["library"]["path"]))
            hit = next(((n, p) for n, p in cands if p.exists()), None)
            if hit is None:
                out.append(LocationCheck(sha, r["name"], L["path"], "missing", "", "neither the recorded nor the library path exists"))
                continue
            got = hash_file(hit[1])["sha256"]
            out.append(LocationCheck(sha, r["name"], L["path"], "ok" if got == sha else "changed", hit[0],
                                     "" if got == sha else f"now {got[:12]}"))
    return out


# ---- Markdown rendering -----------------------------------------------------------------------------------------------


def _cell(v: Any) -> str:
    return str(v if v not in (None, "") else "-").replace("|", "\\|").replace("\n", " ")


def render_markdown(cat: Catalog) -> str:
    recs = cat.find()
    fams: dict[str, int] = {}
    for r in recs:
        fams[r.get("family") or "unknown"] = fams.get(r.get("family") or "unknown", 0) + 1
    L = ["# Firmware library catalogue", "",
         "Generated from `catalog.json` by `mstarfw library scan --write --markdown`; do not edit. Identity is the full SHA-256 "
         "(shown as the first 12 characters; resolve any prefix of 4 or more with `mstarfw library show PREFIX`).", "",
         f"{len(recs)} records. Per family: " + ", ".join(f"{k} {v}" for k, v in sorted(fams.items())) + ".", ""]
    groups: dict[str, list[dict]] = {}
    for r in recs:
        groups.setdefault(r["kind"], []).append(r)
    for kind in KINDS:
        rs = groups.get(kind)
        if not rs:
            continue
        L += [f"## {kind} ({len(rs)})", "", "| sha256 | size | name | vendor | model | version | built | tag | parse | organised copy | original location |", "|---|---:|---|---|---|---|---|---|---|---|---|"]
        for r in rs:
            tag = r.get("trailer_tag") or {}
            tg = tag.get("value") or tag.get("name_tag") or "-"
            if tag and tag.get("matches_sum16") is False:
                tg += " (!)"
            loc = primary_location(r) or {"path": "-"}
            mem = f"{loc['path']}::{loc['member']}" if loc.get("member") else loc["path"]
            extra = f" +{len(r['locations']) - 1}" if len(r["locations"]) > 1 else ""
            L.append("| " + " | ".join([f"`{r['sha256'][:12]}`", str(r["size"]), _cell(r["name"]), _cell(r.get("vendor")),
                                        _cell(r.get("model") or ", ".join(r.get("models", []))), _cell(r.get("version")),
                                        _cell(r.get("build_date")), _cell(tg), _cell((r.get("checks") or {}).get("parse")),
                                        _cell((r.get("library") or {}).get("path")), _cell(mem + extra)]) + " |")
        L.append("")
    dups = [r for r in recs if len([x for x in r["locations"]]) > 1]
    if dups:
        L += ["## Same bytes in several places", "", "| sha256 | name | locations |", "|---|---|---|"]
        for r in dups:
            L.append(f"| `{r['sha256'][:12]}` | {_cell(r['name'])} | " + "<br>".join(_cell(x["path"] + (f"::{x['member']}" if x.get("member") else "")) for x in r["locations"]) + " |")
        L.append("")
    if cat.excluded:
        L += ["## Excluded", ""] + [f"- `{e['path']}`: {e['reason']}" for e in cat.excluded] + [""]
    return "\n".join(L)


# ---- catalogue hygiene (used by tests and `library verify --lint`) ------------------------------------------------------

HASH_KEYS = {"sha256", "sha1", "md5", "parent", "children", "member_of"}


def long_hex_outside_hash_fields(doc: Any, key: str = "") -> list[str]:
    """Every string holding a run of 32+ hex characters that is not a sha256/sha1/md5/parent/children field."""
    bad: list[str] = []
    if isinstance(doc, dict):
        for k, v in doc.items():
            bad += long_hex_outside_hash_fields(v, k)
    elif isinstance(doc, list):
        for v in doc:
            bad += long_hex_outside_hash_fields(v, key)
    elif isinstance(doc, str) and key not in HASH_KEYS and HEX_RE.search(doc):
        bad.append(f"{key}: {doc[:40]}")
    return bad


def check_catalog(cat: Catalog) -> list[str]:
    """Structural problems of a catalogue (empty list = fine)."""
    errs = []
    for sha, r in cat.records.items():
        if sha != r["sha256"] or not re.fullmatch(r"[0-9a-f]{64}", sha):
            errs.append(f"{sha}: key is not the record's sha256")
        for k in ("sha1", "md5", "size", "name", "kind", "family", "locations", "provenance"):
            if k not in r and r["kind"] != "loader-module-group":
                errs.append(f"{sha[:12]}: missing {k}")
        if r["kind"] not in KINDS:
            errs.append(f"{sha[:12]}: unknown kind {r['kind']}")
        if r.get("parent") and r["parent"] not in cat.records:
            errs.append(f"{sha[:12]}: parent {r['parent'][:12]} not in the catalogue")
        for c in r.get("children", []):
            if c not in cat.records:
                errs.append(f"{sha[:12]}: child {c[:12]} not in the catalogue")
        opaque_ids = {f"{i:04x}" for i in OPAQUE_FINGERPRINT}
        for p in r.get("partitions", []):
            if p.get("id") in opaque_ids:
                if "sha256_prefix16" in p:
                    errs.append(f"{sha[:12]}: partition {p['id']} carries a hash of protected bytes")
                if p.get("hash_status") != HASH_WITHHELD:
                    errs.append(f"{sha[:12]}: partition {p['id']} lacks hash_status {HASH_WITHHELD}")
        for pm in r.get("pm_key_regions", []):
            if "sha256_prefix16" in pm:
                errs.append(f"{sha[:12]}: pm_key_regions entry carries a hash of protected bytes")
            if pm.get("hash_status") != HASH_WITHHELD:
                errs.append(f"{sha[:12]}: pm_key_regions entry lacks hash_status {HASH_WITHHELD}")
    errs += long_hex_outside_hash_fields(cat.to_doc())
    return errs
