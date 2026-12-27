# Timing a monitor's delay by filming it

Two programs that measure how much later a monitor shows a picture than a Mac's own screen. The Mac draws a changing pattern on both
screens, a phone films them in slow motion, and a script reads the film. It was made to test the Dell UP2718Q's
[low latency mode](../docs/chip/low-latency.md), and works with other monitors too.

> [!NOTE]
> **No real measurement has been made with it yet.** The reader has only been run on made-up films with a known delay.

| File | What it is |
|---|---|
| `run.sh` | Builds the clock and starts it. Each start saves a log in `out/latency/` |
| `lag_clock.swift` | The clock: shows a running frame number, as black and white squares, on both screens and logs when each frame was shown |
| `lag_read.py` | Reads the phone's film and the log, and prints the delay |
| `test_lag_read.py` | Tests of the reader on made-up films. No Mac screen, monitor or phone needed |
| `test_lag_clock.py` | Tests of the options of the clock and of `run.sh`. No window is opened |

## What you need

* A Mac with a built-in screen and macOS 14 or newer, and the monitor to test.
* The Swift compiler (`xcode-select --install`).
* Python with NumPy (the [project setup](../docs/setup.md) installs it) and `ffmpeg`.
* A phone that films a **real** 240 pictures a second, and a stand for it. Modes that add made-up in-between pictures give a wrong result.

Nothing is sent to the monitor: the clock only draws a picture, so no setting and no firmware is touched.

## Run it

Set the Mac beside the monitor, lid open. Extend the desktop (do not mirror it) and set both screens to 60 Hz. All commands are run
from the top folder of the repository.

```sh
latency/run.sh                             # for the Dell UP2718Q
latency/run.sh --monitor "LG ULTRA"        # another monitor: part of its name as macOS shows it
```

The clock covers both screens. **Esc** stops it and saves the log; stopping it another way saves nothing. With the phone on its stand,
both patterns whole and sharp, and focus and exposure locked, film about 15 seconds.

`latency/run.sh --help` lists the options. A wrong one is refused before anything is drawn. `--only-builtin` draws on the Mac's
screen alone, to try the clock; `lag_read.py read` refuses its log.

**L** only changes the words on the screen and in the log, between `LOW LATENCY OFF` and `ON`. It does not switch anything on the
monitor. Change the monitor's setting yourself, and leave L alone if you are comparing something else.

Copy the original film file to the Mac, then take one picture from it:

```sh
poetry run python latency/lag_read.py still CLIP.mp4 still.png
```

In `still.png`, note the four outer corners of the grey area around the squares, for each screen: top left, top right, bottom right,
bottom left. Then read the film with the log of the same recording:

```sh
poetry run python latency/lag_read.py read CLIP.mp4 LOG.csv --mac x,y x,y x,y x,y --dell x,y x,y x,y x,y
```

`--dell` means the tested monitor, whatever its make. The output also calls it "Dell".

To run the tests, without any of this:

```sh
poetry run python -m pytest latency
```

A plain `pytest` from the top folder runs them too.

## Reading the result

```text
low latency off: the Dell is 20.2 ms behind the Mac's screen (spread 0.1 ms, 117 frames, film 240 pictures/s)
  through the clip: 20.0, 20.1, 20.2, 20.2, 20.2
```

This is from a made-up film with a delay of 20.3 ms. It is **not** a measurement of any monitor, and a real film will be noisier.

| Part | Meaning |
|---|---|
| `behind the Mac's screen` | The middle value of the delay, monitor minus Mac |
| `spread` | How much single frames differ from that value |
| `frames` | How many frames of the monitor were read |
| `pictures/s` | How fast the phone really filmed. Below 200 a warning is printed |
| `through the clip` | The delay in each fifth of the film. They should agree |

A second warning appears if the label changed during the film.

## Limits

* **It is not the monitor's whole delay.** It is the difference from the Mac's screen. To test a setting, film with it off, then on,
  and compare the two, with the phone not moved in between. A third film with it off again should match the first.
* **Pixel response of both screens is included.** Do not compare the numbers with figures from reviews.
* **Mouse, keyboard and the computer's own drawing time are not measured.** The clock starts counting when macOS says a frame was
  shown.
* At 240 pictures a second there is one picture every 4.2 ms. The reader works out finer times from the in-between grey levels. On
  made-up films it is within 0.6 ms of the true delay; accuracy on real films is unknown.
* A film needs at least 60 readable frames of each screen.

## More

* [Low latency mode](../docs/chip/low-latency.md#testing-it): the full test of that setting, step by step.
* [Latency and refresh](../docs/chip/latency.md): what is known about the delay of the Dell.
* [Open questions](../docs/open-questions/picture.md#latency-and-frame-sync): what is still to be tried.
