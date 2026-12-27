"""Read both descriptions of a board for `mstarfw board`: the emulator profiles (`emu.board/1`) and the mstarfw family
profiles and protected-area files. Read only; no firmware is opened.

`merge_extends` follows `emulator-rs/crates/emu-machine/src/board/extends.rs`; the emulator stays the authority on what a
profile means (`emu board validate`).
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from mstarfw import protected
from mstarfw.core.errors import FormatError
from mstarfw.image import flashplan
from mstarfw.picture.schema import validate

BOARD_SCHEMA = "emu.board/1"
BOARDS_DIR = Path("emulator-rs/data/boards")
REGISTRY = Path("emulator-rs/crates/emu-machine/src/board/registry.rs")
GROUPS = ("identify", "flash", "registers", "boot", "interrupt", "hooks", "dma", "fixed_reads")
STATUSES = ("measured", "learned", "proposed", "guess")
# Not a monitor: never given a support level or compared with mstarfw.
NOT_MONITORS = ("aeon-r2-generic", "bare-aeon", "generic-mstar")
DELL_TABLE = "emulator-rs/data/boards/dell-up2718q/registers.json"
_DROPPED = ("events", "pm_peer", "quirks", "stack", "add_devices")


@dataclass
class EmuBoard:
    name: str  # file stem
    raw: dict
    merged: dict
    base: str | None


@dataclass
class Boards:
    repo: Path
    emu: dict[str, EmuBoard] = field(default_factory=dict)
    family: dict[str, dict] = field(default_factory=dict)
    protected: dict[str, protected.FamilyData] = field(default_factory=dict)
    errors: list[tuple[str, str]] = field(default_factory=list)  # (board, message)


def _strip_prose(node) -> None:
    if isinstance(node, dict):
        node.pop("notes", None)
        node.pop("evidence", None)
        for key, value in node.items():
            if key != "pm_xdata":
                _strip_prose(value)
    elif isinstance(node, list):
        for value in node:
            _strip_prose(value)


def _merge(base: dict, over: dict) -> None:
    renamed = "boot_blob_partition" not in over
    for key, value in over.items():
        key = "boot_blob_partition" if renamed and key == "r2_partition" else key
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)


def merge_extends(doc: dict, docs: dict[str, dict], chain: tuple[str, ...] = ()) -> dict:
    """The profile with its `extends` chain applied (FormatError for a missing or looping base)."""
    base = doc.get("extends")
    if not base:
        return copy.deepcopy(doc)
    if base not in docs or base in chain or len(chain) >= 4:
        raise FormatError(f"extends {base!r}: no such profile, or the chain loops")
    merged = merge_extends(docs[base], docs, (*chain, base))
    _strip_prose(merged)
    child = copy.deepcopy(doc)
    child.pop("extends")
    same_program = child.pop("same_program", False)  # the base's program byte for byte: its events and stacks hold too
    for key in _DROPPED:
        if not (same_program and key in ("events", "stack")):
            merged.pop(key, None)
    for build in merged.get("builds") or []:  # the same groups inside the base's per-build overlays
        for key in ("pm_peer", "quirks") if same_program else ("pm_peer", "quirks", "stack"):
            build.pop(key, None)
    add = child.pop("add_devices", [])
    _merge(merged, child)
    if add:
        merged["devices"] = list(merged.get("devices", [])) + add
    return merged


def _load_emu(out: Boards) -> None:
    docs: dict[str, dict] = {}
    for path in sorted((out.repo / BOARDS_DIR).glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            out.errors.append((path.stem, f"emulator profile does not parse: {e}"))
            continue
        if doc.get("schema") == BOARD_SCHEMA:
            docs[path.stem] = doc
    for name, doc in docs.items():
        try:
            out.emu[name] = EmuBoard(name, doc, merge_extends(doc, docs), doc.get("extends"))
        except FormatError as e:
            out.errors.append((name, str(e)))


def _schema_errors(out: Boards) -> None:
    for name, board in out.emu.items():
        m = board.merged
        if m.get("id") != name:
            out.errors.append((name, f"emulator profile id {m.get('id')!r} differs from its file name"))
        for key in ("name", "family", "soc", "monitor"):
            if not isinstance(m.get(key), str):
                out.errors.append((name, f"emulator profile: {key} missing or not text"))
        for group in GROUPS:
            if not isinstance(m.get(group), dict) or m[group].get("status") not in STATUSES:
                out.errors.append((name, f"emulator profile: group {group} missing or its status is not one of {', '.join(STATUSES)}"))
        registers = m.get("registers") or {}
        for table in [registers.get("table"), *registers.get("extra", [])]:
            path = out.repo / table if table == DELL_TABLE else out.repo / BOARDS_DIR / str(table)
            if not path.is_file():
                out.errors.append((name, f"register table {table} is missing"))


def _load_mstarfw(out: Boards) -> None:
    package = Path(flashplan.__file__).parents[1]
    schema = json.loads((package / "schemas/family.schema.json").read_text(encoding="utf-8"))
    for name, doc in flashplan.profiles().items():
        out.family[name] = doc
        out.errors += [(name, f"mstarfw profile: {e}") for e in validate(doc, schema)]
        policy = doc.get("layout_policy")
        if policy and not (package / "data/layout_policy" / policy).is_file():
            out.errors.append((name, f"layout policy {policy} is missing"))
    for name in protected.family_names():
        try:
            out.protected[name] = protected.load(name)
        except (FormatError, ValueError) as e:
            out.errors.append((name, f"protected-area file: {e}"))


def load(repo: Path) -> Boards:
    out = Boards(repo)
    if not (repo / BOARDS_DIR).is_dir():
        raise FormatError(f"{repo}: no {BOARDS_DIR}; run inside the repository or give --repo")
    _load_emu(out)
    _schema_errors(out)
    _load_mstarfw(out)
    return out


def builtin_ids(repo: Path) -> set[str]:
    """Board ids the emulator binary embeds, read from registry.rs."""
    text = (repo / REGISTRY).read_text(encoding="utf-8")
    return set(re.findall(r"data/boards/([a-z0-9-]+)\.json\"", text))
