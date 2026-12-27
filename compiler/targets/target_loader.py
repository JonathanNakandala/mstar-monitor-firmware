"""Load and validate toolchain target layers; resolve a board id to a Target.

No board, SoC or core constant lives in this file: every name and number comes from the layer files in this
directory and from the emulator board profiles they point at. Unknown values come back as UNKNOWN, never as a
default. CLI: see cli() / README.md (`--board` is required, `--target` is the core id and is checked).
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from schema_check import validate

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / "schema" / "aeon_target.schema.json"
LAYER_DIRS = {"core": "cores", "soc": "socs", "board": "boards"}
MAX_EXTENDS_DEPTH = 4
TIERS = ["T0", "T1", "T2", "T3", "T4"]


class TargetError(Exception):
    """A layer file is missing, invalid, or inconsistent."""


class _Unknown:
    _inst: _Unknown | None = None

    def __new__(cls) -> _Unknown:
        if cls._inst is None:
            cls._inst = super().__new__(cls)
        return cls._inst

    def __repr__(self) -> str:
        return "Unknown"

    def __bool__(self) -> bool:
        return False


UNKNOWN = _Unknown()


def _u(value: Any) -> Any:
    """None (JSON null) or the string 'unknown' becomes UNKNOWN; everything else is kept."""
    return UNKNOWN if value is None or value == "unknown" else value


def repo_root() -> Path:
    env = os.environ.get("AEON_REPO_ROOT")
    if env:
        return Path(env)
    for p in HERE.parents:
        if (p / "pyproject.toml").is_file() and (p / "emulator-rs").is_dir():
            return p
    raise TargetError("repository root not found (set AEON_REPO_ROOT)")


def to_int(value: Any) -> Any:
    if value is None:
        return UNKNOWN
    return int(value, 16) if isinstance(value, str) else int(value)


@dataclass(frozen=True)
class Region:
    id: str
    kind: str
    base: Any
    size: Any
    tag: str
    evidence: str = ""


@dataclass(frozen=True)
class Target:
    core: dict
    soc: dict
    board: dict          # the merged overlay (own fields plus inherited groups)
    profile: dict        # the resolved emu.board/1 profile (extends applied)
    profile_path: Path
    profile_sha256: str
    abi: Any             # the ABI variant dict, or UNKNOWN
    abi_id: Any
    features: dict[str, dict]
    memory_map: Any      # list[Region] or UNKNOWN
    link: dict
    tier_source: dict
    inherited: dict[str, str] = field(default_factory=dict)  # group -> board it was taken from (unverified)

    @property
    def board_id(self) -> str:
        return self.board["id"]

    @property
    def core_id(self) -> str:
        return self.core["id"]

    def region(self, rid: str) -> Region:
        if self.memory_map is UNKNOWN:
            raise TargetError(f"{self.board_id}: memory map is unknown")
        for r in self.memory_map:
            if r.id == rid:
                return r
        raise TargetError(f"{self.board_id}: no region {rid!r}")

    def warnings(self) -> list[str]:
        out = [f"{self.board_id}: {g} inherited from {b} (unverified)" for g, b in sorted(self.inherited.items())]
        if self.tier_source["mode"] != "own":
            out.append(f"{self.board_id}: instruction tiers {self.tier_source['mode']}"
                       + (f" from {self.tier_source['inherit_from']}" if self.tier_source["inherit_from"] else "")
                       + f", capped at {self.tier_source['max_tier']} (never silently T0)")
        return out


def _json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as e:
        raise TargetError(f"{path}: {e}") from e


def load_layer(layer: str, ident: str) -> dict:
    """Load targets/<dir>/<ident>.json and validate it against its schema definition."""
    if layer not in LAYER_DIRS:
        raise TargetError(f"unknown layer {layer!r}")
    path = HERE / LAYER_DIRS[layer] / f"{ident}.json"
    if not path.is_file():
        raise TargetError(f"no {layer} {ident!r} (expected {path.relative_to(HERE)})")
    data = _json(path)
    errs = validate(data, {"$ref": f"#/$defs/{layer}"}, _json(SCHEMA_PATH))
    if errs:
        raise TargetError(f"{path.name}: " + "; ".join(errs))
    if data["id"] != ident:
        raise TargetError(f"{path.name}: id {data['id']!r} does not match the file name")
    return data


def list_boards() -> list[str]:
    return sorted(p.stem for p in (HERE / LAYER_DIRS["board"]).glob("*.json"))


def _merge(base: Any, over: Any) -> Any:
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = _merge(out[k], v) if k in out else v
        return out
    return over


def load_profile(path: Path, depth: int = 0) -> dict:
    """The emu.board/1 profile with `extends` resolved the way emu-machine does (objects merge, the rest replaces)."""
    if depth > MAX_EXTENDS_DEPTH:
        raise TargetError(f"{path}: extends chain too deep")
    prof = _json(path)
    base = prof.pop("extends", None)
    if base:
        parent = load_profile(path.parent / f"{base}.json", depth + 1)
        parent.pop("notes", None)
        parent.pop("evidence", None)
        prof = _merge(parent, prof)
    return prof


def _at(profile: dict, path: str) -> Any:
    """The value at a dotted path of the profile, None when it is not there."""
    v: Any = profile
    for part in path.split("."):
        v = v.get(part) if isinstance(v, dict) else None
    return v


def _regions(raw: list[dict], profile: dict) -> list[Region]:
    out = []
    for r in raw:
        vals = {}
        for key in ("base", "size"):
            src = r.get(f"{key}_from_profile")
            v: Any = r.get(key)
            if src:
                v = _at(profile, src)
            vals[key] = to_int(v)
        if r.get("end_from_profile"):
            if (vals["base"] is UNKNOWN) == (vals["size"] is UNKNOWN):
                raise TargetError(f"region {r['id']}: end_from_profile needs base or size, and not both")
            end = to_int(_at(profile, r["end_from_profile"]))
            if end is not UNKNOWN:
                missing, given = ("base", "size") if vals["base"] is UNKNOWN else ("size", "base")
                vals[missing] = end - vals[given]
        out.append(Region(r["id"], r.get("kind", "other"), vals["base"], vals["size"], r.get("tag", "U"), r.get("evidence", "")))
    return out


def _tier_source(board: dict, soc: dict, core: dict, boards_soc: dict[str, str]) -> dict:
    conf = board.get("confidence", {"evidence": "none", "inherit_from": None})
    mode, src = conf["evidence"], conf.get("inherit_from")
    cap = soc.get("tier_inheritance", {}).get("cross_soc_max_tier", "T1")
    if mode == "own":
        cap = "T0"
    elif mode == "inherited":
        if not src:
            raise TargetError(f"{board['id']}: confidence.evidence is inherited but inherit_from is missing")
        if boards_soc.get(src) != board["soc"]:
            cap = soc["tier_inheritance"]["cross_soc_max_tier"] if "tier_inheritance" in soc else "T1"
        else:
            cap = "T1"  # same SoC, other board's evidence: visible, unverified, never silently T0
    return {"mode": mode, "inherit_from": src, "max_tier": cap, "core_file": _u(core.get("confidence_file")),
            "section": conf.get("section", board["id"])}


def resolve_target(board_id: str, core_id: str | None = None) -> Target:
    """The Target for a board id. `core_id`, when given, must equal the board's core (the `--target` check)."""
    root = repo_root()
    ov = load_layer("board", board_id)
    if core_id is not None and core_id != ov["core"]:
        raise TargetError(f"--target {core_id!r} does not match board {board_id!r} (core {ov['core']!r})")
    inherited: dict[str, str] = {}
    inh = ov.get("inherits")
    if inh:
        parent = load_layer("board", inh["board"])
        if parent["core"] != ov["core"]:
            raise TargetError(f"{board_id}: cannot inherit from {inh['board']} (different core)")
        for g in inh["groups"]:
            if g in ov:
                raise TargetError(f"{board_id}: group {g!r} is both inherited and defined")
            if g in parent:
                ov = {**ov, g: parent[g]}
                inherited[g] = inh["board"]
    core, soc = load_layer("core", ov["core"]), load_layer("soc", ov["soc"])
    if soc["core"] != core["id"]:
        raise TargetError(f"soc {soc['id']} is built on core {soc['core']}, board wants {core['id']}")
    ppath = root / ov["profile"]
    profile = load_profile(ppath)
    if profile.get("id") != ov["id"]:
        raise TargetError(f"{ov['profile']}: profile id {profile.get('id')!r} != overlay id {ov['id']!r}")
    if str(profile.get("soc", "")).lower() != soc["id"]:
        raise TargetError(f"{ov['profile']}: soc {profile.get('soc')!r} != overlay soc {soc['id']!r}")
    variants = core.get("abi_variants", {})
    abi_id = ov.get("abi")
    if abi_id is not None and abi_id not in variants:
        raise TargetError(f"{board_id}: unknown abi variant {abi_id!r} for core {core['id']}")
    feats = {n: {**d, "state": _u(soc["features"].get(n, {}).get("state", "unknown")),
                 "tag": soc["features"].get(n, {}).get("tag", "U")} for n, d in core.get("features", {}).items()}
    mm = ov.get("memory_map", {})
    regions = _regions(mm["regions"], profile) if mm.get("status", "unknown") != "unknown" else UNKNOWN
    boards_soc = {b: load_layer("board", b)["soc"] for b in list_boards()}
    return Target(
        core=core, soc=soc, board=ov, profile=profile, profile_path=ppath,
        profile_sha256=hashlib.sha256(ppath.read_bytes()).hexdigest(),
        abi=variants[abi_id] if abi_id else UNKNOWN, abi_id=_u(abi_id), features=feats, memory_map=regions,
        link=ov.get("link", {"status": "unknown"}), tier_source=_tier_source(ov, soc, core, boards_soc),
        inherited=inherited)
