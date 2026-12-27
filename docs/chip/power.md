# Standby and power

What runs when an MStar monitor is on, in standby or off, and what wakes it. Which processor is which is under [Architecture](../architecture/index.md#processors-and-memories). In short, the main
processor does the picture, and the small [8051](../standby/index.md) stays awake when it does not.

| State | What runs |
|---|---|
| On | The main processor runs everything; the 8051 reads the buttons and drives the light |
| Standby | The main processor stops. The 8051 watches for a wake-up, blinks the light and keeps USB powered if set to |
| Off | The same, with the USB hub unpowered |

A wake-up appears to be a fresh start of the main processor (inferred), so anything held only in memory, such as a live
calibration or the Custom menu's choices, is gone.

## With no signal

Read in the code, **not timed on a monitor**:

| Monitor Sleep | What happens |
|---|---|
| Disable | The "no signal" message stays for about 4 minutes, then the screen goes dark. No standby |
| Enable | The screen goes dark at about 4 minutes and the monitor enters standby a few seconds later |

A program that keeps sending control messages can change the order of the last steps. The firmware can sometimes lose the
standby request and stay on the message; the Custom menu has a fix for this (emulator only).

## If the software hangs

The chip has a **watchdog** (a timer that restarts a stuck processor), but Dell's firmware switches it off
([details](running.md#watchdog)). The 8051 does not check that the main processor is alive
(inferred). If the main program hangs, no button works, the power button included: unplug the monitor
from the mains. A failed start-up check is a different case, described under
[Architecture](../architecture/index.md#start-up).

The firmware keeps time with a timer that ticks every millisecond (code); the delays above are counted from it.
