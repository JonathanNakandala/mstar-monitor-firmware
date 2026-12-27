"""scripts/gen_tone_charts.py: its curves are the menu source's, its readings are the pages', and it draws from made-up tables."""

import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path
from xml.dom import minidom

import pytest

REPO = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("gen_tone_charts", REPO / "scripts/gen_tone_charts.py")
charts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(charts)


def positions(nits):
    return charts.pq_position(nits)


@pytest.mark.skipif(shutil.which("cc") is None, reason="no host C compiler")
def test_the_rolloff_is_the_c_code_step_for_step(tmp_path):
    source = (REPO / "firmware/recipes/hdr_tone/hdr_tone.c").read_text()
    functions = source[source.index("static uint32_t mul16"):source.index("/* The stock builder's loop")]
    cases = [(x, positions(s), positions(1200)) for s in (1500, 4000, 10000) for x in range(0, charts.X_FULL + 1, 509)]
    program = ("#include <stdint.h>\n#include <stdio.h>\n" + functions + "int main(void){unsigned x,s,t;"
               'while(scanf("%u %u %u",&x,&s,&t)==3)printf("%u\\n",eetf(x,s,t));return 0;}\n')
    (tmp_path / "e.c").write_text(program)
    subprocess.run(["cc", "-o", str(tmp_path / "e"), str(tmp_path / "e.c")], check=True)
    out = subprocess.run([str(tmp_path / "e")], input="".join(f"{x} {s} {t}\n" for x, s, t in cases), text=True,
                         capture_output=True, check=True).stdout.split()
    assert [int(v) for v in out] == [charts.eetf(*case) for case in cases]


def test_the_reference_limits_are_the_sources_and_the_pages():
    source = (REPO / "firmware/menu/curves.c").read_text()
    page = (REPO / "docs/dell-up2718q/hdr-modes.md").read_text()
    for name, limit, words in (("REFERENCE_CLIP", 330, "Cut off at 330 cd/m2"), ("ZONED_CLIP", 850, "Cut off at about 850 cd/m2")):
        assert f"#define {name} {limit}u" in source and words in page
        assert charts.constant("firmware/menu/curves.c", name) == limit
        assert charts.reference_passes(100, limit) == 100
        assert charts.reference_passes(limit / 2, limit) == limit / 2
        assert charts.reference_passes(4000, limit) == pytest.approx(limit, rel=0.01)


def test_pleasing_ends_at_1200_and_a_look_never_raises():
    looks = charts.look("natural"), charts.look("lively")
    for nits in (20, 200, 600, 1000, 2000, 4000):
        plain = charts.pleasing_passes(nits, 4000, None)
        assert all(charts.pleasing_passes(nits, 4000, table) <= plain + 1e-9 for table in looks)
    assert charts.pleasing_passes(4000, 4000, None) == pytest.approx(1200, rel=0.01)
    assert charts.pleasing_passes(200, 4000, None) == pytest.approx(200, rel=0.01)  # below the knee
    assert charts.pleasing_passes(1000, 4000, None) < 990  # above it
    assert charts.pleasing_passes(1100, 1000, None) == pytest.approx(1100, rel=0.01)  # no roll-off up to 1200
    assert charts.stock_vivid_passes(1000, 4000) == 300 and charts.stock_vivid_passes(1000, 1000) == 1000


def test_readings_are_the_ones_the_page_states():
    page = (REPO / "docs/dell-up2718q/hdr-modes.md").read_text()
    words = re.search(r"a signal of 50 cd/m2 shows as (\d+), 200 as (\d+), 600 as (\d+) and 1,000 as ([\d,]+)\.", " ".join(page.split()))
    for near, stated in zip((50, 200, 600, 1000), words.groups(), strict=True):
        read = [read for asked, read in charts.stock_greys("vivid") if abs(asked - near) < 0.012 * near]
        assert read == [pytest.approx(int(stated.replace(",", "")), abs=1)]
    # the table of Reference zoned with the stored calibration, in the order of its signals
    cells = lambda head: [int(v.replace(",", "")) for v in re.search(rf"^\| {head} \| (.*) \|$", page, re.M).group(1).split(" | ")]
    zoned = white()
    zoned = dict(charts.white_series("zoned", zoned)[25])
    for signal, shown in zip(cells("Signal, stored calibration"), cells("Read"), strict=True):
        read = [read for asked, read in zoned.items() if abs(asked - signal) < 0.005 * signal]
        assert read == [pytest.approx(shown, abs=0.6)]


def test_measured_greys_follow_until_the_limit():
    greys = charts.measured_greys("reference")
    assert all(read == pytest.approx(asked, rel=0.08) for asked, read in greys if 1 <= asked <= 300)
    assert max(read for _, read in greys) == pytest.approx(333, abs=2)


def made_up(folder):
    (folder / "tables").mkdir(parents=True)
    for name in charts.TABLES:
        count = 16 if name.startswith("dlc16") else 513 if name.startswith("tone") else 256
        values = [(i / (count - 1)) ** 0.5 for i in range(count)]
        (folder / "tables" / f"{name}.json").write_text(json.dumps({"id": name, "values": values}))


def test_draws_every_picture_from_made_up_tables(tmp_path, capsys):
    made_up(tmp_path / "in")
    assert charts.main(["--tables", str(tmp_path / "in"), "--out", str(tmp_path / "out")]) == 0
    drawn = sorted((tmp_path / "out").glob("tone-*.svg"))
    assert len(drawn) == 8
    for path in drawn:
        assert minidom.parse(str(path)).getElementsByTagName("title")
    assert charts.main(["--tables", str(tmp_path / "in"), "--dell-name", "Screen <1>", "--out", str(tmp_path / "other")]) == 0
    for name in ("tone-brightness-curves", "tone-backlight-curves"):
        text = (tmp_path / "other" / f"{name}.svg").read_text()
        assert "Screen &lt;1&gt;" in text and "UP2718Q" not in text
    assert charts.main(["--out", str(tmp_path / "none")]) == 0
    assert len(list((tmp_path / "none").glob("*.svg"))) == 5
    assert "no file given" in capsys.readouterr().out


def test_stock_greys_as_the_page_describes_them():
    normal, vivid = (dict(charts.stock_greys(mode)) for mode in ("normal", "vivid"))
    assert all(0.65 < read / asked < 0.96 for asked, read in normal.items() if asked < 1000)
    assert all(read > 1.12 * asked for asked, read in vivid.items() if asked < 900)
    assert max(vivid.values()) - vivid[1203.0] < 2


def white():
    return json.loads(charts.WHITE.read_text())


@pytest.mark.parametrize("name", ["tone-idea", "tone-hue", "tone-code", "tone-measured", "tone-stock-model"])
def test_the_committed_pictures_are_the_generators(name):
    if name == "tone-stock-model":
        pytest.importorskip("numpy")
    drawn = charts.charts({})[name].document()
    assert drawn == (charts.OUT / f"{name}.svg").read_text(encoding="utf-8")


def test_a_changed_reading_changes_the_picture():
    changed = white()
    next(s for s in changed["series"] if s["mode"] == "zoned")["points"][0][1] += 20
    assert charts.chart_screen(changed).document() != charts.chart_screen(white()).document()


def test_patch_sizes_are_kept_apart():
    assert [charts.patch_size(name) for name in ("stock-greys", "reference", "zoned")] == [10, 10, 25]
    sizes = {mode: list(charts.mode_series(mode, white())) for mode, _ in charts.MODES}
    assert sizes == {"normal": [10], "vivid": [10], "reference": [10], "zoned": [25], "pleasing": [10, 25]}
    moved = white()
    next(s for s in moved["series"] if s["mode"] == "zoned")["window"] = 50
    assert list(charts.mode_series("zoned", moved)) == [25, 50]  # the check greys are not joined to another size


def test_the_fault_is_marked_only_while_the_readings_fall():
    assert charts.fault([(1, 1), (2, 2), (3, 1.99), (4, 3)]) is None
    assert charts.fault([(1, 1), (2, 8), (3, 7), (4, 6), (5, 9)]) == ((2, 8), (4, 6))
    assert "known fault" in charts.chart_screen(white()).document()
    fixed = white()
    points = next(s for s in fixed["series"] if s["mode"] == "zoned")["points"]
    points[:] = [[asked, 815 if asked > 1000 else read] for asked, read in points]
    assert "known fault" not in charts.chart_screen(fixed).document()


HEAD = "label,mode,window_pct,r,g,b,signal,requested_nits,phase,Y\n"


def test_taking_new_readings(tmp_path, monkeypatch, capsys):
    copy = tmp_path / "white.json"
    shutil.copy(charts.WHITE, copy)
    monkeypatch.setattr(charts, "WHITE", copy)
    before = json.loads(copy.read_text())
    first = tmp_path / "20990102-000000_peak_pq.csv"
    first.write_text(HEAD + "a,pq,25,1,1,1,0,500,immediate,1\na,pq,25,1,1,1,0,500,settled,700\n"
                     "b,pq,10,1,1,1,0,500,settled,2\nc,pq,25,1,0,0,0,900,settled,3\nd,pq,25,1,1,1,0,1000,settled,800.04\n")
    out = str(tmp_path / "out")
    assert charts.main(["--take", "zoned", "25", str(first), "--scale", "2", "--out", out]) == 0
    assert "took 2 readings of zoned" in capsys.readouterr().out
    after = json.loads(copy.read_text())
    zoned = [s for s in after["series"] if s["mode"] == "zoned"]
    assert zoned == [{"mode": "zoned", "window": 25, "date": "2099-01-02", "points": [[1000.0, 700.0], [2000.0, 800.0]]}]
    assert [s for s in after["series"] if s["mode"] != "zoned"] == [s for s in before["series"] if s["mode"] != "zoned"]
    assert (tmp_path / "out/tone-measured.svg").is_file()
    with pytest.raises(SystemExit, match="no settled white"):
        charts.take("zoned", 50, [first], copy)
    (tmp_path / "bad.csv").write_text("label,Y\na,1\n")
    with pytest.raises(SystemExit, match="no column"):
        charts.take("zoned", 25, [tmp_path / "bad.csv"], copy)
    with pytest.raises(SystemExit):
        charts.main(["--take", "normal", "10", str(first), "--out", out])
    assert json.loads(copy.read_text()) == after
