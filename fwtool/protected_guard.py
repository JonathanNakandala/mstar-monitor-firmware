"""Second guard for `fwtool flash` : the diff between the chip image and the target image
is checked against the protected-domains data, independently of the build that made the target.

Standalone on purpose: it reads the data files of mstarfw by path (like `layout.py` reads the layout policy) and imports nothing
from mstarfw. The rules are the same as `mstarfw.protected`:

* a changed span that intersects an `hdcp` range (key partitions, Secure R2 partitions, PM key ranges, the partition-id rule)
  is refused, always; there is no flag, approval or config that changes that;
* a changed span that intersects a `dangerous` range is refused unless `approvals` names a valid catalogue row and
  approval id for it (default: no approvals, so every dangerous change is refused);
* an image that cannot be read as an MStar image is refused (fail closed).

A base that is not listed by its sha256 (patched by an earlier write, a later dump of the same chip, another version) takes the
ranges of every listed image with its layout: same partition table offset and the listed partitions at the same places. With no
such image, any change is refused. A change of the application is also refused unless the base application still holds, at
every hashed dangerous range of one of those images, the bytes that were listed; otherwise the offsets prove nothing about it.

Only offsets, ranges ids and reasons are returned; bytes of protected ranges are compared for equality and never copied, printed
or hashed. Nothing here opens a device.

Use: `protected_guard.check(base, wanted, app_content=...)` returns a
list of refusal strings, empty when the change is clean.
"""

import csv
import hashlib
import json
import re
import struct
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "mstarfw" / "src" / "mstarfw" / "data" / "protected_domains"
CATALOGUE: Path | None = None  # no approvals are published, so every change of a dangerous range is refused
SCHEMA = "mstarfw.protected-domains/1"
SCHEMAS = (SCHEMA, "mstarfw.protected-domains/2")  # v2 adds classification records the guard does not need
PREFIX = "refused:protected-domain"
TABLE_MAGIC = bytes.fromhex("54454c0958336900")
TABLE_OFFSET_IN_PREFIX = 0x2000
APP_START_IN_PREFIX = 0x3800
APP_BASE = 0x203800  # run-time address of inflated-application byte 0; fixed on purpose, see mstarfw/src/mstarfw/protected.py
APPROVAL = re.compile(r"OX8-[A-Za-z0-9_.-]+")
ENTRY = re.compile(r"(?:KE|CAT)-[A-Za-z0-9_.-]+|[A-Z0-9]{3,5}-\d{3}")


class GuardDataError(Exception):
    """The protected-domains data is missing or malformed: the guard is closed, not open."""


def load_data(directory: Path = DATA_DIR) -> list[dict]:
    files = sorted(directory.glob("*.json"))
    if not files:
        raise GuardDataError(f"no protected-domains data under {directory}")
    docs = []
    for f in files:
        doc = json.loads(f.read_text(encoding="utf-8"))
        if doc.get("schema") not in SCHEMAS:
            raise GuardDataError(f"{f.name}: schema {doc.get('schema')!r}")
        docs.append(doc)
    return docs


def load_catalogue(path: Path | None = CATALOGUE) -> dict[str, dict]:
    if path is None or not Path(path).is_file():
        return {}
    with Path(path).open(encoding="utf-8", newline="") as fh:
        return {r["row_id"]: r for r in csv.DictReader(fh, delimiter="\t")}


def _hx(v):
    return None if v is None else int(v, 16)


def partition_entries(image: bytes) -> list[tuple[int, int, int]]:
    """(id, address, length) of the partition table; raises ValueError when the table is not there."""
    at = image.find(TABLE_MAGIC, 0, 0x80000)
    if at < 0 or at + 14 > len(image):
        raise ValueError("partition table magic not found")
    (count,) = struct.unpack_from(">H", image, at + 12)
    if at + 14 + 11 * count > len(image):
        raise ValueError("partition table runs off the image")
    out = []
    for i in range(count):
        pid, address, length, _flags = struct.unpack_from(">HIIB", image, at + 14 + 11 * i)
        out.append((pid, address, length))
    return out


def approval_problem(row_id: str, approval: str, catalogue: dict[str, dict], firmware: str) -> str | None:
    if not APPROVAL.fullmatch(approval):
        return f"approval {approval!r} is not an approval id (OX8-...)"
    row = catalogue.get(row_id)
    if row is None:
        return f"catalogue row {row_id} does not exist"
    if row.get("firmware") != firmware:
        return f"catalogue row {row_id} belongs to {row.get('firmware')}, not {firmware}"
    if row.get("safe_to_patch") != "YES" or row.get("evidence") != "[C]":
        return f"catalogue row {row_id} is not a [C] row with safe_to_patch YES (the default is NO)"
    reason = row.get("reason", "")
    if approval not in reason or not ENTRY.search(APPROVAL.sub("", reason)):
        return f"catalogue row {row_id}: reason must name the approval id and a knowledge entry"
    return None


def _image_ranges(doc: dict, im: dict) -> list[dict]:
    rs = list(im.get("ranges", [])) + list(im.get("dangerous", [])) + list(doc.get("family_ranges", [])) \
        + list(doc.get("dangerous_family_ranges", []))
    return [r for r in rs if r.get("space") in ("flash", "app-offset", "ap-code")]


def _same_layout(image: bytes, entries: list[tuple[int, int, int]], im: dict) -> bool:
    """The partition table is where the listed image has it, and every listed partition is where it was."""
    listed = [(int(r["id"], 16), _hx(r["start"]), _hx(r["end"]) - _hx(r["start"]))
              for r in im.get("ranges", []) if r.get("kind") == "partition"]
    at = image.find(TABLE_MAGIC, 0, 0x80000)
    return bool(listed) and at == _hx(im.get("table")) and set(listed) <= set(entries)


def _ranges_for(image: bytes, entries: list[tuple[int, int, int]],
                docs: list[dict]) -> tuple[str | None, list[dict], list[dict] | None]:
    """(family, ranges, candidates). A listed sha256 gives its own ranges and candidates None. Otherwise the ranges of every
    listed image with the same layout, and those images; family is None unless they agree on one (no approval can then hold)."""
    image_sha = hashlib.sha256(image).hexdigest()
    for doc in docs:
        for im in doc.get("images", []):
            if im.get("image_sha256") == image_sha:
                return doc["family"], _image_ranges(doc, im), None
    matches = [(doc, im) for doc in docs for im in doc.get("images", []) if _same_layout(image, entries, im)]
    ranges: list[dict] = []
    for doc, im in matches:
        ranges += [r for r in _image_ranges(doc, im) if r not in ranges]
    families = {doc["family"] for doc, _ in matches}
    return families.pop() if len(families) == 1 else None, ranges, [im for _, im in matches]


def _app_is_listed(app: bytes, candidates: list[dict]) -> bool:
    """True when one candidate has hashed dangerous ranges and `app` holds the listed bytes at all of them."""
    for im in candidates:
        hashed = [r for r in im.get("dangerous", []) if r.get("space") == "app-offset" and r.get("sha256_16") and r.get("end")]
        if hashed and all(hashlib.sha256(app[_hx(r["start"]):_hx(r["end"])]).hexdigest()[:16] == r["sha256_16"]
                          for r in hashed):
            return True
    return False


def _app_region(image: bytes) -> tuple[int, int]:
    at = image.find(TABLE_MAGIC, 0, 0x80000)
    prefix = at - TABLE_OFFSET_IN_PREFIX
    first = min(a for _, a, _ in partition_entries(image))
    return prefix + APP_START_IN_PREFIX, first


def check(base: bytes, target: bytes, *, app_content=None, approvals=(), catalogue: dict[str, dict] | None = None,
          docs: list[dict] | None = None) -> list[str]:
    """Refusal strings for the change base -> target (empty when clean). `app_content(image) -> bytes` returns the inflated
    application (fwtool.firmware.app_stream(image).data); without it a changed application stream cannot be compared, and a
    dangerous application range is then treated as changed (fail closed). `approvals` is a list of (row id, approval id)."""
    docs = load_data() if docs is None else docs
    cat = load_catalogue() if catalogue is None else catalogue
    problems: list[str] = []
    try:
        eb, et = partition_entries(base), partition_entries(target)
        app_b, app_e = _app_region(base)
        app_tb, app_te = _app_region(target)
    except ValueError as e:
        return [f"{PREFIX}: an image is not readable as an MStar image ({e}); nothing can be proven about its protected ranges"]
    family, rs, candidates = _ranges_for(base, eb, docs)
    if candidates == [] and base != target:
        problems.append(f"{PREFIX}: the base image is not listed and has the layout of no listed image; "
                        "where its protected ranges are is unknown")
    valid: dict[str, str] = {}
    bad: dict[str, str] = {}
    for row, ap in approvals:
        why = approval_problem(row, ap, cat, family or "")
        if why:
            bad[row] = why
        else:
            valid[row] = ap
    app_changed = base[app_b:app_e] != target[app_tb:app_te]
    app = None
    if app_changed and app_content is not None and any(r["space"] in ("app-offset", "ap-code") for r in rs):
        try:
            app = (app_content(base), app_content(target))
        except Exception as e:  # an unreadable application is refused, whatever the reader raised
            problems.append(f"{PREFIX}: the application of an image cannot be read ({type(e).__name__})")
    if app_changed and candidates and (app is None or not _app_is_listed(app[0], candidates)):
        problems.append(f"{PREFIX}: the application changes and the base is not listed; its application does not show the "
                        "listed bytes at the hashed dangerous ranges, so where they are is unknown")
    for r in rs:
        if r["space"] == "flash":
            lo = _hx(r["start"])
            hi = _hx(r["end"]) if r.get("end") is not None else max(len(base), len(target))
            changed = base[lo:hi] != target[lo:hi]
        else:
            shift = APP_BASE if r["space"] == "ap-code" else 0
            lo = max(_hx(r["start"]) - shift, 0)
            if not app_changed:
                continue
            if app is None:
                changed, hi = True, lo + 1
            else:
                hi = _hx(r["end"]) - shift if r.get("end") is not None else max(len(app[0]), len(app[1]))
                changed = app[0][lo:hi] != app[1][lo:hi]
            lo, hi = lo + shift, hi + shift
        if not changed:
            continue
        where = f"{r['space']} [{lo:#x}, {hi:#x})"
        name = f"{r['domain']}/{r.get('subdomain') or r.get('id')}/{r.get('id')}"
        if r["domain"] == "hdcp":
            problems.append(f"{PREFIX} hdcp {name} at {where}: {r['reason']}; HDCP is never modified and nothing overrides this")
        elif r.get("catalogue_row") in valid:
            continue
        else:
            row = r.get("catalogue_row")
            why = bad.get(row or "") or (f"no approval names catalogue row {row}" if row else "the range has no catalogue row")
            problems.append(f"{PREFIX} dangerous {name} at {where}: {why}")
    ids = {int(i, 16) for d in docs for i in d.get("partition_id_rule", {}).get("hdcp_ids", [])}
    ba = {p: (a, n) for p, a, n in eb if p in ids}
    ta = {p: (a, n) for p, a, n in et if p in ids}
    for pid in sorted(set(ba) | set(ta)):
        a, b = ba.get(pid), ta.get(pid)
        if a is None or b is None or base[a[0]:a[0] + a[1]] != target[b[0]:b[0] + b[1]]:
            e = a or b
            if not any(f"flash [{e[0]:#x}," in p for p in problems):
                problems.append(f"{PREFIX} hdcp partition-id-rule/{pid:04x} at flash [{e[0]:#x}, {e[0] + e[1]:#x}): protected partition id changed, moved, added or removed")
    return problems
