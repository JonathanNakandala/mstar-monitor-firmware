"""Finer backlight steps in the emulator, stock against patched, alone and with sdr_dimming. Build both first:

    for n in led_steps sdr_dimming; do
        poetry run python -I compiler/patchkit/patch.py firmware/recipes/$n/patch.toml --skip-flash
    done
    poetry run pytest firmware/recipes/led_steps/test_led_steps.py
"""
import importlib.util
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sdr_dimming"))
from harness import images  # noqa: E402

_spec = importlib.util.spec_from_file_location("led_steps_scenario", HERE / "scenario.py")
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)
dev = sc.dev

BUDGET = 190080


@pytest.fixture(scope="module")
def runs():
    with images(["led-steps"]) as opener:
        out = {}
        for tag in ("stock", "patched"):
            d = dev.Device(opener(tag))
            out[tag] = {"off": sc.sends(d, 0), "on": sc.sends(d, dev.STEPS)}
            out[tag]["held"] = sc.held(d, dev.STEPS)
        yield out


def test_unset_is_stock_and_the_model_of_stock_holds(runs):
    assert runs["patched"]["off"] == runs["stock"]["off"] == runs["stock"]["on"]
    for case, (zones, level, packet) in runs["stock"]["off"].items():
        if case == "test_mode":
            continue
        assert packet == [d >> 4 for d in dev.stock_duty(zones, level)], case


def test_limits(runs):
    for case, (zones, level, packet) in runs["patched"]["on"].items():
        if case == "test_mode":
            continue
        duty = dev.stock_duty(zones, level)
        stock = runs["stock"]["off"][case][2]
        assert max(packet) <= 100, case
        assert all(b in (s, s + 1) and b <= (d + 15) >> 4 for b, s, d in zip(packet, stock, duty)), case
        assert sum(packet) * 16 <= sum(duty) <= BUDGET, case
        assert all(b == 0 for b, d in zip(packet, duty) if d < 16), case
        assert [b == 0 for b in packet] == [s == 0 for s in stock], case


def test_thermal_fallback_and_test_mode_are_stock(runs):
    for case in ("fallback", "test_mode"):
        assert runs["patched"]["on"][case] == runs["stock"]["off"][case], case


def test_more_levels(runs):
    levels = {tag: [sum(runs[tag]["on"][f"sdr_{x}"][2]) / dev.N for x in sc.SDR_LEVELS] for tag in runs}
    assert all(a <= b for a, b in zip(levels["patched"], levels["patched"][1:]))
    assert len(set(levels["stock"])) <= 32 < 70 <= len(set(levels["patched"]))
    for x, mean in zip(sc.SDR_LEVELS, levels["patched"]):
        duty = dev.stock_duty([sc.FULL] * dev.N, x)[0]
        assert 0 <= duty / 16 - mean < 0.26 or duty < 16, x


def test_choice_reaches_the_leds_while_stock_holds_them(runs):
    stock, patched = runs["stock"]["held"], runs["patched"]["held"]
    assert len({tuple(p) for p in stock}) == 1
    assert patched[2] != stock[2] and patched[2] == patched[4]
    assert patched[5:] == stock[5:]


def test_with_sdr_dimming():
    with images(["sdr-dimming", "led-steps"]) as opener:
        stock, both = dev.Device(opener("stock")), dev.Device(opener("patched"))
        full = stock.frame([255] * dev.N)
        both.word(dev.DIM_WORD, dev.ACCURATE)
        both.word(dev.STEPS_WORD, dev.STEPS)
        for peaks in ([255] * dev.N, [0] * dev.N, dev.box(10, 6, 4, 4), [0] * dev.N):
            for packet in both.run(peaks, 40):
                assert all(b <= s + 1 for b, s in zip(packet, full))
                assert sum(packet) * 16 <= BUDGET  # stock truncates 495 to byte 30; the mix may average 30.9
        assert set(packet) == {0}
