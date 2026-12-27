"""What the firmware decides and programs for a source, per port and timing. Uses `emu.source/1` sources.

args: `cases` = {name: {"port": "hdmi1"|"hdmi2"|"dp1", "timing": "cta:16", "ticks": n, optional signal fields}}.
Per case, one machine: boot, plug at tick 0, run. Observed:
  `record`: the input record the overscan test reads (flags +4, byte +0x1c, mode index +0x24) and window 0's port byte;
  `regs/<address[@bank]>`: every write to the banked scaler window from the plug on (count, last value, digest);
  `window0_sha256`: a digest of the 0xa0 bytes of window record 0;
  `video_timing_test`, `it_content_type`, `mode_group`: results of 0x261aa3, 0x261a04, 0x245cac for that port, called after the
  run (the calls come last, so they cannot change the observations above).
The source model has no IT content bit: every AVI InfoFrame it builds has it clear.
"""
import hashlib
import struct

RECORDS, RECORD_STRIDE = 0x3BEF14, 0x60
WINDOWS, PORT_BYTE = 0x4ED96C, 0x28
VIDEO_TIMING_TEST, IT_CONTENT_TYPE, MODE_GROUP = 0x261AA3, 0x261A04, 0x245CAC
PORT_INFO, SCRATCH = 0x21201A, 0x375000  # the port information copy, and unused zero bytes of the application to copy it to


def link_is_hdmi(port: str) -> bool:
    return port.startswith("hdmi")


def source(port: str, spec: dict) -> dict:
    link = "hdmi" if link_is_hdmi(port) else "dp"
    signal = {k: v for k, v in spec.items() if k not in ("port", "ticks", "inject_mode_index")}
    return {"schema": "emu.source/1", "board": "dell-up2718q", "devices": {"d": {"kind": "pc", "link": link}}, "ports": {port: "d"},
            "signals": {"s": signal}, "timeline": [{"at": {"ticks": 0}, "do": "plug", "port": port, "signal": "s"}]}


def run(open_probe, args: dict) -> dict:
    out: dict = {}
    for name, spec in args["cases"].items():
        p = open_probe()
        p.op("watch_regs", ranges=[["0xa0205e00", 512]])
        p.op("boot")
        p.op("regs_report")
        p.op("source", file=source(spec["port"], spec))
        p.op("run", ticks=spec.get("ticks", 20000))
        for address, rec in p.op("regs_report").items():
            out[f"{name}/regs/{address}"] = rec
        window = bytes.fromhex(p.op("read", addr=WINDOWS, length=0xA0))
        port = window[PORT_BYTE]
        record = bytes.fromhex(p.op("read", addr=RECORDS + RECORD_STRIDE * port, length=RECORD_STRIDE))
        out[f"{name}/record"] = {"port_index": port, "flags": hex(struct.unpack_from("<I", record, 4)[0]), "byte_1c": record[0x1C],
                                 "mode_index": record[0x24]}
        out[f"{name}/window0_sha256"] = hashlib.sha256(window).hexdigest()[:16]
        out[f"{name}/mode_group"] = p.op("call", addr=MODE_GROUP, args=[port])
        out[f"{name}/it_content_type"] = p.op("call", addr=IT_CONTENT_TYPE, args=[port]) & 0xFF
        out[f"{name}/video_timing_test"] = p.op("call", addr=VIDEO_TIMING_TEST, args=[port]) & 0xFF
        info = RECORDS + RECORD_STRIDE * port
        out[f"{name}/port_info_0"] = None
        if link_is_hdmi(spec["port"]):  # word 0 of the HDMI port information is what the test reads as "format"
            p.op("call", addr=PORT_INFO, args=[SCRATCH, struct.unpack_from("<I", record, 0)[0]])
            out[f"{name}/port_info_0"] = int.from_bytes(bytes.fromhex(p.op("read", addr=SCRATCH, length=4)), "little")
        for mode in spec.get("inject_mode_index", []):  # made up: the mode number of timings no source can make
            p.op("write", addr=info + 0x24, hex=f"{mode:02x}")
            out[f"{name}/injected_mode_{mode:03d}"] = {"group": p.op("call", addr=MODE_GROUP, args=[port]) & 0xFF,
                                                       "video_timing_test": p.op("call", addr=VIDEO_TIMING_TEST, args=[port]) & 0xFF}
    return out
