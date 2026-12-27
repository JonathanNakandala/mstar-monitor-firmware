"""A monitor and a meter that do not exist, for tests and for trying the loop without hardware.

The monitor's receiver and store are the firmware's own C files (firmware/livecal and firmware/menu) built for this machine, so a
message means here what it means there. The panel behind them is invented: passing against it shows that the loop closes, not
that the real monitor behaves this way. LIVECAL_SOURCES names other folders to take the C files from, separated like PATH."""

import ctypes as c
import os
import re
import subprocess
from itertools import product
from pathlib import Path

import numpy as np

from . import packed_table
from .cie import rgb_to_xyz
from .controls import INDEX, POINTS, TOP, UNIT, Controls
from .link import SWITCHES, format2
from .model import pq_nits
from .stock_path import Condition, StockPath

_ROOT = Path(__file__).resolve().parents[2]
SOURCES = [Path(p) for p in os.environ.get("LIVECAL_SOURCES", "").split(os.pathsep) if p] or [_ROOT / "firmware", _ROOT / "compiler/patchkit/stock"]
WANTED = ("livecal/live_proto.c", "livecal/settings.c", "livecal/store.c", "livecal/stages.c", "livecal/cube.c", "curves.c",
          "block.h", "devload.h", "modes.h", "stock_up2718q.h")
PRIMARIES, WHITE = ((0.676, 0.318), (0.238, 0.700), (0.149, 0.055)), (0.305, 0.318)  # made up
SHIM = """
#include <stdint.h>
#include "block.h"
#include "modes.h"
#define X_FULL 0xff00u
#define MIN_PEAK 100u
#define UNKNOWN_NITS 10000u
#define DEFAULT_CONTRAST 75u
#define FW_FLASH_READ(at, n, to) t_flash(at, n, to)
extern uint8_t t_rom[2][0x10000], t_reg[256][256];
extern uint32_t t_mode, t_hdr;
static void t_flash(uint32_t at, uint32_t n, void *to) {
    for (uint32_t i = 0; i < n; i++)
        ((uint8_t *)to)[i] = t_rom[(at >> 16) == 0xa4u][(at & 0xffffu) + i];
}
#define PIPE_BASE() 0x102f00u
#define CAL_APP_ID 0xc927621cu
#define CAL_FACTORY_AT 0x8707u
#define CAL_FACTORY_BYTES 0x0f8au
uint32_t start_flags;
static uint32_t fw_eeprom_read(uint32_t at, void *into, uint32_t n) { /* a blank factory table */
    (void)at;
    for (uint32_t i = 0; i < n; i++)
        ((uint8_t *)into)[i] = 0xff;
    return n;
}
static uint32_t cal_crc32(uint32_t crc, const uint8_t *p, uint32_t n) {
    while (n--) {
        crc ^= *p++;
        for (uint32_t k = 0; k < 8; k++)
            crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1u)));
    }
    return crc;
}
extern uint32_t t_identity[];
#define CUBE_IDENTITY t_identity
uint32_t fw_riu_read(uint32_t at) { return t_reg[at >> 24][at & 255u]; }
void fw_riu_write_masked(uint32_t at, uint32_t v, uint32_t mask) {
    uint8_t *const r = &t_reg[at >> 24][at & 255u];
    *r = (uint8_t)((*r & ~mask) | (v & mask));
}
uint32_t hdr_on_screen(void) { return t_hdr ? t_mode : 0; }
uint32_t hdr_active(void) { return t_hdr; }
static uint32_t normal_set(void) { return 1; }
@PARTS@
#include "livecal/store.c"
#include "livecal/stages.c"
/* stock's load as far as stages.c goes: the curve and the block before our hook, the return conversion after it */
void t_stock_load(void) {
    static const uint8_t lift[16] = {7, 23, 39, 52, 64, 83, 103, 121, 143, 163, 218, 227, 233, 252, 255, 255};
    static const int16_t limited[9] = {1639, 1196, 0, -835, 1196, -402, 0, 1196, 2072};
    t_reg[0x2b][0xc0] = 0xc8;
    t_reg[0x1a][0x08] = 0x80;
    for (uint32_t i = 0; i < 16; i++)
        t_reg[0x1a][0x60 + i] = lift[i];
    stages_loaded();
    for (uint32_t i = 0; i < 18; i++)
        t_reg[0x10][0x4c + i] = (uint8_t)(limited[i / 2] >> 8 * (i % 2));
}
const void *t_active(void) { return source ? ACTIVE : 0; }
uint32_t t_uses(void) { return profile_of(0, 2) != 0 && CURVE_OF(3) && !PLEASING_MEASURED && !LOOKS_STORED; }
"""


# A file of its own, as in the firmware: cube.c and store.c both have a variable named in_force.
CUBE = """
#include <stdint.h>
extern uint32_t t_identity[];
#define CUBE_IDENTITY t_identity
#include "livecal/cube.c"
"""


def sources() -> dict[str, Path]:
    """The firmware's files by name. FileNotFoundError names those that are not there."""
    found = {name: next((p for folder in SOURCES for p in sorted(folder.rglob(name))), None) for name in WANTED}
    missing = [name for name, path in found.items() if path is None]
    if missing:
        raise FileNotFoundError(f"the simulated monitor needs the firmware's C files; not found in "
                                f"{', '.join(map(str, SOURCES))}: {', '.join(missing)}")
    return found


def build(out: Path) -> c.CDLL:
    """The C side as a shared library, with the parts of curves.c and modes.c the store uses taken from those files."""
    files = sources()
    curves, modes = files["curves.c"].read_text(), files["modes.h"].with_name("modes.c").read_text()
    folders = [files["livecal/store.c"].parents[1], *(files[n].parent for n in ("devload.h", "block.h", "modes.h", "stock_up2718q.h"))]
    parts = [
        re.search(r"static uint32_t crc32\(.*?\n}\n", modes, re.S)[0],
        re.search(r"#define PROFILE_IN_RANGE.*?return 0;\n(?=\n)", modes, re.S)[0],
        re.search(r"#define CURVE_POINTS.*?struct mode_curve {.*?};\n", curves, re.S)[0],
        re.search(r"static uint32_t rising\(.*?\n}\n", curves, re.S)[0],
        re.search(r"#define CURVE_IN_RANGE.*?\n\n", curves, re.S)[0],
    ]
    (out / "store_host.c").write_text(SHIM.replace("@PARTS@", "\n".join(parts)))
    (out / "cube_host.c").write_text(CUBE)
    library = out / "live.so"
    subprocess.run(["cc", "-O1", "-Wall", "-Werror", "-Wno-unused-function", "-Wno-constant-logical-operand", "-shared", "-fPIC", "-DLIVECAL", "-DDEVLOAD",
                    "-DMODES_DATA_EXTERNAL", "-DSTOCK_UP2718Q_H",  # that header's tables have 32-bit pointers in them
                    *(f"-I{folder}" for folder in folders), str(out / "store_host.c"), str(out / "cube_host.c"),
                    str(files["livecal/live_proto.c"]), str(files["livecal/settings.c"]),
                    str(Path(__file__).with_name("fake_monitor.c")), "-o", str(library)], check=True)
    lib = c.CDLL(str(library))
    lib.t_dev.restype = c.c_void_p
    return lib


def made_up_identity() -> list[tuple[int, int, int]]:
    """A stand-in for stock's identity table: every grid point once and padding to 4,944, not stock's bank order."""
    grid = [tuple(min(0x1000 + n * (219 if a == 0 else 224) * 16, 0xEB00 if a == 0 else 0xEFFF) for a, n in enumerate(p))
            for p in product(range(17), repeat=3)]
    return grid + [(0, 0, 0)] * (4944 - len(grid))


def made_up_path(seed: int = 7, spread: float = 1.0) -> StockPath:
    """A monitor that behaves like the model of stock's path, but not like the stored one: other panel, other stages."""
    stored, rng = StockPath.load(), np.random.default_rng(seed)
    p = stored.p + spread * 0.03 * rng.standard_normal(len(stored.p))
    return StockPath(stored.black * 1.4, stored.primaries * (1 + spread * 0.04 * rng.standard_normal(3)), p)


class Monitor:
    """The transport of `Link`, and the panel. `mixing` > 0: saturated colours give that much more light than
    they should; how much of it stays depends on the test switches. With `path` (a StockPath) the light comes from that
    model of stock's stages instead, and the colour strength and curve switches act on it."""

    def __init__(self, lib: c.CDLL, mode: str = "reference", hdr: bool = True, mixing: float = 0.0, peak: float = 345,
                 black: float = 0.35, tone: float = 0.93, dim: float = 1.0, gammas=(2.27, 2.16, 2.25), flash=(b"", b""),
                 path: StockPath | None = None):
        self.lib, self.now, self.mixing, self.tone, self.gammas = lib, 1000, mixing, tone, gammas
        self.path = path
        self.dim = dim  # what the tone step leaves of full scale
        self.primaries = rgb_to_xyz(PRIMARIES, WHITE) * (peak - black)
        self.black = np.array([0.95, 1.0, 1.1]) * black
        self.before = lambda message: None  # a test's hand on the wire: may raise, or return a reply
        self.ignore_loads = 0  # so many data changes never reach the picture
        self.log: list[bytes] = []
        rom = (c.c_uint8 * 0x10000 * 2).in_dll(lib, "t_rom")
        for copy, data in zip(rom, flash, strict=True):
            copy[:] = data.ljust(0x10000, b"\xff")
        self.number("t_mode").value = format2.START[mode]
        self.number("t_hdr").value = int(hdr)
        stock = (c.c_uint32 * (4944 * 3)).in_dll(lib, "t_identity")
        stock[:] = [word for point in made_up_identity() for word in point]
        lib.t_reset()
        self.reload()

    def number(self, name: str) -> c.c_uint32:
        return c.c_uint32.in_dll(self.lib, name)

    def row(self, which: int, value: int) -> None:
        """Someone at the menu: 0 Dimming, 1 Response, 2 Highlights."""
        (c.c_uint32 * 3).in_dll(self.lib, "backlight")[which] = value

    def arm(self) -> "Monitor":
        d = c.c_void_p(self.lib.t_dev())
        for down, after in ((0, 0), (1, 0), (1, 3000)):
            self.now += after
            self.lib.dl_arm_tick(d, 1, down, self.now)
        return self

    def later(self, ticks: int) -> None:
        self.now += ticks
        self.lib.dl_idle_tick(c.c_void_p(self.lib.t_dev()), self.now)
        self.reload()

    def reload(self) -> None:
        """Stock loads its HDR tables: a change it was told of, or a signal change."""
        self.lib.t_load()
        self.pass_main_loop()
        self.held = self.block()

    def block(self) -> bytes:
        if not c.c_uint32.in_dll(self.lib, "t_hdr").value:
            return b""
        self.lib.t_active.restype = c.c_void_p
        at = self.lib.t_active()
        return c.string_at(at, format2.LENGTH) if at else b""

    def restart(self) -> None:
        """The monitor starts again by itself: the live data, the switches and the unlock are gone."""
        self.lib.t_reset()
        self.reload()

    # ---- the wire

    def raw(self, message: bytes, damage: int = 0) -> bytes:
        body = bytes([0x80 | len(message)]) + message
        check = 0x6E ^ 0x51
        for byte in body:
            check ^= byte
        reply = c.create_string_buffer(16)
        frame = body + bytes([check ^ damage])
        self.now += 190
        n = self.lib.dl_command(c.c_void_p(self.lib.t_dev()), frame.ljust(0x40, b"\0"), 0x40, reply, self.now)
        if self.number("t_changed").value:
            if self.ignore_loads:
                self.ignore_loads -= 1
                self.number("t_changed").value = 0
            else:
                self.reload()
        return reply.raw[:n]

    def pass_main_loop(self) -> None:
        """What the block does on every pass: the switches of the data follow stock's load."""
        self.lib.live_stages_tick()

    def exchange(self, message: bytes) -> bytes:
        self.log.append(message)
        answer = self.before(message)
        data = self.raw(message) if answer is None else answer
        out = bytes([0x6E, 0x80 | len(data)]) + data
        check = 0x50
        for byte in out:
            check ^= byte
        return out + bytes([check])

    def close(self) -> None:
        pass

    # ---- the light

    def mixed(self) -> float:
        """Made up: the return conversion does 60 % of it, the curve 25 %, the six-colour block 15 %."""
        reg = (c.c_uint8 * 256 * 256).in_dll(self.lib, "t_reg")
        blue = int.from_bytes(bytes(reg[0x10][0x5C:0x5E]), "little")
        share = 0.6 * (blue - 1452) / (2072 - 1452) if blue != 1815 else 0
        return self.mixing * (share + 0.25 * (reg[0x1A][0x08] >> 7) + 0.15 * (reg[0x2B][0xC0] >> 6 & 1))

    def switched(self) -> Condition:
        on = self.number("live_stages").value
        return Condition(self.number("live_strength").value if on & SWITCHES["strength"] else 50,
                         bool(on & SWITCHES["curve"]))

    def show(self, code) -> np.ndarray:
        """XYZ for a signal, through the tables stock loaded last."""
        if self.path:
            mode = ("stock", "calibrated", *format2.ENTRIES)[self.number("t_mode").value]
            held = self.held and mode in format2.ENTRIES
            controls = Controls.from_block(self.held, mode) if held else Controls.neutral()
            return self.path.show(np.array(code, dtype=float)[None], controls, self.switched())[0]
        matrix, curve, tables, clip = np.eye(3), POINTS, np.tile(INDEX, (3, 1)), 330
        if self.held:
            at = format2.entry_at(("stock", "calibrated", *format2.ENTRIES)[self.number("t_mode").value])
            entry = self.held[at : at + format2.ENTRY_BYTES]
            matrix = np.frombuffer(entry, "<i2", 9, 8).reshape(3, 3) / 1024
            tables = [packed_table.unpack_channel(entry[28 + 320 * i : 348 + 320 * i]) / TOP for i in range(3)]
            clip = int(np.frombuffer(entry, "<u2", 1, 990)[0]) or 330
            curve = np.frombuffer(entry, "<u2", 65, 992) / UNIT
        nits = np.minimum(pq_nits(np.interp(code, POINTS, curve)), clip)
        x = np.clip(matrix @ np.minimum((nits / 340) ** self.tone, 1) * self.dim, 0, 1)
        light = np.array([np.interp(x[i] ** (1 / 2.2), INDEX, tables[i]) ** self.gammas[i] for i in range(3)])
        if light.max() > 0:
            light = np.minimum(light * (1 + self.mixed() * (1 - light.min() / light.max())), 1.2)
        return self.black + self.primaries @ light


class Meter:
    """`read(patch)` with 0.3 % noise. `then` is called before every reading with its number: a test's hand on the meter."""

    def __init__(self, monitor: Monitor, noise: float = 0.003, seed: int = 1):
        self.monitor, self.noise, self.rng, self.count = monitor, noise, np.random.default_rng(seed), 0
        self.then = lambda n: None

    def __call__(self, patch):
        self.count += 1
        self.then(self.count)
        return self.monitor.show(patch.wire) * (1 + self.noise * self.rng.standard_normal())

    def close(self) -> None:
        pass
