# Developer mode

A build of the Custom menu for the Dell UP2718Q that runs a small function sent from the computer, without writing the flash.

> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. It has been seen to work on one Dell UP2718Q; no other monitor was tried.
> [Read this first](../safety.md).

**Never tried on a monitor.** Developer mode is a build of the [Custom menu](custom-firmware.md) that takes a small function from the
computer and runs it, so that an idea can be tried without writing the flash each time. It has run on a computer and in the
[emulator](../tools/emulator.md) only. The menu on the test monitor does not have it.

```mermaid
flowchart LR
    A["Your function<br/>in C"] --> B["Compiled on<br/>the computer"] --> C["Sent over USB<br/>or DDC/CI"]
    H["SELECT held<br/>3 seconds"] --> D
    C --> D["Checked by<br/>the menu"] --> E["Interpreted in<br/>working memory"]
    E -. "power off" .-> F["Gone"]
```

## What it can do

| Kind of function | Example |
|---|---|
| Show a number in the menu | The refresh rate of the source |
| Run in the background and write to a small log | Watch when a source changes its HDR information |
| Lower parts of the HDR brightness table | Softer highlights, to look at before building it properly |

How to write one: `firmware/devload/README.md`. Two examples are next to it.

## What keeps it in

* **Off after every start.** Only holding the SELECT button for 3 seconds on its row arms it. No message can.
* It ends at power off or standby, after 30 minutes without a message, and after 8 hours.
* The function is **interpreted**. It sees its own 2 KB of code, 512 bytes of memory and a fixed list of 13 values. It cannot name any
  other address, so it cannot reach the flash, the settings memory, a register or Dell's code.
* Each run may take a limited number of steps. A function that breaks a rule is removed; after the third, developer mode ends.
* Every message has a checksum, and the whole function another one.
* A function can make the picture darker, not brighter. The backlight, its limits and the heat protection are out of reach.

This protects against mistakes, not against an attacker: Dell's own firmware already lets any computer that is connected write
registers with a control message.

## What was tried

| Tried | Where | Result |
|---|---|---|
| Damaged, missing and repeated messages; wrong lengths | Receiver built for a computer | Refused, or repeated correctly |
| 3,000 functions of random instructions; writes outside the allowed memory; endless loops | The same | Never left their memory; stopped and removed |
| Arming: too short, wrong row, button already held | The same | Not armed |
| The same with the whole menu, up to the changed HDR table | Emulator | Worked |
| Button and message checks, without the interpreter | The monitor, as part of [live calibration](live-calibration.md) | Work |

## What nobody knows yet

* How long 2,000 or 20,000 steps take on the real processor, and if the menu gets slow. In the emulator each step costs about 100 real
  instructions.
* What a changed brightness table looks like. The emulator shows the table, not the light.
* If a stock control message that writes registers could disturb a function in memory.
* How deep the stack gets on a real monitor.

## If you want to try it

It has to be written to flash like any menu build, with the same [risk and steps](build-the-menu.md). The flash tool's no-programmer
route refuses it, because nobody has reviewed it: you would be the first. **Keep the working menu in the other copy.** The loader falls
back to it if a new menu fails its first starts, but not if a menu crashes later.
