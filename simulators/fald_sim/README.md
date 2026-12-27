# Backlight simulator, Python part

Rebuilds the dimming algorithm of the Dell UP2718Q, adds an assumed model of the light, and scores the result. It is for
comparing settings and algorithms on made-up scenes or on your own picture. **Every light figure is simulated.**

How to run it, what it assumes and how far to trust it:
[docs/tools/backlight-simulator.md](../../docs/tools/backlight-simulator.md). The algorithms and their results:
[ALGORITHMS.md](ALGORITHMS.md).

```sh
# from the repository root; needs no firmware file and no monitor
PYTHONPATH=simulators poetry run python -m fald_sim.picture --image photo.jpg --zones 32x18 --out out/photo
```

| File | Does |
|---|---|
| `picture.py`, `picture_run.py`, `picture_draw.py`, `pictures.py`, `png_read.py` | The command for your own picture, and how pictures are read |
| `algorithm.py` | The firmware's stages in its own integer arithmetic. The reference for everything else |
| `algorithms.py`, `ideas.py`, `alternatives.py` | Other algorithms. All are new code |
| `optics.py`, `metrics.py` | The assumed light, and the scores |
| `patterns.py`, `scenarios.py`, `video.py` | Made-up stills and moving scenes |
| `score.py`, `run.py`, `variants.py`, `images.py` | Tables of algorithms and of settings |
| `animate.py` | Makes the animations in `docs/tools/images/` |
| `calibrate.py`, `validate.py`, `colour.py`, `readings/` | Comparison with colorimeter readings of white windows on one Dell |
| `profiles.py`, `profiles/`, `layout.py` | Settings per monitor, other zone grids |
| `core.py`, `core_ref.py` | Choice between the Rust stages (`mstar_native`) and the Python ones |
| `firmware.py` | Reads the curve tables from your own firmware file |
| `emulator.py`, `firmware_stages.py`, `firmware_runner.py` | Run the Dell's own dimming code in the emulator and compare. Needs a dump of your own monitor |
| `export_fald_*.py`, `vector_writer.py` | Write the test values of the Rust crates `fald-core` and `fald-sim` |

Tests: `poetry run pytest simulators`. Those that need a firmware file or the emulator skip and say so.

## How the firmware gets its zone statistics

Needed only to feed your own statistics to the real code, as `firmware_runner.py` does. Seen by running the Dell's firmware in
the emulator.

* The hardware writes 16 rows of 24 blocks, one block per zone. A block is two bytes: average, then maximum. A row takes 48
  bytes and is padded to 64.
* The firmware copies the rows and drops the padding. Then it makes one 16-bit level per zone:

    ```
    peak = maximum << 8
    mean = min(average << 8, peak)
    level = (mean * (8 - a) + peak * a + 4) >> 3      # a: 0 in HDR Normal, 8 in HDR Vivid
    ```

* The same code can take several blocks per zone and ignore the brightest few. The Dell does not use that.
