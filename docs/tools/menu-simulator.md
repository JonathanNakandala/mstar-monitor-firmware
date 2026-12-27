# Menu simulator

`simulators/osd_sim` draws the menus of the **Dell UP2718Q** from your own firmware file. It does not run the firmware: it reads the menu
tables, texts, pictures and fonts, and follows the buttons itself. That makes it quick, and lets you see a change before you build one.

| You want to | Use |
|---|---|
| See a page, a box or a language of the UP2718Q quickly | This page |
| Try other colours or places | This page |
| See what the firmware itself does, or a change in its code | [The emulator](../osd/tools.md#scripted-pictures) |
| See the menu of another monitor | [The emulator](../osd/tools.md) |

It needs a [set-up Python](../setup.md) and Dell's update file or a full dump ([where to put it](../firmware-files.md)). Without `--image` it
takes `firmware-library/UP2718Q-full-1.bin`. **The pictures hold Dell's artwork**, so do not pass on
whole sets of them. The two on this page are here to explain the tool. `.mstarfw/` is ignored by git.

```sh
export PYTHONPATH=simulators
poetry run python -m osd_sim check --image up2718q.dat
```

```text
menu tables of the Dell UP2718Q: 1221, 50, 5, 291, 3, 111 windows on 6 pages
8 languages with 334 texts, 169 pictures
categories: Brightness/Contrast, Input Source, Color, Display, PIP/PBP, USB Selection, Menu, Personalize, Others
```

Any other file is refused: `error: this file does not hold the Dell UP2718Q's menu tables`.

## Press buttons

The animation shows the idea on a made-up monitor, which the simulator's tests use. Its menu, words and colours are not
Dell's, and the letters are a free font, so no firmware file is needed:

![Animation of a made-up menu: it opens, the marked row moves with each press, a brightness bar goes down, and the next page shows three rows with their values](images/menu-simulator-moving.gif)

Look at the text on top, which names the button, and at what changes after it. In a bar, `up` lowers the value and `down` raises it,
as in the button table of the Dell's firmware. **A drawing by the simulator's code, not a
photograph and not a monitor's menu.**

```sh
PYTHONPATH=simulators:mstarfw/src poetry run python -m osd_sim.animate
```

With your own firmware file: name a new folder, then the buttons: `up`, `down`, `ok`, `back`, `power`, `shortcut`.

```sh
poetry run python -m osd_sim press .mstarfw/menu-walk ok down down ok ok down ok --image up2718q.dat
```

```text
 1  ok: the menu opens
 2  down: Brightness/Contrast: to 'Input Source'
 3  down: Input Source: to 'Color'
 4  ok: Color: opens, at 'Preset Modes'
 5  ok: Preset Modes: opens
 6  down: Standard: to 'ComfortView'
 7  ok: ComfortView: chosen
wrote 7 pictures and viewer.html to .mstarfw/menu-walk. The pictures hold the maker's artwork: keep them to yourself.
```

The last of the seven pictures:

![The menu at Color, with Preset Modes set to ComfortView](images/menu-simulator-walk.png)

Open `viewer.html` in a browser to step through them. `--language 3` is German, `--hdr` shows the menu with an HDR signal, `--pip pip` or
`--pip pbp` with a second picture, `--screen` the whole screen, `--turned` the monitor on its side. All of them are under
[All options](#all-options).

`boxes FOLDER` draws every shortcut box and message at once: 50 pictures.

## Try a change

This makes the blue green, moves the word "DP" on the Input Source page and replaces the word "Color" (text 6). The pictures show the
menu after the `--buttons`:

```sh
poetry run python -m osd_sim edit .mstarfw/try --colour 5b9bd5=3fae5f --move 0x89:20,0 --text 6=Tones \
  --buttons ok down ok --image up2718q.dat
```

```text
colour 5b9bd5 -> 3fae5f: 60 places
24974 pixels differ, between (81, 165) and (897, 253)
wrote before.png, after.png, difference.png and menu.toml to .mstarfw/try. The pictures hold the maker's artwork: keep them to yourself.
Colours and places are in the program. `mstarfw patch` refuses such a change in the Dell's file (docs/tools/menu-simulator.md).
```

`after.png`. The tick keeps its blue, because it is a picture:

![The Input Source page with green instead of blue, DP moved to the right, and Tones in place of Color](images/menu-simulator-edit.png)

`menu.toml` is a patch file for the [firmware tool](firmware-tool.md). What you can do with it:

| Change | In a file |
|---|---|
| Words of the same length | **Works.** `mstarfw patch apply` makes a changed copy, and the simulator shows the new word in it |
| Colours, places | **A preview only.** They are inside the program. Changed, the program packs to a slightly different length, and the partition behind it, which is protected, would have to move. `mstarfw` refuses that, and there is no switch for it |
| Longer words, icons, letters | Not here: [Changing a menu](../osd/changing.md) |

Icons keep their colour: they are pictures. The windows inside a moved window stay where they are, because each has a place of its own.

## Check the emulator's pictures

The emulator can write down each drawing request the firmware makes. `log` draws them with a second renderer, written separately, and
prints a hash for each picture. They should equal those the emulator prints. This also works for the Dell UP3218K.

```sh
emulator-rs/target/release/emu keys up2718q.dat --script walk.keys --osd-log .mstarfw/walk.json --osd-full --osd-render .mstarfw/walk
poetry run python -m osd_sim log .mstarfw/walk.json --image up2718q.dat
```

All were equal in the walks tried: 19 and 10 pictures on the UP2718Q, 8 and 10 on the UP3218K (M2T102 and M2T204). The UP3218K works the same way, as in
[this example](../osd/changing.md#example-rename-a-menu-entry).

## All options

The commands are `check`, `press FOLDER BUTTON...`, `boxes FOLDER`, `edit FOLDER` and `log FILE`. A folder that already
has something in it is refused. Each command takes `--help`.

| Option | Commands | Default | What it does |
|---|---|---|---|
| `--image FILE` | all | `firmware-library/UP2718Q-full-1.bin` | Your update file or dump |
| `--language N` | all | 0 | 0 English, 1 Spanish, 2 French, 3 German, 4 Portuguese, 5 Russian, 6 Chinese, 7 Japanese |
| `--screen` | `press` | off | The whole screen, at a quarter of its size |
| `--turned` | `press` | off | The same with the monitor on its side |
| `--input N` | `press` | 0 | Input: 0 DP, 1 mDP, 2 HDMI 1, 3 HDMI 2 |
| `--preset N` | `press` | 0 | Colour preset, 0 (Standard) to 6 (Custom Color) |
| `--pip off\|pip\|pbp` | `press` | `off` | A second picture: inside the first, or beside it |
| `--hdr` | `press` | off | Smart HDR on, with an HDR signal |
| `--colour OLD=NEW` | `edit` | none | Replace a colour, as six hex digits each. May be repeated |
| `--move WINDOW:DX,DY[,DW,DH]` | `edit` | none | Move a window by DX, DY menu pixels, and grow it by DW, DH. May be repeated |
| `--text NUMBER=TEXT` | `edit` | none | New words for a text, the same length as before. May be repeated |
| `--buttons BUTTON...` | `edit` | `ok` | The presses after which the pictures are taken |
| `--name NAME` | `edit` | `menu-edit` | Name written into the patch file |
| `--out FOLDER` | `log` | none | Also save the pictures |

## How true is it?

It was compared with [the emulator](../osd/emulation.md), which runs Dell's own program, over the same button presses: ten walks through the
main menu and five through the shortcut boxes. The marked row was the same after each press, and the pictures were equal **to the pixel**,
except:

| Where | Difference |
|---|---|
| Others > Display Info | The emulator shows a measured refresh rate, the simulator always 60 Hz |
| After the Custom Color box closes | The firmware shows all rows again, the simulator does not |
| Just after picture-in-picture is switched on | The firmware's menu disappears for a moment |
| After choosing another language | Some words stay English in the emulator's pictures; this is a limit of the emulator |

**Nothing here was compared with a photograph of a monitor.**

Not simulated: what a setting does to the picture, answering Yes to a question, the changing numbers in the messages, and the video behind
the menu (a pattern stands in for it). Only the UP2718Q works. The files of the UP3218K, KTC, Cooler Master, LG, Samsung, Dough and HP are
refused.
