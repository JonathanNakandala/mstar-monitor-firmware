"""Values a restore must never write, whatever the backup says.

A rule names one stored byte and says which values the firmware can be given. Add a row to `RULES`
for each new finding (stored settings that stop boot); `restore` applies every rule
whose byte it could write, before anything is sent. A backup that breaks a rule comes from a store
that was already damaged: keep it, do not write it back. `offset` is an EEPROM offset. Bytes that are
never written (masked) are not judged: the restore cannot change them.
"""

from pydantic import BaseModel, ConfigDict

from . import regions

BOOT_MARKER = 0x27  # at 0x0C00; anything else makes the boot code overwrite factory data


class Rule(BaseModel):
    """`data[offset] & mask` must be one of `allowed`."""

    model_config = ConfigDict(frozen=True)

    offset: int
    allowed: frozenset[int]
    why: str
    mask: int = 0xFF


# Picture records : one per input and window.
INPUTS, WINDOWS = 4, 4
PICTURE_RECORDS, INPUT_STRIDE, WINDOW_STRIDE = 0x1CEB, 0x8C, 0x23


def _picture_rules(field: int, allowed: range, why: str) -> tuple[Rule, ...]:
    return tuple(
        Rule(offset=PICTURE_RECORDS + i * INPUT_STRIDE + w * WINDOW_STRIDE + field,
             allowed=frozenset(allowed), why=f"input {i} window {w} {why}")
        for i in range(INPUTS) for w in range(WINDOWS))


RULES: tuple[Rule, ...] = (
    Rule(offset=0x0C00, allowed=frozenset({BOOT_MARKER}),
         why="boot marker: restoring another value would make the boot code overwrite the factory "
             "data"),
    # Bit 0 clear starts the monitor into standby. The flag words are masked today, so this only
    # applies if they are ever written.
    Rule(offset=0x0C3B, allowed=frozenset({1}), mask=0x01,
         why="flag bit 0: cleared, the monitor starts into standby"),
    # Bit 5 clear : the firmware runs but takes no DDC/CI message, so no DDC restore
    # or rescue can follow. Also masked today.
    Rule(offset=0x0C3B, allowed=frozenset({0x20}), mask=0x20,
         why="flag bit 5: cleared, the monitor ignores DDC/CI"),
    *(Rule(offset=base + i, allowed=frozenset(range(101)),
           why=f"input {i} brightness (0..100): the firmware takes a larger value as it is")
      for base in (0x0C89, 0x0C99, 0x0CE4) for i in range(INPUTS)),
    *(Rule(offset=0x1F1B + i, allowed=frozenset(range(101)),
           why="contrast (0..100): the firmware takes a larger value as it is")
      for i in range(16)),
    Rule(offset=0x0C56, allowed=frozenset(range(3)), why="PIP/PBP mode (0..2)"),
    Rule(offset=0x0C58, allowed=frozenset(range(4)), why="main window input (0..3)"),
    Rule(offset=0x0C59, allowed=frozenset(range(4)), why="sub window input (0..3)"),
    *_picture_rules(1, range(3), "1D table select (0..2): a larger value can stop every boot"),
    *_picture_rules(9, range(7), "preset (0..6): no other preset exists, and the firmware does not "
                                 "correct it for every input"),
    *_picture_rules(0, range(2), "first record byte (0..1): outside the firmware's own range"),
)


MANAGER_RECORD_MAGIC = b"LB"  # fwtool/slot.py BAN_MAGIC


def manager_record_state(data: bytes) -> str:
    """What the slot manager makes of its 8 bytes, as manager_ab.s boot_facts reads them: "erased" (it may
    claim them), "record" (magic, check word and the CRC of the copy set aside), "torn" (its magic, wrong check:
    it may rewrite them) or "foreign" (someone else's: it never writes there)."""
    if len(data) != 8:
        raise ValueError(f"the manager record is 8 bytes, not {len(data)}")
    if data[:2] == b"\xff\xff":
        return "erased"
    if data[:2] != MANAGER_RECORD_MAGIC:
        return "foreign"
    crc = int.from_bytes(data[4:8], "little")
    check = ~(crc ^ crc >> 16) & 0xFFFF
    return "record" if int.from_bytes(data[2:4], "little") == check else "torn"


def problems(wanted: dict[str, bytes], rules: tuple[Rule, ...] = RULES) -> list[str]:
    """One line per rule broken by the bytes a restore of the `wanted` regions would write."""
    found = []
    for name, data in wanted.items():
        region = regions.BY_NAME[name]
        for rule in rules:
            if not region.contains(rule.offset) or region.is_masked(rule.offset):
                continue
            value = data[rule.offset - region.start]
            if value & rule.mask not in rule.allowed:
                found.append(f"{name}: {rule.offset:#06x} is {value:#04x}, {rule.why}")
    return found
