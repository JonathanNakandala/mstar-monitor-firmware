"""Read the instruction forms from the Rust decoder's tables.

The encodings are written down once, in `emulator-rs/crates/emu-aeon-decode/src/tables/*.rs`, as rows
`("name", "pattern", "operands")`. In a pattern `0` and `1` are fixed bits, `-` is a reserved bit that must be zero, `.` is a
reserved bit that is ignored, and every other character is a field: its bits are put together, most significant first.
"""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TABLES = ROOT / "emulator-rs/crates/emu-aeon-decode/src/tables"
TABLE_ORDER = ["bt_0", "bn_0", "bn_1", "bg_0", "bg_1", "bg_2", "mv_0"]  # the order of `ALL` in tables/mod.rs
ROW = re.compile(r'\(\s*"([a-z0-9_.]+)",\s*"([^"]*)",\s*"([^"]*)",?\s*\)')
NONZERO = {"bg.lbs": "?"}  # forms that do not exist when the named field is zero (NONZERO in form.rs)


def read_rows():
    """[(table, name, pattern, operands)] in table order."""
    rows = []
    for table in TABLE_ORDER:
        for name, pattern, spec in ROW.findall((TABLES / f"{table}.rs").read_text()):
            rows.append((table, name, pattern, spec))
    return rows


def source_hashes():
    """sha256 (first 16 hex digits) of each table file without its comments."""
    out = {}
    for p in (TABLES / f"{t}.rs" for t in TABLE_ORDER):
        code = "\n".join(line for line in p.read_text().splitlines() if not line.startswith("//"))
        out[str(p.relative_to(ROOT))] = hashlib.sha256(code.encode()).hexdigest()[:16]
    return out


def group_of(name):
    """The kind of instruction, from its name: core, mac, dsp, fpu, lwq or vector."""
    if name.startswith("mv."):
        return "vector"
    base = name.split(".", 1)[1]
    if re.match(r"p?a(mac|mul|msb|madd|msub)", base):
        return "mac"
    if re.search(r"(^|_)lwqq?$", base):
        return "lwq"
    if name.startswith("bn.") and (re.search(r"(sf|df)$", base) or re.match(r"(sf|df)2", base)):
        return "fpu"
    if base.endswith("_s") or re.match(r"(satdep|sat|abs|bsa|crc|conjc|pack|dsl|dsr|muladd|mulsub|swab|bitrev|count1)", base):
        return "dsp"
    return "core"


def parse_pattern(pattern):
    """The bits of a pattern (bit 0 is the least significant bit of the instruction word)."""
    bits = len(pattern)
    fixed_mask = fixed_value = zero_mask = ignored_mask = 0
    fields = {}
    for i, c in enumerate(pattern):
        place = bits - 1 - i
        if c in "01":
            fixed_mask |= 1 << place
            fixed_value |= (c == "1") << place
        elif c == "-":
            zero_mask |= 1 << place
        elif c == ".":
            ignored_mask |= 1 << place
        else:
            fields.setdefault(c, []).append(place)
    return bits, fixed_mask, fixed_value, zero_mask, ignored_mask, fields


def parse_operand(text):
    """One operand such as `rD`, `iIs0`, `tTs0`, `mXs1` or `a?`: kind, field, signed, shift (parse_spec in form.rs)."""
    lead, rest = text[0], text[1:]
    if lead == "r":
        return {"kind": "reg", "field": rest[0], "text": text}
    if lead == "v":
        return {"kind": "vreg", "field": rest[0], "text": text}
    if lead in "aq":
        return {"kind": "acc" if lead == "a" else "queue", "field": rest[0], "text": text}
    kind = {"i": "imm", "t": "target", "m": "mem"}[lead]
    return {"kind": kind, "field": rest[0], "signed": rest[1] == "s", "shift": int(rest[2]), "text": text}


def build_forms():
    """One dict per form."""
    forms = []
    for table, name, pattern, spec in read_rows():
        bits, fmask, fvalue, zmask, imask, fields = parse_pattern(pattern)
        digits = bits // 4
        forms.append({
            "mnemonic": name, "table": table, "group": group_of(name), "length": bits // 8, "pattern": pattern,
            "fixed_mask": f"0x{fmask:0{digits}x}", "fixed_value": f"0x{fvalue:0{digits}x}",
            "reserved_zero_mask": f"0x{zmask:0{digits}x}", "ignored_mask": f"0x{imask:0{digits}x}",
            "match_bits": bin(fmask | zmask).count("1"),
            "nonzero_field": NONZERO.get(name),
            "fields": {c: {"bits": p, "width": len(p)} for c, p in fields.items()},
            "operands": [parse_operand(s) for s in spec.split(",")] if spec else [],
        })
    return forms
