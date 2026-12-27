"""Image safety linter: reads an image and reports which integrity facts hold. Never modifies anything.

Facts used:
  * The loader's ONLY boot-time check is the CRC-32 over [prefix, desc+0x0c) against desc+0x14 (Dell stock:
    [0x30080, 0x15e474), 0xEFE7399D). A mismatch loops forever in stage 2 [C].
  * The trailer CRC-32 (big endian, over [0, trailer position)) is not read by the loader [C]; the application
    may use it [U]. Every partition ends with a CRC-16 (0x8005, seed 0); compressed ones also carry
    u32 size, BE EF [C].
  * The Dell updater compares the 16-bit byte sum of the chip read-back with the 16-bit byte sum of the file [C]
    and verifies an ECDSA P-521 signature over [0, 0x2c2264) before flashing [C]. We never touch it.
  * Nothing below 0x30000 should be written; partition 0109 (Secure R2) is off limits [doc, fwtool layout].
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from mstarfw.core import containers, trailer
from mstarfw.image import layout, modelid, raw8051
from mstarfw.image.access import NEVER_OPEN
from mstarfw.image.layout import (FAIL, FLASH_SIZE, INFO, OK, SECTOR, SECURE_R2, SIGNED_END, WARN, WRITE_FLOOR, Layout)  # noqa: F401
from mstarfw.core.checksums import crc16_partition, crc32_boot, sum16  # noqa: F401  (sum16 re-exported)
from mstarfw.codecs import deflate
from mstarfw.image.model import SUSPECT_SIGNATURE_MIN

STOCK_BOOT_CRC = 0xEFE7399D
_RANK = {OK: 0, INFO: 0, WARN: 1, FAIL: 2}


@dataclass
class Finding:
    level: str
    code: str
    message: str
    tag: str = ""  # [C] / [I] / [U]

    def as_dict(self) -> dict:
        return {"level": self.level, "code": self.code, "message": self.message, "tag": self.tag}


@dataclass
class Report:
    size: int
    sha256: str
    findings: list[Finding]
    layout: Layout
    sum16: int
    diff: dict | None = None

    @property
    def exit_code(self) -> int:
        return max((_RANK[f.level] for f in self.findings), default=0)

    def as_dict(self) -> dict:
        lay = self.layout
        out = {
            "size": self.size, "sha256": self.sha256, "sum16": f"{self.sum16:04x}", "exit_code": self.exit_code,
            "layout": {"prefix": lay.prefix, "table_at": lay.table_at, "descriptor_at": lay.descriptor_at,
                       "trailer_at": lay.trailer_at, "boot_checked_range": list(lay.boot_range) if lay.boot_range else None},
            "findings": [f.as_dict() for f in self.findings],
        }
        if self.diff is not None:
            out["against"] = self.diff
        return out


longest_hex_run = trailer.hex_run  # the 264-character string of the real Dell trailer, not the first run it meets


def _scan_layout(data: bytes, add) -> Layout:
    lay = layout.scan(data)
    for note in lay.notes:
        add(*note)
    return lay


def _check_descriptor(data: bytes, lay: Layout, add, dell: bool) -> None:
    d, pre = lay.desc, lay.prefix
    start, end = d[0], d[3]
    if start != pre:
        add(WARN, "descriptor-prefix", f"descriptor prefix {start:#x} differs from table position - 0x2000 ({pre:#x})", "[I]")
    if not pre + containers.PREFIX_LENGTH < end <= len(data):
        add(FAIL, "descriptor-end", f"descriptor image end {end:#x} is outside the {len(data):#x}-byte image", "[C]")
        return
    got = crc32_boot(data[start:end])
    rng = f"[{start:#x}, {end:#x})"
    if got == d[5]:
        extra = "" if not dell else " (the stock value)" if got == STOCK_BOOT_CRC else " (not the stock value; expected for a changed application)"
        add(OK, "boot-crc32", f"boot CRC-32 over {rng} = {got:#010x} matches the descriptor{extra}", "[C]")
    else:
        add(FAIL, "boot-crc32", f"boot CRC-32 over {rng} is {got:#010x} but the descriptor holds {d[5]:#010x}: "
            "the loader loops forever in stage 2 and the monitor does not boot", "[C]")
    if rng and (start, end) != (0x30080, 0x15E474):
        add(INFO, "boot-range", f"boot-checked range is {rng}" + ("; the stock Dell range is [0x30080, 0x15e474)" if dell else ""), "[C]")


def _check_application(data: bytes, lay: Layout, add) -> None:
    d = lay.desc
    start, end = lay.prefix + containers.PREFIX_LENGTH, d[3]
    if not start < end - 6 <= len(data):
        return
    region = data[start:end - 6]
    try:
        content, used = deflate.inflate(region)
    except Exception as e:  # noqa: BLE001 - any inflate failure is a finding
        add(FAIL, "app-inflate", f"the compressed application does not inflate: {e}", "[C]")
        return
    problems = []
    size = struct.unpack_from("<I", data, end - 6)[0]
    # Stage 2 takes the length from the slot, ignores the inflate result and stops at the final block: a stream that
    # ends before the end field, with the slot's size word still equal to the inflated length, is a shrunk application
    # with a dead tail, not a broken one.
    dead = len(region) - used
    if used != len(region) and size != len(content):
        problems.append(f"stream ends {dead} bytes before the end field")
    if size != len(content):
        problems.append(f"size field {size} != inflated {len(content)}")
    if problems:
        add(FAIL, "app-inflate", "application: " + "; ".join(problems), "[C]")
    elif dead:
        add(WARN, "app-inflate", f"application inflates ({used} -> {len(content)} bytes) and its size field matches; the stream ends {dead} "
            "bytes before the end field (dead tail, stage 2 reads the length from the slot)", "[C]")
    else:
        add(OK, "app-inflate", f"application inflates ({len(region)} -> {len(content)} bytes) and its size field matches", "[C]")
    # The loader ignores the inflate result and jumps anyway, so a bad stream crashes.


def _check_header_partitions(data: bytes, lay: Layout, add, held: list[str]) -> None:
    """Partitions whose length is carried in a 16-byte header (table length unset): bounds and inflate."""
    for q in lay.quirks:
        if q["kind"] != "header-length":
            continue
        name = q["id"]
        if not q["fits"]:
            add(FAIL, f"part-{name}-bounds", f"partition {name} (header-carried length {q['stream_length']}) runs past the image", "[C]")
            continue
        if int(name, 16) in NEVER_OPEN:
            held.append(name)
            continue
        try:
            content, used = deflate.inflate(data[q["stream_at"]:q["end"]])
        except Exception as ex:  # noqa: BLE001
            add(FAIL, f"part-{name}", f"partition {name}: stream does not inflate: {ex}", "[C]")
            continue
        slack = q["stream_length"] - used
        add(OK if 0 <= slack < 16 else WARN, f"part-{name}",
            f"partition {name} (length from its 16-byte header): stream inflates to {len(content)} bytes; {slack} header-counted bytes follow the stream", "[C]")


def _check_partitions(data: bytes, lay: Layout, add) -> None:
    held: list[str] = []
    if not lay.entries:
        return
    _check_header_partitions(data, lay, add, held)
    ordered = sorted(lay.entries, key=lambda e: e.address)
    end = lay.desc[3]
    for e in ordered:
        name = f"{e.ident:04x}"
        if e.address < end or e.address + e.length > len(data):
            add(FAIL, f"part-{name}-bounds", f"partition {name} at {e.address:#x} length {e.length} is out of the image", "[C]")
            continue
        raw = data[e.address:e.address + e.length]
        compressed = bool(e.flags & containers.FLAG_COMPRESSED)
        crc_ok = len(raw) >= 2 and crc16_partition(raw[:-2]) == int.from_bytes(raw[-2:], "big")
        opaque = e.ident in containers.OPAQUE_IDS
        if compressed and e.ident in NEVER_OPEN and not opaque:
            held.append(name)
            add(OK if crc_ok else FAIL, f"part-{name}", f"partition {name}: CRC-16 {'good' if crc_ok else 'bad'}; not inflated (held back)", "[C]")
        elif compressed and not opaque:
            try:
                content, used = deflate.inflate(raw)
            except Exception as ex:  # noqa: BLE001
                add(FAIL, f"part-{name}", f"partition {name}: stream does not inflate: {ex}", "[C]")
                continue
            tail = raw[used:]
            bad = []
            if len(tail) < 8 or struct.unpack_from("<I", tail)[0] != len(content):
                bad.append("size field")
            if tail[4:6] != b"\xbe\xef":
                bad.append("BE EF marker")
            if not crc_ok:
                bad.append("CRC-16")
            if bad:
                add(FAIL, f"part-{name}", f"partition {name}: bad {', '.join(bad)}", "[C]")
            else:
                add(OK, f"part-{name}", f"partition {name}: stream, size field, BE EF and CRC-16 all good ({len(content)} bytes inflated)", "[C]")
        else:
            # Raw and opaque partitions: only the CRC-16 trailer can be checked; nothing is decoded or shown.
            level = OK if crc_ok else WARN
            what = "CRC-16 good" if crc_ok else "CRC-16 does not match (raw partitions are not all CRC-terminated [U])"
            add(level, f"part-{name}", f"partition {name} ({'opaque' if opaque else 'raw'}): {what}", "[C]" if crc_ok else "[U]")
    if held:
        add(INFO, "held-back", f"partition(s) {', '.join(held)} held back, not inflated: sealed partition id. Their CRC-16 is still computed where the table gives a length", "[C]")
    for a, b in zip(ordered, ordered[1:]):
        if a.address + a.length != b.address:
            add(FAIL, "part-packing", f"partitions {a.ident:04x} and {b.ident:04x} are not packed back to back", "[C]")
            break
    last = ordered[-1]
    if lay.trailer_at != last.address + last.length:
        add(FAIL, "trailer-position", f"descriptor trailer position {lay.trailer_at:#x} != end of last partition "
            f"{last.address + last.length:#x}", "[C]")


def _check_trailer(data: bytes, lay: Layout, add, dell: bool) -> None:
    t = lay.trailer_at
    if t is None or t + 4 > len(data):
        add(FAIL, "trailer-crc32", "no room for the trailer CRC-32 in the image", "[C]")
        return
    at = trailer.whole_file(data, t, lay.quirks)
    if at is not None:
        whole, there = crc32_boot(data[:at]), int.from_bytes(data[at:], "big")
        if whole == there:
            add(OK, trailer.WHOLE_FILE, f"CRC-32 of the whole file ({whole:#010x}, in the last four bytes) matches. It is a plain checksum, not a signature. "
                "Who checks it is unknown [U]", "[C]")
        else:
            add(WARN, trailer.WHOLE_FILE, f"the CRC-32 of the whole file is {whole:#010x}, the last four bytes hold {there:#010x}: the file was changed without "
                "it. `mstarfw fixcrc` can rewrite it. Who checks it is unknown [U]", "[C]")
    got = crc32_boot(data[:t])
    stored = int.from_bytes(data[t:t + 4], "big")
    if got == stored:
        add(OK, "trailer-crc32", f"trailer CRC-32 over [0, {t:#x}) = {got:#010x} matches", "[C]")
    elif stored == 0 and not longest_hex_run(data[t + 4:t + 4 + 4096]) >= SUSPECT_SIGNATURE_MIN:
        add(INFO, "trailer-crc32", f"no trailer CRC-32 is stored (the field is zero; computed would be {got:#010x}) and no signature-like string "
            "follows: signature none [C]. Nothing is recomputed here", "[C]")
    else:
        add(WARN, "trailer-crc32", f"trailer CRC-32 over [0, {t:#x}) is {got:#010x}, stored {stored:#010x}. The loader does not read "
            "it [C]; whether the application does is [U]", "[C]")
    sig = longest_hex_run(data[t + 4:t + 4 + 4096])
    if sig >= SUSPECT_SIGNATURE_MIN:
        who = ("probably an ECDSA signature the Dell updater verifies over [0, 0x2c2264) [C for stock]" if dell else
               "probably a signature that the maker's updater checks [U]")
        add(INFO, "possible-signature", f"a {sig}-character hex string follows the trailer CRC: {who}. Any change to this image invalidates it; "
            "it is never recomputed here", "[I]")
    elif len(data) < FLASH_SIZE and len(data) == t + 4:
        tail = ("The Dell signature check does not apply to it; whether its own updater verifies anything beyond the CRCs is [U]. "
                "The 16 MiB read-back sum rule and the Dell signed range [0, 0x2c2264) are Dell facts, not known for this image" if dell else
                "Whether its updater verifies anything beyond the CRCs is [U]")
        add(INFO, "update-package", "update package: the file ends at the trailer CRC-32 and no signature-like string follows. " + tail, "[C] layout, [U] updater")


def _check_size(data: bytes, lay: Layout, add, dell: bool) -> None:
    n = len(data)
    if n > FLASH_SIZE:
        chip = "the 16 MiB MX25L12835F flash" if dell else "16 MiB, the largest flash this tool handles"
        add(FAIL, "image-size", f"image is {n} bytes, larger than {chip} ({FLASH_SIZE})", "[C]")
    elif n == FLASH_SIZE:
        add(OK, "image-size", "image is exactly the 16 MiB flash size", "[C]")
    else:
        add(INFO, "image-size", f"image is {n} bytes, smaller than the 16 MiB flash (an update package or a trimmed image; "
            "a flash dump is 16777216 bytes)", "[C]")
    s = sum16(data)
    rule = "; Dell's updater requires the chip read-back sum over the same length to equal it (3 failed tries = FAIL)" if dell else ""
    add(INFO, "sum16", f"16-bit byte sum of the file = {s:#06x}{rule}", "[C]")


def _diff_runs(a: bytes, b: bytes, max_runs: int | None = None) -> list[tuple[int, int]]:
    """Maximal runs [start, end) where a and b differ; bytes past the shorter image count as different."""
    n = max(len(a), len(b))
    m = min(len(a), len(b))
    runs: list[tuple[int, int]] = []
    i = 0
    block = 4096
    while i < m:
        if a[i:i + block] == b[i:i + block]:
            i += block
            continue
        for j in range(i, min(i + block, m)):
            if a[j] != b[j]:
                if runs and runs[-1][1] == j:
                    runs[-1] = (runs[-1][0], j + 1)
                else:
                    runs.append((j, j + 1))
        i += block
    if n > m:
        if runs and runs[-1][1] == m:
            runs[-1] = (runs[-1][0], n)
        else:
            runs.append((m, n))
    return runs


def _overlap(runs: list[tuple[int, int]], lo: int, hi: int) -> int:
    return sum(max(0, min(e, hi) - max(s, lo)) for s, e in runs)


def compare(original: bytes, modified: bytes, add, lay_orig: Layout | None = None, dell: bool = True) -> dict:
    """Findings about what changed between `original` and `modified` (the one being linted)."""
    runs = _diff_runs(original, modified)
    changed = sum(e - s for s, e in runs)
    info = {"changed_bytes": changed, "runs": len(runs), "ranges": [[s, e] for s, e in runs]}
    if len(original) != len(modified):
        add(WARN, "against-size", f"image sizes differ: original {len(original)}, this {len(modified)}", "[C]")
    if not runs:
        add(OK, "against", "identical to the original", "[C]")
        return info
    add(INFO, "against", f"{changed} bytes differ in {len(runs)} runs", "[C]")
    lay = lay_orig or _scan_layout(original, lambda *a: None)
    if (n := _overlap(runs, 0, WRITE_FLOOR)):
        add(FAIL, "against-below-0x30000", f"{n} changed bytes below 0x30000 (stage 1, stage 2, PM code, descriptor): "
            "never write there; these have no integrity check at all [C]", "[C]")
    br = lay.boot_range
    if br and (n := _overlap(runs, max(br[0], 0), br[1])):
        add(WARN, "against-boot-checked", f"{n} changed bytes inside the boot-checked range [{br[0]:#x}, {br[1]:#x}): the descriptor "
            "CRC-32 must be consistent (see boot-crc32) or the monitor does not boot", "[C]")
    for e in lay.entries:
        if e.ident == SECURE_R2 and (n := _overlap(runs, e.address, e.address + e.length)):
            add(FAIL, "against-0109", f"{n} changed bytes inside Secure R2 partition 0109 [{e.address:#x}, {e.address + e.length:#x}): "
                "off limits", "[C]")
    if lay.trailer_at is not None and (n := _overlap(runs, 0, SIGNED_END)):
        msg = ("the range the Dell updater's signature covers: the updater will refuse this image; flashing by ISP does not use it [C]" if dell else
               "the range a Dell UP2718Q signature would cover; what this image's updater checks is not known [U]")
        add(WARN, "against-signature", f"{n} changed bytes inside [0, 0x2c2264), {msg}", "[C]")
    return info


def lint(data: bytes, against: bytes | None = None) -> Report:
    from mstarfw.core.io import sha256

    findings: list[Finding] = []

    def add(level, code, msg, tag=""):
        findings.append(Finding(level, code, msg, tag))

    if raw8051.detect(data):  # an older MStar 8051 scaler flash image: no descriptor, no partition table, nothing to check as MStar
        d = raw8051.describe(data) or {}
        add(INFO, "raw-8051-image", f"{raw8051.NOTE}: {d.get('windows')} windows of 0x10000, common area 0x0..{d.get('common_head', 0):#x} in every window; "
            "the MStar container checks (partition table, descriptor, CRCs) do not apply", "[C]")
        s = sum16(data)
        add(INFO, "sum16", f"16-bit byte sum of the file = {s:#06x}", "[C]")
        return Report(len(data), sha256(data), findings, Layout(), s, None)
    lay = _scan_layout(data, add)
    dell = modelid.is_up2718q(data) or (against is not None and modelid.is_up2718q(against))
    _check_size(data, lay, add, dell)
    if lay.desc is not None:
        _check_descriptor(data, lay, add, dell)
        if lay.prefix is not None and findings and not any(f.code == "descriptor-end" and f.level == FAIL for f in findings):
            _check_application(data, lay, add)
            _check_partitions(data, lay, add)
            _check_trailer(data, lay, add, dell)
    diff = None
    if against is not None:
        diff = compare(against, data, add, dell=dell)
    return Report(len(data), sha256(data), findings, lay, sum16(data), diff)
