# What runs when

The chip shows 60 pictures a second, but the program that controls it has no such rhythm. Some work is done by software and some
by hardware. Knowing which, and how a change gets from one to the other, helps you decide **where a change of your own belongs**.
One frame of local dimming serves as an example.

It describes the Dell UP2718Q, read in its firmware and run in the [emulator](../tools/emulator.md). The words for how a thing is known are
those of [The chip](../chip/index.md#how-it-is-known).

## Who does the work

From the slowest to the fastest. The further down, the less a mistake in your code can slow it, and the less your code can reach.

| Who | When | Does | How it is known |
|---|---|---|---|
| Main loop | Over and over, as fast as it gets round | Inputs, menu, control messages, power, saving | Code |
| Timer interrupt | Every millisecond | Counts time; starts the message to the LED drivers | Code |
| Message interrupt | When bytes from the computer arrive | Collects them. The main loop acts on them | Code |
| Picture interrupt | Probably once a frame | Works out the backlight zones | Code; "once a frame" inferred |
| Hardware | All the time | Moves, scales and colours every pixel; mixes in the menu; measures the zones | Inferred: no code touches pixels of the video |
| 8051 | All the time, on its own | Buttons, light, standby | Code |

Two things follow:

* **A slow or stuck main loop does not stop the picture** (inferred), but it stops buttons, menu and messages. So code you add to the
  loop must do a little and return.
* **No code was found that touches a pixel of the video.** So a feature that needs that, such as a new sharpening method, is
  probably out of reach. Software chooses what the hardware blocks do.

The numbers of the interrupts and the order of the loop are under
[Start-up, interrupts and timing](../chip/running.md#the-interrupt-controller).

## How a change reaches the hardware

There are several ways, and which one is used depends on how much is changed and whether it may be seen half done.

```mermaid
flowchart TD
    P["Program wants<br/>a change"] --> Q{"What is it?"}
    Q -- "pin, timer,<br/>clock" --> D["Write the register"]
    Q -- "picture setting" --> L["Add to a list<br/>in DRAM"]
    Q -- "large table" --> T["Prepare the table<br/>in DRAM"]
    L --> H["Hardware applies<br/>the whole list"]
    T --> C["Hardware copies<br/>it in"]
```

| Way | Used for | Details | How it is known |
|---|---|---|---|
| Direct write | Pins, timers, clocks, start-up | Takes effect at once | Code |
| Write list | Most scaler registers | Each entry is 8 bytes: which register, which bits, what value. The program fills the list, pads it, starts the hardware and waits for a "busy" bit | Code, emulator |
| Table download | HDR curves, [3D colour table](../dell-up2718q/colour-table.md) | The hardware reads the table from DRAM. Two such channels are used | Code |
| Through a port | Overdrive table (33 by 32 levels) and other small tables | The program writes value after value to one address | Code |
| Copy engine | Flash to DRAM | Checks a CRC-32 on the way | Code |
| Message engine | Zone levels to the LED drivers | Sends a prepared message over [SPI](../glossary.md) | Code, emulator |

The point of the list is that the settings change **together**. That the hardware applies it between two frames is likely but
inferred.

**If you search for what writes a register**, a direct write is easy to find and a list entry is not: the address is data, not part of an
instruction. The emulator follows both: [what it can do](../tools/emulator.md#what-you-can-do).

**If you write code that prepares data in DRAM**, remember the [data cache](../chip/memory.md#caches). The hardware reads DRAM, not the
cache, so the data must be flushed first. The emulator has an option that reports a forgotten flush.

## Example: one frame of local dimming

Software and hardware take turns. The hardware measures, the software decides, the hardware sends.

```mermaid
flowchart TD
    A["Hardware measures<br/>each zone"] --> B[("DRAM:<br/>measurements")]
    A -. "picture interrupt" .-> C
    B --> C["Main processor<br/>works out 384 levels"]
    C --> D[("DRAM:<br/>message")]
    D -- "about 2 ms later" --> E["Hardware sends<br/>794 bytes over SPI"]
    E --> F["LED drivers"]
```

What the software does with the measurements, in this order (code):

| Step | What and why |
|---|---|
| 1. Mix | HDR Normal takes the average of the zone, Vivid the brightest value. The average keeps small bright dots from lighting a whole zone. The brightest value keeps them from looking dim |
| 2. Spread | A lit zone beside a dark one would show an edge. The neighbours are only raised, never lowered |
| 3. Smooth | Each update moves a small part of the way to the target, so the light does not flicker. When the whole picture changes a lot, as at a cut, the smoothing is reduced |
| 4. Strength | One number between "all zones equal" and "each zone by itself". Ordinary SDR uses the first end, HDR the second |
| 5. Curve | Fits the level to what the LEDs give |
| 6. Limit | Protects LEDs and supply. **This is [the only protection found](../chip/backlight.md#limits-and-heat): never raise it** |

* The levels belong to a frame already measured, so the light **follows** the picture by at least a frame (inferred).
* The message goes one way. No reply from the LED drivers and no check byte was found (code), so the program cannot notice a lost one.
* Nothing found ties the message to the moment the panel redraws (code).

You can play with these steps without a monitor: [Backlight simulator](../tools/backlight-simulator.md).

## Where to put a change of your own

```mermaid
flowchart TD
    Q1{{"Only other numbers,<br/>text or pictures?"}} -- "yes" --> A["Patch the data<br/>no code"]
    Q1 -- "no" --> Q2{{"Must follow<br/>every frame?"}}
    Q2 -- "yes" --> B["Picture interrupt<br/>very short, high risk"]
    Q2 -- "no" --> Q3{{"Must work<br/>in standby?"}}
    Q3 -- "yes" --> C["8051 program"]
    Q3 -- "no" --> D["Main loop<br/>a little on each pass"]
```

| Place | Start with |
|---|---|
| Data only | [A first patch](../tools/first-patch.md), [Changing a menu](../osd/changing.md) |
| Main loop | [Compile your first function](../examples/first-function.md), [Patch recipes](../dell-up2718q/patch-recipes.md) |
| 8051 | [Changing the standby program](../standby/changing.md) |
| Picture interrupt | Nothing in this project adds code of its own there as a tutorial. Try the main loop first |

## Not known

* The exact moment at which the hardware applies a write list.
* Whether the picture interrupt follows the incoming or the outgoing frame.
* At which point of the [picture path](../dell-up2718q/picture-pipelines.md) the zones are measured.
* How the two processors share the flash chip while both read it.
