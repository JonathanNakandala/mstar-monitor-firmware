# Colour correction basics

What a monitor does to the three numbers of a colour before they reach the panel, and what each step can correct. The
first part holds for monitors in general. The last part says which of it the Dell UP2718Q has.

## The problem

A pixel arrives as three numbers for red, green and blue. The signal standard says what light they should give. A real
panel differs: its red, green and blue are other shades than the standard's, its brightness does not rise as the signal
says, and its white can be tinted. Correction means changing the numbers so that the right light comes out.

## Colour ranges

A screen makes every colour from its red, green and blue. In a *chromaticity diagram*, which shows the shade of a
colour and leaves out its brightness, what three primaries can make is the triangle between them.

![Diagram of all visible colours as an outline, with triangles inside it. BT.2020 is the largest, with its corners on the outline. Display P3 and the measured Dell UP2718Q panel are smaller and close to each other. sRGB is the smallest.](images/chromaticity.svg)

| Standard | Used for | Dell UP2718Q covers, u'v' | The same in xy |
|---|---|---|---|
| sRGB / BT.709 | Most SDR: web pages, desktop, HD video | 99.1 % | 99.8 % |
| Display P3 | SDR and HDR on wide-gamut screens | 95.3 % | 94.8 % |
| BT.2020 | How HDR signals describe colour | 75.7 % | 78.2 % |

The panel corners are [measured](../dell-up2718q/colour-table.md#the-panels-own-primaries) (one unit); the percentages
are computed from them. *Covers* means the share of the standard's triangle that lies inside the panel's.

* **BT.2020 is the target for HDR but is not fully reached here.** HDR10 and HLG signals name their colours in BT.2020
  terms. Each of its corners is light of a single wavelength, on the edge of what the eye can see. A screen gets there
  only with light that narrow, such as lasers. The colours of this LCD are broader, so its corners lie inside. A signal
  colour outside the panel's triangle has to be changed into one the panel has.
* **Display P3 suits SDR on this panel.** It holds all of sRGB, keeps sRGB's white and curve, adds stronger reds and
  greens, and the panel covers most of it. This needs a computer that knows the screen is Display P3 and converts sRGB
  pictures. A computer that takes the screen for sRGB shows them too strong.

The two percentage columns differ because the two diagrams stretch colours differently. u'v' is closer to how the eye
judges distance. The area of the panel's triangle divided by a standard's is another number (130 % for sRGB, u'v'): it
can be high where coverage is not, and is not coverage.

## Whites

White is not one colour. It runs from warm (yellowish) to cool (bluish), and is often named by a temperature in kelvin.

![A small part of the chromaticity diagram. The line of daylight whites runs from 5000 K at the warm end to 10000 K at the cool end, with the line of glowing objects beside it. D65 lies at 6500 K with a small ring around it.](images/white-points.svg)

* **D65** is the white of sRGB, Display P3 and BT.2020: average daylight, near 6500 K.
* The solid line is **daylight** (the CIE D series, D65 among them). The dashed line is a **black body**, a glowing
  object. A temperature alone does not say which line is meant, or how far beside it a white lies.
* The marks are the [menu's](modes.md#stock-menu) Color Temp. values placed on the daylight line. They are **nominal**:
  which line the maker aimed at is not known. What the Dell shows for each: [measured](modes.md#what-each-colour-temperature-gives).
* The **ring** holds the whites within 1 [delta E ITP](../glossary.md) of D65 at the same brightness, 100 cd/m2
  (computed from ITU-R BT.2124, which takes 1 as the smallest difference seen under the most demanding conditions).
  Its radius is 0.0011 to 0.0016 in u'v'. Without the two whites side by side the eye adjusts, and larger differences
  go unnoticed.

Both pictures, and the numbers for another panel: [`mstarfw gamut`](../tools/picture-tables.md#colour-ranges-of-a-panel). [Other pictures for your
monitor](../tools/draw-for-your-monitor.md).

## The steps, in the order the picture passes them

| Step | What it is | What it corrects or does |
|---|---|---|
| 1. De-gamma | A curve for each channel that turns signal values into amounts of light | Signals are not proportional to light. Mixing colours only works on light. For HDR this is the [PQ](../glossary.md) decode |
| 2. Tone curve | A curve that fits the brightness range of the content to the screen. HDR only | A film can ask for 1,000 cd/m2 where the screen gives 330 |
| 3. Colour matrix | Nine numbers: each output channel is a fixed mix of the three inputs | The shades of red, green and blue (the *gamut*): for example, sRGB content on a wider panel |
| 4. Gamma | A curve for each channel back from light to panel values | Undoes step 1 in the form the panel expects |
| 5. Final tables | A last curve for each channel | Small errors of this one panel: tint of grey at each level (white balance) |

A [3D table](../dell-up2718q/colour-table.md) looks at all three numbers together and can change one colour without
changing others. It can sit at different places in this chain.

| Tool | Can | Cannot |
|---|---|---|
| Curves (steps 1, 2, 4, 5) | Fix brightness steps and grey tint | Change one channel by what the others do |
| Matrix (step 3) | Shift all colours consistently | Fix one colour and leave the others alone; make curves |
| 3D table | Treat each region of colour by itself | Be exact between its grid points; show colours the panel does not have |

A monitor can only take light away or move it between channels. **No step makes a colour the panel does not have**, or
more light than it can give.

## A worked example

An orange pixel of an sRGB picture, on a panel whose red, green and blue are those of Display P3. The signal is 8-bit:
230, 120, 40.

| Step | Red | Green | Blue |
|---|---|---|---|
| Signal, as a share of full | 0.902 | 0.471 | 0.157 |
| De-gamma (power 2.2): share of full light | 0.797 | 0.190 | 0.017 |
| Matrix, sRGB to P3 | 0.689 | 0.210 | 0.043 |
| Gamma (power 1/2.2) | 0.844 | 0.492 | 0.239 |
| Final tables (this panel's white is a little blue: green x 0.99, blue x 0.96) | 0.844 | 0.488 | 0.229 |

The matrix used, one row for each output:

| | from red | from green | from blue |
|---|---|---|---|
| red out | 0.823 | 0.178 | 0 |
| green out | 0.033 | 0.967 | 0 |
| blue out | 0.017 | 0.072 | 0.911 |

Without the matrix the panel would take 0.797 of *its* red, which is deeper than sRGB red, and the orange would look too
strong. Each row adds up to 1, so greys pass through unchanged. The final-table factors are made up for the example.

**Tone curve, or clipping.** A blue sky asks for 200, 400 and 600 cd/m2 per channel on a screen that gives 330. Cutting
each channel off by itself gives 200, 330, 330: a different colour. Scaling all three by 330/600 gives 110, 220, 330: the
same colour, darker. A real tone curve does that gently, starting below the peak.

In pictures: [Colour matrices](colour-matrices.md) and [Tone curves](tone-curves.md).

## On the Dell UP2718Q

The chip has all of these, and more. Which are on differs between SDR and HDR, and the order is partly inferred:
[Picture pipelines](../dell-up2718q/picture-pipelines.md).

| Above | Dell stage | In stock HDR Normal | In the calibrated Reference modes |
|---|---|---|---|
| De-gamma (PQ decode) | A, then 4 for the second pair of curves | On | As stock; the curve into A can be changed, and the stored calibration leaves it alone |
| Tone curve | C | On | As stock |
| 3D table | After C | Changes nothing | [Computed from readings](../dell-up2718q/colour-table.md#what-this-project-loads-instead) |
| Colour matrix | 5 | From the factory, per unit | Replaced |
| Gamma | 6 | On | As stock |
| Final tables | 8 | From the factory, per unit | Replaced by ones that change nothing |

Stock HDR also splits the picture into brightness and colour and back (stages 1 and 3), ahead of the matrix. That is why
colours [do not add up](../dell-up2718q/picture-pipelines.md#what-is-known-about-it) there and a matrix and curves cannot
correct HDR completely. SDR Standard has almost none of these on, and there colours do add up.

What a calibration achieves, measured: [Calibration](../dell-up2718q/calibration.md). Trying the arithmetic on your own
computer: [Colour without a monitor](../tools/colour-without-a-monitor.md).
