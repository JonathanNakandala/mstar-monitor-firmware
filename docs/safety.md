# Safety

What can go wrong when monitor firmware is changed, and what is not safe to try or to share.

> [!WARNING]
> **Everything here is provided AS IS, without any warranty. You use it at your own risk.**
>
> * Writing firmware can leave a monitor **dead**.
> * Getting it back may need a **chip programmer** (a small USB device that writes the flash chip directly) and **opening the
>   monitor**. That may not work either.
> * It has been seen to work on **one Dell UP2718Q**. Another UP2718Q may differ, and no other model was tried.

This project is **unofficial**. It has no connection with Dell, MStar, MediaTek or any other maker, and none of them checked or
approved it. Do not ask them for help with a monitor changed this way.

## What was done on that one monitor

It was written several times over USB **without a chip programmer**, and it still works. That was a risk taken with one monitor and not
a sign that yours will survive. The tools check before, during and after a write ([how](how/write-faults.md)), but they cannot help
once a monitor no longer starts. If you cannot afford to lose the monitor, do not write to it.

## Your monitor

* **A bad write to flash can leave a monitor permanently dead.** No way to recover a monitor that does not start has been
  proven without opening it. [Making flashing safe](recovery.md) says what it takes.
* Reading a firmware file, unpacking it and emulating it are offline and cannot harm anything.
* Tools that can reach a monitor only print what they would do (a *dry run*) until you give a flag such as `--write` or
  `--execute`. Read what a script does before running it.
* A script that changes a setting again and again can wear out the settings memory: [How often can it be written?](chip/memory-wear.md)
* A command that looks like a read can be a write. Check what the firmware does with it before you send it.
* A "protected" area of flash holds copy-protection firmware and keys. This project leaves it alone, and so should you.

## Signatures

Some makers sign their firmware: [Signature checking](signatures.md) says who checks what. This project never makes a signed image
and has no code that signs. A changed file no longer matches its signature, and the firmware tool says so.

* **HP U28.** The monitor's start-up code checks an RSA signature (read in the code), so **changed firmware would probably not start**.
  This was never seen on a real HP. The check does not pass in the [emulator](tools/emulator.md) either, and why is not known. So
  with the HP profile the emulator replaces the first instructions of the check, four bytes, **in its own memory while it runs**, so
  that the check reports success and the program goes on. It prints a line when it does so. No firmware file and no monitor is
  changed; only a state saved from that run contains the changed memory. It is of no use on a real HP.
* **Dell UP2718Q.** Dell's update program checks a signature on the computer. The monitor's boot code checks only a checksum. The project's
  [flash tool](tools/flash-tool.md) talks to the flash chip itself and does not use Dell's program, so that check plays no part.

## What not to share

Share methods, not files. Do not publish or commit:

* firmware images of any kind (from a vendor, modified, or read from your monitor), update packages or anything
  extracted from them;
* dumps of your monitor's settings memory, calibration data or serial numbers;
* key material;
* vendor SDKs or their text.

Hashes, offsets, version strings, descriptions and your own source code are fine. So are charts that show what a table or
setting in a firmware does, such as a [tone curve](chip/tone-curves.md); the table itself, as numbers or a file, is not.
