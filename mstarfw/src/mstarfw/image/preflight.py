"""Preflight: a go/no-go verdict on an image before anything is flashed. Offline arithmetic on byte strings.

`run(data, reference)` returns one `Check` per row of `CHECKS`. Checks that compare against the original image
(`--reference`) are SKIPPED, not passed, when no reference is given. Evidence shown is offsets, lengths and short
hashes only; no partition bytes are ever decoded or printed, and opaque partitions (0109 Secure R2, 0817/0827 HDCP,
d000) are only compared as blobs. Signatures are never read as values, recomputed or changed.

Status: PASS, WARN, FAIL or SKIP. Only FAIL makes the command exit 1.
"""

from __future__ import annotations

import hashlib
import json
import struct
from dataclasses import dataclass

from mstarfw.codecs import deflate
from mstarfw.core import containers, trailer
from mstarfw.core.errors import FormatError, RefusedError
from mstarfw.core.io import sha256
from mstarfw import __version__, protected
from mstarfw.build import fields as fields_mod
from mstarfw.build import regions as build_regions
from mstarfw.image import fixcrc, flashplan, layout as layout_mod, sigfamily
from mstarfw.image.layout import FLASH_SIZE, SECTOR

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"

# id -> (title, what it protects against)
CHECKS: dict[str, tuple[str, str]] = {
    "partition-table": ("Partition table and layout", "A damaged or inconsistent table, descriptor, packing or trailer position: the loader or updater would misplace or reject partitions."),
    "partition-crc16": ("Partition CRC-16", "A compressed partition whose CRC-16 is wrong: the application can treat it as corrupt data [I]."),
    "partition-streams": ("Partition and application streams", "A stream that does not inflate, a wrong size field or a missing BE EF marker; the loader jumps into a bad application anyway [C]."),
    "trailer-crc32": ("Trailer CRC-32", "A stale CRC-32 over [0, trailer position). The loader ignores it [C]; the application may not [U]."),
    "boot-range": ("Boot-checked range", "The one boot-time check: CRC-32 over [prefix, application end) must match the descriptor, or the loader loops forever and the monitor does not boot [C]. With a reference the range must also be byte-identical."),
    "opaque-partitions": ("Secure R2 and opaque partitions", "Any change to 0109 (Secure R2), 0817/0827 (HDCP key material) or d000 versus the reference; they must be carried through byte-identical [C]."),
    "write-plan": ("Write plan: trailer and low sectors", "The USB flasher refuses the trailer sector (0x2c2000 on Dell) and everything below 0x30000; a plan touching them cannot be written over USB and needs an external programmer [C]."),
    "sizes": ("Sizes and partition budgets", "An image larger than the 16 MiB flash, or a partition or application larger than in the reference, which moves everything after it off the fixed flash map [C]."),
    "signature": ("Signature-looking trailer", "Any change to the string after the trailer CRC-32 (probably the Dell ECDSA signature [I]); it is never recomputed, so a change can only break it."),
}


PROTECTED = "protected-domain"
PROTECTED_INFO = ("Protected domains", "A change inside HDCP / key / Secure R2 ranges (never allowed, no override) or inside a dangerous domain (backlight power, "
                  "FALD drive, power sequencing, panel timing) without a catalogue row and approval id. Result: refused:protected-domain.")

WHOLE_FILE_INFO = ("CRC-32 of the whole file", "A stale CRC-32 in the last four bytes, in the files that have one (Dell UP3218K). A plain checksum; who checks it is unknown [U].")


def _info(cid: str) -> tuple[str, str]:
    return {PROTECTED: PROTECTED_INFO, trailer.WHOLE_FILE: WHOLE_FILE_INFO}.get(cid) or CHECKS[cid]


@dataclass(frozen=True)
class Check:
    id: str
    status: str
    detail: str
    evidence: str = "[C]"

    @property
    def title(self) -> str:
        return _info(self.id)[0]

    @property
    def protects(self) -> str:
        return _info(self.id)[1]

    def as_dict(self) -> dict:
        return {"id": self.id, "title": self.title, "status": self.status, "detail": self.detail, "evidence": self.evidence,
                "protects": self.protects}


def _short(b: bytes) -> str:
    return sha256(b)[:12]


def _table(data: bytes, lay: layout_mod.Layout) -> Check:
    bad = [n[2] for n in lay.notes if n[0] == layout_mod.FAIL]
    if bad or lay.desc is None or not lay.entries or lay.trailer_at is None:
        return Check("partition-table", FAIL, "; ".join(bad) or "no usable table, descriptor or entries")
    end = lay.desc[3]
    ordered = sorted(lay.entries, key=lambda e: e.address)
    problems = []
    if not lay.prefix + containers.PREFIX_LENGTH < end <= len(data):
        problems.append(f"descriptor end {end:#x} outside the image")
    for e in ordered:
        if e.address < end or e.address + e.length > len(data):
            problems.append(f"partition {e.ident:04x} at {e.address:#x} length {e.length} out of bounds")
    for a, b in zip(ordered, ordered[1:]):
        if a.address + a.length != b.address:
            problems.append(f"{a.ident:04x} and {b.ident:04x} not packed back to back")
            break
    last = ordered[-1]
    if lay.trailer_at != last.address + last.length:
        problems.append(f"trailer position {lay.trailer_at:#x} != end of last partition {last.address + last.length:#x}")
    if problems:
        return Check("partition-table", FAIL, "; ".join(problems))
    return Check("partition-table", PASS, f"{len(ordered)} partitions packed from {ordered[0].address:#x}, trailer at {lay.trailer_at:#x}")


def _fields(data: bytes):
    try:
        return fixcrc.inspect(data)
    except FormatError:
        return None


def _stale(fields, name: str) -> list:
    return [f for f in fields if f.name == name and not f.ok]


def _trailer(f: fixcrc.Field, reference: bytes | None, rlay: layout_mod.Layout | None) -> Check:
    if not f.used:
        if reference is not None and rlay is not None and not trailer.unused(reference, rlay.trailer_at):
            return Check("trailer-crc32", FAIL, f"the field at {f.offset:#x} holds zeros, the original has a checksum there")
        return Check("trailer-crc32", PASS, f"not used in this file: the field at {f.offset:#x} holds zeros")
    if not f.ok:
        return Check("trailer-crc32", FAIL, f"over [0, {f.offset:#x}): stored {f.stored:#010x}, computed {f.computed:#010x}")
    return Check("trailer-crc32", PASS, f"over [0, {f.offset:#x}) = {f.computed:#010x} matches")


def _streams(data: bytes, lay: layout_mod.Layout) -> Check:
    problems = []
    start, end = lay.prefix + containers.PREFIX_LENGTH, lay.desc[3]
    try:
        content, used = deflate.inflate(data[start:end - 6])
        if used != end - 6 - start or struct.unpack_from("<I", data, end - 6)[0] != len(content):
            problems.append("application: stream end or size field wrong")
    except Exception:  # noqa: BLE001 - any inflate failure is a finding
        problems.append("application: does not inflate")
    n = 0
    for e in sorted(lay.entries, key=lambda x: x.address):
        if not e.flags & containers.FLAG_COMPRESSED or e.ident in containers.OPAQUE_IDS:
            continue
        n += 1
        raw = data[e.address:e.address + e.length]
        try:
            content, used = deflate.inflate(raw)
        except Exception:  # noqa: BLE001
            problems.append(f"partition {e.ident:04x}: does not inflate")
            continue
        tail = raw[used:]
        if len(tail) < 8 or struct.unpack_from("<I", tail)[0] != len(content):
            problems.append(f"partition {e.ident:04x}: bad size field")
        elif tail[4:6] != b"\xbe\xef":
            problems.append(f"partition {e.ident:04x}: missing BE EF marker")
    if problems:
        return Check("partition-streams", FAIL, "; ".join(problems))
    return Check("partition-streams", PASS, f"application and {n} compressed partitions inflate; size fields and BE EF good")


def _blob_map(data: bytes, lay: layout_mod.Layout) -> dict[int, bytes]:
    return {e.ident: data[e.address:e.address + e.length] for e in lay.entries}


def _boot(data: bytes, lay: layout_mod.Layout, fields, ref: bytes | None, rlay) -> Check:
    f = next(x for x in fields if x.name == "boot-crc32")
    start, end = lay.desc[0], lay.desc[3]
    if not f.ok:
        return Check("boot-range", FAIL, f"CRC-32 over [{start:#x}, {end:#x}) is {f.computed:#010x} but the descriptor holds {f.stored:#010x}: the monitor would not boot")
    if ref is None or rlay is None or rlay.desc is None:
        return Check("boot-range", PASS, f"CRC-32 over [{start:#x}, {end:#x}) = {f.computed:#010x} matches the descriptor; no reference to compare bytes with")
    rs, re_ = rlay.desc[0], rlay.desc[3]
    if (rs, re_) != (start, end) or data[start:end] != ref[rs:re_]:
        return Check("boot-range", FAIL, f"boot-checked bytes differ from the reference (cand [{start:#x}, {end:#x}) sha {_short(data[start:end])}, "
                     f"ref [{rs:#x}, {re_:#x}) sha {_short(ref[rs:re_])}); the application changed, so the one boot check rests on a recomputed CRC")
    return Check("boot-range", PASS, f"[{start:#x}, {end:#x}) byte-identical to the reference, CRC-32 {f.computed:#010x} matches")


def _opaque(data, lay, ref, rlay) -> Check:
    if ref is None or rlay is None:
        return Check("opaque-partitions", SKIP, "needs --reference")
    a, b = _blob_map(data, lay), _blob_map(ref, rlay)
    ids = sorted(i for i in set(a) | set(b) if i in containers.OPAQUE_IDS)
    bad = []
    for i in ids:
        if i not in a or i not in b:
            bad.append(f"{i:04x} {'removed' if i not in a else 'added'}")
        elif a[i] != b[i]:
            bad.append(f"{i:04x} changed ({len(b[i])} -> {len(a[i])} bytes, sha {_short(b[i])} -> {_short(a[i])})")
    if bad:
        return Check("opaque-partitions", FAIL, "; ".join(bad))
    return Check("opaque-partitions", PASS, "opaque partitions " + (", ".join(f"{i:04x}" for i in ids) or "(none present)") + " byte-identical to the reference")


def _write_plan(data, lay, ref, rlay) -> Check:
    if ref is None or rlay is None:
        return Check("write-plan", SKIP, "needs --reference (the plan is the sector diff against the original)")
    plan = flashplan.plan(ref, data)
    t = max(lay.trailer_at, rlay.trailer_at or 0) + 4
    probs = []
    for s in plan["sectors"]:
        a = s["address"]
        if s["below_0x30000"]:
            probs.append(f"sector {a:#x} is below 0x30000")
        elif s["trailer"]:
            # bytes of the sector up to and including the trailer CRC-32; a change only in the string after it is the signature check's
            lo, hi = a, min(a + SECTOR, t)
            if hi > lo and ref[lo:hi] != data[lo:hi]:
                probs.append(f"trailer sector {a:#x} is in the write plan (the USB flasher refuses it)")
    if probs:
        return Check("write-plan", FAIL, "; ".join(probs))
    return Check("write-plan", PASS, f"{plan['counts']['sectors']} changed sectors, none below 0x30000 and none holding the trailer CRC-32")


def _sizes(data, lay, ref, rlay) -> Check:
    if len(data) > FLASH_SIZE:
        return Check("sizes", FAIL, f"image is {len(data)} bytes, larger than the {FLASH_SIZE}-byte flash")
    if ref is None or rlay is None or rlay.desc is None:
        return Check("sizes", PASS, f"image is {len(data)} bytes, within the {FLASH_SIZE}-byte flash; no reference for partition budgets")
    ra = {e.ident: e for e in rlay.entries}
    grew, moved = [], []
    for e in lay.entries:
        r = ra.get(e.ident)
        if r is None:
            moved.append(f"{e.ident:04x} added")
        elif e.length > r.length:
            grew.append(f"{e.ident:04x} {r.length} -> {e.length} bytes")
        elif (e.length, e.address) != (r.length, r.address):
            moved.append(f"{e.ident:04x} {r.address:#x}+{r.length} -> {e.address:#x}+{e.length}")
    if lay.desc[3] > rlay.desc[3]:
        grew.append(f"application end {rlay.desc[3]:#x} -> {lay.desc[3]:#x}")
    if grew:
        return Check("sizes", FAIL, "over the reference's budget: " + "; ".join(grew))
    if moved or len(data) != len(ref):
        return Check("sizes", WARN, "layout differs from the reference: " + ("; ".join(moved) or f"length {len(ref)} -> {len(data)}"))
    return Check("sizes", PASS, f"every partition and the application fit the reference layout; image {len(data)} bytes")


def signature_block(base: bytes, target: bytes, view: flashplan.PolicyView) -> tuple[int, int] | None:
    """[start, end) of the trailer's signature block, or None where it is not established. Established means: equal image
    lengths, the trailer CRC-32 at the same place in both, a locked span of the family policy starting right behind it
    (Dell: 0x2c2264-0x2d0000), and the base's ECDSA signature string lying wholly inside that span."""
    lb, lt = layout_mod.scan(base), layout_mod.scan(target)
    if len(base) != len(target) or lb.trailer_at is None or lt.trailer_at != lb.trailer_at:
        return None
    start = lb.trailer_at + 4
    end = next((hi for lo, hi, _ in view.ranges["locked-span"] if lo == start), None)
    sig = sigfamily.detect(base, lb.trailer_at)
    if end is None or end > len(base) or sig is None or sig.family != sigfamily.ECDSA or sig.signature_at + sigfamily.DELL_HEX_LEN > end:
        return None
    return start, end


def _signature(data, lay, ref, rlay, block: tuple[int, int] | None = None) -> Check:
    """Without `block`, everything behind the trailer CRC-32 is the signature string; with it (`signature_block`), only those bytes."""
    rest = data[lay.trailer_at + 4:]
    run = _hexrun(rest)
    shape = _shape_note(data, dell=False)
    if ref is None or rlay is None or rlay.trailer_at is None:
        return Check("signature", SKIP, "needs --reference" + (f" (a {run}-character signature-looking string is present)" if run else "") + shape, "[I]")
    rrest = ref[rlay.trailer_at + 4:]
    but = ""
    if (trailer.whole_file(data, lay.trailer_at, lay.quirks), trailer.whole_file(ref, rlay.trailer_at, rlay.quirks)) == (len(data) - 4, len(ref) - 4):
        rest, rrest, but = rest[:-4], rrest[:-4], ", the CRC-32 of the whole file apart (a plain checksum with a row of its own)"
    if block is not None:
        lo, hi = block
        rest, rrest = data[lo:hi], ref[lo:hi]
        if rest != rrest:
            return Check("signature", FAIL, f"the signature block [{lo:#x}, {hi:#x}) changed (sha {_short(rrest)} -> {_short(rest)}); "
                         "signatures are never recomputed, so the change can only invalidate it", "[I]")
        return Check("signature", PASS, f"signature block [{lo:#x}, {hi:#x}) identical to the reference" + (f" ({run}-character hex string)" if run else ""), "[I]")
    if rest != rrest:
        return Check("signature", FAIL, f"the {len(rrest)}-byte string after the trailer CRC-32 changed ({len(rest)} bytes now; sha {_short(rrest)} -> {_short(rest)}); "
                     "signatures are never recomputed, so the change can only invalidate it", "[I]")
    return Check("signature", PASS, f"{len(rest)} bytes after the trailer CRC-32 identical to the reference{but}" + (f" ({run}-character hex string)" if run else ""), "[I]")


def signature_shape(data: bytes) -> sigfamily.SigFamily | None:
    """Shape-only signature family of an image (Dell ECDSA string or HP RSA tail), tolerant of a layout the scanner cannot read.
    Offsets, lengths and a 16-hex hash prefix; the tail is carried as is and never verified, recomputed, stripped or forged."""
    try:
        return sigfamily.detect(data, layout_mod.scan(data).trailer_at)
    except (FormatError, ValueError, IndexError):
        return sigfamily.detect(data, None)


def _shape_note(data: bytes, *, dell: bool = True) -> str:
    """One clause on the signature tail. `dell=False` leaves the Dell string out (its row already names the hex string)."""
    sig = signature_shape(data)
    return "" if sig is None or (sig.family == sigfamily.ECDSA and not dell) else f"; signature family {sig.family}: {sig.signature_len}-byte signature at {sig.signature_at:#x} over [0, {sig.signed_range[1]:#x}), tail {sig.tail_len} bytes, carried as is"


def _hexrun(b: bytes) -> int:
    from mstarfw.image.lint import longest_hex_run
    from mstarfw.image.model import SUSPECT_SIGNATURE_MIN

    n = longest_hex_run(b[:4096])
    return n if n >= SUSPECT_SIGNATURE_MIN else 0


def _skip(cid: str, data: bytes) -> Check:
    """A skipped row; the signature row still states the tail shape (an HP image has no table the scanner reads, but its tail is detectable)."""
    note = _shape_note(data) if cid == "signature" else ""
    return Check(cid, SKIP, "needs a valid partition table" + note, "[I]" if note else "[C]")


def protected_check(data: bytes, reference: bytes | None, approvals=(), catalogue: dict[str, dict] | None = None) -> Check | None:
    """The protected-domain check: None when `data` leaves every protected range of `reference` alone (or there is no reference), else a FAIL row
    `refused:protected-domain` naming the range ids and offsets (never bytes). Added to a report only when it fails, so every
    clean report keeps its rows."""
    if reference is None:
        return None
    try:
        v = protected.check_change(reference, data, approvals=approvals, catalogue=catalogue)
    except (FormatError, RefusedError) as e:  # an image the guard cannot read is refused, not waved through
        return Check(PROTECTED, FAIL, f"{protected.REFUSAL_PREFIX}: cannot compare protected ranges: {e}")
    return None if v.ok else Check(PROTECTED, FAIL, v.message())


def run(data: bytes, reference: bytes | None = None, *, sig_block: tuple[int, int] | None = None) -> list[Check]:
    lay = layout_mod.scan(data)
    table = _table(data, lay)
    if table.status == FAIL:
        return [table] + [_skip(i, data) for i in CHECKS if i != "partition-table"]
    rlay = layout_mod.scan(reference) if reference is not None else None
    if rlay is not None and (rlay.desc is None or not rlay.entries or rlay.trailer_at is None):
        raise FormatError("the reference is not a usable MStar image")
    fields = _fields(data)
    if fields is None:
        return [table] + [_skip(i, data) for i in CHECKS if i != "partition-table"]
    bad16 = _stale(fields, "partition-crc16")
    whole = [Check(trailer.WHOLE_FILE, PASS if f.ok else FAIL, f"in the last four bytes: stored {f.stored:#010x}, computed {f.computed:#010x}")
             for f in fields if f.name == trailer.WHOLE_FILE]
    return [
        table,
        Check("partition-crc16", FAIL, "; ".join(f"{f.label} at {f.offset:#x}: stored {f.stored:04x}, computed {f.computed:04x}" for f in bad16)) if bad16
        else Check("partition-crc16", PASS, f"{sum(f.name == 'partition-crc16' for f in fields)} compressed partitions have a good CRC-16"),
        _streams(data, lay),
        _trailer(next(f for f in fields if f.name == "trailer-crc32"), reference, rlay),
        *whole,
        _boot(data, lay, fields, reference, rlay),
        _opaque(data, lay, reference, rlay),
        _write_plan(data, lay, reference, rlay),
        _sizes(data, lay, reference, rlay),
        _signature(data, lay, reference, rlay, sig_block),
    ]


# ---------------------------------------------------------------------------------------------------------------
# `preflight --target usb` : gates G0-G6 as a machine-readable report.
# Pure and offline: two images in, one dict out. Nothing here opens a device; G4-G6 need evidence or a live chip and
# are reported `deferred` (never `pass`) until a later step supplies them. An unknown family fails G0 and no later
# gate is evaluated, so none can pass for it. Reports carry offsets, lengths and short hashes, never image bytes.
# ---------------------------------------------------------------------------------------------------------------

USB_SCHEMA = "mstarfw.preflight-usb/1"
GATE_TITLES = {
    "G0": "family and allowlist", "G1": "image integrity", "G2": "write plan", "G3": "signature statement",
    "G4": "evidence (capability ledger)", "G5": "recovery material", "G6": "hardware (live)",
}
G_PASS, G_FAIL, G_DEFERRED, G_NOT_EVALUATED = "pass", "fail", "deferred", "not-evaluated"
REQUIRED_KEYS = ("schema", "target", "family", "inputs", "verdict", "default_config_verdict", "required_level", "requires", "plan_id",
                 "sectors", "write_order", "page_mode", "landing_page_rule", "signature", "gates", "skipped_verifiers", "offline_ok", "write_ready")
VERIFIER_NOTE = "not run by this command; supply its result (verifiers=...) or accept the skip yourself"
OFFLINE_VERIFIERS = {"V2": "loader emulation of the target (fwtool.loader_emu)", "V4": "Rust emulator boot judge", "V5": "emulator impact/bisect of the changed bytes"}


def _c(cid: str, status: str, detail: str, tag: str = "[C]") -> dict:
    return {"check": cid, "status": status, "detail": detail, "evidence": tag}


def _gate(gid: str, checks: list[dict], **extra) -> dict:
    st = [c["status"] for c in checks]
    status = G_FAIL if "fail" in st else G_DEFERRED if "deferred" in st else G_PASS
    return {"id": gid, "title": GATE_TITLES[gid], "status": status, "checks": checks, **extra}


def _skipped(gid: str, why: str) -> dict:
    return {"id": gid, "title": GATE_TITLES[gid], "status": G_NOT_EVALUATED, "checks": [_c("not-evaluated", "info", why, "[C]")]}


def _anchor(ok: bool, what: str, detail: str) -> dict:
    return _c(f"anchor:{what}", "pass" if ok else "fail", detail)


def _geometry(base: bytes, view: flashplan.PolicyView) -> list[dict]:
    """The family fingerprint: every fixed address the policy encodes must be where the image has the structure it protects."""
    lay = layout_mod.scan(base)
    if lay.desc is None or not lay.entries or lay.trailer_at is None or lay.descriptor_at is None:
        return [_c("anchor:layout", "fail", "the base image has no usable MStar layout (descriptor, table, trailer)")]
    ent = {e.ident: e for e in lay.entries}
    r = view.ranges
    floor = r["refuse"][0][1]
    out = [_anchor(lay.descriptor_at < floor <= lay.prefix, "descriptor", f"descriptor at {lay.descriptor_at:#x} and boot-checked start {lay.prefix:#x} against the write floor {floor:#x}")]
    r2 = next((x for x in r["refuse"] if "0109" in x[2]), None)
    e = ent.get(0x109)
    out.append(_anchor(bool(r2 and e and (e.address, e.address + e.length) == (r2[0], r2[1])), "0109",
                       f"partition 0109 at {e.address:#x}-{e.address + e.length:#x}" + (f" against the policy's refuse range {r2[0]:#x}-{r2[1]:#x}" if r2 else "; the policy has no 0109 range") if e else "base has no partition 0109"))
    d0 = next((x for x in r["locked-span"] if "d000" in x[2]), None)
    e = ent.get(0xD000)
    out.append(_anchor(bool(d0 and e and (e.address, e.address + e.length) == (d0[0], d0[1])), "d000",
                       f"partition d000 at {e.address:#x}-{e.address + e.length:#x}" + (f" against the locked span {d0[0]:#x}-{d0[1]:#x}" if d0 else "; the policy has no d000 span") if e else "base has no partition d000"))
    tr = next((x for x in r["locked-span"] if x is not d0), None)
    out.append(_anchor(bool(tr and lay.trailer_at + 4 == tr[0]), "trailer",
                       f"trailer CRC-32 at {lay.trailer_at:#x}, text and signature from {lay.trailer_at + 4:#x}" + (f" against the locked span starting {tr[0]:#x}" if tr else "; the policy has no trailer span")))
    com = r["commit-last"][0] if r["commit-last"] else None
    out.append(_anchor(bool(com and com[0] <= lay.trailer_at < com[1]), "commit-sector", f"trailer CRC-32 inside the commit-last sector {com[0]:#x}-{com[1]:#x}" if com else "the policy has no commit-last range"))
    return out


def _shape_dict(data: bytes) -> dict | None:
    sig = signature_shape(data)
    return None if sig is None else {**sig.as_dict(), "statement": "shape only: the tail is carried as is, never verified, recomputed, stripped or forged"}


def _g0(base: bytes, target: bytes, family: str | None, manifest: dict | None) -> tuple[dict, flashplan.PolicyView | None]:
    cs: list[dict] = []
    allow = ", ".join(sorted(flashplan.FAMILIES))
    if not family:
        return _gate("G0", [_c("declared-family", "fail", f"no family declared (--family or the manifest's target.family); allowlist: {allow}")]), None
    cs.append(_c("declared-family", "pass", f"declared {family!r}"))
    mf = (manifest or {}).get("target", {}).get("family")
    if manifest is not None and mf != family:
        cs.append(_c("manifest-family", "fail", f"the manifest says family {mf!r}, the command says {family!r}"))
    if family not in flashplan.FAMILIES:
        prof = flashplan.profiles().get(family)
        if prof is not None:
            cs.append(_c("profile", "fail", f"family {family!r} has a profile ({prof['name']}) limited to {', '.join(prof['levels_allowed'])}, signature policy {prof['signature']['policy']!r}: " + prof["levels_note"]))
        cs.append(_c("allowlist", "fail", f"family {family!r} is not in the allowlist ({allow}): no write policy exists for it, so nothing can be classified"))
        return _gate("G0", cs), None
    cs.append(_c("allowlist", "pass", f"{family!r} is in the allowlist ({allow})"))
    info = flashplan.FAMILIES[family]
    view = flashplan.policy_view(family)
    cs.append(_c("profile", "pass", f"profile {family} ({flashplan.load_profile(family)['name']}): levels {', '.join(flashplan.load_profile(family)['levels_allowed'])}, signature policy {flashplan.load_profile(family)['signature']['policy']!r}"))
    cs.append(_c("policy", "pass", f"layout policy {info['policy']} sha256 {flashplan.policy_sha256(family)[:16]}, {sum(len(v) for v in view.ranges.values())} ranges"))
    try:
        fields_mod.load_table(family)
        cs.append(_c("field-table", "pass", f"field table for {family} loads"))
    except (OSError, FormatError) as e:
        cs.append(_c("field-table", "fail", f"no usable field table for {family}: {e}"))
    for name, img in (("base", base), ("target", target)):
        ok = len(img) == info["flash_bytes"]
        cs.append(_c(f"size:{name}", "pass" if ok else "fail", f"{name} image is {len(img)} bytes, the family's flash is {info['flash_bytes']}"))
    cs += _geometry(base, view)
    sig = sigfamily.detect(base, layout_mod.scan(base).trailer_at)
    want = info["signature_family"]
    cs.append(_c("signature-family", "pass" if sig and sig.family == want else "fail",
                 f"signature family {sig.family if sig else 'none'} in the base, the family expects {want}"))
    cs.append(_c("chip-identity", "pass", f"expected chip recorded: JEDEC {info['jedec']}, {info['flash_bytes']} bytes; the flash tool compares it with the monitor before it writes", "[C]"))
    return _gate("G0", cs), view


def _expect_checks(expect: dict | None, sectors: list[int]) -> dict:
    if expect is None:
        return _c("V6-footprint", "info", "skipped: no manifest `expect` supplied")
    bad = []
    if "changed_sectors" in expect and len(sectors) != expect["changed_sectors"]:
        bad.append(f"{len(sectors)} changed sector(s), declared exactly {expect['changed_sectors']}")
    if "changed_sectors_max" in expect and len(sectors) > expect["changed_sectors_max"]:
        bad.append(f"{len(sectors)} changed sector(s), declared at most {expect['changed_sectors_max']}")
    for f in expect.get("forbidden", []):
        s = int(str(f), 0) // flashplan.SECTOR * flashplan.SECTOR
        if s in sectors:
            bad.append(f"forbidden sector {s:#x} would change")
    return _c("V6-footprint", "fail" if bad else "pass", "; ".join(bad) or f"{len(sectors)} changed sector(s) match the manifest's expect")


def _streams_usb(target: bytes, base: bytes) -> dict:
    """The stream check for a keep-layout image: the check wants the size field right behind the stream, but a pin pass (and any
    shrinking edit that keeps the stock tail) leaves stock bytes between the new stream end and the size field, which sits where it did in the base."""
    lt, lb = layout_mod.scan(target), layout_mod.scan(base)
    if lt.desc is None or lb.desc is None:
        return _c("V3-streams", "fail", "no usable descriptor")
    probs, n = [], 0
    try:
        start, end = lt.prefix + containers.PREFIX_LENGTH, lt.desc[3]
        content, _ = deflate.inflate(target[start:end - 6])
        if struct.unpack_from("<I", target, end - 6)[0] != len(content):
            probs.append("application: size field wrong")
        old = {e.ident: e for e in lb.entries}
        for e in sorted(lt.entries, key=lambda x: x.address):
            if not e.flags & containers.FLAG_COMPRESSED or e.ident in containers.OPAQUE_IDS:
                continue
            n += 1
            raw = target[e.address:e.address + e.length]
            content, used = deflate.inflate(raw)
            spots = [used]
            o = old.get(e.ident)
            if o is not None and (o.address, o.length) == (e.address, e.length):
                spots.append(deflate.inflate(base[o.address:o.address + o.length])[1])
            if not any(len(raw) >= p + 6 and struct.unpack_from("<I", raw, p)[0] == len(content) and raw[p + 4:p + 6] == b"\xbe\xef" for p in spots):
                probs.append(f"partition {e.ident:04x}: size field or BE EF marker not where the stream or the base puts it")
    except Exception as e:  # noqa: BLE001 - an inflate failure is a finding
        probs.append(f"does not inflate: {e}")
    return _c("V3-streams", "fail" if probs else "pass", "; ".join(probs) if probs else f"application and {n} compressed partitions inflate; size fields and BE EF at the stream end or the base's position", "[I]")


def _rows(img: bytes) -> tuple:
    lay = layout_mod.scan(img)
    return tuple((e.ident, e.address, e.length, e.flags) for e in lay.entries), None if lay.descriptor_at is None else img[lay.descriptor_at:lay.descriptor_at + 40]


def _v1(base: bytes, target: bytes, family: str) -> dict:
    """V1: every computed field fresh. Against the target's own plan; a keep-layout image (the pin pass keeps the stock stream remainder,
    so the plan derived from the new stream end mislocates the size words) is judged against the base's plan, tagged [I]."""
    specs = fields_mod.load_table(family)
    try:
        own = fields_mod.stale(target, specs)
    except FormatError as e:
        return _c("V1-fields", "fail", f"cannot evaluate the field table on the target: {e}")
    if not own:
        return _c("V1-fields", "pass", "every computed field of the target (CRC-16, boot CRC-32, trailer CRC-32, lengths, table) is fresh")
    try:
        if _rows(target) == _rows(base) and not fields_mod.stale(target, specs, build_regions.plan_of(base)):
            return _c("V1-fields", "pass", "keep-layout image: every computed field is fresh against the base's plan (the stock stream remainder is kept, so the plan "
                      f"derived from the new stream end would mislocate {len(own)} size/length word(s))", "[I]")
    except FormatError:
        pass
    return _c("V1-fields", "fail", "stale computed field(s): " + "; ".join(f"{f.id} at {f.offset:#x}" for f in own[:8]))


def _boot_crc(base: bytes, target: bytes, boot_sectors: int) -> dict:
    try:
        f = next(x for x in (fixcrc.inspect(target) or []) if x.name == "boot-crc32")
    except (FormatError, StopIteration) as e:
        return _c("V3-boot-crc", "fail", f"cannot read the boot CRC-32: {e}")
    if not f.ok:
        return _c("V3-boot-crc", "fail", f"boot CRC-32 over the boot-checked range is {f.computed:#010x}, the descriptor holds {f.stored:#010x}: the monitor would not boot")
    return _c("V3-boot-crc", "pass", f"boot CRC-32 {f.computed:#010x} matches the descriptor; {boot_sectors} changed sector(s) lie in the boot-checked range")


def _g1(base: bytes, target: bytes, family: str, expect: dict | None, verifiers: dict | None, sectors: list[int], boot_sectors: int = 0,
        sig_block: tuple[int, int] | None = None) -> tuple[dict, list[dict]]:
    cs: list[dict] = [_v1(base, target, family)]
    try:
        res = run(target, base, sig_block=sig_block)
        bad = [c for c in res if c.status == FAIL and c.id not in ("write-plan", "partition-streams", "boot-range")]  # G2: write plan; V3-streams, V3-boot-crc: the rest
        cs.append(_c("V3-preflight", "fail" if bad else "pass", ("; ".join(f"{c.id}: {c.detail}" for c in bad)) if bad
                     else f"{len(res) - 3} checks of the file preflight pass or are warnings (write-plan, streams and boot-range are judged separately)"
                     + (f"; signature compared over [{sig_block[0]:#x}, {sig_block[1]:#x}), bytes behind it are judged by G2" if sig_block else ""), "[C]"))
    except FormatError as e:
        cs.append(_c("V3-preflight", "fail", f"file preflight cannot run: {e}"))
    cs.append(_boot_crc(base, target, boot_sectors))
    cs.append(_streams_usb(target, base))
    cs.append(_expect_checks(expect, sectors))
    skipped = []
    for vid, what in OFFLINE_VERIFIERS.items():
        got = (verifiers or {}).get(vid)
        if got is None:
            skipped.append({"verifier": vid, "what": what, "reason": VERIFIER_NOTE})
        else:
            ok = got.get("status") == "pass"
            cs.append(_c(vid, "pass" if ok else "fail", f"{what}: {got.get('detail', got.get('status'))}", "[C]"))
    if skipped:
        cs.append(_c("skipped-verifiers", "info", "listed, not passed: " + ", ".join(s["verifier"] for s in skipped) + "; you must accept each skip"))
    return _gate("G1", cs), skipped


def _g2(plan: dict, base: bytes, target: bytes, strict_landing: bool) -> dict:
    secs, cs = plan["sectors"], []
    by: dict[str, int] = {}
    for s in secs:
        by[s["class"]] = by.get(s["class"], 0) + 1
    cs.append(_c("classes", "pass", f"{len(secs)} changed sector(s), each classified by the policy: " + (", ".join(f"{k} {v}" for k, v in sorted(by.items())) or "none")))
    ref = [s for s in secs if s["class"] == flashplan.REFUSE]
    cs.append(_c("no-refused-sector", "fail" if ref else "pass",
                 "; ".join(f"{s['address']:#x}: {s['reason']}" for s in ref[:8]) + (f" (+{len(ref) - 8} more)" if len(ref) > 8 else "") if ref
                 else "no changed sector is in a refuse range (below 0x30000, 0109, outside every open range, or a changed locked span)"))
    if plan.get("scratch_only"):
        cs.append(_c("scratch-sector", "pass", f"the only changed sector is the policy's scratch sector {secs[0]['address']:#x} (unused flash, "
                     "for the first write test, step test-sector). It is accepted alone and in no other plan"))
    if plan.get("page_scratch_only"):
        cs.append(_c("page-scratch-sector", "pass", f"the only changed sector is the policy's page-write practice sector {secs[0]['address']:#x} (unused flash). "
                     "It is accepted alone and in no other plan; fwtool writes it as whole pages only with --fast-pages"))
    if plan.get("code_copy"):
        cs.append(_c("code-copy", "pass", f"every changed sector lies in one code-copy block of the policy ({plan['code_copy']}). "
                     "Such a sector is accepted in no other plan"))
    if plan.get("calibration"):
        cs.append(_c("calibration-copy", "pass", f"every changed sector lies in one calibration copy of the policy ({plan['calibration']}), which then holds one whole "
                     "calibration and nothing else, or is erased; its block is written last. Such a sector is accepted in no other plan"))
    span = [s for s in ref if "locked span" in (s["reason"] or "")]
    cs.append(_c("locked-spans-identical", "fail" if span else "pass", f"{len(span)} changed sector(s) alter a locked span" if span else "d000, trailer text, signature and gap bytes are identical to the base in every changed sector"))
    boot = [s for s in secs if s["boot_checked"]]
    cs.append(_c("boot-checked", "pass", f"{len(boot)} changed sector(s) lie in the boot-checked range: " + ("the flash tool asks for --boot-critical" if boot else "none, the boot CRC-32 stays valid"), "[C]"))
    commit = [s for s in secs if s["class"] == flashplan.COMMIT]
    cs.append(_c("commit-last", "pass", f"{len(commit)} commit-last sector(s) " + ("(trailer sector 0x2c2000), written after every other sector, needs Config(locked_span=True) (off by default until writing the trailer is proven)" if commit else "none"), "[C]"))
    pm, lr = plan["page_mode"], plan["landing_page_rule"]
    cs.append(_c("page-mode", "pass", f"{pm['full_page_sectors']} sector(s) programmed in {flashplan.FULL_PAGE} mode, {pm['single_byte_sectors']} in {flashplan.SINGLE_BYTE} mode; fast_pages: {pm['fast_pages']}"))
    if lr["applies"]:
        detail = (f"APPLIES to {lr['protected_landing_count']} page program(s): a lost a2 byte would program page 0 of block a1 inside a refuse or locked-span range "
                  f"(first: page {lr['protected_landings'][0]['program_page']:#x} lands at {lr['protected_landings'][0]['lost_a2_lands_at']:#x}); fwtool's default path has no guard, only the link check [known gap]")
        cs.append(_c("landing-page-rule", "fail" if strict_landing else "warn", detail + ("; refused because strict_landing_page is set" if strict_landing else "; residual risk accepted unless strict_landing_page is set")))
    else:
        cs.append(_c("landing-page-rule", "pass", f"does not apply: no full-page program's lost-a2 landing page lies in a refuse or locked-span range (landings: {lr['landings_by_kind']})"))
    rehearsal = not secs and base == target
    cs.append(_c("something-to-write", "pass" if secs or rehearsal else "fail",
                 f"{len(secs)} sector(s) differ" if secs else "base and target are byte-identical: a rehearsal, nothing is erased or programmed" if rehearsal
                 else "no sector differs but the images are not identical: nothing to flash"))
    cs.append(_c("image-length", "pass" if len(base) == len(target) else "fail", f"base {len(base)} and target {len(target)} bytes (fwtool requires equal, whole-chip images)"))
    return _gate("G2", cs)


def _sig_statement(base: bytes, target: bytes) -> tuple[dict, dict]:
    lb, lt = layout_mod.scan(base), layout_mod.scan(target)
    sb = sigfamily.detect(base, lb.trailer_at)
    st = sigfamily.detect(target, lt.trailer_at) if lt.trailer_at is not None else None
    if sb is None:
        stm = {"status": "absent" if st is None else "added", "statement": "the base carries no recognised signature; nothing is carried"}
        return stm, _c("signature-statement", "pass" if st is None else "fail", stm["statement"] if st is None else "the target carries a signature the base does not: never added")
    lo, hi = sb.signed_range
    same = base[lo:hi] == target[lo:hi]
    carried = st is not None and st.tail_sha256_16 == sb.tail_sha256_16 and st.signature_len == sb.signature_len
    status = "unchanged" if same else "stale"
    stm = {"status": status, "family": sb.family, "signed_range": [lo, hi], "signature_at": sb.signature_at, "signature_len": sb.signature_len, "sha256_16": sb.tail_sha256_16,
           "carried_unchanged": carried,
           "statement": (f"signature {sb.tail_sha256_16} over [{lo:#x}, {hi:#x}) is {status}: carried byte for byte, never stripped, recomputed or forged. "
                         "A stale signature matters to the vendor updater, not to the ISP route, which does not check it.")}
    return stm, _c("signature-statement", "pass" if carried else "fail", stm["statement"] if carried else f"the signature string of the base ({sb.tail_sha256_16}) is missing or different in the target: it must be carried unchanged")


# Steps on the way to a flashed monitor: the codes of fwtool's record file and the names people see. The same as in
# fwtool/steps.py, which mstarfw does not import; fwtool/tests/test_preflight_usb.py compares the two.
STEP_NAMES = {"E1": "rehearsal", "E2": "test-sector", "E3": "first-data-write", "E5": "trailer-rewrite"}
OLD_NAMES = {"step9": "boot-range-write"}  # still accepted in a record file


def _requirements(plan: dict, base: bytes, rehearsal: bool = False) -> list[str]:
    v = plan["verdict"]
    if v == flashplan.V_NONE and rehearsal and not plan["sectors"] and not plan["write_order"]:
        return ["identity"]  # byte-identical images, empty plan: only the chip's identity
    if v in (flashplan.V_PROGRAMMER, flashplan.V_NONE):
        return []
    if plan.get("scratch_only"):
        return ["identity", "rehearsal"]  # writing the scratch sector alone is the step test-sector itself
    if plan.get("page_scratch_only"):
        return ["identity", "rehearsal", "test-sector"]  # free flash, after the scratch sector: what fwtool's gate.required asks
    if plan.get("code_copy"):
        return ["identity", "rehearsal", "test-sector"]  # no partition, no boot check; fwtool asks for more (gate.required)
    if plan.get("calibration"):
        return ["identity", "rehearsal", "test-sector"]  # as a code copy; fwtool asks for more (gate.required, ladder.py)
    need = ["identity", "rehearsal", "test-sector", "first-data-write"]
    ids = sorted({t.split()[1] for s in plan["sectors"] for t in s["touches"] if t.startswith("partition ") and t.split()[1] not in ("0109", "0817", "0827", "d000")})
    need += [f"partition:{i}" for i in ids]
    if v == flashplan.V_TRAILER or any(s["class"] == flashplan.COMMIT for s in plan["sectors"]):
        need.append("trailer-rewrite")
    if v == flashplan.V_BOOT:
        need.append("boot-range-write")
    return need + [f"fault-sweep:{v}"]


def _g4(plan: dict, base: bytes, ledger: set[str] | None, rehearsal: bool = False) -> dict:
    need = _requirements(plan, base, rehearsal)
    if not need:
        return _gate("G4", [_c("records", "fail", f"verdict {plan['verdict']}: there is no USB write class to hold evidence for")])
    if ledger is None:
        return _gate("G4", [_c("records", "deferred", "no capability ledger supplied (no tool writes one yet); required records for this plan: " + ", ".join(need), "[U]")], required=need)
    held = {STEP_NAMES.get(r) or OLD_NAMES.get(r, r) for r in ledger}  # a record file holds codes; names are taken too
    missing = [n for n in need if n not in held]
    return _gate("G4", [_c("records", "fail" if missing else "pass", ("missing records: " + ", ".join(missing)) if missing else "every required record is in the ledger: " + ", ".join(need), "[C]")], required=need)


def _g5() -> dict:
    return _gate("G5", [_c("recovery-pack", "deferred", "no recovery-pack exists yet (`mstarfw recovery-pack`); its hashes must match the backup that will be taken", "[U]")])


def _g6(info: dict) -> dict:
    live = [f"chip JEDEC {info['jedec']} and size {info['flash_bytes']} read live", "status register 0x00", "chip read twice, both equal", "link check passes (1000 frames)",
            "chip content equals the plan's base (padding forgiven) or differs only in writable sectors"]
    return _gate("G6", [_c("live-checks", "deferred", "needs the device, never done offline: " + "; ".join(live), "[U]")])


def usb_preflight(base: bytes, target: bytes, *, family: str | None, manifest: dict | None = None, ledger: set[str] | None = None,
                  verifiers: dict | None = None, strict_landing_page: bool = False, locked_span: bool = True) -> dict:
    """Gates G0-G6 for writing `target` over USB onto a chip holding `base`. Returns the `mstarfw.preflight-usb/1` document.

    `locked_span` picks the class model of the verdict: True (default) is the design (trailer sector written last with its
    locked spans carried; needs fwtool's Config(locked_span=True)); False is fwtool's default Config, where every trailer
    change is `refuse`. Both verdicts are always in the report."""
    g0, view = _g0(base, target, family, manifest)
    doc: dict = {"schema": USB_SCHEMA, "target": "usb", "tool": {"name": "mstarfw", "version": __version__},
                 "family": {"declared": family, "known": view is not None},
                 "inputs": {"base": {"sha256": hashlib.sha256(base).hexdigest(), "size": len(base)}, "target": {"sha256": hashlib.sha256(target).hexdigest(), "size": len(target)}},
                 "requires": []}
    if view is None or g0["status"] != G_PASS:
        doc.update(verdict=None, default_config_verdict=None, required_level=None, plan_id=None, sectors=[], write_order=[], page_mode=None, landing_page_rule=None,
                   signature=None, signature_shape=_shape_dict(base), skipped_verifiers=[], offline_ok=False, write_ready=False,
                   gates=[g0] + [_skipped(g, f"G0 did not pass (family {family!r}); nothing is classified or judged for a family without a policy") for g in list(GATE_TITLES)[1:]])
        doc["statement"] = "NO-GO: the family is unknown or the image does not match its policy; no gate can pass."
        return doc
    info = flashplan.FAMILIES[family]
    plan = flashplan.usb_plan(base, target, view, locked_span=locked_span)
    default = flashplan.usb_plan(base, target, view, locked_span=False)["verdict"] if locked_span else plan["verdict"]
    chg = [s["address"] for s in plan["sectors"]]
    sig, sig_check = _sig_statement(base, target)
    g1, skipped = _g1(base, target, family, (manifest or {}).get("expect"), verifiers, chg, sum(s["boot_checked"] for s in plan["sectors"]),
                     signature_block(base, target, view))
    pc = protected_check(target, base, protected.approvals_of(manifest or {}))
    if pc is not None:
        g1 = {**g1, "checks": g1["checks"] + [_c(pc.id, "fail", pc.detail)], "status": G_FAIL}
    gates = [g0, g1, _g2(plan, base, target, strict_landing_page), _gate("G3", [sig_check]), _g4(plan, base, ledger, base == target), _g5(), _g6(info)]
    requires = []
    if plan["verdict"] == flashplan.V_TRAILER:
        requires.append("Config(locked_span=True) in fwtool (off by default until writing the trailer is proven)")
    if plan["verdict"] == flashplan.V_BOOT:
        requires.append("--boot-critical (only after the boot-sector rehearsal in the flash records)")
    if plan["landing_page_rule"]["applies"]:
        requires.append("a guard for the lost-a2 landing page or your acceptance of the residual risk")
    doc.update(verdict=plan["verdict"], default_config_verdict=default, required_level=flashplan.REQUIRED_LEVEL[plan["verdict"]], requires=requires,
               locked_span_model=locked_span, sectors=plan["sectors"], write_order=plan["write_order"], page_mode=plan["page_mode"], landing_page_rule=plan["landing_page_rule"],
               signature=sig, skipped_verifiers=skipped, gates=gates)
    ident = json.dumps({"family": family, "chip": info["jedec"], "base": doc["inputs"]["base"]["sha256"], "target": doc["inputs"]["target"]["sha256"],
                        "sectors": [[s["address"], s["class"]] for s in plan["sectors"]], "order": plan["write_order"], "policy": flashplan.policy_sha256(family),
                        "tool": f"mstarfw {__version__}"}, sort_keys=True)
    doc["plan_id"] = hashlib.sha256(ident.encode()).hexdigest()[:12]
    doc["offline_ok"] = all(g["status"] == G_PASS for g in gates[:4]) and all(g["status"] != G_FAIL for g in gates)
    doc["write_ready"] = all(g["status"] == G_PASS for g in gates)
    doc["statement"] = (f"verdict usb: {plan['verdict']} (default fwtool Config: {default}); offline gates {'pass' if doc['offline_ok'] else 'NOT satisfied'}; "
                        f"{', '.join(g['id'] for g in gates if g['status'] == G_DEFERRED) or 'no gate'} deferred; a write is not authorised by this report")
    return doc


def check_report(doc: dict, *, base_sha256: str, target_sha256: str, allow: tuple[str, ...] = (flashplan.V_PARTITION,)) -> list[str]:
    """What a consumer (fwtool) must hold before it goes on to the live gates: empty list when the report may be used.

    The report must be this schema, bind these exact images, have every offline gate passed, no failed gate, and a verdict the
    consumer allows. A `write_ready` report is not required: G6 is the consumer's own live step."""
    bad = [f"missing key {k!r}" for k in REQUIRED_KEYS if k not in doc]
    if bad:
        return bad
    if doc["schema"] != USB_SCHEMA:
        bad.append(f"schema {doc['schema']!r}, expected {USB_SCHEMA!r}")
    if doc["inputs"]["base"]["sha256"] != base_sha256 or doc["inputs"]["target"]["sha256"] != target_sha256:
        bad.append("the report was made for different base or target images")
    if not doc["offline_ok"] or any(g["status"] in (G_FAIL, G_NOT_EVALUATED) for g in doc["gates"]):
        bad.append("an offline gate failed or was not evaluated")
    if doc["verdict"] not in allow:
        bad.append(f"verdict {doc['verdict']!r} is not among the allowed {list(allow)}")
    if [g["id"] for g in doc["gates"]] != list(GATE_TITLES):
        bad.append("the gate list is not G0-G6")
    return bad


# ---------------------------------------------------------------------------------------------------------------
# The programmer sheet (for the external SPI programmer route): what to read, erase, program
# and verify, in what order, and which ranges are never written. Offsets, lengths and 16-hex fingerprints only: no sector that
# overlaps a key range, an 0817/0827 partition or a changed locked span prints a hash, and no byte of Secure R2 or a key is read
# into the sheet beyond the fingerprint of the refuse ranges the policy names.
# ---------------------------------------------------------------------------------------------------------------

SHEET_SCHEMA = "mstarfw.programmer-sheet/1"
CARRY_PARTS = ("0109", "0817", "0827")


def _fp(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


def _key_spans(base: bytes) -> list[tuple[int, int, str]]:
    from mstarfw.image import pmcode

    try:
        return [(b.flash_start + o, b.flash_start + o + n, "HDCP key range in PM bank " + str(b.index)) for b in pmcode.banks(base) for o, n, _ in b.masks]
    except (FormatError, ValueError, KeyError):
        return []


def programmer_sheet(base: bytes, target: bytes, *, family: str) -> dict:
    """The sheet for writing `target` onto a chip holding `base` with an external programmer. Refuses a family that is not write-capable
    (HP is read-only by its profile: the boot stage 2 checks the RSA tail, so no write path and no sheet exist)."""
    prof = flashplan.profiles().get(family)
    if prof is None:
        raise FormatError(f"no family profile {family!r} (known: {', '.join(flashplan.profiles())})")
    if family not in flashplan.FAMILIES:
        raise RefusedError(f"family {family!r} ({prof['name']}) is limited to {', '.join(prof['levels_allowed'])} with signature policy {prof['signature']['policy']!r}: "
                           "no programmer sheet is made for it. " + prof["levels_note"])
    info = flashplan.FAMILIES[family]
    if len(base) != info["flash_bytes"] or len(target) != info["flash_bytes"]:
        raise FormatError(f"both images must be whole-chip dumps of {info['flash_bytes']} bytes (base {len(base)}, target {len(target)})")
    view = flashplan.policy_view(family)
    plan = flashplan.usb_plan(base, target, view, locked_span=True)
    n = view.sector
    keys = _key_spans(base)
    lay = layout_mod.scan(base)
    parts = {f"{e.ident:04x}": (e.address, e.address + e.length) for e in lay.entries}
    carry, steps = [], []
    for s in plan["sectors"]:
        a = s["address"]
        sealed = [p for p in CARRY_PARTS if p in parts and flashplan._hit(a, n, *parts[p])]
        keyhit = [k for k in keys if flashplan._hit(a, n, k[0], k[1])]
        locked = "locked span" in (s["reason"] or "")
        old, new = base[a:a + n], target[a:a + n]
        silent = bool(keyhit) or any(p in ("0817", "0827") for p in sealed) or locked
        row = {"address": a, "end": a + n, "class": s["class"], "touches": s["touches"], "old_sha256_16": None if silent else _fp(old), "new_sha256_16": None if silent else _fp(new)}
        if sealed or keyhit or locked:
            why = ("partition " + "/".join(sealed) if sealed else "") + ("HDCP key range" if keyhit else "") + ("locked span (trailer text, signature or d000: carried stale, never rewritten)" if locked else "")
            carry.append({**row, "reason": f"sealed, must read back equal to the base: {why}"})
            continue
        if s["class"] == flashplan.REFUSE:
            role, rank = "programmer-only: outside the USB route (boot code, descriptor or outside every open range); written only on your explicit decision", 2
        elif s["class"] == flashplan.COMMIT:
            role, rank = "commit last: the trailer CRC-32 sector", 3
        elif s["boot_checked"]:
            role, rank = "boot-critical: inside the boot-checked range", 1
        else:
            role, rank = "write", 0
        steps.append({**row, "role": role, "rank": rank})
    steps.sort(key=lambda r: (r["rank"], r["address"]))
    for i, r in enumerate(steps, 1):
        r["order"] = i
        del r["rank"]
    refuse = []
    for lo, hi, label in view.ranges["refuse"]:
        sealed_range = "0109" in label
        refuse.append({"start": lo, "end": hi, "label": label, "sha256_16": _fp(base[lo:hi]) if sealed_range else None})
    for k in keys:
        refuse.append({"start": k[0], "end": k[1], "label": k[2], "sha256_16": None})
    for p in ("0817", "0827"):
        if p in parts:
            refuse.append({"start": parts[p][0], "end": parts[p][1], "label": f"partition {p} (HDCP key material)", "sha256_16": None})
    sig, _ = _sig_statement(base, target)
    blocked = bool(carry)
    verdict = ("NOTHING TO WRITE" if not plan["sectors"] else "BLOCKED: a changed sector is sealed (see the list)" if blocked else
               f"{len(steps)} sector(s) to write in order" + (" including programmer-only boot sectors" if any(r["role"].startswith("programmer-only") for r in steps) else ""))
    ident = json.dumps({"family": family, "base": hashlib.sha256(base).hexdigest(), "target": hashlib.sha256(target).hexdigest(), "order": [r["address"] for r in steps],
                        "policy": flashplan.policy_sha256(family)}, sort_keys=True)
    chip = {"jedec": info["jedec"], "flash_bytes": info["flash_bytes"]}
    return {
        "schema": SHEET_SCHEMA, "tool": {"name": "mstarfw", "version": __version__}, "family": {"id": family, "name": prof["name"]}, "chip": chip,
        "inputs": {"base": {"sha256": hashlib.sha256(base).hexdigest(), "size": len(base)}, "target": {"sha256": hashlib.sha256(target).hexdigest(), "size": len(target)}},
        "plan_id": hashlib.sha256(ident.encode()).hexdigest()[:12], "verdict": verdict, "writable": bool(steps) and not blocked, "sector_size": n,
        "statement": "A document for the external programmer step; it authorises nothing and writes nothing. Every number is an offset, a length or a short fingerprint.",
        "before": [f"Identify the chip on the programmer: JEDEC {info['jedec']}, {info['flash_bytes']} bytes. Any other id: stop.",
                   "Read the whole chip twice. Both reads must be byte-identical, and their SHA-256 must equal the base sha256 above (all 0xFF padding forgiven). Keep the first read as the backup; do not continue without it.",
                   "Make sure the refuse ranges below read back equal to the base; they are never erased or programmed."],
        "refuse_ranges": refuse, "steps": steps, "carry": carry,
        "after": ["Read the whole chip. Its SHA-256 must equal the target sha256 above, except in the carried (sealed) sectors, which must still equal the base.",
                  "If any sector fails verification, stop and restore from the backup; do not power-cycle the monitor in between.",
                  "Power the monitor only after the chip read matches."],
        "signature": sig,
    }
