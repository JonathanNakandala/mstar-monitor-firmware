# Open questions: colour, latency and inputs

Unanswered questions about colour, latency and inputs of MStar monitors.

Part of [Open questions](../open-questions.md).

## Colour

### Dark colours

* **What it is.** The [3D colour table](../dell-up2718q/colour-table.md) has 17 steps per axis, and the darkest colours fall within one or
  two of them.
* **Known.** Below about 4.5 cd/m2 the calibrated Dell is at its worst: 2.9 on average and 7.4 at most in Reference, 6.4 and 16.8 in
  Reference zoned (delta E ITP, measured on one unit).
* **Not tried.** Sharing the work differently: let the curves ahead of the table spread dark colours over more steps. How the table blends
  between steps, and with how many bits, is not known.
* **Useful for.** Every monitor calibrated with a coarse 3D table, whatever the chip.
* **First step.** In the model, compare a table on evenly spread steps with one behind a curve that stretches the dark end. It needs no
  monitor.

### Uniformity

* **What it is.** A block in the chip evens out brightness and tint across the screen, with a correction measured in the factory.
* **Known.** Stock uses it in two presets and never in HDR. Keeping it on in HDR has run in the emulator.
* **Not tried.** Measuring the evenness of the screen with it on and off, or making a new correction. The block has room for
  five brightness levels and the Dell fills them all alike (code), so a correction that differs between dark and bright may be possible.
* **Useful for.** Large panels and photo work.
* **First step.** Measure 9 or 25 places in SDR with ordinary software. That changes nothing in the monitor.

### SDR calibration without a 3D table

* **What it is.** In SDR the Dell's colours add up, so three curves, a matrix and a final table should correct it.
* **Known.** Red, green and blue add up to white within 0.2 % (measured). In the model such a correction leaves an average error of 0.09
  (delta E 2000, computed).
* **Not tried.** Doing it with the present [SDR tool](../tools/sdr-calibration.md). An early version very probably made what is in the test
  monitor's CAL1 preset, which measured [far worse than that](../dell-up2718q/calibration.md#the-cal1-preset).
* **Useful for.** Everyday use, which is mostly SDR. A graphics card's own curves and matrix may do the same on **any** monitor, without
  touching its firmware (general practice).
* **First step.** Measure red, green, blue and white in your usual preset and check whether they add up.

### The table on other units and monitors

* **What it is.** The published results come from one Dell, one computer and one meter.
* **Known.** Other firmware of the family loads the same kind of tables (code).
* **Not tried.** The same table on a second unit, on another source, or after months. Nor a 3D table on any other monitor, or in SDR.
* **Useful for.** Knowing whether a calibration can be shared or has to be made for each unit. Panels differ, so expect the second
  (guess).
* **First step.** Compare the picture tables of your firmware with the Dell's ([how](other-monitors.md#which-tables-did-the-maker-change)).

### HLG with a real source

* **What it is.** The kind of HDR used by broadcasters. Stock reads it as PQ, which looks wrong.
* **Known.** The [HLG option](../dell-up2718q/hlg.md) gives the standard's greys in the emulator. No firmware read advertises HLG.
* **Not tried.** Any real HLG source; correct strong colours, which need more than one curve per channel.
* **Useful for.** Cameras, set-top boxes and other sources that cannot send PQ. A computer can convert, so it does not need this.
* **First step.** Look for `HLG` in your monitor's EDID with [`mstarfw edid`](../reference/mstarfw.md#edid).

### Sharp scaling

* **What it is.** 1080p on a 4K panel is exactly two by two pixels, yet the scaler blurs it.
* **Known.** The scaler's filters are tables that the firmware loads (code). None of the firmwares read has a sharp setting for this.
* **Not tried.** A filter table that repeats pixels. Whether the hardware takes one is not known.
* **Useful for.** Old games and consoles. A computer's graphics driver can often do it already.
* **First step.** Find the filter tables of your firmware and see how they differ between input sizes.

### Gradients in the menu

* **What it is.** The drawing engine can fill a rectangle with a [colour gradient](../osd/drawing.md#gradients). The stock menus never
  use it.
* **Known.** The firmware's routine and the slopes it gives the engine (code). The emulator draws them approximately.
* **Not tried.** One on a real chip. Only that can show whether it works at all, how the colours are rounded, what the dithering looks
  like and whether it comes before the cut to 32 levels, where the colours start when an edge is clipped, and how long a fill takes.
* **Useful for.** Smoother level bars and test pictures in a menu of your own, on any monitor that draws its menu with this engine.
* **First step.** Run the [demo](../examples/index.md) in the emulator and compare it with its row of plain rectangles.

## Latency and frame sync

### Does the low latency mode help?

* **What it is.** The firmware has ten ways of tying the panel to the source. One, never used by Dell, might skip a stored frame.
* **Known.** The [table of all ten modes](../chip/low-latency.md#the-ten-sync-modes) comes from code. The delay was never measured.
* **Not tried.** Filming it. The test is ready and has only been used on made-up films.
* **Useful for.** Games. The [clock and reader](../chip/low-latency.md#testing-it) work for **any** monitor, for example to compare two
  presets.
* **First step.** Film your own monitor in two of its normal settings. It changes nothing in the firmware.

### Skipping the stored frame

* **What it is.** The delay probably comes from showing a complete, stored picture (inferred). A path past the frame store would save
  about 17 ms at 60 Hz.
* **Known.** The Samsung G5 seems to have a menu switch for low input lag (inferred from its texts). The Dell has the code and no
  switch.
* **Not tried.** What the Samsung's switch changes in the hardware, compared with the Dell's unused mode.
* **Useful for.** All monitors on this chip, and most of all 60 Hz ones, where a frame lasts longest.
* **First step.** Compare the two firmwares' sync code in Ghidra.

### 24, 50 and 75 Hz

* **What it is.** Outside 58 to 62 Hz the Dell runs at 60 Hz by itself, so films at 24 Hz are shown unevenly and 75 Hz drops pictures.
* **Known.** The modes used are read from code. The unused modes 2, 3, 4 and 7 may lock at other places or ratios (inferred).
* **Not tried.** Driving the panel at 48 or 50 Hz. The panel's lowest rate is not known.
* **Useful for.** Film viewers, and European broadcast at 50 Hz.
* **First step.** See in the emulator which mode your firmware picks for each rate.

### FreeSync on a monitor that does not offer it

* **What it is.** The panel waits for the source instead of the other way round.
* **Known.** The Dell's firmware follows a source that says it uses FreeSync but never advertises it, and applies no lowest rate. KTC, HP,
  Samsung and Dough advertise [their ranges](../other-monitors.md#freesync-ranges) (code).
* **Not tried.** Anything on the panel. It may flicker, change brightness or lose the picture.
* **Useful for.** Owners of older 60 Hz monitors, if the panel accepts it.
* **First step.** Read [the warning](../chip/latency.md#freesync), then compare your firmware's FreeSync code with the KTC's.
  Do not force it on the monitor.

## Inputs

### What your monitor advertises

* **What it is.** The EDID tells a computer which sizes, rates and HDR kinds it may send. It is often wrong or incomplete.
* **Known.** The firmware files read hold hundreds of descriptions, many for other products. Only some are ever served.
* **Not tried.** Checking the stated HDR peaks against a measurement on any monitor but the Dell.
* **Useful for.** Everybody whose computer does not offer a mode that the monitor can show.
* **First step.** Read the EDID your computer received and compare it with those in the update file:
  `poetry run mstarfw edid list FILE`.

### Changing the EDID

* **What it is.** A corrected description could add FreeSync, HLG or a true HDR peak without other changes.
* **Known.** The Dell serves stored copies: the settings memory for DisplayPort, a small memory beside each HDMI connector. Changing the
  firmware's built-in ones would not change what HDMI says (code).
* **Not tried.** An editor that changes a field in an image and fixes the checksums. No tool here does that.
* **Useful for.** Any monitor. On the computer's side, Linux and Windows can override an EDID without touching the monitor (general
  practice): try that first.
* **First step.** Override it on the computer, and only with modes the monitor already handles.

### Three or four pictures at once

* **What it is.** The Dell shows two inputs together. The chip can very likely do four (inferred).
* **Known.** The Dough (4K), HP U28, LG 28MQ780 and Samsung G5 firmware has complete four-window layouts; the Dell's are unfinished
  (code). No menu was shown to offer more than two. Four were set up in the emulator, which shows no picture. All of it:
  [Showing several inputs at once](../chip/windows.md).
* **Not tried.** Three or four pictures on any monitor, and whether the memory is fast enough.
* **Useful for.** Large and ultra-wide monitors with several computers.
* **First step.** On a Dell, see which of the six pairs of inputs work in PBP. It uses only Dell's menu.

### A volume control

* **What it is.** The Dell's line-out has no volume control, but the chip has a level control for sound.
* **Known.** The firmware always sets it to 0 dB, not turned down, and sets it again whenever the sound comes back (code, emulator). All
  of that goes through one small routine. A test change there kept a lower level through input changes, signal loss, mute, format changes
  and standby, and full level was never set in between (emulator). It is in [`examples/volume/`](../examples/index.md), marked emulator only.
* **Not tried.** Any other level on a monitor, or whether the line-out follows this control. Clicks are possible. Lifting the mute sets
  more level registers than setting the level does. If they add up, the sound could change after a mute, so a volume row should keep
  them all alike.
* **Useful for.** Active speakers without their own control. The computer's own volume often does the same.
* **First step.** A short listening test on a monitor, with a quiet source: lower the level, listen, mute and unmute, listen again.

### Something drawn over the picture

* **What it is.** A crosshair, timer, ruler or status display, drawn by the monitor itself.
* **Known.** The menu layer is mixed in after the 3D colour table (seen), and the custom menu shows that added code can draw on it (seen). A
  new cross was drawn in the [emulator](../osd/drawing.md#a-first-cross), but only while the menu is open.
* **Not tried.** An overlay that stays while the menu is closed, and a second layer. Whether the backlight zones react to the layer is not known.
* **Useful for.** Games, lining things up, or a small display for input and refresh rate. [More ideas](../osd/drawing.md#ideas).
* **First step.** Find out in the emulator which registers switch the layer on, then keep a small one on without the menu.
