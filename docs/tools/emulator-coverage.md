# What the emulator does and does not emulate

The [emulator](emulator.md) runs the monitor's real program on a processor that is copied in detail. Around it is just
enough pretend hardware for the program to carry on.

* **The program's decisions are real:** what a button does, what a message answers, which registers it sets.
* **What the hardware would make of that is missing.** No video goes in and no picture comes out, apart from the menus.

| Really run | Pretended | Not there |
|---|---|---|
| Main program; standby program of some monitors | Processors, memory, copy engine, timer | Video picture, colour and HDR result |
| | Buttons, settings memory, control messages | Panel and light |
| | The registers a video source would change | Secure processor |
| | Menu drawing | |

## Processors and memory

| Part | Emulated? | Notes |
|---|---|---|
| AEON main processor | **Yes** | Every instruction the firmwares were seen to run ([which](../chip/instructions.md)). It stops at one it does not know. Compared with the vendor's simulator: [results](../how/emulator-trust.md#the-processor) |
| 8051 standby processor | **Partly** | See [below](#standby) |
| Secure processor | **No** | Its program is never loaded or run. Copy protection does not exist here |
| Main memory and on-chip memory | **Yes** | |
| Flash | **Yes**, for reading | A model of erasing and writing, with power loss, exists for tests of the Dell's flash code |
| Data cache | **No** | An optional check (`--dcache`) reports a forgotten flush |
| Copy engine (DMA) | **Yes** | With its CRC-32, which the start-up check uses |
| Interrupts | **Partly** | The 1 ms timer always; others only where a test raises them |
| Watchdog, delay timer | **Optional** | `--watchdog`, `--timer-model`. Otherwise short waits end at once |

## Around the chip

| Part | Emulated? | Notes |
|---|---|---|
| Buttons | **Yes** | As key codes. On the KTC and GP27U most keys only have numbers, as what they are is not known |
| Settings memory (EEPROM) | **Optional** | Starts empty or from your own file. Without it the firmware uses its defaults |
| Control messages (DDC/CI) | **Yes** | The message is handed to the firmware and its real code answers. The wires, their speed and their errors are not there |
| Video source | **Only what the firmware reads** | Size, rate, HDR and FreeSync information. No pixels |
| Reading and changing the EDID | **Partly** | Synthetic sources can read it back |
| USB hub and sound | **No** | |
| Fan, supplies, power light | **Only the pin's value** | What is wired to it is inferred |
| Flashing over USB or HDMI (ISP) | **No** | That is done by the chip, not by the firmware. `fwtool` is tested on a separate fake chip |

## Picture and light

| Part | Emulated? | Notes |
|---|---|---|
| Menus | **Yes**, on some monitors | [Menu emulation](../osd/emulation.md) |
| Scaling, colour, tone curves, 3D table | **No** | You can see which values the firmware loads, not what they do to a picture |
| HDR | **The decisions only** | On the Dell an HDR10 source switches the firmware to HDR and greys out Brightness ([not Contrast](#known-differences-from-the-monitor)). The picture is not there |
| Local dimming | **The firmware's calculation** | From zone statistics to LED levels, on the Dell. The light is a guess: [Backlight simulator](backlight-simulator.md) |
| Two windows (PIP, PBP) | **The menu side only** | No second picture |
| Overdrive, uniformity, sharpness | **No** | |
| Panel link and panel | **No** | |

## What happens when the program touches a register

Behind most registers there is no pretend hardware, only a list saying "this one may be used". The picture shows how an answer is found.

```mermaid
flowchart TD
    R["Program reads<br/>or writes a register"] --> D{{"Belongs to a<br/>modelled part?"}}
    D -- "yes" --> M["The model<br/>answers"]
    D -- "no" --> T{{"In the board's<br/>table?"}}
    T -- "no" --> S["Stop with<br/>an error"]
    T -- "yes" --> F{{"Has a rule?"}}
    F -- "yes" --> V["For example<br/>'ready'"]
    F -- "no" --> P["Gives back the last<br/>value written, or 0"]
```

* **Stopping is on purpose.** An unknown register that quietly answers 0 would send the program down a path nobody checked. A new monitor
  therefore stops often at first; `emu discover` runs on, lists these registers and proposes answers: [Adding a monitor](add-monitor.md).
* **Each row of the table has a grade**: confirmed, inferred or unknown.
* A pretend video source lays its own values over the ones for size, rate and HDR.

## Which chip parts it has

For those who want to add one: most are modules in `emulator-rs/crates/emu-devices`; the processors and memory
have crates of their own.

| Part of the chip or board | State |
|---|---|
| Main processor, flash (reading), memory | Modelled |
| Standby processor (8051) | Modelled, attached for [some monitors](#standby) |
| Copy engine with its CRC-32 | Modelled |
| Flash controller and a flash chip that can be erased and written | Modelled; writing is used in tests only |
| Settings memory, HDMI EDID chips, I2C on plain pins | Modelled |
| Unit that receives control messages | Modelled from the received message on |
| Button voltage | Modelled; you give the value |
| Backlight data: copy unit and serial link to the LED drivers | Records what is sent |
| Drawing engine and menu layers | Modelled, off unless a command or option needs them; some pixel rules are inferred |
| Timer, watchdog | Modelled, off unless switched on |
| Input measurement and picture statistics | Answer with the values you choose |
| Secure processor | **Stand-in**: says it is ready and confirms what it is told. Runs nothing |
| Second input chip of the KTC and GP27U | **Stand-in** that answers byte by byte |
| Waits during start-up on other monitors | **Fixed answers** |
| Scaling, HDR, 3D table, overdrive, panel output, HDMI electronics, sound | **Plain memory**: a register keeps what was written, and nothing happens |

## Known differences from the monitor

Found by comparing the emulator with the real Dell UP2718Q.

| What | On the monitor (seen) | In the emulator | Cause |
|---|---|---|---|
| Contrast in Dell's menu while HDR is on screen | Greyed out | The row is bright | Not known |

So a row that looks usable in the emulator may be greyed on the monitor. What Contrast does in HDR:
[Menu map](../dell-up2718q/menu-map.md).

## Time

Time is counted in instructions: 2,000 of them make one millisecond on the monitor's clock. So the same run always gives
the same result, which is what tests need. It also means that **no time in seconds from the emulator can be trusted**, and
faults that depend on exact timing may not show. Special tests vary the timing on purpose:
[Testing patches](../how/patch-testing.md).

## Standby

| Monitor | What happens |
|---|---|
| KTC M27P20P, Cooler Master GP27U | The 8051 program runs beside the main one |
| Dell UP2718Q | Both programs run together in the test suite only: sleeping, buttons, waking by a source. In normal use the main program runs alone and its button byte is supplied. `emu pm` runs 8051 scenarios |
| Others | Not modelled |

## Which monitors

| Monitor | Boots | Buttons | Menus | Video source | Messages |
|---|---|---|---|---|---|
| Dell UP2718Q | yes | yes | yes | DisplayPort, HDMI, HDR | yes |
| Dell UP3218K | yes | yes | yes | DisplayPort | yes |
| KTC M27P20P | yes | yes | yes | DisplayPort, HDMI | yes |
| Cooler Master GP27U | yes | yes | yes | DisplayPort, HDMI | yes |
| Samsung Odyssey G5 | yes | yes | start screens and source list | choosing HDMI | brightness, on both versions tried |
| Dough Spectrum One | yes | yes | main menu, with a work-around | no | yes, on all 13 versions |
| LG 28MQ780 | yes | remote-style | no | no | only those between its two chips |
| LG 27GP950 | yes | no | no | no | only those between its two chips |
| HP U28 | yes, with its signature check skipped | no | no | no | - |
| Dell S718QL projector | yes | no | no | no | - |
| LG 27GL850 | starts, but [does not reach its main loop](../monitors/lg.md#in-the-emulator) | no | no | no | no |

"-" means not recorded. Versions are listed under [Firmwares](../firmwares.md). `emu board list` prints the profiles.

HP's image is signed, and the emulator skips that check so that the code can be read further. This is a switch in the
emulator only. It does nothing to the file or to a monitor.

## Guesses

Many registers simply answer with the value that makes the firmware go on, such as "memory is ready". Most of these answers
do not matter and some do: they were [tested](../how/emulator-trust.md#which-guesses-matter). To see which registers and
memory a run used, use `emu trace` with `--census`.
