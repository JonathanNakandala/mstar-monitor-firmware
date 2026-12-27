#!/usr/bin/env python3
"""Recompute the bans, board tiers and common instructions in `emulator-rs/data/isa/aeon_r2_confidence.json`.

    poetry run python compiler/confidence/gen_tiers.py           # update the file
    poetry run python compiler/confidence/gen_tiers.py --check   # exit 1 when it is out of date

Run it after a change to `emulator-rs/data/isa/confidence_overrides.toml` (bans and downgrades), or after adding a firmware to
`compiler/isa/stock_census.tsv` (which instructions it uses, and how often). The evidence of each form and its core tier were
measured with recordings of firmware that are not published, so they are kept as they are.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "emulator-rs/data/isa/aeon_r2_confidence.json"
OVERRIDES = ROOT / "emulator-rs/data/isa/confidence_overrides.toml"
CENSUS = ROOT / "compiler/isa/stock_census.tsv"
CENSUS_BOARDS = {"dell": "dell-up2718q", "dough": "dough-spectrum-one", "gp27u": "cooler-master-gp27u",
                 "hp": "hp-u28", "ktc": "ktc-m27p20p", "lg": "lg-28mq780",
                 "samsung": "samsung-odyssey-g5"}  # first word of a column of the census -> board
ORDER = ("T0", "T1", "T2", "T3", "T4")


def bans(doc: dict, names: set[str]) -> dict[str, dict]:
    out = {b["mnemonic"]: {"reason": b["reason"], "ref": b["ref"]} for b in doc.get("ban", [])}
    for rule in doc.get("ban_rule", []):
        hit = {n for n in names if n.startswith(rule["prefix"]) and n.endswith(tuple(rule["suffixes"]))}
        for name in hit | (set(rule["names"]) & names):
            out.setdefault(name, {"reason": rule["reason"], "ref": rule["ref"]})
    unknown = sorted(set(out) - names)
    if unknown:
        raise SystemExit(f"bans for names that are not instructions: {unknown}")
    return out


def common(banned: dict) -> dict:
    """The forms that every firmware of the census uses, without the banned ones, and the boards of those firmwares."""
    with CENSUS.open(newline="") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))
    images = [c for c in rows[0] if c != "mnemonic"]
    unknown = sorted({i.split("_")[0] for i in images} - set(CENSUS_BOARDS))
    if unknown:
        raise SystemExit(f"add these to CENSUS_BOARDS: {unknown}")
    return {"images": len(images), "boards": sorted({CENSUS_BOARDS[i.split("_")[0]] for i in images}),
            "forms": sorted(r["mnemonic"] for r in rows
                            if r["mnemonic"] not in banned and all(int(r[i]) > 0 for i in images))}


def board_tier(form: dict, board: str) -> dict:
    """Executed by the reference firmware: T0. Only present in it: T1."""
    if form["evidence"]["executed_encodings"]:
        return {board: "T0"}
    return {board: "T1"} if form["evidence"]["stock_count"] else {}


def effective(form: dict, board: str) -> str:
    return min(filter(None, [form["boards"].get(board), form["tier"]]), key=ORDER.index)


def update(doc: dict) -> dict:
    overrides = tomllib.loads(OVERRIDES.read_text())
    board, forms = doc["reference_board"], doc["forms"]
    banned = bans(overrides, {f["mnemonic"] for f in forms})
    lowered = {d["mnemonic"]: d["tier"] for d in overrides.get("downgrade", [])}
    for f in forms:
        if (tier := lowered.get(f["mnemonic"])) is not None:
            if ORDER.index(tier) < ORDER.index(f["tier"]):
                raise SystemExit(f"downgrade of {f['mnemonic']} would raise {f['tier']} to {tier}")
            f["tier"] = tier
        f["ban"] = banned.get(f["mnemonic"])
        f["boards"] = board_tier(f, board)
    doc["common"] = common(banned)
    doc["counts"] |= {
        "banned": len(banned),
        "by_tier": {t: sum(effective(f, board) == t for f in forms) for t in ORDER},
        "by_tier_unbanned": {t: sum(effective(f, board) == t and not f["ban"] for f in forms) for t in ORDER}}
    return doc


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="write nothing, exit 1 when the file is out of date")
    a = ap.parse_args()
    old = OUT.read_text()
    text = json.dumps(update(json.loads(old)), indent=1, sort_keys=True) + "\n"
    if a.check:
        return 0 if text == old else 1
    OUT.write_text(text)
    c = json.loads(text)["counts"]
    print(f"{c['forms']} forms, {c['banned']} banned; on {c['board']}: {c['by_tier']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
