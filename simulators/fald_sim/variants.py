"""The settings and algorithms compared by `run.py`."""

from dataclasses import dataclass, replace

import numpy as np

from . import alternatives as alt
from .algorithm import Dimmer, Params, brightness_level16
from .metrics import Frame
from .optics import Optics, backlight, compensate

# What the monitor (or a host) is assumed to know about the optics. Sweeps change the real
# optics and leave this, so model mismatch is included.
MODEL = Optics()

NORMAL = Params()
VIVID = Params(blend=8, output_curve=1)
LINEAR = tuple(range(256))


@dataclass(frozen=True)
class Variant:
    name: str
    kind: str  # "stock", "parameter", "algorithm", "host"
    apply: str  # how it could reach the screen
    params: Params = NORMAL
    extract: object = None
    comp: object = None  # see metrics.render
    host: object = None  # (Frame, make_dimmer) -> Frame actually sent

    def dimmer(self, firmware):
        return lambda: Dimmer(firmware, self.params, self.extract)


def host_precompensate(frame: Frame, make_dimmer, rounds: int = 4) -> Frame:
    """The host predicts the monitor's steady backlight and raises its own pixels. Raising pixels
    raises the zone statistics the monitor dims from, so the prediction is iterated. It assumes
    the host controls panel codes directly, which in HDR mode it does not (the monitor's PQ
    pipeline is in between and was not decoded), and it ignores the temporal filter."""
    sent = frame
    for _ in range(rounds):
        duty, _ = make_dimmer().steady(sent)
        code, _ = compensate(frame.code, backlight(duty, MODEL), MODEL.gamma)
        sent = Frame(code)
    return sent


def host_cap(limit: int = 180):
    def apply(frame: Frame, _make_dimmer) -> Frame:
        return Frame(np.minimum(frame.code, limit))

    return apply


def build() -> list:
    n, v = NORMAL, VIVID
    cfg = "patch a config byte (reflash)"
    code = "patch code (reflash)"

    def par(name, how, base=n, **kw):
        return Variant(name, "parameter", how, replace(base, **kw))

    identity = replace(n, output_curve=LINEAR)
    return [
        Variant("stock-normal", "stock", "OSD Smart HDR Normal"),
        Variant("stock-vivid", "stock", "OSD Smart HDR Vivid", v),
        Variant("sdr-uniform", "stock", "OSD Smart HDR off",
                replace(n, strength=0, level16=brightness_level16(100))),
        par("up192", cfg, up=192),
        par("up128", cfg, up=128),
        par("up128-down200", cfg, up=128, down=200),
        par("up192-down230", cfg, up=192, down=230),
        par("vivid-up128-down200", cfg, base=v, up=128, down=200),
        par("both128", cfg, up=128, down=128),
        par("low-thresholds", cfg, low_th=2, high_th=8),
        par("per-zone-20/54", "one config bit (reflash)", per_zone=True),
        par("per-zone-4/24", cfg, per_zone=True, low_th=4, high_th=24),
        par("per-zone-64/128", cfg, per_zone=True, low_th=64, high_th=128),
        par("vivid-per-zone", "one config bit (reflash)", base=v, per_zone=True),
        par("blend4", code, blend=4),
        par("blend8-curve2", code, blend=8),
        par("curve-linear", "curve table (EEPROM or reflash)", output_curve=LINEAR),
        par("vivid-curve2", code, base=v, output_curve=2),
        par("no-blur", cfg, spatial="none"),
        par("wide-blur", cfg, weights=(64, 56, 40, 0, 0)),
        par("rings-81", "config bytes (reflash)", spatial="rings",
            weights=(81, 255, 255, 255, 255)),
        par("minclamp16", cfg, min_clamp=16),
        Variant("comp-zonelevel", "parameter", "enable bit + LUT load (reflash)", n,
                comp="zones"),
        Variant("comp-psf", "algorithm", "enable comp. + PSF profile data (reflash)", n,
                comp=MODEL),
        Variant("comp-vivid", "parameter", "enable comp. with Vivid (reflash)", v, comp=MODEL),
        Variant("err-correction", "algorithm", code, identity, alt.error_correction()),
        Variant("sq-weighted", "algorithm", "needs new statistics", identity,
                alt.square_weighted()),
        Variant("psf-cover", "algorithm", code, identity, alt.covering(MODEL)),
        Variant("psf-cover+comp", "algorithm", code + " + comp. hardware", identity,
                alt.covering(MODEL), comp=MODEL),
        Variant("fast-cover+comp", "algorithm", code + " + comp. hardware",
                replace(identity, per_zone=True, up=128, low_th=4, high_th=24),
                alt.covering(MODEL), comp=MODEL),
        Variant("psf-optimise+comp", "algorithm", "offline reference only", identity,
                alt.optimise(MODEL), comp=MODEL),
        Variant("host-precomp", "host", "host shader, no firmware", n, host=host_precompensate),
        Variant("host-precomp-vivid", "host", "host shader, no firmware", v,
                host=host_precompensate),
        Variant("host-cap180-normal", "host", "host, content only", n, host=host_cap(180)),
        Variant("host-cap180-vivid", "host", "host, content only", v, host=host_cap(180)),
    ]
