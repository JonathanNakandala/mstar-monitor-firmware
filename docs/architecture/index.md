# Architecture

How an MStar monitor is put together. The details come from the Dell UP2718Q (chip MST9U4); other monitors of the family
share the design but move things around. In the pictures, dashed lines are inferred, not proven.

| Page | What it answers |
|---|---|
| This page | What is in the monitor, what is in the firmware, how it starts |
| [From cable to picture](signal-to-picture.md) | What happens between plugging in a computer and seeing its picture |
| [What runs when](what-runs-when.md) | Which work is done by software, which by hardware, and how a change gets from one to the other |
| [Transfers and speeds](transfers.md) | How data gets in and out, and how fast |
| [The firmware file format](file-format.md) | How an update file is built, byte by byte |

## How it all fits together

Follow the thick line for the picture. Everything else decides how the picture looks. Each box is explained in the table below.

```mermaid
flowchart TD
    PC["Computer"]
    PC == "video" ==> IN
    PC -- "USB" --> HUB["USB hub"]
    subgraph CHIP["Scaler chip"]
        IN["Inputs"] ==> PIC["Picture<br/>hardware"]
        PM["Standby<br/>processor"] <--> AEON["Main<br/>processor"]
        AEON -- "settings,<br/>menu" --> PIC
        PIC -. "zone<br/>statistics" .-> AEON
    end
    HUB -- "messages" --> AEON
    PIC ==> PANEL["LCD panel"]
    AEON -- "zone levels" --> LED["LED drivers"]
    AEON --- MEM[("Flash, DRAM,<br/>EEPROM")]
```

| Box | What it does | Read more |
|---|---|---|
| Inputs | HDMI and DisplayPort receivers. They also carry control messages and tell the computer what the monitor can do | [Inputs](../chip/inputs.md), [From cable to picture](signal-to-picture.md) |
| Picture hardware | Keeps frames in DRAM, scales, corrects colour, lays the menu on top, sends the result to the panel | [Picture hardware](../chip/picture-hardware.md), [Pipelines](../dell-up2718q/picture-pipelines.md), [Several inputs](../chip/windows.md) |
| Menu | Drawn by the main processor with a drawing engine | [On-screen menus](../osd/index.md) |
| Main processor | [AEON R2](../glossary.md), 32-bit. Runs the application: picture, menu, settings, monitor control, zone levels | [The processors](../chip/processors.md), [What runs when](what-runs-when.md) |
| Standby processor | An 8051, 8-bit. Stays on in standby: buttons, light, power, wake-up | [The standby processor](../standby/index.md) |
| Secure processor | Copy protection. Present, not examined, not in the picture | [Safety](../safety.md) |
| LCD panel | Shows the frame. Linked like the screen of a laptop | [Panel link](../chip/picture-hardware.md#panel-timing-and-link), [Latency](../chip/latency.md) |
| LED drivers | Separate chips that light the backlight zones | [Backlight](../chip/backlight.md) |
| USB hub | A separate chip. Carries keyboard and mouse, and control messages from the computer | [Inputs and USB](../chip/inputs.md#usb-and-sound), [Transfers](transfers.md) |

## Processors and memories

| Memory | What is in it | Who uses it |
|---|---|---|
| [SPI flash](../glossary.md) | All the firmware. 16 MiB on the Dell | The main processor starts from it; the 8051 runs from it all the time (inferred) |
| [DRAM](../glossary.md) | The unpacked main program, its variables, whole picture frames, the menu picture | Main processor and picture hardware. The 8051 cannot reach it |
| [EEPROM](../glossary.md) | Settings and per-unit calibration. Not part of the firmware | The main processor |
| On-chip RAM | A little for the first boot code; 16 KB for the 8051, partly shared | Each its own; the main processor can also reach the 8051's |

Which processor answers the computer's control messages in each power state is not fully known. Addresses are in the
[memory map](../chip/memory.md).

## Flash layout of a typical image

Addresses are those of the Dell UP2718Q. An update file is the start of this; the rest of the chip is unused. Every field, and
the other models, are under [The firmware file format](file-format.md).

| From | What is there |
|---|---|
| `0x000000` | Small 8051 start-up stub |
| `0x000100` | AEON boot code, stages 1 and 2 |
| `0x010000` | 8051 program, two banks |
| `0x030080` | Application start code (not compressed) |
| `0x032080` | Partition table |
| `0x033880` | Application (compressed) |
| `0x15E478` | Partitions: protected areas, menu pictures, text, boot logo |
| `0x2C2258` | End marker, checksum, model, version, signature |
| after that, to `0xFFFFFF` | Unused |

* A **partition** is a named block listed in the partition table. Most are compressed.
* The boot code checks a **CRC-32** (a checksum) from `0x30080` to the end of the application. It does not check the
  other areas.
* A signature, where there is one, is checked by the maker's updater, and on some monitors (HP) by the boot code.

Other monitors differ: the HP U28 has everything after the boot code `0x10000` higher, and some boards have a different
set of partitions. The [firmware tool](../tools/firmware-tool.md) reads the layout from the image.

## Start-up

From mains to picture there is **one check that can stop everything**: the checksum of the application.

```mermaid
flowchart TD
    A["Mains on"] --> B["8051 stub<br/>sets pins, then waits"]
    B -. "releases" .-> C["Main processor, stage 1<br/>pins and DRAM"]
    C --> D["Stage 2<br/>checksum of the application"]
    D --> Q{"Right?"}
    Q -- "no" --> R["Tries again,<br/>for ever: dark"]
    R --> D
    Q -- "yes" --> E["Unpack into DRAM, run"]
    E --> F["Restart the 8051<br/>on its full program"]
    F --> G["Settings, panel, logo"]
    G --> H["Look for a signal"]
```

1. The 8051 runs a small stub that sets the pins and then stops in a loop. How the main processor is released is not visible in
   the software (inferred).
2. The main processor runs stage 1 straight from flash: it sets up pins and DRAM.
3. Stage 2 compares the application's CRC-32 with the stored one, then unpacks the application into DRAM. The unpacking
   ([DEFLATE](../references.md), as in zip files) is done by software.
4. The application starts the 8051 again, this time on its full program (code, and run in the emulator with both processors).
5. It reads the settings, switches the panel on, shows the logo and begins to [look for a signal](signal-to-picture.md).

**If the CRC check fails, the boot code retries for ever** and the monitor stays dark. This is why a bad write is
dangerous: [After a bad write](../after-a-bad-write.md).

Waking from standby is a start of the main processor from the beginning too (inferred). Details of each stage:
[Start-up, interrupts and timing](../chip/running.md#boot-stages).

## How the tools fit together

Everything starts from a firmware file and nothing goes to a monitor without passing the emulator.

```mermaid
flowchart TD
    FW["Your firmware file"]
    FW --> TOOL["mstarfw<br/>look inside, patch"]
    FW --> GH["Ghidra<br/>read the code"]
    SRC["Your C code"] --> CC["AEON compiler"]
    CC --> TOOL
    GH -. "what to change" .-> SRC
    TOOL --> NEW["Changed copy"]
    NEW --> EMU["Emulator<br/>try it"]
    EMU -- "works" --> FL["fwtool<br/>write it"]
    FL --> MON["Monitor"]
```

| Tool | Page |
|---|---|
| `mstarfw` | [Firmware tool](../tools/firmware-tool.md), [Inspecting a firmware](../tools/inspecting.md), [A first patch](../tools/first-patch.md) |
| Ghidra with the AEON module | [Reading the firmware](../how/reading.md) |
| Compiler | [Tutorial](../examples/first-function.md), [Compiler](../tools/compiler.md) |
| Emulator | [Emulator](../tools/emulator.md), [what it leaves out](../tools/emulator-coverage.md) |
| `fwtool` | [The flash tool](../tools/flash-tool.md), but first [Making flashing safe](../recovery.md) |
