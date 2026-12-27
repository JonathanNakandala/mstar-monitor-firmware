"""The table builder against the recorded readings, and a measured run on the simulated monitor. Nothing real is opened."""

import json
from pathlib import Path

import numpy as np
import pytest
from liveloop import cube, fake
from liveloop.link import Link
from tables import __main__ as cli
from tables import common, measure, reference, zoned


def test_the_recorded_readings_give_the_published_scores():
    def rounded(scores):
        return {k: (n, round(mean, 2), round(worst, 1)) for k, (n, mean, worst) in scores.items()}

    runs, check = common.recorded("reference")
    assert sum(len(r.asked) for r in runs) == 408
    assert rounded(reference.score(*common.scored(check))) == {
        "greys": (5, 0.82, 1.1), "colours": (27, 1.80, 3.5), "dark": (27, 2.90, 7.4), "highlights": (10, 1.51, 2.7),
        "outside the panel": (9, 12.34, 34.2)}
    runs, check = common.recorded("zoned")
    assert rounded(zoned.score(*common.scored(check), runs)) == {
        "greys": (9, 1.88, 5.4), "colours": (35, 3.53, 8.1), "dark": (29, 6.39, 16.8), "outside the panel": (5, 10.46, 14.3)}


def test_no_colour_of_the_check_was_used_to_build():
    """Highlights and bright greys are fixed patches, so the runs behind the table had read them too."""
    for mode in ("reference", "zoned"):
        runs, check = common.recorded(mode)
        used = {tuple(row) for r in runs for row in r.asked.tolist()}
        colours = [tuple(r["asked"]) for r in check[common.NEAR_BLACK :] if not r["label"].startswith(("grey", "between", "highlight"))]
        assert colours and not used & set(colours)


@pytest.mark.parametrize("mode", ["reference", "zoned"])
def test_a_table_is_rebuilt_from_the_readings(mode, capsys):
    """Without firmware. The check patches, which the table has not seen, are predicted nearly as well as they were read."""
    runs, check = common.recorded(mode)
    table, held, front = cli.MODES[mode].build(runs, fake.made_up_identity())
    assert not table.offsets[: 17 * 17].any(), "black stays black"
    asked, XYZ, _ = common.scored(check)
    grey, bright = np.ptp(asked, axis=1) < 1e-9, reference.pq_nits(asked).max(axis=1) > 5
    peak = cli.MODES[mode].PEAK
    without, through = (np.linalg.norm(front.seen(q) - reference.itp(front.target(asked, peak)), axis=1) for q in (asked, table.apply(asked)))
    print(mode, "greys", through[grey & bright].mean(), "without a table", without[grey & bright].mean())
    assert through[grey & bright].mean() < 3 and through[bright].mean() < 0.4 * without[bright].mean()
    assert held < 200


def test_a_file_for_the_monitor_needs_the_application(tmp_path, capsys):
    argv = ["build", "reference", "--out", str(tmp_path / "t.table"), "--app", str(tmp_path / "none.bin")]
    assert cli.main(argv) == 2
    assert "order of the entries" in capsys.readouterr().out and not (tmp_path / "t.table").exists()


def test_measuring_is_dry_unless_asked_and_asks_for_the_phrase(tmp_path, monkeypatch, capsys):
    def never():
        raise AssertionError("opened")

    words = tmp_path / "t.table"
    words.write_bytes(cube.to_bytes(fake.made_up_identity()))
    argv = ["measure", "reference", "--table", str(words), "--seed", "7", "--ccss", "x", "--out", str(tmp_path / "out")]
    assert cli.main(argv, never) == 0
    assert "87 patches" in capsys.readouterr().out
    monkeypatch.setattr(common, "identity", lambda app: (fake.made_up_identity(), True))
    assert cli.main([*argv, "--execute"], never, ask=lambda q: "yes") == 2
    monkeypatch.setattr("liveloop.mac.sys.platform", "darwin")
    assert cli.main([*argv, "--execute"], never, ask=lambda q: "WRITE HDR", display=lambda: {"hdr": False}) == 1
    assert "HDR is off" in capsys.readouterr().out and not Path(tmp_path / "out").exists()


@pytest.mark.parametrize("mode", ["reference", "zoned"])
def test_a_run_on_the_simulated_monitor(mode, tmp_path, monkeypatch):
    try:
        library = fake.build(tmp_path)
    except FileNotFoundError as e:
        pytest.skip(str(e))
    monitor = fake.Monitor(library, mode).arm()
    monkeypatch.setattr(common, "identity", lambda app: (fake.made_up_identity(), True))
    monkeypatch.setattr(measure, "Link", lambda transport: Link(transport, sleep=lambda s: None))
    words = tmp_path / "t.table"
    words.write_bytes(cube.to_bytes(fake.made_up_identity()))
    meter, out = fake.Meter(monitor), tmp_path / "out"
    argv = ["measure", mode, "--table", str(words), "--seed", "7", "--ccss", "x", "--out", str(out), "--execute"]
    assert cli.main(argv, lambda: monitor, lambda ccss: (meter, meter.close), lambda q: "WRITE HDR") == 0
    data = json.loads((out / "run.json").read_text())
    run = common.Run.of(data["runs"][0])
    assert len(run.asked) == len(data["check"]) == 87 and np.allclose(run.sent, run.asked, atol=1e-4)
    page = cube.Cube(Link(monitor, sleep=lambda s: None)).status()
    assert page.chosen == "stock", "the table is let go"
    assert cli.main(["score", mode, "--run", str(out / "run.json")]) == 0
