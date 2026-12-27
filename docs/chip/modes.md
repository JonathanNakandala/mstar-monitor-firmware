# Selectable modes

Every mode or switch that changes what the chip does, with its values. How each mechanism works is on the other pages of
this section.

## Stock menu

This is Dell's firmware as shipped. The list is read from the firmware's menu tables. Rows, defaults and conditions:
[menu map](../dell-up2718q/menu-map.md).

| Setting | Values | What they do |
|---|---|---|
| Preset Modes | Standard, ComfortView, Movie, Game, Color Temp., Color Space, Custom Color | Picks a colour set-up. Standard passes SDR almost untouched. Movie and Game add colour processing and Hue and Saturation sliders; with Smart HDR on they also dim SDR by zones. Game does **not** reduce delay |
| Color Temp. | 5000, 5700, 6500, 7500, 9300, 10000 K | White point |
| Color Space | Adobe RGB, sRGB, DCI-P3, REC2020, REC709, CAL1, CAL2 | Converts colour to a standard ([measured](#what-each-colour-space-gives)); CAL1 and CAL2 use calibration stored in the monitor |
| Custom Color | Gain, Offset, Hue, Saturation | Gain and offset for red, green, blue; hue and saturation for six colours |
| Input Color Format | RGB, YPbPr | How the monitor reads the incoming colour |
| Smart HDR | Off, Normal, Vivid | [HDR processing](../dell-up2718q/picture-pipelines.md#hdr-smart-hdr-normal-and-vivid). Off tells the computer there is no HDR |
| Uniformity Compensation | Calibrated, Off | Standard and Color Temp. only; not in HDR |
| Response Time | Normal, Fast | [Overdrive](latency.md#response-time) strength |
| Sharpness | slider | Edge sharpening |
| Aspect Ratio | Wide 16:9, Auto Resize, 4:3, 1:1 | How a smaller or differently shaped picture is scaled |
| PIP/PBP Mode | Off, PIP Small, PIP Large, PBP | [Two windows](inputs.md#two-windows) |
| Input Source, Auto Select | four inputs; On, Off | Which input is shown, and whether it is found automatically |
| USB Selection | an input for each of two USB upstream ports | [USB switching](inputs.md#usb-and-sound) |
| USB During Standby | On, Off | Keeps the USB hub powered in standby |
| Monitor Sleep | Enable, Disable | With no signal: [standby, or only a dark screen](power.md#with-no-signal) |
| Auto Rotation | On, Off | Turns the **menu** when the monitor is turned. The picture does not rotate |
| DDC/CI | On, Off | Control from the computer |
| LCD Conditioning | On, Off | A screen exercise routine; not examined |

### What each colour temperature gives

White as read from one Dell UP2718Q (measured; SDR, brightness 100, contrast 75):

| Setting | x, y | Nearest temperature | White, cd/m2 |
|---|---|---|---|
| 5000 K | 0.348, 0.351 | 4,900 K | 331 |
| 5700 K | 0.333, 0.339 | 5,500 K | 347 |
| 6500 K | 0.313, 0.321 | 6,600 K | 344 |
| 7500 K | 0.301, 0.307 | 7,500 K | 306 |
| 9300 K | 0.285, 0.290 | 9,400 K | 264 |
| 10000 K | 0.276, 0.283 | 10,900 K | 247 |

![The line of daylight whites with a dot for each setting and a square for each reading, joined by a line. All six readings lie to the pink side of the daylight line, close to the black body line. The white of the Movie preset lies near the 9300 K reading.](images/white-points-measured.svg)

* The temperatures are close to their names. All six whites are slightly pinker than daylight white; how much of that comes from
  the meter is not known.
* **6500 K and Standard read the same.** The cooler settings are darker, 10000 K by more than a quarter.

### What each colour space gives

Each Color Space preset of one Dell UP2718Q against its own standard (measured; SDR, contrast 75, 18 patches). Errors are
[delta E ITP](../glossary.md), average / worst, of colours the panel can show; lower is better, about 1 is just visible.

| Preset | Scored as | Greys | Colours | Grey curve, power | White, cd/m2 |
|---|---|---|---|---|---|
| sRGB | power 2.2 | 4.9 / 10.3 | 4.5 / 9.4 | 2.16 | 330 |
| REC709 | power 2.4 | 6.1 / 15.6 | 4.2 / 9.9 | 2.34 | 328 |
| Adobe RGB | power 2.2 | 5.4 / 11.8 | 4.1 / 11.1 | 2.15 | 328 |
| DCI-P3 | power 2.6, cinema white | 6.4 / 19.0 | 6.0 / 11.2 | 2.56 | 305 |
| REC2020 | power 2.4 | 6.3 / 15.6 | 4.5 / 6.0 | 2.34 | 328 |

![Five charts, one for each preset. In sRGB, REC709, Adobe RGB and DCI-P3 the triangle that was read lies almost on the standard's; only blue falls a little short. In REC2020 the corners fall well short of the standard, while colours inside match.](images/colour-spaces-measured.svg)

* **All five convert colours properly.** The shades match their standards closely; most of the error is in brightness steps and
  a slightly blue-pink white.
* **sRGB and REC709 share their colours** and differ in the curve: REC709 shows mid tones darker, for a dark room.
* **DCI-P3 is the cinema version, not Display P3**, which computers use. Its white is greener and its curve steeper, and its
  stock brightness is 15. For a computer set to Display P3 it is the wrong choice.
* **REC2020 is right as far as the panel reaches.** Full red, green and blue stop at the [panel's own](colour-basics.md#colour-ranges).
* DCI-P3 was read at brightness 82, the others at 100.

**Brightness** sets the backlight's overall level. The firmware holds 101 menu steps in about 74 internal levels, and
what reaches the LED drivers is coarser still: at most 31 distinct levels over the whole SDR range (code). So
neighbouring settings can look the same.

> [!WARNING]
> **Settings that can leave you worse off.**
>
> * HDR keeps hue and saturation left behind by Movie, Game or Custom Color, and one control message can leave wrong
>   colours that survive a power cycle: see [things that catch people out](../dell-up2718q/index.md#things-that-catch-people-out).
> * On stock firmware, a factory reset erases the CAL1 and CAL2 calibrations.
> * The service menu can overwrite the factory calibration, which this project cannot recreate.

## Custom menu

This project's own menu (Others > Custom) on the [custom firmware](../dell-up2718q/custom-firmware.md). Nothing is
saved: after every start features are off and fixes are on, except an HDR mode named by the [stored calibration](../dell-up2718q/stored-calibration.md#starting-in-a-mode). **Only the HDR modes, live calibration, the 3D tables,
uniform dimming and the Fast response have been checked on the monitor**, and the Signal and Status screens have been
seen. The rest has run in the emulator only: the [full list](../dell-up2718q/capabilities.md). The HDR modes are
explained under [HDR modes](../dell-up2718q/hdr-modes.md). "Back to stock" turns the features off.

| Row | Values | What they do |
|---|---|---|
| Custom features | On, Off | Master switch for the features (not the fixes) |
| HDR | Stock | Dell's behaviour |
| | Reference | Steady backlight, white limited to 330 cd/m2, accurate as far as [calibration](../dell-up2718q/calibration.md) is loaded |
| | Reference zoned | The same with local dimming, limited to about 850 cd/m2 |
| | Pleasing | Built on Vivid: highlights rolled off from the source's peak, local dimming with a fast response |
| | Calibrated | Not used. The [stored calibration](../dell-up2718q/stored-calibration.md) belongs to the three modes above |
| HDR screen > Tone | Stock, Roll-off, Clip | How HDR brighter than the screen is handled in Vivid; Pleasing defaults to Roll-off; the Reference modes always clip |
| HDR screen > HLG | On, Off | Decode [HLG](../dell-up2718q/hlg.md) |
| HDR screen > Look | Natural, Lively, Vivid | How much of Vivid's brightness boost Pleasing keeps |
| Backlight > Dimming | Auto, On, Uniform | Zones follow the picture, or all equal. HDR only |
| Backlight > Response | Auto, Stock, Fast | How quickly zones change. Auto is Fast in Pleasing and, in the live calibration build, in Reference zoned; stock elsewhere |
| Backlight > Highlights | Auto, Stock, Boost | Boost gives small bright objects more backlight |
| Low latency | Off, On | [See Low latency mode](low-latency.md). "On (waiting)" means the source does not qualify |
| Test patterns | White screen, White window, Colour cycle, Self-test | A pattern ends by itself after a minute. The cycle shows eight colours |
| Status | information | Which copy runs and whether features are on |
| Signal | information | [What the monitor is receiving](inputs.md#the-signal-screen) |
| Status > Fixes and options > Overscan | Stock, Off | Stock trims 1.5 % off each edge of some HDMI video: interlaced signals, and 480, 576 or 720 lines sent as YCbCr. [Details](../dell-up2718q/overscan.md) |
| ... > Pixel comp | Off, On | [Pixel compensation](backlight.md#switched-off-by-dell) |
| ... > Uniformity in HDR | Off, On | Keep uniformity compensation when HDR starts |
| ... > fixes | On, Off | Refuse bad control messages; keep CAL1 and CAL2 over a reset; do not lose the standby request; limit FreeSync to 49 to 62 Hz. Always on, without a row: read limited-range RGB in HDR as in SDR |

The fixes act only once the menu code has loaded, 30 seconds or more after power-on.

The live calibration copy also has **3D LUT** (Stock, Calibrated, Test 1 to 4) and **Live calibration** (held to start).
A test table makes colours wrong on purpose: set the row back to Stock when you are done.

## Emulator only

Built and tried in the emulator, and not installable: **SDR dimming** (Off, Accurate, Deep) and **finer backlight steps**.
