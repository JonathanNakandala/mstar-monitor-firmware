# After a bad write: what still runs

If writing the flash goes wrong, what the monitor can still do depends on **which part** is damaged and on **whether the power stayed
on**. That is why the usual advice is "do not switch it off".

> [!NOTE]
> **Emulator and code only.** Damaged copies of a Dell UP2718Q's flash were started in the emulator. No monitor was broken to
> check it, and **nobody here has shown that a monitor that does not start still accepts programming**.

## What to do first

If the monitor is still on after a write failed:

1. **Leave the mains power on.** The program runs from memory and does not need the damaged flash.
2. **Do not press its buttons, and keep a picture on screen.** Waking up from standby starts from the flash again, so
   sleep and wake is as bad as a power cut (inferred).
3. Repair and read back the whole chip while it still runs: [When a write stops](tools/flash-tool.md#when-a-write-stops).

## By kind of damage

| What is damaged | What happens at the next start | Main processor | Standby processor | USB hub |
|---|---|---|---|---|
| Nothing restarted yet: power stayed on | - | Runs on from memory | Runs | On: repair is expected to work (inferred) |
| **Main program**: any half-written state | The start-up check finds a wrong CRC and stops | Loops in the boot code for ever | Waits in its first few instructions | Its control pins are left as inputs |
| **Table that says where the program is** | The boot code crashes | Stopped | Waits | Same |
| **Menu data or start-up logo** | The check passes, as it does not cover these. The program then hangs while loading them | Hung | Started | Off, or not fully switched on |
| **Something used later** (seen as a hang after start-up) | Starts, then stops | Hung | Runs | On |
| **Standby program** | The main program starts | Runs | Broken: no buttons, no waking (inferred) | On |

* **No picture and no sound comes** in the second to fourth rows (inferred). The monitor looks dead.
* **It does not restart by itself.** Dell's firmware uses no watchdog, so a hung monitor stays hung until the mains is removed.
* **The hub matters** because the USB route to the flash goes through it. The monitor's own firmware switches it on: on the healthy
  monitor it appeared 13 seconds after power, after the logo (seen). A monitor stopped in the boot code never gets there.
  If the board switches the hub on by itself when nobody drives the pins, USB would still work; that is not known.

## Can it still be programmed?

| Route | On a healthy monitor | On one that does not start |
|---|---|---|
| USB | Works | Probably not (inferred from the hub) |
| HDMI cable | The chip answered in the first moments after power-on, 6 of 6 tries, before the firmware had done much | **Not known.** It is the more hopeful of the two |
| A flash programmer on the chip | Not tried here | Does not need the monitor's help, so it should. [How](recovery.md) |

So plan as if a monitor that does not start needs a programmer.

## What this says about the order of writing

| Part | How bad is a failed write there | So |
|---|---|---|
| Unused space | Nothing notices | Practise here first |
| Extra code that a [loader](dell-up2718q/custom-firmware.md#how-it-is-built) checks first | The loader skips it | The safest place for new features |
| Menu data, logo | A hang the start-up check does not catch | Not harmless just because it is "only a picture" |
| Main program | Does not start | One short write, with a battery backup |
| Boot code and its tables | Does not start, and even the check is gone | Leave alone |

What the flash tool does against these: [Faults during a write](how/write-faults.md).

## How it was tested

* Each kind of damage was made in a copy of the flash, and the emulator was started from reset with both processors.
* A start with a wrong CRC sets 990 registers; a normal start sets 3,306. Among those that are missing are the pins of the USB hub and
  the unit that receives control messages.
* **Not in the emulator:** the programming hardware itself, the hub chip, and what resistors on the board do to a pin nobody drives.
  These decide the open question above.
* The hang with menu data depends on how the emulator treats a wrong address. The chip may behave differently.
* Only the Dell UP2718Q was tested. Other monitors start in a similar way, but nobody checked them.
