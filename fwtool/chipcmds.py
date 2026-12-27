"""Every first byte the MX25L12835F datasheet lists, and what each can do to this monitor.

Source: "MX25L12835F, 3V, 128Mb, v1.7.pdf" (P/N PM1795, Rev. 1.7, 11 Aug 2025), section 9 Table 5
("Command Set"), the per-command text of 9-1 to 9-39, and section 8 note 5. tests/test_chip_commands.py
re-extracts the first bytes from the PDF (when pdftotext is installed) and compares them with
COMMANDS, so a typo here is caught.

What the datasheet says about length:
  * Note 5 (section 8): for WREN, WRDI, WRSR, SE, BE32K, BE, CE, PP, 4PP, DP, ENSO, EXSO, WRSCUR,
    WPSEL, GBLK, GBULK, SPBLK, SUSPEND, RESUME, NOP, RSTEN, RST, EQIO, RSTQIO "CS# must go high
    exactly at the byte boundary; otherwise, the instruction will be rejected and not executed".
  * 9-19, 9-20, 9-21: erase "CS# must go high exactly at the byte boundary (the least significant
    bit of the address byte been latched-in)". 9-25 (DP): "after exactly eighth bits of the
    instruction code". 9-9 (WRSR): "exactly at the 8 bits or 16 bits data boundary".
  * 9-23 (PP): at least one data byte; more than 256 keeps the last 256; "CS# must go high exactly at
    the byte boundary".
  Read as: a command is executed only if its byte count is the one the command has. What the chip
  does with an EXTRA WHOLE BYTE on a fixed-length command is not stated anywhere (not known) (the text
  is about the bit boundary). That is assumption A1 of tests/test_slot_write_faults.py.
  Section 8 note 1 under Table 5: "It is not recommended to adopt any other code not in the command
  definition table, which will potentially enter the hidden mode." Opcodes not in COMMANDS are
  therefore (not known): nothing is known about them and nothing can fence them.

Protection state (inferred): WPSEL (security register bit 7, one-time programmable) is factory 0 and was
never read on this monitor; only SR = 0x00 and CR = 0x07 were. The advanced-protection commands
(WRLR, RDLR, WRPASS, RDPASS, PASSULK, WRSPB, ESSPB, SPBLK, RDSPBLK, WRDPB, RDDPB, GBLK, GBULK) are
"activated" only when WPSEL = 1 (9-30, 9-31-5), so with WPSEL = 0 they do nothing. They are treated as
hazards anyway because the 0 is inferred, not read.
"""

from dataclasses import dataclass
from enum import Enum


class Effect(Enum):
    QUIET = "reads, IDs, volatile or inert in SPI mode: changes nothing that fwtool depends on"
    PROGRAM = "programs flash bytes"
    ERASE = "erases flash"
    STATE = "changes protection or other state, some of it non-volatile or one-way"
    MODE = "changes the chip's mode (QPI, secured OTP, deep power-down): later commands do not work"


@dataclass(frozen=True)
class Command:
    name: str
    low: int  # shortest total length in bytes (opcode included) at which the chip acts
    high: int | None  # longest, or None when it runs on until CS# rises
    effect: Effect
    note: str = ""


Q, P, E, S, M = Effect.QUIET, Effect.PROGRAM, Effect.ERASE, Effect.STATE, Effect.MODE

COMMANDS: dict[int, Command] = {
    # read / write array
    0x03: Command("READ", 4, None, Q), 0x0B: Command("FAST READ", 5, None, Q),
    0xBB: Command("2READ", 4, None, Q), 0x3B: Command("DREAD", 5, None, Q),
    0xEB: Command("4READ", 4, None, Q, "needs QE; QE = 0 here"),
    0x6B: Command("QREAD", 5, None, Q),
    0x02: Command("PP", 5, 260, P),
    0x38: Command("4PP", 5, 260, P, "quad input, only with QE = 1; QE = 0 here (SR read live)"),
    0x20: Command("SE 4 KB", 4, 4, E), 0x52: Command("BE32K", 4, 4, E), 0xD8: Command("BE 64 KB", 4, 4, E),
    0x60: Command("CE", 1, 1, E), 0xC7: Command("CE", 1, 1, E),
    # register / setting
    0x06: Command("WREN", 1, 1, Q, "sets WEL: harmless alone"), 0x04: Command("WRDI", 1, 1, Q),
    0x05: Command("RDSR", 1, None, Q), 0x15: Command("RDCR", 1, None, Q),
    0x01: Command("WRSR", 2, 3, S, "BP, QE, SRWD, DC, ODS, TB: non-volatile"),
    0x68: Command("WPSEL", 1, 1, S, "one-way OTP bit"),
    0x35: Command("EQIO", 1, 1, M, "enters QPI until power cycle or F5"),
    0xF5: Command("RSTQIO", 1, 1, Q, "QPI only: ignored in SPI mode"),
    0xB0: Command("PGM/ERS suspend", 1, 1, Q, "nothing is running when a command is sent"),
    0x30: Command("PGM/ERS resume", 1, 1, Q),
    0xB9: Command("DP", 1, 1, M, "deep power-down: only RDP (AB) wakes it"),
    0xAB: Command("RDP / RES", 1, None, Q),
    0xC0: Command("SBL", 2, 2, Q, "volatile burst length: only 4READ wraps"),
    0x16: Command("RDFBR", 1, None, Q),
    0x17: Command("WRFBR", 5, 5, S, "fast boot register: changes how the chip starts"),
    0x18: Command("ESFBR", 1, 1, S),
    # ID / security
    0x9F: Command("RDID", 1, None, Q), 0xAF: Command("QPIID", 1, None, Q, "QPI only"),
    0x90: Command("REMS", 4, None, Q), 0x5A: Command("RDSFDP", 5, None, Q),
    0xB1: Command("ENSO", 1, 1, M, "main array unavailable; programs go to the OTP"),
    0xC1: Command("EXSO", 1, 1, Q, "not in OTP mode unless ENSO came first"),
    0x2B: Command("RDSCUR", 1, None, Q), 0x2F: Command("WRSCUR", 1, 1, S, "one-way lock-down"),
    0x7E: Command("GBLK", 1, 1, S, "WPSEL = 1 only"), 0x98: Command("GBULK", 1, 1, S, "WPSEL = 1 only"),
    0x2C: Command("WRLR", 3, 3, S, "non-volatile lock register"), 0x2D: Command("RDLR", 1, None, Q),
    0x28: Command("WRPASS", 9, 9, S, "one-time password"), 0x27: Command("RDPASS", 1, None, Q),
    0x29: Command("PASSULK", 9, 9, S),
    0xE3: Command("WRSPB", 5, 5, S, "non-volatile SPB, WPSEL = 1 only"),
    0xE4: Command("ESSPB", 1, 1, S, "non-volatile, WPSEL = 1 only"),
    0xE2: Command("RDSPB", 5, None, Q),
    0xA6: Command("SPBLK", 1, 1, S, "locks the SPBs until reset, WPSEL = 1 only"),
    0xA7: Command("RDSPBLK", 1, None, Q),
    0xE1: Command("WRDPB", 6, 6, S, "WPSEL = 1 only"), 0xE0: Command("RDDPB", 5, None, Q),
    # reset
    0x00: Command("NOP", 1, 1, Q), 0x66: Command("RSTEN", 1, 1, Q),
    0x99: Command("RST", 1, 1, Q, "only after RSTEN, which fwtool never sends"),
}

# Opcodes that the datasheet does not list but other makers' (or sibling) parts use for an erase or
# a 4-byte-address command. Not from this datasheet: from the other parts' datasheets, from memory (not known).
UNLISTED_ERASE_ALIASES = {
    0xD7: "sector erase (4 KB) on other makers' parts",
    0xDC: "64 KB block erase with a 4-byte address on larger parts: with a 256-byte program frame, "
          "the address would be a1 a0 d0 d1, which depends on the data",
}

# Listed opcodes that have been refused since the first version of the rule although they are QUIET
# by the table above: kept because "quiet" rests on the same assumption (a command is judged by its
# own length) that is (not known), and the blocks cost little. Removing one is a decision, not a correction.
KEPT_THOUGH_QUIET = {
    0x99: "RST: quiet without RSTEN",
    0xA7: "RDSPBLK: a read",
    0xAB: "RDP/RES: releases deep power-down, a read of the electronic ID",
    0xC1: "EXSO: leaves a mode that is never entered",
}


def hazards(from_opcode: int = 0x94) -> dict[int, str]:
    """Opcodes >= `from_opcode` that must not be the top address byte of a program: the listed
    commands that are not QUIET, the unlisted aliases, and the kept-though-quiet ones."""
    found = {}
    for opcode, command in COMMANDS.items():
        if opcode >= from_opcode and command.effect is not Effect.QUIET and command.effect is not Effect.PROGRAM:
            found[opcode] = f"{command.name}: {command.effect.value}" + (f" ({command.note})" if command.note else "")
    found.update({o: why + " [unlisted]" for o, why in UNLISTED_ERASE_ALIASES.items() if o >= from_opcode})
    found.update({o: why + " [quiet, kept]" for o, why in KEPT_THOUGH_QUIET.items() if o >= from_opcode})
    return dict(sorted(found.items()))
