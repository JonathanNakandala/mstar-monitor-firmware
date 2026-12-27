"""The second renderer, on short logs made by hand."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from osd_sim import emulator_log
from osd_sim.resources import TextAndPictures
from osd_sim.tests import made_up

ROOT = Path(__file__).resolve().parents[3]
RED, GREEN, KEY = 0xFFF80000, 0xFF00FC00, 0xFF080800


def fill(rect, colour) -> dict:
    return {"op": "draw", "rect": rect, "type": 2, "rec": struct.pack("<I", colour).hex()}


def shown(i, rect, parent=0) -> list[dict]:
    return [{"op": "geom", "hwnd": i, "parent": parent, "rect": rect}, {"op": "show", "hwnd": i, "on": True}]


def play(*entries, **more):
    return emulator_log.play(entries, TextAndPictures(made_up.Image()), size=(40, 30), **more)


def test_hidden_windows_uncover_what_is_below():
    top = [*shown(1, [0, 0, 20, 20]), fill([0, 0, 20, 20], RED), *shown(2, [5, 5, 10, 10], 1), fill([5, 5, 10, 10], GREEN)]
    picture = play(*top)
    red, green = picture.pixel(1, 1), picture.pixel(6, 6)
    assert red[0] > 200 > 10 > red[1] and green[1] > 200 > 10 > green[0]
    assert picture.pixel(30, 25) == (0, 0, 0, 0)
    assert play(*top, {"op": "show", "hwnd": 2, "on": False}).pixel(6, 6) == red


def test_children_follow_a_moved_parent():
    log = [*shown(1, [0, 0, 20, 20]), *shown(2, [5, 5, 4, 4], 1), fill([5, 5, 4, 4], GREEN), {"op": "move", "hwnd": 1, "x": 10, "y": 8}]
    picture = play(*log)
    assert picture.pixel(15, 13)[1] > 200 and picture.pixel(5, 5)[3] == 0


def test_key_colour_is_see_through():
    log = [*shown(1, [0, 0, 20, 20]), fill([0, 0, 20, 20], KEY)]
    assert play(*log).pixel(3, 3) == (0, 0, 0, 0)
    assert play(*log, see_through=False).pixel(3, 3) == (*emulator_log.KEY, 255)


def test_a_hidden_buffer_shows_only_what_is_copied():
    copy = {"op": "present", "rect": [0, 0, 10, 10]}
    log = [fill([0, 0, 20, 20], RED), copy]
    picture = play(*log)
    assert picture.pixel(9, 9)[0] > 200 and picture.pixel(10, 10)[3] == 0
    erase = {"op": "clear", "buffer": 0, "argb": KEY, "rect": [0, 0, 5, 5]}
    assert play(*log, erase).pixel(1, 1)[0] > 200, "not copied yet"
    picture = play(*log, erase, copy)
    assert picture.pixel(1, 1)[3] == 0 and picture.pixel(6, 6)[0] > 200
    assert play(*log, erase | {"buffer": 2}).pixel(1, 1)[3] == 0


def block(rect, first, last, style, kind=2) -> dict:
    record = struct.pack("<III", first, last, style).ljust(12 if kind == 2 else 24, b"\0")
    return {"op": "draw", "rect": rect, "type": kind, "rec": record.hex()}


def test_gradients_match_the_emulator():
    black, white = 0xFF000000, 0xFFFFFFFF
    log = [block([0, 0, 8, 2], black, white, 2), block([8, 0, 8, 2], black, white, 0x16, 5),
           block([0, 2, 8, 6], black, white, 4), block([8, 2, 6, 6], black, white, 0x64)]
    picture = play(*log)
    # The same numbers as in emulator-rs/crates/emu-osd/tests/synthetic.rs.
    places = {(0, 1): 0, (1, 1): 33, (7, 1): 255, (8, 0): 0, (11, 0): 255, (12, 0): 255, (15, 0): 0, (0, 2): 0, (7, 2): 0,
              (3, 4): 99, (7, 7): 255, (8, 2): 0, (13, 2): 123, (8, 7): 123}
    assert {at: picture.pixel(*at)[0] for at in places} == places
    assert emulator_log.gradients(log) == 4
    wide = play(block([0, 0, 12, 4], black, white, 0x64))
    assert wide.pixel(11, 0)[0] == 231, "the longer side gets nearly all of the change"


def test_what_is_not_a_gradient():
    blue, white = 0xFF0000FF, 0xFFFFFFFF
    round_corners = block([0, 4, 8, 1], blue, white, 4, 5)
    round_corners["rec"] = "".join((round_corners["rec"][:32], "01000000", "0001", "0000"))
    log = [block([0, 0, 8, 1], blue, white, 1), block([0, 1, 8, 1], blue, blue, 2), block([0, 2, 8, 1], blue, white, 1, 5),
           block([0, 3, 8, 1], 0, white, 2), round_corners]
    picture = play(*log)
    assert [picture.pixel(7, y) for y in range(5)] == [(0, 0, 255, 255)] * 3 + [(0, 0, 0, 0)] * 2
    assert emulator_log.gradients(log) == 0


def test_the_idle_state_wipes_the_menu():
    names = []
    log = [*shown(1, [0, 0, 20, 20]), fill([0, 0, 20, 20], RED), {"op": "mark", "label": "off", "ui": 9}]
    last = play(*log, on_mark=lambda name, p: names.append((name, p.pixel(1, 1)[3])), idle=(2, 9))
    assert names == [("off", 255)] and last.pixel(1, 1)[3] == 0
    assert play(*log, idle=(0x10,)).pixel(1, 1)[3] == 255


def test_texts_and_pictures():
    word = {"op": "draw", "rect": [0, 0, 40, 20], "type": 3, "rec": struct.pack("<BBHIBBB", 5, 0, 3, RED, 1, 0, 0).ljust(12, b"\0").hex()}
    picture = {"op": "draw", "rect": [0, 22, 3, 1], "type": 4, "rec": struct.pack("<H", 5).hex()}
    out = play(*shown(1, [0, 0, 40, 30]), word, picture)
    assert any(out.pixel(x, y)[0] > 200 for x in range(40) for y in range(20))
    assert [out.pixel(x, 22)[3] for x in range(3)] == [255, 255, 0]


@pytest.mark.parametrize("change, message", [({"schema": "x"}, "full drawing log"), ({"detail": "short"}, "full drawing log"),
                                             ({"board": "other"}, "only logs of")])
def test_other_logs_are_refused(change, message):
    log = {"schema": emulator_log.SCHEMA, "detail": "full", "board": "dell-up2718q"}
    assert emulator_log.resources_for(log, made_up.Image())
    with pytest.raises(ValueError, match=message):
        emulator_log.resources_for(log | change, made_up.Image())


def test_idle_states_are_those_of_the_emulator():
    for board, states in emulator_log.IDLE.items():
        if board == "dell-up2718q":
            continue  # built into the emulator, without a file
        known = json.loads((ROOT / "emulator-rs" / "data" / "osd" / f"{board}.json").read_text(encoding="utf-8"))["state"]["idle_ui"]
        assert states == (tuple(known) if isinstance(known, list) else (known,)), board


def test_the_other_dell_has_its_pictures_elsewhere():
    log = {"schema": emulator_log.SCHEMA, "detail": "full", "board": "dell-up3218k"}
    assert emulator_log.resources_for(log, made_up.Image(0x811, 0x821)).text(0, 3) == "Shape"
