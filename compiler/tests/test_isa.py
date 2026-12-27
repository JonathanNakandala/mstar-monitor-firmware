"""The instruction tables: the generated files are up to date, and what goes into the compiler is complete and does not change by itself."""
import json
import subprocess
import sys

import aeon_run as ar
import gen_td
import pytest
import td_model

COMPILER = ar.HERE.parent


@pytest.mark.parametrize("script", ["isa/gen_isa_facts.py", "confidence/gen_tiers.py"])
def test_a_generated_file_is_up_to_date(script):
    r = subprocess.run([sys.executable, COMPILER / script, "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_generator_gives_the_same_files_twice(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    assert gen_td.generate(a)["forms"] == gen_td.generate(b)["forms"] == 508
    names = sorted(p.name for p in a.iterdir())
    assert names == sorted(p.name for p in b.iterdir()) and len(names) == 9
    assert all((a / n).read_bytes() == (b / n).read_bytes() for n in names)
    table = json.loads((a / "AeonGenForms.json").read_text())["forms"]
    assert {f["gate_status"] for f in table} == {"base", "option", "not_accepted"}
    assert {f["mnemonic"]: f["unmapped"] for f in table if f["unmapped"]} == {"bg.dma_op": ["="], "bg.loop": ["V"]}


def test_the_first_byte_gives_the_length():
    first: dict[int, int] = {}
    for f in td_model.load_forms():
        head = f.pattern[:8]
        if all(c in "01" for c in head):
            assert first.setdefault(int(head, 2), f.length) == f.length, f.mnemonic


def test_the_back_end_knows_no_product():
    """What depends on a monitor is in compiler/targets, not in the back end."""
    for folder in ("Aeon", "Clang", "aeon-llvm/src", "aeon-llvm/td"):
        for p in (COMPILER / folder).rglob("*"):
            if p.is_file():
                text = p.read_text().lower()
                assert "up2718" not in text and "dell" not in text, p
