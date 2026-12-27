"""Gate scenario: Uniformity Compensation through HDR entry and exit, by preset, stored choice and option.

`applied` is settings+0xc3f (bit 6: compensation active), `stored` the per-preset choices (+0xc3d), `reg` the last write to 77_2F (7 on, 0 off)."""

SETTINGS = 0x3BFD70
OPTION = 0x533550
# preset number: the bit of settings+0xc3d that remembers "uniformity wanted" for it
PRESETS = {0: 0x02, 4: 0x08, 6: 0x04}


STEPS = [("sdr", None, "sdr"), ("hdr", "sdr", "hdr"), ("sdr-again", "hdr", "sdr"), ("hdr-again", "sdr", "hdr")]


def source(before, now):
    """A plug of `now`, or (from `before`) an unplug and a plug, so the monitor reads the signal afresh."""
    signals = {"sdr": {"timing": "cta:97"}, "hdr": {"timing": "cta:97", "hdr": "hdr10", "colorimetry": "bt2020"}}
    timeline = [{"at": {"ticks": 0}, "do": "plug", "port": "dp1", "signal": before or now}]
    if before:
        timeline.append({"at": {"ticks": 100}, "do": "unplug", "port": "dp1"})
        timeline.append({"at": {"ticks": 3100}, "do": "plug", "port": "dp1", "signal": now})
    return {
        "schema": "emu.source/1",
        "board": "dell-up2718q",
        "devices": {"d": {"kind": "pc", "link": "dp"}},
        "ports": {"dp1": "d"},
        "signals": signals,
        "timeline": timeline,
    }


def run(open_probe, args):
    out = {}
    for preset, wanted_bit in PRESETS.items():
        # 2: the preset's own choice off, Standard's stored choice on (Color Temp. only; in Standard they are one bit)
        for wanted in (0, 1, 2) if preset == 4 else (0, 1):
            for option in (0, 1):
                p = open_probe()
                p.op("watch_regs", ranges=[["0xa0205e00", 512]])
                p.op("boot")
                s = int.from_bytes(bytes.fromhex(p.op("read", addr=SETTINGS, length=4)), "little")
                window = int(p.op("read", addr=s + 0xC57, length=1), 16)
                inp = int(p.op("read", addr=s + 0xC58 + window, length=1), 16)
                for i in range(4):  # the preset on every input of the window
                    p.op("write", addr=s + 0x1CF4 + window * 0x23 + i * 0x8C, hex=f"{preset:02x}")
                if wanted == 2:
                    p.op("write", addr=s + 0xC3D, set_bits=PRESETS[0])
                elif wanted:
                    p.op("write", addr=s + 0xC3D, set_bits=wanted_bit)
                    p.op("write", addr=s + 0xC3F, set_bits=0x40)
                if option:
                    p.op("write", addr=OPTION, hex=(0x554E4831).to_bytes(4, "little").hex())
                p.op("regs_report")
                last = None
                for step, before, now in STEPS:
                    p.op("source", file=source(before, now))
                    p.op("run", ticks=40000)
                    for key, record in p.op("regs_report").items():
                        if key == "0xa0205ebc@77":
                            last = record["last"]
                    case = f"preset{preset}-wanted{wanted}-option{option}/{step}"
                    out[f"{case}/applied"] = p.op("read", addr=s + 0xC3F, length=1)
                    out[f"{case}/hdr_state"] = p.op("read", addr=0x473650, length=1)
                    out[f"{case}/reg"] = last
                    out[f"{case}/stored"] = p.op("read", addr=s + 0xC3D, length=1)
                out[f"preset{preset}-wanted{wanted}-option{option}/input"] = inp
                p.close()
    return out
