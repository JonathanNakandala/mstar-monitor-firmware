"""Triage of ONE image: format, SoC guess, partition table, strings and nearest library family, protection first.

Every string scan and comparison runs on a copy in which the closed places are zeroed, so key and Secure R2 bytes are never
scanned, hashed, compared or measured. For a listed image (by sha256, in the protected-domain data) these are the hdcp ranges
of the data and the partitions whose id is in the family-neutral rule. An image that is not listed is read for exploration in
the same way: its protected and sealed partitions are masked, and so is the 8051 standby program area, whose key area is only
known for listed images. Nothing is written.
"""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path
from typing import Any

from mstarfw import protected
from mstarfw.codecs import deflate
from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import sha256
from mstarfw.image import layout as layout_mod
from mstarfw.image import anatomy, facts, loaderstamp, raw8051
from mstarfw.image import inputchip, leftout, opened
from mstarfw.image.access import closed_ids, closed_spans, image_access, masked, spans_of, standby_span, NEVER_OPEN  # noqa: F401  (triage.py uses spans_of, masked)

PAGE = 256
NOT_LISTED = ("not a listed file (no record of its protected areas): it is read for exploration, except the protected "
              "partitions and the 8051 standby program area. Changing or flashing it stays refused")
SOC_RE = re.compile(rb"MST9U\d?[A-Z]?|MST\d{4}[A-Z]?")
TAG_RE = re.compile(rb"\bM\d[A-Z]\d{3}\b")
TOOLS_MSTAR = ["identify", "list", "check", "extract", "strings list", "toolchain", "pm info", "library scan"]
TOOLS_RAW = ["identify", "library scan"]


def _mask_array(n: int, spans: list[tuple[int, int, str]]):
    import numpy as np  # extra `analysis`: only to compare with images of the library

    m = np.zeros(n, dtype=bool)
    for lo, hi, _ in spans:
        m[lo:min(hi, n)] = True
    return m


def compare(a: bytes, sa: list, b: bytes, sb: list) -> dict[str, Any]:
    """Equal-byte and equal-page ratios outside both images' protected spans (the spans are excluded, never compared) and outside shared fill."""
    import numpy as np

    n = min(len(a), len(b))
    skip = _mask_array(n, sa) | _mask_array(n, sb)
    x, y = np.frombuffer(a, np.uint8, n), np.frombuffer(b, np.uint8, n)
    keep = ~skip & ~((x == y) & ((x == 0xFF) | (x == 0)))  # erased or zero fill equal in both says nothing about lineage
    eq = (x == y) & keep
    pages = n // PAGE
    pk = keep[:pages * PAGE].reshape(pages, PAGE).all(axis=1)
    pe = (x[:pages * PAGE] == y[:pages * PAGE]).reshape(pages, PAGE).all(axis=1) & pk
    return {"compared_bytes": int(keep.sum()), "equal_byte_ratio": round(float(eq.sum()) / max(int(keep.sum()), 1), 4),
            "compared_pages": int(pk.sum()), "equal_page_ratio": round(float(pe.sum()) / max(int(pk.sum()), 1), 4)}


def table_rows(lay: layout_mod.Layout) -> dict[str, Any]:
    ids = protected.hdcp_partition_ids()
    rows = [{"id": f"{e.ident:04x}", "address": e.address, "length": e.length, "flags": e.flags, "compressed": bool(e.flags & containers.FLAG_COMPRESSED),
             "protected_id": e.ident in ids} for e in sorted(lay.entries, key=lambda e: e.address)]
    for q in lay.quirks:
        rows.append({"id": q["id"], "table_row": q["row"], "quirk": q["kind"], **({"address": q["stream_at"] - 16, "length": q["stream_length"] + 16, "length_from": "16-byte header"} if q["kind"] == "header-length" else {})})
    return {"count": len(lay.entries) + len(lay.quirks), "rows": rows, "quirks": [q["kind"] for q in lay.quirks]}


def _inflated_app(data: bytes, lay: layout_mod.Layout) -> bytes | None:
    try:
        stream = data[lay.prefix + containers.PREFIX_LENGTH: lay.desc[3] - 6]
        return deflate.inflate(stream)[0]
    except (MstarfwError, ValueError, TypeError, struct.error):
        return None


def build_dates(data: bytes, clean: bytes, lay: layout_mod.Layout) -> dict[str, list[str]]:
    """Compile dates the boot loader and the standby program banks carry (the date only)."""
    boot = list(dict.fromkeys(m.group().decode() for m in facts.STAMP.finditer(clean[:min(lay.prefix, 0xE000)])))
    standby = [m.group().decode() for b in facts.pm_layout(data) if (m := facts.STAMP.search(data, b["bank_at"], b["code_end"]))]
    return {"boot": boot[:2], "standby": standby}


def strings_of(clean: bytes, lay: layout_mod.Layout, boot_code: bytes | None = None) -> dict[str, Any]:
    """Loader stamp, version tags and SoC strings, from the masked copy only. `boot_code` is where the SoC name is looked
    up (the chip name only is reported)."""
    out: dict[str, Any] = {}
    st = loaderstamp.find_loader_stamp(clean, lay.descriptor_at)
    if st:
        out["loader_stamp"] = {"offset": st.offset, "version": st.version, "changelist": st.changelist, "copies": len(st.copies)}
    boot = facts.boot_soc((clean if boot_code is None else boot_code)[:lay.prefix])
    if boot:
        out["boot_soc"] = boot[0]
    app = _inflated_app(clean, lay)
    if app is not None:
        out["app_inflated"] = len(app)
        out["version_tags"] = sorted({m.decode() for m in TAG_RE.findall(app)})[:8]
        out["soc_strings"] = sorted({m.decode() for m in SOC_RE.findall(app) if len(m) >= 6})[:6]
    return out


def soc_guess(strs: dict[str, Any], lay: layout_mod.Layout | None, has_data: bool) -> dict[str, str]:
    if strs.get("boot_soc"):
        return {"guess": strs["boot_soc"], "grade": "[C]", "basis": "SoC string in the boot code"}
    for s in strs.get("soc_strings", []):
        if s.startswith("MST9U") and len(s) > 5:
            return {"guess": s, "grade": "[I]", "basis": "SoC string in the inflated application only (none in the boot code); may name another chip"}
    if lay is not None and lay.desc is not None and lay.desc[1] == containers.LOAD_ADDRESS:
        return {"guess": "MST9U family (AEON R2 application + 8051 PM)", "grade": "[I]", "basis": "descriptor load address 0x200000 and partition table magic"}
    return {"guess": "unknown", "grade": "[U]", "basis": "no string or structure that names the SoC" + ("" if has_data else "; payloads not read")}


def board_matches(data: bytes, repo: Path) -> list[str]:
    """Emulator board profiles whose `identify.checks` byte patterns all match this image (profile data only)."""
    hits = []
    for p in sorted((repo / "emulator-rs/data/boards").glob("*.json")):
        try:
            checks = (json.loads(p.read_text()).get("identify") or {}).get("checks") or []
        except (OSError, ValueError):
            continue
        if checks and all(data[int(c["at"], 16):int(c["at"], 16) + len(bytes.fromhex(c["hex"]))] == bytes.fromhex(c["hex"]) for c in checks):
            hits.append(p.stem)
    return hits


def analyse(data: bytes, name: str, repo: Path | None, refs: list[dict[str, Any]], known: dict[str, dict]) -> dict[str, Any]:
    sha = sha256(data)
    r: dict[str, Any] = {"name": name, "size": len(data), "sha256": sha, "library": known.get(sha)}
    if raw8051.detect(data):
        fam, rngs, basis = protected.ranges_for_image(sha)
        r.update(format="raw-8051", soc={"guess": "older MStar 8051 scaler (not AEON)", "grade": "[I]", "basis": "banked 8051 windows, no descriptor"},
                 windows=len(data) // 0x10000, protected={"family": fam, "basis": basis, "payload_read": False,
                 "note": "raw 8051 image: structure only; no strings, hashes or statistics of its bytes are taken"},
                 tools=TOOLS_RAW, boards=[], missing=["no board profile", "no partition table to read"] + ([] if fam else ["no protected-domain data"]))
        return r
    lay = layout_mod.scan(data)
    if lay.desc is None or lay.prefix is None:
        r.update(format="unknown", soc={"guess": "unknown", "grade": "[U]", "basis": "no descriptor"}, tools=["identify"], boards=[], missing=["not a recognised image"])
        return r
    acc = image_access(data)
    fam, basis, listed = acc.family, acc.basis, acc.readable
    closed = closed_ids(data)
    partitions = closed_spans(lay, closed) if not listed else []
    spans = acc.spans if listed else sorted(partitions + standby_span(lay))
    r.update(format="mstar-image", table=table_rows(lay), descriptor={"prefix": lay.prefix, "table_at": lay.table_at, "load": lay.desc[1], "image_end": lay.desc[3]},
             tools=TOOLS_MSTAR, missing=[])
    r["protected"] = {"family": fam, "basis": basis, "payload_read": True, "masked_spans": [{"from": lo, "to": hi, "why": why} for lo, hi, why in spans]}
    if not listed:
        r["protected"]["note"] = NOT_LISTED
    clean = masked(data, spans)
    named = clean if listed else masked(data, partitions)  # chip name and board byte patterns may lie in the standby area
    r["strings"] = strings_of(clean, lay, named)
    r["build_dates"] = build_dates(data, clean, lay)
    r["soc"] = soc_guess(r["strings"], lay, True)
    r["boards"] = board_matches(named, repo) if repo else []
    if not r["boards"]:
        r["missing"].append("no emulator board profile matches")
    app = _inflated_app(clean, lay)
    r["text"] = anatomy.app_text(app, containers.app_base(lay.desc))
    r["layout"] = anatomy.parts(data, lay, closed if not listed else NEVER_OPEN - ({inputchip.IDENT} if inputchip.is_released(sha) else set()) - opened.menu_ids(sha), app, r["text"])
    held = leftout.application(data, len(app or b""), sha) + leftout.of_spans(data, [s for s in spans if s[2] != "partition d000"], opened.menu_ids(sha))
    r["left_out"] = [a.as_dict() for a in held]
    if not any(x["kind"] == "mst-strings" and x["part"] != "0827" for x in r["layout"]):
        r["tools"] = [t for t in r["tools"] if t != "strings list"]  # there is no string container for it to read
    near = []
    for ref in refs:
        if ref["sha256"] == sha:
            continue
        near.append({"sha256": ref["sha256"][:12], "family": ref["family"], "model": ref["model"], "version": ref["version"],
                     **compare(clean, spans, ref["clean"], ref["spans"]), "same_table_lengths": _same_lengths(lay, ref["lay"])})
    r["nearest"] = sorted(near, key=lambda x: (x["equal_page_ratio"], x["equal_byte_ratio"]), reverse=True)[:3]
    return r


def _same_lengths(a: layout_mod.Layout, b: layout_mod.Layout) -> dict[str, Any]:
    la = {e.ident: e.length for e in a.entries if e.ident not in protected.hdcp_partition_ids()}
    lb = {e.ident: e.length for e in b.entries if e.ident not in protected.hdcp_partition_ids()}
    common = sorted(set(la) & set(lb))
    return {"ids_in_both": len(common), "equal_length": [f"{i:04x}" for i in common if la[i] == lb[i]]}
