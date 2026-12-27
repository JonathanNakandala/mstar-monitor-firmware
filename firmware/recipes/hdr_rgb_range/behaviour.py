"""Gate scenario: what the input matrix is for every source, HDMI and DisplayPort, SDR and HDR, RGB and YCbCr, with the
range unstated, limited and full. Also a live change on one link (HDR limited, SDR limited, HDR full, HDR limited).

`matrix` is the last value of the matrix registers (sub-bank 02: 56, 57, 80, the nine coefficients at 5a); `rest` is every
other last value of the watched window. DisplayPort has no unstated range: its "default" source is full (MSA bit clear)."""

import hashlib
import json

RANGES = ("default", "limited", "full")
MATRIX = [0xA0205EAC, 0xA0205EAD, 0xA0205F00, 0xA0205F01] + [0xA0205EB4 + 4 * i + j for i in range(9) for j in (0, 1)]


def signal(rng, hdr, fmt):
    s = {"timing": "cta:97", "format": fmt, "depth": 8}
    if rng != "default":
        s["range"] = rng
    if hdr:
        s.update(hdr="hdr10", colorimetry="bt2020")
    return s


def source(port, signals, timeline):
    link = "hdmi" if port.startswith("hdmi") else "dp"
    return {
        "schema": "emu.source/1",
        "board": "dell-up2718q",
        "devices": {"d": {"kind": "pc", "link": link}},
        "ports": {port: "d"},
        "signals": signals,
        "timeline": timeline,
    }


def replug(port, before, now):
    """A timeline that shows `now`: a plug, or (from `before`) an unplug and a plug, so the monitor reads it afresh."""
    if before is None:
        return [{"at": {"ticks": 0}, "do": "plug", "port": port, "signal": now}]
    return [
        {"at": {"ticks": 0}, "do": "plug", "port": port, "signal": before},
        {"at": {"ticks": 100}, "do": "unplug", "port": port},
        {"at": {"ticks": 3100}, "do": "plug", "port": port, "signal": now},
    ]


def observe(p, seen):
    """Adds the writes since the last call to `seen` and returns matrix, rest, HDR state and range word."""
    for key, record in p.op("regs_report").items():
        seen[key] = record["last"]
    matrix = [seen.get(f"0x{a:08x}@02") for a in MATRIX]
    names = {f"0x{a:08x}@02" for a in MATRIX}
    rest = sorted((k, v) for k, v in seen.items() if k not in names and k.split("@")[-1] in ("02", "0f", "10"))
    return {
        "matrix": " ".join("-" if v is None else f"{v:02x}" for v in matrix),
        "rest": hashlib.sha256(json.dumps(rest).encode()).hexdigest()[:16],
        "hdr_state": p.op("read", addr=0x473650, length=1),
        "range_word": p.op("read", addr=0x4ED9C0, length=1),
    }


def boot(open_probe):
    p = open_probe()
    p.op("watch_regs", ranges=[["0xa0205e00", 512]])
    p.op("boot")
    p.op("regs_report")
    return p


def run(open_probe, args):
    out = {}
    for port in args["ports"]:
        for fmt in ("rgb", "ycbcr422"):
            for hdr in (False, True):
                for rng in RANGES:
                    p = boot(open_probe)
                    sig = {"s": signal(rng, hdr, fmt)}
                    p.op("source", file=source(port, sig, [{"at": {"ticks": 0}, "do": "plug", "port": port, "signal": "s"}]))
                    p.op("run", ticks=30000)
                    case = f"{port}-{fmt}-{'hdr' if hdr else 'sdr'}-{rng}"
                    out.update({f"{case}/{k}": v for k, v in observe(p, {}).items()})
                    p.close()
        # one link, the source changing what it sends; each step is a replug, so the monitor reads the signal afresh
        p = boot(open_probe)
        steps = [("hdr", "limited"), ("sdr", "limited"), ("hdr", "full"), ("sdr", "full"), ("hdr", "limited")]
        signals = {f"{m}_{r}": signal(r, m == "hdr", "rgb") for m, r in steps}
        seen, before = {}, None
        for i, (mode, rng) in enumerate(steps):
            now = f"{mode}_{rng}"
            p.op("source", file=source(port, signals, replug(port, before, now)))
            p.op("run", ticks=40000)
            out.update({f"{port}-live-{i}-{mode}-{rng}/{k}": v for k, v in observe(p, seen).items()})
            before = now
        p.close()
    # Input Color Format set to YPbPr by hand on an RGB source in HDR: stock's behaviour must stay
    for port in args["ports"]:
        p = boot(open_probe)
        sig = {"s": signal("limited", True, "rgb")}
        p.op("source", file=source(port, sig, [{"at": {"ticks": 0}, "do": "plug", "port": port, "signal": "s"}]))
        p.op("run", ticks=30000)
        p.op("write", addr=0x4ED9BC, hex="01000000")
        p.op("write", addr=0x4735E4, hex="01")  # stock's parameters-changed byte: the HDR pass builds again
        p.op("run", ticks=20000)
        out.update({f"{port}-forced-ypbpr/{k}": v for k, v in observe(p, {}).items() if k != "rest"})
        p.close()
    return out
