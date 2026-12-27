"""Cross-firmware comparison on synthetic images (no vendor bytes) plus the real Dell/Dough pair when present."""

import json
import random
import struct

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.codecs.resources import Bitmap, BitmapContainer, Font, StringContainer
from mstarfw.core.errors import MstarfwError
from mstarfw.image import compare as cmp

runner = CliRunner()


def u(s):
    return (s + "\0").encode("utf-16le")


def strings(langs):
    return StringContainer(b"MST\0" + bytes(60), struct.pack(">3I", 0, 0, 0), 0, langs).serialise()


def write(tmp_path, name, data):
    f = tmp_path / name
    f.write_bytes(data)
    return f


@pytest.fixture()
def pair(tmp_path):
    a = synthetic.build_image()
    s2 = strings([[u(""), u("Menu"), u("Exit")], [u(""), u("Menü"), u("Salir")]])
    s3 = strings([[u(""), u("Menu"), u("Quit")], [u(""), u("Menü"), u("Salir")]])
    x = synthetic.build_image({0x110: synthetic.make_font(0), 0x111: synthetic.make_font(6), 0x810: synthetic.make_bitmaps(), 0x820: s2})
    y = synthetic.build_image({0x110: synthetic.make_font(0), 0x112: synthetic.make_font(6), 0x810: synthetic.make_bitmaps(seed=9), 0x820: s3},
                              app_size=5000)
    return [write(tmp_path, n, d) for n, d in (("x.bin", x), ("y.bin", y), ("a.bin", a))]


def test_partition_table_relations(pair):
    items = cmp.load_inputs(pair[:2], ["x", "y"])
    rows = {r["id"]: r for r in cmp.compare_partitions(items)["partitions"]}
    assert rows["0110"]["relation"] == "identical"
    assert rows["0820"]["relation"] == "different"
    assert rows["0111"]["relation"] == "absent in some" and rows["0112"]["relation"] == "absent in some"
    assert rows["application"]["relation"] == "different"
    assert rows["application"]["entries"][0]["size"] == 6000 and rows["application"]["entries"][1]["size"] == 5000
    # the opaque Secure R2 partition is reported by length only: no hash, no content
    assert rows["0109"]["relation"].startswith("opaque")
    assert all("sha256" not in e for e in rows["0109"]["entries"])
    assert "0109" in cmp.render_partitions(cmp.compare_partitions(items))


def test_identical_images_are_identical(pair):
    items = cmp.load_inputs([pair[0], pair[0]], ["p", "q"])
    r = cmp.compare_partitions(items)
    assert all(row["relation"] in ("identical", "opaque (not compared)") for row in r["partitions"])


def test_resource_diffs(pair):
    items = cmp.load_inputs(pair[:2], ["x", "y"])
    res = {x["part"]: x for x in cmp.compare_resources(items)["comparisons"][0]["resources"]}
    assert res["0110"]["status"] == "identical"
    sd = res["0820"]["diff"]
    assert sd["kind"] == "strings" and not sd["identical"]
    assert sd["per_language"][0]["differing"] == 1 and sd["per_language"][0]["examples"][0]["b"] == "Quit"
    assert sd["per_language"][1]["differing"] == 0
    bd = res["0810"]["diff"]
    assert bd["kind"] == "bitmaps" and bd["compared"] == 4 and bd["differing"] >= 1
    assert res["0111"]["status"].startswith("missing")
    text = cmp.render_resources(cmp.compare_resources(items))
    assert "Menu" in text or "Exit" in text


def test_bitmap_diff_counts_pixels():
    b1 = Bitmap(4, 4, 3, bytes(16))
    b2 = Bitmap(4, 4, 3, bytes(15) + b"\x01")
    b3 = Bitmap(2, 2, 3, bytes(4))
    mk = lambda *bm: BitmapContainer(b"MST\0" + bytes(60), list(bm), 1)
    d = cmp.diff_bitmaps(mk(b1, b1, b1), mk(b1, b2, b3))
    assert d["identical"] == 1 and d["differing"] == 2
    assert {e["change"] for e in d["examples"]} == {"pixels", "size"}
    assert [e for e in d["examples"] if e["change"] == "pixels"][0]["pixels"] == 1


def test_font_diff_by_glyph():
    fa = Font.parse(synthetic.make_font(6))
    fb = Font.parse(synthetic.make_font(6))
    rows = fb.glyph_pixels(0)
    rows[0][0] ^= 1
    fb.glyphs[0] = fb.pack_glyph(rows)
    d = cmp.diff_resource("tnof-font", fa.serialise(), fb.serialise())
    assert d["comparable"] and len(d["differing"]) == 1 and d["differing"][0]["pixels"] == 1


def test_shared_runs_exact_and_maximal():
    rnd = random.Random(5)
    block = bytes(rnd.randrange(256) for _ in range(5000))
    a = bytes(rnd.randrange(256) for _ in range(777)) + block + bytes(rnd.randrange(256) for _ in range(900))
    b = bytes(rnd.randrange(256) for _ in range(2000)) + block + bytes(rnd.randrange(256) for _ in range(321))
    runs = cmp.shared_runs(a, b, 256)
    assert runs == [{"a_offset": 777, "b_offset": 2000, "length": 5000}]
    assert cmp.shared_runs(a, b, 6000) == []
    with pytest.raises(MstarfwError):
        cmp.shared_runs(a, b, 10)


def test_shared_runs_json_and_table(pair):
    items = cmp.load_inputs(pair[:2], ["x", "y"])
    m = cmp.shared_run_map(items[0], items[1], 128)
    assert m["a_size"] == 6000 and m["b_size"] == 5000
    for r in m["runs"]:
        a = items[0].image.app_content[r["a_offset"] : r["a_offset"] + r["length"]]
        assert a == items[1].image.app_content[r["b_offset"] : r["b_offset"] + r["length"]]
    assert json.loads(json.dumps(m))["shared_bytes"] == m["shared_bytes"]
    assert "runs" in cmp.render_runs(m)


def test_summary_and_non_mstar_input(pair, tmp_path):
    junk = write(tmp_path, "junk.bin", bytes(random.Random(1).randrange(256) for _ in range(4000)))
    items = cmp.load_inputs([pair[0], pair[0], junk], ["p", "q", "junk"])
    s = cmp.identity_summary(items)
    assert s["identical_files"] == [["p", "q"]] and s["identical_applications"] == [["p", "q"]]
    assert s["images"][2]["kind"].startswith("not an MStar image")
    rows = cmp.compare_partitions(items)["partitions"]
    assert rows[0]["entries"][2]["present"] is None
    with pytest.raises(MstarfwError):
        cmp.shared_run_map(items[0], items[2])


def test_cli(pair):
    fx, fy = str(pair[0]), str(pair[1])
    r = runner.invoke(app, ["compare", "partitions", fx, fy, "--label", "x", "--label", "y"])
    assert r.exit_code == 0 and "0820" in r.output
    assert json.loads(runner.invoke(app, ["compare", "partitions", fx, fy, "--json"]).output)["data"]["partitions"]
    assert runner.invoke(app, ["compare", "resources", fx, fy]).exit_code == 0
    r = runner.invoke(app, ["compare", "runs", fx, fy, "--min-run", "128", "--json"])
    assert r.exit_code == 0 and "run_count" in json.loads(r.output)["data"]
    assert runner.invoke(app, ["compare", "summary", fx, fy]).exit_code == 0
    assert runner.invoke(app, ["compare", "partitions", fx]).exit_code == 2
