# Menu map

Every row of the UP2718Q's menu: where it is, what it offers, its value on a fresh monitor, when it is greyed or missing, and
the control code that does the same from a computer. First Dell's menu (firmware M2T102), then this project's
[Custom menu](#the-custom-menu).

* What a setting does to the picture: [Selectable modes](../chip/modes.md).
* How a menu is drawn: [On-screen menus](../osd/index.md). How to change one: [Changing a menu](../osd/changing.md).
* Where each setting is stored: [EEPROM map](eeprom.md).

**How it is known.** Rows, choices, conditions and defaults of Dell's menu were **read in the code**, unless a line says otherwise.
Defaults are what the firmware writes on its first start; a shop monitor may differ. A code (VCP) in the last column is
explained under [Control from a computer](control.md), which also says why to take care. "-" means none was found.

> This is a map, not advice to try things. Rows marked **no question asked** act at once.

## The whole tree

* Brightness/Contrast
* Input Source
* Color
    * Preset Modes
        * Color Temp.
        * Color Space
        * Custom Color: Gain, Offset, Hue, Saturation
* Display
* PIP/PBP
* USB Selection
* Menu
* Personalize
* Others
    * Custom (only with this project's firmware)

## Dell's menu

### Brightness/Contrast

The whole entry is greyed while the colour space is CAL1 or CAL2.

| Row | Range | Default | Greyed when | Code |
|---|---|---|---|---|
| Brightness | 0 to 100 | 75; 15 in DCI-P3 | Smart HDR is on with an HDR signal; Smart HDR dims SDR in Movie or Game; the computer switched the backlight off | `10` |
| Contrast | 25 to 100 | 75 | HDR is on screen (seen). It [still acts](index.md#things-that-catch-people-out). The emulator shows the row bright, which is wrong; what greys it was not found in the code | `12` |

Both are kept per input, with a second value for ComfortView. If Uniformity Compensation is on, changing Contrast first asks
whether to switch it off.

### Input Source

| Row | Choices | Default | Greyed when | Code |
|---|---|---|---|---|
| DP, mDP, HDMI 1, HDMI 2 | | | The other PIP/PBP window shows that input | `60` |
| Auto Select | On, Off | On | PIP/PBP is on | - |
| Reset Input Source | | | | - |

Holding button 4 for about 8 seconds on DP or mDP asks whether to change the DisplayPort version, 1.2 or later against 1.1. It
stores nothing unless accepted (emulator; the time is from the code).

### Color

| Row | Choices | Default | Shown or greyed | Code |
|---|---|---|---|---|
| Preset Modes | Standard, ComfortView, Movie, Game, Color Temp., Color Space, Custom Color | Standard | | `14`, `DC`; `E2` reads it |
| Preset > Color Temp. | 5000, 5700, 6500, 7500, 9300, 10000 K | 6500 K | | `14` |
| Preset > Color Space | Adobe RGB, sRGB, DCI-P3, REC2020, REC709, CAL1, CAL2 | Adobe RGB | | `14` for some |
| Preset > Custom Color | Gain and Offset for red, green, blue; Hue and Saturation for red, green, blue, cyan, magenta, yellow | Hue, Saturation 50 | | `16` `18` `1A` (gain), `6C` `6E` `70` (offset) |
| Input Color Format | RGB, YPbPr | RGB | | - |
| Hue, Saturation | sliders | 50 | Only there in Movie and Game; greyed with an HDR signal | - |
| Reset Color | | | **No question asked** | `08` |

* **Moving over a choice already applies it** in Preset Modes, Color Temp., Color Space and Aspect Ratio. Select only closes the
  list.
* With HDR on screen, changing the preset, temperature or space shows a message instead.

### Display

| Row | Choices | Default | Greyed when | Code |
|---|---|---|---|---|
| Aspect Ratio | Wide 16:9, Auto Resize, 4:3, 1:1 | Wide 16:9 | PIP/PBP is on | - |
| Sharpness | 0 to 100 %, in steps of 10 (stored as 0 to 10) | 50 % | | - |
| Response Time | Normal, Fast | Normal | | - |
| Uniformity Compensation | Calibrated, Off | Off | HDR signal with Smart HDR on, or a preset other than Standard and Color Temp. | `E4` |
| Smart HDR | Off, Normal, Vivid | Vivid | PIP/PBP is on | `EA`: on and off only |
| Reset Display | | | **No question asked** | - |

### PIP/PBP

| Row | Choices | Default | Shown or greyed | Code |
|---|---|---|---|---|
| PIP/PBP Mode | Off, PIP Small, PIP Large, PBP | Off | | `E9` |
| PIP/PBP (Sub) | the four inputs | | The input already on screen is greyed | `E8`, read only |
| PIP Location | Top-Right, Top-Left, Bottom-Right, Bottom-Left | Top-Right | Greyed in PBP | - |
| USB Select Switch | | | Greyed unless two computers are connected by USB | - |
| Audio | Main, Sub | | | - |
| Video Swap | | | | `E5` |
| Contrast (Sub) | 25 to 100 | 75 | | - |

**Everything below the first row is missing while the mode is Off**, and the menu gets shorter.

### USB Selection

| Row | Choices | Default | Code |
|---|---|---|---|
| USB 1 | DP, mDP, HDMI 1, HDMI 2 | DP | `E7` |
| USB 2 | the same | HDMI 1 | `E7` |

Choosing the input that the other port has makes the two swap.

### Menu

| Row | Choices | Default | Code |
|---|---|---|---|
| Language | English, Español, Français, Deutsch, Português (Brasil), Русский, 简体中文, 日本語 | English | - |
| Transparency | 0 to 100 %, in steps of 20 (stored as 0 to 5) | 20 % | - |
| Timer | 5 to 60 seconds | 20 | - |
| Reset Menu | | | - |

### Personalize

| Row | Choices | Default | Greyed when |
|---|---|---|---|
| Shortcut Key 1, 2, 3 | Preset Modes, Brightness/Contrast, Input Source, Aspect Ratio, PIP/PBP, Smart HDR | Presets; Brightness/Contrast; Input Source | |
| Power Button LED | On or Off During Active | On | |
| USB | On or Off During Standby | Off | A USB upstream cable is connected |
| Monitor Sleep | Enable, Disable | Enable | |
| Reset Personalization | | | |

A shortcut for presets can show all or one chosen preset; one for inputs can show all, Auto or one input. No standard control
code was found for this group.

### Others

| Row | Choices | Default | Asks first | Code |
|---|---|---|---|---|
| Display Info | a page to read | | | |
| Auto Rotation | On, Off | On | | - |
| DDC/CI | On, Off | On | When turning it off | - |
| LCD Conditioning | On, Off | Off | When turning it on | - |
| Firmware | the version, to read | | | `C9` |
| Acknowledge SDK access | Enable, Disable | Enable | | - |
| Reset Others | | | | - |
| Factory Reset | | | Yes | `04`, **which does not ask** |

A Factory Reset [erases CAL1 and CAL2](stock-faults.md) on stock firmware.

### Hidden or by themselves

| What | When | How it is known |
|---|---|---|
| Shortcut pop-ups | Buttons 1 to 3 with no menu open | Code, emulator |
| Menu lock | Button 5 held about 6 seconds; the same again unlocks. It is stored | Emulator; the time is from the code |
| "Allow application to access monitor?" | A program asks for access | Code |
| "No signal", and the message before standby | [No signal](../chip/power.md#with-no-signal) | Emulator |
| Language choice | First start | Code |
| Self-test | No cable in any input, button 1 held | Emulator |
| Factory menu | [Factory mode](factory-mode.md) | Emulator |

## The Custom menu

With the [custom firmware](custom-firmware.md), Others has a ninth row, **Custom**, which opens a list of its own. This is version
C4, the one on the test monitor.

![The monitor's menu open at Others, Custom. The third column lists Custom features: On, HDR: Reference zoned, HDR screen, Backlight, Low latency: Off, Test patterns, Status, Live calibration and Back to stock](images/custom-menu.png)

*Drawn by the [emulator](../tools/emulator.md) running the real firmware and menu code, with an HDR signal at 3840 x 2160,
60 Hz. Not a photograph.*

A walk through it: Others, Custom, turning the features on, choosing Reference zoned, then Backlight, Status and Signal. The
ring marks the button that is pressed.

![Moving picture, 24 seconds: the menu is opened, Others and Custom are chosen, Custom features is turned on, HDR is set to Reference zoned, the Backlight, Status and Signal lists are shown, and the menu is closed](images/custom-menu-walk.gif)

*Drawn by the emulator from the same firmware and menu code. Played faster than the emulated monitor ran, so it does not show
how quick the menu is.*

| Row | Choices or list | After a start | Greyed when |
|---|---|---|---|
| Custom features | On, Off | Off, or On if the stored calibration [names a mode](stored-calibration.md#starting-in-a-mode) | |
| HDR > | [HDR modes](#hdr-and-hdr-screen) | Stock, or the stored mode | Custom features are off |
| HDR screen > | [Tone, HLG, Look, Limit](#hdr-and-hdr-screen) | | |
| Backlight > | [Dimming, Response, Highlights](#backlight) | Auto | |
| Low latency | Off, On, On (waiting) | Off | Custom features are off |
| Test patterns > | [Four patterns](#test-patterns) | | |
| Status > | [Information](#status-signal-and-fixes), then Signal and Fixes | | |
| Live calibration > | [Live calibration](#live-calibration) | Not armed | |
| Back to stock | Turns every feature off | | |

`[exp]` in a row means *experimental*: it has run in the emulator, not on a monitor. ">" opens another list. Nothing
chosen here is stored.

### HDR and HDR screen

| HDR | HDR screen |
|---|---|
| ![List with Stock, Reference, Reference zoned marked on, and Pleasing](images/custom-hdr-list.png) | ![List with Tone: Clip, HLG: Off, and greyed Look: Lively and Limit: 850 nit](images/custom-hdr-screen.png) |

| Row | Choices | When it is fixed or greyed |
|---|---|---|
| HDR | Stock, Reference, Reference zoned, Pleasing; "(on)" marks the present one. The menu may close after a choice (emulator) | |
| Tone | Stock, Roll-off, Clip | Always Clip in both Reference modes. Pleasing starts at Auto, which is Roll-off |
| HLG | Off, On | |
| Look | Natural, Lively, Vivid | Only in Pleasing |
| Limit | Information: the brightest white of this mode | Always |

What the modes are for: [HDR modes](hdr-modes.md).

### Backlight

![List with Dimming: Auto (on), Response: Auto (Fast), and greyed Highlights: Stock (fixed), Zones: moving, Heat fallback: no](images/custom-backlight.png)

| Row | Choices | Auto means |
|---|---|---|
| Dimming | Auto, On, Uniform | What the HDR mode needs: uniform in Reference, zones otherwise |
| Response | Auto, Stock, Fast | Fast in Reference zoned and Pleasing, stock otherwise. [What it looks like](../tools/backlight-simulator.md#stock-and-fast-side-by-side) |
| Highlights | Auto, Stock, Boost | Stock. Fixed in the Reference modes |
| Zones | Information: moving, all full, or stock in SDR | |
| Heat fallback | Information: whether stock's [protection after long heavy use](../chip/backlight.md#limits-and-heat) is active | |

The three choices act in HDR only.

### Test patterns

![List with White screen, White window, Colour cycle and Self-test](images/custom-test-patterns.png)

What each shows, and how it ends: [Custom firmware](custom-firmware.md#test-patterns).

### Status, Signal and Fixes

| Status | Signal | Fixes and options |
|---|---|---|
| ![List with Tries left: 3, Code: copy B, seq 2, Safe mode: no, Other copy: present, Features on: 1 of 9, Saved settings: none, Hours used: 0, Signal and Fixes and options](images/custom-status.png) | ![List with Input: mDP, Size: 3840 x 2160, Refresh: 60 Hz, Colour: YCbCr 4:2:2, Range: Limited, Depth: 10 bit, Monitor HDR: PQ, Link: 4 x 5.4 Gbit/s, FreeSync: Off](images/custom-signal.png) | ![List with four fixes, all On: DDC input, factory reset, standby, FreeSync 49-62; then Overscan: Stock, Pixel comp: Off, Uniformity in HDR: Off](images/custom-fixes-and-options.png) |

The values belong to the emulator: its hour counter is at 0 and its signal is made up.

| Status row | Meaning |
|---|---|
| Tries left | How many failed starts the [loader](custom-firmware.md#how-it-is-built) allows before it leaves the menu out |
| Code | Which of the two copies runs, and its number |
| Safe mode | Whether features were held back after a failed start |
| Other copy | Whether the second copy is there |
| Features on | How many of the nine features are on |
| Saved settings | Always none: the menu stores nothing |
| Hours used | The monitor's own [time-on counter](eeprom.md#time-on) |

Signal is explained under [Inputs](../chip/inputs.md#the-signal-screen); the fixes under [Stock faults](stock-faults.md), and
Overscan on [its own page](overscan.md).

### Live calibration

![List with Hold SELECT 3 s: arm, greyed State: Off, Data: none, Check: -, Picture: no data applied, Loads since change: 1, Starts in: Stock, and 3D table tests](images/custom-live-calibration.png)

Holding Select for 3 seconds lets the computer send calibration data; the greyed rows report what arrived. **3D table tests**
opens the choice of [3D table](colour-table.md), whether it is applied, and Save, Keep and Revert. More:
[Live calibration](live-calibration.md).

### Which parts were seen on the monitor

| Seen | Emulator only |
|---|---|
| The main list, the HDR list and its modes, Status with hours used, Signal, uniform dimming, Fast response, live calibration, 3D table tests | Low latency, HLG, Highlights: Boost, the test patterns, pixel compensation, uniformity in HDR, and most fixes at work |

The state of each feature: [What it can do](capabilities.md).

## How a row is made

[On-screen menus](../osd/index.md#the-dells-menu) explains windows, tables and text. The numbers that matter for changing
this menu:

| What | On this monitor | What follows |
|---|---|---|
| Pages | 6: main menu, two that are never shown, messages and pop-ups, logo, factory menu | A page can be replaced as a whole |
| Windows on the main page | 1,221, numbered as a tree: a window's children follow it without gaps | "Hide this list" is one range of numbers. A window added at the end falls outside every range |
| One row | 3 windows: the row, its label, the mark at its end | A new row needs all three |
| For each window | A drawing type, a position and size, a neighbour for each direction, a key map | The neighbours form the ring that Up and Down walk, so a new row must be linked in on both sides |
| Looks | 3 for each window: normal, focused, greyed. Each is a list of fills, texts and pictures | Greying is choosing the third list |
| Texts | 393 text records and 334 text numbers, all in use | New words need code that draws them |
| Row height | 55 pixels | Nine rows fit; Others is full with the Custom row |
| Actions of a key | Enter, back, choose, step | A new row needs its own answer to each |

So one extra row takes: a copy of the page's tables with the new windows, corrected neighbours, and code for opening, showing,
moving, drawing and acting. Two worked examples:

* [One row at the end of a list](../osd/changing.md#what-can-be-changed), in `examples/menu-row/`.
* [How the Custom menu hooks in](../osd/changing.md#how-the-custom-menu-hooks-in).

All of this section was read in the code and used by the Custom menu, which runs on the monitor.

## Making the pictures again

`docs/tools/images/make_pictures.py menu IMAGE` drives the emulator through the menu and saves each list. `IMAGE` is a whole
image with the menu in it, from [Building the menu](build-the-menu.md#3-make-the-image). `others STOCK CUSTOM`
draws the two pictures in [Before and after](before-and-after.md#menu-and-everyday-use).

`docs/tools/images/make_menu_clip.py UPDATE_FILE --out FOLDER` makes the moving picture. It needs only Dell's update file for
M2T102, the [compiler](../tools/compiler.md) and the emulator. The image it builds on the way is for the emulator and cannot be
flashed.
