"""EMULATOR ONLY: small new drawings on the menu layer of the Dell UP2718Q.

    poetry run python examples/drawing/demo.py --list
    poetry run python examples/drawing/demo.py FILE NAME --out out/picture.png

FILE is Dell's update file for the UP2718Q, version M2T102, or a full dump of your own monitor with that
version. It is only read. The demo is put into the emulator's memory: no firmware file is written and
nothing is sent to a monitor.
"""
import argparse
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
KIT = ROOT / "compiler/patchkit"
sys.path.insert(0, str(HERE.parent / "volume"))
import check as volume  # noqa: E402  (the emulator session and the jump instruction of examples/volume)

# How a demo is shown, if not simply half a second after the menu opened: buttons to press first, and how long to wait.
PRESS = {"slider": ["up"] * 4}
WAIT = {"stopwatch": 9000}
# What the emulator does not show as a monitor would. Printed with the demo.
NOTES = {
    "text": "Text: the place, the soft edges and the cutting of long lines are a close copy of what the firmware asks for, not exact.",
    "gradient": "Gradients: approximate. How the chip rounds and dithers is not known, and nobody has seen one on this monitor.",
    "bounce": "Movement: the emulator shows whole pictures only. Tearing, and how smooth it is on a monitor, are not known.",
}

# Memory that Dell's program filled while starting and never uses again. The custom menu runs here on the test monitor.
OURS, ROOM = 0x534000, 58_608
# Three calls in the firmware that go to glue.c instead: place, the function called there, ours.
CALLS = [(0x284BD8, 0x298187, "glue_paint"), (0x29CFFA, 0x29659F, "glue_painted"), (0x284F13, 0x28DF9B, "glue_action")]
FUNCTIONS = {"stock_mark_changed": 0x2982D5, "stock_paint_if_changed": 0x298187, "stock_menu_timer_restart": 0x259DFA}
MENU = (2405, 1351, 1330, 737)  # where Dell's menu is, with the button signs below it
CORNER = (3735, 2088)  # its lower right corner
BACKGROUND = (72, 76, 84)
SHORTCUTS_OPEN, MENU_OPEN = 0x17, 0x18  # what the firmware notes as its state
FRAME_MS = 40


def names():
    """Every C file here that defines demo_draw() is a demo. Its first comment line says what it shows."""
    found = {}
    for path in sorted(HERE.glob("*.c")):
        source = path.read_text()
        if re.search(r"^void demo_draw\(void\)\s*{", source, re.M):
            found[path.stem] = source.split("\n")[0].removeprefix("/*").removesuffix("*/").strip()
    return found


def call(at, to):
    """The instruction at `at` that calls `to`: the jump with its last bit off."""
    return (int.from_bytes(volume.jump(at, to), "big") & ~1).to_bytes(4, "big")


def build(tools, work, source):
    """Compile one demo with glue.c for the address OURS. Gives the bytes and the address of every name."""
    work.mkdir(parents=True, exist_ok=True)
    objects = []
    for path in (HERE / "glue.c", source):
        objects.append(work / f"{path.stem}.o")
        subprocess.run([tools / "clang", "--target=aeon-unknown-elf", "-maeon-board=dell-up2718q", "-Os", "-std=c11",
                        "-ffreestanding", "-Wall", "-Wextra", "-Werror", "-I", HERE, "-c", path, "-o", objects[-1]], check=True)
    script = work / "demo.ld"
    script.write_text("\n".join([
        (KIT / "stock/stock_up2718q.ld").read_text(), (KIT / "stock_runtime.ld").read_text(),
        *(f"{name} = {at:#x};" for name, at in FUNCTIONS.items()),
        "PROVIDE(demo_tick = glue_nothing); PROVIDE(demo_action = glue_nothing);",
        f"SECTIONS {{ .text {OURS:#x} : SUBALIGN(1) {{ *(.text .text.*) }}",
        "  .data ALIGN(16) : { *(.rodata .rodata.*) *(.data .data.*) *(.bss .bss.* COMMON) LONG(0) }",
        "  /DISCARD/ : { *(.comment) *(.note.GNU-stack) } }"]))
    elf, flat = work / "demo.elf", work / "demo.bin"
    for options, out in (([], elf), (["--oformat=binary"], flat)):
        subprocess.run([tools / "ld.lld", "-e", "0", *options, "-T", script, *objects, "-o", out], check=True)
    listing = subprocess.run([tools / "llvm-nm", "--defined-only", elf], check=True, capture_output=True, text=True).stdout
    symbols = {name: int(at, 16) for at, _, name in (line.split() for line in listing.splitlines())}
    code = flat.read_bytes()
    if len(code) > ROOM:
        raise SystemExit(f"The demo has {len(code)} bytes. There is room for {ROOM}.")
    return code, symbols


def area_of(code, symbols):
    """demo_area, checked: beside or above Dell's menu, not on it, and not beyond its lower right corner."""
    x, y, w, h = area = struct.unpack_from("<4h", code, symbols["demo_area"] - OURS)
    mx, my, mw, mh = MENU
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > CORNER[0] or y + h > CORNER[1]:
        raise SystemExit(f"demo_area {area} must lie between (0, 0) and {CORNER}.")
    if x < mx + mw and mx < x + w and y < my + mh and my < y + h:
        raise SystemExit(f"demo_area {area} covers a part of Dell's menu, {MENU}.")
    return area


class Screen(volume.Monitor):
    """The firmware in the emulator, with a computer connected and Dell's menu still closed."""

    def __init__(self, emu, image, work):
        super().__init__(emu, image, work, [])

    def start(self):
        """Start it, checked by load(), and connect the computer. Nothing is changed here."""
        self.demo = None
        self.load()
        self.ask("event", name="source_plug_dp1")
        self.run(10_000)

    def write(self, at, new, old):
        """Nothing is written where the memory does not hold `old`."""
        for n in range(0, len(new), 512):
            self.ask("write_mem", address=at + n, hex=new[n:n + 512].hex(), expect_old=old[n:n + 512].hex())

    def run(self, ticks):
        self.ask("run", ticks=ticks)
        halted = self.ask("state")["halted"]
        if halted:
            raise SystemExit(f"The firmware stopped: {halted}")

    def press(self, *keys):
        for key in keys:
            self.ask("key", key=key, action="tap", hold=100, gap=400)

    def open_menu(self):
        """OK shows a row of shortcuts, OK again the menu."""
        for state in (SHORTCUTS_OPEN, MENU_OPEN):
            self.press("ok")
            self.run(1500)
            if self.ask("state")["record"]["ui"] != state:
                raise SystemExit("Dell's menu did not open.")

    def put_in(self, code, symbols):
        """Our code into the unused memory, whose old bytes are kept, then the three calls."""
        before = self.memory(OURS, len(code))
        self.demo = code, symbols, before
        self.write(OURS, code, before)
        for at, stock, ours in CALLS:
            self.write(at, call(at, symbols[ours]), call(at, stock))

    def take_out(self):
        """Empty the area, put the three calls back, then give the memory back as it was."""
        code, symbols, before = self.demo
        self.write(symbols["demo_off"], b"\1", b"\0")
        self.run(500)
        for at, stock, ours in CALLS:
            self.write(at, call(at, stock), call(at, symbols[ours]))
        self.run(100)  # so that the processor has left our code
        self.write(OURS, before, self.memory(OURS, len(code)))
        self.demo = None

    def picture(self, area=None):
        """What is on the menu layer while the menu is open, or the part `area` of it. See-through where nothing is drawn."""
        from PIL import Image

        box = self.ask("osd", png="screen.png")["box"] or {"x": 0, "y": 0}
        with Image.open(self.work / "screen.png") as drawn:
            left, top = box["x"], box["y"]  # the emulator saves only the box around everything that is drawn
            x, y, w, h = area or (0, 0, *CORNER)
            return drawn.convert("RGBA").crop((x - left, y - top, x - left + w, y - top + h))


def on_grey(picture):
    from PIL import Image

    behind = Image.new("RGBA", picture.size, (*BACKGROUND, 255))
    return Image.alpha_composite(behind, picture).convert("RGB")


def save(screen, area, out, seconds):
    """One picture, or for a name that ends in .gif a film."""
    if out.suffix != ".gif":
        on_grey(screen.picture(area)).save(out, optimize=True)
        return
    frames = []
    for _ in range(int(seconds * 1000 / FRAME_MS)):
        frames.append(on_grey(screen.picture(area)).quantize(32))
        screen.run(FRAME_MS)
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=FRAME_MS, loop=0)


def main():
    demos = names()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("name", nargs="?", help="which demo, see --list")
    parser.add_argument("--list", action="store_true", help="say which demos there are")
    parser.add_argument("--out", type=Path, help="the picture to write: .png, or .gif for a film")
    parser.add_argument("--press", nargs="*", choices=["up", "down"], help="buttons to press first")
    parser.add_argument("--wait", type=int, metavar="MS", help="how long to let it run before the picture")
    parser.add_argument("--seconds", type=float, default=3, help="length of a film (3)")
    parser.add_argument("--emu", type=Path, default=volume.EMU, help="the emulator, else EMU_BIN or the one built here")
    parser.add_argument("--tools", type=Path, default=volume.TOOLS,
                        help="folder with the compiler, else AEON_LLVM_BIN or the one built here")
    options = parser.parse_args()
    if options.list:
        for name, about in demos.items():
            print(f"{name:12}{about}")
        return
    if not (options.file and options.name and options.out):
        parser.error("needed: FILE NAME --out PICTURE, or --list")
    if options.name not in demos:
        parser.error(f"no demo is called {options.name}. There are: {', '.join(demos)}")
    if options.out.suffix not in (".png", ".gif"):
        parser.error("--out must end in .png or .gif")
    volume.require(parser, options.file, options.emu)
    try:
        import PIL  # noqa: F401
    except ImportError:
        parser.error("the Python package pillow is missing. How to install the packages: docs/setup.md")

    print("EMULATOR ONLY. Never tried on a monitor. No firmware file is written.", flush=True)
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        with Screen(options.emu, options.file.resolve(), work / "run") as screen:  # checks the file
            volume.require(parser, tools=options.tools)
            code, symbols = build(options.tools, work / "build", HERE / f"{options.name}.c")
            area = area_of(code, symbols)
            screen.put_in(code, symbols)
            screen.open_menu()
            screen.press(*(PRESS.get(options.name, []) if options.press is None else options.press))
            screen.run(WAIT.get(options.name, 500) if options.wait is None else options.wait)
            options.out.parent.mkdir(parents=True, exist_ok=True)
            save(screen, area, options.out, options.seconds)
            screen.take_out()
    print(f"{options.out}: {demos[options.name]}")
    print("The grey behind it was added. The emulator draws no video, and not how the menu is mixed with it.")
    if options.name in NOTES:
        print(NOTES[options.name])


if __name__ == "__main__":
    main()
