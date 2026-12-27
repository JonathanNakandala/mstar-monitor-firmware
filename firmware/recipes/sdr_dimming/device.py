"""The LED path of a booted image through `recipe_probe`, for the backlight recipes (sdr_dimming, led_steps). Emulator only.

Injected: the zone statistics in the DRAM block buffer, the frame clock (the tick flag and one call of the dimming routine per update), the UI
state byte (no main loop runs between the ticks), the recipes' mode words. From the statistics to the 800-byte LED packet
everything is the firmware's (and the patch's) code.
"""
import struct

LD_TICK, TICK_FLAG, HDR_MODE, SEND = 0x23E096, 0x46BA06, 0x27DE82, 0x23CDBF
LEVEL, BUDGET, PACKET, MAP, LED_ZONES = 0x3BEA76, 0x3BEA78, 0x3BE35A, 0x3BE6EE, 0x4776F6
LED_STATE, FALLBACK, HDR_FLAG, UI_STATE, CHANGED = 0x46B9E9, 0x46BB8E, 0x46BB6C, 0x46E088, 0x46BA05
FULL_LEVEL = 20480  # level16 of SDR brightness 100; the emulator boots with 0 (no settings)
DRAM_STATS = 0x80000000 + 0x0CFC2000
TEST_MODE = 0x46B9FE
DIM_WORD, STEPS_WORD = 0x533560, 0x533564
ACCURATE, DEEP, STEPS = 0x53444D41, 0x53444D44, 0x46494E31
ZX, ZY, N = 24, 16, 384


def box(x0: int, y0: int, w: int, h: int, value: int = 255) -> list[int]:
    z = [0] * N
    for y in range(y0, y0 + h):
        for x in range(x0, x0 + w):
            z[y * ZX + x] = value
    return z


class Device:
    def __init__(self, open_probe) -> None:
        self.p = open_probe()
        self.p.op("boot")
        tab = struct.unpack(f"<{N}H", self.read(MAP, N * 2))
        self.offsets = [((t >> 8) * 16 + (t & 0xFF) - 17) * 2 + 3 for t in tab]
        self.ui(0x10)
        self.set_level(FULL_LEVEL)
        for _ in range(30):  # LED driver start-up states, then the 24 updates stock always makes
            self.frame([0] * N)
        self.slots = 0
        self.p.op("snapshot", name="ready")

    def read(self, addr: int, length: int) -> bytes:
        return bytes.fromhex(self.p.op("read", addr=addr, length=length))

    def write(self, addr: int, data: bytes) -> None:
        self.p.op("write", addr=addr, hex=data.hex())

    def word(self, addr: int, value: int) -> None:
        self.write(addr, struct.pack("<I", value))

    def ui(self, state: int) -> None:
        self.write(UI_STATE, bytes([state]))

    def call(self, addr: int, *args: int) -> None:
        self.p.op("call", addr=addr, args=list(args))

    def set_level(self, level: int) -> None:
        """What stock's brightness apply leaves: the level word and the "changed" byte that makes one update."""
        self.write(LEVEL, struct.pack("<H", level))
        self.write(CHANGED, b"\x01")

    def reset(self) -> None:
        self.p.op("restore", name="ready")

    def level(self) -> int:
        return struct.unpack("<H", self.read(LEVEL, 2))[0]

    def packet(self) -> list[int]:
        """Per zone, the first byte sent; the second must be 0."""
        pk = self.read(PACKET, 800)
        assert not any(pk[o + 1] for o in self.offsets), "a non-zero second byte"
        return [pk[o] for o in self.offsets]

    def stats(self, peaks: list[int]) -> None:
        rows = bytearray(ZY * 64)
        for y in range(ZY):
            for x in range(ZX):
                rows[y * 64 + 2 * x] = rows[y * 64 + 2 * x + 1] = peaks[y * ZX + x]
        self.write(DRAM_STATS, bytes(rows))

    def frame(self, peaks: list[int]) -> list[int]:
        self.stats(peaks)
        self.write(TICK_FLAG, b"\x01")
        self.call(LD_TICK)
        return self.packet()

    def run(self, peaks: list[int], updates: int) -> list[list[int]]:
        return [self.frame(peaks) for _ in range(updates)]

    def send(self, zones: list[int], level: int, budget: int = 190080) -> list[int]:
        """The send routine alone on a crafted 16-bit zone map."""
        self.write(LED_ZONES, struct.pack(f"<{N}H", *zones))
        self.write(LED_STATE, b"\x06")
        self.write(LEVEL, struct.pack("<H", level))
        self.word(BUDGET, budget)
        self.call(SEND, LED_ZONES)
        return self.packet()


def stock_duty(zones: list[int], level: int, budget: int = 190080) -> list[int]:
    """Stock's duty per zone (docs/chip/backlight.md); checked against the stock packet by the tests."""
    g = level // 255
    duty = [(g * z // 257) * 1600 // 65535 for z in zones]
    total = sum(duty)
    return duty if total <= budget else [d * budget // total for d in duty]
