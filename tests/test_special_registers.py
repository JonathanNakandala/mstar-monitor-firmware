"""docs/chip/special-registers.md names the same numbers as the code."""

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PAGE = (REPO / "docs/chip/special-registers.md").read_text(encoding="utf-8")
EXECUTOR = REPO / "emulator-rs/crates/emu-aeon-exec/src"


def source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def constants(name: str) -> dict[str, int]:
    """The `const NAME: u.. = value;` lines of one file."""
    found = re.findall(r"const (\w+): \w+ = (0x[0-9a-fA-F_]+|\d[\d_]*);", source(EXECUTOR / name))
    return {key: int(value, 0) for key, value in found}


def section(heading: str) -> str:
    """The page from a heading to the next one of the same or a higher level."""
    level = heading.index(" ")
    body = PAGE.split(f"\n{heading}\n", 1)[1]
    return re.split(rf"\n#{{2,{level}}} ", body)[0]


def test_every_register_the_emulator_knows_is_on_the_page() -> None:
    spr = source(EXECUTOR / "spr.rs")
    table = spr.split("pub const SPR_TABLE", 1)[1].split("\n];", 1)[0]
    named = constants("spr.rs")
    wanted = {int(n, 16) for n in re.findall(r"\(\s*(0x[0-9a-f]{4}),", table)}
    assert {named["SR"], named["MUL_HIGH"], 0x4802, 0x5000} <= wanted
    rows = re.findall(r"^\| `(0x[0-9A-F]{4})` \|", section("## Special registers"), re.M)
    later = re.findall(r"`(0x[0-9A-F]{4})`", section("### Seen, not understood"))
    assert {int(n, 16) for n in [*rows, *later]} == wanted
    for name in ("SR", "EPCR", "EEAR", "ESR", "MUL_HIGH"):
        assert f"`0x{named[name]:04X}`" in PAGE, name


def test_exception_entries_match() -> None:
    traps = constants("traps.rs")
    rows = {int(n): address for n, address in re.findall(r"^\| (\d+) \| `(0x[0-9A-F]{8})` \|", section("## Exceptions"), re.M)}
    for name in ("BUS_ERROR", "DIV_ZERO", "TICK", "ALIGNMENT", "ILLEGAL"):
        number = traps[name]
        assert int(rows[number], 16) == traps["VECTOR_BASE"] + number * traps["VECTOR_STRIDE"], name
    for number, address in rows.items():
        assert int(address, 16) == traps["VECTOR_BASE"] + number * traps["VECTOR_STRIDE"], number


def test_flag_and_timer_bits_match() -> None:
    spr, tick = constants("spr.rs"), source(EXECUTOR / "tick.rs")
    assert "const SR_F: u32 = 1 << 9;" in source(EXECUTOR / "spr.rs") and "| 9 | Flag |" in PAGE
    assert "const SR_CY: u32 = 1 << 10;" in source(EXECUTOR / "spr.rs") and "| 10 | Carry |" in PAGE
    for bit, name, row in ((29, "TTMR_IE", "| 29 | Interrupt enable |"), (28, "TTMR_IP", "| 28 | Interrupt pending |")):
        assert f"const {name}: u32 = 1 << {bit};" in tick and row in PAGE
    assert spr["SR"] == 0x11


def test_dell_addresses_match_the_board_file() -> None:
    board = json.loads(source(REPO / "emulator-rs/data/boards/dell-up2718q.json"))
    for value in (board["interrupt"]["handler"], board["interrupt"]["tick_word"]):
        assert int(value, 16) and f"0x{int(value, 16):X}" in PAGE
    frame = int(board["stack"]["interrupt_frame"], 16)
    assert f"{frame} bytes" in PAGE and f"`0x{frame:X}`" in PAGE
