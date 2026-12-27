# SDR and HDR picture pipelines

The path from the video cable to the light, on stock firmware. It comes from reading the firmware, running it in the
emulator and fitting a model to colorimeter readings. **The order of several stages is inferred**, not read from the chip.

Boxes with a dashed border are switched off or change nothing. Stages with the same number are the same hardware. How the software and
hardware share the work is under [What runs when](../architecture/what-runs-when.md).

## SDR (Standard preset)

```mermaid
flowchart TD
    IN["Video"] --> A["1, 2, 3<br/>Brightness, colour,<br/>saturation: off"]:::off
    A --> B["4, 5, 6<br/>Matrix and<br/>gamma: off"]:::off
    B --> GAIN["7. Red, green,<br/>blue gain"]
    GAIN --> FIN["8. Final table: off"]:::off
    FIN --> PANEL["Panel"]
    BL["Steady backlight,<br/>set by Brightness"] --> PANEL
    classDef off stroke-dasharray:6 4;
```

SDR Standard passes the picture almost straight through: red, green and blue light add up to white within 0.2 %
(measured). Mixed colours add up too: 707 of them were predicted from their red, green and blue parts alone, and the
average error was 0.09 (delta E 2000; the worst was 0.35, and about 1 is where the eye starts to notice). So three
curves and a colour matrix are enough to correct SDR, and a 3D table is not needed. That does not hold [in
HDR](#what-is-known-about-it).

Other presets switch stages on:

| Presets | Stages switched on |
|---|---|
| Movie, Game, Custom Color | 1, 2, 3 |
| Color Space presets | 4, 5, 6, 8 |
| CAL1, CAL2 | 4, 5, 6, 8 from the stored calibration |

## HDR (Smart HDR Normal and Vivid)

```mermaid
flowchart TD
    IN["Video: PQ signal"] --> A["A, B, C<br/>PQ decode,<br/>tone curve"]
    A --> CUBE["3D colour table:<br/>changes nothing"]:::off
    CUBE --> S1["1. Split into<br/>brightness and colour"]
    S1 --> S2["1b, 2<br/>Brightness curve,<br/>saturation"]
    S2 --> S3["3. Back to RGB"]
    S3 --> S4["4, 5, 6<br/>Matrix and gamma"]
    S4 --> S7["7, 8<br/>Gain, final table"]
    S7 --> PANEL["Panel"]
    IN -.-> STAT["Measure each zone"]
    STAT --> LIM["Smooth and limit"]
    LIM --> BL["Backlight zones"]
    BL --> PANEL
    classDef off stroke-dasharray:6 4;
```

The signal has BT.2020 colours. From stage 1 to 3 the work is done on brightness and two colour differences instead of red, green and
blue; that is where [colours stop adding up](#what-is-known-about-it).

## Side by side

The same stages for the three stock states. "Off" is skipped; "no change" is on, but its data does nothing. Read in the code and seen in
the emulator, unless marked.

| Stage | SDR Standard | HDR Normal | HDR Vivid |
|---|---|---|---|
| A. PQ decode | off | on | on |
| B. First colour matrix | off | no change | no change |
| C. Tone curve | off | on | on, another curve |
| 3D colour table | off | no change | no change |
| 1. Split into brightness and colour | off | on | on |
| 1b. Brightness curve | off | lifts the brighter half | no change |
| 2. Six-colour saturation | off | on | on, other values |
| 3. Back to RGB | off | on, does not mirror stage 1 | the same |
| 4. De-gamma | off | on | on |
| 5. Colour matrix | off | from the factory, per unit | computed from what the source reports |
| 6. Gamma curves | off | on | on |
| 7. Red, green, blue gain | factory | factory | factory |
| 8. Final table | off | from the factory, per unit | from the factory |
| Zone measurement | not used | average | brightest point |
| Backlight | steady (measured) | zones follow the picture (measured) | zones follow, brighter (measured) |
| Brightness control | works (measured) | ignored (measured) | ignored (measured) |

### What is known about it

* **The 3D table comes after the tone curve** and works on brightness and two colour differences of gamma-coded values
  (inferred from a fit to [test tables](colour-table.md#where-the-table-sits) seen on the monitor).
* **Colours do not add up.** On stock, red + green + blue can give up to about 1.8 times the light of white (measured).
  The cause is in the brightness/colour split: it works on gamma-coded values with its own colour strength, ahead of the
  colour matrix. This order fits the readings far better than the others tried, but is inferred.
* Because of that, a colour matrix and curves alone cannot correct HDR fully.
* In HDR the Brightness control is ignored; Contrast still acts.

### Inferred or unknown

* The order of 1b, 2 and 3 among themselves, and where the gain sits.
* Where the zone statistics are taken from, and whether any dithering happens.

The effect of all this on accuracy, and what was changed, is under [Calibration](calibration.md).
