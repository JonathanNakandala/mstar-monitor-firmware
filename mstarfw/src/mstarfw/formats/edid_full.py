"""Full EDID decode: base block, CTA-861 and DisplayID extensions, checksums, serial pattern class, standalone files.

Pure functions over bytes; nothing here reads a file or a device. `decode(blob)` takes an EDID of 128 * (1 + extensions)
bytes (a shorter blob is decoded as far as it goes and says so), `read_file(data)` is the strict reader for a standalone
`.bin` EDID. Serial numbers are never put into the decoded dict: `serial_class` says what kind of value a serial is
(none, placeholder, a digit/letter shape) so reports can describe it without carrying it [C: VESA E-EDID 1.4, CTA-861,
DisplayID 1.3; the field meanings below are the standard's, the shape classes are this project's].
"""

from __future__ import annotations

import re

from mstarfw.formats import edid as base
from mstarfw.formats.edid import serial_class  # noqa: F401  (re-exported)

EST1 = ["720x400@70", "720x400@88", "640x480@60", "640x480@67", "640x480@72", "640x480@75", "800x600@56", "800x600@60"]
EST2 = ["800x600@72", "800x600@75", "832x624@75", "1024x768@87i", "1024x768@60", "1024x768@70", "1024x768@75", "1280x1024@75"]
ASPECT = {0: (16, 10), 1: (4, 3), 2: (5, 4), 3: (16, 9)}
VIC = {1: "640x480@60", 2: "720x480@60", 3: "720x480@60", 4: "1280x720@60", 5: "1920x1080i@60", 16: "1920x1080@60", 17: "720x576@50",
       18: "720x576@50", 19: "1280x720@50", 20: "1920x1080i@50", 22: "720x480i@60", 31: "1920x1080@50", 32: "1920x1080@24", 33: "1920x1080@25",
       34: "1920x1080@30", 63: "1920x1080@120", 64: "1920x1080@100", 93: "3840x2160@24", 94: "3840x2160@25", 95: "3840x2160@30",
       96: "3840x2160@50", 97: "3840x2160@60", 98: "4096x2160@24", 99: "4096x2160@25", 100: "4096x2160@30", 101: "4096x2160@50",
       102: "4096x2160@60"}
CTA_EXT = {0: "video-capability", 1: "vendor-video", 2: "vesa-display-device", 3: "vesa-video-timing", 4: "hdmi-video", 5: "colorimetry",
           6: "hdr-static-metadata", 7: "hdr-dynamic-metadata", 13: "video-format-preference", 14: "ycbcr420-video", 15: "ycbcr420-capability-map",
           18: "hdmi-audio", 19: "room-configuration", 20: "speaker-location", 32: "infoframe", 34: "displayid-type-vii",
           35: "displayid-type-viii", 42: "displayid-type-x", 120: "hdmi-forum-block-count", 121: "hdmi-forum-sink-capability"}
COLORIMETRY = ["xvYCC601", "xvYCC709", "sYCC601", "opYCC601", "opRGB", "BT2020cYCC", "BT2020YCC", "BT2020RGB"]
EOTF = ["SDR", "HDR-gamma", "ST2084-PQ", "HLG"]
DID_TAGS = {0x00: "product-id", 0x01: "display-params", 0x02: "colour-characteristics", 0x03: "type-I-timing", 0x04: "type-II-timing",
            0x05: "type-III-timing", 0x06: "type-IV-timing", 0x07: "vesa-timing", 0x08: "cta-timing", 0x09: "range-limits",
            0x0A: "serial-text", 0x0B: "ascii-string", 0x0C: "device-data", 0x0D: "power-sequence", 0x0E: "transfer", 0x0F: "interface",
            0x10: "stereo", 0x11: "type-V-timing", 0x12: "tiled-topology", 0x13: "type-VI-timing", 0x7F: "vendor", 0x81: "cta-data"}
DID2_TAGS = {0x20: "product-id", 0x21: "display-params", 0x22: "type-VII-timing", 0x23: "type-VIII-timing", 0x24: "type-IX-timing",
             0x25: "dynamic-video-timing", 0x26: "interface-features", 0x27: "stereo", 0x28: "tiled-topology", 0x29: "container-id",
             0x2A: "type-X-timing", 0x2B: "adaptive-sync", 0x2C: "ar-vr-headset", 0x2D: "ar-vr-layer", 0x2E: "brightness-range",
             0x7E: "vendor", 0x81: "cta-data"}
INTERFACES = {2: "HDMI-a", 3: "HDMI-b", 4: "MDDI", 5: "DisplayPort"}


class EdidFileError(ValueError):
    """A standalone EDID file that cannot be decoded: truncated, wrong header, wrong length."""


def checksum_ok(block: bytes) -> bool:
    return len(block) == 128 and sum(block) % 256 == 0


def fix_checksum(block: bytes) -> bytes:
    """`block` with its last byte set so the 128 bytes sum to 0 mod 256 (used by tests and by the future editor)."""
    b = bytearray(block[:128])
    b[127] = (-sum(b[:127])) % 256
    return bytes(b)


def _timing(d: bytes) -> dict:
    clock = int.from_bytes(d[0:2], "little") * 10
    ha, hb = d[2] | (d[4] >> 4) << 8, d[3] | (d[4] & 15) << 8
    va, vb = d[5] | (d[7] >> 4) << 8, d[6] | (d[7] & 15) << 8
    total = (ha + hb) * (va + vb)
    return {"pixel_clock_khz": clock, "h": ha, "v": va, "h_blank": hb, "v_blank": vb, "interlaced": bool(d[17] & 0x80),
            "refresh_hz": round(clock * 1000 / total, 2) if total else 0.0, "size_mm": [d[12] | (d[14] >> 4) << 8, d[13] | (d[14] & 15) << 8]}


def _std_timing(b0: int, b1: int) -> str | None:
    if (b0, b1) == (1, 1) or b0 == 0:
        return None
    w, h = ASPECT[b1 >> 6]
    x = (b0 + 31) * 8
    return f"{x}x{x * h // w}@{(b1 & 63) + 60}"


def decode_base(b: bytes) -> dict:
    """The 128-byte base block: validity, identity (no serial value), features, timings, descriptors."""
    e = base.parse(b)
    d = {"header_ok": b[:8] == base.MAGIC, "checksum_ok": checksum_ok(b[:128]), "version": e.version, "manufacturer": e.manufacturer,
         "product": f"{e.product:#06x}", "week": e.week, "year": e.year, "size_cm": [e.width_cm, e.height_cm], "extensions": e.extensions,
         "name": e.name, "serial": serial_class(e.serial, e.serial_text), "dtds": [], "range_limits": None, "descriptors": []}
    d["version_ok"] = b[18] == 1 and b[19] in (0, 1, 2, 3, 4)
    vi = b[20]
    d["digital"] = bool(vi & 0x80)
    if vi & 0x80 and b[19] >= 4:  # EDID 1.4: depth and interface fields; in 1.3 the low bits only say DFP (DVI/HDMI)
        d["bit_depth"] = {0: None, 1: 6, 2: 8, 3: 10, 4: 12, 5: 14, 6: 16}.get(vi >> 4 & 7)
        d["interface"] = INTERFACES.get(vi & 15, f"code {vi & 15}")
    elif vi & 0x80:
        d["interface"] = "v1.3 digital"
    d["established"] = [n for i, n in enumerate(EST1) if b[35] >> (7 - i) & 1] + [n for i, n in enumerate(EST2) if b[36] >> (7 - i) & 1]
    d["standard"] = [t for t in (_std_timing(b[i], b[i + 1]) for i in range(38, 54, 2)) if t]
    for i in range(54, 126, 18):
        x = b[i : i + 18]
        if x[0] or x[1]:
            d["dtds"].append(_timing(x))
        elif x[3] == 0xFD:
            vo, ho = x[4] & 3, x[4] >> 2 & 3  # EDID 1.4 offsets: 2 adds 255 to the maximum, 3 to both
            d["range_limits"] = {"v_hz": [x[5] + (255 if vo == 3 else 0), x[6] + (255 if vo >= 2 else 0)],
                                 "h_khz": [x[7] + (255 if ho == 3 else 0), x[8] + (255 if ho >= 2 else 0)], "max_pixel_clock_mhz": x[9] * 10}
        elif x[3] == 0xFA:
            d["standard"] += [t for t in (_std_timing(x[5 + j], x[6 + j]) for j in range(0, 12, 2)) if t]
        elif x[3] in (0xFC, 0xFF, 0xFE):
            d["descriptors"].append({0xFC: "name", 0xFF: "serial-text", 0xFE: "text"}[x[3]])
        elif x[3] != 0x10:
            d["descriptors"].append(f"{x[3]:#04x}")
    return d


def _cta_blocks(b: bytes) -> dict:
    dtd_at = b[2]
    out = {"revision": b[1], "underscan": bool(b[3] & 0x80), "basic_audio": bool(b[3] & 0x40), "ycbcr444": bool(b[3] & 0x20),
           "ycbcr422": bool(b[3] & 0x10), "native_dtds": b[3] & 15, "vics": [], "native_vics": [], "audio": [], "hdmi": None, "hdmi_forum": None,
           "vendor_ouis": [], "colorimetry": [], "hdr": None, "ext_tags": [], "ycbcr420_only_vics": [], "dtds": []}
    i = 4
    while dtd_at >= 4 and i < min(dtd_at, 127):
        tag, n = b[i] >> 5, b[i] & 31
        p = b[i + 1 : i + 1 + n]
        if i + 1 + n > 127:
            out["truncated_block"] = True
            break
        if tag == 2:
            for v in p:
                short = (v & 0x7F) <= 64
                out["vics"].append(v & 0x7F if short else v)
                if v & 0x80 and short:
                    out["native_vics"].append(v & 0x7F)
        elif tag == 1:
            out["audio"] += [f"{('?', 'LPCM', 'AC-3', 'MPEG1', 'MP3', 'MPEG2', 'AAC', 'DTS', 'ATRAC')[p[j] >> 3 & 15] if p[j] >> 3 & 15 < 9 else 'fmt' + str(p[j] >> 3 & 15)} {(p[j] & 7) + 1}ch"
                             for j in range(0, len(p) - 2, 3)]
        elif tag == 3 and n >= 3:
            oui = f"{p[2]:02X}{p[1]:02X}{p[0]:02X}"
            out["vendor_ouis"].append(oui)
            if oui == "000C03" and n >= 5:
                out["hdmi"] = {"phys_addr": f"{p[3] >> 4}.{p[3] & 15}.{p[4] >> 4}.{p[4] & 15}",
                               "deep_color": [x for x, bit in (("30", 4), ("36", 5), ("48", 6)) if n > 5 and p[5] >> bit & 1],
                               "max_tmds_mhz": p[6] * 5 if n > 6 else None}
            elif oui == "C45DD8" and n >= 7:
                out["hdmi_forum"] = {"version": p[3], "max_tmds_mhz": p[4] * 5, "scdc": bool(p[5] & 0x80), "scramble_le340": bool(p[5] & 8),
                                     "frl_code": p[6] >> 4 if n > 6 else 0}
                if n >= 10:  # HDMI 2.1 VRRmin / VRRmax; 0-0 means no VRR
                    out["hdmi_forum"]["vrr_hz"] = [p[8] & 63, (p[8] & 0xC0) << 2 | p[9]]
            elif oui == "00001A":
                out["freesync_vsdb"] = True
                if n >= 7:  # AMD vendor block: version, capability, minimum and maximum refresh in Hz
                    out["freesync_range_hz"] = [p[5], p[6]]
        elif tag == 7 and n >= 1:
            out["ext_tags"].append(CTA_EXT.get(p[0], f"ext-{p[0]}"))
            if p[0] == 5 and n >= 3:
                out["colorimetry"] = [c for k, c in enumerate(COLORIMETRY) if p[1] >> k & 1]
            elif p[0] == 6 and n >= 3:
                hdr = {"eotf": [e for k, e in enumerate(EOTF) if p[1] >> k & 1], "metadata_types": p[2]}
                if n >= 4:
                    hdr["max_nits"] = round(50 * 2 ** (p[3] / 32))
                if n >= 5:
                    hdr["avg_nits"] = round(50 * 2 ** (p[4] / 32))
                if n >= 6:
                    hdr["min_nits"] = round(hdr["max_nits"] * (p[5] / 255) ** 2 / 100, 4)
                out["hdr"] = hdr
            elif p[0] == 14:
                out["ycbcr420_only_vics"] = [v & 0x7F for v in p[1:]]
        i += 1 + n
    for j in range(dtd_at, 127 - 17, 18) if dtd_at >= 4 else []:
        if b[j] or b[j + 1]:
            out["dtds"].append(_timing(b[j : j + 18]))
    return out


def _displayid(b: bytes) -> dict:
    ver = b[1]
    tags = DID2_TAGS if ver >= 0x20 else DID_TAGS
    out = {"version": f"{ver >> 4}.{ver & 15}", "section_bytes": b[2], "blocks": [], "tiled": None, "types": []}
    i, end = 5, min(5 + b[2], 126)
    while i + 3 <= end:
        tag, rev, n = b[i], b[i + 1], b[i + 2]
        if tag == 0 and rev == 0 and n == 0:
            break
        out["blocks"].append(tags.get(tag, f"tag-{tag:#04x}"))
        p = b[i + 3 : i + 3 + n]
        if tags.get(tag) == "tiled-topology" and len(p) >= 8:
            out["tiled"] = {"tiles": [((p[3] >> 6) << 4 | p[1] >> 4) + 1, ((p[3] >> 4 & 3) << 4 | p[1] & 15) + 1],
                            "tile_px": [(p[4] | p[5] << 8) + 1, (p[6] | p[7] << 8) + 1], "single_enclosure": bool(p[0] & 0x80)}
        i += 3 + n
    out["checksum_ok"] = checksum_ok(b[:128])
    return out


def decode(blob: bytes) -> dict:
    """Decode an EDID (base block plus every extension present in `blob`). Raises ValueError when the base header is wrong."""
    d = decode_base(blob[:128])
    want = 128 * (1 + d["extensions"])
    d.update({"length": len(blob), "expected_length": want, "complete": len(blob) >= want, "ext_blocks": []})
    for k in range(d["extensions"]):
        b = blob[128 * (k + 1) : 128 * (k + 2)]
        if len(b) < 128:
            d["ext_blocks"].append({"index": k + 1, "kind": "missing", "checksum_ok": False})
            continue
        tag = b[0]
        e: dict = {"index": k + 1, "tag": f"{tag:#04x}", "checksum_ok": checksum_ok(b)}
        if tag == 0x02:
            e.update({"kind": "CTA-861", **_cta_blocks(b)})
        elif tag == 0x70:
            e.update({"kind": "DisplayID", **_displayid(b)})
        else:
            e["kind"] = {0x10: "VTB", 0xF0: "extension-map", 0x40: "DI", 0x50: "LS", 0x60: "DPVL"}.get(tag, "unknown")
        d["ext_blocks"].append(e)
    d["all_checksums_ok"] = d["checksum_ok"] and all(x["checksum_ok"] for x in d["ext_blocks"])
    return d


def read_file(data: bytes) -> dict:
    """Strict reader for a standalone EDID `.bin`: a clear EdidFileError for truncated, oversized or non-EDID input."""
    if len(data) < 128:
        raise EdidFileError(f"truncated EDID: {len(data)} bytes, a base block is 128")
    if data[:8] != base.MAGIC:
        raise EdidFileError("not an EDID: the 8-byte header 00 FF FF FF FF FF FF 00 is missing")
    if len(data) % 128:
        raise EdidFileError(f"EDID length {len(data)} is not a multiple of 128")
    n = data[126]
    if len(data) < 128 * (1 + n):
        raise EdidFileError(f"truncated EDID: the base block announces {n} extension block(s) ({128 * (1 + n)} bytes), the file has {len(data)}")
    d = decode(data[: 128 * (1 + n)])
    d["trailing_bytes"] = len(data) - 128 * (1 + n)
    return d


def fingerprint_fields(d: dict) -> str:
    """A string that is equal for two decodes with equal content apart from serial, week/year and checksums (census duplicate grouping)."""
    keep = {k: v for k, v in d.items() if k not in ("serial", "week", "year", "checksum_ok", "all_checksums_ok")}
    keep["ext_blocks"] = [{k: v for k, v in x.items() if k != "checksum_ok"} for x in d["ext_blocks"]]
    return re.sub(r"\s+", "", repr(sorted(keep.items(), key=lambda kv: kv[0])))


def consistency(d: dict) -> list[tuple[str, str, str]]:
    """Findings (severity, code, message) about what the EDID claims: checksums, version, timings against the range limits."""
    out: list[tuple[str, str, str]] = []
    if not d["header_ok"]:
        out.append(("fail", "header", "base block header is not 00 FF FF FF FF FF FF 00"))
    if not d["checksum_ok"]:
        out.append(("fail", "base-checksum", "base block does not sum to 0 mod 256"))
    if not d["version_ok"]:
        out.append(("warn", "version", f"EDID version {d['version']} is not 1.0 to 1.4"))
    for x in d["ext_blocks"]:
        if x["kind"] == "missing":
            out.append(("fail", "ext-missing", f"extension block {x['index']} announced but not present"))
        elif not x["checksum_ok"]:
            out.append(("fail", "ext-checksum", f"extension block {x['index']} ({x['kind']}) does not sum to 0 mod 256"))
        elif x["kind"] == "unknown":
            out.append(("info", "ext-unknown", f"extension block {x['index']} has tag {x['tag']}, not decoded"))
    rl = d["range_limits"]
    if rl and (rl["h_khz"][0] > rl["h_khz"][1] or rl["v_hz"][0] > rl["v_hz"][1] or (rl["h_khz"][0] == rl["h_khz"][1] and rl["h_khz"][0] > 0)):
        out.append(("warn", "range-degenerate", f"range limits {rl['v_hz']} Hz / {rl['h_khz']} kHz: minimum equals or exceeds maximum"))
    for t in d["dtds"] + [t for x in d["ext_blocks"] for t in x.get("dtds", [])]:
        if not rl or t["interlaced"]:
            continue
        htot = t["h"] + t["h_blank"]
        hk = t["pixel_clock_khz"] / htot if htot else 0
        mode = f"{t['h']}x{t['v']}@{t['refresh_hz']}"
        if not rl["v_hz"][0] <= t["refresh_hz"] <= rl["v_hz"][1]:
            out.append(("warn", "refresh-outside-range", f"timing {mode} is outside the vertical range limits {rl['v_hz']} Hz"))
        if rl["h_khz"][1] and not rl["h_khz"][0] <= hk <= rl["h_khz"][1]:
            out.append(("warn", "hfreq-outside-range", f"timing {mode} has {hk:.1f} kHz line rate, outside {rl['h_khz']} kHz"))
        if rl["max_pixel_clock_mhz"] and t["pixel_clock_khz"] / 1000 > rl["max_pixel_clock_mhz"]:
            out.append(("warn", "clock-over-max", f"timing {mode} pixel clock {t['pixel_clock_khz'] / 1000:.2f} MHz exceeds the {rl['max_pixel_clock_mhz']} MHz limit"))
    return out
