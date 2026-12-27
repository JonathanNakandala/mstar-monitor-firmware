"""What the EDIDs inside a firmware file say, as short facts. Used by gen_monitor_tables.py; opens no device.

Only picture facts are kept: no serial number, no date and no free text of any block is read into the result.
"""

from __future__ import annotations

from pathlib import Path

from mstarfw.commands.edid import scan
from mstarfw.formats import edid_full

# CTA-861 video codes above 60 Hz, and the common ones up to 60 Hz that edid_full does not name
VIC = {47: (1280, 720, 120), 63: (1920, 1080, 120), 64: (1920, 1080, 100), 117: (3840, 2160, 100), 118: (3840, 2160, 120)}
FRL_GBIT = {1: 9, 2: 18, 3: 24, 4: 32, 5: 40, 6: 48}
AMD_OR_HDMI_FORUM = bytes((0xD8, 0x5D, 0xC4))


def _displayid_timings(block: bytes):
    """(width, height, refresh) of the detailed timings of a DisplayID block (type I, or type VII in DisplayID 2)."""
    at, end = 5, min(5 + block[2], 126)
    while at + 3 <= end:
        tag, size = block[at], block[at + 2]
        if tag == 0 and size == 0:
            return
        if tag in (0x03, 0x22):
            for i in range(at + 3, at + 3 + size - 19, 20):
                t = block[i : i + 20]
                khz = (int.from_bytes(t[:3], "little") + 1) * (10 if tag == 0x03 else 1)
                width, h_blank = (int.from_bytes(t[k : k + 2], "little") + 1 for k in (4, 6))
                height, v_blank = (int.from_bytes(t[k : k + 2], "little") + 1 for k in (12, 14))
                if not t[3] & 0x10:  # not interlaced
                    yield width, height, khz * 1000 / ((width + h_blank) * (height + v_blank))
        at += 3 + size


def _dsc(block: bytes) -> bool:
    """True when the HDMI Forum block of a CTA extension offers Display Stream Compression."""
    at, end = 4, min(block[2], 127)
    while at < end:
        tag, size = block[at] >> 5, block[at] & 31
        data = block[at + 1 : at + 1 + size]
        if tag == 3 and size >= 11 and data[:3] == AMD_OR_HDMI_FORUM:
            return bool(data[10] & 0x80)
        at += 1 + size
    return False


def _size(width: int, height: int, hz: float) -> str:
    return f"{width}x{height} at {round(hz)} Hz"


def facts(blob: bytes) -> dict:
    """The facts of one EDID (base block and extensions)."""
    d = edid_full.decode(blob)
    cta = next((x for x in d["ext_blocks"] if x["kind"] == "CTA-861"), {})
    hdmi, forum, hdr = cta.get("hdmi"), cta.get("hdmi_forum"), cta.get("hdr")
    dtds = d["dtds"] + cta.get("dtds", [])
    modes = [(t["h"], t["v"], t["refresh_hz"]) for t in dtds if not t["interlaced"]]
    modes += [VIC[v] for v in cta.get("vics", []) if v in VIC]
    dsc = False
    for n in range(1, len(blob) // 128):
        block = blob[128 * n : 128 * n + 128]
        if block[0] == 0x70:
            modes += list(_displayid_timings(block))
        elif block[0] == 0x02:
            dsc = dsc or _dsc(block)
    top = max(modes, key=lambda m: (round(m[2]), m[0] * m[1]))
    limits = d["range_limits"]
    deep = [int(x) for x in (hdmi or {}).get("deep_color", [])]
    bits = d.get("bit_depth") or max([8, *(x // 3 for x in deep)])
    vrr = (forum or {}).get("vrr_hz")
    return {
        "input": "HDMI" if hdmi else "DisplayPort",
        "main": _size(dtds[0]["h"], dtds[0]["v"], dtds[0]["refresh_hz"]),
        "top": [round(top[2]), top[0] * top[1], _size(*top)],
        "range": f"{limits['v_hz'][0]} to {limits['v_hz'][1]} Hz" if limits else "none",
        "freesync": "{} to {} Hz".format(*cta["freesync_range_hz"]) if cta.get("freesync_range_hz") else "none",
        "vrr": f"{vrr[0]} to {vrr[1]} Hz" if vrr and vrr[1] else "none",
        "hdr": ", ".join(e.replace("ST2084-", "") for e in hdr["eotf"] if e != "SDR") if hdr else "none",
        "light": f"{hdr['max_nits']} / {hdr['avg_nits']} / {hdr['min_nits']:.2g}" if hdr and "min_nits" in hdr else "not given",
        "gamut": "BT.2020" if any("2020" in c for c in cta.get("colorimetry", [])) else "not listed",
        "bits": bits,
        "tmds": max((hdmi or {}).get("max_tmds_mhz") or 0, (forum or {}).get("max_tmds_mhz") or 0),
        "frl": FRL_GBIT.get((forum or {}).get("frl_code", 0), 0),
        "dsc": dsc,
        "y420": bool(cta.get("ycbcr420_only_vics")) or "ycbcr420-capability-map" in cta.get("ext_tags", []),
    }


def measure(path: Path, name: str) -> list[dict]:
    """The facts per input of every whole EDID in the file whose model name is `name`; [] when there is none."""
    groups: dict[str, list[dict]] = {}
    for hit in scan(path, None, False)[1]:
        if hit.edid.name == name and hit.edid.checksum_ok and hit.complete:
            f = facts(hit.blob)
            groups.setdefault(f["input"], []).append(f)
    out = []
    for port, found in sorted(groups.items()):
        row: dict = {"input": port}
        for key in ("main", "range", "freesync", "vrr", "hdr", "light", "gamut"):
            row[key] = sorted({f[key] for f in found})
        row["top"] = max(f["top"] for f in found)[2]
        row["bits"] = sorted({f["bits"] for f in found})
        row["tmds"], row["frl"] = max(f["tmds"] for f in found), max(f["frl"] for f in found)
        row["dsc"], row["y420"] = any(f["dsc"] for f in found), any(f["y420"] for f in found)
        out.append(row)
    return out
