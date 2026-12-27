"""The Snake of examples/drawing in two ways: its rules compiled for this computer, and one game in the emulator.
Nothing here can reach a monitor.

The first need a C compiler (`cc`, or `CC`). The emulator tests need what test_drawing_examples.py needs, and are
skipped without it. `AEON_LLVM_BIN`, `EMU_BIN` and `MSTAR_FIRMWARE_LIBRARY` say where these are.
"""
import ctypes
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FOLDER = REPO / "examples/drawing"
sys.path.insert(0, str(FOLDER))
import snake_play  # noqa: E402

demo = snake_play.demo
TOOLS, EMU = demo.volume.TOOLS, demo.volume.EMU
LIBRARY = Path(os.environ.get("MSTAR_FIRMWARE_LIBRARY") or REPO / "firmware-library")
FIRMWARE = next((p for p in (LIBRARY / "UP2718Q-full-1.bin", LIBRARY / "up2718q.dat",
                             *LIBRARY.glob("mstar/mst9u4/dell-up2718q/dell-up2718q_M2T102_update-image_*")) if p.is_file()),
                LIBRARY / "up2718q.dat")
CC = os.environ.get("CC") or shutil.which("cc")

COLUMNS, ROWS, CELLS = snake_play.COLUMNS, snake_play.ROWS, snake_play.CELLS
UP, RIGHT, DOWN, LEFT = range(4)
READY, RUNNING, OVER = range(3)
NO_CELL = 0xFFFF

host = pytest.mark.skipif(not CC, reason="needs a C compiler for this computer")
emulator = pytest.mark.skipif(not (EMU.is_file() and FIRMWARE.is_file() and (TOOLS / "clang").is_file()),
                              reason="needs the emulator, the AEON compiler and a file of the Dell")


class Game(ctypes.Structure):
    _fields_ = [("body", ctypes.c_uint16 * CELLS), ("newest", ctypes.c_uint16), ("length", ctypes.c_uint16),
                ("food", ctypes.c_uint16), ("eaten", ctypes.c_uint16), ("heading", ctypes.c_uint8),
                ("state", ctypes.c_uint8), ("turns", ctypes.c_uint8), ("turn", ctypes.c_uint8 * 2),
                ("steps", ctypes.c_uint32)]

    def snake(self):
        return [self.body[(self.newest - i) % CELLS] for i in range(self.length)]


class Change(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint16) for name in ("head", "neck", "tail", "food")]


SHIM = """
#include "snake_game.h"
void reset(struct snake *g, uint32_t n) { snake_reset(g, n); }
void turn(struct snake *g, int right) { snake_turn(g, right); }
void step(struct snake *g, uint32_t n, struct change *out) { *out = snake_step(g, n); }
uint32_t free_cell(const struct snake *g, uint32_t n) { return snake_free_cell(g, n); }
uint32_t size(void) { return sizeof(struct snake); }
"""


@pytest.fixture(scope="module")
def rules(tmp_path_factory):
    folder = tmp_path_factory.mktemp("rules")
    (folder / "shim.c").write_text(SHIM)
    library = folder / "rules.so"
    subprocess.run([CC, "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-I", FOLDER, folder / "shim.c",
                    "-o", library], check=True)
    loaded = ctypes.CDLL(str(library))
    assert loaded.size() == ctypes.sizeof(Game)
    return loaded


def cell(column, row):
    return row * COLUMNS + column


def game_of(cells, heading, food=(0, 0)):
    """A running game with this snake, head first."""
    game = Game(heading=heading, state=RUNNING, length=len(cells), newest=len(cells) - 1, food=cell(*food))
    for i, at in enumerate(reversed(cells)):
        game.body[i] = cell(*at)
    return game


def step(rules, game, number=1):
    changed = Change()
    rules.step(ctypes.byref(game), number, ctypes.byref(changed))
    return changed


@host
def test_a_new_game_waits(rules):
    game = Game()
    rules.reset(ctypes.byref(game), 7)
    assert (game.state, game.length, game.heading, game.eaten) == (READY, 3, RIGHT, 0)
    assert game.food not in game.snake()
    before = game.snake()
    step(rules, game)
    assert game.snake() == before and game.steps == 0


@host
@pytest.mark.parametrize("heading", [UP, RIGHT, DOWN, LEFT])
@pytest.mark.parametrize("right", [0, 1])
def test_turning_is_as_the_snake_sees_it(rules, heading, right):
    dx, dy = snake_play.MOVES[heading]
    game = game_of([(10 - i * dx, 7 - i * dy) for i in range(3)], heading)
    rules.turn(ctypes.byref(game), right)
    step(rules, game)
    new = (heading + (1 if right else -1)) % 4
    assert game.heading == new
    assert game.snake()[0] == cell(10 + snake_play.MOVES[new][0], 7 + snake_play.MOVES[new][1])


@host
def test_two_presses_wait_and_a_third_is_dropped(rules):
    game = game_of([(10, 7), (9, 7), (8, 7)], RIGHT)
    for right in (1, 1, 0):
        rules.turn(ctypes.byref(game), right)
    assert game.turns == 2
    headings = []
    for _ in range(3):
        step(rules, game)
        headings.append(game.heading)
    assert headings == [DOWN, LEFT, LEFT]
    assert game.state == RUNNING


@host
def test_moving_and_growing(rules):
    game = game_of([(5, 7), (4, 7), (3, 7)], RIGHT, food=(7, 7))
    changed = step(rules, game)
    assert (changed.head, changed.neck, changed.tail, changed.food) == (cell(6, 7), cell(5, 7), cell(3, 7), NO_CELL)
    assert game.snake() == [cell(6, 7), cell(5, 7), cell(4, 7)]
    changed = step(rules, game, number=99)
    assert changed.tail == NO_CELL and changed.food == game.food
    assert game.snake() == [cell(7, 7), cell(6, 7), cell(5, 7), cell(4, 7)]
    assert (game.length, game.eaten) == (4, 1)
    assert game.food not in game.snake()


@host
@pytest.mark.parametrize(("cells", "heading"), [
    ([(19, 5), (18, 5)], RIGHT), ([(0, 5), (1, 5)], LEFT), ([(5, 0), (5, 1)], UP), ([(5, 13), (5, 12)], DOWN)])
def test_the_wall_ends_the_game(rules, cells, heading):
    game = game_of(cells, heading, food=(10, 10))
    step(rules, game)
    assert game.state == OVER


@host
def test_the_snake_ends_the_game_but_its_tail_gets_out_of_the_way(rules):
    ring = [(5, 5), (6, 5), (6, 6), (5, 6)]  # head at 5,5, tail below it
    game = game_of(ring, LEFT)
    rules.turn(ctypes.byref(game), 0)  # heading west, left is south: into the cell the tail leaves now
    step(rules, game)
    assert game.state == RUNNING and game.snake()[0] == cell(5, 6)
    game = game_of([*ring, (4, 6)], LEFT)  # one longer: that cell stays occupied
    rules.turn(ctypes.byref(game), 0)
    step(rules, game)
    assert game.state == OVER


@host
@pytest.mark.parametrize("length", [3, 50, CELLS - 3, CELLS - 1])
def test_food_is_never_on_the_snake(rules, length):
    order = [(x if y % 2 == 0 else COLUMNS - 1 - x, y) for y in range(ROWS) for x in range(COLUMNS)]
    game = game_of(order[:length], RIGHT)
    found = {rules.free_cell(ctypes.byref(game), n) for n in range(3000)}
    assert not found & set(game.snake())
    assert all(at < CELLS for at in found)
    assert len(found) > min(CELLS - length, 50) // 2  # and it does not always land on the same few cells


@host
def test_a_full_board_ends_the_game(rules):
    order = [(x if y % 2 == 0 else COLUMNS - 1 - x, y) for y in range(ROWS) for x in range(COLUMNS)]
    # The snake fills everything but the last cell of the zigzag, which holds the food.
    game = game_of(list(reversed(order[:-1])), LEFT, food=order[-1])
    step(rules, game)
    assert (game.state, game.length, game.food) == (OVER, CELLS, NO_CELL)


@host
def test_many_random_games_stay_whole(rules):
    chance = random.Random(1)
    game = Game()
    eaten = 0
    for _ in range(300):
        rules.reset(ctypes.byref(game), chance.getrandbits(32))
        game.state = RUNNING
        while game.state == RUNNING:
            turn = snake_play.choose({"snake": game.snake(), "food": game.food, "heading": game.heading})
            if chance.random() < 0.05:
                turn = chance.choice((1, 3))
            if turn:
                rules.turn(ctypes.byref(game), turn == 1)
            step(rules, game, chance.getrandbits(32))
            body = game.snake()
            assert len(set(body)) == len(body) == 3 + game.eaten
            assert all(abs(a % COLUMNS - b % COLUMNS) + abs(a // COLUMNS - b // COLUMNS) == 1 for a, b in zip(body, body[1:]))
            assert game.food == NO_CELL or game.food not in body
        eaten += game.eaten
    assert eaten > 3000


# ---- in the emulator -----------------------------------------------------------------------------------------


def rgb(red, green, blue):
    return (*((v >> 3) << 3 | v >> 5 for v in (red, green, blue)), 255)


FIELD, BODY, HEAD, FOOD, WALLS = rgb(32, 48, 48), rgb(80, 200, 96), rgb(184, 248, 112), rgb(248, 96, 72), rgb(112, 128, 168)


def check_screen(picture, game):
    """The whole board on the screen says what the game says. See-through anywhere: something was emptied and not painted."""
    assert picture.getextrema()[3] == (255, 255), ("holes", game["steps"])
    for x, y in ((0, 64), (975, 751), (500, 66), (2, 400)):
        assert picture.getpixel((x, y)) == WALLS, (game["steps"], x, y)
    for at in range(CELLS):
        x, y = 8 + at % COLUMNS * 48, 72 + at // COLUMNS * 48
        if game["state"] == OVER and 208 - 48 < x < 976 - 208 and 318 - 48 < y < 318 + 160:
            continue  # under the words
        middle = HEAD if at == game["snake"][0] else BODY if at in game["snake"] else FOOD if at == game["food"] else FIELD
        assert picture.getpixel((x + 24, y + 24)) == middle, (game["steps"], at % COLUMNS, at // COLUMNS)
        assert picture.getpixel((x + 1, y + 1)) == FIELD, (game["steps"], at % COLUMNS, at // COLUMNS)


def started(tmp_path):
    screen = demo.Screen(EMU, FIRMWARE, tmp_path / "run")
    code, symbols = demo.build(TOOLS, tmp_path / "build", FOLDER / "snake.c")
    screen.__enter__()
    screen.put_in(code, symbols)
    screen.open_menu()
    screen.run(500)
    return screen, demo.area_of(code, symbols), symbols


@emulator
def test_a_game_played_with_the_buttons_only(tmp_path):
    screen, area, symbols = started(tmp_path)
    asked, seen = [], []
    ask = screen.ask
    screen.ask = lambda op, **fields: (asked.append(op), ask(op, **fields))[1]

    def look(game):
        picture = screen.picture(area)
        check_screen(picture, game)
        seen.append(game)

    try:
        game = snake_play.play(screen, symbols, 10, look)
        assert "write_mem" not in asked and "key" in asked  # the player changes the game through the buttons only
        assert game["state"] == OVER and game["eaten"] >= 10
        assert len(game["snake"]) == 3 + game["eaten"]
        assert [g["steps"] for g in seen[:-1]] == list(range(len(seen) - 1))
        assert len({g["food"] for g in seen}) > game["eaten"] // 2

        # A button begins a new game, which waits.
        screen.press("up")
        again = snake_play.state(screen, symbols)
        assert (again["state"], again["eaten"], len(again["snake"])) == (READY, 0, 3)
        check_screen(screen.picture(area), again)

        # The menu closed and opened again: all of the game is painted again.
        screen.press("back")
        screen.run(3000)
        assert screen.ask("state")["record"]["ui"] == 0x10
        screen.open_menu()
        screen.run(500)
        check_screen(screen.picture(area), snake_play.state(screen, symbols))
        screen.take_out()
        assert screen.picture(area).getbbox() is None
    finally:
        screen.__exit__()


@emulator
def test_the_same_buttons_give_the_same_game(tmp_path):
    games = []
    for name in ("one", "two"):
        screen, _, symbols = started(tmp_path / name)
        try:
            games.append(snake_play.play(screen, symbols, 2, lambda game: None))
        finally:
            screen.__exit__()
    assert games[0] == games[1]
