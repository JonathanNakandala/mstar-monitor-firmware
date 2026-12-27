# The chip family and open questions

The MST9U4 is one of a family of MStar scaler chips. Below are the members seen, how to tell them apart and what is still
not known. Nothing here comes from a data sheet or from the maker.

## Names seen

| Chip | Seen in | What is known | How it is known |
|---|---|---|---|
| MST9U4 | Dell UP2718Q and UP3218K, KTC M27P20P, Cooler Master GP27U, LG 28MQ780 and 27GP950, Samsung G5, HP U28, Dough Spectrum One | The chip everything on this site is about | Code |
| MST9U3 | Dell S718QL projector | Same kind of main processor (inferred). Different boot code and memory addresses, and some different registers | Code, emulator |
| MST9U5 | LG 27GL850 | Same kind of main processor (inferred). Boot code is largely the same; the memory controller registers differ | Code, emulator |
| MST9U1 | No monitor | The name appears as text inside some applications. It is **not** the chip in them | Code |

No other member, and no monitor with an MST9U1, has been seen. What separates the three chips in hardware (speed, inputs,
panel links) is not known. Of the LG 27GL850 the whole program is there, but not its settings.

## How to recognise the chip in a firmware

The boot code states it, as text near address `0xFF00` in the flash image, such as `MST9U4`. The
[firmware tool](../tools/inspecting.md#step-2-which-chip-and-what-is-on-the-board) reports it. Trust that text over a chip
name found inside the application: some applications carry names of other chips.

## Same chip, different monitor

Monitors with the same chip differ a lot, because the maker's board and software decide what is used:

* **Screen size, refresh rate and panel link.** Others drive faster panels: [other monitors](index.md#in-other-monitors).
* **Backlight zones**, from 8 to 576: [backlight](backlight.md#other-monitors).
* **Memory.** Boot codes set up one, two or three memory controllers (inferred).
* **Menu style.** Drawn layers or character cells: [how different monitors make their menus](../osd/approaches.md).
* **Outside chips.** USB hubs, USB-C controllers, and on some boards an extra input chip in front of the scaler (inferred).
* **Signed firmware.** Some makers [check a signature](../signatures.md). The HP U28's start-up code does (code), so changed
  firmware would probably not start there; never seen on a real HP.

The register layout is the same where it was compared, for the video receivers and the backlight block (code). The
picture tables are mostly the same too: 59 of the 61 that the Dell and KTC firmware both have are identical byte for byte,
overdrive included (code). See [Other monitors](../other-monitors.md).

## What is still not known

Most important first.

| Question | Why it is open |
|---|---|
| Does any conclusion read from code hold on the real chip? | Only a small part has been observed. Much rests on the emulator |
| Which processor releases which at power-on | Not visible in the software |
| What most video scaler registers do | No documentation; changing them to find out is risky |
| The real speed of each processor, and the memory clock | Never read or measured |
| DRAM size, and its bandwidth | Set-up code only; no chip markings read |
| Whether the data cache writes through | The firmware works either way in what was read |
| How the two processors share the flash chip | No code takes a lock |
| Whether extra instruction groups (floating point, vector) exist in the silicon | No firmware uses them |
| Which control-message engine is which connector | Not traced |
| What drives the fan request input | Outside the firmware |
| What an unpowered or unclocked block does when read | One freeze suggests it hangs |
| What the secure processor writes to memory | Off limits |
| Dithering, and the exact order of some picture stages | Inferred only |
| The LED driver part, the LED flicker rate, and the panel's own timing controller | Not identified |
| Whether a watchdog could be armed usefully | Never tried |

Questions with more background, and a first step for each, are under [Open questions](../open-questions.md).

Most of the above would need measurements on the monitor or its board. Changing unknown registers on the project's only unit to find
out is not worth the risk.
