"""The picture of the instruction bits: from the instruction table, and read back by the project's disassembler.

The compiler's programs are looked for in `AEON_LLVM_BIN`; without them that one test is skipped.
"""

import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TOOLS = Path(os.environ.get("AEON_LLVM_BIN") or REPO / "toolchain-work/llvm-build/bin")
spec = importlib.util.spec_from_file_location("gen_instruction_layout", REPO / "scripts/gen_instruction_layout.py")
layout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(layout)


def changed(monkeypatch, tmp_path, name: str, mnemonic: str, edit) -> None:
    data = json.loads(getattr(layout, name).read_text(encoding="utf-8"))
    edit(next(f for f in data["forms"] if f["mnemonic"] == mnemonic))
    path = tmp_path / f"{name}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(layout, name, path)


def test_the_committed_picture_is_up_to_date():
    assert layout.main(["--check"]) == 0


@pytest.mark.skipif(not (TOOLS / "llvm-objdump").is_file(), reason="the compiler is not built")
def test_the_disassembler_reads_every_example_back(tmp_path):
    forms, _ = layout.load()
    source, at, wanted = [], 0, []
    for name, values, _ in layout.EXAMPLES:
        raw = layout.example(forms[name], values)
        operands = layout.parts(forms[name], values)[2]
        if operands.endswith("target"):
            operands = operands.replace("target", f"{(at + values[-1]) & 0xFFFFFFFF:#x}")
        wanted.append((at, raw.hex(" "), name, operands))
        source.append(".byte " + ",".join(str(b) for b in raw))
        at += len(raw)
    (tmp_path / "x.s").write_text("\n".join(source) + "\n")
    subprocess.run([TOOLS / "llvm-mc", "-triple=aeon-unknown-elf", "-aeon-board=dell-up2718q", "-filetype=obj", "x.s", "-o", "x.o"],
                   cwd=tmp_path, check=True)
    out = subprocess.run([TOOLS / "llvm-objdump", "-d", "x.o"], cwd=tmp_path, check=True, capture_output=True, text=True).stdout
    got = [(int(a, 16), b.strip(), n, o) for a, b, n, o in re.findall(r"^ +([0-9a-f]+): ((?:[0-9a-f]{2} )+) *\t(\S+)\t(\S+)", out, re.M)]
    assert got == wanted


def test_the_bytes_in_the_description_are_those_of_the_picture():
    forms, _ = layout.load()
    page = (REPO / "docs/chip/instruction-reference.md").read_text(encoding="utf-8")
    for name, values, _ in layout.EXAMPLES:
        assert f"{name} {layout.example(forms[name], values).hex(' ').upper()}" in page


def test_the_length_follows_from_the_first_bits():
    forms, _ = layout.load()
    assert layout.lengths(forms) == {"0": 3, "100": 2, "101": 4, "11": 4}
    forms["bt.addi"]["pattern"] = "0" + forms["bt.addi"]["pattern"][1:]
    with pytest.raises(SystemExit, match="does not settle"):
        layout.lengths(forms)


def test_a_changed_pattern_makes_the_picture_out_of_date(monkeypatch, tmp_path):
    changed(monkeypatch, tmp_path, "FACTS", "bn.lhz", lambda f: f.update(fixed_value="0x080000"))
    assert layout.main(["--check"]) == 1


def test_a_form_that_nothing_confirms_is_marked(monkeypatch, tmp_path):
    assert "NOT CONFIRMED" not in layout.picture()
    changed(monkeypatch, tmp_path, "CONFIDENCE", "bg.lwz", lambda f: f["evidence"].update(executed_encodings=0, simulator_agree=0))
    assert layout.picture().count("NOT CONFIRMED") == 1


@pytest.mark.parametrize(("name", "values", "words"), [
    ("bt.addi", (3, 16), "does not fit"), ("bn.lhz", (5, (7, 4)), "not a multiple"), ("bn.add", (4, 5), "operands expected")])
def test_an_impossible_example_is_refused(name, values, words):
    with pytest.raises(SystemExit, match=words):
        layout.example(layout.load()[0][name], values)
