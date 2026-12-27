"""What the C files of live calibration may touch: no flash and no EEPROM write, and only the listed scaler registers."""

import re
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]


def test_nothing_writes_flash_or_eeprom_or_a_register_outside_the_list():
    source = "".join(p.read_text() for p in [*HERE.glob("*.c"), *HERE.glob("*.h")])
    code = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    # The one EEPROM call is a read: the factory table, to know which monitor a stored 3D table was made for (keep.c).
    read = "fw_eeprom_read(CAL_FACTORY_AT + unit_at, piece, n);"
    assert code.count(read) == 1
    assert not re.search(r"flash_(write|erase|program)|eeprom|F0_?02|0xa020|PWM|duty", code.replace(read, ""), re.I)
    assert code.count("fw_riu_write_masked(") == 3, "the declaration and two calls in hold()"
    registers = {bank: {f for b, f in re.findall(r"(?:XC|R)\((0x[0-9a-f]{2}), (0x[0-9a-f]{2})", code) if b == bank}
                 for bank in re.findall(r"(?:XC|R)\((0x[0-9a-f]{2}), 0x", code)}
    assert registers == {"0x2b": {"0xc0", "0xc4", "0xc7", "0xc8", "0xd2"}, "0x1c": {f"0x{n:x}" for n in range(0x4B, 0x51)},
                         "0x1a": {"0x08"}, "0x10": {"0x4c"}, "0x7a": {"0x02", "0x04"}}
