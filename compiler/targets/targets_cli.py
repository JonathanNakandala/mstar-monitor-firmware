"""Command line for the target layers.

    poetry run python compiler/targets/targets_cli.py --list
    poetry run python compiler/targets/targets_cli.py --validate-all
    poetry run python compiler/targets/targets_cli.py --target <core> --board <id> [--link-input]
    poetry run python compiler/targets/targets_cli.py --generate [--check]

`--board` is always explicit (there is no default board in this code); `--target` is the core id and, when given,
must match the board's core. Exit status 0 on success, 1 on any validation or lookup error.
"""

from __future__ import annotations

import argparse
import json
import sys

import freestanding
from linkgen import link_input
from target_loader import HERE, UNKNOWN, TargetError, list_boards, load_layer, resolve_target


def _summary(t) -> dict:
    return {
        "board": t.board_id, "core": t.core_id, "soc": t.soc["id"], "abi": repr(t.abi_id),
        "profile": t.board["profile"], "profile_sha256": t.profile_sha256,
        "boot": {k: t.profile.get("boot", {}).get(k) for k in ("reset", "stage2", "prefix", "app_entry")},
        "flash_size": t.profile.get("flash", {}).get("size"),
        "features": {n: repr(f["state"]) for n, f in t.features.items()},
        "memory_map": "Unknown" if t.memory_map is UNKNOWN else [r.id for r in t.memory_map],
        "tier_source": t.tier_source, "inherited": t.inherited, "warnings": t.warnings(),
    }


def validate_all() -> int:
    bad = 0
    layers = {"core": sorted(p.stem for p in (HERE / "cores").glob("*.json")),
              "soc": sorted(p.stem for p in (HERE / "socs").glob("*.json"))}
    for layer, ids in layers.items():
        for i in ids:
            try:
                load_layer(layer, i)
                print(f"ok   {layer} {i}")
            except TargetError as e:
                bad += 1
                print(f"FAIL {layer} {i}: {e}")
    for b in list_boards():
        try:
            resolve_target(b)
            print(f"ok   board {b}")
        except TargetError as e:
            bad += 1
            print(f"FAIL board {b}: {e}")
    return 1 if bad else 0


def cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", help="core id (checked against the board)")
    ap.add_argument("--board", help="board id (required unless --list or --validate-all)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--validate-all", action="store_true")
    ap.add_argument("--link-input", action="store_true", help="print the linker-script input as JSON")
    ap.add_argument("--generate", action="store_true",
                    help="write the linker script, header and compiler options of the boards that run without firmware")
    ap.add_argument("--check", action="store_true", help="with --generate: write nothing, fail when a file is out of date")
    ns = ap.parse_args(argv)
    try:
        if ns.list:
            print("\n".join(list_boards()))
            return 0
        if ns.validate_all:
            return validate_all()
        if ns.generate:
            stale = freestanding.generate(ns.check)
            for name in stale:
                print(f"{'out of date' if ns.check else 'wrote'}: {name}")
            return 1 if ns.check and stale else 0
        if not ns.board:
            ap.error("--board is required")
        t = resolve_target(ns.board, ns.target)
        for w in t.warnings():
            print(f"warning: {w}", file=sys.stderr)
        print(json.dumps(link_input(t) if ns.link_input else _summary(t), indent=2))
        return 0
    except TargetError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(cli())
