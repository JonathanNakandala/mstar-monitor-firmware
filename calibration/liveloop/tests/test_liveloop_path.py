"""The stored model of stock's HDR path against the readings it came from, runs left out included, and the input table.
Reads calibration/tables/readings; nothing is opened or sent."""

import json

import numpy as np
import pytest
from liveloop import __main__ as cli
from liveloop import colour, fake, stock_fit, table
from liveloop import stock_path as sp
from liveloop.controls import Controls
from liveloop.link import Link, format2
from liveloop.model import ictcp, pq_nits
from liveloop.solve import open_controls


@pytest.fixture(scope="module")
def front():
    model = sp.StockPath.load()
    return table.Front(model, open_controls(model, 1.3, 1.35), sp.Condition(35))


def test_the_fast_colour_maths_is_the_same():
    xyz = np.array([[50.0, 40.0, 30.0], [0.1, 0.2, 0.9]])
    codes = np.linspace(0, 1, 11)
    assert np.allclose(colour.ictcp(xyz), ictcp(xyz)) and np.allclose(colour.pq_nits(codes), pq_nits(codes))
    controls = Controls.neutral()
    assert np.allclose(sp.decoded(codes[:, None], controls)[:, 0], controls.decoded(codes))


def test_tables_come_back_from_a_block():
    model = sp.StockPath.load()
    controls = open_controls(model, 1.2)
    back = Controls.from_block(controls.into(format2.block({}), "reference"), "reference")
    for a, b in ((back.matrix, controls.matrix), (back.curve, controls.curve), (back.tables, controls.tables)):
        assert np.allclose(a, b, atol=1e-6)


def test_the_stored_model_explains_the_readings():
    model = sp.StockPath.load()
    runs = stock_fit.groups()
    assert sum(len(g.codes) for v in runs.values() for g in v) == 677
    e = np.concatenate([sp.errors(model, g) for v in runs.values() for g in v])
    print(e.mean(), np.percentile(e, 95))
    assert e.mean() < 2.6 and np.percentile(e, 95) < 6.5


@pytest.mark.parametrize("name", ["six-S35", "refineA", "refineB", "ideal-sat13", "lut-S35"])
def test_the_model_predicts_a_run_it_was_not_fitted_to(name):
    e = stock_fit.held_out(name)
    print(name, e.mean(), e.max())
    assert e.mean() < 3.4


def test_both_interpolations_give_the_nodes_and_are_linear_between_them():
    u = np.linspace(0, 1, 5)
    nodes = np.stack(np.meshgrid(u, u, u, indexing="ij"), axis=-1)
    x = np.random.default_rng(1).uniform(0, 1, (50, 3))
    for interpolation in table.INTERPOLATIONS:
        held = table.InputTable(nodes, "pq", 330, interpolation)
        assert np.allclose(held.apply(x), x), interpolation
        index, weights = table.corners(x, 5, interpolation)
        assert np.allclose(weights.sum(axis=1), 1) and weights.min() >= 0 and index.max() < 125


def test_fitting_the_nodes_helps_and_more_nodes_help(front):
    patches = table.check_patches(front.model)

    def mean(size, axes, method, interpolation="trilinear"):
        held = table.build(front, size, axes, method, interpolation, samples=3000)
        return table.predict(held, front, patches).mean()

    plain, fitted, fine = mean(17, "pq", "plain"), mean(17, "pq", "fitted"), mean(33, "pq", "plain")
    spaced = mean(17, "gamma22", "plain", "tetrahedral")
    print(f"17 plain {plain:.2f} fitted {fitted:.2f} spaced {spaced:.2f}; 33 {fine:.2f}")
    assert fitted < 0.8 * plain and fine < 0.8 * plain and spaced < 1.5
    assert table.predict(None, front, patches).mean() > 8


def test_the_table_command_builds_and_measures_one_through_the_mac(lib, monkeypatch, tmp_path, capsys):
    built = tmp_path / "t.npz"
    assert cli.main(["table", "build", "--out", str(built), "--size", "9", "--axes", "pq-peak"]) == 0
    assert "the model alone" in capsys.readouterr().out
    expected = np.load(built)["expected"]
    monitor = fake.Monitor(lib, path=sp.StockPath.load()).arm()
    meter = fake.Meter(monitor)
    monkeypatch.setattr(cli.Link, "__init__", lambda self, t, sleep=None, _i=Link.__init__: _i(self, t, lambda s: None))
    argv = ["table", "check", str(built), "--execute", "--ccss", "x.ccss", "--out", str(tmp_path / "out")]
    assert cli.main(argv, lambda: monitor, lambda ccss: (meter, meter.close), lambda q: cli.CONFIRM) == 0
    rows = [json.loads(x) for x in (tmp_path / "out/readings.jsonl").read_text().splitlines()]
    read = np.array(next(r for r in rows if r["kind"] == "table")["errors"])
    print(read.mean(), expected.mean())
    assert abs(read.mean() - expected.mean()) < 0.5 and read.mean() < 4
    monitor.restart()
    again = ["table", "check", str(built), "--execute", "--ccss", "x.ccss", "--out", str(tmp_path / "gone")]
    assert cli.main(again, lambda: monitor, lambda ccss: (meter, meter.close), lambda q: cli.CONFIRM) == 1


def test_the_table_aims_at_what_the_score_wants_and_keeps_the_hue_of_highlights(front):
    from liveloop.model import BT2020

    patches = table.check_patches(front.model)
    wanted = np.array([p.wanted for p in patches])
    inside = front.model.reach(wanted) & (np.array([colour.pq_nits(np.array(p.wire)).max() for p in patches]) <= 330)
    assert inside.sum() > 40
    assert np.allclose(front.target(np.array([p.wire for p in patches]), 330)[inside], wanted[inside], rtol=1e-3, atol=1e-3)
    sky = np.array([0.45, 0.62, 1.0])  # inside the panel's colours
    aim = front.target(colour.pq_code(np.array([sky * 330, sky * 1000, sky * 9000])), 330) @ np.linalg.inv(BT2020).T
    assert np.allclose(aim, sky * 330, rtol=0.01)
