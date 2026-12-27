"""`mstarfw gamut`: the sums, the input check, the command and the two committed pictures."""

import json
import math
import struct
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mstarfw.cli import app
from mstarfw.picture import gamut as g

REPO = Path(__file__).resolve().parents[2]
IMAGES = REPO / "docs" / "chip" / "images"
#: the measured primaries of docs/dell-up2718q/colour-table.md
DELL = ["--red", "0.6757,0.3171", "--green", "0.2065,0.7155", "--blue", "0.1433,0.063"]
SRGB = g.STANDARDS["sRGB / BT.709"]
P3 = g.STANDARDS["Display P3"]
runner = CliRunner()


def run(*args):
    return runner.invoke(app, ["gamut", *map(str, args)])


@pytest.mark.parametrize("space", ["xy", "uv"])
def test_a_standard_covers_itself_and_p3_covers_srgb(space):
    for std in g.STANDARDS.values():
        assert g.coverage(std, std, space) == pytest.approx((100.0, 100.0))
    assert g.coverage(P3, SRGB, space)[0] == pytest.approx(100.0)
    covered, ratio = g.coverage(SRGB, P3, space)
    assert covered == pytest.approx(100 * 100 / (g.coverage(P3, SRGB, space)[1]))  # sRGB lies inside P3
    assert covered == pytest.approx(ratio) and covered < 80


def test_triangles_computed_by_hand():
    big = [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)]
    half = [(0.0, 0.0), (0.5, 0.0), (0.0, 1.0)]
    # half the area, all of it inside
    assert g.coverage(half, big, "xy") == pytest.approx((50.0, 50.0))
    # the same size moved right by half: what is left inside is a triangle of half the sides, a quarter of the area
    moved = [(x + 0.5, y) for x, y in big]
    assert g.coverage(moved, big, "xy") == pytest.approx((25.0, 100.0))
    # the order of the corners does not matter
    assert g.coverage(moved[::-1], big, "xy") == pytest.approx((25.0, 100.0))
    assert g.coverage([(2.0, 2.0), (3.0, 2.0), (2.0, 3.0)], big, "xy")[0] == 0.0


def test_dell_numbers():
    rows = {r["standard"]: r for r in g.table([(0.6757, 0.3171), (0.2065, 0.7155), (0.1433, 0.063)])}
    want = {"sRGB / BT.709": (99.1, 99.8), "Display P3": (95.3, 94.8), "BT.2020": (75.7, 78.2)}
    for name, (uv, xy) in want.items():
        assert (round(rows[name]["coverage_uv"], 1), round(rows[name]["coverage_xy"], 1)) == (uv, xy)


def test_colour_science_fixed_points():
    assert g.uv((0.3127, 0.3290)) == pytest.approx((0.1978, 0.4683), abs=5e-5)
    assert g.xy_of_uv(g.uv((0.2, 0.7))) == pytest.approx((0.2, 0.7))
    assert g.daylight(6504) == pytest.approx((0.3127, 0.3291), abs=2e-4)  # D65
    assert g.daylight(5003) == pytest.approx((0.3457, 0.3585), abs=2e-4)  # D50
    assert g.black_body(6500) == pytest.approx((0.3135, 0.3236), abs=3e-4)
    _, t, p = g.itp((0.3127, 0.3290), 100)
    assert abs(t) < 1e-4 and abs(p) < 1e-4  # D65 has no colour difference


def test_ring_is_one_delta_e_from_d65_and_small():
    points = g.ring()
    for q in points:
        assert g.delta_e_itp((0.3127, 0.3290), g.xy_of_uv(q)) == pytest.approx(1.0, abs=1e-3)
    radius = [math.dist(g.uv((0.3127, 0.3290)), q) for q in points]
    assert 0.0008 < min(radius) < max(radius) < 0.002


@pytest.mark.parametrize("args, says", [
    (["--red", "0.64"], "go together"),
    (["--red", "0.64,0.33,1", "--green", "0.3,0.6", "--blue", "0.15,0.06"], "two numbers"),
    (["--red", "0.64,nan", "--green", "0.3,0.6", "--blue", "0.15,0.06"], "not a chromaticity"),
    (["--red", "0.7,0.6", "--green", "0.3,0.6", "--blue", "0.15,0.06"], "not a chromaticity"),
    (["--red", "0.64,0.33", "--green", "0.05,0.9", "--blue", "0.15,0.06"], "outside all visible"),
    (["--red", "0.3,0.6", "--green", "0.64,0.33", "--blue", "0.15,0.06"], "swapped"),
    (["--red", "0.5,0.34", "--green", "0.333,0.3405", "--blue", "0.2,0.332"], "one line"),
    ([*DELL, "--white", "0.7,0.28"], "outside the triangle"),
    ([], "no panel given"),
    ([*DELL, "--edid", "x.bin"], "one way only"),
])
def test_nonsense_is_refused(args, says):
    r = run(*args)
    assert r.exit_code == 3, r.output
    assert says in r.output + r.stderr


def edid(serial_text=b"SECRET123456", red=(0.64, 0.33), green=(0.30, 0.60), blue=(0.15, 0.06), white=(0.3127, 0.3290)):
    b = bytearray(128)
    b[:8] = bytes.fromhex("00ffffffffffff00")
    b[12:16] = struct.pack("<I", 87654321)
    codes = [round(v * 1024) for p in (red, green, blue, white) for v in p]
    low = 0
    for i, c in enumerate(codes):
        b[27 + i] = c >> 2
        low |= (c & 3) << (14 - 2 * i)
    b[25:27] = low.to_bytes(2, "big")
    b[54:72] = b"\x00\x00\x00\xff\x00" + serial_text.ljust(13, b"\n")
    b[127] = -sum(b) % 256
    return bytes(b)


def test_edid_gives_the_primaries_and_never_a_serial(tmp_path):
    f = tmp_path / "monitor.bin"
    f.write_bytes(edid())
    out = tmp_path / "out"
    r = run("--edid", f, "--out-dir", out, "--json")
    assert r.exit_code == 0, r.output
    panel = json.loads(r.output)["data"]["panel"]
    for name, want in zip(("red", "green", "blue"), SRGB):
        assert panel[name] == pytest.approx(want, abs=0.5 / 1024)
    said = r.output + "".join(p.read_text() for p in out.iterdir())
    for secret in ("SECRET123456", "87654321", struct.pack("<I", 87654321).hex()):
        assert secret not in said


@pytest.mark.parametrize("data, says", [(b"x" * 128, "not an EDID"), (edid()[:100], "truncated"), (edid()[:127] + b"\x01", "checksum"),
                                        (edid(red=(0.0, 0.0)), "not a chromaticity")])
def test_a_bad_edid_is_refused(tmp_path, data, says):
    f = tmp_path / "bad.bin"
    f.write_bytes(data)
    r = run("--edid", f)
    assert r.exit_code == 3, r.output
    assert says in r.output + r.stderr


def test_firmware_route_reads_the_gamut_panel_record(tmp_path, monkeypatch):
    from mstarfw.picture import run as picture_run

    class Record:
        def points(self):
            return [*SRGB, (0.3127, 0.3290)]

    class Set:
        tables = {"gamut_panel": Record()}

    monkeypatch.setattr(picture_run, "load_set", lambda path, member=None: Set())
    r = run("--firmware", tmp_path / "fw.bin", "--json")
    assert r.exit_code == 0, r.output
    assert json.loads(r.output)["data"]["panel"]["green"] == [0.3, 0.6]
    Set.tables = {}
    r = run("--firmware", tmp_path / "fw.bin")
    assert r.exit_code == 3 and "no gamut_panel record" in r.output + r.stderr


def test_pictures_are_never_replaced(tmp_path):
    assert run(*DELL, "--out-dir", tmp_path).exit_code == 0
    r = run(*DELL, "--out-dir", tmp_path)
    assert r.exit_code == 3 and "never overwritten" in r.output + r.stderr


def test_committed_pictures_are_what_the_command_draws(tmp_path):
    assert run(*DELL, "--label", "Dell UP2718Q, measured", "--out-dir", tmp_path).exit_code == 0
    for name in ("chromaticity.svg", "white-points.svg"):
        assert (tmp_path / name).read_text() == (IMAGES / name).read_text(), f"{name}: draw it again (docs/tools/picture-tables.md)"
