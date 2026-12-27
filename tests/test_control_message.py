"""The picture of a question for the brightness and its answer: every byte is checked against the project's own code."""

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_control_message", ROOT / "scripts/gen_control_message.py")
message = importlib.util.module_from_spec(spec)
spec.loader.exec_module(message)


def test_the_committed_picture_is_up_to_date():
    assert message.main(["--check"]) == 0


def test_the_bytes_are_those_of_the_other_tools():
    # emulator-rs/crates/ddc-validate/src/frame.rs has the same question, examples/ask-brightness the same answer
    asked, answered = message.question().hex(" ").upper(), message.answer().hex(" ").upper()
    frame = (ROOT / "emulator-rs/crates/ddc-validate/src/frame.rs").read_text()
    assert ", ".join(f"0x{b}" for b in asked.split()) in frame
    assert f"reply {answered[3:].replace(' ', '').lower()} " in (ROOT / "examples/ask-brightness/README.md").read_text()
    page = (ROOT / "docs/control-codes/index.md").read_text()
    assert asked in page and answered in page


@pytest.mark.parametrize("at", range(11))
def test_one_wrong_byte_in_the_answer_is_refused(at):
    wrong = bytearray(message.answer())
    wrong[at] ^= 0x04
    with pytest.raises(ValueError):
        message.checked(message.question(), bytes(wrong))


@pytest.mark.parametrize("at", range(6))
def test_one_wrong_byte_in_the_question_is_refused(at):
    wrong = bytearray(message.question())
    wrong[at] ^= 0x04
    with pytest.raises(ValueError):
        message.checked(bytes(wrong), message.answer())


def test_another_value_makes_another_picture(monkeypatch):
    monkeypatch.setattr(message, "NOW", 74)
    assert message.main(["--check"]) == 1


def test_the_sums_in_the_picture_add_up():
    sums = re.findall(r">((?:[0-9A-F]{2} \^ )+[0-9A-F]{2}) = <tspan[^>]*>([0-9A-F]{2})<", message.SVG.read_text())
    assert len(sums) == 2
    for left, right in sums:
        total = 0
        for b in left.split(" ^ "):
            total ^= int(b, 16)
        assert total == int(right, 16)
