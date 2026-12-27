"""lut3d.py: the 17 x 17 x 17 table and its order in the monitor. Made-up tables only."""

import lut3d
import pytest

FULL = 65280
COLOURS = [[FULL, 0, 0], [0, FULL, 0], [0, 0, FULL], [FULL // 3, FULL // 2, FULL // 7], [FULL] * 3]


def dimmed(cube):
    """A wrong table: the first axis scaled by 0.8."""
    return lut3d.transformed(cube, lambda w: (lut3d.FLOOR + (w[0] - lut3d.FLOOR) * 4 // 5, w[1], w[2]))


def test_banks_have_the_documented_sizes_and_order():
    banks = lut3d.to_banks(lut3d.identity())
    filled = [sum(e != (0, 0, 0) for e in b) for b in banks]
    assert filled == [729, 648, 648, 576, 648, 576, 576, 512]
    assert [len(b) for b in banks] == list(lut3d.BANK_DEPTHS)
    assert sum(lut3d.BANK_DEPTHS) == 4944
    assert lut3d.bank_of((0, 0, 1)) == 1
    assert lut3d.bank_of((1, 0, 0)) == 4
    # column 2 is the fastest axis inside a bank, column 0 the slowest
    assert banks[0][1] == (lut3d.level(0, 0), lut3d.level(1, 0), lut3d.level(2, 2))
    assert banks[0][81] == (lut3d.level(0, 2), lut3d.level(1, 0), lut3d.level(2, 0))
    assert lut3d.from_banks(banks) == lut3d.identity()


def test_identity_levels_are_the_stock_ones():
    cube = lut3d.identity()
    assert cube[(0, 0, 0)] == (4096, 4096, 4096)
    assert cube[(16, 16, 16)] == (60160, 61439, 61439)


def test_lattice_order_is_taken_from_the_stock_table():
    cube = lut3d.identity()
    stock = [cube[p] for p in sorted(cube, reverse=True)] + [(0, 0, 0)] * 31
    wrong = dimmed(cube)
    new = [wrong[p] for p in sorted(cube, reverse=True)] + [(0, 0, 0)] * 31
    assert lut3d.cube_from_lattice(new, stock) == wrong
    with pytest.raises(ValueError, match="grid point"):
        lut3d.cube_from_lattice(stock[1:], stock[1:])


@pytest.mark.parametrize("encoding", lut3d.ENCODINGS)
def test_identity_cube_changes_nothing(encoding):
    for rgb in COLOURS:
        assert lut3d.apply(lut3d.identity(), rgb, encoding) == pytest.approx(rgb, abs=200)
    assert lut3d.apply(None, COLOURS[3], encoding) == COLOURS[3]


def test_wrong_tables_are_visible_and_tell_the_axes():
    cube, grey = lut3d.identity(), [FULL // 2] * 3
    assert lut3d.apply(dimmed(cube), grey) == pytest.approx([FULL * 2 // 5] * 3, abs=200)
    swapped = lut3d.transformed(cube, lambda w: (w[0], w[2], w[1]))
    assert lut3d.apply(swapped, grey) == pytest.approx(grey, abs=200)
    red = lut3d.apply(swapped, COLOURS[0])
    assert red[2] > red[0]
