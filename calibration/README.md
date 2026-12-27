# Calibration, computer side

Corrects the HDR colours of a Dell UP2718Q with a colorimeter while the monitor runs. It needs the
[custom menu](../docs/dell-up2718q/custom-firmware.md) on the monitor. It writes the monitor's working memory
only: a power cycle forgets it.

**[`sdr/`](sdr/README.md) is different.** It calibrates SDR, works with Dell's own firmware, and can **save** into the
monitor's settings memory when you ask for it.

| Folder | What is in it |
|---|---|
| [`liveloop/`](liveloop/README.md) | The loop: show, read, correct, send, repeat |
| [`sdr/`](sdr/README.md) | SDR: fills Dell's own CAL1 or CAL2 preset |
| `patches/` | Test patches on a Mac, the meter, the Mac's HDR switch and brightness slider |
| `usb/` | Messages to the monitor over its own USB cable |
| [`tables/`](tables/README.md) | How the published 3D tables were built from readings, with the readings |

The data formats are in `firmware/livecal/`, because the monitor's side uses them too.

How it all works: [Calibration tools](../docs/tools/calibration-tools.md) and
[Calibrating from a Mac](../docs/tools/calibration-on-a-mac.md).

Tests (no monitor, meter or display is touched):

```sh
poetry install --with calibration
poetry run pytest calibration firmware/livecal
```

The tests with the simulated monitor compile the monitor's own C files from `firmware/`. They are skipped where those are missing.
