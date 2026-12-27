"""`mstarfw code interrupts` on a made-up program, and against the board files on real files where they are present.

The rules of the search have their own tests in `emulator-rs/crates/mstar-codescan/tests/interrupts.rs`."""

import json

import pytest
from typer.testing import CliRunner

import aeonasm
from conftest import DELL, KTC
from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.image import codescan, edit, interrupts
from mstarfw.image.model import FirmwareImage

runner = CliRunner()
built = pytest.mark.skipif(not hasattr(codescan._native, "code_interrupts"), reason="mstar_native with code_interrupts is not built (see mstar-py/README.md)")
TABLE, CLOCK = 0x300000, 0x310000
DISPATCHER, TIMER, READER, SETTER = 0x100, 0x200, 0x280, 0x80
BOARDS = aeonasm.DEMO.parents[3] / "emulator-rs" / "data" / "boards"


def long(word: int) -> bytes:
    return word.to_bytes(4, "big")


def half(word: int) -> bytes:
    return word.to_bytes(2, "big")


def constant(rd: int, value: int) -> bytes:
    return long(0xC0000001 | rd << 21 | (value >> 16) << 5) + long(0xC8000000 | rd << 21 | rd << 16 | value & 0xFFFF)


def program() -> bytes:
    """A dispatcher, its table, the timer's function, a reader of the clock, and a start that joins them."""
    enter, leave = half(0x9C38), half(0x9C28) + half(0x8529)
    out = bytearray(0x300)

    def put(at: int, *parts: bytes) -> None:
        code = b"".join(parts)
        out[at : at + len(code)] = code

    def call(at: int, to: int) -> bytes:
        return long(0xE4000000 | ((to - at) & 0x1FFFFFF) << 1)

    put(0, enter, half(0x9860), constant(4, aeonasm.BASE + TIMER), call(12, SETTER), call(16, READER), call(20, DISPATCHER), leave)
    put(SETTER, constant(6, TABLE), (0x4CE318).to_bytes(3, "big"), half(0x8CE6), long(0xEC000000 | 4 << 21 | 7 << 16), half(0x8529))
    put(DISPATCHER, enter, long(0xC8000000 | 7 << 21 | 0x4802), long(0xC000000F | 7 << 21 | 7 << 16), (0x5D4708).to_bytes(3, "big"),
        (0x4CEA18).to_bytes(3, "big"), constant(6, TABLE), half(0x8CE6), long(0xEC000002 | 6 << 21 | 7 << 16), half(0x84C8),
        long(0xC8000000 | 5 << 21 | 0x5000), long(0xC000000D | 7 << 21 | 5 << 16), leave)
    put(TIMER, enter, constant(16, CLOCK), long(0xEC000002 | 7 << 21 | 16 << 16), half(0x9CE1), long(0xEC000000 | 7 << 21 | 16 << 16), leave)
    put(READER, enter, constant(7, CLOCK), long(0xEC000002 | 3 << 21 | 7 << 16), leave)
    return bytes(out)


def write(tmp_path, code: bytes):
    path = tmp_path / "made-up.bin"
    path.write_bytes(edit.replace_application(FirmwareImage.parse(synthetic.build_image()), code).image.to_bytes())
    return path


def run(*args, code=0):
    r = runner.invoke(app, ["code", "interrupts", *map(str, args)])
    assert r.exit_code == code, r.output
    return r.stdout


@built
def test_the_two_lines_for_the_board_file(tmp_path):
    path = write(tmp_path, program())
    data = json.loads(run(path, "--json"))["data"]
    want = {"handler": f"{aeonasm.BASE + DISPATCHER:#x}", "tick_word": f"{CLOCK:#x}"}
    assert data["board_file"] == want
    assert [(c["handler"], c["tick_word"], c["certainty"], c["role"]) for c in data["candidates"]] == [
        (aeonasm.BASE + DISPATCHER, CLOCK, "likely", "entry"), (aeonasm.BASE + TIMER, CLOCK, "likely", "timer function")]
    text = run(path)
    assert f'"handler": "{want["handler"]}",' in text and f'"tick_word": "{want["tick_word"]}"' in text
    assert "check this" in text.lower() and "likely" in text


@built
def test_nothing_found_is_said_plainly(tmp_path):
    path = write(tmp_path, aeonasm.assemble(aeonasm.DEMO.read_text())[0])
    out = run(path, "--json", code=1)
    assert json.loads(out)["data"]["board_file"] is None
    assert "nothing found" in run(path, code=1) and "handler\":" not in run(path, code=1)


def answer(board: str) -> tuple[int, int]:
    group = json.loads((BOARDS / f"{board}.json").read_text())["interrupt"]
    return int(group["handler"], 16), int(group["tick_word"], 16)


@built
@pytest.mark.needs_dump
@pytest.mark.parametrize(("image", "board"), [(DELL, "dell-up2718q"), (KTC, "ktc-m27p20p")], ids=["dell", "ktc"])
def test_real_files_agree_with_their_board_files(image, board):
    if not image.exists():
        pytest.skip("your own copy is needed")
    best = interrupts.find(image).candidates[0]
    assert (best.address, best.tick_word, best.likely) == (*answer(board), True)
