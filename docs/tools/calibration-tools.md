# Calibration tools

These programs run on the computer. They show a colour, read it with a colorimeter, work out better colour data and send
that data to the monitor, again and again until the picture is right. What the data does
inside the monitor is on [Live calibration](../dell-up2718q/live-calibration.md), and the results are on
[Calibration](../dell-up2718q/calibration.md).

They were made for a Dell UP2718Q with the [custom firmware](../dell-up2718q/custom-firmware.md) and a Mac. The parts that
only work on a Mac have [their own page](calibration-on-a-mac.md).

## The parts

```mermaid
flowchart TD
    LOOP["Loop: compare,<br/>work out better data"]
    LOOP -- "colour to show" --> PATCH["Patch window"]
    LOOP -- "new data" --> LINK["Link"]
    PATCH -- "video cable" --> SCREEN["Monitor"]
    LINK -- "USB cable" --> SCREEN
    SCREEN -- "light" --> METER["Colorimeter,<br/>read by spotread"]
    METER -- "X, Y, Z" --> LOOP
```

The loop and the link are Python, the patch window is Swift, and `spotread` comes with ArgyllCMS. Each round is logged in a run folder.

**There are two cables with two jobs.** The picture goes over the video cable. The messages go over the USB cable to the
monitor's hub, which passes them on inside the monitor.

| In `calibration/` | What it does |
|---|---|
| `patches/patch.swift` | Draws one patch of an exact colour on the right screen |
| `patches/measure.py` | Starts the patch window and `spotread`. Also a measuring tool of its own |
| `liveloop/patches.py` | The list of colours, and the light each should give |
| `liveloop/loop.py` | The rounds: read, score, correct, decide when to stop |
| `liveloop/stock_path.py`, `solve.py` | The model of the monitor, and the search for better data |
| `liveloop/link.py`, `settings.py` | Messages: colour data, status, and the menu's HDR settings |
| `liveloop/guard.py`, `record.py` | Checks during the readings; the log, and going on from an earlier one |
| `liveloop/cube*.py`, `table*.py` | The [3D colour table](../dell-up2718q/colour-table.md) |
| `liveloop/mac.py` | Checks the Mac's HDR switch and brightness slider before a run |
| `liveloop/fake.py`, `fake_monitor.c` | A monitor and a meter that do not exist, for trying things out |
| `usb/` | The USB bridge and the framing of the messages |
| `sdr/` | [SDR calibration](sdr-calibration.md) into Dell's CAL1 or CAL2. Not part of the loop |
| `tables/` | [How the 3D tables were made](#the-3d-tables), with the readings |

## What you need

* A colorimeter that [ArgyllCMS](https://www.argyllcms.com/) supports. An i1Display Pro was used.
* ArgyllCMS 3.5.0. The tools look for `Argyll_V3.5.0/bin/spotread` in the repository folder.
* A [correction file](measure-your-monitor.md#correct-the-colorimeter) (`.ccss`) for your screen type.
* The monitor with the live calibration menu in its firmware, connected by video **and** USB.
* A Mac, and the Python environment from [Setting up](../setup.md), installed with the two extra groups this needs:
  `poetry install --with calibration,usb`. The second one also needs the
  [hidapi library](../setup.md#talking-to-a-monitor-over-usb).

## Before a run

1. In macOS, turn on High Dynamic Range for the monitor. Turn off True Tone, Night Shift and automatic brightness.
2. Set the monitor's brightness slider in macOS to where it was when `--host-scale` was found. The default, 2.01, belongs
   to 0.83. [Why this matters](calibration-on-a-mac.md#macos-changes-the-light-level).
3. In the monitor's menu, turn Custom features on and choose the Reference mode once.
4. Open Custom > Live calibration and **hold SELECT for 3 seconds**. This unlocks it.
5. Put the colorimeter flat on the middle of the screen, and the mouse pointer somewhere else.

**The loop checks HDR and the slider** before it opens anything, and stops with a message if HDR is off or the slider is more than
0.003 away from 0.83. If you found another factor, give both: `--host-scale 1.83 --slider 0.807`. It does not check True Tone, Night
Shift and automatic brightness; [`mac_state.py`](calibration-on-a-mac.md#true-tone-night-shift-and-profiles) does. The check itself
has not run together with a real calibration yet.

## Running it

```sh
export PYTHONPATH=calibration
poetry run python -m liveloop loop --mode reference                                          # only prints the plan
poetry run python -m liveloop loop --mode reference --ccss METER.ccss --out RUN --execute    # does it
```

Without `--execute` nothing is opened and nothing is sent. With it, the tool also asks you to type `WRITE HDR`.

## One round, step by step

1. **Send.** The first data is the best guess of a stored model of the monitor. The tool sends only the bytes that differ
   from what the monitor holds.
2. **Confirm.** The monitor checks the checksum and the ranges, then loads the data. The tool asks until the monitor says
   that this data is in use.
3. **Patch.** The patch window shows a colour on black, by default on 10 % of the screen area. The tool waits 3 seconds.
4. **Read.** `spotread` returns X, Y and Z, which is colour and brightness in one. The screen goes black for a second.
5. **Repeat** for 38 readings: 16 greys from 0.5 to 320 cd/m2, 20 colours, and the same white before and after. That is
   about 4 minutes (estimated).
6. **Score.** Each reading is compared with the light that colour should give, as
   [delta E ITP](../glossary.md). Colours the panel cannot show, and those below 4.5 cd/m2, are scored apart and do not
   decide.
7. **Solve.** The model is fitted again to all readings so far. The next data is the data just measured, changed by 80 %
   of what was read wrong. The model only says how a change acts.

A round passes when greys average 3 or less with none over 5, and colours average 5 or less with none over 10. The loop
stops when a round passes, when a round gains almost nothing, when results get worse twice, or after 5 corrections. The
best round then goes back on the monitor.

**The final check** uses colours the loop has not seen: 36 new colours, 8 greys, and white at 4 patch sizes. The new colours
differ from run to run. This is the honest result, because the loop has tuned itself to its own 36 patches.

## The commands

All start with `poetry run python -m liveloop`. All but `table build` and `cube build`, which only make files, need
`--execute` to do anything.

| Command | What it does |
|---|---|
| `loop` | The whole calibration |
| `first` | 7 colours with nothing switched, then with one test switch at a time |
| `compare` | 12 colours for every test switch: do red, green and blue add up to white? |
| `status`, `settings` | What the monitor holds and shows now |
| `set NAME VALUE` | Change one HDR row of the menu, and read it back |
| `stock` | Put the menu's HDR settings to stock |
| `send FILE.hdr2` | Send saved data. `--table reference=FILE` adds a 3D table |
| `drop` | Forget the sent data and use what is stored |
| `switches` | Turn test switches on by hand; without a name, all off |
| `cube test`, `send`, `use`, `status`, `build` | The monitor's 3D table |
| `table build`, `check` | Try out a 3D table on the computer, which applies it to the patches |

`cube build`, `cube send` and `send --table` also need the decompressed application from your own firmware file (`--app`),
because they compare the table with the stock one.

Useful options of `loop`:

| Option | Use |
|---|---|
| `--mode zoned` | The Reference mode with local dimming. Uses 25 % patches and a limit of 850 cd/m2 instead of 330 |
| `--minutes N` | Start no new patch after N minutes |
| `--resume RUN` | Go on from the readings and the best data of an earlier run |
| `--check-seed N` | Repeat the final colours of an earlier run |
| `--switches six --strength 35` | Keep test switches in the data |

The exit code is 0 for a result that passed, 3 for one that did not, 1 for a stop and 2 for a wrong command.

`patches/measure.py` reads a series of patches into a CSV file and sends nothing to the monitor. Examples are
`measure.py ramp` (greys), `rgb`, `p3` and `peak`. It also needs `--execute`, and `-X METER.ccss`. `--screen NAME` draws on
another monitor. **It works with any monitor**, and `tables.yourmaps` draws its errors: [Measure any monitor](measure-your-monitor.md).

## The 3D tables

The loop tunes a matrix, a curve and the final tables. The [3D tables](../dell-up2718q/colour-table.md) are a second way: a plain
matrix, curves and final tables that change nothing, and the table built from readings by the scripts in `calibration/tables/`:

```sh
poetry run python -m tables score reference    # the published scores, from the recorded readings
poetry run python -m tables build reference    # builds the table again
```

Its `README.md` says how to write the file for the monitor and how to make a table for your own.

## Safety

**The loop writes the monitor's working memory only.** It has no command that writes flash or the settings memory. At
power-off everything it sent is gone. [Storing a result](../dell-up2718q/stored-calibration.md) is a separate step with
another tool.

**It refuses to start** when HDR is off in macOS or the slider is elsewhere, when live calibration is locked, when no HDR picture is shown, when the mode or the backlight is
not the one asked for, when the firmware speaks another data format, or when another of these tools is using the monitor's
USB bridge.

| What happens | What the tool does |
|---|---|
| A reply is lost or damaged | Sends the message again, 3 tries in all. A status question gets up to 3 more rounds. Then it stops |
| The monitor restarted, or its mode changed | It asks after every 8 patches, and at once if a patch is far too dark. Readings since the last good answer are marked invalid, and it stops |
| The white moved by more than 3 % in a round | Sends the data again and repeats the round once, then stops |
| The meter fails | Reads once more, then stops |
| A reading above 1,600 cd/m2 | Stops: something is wrong |
| You press Ctrl-C | Stops, like any other error |

**After any stop** the loop puts the menu's settings back, closes the patch window and the meter, and tells the monitor to
drop the sent data. If the connection is lost it cannot do that, and says so. Then turn live calibration off at the monitor
or switch the power off and on. Without messages the monitor locks itself after 30 minutes.

There is no key to press in the patch window: it takes no keyboard input. If the Python program dies, the window closes by
itself. If Python hangs, the window goes black after 20 seconds.

After a run that ends normally, the menu's settings are put back too, but the best data stays in the monitor's memory.
Choose the Reference mode in the menu to look at it. It is gone at power-off, when live calibration locks, or after
`drop`.

## What is saved

| File in the `--out` folder | Content |
|---|---|
| `readings.jsonl` | One line for each event: every reading with the colour asked for, every setting, every message round, every decision. Written to disk at once |
| `round0.hdr2`, `round1.hdr2`, ... | The colour data of each round |
| `best.hdr2` | The data of the best round, whether it passed or not |
| `report.json` | Verdict, scores of all rounds, final check |
| `sector.bin` | The data in the form for storing. Written **only** if the final check passed |

A new run needs a new folder: the tool does not overwrite a log.

## Trying it without a monitor

`fake.py` takes the place of the monitor and the meter. The loop, the table scripts and the SDR tool can all be tried that
way: [Colour without a monitor](colour-without-a-monitor.md).

## Limits

* **One monitor, one source, one meter.** The stored model belongs to one Dell UP2718Q. Another unit starts from a worse
  guess. Another monitor model needs a new model, and firmware that takes the messages.
* The round of 38 readings and the changing final colours have run only against the simulated monitor. The runs on the real
  one used 46 to 47 readings a round and a fixed set of final colours.
* The loop tunes a matrix and curves. It does not make or test a 3D table. The table results on
  [Calibration](../dell-up2718q/calibration.md) came from [separate scripts](#the-3d-tables).
* The result is only as good as the correction file. It was made for the monitor model, not for the unit measured.
* Only the middle of the screen is read. Evenness across the screen is not measured.
* Pleasing is a look, not a target, so the loop does not take it.

**SDR** has a separate tool, `calibration/sdr`, with [its own page](sdr-calibration.md). It fills Dell's own CAL1 and CAL2 presets
and works with stock firmware. It is different in one important way: it **can save to the monitor's settings memory**, when you ask
for it, after a backup and two typed confirmations.
