# SDR calibration

> [!WARNING]
> **As is, at your own risk.** This program can overwrite one of the two calibration slots in the settings memory of a Dell UP2718Q. A
> wrong or interrupted save can lose what was in that slot. [Read this first](../safety.md).

`calibration/sdr` measures the monitor with a colorimeter and fills its own **CAL1** or **CAL2** preset. The correction then works
for every SDR source, because it is in the monitor and not in the computer. It works with Dell's firmware: no custom firmware is
needed and the flash is not touched. HDR has [its own tools](calibration-tools.md).

## What has been tried

| What | State |
|---|---|
| Backing up both slots | Done on the monitor, with earlier versions |
| Measuring, working out and loading a Display P3 calibration into CAL1, as a preview | Done on the monitor, with an early version |
| Saving | The test monitor's CAL1 [holds the result of that preview](../dell-up2718q/calibration.md#the-cal1-preset). How it was stored was not written down |
| A later run | Stopped by the clipping check: the three lightest codes read the same. The probable cause was a full scale 0.4 % too high in the tool. That is corrected, and the correction has not been on the monitor |
| Save and restore on Dell's firmware **in the emulator** | An earlier version put a CAL1 calibration back byte for byte. The emulator setup for that test is not included here |
| **The version here** | **Only the simulated monitor.** That includes its save, its restore and the model check |
| A new calibration with it, saved in CAL1 | Not done |

The simulated monitor shows that the program agrees with itself. It does not show that a real monitor behaves this way.

## Try it without a monitor

Needs only the Python environment (`poetry install --with calibration`).

```sh
export PYTHONPATH=calibration
poetry run python -m sdr simulate
```

It makes up a monitor with an old calibration in CAL1, backs that up, calibrates, saves, and puts the old one back. It types the
confirmations by itself. Shortened output:

```
[simulated] This changes the picture in CAL1 (working memory) and measures it. Nothing is saved yet.
Brightness is 40; contrast will be set to 75, or lower if the top levels clip.
Type WRITE CAL1 to continue:
...
[simulated] This overwrites CAL1 in the monitor's settings memory (EEPROM). Do not take the power away until this program says that it was read back.
Type SAVE CAL1 to continue:
saved, and read back from the settings memory
simulated: CAL1 saved, average error 0.53, worst grey 0.36
...
simulated: old calibration restored, every byte as before
```

## Doing it

You need the colorimeter, ArgyllCMS and the correction file from [Calibration tools](calibration-tools.md#what-you-need), the
USB cable, and `poetry install --with calibration,usb`. **Every command is a dry run until you add `--execute`:** it says what it
would do and opens nothing.

First turn off HDR on the computer and Smart HDR on the monitor, and also True Tone, Night Shift and automatic brightness. Let the
monitor warm up for 30 minutes. `LABEL` is your own name for the monitor, the same as with [`fwtool`](flash-tool.md).

| Step | Command (after `poetry run`) | Changes on the monitor |
|---|---|---|
| 1. Back up the settings memory | `python fwtool backup eeprom --unit LABEL` | Uses factory mode, which changes three settings you put back by hand. It explains itself |
| 2. Test the meter | `python -m sdr meter-test --ccss METER.ccss --execute` | Nothing |
| 3. Back up the slot | `python -m sdr backup --slot 1 --unit LABEL --eeprom-backup E --execute` | The preset: it stays on CAL1 |
| 4. Preview | `python -m sdr calibrate --slot 1 --unit LABEL --backup B --ccss METER.ccss --execute --write` | Working memory only. Asks for `WRITE CAL1` |
| 5. Drop the preview | `python -m sdr discard --slot 1 --unit LABEL --execute` | Loads what is stored |
| 6. Save | Step 4 with `--eeprom-backup E --save` | Measures again, asks for `SAVE CAL1`, then **overwrites CAL1** |
| Go back | `python -m sdr restore --slot 1 --unit LABEL --eeprom-backup E --execute --write --save` | Loads the old calibration, asks twice, **overwrites CAL1** |

`E` is the folder that step 1 names, `B` the one that step 3 names. Both are in the monitor's private folder. Keep them private:
they belong to one monitor.

**CAL1 or CAL2?** Take one in which every part is already switched on, or an empty one you do not mind filling. `inspect`
[shows it](#looking-into-a-backup). The menu greys Brightness out in these presets, so the brightness is stored with the
calibration: choose it with `--luminance` (210 cd/m2 unless you say otherwise).

**Measure in the slot, never in Standard.** Standard applies the factory's white balance for that one monitor, a CAL slot does not. The tool
always measures in the slot.

## What it does

A slot holds four stages. The tool fills them from readings:

```mermaid
flowchart LR
    IN["Colour codes"] --> D["De-gamma:<br/>the wanted curve"]
    D --> M["3 x 3 matrix:<br/>wanted colours to<br/>the panel's own"]
    M --> G["Gamma:<br/>back to even steps"]
    G --> F["Final table:<br/>undoes the panel's<br/>own response"]
    F --> P["Panel"]
```

1. **Probe.** With pass-through tables it checks that the matrix works the right way round, takes negative numbers, and comes before gamma.
2. **Levels.** It looks for the lowest brightness that is bright enough, and checks that the lightest codes can be told apart.
3. **Panel.** Black and 23 levels each of red, green, blue and grey.
4. **Work out and load** the four stages.
5. **Greys.** Reads a grey ramp and corrects the final table, twice.
6. **Check** with 50 colours. The errors are delta E **2000**, which cannot be compared with the delta E ITP on other pages.

That is about 310 readings (counted with the simulated monitor).

Targets: `--target display-p3` (the default), `srgb`, `rec709`, `adobe-rgb`, `dci-p3` or `rec2020`, or your own `--primaries`, `--white`
and `--curve`. Colours the panel cannot show are clipped, and the tool says so.

## The checks, and why they are there

**Before anything is sent**

| Check | Why |
|---|---|
| `--execute` to open anything, `--write` to change the working memory, `--save` to save | Three separate choices. Leaving one out can never do more than you asked |
| The confirmations are typed at a terminal, exactly | A script or a stray Enter cannot confirm |
| The EEPROM backup is complete, unchanged, and carries your label | It is the only exact way back. **There is no option to save without it** |
| The slot backup was made with that same EEPROM backup | Otherwise the two may show different states |
| No unfinished flash write, and factory mode is not left on | Both must be ended first. In factory mode a button press can overwrite the factory calibration |
| The monitor says it is a UP2718Q with firmware M2T102 | Other Dell monitors have the same USB hub. This check has never seen a real answer, so it [may refuse yours](flash-tool.md) |

**Before the picture changes**

| Check | Why |
|---|---|
| Two reads of the slot agree, with different piece sizes; every reply must come twice | Replies over USB sometimes repeat a byte, and the checksum does not always notice |
| What the monitor reads is what the backups hold | Wrong slot, wrong monitor, or something changed since |
| The slot is loaded freshly: the other CAL preset first, then this one | Otherwise you would back up an old preview |
| CAL1 and CAL2 that read the same | One is empty, and the reads cannot say which. The EEPROM backup can |
| No part is switched off in the old slot | A message can switch a part on and none switches it off, so the old state could not come back exactly. `--accept-inexact-restore` overrides |

**While measuring**

| Check | Stops when |
|---|---|
| Probe | The matrix or the order of the stages is not as assumed |
| Clipping | The lightest codes read the same. Contrast 73 and 71 are tried before it gives up |
| Light | White is not bright enough for the target, before or after the white point correction |
| Drift | White moved by more than 2 % or black by more than 0.05 cd/m2 (or a fifth of black) within one set. Smaller drift is taken out |
| Read back | A table in the monitor differs from what was sent |

**Around the save**

| Check | Why |
|---|---|
| Average error at most 1.5, worst grey at most 3.0 (`--strict`: 1.0 and 2.0) | A bad result is not saved. `--accept-errors` overrides |
| The selected preset is asked before **and after** you type `SAVE CAL1` | The monitor saves into whichever CAL preset is selected at that moment |
| The slot is loaded from the settings memory and compared | Only then does it say "saved" |

If that last comparison fails, the tool says that the slot may hold a mix of old and new. Run `restore`. A power cut during a save has
the same effect and the same cure.

## Messages it never sends

Dell's messages start with `F0` for a change and `F1` for a read. **For some of them the monitor does not look at that
difference** (read in its program). So this tool has a list of allowed messages, and everything else is refused:

| Message | Looks like | Does |
|---|---|---|
| `F1 02` | A read | Saves the working copy into the slot |
| `F1 73` | A read | Stores the uniformity data and the switches |
| `F1 14` | A read | Clears the working copy |
| `F1 35`, `36`, `37` | Reads | Load pass-through tables |
| `F0 79` without a value | A read, in Dell's own library | Switches uniformity on: the checksum is taken as the value |
| `F0 70`, `F0 40` | | Write the settings memory at once |

Factory mode messages are refused too, and so is every ordinary "set" message but one: choosing CAL1 or CAL2. The monitor remembers that
choice, as it does one from the menu. With `--osd` you choose in the menu instead.

## Looking into a backup

`inspect` reads files only. It says which standard a slot was made for, which parts are switched on, and whether the curves are sound. It
needs to know the panel: your monitor's EDID block, or its measured primaries and white.

```sh
poetry run python -m sdr inspect --eeprom-backup E --slot 1 --edid EDID.bin
```

`--csv FOLDER` and `--plot FILE.svg` write the tables. Do not put those files into a repository or share them: they belong to one monitor.

## Limits

* **One monitor model and firmware:** the UP2718Q with M2T102.
* **SDR only.** In HDR the monitor uses [other tables](../dell-up2718q/calibration.md#sdr-settings-and-hdr).
* The tool saves tables, matrix, brightness and contrast. It does not write the calibration date, so `status` keeps showing the old one,
  and it leaves the uniformity data alone.
* An empty slot that was filled cannot be emptied by a message. Dell's Factory Reset
  [empties both slots](../dell-up2718q/stock-faults.md) and resets your settings.
* The order of the four stages, and that the monitor draws straight lines between table entries, are assumptions. The probe tests part of
  that; the check at the end would show the rest as errors.
* How long the monitor needs for a save was not measured. The tool waits 5 seconds and then reads the slot back.
* 10-bit patches need a Mac. Elsewhere `--patches 8bit` uses ArgyllCMS's own window (not tried outside a Mac).
* The result is only as good as the meter's correction file, and only the middle of the screen is read.

The tests: `poetry run pytest calibration/sdr`. No monitor, meter or screen is touched.
