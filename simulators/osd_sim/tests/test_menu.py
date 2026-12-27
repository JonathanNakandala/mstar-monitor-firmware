"""Buttons, drawing and edits on the made-up monitor. No firmware file is needed."""

from __future__ import annotations

import pytest

from osd_sim import bars, canvas, edit, paint, placement, state, view
from osd_sim.menu import Menu
from osd_sim.resources import Resources
from osd_sim.tables import Tables
from osd_sim.tests import made_up

BLACK, GREY, BLUE = (0, 0, 0), *(canvas.rgb(c) for c in (made_up.GREY, made_up.BLUE))


@pytest.fixture
def res():
    return Resources(made_up.Image())


def pressed(res, buttons: str, **monitor) -> tuple[Menu, list[str]]:
    menu = Menu(res, state.Monitor(**monitor))
    return menu, [menu.press(b) for b in buttons.split()]


def test_tables_are_read_and_written_back():
    program = made_up.program()
    tables = Tables(program)
    assert [p.n_windows for p in tables.pages[1:]] == [made_up.WINDOWS, 1, 1, 3, 1, 1]
    assert tables.pack() == program
    assert tables.neighbours(1, 45) == (63, 54, 45, 45)
    assert tables.actions(1, 45)[36] == 0x2A7


@pytest.mark.parametrize("damage", [lambda p: p[: len(p) // 2], lambda p: bytes(len(p)), lambda p: b"\xff" * len(p)])
def test_other_programs_are_refused(damage):
    with pytest.raises(ValueError, match="does not hold the Dell UP2718Q's menu tables"):
        Tables(damage(made_up.program()))


def test_buttons(res):
    _, said = pressed(res, "ok down ok ok down ok down ok down back back")
    assert said == ["the menu opens", "Picture: to 'Shape'", "Shape: opens, at 'Aspect'", "Aspect: opens", "Wide: to 'Auto'",
                    "Auto: chosen", "Aspect: to 'Sharp'", "Sharp: opens", "Sharp: 60%", "Sharp: back to 'Sharp'",
                    "Sharp: back to 'Shape'"]


def test_a_choice_is_kept_and_shown(res):
    menu, _ = pressed(res, "ok down ok ok down ok")
    before = Menu(res)
    for b in "ok down ok".split():
        before.press(b)
    n, where, _ = canvas.difference(view.picture(before), view.picture(menu))
    assert n and where[0] >= 954, "only the column of current values may change"


def test_brightness_bar_follows_the_value(res):
    menu, said = pressed(res, "ok ok")
    lengths = []
    for _ in range(3):
        picture = view.picture(menu)
        lengths.append(sum(picture.pixel(x, 205)[:3] == canvas.rgb(made_up.FOCUSED) for x in range(600, 1000)))
        said.append(menu.press("up"))
    assert said[2:] == ["Brightness: 74%", "Brightness: 73%", "Brightness: 72%"]
    assert lengths[0] > lengths[1] > lengths[2] > 200


def test_values_stop_at_their_limits():
    low, high = bars.limits(bars.TIMER)
    assert bars.changed(bars.TIMER, high, 1) == high and bars.changed(bars.TIMER, low, -1) == low
    assert bars.changed(bars.TIMER, low, 1) > low


def test_hdr_takes_brightness_away(res):
    _, plain = pressed(res, "ok ok")
    menu, hdr = pressed(res, "ok ok", smart_hdr=True, hdr_signal=True)
    assert plain[-1].endswith("'Brightness'") and hdr[-1].endswith("'Contrast'")
    assert 0x7F in menu.disabled()


def test_focus_is_drawn(res):
    menu, _ = pressed(res, "ok")
    first = view.picture(menu)
    menu.press("down")
    second = view.picture(menu)
    at = lambda p, y: p.pixel(5, y)[:3]  # noqa: E731
    assert (at(first, 120), at(first, 175)) == (GREY, BLACK)
    assert (at(second, 120), at(second, 175)) == (BLACK, GREY)


def test_languages_fall_back_to_english(res):
    assert (res.text(1, 2), res.text(1, 3)) == ("Imagen ", "Shape")
    assert Menu(res, language=1).label(45) == "Imagen "


def test_recolour_changes_the_picture_and_the_patch(res):
    after = res.copy()
    assert edit.recolour(after, 0x333333, 0x224466) == 2
    n, _, _ = canvas.difference(*(view.picture(pressed(r, "ok")[0]) for r in (res, after)))
    assert n > 100_000
    text = edit.patch(res, after, "blue", "none")
    assert 'target = "app"' in text and 'target = "0820"' not in text
    assert edit.recolour(res, 0x123456, 0) == 0


def test_move_shifts_what_the_window_draws(res):
    after = res.copy()
    edit.move(after, 1, 46, dx=20)
    before, moved = (view.picture(pressed(r, "ok")[0]) for r in (res, after))
    assert before.crop(81, 110, 100, 55).buf == moved.crop(101, 110, 100, 55).buf != bytes(4 * 100 * 55)


def test_reword_keeps_the_length(res):
    after = res.copy()
    edit.reword(after, 0, 3, "Blobs")
    assert (after.text(0, 3), res.text(0, 3)) == ("Blobs", "Shape")
    assert 'target = "0820"' in edit.patch(res, after, "words", "none")
    with pytest.raises(ValueError, match="5 characters"):
        edit.reword(after, 0, 3, "Longer")
    with pytest.raises(ValueError, match="another language"):
        edit.reword(after, 1, 3, "Forma")
    with pytest.raises(ValueError, match="nothing was changed"):
        edit.patch(res, res.copy(), "none", "none")


def test_paste_beside_the_picture_changes_nothing():
    cv = canvas.solid(4, 4, (10, 20, 30))
    before = bytes(cv.buf)
    for x, y in ((9, 0), (-9, 0), (0, 9), (0, -9)):
        cv.paste(canvas.solid(3, 3, (200, 0, 0)), x, y)
    assert bytes(cv.buf) == before
    cv.paste(canvas.solid(3, 3, (200, 0, 0)), 3, 3)
    assert cv.pixel(3, 3)[:3] == (200, 0, 0) and cv.pixel(2, 3)[:3] == (10, 20, 30)


def test_text_is_centred(res):
    font = res.font(5, 0)
    cv = canvas.Canvas(100, 20)
    paint.draw_text(cv, res, "Off", font, (0, 0, 100, 20), 0xFFFFFFFF, 2, 0)
    used = [x for x in range(100) if any(cv.pixel(x, y)[3] for y in range(20))]
    assert used and abs(used[0] - (99 - used[-1])) <= 2


def test_places_on_the_screen(res):
    tree = paint.Tree(res.tables.places[0])
    x, y = placement.of_menu(tree)
    assert x + 1330 <= 3840 and y + 632 <= 2160 and x > 1920 and y > 1080
    assert (view.screen(pressed(res, "ok")[0]).w, view.screen(pressed(res, "ok")[0], placement.TURNED).w) == (960, 540)
