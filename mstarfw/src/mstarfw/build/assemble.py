"""Assemble an image from a `mstarfw.build/1` manifest: place regions, evaluate the field table, check invariants and `expect`.

Order: fills, computed `init` constants, payloads (from the base image or a file), sealed regions (from the base image through
`SealedRef.write_into`, never as bytes), then the field table fixes every computed word. The signature tail is just a
sealed blob here: it is carried, marked stale when anything inside its signed range changed, never computed or patched.
Invariants: I1 sealed regions keep their base offsets unless the entry says `relocate`; I2 the length is the flash size;
I3 the regions tile the image; I5 no sealed byte in the report (only offset, length, 16-hex hashes). Fields may only change
bytes inside computed or payload regions or a sealed region's declared overlay. `assemble` never writes a file.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from mstarfw.build import fields as fields_mod
from mstarfw.build import manifest as man
from mstarfw import protected
from mstarfw.build import regions as reg
from mstarfw.core.errors import FormatError, RefusedError

DENIED_PINS = "pins are applied by the pin stage, which this build does not run; remove 'pins' from the manifest"


@dataclass
class Built:
    data: bytes
    problems: list[str] = field(default_factory=list)  # fail-level findings: the image must not be written
    notes: list[str] = field(default_factory=list)
    info: dict = field(default_factory=dict)  # the report data: no sealed byte in it, ever


def _regions(doc: dict) -> list[tuple[str, str, int, int, dict]]:
    out = []
    for kind, sec in ((reg.SEALED, "sealed"), (reg.PAYLOAD, "payload"), (reg.COMPUTED, "computed")):
        for e in doc.get(sec, []):
            a = man.num(e["start"], f"{sec} {e['id']} start")
            out.append((kind, e["id"], a, a + man.num(e["length"], f"{sec} {e['id']} length"), e))
    for e in doc.get("fill", []):
        out.append((reg.FILL, f"fill-{man.num(e['start']):x}", man.num(e["start"]), man.num(e["end"]), e))
    return sorted(out, key=lambda t: (t[2], t[3]))


def _payload(e: dict, a: int, b: int, base: bytes | None, mdir: Path) -> bytes:
    n, pad = b - a, e.get("pad", "none")
    if e["source"] == "base":
        if base is None:
            raise RefusedError(f"payload {e['id']} comes from the base image; pass --base")
        blob = base[a:b]
    else:
        p = (mdir / e["source"]).resolve()
        if mdir.resolve() not in p.parents:
            raise RefusedError(f"payload {e['id']}: source {e['source']!r} leaves the manifest directory")
        blob = p.read_bytes()
    if len(blob) > n:
        raise RefusedError(f"payload {e['id']} is {len(blob):#x} bytes, its slot holds {n:#x} (over by {len(blob) - n})")
    if len(blob) < n:
        if pad == "none":
            raise RefusedError(f"payload {e['id']} is {len(blob):#x} bytes, its slot is {n:#x}; set pad to ff, zero or base")
        tail = {"ff": b"\xff", "zero": b"\x00"}.get(pad)
        if tail is not None:
            blob += tail * (n - len(blob))
        elif base is None:
            raise RefusedError(f"payload {e['id']}: pad 'base' needs --base")
        else:
            blob += base[a + len(blob):b]
    return blob


def _tiling(regs: list, size: int, base: bytes | None) -> list[str]:
    p = []
    if base is not None and len(base) != size:
        p.append(f"I2: flash_bytes {size:#x} differs from the base image length {len(base):#x}")
    last = max((r[3] for r in regs), default=0)
    if last > size:
        p.append(f"I2: regions reach {last:#x}, the flash is {size:#x}")
    ids = [r[1] for r in regs]
    p += [f"I3: duplicate region id {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    return p + ["I3: " + m for m in reg.tiling_problems([reg.Region(r[1], r[0], r[2], r[3], "", None) for r in regs], size)]


def _relocations(regs: list, base: bytes) -> list[str]:
    where = {(r.id, r.start, r.length) for r in reg.regions_of(base) if r.kind == reg.SEALED}
    starts = {(r.start, r.length) for r in reg.regions_of(base) if r.kind == reg.SEALED}
    out = []
    for kind, rid, a, b, e in regs:
        if kind == reg.SEALED and not e.get("relocate") and (a, b - a) not in starts and (rid, a, b - a) not in where:
            out.append(f"I1: sealed region {rid} ({a:#x}+{b - a:#x}) is not where the base image has a sealed region; relocation needs 'relocate'")
    return out


def _changed_sectors(old: bytes, new: bytes) -> list[int]:
    n = max(len(old), len(new))
    return [s for s in range(0, n, man.SECTOR) if old[s:s + man.SECTOR] != new[s:s + man.SECTOR]]


def _expect(ex: dict, sectors: list[int]) -> list[str]:
    p = []
    if "changed_sectors" in ex and len(sectors) != ex["changed_sectors"]:
        p.append(f"expect: {len(sectors)} changed sector(s), declared exactly {ex['changed_sectors']}")
    if "changed_sectors_max" in ex and len(sectors) > ex["changed_sectors_max"]:
        p.append(f"expect: {len(sectors)} changed sector(s), declared at most {ex['changed_sectors_max']}")
    for f in ex.get("forbidden", []):
        s = man.num(f) // man.SECTOR * man.SECTOR
        if s in sectors:
            p.append(f"expect: forbidden sector {s:#x} would change")
    return p


def _signature(doc: dict, base: bytes | None, data: bytes) -> list[dict]:
    out = []
    for e in doc["sealed"]:
        sig = e.get("signature")
        if not sig:
            continue
        a, b = (man.num(x) for x in sig["signed_range"])
        if base is None:
            st = "unknown (no base image to compare)"
        else:
            st = "unchanged" if base[a:b] == data[a:b] else "stale-after-edit"
        out.append({"region": e["id"], "signed_range": [man.hx(a), man.hx(b)], "status": st, "carried": "sealed:" + e["hash"][7:15]})
    return out


def assemble(doc: dict, store, *, base: bytes | None = None, manifest_dir: Path = Path("."), catalogue: dict[str, dict] | None = None,
             no_base: bool = False) -> Built:
    """Build the image the manifest describes. `store` offers `ref(sha16)` returning an object with `length` and `write_into`.

    The manifest's `base` is mandatory and the base image is checked against it unconditionally. Without `base` the
    build is refused unless `no_base=True` (`--no-base`) says so explicitly; the losses are then listed in the notes."""
    bad = man.validate(doc)
    if bad:
        raise FormatError("invalid manifest: " + "; ".join(bad))
    if doc.get("pins"):
        raise RefusedError(DENIED_PINS)
    size = man.num(doc["target"]["flash_bytes"])
    out = Built(b"")
    if base is None and not no_base:
        raise RefusedError("refused:base: no base image given. Pass the base image (--base) so its hash is checked against the manifest, "
                           "or state --no-base to build without footprint, signature, relocation and protected-domain checks")
    out.notes += man.base_warnings(doc)
    if base is not None and man.base_sha256(doc) != hashlib.sha256(base).hexdigest():
        out.problems.append("base: the base image's sha256 differs from the manifest's")
    regs = _regions(doc)
    out.problems += _tiling(regs, size, base)
    if base is not None:
        out.problems += _relocations(regs, base)
    if out.problems:
        return out
    buf = bytearray(size)
    allowed: list[tuple[int, int]] = []  # byte spans the field table may change
    slots = []
    for kind, rid, a, b, e in regs:
        if kind == reg.FILL:
            buf[a:b] = bytes([man.num(e["byte"])]) * (b - a)
        elif kind == reg.COMPUTED:
            init = bytes.fromhex(e.get("init", ""))
            buf[a:a + len(init)] = init[:b - a]
            allowed.append((a, b))
        elif kind == reg.PAYLOAD:
            blob = _payload(e, a, b, base, manifest_dir)
            buf[a:b] = blob
            allowed.append((a, b))  # length words and table addresses inside the payload are computed fields
            slots.append({"region": rid, "start": man.hx(a), "slot": b - a, "sha256_16": hashlib.sha256(blob).hexdigest()[:16]})
        else:
            ref = store.ref(e["hash"][7:23])
            if ref.length != b - a:
                raise RefusedError(f"sealed {rid}: the base image's region is {ref.length:#x} bytes, the manifest says {b - a:#x}")
            ref.write_into(buf, a)
            allowed += [(man.num(o["at"]), man.num(o["at"]) + o["width"]) for o in e.get("overlay", [])]
    specs = fields_mod.load_table(doc.get("fields", "").split("/")[0] or doc["target"]["family"])
    plan = reg.plan_of(bytes(buf))
    table = fields_mod.evaluate(bytes(buf), specs, plan)
    final = fields_mod.apply(bytes(buf), specs, plan)
    stray = [i for i in range(len(buf)) if final[i] != buf[i] and not any(a <= i < b for a, b in allowed)]
    if stray:
        raise FormatError(f"the field table would change {len(stray)} byte(s) inside a sealed region (outside its declared overlay) or a fill (first {stray[0]:#x})")
    fields_mod.require_fresh(final, specs)
    sectors = _changed_sectors(base, final) if base is not None else []
    if base is not None:
        out.problems += _expect(doc.get("expect", {}), sectors)
        # A changed span inside an hdcp range always fails; inside a dangerous range it fails without a valid catalogue approval.
        verdict = protected.check_change(base, final, approvals=protected.approvals_of(doc), catalogue=catalogue)
        if not verdict.ok:
            out.problems.append(verdict.message())
        out.notes += [f"approved dangerous change: {f.text()}" for f in verdict.approved]
    else:
        out.notes.append("no base image: footprint and signature status not compared; 'expect' unchecked; protected domains not compared either "
                         "(hdcp partitions are sealed regions carried by hash, but a change inside the application cannot be seen without a base)")
    out.data = final
    out.info = {"name": doc["name"], "output_sha256": hashlib.sha256(final).hexdigest(), "size": size,
                "fields": [{"field": f.id, "offset": f.offset, "old": f"{f.stored:0{2 * f.width}x}", "new": f"{f.computed:0{2 * f.width}x}", "changed": not f.ok} for f in table],
                "slots": slots, "sealed": [{"id": e["id"], "start": e["start"], "length": e["length"], "sha256_16": e["hash"][7:23]} for e in doc["sealed"]],
                "signature": _signature(doc, base, final),
                "footprint": {"sectors": len(sectors), "offsets": [man.hx(s) for s in sectors], "expect": doc.get("expect", {})},
                "invariants": {"I1": "ok" if base is not None else "not checked (no base)", "I2": "ok", "I3": "ok", "I5": "ok (report shows hashes only)"}}
    return out
