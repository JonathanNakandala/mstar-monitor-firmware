# Best settings without custom firmware

What to set on a Dell UP2718Q that has Dell's own firmware. Nothing here needs flashing.

> [!NOTE]
> **All readings are from one monitor** (M2T102, colorimeter, Mac as source). Another unit can differ, above all in the tint of white.

| Use | Set | Why | Basis |
|---|---|---|---|
| Web and office (sRGB) | Color > Preset Modes > Color Space > **sRGB**; Display > Smart HDR > **Off** | Average colour error 4.5, against 30 in Standard, which over-saturates | Measured, with HDR off |
| Photos and apps in Display P3 | Color Space > **Adobe RGB**, and the Adobe RGB profile on the computer | No preset is Display P3; see [below](#display-p3) | Judgement |
| Films in SDR (Rec. 709) | Color Space > **REC709** in a dark room, **sRGB** in a lit one | REC709 follows the darker film curve: grey error 6, against 14 for sRGB | Measured; the room is judgement |
| HDR films and games | Display > Smart HDR > **Normal** | Less wrong overall than Vivid; see [below](#hdr) | Judgement on measurements |

The menu opens Color Space on **Adobe RGB**, and a choice applies as soon as the cursor is on it.
Every path is in the [menu map](menu-map.md).

## The computer's colour profile

Choose the profile with the preset's name in the computer's display settings. Otherwise colour-managed programs may correct for
the wrong screen (judgement; not tried here).

### Display P3

Sent unchanged, P3 colours miss by 15 to 18 on average in Standard, sRGB, Adobe RGB and DCI-P3 (measured), so none of them will do
by itself. Adobe RGB is accurate as Adobe RGB, so a program that manages colour can convert into it. Only the strongest P3 reds do
not fit. **DCI-P3** in the menu is the cinema standard: white is greener, the curve steeper and brightness starts at 15.

## White and presets to avoid

**Color Temp. > 6500 K** and **Standard** read the same, x 0.313, y 0.321, the nearest to standard white (x 0.313, y 0.329) of the
six temperatures (measured). It is slightly pink. The sRGB preset is about as close, and bluer. The other temperatures are tinted.

| Avoid for true colour | Why | Basis |
|---|---|---|
| Movie | White is as blue as the 9300 K setting and dimmer | Measured |
| Game | Changes colours (error 21 against sRGB); no delay reduction was found | Measured; delay: code |
| Movie, Game, Custom Color | Their hue and saturation can [stay on in HDR](index.md#things-that-catch-people-out) | Code |
| ComfortView | Not measured | Judgement |

Leave **Contrast** at 75, which passes the picture unchanged (code). Set **Brightness** by eye: at 100, white read about 330 to
345 cd/m2 in Standard and sRGB. [Uniformity Compensation](../chip/colour.md#uniformity-compensation) was not measured: leave it Off,
as it starts.

A colour preset closer than these needs a colorimeter, to fill CAL1 or CAL2: [Dell's program](dell-software.md#the-calibration-program)
or [SDR calibration](../tools/sdr-calibration.md), which has not yet been tried on a monitor in its present version.

## HDR

| Smart HDR | Greys, average / worst | Colours | What is wrong (measured) |
|---|---|---|---|
| **Normal** | 21 / 29 | 29 / 67 | Pink, colours pale; from 4 to 1,200 cd/m2 only 61 to 84 % of the light asked for |
| Vivid | 63 / 77 | 79 / 100 | Up to 400 cd/m2 it shows 1.5 to 2.9 times the light asked for. Hues alone are closer than Normal's |

* The menu starts on **Vivid**. Use it if a brighter picture matters more than a right one.
* Vivid also darkens content labelled as mastered above 1,200 cd/m2, and can dull colours over DisplayPort
  ([details](hdr-modes.md#pleasing); code).
* In both, the same white changes with its [size on the screen](hdr-modes.md#the-hdr-modes-of-the-custom-menu). Dell's menu has no local dimming setting.
* Before turning Smart HDR on: choose Standard, set Contrast to 75, and switch the mains off and on if Movie, Game or Custom Color
  were used. The menu greys Contrast in HDR, but **it still acts** (seen).
* **While HDR shows, let no program change contrast, colour gain or preset**: HDR drops to about 73 % until Smart HDR is switched off
  and on (seen).

## On the computer

* **Cable:** DisplayPort. A Mac sent 4K 60 Hz, 10-bit, full-range RGB with HDR over it (as macOS records it). Over HDMI, 4K 60 Hz
  has no room for 10-bit RGB; 8-bit is normal.
* **Refresh rate:** 60 Hz. The panel [always runs at 60 Hz](../chip/latency.md#refresh-rate) on this firmware (code).
* **RGB range:** Full. HDR is thought to ignore the limited-range setting (inferred). Leave Color > Input Color Format at RGB for an
  RGB signal.
* **HDR switch (Mac and Windows):** on only for HDR films and games (judgement). Judge HDR with a real HDR video, full screen.
* **Mac brightness slider in HDR:** it also scales HDR brightness. At 0.83, test patches got [twice the light asked
  for](../tools/calibration-on-a-mac.md#macos-changes-the-light-level) (measured). Video players may behave differently.
* **Windows:** its HDR brightness slider was not looked at. A desktop that looks [washed out in
  HDR](hdr-modes.md#if-windows-hdr-looks-washed-out) may be correct.
* **HDMI video** at 480, 576, 720 or 1080i can have its [edges cut off](overscan.md).
* A **Factory Reset** erases CAL1 and CAL2.

## How the errors were worked out

[Delta E ITP](../glossary.md), 720 x the length of (difference in I, half the difference in T, difference in P); about 1 is just
visible. SDR: the standard's primaries and white, signal to the power 2.2 (sRGB, Adobe RGB) or 2.4 (Rec. 709), the sRGB curve for
Display P3, scaled to the preset's own white; 14 to 18 patches. HDR: the light the BT.2020 PQ signal asks for; 5 greys and 19
colours, on 10 % patches. Readings: `calibration/tables/readings/`.
