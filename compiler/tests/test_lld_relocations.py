"""ld.lld fills in every relocation the assembler makes. The expected bytes are computed here from the meaning of each type, so this is a
second implementation of the table in patch 0002.
"""
import json
import re
import subprocess

import aeon_run as ar
import asm_lines
import elfutil
import pytest
from assembler import NO_POLICY, build, forms, needs_mc

pytestmark = [needs_mc, pytest.mark.skipif(ar.LLD is None, reason="ld.lld is not built")]
ROWS = json.loads((ar.HERE.parent / "isa/reloc_types.json").read_text())["rows"]
TEXT = 0x534000


def field_types() -> dict[int, tuple]:
    """The table of patch 0002, read from the patch with the numbers of patch 0001 ."""
    numbers = {}
    for patch in sorted((ar.HERE.parent / "patches").glob("*.patch")):
        numbers |= {n: int(v) for n, v in re.findall(r"^\+ELF_RELOC\((R_AEON_\w+),\s*(\d+)\)", patch.read_text(), re.M)}
    lld = (ar.HERE.parent / "patches/0002-lld-aeon.patch").read_text()
    rows = re.findall(r"^\+\s*\{(R_AEON_\w+), Kind::(\w+), (\d), (\d), (\d+), (\d)\}", lld, re.M)
    assert len(rows) == 23 and all(r[0] in numbers for r in rows), (len(rows), numbers)
    return {numbers[r[0]]: (r[1], *map(int, r[2:])) for r in rows}


def value(kind: str, target: int, place: int, shift: int) -> int:
    return {"Lo": target, "Hi": target >> 16, "UHi": (target + 0x8000) >> 16, "Scaled": target >> shift, "PCRel": target - place,
            "AbsUnsigned": target}[kind]


def test_every_relocation_of_the_assembler(tmp_path):
    types, by_name = field_types(), {f["mnemonic"]: f for f in forms()}
    done = set()
    for row in ROWS:
        kind, window, low, width, shift = types.get(row["type"], (None,) * 5)
        if kind is None or (row["type"], row["specifier"]) in done:
            continue
        done.add((row["type"], row["specifier"]))
        form = by_name[row["mnemonic"]]
        values = [asm_lines.typical(o, i) for i, o in enumerate(form["operands"])]
        spec = row["specifier"]
        values[row["operand"]] = {"none": "sym", "uhi": "_hi(sym)"}.get(spec, f"{spec}(sym)")
        # more code follows: hi() on bg.addi gets the type of bg.movhi, whose three bytes reach past the end of bg.addi
        elf = build(tmp_path, asm_lines.fmt(form, values) + "\n bt.nop 0\n bt.nop 0", NO_POLICY)
        assert elf is not None, row
        (reloc,) = elf.relocs()
        assert (reloc.type, reloc.offset) == (row["type"], row["offset"]), row
        before = elf.section(".text").data
        place = TEXT + reloc.offset
        target = {"PCRel": place + 24, "AbsUnsigned": 0x5C}.get(kind, 0x123498AC)
        out = tmp_path / "t.elf"
        script = tmp_path / "t.ld"
        script.write_text(f"sym = {target:#x};\nSECTIONS {{ . = {TEXT:#x}; .text : {{ *(.text) }} }}\n")
        r = subprocess.run([ar.LLD, "-m", "aeonelf", "-e", "0", "-T", script, tmp_path / "t.o", "-o", out], capture_output=True, text=True)
        assert r.returncode == 0, (row, r.stderr)
        after = elfutil.Elf(out.read_bytes()).section(".text").data[:len(before)]
        mask = ((1 << width) - 1) << low
        want = int.from_bytes(before[reloc.offset:reloc.offset + window], "big") & ~mask
        want |= value(kind, target + reloc.addend, place, shift) << low & mask
        expected = before[:reloc.offset] + want.to_bytes(window, "big") + before[reloc.offset + window:]
        assert after == expected, (row, before.hex(), after.hex(), expected.hex())
    assert len({t for t, _ in done}) >= 20, sorted(done)


def test_a_data_word(tmp_path):
    source = ".long sym+4"
    elf = build(tmp_path, source, NO_POLICY)
    assert len(elf.relocs()) == 1
    (tmp_path / "t.ld").write_text("sym = 0x11223344;\nSECTIONS { . = 0x1000; .text : { *(.text) } }\n")
    subprocess.run([ar.LLD, "-m", "aeonelf", "-e", "0", "-T", tmp_path / "t.ld", tmp_path / "t.o", "-o", tmp_path / "t.elf"], check=True)
    assert elfutil.Elf((tmp_path / "t.elf").read_bytes()).section(".text").data[:4].hex() == "48332211"


def test_a_branch_out_of_reach_is_an_error(tmp_path):
    build(tmp_path, "bn.bf sym", NO_POLICY)
    (tmp_path / "t.ld").write_text("sym = 0x900000;\nSECTIONS { . = 0x1000; .text : { *(.text) } }\n")
    r = subprocess.run([ar.LLD, "-m", "aeonelf", "-e", "0", "-T", tmp_path / "t.ld", tmp_path / "t.o", "-o", tmp_path / "t.elf"], capture_output=True, text=True)
    assert r.returncode and "out of range" in r.stderr, r.stderr
