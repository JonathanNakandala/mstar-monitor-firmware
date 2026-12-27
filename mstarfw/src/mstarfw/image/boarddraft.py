"""The draft files of `mstarfw board new` and their comparison with a hand-written profile.

A draft is read only for the flashing tool (level L0, signature policy read-only) and protects the whole flash. It is
written to a folder the user names, never into the package data, so no tool picks it up by itself.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from mstarfw.core.errors import FormatError, RefusedError
from mstarfw.image import boardfiles, boardfields
from mstarfw.image.boardsafe import SafeImage, protected_ids

SECURE_SLOTS = (0x0109, 0x010A, 0x010F)
CHIP_SIZE = 16 << 20


def slug(text: str) -> str:
    out = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40].strip("-")
    return out or "new-board"


def _checks(img: SafeImage, facts: dict) -> list[dict]:
    checks = []
    if img.descriptor_at is not None:
        checks.append({"at": hex(img.descriptor_at), "hex": img.data[img.descriptor_at : img.descriptor_at + 4].hex()})
    checks.append({"at": hex(img.table_at), "hex": img.data[img.table_at : img.table_at + 8].hex()})
    for name, length in (("chip_string_offset", 7), ("loader_build_date_offset", 11)):
        at = facts[name]["value"]
        if at is not None:
            checks.append({"at": hex(at), "hex": img.data[at : at + length].hex()})
    return checks


def emu_profile(board_id: str, img: SafeImage, facts: dict, generic: dict) -> dict:
    """The generic profile with what the image itself says, marked `measured` only for what was read."""
    prof = json.loads(json.dumps(generic))
    present_ids = {e.ident for e in img.entries}
    prof.update(id=board_id, name=f"{board_id} (draft)", family=board_id, monitor=board_id,
                soc=facts["chip_string"]["value"] or generic["soc"],
                notes="Draft by `mstarfw board new`. identify and flash come from the image; boot, interrupt, hooks and "
                      "fixed_reads are the generic guesses. Nothing was run.")
    prof["identify"] = {"status": "measured", "descriptor_offset": hex(img.descriptor_at or 0x10000),
                        "partition_table_offset": hex(img.table_at), "checks": _checks(img, facts)}
    full = img.size >= CHIP_SIZE
    prof["flash"] = {"status": "measured" if full else "proposed", "size": CHIP_SIZE,
                     "present": CHIP_SIZE if full else img.size, "fill": "0xff"}
    load = img.desc[1] if img.desc else 0x200000
    prof["boot"]["prefix"] = hex(load + 0x100)
    prof["boot"]["app_entry_from_prefix"] = hex(load + 0x1C4) if load == 0x200000 else None
    prof["registers"] = {"status": "guess", "table": f"{board_id}.registers.json", "provenance": "empty: nothing has been run"}
    prof["dma"]["status"] = "proposed"
    prof["dma"]["withheld_partitions"] = sorted(f"{i:04x}" for i in present_ids & protected_ids(img.known_layout))
    slot = next((f"{i:04x}" for i in SECURE_SLOTS if i in present_ids), "none")
    prof["dma"]["boot_blob_partition"] = slot
    return prof


def family_profile(board_id: str, img: SafeImage, facts: dict) -> dict:
    return {
        "schema": "mstarfw.family/1", "id": board_id, "name": f"{board_id} (draft)",
        "soc": facts["chip_string"]["value"] or "unknown",
        "evidence": "drafted by `mstarfw board new` from one image; nothing reviewed",
        "detect": {"descriptor_at": hex(img.descriptor_at) if img.descriptor_at is not None else None,
                   "table_at": hex(img.table_at), "signature_family": None},
        "layout_policy": None, "field_table": None, "trust_map": None,
        "signature": {"family": None, "checked_by": "unknown", "policy": "read-only"},
        "chip": {"jedec": None, "flash_bytes": None, "source": "unknown [U]"},
        "transport": "unknown", "image_kind": facts["container"]["value"], "second_slot": "unknown",
        "levels_allowed": ["L0"], "levels_note": "draft: read only until reviewed",
    }


def protected_file(board_id: str) -> dict:
    return {
        "schema": "mstarfw.protected-domains/1", "family": board_id,
        "partition_id_rule": {"hdcp_ids": sorted(f"{i:04x}" for i in protected_ids()),
                              "reason": "unreviewed board: every id that is protected anywhere"},
        "images": [],
        "family_ranges": [{"domain": "hdcp", "kind": "image", "space": "flash", "id": "whole-flash", "start": "0x0", "end": None,
                           "tag": "draft", "reason": "unreviewed board: everything is protected"}],
        "unresolved": ["nothing on this board has been reviewed"],
    }


def drafts(board_id: str, img: SafeImage, facts: dict, repo: Path) -> dict[str, str]:
    """file name -> text."""
    generic = json.loads((repo / boardfiles.BOARDS_DIR / "generic-mstar.json").read_text(encoding="utf-8"))
    report = {"schema": "mstarfw.boardfacts/1", "id": board_id, "facts": facts, "not_read": img.not_read,
              "known_layout_of": list(img.known_layout), "missing": boardfields.missing()}
    docs = {
        f"{board_id}.json": emu_profile(board_id, img, facts, generic),
        f"{board_id}.registers.json": {},
        f"{board_id}.mstarfw-profile.json": family_profile(board_id, img, facts),
        f"{board_id}.protected.json": protected_file(board_id),
        f"{board_id}.facts.json": report,
    }
    return {name: json.dumps(doc, indent=1) + "\n" for name, doc in docs.items()}


def write(out: Path, files: dict[str, str]) -> None:
    """Into a new or existing folder; no file is ever overwritten."""
    there = [n for n in files if (out / n).exists()]
    if there:
        raise RefusedError(f"{out}: {', '.join(sorted(there))} exist; never overwritten")
    out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        with open(out / name, "x", encoding="utf-8") as f:
            f.write(text)


_COMPARE = {
    "soc": ("soc",), "identify": ("descriptor_offset", "partition_table_offset"), "flash": ("size", "present"),
    "boot": ("reset", "stage2", "prefix", "app_entry", "app_entry_from_prefix"),
    "interrupt": ("handler", "tick_word", "sr_mask", "instructions_per_tick"),
    "hooks": ("delay_busy", "delay_ms", "assert", "flash_read", "main_loop", "standby", "pm_read", "pm_key_xdata", "module_load"),
    "dma": ("withheld_partitions", "boot_blob_partition", "noop_modes", "withheld"),
}


def _value(value):
    if isinstance(value, str) and value.startswith("0x"):
        return int(value, 16)
    if isinstance(value, list):
        return [_value(v) for v in value]
    return None if value in ([], "none") else value


def _checks_verdict(checks: list[dict], data: bytes, not_read: list[dict]) -> tuple[str, str]:
    """The hand-written identity checks against what was read."""
    unread = [c for c in checks if any(r["from"] is not None and r["from"] <= int(c["at"], 16) < r["to"] for r in not_read)]
    rest = [c for c in checks if c not in unread]
    ok = all(data[int(c["at"], 16) : int(c["at"], 16) + len(c["hex"]) // 2] == bytes.fromhex(c["hex"]) for c in rest)
    if not ok or not rest:
        return "differs", "do not match"
    return "same", "match this image" + (f" ({len(unread)} lie in unread areas, not checked)" if unread else "")


def compare(draft: dict, hand: dict, data: bytes, not_read: list[dict]) -> list[list[str]]:
    """[field, verdict, draft, hand-written]. Verdicts: same, differs, draft lacks it, only in the draft."""
    rows = []
    for group, names in _COMPARE.items():
        for name in names:
            label = group if group == "soc" else f"{group}.{name}"
            a = draft.get("soc") if group == "soc" else draft[group].get(name)
            b = hand.get("soc") if group == "soc" else hand.get(group, {}).get(name)
            x, y = _value(a), _value(b)
            if x is None and y is None:
                continue
            verdict = "same" if x == y else "draft lacks it" if x is None else "only in the draft" if y is None else "differs"
            rows.append([label, verdict, "-" if a is None else str(a), "-" if b is None else str(b)])
    verdict, text = _checks_verdict(hand.get("identify", {}).get("checks", []), data, not_read)
    rows.append(["identify.checks", verdict, "the draft's own", text])
    for name in ("devices", "events"):
        if hand.get(name):
            rows.append([name, "draft lacks it", "-", "present"])
    return rows


def hand_written(repo: Path, board_id: str) -> dict:
    boards = boardfiles.load(repo)
    if board_id not in boards.emu:
        raise FormatError(f"no board profile {board_id!r} to compare with (known: {', '.join(sorted(boards.emu))})")
    return boards.emu[board_id].merged
