"""PM (power-management 8051) code banks: locate, mask the HDCP key range, extract and splice back.

Hard rule: the key range's bytes are never written anywhere. Extract writes the bank with the range filled by one fixed byte;
repack copies the ORIGINAL image and overwrites only the bytes outside the range, so the key stays where it is and is never
copied into a separate file, report or log. Everything here talks in offsets and lengths. The only reads of the key range are
the sealed detectors (`pmdiscover`, `pmbank`), which return verdicts and offsets; no digest is taken over a window that holds a key range or
an unreleased bank-1 span (the hashes below are of the released, masked view).

Bank-level masking: a key mask found in one bank applies to every bank (the union), and every bank after bank 0 is masked by default
except the bytes equal to bank 0 inside the proven common region and the code reachable from its vectors and far-call stubs (`pmbank`).

Flash layout [C]: bank 0 code address c is flash 0x10080 + c, bank 1 is 0x20080 + c; each window is
0xFF80 bytes. Offset in an extracted bank file == 8051 code address, so an emulator can load it at 0.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from mstarfw.core.errors import FormatError, RefusedError
from mstarfw.image import facts, pmbank, pmdiscover

WINDOW = 0x10000 - 0x80
SIDECAR_SCHEMA = "mstarfw.pm/2"
_DATA = json.loads((Path(__file__).with_name("pm_keyranges.json")).read_text())
FILL = int(_DATA["fill_byte"])
VECTORS = (0x00, 0x03, 0x0B, 0x13, 0x1B, 0x23, 0x2B)
LOUD = ("A PM code edit sits below flash 0x30000: the USB flasher refuses those sectors and also the sector holding the trailer CRC-32, so the "
        "result CANNOT go through the USB flasher and needs an external SPI programmer (this tool never flashes). "
        "The trailer CRC-32 over [0, trailer) changes because it covers the PM banks (recomputed here). The descriptor boot-range CRC-32 covers "
        "[0x30080, ...) on every repo image and is not changed by a PM edit [C]; the preflight table is authoritative.")


def address_note(bs: list[Bank]) -> str:
    """Where code address c sits in the image: 0x10080 + c on Dell-style images, 0x11080 + c on update images like Samsung's (from the descriptor)."""
    b0 = (bs[0].flash_start - bs[0].index * 0x10000) if bs else 0x10080
    return f"file offset == 8051 code address; bank 0 flash = {b0:#x} + c, bank 1 flash = {b0 + 0x10000:#x} + c"


def sha12(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:12]


@dataclass(frozen=True)
class Bank:
    index: int
    flash_start: int  # flash offset of code address 0
    code_end: int  # first code address of the trailing 0xFF fill
    masks: tuple[tuple[int, int, str], ...] = ()  # (offset, length, label) in code addresses
    findings: tuple = ()  # pmdiscover.Finding per key-shaped region found in this bank
    scan: dict = field(default_factory=dict)  # numbers from the discovery scan (the number of windows only)
    policy: pmbank.Policy | None = None  # bank-level policy (banks after bank 0); None for bank 0

    @property
    def withheld(self) -> tuple[tuple[int, int, str], ...]:
        """Bank-level masked spans (not key ranges): unknown banked code of a later bank that is neither equal to bank 0 nor code-reachable."""
        return self.policy.withheld if self.policy else ()

    @property
    def all_masks(self) -> tuple[tuple[int, int, str], ...]:
        """Key masks plus bank-level spans: everything a released file must not contain."""
        return tuple(sorted(set(self.masks) | set(self.withheld)))

    @property
    def window(self) -> tuple[int, int]:
        return self.flash_start, self.flash_start + WINDOW


def _keylike(code: bytes, fam: dict, r: dict) -> bool:
    """True if a cached range holds key-shaped bytes (header with the required one-bit count, many distinct values). A boolean only."""
    d = fam["detector"]
    w = code[r["offset"]:r["offset"] + r["length"]]
    if len(w) != r["length"]:
        return False
    return sum(bin(x).count("1") for x in w[:d["header_len"]]) == d["header_one_bits"] and len(set(w)) >= d["min_distinct_bytes"]


MANUAL = "manual --key-range"  # label of a range the user gave: masked as well, but no proof that the bank's key area is known
SLACK = 48  # a cached exact range replaces a discovered region only if the region extends at most this far past it on each side


def _masks(code: bytes, found: list[pmdiscover.Finding], manual: tuple[tuple[int, int], ...]) -> tuple[tuple[int, int, str], ...]:
    """Cache (exact, validated against the bytes) where it explains a finding, the finding itself otherwise, plus manual ranges. Fail safe: union."""
    cached = [(r["offset"], r["length"], r["label"]) for fam in _DATA["families"] for r in fam["ranges"] if _keylike(code, fam, r)]
    out: list[tuple[int, int, str]] = []
    used: set[tuple[int, int, str]] = set()
    for f in found:
        hit = next((c for c in cached if f.offset <= c[0] and c[0] + c[1] <= f.offset + f.length and c[0] - f.offset <= SLACK
                    and f.offset + f.length - c[0] - c[1] <= SLACK), None)
        if hit:
            used.add(hit)
            out.append((hit[0], hit[1], f"{hit[2]} {f.confidence}"))
        else:
            out.append((f.offset, f.length, f"discovered key-shaped region {f.confidence}"))
    out += [c for c in cached if c not in used]
    out += [(o, n, MANUAL) for o, n in manual]
    return tuple(sorted(set(out)))


def banks(data: bytes, manual: tuple[tuple[int, int], ...] = ()) -> list[Bank]:
    """The PM banks present in `data` with the key ranges they need masked: discovered (no table needed), cached, or manual. Empty masks mean
    discovery found no key-shaped material in that bank (see `family` and the false-negative notes in pmdiscover)."""
    lays = facts.pm_layout(data)
    wins = [data[lay["code_start"]:lay["code_start"] + WINDOW] for lay in lays]
    res = pmdiscover.discover_banks(wins)
    rows = []
    for lay, code, (found, stats) in zip(lays, wins, res):
        n = (lay["bank_at"] - facts.pm_shift(data)) // 0x10000 - 1
        rows.append((n, lay["code_start"], lay["code_end"] - lay["code_start"], code, _masks(code, found, manual), found, stats))
    out = []
    for n, start, end, code, masks, found, stats in rows:
        carried = [(o, ln, f"{lab} (mask carried from bank {r[0]})") for r in rows if r[0] != n for o, ln, lab in r[4]
                   if not any(a <= o and o + ln <= a + b for a, b, _ in masks)]
        masks = tuple(sorted(set(masks) | set(carried)))
        pol = None
        if n >= 1:
            w0 = next((c for k, _, _, c, _, _, _ in rows if k == 0), None)
            pol = pmbank.analyse(n, w0, code, end, masks)
        out.append(Bank(n, start, end, masks, tuple(found), stats, pol))
    return out


def family(bs: list[Bank]) -> str | None:
    """The cached family id when every bank's masks come from the cache (informational; discovery needs no family)."""
    ids = {fam["id"] for fam in _DATA["families"] if all(any(m[2].startswith(r["label"]) for m in b.masks for r in fam["ranges"]) for b in bs)}
    return sorted(ids)[0] if bs and ids else None


def key_masked(b: Bank) -> bool:
    """True when the tool itself knows where this bank's key area is: a mask from discovery or the cache. A range the user gave does not count."""
    return any(not m[2].startswith(MANUAL) for m in b.masks)


def need_masks(bs: list[Bank]) -> None:
    """Refuse to write or take back a bank whose key area is not known: such a file could hold the key. There is no option that changes this."""
    if not bs:
        raise FormatError("no PM bank found (both 64 KiB windows after 0x10000 and 0x20000 are blank or absent)")
    empty = [b for b in bs if not key_masked(b)]
    if empty:
        nums = "; ".join(f"bank {b.index}: {b.scan['windows']} windows scanned" for b in empty)
        raise RefusedError(f"the key area of this standby program is not known: the search found no key-shaped material in {len(empty)} bank(s) ({nums}), and a key it "
                           f"cannot see (shorter than {pmdiscover.W} bytes, encoded or low-entropy) would end up in the file. Nothing was written. `mstarfw pm info` and "
                           "`mstarfw pm mirror` still describe the banks, and the main program and all open partitions can be read with `mstarfw extract`")


def inside(masks, lo: int, hi: int) -> bool:
    return any(lo < o + n and o < hi for o, n, _ in masks)


def spans(masks, size: int) -> list[tuple[int, int]]:
    """The unmasked [start, end) spans of a window of `size` bytes (range arithmetic only)."""
    cuts, pos = [], 0
    for o, n, _ in sorted(masks):
        if o > pos:
            cuts.append((pos, o))
        pos = max(pos, o + n)
    if pos < size:
        cuts.append((pos, size))
    return cuts


def masked_bank(data: bytes, b: Bank) -> bytes:
    """The bank window with every masked range (key ranges and, after bank 0, the bank-level spans) replaced by the fill byte.
    Masked bytes are sliced away, never copied."""
    buf = bytearray(WINDOW)
    ms = b.all_masks
    for s, e in spans(ms, WINDOW):
        buf[s:e] = data[b.flash_start + s:b.flash_start + e]
    for o, n, _ in ms:
        buf[o:o + n] = bytes([FILL]) * n
    return bytes(buf)


def check_covered(base: bytes, doc: dict) -> None:
    """Refuse a sidecar that does not cover what discovery now sees in the base image (an old or hand-edited pm.json). Offsets only."""
    manual = tuple((m["offset"], m["length"]) for m in doc.get("manual_ranges", []))
    now = banks(base, manual)
    need_masks(now)
    have = {it["bank"]: [(m["offset"], m["offset"] + m["length"]) for m in it["masked"]] for it in doc["banks"]}
    for b in now:
        for o, n, _ in b.all_masks:
            if not any(s <= o and o + n <= e for s, e in have.get(b.index, [])):
                raise RefusedError(f"bank {b.index}: discovery finds a key-shaped range at {o:#x}+{n} that the sidecar does not mask; re-run `pm extract` "
                                   "with this version (nothing written)")


def vectors(code: bytes) -> list[dict]:
    out = []
    for v in VECTORS:
        op = code[v]
        tgt = int.from_bytes(code[v + 1:v + 3], "big") if op == 0x02 else None
        out.append({"vector": f"{v:#06x}", "ljmp_target": f"{tgt:#06x}" if tgt is not None else None, "opcode": f"{op:02x}"})
    return out


def discovery_doc(b: Bank) -> dict:
    """What discovery saw in one bank: the detection floor, the number of windows scanned and, per finding, offsets, a tag and a signal count (no statistic)."""
    return {"floor_bytes": pmdiscover.W, "windows": b.scan.get("windows"), "findings": [f.as_dict() for f in b.findings]}


def info(data: bytes, manual: tuple[tuple[int, int], ...] = ()) -> list[dict]:
    res = []
    for b in banks(data, manual):
        s, e = b.window
        res.append({"bank": b.index, "flash_start": s, "flash_end": e, "code_end": b.code_end, "used_bytes": b.code_end, "released_sha12": sha12(masked_bank(data, b)),
                    "masked": [{"offset": o, "length": n, "label": lab} for o, n, lab in b.masks], "key_range_known": key_masked(b),
                    "bank_policy": b.policy.as_dict() if b.policy else None, "discovery": discovery_doc(b), "vectors": vectors(masked_bank(data, b)), "compile_stamp": None})
    return res


def blanked_sha256(base: bytes, items: list[tuple[int, list[tuple[int, int]]]]) -> str:
    """sha256 of `base` with every masked range (flash start, [(offset, length)]) overwritten by the fill byte: binds a sidecar to its base image
    without hashing a key range or an unreleased bank-1 span. (Every other byte of the image is covered, as the old whole-file hash did.)"""
    buf = bytearray(base)
    for fs, ms in items:
        for o, n in ms:
            buf[fs + o:fs + o + n] = bytes([FILL]) * n
    return hashlib.sha256(buf).hexdigest()


def sidecar(data: bytes, bs: list[Bank], base_name: str, manual: tuple[tuple[int, int], ...] = ()) -> tuple[dict, dict[str, bytes]]:
    need_masks(bs)
    files, items = {}, []
    for b in bs:
        fname = f"pm_bank{b.index}.bin"
        mb = masked_bank(data, b)
        files[fname] = mb
        items.append({"bank": b.index, "file": fname, "flash_start": b.flash_start, "window_length": WINDOW, "code_end": b.code_end,
                      "masked_file_sha12": sha12(mb),
                      "masked": [{"offset": o, "length": n, "label": lab, "kind": "key" if (o, n, lab) in b.masks else "bank-level"} for o, n, lab in b.all_masks],
                      "key_masked_bytes": sum(n for _, n, _ in b.masks), "bank_policy": b.policy.as_dict(offsets=True) if b.policy else None,
                      "discovery": discovery_doc(b)})
    blank = blanked_sha256(data, [(b.flash_start, [(o, n) for o, n, _ in b.all_masks]) for b in bs])
    doc = {"schema": SIDECAR_SCHEMA, "source": {"name": base_name, "length": len(data), "masked_sha256": blank},
           "fill_byte": FILL, "family": family(bs), "key_range_known": True,
           "manual_ranges": [{"offset": o, "length": n} for o, n in manual], "address_note": address_note(bs),
           "bank_level_masking": "bank 0: key masks only; later banks: key masks plus every span that is neither equal to bank 0 inside the mirror-proven common region nor code-reachable from the vectors and far-call stubs",
           "banks": items}
    return doc, files


def load_sidecar(text: str) -> dict:
    doc = json.loads(text)
    if doc.get("schema") != SIDECAR_SCHEMA:
        raise FormatError(f"sidecar schema is {doc.get('schema')!r}, expected {SIDECAR_SCHEMA!r}; re-run `pm extract` (schema /2 adds bank-level masking and drops the whole-bank hashes)")
    return doc


@dataclass(frozen=True)
class Splice:
    data: bytes
    changed: list[dict]  # per bank: offsets of changed code addresses as runs (start, length)


def splice(base: bytes, doc: dict, edited: dict[int, bytes]) -> Splice:
    """Copy `base` and overwrite the unmasked bytes of each edited bank. Refuses on a hash mismatch, a wrong size, or any edit inside a mask."""
    blank = blanked_sha256(base, [(it["flash_start"], [(m["offset"], m["length"]) for m in it["masked"]]) for it in doc["banks"]])
    if blank != doc["source"]["masked_sha256"] or len(base) != doc["source"]["length"]:
        raise RefusedError("--base is not the image the extract came from (masked sha256 or length differs from the sidecar)")
    out = bytearray(base)
    runs = []
    for item in doc["banks"]:
        n, fs = item["bank"], item["flash_start"]
        ed = edited.get(n)
        if ed is None:
            continue
        if len(ed) != item["window_length"]:
            raise RefusedError(f"bank {n}: edited file is {len(ed)} bytes, the window is {item['window_length']}; the size cannot change")
        masks = [(m["offset"], m["length"], m["label"]) for m in item["masked"]]
        for o, ln, lab in masks:
            span = ed[o:o + ln]
            bad = [o + i for i, x in enumerate(span) if x != doc["fill_byte"]]
            if bad:
                raise RefusedError(f"bank {n}: the edit touches masked range {o:#x}+{ln} ({lab}) at {len(bad)} offsets starting {bad[0]:#x}; "
                                   "the masked range must stay filled with the fill byte, the key stays untouched in the base image")
        bank_runs, cur = [], None
        for s, e in spans(masks, item["window_length"]):
            for i in range(s, e):
                if out[fs + i] != ed[i]:
                    out[fs + i] = ed[i]
                    if cur and cur[0] + cur[1] == i:
                        cur[1] += 1
                    else:
                        cur = [i, 1]
                        bank_runs.append(cur)
        runs.append({"bank": n, "runs": [(a, b) for a, b in bank_runs], "bytes": sum(b for _, b in bank_runs)})
    return Splice(bytes(out), runs)


def diff(a: bytes, b: bytes, manual: tuple[tuple[int, int], ...] = ()) -> list[dict]:
    """Per bank: differing code addresses outside the masked ranges (as runs) and a yes/no for each masked range (never its bytes)."""
    ba, bb = {x.index: x for x in banks(a, manual)}, {x.index: x for x in banks(b, manual)}
    res = []
    for n in sorted(set(ba) | set(bb)):
        if n not in ba or n not in bb:
            res.append({"bank": n, "present_in": "first" if n in ba else "second", "runs": [], "bytes": 0, "masked": []})
            continue
        masks = sorted(set(ba[n].masks) | set(bb[n].masks))
        wa, wb = a[ba[n].flash_start:ba[n].flash_start + WINDOW], b[bb[n].flash_start:bb[n].flash_start + WINDOW]
        runs, total = [], 0
        for s, e in spans(masks, WINDOW):
            i = s
            while i < e:
                if wa[i] != wb[i]:
                    j = i
                    while j < e and wa[j] != wb[j]:
                        j += 1
                    runs.append((i, j - i))
                    total += j - i
                    i = j
                else:
                    i += 1
        res.append({"bank": n, "present_in": "both", "runs": runs, "bytes": total,
                    "masked": [{"offset": o, "length": ln, "label": lab, "equal": wa[o:o + ln] == wb[o:o + ln]} for o, ln, lab in masks],
                    "key_range_known": all(key_masked(x) for x in (ba[n], bb[n]))})
    return res
