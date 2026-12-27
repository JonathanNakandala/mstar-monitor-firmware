"""Findings and support levels for `mstarfw board check` and `board status`.

Errors are broken files. Findings are facts to look at: disagreements between the two descriptions, values taken from
another monitor, boards described on one side only. Support levels are computed from what the files declare; nothing here
boots or opens firmware, so a level says what a profile claims, not what a run showed.
"""

from __future__ import annotations

from mstarfw.image.boardfiles import GROUPS, NOT_MONITORS, Boards, EmuBoard, builtin_ids

_PROSE = ("status", "notes", "evidence", "provenance")


def _number(value) -> int | None:
    if value is None:
        return None
    return value if isinstance(value, int) else int(value, 0)


def inherited(board: EmuBoard) -> dict[str, list[str]]:
    """group -> fields the board does not set itself, so their values come from the base profile (empty values skipped)."""
    if not board.base:
        return {}
    out: dict[str, list[str]] = {}
    for group in GROUPS:
        own, merged = board.raw.get(group, {}), board.merged.get(group, {})
        names = sorted(k for k, v in merged.items() if k not in _PROSE and k not in own and v not in (None, [], {}))
        if names:
            out[group] = names
    for key in ("devices", "memory_windows"):
        if board.merged.get(key) and key not in board.raw:
            out[key] = ["whole list"]
    return out


def _inherited_findings(boards: Boards) -> list[tuple[str, str]]:
    out = []
    for name, board in boards.emu.items():
        if name in NOT_MONITORS:
            continue
        for group, fields in inherited(board).items():
            status = board.merged[group].get("status") if isinstance(board.merged[group], dict) else None
            tail = f" (group status here: {status})" if status else ""
            out.append((name, f"inherited from {board.base}, not verified on this board: {group}: {', '.join(fields)}{tail}"))
    return out


def _disagreements(boards: Boards) -> list[tuple[str, str]]:
    out = []
    for name, board in boards.emu.items():
        emu = board.merged
        ident, size = emu.get("identify", {}), _number(emu.get("flash", {}).get("size"))
        family = boards.family.get(name)
        if family:
            if family["soc"] != emu.get("soc"):
                out.append((name, f"chip differs: emulator {emu.get('soc')}, mstarfw {family['soc']}"))
            for emu_key, key in (("descriptor_offset", "descriptor_at"), ("partition_table_offset", "table_at")):
                a, b = _number(ident.get(emu_key)), _number(family["detect"].get(key))
                if b is None:
                    out.append((name, f"mstarfw does not record {key} (emulator: {a:#x})"))
                elif a != b:
                    out.append((name, f"{emu_key} differs: emulator {a:#x}, mstarfw {b:#x}"))
            flash = family["chip"].get("flash_bytes")
            if flash is None:
                out.append((name, f"mstarfw does not record the flash chip size (emulator: {size:#x})"))
            elif flash != size:
                out.append((name, f"flash size differs: emulator {size:#x}, mstarfw {flash:#x}"))
        data = boards.protected.get(name)
        if data:
            table = _number(ident.get("partition_table_offset"))
            tables = sorted({i.table for i in data.images})
            if tables and tables != [table]:
                listed = ", ".join(f"{t:#x}" for t in tables)
                out.append((name, f"partition table offset differs: emulator {table:#x}, protected-area file {listed}"))
    return out


def _one_sided(boards: Boards) -> list[tuple[str, str]]:
    sides = {"emulator profile": set(boards.emu), "mstarfw profile": set(boards.family), "protected-area file": set(boards.protected)}
    out = []
    for name in sorted(set().union(*sides.values())):
        if name in NOT_MONITORS:
            continue
        missing = [side for side, names in sides.items() if name not in names]
        if missing:
            have = [side for side, names in sides.items() if name in names]
            out.append((name, f"has {', '.join(have)} but no {', '.join(missing)}"))
    builtin = builtin_ids(boards.repo)
    out += [(n, "emulator profile is not built into the emulator (no line in registry.rs)") for n in sorted(set(boards.emu) - builtin)]
    return out


def _status_findings(boards: Boards) -> list[tuple[str, str]]:
    out = []
    for name, board in boards.emu.items():
        if name in NOT_MONITORS:
            continue
        for status in ("proposed", "guess"):
            groups = [g for g in GROUPS if board.merged.get(g, {}).get("status") == status]
            if groups:
                out.append((name, f"unconfirmed groups ({status}): {', '.join(groups)}"))
    return out


def findings(boards: Boards) -> list[str]:
    """Every finding as one stable line, sorted."""
    rows = _disagreements(boards) + _one_sided(boards) + _inherited_findings(boards) + _status_findings(boards)
    return sorted(f"{name}: {text}" for name, text in rows)


def errors(boards: Boards) -> list[str]:
    return sorted(f"{name}: {text}" for name, text in boards.errors)


def level(boards: Boards, name: str) -> tuple[str, str]:
    """(support level, what stops the next one). Levels are cumulative."""
    board, family, data = boards.emu.get(name), boards.family.get(name), boards.protected.get(name)
    if board is None:
        return "-", "no emulator profile"
    m = board.merged
    if m.get("identify", {}).get("status") != "measured":
        return "-", "identity checks not measured"
    builds = m.get("builds", [])  # a board with several builds may name the loop in each of them
    per_build = builds and all(b.get("hooks", {}).get("main_loop") for b in builds)
    if not m.get("hooks", {}).get("main_loop") and not per_build:
        return "identified", "no main_loop hook"
    if not any(e.startswith("key_press") for e in m.get("events", {}).get("events", {})):
        return "boots", "no key events"
    if not data or not any(i.sha256 for i in data.images):
        return "interactive", "no protected-area data for an image"
    if not family or family["levels_allowed"] == ["L0"]:
        return "interactive", "mstarfw allows level L0 only (not reviewed for patching)"
    return "patchable", ""


def status_rows(boards: Boards) -> list[list[str]]:
    rows = []
    for name in sorted(set(boards.emu) | set(boards.family) | set(boards.protected)):
        if name in NOT_MONITORS:
            continue
        got, why = level(boards, name)
        board = boards.emu.get(name)
        unconfirmed = [g for g in GROUPS if board and board.merged.get(g, {}).get("status") in ("proposed", "guess")]
        flashing = ",".join(boards.family[name]["levels_allowed"]) if name in boards.family else "no profile"
        rows.append([name, got, why, ", ".join(unconfirmed), flashing])
    return rows
