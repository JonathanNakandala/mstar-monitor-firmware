"""gate.py: the flash guard. A patched run must not erase, program or status-write flash in any way no stock run of the same
scenario did. No recipe declaration, `may_differ` pattern or noise rule lifts this.

What is judged is the log of the SPI flash model (gate_run.py attaches it): every erase, page program and status write the
firmware asked for, carried out or refused, and the content of the sectors it changed. The settings EEPROM is a separate chip on
I2C; its writes are stock behaviour (saved settings) and are left to the ordinary comparison.
"""
from __future__ import annotations

import json
from collections import Counter

# The second instance of the controller (SPI NAND), which the flash model does not follow: any new register write counts.
SECOND = ("0xa0001b8", "0xa0001b9", "0xa0001ba", "0xa0001bb", "0xa0001be")


def ops_of(record: dict) -> Counter:
    return Counter(json.dumps(op) for op in record["ops"])


def scenario_findings(name: str, sides: dict) -> tuple[list[str], int]:
    """(findings, machine sessions whose flash was watched) of one scenario: `sides` as gate.run_all returns them."""
    stock = [r["obs"] for side, r in sides.items() if side.startswith("stock")]
    patched = sides["patched"]["obs"]
    findings, watched = [], 0
    for key, value in sorted(patched.items()):
        theirs = [s[key] for s in stock if key in s]
        if key.endswith(":flash"):
            watched += 1
            most = Counter()
            for record in theirs:
                most |= ops_of(record)
            findings += [f"{key}: {n}x {op} (op, address, length, outcome), which stock does not do"
                         for op, n in (ops_of(value) - most).items()]
            if value["status"] not in [r["status"] for r in theirs] and (theirs or value["status"]):
                findings.append(f"{key}: flash status register ends as {value['status']:#x}")
        elif ":flash/" in key and value["content"] not in [r["content"] for r in theirs]:
            findings.append(f"{key}: sector content that no stock run produced")
        elif any(f":mmio/{p}" in key for p in SECOND) and not theirs:
            findings.append(f"{key}: the second SPI controller is written, stock does not")
    return findings, watched


def apply(report: dict, results: dict) -> dict:
    """Adds `flash_guard` to the report; a finding overrides the result, and a run that watched no flash cannot pass."""
    findings, watched = [], 0
    for name, sides in sorted(results.items()):
        f, n = scenario_findings(name, sides)
        findings += f
        watched += n
    report["flash_guard"] = {"sessions_watched": watched, "findings": findings}
    if findings:
        report["result"], report["exit"] = "flash_write", 1
        report["problems"] = [f"flash guard: {f}" for f in findings] + report["problems"]
    elif not watched and report["exit"] == 0:
        report["result"], report["exit"] = "flash_not_watched", 2
    return report


def show(report: dict) -> None:
    g = report["flash_guard"]
    print(f"flash guard: {len(g['findings'])} findings, {g['sessions_watched']} machine sessions watched")
    for f in g["findings"][:10]:
        print(f"  {f}")
