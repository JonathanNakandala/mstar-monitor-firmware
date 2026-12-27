"""The assembler and disassembler: every instruction form there and back, the short names that pick a length (`b.`, `l.`), byte order,
directives, object files, and agreement with the decoder of the emulator.
"""
import random
import re
import subprocess

import aeon_run as ar
import asm_lines
import pytest
import td_model
from assembler import NO_POLICY, assemble, build, disassemble, forms, needs_mc, one, text_of

pytestmark = needs_mc
BIG = (NO_POLICY, "-aeon-byte-order=eb")
needs_emu = pytest.mark.skipif(ar.EMU is None, reason="the emulator is not built")


def size(tmp, source: str) -> int:
    return len(text_of(tmp, source, *BIG))


def test_every_form_assembles_and_reads_back():
    """One typical line per form: the length is right, and the disassembler's text gives the same bytes again."""
    table = forms()
    lines = [asm_lines.typical_line(f) for f in table]
    first, err = assemble("\n".join(lines) + "\n", NO_POLICY)
    assert len(first) == len(table) == 508, err
    assert [len(h) // 2 for h, _ in first] == [f["size"] for f in table]
    shown = disassemble("".join(h for h, _ in first))
    assert [h for h, _ in shown] == [h for h, _ in first]
    again, err = assemble("\n".join(t for _, t in shown) + "\n", NO_POLICY)
    assert [h for h, _ in again] == [h for h, _ in first], err


def emu_decode(hexs: str) -> dict[int, tuple[str, str]]:
    """{offset: (mnemonic, operands)} as the emulator's decoder prints them."""
    out, step = {}, 24 * 10000  # a multiple of 2, 3 and 4 bytes, so that no instruction is cut
    for at in range(0, len(hexs), step):
        r = subprocess.run([ar.EMU, "decode", hexs[at:at + step], "--pc", hex(at // 2), "--names", "vendor", "--count", "1000000"],
                           capture_output=True, text=True, timeout=600)
        assert r.returncode == 0, r.stderr
        for line in r.stdout.splitlines():
            p = line.split(None, 3)
            if len(p) >= 3 and p[2] != "invalid":  # the note about a cut tail
                out[int(p[0], 16)] = (p[2], p[3].replace(" ", "").replace("0x", "") if len(p) > 3 else "")
    return out


def split(text: str) -> tuple[str, str]:
    name, _, operands = text.partition(" ")
    return name, operands.replace(" ", "").replace("0x", "")


def ours_at(hexs: str) -> dict[int, tuple[str, str]]:
    out, at = {}, 0
    for h, text in disassemble(hexs):
        out[at] = split(text)
        at += len(h) // 2
    return out


@needs_emu
@pytest.mark.parametrize("name,base,bits,length", [("bt.addi", 0x9C00, 10, 2), ("bn.addi", 0x1C0000, 18, 3)])
def test_all_values_of_a_short_form_decode_as_in_the_emulator(name, base, bits, length):
    hexs = "".join(f"{base | i:0{length * 2}x}" for i in range(1 << bits))
    mine = ours_at(hexs)
    assert mine == emu_decode(hexs) and {n for n, _ in mine.values()} == {name}


def has_a_field_we_refuse(form, word: int) -> bool:
    """The word is of this form and sets a field that has no operand in the assembler's syntax."""
    n = len(form.pattern)
    if any(c in "01" and (word >> (n - 1 - i)) & 1 != int(c) for i, c in enumerate(form.pattern)):
        return False
    return any((word >> (n - 1 - i)) & 1 for i, c in enumerate(form.pattern) if c in form.unmapped)


@needs_emu
def test_random_words_of_every_form_decode_as_in_the_emulator():
    rng, table = random.Random(11), td_model.load_forms()
    lossy = [f for f in table if f.unmapped]
    words = {2: [], 3: [], 4: []}
    for f in table:
        for _ in range(40):
            w = int("".join(c if c in "01" else rng.choice("01") for c in f.pattern), 2)
            if not any(g.length == f.length and has_a_field_we_refuse(g, w) for g in lossy):
                words[f.length].append(w)
    compared = 0
    for length, some in words.items():
        hexs = "".join(f"{w:0{length * 2}x}" for w in some)
        mine, theirs = ours_at(hexs), emu_decode(hexs)
        both = mine.keys() & theirs.keys()  # after a byte that is no instruction the two may continue at different places
        for at in both:
            a, b = mine[at], theirs[at]
            if a[0] == ".byte":
                assert b[0] in (".word", "bg.loop", "bg.dma_op"), (a, b)
            elif a[0] in ("bg.btb", "bg.loop", "bg.loopi"):  # the emulator leaves out the last operand
                assert a[0] == b[0] and a[1].startswith(b[1]), (a, b)
            else:
                assert a == b
        assert len(both) >= 0.9 * min(len(mine), len(theirs))
        compared += len(both)
    assert compared >= 20000


def test_a_word_that_cannot_be_written_back_is_shown_as_bytes():
    loop = int("101011" + "00001" + "000000000" + "0" + "0000000010" + "1", 2)
    assert disassemble(f"{loop:08x}")[0][1].startswith("bg.loop")
    assert disassemble(f"{loop | 1 << 15:08x}")[0][1].startswith(".byte")  # this field has no operand
    assert disassemble("e0000000")[0][1] == ".byte 224"


def test_a_load_into_r0_is_refused():
    for line in ("bg.lbs r0,4(r3)", "bn.lbz r0,4(r3)", "bt.stack r0,1,0"):
        assert not one(line, NO_POLICY), line
    assert one("bg.lbs r4,4(r3)", NO_POLICY)


def test_the_length_of_the_short_branch_names(tmp_path):
    """`l.` branches take 3 bytes (bn) or 4 (bg) by the constant, and grow with the distance."""
    assert size(tmp_path, "l.beqi r4,3,L\nL:") == 3 and size(tmp_path, "l.beqi r4,4,L\nL:") == 4 and size(tmp_path, "l.beqi r4,-4,L\nL:") == 3
    assert size(tmp_path, "L:\n.space 100\nl.bnei r7,0,L") == 103 and size(tmp_path, "L:\n.space 200\nl.bnei r7,0,L") == 204
    assert size(tmp_path, "l.bnei r7,0,L\n.space 100\nL:") == 103 and size(tmp_path, "l.bnei r7,0,L\n.space 200\nL:") == 204
    assert size(tmp_path, "b.bf L\n.space 40000\nL:") == 40004
    assert size(tmp_path, "b.addi r1,r1,-8") == 2 and size(tmp_path, "b.addi r3,r4,1") == 3 and size(tmp_path, "b.addi r3,r4,300") == 4
    assert size(tmp_path, "l.bgtu r25,r7,L\nL:") == 4


def test_the_length_of_b_j(tmp_path):
    for distance, jump in ((100, 2), (508, 2), (509, 3), (131000, 3), (131068, 4)):
        assert size(tmp_path, f"b.j L\n.space {distance}\nL:\nbt.nop 0") == distance + jump + 2, distance


def test_a_target_in_another_file_gets_the_longest_branch(tmp_path):
    assert text_of(tmp_path, "b.j ext\nbt.nop 0", *BIG).hex() == "e40000018001"
    assert text_of(tmp_path, "l.beqi r4,0,ext\nbt.nop 0", *BIG).hex() == "5c8001d40000038001"  # a compare, then bg.bf


def test_a_large_constant_needs_a_compare_first(tmp_path):
    assert text_of(tmp_path, "l.beqi r4,40,L\nL:", *BIG).hex() == "5c850120000d"
    assert text_of(tmp_path, "l.beqi r4,4,L\nL:", *BIG).hex() == "d0840022"


def test_an_explicit_short_branch_is_not_made_longer(tmp_path):
    assert build(tmp_path, "L:\n.space 200\nbn.bnei r7,0,L", *BIG) is None


def test_missing_compares_swap_their_operands():
    assert one("bn.sfges r3,r4", NO_POLICY) == ""  # there is no such instruction
    assert one("b.sfges r3,r4", NO_POLICY) == one("bn.sfles r4,r3", NO_POLICY) != ""
    assert one("b.sfltu r3,r5", NO_POLICY) == one("bn.sfgtu r5,r3", NO_POLICY) != ""


@pytest.mark.parametrize("mode,insn,data", [("eb", "1c6405", "11223344"), ("el-ebinst", "1c6405", "44332211"), ("el", "05641c", "44332211")])
def test_byte_order(tmp_path, mode, insn, data):
    """The firmware uses el-ebinst: instructions most significant byte first, data least significant byte first."""
    got = text_of(tmp_path, "bn.addi r3,r4,5\n.long 0x11223344\n", f"-aeon-byte-order={mode}", NO_POLICY)
    assert got.hex() == insn + data


def test_data_directives(tmp_path):
    source = '.byte 1,2\n.short 0x1234\n.long 0x01020304\n.string "ab"\n.ascii "c"\n.space 2'
    assert text_of(tmp_path, source, NO_POLICY).hex() == "0102" "3412" "04030201" "616200" "63" "0000"


def test_the_object_file(tmp_path):
    source = ".abi 3\n.section .text\n.global f\n.type f, @function\nf:\nbt.mov r3,r4\n.L1:\nb.jr r9\n.size f, .-f\n"
    elf = build(tmp_path, source, *BIG)
    assert (elf.machine, elf.flags, elf.abiversion) == (0x8466, 2, 3)
    assert [s.name for s in elf.sections if s.name in (".text", ".data", ".bss")] == [".text", ".data", ".bss"]
    names = {s[0] for s in elf.symbols()}
    assert "f" in names and ".L1" not in names


def test_nothing_is_written_when_a_line_is_wrong(tmp_path):
    assert build(tmp_path, "bt.mov r3,r4\nbn.addi r3,r4,1000\n", *BIG) is None
    assert not (tmp_path / "t.o").exists()


def test_registers_and_expressions():
    assert one("bn.addi r03,r4,5", NO_POLICY) == one("bn.addi v3,a4,5", NO_POLICY) != ""
    for bad in ("R3", "sp", "%r3", "3", "r32"):
        assert not one(f"bn.addi {bad},r4,5", NO_POLICY), bad
    for a, b in (("bg.addi r3,r4,0xfffffff0", "bg.addi r3,r4,-16"), ("bg.addi r3,r4,10000-1", "bg.addi r3,r4,9999"),
                 ("bg.movhi r3,hi(0x12345678)", "bg.movhi r3,0x1234")):
        assert one(a, NO_POLICY) == one(b, NO_POLICY) != "", a


def test_a_register_name_where_a_number_belongs_is_a_symbol(tmp_path):
    assert [(r.offset, r.type, r.sym) for r in build(tmp_path, "bn.nop r1", *BIG).relocs()] == [(1, 47, "r1")]


def test_what_is_left_in_the_field_of_a_relocation(tmp_path):
    assert text_of(tmp_path, "bn.nop sym+0x12345", *BIG).hex() == "002345"
    assert text_of(tmp_path, "bn.lbz r3,sym+5(r5)", *BIG).hex() == "106505"
    assert text_of(tmp_path, "bn.lhs r3,sym+5(r5)", *BIG).hex() == "086500"


def test_hi_and_lo_do_nothing_on_a_branch_target(tmp_path):
    assert text_of(tmp_path, "bt.j hi(L)\nL:", *BIG) == text_of(tmp_path, "bt.j L\nL:", *BIG)


def test_errors_name_the_line():
    _, err = assemble("bt.nop 0\nbn.addi r3,r4,1000\n", NO_POLICY)
    assert re.search(r":2:\d+: error: ", err), err
