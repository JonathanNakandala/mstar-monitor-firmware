# The standby processor

A monitor that is "off" still notices its power button. In these chips a small second processor does that: an **8051**, an 8-bit
design from 1980. It stays awake when the main processor sleeps, with a program of its own. Why a monitor wakes by itself, wakes
slowly, or cuts the USB power in standby is decided partly there.

This section is for anyone who wants to fix or change that. It describes the program of the Dell UP2718Q; the addresses hold for no
other monitor. The words in "How it is known" are explained on [The chip](../chip/index.md#how-it-is-known).

* [Inside the program](inside.md): memory, banks, the main loop, the bytes shared with the main processor
* [Changing the program](changing.md): the compiler, linking code in, what is risky, first ideas
* `pm8051/` in the repository: tools and examples, starting with one that needs no firmware

> [!NOTE]
> **No changed standby program was ever tried on a real monitor**, and the [flash tool](../tools/flash-tool.md) refuses to write one.

## What it does, and what it does not

| Job | On | Standby | Off | How it is known |
|---|---|---|---|---|
| Reads the six buttons | yes, and passes them on | yes, as a reason to wake | yes | Code, emulator |
| Power light | sets it | fades it up and down | | Code, emulator |
| Wakes the main processor | | yes | power button | Emulator |
| Watches the inputs for a signal | | yes | not DisplayPort; HDMI not known | Emulator |
| Power for the USB hub | leaves it alone | on if a computer is found or the setting says so | always off | Code, emulator |
| Answers control messages | carries the bytes only (code) | sends an empty reply, wakes for some | not looked at | Emulator |
| Reads the [tilt sensor](../chip/pins.md#tilt-sensor) | yes | | | Code; part inferred |

**Not its job:** the picture, the backlight, the menus and what a control message means. The main processor also decides *when* to
sleep: it counts down with no signal and then asks for standby. So [the lost request to sleep](../dell-up2718q/stock-faults.md#the-standby-race)
is a fault of the main program and was fixed there.

## Two processors

```mermaid
flowchart TD
    KEYS["Buttons"] --> PM
    IN["Is there<br/>a signal?"] --> PM
    PM["8051<br/>always awake"] -- "wakes" --> AEON["AEON R2<br/>awake only<br/>when on"]
    AEON -- "asks for standby<br/>or off" --> PM
    PM --> LED["Power light"]
    PM -- "in standby" --> HUB["USB hub power"]
    AEON -- "when on" --> HUB
    AEON --> PIC["Picture, menus,<br/>backlight"]
```

The 8051 runs its program from flash and has 16 KB of memory. The main processor runs from DRAM, but can also reach the 8051's memory,
byte by byte. The two leave each other notes there: [How they talk](inside.md#how-the-main-program-and-it-talk).

More on each: [The processors](../chip/processors.md), [Pins](../chip/pins.md), [Start-up](../chip/running.md).

## The power states

```mermaid
stateDiagram-v2
    [*] --> Starting: mains on
    Starting --> On: main processor released
    On --> Entering: request 1, standby
    On --> Entering: request 2, off
    Entering --> Waiting: main processor stopped
    Waiting --> Starting: button, signal or message
```

The program keeps the state in one byte (code; the names are this project's):

| State | Number | What happens |
|---|---|---|
| Entering | 0 | Takes over from the main processor and switches things off |
| Starting | 1 | Notes why it woke, hands over to the main processor |
| Waiting | 2 | A closed loop: light, USB hub, "is there a reason to wake?" |
| On | 3 | The main loop, watching for a request |

A second byte says whether "waiting" means standby or off. After mains power returns, a bit in the settings memory decides whether the
monitor starts or stays off (emulator).

| Reason to wake | Result in the emulator |
|---|---|
| Power button while off | Wakes |
| Power button in standby | **Switches off.** A second press wakes |
| Another button in standby | Wakes |
| DisplayPort signal, standby | Wakes |
| HDMI cable without a picture | Sleeps on, wakes when the picture comes |
| Control messages, standby | Power on, a brightness read and a capabilities request wake. Some others do not |

## What is known

| | How it is known |
|---|---|
| About 1,500 functions: 1,496 were found by following every jump and call. **109 have a name**: about 30 of those are parts of the compiler's library and of the bank switching, and 12 are named by number only. What the other 1,387 do, nobody has written down | Counted |
| All bytes of both banks are accounted for as code, tables or filling | Code |
| Buttons, standby, off, waking and the way back run in the emulator with both programs together | Emulator |
| Eleven small routines, rewritten in C, behaved as the originals | [Emulator](changing.md#what-was-shown) |

| Not known | |
|---|---|
| Whether the chip checks the standby program at start | Nothing in the code that does (code) |
| What happens in real time | The emulator counts instructions, not time |
| What each wake-up reason stands for | Some of the numbers have no name |
| Which hardware raises one of its interrupts | |
| What a real monitor answers in standby | Never observed |

**One small area holds keys for copy protection.** The tools blank it out, and this project does not open it. Leave it alone: nothing
on these pages needs it.

## Known faults and oddities

All from the emulator. None was seen on a monitor.

| What | More |
|---|---|
| A damaged bit in the settings memory keeps the monitor in standby | [Stock faults](../dell-up2718q/stock-faults.md) |
| If the 8051 is restarted just as the monitor goes to sleep, it forgets where the "was on" bit is kept, and power-off then changes the first byte of the settings memory instead. Whether the restart happens depends on a register nobody has read | |
| Short presses of the power button are sometimes missed, in a few runs long ones too. Not explained | |
| It never checks that the main processor is alive, so a hang there needs the mains plug | [If the software hangs](../chip/power.md#if-the-software-hangs) |

## Where to start

| You have | Do this |
|---|---|
| An hour, no firmware | Set up `pm8051/` and run the button and light example. Change how fast the light breathes |
| Interest in the method, no firmware | Run the comparison example, then the one with the mistake |
| A dump of a Dell UP2718Q | Run `emu pm YOUR_DUMP --short` ([emulator](../tools/emulator.md)), then list the functions and read a short one |
| A dump of another monitor | `mstarfw pm info`, then the function list. Only its shape will be like the Dell's |
| A fault that annoys you | Find out first which processor it belongs to. If the main program decides, [patch that](../tools/first-patch.md): it is better understood, and a change there was tried on a monitor |
| Something you worked out | Name it: a function and one sentence. That is what is missing most |
