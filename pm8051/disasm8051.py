"""8051 machine code to text, one instruction at a time. The instruction set is public and fixed: 255 opcodes, 0xA5 unused."""

from dataclasses import dataclass

NAMES = {0x80: "P0", 0x81: "SP", 0x82: "DPL", 0x83: "DPH", 0x87: "PCON", 0x88: "TCON", 0x89: "TMOD", 0x8A: "TL0", 0x8B: "TL1",
         0x8C: "TH0", 0x8D: "TH1", 0x90: "P1", 0x98: "SCON", 0x99: "SBUF", 0xA0: "P2", 0xA8: "IE", 0xB0: "P3", 0xB8: "IP",
         0xD0: "PSW", 0xE0: "ACC", 0xF0: "B"}

# In the texts below: %d a direct address, %i an immediate byte, %b a bit, %r a relative jump, %w a 16-bit address or number,
# %p the 11-bit address of AJMP and ACALL. They take the bytes after the opcode in the order written here.
_SINGLE = {
    0x00: "nop", 0x02: "ljmp %w", 0x03: "rr a", 0x10: "jbc %b,%r", 0x12: "lcall %w", 0x13: "rrc a", 0x20: "jb %b,%r", 0x22: "ret",
    0x23: "rl a", 0x30: "jnb %b,%r", 0x32: "reti", 0x33: "rlc a", 0x40: "jc %r", 0x50: "jnc %r", 0x60: "jz %r", 0x70: "jnz %r",
    0x72: "orl c,%b", 0x73: "jmp @a+dptr", 0x74: "mov a,%i", 0x75: "mov %d,%i", 0x80: "sjmp %r", 0x82: "anl c,%b",
    0x83: "movc a,@a+pc", 0x84: "div ab", 0x90: "mov dptr,#%w", 0x92: "mov %b,c", 0x93: "movc a,@a+dptr", 0xA0: "orl c,/%b",
    0xA2: "mov c,%b", 0xA3: "inc dptr", 0xA4: "mul ab", 0xB0: "anl c,/%b", 0xB2: "cpl %b", 0xB3: "cpl c", 0xC0: "push %d",
    0xC2: "clr %b", 0xC3: "clr c", 0xC4: "swap a", 0xD0: "pop %d", 0xD2: "setb %b", 0xD3: "setb c", 0xD4: "da a",
    0xD5: "djnz %d,%r", 0xE0: "movx a,@dptr", 0xE2: "movx a,@r0", 0xE3: "movx a,@r1", 0xE4: "clr a", 0xF0: "movx @dptr,a",
    0xF2: "movx @r0,a", 0xF3: "movx @r1,a", 0xF4: "cpl a", 0x04: "inc a", 0x14: "dec a", 0xB4: "cjne a,%i,%r", 0xB5: "cjne a,%d,%r",
}
for _row, _name in ((0x40, "orl"), (0x50, "anl"), (0x60, "xrl")):
    _SINGLE[_row | 2], _SINGLE[_row | 3] = f"{_name} %d,a", f"{_name} %d,%i"
# rows whose columns 5 to 15 are the same operation on: a direct address, @R0, @R1, R0 to R7
_ROWS = {0x00: "inc {}", 0x10: "dec {}", 0x20: "add a,{}", 0x30: "addc a,{}", 0x40: "orl a,{}", 0x50: "anl a,{}", 0x60: "xrl a,{}",
         0x70: "mov {},%i", 0x80: "mov %d,{}", 0x90: "subb a,{}", 0xA0: "mov {},%d", 0xB0: "cjne {},%i,%r", 0xC0: "xch a,{}",
         0xD0: "djnz {},%r", 0xE0: "mov a,{}", 0xF0: "mov {},a"}


def _table() -> list[str | None]:
    table: list[str | None] = [None] * 256
    for row, text in _ROWS.items():
        for column in range(5, 16):
            operand = "%d" if column == 5 else f"@r{column - 6}" if column < 8 else f"r{column - 8}"
            table[row | column] = text.format(operand)
        if row in (0x20, 0x30, 0x40, 0x50, 0x60, 0x90):
            table[row | 4] = text.format("%i")
        table[row | 1] = "ajmp %p" if row & 0x10 == 0 else "acall %p"
    table[0xD6], table[0xD7] = "xchd a,@r0", "xchd a,@r1"
    for op, text in _SINGLE.items():
        table[op] = text
    table[0xA5] = None
    return table


TABLE = _table()
_SIZE = {"%d": 1, "%i": 1, "%b": 1, "%r": 1, "%w": 2, "%p": 1}
_CONDITIONAL = ("jbc", "jb", "jnb", "jc", "jnc", "jz", "jnz", "cjne", "djnz")


@dataclass(frozen=True)
class Instruction:
    address: int
    size: int
    text: str
    flow: str  # next, branch, jump, call, return, computed, undefined
    target: int | None = None
    pointer: int | None = None  # the number that MOV DPTR loads


def _direct(n: int) -> str:
    return NAMES.get(n, f"0x{n:02X}")


def _bit(n: int) -> str:
    return f"0x{0x20 + (n >> 3):02X}.{n & 7}" if n < 0x80 else f"{_direct(n & 0xF8)}.{n & 7}"


def decode(code: bytes, at: int) -> Instruction:
    pattern = TABLE[code[at]]
    if pattern is None:
        return Instruction(at, 1, f".db 0x{code[at]:02X}", "undefined")
    fields = [pattern[i : i + 2] for i in range(len(pattern)) if pattern[i] == "%"]
    size = 1 + sum(_SIZE[f] for f in fields)
    if at + size > len(code):
        return Instruction(at, 1, f".db 0x{code[at]:02X}", "undefined")
    data = list(code[at + 1 : at + size])
    if code[at] == 0x85:  # MOV direct,direct is the one instruction that stores its source first
        data.reverse()
    text, target, pointer = pattern, None, None
    for f in fields:
        value = data.pop(0)
        if f == "%w":
            value = value << 8 | data.pop(0)
            shown = f"0x{value:04X}"
            if code[at] == 0x90:
                pointer = value
            else:
                target = value
        elif f == "%r":
            target = at + size + (value - 256 if value > 127 else value) & 0xFFFF
            shown = f"0x{target:04X}"
        elif f == "%p":
            target = at + 2 & 0xF800 | code[at] >> 5 << 8 | value
            shown = f"0x{target:04X}"
        else:
            shown = f"#0x{value:02X}" if f == "%i" else _direct(value) if f == "%d" else _bit(value)
        text = text.replace(f, shown, 1)
    name, _, operands = text.partition(" ")
    flow = ("branch" if name in _CONDITIONAL else "jump" if name in ("ajmp", "ljmp", "sjmp") else "call" if name in ("acall", "lcall")
            else "return" if name in ("ret", "reti") else "computed" if code[at] == 0x73 else "next")
    return Instruction(at, size, f"{name:5} {operands}".rstrip(), flow, target, pointer)
