# Alternative dimming algorithms: weaknesses, candidates, results

Weaknesses of the stock algorithm, other algorithms, and how they score. **Everything here is simulated**, with assumed
light ([how far to trust it](../../docs/tools/backlight-simulator.md#how-far-to-trust-it)). Numbers such as `0x2395bf` are
addresses of functions in the Dell UP2718Q's application, and `config +0x34` is a place in its table of dimming settings.

The `soft-max` results assume statistics on a grid of 96 by 48 blocks. That does not look possible the way this firmware runs;
48 by 48 does, and keeps most of the gain (`ideas.py`).

## Answer

- **Try first: two settings bytes, rise 192 and fall 240** (`fade-192-240`; file `0x1BA7A0` F6 -> C0,
  `0x1BA7A1` F6 -> F0). Predicted: 90 % of a step in 0.17 s instead of 1.13 s, a moving square at
  97 % of its still brightness instead of 37 %, fall 0.52 s instead of 0.83 s.
- **It costs flicker.** Beside a box blinking at 15 Hz the static grey swings 9 % instead of 3 %.
  Faster filters follow the content more.
- **Measure flicker only after the filter has settled.** With its start-up included, 192/230 looked no worse than stock;
  settled, it swings 18 % against 3 %.
- **Halos are not helped by any fade setting.** Halo size and brightness are unchanged.
- **Best routine found: `soft-max` as a replacement for Vivid.** Pumping of a moving square 2 %
  against 15 %, halo radius 335 against 430 px, trail 0.27 against 0.61. It flickers much more than
  stock Vivid unless pixel compensation is added, and it is not a replacement for Normal (its halos
  are far brighter than Normal's).
- **Pixel compensation is the largest picture gain** (dim scenes) and removes most flicker in the
  model, but whether the hardware block can be made to work is unknown.

## 1. Weaknesses of the stock algorithm

| # | weakness | code | effect | addressed by |
|---|---|---|---|---|
| W1 | rise and fall both use `k = 246`: 90 % of a step after 58 updates | `0x2d9670`, config `+0x34`, `+0x35` | about 1 s fades; moving objects stay dim | all `fade-*` |
| W2 | the only speed-up is a change of the **frame mean** (thresholds 20 and 54) | `0x2d839d` | small objects and slow scene fades never trigger it | `adaptive-fade`, `motion-fade` |
| W3 | the per-zone alternative is all or nothing | `2E:88` bit 7, config `+0x30` | instant, but flickers (68 % swing) | same |
| W4 | the filter runs before the output curve | order in `0x2db0de` | the curve reshapes the fade; the last steps are slow (224 updates to the final code) | not tried |
| W5 | one statistics block per zone, so no position inside a zone | `0x2d9842`, config `+4..+7` | a moving object changes level as it crosses zones (pumping) | `soft-max`, `stencil-cover` |
| W6 | Normal uses the block average (blend 0); Vivid uses the maximum | `0x23a729` | Normal: a small highlight is dim, a sparse star field gets no light at all; Vivid: large halos | `soft-max*` |
| W7 | the spatial filter is a fixed blur that only brightens, unrelated to the real light spread | `0x2d8e63`, weights 92/48/34 | wider glow without solving for the light needed | `soft-max*`, `stencil-cover` |
| W8 | pixel compensation is off and its tables are not loaded | config `+0x0a`, `+0x14`; `0x2daf3f` | dim content next to nothing is too dark | `*+comp` |
| W9 | dimming strength is 0 outside HDR backlight mode | `0x27a682` | no dimming in SDR | not an algorithm change |
| W10 | over the power budget every zone is scaled alike, with no smoothing | `0x2395bf` | bright scenes dim their highlights | `limit-keep-peaks` |
| W11 | only `duty >> 4` is sent, truncated; the second byte is always 0 | `0x2395bf` | 101 levels; duty below 16 is off | `round-duty`; `dither-duty` (rejected) |
| W12 | the maximum threshold `2E:53` (ignore the N brightest blocks) is never written | `0x2d9842` | harmless with one block per zone; must be set if the grid is made finer | `vivid-2nd-max` |
| W13 | after about 30 min of a bright zone, dimming is switched off and brightness set to 75 | `0x27a854` | abrupt change of picture | not modelled |
| W14 | statistics average panel codes (gamma-encoded), then pass a nearly linear curve | `0x2d9842`, curve 2 | a half-white zone gets about half the light | `soft-max*` use a share of the maximum |
| W15 | the SPI write is a one-shot software trigger, not locked to vsync | `0x23a57d` | backlight timing shifts with calculation time | not modelled |

## 2. Framework

One interface in `algorithms.py`: subclass `Algorithm`, override any of `statistics`, `target`,
`temporal`, `output`, and add `@register(name, tier, needs)`. One command scores everything:

    PYTHONPATH=simulators poetry run python -m fald_sim.score            # about 1.5 min
    PYTHONPATH=simulators poetry run python -m fald_sim.score --quick    # default optics only
    PYTHONPATH=simulators poetry run python -m fald_sim.score soft-max   # named ones plus stock

Tables go to `out/fald_sim/scores*.{md,json}` (ignored by git). The full run repeats the
scores with a narrower and a wider light spread, contrast 700, and a delay of 3 updates.

Scenes (`scenarios.py`): step; 120 px square at 16 and 3 px per frame and 40 px at 8; grain on dim
grey and on near-black; one-frame sparks; hard cuts; fade from black; a subtitle appearing over
dark video; a panning star field; a box blinking at 15 Hz. Tests: `tests/test_algorithms.py`.

## 3. Candidates

All code is new; only the stock stages reproduce the firmware.

| name | tier | what it does |
|---|---|---|
| `fade-U-D` | settings | rise alpha U, fall alpha D (stock 246/246) |
| `rise-only-192-246` | settings | rise alpha only |
| `fade-slew` | settings | 128/200 with a speed limit of 20 |
| `vivid-fade` | settings | the 192/230 bytes as seen in Vivid |
| `adaptive-fade` | patch | alpha moves continuously with the size of each zone's change |
| `motion-fade` | patch | a falling zone next to a rising one falls fast, otherwise slowly |
| `round-duty`, `dither-duty` | patch | round, or carry, the four dropped duty bits |
| `limit-keep-peaks` | patch | over budget, take more from dim zones than from the brightest |
| `vivid-2nd-max` | patch | 96x48 statistics grid and `2E:53 = 1`: second-largest block maximum |
| `soft-max`, `-low`, `-tight` | routine | replaces blend and blur: maximum over nearby fine blocks times a tent weight |
| `stencil-cover` | routine | iterative levels so that nearby blocks get the light they need |
| `comp`, `comp-capped`, `*+comp` | routine | hardware pixel compensation, ideal estimate |

## 4. Results, default optics

Relative numbers are the useful ones. Lower is better except brightness and nits.

| | stock Normal | fade 216/240 | **fade 192/240** | rise only | fade 192/230 | motion-fade |
|---|---|---|---|---|---|---|
| rise 90 % / fall 90 %, ms | 1133 / 833 | 283 / 517 | **167 / 517** | 167 / 833 | 167 / 317 | 100 / 417 |
| fast square, moving/still | 37 % | 77 % | **97 %** | 101 % | 94 % | 96 % |
| pumping, fast / slow | 44 / 32 % | 26 / 17 % | **25 / 15 %** | 24 / 16 % | 26 / 13 % | 26 / 13 % |
| trail | 0.09 | 0.10 | **0.11** | 0.16 | 0.07 | 0.05 |
| swing beside 15 Hz blink | 3 % | 8 % | **9 %** | 5 % | 18 % | 11 % |
| glow jump when a subtitle appears, cd/m2 | 0.07 | 0.21 | **0.25** | 0.22 | 0.29 | 0.29 |
| scene fade-in lag | 0.20 | 0.05 | **0.03** | 0.03 | 0.03 | 0.02 |
| halo radius / halo cd/m2 | 170 / 0.22 | same | **same** | same | same | same |

| | stock Vivid | vivid-fade | soft-max | soft-max-low | stencil-cover | soft-max+comp |
|---|---|---|---|---|---|---|
| rise 90 % / fall 90 %, ms | 250 / 1317 | 33 / 500 | 100 / 333 | 133 / 317 | 150 / 350 | 100 / 333 |
| pumping, fast / slow | 15 / 11 % | 12 / 9 % | **2 / 2 %** | 4 / 3 % | 5 / 3 % | 2 / 2 % |
| trail | 0.61 | 0.51 | 0.27 | 0.24 | 0.38 | 0.27 |
| swing beside 15 Hz blink | 2 % | 5 % | 19 % | 14 % | 18 % | 0.5 % |
| glow jump with subtitle, cd/m2 | 1.5 | 2.9 | 4.1 | 2.3 | 5.6 | 0.5 |
| small white square, cd/m2 | 616 | 616 | 818 | 702 | 1064 | 818 |
| halo radius px / cd/m2 | 430 / 0.80 | 430 / 0.80 | 335 / 0.81 | 315 / 0.62 | 365 / 0.94 | 335 / 0.81 |
| dim-scene PQ error | 100 | 100 | 147 | 149 | 133 | 0.9 |
| power (share of all zones full) | 19 % | 19 % | 13 % | 10 % | 16 % | 13 % |

The soft routines use fade 192/230; a slower fall should reduce their flicker, not tried.

### Other findings

| finding | numbers |
|---|---|
| `vivid-2nd-max` drops small objects: with 40x45 px blocks, a white square that falls mostly in one block counts as noise | zone gets no light at 41 % of positions for 20 px, 14 % for 40 px. **Rejected**; Dell's single block per zone does not have this failure |
| `dither-duty` turns steady grain into flicker | 2-12 % against 0 %. **Rejected** |
| `limit-keep-peaks`: no scene in the set reaches the power budget, so checked separately | 320x270 white on code 150 grey, Normal: highlight duty 762 -> 1170, median zone 487 -> 476 |
| `round-duty` | small gain in dim highlights (176 -> 182 cd/m2), halo radius 170 -> 195 px. Not worth a patch alone |
| `adaptive-fade` | more flicker than plain 192/240 and no better elsewhere. Drop |
| stock Normal shows nothing for a field of 6 px stars | zone average below one step. Depends on the statistics truncating, unverified |
| grain and sparks do not separate the filters | 0 % for all: block averages over 21,600 px are stable |
| `comp-capped` (gain limit 1.6) | dim-scene error 80 against 1.4, and keeps the flicker |

### Robustness

| conclusion | across narrow and wide spread, contrast 700, delay 3 |
|---|---|
| 192/240: rise, fall, moving brightness, fade-in far better than stock | holds; rise 167-200 ms, moving/still 87-108 % against 31-45 % |
| 192/240 trail slightly worse than stock | holds (0.09-0.16 against 0.06-0.12) |
| 192/240 flickers about three times stock | holds (7.5-11 % against 2-4 %) |
| `soft-max` pumping and trail better than stock Vivid | holds; halo radius 275-395 against 405-450 px |
| compensation removes blink flicker | weakens when the spread differs from the one assumed: swing 4 %, dim-scene error 1.6-2.7 |

## 5. What each would take on the monitor

Frame time: one update per picture interrupt, so **16.7 ms at an assumed 60 Hz**, on the main AEON
CPU, clock unknown. The CPU time of the stock routine is also unknown. A
rough guess is 50-100 thousand instructions; at an assumed 200 million per second a frame holds
3.3 million. Code sizes and operation counts below are estimates, not compiled or measured.

Code space: about 10 KB of zeros in the uncompressed prefix and 18 KB
below `0x208000`; the application stream recompressed with libdeflate frees 45 KB of its slot.
None of this has been tried for dimming code. Zlib 9 alone leaves 5 KB, enough for a two-byte change.

| candidate | change | code | RAM | extra CPU per update |
|---|---|---|---|---|
| `fade-*`, `rise-only`, `fade-slew`, `vivid-fade` | 1-3 config bytes; recompress, reflash | 0 | 0 | 0 |
| `round-duty` | edit in `0x2395bf` | under 50 B | 0 | about 2 k instructions |
| `limit-keep-peaks` | replace the scaling loop in `0x2395bf` | 150-300 B | 0 | about 10 k, only over budget |
| `adaptive-fade` | replace the update in `0x2d9670` | 150-300 B | 0 | about 10 k |
| `motion-fade` | as above plus a neighbour test | 300-500 B | 768 B (last targets) + 384 B | about 20 k |
| `vivid-2nd-max` | config `+4`, `+5` = 96, 48; write `2E:53` | under 50 B | 9 KB copy buffer exists | about 50 k |
| `soft-max` | grid as above; replace `0x2d9842` and `0x2d8e63` | 500 B - 1 KB | 9 KB (exists) + 2.5 KB | 100-200 k (under 1 ms if the clock guess holds) |
| `stencil-cover` | same, plus solver | 1-2 KB plus weight tables | 9 KB + about 8 KB | 400-800 k with a 3x3 or 5x5 truncation, which was **not** simulated (the model uses the full spread) |
| `comp` | config `+0x0a`, `+0x14`, LUT load, spread profile for the upsampler | unknown | hardware | 0 on the CPU |

Risks specific to the finer grid: MST9U4 has not been seen to run a 96x48 statistics grid; the
DRAM reservation for the statistics buffer is unknown, so a larger grid could overwrite something;
the whole 9 KB must be copied every update.

Risks specific to compensation: the upsampler's spread data and interpolation are unknown, and if
its estimate is wrong the picture itself is wrong, not only the backlight. It can only brighten
pixels below full code, so it does nothing for white highlights. Whether HDR Normal's codes are
already raised by the tone mapping is unknown.

Where a new routine could sit: one redirected call at `0x23a7b5`, with a dispatcher that runs the new code only when Vivid is selected. That leaves
Normal as the stock reference on the same unit, which suits `soft-max`.

## 6. What to try, in order

Before any flashing, read [Safety](../../docs/safety.md).

1. **Measure stock first, no flash.** It tests the model before anything depends on it.
2. **Two bytes: 192/240.** If flicker is visible in real material, use 216/240 (slower rise) or
   rise 192 only (one byte; keeps the stock 0.83 s fall, so more trail).
3. `motion-fade`, if trails still bother: shortest trail and quickest rise, a little more flicker.
4. `soft-max` as the Vivid replacement, only once the finer grid is shown to work. The first step
   there is the grid change alone with a hook that only calls stock code.
5. Compensation last: largest gain, most unknowns.

## 7. How to verify on hardware

Needs the monitor. A phone at 240 fps with exposure and focus locked; the i1Display3 with `spotread`
only, which reads the meter and does not touch the display's settings. HDR Normal, black room,
patterns full screen. Record stock and patched with the same patterns and positions.

| test | tool | stock prediction | 192/240 prediction |
|---|---|---|---|
| black, then a white 640x540 px square (4 x 4 zones, small enough to keep the filter on); square brightness per film frame | 240 fps | 90 % after about 1 s (240 film frames) | about 0.17 s (40 frames) |
| same, square changed to dark grey (code 40), so the backlight stays visible | 240 fps | fades for about 0.8 s | about 0.5 s |
| 120 px white square moving at 16 px per frame against the same square standing | 240 fps | visibly dim, about 40 % | about full |
| 120 px box blinking at 15 Hz on code 40 grey; grey 100 px beside it | 240 fps (the meter integrates too slowly) | swing about 3 % | about 9 % |
| dot and halo levels, static | i1Display3 | record | **unchanged**: a difference means something else changed |
| film, dark-scene and desktop-HDR clips watched side by side | eyes | - | flicker or pumping judged here; no number replaces this |

Phone video is relative only, and its own gamma and rolling shutter matter: compare the same spot
in two recordings, not two spots in one. If the stock step does not take about 1 s, stop and fix
the model first. For `soft-max`, add a small square moved slowly across zone boundaries (level
should stay steady) and a sweep of small dots (none may disappear).

## Assumed

| assumption | if wrong |
|---|---|
| one update per frame at 60 Hz, one update of delay | all times scale |
| light spread, contrast 1000, gamma 2.2, peak 1200 cd/m2 (`optics.py`) | absolute nits and halo sizes wrong; rankings mostly held in the sweep |
| statistics are truncated average and maximum of panel codes, per block | small-object results change, including the invisible stars |
| the statistics hardware can run 96x48 and sees sharp pixels | `soft-max` and `stencil-cover` do not work |
| compensation can be ideal, with a gamma 2.2 panel | `+comp` numbers are an upper bound |
| LED light is linear in the byte sent | level and flicker numbers shift |
| pixel response and video processing ignored; HDR tone mapping not modelled | moving-object and HDR-signal results are incomplete |
| synthetic scenes stand for real material | flicker and pumping visibility is untested |
