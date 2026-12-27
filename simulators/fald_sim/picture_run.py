"""The work behind `picture.py`: frames, the dimming run, the output pictures and the scores."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import firmware, patterns, pictures
from .core import make_dimmer
from .layout import Layout
from .metrics import Frame, still_metrics
from .optics import Optics, backlight, shrink
from .picture_draw import SHADOW_WHITE, image_of, sheet, tile, zone_picture

LEAD_IN = 90  # updates of the first picture before a sequence is scored
LUMA = (0.2126, 0.7152, 0.0722)  # BT.709
DARK_NITS = 1.0  # picture parts meant to be darker than this count as dark


class ColourFrame(Frame):
    """A colour picture. Zone statistics and the black and top masks take the brightest of R, G, B (the model's
    assumption about the statistics hardware); each colour has its own LCD transmission, and light is its luminance."""

    def __init__(self, channels: list, layout: Layout):
        self.channels = channels
        code = channels[0] if len(channels) == 1 else np.maximum(np.maximum(channels[0], channels[1]), channels[2])
        super().__init__(code, layout)

    def _weighted(self, parts: list) -> np.ndarray:
        return parts[0] if len(parts) == 1 else sum(w * p for w, p in zip(LUMA, parts)).astype(np.float32)

    def transmissions(self, optics: Optics) -> list:
        key = (optics.contrast, optics.gamma)
        if key not in self._t:
            self._t[key] = [shrink(optics.transmission(c)) for c in self.channels]
        return self._t[key]

    def transmission(self, optics: Optics) -> np.ndarray:
        return self._weighted(self.transmissions(optics))

    def targets(self, optics: Optics) -> list:
        return [optics.peak * shrink((c.astype(np.float32) / 255) ** optics.gamma) for c in self.channels]

    def target(self, optics: Optics) -> np.ndarray:
        return self._weighted(self.targets(optics))


@dataclass
class Variant:
    label: str
    profile: object
    optics: Optics


@dataclass
class Source:
    names: list  # one label per picture
    read: object  # index -> pictures.Picture, or a list of grey code arrays for built-in scenes
    notes: list
    still: bool


def scene_names() -> list:
    from .video import SCENES

    return [f"still_{n}" for n in patterns.STILLS] + [f"vid_{n}" for n in SCENES]


def frames_of(args) -> Source:
    if args.scene:
        kind, _, key = args.scene.partition("_")
        if kind == "still" and key in patterns.STILLS:
            code = patterns.STILLS[key]()
            return Source([args.scene], lambda _i: [code], [f"built-in scene {args.scene}: panel codes, white is the "
                                                             "peak brightness"], True)
        if kind == "vid":
            from .video import SCENES

            if key in SCENES:
                state = {"at": -1, "frames": None, "frame": None}

                def read(i):  # the pictures are asked for in order: walk the generator once per run
                    if i < state["at"] or state["frames"] is None:
                        state.update(at=-1, frames=SCENES[key]())
                    while state["at"] < i:
                        state.update(at=state["at"] + 1, frame=next(state["frames"]))
                    return [state["frame"]]

                count = sum(1 for _ in SCENES[key]())
                return Source([f"{args.scene} {i}" for i in range(count)], read,
                              [f"built-in moving scene {args.scene}: {count} updates"], False)
        raise ValueError(f"unknown scene {args.scene!r} (see --list-scenes)")
    files = pictures.sequence_files(args.image)

    @lru_cache(maxsize=2)
    def load(i):
        return pictures.load(files[i], args.transfer, args.white, args.fit, args.ignore_profile)

    notes = list(load(0).notes)
    if len(files) > 1:
        notes.append(f"a sequence of {len(files)} pictures, each held {args.hold} update(s) at 60 a second; the notes "
                     "above are for the first")
    return Source([f.name for f in files], load, notes, len(files) == 1)


def codes_of(item, optics: Optics) -> tuple:
    """(panel codes per channel, share of pixels brighter than the peak)."""
    if isinstance(item, list):  # a built-in scene is already in panel codes
        return item, 0.0
    codes, over = [], np.zeros(item.light[0].shape, bool)
    for light in item.light:
        over |= light > optics.peak * 1.001
        level = np.clip(light / optics.peak, 0, 1) ** (1 / optics.gamma)
        codes.append(np.rint(level * 255).astype(np.uint8))
    return codes, float(over.mean())


def dell_curves(args, variant: Variant) -> tuple:
    """(firmware tables or None, what to say about them)."""
    if not variant.profile.uses_dell_curves:
        return None, "curves: none (identity); this profile has no known curve tables"
    if args.firmware and str(args.firmware) == "none":
        return None, "curves: none (--firmware none)"
    path = args.firmware or (firmware.IMAGE if firmware.IMAGE.exists() else None)
    if path is None:
        return None, "curves: none (no firmware file; --firmware takes a decompressed Dell application)"
    return firmware.load(path), f"curves: Dell's tables, read from {Path(path).name}"


def dark_lift(frame: ColourFrame, duty: np.ndarray, optics: Optics) -> dict:
    """Light added where the picture is nearly black: defined also for photos, which have no exact black."""
    ideal = frame.target(optics)
    dark = ideal <= DARK_NITS
    if not dark.any():
        return {}
    lum = optics.peak * backlight(duty, optics) * frame.transmission(optics) + optics.ambient
    return {"dark_lift_nits": float(np.maximum(lum - ideal, 0)[dark].mean())}


@dataclass
class Result:
    variant: Variant
    curves: str
    frames: list  # (name, ColourFrame or None, duty, metrics, over_peak); the frame is kept for the last one only
    last: ColourFrame


def simulate(source: Source, variant: Variant, args) -> Result:
    layout, optics = variant.profile.layout, variant.optics
    fw, curves = dell_curves(args, variant)
    dimmer = make_dimmer(variant.profile.params, fw, layout)
    rows, queue, frame, shown = [], [], None, None
    for i, name in enumerate(source.names):
        codes, over = codes_of(source.read(i), optics)
        frame = ColourFrame(codes, layout)
        if source.still:
            duty = dimmer.steady(frame)[0]
        else:
            updates = (LEAD_IN if i == 0 else 0) + (1 if args.scene else args.hold)
            for _ in range(updates):
                queue = [*queue, dimmer.frame(frame)[0]][-2:]
            duty = queue[0]  # the LEDs are one update behind the picture
        scores = still_metrics(frame, duty, optics) | dark_lift(frame, duty, optics)
        shown = (name, duty, scores, over)
        rows.append(shown)
    return Result(variant, curves, rows, frame)


def seen_and_ideal(frame: ColourFrame, duty: np.ndarray, optics: Optics) -> tuple:
    """(simulated light per colour, ideal light per colour, relative backlight)."""
    light = backlight(duty, optics)
    seen = [optics.peak * light * t + optics.ambient for t in frame.transmissions(optics)]
    return seen, frame.targets(optics), light


SCORES = (("highlight_nits", "brightest parts, cd/m2", "{:.0f}"), ("halo_max_nits", "brightest black, cd/m2", "{:.2f}"),
          ("halo_radius_px", "glow reaches, px", "{:.0f}"), ("glow_area", "glowing black, share of screen", "{:.1%}"),
          ("dark_lift_nits", "light added to dark parts, cd/m2", "{:.3f}"),
          ("pq_error", "distance from ideal (PQ steps)", "{:.1f}"), ("power", "mean LED level", "{:.1%}"))


def white_of(source: Source, result: Result) -> float:
    """The cd/m2 shown as white in the output pictures."""
    item = source.read(len(source.names) - 1)
    if isinstance(item, list):
        return result.variant.optics.peak
    return float(np.clip(item.white, pictures.SDR_WHITE, max(result.variant.optics.peak, pictures.SDR_WHITE)))


def write(out: Path, source: Source, results: list) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    white = white_of(source, results[0])
    tags = ["a", "b"] if len(results) > 1 else [""]
    rows, ideal_scores = [], {}
    for tag, result in zip(tags, results):
        v, frame = result.variant, result.last
        duty = result.frames[-1][1]
        seen, ideal, light = seen_and_ideal(frame, duty, v.optics)
        suffix = f"_{tag}" if tag else ""
        name = f"{tag.upper()}: " if tag else ""
        pictures_out = {
            "seen": image_of(seen, white), "dark": image_of(seen, SHADOW_WHITE),
            "light": image_of([light], 1.0), "zones": zone_picture(duty, v.profile.layout),
        }
        for kind, image in pictures_out.items():
            image.save(out / f"{kind}{suffix}.png")
        np.savetxt(out / f"zone_levels{suffix}.csv", duty >> 4, fmt="%d", delimiter=",")
        if not rows:
            best = image_of(ideal, white)
            best.save(out / "ideal.png")
            rows.append([tile(best, f"ideal (white = {white:.0f} cd/m2)"),
                         tile(image_of(ideal, SHADOW_WHITE), f"ideal, {SHADOW_WHITE:g} cd/m2 = white")])
            ideal_scores = {"highlight_nits": float(frame.target(v.optics)[frame.top].mean())}
        rows.append([tile(pictures_out["seen"], f"{name}simulated, {v.profile.layout} zones"),
                     tile(pictures_out["dark"], f"{name}simulated, {SHADOW_WHITE:g} cd/m2 = white"),
                     tile(pictures_out["light"], f"{name}backlight"),
                     tile(pictures_out["zones"], f"{name}zone levels 0 to 100")])
    sheet(rows).save(out / "comparison.png")
    return {"text": text_report(source, results, ideal_scores), "json": json_report(source, results, ideal_scores)}


def assumed_text(profile) -> str:
    if all(source != "firmware" for _, source, _ in profile.sources):
        return ("all of the dimming behaviour (the profile's values, on a grid that is not its own) and all of the "
                "optics; scores.json lists each value")
    return f"{'; '.join(profile.assumed())} (the rest is from firmware; scores.json lists each value)"


def text_report(source: Source, results: list, ideal: dict) -> str:
    lines = ["Picture:", *(f"  {n}" for n in source.notes)]
    for tag, result in zip("AB", results):
        v, p = result.variant, result.variant.profile
        over = max(r[3] for r in result.frames)
        o = v.optics
        lines += [f"{tag}: {v.label}", f"  {result.curves}",
                  f"  light spread {o.sigma:.2f} zone sizes = {o.sigma * p.layout.pitch:.0f} px (assumed), wide part "
                  f"{o.tail_weight:.0%} at {o.tail_sigma:.2f}; peak {o.peak:g} cd/m2, contrast {o.contrast:g}",
                  f"  power limit: levels add up to at most {p.params.budget} of {p.layout.zones * 1600}",
                  f"  ASSUMED: {assumed_text(p)}"]
        if over:
            lines.append(f"  {over:.1%} of pixels are brighter than the peak and were cut to it")
    head = ["score (simulated)".ljust(32), "ideal".rjust(9), *(t.rjust(9) for t, _ in zip("AB", results))]
    lines += ["", " ".join(head)]
    for key, title, form in SCORES:
        values = [r.frames[-1][2].get(key) for r in results]
        if all(v is None for v in values):
            continue
        zero = {"halo_max_nits": 0.0, "halo_radius_px": 0, "glow_area": 0.0, "pq_error": 0.0, "dark_lift_nits": 0.0}
        best = ideal.get(key, zero.get(key))
        cells = [("-" if v is None else form.format(v)).rjust(9) for v in [best, *values]]
        lines.append(" ".join([title.ljust(32), *cells]))
    if all("halo_max_nits" not in r.frames[-1][2] for r in results):
        lines.append("(no pure black in the picture, so there are no halo scores)")
    if not source.still:
        lines.append(f"(scores are for the last of {len(source.names)} pictures; scores.json has each one)")
    return "\n".join(lines)


def json_report(source: Source, results: list, ideal: dict) -> dict:
    return {
        "read": source.notes,
        "ideal": ideal,
        "variants": [{
            "label": r.variant.label,
            "zones": [r.variant.profile.layout.cols, r.variant.profile.layout.rows],
            "curves": r.curves,
            "optics": vars(r.variant.optics),
            "values": [{"what": w, "source": s, "note": n} for w, s, n in r.variant.profile.sources],
            "frames": [{"name": name, "over_peak": over, **scores} for name, _duty, scores, over in r.frames],
        } for r in results],
    }
