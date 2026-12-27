"""The computed 3D table (calibration/liveloop/cube_axis.py): the way there and back, and black stays black."""


import numpy as np
from liveloop import cube_axis, fake
from liveloop.colour import pq_code, pq_nits
from liveloop.solve import open_controls
from liveloop.stock_path import Condition, StockPath
from liveloop.table import Front


def test_address_and_back():
    codes = np.random.default_rng(1).uniform(0.05, 0.7, (50, 3))
    assert np.abs(pq_code(cube_axis.inverse(cube_axis.forward(pq_nits(codes)))) - codes).max() < 1e-9


def test_a_built_table_leaves_black_alone_and_corrects_greys():
    model = StockPath.load()
    front = Front(model, open_controls(model, 1.3, 1.35), Condition(35, False))
    stock = fake.made_up_identity()
    words, _ = cube_axis.build(front, 330.0, count=3000).words(stock)
    lowest = min(old[0] for old in stock if old[0])
    assert all(new == old for new, old in zip(words, stock, strict=True) if old[0] == lowest)
    table = cube_axis.GridTable.of(words, stock)
    black = front.model.show(table.apply(np.zeros((1, 3))), front.controls, front.condition)[0]
    assert np.allclose(black, model.black, atol=0.01)
    grey = np.repeat(pq_code(np.array([20.0, 100.0, 250.0]))[:, None], 3, 1)
    light = front.model.show(table.apply(grey), front.controls, front.condition)[:, 1]
    assert np.abs(light / [20, 100, 250] - 1).max() < 0.05
