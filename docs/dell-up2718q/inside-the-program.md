# Inside Dell's program

What the main program of the Dell UP2718Q (stock M2T102) is made of, how large each part is, and how much of it is understood. Use
it to see where to start reading. All of this is from the firmware file (code); the names of the parts are this project's.

| | |
|---|---|
| Unpacked program | 2,518,752 bytes |
| Code in recovered functions | 902,162 bytes in 4,165 functions |
| The rest | Tables, fonts, texts, [EDIDs](../glossary.md) and other data |
| Structure | [One endless loop](../chip/running.md#the-main-loop) and interrupt handlers. No tasks that take turns were found |

## The parts

```mermaid
flowchart TD
    subgraph IN["What comes in"]
        KEY["Buttons"]
        MSG["Control messages"]
        SRC["Inputs"]
    end
    subgraph MID["What decides"]
        MENU["Menu"]
        SET["Settings<br/>and calibration"]
    end
    subgraph OUT["What the picture goes through"]
        VID["Video path, scaling,<br/>backlight zones"]
        COL["Colour and HDR"]
    end
    HW["Hardware access"]
    KEY --> MENU
    MSG --> SET
    MENU --> SET
    SRC --> VID
    SET --> VID
    SET --> COL
    VID --> HW
    COL --> HW
    SET --> EE[("Settings memory")]
```

| Part | Functions | Code, bytes | Share | Read more |
|---|---|---|---|---|
| Menu: logic, drawing, fonts | 920 | 190,907 | 21 % | [Menu map](menu-map.md), [On-screen menus](../osd/index.md) |
| Video path: timing, scaling, output, backlight zones | 623 | 186,571 | 21 % | [Picture hardware](../chip/picture-hardware.md), [Backlight](../chip/backlight.md) |
| Colour and HDR | 477 | 170,635 | 19 % | [Picture pipelines](picture-pipelines.md) |
| Control messages, factory ones included | 54 | 60,297 | 7 % | [Control codes](../control-codes/monitors/dell-up2718q.md) |
| Inputs: detection, switching, EDID | 369 | 56,252 | 6 % | [Inputs, windows and USB](../chip/inputs.md) |
| Start-up, memory, unpacking, C library | 263 | 53,981 | 6 % | [Start-up](../chip/running.md) |
| Hardware access: registers, pins, flash | 454 | 46,727 | 5 % | [Registers](../chip/registers.md) |
| Settings and calibration storage | 112 | 33,357 | 4 % | [EEPROM map](eeprom.md) |
| Buttons | 24 | 7,761 | 1 % | [Start-up, interrupts and timing](../chip/running.md) |
| Sound | 33 | 6,702 | 1 % | |
| Copy protection | 34 | 10,226 | 1 % | Counted only. [Not opened or described](../safety.md) |
| Not known | 802 | 78,746 | 9 % | |

Which part a function belongs to is a judgement for many of them: take the shares as a rough picture.

**Control messages stand out**: few functions, but large ones: long lists of "if the number is this, do that". The menu is the
opposite, hundreds of small functions.

## How much is understood

| Confidence in what a function does | Functions |
|---|---|
| High | 412 |
| Medium | 1,703 |
| Low | 1,689 |
| Nothing known | 361 |

About 3,000 functions have a working name, many of them a guess. A name in a table is not proof: read the function before you rely
on it. [Finding names](../how/reading.md#finding-names) tells how it was done.

**What really runs.** In all the emulator tests together, 2,391 of the 4,092 functions that may be run there were executed (58 %), and 43 % of
their instructions. Much of the rest is never reached at all: for example 370 colour functions sit behind an event that
nothing in this firmware sends, and there are writers for the flash chip that stock never uses. Dead code like this is
normal in firmware built from a maker's common library.

## Following one button press

A good first walk through the program. Every step can be watched in the [emulator](../tools/emulator.md).

```mermaid
flowchart TD
    P["8051 reads the button"] -- "shared byte" --> M["Main loop"]
    M -- "button event" --> O["Menu"]
    D["Control message"] --> S
    O -- "Contrast is now 70" --> S["Setting"]
    O --> B["Draws the<br/>changed bar"]
    S --> H["Registers:<br/>picture changes"]
    S -- "1 to 3 s later" --> E[("EEPROM")]
```

1. The 8051 reads the buttons as a voltage and puts the result where the main processor can see it.
2. The main loop picks it up on its next pass and hands it to the menu.
3. The menu changes the setting and calls the function that applies it.
4. That function works out register values, often with a curve in between: menu numbers are seldom register numbers.
5. A save is planned, so that several changes in a row are written once.

A [control message](control.md) enters at step 3, which is why the menu and the computer can change the same things.

## Where to start reading

| You want to | Begin at |
|---|---|
| Change what a menu row does | The [menu map](menu-map.md) for the row, then the function that applies it |
| Find what writes a register | `emu trace` shows the address of every write: [Emulator](../tools/emulator.md) |
| Change something safely | [A first patch](../tools/first-patch.md) |
| Read the code itself | [Reading the firmware](../how/reading.md), with Ghidra |

Which function sits where, and which ones a patch can call: [Function reference](functions.md). The counts come from
`compiler/patchkit/functions.tsv`.
