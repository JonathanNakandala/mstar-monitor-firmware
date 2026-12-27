# Local dimming in SDR

| | |
|---|---|
| What it changes | In SDR, zones without bright content get darker or go off. Two strengths, Accurate and Deep; off by default |
| Why | Stock lights all 384 zones the same in SDR, so black is grey |
| How it was checked | Emulator only: `test_sdr_dimming.py` |
| In the installed menu C4 | No. It changes what the backlight is sent, which the safety check of the flash tool refuses. `build_custom.py --backlight` builds a menu with it for the emulator |

Each zone's drive, as stock worked it out, is multiplied by at most 1:

* From the brightest pixel in the zone: code 2 or less is off, 32 or more is full, in a straight line between.
* Spread to neighbours: full within 2 zones (Deep: 1), half one zone further, off beyond.
* A zone rises at once and falls by one step for each update.

No zone and no frame gets more light than with stock. Nothing changes in HDR, with a menu open, or in test patterns.

## What it does to a calibrated picture

* Black depends on what else is on screen.
* Content next to dark zones loses the light of its neighbours. In a model with a guessed light spread, a white patch of one
  zone keeps 98 % at its centre in Accurate and 93 % in Deep.
* The darkest shadows get darker.
* A moving object leaves a fade of up to half a second.

## Unknown until tried on a monitor

* Whether the hardware measures the picture in SDR at all. **If it reports zero, the screen goes dark**; opening any menu brings
  the light back, and so does a restart.
* What the black level, the halos and the fade look like, and whether the processor has time for the extra work.

## Try it

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/sdr_dimming/patch.toml --skip-flash
    poetry run python -I firmware/recipes/compare.py firmware/recipes/sdr_dimming/recipe.json --build-only
    poetry run pytest firmware/recipes/sdr_dimming/test_sdr_dimming.py

`--skip-flash` leaves out the slow count of changed flash sectors, so the first command ends with "incomplete" and exit code 3. Without the second
command the tests are skipped.

The choice is the word at `0x533560`: `0x53444D41` Accurate, `0x53444D44` Deep.
