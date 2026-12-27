# Open questions: backlight and panels

Unanswered questions about the backlight, local dimming and panels of MStar monitors.

Part of [Open questions](../open-questions.md). What is known today is on [Backlight and dimming](../chip/backlight.md) and
[Latency and refresh](../chip/latency.md).

## Backlight and local dimming

The dimming algorithm is ordinary software on the main processor. It can be read, copied and changed, which is unusual for a monitor.

### Small bright objects

* **What it is.** The chip gives the firmware two numbers per zone: the average and the brightest pixel. Aim at the average, and stars
  and subtitles are dim. Aim at the brightest, and they glow. There are choices in between.
* **Known.** In the [simulator](../tools/backlight-simulator.md), aiming at twice the average but never above the brightest pixel made
  subtitles about twice as bright as HDR Normal does (151 to 313 cd/m2). Simulated only, with assumed optics.
* **Not tried.** Any such rule on a real screen; rules that also use the picture's histogram, which the chip counts as well (code).
* **Useful for.** Any zoned LCD, and most of all few, large zones, where every highlight is small next to its zone.
* **First step.** Write it as an [`Algorithm`](../tools/backlight-simulator.md#trying-another-algorithm) and check that it still wins with
  other optics settings.

### Fading by time, not by picture

* **What it is.** Zones move a fixed share of the way to their new level at each update.
* **Known.** The Dell's share is slow and that of the KTC and Cooler Master fast (code). The update seems to run once per picture
  (inferred).
* **Not tried.** A fade counted in milliseconds. If the update follows the picture rate, zones fade 2.7 times faster at 160 Hz than at
  60 Hz, and their speed changes all the time with FreeSync (computed from that inference).
* **Useful for.** Monitors with zones and a high or variable refresh rate.
* **First step.** Give the Python model only every second picture of a scene, which imitates half the rate, and compare the fades in
  milliseconds.

### Scene cuts and flicker

* **What it is.** After a cut the zones should jump. During a slow change they should not. Telling the two apart badly gives late
  highlights or flicker.
* **Known.** Stock skips the smoothing on a big change (code). Faster fades gave about three times the flicker beside a blinking box
  (simulated).
* **Not tried.** Using the histogram to see a cut, or a small dead band so that tiny changes do not move a zone.
* **Useful for.** Films with subtitles, desktops with a moving cursor on dark backgrounds.
* **First step.** `score --quick` in the [simulator](../tools/backlight-simulator.md#with-the-dells-curves) prints `blink_swing` for each idea.

### Halo size with more zones

* **What it is.** A halo comes from the LCD letting through some of the zone's light. More zones make it smaller, not darker.
* **Known.** The Dell has 384 zones, the KTC and Cooler Master 576. The blur that lifts neighbouring zones is a set of weights in the
  firmware, and [`mstarfw fald info`](../reference/mstarfw.md#fald-info) reads it.
* **Not tried.** Which weights suit which zone count. The light spread of one zone was never measured on any monitor.
* **Useful for.** Anyone tuning a mini LED monitor.
* **First step.** The next question.

### Checking the simulator on other zone counts

* **What it is.** The [simulator](../tools/backlight-simulator.md#your-own-picture-and-your-own-number-of-zones) takes any zone grid, but
  only the Dell's 24 by 16 zones were compared with the firmware and with a meter.
* **Known.** The KTC and Cooler Master (32 by 18) have a profile with rise, fall, thresholds and neighbour weights from their firmware.
  Their curves, power limit and picture modes are assumed. The light spread is assumed for every monitor.
* **Not tried.** Reading the missing settings, and comparing white windows of several sizes with a colorimeter.
* **Useful for.** Everyone whose monitor is not the Dell.
* **First step.** With no monitor: run a picture of your own at your monitor's zone count and say what looks wrong. With one and a
  meter: measure white windows from 1 to 100 % of the screen.

### How the 576-zone monitors talk to their LEDs

* **What it is.** The levels go to LED driver chips in a message, in a form that depends on the driver chip.
* **Known.** The Dell sends 794 bytes to 24 drivers with 16 outputs each. The KTC's message has another form, one byte per zone and a
  checksum (emulator). No driver part was identified on any board.
* **Not tried.** Working out which byte is which zone, and at what rate the LEDs flicker.
* **Useful for.** Owners of a KTC M27P20P or Cooler Master GP27U, and anyone who builds a virtual panel for them.
* **First step.** Capture the messages in the emulator for a picture with one bright corner. Never send your own to real drivers.

### Finer steps in the dark

* **What it is.** The Dell sends a zone's level as one of 101 steps. Near black one step is a visible jump.
* **Known.** The firmware works with 1,600 steps and rounds at the end. A [recipe](../dell-up2718q/patch-recipes.md#picture-and-light)
  for finer steps has run in the emulator and cannot be installed yet.
* **Not tried.** Whether the real drivers show the finer values.
* **Useful for.** Dark films, on a board whose drivers take more bits than the firmware sends.
* **First step.** On the Dell image, count the different levels the firmware sends in the emulator during a slow fade.

### Dimming in SDR

* **What it is.** Stock keeps all zones equal for SDR in most presets, so black stays at about 0.37 cd/m2.
* **Known.** A version for the Dell has run in the emulator. At half strength the model puts black at 0.12 cd/m2 instead of 0.22
  (simulated).
* **Not tried.** A real screen. The same white would change with its size, as [HDR does](../dell-up2718q/calibration.md#not-covered),
  so a calibrated SDR preset would no longer be right.
* **Useful for.** Films in SDR. Not for colour work.
* **First step.** Compare strengths in the simulator with desktop and subtitle scenes.

### Pixel compensation

* **What it is.** Hardware that brightens pixels whose zone is dimmed, to keep faint detail.
* **Known.** The switch and tables are in the Dell's firmware and never used (code). As a best case in the simulator it makes dim scenes
  nearly exact.
* **Not tried.** Whether the block works, and which light spread its tables expect. The tables have to match the real optics.
* **Useful for.** All zoned monitors on this chip.
* **First step.** Look whether another monitor's firmware switches it on. None read so far does.

## Other panels

### Higher refresh rates

* **What it is.** The chip can drive panels much faster than the Dell's.
* **Known.** Per link, the boards read use four lanes at 5.4 Gbit/s, and the faster ones use two links or drive two halves (code). The
  Dell has one link: at most about 64 Hz at 10 bits per colour or 80 Hz at 8 (computed). The limit is the link and the panel, not the
  firmware.
* **Not tried.** Any other rate on any monitor. A panel may refuse it, show nothing, or be driven outside its timing.
* **Useful for.** Understanding a 100 to 160 Hz monitor. There is little to win on the Dell.
* **First step.** In the emulator, note the output timing your firmware sets for each input rate.

### Overdrive for your panel

* **What it is.** A table says how much to push a pixel for each change from one grey to another. Too little smears, too much leaves
  bright trails.
* **Known.** The table is **the same, byte for byte,** in the Dell, KTC, Cooler Master, LG 28MQ780, HP and Dough firmware, although their
  panels differ. Only the Samsung G5 has its own (code). So most makers probably shipped the chip maker's default and set only a
  strength (inferred). The Dell uses 3 and 20; the KTC goes
  up to 63. What the table holds: [Overdrive](../chip/overdrive.md).
* **Not tried.** A table made for one panel. No table depends on the refresh rate, HDR or temperature in the Dell (code), and pixels do
  respond differently with each.
* **Useful for.** Every fast LCD on this chip, and above all those with variable refresh.
* **First step.** Extract your table with [`mstarfw tables`](../reference/mstarfw.md#tables) and compare it with another monitor's.
  Measuring needs a light sensor and an oscilloscope, or a phone at 240 pictures a second as a rough check.

### 8 bit, 10 bit and dithering

* **What it is.** A panel link with fewer bits leaves room for speed. Dithering then hides the missing steps.
* **Known.** The Dell's link carries 10 bits per colour. Whether the panel is truly 10 bit, or 8 bit with dithering, is not known, nor
  whether the chip dithers before the link.
* **Not tried.** Finding the dither block, or looking at a slow grey ramp under a microscope.
* **Useful for.** Fast monitors that drop to 8 bits at their highest rate, and people who care about banding.
* **First step.** Compare, in the emulator, what the firmware writes to the panel link for a low and a high refresh rate.

### Panels driven in two halves

* **What it is.** The KTC and Cooler Master send the picture as a left and a right half (code).
* **Known.** The Dell sends one whole picture instead.
* **Not tried.** Where the halves meet, whether overdrive and dimming reach both alike, and whether a wrong setting shows as a seam.
* **Useful for.** Any 4K panel above about 80 Hz on this chip.
* **First step.** Compare the picture registers for the two halves in an emulator run.

### OLED

**Everything here is a guess.** No OLED firmware for an MStar chip was seen. The one OLED monitor in the project's catalogue, the
Dough Spectrum Black, appears to have a Realtek chip.

* **What it is.** An OLED has no backlight, so the zones, halos and fades of this site do not apply.
* **What might carry over.** The way of working: measure with several patch sizes, check whether red, green and blue add up to white, and
  correct with curves, a matrix or a [3D table](../dell-up2718q/colour-table.md). OLEDs dim large bright areas to limit power, which
  gives the same "white depends on its size" problem as zones do.
* **Not known.** How such a firmware limits brightness and evens out wear, and which part of that is in the panel's own electronics.
  Those limits protect the panel: leave them alone.
* **Useful for.** Owners of an OLED monitor who want to know whether anything here helps.
* **First step.** [`mstarfw identify`](../tools/inspecting.md) on the update file. If it is not an MStar image, only the methods help.

### Few zones or none

* **What it is.** The firmware of the Samsung G5, HP U28, LG 28MQ780 and Dough sets up 8 to 24 zones (code).
* **Known.** The numbers may be left over from a template (inferred). How these boards set their backlight was not worked out.
* **Not tried.** Finding out whether any zone level reaches hardware there.
* **Useful for.** Owners who wonder whether their "local dimming" does anything.
* **First step.** Film a white square moving across black in a dark room: that needs no tool at all.
