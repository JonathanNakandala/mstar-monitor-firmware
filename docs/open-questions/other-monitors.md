# Open questions: other monitors

Unanswered questions about the firmware of other monitors with MStar scaler chips.

Part of [Open questions](../open-questions.md). How to begin with a monitor of your own is on
[Start with your monitor](../start-with-your-monitor.md).

## Control messages

### Which messages do the other makers have?

* **What it is.** Besides the standard settings, each firmware has messages of its own: presets, input switching, factory work.
* **Known.** The KTC, Cooler Master, Dough and LG share one set, probably the chip maker's. The Dell has another. **Some erase or program
  flash** (code).
* **Not tried.** On any real monitor but the Dell. The Samsung's and HP's own messages were looked at less.
* **Useful for.** Switching inputs, presets or picture settings by a script or a hotkey.
* **First step.** `poetry run mstarfw ddc list FILE`, then read the handler. Never send one to see what happens.

### Shared faults

* **What it is.** All five firmwares tested act on a message with a wrong checksum, and fill a short one with old bytes (emulator).
* **Known.** The Dell has [fixes](../dell-up2718q/stock-faults.md) in the custom firmware. The others have none.
* **Not tried.** Whether more monitors behave this way, and whether a poor cable causes it in daily use.
* **Useful for.** Authors of monitor control programs: reading a value back after setting it would catch it.
* **First step.** Send the broken messages to your firmware in the [emulator](../tools/emulator.md).

### Messages in standby

* **What it is.** In standby the small processor answers instead of the main one.
* **Known.** On the Dell it answers with an empty reply and wakes the monitor for some messages (emulator).
* **Not tried.** What a real monitor does. Which control-message engine belongs to which connector is not known either.
* **Useful for.** Scripts that switch a sleeping monitor on, or that keep waking it by mistake.
* **First step.** `emu pm` on a Dell image.

## In the emulator

### Why does an early control message stop the KTC?

* **What it is.** On the KTC and Cooler Master, a message handled in the first 15,000 ticks or so makes a later start-up step time out, and
  the program stops in a jump to itself (emulator).
* **Known.** Any message does it, on any port, with or without a source. Without a message the step succeeds.
* **Not tried.** A real monitor. The exchange with the second chip during that step was not looked into.
* **Useful for.** Knowing whether a program that asks a monitor while it starts could disturb it.
* **First step.** Follow in the firmware what a handled message leaves behind that the step reads.

### When does the UP3218K answer brightness in percent?

* **What it is.** UP3218K M2T102 and the KTC answer with stored levels and a highest value of 255 or 197 while a settings bit is set.
* **Known.** It is set after a start in the emulator. Opening menus there did not change the answer.
* **Not tried.** What a real monitor answers, and what clears the bit in use.
* **Useful for.** Programs that set brightness on these monitors.
* **First step.** Read brightness from a real monitor, before and after using its menu.

### Standby on the Dough

* **What it is.** Its power button leads into a routine that ends in a jump to itself, which the emulator reports as "stuck".
* **Known.** The same in ES07D03 107 and ES07D02 101, at different addresses (code, emulator).
* **Not tried.** The other 11 versions, and waking up again.
* **Useful for.** Trying power off and on in the emulator.
* **First step.** Name the place of that routine for each version in the board profile (`hooks.standby`).

## Updating and recovery

> Writing firmware can leave a monitor dead. This section is about finding out, from files, what a monitor offers.
> [Safety](../safety.md), [Making flashing safe](../recovery.md).

### How each maker's update reaches the flash

* **What it is.** Some monitors update from a USB stick, some over the USB cable, some with a service tool.
* **Known.** The KTC, Cooler Master, LG 28MQ780 and Dough firmware seems to update from a stick (inferred from text in it). HP's updater goes
  through the USB hub and checks a signature. [Table](../architecture/transfers.md#other-monitors).
* **Not tried.** Any of it on a real monitor. Whether others have a USB-to-I2C bridge like the Dell's is not known.
* **Useful for.** Owners who want to know what a normal, official update does.
* **First step.** Read the update code in the file: what it checks before it erases anything.

### Does a monitor that no longer starts still answer?

* **What it is.** The chip has a way in for programming (ISP) that does not need the firmware. If it works on a dead monitor, a bad write
  could be undone over the cable.
* **Known.** It works while the monitor runs (seen on the Dell). On a dead one it was never shown.
* **Not tried.** It would mean breaking a monitor on purpose, with a proven programmer connected.
* **Useful for.** All monitors on this chip. It decides whether opening the case is needed.
* **First step.** On a scrap monitor with an intact board only.

### Two copies of the program

* **What it is.** With two copies in flash, a failed update can fall back to the old one.
* **Known.** The Dell's boot code can start a second copy, but Dell never sets one up (code). In the emulator, a write that is cut off
  still starts as long as the second copy is set up first.
* **Not tried.** On a monitor. Nor whether other makers use it.
* **Useful for.** Anyone who writes firmware, on a board with enough free flash.
* **First step.** Look for a second program in a full image: `poetry run mstarfw slot plan` works on Dell images.

## Reading other monitors' firmware

### Which tables did the maker change?

* **What it is.** Firmware of one family shares most picture tables. The few that differ show what a maker tuned.
* **Known.** 59 of the 61 tables that the Dell and KTC both have are the same. The other two are dimming curves.
* **Not tried.** The same for every monitor in the list, in one table. Gamma, HDR curves and overdrive would be the interesting ones.
* **Useful for.** Seeing at once whether a monitor's picture was tuned or left at the default.
* **First step.** `poetry run mstarfw tables compare FILE1 FILE2`.

### What features does each one have?

* **What it is.** Makers switch on different parts of the same chip: gamma choices, overdrive levels, windows, dynamic contrast.
* **Known.** The KTC and Cooler Master have more gamma choices and overdrive levels than the Dell, and Samsung a low input lag switch
  (inferred, mostly from menu texts).
* **Not tried.** Moving one across. Code does not copy between firmwares, but data tables and ideas do.
* **Useful for.** Finding a model to learn from when you miss a feature.
* **First step.** Walk through the menus of both in the [emulator window](../osd/tools.md#window).

### Other chips of the family

* **What it is.** The MST9U3 and MST9U5 are close relatives, with different memory addresses and some different registers.
* **Known.** One projector (MST9U3) reaches its main loop. The Dell U2718Q, probably an MST9U3 too, gets [as far as its main
  program](../examples/unknown-firmware.md). The LG 27GL850 (MST9U5) does not: its start [hands over
  copy-protection keys](../monitors/lg.md#in-the-emulator), and that is left alone here.
* **Not tried.** A complete MST9U5 image.
* **Useful for.** Owners of other LG and Dell monitors of the same years (guess).
* **First step.** `poetry run mstarfw triage FILE` on your update file, then [Adding a monitor](../tools/add-monitor.md).

### The chip in front of the scaler

* **What it is.** The KTC, Cooler Master and Dough probably have an extra input chip for HDMI 2.1, with firmware of its own
  ([partition 010f](../other-monitors.md#partition-010f), inferred).
* **Known.** That section holds the monitor's descriptions for the computer. Parts of it belong to copy protection and stay closed.
* **Not tried.** Which chip it is, and which description it serves when.
* **Useful for.** Owners whose HDMI 2.1 source gets the wrong modes.
* **First step.** Read the marking in a photo of an opened board.

### LG's second microcontroller

* **What it is.** On two LG monitors a second small chip reads sensors, runs the lights and talks to the scaler.
* **Known.** [What it asks for](../other-monitors.md#lg-a-second-microcontroller) (code, emulator).
* **Not tried.** Its whole program. No route from the computer through it to the scaler was found.
* **Useful for.** Owners who want to control the lights or read the light sensor.
* **First step.** Unpack the LG update and read that chip's program in Ghidra, as ordinary ARM code.
