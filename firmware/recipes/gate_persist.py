"""gate.py: the persistent-write guard. A patched run must not write anything that can keep data, or that reaches a part that
can, in a way no stock run of the same scenario did, unless `persist_allow.json` lists it. No recipe declaration, `may_differ`
pattern or noise rule lifts this; only a reviewed line of that file does. A line with `within: N` lets a one-byte counter
differ from stock's values by at most N; one with `values` allows only those new register values.

A scenario may name a `writes_as` file: the same session without the requests the patch refuses, run on stock. EEPROM
blocks of that scenario are then judged against those runs alone, so the patched content must be what stock stores for
the accepted requests; content the original scenario's stock runs had is no longer enough.

Judged from the effects record: every I2C write target and its data (decoded from the pins, so a part with no model is seen
too), the content of every written EEPROM block, and the values written to the registers of `GUARDED`. Flash operations are
gate_flash.py's. The scaler queues in DRAM reach scaler registers only, which keep nothing: the ordinary comparison judges
them. Not seen: writes inside refused register spans (mailbox, HDCP, signature banks), the 8051's own writes,
and any path no scenario drives.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
from pathlib import Path

ALLOW = Path(__file__).resolve().parent / "persist_allow.json"
# Register-space byte ranges [lo, hi) where a new register or value is a finding.
GUARDED = {
    "board pins (I2C, write protect, panel and hub power)": (0xA0000800, 0xA0000A00),
    "SPI flash controllers": (0xA0001000, 0xA0001400),
    "second SPI engine": (0xA0001A00, 0xA0001C00),
    "8051 XDATA bridge": (0xA0007800, 0xA0007A00),
    "memory protect (MIU)": (0xA0202400, 0xA0202600),
    "panel link and DP AUX (TCON)": (0xA0220C00, 0xA0228000),
}
ADDRESS_LATCH = "0xa0007804"  # its values say where a run stopped (gate_noise.py)


def guarded(key: str) -> str | None:
    address = key.rsplit("/", 1)[-1].split("@")[0]
    at = int(address, 16)
    return next((name for name, (lo, hi) in GUARDED.items() if lo <= at < hi), None)


def allow_list(image: str, path: Path = ALLOW) -> list[dict]:
    rows = json.loads(path.read_text())["allow"]
    if any(not row.get("why") for row in rows):
        raise ValueError(f"{path.name}: every allowed write needs a `why`")
    return [row for row in rows if any(fnmatch.fnmatchcase(image, p) for p in row["images"])]


def judge(key: str, value: dict, theirs: list[dict]) -> str | None:
    """Why the patched observation is a persistent write stock does not make; None if it is not one."""
    if ":i2c/" in key and "/write@" in key:
        if not theirs:
            return f"I2C write target stock does not write ({value['writes']}x)"
        new = set(value["data"]) - set().union(*(t["data"] for t in theirs))
        return f"{len(new)} I2C data values stock does not send there" if new else None
    if ":eeprom/" in key:
        if value["content"] not in [t["content"] for t in theirs]:
            return "EEPROM block holds content no stock run produced"
        return None
    if ":mmio/" in key and (group := guarded(key)):
        if not theirs:
            return f"register stock does not write, {group}: values {value['values'][:8]}"
        if ADDRESS_LATCH in key or value["more"]:
            return None
        new = set(value["values"]) - set().union(*(t["values"] for t in theirs))
        return f"values stock does not write, {group}: {sorted(new)[:8]}" if new else None
    return None


# The effects record keeps a digest of each transaction's data; for one byte it names the value.
BYTE_OF = {hashlib.sha256(bytes([v])).hexdigest()[:16]: v for v in range(256)}


def near(value: dict, theirs: list[dict], most: int) -> bool:
    """True if every byte of a single-byte I2C write is within `most` (modulo 256) of a byte stock sends there: a
    counter sampled at another moment, nothing else."""
    stock = [BYTE_OF[x] for t in theirs for x in t["data"] if x in BYTE_OF]
    return all(x in BYTE_OF and any(min((BYTE_OF[x] - y) % 256, (y - BYTE_OF[x]) % 256) <= most for y in stock)
               for x in value["data"])


def within_row(row: dict, value: dict, theirs: list[dict]) -> bool:
    """The limits a line may put on what it allows: `within` (near), `values` (the only new register values)."""
    if "within" in row and not near(value, theirs, row["within"]):
        return False
    if "values" not in row:
        return True
    return not value["more"] and set(value["values"]) <= set(row["values"]).union(*(t["values"] for t in theirs))


def scenario_findings(name: str, sides: dict, allow: list[dict]) -> tuple[list[str], list[str], list[str], int]:
    """(findings, allowed, targets only stock writes, sessions watched) of one scenario."""
    stock = [r["obs"] for side, r in sides.items() if side.startswith("stock")]
    reference = [r["obs"] for side, r in sides.items() if side.startswith("reference")]
    errors = [e for side, r in sides.items() if side.startswith("reference") for e in r["errors"].values()]
    patched = sides["patched"]["obs"]
    findings, allowed = [f"{name}: the writes_as run failed: {e}" for e in errors], []
    for key, value in sorted(patched.items()):
        if not isinstance(value, dict) or not (":i2c/" in key or ":eeprom/" in key or ":mmio/" in key):
            continue
        theirs = reference if reference and ":eeprom/" in key else stock
        why = judge(key, value, [s[key] for s in theirs if key in s])
        if why is None:
            continue
        row = next((r for r in allow if fnmatch.fnmatchcase(key, r["pattern"])), None)
        if row and not within_row(row, value, [s[key] for s in theirs if key in s]):
            row = None
        (allowed if row else findings).append(f"{key}: {why}" + (f" [allowed: {row['why']}]" if row else ""))
    missing = [k for k in sorted(stock[0]) if (":eeprom/" in k or "/write@" in k) and k not in patched] if stock else []
    watched = {k.split(":")[0] for k in patched if ":i2c/" in k or ":eeprom/" in k or ":mmio/" in k}
    return findings, allowed, missing, len(watched)


def apply(report: dict, results: dict, image: str) -> dict:
    """Adds `persist_guard` to the report; a finding overrides the result, and a run that recorded nothing cannot pass."""
    allow = allow_list(image)
    out = {"findings": [], "allowed": [], "only_stock_writes": [], "sessions_watched": 0}
    for name, sides in sorted(results.items()):
        findings, allowed, missing, watched = scenario_findings(name, sides, allow)
        out["findings"] += findings
        out["allowed"] += allowed
        out["only_stock_writes"] += missing
        out["sessions_watched"] += watched
    report["persist_guard"] = out
    if out["findings"] and report["result"] != "flash_write":
        report["result"], report["exit"] = "persistent_write", 1
        report["problems"] = [f"persist guard: {f}" for f in out["findings"]] + report["problems"]
    elif not out["sessions_watched"] and report["exit"] == 0:
        report["result"], report["exit"] = "writes_not_watched", 2
    return report


def show(report: dict) -> None:
    g = report["persist_guard"]
    print(f"persist guard: {len(g['findings'])} findings, {len(g['allowed'])} allowed, "
          f"{len(g['only_stock_writes'])} writes only stock makes, {g['sessions_watched']} sessions watched")
    for f in g["findings"][:20]:
        print(f"  {f}")
