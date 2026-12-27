"""examples/drawing in the emulator. Nothing here can reach a monitor.

The emulator tests need the compiler, the emulator and a dump of a Dell UP2718Q or Dell's update file, and are skipped without
them. `AEON_LLVM_BIN`, `EMU_BIN` and `MSTAR_FIRMWARE_LIBRARY` say where these are, if not in the usual place.
"""
import contextlib
import importlib.util
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FOLDER = REPO / "examples/drawing"
TOOLS = Path(os.environ.get("AEON_LLVM_BIN") or REPO / "toolchain-work/llvm-build/bin")
EMU = Path(os.environ.get("EMU_BIN") or REPO / "emulator-rs/target/release/emu")
LIBRARY = Path(os.environ.get("MSTAR_FIRMWARE_LIBRARY") or REPO / "firmware-library")
DUMP = LIBRARY / "UP2718Q-full-1.bin"
UPDATE = next((p for p in (LIBRARY / "up2718q.dat", *LIBRARY.glob("mstar/mst9u4/dell-up2718q/dell-up2718q_M2T102_update-image_*"))
               if p.is_file()), LIBRARY / "up2718q.dat")
FIRMWARE = DUMP if DUMP.is_file() else UPDATE

spec = importlib.util.spec_from_file_location("drawing_demo", FOLDER / "demo.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)

compiler = pytest.mark.skipif(not all((TOOLS / name).is_file() for name in ("clang", "ld.lld", "llvm-nm")),
                              reason="needs the AEON compiler")
emulator = pytest.mark.skipif(not (EMU.is_file() and FIRMWARE.is_file()), reason="needs the emulator and a file of the Dell")
both_files = pytest.mark.skipif(not (DUMP.is_file() and UPDATE.is_file()), reason="needs a Dell dump and Dell's update file")

ALL = sorted(demo.names())
NOTHING = (0, 0, 0, 0)


def rgb(red, green, blue):
    """A colour as the menu keeps it: 5 bits each, widened to 8 again."""
    return (*((v >> 3) << 3 | v >> 5 for v in (red, green, blue)), 255)


# A few places in each demo and what must be there after the menu opened.
PIXELS = {
    "shapes": {(1, 100): rgb(64, 144, 232), (638, 358): rgb(64, 144, 232), (100, 39): rgb(232, 232, 232), (100, 41): NOTHING,
               (130, 120): rgb(240, 144, 32), (130, 119): NOTHING, (130, 280): rgb(240, 144, 32), (320, 125): rgb(64, 144, 232),
               (320, 200): NOTHING, (510, 200): NOTHING, (530, 200): rgb(0, 232, 0), (530, 197): rgb(16, 16, 16)},
    "text": {(5, 5): rgb(32, 40, 56), (25, 155): rgb(64, 80, 112), (425, 155): rgb(32, 40, 56)},
    "pixels": {(5, 5): rgb(56, 88, 136), (110, 210): NOTHING, (230, 210): rgb(248, 208, 64), (30, 310): rgb(48, 160, 72),
               (377, 61): rgb(248, 248, 248), (386, 61): rgb(56, 88, 136)},
    "slider": {(22, 32): rgb(200, 200, 200), (30, 50): rgb(240, 184, 48), (319, 50): rgb(240, 184, 48), (320, 50): rgb(16, 16, 24)},
    "bounce": {(319, 5): rgb(120, 160, 144), (5, 235): rgb(24, 56, 48)},
    "stopwatch": {(2, 2): rgb(8, 16, 16), (232, 81): rgb(80, 232, 112), (30, 17): rgb(80, 232, 112), (30, 48): rgb(24, 40, 32)},
}


def session(tmp_path, name=None, file=FIRMWARE):
    """The emulator with the menu open, and the demo `name` in it."""
    screen = demo.Screen(EMU, file, tmp_path / "run")
    code, symbols = demo.build(TOOLS, tmp_path / "build", FOLDER / f"{name}.c") if name else (b"", {})
    screen.__enter__()
    try:
        if name:
            screen.put_in(code, symbols)
        screen.open_menu()
    except BaseException as error:
        screen.__exit__()
        if name == "gradient" and "unknown register" in str(error):
            pytest.skip("this emulator is older than the gradient model")
        raise
    return screen, code, symbols


def focus(screen):
    return screen.ask("state")["record"]["focus"]


def reopened(screen):
    """Close Dell's menu with the Exit button, open it again, and give the picture."""
    screen.press("back")
    screen.run(3000)
    assert screen.ask("state")["record"]["ui"] == 0x10
    screen.open_menu()
    return screen.picture()


@pytest.fixture(scope="module")
def stock(tmp_path_factory):
    """Dell's menu without any demo: when first opened, and when opened again."""
    screen, _, _ = session(tmp_path_factory.mktemp("stock"))
    with_menu = screen.picture()
    try:
        return with_menu, reopened(screen)
    finally:
        screen.__exit__()


def test_the_warning_is_everywhere():
    for path in (*FOLDER.glob("*.c"), *FOLDER.glob("*.h"), FOLDER / "README.md", FOLDER / "demo.py"):
        assert "emulator only" in path.read_text()[:400].lower(), path.name


def test_every_demo_is_listed_and_described(capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["demo.py", "--list"])
    demo.main()
    printed, readme = capsys.readouterr().out, (FOLDER / "README.md").read_text()
    assert {"shapes", "text", "pixels", "slider", "bounce", "stopwatch"} <= set(ALL)
    for name in ALL:
        assert f"{name} " in printed
        assert f"`{name}.c`" in readme
    assert "glue" not in ALL


@pytest.mark.parametrize(("area", "why"), [
    ((800, 600, 640, 360), None), ((0, 0, 3735, 1351), None),
    ((-1, 0, 10, 10), "must lie"), ((0, 0, 0, 10), "must lie"), ((3700, 0, 100, 10), "must lie"), ((0, 2000, 10, 100), "must lie"),
    ((2400, 1400, 10, 10), "part of Dell's menu"), ((2405, 1300, 10, 52), "part of Dell's menu")])
def test_the_area_must_be_clear_of_the_menu(area, why):
    code, symbols = struct.pack("<4h", *area), {"demo_area": demo.OURS}
    if why is None:
        assert demo.area_of(code, symbols) == area
    else:
        with pytest.raises(SystemExit, match=why):
            demo.area_of(code, symbols)


@compiler
@emulator
@pytest.mark.parametrize("name", ALL)
def test_a_demo_draws_and_leaves_nothing_behind(tmp_path, stock, name):
    screen, code, symbols = session(tmp_path, name)
    try:
        x, y, w, h = area = demo.area_of(code, symbols)
        whole = screen.picture()
        ours = whole.crop((x, y, x + w, y + h))
        for at, colour in PIXELS.get(name, {}).items():
            assert ours.getpixel(at) == colour, at
        assert len(ours.getcolors(100_000)) > 2

        # Beside the area not one pixel differs from Dell's menu.
        whole.paste(NOTHING, (x, y, x + w, y + h))
        assert whole.tobytes() == stock[0].tobytes()

        before = screen.demo[2]
        screen.take_out()
        assert screen.memory(demo.OURS, len(code)) == before
        for at, function, _ in demo.CALLS:
            assert screen.memory(at, 4) == demo.call(at, function)
        assert screen.picture(area).getbbox() is None
        assert screen.picture().tobytes() == stock[0].tobytes()
        assert reopened(screen).tobytes() == stock[1].tobytes()
    finally:
        screen.__exit__()


@compiler
@emulator
@both_files
@pytest.mark.parametrize("name", ALL)
def test_dells_update_file_gives_the_same_picture_as_a_dump(tmp_path, name):
    pictures = []
    for file in (DUMP, UPDATE):
        screen, _, _ = session(tmp_path / file.stem, name, file)
        try:
            screen.press("up", "up")
            pictures.append(screen.picture())
        finally:
            screen.__exit__()
    assert pictures[0].tobytes() == pictures[1].tobytes()


@compiler
@emulator
def test_the_program_makes_the_folder_of_the_picture(tmp_path, monkeypatch):
    out = tmp_path / "new/folder/a.png"
    monkeypatch.setattr("sys.argv", ["demo.py", str(FIRMWARE), "shapes", "--out", str(out), "--emu", str(EMU), "--tools", str(TOOLS)])
    demo.main()
    assert out.read_bytes().startswith(b"\x89PNG")


@compiler
@emulator
def test_a_demo_comes_back_with_the_menu(tmp_path):
    screen, code, symbols = session(tmp_path, "shapes")
    try:
        area = demo.area_of(code, symbols)
        first = screen.picture(area)
        assert reopened(screen).crop((area[0], area[1], area[0] + area[2], area[1] + area[3])).tobytes() == first.tobytes()
    finally:
        screen.__exit__()


@emulator
def test_the_firmware_does_not_use_our_memory(tmp_path, stock):
    """Every byte there is turned over. The firmware neither puts one back nor behaves differently."""
    with demo.Screen(EMU, FIRMWARE, tmp_path / "run") as screen:
        before = screen.memory(demo.OURS, demo.ROOM)
        other = bytes(byte ^ 0xFF for byte in before)
        screen.write(demo.OURS, other, before)
        screen.open_menu()
        assert screen.picture().tobytes() == stock[0].tobytes()
        assert reopened(screen).tobytes() == stock[1].tobytes()
        screen.press("down", "down", "ok", "down", "up", "back")
        assert screen.memory(demo.OURS, demo.ROOM) == other


OUTSIDE = """
#include "draw.h"
const box demo_area = {800, 600, 64, 32};
void demo_draw(void)
{
    fill(-900, -700, 4000, 3000, RGB(255, 0, 0));
    fill(60, 30, 100, 100, RGB(0, 255, 0));
    fill(64, 0, 10, 10, RGB(0, 0, 255));
    fill(-10, 5, 10, 10, RGB(0, 0, 255));
    fill(5, 5, -3, 10, RGB(0, 0, 255));
}
"""


@compiler
@emulator
def test_drawing_outside_of_the_area_is_cut_off(tmp_path):
    """Stops at every request that comes from the demo and looks at the rectangle the firmware is given."""
    source = tmp_path / "outside.c"
    source.write_text(OUTSIDE)
    code, symbols = demo.build(TOOLS, tmp_path / "build", source)
    given = set()
    with demo.Screen(EMU, FIRMWARE, tmp_path / "run") as screen:
        screen.put_in(code, symbols)
        screen.open_menu()
        screen.write(symbols["shown"], b"\0", b"\1")  # as if the area had not been drawn yet
        screen.ask("break", action="set", pc=0x295DAB, stop=True)  # the second instruction of the drawing function
        while screen.ask("run_until", ticks=500, until=[{"kind": "halt"}])["reason"] == "break":
            registers = screen.ask("regs")["r"]
            if demo.OURS <= registers[9] < demo.OURS + len(code):
                given.add(struct.unpack("<4h", screen.memory(registers[6], 8)))
    assert given == {(800, 600, 64, 32), (860, 630, 4, 2)}


@compiler
@emulator
def test_text_is_placed_and_cut(tmp_path):
    screen, code, symbols = session(tmp_path, "text")
    try:
        picture = screen.picture(demo.area_of(code, symbols))
    finally:
        screen.__exit__()

    def ink(box, paper):
        """The first and last column in `box` that is not paper."""
        part = picture.crop(box).convert("RGB")
        columns = [x for x in range(part.width) if any(part.getpixel((x, y)) != paper[:3] for y in range(part.height))]
        return box[0] + columns[0], box[0] + columns[-1]

    paper, dark = rgb(32, 40, 56), rgb(64, 80, 112)
    assert 20 <= ink((0, 10, 200, 60), paper)[0] <= 24
    left, right = ink((200, 10, 440, 60), paper)
    assert abs((left + right) / 2 - 320) <= 3
    assert 612 <= ink((480, 10, 640, 60), paper)[1] <= 620
    first, last = ink((21, 151, 419, 199), dark)
    assert 30 <= first <= 34 and 380 <= last <= 410  # the long line fills its box and stays inside


@compiler
@emulator
def test_the_slider_takes_up_and_down_only(tmp_path):
    screen, code, symbols = session(tmp_path, "slider")

    def level():
        return struct.unpack("<i", screen.memory(symbols["level"], 4))[0]

    try:
        area, row = demo.area_of(code, symbols), focus(screen)
        screen.press("up", "up")
        assert (level(), focus(screen)) == (60, row)
        assert screen.picture(area).getpixel((24 + 592 * 60 // 100 - 1, 50)) == rgb(240, 184, 48)
        assert screen.picture(area).getpixel((24 + 592 * 60 // 100, 50)) == rgb(16, 16, 24)
        screen.press(*["down"] * 14)
        assert (level(), focus(screen)) == (0, row)
        assert screen.picture(area).getpixel((24, 50)) == rgb(16, 16, 24)
        screen.take_out()
        screen.press("down")
        assert focus(screen) != row  # the buttons belong to Dell's menu again
    finally:
        screen.__exit__()


@compiler
@emulator
def test_the_ball_moves_and_wipes_its_way(tmp_path):
    screen, code, symbols = session(tmp_path, "bounce")
    ball, places, sizes = rgb(248, 208, 64), set(), set()
    try:
        area = demo.area_of(code, symbols)
        for _ in range(12):
            screen.run(200)
            picture = screen.picture(area)
            at = [(i % area[2], i // area[2]) for i, p in enumerate(picture.get_flattened_data()) if p == ball]
            places.add(min(at))
            sizes.add(len(at))
            line = [picture.getpixel((319, y)) for y in range(area[3])]
            assert set(line) <= {ball, rgb(120, 160, 144)}
        assert len(places) > 8
        assert len(sizes) == 1, "a part of the ball stayed behind"
    finally:
        screen.__exit__()


@compiler
@emulator
def test_the_stopwatch_follows_the_clock(tmp_path):
    screen, _, symbols = session(tmp_path, "stopwatch")

    def clock():
        """The millisecond counter of the firmware, and the seconds and tenths that the demo shows."""
        ms, = struct.unpack("<I", screen.memory(0x483770, 4))
        started, tenths = (struct.unpack("<I", screen.memory(symbols[name], 4))[0] for name in ("started", "tenths"))
        return ms, started, tenths

    try:
        first, _, _ = clock()
        for _ in range(3):
            screen.run(1700)
            ms, started, tenths = clock()
            assert 0 <= (ms - started) / 100 - tenths < 2
        assert ms - first > 4000
    finally:
        screen.__exit__()


@emulator
def test_another_program_is_refused_before_any_change(tmp_path, monkeypatch):
    asked = []
    ask = demo.Screen.ask
    monkeypatch.setattr(demo.Screen, "ask", lambda self, op, **fields: (asked.append(op), ask(self, op, **fields))[1])
    monkeypatch.setattr(demo.volume, "CODE_SHA256", "0" * 64)
    with pytest.raises(SystemExit, match="Nothing was changed"):
        with demo.Screen(EMU, FIRMWARE, tmp_path / "run"):
            pass
    other = tmp_path / "other.bin"
    other.write_bytes(bytes(1 << 24))
    with pytest.raises(SystemExit):
        with demo.Screen(EMU, other, tmp_path / "run"):
            pass
    assert "mem" in asked
    assert "write_mem" not in asked


@pytest.mark.parametrize(("arguments", "message"), [
    (["{here}", "shapes", "--out", "{tmp}/a.png", "--emu", "{tmp}/emu"], "the emulator, --emu"),
    (["{here}", "shapes", "--out", "{tmp}/a.png", "--emu", "{here}", "--tools", "{tmp}"], "clang is missing (the compiler, --tools"),
    (["{tmp}/dump.bin", "shapes", "--out", "{tmp}/a.png"], "dump.bin is missing (FILE, the firmware)"),
])
def test_a_missing_thing_is_named(tmp_path, capsys, monkeypatch, arguments, message):
    monkeypatch.setattr("sys.argv", ["demo.py", *(a.format(here=__file__, tmp=tmp_path) for a in arguments)])
    monkeypatch.setattr(demo, "Screen", lambda *_: contextlib.nullcontext())
    with pytest.raises(SystemExit) as stop:
        demo.main()
    said = capsys.readouterr().err
    assert stop.value.code == 2
    assert message in said and ("docs/firmware-files.md" if "FILE" in message else "docs/setup.md") in said


@emulator
def test_a_wrong_file_is_named_before_a_missing_compiler(tmp_path, monkeypatch):
    other = tmp_path / "other.bin"
    other.write_bytes(bytes(1 << 24))
    monkeypatch.setattr("sys.argv", ["demo.py", str(other), "shapes", "--out", str(tmp_path / "a.png"), "--emu", str(EMU),
                                     "--tools", str(tmp_path)])
    with pytest.raises(SystemExit, match="other.bin does not start(.|\n)*Dell's update file for the UP2718Q, version M2T102"):
        demo.main()


def test_the_environment_names_the_tools(tmp_path):
    """EMU_BIN and AEON_LLVM_BIN, read when the scripts start."""
    code = ("import sys; sys.path[:0] = sys.argv[1:]; import demo, check, script\n"
            "print(demo.volume.EMU, demo.volume.TOOLS, check.EMU, check.TOOLS, script.EMU, sep=chr(10))")
    folders = [str(REPO / "examples" / name) for name in ("drawing", "volume", "script-the-emulator")]
    given = {**os.environ, "EMU_BIN": str(tmp_path / "emu"), "AEON_LLVM_BIN": str(tmp_path / "bin")}
    for env, emu, tools in ((given, tmp_path / "emu", tmp_path / "bin"),
                            ({**given, "EMU_BIN": "", "AEON_LLVM_BIN": ""}, REPO / "emulator-rs/target/release/emu",
                             REPO / "toolchain-work/llvm-build/bin")):
        said = subprocess.run([sys.executable, "-B", "-c", code, *folders], env=env, capture_output=True, text=True, check=True).stdout
        assert said.split("\n")[:5] == [str(p) for p in (emu, tools, emu, tools, emu)]


@pytest.mark.parametrize(("arguments", "message"), [
    (["{here}", "glue", "--out", "{tmp}/a.png"], "no demo is called glue"),
    (["{here}", "shapes", "--out", "{tmp}/a.jpg"], "must end in .png or .gif"),
    (["{here}", "shapes"], "needed: FILE NAME --out PICTURE"),
])
def test_a_wrong_request_is_explained(tmp_path, capsys, monkeypatch, arguments, message):
    monkeypatch.setattr("sys.argv", ["demo.py", *(a.format(here=__file__, tmp=tmp_path) for a in arguments)])
    with pytest.raises(SystemExit) as stop:
        demo.main()
    assert stop.value.code == 2
    assert message in capsys.readouterr().err


def test_missing_pillow_is_named(tmp_path, capsys, monkeypatch):
    for name in ("clang", "ld.lld", "llvm-nm"):
        (tmp_path / name).touch()
    monkeypatch.setitem(sys.modules, "PIL", None)
    monkeypatch.setattr("sys.argv", ["demo.py", __file__, "shapes", "--out", str(tmp_path / "a.png"), "--emu", __file__,
                                     "--tools", str(tmp_path)])
    with pytest.raises(SystemExit) as stop:
        demo.main()
    assert stop.value.code == 2
    assert "pillow is missing" in capsys.readouterr().err
