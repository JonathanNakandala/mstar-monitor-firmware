"""Report builder for a decoded EDID (`formats/edid_full.decode`), shared by `edid read` and `edid dump`. No serial value is shown."""

from __future__ import annotations

from mstarfw.formats.edid_full import consistency
from mstarfw.report import Report, Table


def fill(rep: Report, d: dict) -> None:
    """Add the decode to `rep`: findings, an identity table, timings, extensions; machine payload in `rep.data['edid']`."""
    for sev, code, msg in consistency(d):
        rep.add(sev, code, msg, "[C]")
    s = d["serial"]
    rows = [["manufacturer / product", f"{d['manufacturer']} {d['product']}"], ["week / year", f"{d['week']} / {d['year']}"],
            ["version", d["version"]], ["model name", d["name"] or "-"], ["size cm", f"{d['size_cm'][0]} x {d['size_cm'][1]}"],
            ["input", ("digital " + str(d.get("bit_depth") or "?") + " bit " + d.get("interface", "")) if d["digital"] else "analog"],
            ["serial", f"{s['class']} (shape {s['shape'] or '-'}, value not shown)"], ["extensions", d["extensions"]],
            ["checksums", "all ok" if d["all_checksums_ok"] else "FAILED"]]
    if d["range_limits"]:
        r = d["range_limits"]
        rows.append(["range limits", f"{r['v_hz'][0]}-{r['v_hz'][1]} Hz, {r['h_khz'][0]}-{r['h_khz'][1]} kHz, max clock {r['max_pixel_clock_mhz']} MHz"])
    rep.section("Base block").tables.append(Table(["field", "value"], rows))
    trows = [["base DTD", f"{t['h']}x{t['v']}{'i' if t['interlaced'] else ''}@{t['refresh_hz']}", t["pixel_clock_khz"]] for t in d["dtds"]]
    trows += [["established", m, ""] for m in d["established"]] + [["standard", m, ""] for m in d["standard"]]
    for x in d["ext_blocks"]:
        trows += [[f"ext {x['index']} DTD", f"{t['h']}x{t['v']}@{t['refresh_hz']}", t["pixel_clock_khz"]] for t in x.get("dtds", [])]
    rep.section("Timings").tables.append(Table(["kind", "mode", "pixel clock kHz"], trows))
    erows = []
    for x in d["ext_blocks"]:
        if x["kind"] == "CTA-861":
            hd = x["hdr"]
            detail = [f"VICs {','.join(map(str, x['vics']))}" if x["vics"] else "", f"audio {', '.join(x['audio'])}" if x["audio"] else "",
                      f"HDMI {x['hdmi']}" if x["hdmi"] else "", f"HDMI Forum {x['hdmi_forum']}" if x["hdmi_forum"] else "",
                      f"colorimetry {','.join(x['colorimetry'])}" if x["colorimetry"] else "",
                      f"HDR {','.join(hd['eotf'])} max {hd.get('max_nits')} nits" if hd else "", ("AMD VSDB" + (" {}-{} Hz".format(*x["freesync_range_hz"]) if x.get("freesync_range_hz") else "")) if x.get("freesync_vsdb") else ""]
            erows.append([x["index"], "CTA-861 rev " + str(x["revision"]), "; ".join(p for p in detail if p)])
        elif x["kind"] == "DisplayID":
            erows.append([x["index"], f"DisplayID {x['version']}", ", ".join(x["blocks"]) + (f"; tiled {x['tiled']}" if x["tiled"] else "")])
        else:
            erows.append([x["index"], x["kind"], ""])
    if erows:
        rep.section("Extension blocks").tables.append(Table(["#", "kind", "contents"], erows))
    rep.data["edid"] = d
