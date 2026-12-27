"""Local dimming, frame by frame: what the firmware sends to the LED drivers for four moving test pictures.

Made up here, because the emulator has no picture hardware: the statistics (average and brightest value per zone) that the
hardware would write; HDR backlight mode, by calling the firmware's own routine; for "normal", the settings bit that stands
for Vivid, cleared; and one call of the firmware's dimming routine per frame. Everything from the statistics to the 800-byte
LED message is the firmware's code.

args: `modes` (default both), `scenes` (default all), `model` ({"stock": [rise, fall], "patched": [rise, fall]}: also compare
every frame with the independent model in simulators/fald_sim).
"""
import hashlib
import struct
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]

BOOT_PC, LD_TICK, HDR_MODE = 0x264BC1, 0x23E096, 0x27DE82
GET_RISE, GET_FALL, GET_STRENGTH, GET_BLEND, GET_CURVE = 0x23B9BC, 0x23BB07, 0x23BAEF, 0x23BBBB, 0x23B7EF
TICK_FLAG, LEVEL_WORD, CONFIG = 0x46BA06, 0x3BEA76, 0x3BDF6C
SETTINGS_PTR, MODE_BYTE, MODE_BIT = 0x3BFD70, 0xC3C, 0x10
DRAM_STATS, PACKET, PACKET_MAP = 0x80000000 + 0x0CFC2000, 0x3BE35A, 0x3BE6EE
ZX, ZY, N = 24, 16, 384


def box(x0: int, y0: int, w: int, h: int, value: int = 255) -> bytes:
    z = bytearray(N)
    for y in range(y0, y0 + h):
        for x in range(x0, x0 + w):
            z[y * ZX + x] = value
    return bytes(z)


BLACK, LEAD = bytes(N), 5
WINDOW, CENTRE = box(10, 6, 4, 4), 7 * ZX + 11
SCENES = {
    # 16 of 384 zones: the frame changes little on average, so the firmware's filter runs at its full strength
    "window": [BLACK] * LEAD + [WINDOW] * 150 + [BLACK] * 150,
    # the whole frame: a change this large makes the firmware skip the filter
    "fullframe": [BLACK] * LEAD + [bytes([255]) * N] * 20 + [BLACK] * 20,
    # 2x2 zones, two frames on, two off
    "blink": [box(11, 7, 2, 2) if (i // 2) % 2 == 0 else BLACK for i in range(240)],
    # 2x2 zones moving one zone to the right every 4 frames
    "moving": [box(i // 4, 7, 2, 2) for i in range(4 * 22)],
}


class Dimming:
    """The image under test, booted, in HDR backlight mode and at rest."""

    def __init__(self, probe, mode: str) -> None:
        self.p = probe
        self.p.op("boot", pc=BOOT_PC)
        cfg = self.read(CONFIG, 0x50)
        self.info = {"config_rise": cfg[0x34], "config_fall": cfg[0x35], "reg_2E87": self.call(GET_RISE) & 0xFF,
                     "reg_2E49": self.call(GET_FALL) & 0xFF, "strength_at_boot": self.call(GET_STRENGTH)}
        self.call(HDR_MODE, 1)
        if mode == "normal":
            at = struct.unpack("<I", self.read(SETTINGS_PTR, 4))[0] + MODE_BYTE
            self.write(at, bytes([self.read(at, 1)[0] & ~MODE_BIT]))
        for _ in range(24):  # the start-up states of the LED drivers
            self.tick()
        self.info.update(strength_hdr=self.call(GET_STRENGTH), level16=struct.unpack("<H", self.read(LEVEL_WORD, 2))[0])
        places = struct.unpack(f"<{N}H", self.read(PACKET_MAP, N * 2))
        self.offsets = [((((t >> 8) << 4) + (t & 0xFF) - 0x11) & 0xFFFF) * 2 + 3 for t in places]
        for _ in range(20):
            self.frame(BLACK)
        self.info.update(blend=self.call(GET_BLEND), output_curve=self.call(GET_CURVE))
        self.p.op("snapshot", name="ready")

    def read(self, addr: int, length: int) -> bytes:
        return bytes.fromhex(self.p.op("read", addr=addr, length=length))

    def write(self, addr: int, data: bytes) -> None:
        self.p.op("write", addr=addr, hex=data.hex())

    def call(self, addr: int, *args: int) -> int:
        return self.p.op("call", addr=addr, args=list(args))

    def tick(self) -> None:
        self.write(TICK_FLAG, b"\x01")
        self.call(LD_TICK)

    def frame(self, zones: bytes) -> list[int]:
        """One update; the value sent for each zone."""
        rows = bytearray(ZY * 64)
        for y in range(ZY):
            for x in range(ZX):
                rows[y * 64 + 2 * x] = rows[y * 64 + 2 * x + 1] = zones[y * ZX + x]
        self.write(DRAM_STATS, bytes(rows))
        self.tick()
        sent = self.read(PACKET, 800)
        return [sent[o] | (sent[o + 1] << 8) for o in self.offsets]

    def scene(self, name: str) -> list[list[int]]:
        self.p.op("restore", name="ready")
        return [self.frame(z) for z in SCENES[name]]


def step_metrics(series: list[int], on: int) -> dict:
    """In updates: how long the zone takes to reach half, 90 % and all of its level, and to fall again."""
    up, down = series[LEAD:LEAD + on], series[LEAD + on:]
    final = up[-1]

    def first(values: list[int], reached) -> int | None:
        return next((i + 1 for i, v in enumerate(values) if reached(v)), None)

    return {"final_byte": final, "rise_50": first(up, lambda v: v >= 0.5 * final), "rise_90": first(up, lambda v: v >= 0.9 * final),
            "rise_full": first(up, lambda v: v >= final), "fall_50": first(down, lambda v: v <= 0.5 * final),
            "fall_90": first(down, lambda v: v <= 0.1 * final), "fall_zero": first(down, lambda v: v == 0)}


def model_frames(app: Path, mode: str, scene: str, rates: list[int]) -> list[list[int]]:
    """The same pictures through the model, with the given rise and fall."""
    sys.path.insert(0, str(ROOT / "simulators"))
    import numpy as np
    from fald_sim import firmware
    from fald_sim.algorithm import Dimmer, Params

    blend, curve = (0, 2) if mode == "normal" else (8, 1)
    d = Dimmer(firmware.load(app), Params(up=rates[0], down=rates[1], blend=blend, output_curve=curve))
    out = []
    for z in SCENES[scene]:
        a = np.frombuffer(z, np.uint8).astype(np.int64).reshape(ZY, ZX)
        out.append([int(v) >> 4 for v in d.frame(SimpleNamespace(avg=a, max=a))[0].ravel()])
    return out


def run(open_probe, args: dict) -> dict:
    modes, scenes, model = args.get("modes", ["normal", "vivid"]), args.get("scenes", list(SCENES)), args.get("model")
    out: dict = {}
    for mode in modes:
        dimming = Dimming(open_probe(), mode)
        for key, value in dimming.info.items():
            out[f"{mode}/info/{key}"] = value
        for name in scenes:
            frames = dimming.scene(name)
            at = f"{mode}/{name}"
            out[f"{at}/frames_sha256"] = hashlib.sha256(repr(frames).encode()).hexdigest()[:16]
            if model:
                wanted = model_frames(Path(args["app"]), mode, name, model[args["tag"]])
                out[f"{at}/frames_differing_from_model"] = sum(a != b for a, b in zip(frames, wanted))
            if name in ("window", "fullframe"):
                for key, value in step_metrics([f[CENTRE] for f in frames], 150 if name == "window" else 20).items():
                    out[f"{at}/{key}"] = value
            elif name == "blink":
                tail = [f[CENTRE] for f in frames[120:]]
                out[f"{at}/min_byte"], out[f"{at}/max_byte"] = min(tail), max(tail)
            elif name == "moving":
                # the zone the box has just entered, on the last update before it moves again
                lead = [frames[i][7 * ZX + i // 4 + 1] for i in range(11, 4 * 22, 4)]
                out[f"{at}/leading_zone_byte_mean"] = round(sum(lead) / len(lead), 1)
    return out
