# Backlight simulator

The simulator answers one question without a monitor: **if the backlight were controlled like this, what would the picture
look like?** It takes a picture, decides a level for every backlight zone as the firmware would, estimates the light that
comes out and scores the result. It is for comparing settings and algorithms.

A monitor with **local dimming** splits its backlight into [zones](../glossary.md) and turns each one up or down with the
picture. An LCD cannot block all light, so dimming a zone deepens black there. But a zone is far bigger than a pixel, so
every choice costs something:

| Trade-off | What you see |
|---|---|
| Light a zone strongly for a small bright object | A glow around it on black (a **halo**) |
| Keep the zone low | Small highlights and stars are dim |
| Follow the picture slowly | Highlights light late, moving objects stay dim |
| Follow it quickly | The backlight **flickers** as the picture changes |

How the real monitor behaves is on [Backlight and dimming](../chip/backlight.md). Every option of every program here is
on [Backlight programs: all options](backlight-programs.md).

> [!NOTE]
> **Everything it prints is simulated.** The light leaving the backlight is assumed, not measured. See
> [how far to trust it](#how-far-to-trust-it) before quoting a number.

## How it works

```mermaid
flowchart TD
    PIC["Picture (grey levels sent to the panel)"]
    STAT["Zone statistics:<br/>average and brightest pixel"]:::hw
    LEVEL["Zone level: between average and brightest,<br/>then a curve"]:::fw
    BLUR["Raise the neighbouring zones"]:::fw
    TIME["Smooth over time<br/>(skipped on a big change)"]:::fw
    LIM["Strength, output curve, total power limit"]:::fw
    LED["LED level 0 to 100 per zone"]:::fw
    SPREAD["Light spreads from each zone"]:::opt
    LCD["LCD lets part of it through"]:::opt
    SEEN["Picture as seen, in cd/m2"]

    PIC --> STAT --> LEVEL --> BLUR --> TIME --> LIM --> LED --> SPREAD --> LCD --> SEEN
    PIC --> LCD
    classDef hw stroke-dasharray:6 4;
    classDef fw stroke-width:3px;
    classDef opt stroke-dasharray:2 3;
```

| Steps | Where they come from |
|---|---|
| Thick border: zone level to LED level | **The firmware's own algorithm**, which runs as software on the main processor. Rewritten in Python and Rust from the Dell's code, and compared value by value with that code running in the [emulator](emulator.md) |
| Long dashes: zone statistics | **The chip's hardware**, only modelled. The firmware reads one average and one maximum per zone; what the hardware counts to get them is assumed |
| Short dashes: light spread, LCD | **Optics assumptions**: how light spreads, the LCD's contrast and gamma, the peak brightness |

One picture is one update, assumed to be 60 per second, and the LEDs are assumed to lag the picture by one update.

**Not modelled:** colour (scenes are grey), the HDR processing before the zones are measured, LCD response time, and the
firmware's fallback after long heavy use. Pixel compensation is modelled as a best case: it is hardware that stock leaves
off.

## Zones, glow and settings in motion

These animations use made-up pictures and no firmware file, so Dell's curve tables are not loaded. They use the
[fitted optics](#how-far-to-trust-it). Run them from the repository root after [setting up](../setup.md);
`animate all` makes all four.

### A small bright object on black

![Animation in four views. A small white square moves left and right across black. The view of the zones shows a patch of lit zones around it, trailing behind. The view with 1 cd/m2 as white shows a wide grey glow that follows the square](images/fald-zones-moving.gif)

Look at the top right: the lit zones cover far more than the square, and they stay lit behind it, because a zone takes
time to fade. At the bottom right, that extra light comes through the black LCD as a **halo**. This is also called
**blooming**. With 1 cd/m2 shown as white it looks far stronger than it would on a screen. **Simulated, not a photograph and not a
measurement.**

```sh
PYTHONPATH=simulators poetry run python -m fald_sim.animate zones
```

### Fewer or more zones

![Animation in three rows: the same moving square on 8, 384 and 576 zones. With 8 zones, tall columns light up and the whole screen glows grey. With 384 and 576 zones, only a patch around the square is lit](images/fald-zone-counts.gif)

Look at the right-hand column. With 8 zones in one row, whole columns light from top to bottom, and the average LED level
is 21 to 31 of 100. With 384 zones (the Dell's) it is about 3, and with 576 about 2. The last two look much alike. Only the
grid was changed: the other settings are the Dell's, so this is not what a certain monitor does. **Simulated, not a
photograph and not a measurement.**

```sh
PYTHONPATH=simulators poetry run python -m fald_sim.animate counts
```

### How fast a zone follows: `--up`, `--down`, `--latency`

![Animation: a white square switches on and off. Four small views of the zones and four lines in a graph show the level of one zone. With no smoothing it jumps at once, with Fast it rises quickly, with stock slowly, and with a latency of 20 updates the stock curve starts later](images/fald-time.gif)

Look at the graph. With the stock values a zone takes about 1 second to reach 90 of 100, and 0.9 seconds to fall to 10.
With 192 and 240 (the custom menu's *Fast*) it takes 0.15 and 0.6 seconds. With 0 and 0 it jumps. `--latency` does not
change the shape, only how late it starts: 20 updates are a third of a second. That is far more than the assumed 1, so
that it can be seen. **Simulated, not a photograph and not a measurement.**

```sh
PYTHONPATH=simulators poetry run python -m fald_sim.animate time
```

`--blend` is not about time: it chooses whether a zone follows its average pixel (0) or its brightest (8).

### The power limit: `--power-limit`

![Animation: a white square grows from small to almost the whole screen and shrinks again, under three power limits. While it is small all three look alike. When it is large the two limited backlights get darker](images/fald-power-limit.gif)

Look at the numbers under each view. A small square gets the same light under all three. When it covers about half of the
screen, the middle reads 1268 cd/m2 with no limit, 608 with the default and 190 with a limit of 0.1. Each frame is shown
as it would settle, so smoothing over time plays no part. **Simulated, not a photograph and not a measurement.**

```sh
PYTHONPATH=simulators poetry run python -m fald_sim.animate power
```

`--max-gain` belongs to pixel compensation (`--comp`), which raises pixel values where the backlight is low. It caps how
far they are raised. It does not change the backlight.

## Two implementations

| | Python (`simulators/fald_sim/`) | Rust (`emulator-rs/crates/fald-core`, `fald-sim`) |
|---|---|---|
| Use it to | Compare algorithms, use the Dell's curves, check against measurements | Make pictures of a scene quickly, with no firmware file |
| Has | All of the model, the candidate algorithms, the scoring | The stock stages, built-in scenes, pictures, GIF and an HTML viewer |
| Dell curve tables | Read from your firmware | Not loaded by the `fald-sim` program: curves do nothing |

The Python model is the reference. Its tools use the Rust stages automatically when the `mstar_native` module is built
(`FALD_CORE=python` forces pure Python), and tests hold the two to the same integers.

## Running it

[Set up](../setup.md) first, and run these from the repository root. `run`, `video` and `score` take `--jobs N`. The Python parts also need NumPy and Pillow, which
`poetry install` brings.

### Without any firmware file

```sh
(cd emulator-rs && cargo build --release --locked -p fald-sim)
emulator-rs/target/release/fald-sim list
emulator-rs/target/release/fald-sim run --scene scn_step --out out/fald_sim/step
```

```
Dell UP2718Q (normal), 24x16 zones (its own grid), spread 0.60 zone sizes = 88 px
assumed: contrast, gamma; delay of 1 update at 60 Hz; light spread (sigma, tail); peak; statistics; no curve tables loaded
25 frames shown, 53 files in out/fald_sim/step
```

Open `index.html` there to step through the frames. There is also `scene.gif`, pictures on two scales (`lum_*.png`, and
`shadow_*.png` with 2 cd/m2 as white, to show halos) and `metrics.json`.

**What to expect.** The scene `still_subtitle`, two lines of made-up text on black, with stock-like settings:

| `lum_0000.png`: the picture (white is 1,200 cd/m2) | `shadow_0000.png`: the same, with 2 cd/m2 as white |
|---|---|
| ![Two lines of grey text on black](images/subtitle-seen.png) | ![The same text with a wide grey glow around it](images/subtitle-halo.png) |

The second picture exaggerates the glow on purpose. It is where to look for halos. Both are simulated.

Scenes are built in. `still_*` are stills such as a small square or subtitles, `scn_*` and `vid_*` are moving.

| Score in `metrics.json` | Meaning | Better |
|---|---|---|
| `highlight_nits` | Brightness of the brightest parts, cd/m2 | Higher |
| `halo_max_nits`, `halo_radius_px` | Brightest pixel that should be black; how far the glow reaches | Lower |
| `glow_area` | Share of the screen that should be black and glows | Lower |
| `pq_error` | Average distance from an ideal picture, in steps of the HDR signal (PQ) | Lower |
| `power` | Average LED level, 1 = all zones full | Depends |
| `clipped` | Pixels pixel compensation could not brighten enough | Lower |

All options of `fald-sim` are on [Backlight programs](backlight-programs.md#fald-sim).

The `--sigma`, `--tail-weight`, `--tail-sigma`, `--peak` and `--contrast` options change the assumed optics. They matter a
lot. The same small window (`still_window1`):

| Optics | `highlight_nits` | `halo_max_nits` | `halo_radius_px` |
|---|---|---|---|
| Default | 628 | 0.61 | 350 |
| `--sigma 1.0 --tail-weight 0.8 --tail-sigma 3.0 --peak 1320` (fitted, below) | 223 | 0.22 | 510 |

### Your own picture, and your own number of zones

This needs no firmware file and no monitor either.

```sh
PYTHONPATH=simulators poetry run python -m fald_sim.picture \
    --image photo.jpg --zones 32x18 --peak 1000 --contrast 3000 --out out/photo
```

| Number | Option | Where to find it |
|---|---|---|
| Zones, across x down | `--zones 32x18` | The maker's page or a review ("local dimming zones"). If only a total is given, take the pair nearest the screen's shape: 576 is 32x18, 1152 is 48x24, 2304 is 64x36. An edge-lit screen is often one row, such as `8x1` |
| Brightest white, cd/m2 | `--peak` | A review's HDR peak, or the specification |
| Contrast without local dimming | `--contrast` | A review's "native contrast". Roughly 1000 for IPS, 3000 or more for VA |

Without them you get the Dell: 24 by 16 zones, 1200 cd/m2, contrast 1000. `--mode vivid` lights a zone for its brightest
pixel. The default, `normal`, follows the zone's average, so small bright things come out dim.

`comparison.png` in the output folder has everything on one sheet: the ideal picture, the simulated one, the same with halos
made visible, the backlight and the zone levels. `scores.json` has the scores and every assumption. To compare two settings
on one picture, add for example `--compare zones=64x36` or `--compare profile=ktc-gp27u`.

![A made-up night picture on 32 by 18 zones and on 8 by 1 zones](images/zones-32x18-vs-8x1.png)

* A normal picture is read as SDR, with white at 203 cd/m2 (`--white`). `--transfer pq` reads a 16-bit PNG as HDR.
* PNG and JPEG only. Another shape gets black bars, or `--fit fill` crops it.
* A folder of pictures is a sequence. `--hold 6` keeps each one for 6 updates of 1/60 s, so that fades show.
* **On any grid but the monitor's own, the other settings are still those of the Dell or the KTC.** The result shows what more
  zones could do, not what a certain monitor does.

### With the Dell's curves

The Python tools read the decompressed application from your own Dell UP2718Q file. The maker's update file is enough
([get one](../firmwares.md#getting-a-firmware-file)):

```sh
poetry run mstarfw extract FILE --out mstarfw/out/fald
mkdir -p private
cp mstarfw/out/fald/application.bin private/aeon_main_app.bin
PYTHONPATH=simulators poetry run python -m fald_sim.score --quick fade-192-240
```

`score` writes tables to `out/fald_sim/` (ignored by git). Part of its output, `stock-` being the monitor's
two HDR modes:

| algorithm | rise90_ms | fall10_ms | fast_brightness | blink_swing | halo_nits | dot_halo_px | power |
|---|---|---|---|---|---|---|---|
| stock-normal | 1133 | 833 | 37.2% | 3.0% | 0.22 | 170 | 5.2% |
| stock-vivid | 250 | 1317 | 72.9% | 1.9% | 0.80 | 430 | 19.3% |
| fade-192-240 | 167 | 517 | 97.5% | 9.3% | 0.22 | 170 | 5.2% |

* `rise90_ms`, `fall10_ms`: time to light to 90 % and to fade to 10 %.
* `fast_brightness`: a moving square's brightness compared with the same square standing still.
* `blink_swing`: how much a steady grey wobbles beside a blinking box, a measure of flicker.

#### Stock and Fast side by side

The Custom menu's [Fast response](../dell-up2718q/menu-map.md#backlight) uses the same two numbers as `fade-192-240`: 192 when a zone
gets brighter, 240 when it gets darker, instead of stock's 246 for both. A white square of 200 pixels crosses a black
screen in about two seconds and stops:

![Animation in four panels: a white square crosses a black screen. With the stock response the moving square is dim, about 53 nits, and brightens after it stops. With Fast it stays bright, about 139 nits while moving. The right-hand panels show the glow around it](images/response-stock-and-fast.gif)

**Simulated, not a measurement.**

| | Stock | Fast |
|---|---|---|
| Square moving | 53 cd/m2 | 139 cd/m2 |
| Square standing still, settled | about 113 cd/m2 | about 113 cd/m2 |

With Fast the moving square is brighter than the standing one, because zones it has just left are still lit and add light.

* **Modelled:** the firmware's dimming steps in HDR Normal with the Dell's curves, and the light with the optics
  [fitted to measured white windows](#how-far-to-trust-it) (`--sigma 1.0 --tail-weight 0.8 --tail-sigma 3.0 --peak 1320`).
* **Assumed:** 60 updates a second, LEDs one update late, contrast 1000. In HDR Normal this model reads small windows up to
  20 % too dim.
* **Left out:** the LCD's own response, HDR tone processing, colour, and the part of Fast that skips the smoothing when the
  whole picture changes, which a small square does not trigger.
* The right-hand panels make 1 cd/m2 white, to show the glow. It is not visible like that.

`docs/tools/images/make_pictures.py response` makes it again.

Other modules, each run as `python -m fald_sim.NAME` in the same way:

| Module | Does |
|---|---|
| `run --quick` | Still and motion tables for firmware settings, with comparison pictures |
| `video --quick` | Longer moving scenes: highlights, stars, subtitles, cuts, a desktop |
| `validate OUT_DIR` | Compares the model with the meter readings in `simulators/fald_sim/readings/` |
| `calibrate` | Fits the optics to the measured white windows |
| `colour` | What coloured patches would do under different guesses about the statistics |

### Check the model against the firmware

This needs a full 16 MiB dump of your own Dell at `firmware-library/UP2718Q-full-1.bin`
([reading the flash](../features.md)):

```sh
cd emulator-rs
cargo build --release --locked -p emu-ffi
cargo test --release --locked -p fald-sim --test firmware -- --include-ignored
```

It skips with a message if something is missing.

### A virtual panel

`vpanel` closes the loop. The stock firmware in the emulator dims from the zone values of a picture, and the result is
drawn through the assumed light spread. The LED values come from the firmware; the light is still a model, and nothing was
compared with a meter. It needs a full dump of your own Dell UP2718Q:

```sh
(cd emulator-rs && cargo build --release --locked -p vpanel)
emulator-rs/target/release/vpanel --mode vivid --frames 100 --out out/panel
```

![Four views of one moment: the picture sent, a white square on black; the simulated screen; the glow with 2 cd/m2 as white, trailing to the left of the square; and the lit zones](images/vpanel-square.png)

Look at the lower two views: the square is moving right, and the zones and the glow still reach far to its left.
**Simulated, not a photograph and not a measurement.** This still was made from the `last.png` of the command above:

```sh
PYTHONPATH=simulators poetry run python -m fald_sim.animate vpanel --from out/panel/last.png
```

Without `--closed-loop`, the HDR mode and the screen's refresh are started by calling the firmware's functions, because
no real signal is there. All options, and the live window `vpanel-window`: [Backlight programs](backlight-programs.md#vpanel).

Numbers can differ very slightly between Linux and a Mac, because their maths libraries round differently.

## Which monitors

| Profile | Zones | From the firmware | Assumed |
|---|---|---|---|
| `dell-up2718q` (default) | 24 x 16 | Settings, and the curves if you have the file | The light |
| `ktc-gp27u`: KTC M27P20P, Cooler Master GP27U | 32 x 18 | Rise, fall, thresholds, neighbour weights | Curves, power limit, picture modes, the light |

`--profile` chooses one, and `--zones` puts either on another grid. The files are in `simulators/fald_sim/profiles/` and say for
every value whether it was read or assumed. Both programs take their values from them. The Rust one has them built in, so build it
again after a change. It takes the same options: `fald-sim run --scene scn_cut --zones 32x18 --out out/cut`.

Only the Dell's 24 by 16 zones were [compared with the firmware](#how-far-to-trust-it).

For any MStar image, [`mstarfw fald info`](../reference/mstarfw.md#fald-info) reads the zone grid, rise and fall values,
thresholds and blur weights from the file. Stock on the Dell:

```sh
poetry run mstarfw fald info FILE     # 24x16 zones, rise 246, fall 246, thresholds 20/54
```

## Trying another algorithm

In `simulators/fald_sim/algorithms.py`, subclass `Algorithm` and register it. A change of settings is three lines:

```python
@register("my-fade", "settings", "config +0x34, +0x35")
class MyFade(Algorithm):
    params = Params(up=224, down=240)
```

`score --quick my-fade` then lists it beside both stock modes (it gives 350 ms rise, 517 ms fall, 69 % moving brightness).
For a new method, override `target` (zone levels from the statistics), `temporal` (smoothing) or `output`.

`up` and `down` are how much of the previous level is kept at each update, out of 256: stock 246 is slow.

### Algorithms compared

All simulated, with the default optics.

| Idea | Result in the model | Cost or catch |
|---|---|---|
| Faster fades (`fade-192-240`) | Rise 1.1 s to 0.17 s; moving square 37 % to 98 % of its still brightness | Three times the flicker beside a blinking box |
| Faster rise only | Same rise, less flicker | Fade-out stays at 0.8 s, so longer trails |
| Aim at the brightest pixel (stock Vivid) | Much brighter small highlights and stars | Wider, brighter halos; nearly four times the power |
| Zones that hand over smoothly (`soft-max`) | A moving square hardly pulses (2 % against 15 % for Vivid) | More flicker; needs finer statistics, never seen to work on this chip |
| Pixel compensation (`comp`) | Dim scenes almost exact; blink flicker nearly gone | Assumes the unused hardware works and matches the optics; does not reduce halos |

**No algorithm removes halos.** Beside a bright object the black is lit by about its brightness divided by the LCD's
contrast. An algorithm only chooses how far the glow reaches and how bright the object is.

## How far to trust it

**The arithmetic of the algorithm: far.** The Dell's firmware, in the emulator, and the Rust stages got the
same statistics for 27 scenes (3,111 updates), and six stages from zone level to LED packet matched in every value. That
covers HDR Normal's settings, the power limit, and one run with a faster fade and another strength. It does not cover
Vivid's curve, and says nothing about the hardware that makes the statistics.

**The light: only for a white window in the middle of the screen.** The Python model was compared with colorimeter
readings of one Dell (white windows of 1 to 100 % on black):

| | HDR Vivid | HDR Normal |
|---|---|---|
| Typical brightness error, fitted optics | about 6 % | about 17 % |
| Worst case | 4 % window, 11 % too dim | 1 % and 4 % windows, about 20 % too dim |
| 1 % window with the **default** optics | 2.1 times too bright | 2.7 times too bright |
| Share of final brightness in the first quarter second, small windows | too fast by 0.1 to 0.2 (of 1) | matches within 0.02 |

* The fitted optics were fitted to the Vivid readings, so the 6 % shows consistency, not accuracy. Several other optics
  fit almost as well. The default optics, used by the tables above and by `fald-sim`, are wrong for small objects.
* **Halo size and brightness, flicker, moving pictures, dark scenes, colour and pixel compensation have never been
  checked against light measurements.** Use those numbers only to rank one choice against another, and check that the
  ranking holds with other optics.
* The update rate of 60 per second and the one-update delay are assumed.
