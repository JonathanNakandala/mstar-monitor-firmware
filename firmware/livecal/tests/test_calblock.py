"""calblock.py: the calibration block of the calibrated mode. Files only; needs the unpacked application of your own firmware."""

import calblock
import pytest

pytestmark = pytest.mark.skipif(not calblock.APP.exists(), reason="needs the decompressed application")

COMMON = {"app": 1, "unit": 2, "contrast": 75}


@pytest.fixture(scope="module")
def stock():
    return calblock.identity()


def identity_cube(path, size=17):
    rows = [f"{r / (size - 1)} {g / (size - 1)} {b / (size - 1)}"
            for b in range(size) for g in range(size) for r in range(size)]
    path.write_text(f"LUT_3D_SIZE {size}\n" + "\n".join(rows) + "\n")
    return path


def test_round_trip(stock):
    block = calblock.pack(stock, **COMMON, sequence=7)
    head = calblock.parse(block, stock)
    assert len(block) == 64 + 29_664
    assert (head["sequence"], head["contrast"], head["unit"], head["deviation"]) == (7, 75, 2, 0)


@pytest.mark.parametrize("at", [0, 4, 30, 1000])
def test_any_changed_byte_is_refused(stock, at):
    block = bytearray(calblock.pack(stock, **COMMON))
    block[at] ^= 1
    with pytest.raises(calblock.CalError):
        calblock.parse(bytes(block), stock)


@pytest.mark.parametrize("name", sorted(calblock.TESTS))
def test_wrong_tables_are_wrong_but_within_the_limit(stock, name):
    table = calblock.test_table(name, stock)
    assert 0 < calblock.deviation(table, stock) <= calblock.LIMIT


def test_too_far_from_identity_is_refused(stock):
    half = [(p[0] // 2, p[1], p[2]) for p in stock]
    with pytest.raises(calblock.CalError, match="too far"):
        calblock.parse(calblock.pack(half, **COMMON), stock)


@pytest.mark.parametrize("encoding", calblock.lut3d.ENCODINGS)
def test_an_identity_cube_file_gives_stocks_table(tmp_path, stock, encoding):
    assert calblock.from_cube(identity_cube(tmp_path / "id.cube"), encoding, stock) == stock


def test_padding_must_stay_zero(stock):
    bad = list(stock)
    bad[bad.index((0, 0, 0))] = (1, 0, 0)
    with pytest.raises(calblock.CalError, match="padding"):
        calblock.deviation(bad, stock)
