# Control from a computer

The monitor accepts [DDC/CI](../glossary.md) messages over the video cable and over USB. Each setting has a number, the
[VCP code](../glossary.md). Most of what follows comes from reading the firmware and running it in the emulator.

> [!WARNING]
> **Treat every message as able to change something.** On this monitor a request that looks like a read can be a write, and
> a damaged write is still acted on. Do not try codes to see what they do.

## Why care is needed

| Behaviour of stock firmware | What follows | How it is known |
|---|---|---|
| The message checksum is not checked | A corrupted "set" is applied, and saved | Code, emulator |
| A message that is too short is filled with bytes left from the one before | It can set brightness to 0 or 100 | Emulator |
| Every standard "set", even of an unknown code, schedules a save of the settings 1 to 3 seconds later | Changes survive a restart | Code, emulator |
| Dell's calibration messages come in pairs that differ by one digit: one writes, one reads | A tool that calls something a "get" may be writing | Code |
| Some factory messages save even with no data | Sending one "to look" changes the settings memory | Emulator |
| "Factory reset" needs no factory mode and erases the CAL1 and CAL2 calibrations | See [stock faults](stock-faults.md) | Code |
| One value of the colour temperature request leaves wrong colours that survive a restart | See [things that catch people out](index.md#things-that-catch-people-out) | Emulator |
| Factory messages can write any register of the chip | These can stop the monitor, or worse. No details are given here | Code |

A monitor answering nothing to a message does not mean that the message did nothing.

## What happens to a message

Follow it from the cable to the settings memory. The two dangers sit at "Check the length only" and at the save.

```mermaid
flowchart TD
    PC["Computer"] -- "video cable, or USB<br/>through the hub" --> ENG["Receiver in the chip<br/>collects the bytes"]
    ENG -- "interrupt" --> BUF["Main processor<br/>copies them"]
    BUF --> CHK["Check the length only"]
    CHK --> Q{{"Get or set?"}}
    Q -- "get" --> REP["Reply is prepared,<br/>computer fetches it"]
    Q -- "set" --> SET["Change the setting"]
    SET --> REG["New register values:<br/>picture changes"]
    SET -- "1 to 3 s of quiet" --> EE[("EEPROM")]
```

1. The chip has four receivers with a small buffer each. They work without software until bytes are there (code).
2. An interrupt collects the bytes; the main loop acts on the finished message at its next pass (code, emulator). That is why a tool must
   wait before it fetches a reply.
3. A changed setting takes the same way as one [changed in the menu](inside-the-program.md#following-one-button-press).
4. The save waits until 1 to 3 seconds have passed without another message (code). Mind this when you write a script that sets values often:
   [How often can it be written?](../chip/memory-wear.md#when-it-can-matter-scripts)

## What a computer can read and set

The most useful ones. "Read" answers are for the current input. **Every code, its values and how each was checked:**
[Control codes of the UP2718Q](../control-codes/monitors/dell-up2718q.md).

| Setting | Code | Read | Set |
|---|---|---|---|
| Brightness, contrast | `10`, `12` | Yes | Yes (contrast 25 to 100) |
| Preset (sRGB, colour temperatures, custom) | `14` | Yes | Yes |
| Full preset in use | `E2` | Yes | No handler found |
| Red, green, blue gain; offset | `16` `18` `1A`; `6C` `6E` `70` | Yes | Yes (setting a gain switches the preset to Custom Color) |
| Input | `60` | Yes | Yes, see below |
| Smart HDR on or off | `EA` | Yes (seen) | Yes, Dell's own form of the message |
| USB selection, PIP/PBP | `E7`, `E9` | Yes | Yes |
| Uniformity compensation | `E4` | Yes (seen) | Yes |
| Firmware version, hours used | `C9`, `C0` | Yes | No |

The monitor's own list of supported codes (its "capabilities" reply) has 36 codes. It answers 55 (emulator).

**A program that keeps asking delays saving.** Each request puts off the planned save, so settings changed while a program polls
the monitor may be lost if the mains is cut before it pauses (code only).

**Input switching.** `0F` is DisplayPort, `10` mini DisplayPort, `11` HDMI 1, `12` HDMI 2 (emulator only). Switching to an
input with no signal can put the monitor into standby, where it may not answer any more: plan to switch back with the
buttons.

**What stock has no code for:** Response Time, and choosing between Smart HDR Normal and Vivid. A [patch
recipe](patch-recipes.md#control-from-a-computer) adds codes for both; it has only run in the emulator and is not
installed.

## With the custom firmware

* The fixes that refuse bad messages are described under [stock faults](stock-faults.md).
* The menu's HDR choices have codes of their own, which can only **turn things off**. Turning a feature on is done at the
  monitor. In the plain menu (copy A), one of them uses the same number, `E7`, as Dell's USB selection: setting it to 0
  also turns the menu's HDR mode off, and once an HDR mode has been used, reading it gives the mode and not the USB selection (code,
  not tried). The live calibration build, the one that runs, leaves `E7` to Dell's firmware.
* [Live calibration](live-calibration.md) adds messages that carry data and settings, and only after it is unlocked at the
  monitor.

## Trying a message safely

1. **Find its handler** in the firmware and read what it does. `poetry run mstarfw ddc list FILE` shows which codes the firmware
   handles.
2. **Send it to the emulator**: `emu ddc FILE --get-vcp 0x10`. `examples/ask-brightness/` explains the answer. Other monitors need a
   [map file](../start-with-your-monitor.md#4-try-control-messages).
3. **Look at what it changed** there, and not only at the reply. A reply does not say whether something was stored.
4. **On the monitor, begin with a standard read** such as `10` (brightness), with an ordinary tool. Write down a value before you
   change it.
5. Leave out everything you could not explain in step 1.

## Tools

`ddcutil` (Linux) and similar tools send the standard codes. They do not hold back the harmful values listed above.

## Other monitors

Lists of codes for six more monitors, and how to add yours: [Control codes](../control-codes/index.md).

Of the firmwares compared, only the HP U28 advertises codes for sharpness and colour temperature (from its capability
list, code).

Only the capability list and the read side were run, in the emulator. The Cooler Master GP27U and KTC M27P20P answer a
different set of factory codes from the Dell, and some of those erase or program flash. The Dell UP3218K is close to the
UP2718Q. None was tried on a real monitor.

**Shared faults.** The same message tests were run on five monitors' firmware. All of them act on a message with a wrong
checksum, and all fill a short message with old bytes, so these faults probably come from common code
([all the faults found](../tools/ddc-check.md#faults-found)). Some differ:

| Fault | Where (emulator) |
|---|---|
| Asked for the current input, it names the input the *question came from*, not the one on screen | Samsung Odyssey G5. Probably KTC and GP27U (code) |
| Its list of supported inputs names values that do nothing when set | Samsung Odyssey G5 |
| Its list of supported codes is badly formed, so strict programs may not read it | Samsung Odyssey G5, KTC, GP27U |
| Brightness reads back one lower than it was set | KTC, GP27U |

The first one matters to anyone who switches inputs with a script: the answer looks right as long as the computer asking is
the one on screen.
