"""Dimming algorithms behind one interface, for `score.py`.

To add one: subclass `Algorithm` (or an existing candidate), override `target`, `temporal` or
`output`, and decorate with `@register(name, tier, needs)`. All of this is original code; only the
stock stages reproduce the firmware.

    target(stats)  -> zone map wanted for this picture, 0..0xFF00, shape (16, 24)
    temporal(z)    -> zone map after filtering over time (keeps state)
    output(z)      -> LED duty 0..1600 after curve, power limit and quantisation
"""

import numpy as np

from . import algorithm as fw_alg
from .algorithm import ZONES_X, ZONES_Y, Params
from .optics import PITCH, Optics, weights

SUB_X, SUB_Y = 4, 3  # statistics blocks per zone for the finer grid: LDF 96 x 48
MODEL = Optics()  # what an algorithm is allowed to know about the optics
REGISTRY: dict = {}

NORMAL = Params()
VIVID = Params(blend=8, output_curve=1)


def register(name: str, tier: str, needs: str):
    """tier: "stock", "settings" (bytes only), "patch" (small code change) or "routine"."""

    def add(cls):
        cls.name, cls.tier, cls.needs = name, tier, needs
        REGISTRY[name] = cls
        return cls

    return add


class Algorithm:
    """The firmware pipeline. `stats` has `.avg`, `.max` (16x24) and `.sub_avg`, `.sub_max`
    (48x96, bytes)."""

    params = NORMAL
    compensation = False  # raise pixels by backlight^(-1/2.2), estimated with MODEL
    max_gain = np.inf  # limit on that gain

    def __init__(self, firmware):
        self.fw = firmware
        self.p = self.params
        self.filter = fw_alg.TemporalFilter()

    def statistics(self, stats) -> tuple:
        return stats.avg, stats.max

    def target(self, stats) -> np.ndarray:
        p = self.p
        z = fw_alg.blend(*self.statistics(stats), p.blend)
        return fw_alg.spatial_blur(z, p.weights)

    def temporal(self, z: np.ndarray) -> np.ndarray:
        return self.filter.step(z, self.p)

    def blend_toward(self, z: np.ndarray, alpha: np.ndarray) -> np.ndarray:
        """For new temporal filters: the firmware's update with a per-zone alpha, keeping its
        scene-change bypass (the alpha shrinks to 0 as the frame mean jumps)."""
        diff = self.filter.observe(z)
        low, high = self.p.low_th << 8, self.p.high_th << 8
        alpha = alpha * min(max(high - diff, 0), high - low) // (high - low)
        prev = self.filter.previous
        out = (alpha * prev + (256 - alpha) * z + 128) >> 8
        out += np.where(out == prev, np.sign(z - out), 0)
        self.filter.previous = out
        return out

    def curve(self, z: np.ndarray) -> np.ndarray:
        p = self.p
        z = fw_alg.apply_strength(z, p.strength, p.min_clamp)
        table = p.output_curve
        return fw_alg.apply_curve(z, self.fw.output_curves[table] if isinstance(table, int)
                                  else table)

    def output(self, z: np.ndarray) -> np.ndarray:
        z = self.curve(z)
        return fw_alg.led_duty(z + (z >> 8), self.p)[0]

    def step(self, stats) -> np.ndarray:
        return self.output(self.temporal(self.target(stats)))

    def steady(self, stats) -> np.ndarray:
        return self.output(self.target(stats))


class _Vivid:
    params = VIVID


@register("stock-normal", "stock", "-")
class StockNormal(Algorithm):
    pass


@register("stock-vivid", "stock", "-")
class StockVivid(_Vivid, Algorithm):
    pass


# --- settings bytes only ---------------------------------------------------------------------

@register("fade-192-230", "settings", "config +0x34, +0x35")
class Fade(Algorithm):
    params = Params(up=192, down=230)


@register("fade-160-224", "settings", "config +0x34, +0x35")
class FadeFaster(Algorithm):
    params = Params(up=160, down=224)


@register("fade-216-240", "settings", "config +0x34, +0x35")
class FadeMild(Algorithm):
    params = Params(up=216, down=240)


@register("fade-192-240", "settings", "config +0x34, +0x35")
class FadeMiddle(Algorithm):
    params = Params(up=192, down=240)


@register("rise-only-192-246", "settings", "config +0x34")
class RiseOnly(Algorithm):
    params = Params(up=192, down=246)


@register("fade-slew", "settings", "config +0x34, +0x35, +0x38")
class FadeSlew(Algorithm):
    params = Params(up=128, down=200, max_speed=20)


@register("vivid-fade", "settings", "config +0x34, +0x35 (same bytes as fade-192-230)")
class VividFade(_Vivid, Algorithm):
    params = Params(blend=8, output_curve=1, up=192, down=230)


# --- small code patches ----------------------------------------------------------------------

@register("adaptive-fade", "patch", "per-zone alpha ramp in 0x2d9670")
class AdaptiveFade(Algorithm):
    """Each zone's coefficient moves continuously from a slow value for small differences (grain,
    noise) to a fast one for large differences, separately for rise and fall."""

    params = Params(up=192, down=230)
    rise = (232, 128)  # alpha for a small and for a large difference
    fall = (244, 208)
    ramp = (8, 96)  # difference, in zone byte units

    def temporal(self, z):
        prev = self.filter.previous
        x = np.clip((np.abs(z - prev) - (self.ramp[0] << 8)) * 256
                    // ((self.ramp[1] - self.ramp[0]) << 8), 0, 256)
        up = self.rise[0] - (self.rise[0] - self.rise[1]) * x // 256
        down = self.fall[0] - (self.fall[0] - self.fall[1]) * x // 256
        return self.blend_toward(z, np.where(z > prev, up, down))


@register("motion-fade", "patch", "neighbour test in 0x2d9670, 384 B of scratch")
class MotionFade(Algorithm):
    """A zone whose target falls while a neighbour's rises is behind a moving object: let it fall
    fast. Otherwise fall slowly, which hides flicker."""

    params = Params(up=160, down=236)
    moving_down = 160
    threshold = 6 << 8

    def __init__(self, firmware):
        super().__init__(firmware)
        self.last = np.zeros((ZONES_Y, ZONES_X), np.int64)

    def temporal(self, z):
        rose = z - self.last > self.threshold
        self.last = z
        padded = np.pad(rose, 1)
        near = np.zeros_like(rose)
        for dy in range(3):
            for dx in range(3):
                near |= padded[dy : dy + ZONES_Y, dx : dx + ZONES_X]
        alpha = np.where(z > self.filter.previous, self.p.up,
                         np.where(near, self.moving_down, self.p.down))
        return self.blend_toward(z, alpha)


@register("round-duty", "patch", "round instead of truncate before duty >> 4 (0x2395bf)")
class RoundDuty(Fade):
    def output(self, z):
        duty = super().output(z)
        rounded = np.minimum(duty + 8, 1600) & ~15
        return rounded if rounded.sum() <= self.p.budget else duty


@register("dither-duty", "patch", "384 B error accumulator in 0x2395bf")
class DitherDuty(Fade):
    """Carry the four dropped duty bits to the next update."""

    def __init__(self, firmware):
        super().__init__(firmware)
        self.carry = np.zeros((ZONES_Y, ZONES_X), np.int64)

    def output(self, z):
        total = super().output(z) + self.carry
        self.carry = total & 15
        return np.minimum(total & ~15, 1600)

    def steady(self, stats):
        return Fade.output(self, self.target(stats))


@register("limit-keep-peaks", "patch", "power limit in 0x2395bf scales dim zones more")
class KeepPeaks(Fade):
    """Over budget, stock scales every zone alike. Here the cut is taken from each zone in
    proportion to how far it is below the brightest zone, falling back to scaling."""

    def output(self, z):
        z = self.curve(z)
        duty = fw_alg.led_duty(z + (z >> 8), Params(budget=1 << 30))[0]
        excess = int(duty.sum()) - self.p.budget
        if excess <= 0:
            return duty
        room = duty * (duty.max() - duty)
        cut = min(excess / max(float(room.sum()), 1.0), 1 / max(int(duty.max()), 1))
        duty = (duty - cut * room).astype(np.int64)
        total = int(duty.sum())
        return duty if total <= self.p.budget else duty * self.p.budget // total


# --- finer statistics ------------------------------------------------------------------------

def nth_max(sub_max: np.ndarray, n: int) -> np.ndarray:
    """The (n+1)-th largest block maximum in each zone, as 0x2d9842 does with 2E:53 = n."""
    blocks = sub_max.reshape(ZONES_Y, SUB_Y, ZONES_X, SUB_X).swapaxes(1, 2)
    return np.sort(blocks.reshape(ZONES_Y, ZONES_X, -1), axis=2)[:, :, -1 - n]


@register("vivid-2nd-max", "patch",
          "LDF grid 96x48 (config +4, +5) and a register write 2E:53 = 1")
class VividNthMax(VividFade):
    """Noise rejection the firmware already implements: ignore the brightest of 12 blocks."""

    def statistics(self, stats):
        return stats.avg, nth_max(stats.sub_max, 1)


def _tent(sub: int, zones: int, reach: float, flat: float) -> np.ndarray:
    """(zones, blocks): 1 up to `flat` zone pitches from the zone centre, 0 from `reach`."""
    position = (np.arange(zones * sub) + 0.5) / sub
    distance = np.abs(position[None, :] - (np.arange(zones) + 0.5)[:, None])
    return np.clip((reach - distance) / (reach - flat), 0, 1)


class SoftMax(Algorithm):
    """Replaces blend and blur: zone value = maximum over nearby finer blocks of their code times
    a tent weight. A block's influence moves continuously from zone to zone, so a moving object
    does not jump between levels. Two separable passes; the firmware's output curve still
    follows, so it stays comparable with stock."""

    reach, flat = 1.5, 0.4
    peak_share = 0.75  # need = share * block max + (1 - share) * block average

    def __init__(self, firmware):
        super().__init__(firmware)
        self.wx = _tent(SUB_X, ZONES_X, self.reach, self.flat)
        self.wy = _tent(SUB_Y, ZONES_Y, self.reach, self.flat)

    def target(self, stats):
        need = self.peak_share * stats.sub_max + (1 - self.peak_share) * stats.sub_avg
        rows = np.stack([(need * w).max(axis=1) for w in self.wx], axis=1)
        zones = np.stack([(rows * w[:, None]).max(axis=0) for w in self.wy], axis=0)
        return np.rint(zones * 256).astype(np.int64)


@register("soft-max", "routine", "LDF grid 96x48 and a new spatial stage")
class SoftMaxFade(SoftMax):
    params = Params(up=192, down=230)


@register("soft-max-low", "routine", "as soft-max, need weighted towards the block average")
class SoftMaxLow(SoftMax):
    params = Params(up=192, down=230)
    peak_share = 0.35


@register("soft-max-tight", "routine", "as soft-max with a narrower footprint")
class SoftMaxTight(SoftMaxFade):
    reach, flat = 1.15, 0.4


@register("stencil-cover", "routine", "LDF grid 96x48 and an iterative 3x3 solver")
class StencilCover(Algorithm):
    """Spread-aware levels with a fixed 3x3-zone footprint: raise each zone until the blocks near
    it have the light they need, assuming the spread in MODEL."""

    params = Params(up=192, down=230)
    iterations = 3

    def __init__(self, firmware):
        super().__init__(firmware)
        parts = [(1 - MODEL.tail_weight, MODEL.sigma), (MODEL.tail_weight, MODEL.tail_sigma)]
        self.matrix = [(share,
                        weights(ZONES_Y * SUB_Y, ZONES_Y, 135, s * PITCH),
                        weights(ZONES_X * SUB_X, ZONES_X, 160, s * PITCH)) for share, s in parts]
        near_y = _tent(SUB_Y, ZONES_Y, 1.01, 1.0) > 0
        near_x = _tent(SUB_X, ZONES_X, 1.01, 1.0) > 0
        self.near = near_y, near_x

    def light(self, d):
        return sum(s * (wy @ d @ wx.T) for s, wy, wx in self.matrix)

    def target(self, stats):
        need = stats.sub_max / 255.0
        d = np.zeros((ZONES_Y, ZONES_X))
        for _ in range(self.iterations):
            short = np.maximum(need - self.light(d), 0)
            rows = np.stack([short[:, m].max(axis=1) for m in self.near[1]], axis=1)
            worst = np.stack([rows[m].max(axis=0) for m in self.near[0]], axis=0)
            d = np.minimum(d + 0.6 * worst, 1)
        return np.rint(d * 0xFF00).astype(np.int64)

    def curve(self, z):
        return z


# --- pixel compensation ----------------------------------------------------------------------

@register("comp", "routine", "enable compensation, load LUT, give the upsampler a spread profile")
class Comp(Fade):
    compensation = True


@register("comp-capped", "routine", "as comp, table limited to a gain of 1.6")
class CompCapped(Comp):
    max_gain = 1.6


@register("soft-max+comp", "routine", "soft-max and compensation")
class SoftMaxComp(SoftMaxFade):
    compensation = True


@register("soft-max-low+comp", "routine", "soft-max-low and compensation")
class SoftMaxLowComp(SoftMaxLow):
    compensation = True


@register("vivid-fade+comp", "routine", "vivid-fade and compensation")
class VividComp(VividFade):
    compensation = True


@register("motion-fade+comp", "routine", "motion-fade and compensation")
class MotionComp(MotionFade):
    compensation = True
