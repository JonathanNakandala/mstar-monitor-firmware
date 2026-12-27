"""Toolchain evidence in a firmware image (`mstarfw toolchain`). Pure, offline, read only.

Scans the boot and PM area, the inflated application and every readable partition for strings that name the compiler, library, RTOS or build:
`GCC: (...) x.y.z` (.comment), DWARF producers, clang/LLVM, Keil C51 / SDCC markers, libgcc/newlib/uClibc/glibc/zlib, ThreadX/eCos/FreeRTOS/uC-OS,
build dates and MStar SDK stamps. A finding is only the matched text (at most MAXLEN bytes), its kind, offset, partition and evidence tag:
[C] read from the bytes, [I] inferred from a code idiom, [U] looked for and not found.

What is not read is the shared list of `image.leftout`: closed partitions, the closed areas of the application, the recorded key areas of the standby
program (and a standby bank closed as a whole beside one with a record). The place where the Dell keeps its key area (0x2520..0x264f of a bank) is
skipped in every file besides. `scan` returns the list. Images that are not MStar containers (Realtek, hub, PD, HID images) are scanned as one raw region.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from mstarfw import protected
from mstarfw.core.errors import MstarfwError
from mstarfw.image import access, bootareas, facts, leftout, search
from mstarfw.image import layout as layout_mod
from mstarfw.image.leftout import Area
from mstarfw.image.model import FirmwareImage

MAXLEN = 120
PM_KEY_RANGE = (0x2520, 0x2650)  # PM key blob, masked wherever it sits in the boot area
KEY_PLACE = "place where the Dell keeps its key area, skipped in every file"
P = rb"[ -~]"  # printable ASCII

PATTERNS: tuple[tuple[str, re.Pattern[bytes], str], ...] = (
    ("gcc", re.compile(rb"GCC: \(" + P + rb"{2,60}?\)(?: ?\d+\.\d+(?:\.\d+)?" + P + rb"{0,24})?"), "[C]"),
    ("dwarf-producer", re.compile(rb"GNU (?:C|C\+\+|C99|C11|AS|Assembler)(?: [A-Za-z0-9+]+)? \d+\.\d+(?:\.\d+)?" + P + rb"{0,100}"), "[C]"),
    ("clang", re.compile(rb"(?:clang|LLVM|Apple LLVM)[ -]version " + P + rb"{1,60}|Linker: LLD " + P + rb"{1,30}"), "[C]"),
    ("keil-c51", re.compile(rb"(?:C51 COMPILER V|A51 MACRO ASSEMBLER A?V?|L51 LINKER/LOCATER V|LX51 LINKER/LOCATER V|Keil Software|KEIL C51)" + P + rb"{0,40}"), "[C]"),
    ("sdcc", re.compile(rb"SDCC" + P + rb"{0,40}|sdcc " + P + rb"{1,30}"), "[C]"),
    ("libc", re.compile(rb"(?:newlib|Newlib|uClibc|uclibc|musl|glibc|GNU C Library|libgcc|libstdc\+\+|dietlibc)" + P + rb"{0,50}"), "[C]"),
    ("zlib", re.compile(rb"(?:inflate|deflate) \d\.\d+(?:\.\d+)? Copyright" + P + rb"{0,40}|zlib \d\.\d+(?:\.\d+)?"), "[C]"),
    ("rtos", re.compile(rb"(?:ThreadX|Azure RTOS|eCos|FreeRTOS|uC/OS-?I{0,3}|uCOS-?I{0,3}|Nucleus PLUS|MicroC/OS|embOS|RT-Thread|VxWorks|uClinux|Linux version|Zephyr|MSOS|MStar OS|MsOS)" + P + rb"{0,40}"), "[C]"),
    ("library", re.compile(rb"(?:lwIP|FatFs|FATFS|Mbed ?TLS|mbedtls|OpenSSL|wolfSSL|LibTomCrypt|libpng|FreeType|libjpeg|Independent JPEG Group)" + P + rb"{0,40}"), "[C]"),
    ("compiler-flag", re.compile(rb"(?<![A-Za-z0-9_])(?:-O[0-3sg]|-march=[a-z0-9_]+|-mcpu=[a-z0-9_]+|-mno-[a-z-]+|-ffunction-sections|-fdata-sections|-fno-[a-z-]+)(?![A-Za-z0-9_])"), "[C]"),
    ("mstar-sdk", re.compile(rb"(?:FW|SDA)/ ?" + P + rb"{2,30}|MST9[A-Z]\d ?\.[A-Z]{2,4}\.[A-Za-z0-9]+\.\d+|MSTAR SEMICONDUCTOR" + P + rb"{0,30}|MStar Semiconductor" + P + rb"{0,30}|MBoot" + P + rb"{0,30}"), "[C]"),
    ("build-date", re.compile(facts.MONTHS + rb" +\d{1,2} 20\d\d(?: \d\d:\d\d:\d\d)?"), "[C]"),
    ("build-date", re.compile(rb"20\d\d[-/.]\d\d[-/.]\d\d[ _]\d\d:\d\d:\d\d"), "[C]"),
    ("source-path", re.compile(rb"(?:[A-Za-z]:)?[/\\]" + P + rb"{3,100}?\.(?:c|h|S|cpp|cc)(?=\x00|[^ -~]|$)"), "[C]"),
)
# 8051 start-up idioms [I]: Keil STARTUP.A51 clears IDATA (`mov r0,#IDATALEN-1; clr a; mov @r0,a; djnz r0`), then clears XDATA with the R7/R6 double
# DJNZ loop, sets SP and LJMPs to ?C_START. The first two steps alone are shared by other C51-family start files (SDCC crt0), so they are reported weaker.
IDIOMS = (
    ("keil-c51", re.compile(rb"\x78[\x7f\xff]\xe4\xf6\xd8\xfd.{0,12}?\x90..\x7f.\x7e.\xe4\xf0\xa3\xdf\xfc\xde\xfa.{0,16}?\x75\x81.\x02", re.S), "start-up code matches Keil STARTUP.A51 (IDATA clear, XDATA clear loop, SP, LJMP ?C_START)"),
    ("c51-family", re.compile(rb"\x78[\x7f\xff]\xe4\xf6\xd8\xfd"), "8051 IDATA-clear start-up loop (Keil, SDCC and others share it)"),
)


@dataclass(frozen=True)
class Finding:
    kind: str
    text: str
    offset: int
    partition: str
    evidence: str

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def _boot(data: bytes, prefix: int) -> tuple[bytes, list[Area]]:
    """The start-up area with its key areas masked, and those areas."""
    spans = [s for s in access.image_access(data).spans if s[0] < prefix and not s[2].startswith("partition")]
    ranges = bootareas.ranges_of("", data=data) if not spans else []  # a file known by its layout
    spans += [(r.start or 0, r.end or 0, r.id) for r in bootareas.records(ranges)] + [(c.start, c.end, c.what) for c in [*bootareas.bank_gaps(prefix, ranges), *bootareas.unlisted_version(data)]]
    areas = leftout.of_spans(data, spans)
    lo, hi = PM_KEY_RANGE
    for base in (0, 0x10000, 0x11000, 0x20000, 0x21000):  # the key area is relative to a bank; mask each candidate position
        if base + lo < prefix:
            areas.append(Area(leftout.FILE, base + lo, min(base + hi, prefix), KEY_PLACE, leftout.CAUTION))
    boot = bytearray(data[:prefix])
    for a in areas:
        boot[a.start : a.end] = b"\xff" * len(boot[a.start : a.end])
    return bytes(boot), sorted(a for a in areas if not any(a is not o and o.start <= a.start and a.end <= o.end for o in areas))


def regions(data: bytes) -> tuple[list[tuple[str, bytes]], bool, list[Area]]:
    """(label, bytes) regions that may be scanned, whether the image parsed as MStar, and what is left out."""
    try:
        img = FirmwareImage.view_of(data)
    except MstarfwError:
        lay = layout_mod.scan(data)
        if lay.prefix is None or not lay.entries:
            return [("raw", data)], False, []
        spans = access.closed_spans(lay, protected.hdcp_partition_ids() | access.NEVER_OPEN)  # damaged: as stored, without its closed places
        boot, areas = _boot(data, lay.prefix)
        clean = access.masked(boot + data[len(boot) :], spans)
        return [("raw", clean)], False, sorted(areas + leftout.of_spans(data, spans))
    boot, areas = _boot(data, img.prefix)
    out = [("boot-and-pm", boot)] + [(r.name.removeprefix("part "), r.data) for r in search.regions(img) if r.name != search.BOOT]
    return out, True, sorted(areas + [a for a in leftout.of_file(img) if a.space == leftout.APPLICATION or a.start >= img.app_start])


def scan(data: bytes, *, max_paths: int = 40) -> dict[str, Any]:
    """{'findings': [Finding], 'counts', 'parsed', 'left_out': [Area]}; findings deduplicated by (kind, text) with the first offset kept."""
    regs, parsed, left_out = regions(data)
    seen: dict[tuple[str, str], Finding] = {}
    counts: dict[tuple[str, str], int] = {}
    for label, blob in regs:
        for kind, pat, ev in PATTERNS:
            for m in pat.finditer(blob):
                text = m.group()[:MAXLEN].decode("latin-1")
                if kind == "source-path":
                    text = text.rsplit("/", 1)[0] if "/" in text else text.rsplit("\\", 1)[0]  # directory only
                key = (kind, text)
                counts[key] = counts.get(key, 0) + 1
                if key not in seen:
                    seen[key] = Finding(kind, text, m.start(), label, ev)
        if label in ("boot-and-pm", "raw"):
            hit = [(kind, note, m.start()) for kind, pat, note in IDIOMS if (m := pat.search(blob))]
            if hit and hit[0][0] == "keil-c51":
                hit = hit[:1]  # the strong match supersedes the generic one
            for kind, note, at in hit:
                seen.setdefault((kind, note), Finding(kind, note, at, label, "[I]"))
    items = sorted(seen.values(), key=lambda f: (f.kind, f.partition, f.offset))
    paths = [f for f in items if f.kind == "source-path"]
    drop = {id(f) for f in paths[max_paths:]}
    return {"findings": [f for f in items if id(f) not in drop], "counts": {f"{k[0]}|{k[1]}": v for k, v in counts.items()},
            "parsed": parsed, "left_out": left_out, "source_paths_total": len(paths)}


def summary(result: dict[str, Any]) -> dict[str, list[str]]:
    """Compact per-image facts: compiler string(s), PM compiler, RTOS/libs, build dates, flags, SDK tags, source directories."""
    fs: list[Finding] = result["findings"]

    def texts(*kinds: str) -> list[str]:
        return list(dict.fromkeys(f.text for f in fs if f.kind in kinds))

    return {
        "compiler": texts("gcc", "dwarf-producer", "clang"),
        "pm_compiler": list(dict.fromkeys(f"{f.text} {f.evidence}" for f in fs if f.kind in ("keil-c51", "sdcc", "c51-family"))),
        "rtos_libs": texts("libc", "zlib", "rtos", "library"),
        "build_dates": texts("build-date"),
        "flags": texts("compiler-flag"),
        "mstar_sdk": texts("mstar-sdk"),
        "source_dirs": texts("source-path"),
    }
