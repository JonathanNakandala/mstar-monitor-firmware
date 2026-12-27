"""Linker-script input (data) derived from a Target. It holds what a linker script needs.

The output is plain JSON, `aeon.link_input/1`: regions, the load region, stock symbol include, symbol prefix,
and everything unknown as null with an `unknown` list, so a renderer cannot mistake a missing value for zero.
Nothing board specific is in this file.
"""

from __future__ import annotations

from typing import Any

from target_loader import UNKNOWN, Target, TargetError


def _h(v: Any) -> Any:
    return None if v is UNKNOWN else (hex(v) if isinstance(v, int) else v)


def link_input(t: Target) -> dict:
    """The linker-script input for a target; raises TargetError when there is no usable load region."""
    link = t.link
    unknown: list[str] = []
    if link.get("status", "unknown") == "unknown" or t.memory_map is UNKNOWN:
        raise TargetError(f"{t.board_id}: link or memory map unknown, no linker input can be derived")
    load = t.region(link["load_region"])
    regions = []
    for r in t.memory_map:
        regions.append({"id": r.id, "kind": r.kind, "base": _h(r.base), "size": _h(r.size), "tag": r.tag})
        for k in ("base", "size"):
            if getattr(r, k) is UNKNOWN:
                unknown.append(f"memory_map.{r.id}.{k}")
    for key in ("entry_symbol", "relocation_whitelist", "stock_symbol_include", "symbol_prefix"):
        if link.get(key) is None:
            unknown.append(f"link.{key}")
    if load.base is UNKNOWN:
        raise TargetError(f"{t.board_id}: load region {load.id} has no base address")
    return {
        "schema": "aeon.link_input/1",
        "board": t.board_id,
        "core": t.core_id,
        "soc": t.soc["id"],
        "profile": t.board["profile"],
        "profile_sha256": t.profile_sha256,
        "inherited": dict(sorted(t.inherited.items())),
        "template": link.get("template"),
        "load": {"region": load.id, "address": _h(load.base), "max_size": _h(load.size)},
        "regions": regions,
        "stock_symbol_include": link.get("stock_symbol_include"),
        "symbol_prefix": link.get("symbol_prefix"),
        "entry_symbol": link.get("entry_symbol"),
        "relocation_whitelist": link.get("relocation_whitelist"),
        "abi": t.abi_id if t.abi_id is not UNKNOWN else None,
        "unknown": sorted(unknown),
    }
