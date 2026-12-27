"""Finer steps: the send routine on crafted zone maps, unset and set. Run by compare.py / gate.py on stock and patched
(the word does nothing on stock) and by test_led_steps.py."""
import hashlib
import importlib.util
import random
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "backlight_device", Path(__file__).resolve().parents[1] / "sdr_dimming" / "device.py")
dev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dev)

SDR_LEVELS = [g * 255 for g in range(7, 81)]  # every SDR global level, brightness 0..100
HDR_LEVEL = 0xFFFF
FULL = 0xFF00


def zone_maps() -> dict[str, list[int]]:
    r = random.Random(2)
    maps = {f"flat_{v}": [v] * dev.N for v in (0, 600, 700, 1000, 2000, 2600, 9000, 30000, 50000, FULL, 0xFFFF)}
    maps["ramp"] = [z * 170 for z in range(dev.N)]
    for n in range(8):
        maps[f"random_{n}"] = [r.randrange(65536) for _ in range(dev.N)]
        maps[f"dim_random_{n}"] = [r.randrange(3000) for _ in range(dev.N)]
    return maps


def sends(d, mode: int) -> dict:
    out = {}
    d.reset()
    d.word(dev.STEPS_WORD, mode)
    for level in SDR_LEVELS:
        out[f"sdr_{level}"] = ([FULL] * dev.N, level, d.send([FULL] * dev.N, level))
    for name, zones in zone_maps().items():
        out[f"hdr_{name}"] = (zones, HDR_LEVEL, d.send(zones, HDR_LEVEL))
    d.write(dev.FALLBACK, b"\x01")
    out["fallback"] = (zone_maps()["random_0"], 0x4000, d.send(zone_maps()["random_0"], 0x4000))
    d.write(dev.FALLBACK, b"\x00")
    d.write(dev.TEST_MODE, b"\x01")  # a test mode of the stock program: stock bytes
    out["test_mode"] = (zone_maps()["random_1"], 0x4000, d.send(zone_maps()["random_1"], 0x4000))
    d.write(dev.TEST_MODE, b"\x00")
    return out


def held(d, mode: int) -> list[list[int]]:
    """Stock SDR no longer updates the LEDs here: the choice alone must bring one update, and switching back another."""
    d.reset()
    black = [0] * dev.N
    packets = d.run(black, 2)
    for word in (mode, 0):
        d.word(dev.STEPS_WORD, word)
        packets += d.run(black, 3)
    return packets


def run(open_probe, args: dict) -> dict:
    d = dev.Device(open_probe)
    out: dict = {}
    for name, mode in (("unset", 0), ("on", dev.STEPS)):
        rows = sends(d, mode)
        for case, (_, _, packet) in rows.items():
            if not case.startswith("sdr_"):
                out[f"{name}/{case}/sum"] = sum(packet)
                out[f"{name}/{case}/sha256"] = hashlib.sha256(bytes(packet)).hexdigest()[:16]
        out[f"{name}/sdr_distinct_levels"] = len({round(sum(rows[f"sdr_{x}"][2]) / dev.N, 2) for x in SDR_LEVELS})
        out[f"{name}/held"] = hashlib.sha256(repr(held(d, mode)).encode()).hexdigest()[:16]
    return out
