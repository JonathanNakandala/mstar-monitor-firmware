"""The first example: does the button work and does the light breathe?"""

import pytest


@pytest.fixture
def board(sdcc, core, tmp_path):
    import light_board

    return light_board.Board(light_board.program(tmp_path / "light"))


def test_the_light_is_steady_until_the_button_is_pressed(board):
    assert set(board.ticks(200)) == {200}


def test_a_press_starts_breathing_and_the_next_one_stops_it(board):
    board.ticks(5)
    board.ticks(50, button=1)
    standby = board.ticks(300)
    assert min(standby) == 0 and max(standby) == 200
    assert all(abs(a - b) <= 4 for a, b in zip(standby, standby[1:]))  # no jumps
    board.ticks(50, button=1)
    assert set(board.ticks(200)) == {200}


@pytest.mark.parametrize(("held", "counts"), [(5, False), (15, False), (25, True)])
def test_a_short_contact_does_not_count(board, held, counts):
    board.ticks(5)
    board.ticks(held, button=1)
    assert (len(set(board.ticks(100))) > 1) == counts


def test_a_bouncing_button_counts_once(board):
    board.ticks(5)
    for _ in range(6):
        board.ticks(3, button=1)
        board.ticks(3, button=0)
    board.ticks(40, button=1)
    assert len(set(board.ticks(100))) > 1
