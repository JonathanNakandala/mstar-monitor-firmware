"""Build, disassembler, comparison and the closed ranges. No firmware needed: every program here is our own."""

import hashlib
import json
import random
import re
import subprocess

import pmfolder
import pytest
from disasm8051 import TABLE, decode
from sdcc8051 import BuildError, build, read_ihx

HERE = pmfolder.Path(__file__).resolve().parents[1]
COMPARE = HERE / "examples/compare"


def test_a_damaged_hex_line_is_refused():
    assert read_ihx(":02010000AABB98") == {0x100: 0xAA, 0x101: 0xBB}
    with pytest.raises(BuildError, match="damaged"):
        read_ihx(":02010000AABB99")


def bit_number(byte, bit):
    return bit + (byte if byte >= 0x80 else (byte - 0x20) * 8)


def test_the_disassembler_agrees_with_sdccs_assembler(sdcc, tmp_path):
    """Every opcode: machine code to text here, text back to machine code by `sdas8051`."""
    r, expected, lines = random.Random(8051), {}, [".module all", ".area CSEG (ABS,CODE)"]
    for op in (n for n in range(256) if TABLE[n]):
        for n in range(4):
            at = 0x1000 + op * 64 + n * 16
            code = bytes([op]) + r.randbytes(2)
            i = decode(b"\0" * at + code, at)
            expected |= {at + k: b for k, b in enumerate(code[: i.size])}
            # the assembler wants plain bit numbers, so 0x2F.3 and 0xD8.1 are worked out here
            text = re.sub(r"0x(\w\w)\.(\d)", lambda m: hex(bit_number(int(m[1], 16), int(m[2]))), i.text)
            lines += [f".org 0x{at:04X}", f"  {text}"]
    (tmp_path / "all.asm").write_text("\n".join(lines) + "\n")
    made = build([tmp_path / "all.asm"], tmp_path / "all")
    got = read_ihx((tmp_path / "all-build/linked.ihx").read_text())
    assert made.base == 0x1000 and got == expected


@pytest.mark.parametrize(("text", "why"), [
    ("unsigned char n = 3; unsigned char f(void) { return n++; }", "starting value"),
    ("__idata unsigned char n; unsigned char f(void) { return n++; }", "internal memory"),
    ("static __bit n; void f(void) { n = !n; }", "internal memory"),
])
def test_code_that_cannot_live_beside_another_program_is_refused(sdcc, tmp_path, text, why):
    (tmp_path / "f.c").write_text(text)
    with pytest.raises(BuildError, match=why):
        build([tmp_path / "f.c"], tmp_path / "f", code=0xC000, whole_program=False)


def case(tmp_path, source="mine.c", **changes):
    from pm_compare import load_case

    c = load_case(COMPARE / "case.toml")
    c.source = COMPARE / source
    for name, value in changes.items():
        setattr(c, name, value)
    return c


def test_the_c_version_does_the_same(sdcc, core, tmp_path):
    from pm_compare import compare

    count, first, _ = compare(case(tmp_path), None, tmp_path, 500)
    assert (count, first) == ({"same": 500}, "")


def test_a_mistake_is_found(sdcc, core, tmp_path):
    from pm_compare import compare

    count, first, _ = compare(case(tmp_path, "mistake.c"), None, tmp_path, 500)
    assert count["different"] and "original  call 0x180" in first


@pytest.mark.parametrize(("change", "seen"), [
    ("LEVEL = target;", "write 0x8011"),  # leaves out one register write
    ("arrived(target);", "call 0x180"),  # leaves out one call
])
def test_each_side_effect_is_compared(sdcc, core, tmp_path, change, seen):
    from pm_compare import compare

    text = (COMPARE / "mine.c").read_text()
    assert text.count(change) == 1
    (tmp_path / "less.c").write_text(text.replace(change, ""))
    count, first, _ = compare(case(tmp_path, source=tmp_path / "less.c"), None, tmp_path, 200)
    assert count["different"] and seen in first


def test_a_run_that_never_returns_is_not_called_the_same(sdcc, core, tmp_path):
    from pm_compare import compare

    (tmp_path / "loop.asm").write_text(".module l\n.area CSEG (ABS,CODE)\n.org 0x100\nl: sjmp l\n")
    (tmp_path / "loop.c").write_text("void f(void) { for (;;) ; }\n")
    c = case(tmp_path, source=tmp_path / "loop.c", asm=tmp_path / "loop.asm", function="f", args=[], returns="none")
    count, _, _ = compare(c, None, tmp_path, 3, budget=1000)
    assert count == {"neither returned": 3}


def test_code_is_not_put_over_the_original(sdcc, core, tmp_path):
    from pm_compare import CaseError, compare

    with pytest.raises(CaseError, match="not blank"):
        compare(case(tmp_path, code=0x0100), None, tmp_path, 1)


# --- the closed ranges, on a made-up program ---------------------------------------------------------------------------

MASK, SECRET = (0x40, 0x10), b"0123456789abcdef"


def made_up_folder(tmp_path, verdict="mirrored"):
    """Two banks. Reset jumps to 0x100, which calls 0x120 and then runs into the masked range by a jump."""
    window = 0x200
    code = bytearray(b"\xff" * window)
    code[0:3] = b"\x02\x01\x00"
    code[0x100:0x106] = b"\x12\x01\x20\x02\x00\x40"
    code[0x120:0x121] = b"\x22"
    shown = bytearray(code)
    code[MASK[0] : sum(MASK)], shown[MASK[0] : sum(MASK)] = SECRET, bytes(MASK[1])
    folder = tmp_path / "pm"
    folder.mkdir()
    banks = []
    for n in (0, 1):
        (folder / f"pm_bank{n}.bin").write_bytes(shown)
        policy = {"mirror": {"verdict": verdict, "common_end": 0x130}} if n else None
        banks.append({"bank": n, "file": f"pm_bank{n}.bin", "code_end": 0x121, "flash_start": n * window, "bank_policy": policy,
                      "masked": [{"offset": MASK[0], "length": MASK[1], "kind": "key"}]})
    (folder / "pm.json").write_text(json.dumps({"schema": pmfolder.SCHEMA, "banks": banks}))
    (tmp_path / "dump").write_bytes(code * 2)
    return folder


def test_a_masked_range_is_neither_listed_nor_run(core, tmp_path):
    from mcu8051 import Mcu, McuError
    from pm_explore import functions, show
    from pmflow import Explorer

    program = pmfolder.load(made_up_folder(tmp_path), tmp_path / "dump")
    e = Explorer(program)
    assert set(e.follow()) == {(0, 0), (0, 0x120)}
    assert len(functions(e)) == 3
    assert "masked from here" in "\n".join(show(e, (0, 0)))
    for image in program.images():
        assert SECRET not in image
    with Mcu(*program.images()) as m, pytest.raises(McuError, match="unknown instruction"):
        m.run_to([], budget=20)


@pytest.mark.parametrize("address", [0x38, 0x48, 0x57])
def test_nothing_is_put_in_or_beside_a_masked_range(tmp_path, address):
    program = pmfolder.load(made_up_folder(tmp_path))
    with pytest.raises(pmfolder.FolderError, match="masked"):
        program.images({0: {address: b"\0"}})


def test_a_bank_the_mask_may_not_cover_is_left_out(tmp_path):
    program = pmfolder.load(made_up_folder(tmp_path, "partial"))
    assert [b.number for b in program.banks] == [0] and "left out" in program.left_out


def test_another_dump_is_refused(tmp_path):
    folder = made_up_folder(tmp_path)
    data = bytearray((tmp_path / "dump").read_bytes())
    data[0x101] ^= 1
    (tmp_path / "dump").write_bytes(data)
    with pytest.raises(pmfolder.FolderError, match="not the one"):
        pmfolder.load(folder, tmp_path / "dump")


def test_the_commands_answer_help():
    import sys

    for tool in ("sdcc8051", "pm_compare", "pm_explore", "pm_hook"):
        done = subprocess.run([sys.executable, str(HERE / f"{tool}.py"), "--help"], capture_output=True, text=True)
        assert done.returncode == 0 and "usage" in done.stdout


# --- with the owner's dump ---------------------------------------------------------------------------------------------

def test_the_dells_functions_are_found(core, extracted):
    from pmflow import Explorer

    e = Explorer(pmfolder.load(extracted))
    found = e.follow()
    assert len(found) > 850
    assert max(len(e.callers(p)) for p in found) > 100


def test_a_routine_equals_itself_through_c(sdcc, core, extracted, dump, tmp_path):
    """The whole path on real firmware, with a C function that only calls the original."""
    from pm_compare import Case, compare

    (tmp_path / "same.c").write_text("void f(void) __naked { __asm\n ljmp 0xB106\n __endasm; }\n")
    c = Case(tmp_path, 0xB106, [], "none", tmp_path / "same.c", "f")
    count, first, _ = compare(c, extracted, tmp_path, 50, dump=dump)
    assert (count, first) == ({"same": 50}, "")


SETTINGS = [(0, 0x0442, 0xFF), (0, 0x3A20, 0xFF), (0, 0x3A21, 3), (0, 0x3A22, 0xFF), (0, 0x3A23, 3), (3_000_000, 0x5F8B, 2)]


def test_a_hook_runs_and_the_program_goes_on_as_before(sdcc, core, extracted, dump, tmp_path):
    from pm_hook import watch, make

    before_all = hashlib.sha256(dump.read_bytes()).digest()
    program = pmfolder.load(extracted, dump)
    hook = make(program, 0, 0xAA31, HERE / "examples/hook/hook.c", "on_pass", tmp_path)
    before = watch(program.images(), 4_000_000, SETTINGS, 0x7F00)
    after = watch(hook.images, 4_000_000, SETTINGS, 0x7F00)
    assert not before.touched_ours and not any(before.ours)
    assert before.written == after.written
    at = {k: v - 0x7F00 for k, v in hook.made.symbols.items() if v >= 0x7F00}
    assert int.from_bytes(after.ours[at["_passes"] : at["_passes"] + 2], "little") > 100
    assert after.ours[at["_diary"]] == 3
    assert hashlib.sha256(dump.read_bytes()).digest() == before_all


@pytest.mark.parametrize(("site", "why"), [(0x0100, "common code"), (0xAA2E + 1, "no `lcall`"), (0xF000, "blank")])
def test_a_wrong_place_for_a_hook_is_refused(sdcc, core, extracted, dump, tmp_path, site, why):
    from pm_hook import HookError, make

    with pytest.raises(HookError, match=why):
        make(pmfolder.load(extracted, dump), 0, site, HERE / "examples/hook/hook.c", "on_pass", tmp_path)


def test_a_hook_is_not_put_over_the_program(sdcc, core, extracted, dump, tmp_path):
    from pm_hook import HookError, make

    with pytest.raises(HookError, match="not blank"):
        make(pmfolder.load(extracted, dump), 0, 0xAA31, HERE / "examples/hook/hook.c", "on_pass", tmp_path, code=0x9000)
