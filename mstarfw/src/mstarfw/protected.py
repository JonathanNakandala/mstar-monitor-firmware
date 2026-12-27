"""Protected domains: the HDCP boundary and the dangerous settings, as data and as a guard.

Data: `data/protected_domains/<family>.json` (schema `mstarfw.protected-domains/2`, offsets, lengths, ids and hashes only; v1 still loads).
Schema v2 (`classification.py`) adds a `classification` record to every range (class, state protected|provisional|general,
evidence) and a family-level `partition_classes` list; a v1 record is migrated on load to state protected.
The guard below is unchanged: a changed span in a range whose domain is hdcp is refused whatever the state (provisional is not a release).
Policy, one line each:

* `hdcp` ranges (key partitions 0817/0827, Secure R2 partitions 0109/010a/010f, the PM key ranges, the mailbox code and
  registers): a changed span that intersects one is refused with the range's reason, ALWAYS. There is no override.
  A class release (Samsung 0816/0826, LG 0827 are G5 general) is READ-SIDE only: it lets the read tools
  (rawstrings, strings, diff, disassemble, emulate) open the partition. It changes neither a range's `domain` nor the partition-id rule,
  so a patch, build or pin that touches such a range is still refused; modification needs a separate approval record.
  0817/0827 of the listed KTC M27P20P, GP27U and Dough images (and LG 28MQ780 0827) are released the same way,
  per image record (not per family), and the read tools additionally require the fingerprint of `image/osd_fingerprint.py`
  (table length and compressed flag, then the inflated container structure); the id rule and the hdcp domain are unchanged.
* `dangerous` ranges (backlight power, FALD drive, power sequencing, panel timing and interface): refused unless the caller
  names a catalogue row that covers every changed range AND an approval id (`OX8-...`) that validates against your
  settings catalogue (`private/settings_catalogue.tsv`, or `MSTARFW_CATALOGUE`; safe_to_patch YES, evidence [C], reason naming the approval id and a
  knowledge entry). No catalogue is shipped, so every dangerous change is refused until you write one.
* A range with `end: null` is protected from `start` to the end of its space until the extent is resolved.

Spaces: `flash` is an offset in the image file; `app-offset` is an offset in the inflated application and `ap-code` a run-time address in it (offset + APP_BASE 0x203800);
`riu` is a register index (not an image space: see `register_refusals`).

Hashes: `sha256_16` is filled only for ranges that are neither key material nor Secure R2 (the dangerous config ranges). For
every hdcp range it is null on purpose and the matrix test expects exactly that: those bytes are never hashed or stored.
The guard compares protected ranges of two images for equality in memory (the same compare `preflight` makes for the opaque
partitions); it never prints, hashes or stores their bytes and reports offsets and range ids only.

A base that is not listed by its sha256 takes the ranges of the listed images with its layout, or is refused
(`protected_layout.py`).

Nothing here touches a device.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from pathlib import Path

from mstarfw import classification as cls_mod
from mstarfw import protected_layout
from mstarfw.core.errors import FormatError, RefusedError

SCHEMA = "mstarfw.protected-domains/2"
SCHEMA_V1 = "mstarfw.protected-domains/1"
SCHEMAS = (SCHEMA_V1, SCHEMA)
REFUSAL_PREFIX = "refused:protected-domain"
DOMAINS = ("hdcp", "dangerous")
KINDS = ("image", "register", "partition")
SPACES = ("flash", "app-offset", "ap-code", "riu")
APP_SPACES = ("app-offset", "ap-code")
HEX33 = re.compile(r"[0-9a-fA-F]{33,}")
# Run-time address of inflated-application byte 0 for `ap-code` ranges. Fixed on purpose: the guard must not take it from the file it
# judges. No family that loads elsewhere (Dell S718QL) may have an `ap-code` range (tests/test_protected_domains.py): use `app-offset`.
APP_BASE = 0x203800
APPROVAL_ID = re.compile(r"OX8-[A-Za-z0-9_.-]+")
ENTRY_ID = re.compile(r"(?:KE|CAT)-[A-Za-z0-9_.-]+|[A-Z0-9]{3,5}-\d{3}")
HASH_KEYS = ("image_sha256", "sha256_16")
CATALOGUE_ENV = "MSTARFW_CATALOGUE"
CATALOGUE_REL = Path("private/settings_catalogue.tsv")
# Ranges whose bytes must never be hashed or read for any purpose but an equality compare: sha256_16 stays null.
SEALED_ROLES = ("secure-r2-firmware", "pm-key-range", "hdcp-key-partition")


def _hx(v: str | None) -> int | None:
    return None if v is None else int(v, 16)


@dataclass(frozen=True)
class Range:
    family: str
    image: str | None  # image name; None for a family-level entry
    domain: str
    kind: str
    space: str
    id: str
    start: int | None
    end: int | None
    reason: str
    tag: str = ""
    catalogue_row: str | None = None
    subdomain: str | None = None
    role: str | None = None
    sha256_16: str | None = None
    banks: tuple[int, ...] = ()
    classification: cls_mod.Classification | None = field(default=None, compare=False, hash=False)
    raw: dict = field(default_factory=dict, compare=False, hash=False, repr=False)

    @property
    def protected_from_start(self) -> bool:
        return self.end is None

    def span(self, size: int) -> tuple[int, int]:
        """[start, end) with an open end resolved to the size of the space."""
        return (self.start or 0), (size if self.end is None else self.end)

    def label(self) -> str:
        return f"{self.family}/{self.domain}{'/' + self.subdomain if self.subdomain else ''}/{self.id}"


@dataclass(frozen=True)
class ImageEntry:
    name: str
    sha256: str | None
    prefix: int
    table: int
    ranges: tuple[Range, ...]  # hdcp and dangerous image-specific ranges


@dataclass(frozen=True)
class FamilyData:
    family: str
    partition_ids: tuple[int, ...]
    rule_reason: str
    images: tuple[ImageEntry, ...]
    family_ranges: tuple[Range, ...]  # hdcp register and ap-code entries, dangerous family ranges
    unresolved: tuple[str, ...]
    raw: dict = field(default_factory=dict, compare=False, hash=False, repr=False)
    schema: str = SCHEMA
    partition_classes: tuple[tuple[int, cls_mod.Classification], ...] = field(default=(), compare=False, hash=False)
    partition_tables: tuple[tuple[int, frozenset[int]], ...] = ()  # (table offset, partition ids) of the listed files, to know another version by

    def partition_class(self, ident: int) -> cls_mod.Classification | None:
        """The family-level class record of a partition id (classification is per (family, id)), or None."""
        return next((c for i, c in self.partition_classes if i == ident), None)

    def image_by_sha(self, sha: str) -> ImageEntry | None:
        return next((i for i in self.images if i.sha256 == sha), None)


# -- loading --------------------------------------------------------------------------------------------------

def _walk_canary(node, path: str, problems: list[str]) -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            if k in HASH_KEYS:
                if v is not None and not re.fullmatch(r"[0-9a-f]{16}|[0-9a-f]{64}", v):
                    problems.append(f"{path}{k}: malformed hash")
                continue
            _walk_canary(v, f"{path}{k}.", problems)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _walk_canary(v, f"{path}{i}.", problems)
    elif isinstance(node, str) and HEX33.search(node):
        problems.append(f"{path}: a run of 33 or more hex characters outside a declared hash field")


def _range(family: str, image: str | None, d: dict, problems: list[str], schema: str = SCHEMA, fam_evidence: str = "") -> Range | None:
    where = f"{family}/{image or 'family'}/{d.get('id')}"
    for k in ("domain", "kind", "space", "tag", "reason"):
        if k not in d:
            problems.append(f"{where}: missing {k}")
            return None
    if d["domain"] not in DOMAINS or d["kind"] not in KINDS or d["space"] not in SPACES:
        problems.append(f"{where}: bad domain/kind/space {d['domain']}/{d['kind']}/{d['space']}")
        return None
    s, e = _hx(d.get("start")), _hx(d.get("end"))
    if s is None and e is not None:
        problems.append(f"{where}: end without start")
        return None
    if s is not None and e is not None and e <= s:
        problems.append(f"{where}: empty or inverted range")
        return None
    h = d.get("sha256_16")
    if h is not None and d["domain"] == "hdcp":
        problems.append(f"{where}: hdcp range with a hash; key and Secure R2 bytes are never hashed (sha256_16 must be null)")
    if h is not None and d.get("role") in SEALED_ROLES:
        problems.append(f"{where}: sealed role {d.get('role')} with a hash")
    banks = tuple(int(b, 16) for b in d.get("banks", []))
    if "classification" in d:
        cl = cls_mod.parse_classification(d["classification"], where, problems)
    elif schema == SCHEMA:
        problems.append(f"{where}: schema v2 range without a classification record")
        cl = None
    else:
        cl = cls_mod.migrate_v1(d, fam_evidence)  # a v1 record: state protected
    return Range(family, image, d["domain"], d["kind"], d["space"], str(d.get("id", d.get("role", ""))), s, e, d["reason"], d["tag"],
                 d.get("catalogue_row"), d.get("subdomain"), d.get("role"), h, banks, cl, d)


def parse(doc: dict, name: str = "protected-domains") -> FamilyData:
    """Validate one data document and return its typed form. Raises FormatError listing every problem."""
    problems: list[str] = []
    schema = doc.get("schema")
    if schema not in SCHEMAS:
        raise FormatError(f"{name}: schema must be one of {SCHEMAS!r}, got {schema!r}")
    fam = doc.get("family")
    if not isinstance(fam, str):
        raise FormatError(f"{name}: no family")
    _walk_canary(doc, f"{name}:", problems)
    rule = doc.get("partition_id_rule") or {}
    ids = tuple(int(i, 16) for i in rule.get("hdcp_ids", []))
    images = []
    fev = str(doc.get("evidence", ""))[:160]
    for im in doc.get("images", []):
        sha = im.get("image_sha256")
        if sha is not None and not re.fullmatch(r"[0-9a-f]{64}", sha):
            problems.append(f"{fam}/{im.get('name')}: image_sha256 malformed")
        rs = tuple(r for r in (_range(fam, im["name"], d, problems, schema, fev) for d in im.get("ranges", []) + im.get("dangerous", [])) if r)
        images.append(ImageEntry(im["name"], sha, int(im["prefix"], 16), int(im["table"], 16), rs))
    fr = tuple(r for r in (_range(fam, None, d, problems, schema, fev) for d in doc.get("family_ranges", []) + doc.get("dangerous_family_ranges", [])) if r)
    pcs = []
    for pc in doc.get("partition_classes", []):
        c = cls_mod.parse_classification(pc.get("classification", {}), f"{fam}/partition_classes/{pc.get('id')}", problems)
        if c is not None:
            pcs.append((int(pc["id"], 16), c))
    if problems:
        raise FormatError(f"{name}: " + "; ".join(problems))
    return FamilyData(fam, ids, str(rule.get("reason", "")), tuple(images), fr, tuple(doc.get("unresolved", [])), doc, schema, tuple(pcs),
                      tuple((int(t["table"], 16), frozenset(int(i, 16) for i in t["ids"].split())) for t in doc.get("partition_tables", [])))


def data_dir() -> Path:
    return Path(str(resources.files("mstarfw").joinpath("data/protected_domains")))


def family_names() -> tuple[str, ...]:
    return tuple(sorted(p.stem for p in data_dir().glob("*.json")))


@lru_cache(maxsize=None)
def load(family: str) -> FamilyData:
    path = data_dir() / f"{family}.json"
    if not path.exists():
        raise FormatError(f"no protected-domains data for family {family!r} (known: {', '.join(family_names())})")
    return parse(json.loads(path.read_text(encoding="utf-8")), path.name)


def load_all() -> tuple[FamilyData, ...]:
    return tuple(load(f) for f in family_names())


def hdcp_partition_ids() -> frozenset[int]:
    """The family-neutral partition-id rule: the union over every family (a partition with one of these ids is protected wherever it sits)."""
    return frozenset(i for d in load_all() for i in d.partition_ids)


def find_image(sha256: str) -> tuple[FamilyData, ImageEntry] | None:
    for d in load_all():
        im = d.image_by_sha(sha256)
        if im is not None:
            return d, im
    return None


def hdcp(family: str, sha256: str | None = None) -> list[Range]:
    """The hdcp ranges for an image (by sha256 when listed, else only the family-level entries)."""
    d = load(family)
    im = d.image_by_sha(sha256) if sha256 else None
    return [r for r in (im.ranges if im else ()) if r.domain == "hdcp"] + [r for r in d.family_ranges if r.domain == "hdcp"]


def dangerous(family: str, sha256: str | None = None) -> list[Range]:
    d = load(family)
    im = d.image_by_sha(sha256) if sha256 else None
    return [r for r in (im.ranges if im else ()) if r.domain == "dangerous"] + [r for r in d.family_ranges if r.domain == "dangerous"]


def ranges_for_image(sha256: str) -> tuple[str | None, list[Range], str]:
    """(family, image-space ranges, basis). basis 'image' when the sha256 is listed; 'rule' (family None, no ranges) otherwise:
    then only the partition-id rule applies, because function offsets of another build mean nothing."""
    hit = find_image(sha256)
    if hit is None:
        return None, [], "rule"
    d, im = hit
    rs = [r for r in im.ranges + d.family_ranges if r.space in ("flash", "app-offset", "ap-code")]
    return d.family, rs, "image"


# -- registers ------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class RegisterRefusal:
    start: int  # riu register index, inclusive
    end: int  # exclusive
    reason: str
    family_tags: tuple[str, ...]  # families that list it
    unresolved: bool = False


def register_refusals() -> list[RegisterRefusal]:
    """Register ranges the live and emulator tools must refuse (DDC CC A7/A8 and `live_register_access`): the union over all
    families of the `register` entries. Unresolved blocks (no start/end, HDMI/DP HDCP engines) are refused as whole banks
    named in `banks` until they are mapped."""
    out: dict[tuple[int, int, bool], tuple[str, set[str]]] = {}
    for d in load_all():
        for r in d.family_ranges:
            if r.kind != "register" or r.domain != "hdcp":
                continue
            if r.start is not None and r.end is not None:
                key = (r.start, r.end, False)
                out.setdefault(key, (r.reason, set()))[1].add(d.family)
            else:
                for b in r.banks:
                    key = (b << 8, (b << 8) + 0x100, True)
                    out.setdefault(key, (r.reason, set()))[1].add(d.family)
    return [RegisterRefusal(s, e, rs, tuple(sorted(f)), u) for (s, e, u), (rs, f) in sorted(out.items())]


def register_refusal(riu_index: int) -> str | None:
    """Why this RIU register index must never be read or written live, or None."""
    for r in register_refusals():
        if r.start <= riu_index < r.end:
            return f"{REFUSAL_PREFIX} register {riu_index:#08x} in {r.start:#x}..{r.end - 1:#x}: {r.reason}"
    return None


# -- catalogue and approvals -----------------------------------------------------------------------------------

def catalogue_path() -> Path | None:
    env = os.environ.get(CATALOGUE_ENV)
    if env:
        return Path(env)
    for parent in Path(__file__).resolve().parents:
        cand = parent / CATALOGUE_REL
        if cand.is_file():
            return cand
    return None


def load_catalogue(path: Path | None = None) -> dict[str, dict]:
    p = path or catalogue_path()
    if p is None or not Path(p).is_file():
        return {}
    with Path(p).open(encoding="utf-8", newline="") as fh:
        return {r["row_id"]: r for r in csv.DictReader(fh, delimiter="\t")}


@dataclass(frozen=True)
class Approval:
    row: str  # catalogue row id covering the changed range(s)
    approval: str  # approval id, OX8-...

    @staticmethod
    def parse_all(raw) -> tuple[Approval, ...]:
        out = []
        for i, a in enumerate(raw or ()):
            if isinstance(a, Approval):
                out.append(a)
            elif isinstance(a, dict) and set(a) == {"row", "approval"} and all(isinstance(v, str) for v in a.values()):
                out.append(Approval(a["row"], a["approval"]))
            elif isinstance(a, (tuple, list)) and len(a) == 2 and all(isinstance(v, str) for v in a):
                out.append(Approval(a[0], a[1]))
            else:
                raise FormatError(f"approvals[{i}]: expected {{row, approval}}")
        return tuple(out)


def approval_problem(a: Approval, catalogue: dict[str, dict], family: str) -> str | None:
    """Why this approval is not valid against the catalogue, or None when it is."""
    if not APPROVAL_ID.fullmatch(a.approval):
        return f"approval {a.approval!r} is not an approval id (OX8-...)"
    row = catalogue.get(a.row)
    if row is None:
        return f"catalogue row {a.row} does not exist (or no catalogue was found)"
    if row.get("firmware") != family:
        return f"catalogue row {a.row} belongs to {row.get('firmware')}, not {family}"
    if row.get("safe_to_patch") != "YES":
        return f"catalogue row {a.row} has safe_to_patch {row.get('safe_to_patch')!r} (the default is NO)"
    if row.get("evidence") != "[C]":
        return f"catalogue row {a.row} has evidence {row.get('evidence')!r}; a YES needs [C]"
    reason = row.get("reason", "")
    if a.approval not in reason:
        return f"catalogue row {a.row}: reason does not name approval {a.approval}"
    if not ENTRY_ID.search(APPROVAL_ID.sub("", reason)):
        return f"catalogue row {a.row}: reason names no knowledge entry"
    return None


# -- the guard ------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Finding:
    domain: str
    range_id: str
    label: str
    space: str
    start: int
    end: int
    reason: str
    row: str | None
    problem: str = ""  # for dangerous: why it is not approved

    def text(self) -> str:
        where = f"{self.space} [{self.start:#x}, {self.end:#x})"
        tail = f" ({self.problem})" if self.problem else ""
        return f"{self.label} at {where}: {self.reason}{tail}"


@dataclass
class Verdict:
    basis: str = "image"  # image | rule
    family: str | None = None
    refused: list[Finding] = field(default_factory=list)  # hdcp: always
    unapproved: list[Finding] = field(default_factory=list)  # dangerous without a valid covering approval
    approved: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    unplaced: list[str] = field(default_factory=list)  # an unlisted base whose protected ranges cannot be located: always refused

    @property
    def ok(self) -> bool:
        return not self.refused and not self.unapproved and not self.unplaced

    def message(self) -> str:
        parts = [f"hdcp: {f.text()}. HDCP / content protection is never modified; there is no override" for f in self.refused]
        parts += [f"dangerous: {f.text()}" for f in self.unapproved]
        parts += [f"unplaced: {why}" for why in self.unplaced]
        return REFUSAL_PREFIX + " " + "; ".join(parts) if parts else "no protected domain changed"

    def ids(self) -> list[str]:
        return [f.label for f in self.refused + self.unapproved] + ["unplaced-base"] * bool(self.unplaced)


def _app_content(data: bytes) -> bytes:
    """The inflated application. Tolerant of a stream shorter than its slot (a pinned shrunk edit leaves spare bytes after it)."""
    from mstarfw.codecs import deflate
    from mstarfw.core import containers
    from mstarfw.image import layout as layout_mod

    lay = layout_mod.scan(data)
    if lay.desc is None or lay.prefix is None:
        raise RefusedError(f"{REFUSAL_PREFIX}: the application cannot be located, so its protected ranges cannot be compared")
    start, end = lay.prefix + containers.PREFIX_LENGTH, lay.desc[3]
    try:
        return deflate.inflate(data[start:end - 6])[0]
    except Exception as e:  # noqa: BLE001 - any inflate failure means the ranges cannot be compared: refuse
        raise RefusedError(f"{REFUSAL_PREFIX}: the application stream does not inflate ({type(e).__name__}), so its protected ranges cannot be compared") from None


def _app_stream_differs(base: bytes, target: bytes) -> bool:
    """True unless the application stream bytes are identical in both images (then the inflated application is too)."""
    from mstarfw.core import containers
    from mstarfw.image import layout as layout_mod

    la, lb = layout_mod.scan(base), layout_mod.scan(target)
    if la.desc is None or lb.desc is None or la.prefix is None or lb.prefix is None:
        return True
    a0, a1 = la.prefix + containers.PREFIX_LENGTH, la.desc[3]
    b0, b1 = lb.prefix + containers.PREFIX_LENGTH, lb.desc[3]
    return base[a0:a1] != target[b0:b1]


def _spans_hit(spans, lo: int, hi: int) -> bool:
    return any(s < hi and lo < e for s, e in spans)


def check_change(base: bytes, target: bytes | None, *, approvals=(), catalogue: dict[str, dict] | None = None,
                 app_spans: list[tuple[int, int]] | None = None) -> Verdict:
    """Compare `target` against `base` and report every protected range the change touches.

    `target=None` checks only `app_spans` (changed spans of the inflated application, known before any re-encode): a fast
    pre-check. With `target` given and `app_spans=None` the inflated applications are compared (the stream bytes are compared
    first, so an unchanged application is never inflated). Never prints or stores image bytes."""
    from mstarfw.image import layout as layout_mod

    sha = hashlib.sha256(base).hexdigest()
    family, rs, basis = ranges_for_image(sha)
    images: list[ImageEntry] | None = None  # the listed images with the layout of an unlisted base
    if basis == "rule":
        family, rs, images = protected_layout.match(base)
    v = Verdict(basis, family)
    asked = bool(app_spans) or (target is not None and target != base)
    if images is not None:
        v.notes.append("image not listed in the protected-domains data: the partition-id rule applies, with the ranges of "
                       f"{len(images)} listed image(s) of the same layout")
        if not images and asked:
            v.unplaced.append("the base image is not listed and has the layout of no listed image; where its protected ranges are is unknown")
    appr = Approval.parse_all(approvals)
    cat = load_catalogue() if catalogue is None else catalogue
    valid_rows: dict[str, Approval] = {}
    probs: dict[str, str] = {}
    for a in appr:
        p = approval_problem(a, cat, family or "")
        if p is None:
            valid_rows[a.row] = a
        else:
            probs[a.row] = p

    app_base = app_target = None
    changed_app: bool | None = None
    if images:  # an unlisted base: its application is only placed when it still holds the listed bytes at the hashed ranges
        edits = bool(app_spans) if app_spans is not None else target is not None and target != base and _app_stream_differs(base, target)
        if edits:
            try:
                listed = protected_layout.app_is_listed(_app_content(base), images)
            except RefusedError as e:
                listed = False
                v.notes.append(str(e))
            if not listed:
                v.unplaced.append("the application changes and the base is not listed; its application does not show the listed bytes "
                                  "at the hashed dangerous ranges, so where they are is unknown")

    if target is not None and app_spans is None and any(r.space in APP_SPACES for r in rs):
        changed_app = _app_stream_differs(base, target)
        if changed_app:
            try:
                app_base, app_target = _app_content(base), _app_content(target)
            except RefusedError as e:
                if images is None:
                    raise
                v.unplaced.append(str(e))  # keep going: the flash ranges and the id rule are still reported

    def changed(r: Range) -> tuple[bool, int, int]:
        """(changed, start, end) in the range's own addresses; `ap-code` is a run-time address, the inflated application starts at APP_BASE."""
        shift = APP_BASE if r.space == "ap-code" else 0
        if r.space == "flash":
            if target is None:
                return False, 0, 0
            lo, hi = r.span(max(len(base), len(target)))
            return base[lo:hi] != target[lo:hi], lo, hi
        s0 = max((r.start or 0) - shift, 0)
        if app_spans is not None:
            e0 = (r.end - shift) if r.end is not None else max([e for _, e in app_spans] + [s0 + 1])
            return _spans_hit(app_spans, s0, e0), s0 + shift, e0 + shift
        if app_base is None or app_target is None:
            return False, s0 + shift, (r.end or 0)
        size = max(len(app_base), len(app_target))
        e0 = (r.end - shift) if r.end is not None else size
        return app_base[s0:e0] != app_target[s0:e0], s0 + shift, e0 + shift

    for r in rs:
        if r.domain not in DOMAINS:
            continue
        hit, lo, hi = changed(r)
        if not hit:
            continue
        if r.domain == "hdcp":
            v.refused.append(Finding("hdcp", r.id, r.label(), r.space, lo, hi, r.reason, r.catalogue_row))
        elif r.catalogue_row in valid_rows:
            v.approved.append(Finding("dangerous", r.id, r.label(), r.space, lo, hi, r.reason, r.catalogue_row))
        else:
            why = probs.get(r.catalogue_row or "", "") or (f"no approval names catalogue row {r.catalogue_row}" if r.catalogue_row
                                                            else "the range has no catalogue row, so it can never be approved")
            v.unapproved.append(Finding("dangerous", r.id, r.label(), r.space, lo, hi, r.reason, r.catalogue_row, why))

    if target is not None:  # the family-neutral id rule, on both layouts (a partition that moved or appeared is a change too)
        ids = hdcp_partition_ids()
        la, lb = layout_mod.scan(base), layout_mod.scan(target)
        ea = {e.ident: e for e in la.entries if e.ident in ids}
        eb = {e.ident: e for e in lb.entries if e.ident in ids}
        for ident in sorted(set(ea) | set(eb)):
            a, b = ea.get(ident), eb.get(ident)
            if a is None or b is None or base[a.address:a.address + a.length] != target[b.address:b.address + b.length]:
                e = a or b
                lo, hi = e.address, e.address + e.length
                if any(f.space == "flash" and f.start < hi and lo < f.end for f in v.refused):
                    continue  # already reported through a listed range of this image
                rid = f"{ident:04x}"
                pc = next((d.partition_class(ident) for d in load_all() if d.family == family), None)
                what = ("partition id in the family-neutral HDCP rule: protected wherever it sits" if pc is None or pc.klass in ("P1", "P2", "U")
                        else f"partition id classified {pc.klass} {pc.state} for this family ({pc.release_decision}); modification stays refused until it has its own approval"
                        if pc.state == "general" else
                        f"partition id classified {pc.klass} {pc.state} for this family ({pc.release_decision}); modification stays refused until the state is general")
                v.refused.append(Finding("hdcp", rid, f"partition-id-rule/{rid}", "flash", lo, hi,
                                         what + ("; removed or added" if a is None or b is None else ""), None))
    return v


def enforce(base: bytes, target: bytes | None, *, approvals=(), catalogue: dict[str, dict] | None = None,
            app_spans: list[tuple[int, int]] | None = None) -> Verdict:
    """`check_change`, raising RefusedError (message starts with `refused:protected-domain`) unless the change is clean or approved."""
    v = check_change(base, target, approvals=approvals, catalogue=catalogue, app_spans=app_spans)
    if not v.ok:
        raise RefusedError(v.message())
    return v


def approvals_of(doc: dict) -> tuple[Approval, ...]:
    """The `approvals` field of a build manifest: [{row, approval}]."""
    return Approval.parse_all(doc.get("approvals", []))


__all__ = ["Approval", "FamilyData", "Finding", "ImageEntry", "Range", "RegisterRefusal", "Verdict", "approvals_of", "approval_problem",
           "check_change", "dangerous", "enforce", "find_image", "hdcp", "hdcp_partition_ids", "load", "load_all", "load_catalogue",
           "parse", "ranges_for_image", "register_refusal", "register_refusals"]
