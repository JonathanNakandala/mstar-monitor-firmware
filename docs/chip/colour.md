# Colour and HDR blocks

The chip has a chain of picture stages, each with its own on switch and tables. Their **order** and which are on in SDR and
HDR are under [Picture pipelines](../dell-up2718q/picture-pipelines.md). What a matrix, curves and tables correct,
with an example: [Colour correction basics](colour-basics.md).

## Blocks

| Block | What it can do | Notes |
|---|---|---|
| 3D colour table | Replaces any colour by another, on a grid of 17 x 17 x 17 points | Stock loads [one that changes nothing](../dell-up2718q/colour-table.md#what-dell-does-at-stock), in HDR only. Changed tables take effect (seen), and the [HDR calibration](../dell-up2718q/calibration.md) uses it |
| Colour matrix, de-gamma, gamma and final tables | Mix the channels and bend each channel's curve | Data can be changed in a running monitor (seen), which [calibration](../dell-up2718q/calibration.md) does |
| HDR decode and tone curve | Turns the HDR signal into light and fits it to the screen | Normal and Vivid load different curves |
| Six-colour adjustment | Hue and saturation of red, green, blue, cyan, magenta, yellow | Switching it off changes the measured colours (seen) |
| Brightness curve | Lifts or lowers brightness, not colour | Used by HDR Normal |
| Scaling and sharpness filters | Resize the picture and sharpen edges | Stock filter sets. Replacing them, for example for sharp integer scaling, is **not tried** |
| Dynamic contrast | A curve, and a whole-backlight dimmer, that follow the picture | Present, never switched on. Not a finished feature behind one switch |
| On-screen graphics | [Draws the menus](../osd/approaches.md) over the picture | Used for menus only. [Other overlays](../osd/drawing.md), such as a crosshair, are **not tried** |

Dell's calibration slots, CAL1 and CAL2, are stored in the monitor's settings memory and drive the matrix and curves.

## HLG

The Dell decodes HDR as PQ only, so an HLG source looks wrong. The Custom menu has an option that decodes it, run in the
emulator only: see [HLG](../dell-up2718q/hlg.md).

## Uniformity compensation

A separate block evens out the panel using a correction measured at the factory. Stock turns it on only in Standard and
Color Temp., and turns it off when HDR starts. The Custom menu can keep it on in HDR (emulator only). It costs peak brightness, and
its effect on measured accuracy is not known.

The correction is a grid of 130 x 68 points for red, green and blue. The block has room for a different grid at each of five
brightness levels, but the Dell copies the same one to all five (code).
