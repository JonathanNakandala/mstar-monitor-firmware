"""The scorer's output against `confidence_score.schema.json` (jsonschema), and its command-line contract.

    cd emulator-rs && cargo build --profile ci --locked --offline -p aeon-score
    poetry run pytest -q compiler/tests/test_score_schema.py

The tests skip when no `aeon-score` binary has been built (set AEON_SCORE to point at one). Offline; the binary reads
repository files and writes only to the pytest tmp directory.
"""

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "compiler/confidence" / "confidence_score.schema.json").read_text())
PURE = "bn.addi r1,r1,-0x8\nbn.sw 0x4(r1),r9\nbn.addi r3,r3,0x1\nbn.lwz r9,0x4(r1)\nbn.addi r1,r1,0x8\nbt.jr r9\n"
MMIO = "bg.movhi r3,0xa000\nbg.ori r3,r3,0x1000\nbn.sw 0x4(r3),r4\nbt.jr r9\n"


def binary() -> Path:
    env = os.environ.get("AEON_SCORE")
    found = [Path(env)] if env else sorted((ROOT / "emulator-rs").glob("target*/*/aeon-score"), key=lambda p: p.stat().st_mtime)
    if not found:
        pytest.skip("aeon-score is not built (cargo build --profile ci -p aeon-score)")
    return found[-1]


def run(*args: str, cwd: Path = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run([str(binary()), *args], capture_output=True, text=True, cwd=cwd)


def validate(doc: dict) -> None:
    errors = sorted(Draft202012Validator(SCHEMA).iter_errors(doc), key=lambda e: list(e.path))
    assert not errors, [f"{list(e.path)}: {e.message}" for e in errors[:5]]


@pytest.fixture()
def evidence(tmp_path: Path) -> Path:
    artifact = tmp_path / "result.txt"
    artifact.write_text("result")
    ref = {"state": "pass", "artifact_path": "result.txt", "artifact": hashlib.sha256(b"result").hexdigest()}
    doc = {
        "schema": "aeon.confidence_evidence/1",
        "toolchain": {"id": "ours-llvm-abcdef0", "flags": "-O2"},
        "rungs": {str(n): ref for n in (1, 2, 3, 4, 5, 7)},
    }
    path = tmp_path / "evidence.json"
    path.write_text(json.dumps(doc))
    return path


def score(tmp_path: Path, text: str, *args: str) -> dict:
    listing = tmp_path / "f.lst"
    listing.write_text(text)
    out = tmp_path / "out.json"
    r = run("--board", "dell-up2718q", "--listing", str(listing), "--base", "0x1000", "--name", "f", "--out", str(out), "--quiet", *args)
    assert r.returncode == 0, r.stderr
    return json.loads(out.read_text())


def test_a_graded_record_validates(tmp_path, evidence):
    doc = score(tmp_path, PURE, "--evidence", str(evidence))
    validate(doc)
    assert doc["functions"]["f"]["grade"] == "A" and doc["summary"]["worst"] == "A"


def test_the_mmio_form_record_validates_and_caps_at_b(tmp_path, evidence):
    doc = score(tmp_path, MMIO, "--evidence", str(evidence))
    validate(doc)
    f = doc["functions"]["f"]
    assert (f["grade"], f["class"], f["caps"]) == ("B", "mmio", ["mmio-no-model-evidence"])
    assert {r["kind"] for r in f["class_reasons"]} >= {"mmio-window", "mmio-address-formed"}


def test_the_fail_closed_record_validates(tmp_path):
    doc = score(tmp_path, PURE)  # no evidence file: no toolchain, no rungs
    validate(doc)
    f = doc["functions"]["f"]
    assert (f["grade"], f["caps"], doc["toolchain"]["id"]) == ("D", ["input-missing"], "unknown")
    assert doc["summary"]["static_ceiling"] == {"A": 1}


def test_unconfirmed_forms_are_listed_and_the_flag_is_recorded(tmp_path, evidence):
    doc = score(tmp_path, "bg.andi r3,r4,0xff\nbt.jr r9\n", "--evidence", str(evidence), "--allow-unconfirmed", "T1")
    validate(doc)
    assert doc["unconfirmed_forms"] == ["bg.andi"] and doc["unconfirmed_flag"] == "T1"
    assert doc["functions"]["f"]["grade"] == "B" and doc["functions"]["f"]["caps"] == ["flag-T1"]


def test_the_output_is_deterministic(tmp_path, evidence):
    a = score(tmp_path, PURE, "--evidence", str(evidence))
    b = score(tmp_path, PURE, "--evidence", str(evidence))
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_the_board_is_mandatory_and_must_exist(tmp_path):
    listing = tmp_path / "f.lst"
    listing.write_text(PURE)
    missing = run("--listing", str(listing))
    assert missing.returncode == 2 and "--board" in missing.stderr
    unknown = run("--board", "no-such-board", "--listing", str(listing))
    assert unknown.returncode == 2 and "no-such-board" in unknown.stderr


def test_a_stock_subject_record_validates_and_marks_its_variants(tmp_path, evidence):
    doc = json.loads(evidence.read_text())
    ref = doc["rungs"]["4"]
    doc |= {"subject": "stock", "rungs": {"1": ref, "2": ref, "3": ref, "4S": ref, "5": {"state": "n/a", "reason": "stock-is-the-anchor"},
                                          "7S": {"state": "not_run", "reason": "7s-not-built"}}}
    evidence.write_text(json.dumps(doc))
    out = score(tmp_path, PURE, "--evidence", str(evidence))
    validate(out)
    f = out["functions"]["f"]
    assert (f["subject"], f["grade"], f["rungs"]["4"]["variant"], f["rungs"]["5"]["reason"]) == ("stock", "A", "4S", "stock-is-the-anchor")
    assert (f["rungs"]["7"]["state"], f["rungs"]["7"]["variant"]) == ("not_run", "7S")


def test_built_code_with_an_n_a_on_rung_5_is_missing(tmp_path, evidence):
    doc = json.loads(evidence.read_text())
    doc["rungs"]["5"] = {"state": "n/a", "reason": "stock-is-the-anchor"}
    evidence.write_text(json.dumps(doc))
    out = score(tmp_path, PURE, "--evidence", str(evidence))
    validate(out)
    f = out["functions"]["f"]
    assert (f["grade"], f["rungs"]["5"]["state"], f["subject"]) == ("D", "missing", "built")
