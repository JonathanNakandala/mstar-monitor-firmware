"""Candidates for a selectable second dimming mode, scored by `video.py`.

All of this is original code on top of the stages in `algorithm.py`. Unless noted each one is
HDR Normal (block average, curve 2) with rise 192 and fall 240. Statistics finer than one block
per zone use 48x48 (2x3 per zone), the largest grid that looks possible on this monitor.
"""

from dataclasses import replace

import numpy as np

from . import algorithm as fw_alg
from . import algorithms as a
from .algorithm import ZONES_X, ZONES_Y, Params, brightness_level16

SUB_X, SUB_Y = 2, 3
FADE = Params(up=192, down=240)
IDEAS: dict = {}


def idea(name: str):
    def add(cls):
        cls.name = name
        IDEAS[name] = cls
        return cls

    return add


def existing(name: str, base: type) -> None:
    IDEAS[name] = base


existing("stock-normal", a.StockNormal)
existing("stock-vivid", a.StockVivid)
existing("fade-192-240", a.FadeMiddle)
existing("rise-only", a.RiseOnly)
existing("motion-fade", a.MotionFade)


class _Fade(a.Algorithm):
    params = FADE


@idea("limit-keep-peaks")
class KeepPeaks(a.KeepPeaks):
    params = FADE


@idea("cut-detect")
class CutDetect(_Fade):
    """Stock skips the filter when the frame MEAN jumps. Here it also skips when the mean of the
    absolute per-zone changes jumps, which catches cuts that leave the mean where it was."""

    low, high = 24 << 8, 56 << 8

    def __init__(self, firmware):
        super().__init__(firmware)
        self.last = None

    def temporal(self, z):
        moved = 0 if self.last is None else int(np.abs(z - self.last).mean())
        self.last = z
        keep = min(max(self.high - moved, 0), self.high - self.low)
        alpha = np.where(z > self.filter.previous, self.p.up, self.p.down)
        return self.blend_toward(z, alpha * keep // (self.high - self.low))


@idea("fast-attack")
class FastAttack(_Fade):
    """A zone whose target rises a lot above its present level is let through almost at once."""

    jump, alpha_fast = 48 << 8, 64

    def temporal(self, z):
        prev = self.filter.previous
        alpha = np.where(z > prev + self.jump, self.alpha_fast,
                         np.where(z > prev, self.p.up, self.p.down))
        return self.blend_toward(z, alpha)


@idea("deadband")
class Deadband(_Fade):
    """Hold a zone while its target is only slightly below its present level."""

    band = 4 << 8

    def temporal(self, z):
        prev = self.filter.previous
        z = np.where((z < prev) & (prev - z < self.band), prev, z)
        return super().temporal(z)


@idea("min-floor-8")
class MinFloor(_Fade):
    params = replace(FADE, min_clamp=8)


@idea("blend-2")
class Blend2(_Fade):
    params = replace(FADE, blend=2)


@idea("coverage-boost")
class Coverage(_Fade):
    """min(block max, K x block average): a zone reaches its maximum once 1/K of it is that
    bright; specks smaller than that stay proportionally dim. Needs only today's statistics."""

    k = 4

    def target(self, stats):
        avg, peak = stats.avg << 8, stats.max << 8
        z = np.maximum(avg, np.minimum(peak, self.k * avg))
        return fw_alg.spatial_blur(z, self.p.weights)


@idea("coverage-boost-2")
class Coverage2(Coverage):
    k = 2


@idea("error-correction")
class ErrorCorrection(_Fade):
    """avg + (d + d*d/255) / 2 with d = max - avg (after Cho and Kwon 2009, as commonly quoted)."""

    def target(self, stats):
        d = stats.max - stats.avg
        code = np.minimum(stats.avg + (d + d * d // 255) // 2, 255)
        return fw_alg.spatial_blur(code << 8, self.p.weights)


@idea("mid-curve")
class MidCurve(_Fade):
    """A backlight curve halfway between Dell's Normal (2) and Vivid (1)."""

    def __init__(self, firmware):
        super().__init__(firmware)
        table = (firmware.output_curves[1] + firmware.output_curves[2]) // 2
        self.p = replace(self.p, output_curve=tuple(int(v) for v in table))


@idea("dark-scene-cap")
class DarkCap(_Fade):
    """In a mostly black frame, limit every zone to a ceiling (less halo, dimmer highlights)."""

    floor, full_at = 0.55, 48  # ceiling share for a black frame; frame mean (of 255) for no cap

    def target(self, stats):
        z = super().target(stats)
        share = self.floor + (1 - self.floor) * min(stats.avg.mean() / self.full_at, 1.0)
        return np.minimum(z, int(share * 0xFF00))


@idea("neighbour-floor")
class NeighbourFloor(_Fade):
    """After the blur, no zone is more than 96/255 below a direct neighbour (Chen 2006)."""

    def target(self, stats):
        return fw_alg.spatial_rings(super().target(stats), (96, 255, 255, 255, 255))


@idea("no-blur")
class NoBlur(_Fade):
    def target(self, stats):
        return fw_alg.blend(stats.avg, stats.max, self.p.blend)


class _SoftMax48(a.SoftMax):
    def __init__(self, firmware):
        a.Algorithm.__init__(self, firmware)
        self.wx = a._tent(SUB_X, ZONES_X, self.reach, self.flat)
        self.wy = a._tent(SUB_Y, ZONES_Y, self.reach, self.flat)


@idea("soft-max-48")
class SoftMax48(_SoftMax48):
    params = FADE


@idea("soft-max-48-low")
class SoftMax48Low(_SoftMax48):
    params = FADE
    peak_share = 0.35


@idea("stencil-48")
class Stencil48(a.StencilCover):
    params = FADE

    def __init__(self, firmware):
        super().__init__(firmware)
        w = a.MODEL
        parts = [(1 - w.tail_weight, w.sigma), (w.tail_weight, w.tail_sigma)]
        self.matrix = [(share,
                        a.weights(ZONES_Y * SUB_Y, ZONES_Y, 135, s * a.PITCH),
                        a.weights(ZONES_X * SUB_X, ZONES_X, 160, s * a.PITCH))
                       for share, s in parts]
        self.near = (a._tent(SUB_Y, ZONES_Y, 1.01, 1.0) > 0,
                     a._tent(SUB_X, ZONES_X, 1.01, 1.0) > 0)


@idea("comp")
class Comp(_Fade):
    compensation = True


@idea("comp-capped")
class CompCapped(Comp):
    max_gain = 1.6


@idea("soft-max-48+comp")
class SoftMaxComp(SoftMax48):
    compensation = True


@idea("combo-A")
class ComboA(CutDetect, Coverage2):
    """rise 192 / fall 240 + cut detection + coverage boost at K = 2. No finer statistics."""


@idea("combo-B")
class ComboB(CutDetect, _SoftMax48):
    """cut detection + soft-max on the 48x48 grid."""

    params = FADE
    peak_share = 0.35


# --- SDR: compare only with each other ---------------------------------------------------------

SDR_LEVEL = brightness_level16(75)


@idea("sdr-stock")
class SdrStock(a.Algorithm):
    params = Params(strength=0, level16=SDR_LEVEL)


@idea("sdr-dimming")
class SdrDimming(a.Algorithm):
    params = replace(FADE, strength=255, level16=SDR_LEVEL)


@idea("sdr-dimming-half")
class SdrDimmingHalf(a.Algorithm):
    params = replace(FADE, strength=128, level16=SDR_LEVEL)
