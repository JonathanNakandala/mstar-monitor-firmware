# Other monitors, one by one

Firmware of KTC, Cooler Master, Dough, LG, HP, Samsung and Dell monitors with MStar scaler chips, monitor by monitor: chip and parts,
versions, and how far each runs in the emulator.

**None of them was written to or tested as a real monitor**: everything
comes from the makers' update files. The [Dell UP2718Q](../dell-up2718q/index.md) has its own section.

| Monitor | Chip | In the emulator | Zones in the firmware | [Signature](../signatures.md) in the file |
|---|---|---|---|---|
| [KTC M27P20P](ktc-m27p20p.md) | MST9U4 | Menus, buttons, messages, a video source | 576 | None found |
| [Cooler Master GP27U](cooler-master-gp27u.md) | MST9U4 | Same | 576 | None found |
| [Dough Spectrum One](dough-spectrum-one.md) | MST9U4 | Main menu, buttons, messages | 16 or 32, by version | None found |
| [LG 28MQ780, 27GP950, 27GL850](lg.md) | MST9U4, MST9U5 | Main loop on two, no menu | 24, 64, 24 | None found |
| [HP U28 4K HDR](hp-u28.md) | MST9U4 | Main loop only | 8 | **Yes**, and checked at start |
| [Samsung Odyssey G5](samsung-odyssey-g5.md) | MST9U4 | Start screens, source list, messages | 8 | None found |
| [Dell UP3218K](dell-up3218k.md) | MST9U4 | Menus, buttons, messages, a video source | None found | None found |
| [Dell S718QL](dell-s718ql.md) (projector) | MST9U3 | Main loop only | None found | None found |

A small number of zones is a setting in the firmware. Whether the product really dims in zones is not known.

Facts are marked *code* (read in the firmware), *emulator* (seen when it ran there) or *inferred* (a conclusion that could be wrong), as
[on the chip pages](../chip/index.md#how-it-is-known). Numbers for brightness and refresh are what the firmware **tells a computer**, not
measurements.

Side by side: [subject by subject](compared.md), [what each tells a computer](edids.md), [refresh ranges and HDR claims](../other-monitors.md), [several inputs at once](../chip/windows.md#monitors-compared),
[how each draws its menu](../osd/approaches.md#which-monitor-uses-which-and-how-that-is-known), [control codes](../control-codes/index.md) and
[who checks a signature](../signatures.md#monitor-by-monitor) and
[what the tools can do with each](../support.md).

## The same for all of them

* `mstarfw identify`, `check`, `extract` and `compare` work. Unpacking and packing again gives the same file.
* A changed copy is **for the emulator only**, and `mstarfw` says so each time: nobody has tested one on these monitors.
* No route to their flash was tried. [What the flash tool says](../tools/flash-tool.md#the-tool-refuses-my-monitor), and what it would take.
* **Do not send vendor control messages** to the real monitor. Some of them erase flash or change registers, and reading one's name does not
  tell you which. [Why](../start-with-your-monitor.md#4-try-control-messages).
* No files are offered here. Get the update from the maker, then compare its SHA-256 with the page
  ([how](../firmwares.md#getting-a-firmware-file)).

For a monitor that is not listed: [Start with your monitor](../start-with-your-monitor.md).
