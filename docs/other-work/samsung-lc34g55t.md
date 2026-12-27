# Samsung LC34G55T: which input is shown?

[monitor-firmware](https://github.com/franc1sc0sv/monitor-firmware) changes the firmware of the Samsung Odyssey G5 LC34G55T monitor (MStar MST9U4), version **1006.0**. Its code has the MIT
licence, its text CC BY 4.0.

> For exactly that monitor and version, with no warranty. Not tried on a real one. [What the words mean](index.md#what-the-words-mean).

## What is wrong, and what they did

| Version | Stock firmware | Their change |
|---|---|---|
| 1 | A computer asks which input is on the screen (code `60`). The monitor names the socket that **the question came in on**. So each computer is told that it is the one being shown | The answer names the input on the screen |
| 2 | Nothing is recorded when an input is switched | A log of events with times, and whether the switch succeeded |
| 3 | A computer cannot reach memory or most settings | It can read memory, change settings and use menu items, over codes `EA` to `F6` |

**Tested, by their own words:** version 3.1 is written to one monitor and checked. The program for Windows is tested, those for Linux and macOS
are written but untested. Firmware 1012.1 is not covered.

**Their own warning:** with version 3, any connected computer can read the monitor's memory, serial number included, and change its
settings.

## In the emulator here

Version 1006.0 is not available here. 1005.3 was used, where the code of the first change has the same bytes at the same addresses.

**The wrong answer: reproduced, fixed version runs.**

| Question came in on | On the screen | Stock says | Author's change and the C version here say |
|---|---|---|---|
| DisplayPort | DisplayPort | DisplayPort | DisplayPort |
| DisplayPort | HDMI | **DisplayPort** | HDMI |
| HDMI | DisplayPort | **HDMI** | DisplayPort |
| HDMI | HDMI | HDMI | HDMI |

```sh
poetry run python examples/other-peoples-fixes/check.py samsung FILE
```

* The test puts a message into the firmware's memory and calls the firmware's own routine that answers it. The cable is not part of it.
* The brightness question gets the same answer as before.
* Stock 1012.1 has the same fault. No change was tried on it.

**The log and the access to memory and settings: not run.** One of the places they hook into is different in 1005.3, and guessing its new
address would test a guess made here, not their work.

## In C

| Change | Possible? |
|---|---|
| Right answer to code `60` | **Yes, done, with a small assembly part.** 52 bytes of C, and two instructions |
| Log | Yes, probably. One part runs in the timer interrupt, where every register must be put back: a small assembly part |
| Access to memory and settings | Yes, probably. It is ordinary code. Think of their warning first |

The stock code sits in the middle of a long function, so it cannot simply be replaced. Two instructions go there: call the new function, then
jump to where stock goes on.

```c
#define SETTINGS  (*(volatile uint8_t *volatile *)0x3c41b0)
#define REPLY_MAX (*(volatile uint8_t *)0x4c1b1e)
#define REPLY_NOW (*(volatile uint8_t *)0x4c1b15)

void report_shown_input(void) {
    volatile uint8_t *settings = SETTINGS;
    uint8_t port = settings[0xe5 + settings[0xe4]]; /* the input of the main window */

    REPLY_MAX = 0x0e;
    REPLY_NOW = port == 0 ? 0x09 : port == 1 ? 0x06 : 0x0a; /* DisplayPort, HDMI, anything else */
}
```

The addresses are for 1005.3. **Room is tight:** the free place in this firmware holds 2,016 bytes, and the author's version 3.1 uses 1,439 of them.

More about this monitor: [Samsung Odyssey G5](../monitors/samsung-odyssey-g5.md).
