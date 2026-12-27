"""`rawstrings`, the printable strings of an image the user supplied, read ONLY from regions the classification allows.

Order of work (this is the safety property, not a filter on the output):

1. `build_plan` reads the partition table (metadata only, via `mstarfw.classification.read_table`) and computes the region list
   with `classification.classify_image`. A region is *allowed* only when its class is G* and its state is `general` (so never
   protected, provisional, unknown, P*, S*), it is not a partition of the id rule (0107, 0109, 010a, 0817, 0827; 0817/0827 only when the released fingerprint of `osd_fingerprint.py` matches), it lies
   after the boot prefix and head, and it does not intersect an `hdcp` flash range of the image or family data. The start-up
   area (boot code, standby program) is one more region where its key areas are recorded for this file or its layout, less
   those areas and every bank without a record (`image/bootareas.py`). Everything else
   is *skipped* and listed by name, offset and length only.
2. `scan_path` is handed only the allowed `(start, end)` spans and reads exactly those bytes with seek and read. It never reads
   the whole file, never hashes it, never calls `pmdiscover`, and computes no statistic over a skipped region.
3. An image with no protected-domain data (not listed, no listed layout, no `family=`) is read for exploration: the head, the
   application and every partition whose id is not protected or sealed. The boot area (boot code and the 8051 standby program,
   whose key area is only known for listed images), anything outside the partitions and the protected partitions are skipped.
   Without a partition table nothing is read.

Nothing here touches a device. The output holds firmware text: keep it in a git-ignored folder (the command enforces that).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from mstarfw import classification as cl
from mstarfw import protected
from mstarfw.image import osd_fingerprint as fp
from mstarfw.image import access, bootareas, inputchip, rawexplore
from mstarfw.codecs import deflate
from mstarfw.core import containers
from mstarfw.core.errors import RefusedError

SCHEMA = "mstarfw.rawstrings/1"
ENCODINGS = ("ascii", "utf8", "utf16le")
DEFAULT_MIN = {"ascii": 6, "utf8": 4, "utf16le": 4}
# Partition ids that are never scanned whatever any data file says (Secure R2 slots, key containers), EXCEPT a (family, id)
# released by an explicit class record: G* state general with a decision id on the range or family record (Samsung
# 0816/0826, LG 0827; 0817/0827 of the matching KTC, GP27U, Dough and LG images, fingerprint-gated by osd_fingerprint.py). Release is read-side only; the `hdcp` domain of such a range still refuses every patch, build and pin.
# 010F is NOT here: it is input chip firmware, governed by its class record and `image/inputchip.py` (opened on listed images only, less its closed blocks).
NEVER_IDS = frozenset({0x0107, 0x0109, 0x010A, 0x0816, 0x0817, 0x0826, 0x0827})
OFFSET_CAP = 8
MESSAGE_UNCLASSIFIED = "no partition table found, so nothing says which parts of this file may be read (`mstarfw identify` says what it is)"


@dataclass(frozen=True)
class Span:
    name: str
    start: int
    end: int
    kind: str  # partition | app | structure
    flags: int | None = None

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclass
class Plan:
    size: int
    family: str | None
    basis: str  # classified | family-declared | unclassified
    table_at: int | None
    allowed: list[Span] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ---- the allowed-range list (built FIRST) ----------------------------------------------------------------------


def _subtract(span: tuple[int, int], cuts: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out = [span]
    for a, b in sorted(cuts):
        nxt = []
        for s, e in out:
            if b <= s or a >= e:
                nxt.append((s, e))
                continue
            if s < a:
                nxt.append((s, a))
            if b < e:
                nxt.append((b, e))
        out = nxt
    return out


def _released(c: cl.Classification) -> bool:
    """An explicit release: class G*, state general, decision id REL-<n>. BASE records do not count."""
    return c.klass.startswith("G") and c.state == "general" and bool(c.release_decision) and c.release_decision.startswith("REL-")


def _hdcp_flash_cuts(family: str | None, name: str, size: int) -> list[tuple[int, int]]:
    """Every `hdcp` flash-space range of the matched image entry and of the family (file-offset spans)."""
    if family is None:
        return []
    d = protected.load(family)
    rs = [r for im in d.images if im.name == name for r in im.ranges] + list(d.family_ranges)
    return [r.span(size) for r in rs if r.domain == "hdcp" and r.space == "flash" and not (r.kind == "partition" and r.classification and _released(r.classification))]


def _menus(path: Path, tr: cl.TableRead, regs: list[cl.Region]) -> frozenset[int]:
    """0816/0826 of an unlisted file read with a family's records: open only where that family has them released and they do hold
    menu pictures or text. Nothing else of the file is read for this."""
    out, released = set(), {r.id for r in regs if not _refusal(r, False, tr.prefix is not None)}
    with open(path, "rb") as f:
        for e in tr.entries:
            if e.ident in access.MAYBE_MENU and f"{e.ident:04x}" in released and e.flags & containers.FLAG_COMPRESSED:
                f.seek(e.address)
                if access.is_menu(f.read(e.length)):
                    out.add(e.ident)
    return frozenset(out)


def build_plan(path: Path, *, family: str | None = None, sha256: str | None = None, allow_unclassified: bool = False,
               regions: list[str] | None = None) -> Plan:
    """The allowed and skipped regions of `path`, from metadata only. `regions` narrows the allowed list (region ids or `app`)."""
    path = Path(path)
    tr = cl.read_table(path)
    name = path.name
    if sha256 and (hit := protected.find_image(sha256)) is not None:
        name = hit[1].name
    if family is not None and family not in protected.family_names():
        raise RefusedError(f"unknown family {family!r} (known: {', '.join(protected.family_names())})")
    fam, regs = cl.classify_image(tr, name, family)
    plan = Plan(tr.size, fam, "classified" if fam and fam != family else "family-declared" if family else "unclassified", tr.table_at)
    explore = fam is None and tr.table_at is not None
    borrowed = family is not None and tr.table_at is not None and cl.classify_image(tr, name, None)[0] is None  # another family's releases prove nothing here
    if fam is None and not explore and not allow_unclassified:
        raise RefusedError(MESSAGE_UNCLASSIFIED)
    if explore:
        plan.notes.append(rawexplore.NOTE)
    cuts = rawexplore.closed_cuts(tr) if explore else _hdcp_flash_cuts(fam, name, tr.size) + (rawexplore.closed_cuts(tr, _menus(path, tr, regs)) if borrowed else [])
    floor = (tr.prefix or 0) + containers.PREFIX_LENGTH
    for r in regs:
        why = rawexplore.exploring(r) if explore else _refusal(r, fam is None, tr.prefix is not None)
        chip = r.id == "010f" and not explore and not why
        if chip and not inputchip.is_released(sha256):
            why = f"{inputchip.PROBABLY} (not a listed image): not opened"
        held = [(a, b) for a, b, _ in inputchip.closed_spans(sha256)] if chip and not why else []
        spans = [] if why else _subtract((r.start, r.end if r.end is not None else tr.size), cuts + held)
        plan.skipped += [{"region": r.id, "start": a, "length": b - a, "reason": inputchip.CLOSED_BLOCK} for a, b in held]
        spans = [(max(a, floor) if r.id != "aeon-head-and-table" else a, b) for a, b in spans]
        spans = [(a, b) for a, b in spans if b > a]
        if not why and not spans:
            why = rawexplore.CLOSED_WHY if explore else "inside an hdcp range or below the boot prefix"
        if why:
            plan.skipped.append({"region": r.id, "start": r.start, "length": (r.end if r.end is not None else tr.size) - r.start, "reason": why})
            continue
        for a, b in spans:
            kind = "structure" if r.id == "aeon-head-and-table" else "app" if r.id == "application-and-gap" else "partition"
            ident = r.id if kind == "partition" else {"structure": "head", "app": "app"}[kind]
            flags = r.flags
            if regions and ident not in regions:
                plan.skipped.append({"region": r.id, "start": a, "length": b - a, "reason": "not selected"})
                continue
            plan.allowed.append(Span(ident, a, b, kind, flags))
    if family is None:
        _open_boot(plan, tr, sha256, regions)
    if regions:
        missing = [x for x in regions if x not in {s.name for s in plan.allowed}]
        if missing:
            plan.notes.append(f"requested region(s) not readable for this image: {', '.join(missing)} (see skipped)")
    return plan


def _open_boot(plan: Plan, tr: cl.TableRead, sha256: str | None, regions: list[str] | None) -> None:
    """The start-up area without its closed places, where they are recorded; decided from the partition table alone."""
    if tr.prefix is None or not tr.entries:
        return
    held = bootareas.closed(tr.prefix, bootareas.ranges_of(sha256 or "", table=tr))
    if held[0].start == 0 and held[0].end >= tr.prefix:
        return
    plan.skipped = [s for s in plan.skipped if s["region"] != "boot-area"]
    plan.skipped += [{"region": "boot", "start": c.start, "length": c.end - c.start, "reason": c.what} for c in held]
    for a, b in _subtract((0, tr.prefix), [(c.start, c.end) for c in held]):
        if regions and "boot" not in regions:
            plan.skipped.append({"region": "boot", "start": a, "length": b - a, "reason": "not selected"})
        else:
            plan.allowed.append(Span("boot", a, b, "structure", None))


def _refusal(r: cl.Region, unclassified: bool, has_table: bool) -> str | None:
    """Why a region may not be read, or None. Unknown is protected: the default answer is a refusal."""
    if not has_table:
        return "no partition table: the whole image is one unknown region" if r.id == "whole-image" else f"{r.cls.klass} {r.cls.state}"
    if unclassified:
        return None if r.id == "aeon-head-and-table" else "unclassified image: structure only"
    if r.nested_in:
        return f"nested in {r.nested_in}"
    if r.space != "flash" or r.end is None:
        return "not a flash file range"
    ident = None
    try:
        ident = int(r.id, 16) if re.fullmatch(r"[0-9a-f]{4}", r.id) else None
    except ValueError:
        ident = None
    if ident is not None and ident in NEVER_IDS and not (r.basis == "record" and _released(r.cls)):
        return "partition-id rule (secure or key material)"
    if ident in fp.FINGERPRINT and r.end is not None and not fp.gate(ident, r.end - r.start, r.flags):
        return "released OSD resource fingerprint does not match (table length or flag): read refused"
    if r.cls.klass == "U":
        return "unknown (protected)"
    if not r.cls.klass.startswith("G"):
        return f"class {r.cls.klass} {r.cls.name}"
    if r.cls.state != "general":
        return f"class {r.cls.klass} state {r.cls.state}"
    if not r.cls.readable():
        return f"class {r.cls.klass} reads not allowed"
    return None


# ---- reading only the allowed spans ----------------------------------------------------------------------------


def read_spans(path: Path, spans: list[Span]) -> list[tuple[Span, bytes]]:
    """The bytes of the allowed spans, nothing else (seek and read per span)."""
    out = []
    with open(path, "rb") as fh:  # noqa: PTH123 - the file-reading layer the spy test wraps
        for s in spans:
            fh.seek(s.start)
            out.append((s, fh.read(s.length)))
    return out


def content_of(span: Span, raw: bytes) -> tuple[bytes, str]:
    """(bytes to scan, how). The application and compressed partitions are inflated in memory; anything that does not inflate is scanned as stored."""
    if span.kind == "app" or (span.kind == "partition" and (span.flags or 0) & 4):
        try:
            return deflate.inflate(raw)[0], "inflated"
        except Exception:  # noqa: BLE001 - not a DEFLATE stream: scan the stored bytes
            return raw, "stored"
    return raw, "stored"


_U8 = (rb"(?:[\x20-\x7e]|[\xc2-\xdf][\x80-\xbf]|\xe0[\xa0-\xbf][\x80-\xbf]|[\xe1-\xec\xee\xef][\x80-\xbf]{2}|\xed[\x80-\x9f][\x80-\xbf]"
       rb"|\xf0[\x90-\xbf][\x80-\xbf]{2}|[\xf1-\xf3][\x80-\xbf]{3}|\xf4[\x80-\x8f][\x80-\xbf]{2})")


def extract(data: bytes, enc: str, minlen: int) -> Iterator[tuple[int, str]]:
    """(offset, text) of every run of at least `minlen` characters in `data`."""
    if enc == "ascii":
        for m in re.finditer(rb"[\x20-\x7e\t]{%d,}" % minlen, data):
            yield m.start(), m.group().decode("ascii")
    elif enc == "utf8":
        for m in re.finditer(_U8 + rb"{%d,}" % minlen, data):
            text = m.group().decode("utf-8", "strict")
            if text.isascii() or any(0x80 <= ord(c) <= 0x9F for c in text):
                continue
            yield m.start(), text
    elif enc == "utf16le":
        for m in re.finditer(rb"(?:[\x20-\x7e]\x00){%d,}" % minlen, data):
            yield m.start(), m.group().decode("utf-16-le")
        for m in re.finditer(rb"(?:[\x00-\xff][\x4e-\x9f]){%d,}" % minlen, data):
            yield m.start(), m.group().decode("utf-16-le", "replace")
    else:
        raise ValueError(f"unknown encoding {enc!r}")


@dataclass(frozen=True)
class Hit:
    region: str
    offset: int
    enc: str
    text: str


def scan_path(path: Path, plan: Plan, encs: tuple[str, ...] = ("ascii",), minlen: int | None = None, grep: re.Pattern | None = None) -> list[Hit]:
    hits: list[Hit] = []
    for span, raw in read_spans(path, plan.allowed):
        data, _how = content_of(span, raw)
        if span.kind == "partition" and span.name in ("0817", "0827") and not fp.verify(int(span.name, 16), data):
            plan.skipped.append({"region": span.name, "start": span.start, "length": span.length, "reason": "released OSD resource structure check failed: not scanned"})
            continue
        for enc in encs:
            for off, text in extract(data, enc, minlen or DEFAULT_MIN[enc]):
                if grep is None or grep.search(text):
                    hits.append(Hit(span.name, off, enc, text))
    hits.sort(key=lambda h: (h.region, h.offset, h.enc))
    return hits


def dedup(hits: list[Hit]) -> list[dict]:
    """Fold identical strings: text, enc, count, first region and offset, offsets (capped), more."""
    seen: dict[str, dict] = {}
    for h in hits:
        e = seen.get(h.text)
        if e is None:
            e = seen[h.text] = {"text": h.text, "enc": h.enc, "count": 0, "region": h.region, "offset": h.offset, "offsets": [], "more": 0}
        e["count"] += 1
        if len(e["offsets"]) < OFFSET_CAP:
            e["offsets"].append({"region": h.region, "offset": h.offset})
        else:
            e["more"] += 1
    return list(seen.values())


def undeduped(hits: list[Hit]) -> list[dict]:
    return [{"text": h.text, "enc": h.enc, "count": 1, "region": h.region, "offset": h.offset, "offsets": [{"region": h.region, "offset": h.offset}], "more": 0} for h in hits]


# ---- diff and version walk -------------------------------------------------------------------------------------


def diff_sets(a: list[Hit], b: list[Hit], by_region: bool = False) -> dict:
    """Strings present in one image and absent in the other (each with its first region and offset)."""
    def key(h: Hit):
        return (h.region, h.text) if by_region else h.text

    first_a, first_b = {}, {}
    for h in a:
        first_a.setdefault(key(h), h)
    for h in b:
        first_b.setdefault(key(h), h)
    only_a = [first_a[k] for k in first_a if k not in first_b]
    only_b = [first_b[k] for k in first_b if k not in first_a]
    return {"only_in_a": only_a, "only_in_b": only_b, "common": len(first_a.keys() & first_b.keys())}


def version_key(v: str | None) -> tuple:
    return tuple((0, int(p)) if p.isdigit() else (1, p) for p in re.findall(r"\d+|[A-Za-z]+", v or ""))


def walk_versions(per_version: list[tuple[str, list[Hit]]]) -> list[dict]:
    """`per_version` is in version order. For each string: the first and last version it appears in and how many versions hold it."""
    seen: dict[str, dict] = {}
    for ver, hits in per_version:
        for t in {h.text for h in hits}:
            e = seen.setdefault(t, {"text": t, "first_version": ver, "last_version": ver, "versions": 0})
            e["last_version"] = ver
            e["versions"] += 1
    return sorted(seen.values(), key=lambda e: (version_key(e["first_version"]), e["text"]))


# ---- rendering -------------------------------------------------------------------------------------------------


def _esc(t: str) -> str:
    return t.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def render_strings(rows: list[dict], fmt: str, meta: dict) -> str:
    if fmt == "json":
        import json

        return json.dumps({"schema": SCHEMA, **meta, "strings": rows}, indent=1, ensure_ascii=False) + "\n"
    if fmt == "tsv":
        out = ["region\toffset\tenc\tcount\ttext"]
        out += [f"{r['region']}\t{r['offset']:#x}\t{r['enc']}\t{r['count']}\t{_esc(r['text'])}" for r in rows]
        return "\n".join(out) + "\n"
    if fmt == "text":
        return "".join(f"{r['region']}:{r['offset']:#x}  {'x%d  ' % r['count'] if r['count'] > 1 else ''}{_esc(r['text'])}\n" for r in rows)
    raise ValueError(f"unknown format {fmt!r}")
