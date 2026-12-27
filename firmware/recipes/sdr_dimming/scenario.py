"""SDR dimming: LED bytes frame by frame, with the mode word unset and set. Run by compare.py / gate.py on stock and
patched (the words do nothing on stock) and by test_sdr_dimming.py."""
import hashlib
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("backlight_device", Path(__file__).resolve().parent / "device.py")
dev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dev)

ONE = dev.box(12, 8, 1, 1)
WINDOW = dev.box(10, 6, 4, 4)
BLACK = [0] * dev.N
WHITE = [255] * dev.N


def frames(d, mode: int) -> dict[str, list]:
    """Named lists of packets, one session: each step goes on from the one before."""
    d.reset()
    out = {"off_white": d.run(WHITE, 3)}
    d.word(dev.DIM_WORD, mode)
    out["white"] = d.run(WHITE, 3)
    out["to_black"] = d.run(BLACK, 40)
    out["one_zone"] = d.run(ONE, 3)
    out["window"] = d.run(WINDOW, 40)
    out["grey"] = d.run([128] * dev.N, 3)
    out["near_black"] = d.run([2] * dev.N, 40)
    out["low"] = d.run([17] * dev.N, 3)
    d.ui(0x18)  # a menu is open
    out["menu_black"] = d.run(BLACK, 3)
    d.ui(0x10)
    out["menu_closed_black"] = d.run(BLACK, 40)
    d.word(dev.DIM_WORD, 0)
    out["off_again"] = d.run(BLACK, 3)
    d.word(dev.DIM_WORD, mode)
    d.run(BLACK, 40)
    d.call(dev.HDR_MODE, 1)
    out["hdr_window"] = d.run(WINDOW, 40)
    out["hdr_black"] = d.run(BLACK, 80)
    d.write(dev.FALLBACK, b"\x01")  # stock's thermal fallback: left HDR mode, entered again reduced
    d.call(dev.HDR_MODE, 0)
    d.call(dev.HDR_MODE, 1)
    out["hdr_fallback"] = d.run(WINDOW, 40)
    d.write(dev.FALLBACK, b"\x00")
    d.call(dev.HDR_MODE, 0)
    d.set_level(dev.FULL_LEVEL)  # the emulator has no stored brightness to come back to
    out["sdr_after_hdr"] = d.run(BLACK, 110)
    return out


def brightness_levels(d, mode: int, levels: list[int]) -> list[list[int]]:
    """The dimmed one-zone picture at other brightness words."""
    out = []
    for level in levels:
        d.reset()
        d.word(dev.DIM_WORD, mode)
        d.set_level(level)
        out.append(d.run(ONE, 120)[-1])
    return out


def run(open_probe, args: dict) -> dict:
    d = dev.Device(open_probe)
    out: dict = {"level16": d.level()}
    for name, mode in (("unset", 0), ("junk", 0x12345678), ("accurate", dev.ACCURATE), ("deep", dev.DEEP)):
        for step, packets in frames(d, mode).items():
            out[f"{name}/{step}/sha256"] = hashlib.sha256(repr(packets).encode()).hexdigest()[:16]
            out[f"{name}/{step}/last_sum"] = sum(packets[-1])
            out[f"{name}/{step}/last_off"] = packets[-1].count(0)
    return out
