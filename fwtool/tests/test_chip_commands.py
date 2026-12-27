"""The command table in fwtool/chipcmds.py against the datasheet, and the opcode blocks it implies."""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fwtool import chipcmds, layout
from fwtool.chipcmds import COMMANDS, Effect

DATASHEET = Path(__file__).parent.parent / "MX25L12835F, 3V, 128Mb, v1.7.pdf"


def datasheet_text() -> str:
    if not shutil.which("pdftotext") or not DATASHEET.exists():
        pytest.skip("pdftotext or the datasheet is not available")
    return subprocess.run(["pdftotext", "-layout", str(DATASHEET), "-"], check=True,
                          capture_output=True, text=True).stdout


def test_the_table_has_exactly_the_first_bytes_of_the_datasheet_command_set():
    """Table 5 (pages 16-19), Read/Write Array through Reset commands, and nothing else."""
    text = datasheet_text()
    start = text.index("9. COMMAND DESCRIPTION")
    table = text[start : text.index("9-1. Write Enable (WREN)", start)]
    found = {int(m, 16) for m in re.findall(r"\b([0-9A-F]{2}) ?\(hex\)", table)}
    found |= {int(m, 16) for m in re.findall(r"\b([0-9A-F]{2}) or [0-9A-F]{2} \(hex\)", table)}
    assert found == set(COMMANDS), (sorted(found - set(COMMANDS)), sorted(set(COMMANDS) - found))
    assert len(found) == 54  # AB is both RDP and RES


def test_the_datasheet_says_unlisted_codes_may_enter_a_hidden_mode():
    text = datasheet_text()
    flat = " ".join(text.split())
    assert "not recommended to adopt any other code not in the command definition table" in flat
    assert "potentially enter the hid- den mode" in flat or "potentially enter the hidden mode" in flat


def test_the_datasheet_does_not_say_what_an_extra_byte_does_to_a_fixed_length_command():
    """The negative result behind assumption A1: every sentence about length speaks of the byte
    BOUNDARY, none of extra bytes, except page program (keeps the last 256 data bytes)."""
    flat = " ".join(datasheet_text().split())
    assert "CS# must go high exactly at the byte boundary; otherwise, the instruction will be rejected" in flat
    assert "only the last 256 data bytes will be accepted" in flat
    for phrase in ("extra byte", "additional byte", "excess byte", "ignores any further"):
        assert phrase not in flat


EXPECTED_REFUSED = {0x98, 0x99, 0xA6, 0xA7, 0xAB, 0xB1, 0xB9, 0xC1, 0xC7, 0xD7, 0xD8, 0xDC, 0xE1, 0xE3, 0xE4}
LISTED_QUIET_FROM_94 = {0x9F, 0xAF, 0xB0, 0xBB, 0xC0, 0xE0, 0xE2, 0xEB, 0xF5}


def test_the_refused_opcode_blocks_are_the_corrected_list():
    assert set(layout.OPCODE_BLOCKS) == EXPECTED_REFUSED
    must = {o for o, c in COMMANDS.items() if o >= 0x94 and c.effect in (Effect.ERASE, Effect.STATE, Effect.MODE)}
    assert must == {0x98, 0xA6, 0xB1, 0xB9, 0xC7, 0xD8, 0xE1, 0xE3, 0xE4}
    assert must <= set(layout.OPCODE_BLOCKS)
    assert set(chipcmds.UNLISTED_ERASE_ALIASES) == {0xD7, 0xDC}
    assert set(chipcmds.KEPT_THOUGH_QUIET) == {0x99, 0xA7, 0xAB, 0xC1}
    assert all(COMMANDS[o].effect is Effect.QUIET for o in chipcmds.KEPT_THOUGH_QUIET)


def test_every_opcode_from_0x94_up_is_refused_listed_and_quiet_or_unlisted():
    refused, quiet, unlisted = set(), set(), set()
    for opcode in range(0x94, 0x100):
        if opcode in layout.OPCODE_BLOCKS:
            refused.add(opcode)
        elif opcode in COMMANDS:
            assert COMMANDS[opcode].effect in (Effect.QUIET, Effect.PROGRAM), hex(opcode)
            quiet.add(opcode)
        else:
            unlisted.add(opcode)
    assert quiet == LISTED_QUIET_FROM_94
    assert len(refused) == 15 and len(unlisted) == 108 - 15 - 9 == 84


def test_no_refused_block_is_one_the_old_list_allowed_back_in_and_every_old_one_stays():
    old = {0xA6, 0xA7, 0xAB, 0x99, 0xB1, 0xB9, 0xC1, 0xC7, 0xD7, 0xD8}
    assert old <= set(layout.OPCODE_BLOCKS)
    assert set(layout.OPCODE_BLOCKS) - old == {0x98, 0xDC, 0xE1, 0xE3, 0xE4}


def test_blocks_the_flash_layout_uses_are_still_available():
    """The slot, data, probe and library blocks of free_space_architecture.md section 3."""
    used = [0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xA8, 0xFF] + [b for b in range(0xB0, 0xD0)
                                                               if b not in (0xB1, 0xB9, 0xC1, 0xC7)]
    for block in used:
        assert layout.protected_reason(block << 16) is None, hex(block)
    assert sum(1 for b in range(0xB0, 0xD0) if layout.protected_reason(b << 16)) == 4
