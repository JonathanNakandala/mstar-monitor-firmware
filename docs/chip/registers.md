# Registers

A [register](../glossary.md) is a small storage cell that controls a piece of hardware. Software sets a picture mode, a
pin or a timer by writing numbers into registers. The chip has many thousands, and **most are not understood**.
[How much is understood](#how-much-is-understood) gives the counts.

What single registers do: the [register reference](register-reference.md).

> [!WARNING]
> **Reading about a register does not make it safe to write.** Some writes can damage hardware or stop the monitor. This
> project never writes a register it does not understand on a real monitor.

## How they are addressed

Registers are grouped into **banks**. Each register is 16 bits wide, so two bytes.

| Step | Rule |
|---|---|
| Name a byte | bank number, then a byte offset from `0x00` to `0xFF`; call it `n = bank × 256 + offset` |
| Find its address | `0xA0000000 + 2 × n`, minus 1 if the offset is odd |

So the two bytes of one register sit side by side, and the next register starts four bytes later. For example, bank
`0x102F`, offset `0x4A`, is at address `0xA0205E94` (code).

### Sub-banks

The video scaler has more registers than one bank holds. Offset 0 of its bank, `0x102F`, selects a **sub-bank**, and the
rest of the bank then shows that page. So "sub-bank `2E`, offset `4A`" is a write of `0x2E` to offset 0, followed by the
access (code).

Sub-banks numbered `0x80` and above are copies for the **second window** (picture-in-picture or side by side). A second
bank, `0x102B`, mirrors the scaler for it too (code).

## Which banks belong to which block

"Code" means the way Dell's firmware uses the bank shows what it is. "Inferred" means it fits, without proof. Some of the
roles were first found in driver code for a different MStar chip; where nothing else supports one, the full list says so.

| Bank | Block | How sure |
|---|---|---|
| `0x0004` | Pins: general inputs and outputs, control-message wires | Code |
| `0x0005`, `0x103C`, `0x103D` | [PWM](../glossary.md) channels 0 to 9 and 10 to 15 | Inferred and code |
| `0x0008` | SPI flash controller | Code |
| `0x0009`, `0x000D` | Flash command engines, for the boot chip and a second chip select | Code |
| `0x002C` | Delay timer and watchdog | Code |
| `0x003A` | [ADC](../glossary.md) for the buttons | Code |
| `0x003E` | Control-message engines and the memory that holds [EDIDs](../glossary.md) | Code |
| `0x1005`, `0x1019` | Interrupts between processors, interrupt controller | Code |
| `0x1009` | Copy engine | Code |
| `0x1010`, `0x1011` | Backlight message engine and its serial link | Code |
| `0x1018` | Hardware lock shared by the processors | Code |
| `0x101C`, `0x101D` | Menu hardware | Code |
| `0x101E` | Chip identification | Code |
| `0x101F` | Clock switches and which input feeds which window | Inferred |
| `0x1028` | 2D drawing engine: draws the menu | Inferred |
| `0x102F`, `0x102B` | Video scaler and picture processing | Code |
| `0x1033` | Mailbox to other processors, including the secure one. Protected, not described | Code |
| `0x1115` | Panel pixel clock | Code |
| `0x111A` to `0x113F` | Link to the panel (DisplayPort-style transmitter) | Code |
| `0x112A` to `0x112D` | Sound | Inferred |
| `0x1202` to `0x120D` | Graphics layers: where the menu picture is and how it is shown | Code |
| `0x1302` to `0x1312` | Input capture and measurement | Code and inferred |
| `0x1702` to `0x1739` | HDMI receivers | Code and inferred |

The full list is in the repository, `emulator-rs/data/banks/bank_names.tsv`.

### An example that many monitors share

What the monitor tells a DisplayPort source, the [EDID](../glossary.md), sits in a small memory in the chip. The firmware fills it at start-up
through five places in bank `0x003E`:

| Offset | Use |
|---|---|
| `0xEB` | Which block of 128 bytes, and for which input |
| `0x4B` | Which byte in the block |
| `0x4C` | The byte |
| `0x43`, bit 5 | "Store it" |
| `0x7B`, bit 5 | Busy (inferred) |

The same five places are used by the Dell UP2718Q, KTC, Cooler Master and Samsung firmware (code, emulator), and by the LG 28MQ780, LG 27GL850, HP
U28 and Dell S718QL (code). So a finding about this block on one monitor probably holds for another. Where each firmware takes the
descriptions from is different.

## How much is understood

This count went through every register entry the firmware **could** touch, found by reading the code and running it. An
entry is one byte; the video scaler's are counted once per sub-bank.

| Group | Entries |
|---|---|
| Has its own meaning, or belongs to a small group that has one | 2,114 |
| Looked at one by one, meaning still unknown | 412 |
| Described only in the emulator's tables | 482 |
| Known only by the block it belongs to | about 7,700 |
| Nothing known | 46 |
| Protected or not examined | 148 |
| **All** | **10,927** |

**So about one in five is understood by itself, and most of the rest is only sorted by block.** Some entries may not exist
on any real path, because some addresses are worked out from values that never occur together. The standby processor's
registers are not in this count.

The video scaler is the weakest part: its picture registers make up most of the "block only" group.

A meaning usually rests on what the firmware does with the register, or on how driver code for a different MStar chip uses
the same place (inferred). A few blocks were also confirmed on the monitor by changing them and looking or measuring:
the [colour matrix and curves](colour.md#blocks), the [3D table](../dell-up2718q/colour-table.md) and the
[backlight mode](backlight.md#steady-or-zoned) (seen).

## How writes take effect

Changing a picture setting in the middle of a frame could tear the picture. The chip has ways round this:

| Method | What happens | How it is known |
|---|---|---|
| Register write queue | The program writes a list of register changes into DRAM and the hardware applies them. Most scaler writes go this way | Code, emulator; the moment they apply is inferred |
| Table download | Large tables, such as the colour tables and tone curves, are prepared in DRAM and copied in by hardware | Code |
| Direct write | The register changes at once | Code |
| Write to both windows | One flag makes a scaler write repeat for each window | Code |

Each entry of the queue is 8 bytes: register, which bits, value. The program fills it up with entries that do nothing, starts it and waits for a busy
bit (code, emulator). [Picture of all the ways](../architecture/what-runs-when.md#how-a-change-reaches-the-hardware).

So watching register writes alone misses much of what the firmware does.

## Registers that behave unusually

| Behaviour | Example | How it is known |
|---|---|---|
| Writing a bit back clears it | HDMI receiver event flags | Code |
| A trigger starts an action | Flash command engine, backlight transfer | Code |
| A "done" or "busy" bit to wait for | Delay timer, flash engine, [copy engine](memory.md#moving-data-the-copy-engine) | Code |
| Data ports, where each access moves on | Table and list ports | Code |

## Registers that are dangerous to read

A register read at a wrong address over the video cable **froze the monitor**: no buttons and no replies until mains
power was removed (seen). The address had a fixed offset added twice, so it pointed into a part of the chip that the
firmware never uses. The likely explanation is that nothing there ever answers, so the processor waits for ever
(inferred).

The rules that follow from it:

* A block that is not powered or clocked may hang the processor when read (inferred).
* Reading some registers changes them: data ports and clear-on-read flags (inferred).
* A register that looks harmless may drive a pin, the flash chip or the memory in the settings chip.

No list of safe registers exists. This project first runs every address through the firmware's own handler in the emulator.
