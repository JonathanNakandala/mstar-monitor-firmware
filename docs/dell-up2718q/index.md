# Dell UP2718Q

The Dell UP2718Q is a 27-inch 4K HDR monitor with an MStar MST9U4 scaler chip and a backlight of 384 zones (24 by 16). Its firmware is
the one studied most here: picture, HDR, calibration, menus and changes of its own.

| Part | What it is |
|---|---|
| Scaler | MStar MST9U4 |
| Flash | 16 MiB, Macronix (its ID was read; that it is an MX25L12835F is inferred) |
| USB hub | Microchip USB5734; it also carries the flash access over USB |
| Panel | LG Display (inferred from the update file name) |
| Stock firmware | M2T102, signed |

## Pages

* [Best settings without custom firmware](best-settings.md): what to set if you never flash anything.
* [Picture pipelines](picture-pipelines.md): what happens to SDR and HDR video inside the monitor.
* [Before and after](before-and-after.md): what Dell's firmware did and what it does now.
* [What it can do](capabilities.md): every feature of the custom firmware and tools, and its state.
* [Calibration](calibration.md): how accurate it was, what was changed, how accurate it is now.
* [How the calibration was reached](calibration-story.md): what was tried first, and why it took a 3D table.
* [HDR modes](hdr-modes.md): Reference, Reference zoned and Pleasing, and why.
* [HLG](hlg.md): the broadcast kind of HDR.
* [Live calibration](live-calibration.md): correcting colour in memory over the USB cable.
* [Stored calibration](stored-calibration.md): keeping the result after power-off.
* [3D colour table](colour-table.md): what tests on the monitor showed.
* [Menu map](menu-map.md): every row of Dell's menu and of the Custom menu, with pictures.
* [EEPROM map](eeprom.md): where settings, time on and factory calibration are stored.
* [Factory mode](factory-mode.md): Dell's service state, what it changes and what to leave alone.
* [Control from a computer](control.md): what can be read and set, and why to take care.
* [Control codes](../control-codes/monitors/dell-up2718q.md): every known code, with its values.
* [Inside Dell's program](inside-the-program.md): its parts, their size, and how much is understood.
* [Dell's own software](dell-software.md): what the driver, Display Manager, calibration program and updater do.
* [Stock faults](stock-faults.md): bugs found in Dell's firmware, and the fixes.
* [Overscan](overscan.md): which HDMI signals lose their edges, and how to avoid it.
* [Custom firmware](custom-firmware.md): what is installed on the test unit and what is not.
* [Building the menu](build-the-menu.md): from the source to a running monitor, and back.
* [Patch recipes](patch-recipes.md): each change this project made, and its state.

General chip and flash details are under [Architecture](../architecture/index.md).

## Things that catch people out

* HDR keeps some colour settings from the Movie, Game and Custom Color presets, even after choosing Standard. Before an
  HDR measurement choose Standard, switch the mains off and on, then turn Smart HDR on.
* **Contrast still acts in HDR although the menu greys it out.** Set it to 75 before turning Smart HDR on. With 50 stored, a
  10 % white patch in Vivid read 594 cd/m2 instead of 1,042 (seen).
* 75 is the neutral Contrast setting: the picture is passed on unchanged. Above it the picture is amplified, so the brightest
  steps should run together (code; that they do is inferred).
* Changing contrast, a colour gain or the preset **from the computer** while HDR is showing dims HDR to about 73 %.
  Setting the old value again does not help; switching Smart HDR off and on does (seen).
* With Smart HDR off, the monitor tells the computer it has no HDR.
* On stock firmware, the control message "set VCP `0C`" with a value above 2 leaves wrong colours that survive a power
  cycle (emulator only, never tried on a monitor). Do not send it.
