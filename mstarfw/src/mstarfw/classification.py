"""Region classification (schema `mstarfw.protected-domains/2`) and the metadata-only image classifier.

A region has a CLASS (what it is, from the taxonomy below), a STATE (protected -> provisional -> general), the EVIDENCE behind
the class, and for provisional/general a RELEASE DECISION id. The default is protected: a region with no record is class U.

* `classification` record (inside every range of a v2 data file): `{class, state, evidence: [{kind, source, grade}],
  release_decision, notes, stop_rule}`. A record with no evidence can only be protected. Release (provisional or general) needs
  evidence and a decision id (`REL-<n>`, or a `BASE-<n>` record for what every tool may read). Demotion to protected needs neither.
* A v1 record (no `classification`) is migrated on load: state protected, evidence kind `legacy`, class from its role.
* `read_table` and `classify_image` use only metadata: the partition table (at most a few hundred bytes), the file size and the
  data records. They never read a partition payload, the boot area or a PM bank, and never call `pmdiscover`.

Nothing here touches a device. Offsets, ids, classes and states only; no byte value of a region is ever returned.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING

from mstarfw.core import containers, tablequirks
from mstarfw.core.errors import FormatError
from mstarfw.image.layout import MAX_TABLE_ENTRIES

if TYPE_CHECKING:
    from mstarfw.protected import FamilyData

CLASSES = {
    "P1": "hdcp-key-material", "P2": "secure-r2-firmware", "P3": "security-registers", "S1": "signature-trailer",
    "S2": "boot-descriptors", "S3": "boot-code", "G1": "application-code-data", "G2": "pm-code-non-key", "G3": "settings-tunables",
    "G4": "edid", "G5": "osd-fonts-tables", "G6": "peripheral-firmware", "U": "unknown",
}
STATES = ("protected", "provisional", "general")
EVIDENCE_KINDS = ("metadata", "consumer", "transfer", "structural", "document", "release", "legacy")
GRADES = ("[C]", "[I]", "[U]")
DECISION_ID = re.compile(r"REL-\d+|BASE-\d+")
OPS = ("R", "H", "D", "Dis", "E", "M")  # read, hash, diff, disassemble, emulate/load, modify
_RESTRICTED = {"R": "N", "H": "N", "D": "in-memory", "Dis": "N", "E": "withheld", "M": "N"}
_OPEN = {"R": "yes", "H": "yes", "D": "yes", "Dis": "yes", "E": "yes", "M": "gated"}
_BY_CLASS = {"P3": {**_RESTRICTED, "R": "N", "H": "n/a", "D": "n/a", "Dis": "n/a", "E": "stubbed"},
             "G5": {**_OPEN, "M": "free"}, "G6": {**_OPEN, "M": "N"}}
HEADER_ONLY = "header-only"
BASELINE_REL = "data/classification_baseline.json"
BASELINE_SCHEMA = "mstarfw.classification-baseline/1"
TABLE_PROBES = tuple(range(0x20080, 0x50081, 0x1000))  # file offsets probed for the table magic (8 bytes each), after the data-known ones


@dataclass(frozen=True)
class Evidence:
    kind: str
    source: str
    grade: str

    def as_dict(self) -> dict:
        return {"kind": self.kind, "source": self.source, "grade": self.grade}


@dataclass(frozen=True)
class Classification:
    klass: str
    state: str
    evidence: tuple[Evidence, ...] = ()
    release_decision: str | None = None
    notes: str = ""
    stop_rule: str = ""
    migrated: bool = False  # built on load from a v1 record

    @property
    def name(self) -> str:
        return CLASSES[self.klass]

    def as_dict(self) -> dict:
        d: dict = {"class": self.klass, "state": self.state, "evidence": [e.as_dict() for e in self.evidence], "release_decision": self.release_decision}
        if self.notes:
            d["notes"] = self.notes
        if self.stop_rule:
            d["stop_rule"] = self.stop_rule
        return d

    def ops(self) -> dict[str, str]:
        return effective_ops(self.klass, self.state)

    def readable(self) -> bool:
        """True when payload bytes may be read by a tool (class open and state general). Provisional is header/structure only: not payload."""
        return self.ops()["R"] == "yes"


def effective_ops(klass: str, state: str) -> dict[str, str]:
    """What the lifecycle state allows. protected (and class U) is fully restricted; provisional G6 is header/structure reads
    only; general follows the class."""
    if state == "protected" or klass == "U":
        return dict(_BY_CLASS["P3"] if klass == "P3" else _RESTRICTED)
    if klass in ("P1", "P2"):
        return dict(_RESTRICTED)
    if state == "provisional":
        return {**_RESTRICTED, "R": HEADER_ONLY, "M": "N"}
    return dict(_BY_CLASS.get(klass, _OPEN))


def parse_classification(d: dict, where: str, problems: list[str]) -> Classification | None:
    if d.get("class") not in CLASSES:
        problems.append(f"{where}: classification class {d.get('class')!r} is not in the taxonomy")
        return None
    if d.get("state") not in STATES:
        problems.append(f"{where}: classification state {d.get('state')!r} is not protected|provisional|general")
        return None
    ev: list[Evidence] = []
    for i, e in enumerate(d.get("evidence", [])):
        if e.get("kind") not in EVIDENCE_KINDS or e.get("grade") not in GRADES or not e.get("source"):
            problems.append(f"{where}: evidence[{i}] needs kind {EVIDENCE_KINDS}, grade [C]/[I]/[U] and source")
            continue
        ev.append(Evidence(e["kind"], e["source"], e["grade"]))
    dec = d.get("release_decision")
    if dec is not None and not DECISION_ID.fullmatch(dec):
        problems.append(f"{where}: release_decision {dec!r} is not REL-<n> (or BASE-<n>)")
    c = Classification(d["class"], d["state"], tuple(ev), dec, d.get("notes", ""), d.get("stop_rule", ""))
    problems += release_problems(c, where)
    return c


def release_problems(c: Classification, where: str) -> list[str]:
    """The lint rule: unknown means protected; general and provisional need evidence and a decision id; provisional needs its stop rule."""
    out = []
    if c.klass == "U" and c.state != "protected":
        out.append(f"{where}: class U (unknown) must be state protected, not {c.state}")
    if c.state in ("provisional", "general"):
        if not c.evidence:
            out.append(f"{where}: state {c.state} without evidence (only protected may have none)")
        if not c.release_decision:
            out.append(f"{where}: state {c.state} without a release decision id")
    if c.state == "provisional" and not c.stop_rule:
        out.append(f"{where}: provisional record without its stop rule")
    if c.state in ("provisional", "general") and c.klass in ("P1", "P2", "P3"):
        out.append(f"{where}: class {c.klass} is secret material and can never be {c.state}")
    return out


_ROLE_CLASS = {"key-container": "P1", "key-container-or-content": "U", "secure-r2-firmware": "P2", "pm-key-range": "P1", "unresolved-sealed": "U",
               "unresolved-image": "U", "hdcp-mailbox-bank": "P3", "secure-r2-release": "P3", "secure-r2-doorbell": "P3", "secure-r2-interrupt": "P3",
               "hdmi-dp-hdcp-engines": "P3"}


def migrate_v1(rng: dict, family_evidence: str = "") -> Classification:
    """The classification of a v1 record: state protected, class from its role (U when the role is unknown), one `legacy` evidence
    entry carrying the v1 tag. A v1 dangerous range is class G1/G3 but also protected: the catalogue gate still applies and
    nothing is released by migration."""
    tag = rng.get("tag", "[U]")
    if rng.get("domain") == "dangerous":
        klass = "G3" if rng.get("space") == "app-offset" else "G1"
    else:
        klass = _ROLE_CLASS.get(rng.get("role") or "", "G1" if rng.get("kind") == "image" and rng.get("space") == "ap-code" else "U")
    src = f"v1 record {rng.get('id', rng.get('role'))}: reason and tag as recorded" + (f"; family evidence: {family_evidence}" if family_evidence else "")
    ev = (Evidence("legacy", src, tag if tag in GRADES else "[U]"),)
    return Classification(klass, "protected", ev, None, "migrated from schema v1 on load", migrated=True)


# -- baseline (family-neutral) ----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Baseline:
    structural: dict[str, Classification]
    id_ranges: tuple[tuple[int, int, Classification], ...]  # (first, last) inclusive partition ids

    def for_id(self, ident: int) -> Classification | None:
        return next((c for lo, hi, c in self.id_ranges if lo <= ident <= hi), None)


def _load_baseline() -> Baseline:
    doc = json.loads(resources.files("mstarfw").joinpath(BASELINE_REL).read_text(encoding="utf-8"))
    if doc.get("schema") != BASELINE_SCHEMA:
        raise FormatError(f"classification baseline: schema must be {BASELINE_SCHEMA}")
    problems: list[str] = []
    structural = {r["id"]: parse_classification(r["classification"], f"baseline/{r['id']}", problems) for r in doc["structural"]}
    ranges = tuple((int(r["first"], 16), int(r["last"], 16), parse_classification(r["classification"], f"baseline/{r['first']}", problems)) for r in doc["partition_ids"])
    if problems:
        raise FormatError("classification baseline: " + "; ".join(problems))
    return Baseline(structural, ranges)  # type: ignore[arg-type]


_BASELINE: Baseline | None = None


def baseline() -> Baseline:
    global _BASELINE
    if _BASELINE is None:
        _BASELINE = _load_baseline()
    return _BASELINE


# -- metadata-only table reading --------------------------------------------------------------------------------

def _read(fh, start: int, length: int) -> bytes:
    fh.seek(start)
    return fh.read(length)


def table_candidates() -> list[int]:
    """File offsets at which `read_table` looks for the table magic: the offsets in the family data first, then TABLE_PROBES."""
    from mstarfw import protected

    known = sorted({im.table for d in protected.load_all() for im in d.images if im.table})
    return known + [p for p in TABLE_PROBES if p not in known]


@dataclass(frozen=True)
class TableRead:
    size: int
    table_at: int | None
    entries: tuple[containers.Entry, ...]  # the normal rows (placeholders and rows without a table length are in `quirks`)
    quirks: tuple[dict, ...] = ()  # `tablequirks.split_table_only` records: placeholder rows and rows whose length is not in the table

    @property
    def prefix(self) -> int | None:
        return None if self.table_at is None else self.table_at - containers.TABLE_OFFSET_IN_PREFIX


def read_table(path: Path) -> TableRead:
    """The partition table of an image file, reading only the 8-byte magic at the candidate offsets and the table itself.
    No other byte of the file is read (no boot area, no partition, no PM bank)."""
    p = Path(path)
    size = p.stat().st_size
    with open(p, "rb") as fh:  # noqa: PTH123 - the file-reading layer the spy test wraps
        for at in table_candidates():
            if at + 14 > size or _read(fh, at, len(containers.TABLE_MAGIC)) != containers.TABLE_MAGIC:
                continue
            head = _read(fh, at, 14)
            count = int.from_bytes(head[12:14], "big")
            if not 0 < count <= MAX_TABLE_ENTRIES or at + 14 + 11 * count > size:
                return TableRead(size, at, ())
            blob = _read(fh, at, 14 + 11 * count)
            normal, quirks = tablequirks.split_table_only(containers.partition_entries(blob, 0))
            return TableRead(size, at, tuple(e for _, e in normal), tuple(quirks))
    return TableRead(size, None, ())


# -- the classifier ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Region:
    id: str
    space: str
    start: int
    end: int | None  # None: to the end of the space
    cls: Classification
    basis: str  # record | id-rule | baseline | default | structure
    flags: int | None = None
    nested_in: str | None = None

    @property
    def klass(self) -> str:
        return self.cls.klass

    def as_dict(self) -> dict:
        d = {"id": self.id, "space": self.space, "start": self.start, "end": self.end, "class": self.cls.klass, "class_name": self.cls.name,
             "state": self.cls.state, "basis": self.basis, "ops": self.cls.ops(), "evidence_kinds": sorted({e.kind for e in self.cls.evidence}),
             "grades": sorted({e.grade for e in self.cls.evidence}), "release_decision": self.cls.release_decision}
        if self.flags is not None:
            d["flags"] = self.flags
        if self.nested_in:
            d["nested_in"] = self.nested_in
        if self.cls.notes:
            d["notes"] = self.cls.notes
        return d


def _id_rule_class(ident: int, why: str) -> Classification:
    """A partition id in the family-neutral rule with no record for this family: protected, class by id."""
    if ident == 0x010F:  # no record for this image: only probably input chip firmware, protected like any unknown partition
        ev = (Evidence("legacy", f"family-neutral partition-id rule ({why})", "[I]"),)
        return Classification("G6", "protected", ev, None, "probably input chip firmware (as on KTC, GP27U and Dough); not a listed image, so not opened")
    klass = "P2" if ident in (0x0107, 0x0109, 0x010A) else "P1" if ident in (0x0817, 0x0827, 0x0816, 0x0826) else "U"
    ev = (Evidence("legacy", f"family-neutral partition-id rule ({why})", "[I]"),)
    return Classification(klass, "protected", ev, None, "protected by the id rule; no per-family record")


_UNKNOWN = Classification("U", "protected", (), None, "no class record: unknown is protected")


def _structural_match(read: TableRead, only: FamilyData | None):
    """(family data, image entry) of the listed image whose table offset and every flash partition range (id, start, end) equal rows of
    this image's table: the same layout, whatever the file is called (a second dump of the same device). Table metadata only."""
    from mstarfw import protected

    have = {(f"{e.ident:04x}", e.address, e.address + e.length) for e in read.entries}
    for d in ([only] if only else protected.load_all()):
        for im in d.images:
            parts = [r for r in im.ranges if r.kind == "partition" and r.space == "flash" and r.start is not None and r.end is not None]
            if im.table == read.table_at and parts and all((r.id, r.start, r.end) in have for r in parts):
                return d, im
    return None, None


def classify_image(read: TableRead, name: str | None = None, family: str | None = None) -> tuple[str | None, list[Region]]:
    """Every region of an image from metadata only. Returns (family or None, regions)."""
    from mstarfw import protected

    fam = None
    entry = None
    if family:
        fam = protected.load(family)
    for d in protected.load_all():
        for im in d.images:
            if name and im.name == name:
                fam, entry = d, im
    if entry is None and read.table_at is not None and (hit := _structural_match(read, fam))[1] is not None:
        fam, entry = hit
    base = baseline()
    regions: list[Region] = []
    ids = protected.hdcp_partition_ids()
    recs = {}
    if entry is not None:
        recs = {(r.id, r.start): r for r in entry.ranges if r.kind == "partition"}
    if read.table_at is None:  # no table: raw or unknown layout; the image-level records say what applies
        if entry is not None:
            for r in entry.ranges:
                if r.kind == "image":
                    regions.append(Region(r.id, r.space, r.start or 0, r.end, r.classification or _UNKNOWN, "record"))
        else:
            regions.append(Region("whole-image", "flash", 0, read.size, _UNKNOWN, "default"))
        return (fam.family if fam else None), regions
    prefix = read.prefix or 0
    sorted_entries = sorted(read.entries, key=lambda e: e.address)
    first = sorted_entries[0].address if sorted_entries else read.size
    b = base.structural
    regions.append(Region("boot-area", "flash", 0, prefix, b["boot-area"], "structure"))
    regions.append(Region("aeon-head-and-table", "flash", prefix, prefix + containers.PREFIX_LENGTH, b["aeon-head-and-table"], "structure"))
    regions.append(Region("application-and-gap", "flash", prefix + containers.PREFIX_LENGTH, max(first, prefix + containers.PREFIX_LENGTH), b["application-and-gap"], "structure"))
    if entry is not None:
        for r in entry.ranges:
            if r.kind == "image" and r.space == "flash":
                regions.append(Region(r.id, "flash", r.start or 0, r.end, r.classification or _UNKNOWN, "record", nested_in="boot-area"))
    covered = max(first, prefix + containers.PREFIX_LENGTH)

    def class_of(ident: int, address: int) -> tuple[Classification, str]:
        rec = recs.get((f"{ident:04x}", address))
        if rec is not None and rec.classification is not None:
            return rec.classification, "record"
        if fam is not None and (pc := fam.partition_class(ident)) is not None:
            return pc, "record"
        if ident in ids:
            return _id_rule_class(ident, "listed in a family file"), "id-rule"
        if (bc := base.for_id(ident)) is not None:
            return bc, "baseline"
        return _UNKNOWN, "default"

    for e in sorted_entries:
        cls, basis = class_of(e.ident, e.address)
        if e.address > covered:
            regions.append(Region(f"gap-{covered:#x}", "flash", covered, e.address, _UNKNOWN, "default"))
        regions.append(Region(f"{e.ident:04x}", "flash", e.address, e.address + e.length, cls, basis, e.flags))
        covered = max(covered, e.address + e.length)
    # rows whose length is not in the table (tablequirks): extent unknown, reported from the start address to the end of the file and
    # never read to learn the length. Placeholder rows are not regions.
    unsized = sorted((q for q in read.quirks if q["kind"] == "length-not-in-table"), key=lambda q: q["table_address"])
    cut = unsized[0]["table_address"] if unsized and unsized[0]["table_address"] >= covered else read.size
    if read.size > covered and cut > covered:
        regions.append(Region(f"trailer-{covered:#x}", "flash", covered, min(cut, read.size), b["trailer-and-tail"], "structure"))
    for q in unsized:
        cls, _ = class_of(int(q["id"], 16), q["table_address"])
        regions.append(Region(q["id"], "flash", q["table_address"], None, cls, "table-quirk", q["flags"]))
    return (fam.family if fam else None), regions


def region_counts(regions: list[Region]) -> dict:
    out = {"regions": len(regions), "unknown": sum(1 for r in regions if r.klass == "U"),
           "by_state": {s: sum(1 for r in regions if r.cls.state == s) for s in STATES}}
    return out


def census(reads: list[tuple[str, TableRead]]) -> dict:
    """Flags and id census from tables only: per partition id, how many images, which flags, which sizes."""
    ids: dict[str, dict] = {}
    for _name, tr in reads:
        for e in tr.entries:
            row = ids.setdefault(f"{e.ident:04x}", {"images": 0, "flags": set(), "sizes": set()})
            row["images"] += 1
            row["flags"].add(e.flags)
            row["sizes"].add(e.length)
    return {k: {"images": v["images"], "flags": sorted(v["flags"]), "sizes": len(v["sizes"])} for k, v in sorted(ids.items())}


__all__ = ["CLASSES", "STATES", "Baseline", "Classification", "Evidence", "Region", "TableRead", "baseline", "census", "classify_image", "effective_ops",
           "migrate_v1", "parse_classification", "read_table", "region_counts", "release_problems", "table_candidates"]
