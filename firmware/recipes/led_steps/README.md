# Finer backlight steps

| | |
|---|---|
| What it changes | Neighbouring zones get one of two next drive steps in a fixed 2 x 2 pattern, so that their mix lies on quarter steps. Off by default |
| Why | Stock cuts the low bits off: at most 31 different backlight levels over the brightness range in SDR. With this 70 or more |
| How it was checked | Emulator only: `test_led_steps.py` |
| In the installed menu C4 | No. It changes what the backlight is sent, which the safety check of the flash tool refuses. `build_custom.py --backlight` builds a menu with it for the emulator |

**The light can be up to one step higher than stock sends**: about 3 % at brightness 100, up to about 25 % at brightness 0.
It never goes above the drive that stock worked out before cutting, the highest drive or the power limit. Zones that are off stay off.

The pattern does not move, so it cannot flicker. It leaves a small ripple between zones; whether you would see it is unknown.
The message to the LED drivers has a second byte for each zone, always 0. It is not used here: the chip is not identified, and
if that byte is the high part, any value there would be far above the limit.

## Try it

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/led_steps/patch.toml --skip-flash
    poetry run python -I firmware/recipes/compare.py firmware/recipes/led_steps/recipe.json --build-only
    poetry run pytest firmware/recipes/led_steps/test_led_steps.py

`--skip-flash` leaves out the slow count of changed flash sectors, so the first command ends with "incomplete" and exit code 3. Without the second
command the tests are skipped.

One test also needs a build of `sdr_dimming`. The choice is the word at `0x533564`: `0x46494E31` is on.
