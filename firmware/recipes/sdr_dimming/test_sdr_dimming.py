"""SDR dimming in the emulator, stock against patched. Build first:

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/sdr_dimming/patch.toml --skip-flash
    poetry run pytest firmware/recipes/sdr_dimming/test_sdr_dimming.py
"""
import importlib.util
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from harness import images  # noqa: E402

_spec = importlib.util.spec_from_file_location("sdr_dimming_scenario", HERE / "scenario.py")
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)
dev = sc.dev

LEVELS = [1792, 8192, 20480]


@pytest.fixture(scope="module")
def runs():
    with images(["sdr-dimming"]) as opener:
        out = {}
        for tag in ("stock", "patched"):
            d = dev.Device(opener(tag))
            out[tag] = {m: sc.frames(d, w) for m, w in (("off", 0), ("accurate", dev.ACCURATE), ("deep", dev.DEEP))}
            out[tag]["levels"] = sc.brightness_levels(d, dev.ACCURATE, LEVELS)
            out[tag]["full"] = sc.brightness_levels(d, 0, LEVELS)
        yield out


def test_unset_is_stock(runs):
    assert runs["patched"]["off"] == runs["stock"]["off"]
    assert runs["patched"]["full"] == runs["stock"]["full"]


def test_stock_sdr_does_not_dim(runs):
    stock = runs["stock"]["accurate"]
    assert stock["to_black"][-1] == stock["off_white"][-1] == stock["one_zone"][-1]


@pytest.mark.parametrize("mode", ["accurate", "deep"])
def test_never_above_stock(runs, mode):
    stock, patched = runs["stock"][mode], runs["patched"][mode]
    for step, packets in patched.items():
        if step in ("hdr_window", "hdr_black"):
            # HDR starts from another temporal-filter history (the filter ran in SDR): stock limits, same end.
            assert all(max(p) <= 100 and sum(p) * 16 <= 190080 for p in packets), step
            assert packets[-1] == stock[step][-1], step
            continue
        for s, p in zip(stock[step], packets):
            assert all(a <= b for a, b in zip(p, s)), step
    for s, p in zip(runs["stock"]["levels"], runs["patched"]["levels"]):
        assert all(a <= b for a, b in zip(p, s))


@pytest.mark.parametrize("mode", ["accurate", "deep"])
def test_dimming(runs, mode):
    run = runs["patched"][mode]
    full = run["off_white"][-1][0]
    assert full > 0
    assert set(run["white"][-1]) == {full} and set(run["grey"][-1]) == {full} and set(run["low"][-1]) != {0}
    black = run["to_black"]
    assert set(black[-1]) == {0} and set(run["near_black"][-1]) == {0}
    for a, b in zip(black, black[1:]):  # a fall of one step per update
        assert all(x - y in (0, 1) for x, y in zip(a, b))
    radius = 2 if mode == "accurate" else 1
    lit = run["one_zone"][0]  # the rise is immediate
    for z, byte in enumerate(lit):
        distance = max(abs(z % dev.ZX - 12), abs(z // dev.ZX - 8))
        if distance <= radius:
            assert byte == full, (z, byte)
        elif distance == radius + 1:
            assert 0 < byte < full
        else:
            assert byte == 0


@pytest.mark.parametrize("mode", ["accurate", "deep"])
def test_leaves_stock_alone(runs, mode):
    stock, patched = runs["stock"][mode], runs["patched"][mode]
    # A menu, switching off and HDR (thermal fallback included) give stock's packets.
    assert patched["menu_black"][1:] == stock["menu_black"][1:]
    assert patched["off_again"][1:] == stock["off_again"][1:]
    for step in ("hdr_window", "hdr_black", "hdr_fallback"):
        assert patched[step][-1] == stock[step][-1], step
    assert patched["hdr_fallback"] == stock["hdr_fallback"]
