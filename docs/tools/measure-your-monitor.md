# Measure any monitor

Reads about 50 colours from your screen and draws which of them are wrong, and by how much:
[what the pictures look like](../dell-up2718q/calibration.md#which-colours-are-off).

**This works with any monitor, whatever its chip.** It needs no custom firmware and no USB cable to the monitor. It changes nothing in the
monitor. You need:

* the monitor on its usual video cable;
* a colorimeter that [ArgyllCMS](https://www.argyllcms.com/) reads. Only an i1Display Pro was tried;
* a [correction file](#correct-the-colorimeter) for your kind of screen;
* a Mac to show the colours. **`measure.py` runs on a Mac only**; the drawing works everywhere. For Windows and Linux:
  [readings from another program](#readings-from-another-program).

The whole way was tried with readings of one Dell UP2718Q and with made-up monitors. No second real monitor has been read yet.

## 1. Install

1. [Set up Python](../setup.md), then `poetry install --with calibration`, and Apple's compiler with `xcode-select --install`.
2. Download ArgyllCMS 3.5.0 for macOS and unpack it into the repository folder, so that `Argyll_V3.5.0/bin/spotread` is there. If macOS refuses to run
   it, see [its installation page](https://www.argyllcms.com/doc/Installing_OSX.html).
3. Get a [correction file](#correct-the-colorimeter).

## 2. Prepare

| Where | What |
|---|---|
| Monitor | Let it warm up for half an hour. Choose the picture mode you want to judge. Switch off dynamic contrast and any blue light or eye care mode |
| macOS | Switch off True Tone, Night Shift and automatic brightness. Go back to the monitor's own colour profile |
| HDR only | Switch on High Dynamic Range in macOS, and in the monitor if it has a switch. **Leave the brightness slider alone until everything is read** |
| Colorimeter | Flat on the middle of the screen, the mouse pointer somewhere else |

To compare modes, read each one in turn. Read pure red, green and blue once, in the most colourful mode: they give the [colour
range](#the-monitors-colour-range).

## 3. Read

First a dry run. It lists the colours and the time, and opens nothing:

```sh
poetry run python calibration/patches/measure.py p3 --screen "MY MONITOR"
```

`--screen` is a part of the name that macOS shows for the monitor. Then the real thing, about five minutes for each command:

| | Command (after `poetry run python calibration/patches/measure.py`) |
|---|---|
| HDR colours | `p3 --screen "MY MONITOR" -X METER.ccss --execute` |
| HDR, pure red, green and blue, for the range | `rgb --screen "MY MONITOR" -X METER.ccss --execute` |
| SDR colours, with HDR switched off | `colours --mode sdr10 --screen "MY MONITOR" -X METER.ccss --execute` |

Each run prints the name of its CSV file in `out/measurements/`. The program stops at a reading above 1,600 cd/m2; for a brighter monitor add
`--max-nits 3000`. A colorimeter that asks for a calibration first is not handled: the program then says that `spotread` did not answer.

## 4. Draw

```sh
export PYTHONPATH=calibration
poetry run python -m tables.yourmaps HDR.csv --name "My HDR mode" --host-scale 1.83 --range-from RGB.csv --out out/maps
poetry run python -m tables.yourmaps SDR.csv --name "My sRGB mode" --target srgb --out out/maps-sdr
```

Several files, with as many names, give one picture with a map for each. The folder then holds `error-whole.svg`, `error-colour-alone.svg`,
`error-by-brightness.svg` and `scores.txt`. Existing ones are replaced only with `--force`.

**HDR and SDR cannot be drawn together.** HDR asks for exact brightness; SDR only for shares of the monitor's own white. Their
numbers are on the same scale but do not mean the same.

### The brightness factor in HDR

macOS does not send the brightness it is asked for. It multiplies it by a factor that [depends on the brightness
slider](calibration-on-a-mac.md#macos-changes-the-light-level) and on the monitor. **A wrong factor looks exactly like a monitor that is too bright
or too dark**, and no reading of that monitor can tell the two apart. So the program asks for the factor and never assumes one.

| Give | When |
|---|---|
| `--host-scale NUMBER` | You know it: ordinary (SDR) white in cd/m2, as macOS records it for this monitor, divided by 100. `poetry run python calibration/patches/mac_state.py --execute` writes a file; look for `sdr_nits` under the display that is not `built_in`. Whether macOS lists every external monitor there was not checked |
| `--host-scale estimate` | You do not. Takes the monitor's middle greys as right, so a monitor that is too bright or dark as a whole looks fine. It says so when the greys contradict each other |
| `--colour-only` | You want to be safe: it draws the error of colour alone, which the factor does not change. The factor is then only estimated to choose which colours count |

On the test Mac 2.01 belonged to a slider at 0.83. It came from macOS's record of 201 cd/m2, and readings at five slider positions fit
that rule within about 2 %. As an example of a wrong estimate: from the same Dell's HDR Normal, which is too dark, `estimate` gives 1.54.

### The monitor's colour range

A colour that the screen cannot make at all is not a fault of its settings. Such colours are drawn as squares and left out of the scores.

| The range comes from | Option |
|---|---|
| Your own readings of red, green and blue alone | `--range-from RGB.csv`. In SDR files they are there already, and used without an option |
| The monitor's [EDID](../start-with-your-monitor.md#a-monitor-but-no-firmware-file) | `--edid EDID.bin`: what it says about itself, not measured |
| A data sheet | `--red X,Y --green X,Y --blue X,Y` |
| Nothing | No squares and no triangle. Colours the monitor cannot show then look like errors |

**A mode can make its own red, green and blue paler than the panel can.** A range read in such a mode is too small and excuses errors. So read
it in the most colourful mode. `scores.txt` also gives the score with the squares.

### The other options

| Option | Meaning |
|---|---|
| `--limit 300` | HDR: score up to this brightness. Without it: up to where the greys stop rising, in the least bright of the files |
| `--target` | SDR: `srgb`, `display-p3`, `rec709` (power 2.4), `adobe-rgb` (2.2), `rec2020` (2.4) or `dci-p3` (2.6). Choose what the mode claims to be |
| `--curve 2.2` | SDR: another brightness curve |
| `--luminance 120` | SDR: judge against this white. Without it: the white that was read |

## 5. Read the result

Each dot is a colour at its place on the chart. The bigger and darker, the further off it was. The numbers are *average / worst* in
[delta E ITP](../glossary.md); 1 is about the smallest difference an eye can see. This project calls greys of 3 / 5 and colours of 5 / 10 a pass.

| You see | It means |
|---|---|
| Large dots, but small ones in `error-colour-alone.svg` | Brightness is off, not colour. Is the factor right? |
| Lines that point to the middle | Colours are too pale; away from the middle, too strong |
| All lines point the same way, greys too | White is tinted. Or the correction file does not fit |
| Errors only in one column of `error-by-brightness.svg` | The curve is wrong there, not the colours as a whole |
| Large squares only | The screen cannot do better |

Colours below 4.5 cd/m2 are drawn but not scored: there the monitor's own black decides. Only the middle of the screen is read, and only one patch
size.

## Readings from another program

`tables.yourmaps` also takes a plain CSV file, so that readings made on Windows or Linux can be used:

```text
name,R,G,B,X,Y,Z
black,0,0,0,0.05,0.05,0.06
grey,0.5081,0.5081,0.5081,95.0,100.0,108.9
red,0.5081,0,0,63.7,26.3,0.1
```

* **R, G, B** are the signal, full range, from 0 to 1: a 10-bit code divided by 1023, an 8-bit one by 255.
* **X, Y, Z** are the light that was read, in cd/m2.
* Say what the signal is: `--signal hdr` (BT.2020 with the PQ curve) or `--signal sdr`.
* The factor is taken as 1: the signal has to be what the computer really sent. If it was changed on the way, give `--host-scale`.
* Useful for the scores: black, at least five greys, white for SDR, and red, green and blue alone.

```sh
poetry run python -m tables.yourmaps READINGS.csv --signal hdr --out out/maps
```

## Correct the colorimeter

A colorimeter sees through colour filters that are not quite the eye's. How far it is off depends on the light of the screen, so it needs a correction
for that kind of backlight ([ArgyllCMS explains it](https://www.argyllcms.com/doc/WideGamutColmters.html)).

### Three things that get mixed up

| | What it changes | Makes the readings more accurate? |
|---|---|---|
| **Correction file**, `.ccss` or `.ccmx` | How the colorimeter's signal becomes X, Y, Z | **Yes.** It is what `measure.py -X` takes |
| **ICC profile** (`.icc`, `.icm`), the usual result of [DisplayCAL](https://displaycal.net/) | The picture the *computer* sends | **No.** `measure.py` refuses it as a correction |
| **Calibration in the monitor**, such as [CAL1 and CAL2](sdr-calibration.md) of the Dell | The picture the *monitor* makes, for every source | **No.** It is part of what you measure |

So "loading a DisplayCAL profile" does not help the meter. What helps is the **correction file that DisplayCAL uses**.

**What an active profile does to the patches:**

| `measure.py` | Effect |
|---|---|
| `--mode sdr10` | None expected: the patches have no colour label, which by Apple's description means no conversion, and the program makes the Mac's video table straight while it runs |
| `--mode sdr` | The profile's calibration curves, which sit in the video table, act on the patches. Its colour conversion does not |
| `--mode pq` (HDR) | **Unknown**: [not tested](calibration-on-a-mac.md#true-tone-night-shift-and-profiles). Use the monitor's own profile |

### Two kinds of file

| | `.ccss` | `.ccmx` |
|---|---|---|
| Holds | The spectrum of a kind of screen | A matrix |
| Fits | Any colorimeter that stores its own sensor curves: i1Display Pro, ColorMunki Display, Spyder 4 and 5 | One model of colorimeter together with one model of screen |
| Take it when | You have such a colorimeter | A file for exactly your pair exists, or your colorimeter takes no `.ccss` |

ArgyllCMS lists [what each colorimeter can do](https://www.argyllcms.com/doc/instruments.html). It names no `.ccss` support for the SpyderX and
later. A `.ccmx` belongs to the display type (`-y`) it was made with; `measure.py` sets none and uses the colorimeter's default. Use one correction, never
both kinds together.

### Getting one

**From DisplayCAL.**

* *From the maker's software:* in the Tools menu, import colorimeter corrections from other display profiling software. DisplayCAL converts them to
  `.ccss` or `.ccmx`. Those of the Spyder 4 and 5 are an exception: they become measurement modes, not files to choose.
* *From other users:* the globe beside the correction list searches the [online database](https://colorimetercorrections.displaycal.net/). Anybody can
  add to it, and nobody promises that a file is good. Prefer one that names your model and a spectrometer as its reference.
* *The file:* DisplayCAL copies the correction it used into the folder of each profile it makes:

| System | Folder of the profiles |
|---|---|
| macOS | `~/Library/Application Support/DisplayCAL/storage` |
| Windows | `%APPDATA%\DisplayCAL\storage` |
| Linux | `~/.local/share/DisplayCAL/storage` |

**With ArgyllCMS, from the maker's software.** The software of the i1Display Pro has `.edr` files. [`oeminst`](https://www.argyllcms.com/doc/oeminst.html)
converts them; with `-c` it puts the `.ccss` into the current folder and installs nothing:

```sh
Argyll_V3.5.0/bin/oeminst -c FILE.edr
```

**With a spectrometer**, your own or a borrowed one. [`ccxxmake`](https://www.argyllcms.com/doc/ccxxmake.html) reads your screen and makes a file for
exactly this screen: with `-S` a `.ccss`, without it a `.ccmx`, which needs the colorimeter too. This is the best kind.

These files have an owner. None is included here.

### Choosing by backlight

| Your screen | Names in ArgyllCMS's list |
|---|---|
| Ordinary LCD, about the range of sRGB | White LED |
| Wide-range LCD | GB-R phosphor, RG phosphor or PFS phosphor; RGB LED |
| LCD with quantum dots | No entry of its own. Look for a file made on your model |
| Older LCD with tubes | CCFL, or CCFL wide gamut |
| OLED | OLED, WOLED |

The maker's data sheet or a detailed review may name the backlight. The [colour range](draw-for-your-monitor.md#1-colour-range) tells ordinary from wide.

**Not sure?** Read the same colours with each file that could fit:

```sh
poetry run python calibration/patches/measure.py one --nits 50 --screen "MY MONITOR" -X FIRST.ccss --execute
```

The difference between the results is how unsure your readings are. Note which file you used: it is in every row of the CSV file.

**What a wrong one does:** it shifts all readings, white too, in a way that looks like a fault of the monitor. The CSV file does not show it. If you calibrate with it,
you put the error into the picture. Comparing two modes of one monitor suffers less, because the shift is nearly the same in both.
To read without any, say so with `--no-correction`.

## Going on

| You want to | Read |
|---|---|
| Know what macOS does to the patches | [Calibrating from a Mac](calibration-on-a-mac.md) |
| Correct the monitor | [On another monitor](../dell-up2718q/calibration-story.md#if-you-want-to-do-this-on-another-monitor) |
| Draw other pictures | [Draw these for your monitor](draw-for-your-monitor.md) |
