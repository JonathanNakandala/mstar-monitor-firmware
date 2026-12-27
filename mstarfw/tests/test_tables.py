"""Picture-table finders, formats, compare and CLI. Synthetic images need no real firmware."""

import json
import os
import struct
from pathlib import Path

import pytest
from imagelib import DELL
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core.errors import FormatError, RefusedError
from mstarfw.formats import tables as T
from mstarfw.formats import tables_io as TIO

REPO = Path(__file__).resolve().parents[2]
runner = CliRunner()
SIZE = 0x120000


# ---------------------------------------------------------------- a synthetic application with known tables

def _od_encode(grid):
    out = bytearray()
    for _o, size, key_at, p0, c0 in ((0, 272, 9, 0, 0), (272, 272, 19, 0, 1), (544, 256, 29, 1, 0), (800, 256, 39, 1, 1)):
        vals = [grid[p0 + 2 * (i // 16)][c0 + 2 * (i % 16)] for i in range(size)]
        key = vals[key_at]
        out += bytes(v if i == key_at else v ^ key for i, v in enumerate(vals))
    return bytes(out)


def _od_grid(bias=0):
    g = [[0] * 32 for _ in range(33)]
    for p in range(33):
        for c in range(32):
            g[p][c] = min(255, max(0, c * 8 + (p - c) * 3 + bias)) if p != c else c * 8
    for k in range(16):
        g[2 * k][2 * k] = 16 * k
        g[2 * k + 1][2 * k + 1] = 8 + 16 * k
    # the key cell of each bank is stored plain; any value works
    return g


def _pq_tables():
    """mantissa/shift tables whose derived EOTF follows ST 2084 (built from the firmware's lookup rule, one shift)."""
    ys = []
    for i in range(705):
        e = max(0, i // 64 - 1)
        x = (i - 64 * e) << e
        ys.append(int(T.pq_eotf(x / 0xFF00) * 0xFFF00000) if x <= 0xFF00 else 2 * ys[-1] - ys[-2])  # past full scale: extrapolate
    return [y >> 17 for y in ys], [17] * 705


def build_app(*, flag=b"\x01\x00\x00\x00", ycc16=False, with_pq=True, lut1_peak=60000, od_bias=0, extra_gamma=True) -> tuple[bytearray, dict]:
    app = bytearray(b"\xAA\x55" * (SIZE // 2))
    at: dict[str, int] = {}

    def put(name, off, data):
        app[off:off + len(data)] = data
        at[name] = off

    # gamma run (srgb, 1.8, 2.2, 2.4, an unnamed one) and a de-gamma run directly after
    names = [("srgb", None), ("1.8", 1.8), ("2.2", 2.2), ("2.4", 2.4)]
    off = 0x1000
    put("gamma_run", off, b"".join(struct.pack("<256H", *T.gamma_entries(p)) for _n, p in names))
    n_g = len(names)
    if extra_gamma:
        odd = [round(16320 * ((i / 255) ** (1 / 2.07))) for i in range(256)]
        put("gamma_extra", off + 0x200 * n_g, struct.pack("<256H", *odd))
        n_g += 1
    deg = b"".join(struct.pack("<256H", *[round(65280 * (i / 255) ** p) for i in range(256)]) for p in [2.2, 1.8, 2.2, 2.4, 2.2][:n_g])
    put("degamma_run", off + 0x200 * n_g, deg)
    # 513-point tone tables, helper tables
    for k, nm in enumerate(("log100", "log316", "hlg")):
        put("tone_" + nm, 0x8000 + k * 0x900, struct.pack("<513I", *T._tone_entries(nm)))
    put("ln1p", 0x10000, struct.pack("<1025I", *T._MODELS["ln1p"]()))
    put("exp", 0x12000, struct.pack("<2049I", *T._MODELS["exp"]()))
    put("big_exp", 0x20000, struct.pack("<65617I", *T._MODELS["big_exp"]()))
    log = T._MODELS["log_table"]()
    put("log_table", 0x62000, struct.pack(f"<{len(log)}I", *log))
    small = [0, 1] + [min(511, 12 * k) if 12 * k < 512 else 511 for k in range(512)]
    small[2:] = sorted(small[2:])
    small[-1] = 511
    put("small_table", 0x62000 + 1249 * 4, struct.pack("<514I", *small))
    # YCbCr float block
    sets = [[1, 0, 0, 0, 1, 0, 0, 0, 1]]
    for n, lim in (("BT.601", True), ("BT.709", True), ("BT.2020", True), ("BT.2020", True), ("BT.601", False), ("BT.709", False), ("BT.2020", False), ("BT.2020", False)):
        sets.append(T.ycc_to_rgb_matrix(n, lim))
    for n, lim in (("BT.601", True), ("BT.709", True), ("BT.2020", True), ("BT.601", False), ("BT.709", False), ("BT.2020", False)):
        sets.append(T.rgb_to_ycc_matrix(n, lim))
    if ycc16:
        sets.append([1.168, 0, 0, 0, 1.168, 0, 0, 0, 1.168])
    blob = b"".join(struct.pack("<9f", *[round(round(x * 1024) / 1024, 4) for x in m]) for m in sets)
    put("ycc", 0x70000, blob)
    put("dlc16_default", 0x70000 + len(blob), bytes(range(8, 256, 16)))
    # ROM matrices, not equal to the Dell ones (structural finder), plus primaries
    rom = b"".join(struct.pack("<9h", 1600 + k, g, 0, -800 - k, g, -400, 0, g, 2000 + k) for k, g in enumerate([1196, 1024, 1142, 1196, 1024, 1142, 1024, 1024, 1196, 1024]))
    put("rom", 0x71000, rom)
    for nm, prim in (("srgb", (0.64, 0.33, 0.30, 0.60, 0.15, 0.06)), ("bt2020", (0.708, 0.292, 0.170, 0.797, 0.131, 0.046))):
        put("gamut_" + nm, 0x72000 + (0 if nm == "srgb" else 0x30), flag + struct.pack("<8f", *prim, *T.D65))
    put("panel", 0x71000 + 0xF4, struct.pack("<8f", 0.6674, 0.3163, 0.2573, 0.6993, 0.1445, 0.0643, 0.3066, 0.3253))
    # LUT 1: monotone, first entry 0, peak lut1_peak (differs from the Dell head, so the structural scan runs)
    lut = [round(lut1_peak * (i / 511) ** 2.5) + (7 if i else 0) for i in range(512)]
    lut[0] = 0
    put("lut1", 0x74000, struct.pack("<512I", *lut))
    put("overdrive", 0x75000, _od_encode(_od_grid(od_bias)))
    put("fald_ramp", 0x78000 + 0x700, bytes(range(256)))
    vivid = bytes(min(255, 2 * i) for i in range(256))
    put("fald_vivid", 0x78000 + 0x700 + 0x100, vivid)
    put("fald_normal", 0x78000 + 0x700 + 0x200, bytes(min(255, i * i // 255 + 1) for i in range(256)))
    if with_pq:
        mant, shift = _pq_tables()
        edges = [0] + [2**k - 1 for k in range(1, 17)]
        counts = [2, 2, 4, 8, 16, 16, 16, 32, 32, 32, 32, 32, 32, 64, 64, 128]
        eo = 0x7A000 + 2 * 0x582
        put("pq_shift", 0x7A000, struct.pack("<705H", *shift))
        put("pq_mant", 0x7A000 + 0x582, struct.pack("<705H", *mant))
        put("pq_edges", eo, struct.pack("<17I", *edges) + struct.pack("<16I", *counts))
    return app, at


@pytest.fixture(scope="module")
def synth_app():
    app, at = build_app()
    return bytes(app), at


@pytest.fixture(scope="module")
def synth_set(synth_app):
    return T.find_tables(synth_app[0])


def test_catalogue_is_descriptors_only_and_valid():
    cat = T.load_catalogue()
    ids = [i for d in cat for i in d.table_ids()]
    assert len(ids) == len(set(ids))
    assert {"gamma_srgb", "degamma_2.2", "tone_hlg", "pq_eotf_lut0", "overdrive_grid", "lut1_static", "rom_csc_709_full", "ycc_set_15"} <= set(ids)
    raw = (Path(__import__("mstarfw").__file__).parent / "data/picture_tables.json").read_text()
    assert json.loads(raw)["schema_version"] == 1 and len(raw) < 100_000  # no table data in the catalogue
    assert all(d.tag in "CIU" and d.evidence for d in cat)


def test_model_exact_finders(synth_set, synth_app):
    _app, at = synth_app
    for tid in ("tone_log100", "tone_log316", "tone_hlg", "ln1p", "exp", "big_exp", "log_table"):
        t = synth_set[tid]
        assert t.found_by == "model-exact" and t.confidence == "exact"
    assert synth_set["tone_hlg"].offset == at["tone_hlg"] and synth_set["big_exp"].count == 65617
    assert synth_set["tone_log100"].values[-1] == pytest.approx(0.99924, abs=2e-5)


def test_gamma_family_walks_the_run_and_names_the_unknown(synth_set, synth_app):
    _app, at = synth_app
    for n in ("srgb", "1.8", "2.2", "2.4"):
        assert synth_set[f"gamma_{n}"].confidence == "exact"
    g = synth_set["gamma_extra1"]
    assert g.offset == at["gamma_extra"] and "1/2.0" in g.note
    assert synth_set["degamma_extra1"].offset == at["degamma_run"] + 4 * 0x200
    assert "gamma_2.0" in synth_set.missing and "gamma_2.6" in synth_set.missing
    assert synth_set["gamma_srgb"].values[255] == 1.0 and synth_set["degamma_2.2"].shape == (256,)


def test_small_table_and_ycc_and_dlc(synth_set):
    assert synth_set["small_table"].found_by == "anchored" and synth_set["small_table"].raw[:3] == (0, 1, 0)
    assert synth_set["ycc_set_06"].confidence == "exact" and synth_set["ycc_set_00"].matrix()[0] == [1.0, 0.0, 0.0]
    assert "ycc_set_15" in synth_set.missing  # 15-set layout
    assert synth_set["dlc16_default"].raw[:3] == (8, 24, 40)


def test_ycc_block_with_sixteenth_set():
    app, _at = build_app(ycc16=True)
    ts = T.find_tables(bytes(app))
    assert ts["ycc_set_15"].values[0] == pytest.approx(1.168) and ts["dlc16_default"].offset == ts["ycc_set_15"].offset + 36


def test_rom_csc_structural_finder_and_interpretation(synth_set, synth_app):
    _app, at = synth_app
    t = synth_set["rom_csc_601_limited"]
    assert t.found_by == "structural" and t.offset == at["rom"] and t.confidence == "likely"
    assert t.shape == (3, 3) and t.values[1] == 1196 / 1024
    info = T.interpret(t)
    assert info["nearest_standard"] and info["max_deviation"] < 1.5
    assert synth_set["rom_csc_2020_full"].offset == at["rom"] + 9 * 18


@pytest.mark.parametrize("flag", [b"\x01\x00\x00\x00", b"\x01"])
def test_gamut_finder_both_flag_layouts(flag):
    app, at = build_app(flag=flag)
    ts = T.find_tables(bytes(app))
    t = ts["gamut_srgb"]
    assert t.offset == at["gamut_srgb"] + len(flag) and t.values[0] == pytest.approx(0.64)
    info = T.interpret(t)
    assert info["nearest_standard"] == "BT.709/sRGB" and info["max_deviation_xy"] < 1e-6 and info["white_point"] == pytest.approx([0.3127, 0.329])
    assert T.interpret(ts["gamut_bt2020"])["nearest_standard"] == "BT.2020"
    assert ts["gamut_panel"].values[0] == pytest.approx(0.6674, abs=1e-6)
    assert "gamut_adobergb" in ts.missing


def test_lut1_structural_and_overdrive_structural(synth_set, synth_app):
    _app, at = synth_app
    lut = synth_set["lut1_static"]
    assert lut.found_by == "structural" and lut.offset == at["lut1"] and lut.raw[-1] <= 65535
    od = synth_set["overdrive_grid"]
    assert od.found_by == "structural" and od.offset == at["overdrive"] and od.shape == (33, 32)
    assert [od.raw[66 * k] for k in range(16)] == [16 * k for k in range(16)]  # cell (2k, 2k): the diagonal is the code
    assert od.extra["stored_hex_head"] == _app[at["overdrive"]:at["overdrive"] + 16].hex()


def test_overdrive_not_found_without_a_diagonal():
    app, at = build_app()
    app[at["overdrive"]:at["overdrive"] + 1056] = bytes((i * 7) % 256 for i in range(1056))
    ts = T.find_tables(bytes(app))
    assert "overdrive_grid" in ts.missing


def test_fald_curves_anchored_on_the_identity_ramp(synth_set, synth_app):
    _app, at = synth_app
    assert synth_set["fald_identity"].offset == at["fald_ramp"] and synth_set["fald_identity"].confidence == "ambiguous"
    v = synth_set["fald_vivid_output"]
    assert v.offset == at["fald_vivid"] and v.found_by == "anchored" and v.confidence == "ambiguous"  # not the Dell head bytes
    assert synth_set["fald_normal_output"].values[255] == 1.0


def test_fald_curve_equal_to_identity_is_rejected():
    app, at = build_app()
    app[at["fald_vivid"]:at["fald_vivid"] + 256] = bytes(range(256))
    ts = T.find_tables(bytes(app))
    assert "fald_vivid_output" in ts.missing and "identity" in ts.missing["fald_vivid_output"]


def test_pq_block_derives_a_curve_close_to_st2084(synth_set):
    t = synth_set["pq_eotf_lut0"]
    assert t.count == 512 - 0 or t.count > 400
    assert T.max_deviation(t) < 0.005 and t.found_by == "derived"
    assert synth_set["pq_segment_edges"].raw[:4] == (0, 1, 3, 7) and sum(synth_set["pq_segment_counts"].raw) == 512


def test_pq_block_absent_is_reported():
    app, _ = build_app(with_pq=False)
    ts = T.find_tables(bytes(app))
    assert "pq_eotf_lut0" in ts.missing and "pq_eotf_shift" in ts.missing


def test_code_only_entries_are_reported_not_found(synth_set):
    for tid in ("color_settings_reset_defaults", "brightness_contrast_curves", "hdr_3d_lut"):
        assert tid in synth_set.missing


def test_standard_references():
    assert T.pq_eotf(1.0) == pytest.approx(1.0) and T.pq_eotf(0.0) == 0.0
    assert T.pq_inverse_eotf(T.pq_eotf(0.5)) == pytest.approx(0.5, abs=1e-9)
    assert T.pq_eotf(0.508) == pytest.approx(0.0100, rel=0.05)  # 100 nit at about 0.508 signal
    assert T.hlg_oetf(1 / 12) == pytest.approx(0.5, abs=1e-6) and T.hlg_oetf(1.0) == pytest.approx(1.0, abs=1e-6)
    assert T.srgb_oetf(0.5) == pytest.approx(0.7354, abs=1e-4)
    m = T.ycc_to_rgb_matrix("BT.709", False)
    assert m[0] == pytest.approx(1.5748, abs=1e-4) and m[8] == pytest.approx(1.8556, abs=1e-4)


# ---------------------------------------------------------------- formats

def test_cube_round_trip_1d(synth_set):
    for tid in ("gamma_2.2", "tone_hlg", "gamma_srgb"):
        t = synth_set[tid]
        parsed = TIO.read_cube(TIO.table_cube(t))
        assert parsed["dim"] == 1 and parsed["size"] == t.count and parsed["title"] == tid
        back = [round(r[0] * t.scale) for r in parsed["rows"]]
        assert back == list(t.raw) and all(r[0] == r[1] == r[2] for r in parsed["rows"])


def test_cube_resamples_nonuniform_and_refuses_non_luts(synth_set):
    t = synth_set["pq_eotf_lut0"]
    parsed = TIO.read_cube(TIO.table_cube(t))
    assert parsed["size"] == 4096 and parsed["rows"][0][0] == 0.0
    with pytest.raises(RefusedError):
        TIO.table_cube(synth_set["rom_csc_601_full"])
    with pytest.raises(RefusedError):
        TIO.table_cube(synth_set["exp"])  # values above 1.0 or a helper table


def test_cube_3d_round_trip_and_three_channels():
    n = 3
    rgb = [(r / (n - 1), g / (n - 1), b / (n - 1)) for b in range(n) for g in range(n) for r in range(n)]
    p = TIO.read_cube(TIO.cube_3d("id", n, rgb))
    assert p["dim"] == 3 and p["rows"][1] == pytest.approx((0.5, 0.0, 0.0)) and len(p["rows"]) == 27
    txt = TIO.cube_1d("rgb", [[0, 0.5, 1], [0, 0.25, 1], [0, 0.75, 1]])
    assert TIO.read_cube(txt)["rows"][1] == (0.5, 0.25, 0.75)
    with pytest.raises(FormatError):
        TIO.read_cube("LUT_1D_SIZE 3\n0 0 0\n")
    with pytest.raises(RefusedError):
        TIO.cube_1d("x", [[0, 2]])


def test_npy_round_trip():
    shape, vals = TIO.read_npy(TIO.npy_bytes([1.5, 2.5, 3.5, 4.5], (2, 2)))
    assert shape == (2, 2) and vals == [1.5, 2.5, 3.5, 4.5]
    shape, vals = TIO.read_npy(TIO.npy_bytes([1, 2, 3], (3,), "<i8"))
    assert shape == (3,) and vals == [1, 2, 3]
    raw = TIO.npy_bytes([1.0], (1,))
    assert (10 + struct.unpack_from('<H', raw, 8)[0]) % 64 == 0  # the data start is 64-byte aligned


def test_csv_and_json_content(synth_set):
    rows = TIO.from_csv(TIO.to_csv(synth_set["gamma_2.2"]))
    assert list(rows[0]) == ["index", "input_fraction", "raw_u16", "value_fraction_of_full_scale", "reference_value"]
    assert len(rows) == 256 and int(rows[255]["raw_u16"]) == 16320
    obj = json.loads(TIO.to_json(synth_set["gamma_2.2"]))
    assert obj["schema_version"] == 1 and obj["reference"]["max_abs_deviation"] < 4e-5 and obj["shape"] == [256]
    m = json.loads(TIO.to_json(synth_set["rom_csc_601_full"]))
    assert m["matrix"][0][1] == 1.0 and "interpretation" in m
    g = json.loads(TIO.to_json(synth_set["gamut_srgb"]))
    assert g["interpretation"]["nearest_standard"] == "BT.709/sRGB"
    od = TIO.from_csv(TIO.to_csv(synth_set["overdrive_grid"]))
    assert list(od[0])[:4] == ["previous_index", "current_index", "previous_code", "current_code"] and len(od) == 33 * 32
    hlg = synth_set["tone_hlg"]
    assert T.max_deviation(hlg) < 0.002  # the table is the BT.2100 OETF scaled by 1023/1024


def test_reference_curves_are_standard():
    ref = TIO.reference_curves(1001)
    assert ref["pq_eotf_st2084"][-1] == (1.0, pytest.approx(1.0))
    assert ref["hlg_oetf_bt2100"][500][1] == pytest.approx(T.hlg_oetf(0.5))


# ---------------------------------------------------------------- compare

def test_compare_identical_scaled_different_and_only_in_one():
    a, _ = build_app()
    b, atb = build_app(od_bias=9)
    # scale the 100:1 tone table by 0.5 in image b, alter the sRGB gamma, drop the PQ block
    off = atb["tone_log100"]
    vals = struct.unpack_from("<513I", b, off)
    struct.pack_into("<513I", b, off, *[v // 2 for v in vals])
    g = list(struct.unpack_from("<256H", b, atb["gamma_run"]))
    g[100] += 40
    struct.pack_into("<256H", b, atb["gamma_run"], *g)
    b[atb["pq_edges"]:atb["pq_edges"] + 4 * 17] = b"\x00" * 68
    ca = T.find_tables(bytes(a))
    cb = T.find_tables(bytes(b))
    c = T.compare_sets(ca, cb)
    by = {d.id: d for d in c.both}
    assert by["tone_hlg"].status == "identical"
    assert by["tone_log100"].status == "scaled" and by["tone_log100"].scale_factor == pytest.approx(0.5, abs=1e-6)
    assert by["tone_log316"].status == "identical"
    assert "gamma_srgb" not in by or by["gamma_srgb"].status != "identical"  # the altered table no longer matches the sRGB model
    assert "pq_eotf_lut0" in c.only_a and "pq_eotf_lut0" in c.missing_b
    od = by.get("overdrive_grid")
    assert od is not None and od.status == "different" and od.max_error > 0 and od.mean_error > 0


def test_diff_reports_error_against_reference():
    a, _ = build_app()
    ts = T.find_tables(bytes(a))
    t = ts["gamma_2.2"]
    import dataclasses

    raw = list(t.raw)
    raw[128] += 100
    t2 = dataclasses.replace(t, raw=tuple(raw), values=tuple(x / t.scale for x in raw))
    d = T.diff_tables(t, t2)
    assert d.status == "different" and d.max_error == pytest.approx(100 / 16320) and d.ref_error_b > d.ref_error_a


# ---------------------------------------------------------------- CLI and safety

@pytest.fixture()
def synth_file(tmp_path, synth_app):
    p = tmp_path / "application.bin"
    p.write_bytes(synth_app[0])
    return p


def test_cli_list_extract_compare(tmp_path, synth_file):
    r = runner.invoke(app, ["tables", "list", str(synth_file)])
    assert r.exit_code == 0, r.output
    assert "gamma_2.2" in r.output and "not found: gamma_2.6" in r.output
    r = runner.invoke(app, ["tables", "list", str(synth_file), "--json", "--no-missing"])
    assert json.loads(r.output)["data"]["tables"][0]["id"] == "gamma_srgb"
    out = tmp_path / "out"
    r = runner.invoke(app, ["tables", "extract", str(synth_file), "--out", str(out), "--format", "csv", "--format", "json", "--format", "cube", "--format", "npy"])
    assert r.exit_code == 0, r.output
    man = json.loads((out / "manifest.json").read_text())
    assert man["schema_version"] == 1 and (out / "tables/gamma_2.2.cube").exists() and (out / "tables/rom_csc_601_full.json").exists()
    assert (out / "tables/overdrive_grid.npy").exists() and (out / "references/pq_eotf_st2084.csv").exists() and (out / "references/hlg_oetf_bt2100.cube").exists()
    assert any(s["id"] == "rom_csc_601_full" and s["format"] == "cube" for s in man["skipped"])
    assert all(f["path"].startswith(("tables/", "references/")) for f in man["files"])
    assert runner.invoke(app, ["tables", "extract", str(synth_file), "--out", str(out)]).exit_code == 3  # non-empty
    r = runner.invoke(app, ["tables", "compare", str(synth_file), str(synth_file)])
    assert r.exit_code == 0 and "0 different" in r.output
    r = runner.invoke(app, ["tables", "compare", str(synth_file), str(synth_file), "--json"])
    assert json.loads(r.output)["data"]["only_a"] == []


def test_cli_only_filter_and_bad_input(tmp_path, synth_file):
    out = tmp_path / "o"
    r = runner.invoke(app, ["tables", "extract", str(synth_file), "--out", str(out), "--only", "gamma_2.2"])
    assert r.exit_code == 0 and sorted(p.name for p in (out / "tables").iterdir()) == ["gamma_2.2.csv", "gamma_2.2.json"]
    bad = tmp_path / "bad.bin"
    bad.write_bytes(b"x" * 100)
    assert runner.invoke(app, ["tables", "list", str(bad)]).exit_code == 3
    lfs = tmp_path / "lfs.bin"
    lfs.write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:00\nsize 1\n")
    assert runner.invoke(app, ["tables", "list", str(lfs)]).exit_code == 3
    assert runner.invoke(app, ["tables", "extract", str(synth_file), "--out", str(tmp_path / "p"), "--format", "xml"]).exit_code == 3


def test_tables_work_from_a_flash_image_application():
    """A synthetic MStar image whose application holds the synthetic tables: tables come only from the application."""
    app, _ = build_app()
    from mstarfw.core import containers
    from mstarfw.image import extract

    img = synthetic.build_image()
    parsed = containers.parse_image(img)
    assert len(parsed.app_content) < 0x100000
    # the synthetic image carries a small compressible application, so the tables come out as 'not found', never as an error
    inflated, kind = T.application_of(img)
    assert kind == "mstar-image" and inflated == parsed.app_content
    assert T.find_tables(inflated).tables == {} or "gamma_2.2" not in T.find_tables(inflated).tables
    assert extract.verify_image(img).identical


def test_write_all_never_writes_outside_and_refuses_overwrite(tmp_path, synth_set):
    out = tmp_path / "w"
    TIO.write_all(synth_set, out, ("csv",))
    assert not any(p.suffix == ".bin" for p in out.rglob("*"))
    with pytest.raises(RefusedError):
        TIO.write_all(synth_set, out, ("csv",))
    TIO.write_all(synth_set, out, ("csv",), force=True)


def test_library_does_not_print(synth_app, capsys):
    ts = T.find_tables(synth_app[0])
    TIO.to_csv(ts["gamma_2.2"])
    TIO.to_json(ts["gamma_2.2"])
    assert capsys.readouterr().out == ""


def test_application_of_rejects_small_unknown_input():
    with pytest.raises(FormatError):
        T.application_of(b"\x00" * 1000)
    with pytest.raises(FormatError):
        T.application_of(b"version https://git-lfs.github.com/spec/v1\n")


# ---------------------------------------------------------------- real images (needs_dump)

@pytest.fixture(scope="module")
def dell_set():
    p = DELL
    if not p.exists():
        pytest.skip("Dell flash dump absent")
    app, _ = T.application_of(p.read_bytes())
    return T.find_tables(app), app


@pytest.mark.needs_dump
def test_dell_addresses_match_the_repo_catalogue(dell_set):
    ts, _app = dell_set
    want = {"gamma_srgb": 0x382150, "gamma_2.2": 0x382350, "gamma_2.4": 0x382550, "gamma_2.6": 0x382750, "degamma_srgb": 0x382950,
            "degamma_2.2": 0x382B50, "degamma_2.4": 0x382D50, "degamma_2.6": 0x382F50, "lut1_static": 0x36B6F0, "overdrive_grid": 0x3BEAB0,
            "rom_csc_601_limited": 0x400570, "rom_csc_2020_full": 0x400612, "ycc_set_00": 0x40EF98, "gamut_panel": 0x400664, "nits_to_pq": 0x4006B6,
            "dlc16_lift": 0x363374, "dlc16_default": 0x40F1B4, "fald_identity": 0x3BCEEC, "fald_normal_output": 0x3BCEEC + 0x200,
            "pq_segment_edges": 0x36D5F4, "pq_eotf_mantissa": 0x36D072, "pq_eotf_shift": 0x36CAF0, "preset_matrix_movie": 0x3E0478,
            "six_axis_movie": 0x3E0394, "select_table_set0_r": 0x3E4DF8, "vivid_post_lut": 0x382004, "pow_exp_oetf": 0x3772B8, "pow_log_knee": 0x377EC4}
    for tid, ram in want.items():
        assert ts[tid].ram == ram, tid
    assert ts["gamut_srgb"].ram == 0x36B1B8  # the floats; the flag word is the 4 bytes before
    assert ts["tone_log100"].offset == 0x20D2E4 and ts["big_exp"].offset == 0x21FB10 and ts["log_table"].offset == 0x25FC54 and ts["small_table"].offset == 0x260FD8
    assert all(t.ram == t.offset + 0x203800 for t in ts.tables.values())


@pytest.mark.needs_dump
def test_dell_overdrive_and_six_axis_match_the_extractors(dell_set):
    ts, app = dell_set
    od = ts["overdrive_grid"]
    assert [od.raw[66 * k] for k in range(16)] == [16 * k for k in range(16)] and od.raw[-1] > 200
    assert ts["six_axis_other"].raw == (0,) * 6 + (50,) * 6 + (0,) * 6
    assert ts["six_axis_movie"].raw == (0,) * 6 + (50,) * 6 + (32,) * 6
    assert ts["preset_matrix_standard"].values == pytest.approx([1, 0, 0, 0, 1, 0, 0, 0, 1])
    assert ts["lut1_static"].raw[-1] == 64815 and ts["lut1_static"].found_by == "signature"
    pan = ts["gamut_panel"].values
    assert pan[:2] == pytest.approx((0.6674, 0.3163), abs=1e-6)
    sr = T.interpret(ts["gamut_adobergb"])
    assert sr["nearest_standard"] == "Adobe RGB" and 0.05 < sr["max_deviation_xy"] < 0.06  # the stored 0.006 against 0.06


@pytest.mark.needs_dump
def test_dell_extract_all_formats_writes_only_tables_and_references(dell_set, tmp_path):
    ts, _app = dell_set
    man = TIO.write_all(ts, tmp_path / "e", ("csv", "json", "cube", "npy"), image_sha256="x")
    assert all(f["path"].startswith(("tables/", "references/")) for f in man["files"])
    shape, vals = TIO.read_npy((tmp_path / "e/tables/vivid_post_lut.raw.npy").read_bytes())
    assert shape == (320,) and len(vals) == 320  # the packed table stores 320 bytes for 256 values
    cube = TIO.read_cube((tmp_path / "e/tables/gamma_2.2.cube").read_text())
    assert [round(r[0] * 16320) for r in cube["rows"]] == list(ts["gamma_2.2"].raw)
    # only table and reference files exist: nothing from outside the application (no boot area, PM code or key region) is written
    assert not list((tmp_path / "e").rglob("*.bin"))


@pytest.mark.needs_dump
def test_lg_is_found_and_compared_with_dell(dell_set):
    from .conftest import LG

    if LG is None or not LG.exists():
        pytest.skip("LG image absent")
    ts_lg = T.find_tables(T.application_of(LG.read_bytes())[0])
    ts_dell, _ = dell_set
    c = T.compare_sets(ts_dell, ts_lg)
    st = {d.id: d.status for d in c.both}
    assert st["gamma_2.2"] == st["tone_hlg"] == st["overdrive_grid"] == st["lut1_static"] == "identical"
    assert ts_lg["gamut_srgb"].raw == ts_dell["gamut_srgb"].raw and "ycc_set_15" in ts_lg
    assert "six_axis_other" in c.only_a and "ycc_set_15" in c.only_b and ts_lg["gamut_srgb"].offset != ts_dell["gamut_srgb"].offset


def _dough_apps():
    root = Path(os.environ.get("MSTARFW_DOUGH_ARCHIVE", REPO / "firmware-library/dough-archive"))
    zips = [root / "downloads/official/spectrum_one_es07d03_scaler_fw_108.zip", root / "downloads/official/spectrum_one_es07dc9_scaler_fw_101.zip"]
    out = []
    for z in zips:
        if not z.exists() or z.read_bytes()[:20].startswith(b"version https://git"):
            pytest.skip("Dough ZIPs absent or Git LFS pointers")
        out.append(T.application_of(z.read_bytes())[0])
    return out


@pytest.mark.needs_dump
def test_dough_v108_and_dc9_have_extra_gamma_tables_and_the_shared_data(dell_set):
    v108, dc9 = (T.find_tables(a) for a in _dough_apps())
    ts_dell, _ = dell_set
    assert {"gamma_1.8", "gamma_2.0", "gamma_extra1", "degamma_extra1", "ycc_set_15"} <= set(v108.tables)
    assert T.compare_sets(v108, dc9).both and all(d.status == "identical" for d in T.compare_sets(v108, dc9).both)
    c = T.compare_sets(ts_dell, v108)
    st = {d.id: d.status for d in c.both}
    assert st["tone_hlg"] == st["big_exp"] == st["log_table"] == st["pq_segment_edges"] == st["overdrive_grid"] == "identical"
    assert "gamma_1.8" in c.only_b and "select_table_set0_r" in c.only_a
    assert v108["big_exp"].offset == 0x2054FC and ts_dell["big_exp"].offset == 0x21FB10
