"""The window rectangle the stock window-mode callback gives, per mode table entry, scan type and HDMI colour format.

`emu-source` cannot make an interlaced source, so this is made up: a progressive 1080p60 source of the wanted format is
plugged in, then the input record's mode index and interlace bit (+0x1c bit 4) are overwritten and the callback (0x262dc9) is
called directly on window 0 with a 1920x1080 rectangle. What it shows is the firmware's decision and arithmetic, not a capture
of such a signal. args: `formats` (colour formats), `modes` = {name: [mode index, interlaced 0|1]}.
"""
import struct

CALLBACK, TEST = 0x262DC9, 0x261AA3
RECORDS, WINDOW0_PORT = 0x3BEF14, 0x4ED96C + 0x28
SIGNAL, FLAG, OUT = 0x375000, 0x375040, 0x375060  # unused zero bytes of the application
WIDTH, HEIGHT = 1920, 1080


def run(open_probe, args: dict) -> dict:
    out: dict = {}
    for fmt in args["formats"]:
        p = open_probe()
        p.op("boot")
        p.op("source", file={"schema": "emu.source/1", "board": "dell-up2718q", "devices": {"d": {"kind": "pc", "link": "hdmi"}},
                             "ports": {"hdmi1": "d"}, "signals": {"s": {"timing": "cta:16", "format": fmt}},
                             "timeline": [{"at": {"ticks": 0}, "do": "plug", "port": "hdmi1", "signal": "s"}]})
        p.op("run", ticks=20000)
        port = bytes.fromhex(p.op("read", addr=WINDOW0_PORT, length=1))[0]
        record = RECORDS + 0x60 * port
        flags = bytes.fromhex(p.op("read", addr=record + 0x1C, length=1))[0]
        p.op("snapshot", name="plugged")
        for name, (mode, interlaced) in args["modes"].items():
            p.op("restore", name="plugged")
            p.op("write", addr=record + 0x24, hex=f"{mode:02x}")
            p.op("write", addr=record + 0x1C, hex=f"{flags & ~0x10 | interlaced << 4:02x}")
            test = p.op("call", addr=TEST, args=[port]) & 0xFF
            p.op("call", addr=CALLBACK, args=[0, SIGNAL, 0, WIDTH | HEIGHT << 16, FLAG, OUT])
            rect = struct.unpack("<4H", bytes.fromhex(p.op("read", addr=OUT, length=8)))
            out[f"{fmt}/{name}/test"] = test
            out[f"{fmt}/{name}/rect"] = " ".join(str(v) for v in rect)
    return out
