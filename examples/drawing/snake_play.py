"""EMULATOR ONLY: the Snake of snake.c plays itself in the emulator, and a film of it is saved.

    poetry run python examples/drawing/snake_play.py FILE --out out/snake.gif --free-letters

FILE is Dell's update file for the UP2718Q, version M2T102, or a full dump of your own monitor with that
version. It is only read. The player reads the game from the emulator's memory and does nothing but press
the Up and Down buttons. It stops steering after enough bites, so the game ends at a wall or at the snake.

The letters come from FILE and are Dell's. --free-letters puts letters of the font Roboto into a temporary copy
of FILE, as scripts/gen_font_pictures.py does for the other pictures; the copy is deleted at the end.
"""
import argparse
import struct
import sys
import tempfile
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import demo  # noqa: E402

COLUMNS, ROWS = 20, 14  # as in snake_game.h
CELLS = COLUMNS * ROWS
READY, RUNNING, OVER = range(3)
LAYOUT = f"<{CELLS}H4H5B3xI"  # struct snake; the processor keeps numbers little-endian
MOVES = ((0, -1), (1, 0), (0, 1), (-1, 0))  # up, right, down, left
BUTTONS = {3: "up", 1: "down"}  # quarter turns clockwise: left is the Up button, right is Down
POLL_MS = 10
HOLD_MS = 60  # how long a button is held; shorter presses were sometimes not seen


def state(screen, symbols):
    values = struct.unpack(LAYOUT, screen.memory(symbols["game"], struct.calcsize(LAYOUT)))
    body = values[:CELLS]
    newest, length, food, eaten, heading, what, turns, _, _, steps = values[CELLS:]
    snake = [body[(newest - i) % CELLS] for i in range(length)]  # head first
    return {"snake": snake, "food": food, "eaten": eaten, "heading": heading, "state": what, "turns": turns, "steps": steps}


def beside(cell, heading):
    """The neighbour of a cell, or None at the wall."""
    x, y = cell % COLUMNS + MOVES[heading][0], cell // COLUMNS + MOVES[heading][1]
    return y * COLUMNS + x if 0 <= x < COLUMNS and 0 <= y < ROWS else None


def distances(start, blocked):
    found, queue = {start: 0}, deque([start])
    while queue:
        cell = queue.popleft()
        for heading in range(4):
            to = beside(cell, heading)
            if to is not None and to not in blocked and to not in found:
                found[to] = found[cell] + 1
                queue.append(to)
    return found


def choose(game):
    """Quarter turns for the next step: 0 ahead, 1 right, 3 left. The shortest way to the food that leaves room."""
    best, choice = None, 0
    for turn in (0, 1, 3):
        heading = (game["heading"] + turn) % 4
        to = beside(game["snake"][0], heading)
        if to is None:
            continue
        eats = to == game["food"]
        stays = game["snake"] if eats else game["snake"][:-1]
        if to in stays:
            continue
        reached = distances(to, set(stays))
        cramped = len(reached) <= len(stays)
        score = (cramped, -len(reached) if cramped else 0, reached.get(game["food"], CELLS), turn != 0)
        if best is None or score < best:
            best, choice = score, turn
    return choice


def play(screen, symbols, bites, seen):
    """Play one game from the start screen. seen(game) is called once the picture of each step is on the screen."""
    game = state(screen, symbols)
    if game["state"] != READY:
        raise SystemExit("The game does not wait to begin.")
    seen(game)
    # The first press starts the game. It is also the first turn, so take the better of the two.
    turn = choose(game) or 3
    done, heading = 0, game["heading"]
    while game["state"] != OVER:
        if turn:
            screen.ask("key", key=BUTTONS[turn], action="down")
            screen.run(HOLD_MS)
            screen.ask("key", key=BUTTONS[turn], action="up")
        heading = (heading + turn) % 4
        for _ in range(200):
            game = state(screen, symbols)
            if game["steps"] > done or game["state"] == OVER:
                break
            screen.run(POLL_MS)
        else:
            raise SystemExit("The game stands still.")
        if game["steps"] != done + 1 or game["heading"] != heading:
            raise SystemExit(f"Step {game['steps']}: a press was not seen in time.")
        done = game["steps"]
        screen.run(POLL_MS)  # until the picture is painted
        seen(game)
        turn = choose(game) if game["eaten"] < bites else 0  # enough: hands off
        if game["steps"] > 2000:
            raise SystemExit("The game does not end.")
    return game


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="the film to write, a .gif")
    parser.add_argument("--still", type=Path, help="also write one picture, taken late in the game")
    parser.add_argument("--bites", type=int, default=10, help="pieces to eat before the player stops steering (10)")
    parser.add_argument("--speed", type=float, default=2.5, help="playback speed of the film against emulated time (2.5)")
    parser.add_argument("--width", type=int, default=732, help="width of the pictures in pixels (732)")
    parser.add_argument("--free-letters", action="store_true", help="letters of Roboto instead of those in FILE")
    parser.add_argument("--emu", type=Path, default=demo.volume.EMU)
    parser.add_argument("--tools", type=Path, default=demo.volume.TOOLS)
    options = parser.parse_args()
    demo.volume.require(parser, options.file, options.emu)
    from PIL import Image

    print("EMULATOR ONLY. Never tried on a monitor. No firmware file is written.", flush=True)
    frames, times = [], []
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        image = options.file.resolve()
        if options.free_letters:
            sys.path.insert(0, str(HERE.parents[1] / "scripts"))
            import gen_font_pictures

            image = work / "emulator-only.dat"
            gen_font_pictures.changed_file(options.file, image)
        with demo.Screen(options.emu, image, work / "run") as screen:
            demo.volume.require(parser, tools=options.tools)
            code, symbols = demo.build(options.tools, work / "build", HERE / "snake.c")
            area = demo.area_of(code, symbols)
            screen.put_in(code, symbols)
            screen.open_menu()
            screen.run(500)

            def seen(game):
                picture = demo.on_grey(screen.picture(area))
                size = (options.width, round(options.width * picture.height / picture.width))
                frames.append((picture.resize(size, Image.Resampling.LANCZOS), game))
                times.append(screen.ask("state")["record"]["tick"])

            game = play(screen, symbols, options.bites, seen)
            screen.take_out()

    # Each picture stays as long as it did in the emulator, divided by --speed; the first and the last longer, to be read.
    spans = [b - a for a, b in zip(times, times[1:])]
    shown = [800] + [max(20, round(span / options.speed / 10) * 10) for span in spans[1:]] + [2500]
    colours = frames[-2][0].quantize(64)  # one palette for all, so that unchanged parts stay small in the file
    pictures = [picture.quantize(palette=colours, dither=Image.Dither.NONE) for picture, _ in frames]
    options.out.parent.mkdir(parents=True, exist_ok=True)
    pictures[0].save(options.out, save_all=True, append_images=pictures[1:], duration=shown, loop=0, optimize=True)
    if options.still:
        options.still.parent.mkdir(parents=True, exist_ok=True)
        late = next(p for p, g in frames if g["eaten"] >= options.bites - 1)
        late.save(options.still, optimize=True)
    print(f"{options.out}: {game['eaten']} bites, length {len(game['snake'])}, {game['steps']} steps, "
          f"{(times[-1] - times[0]) / 1000:.1f} s emulated, film {sum(shown) / 1000:.1f} s at {options.speed:g}x")


if __name__ == "__main__":
    main()
