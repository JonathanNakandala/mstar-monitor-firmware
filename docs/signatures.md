# Signature checking

Some monitors, among them models with MStar scaler chips, only start firmware that its maker has signed. On such a monitor, custom firmware may not be possible at all, however good
it is. Below are how the check works, which monitors are known to have one, and how to look at your own.

> [!WARNING]
> **If your monitor checks a signature when it starts, do not write changed firmware to it.** It would probably not start again.
>
> This page describes no way round a signature, and this project offers none. It cannot sign firmware.

## Checksum and signature

Both answer "is this file as it should be?", but for different dangers:

| | Checksum | Signature |
|---|---|---|
| Finds | Accidents: a broken download, a bad write | Any change that the maker did not make |
| Made with | A public calculation. Anyone can do it | The maker's private key. Only its owner can |
| Checked with | The same calculation | The matching public key, which can only check |
| After a change to the file | Can be calculated again | No longer matches, and only the maker can make a new one |
| In the files here | CRC-16 and CRC-32 | RSA with 2048 bits (HP), ECDSA P-521 (Dell UP2718Q) |

A signature does not hide anything. A signed file can still be read, unpacked and run in the emulator
([file format](architecture/file-format.md)). More on how it works:
[Digital signatures](https://cryptobook.nakov.com/digital-signatures).

## Who checks, and when

What matters most is **where** the check happens:

```mermaid
flowchart TB
    F["Firmware file"] --> U{"1. Update program<br/>on the computer"}
    U -->|"not accepted"| X["Nothing is written"]
    U -->|"accepted"| W["Written to the<br/>monitor's flash"]
    W --> B{"2. Start-up code<br/>in the monitor,<br/>at power-on"}
    B -->|"not accepted"| D["Monitor does<br/>not start"]
    B -->|"accepted"| M["3. Main program runs"]
```

| Place | What it means |
|---|---|
| **1. Update program** | It protects you from a wrong or damaged file. If it says no, the monitor is unchanged |
| **2. Start-up code** | It runs again at every start. If it says no, the main program does not run: no picture, no menu |
| **3. Main program** | It could check too, for example an update from a USB stick. It was not looked at on every monitor here |

A monitor can have a check in one place and not in another. An update program that accepts a file proves nothing about the start.

## Monitor by monitor

*Code* means read in the firmware or in the maker's update program, *seen* means on a real monitor: [how it is known](chip/index.md#how-it-is-known).

| Monitor | Signature in the file | Update program | Start-up code | Changed firmware |
|---|---|---|---|---|
| Dell UP2718Q | Yes, ECDSA P-521 (code) | Checks the signature before it writes (code, Mac and Windows) | Checks a checksum only (code) | Runs (seen, on one monitor) |
| **HP U28 4K HDR** | Yes, RSA-2048 (code) | Not known | **Checks the signature** (code) | Would probably not start (inferred) |
| Dell UP3218K | None found (code) | Seems to compare SHA-256 values (inferred) | Not looked at | Not tried |
| Dough Spectrum One | None found (code) | Not known | Not looked at | One owner [reports](https://github.com/niklas389/dough_es07d03_firmware) that it runs on the 4K model. Not checked here |
| KTC M27P20P, Cooler Master GP27U | None found (code) | Not known | Checks a checksum; no signature check found (code) | Not tried |
| LG 28MQ780 | None found (code) | Not known | The same (code) | Not tried |
| Samsung Odyssey G5 LC34G55T | None found (code) | Not known | The same (code) | Not tried |
| LG 27GP950 | None found (code) | Not known | Not looked at | Not tried |
| Dell S718QL (projector) | None found (code) | Not known | Not looked at | Not tried |
| LG 27GL850 | None found: only `FF` follows the program, in the first 2 MiB of the flash (code) | Not known | Checks a checksum; no signature check found (code) | Not tried |

**"None found" is not "none exists".** It means that the file ends where its contents end, with nothing after them that looks like a
signature. The update program or the monitor could still check in a way that nobody has noticed. The chip also has a small built-in program and a
separate secure processor, which were not examined on any monitor.

### Dell UP2718Q

Dell's update programs for Mac and Windows check the signature on the computer, before the first write (code). Dell's program will
therefore not install a changed file. Nothing in the monitor's firmware was found that reads the signature (code); the
separate secure processor was not examined. The start-up code compares a checksum, and stops for good if it is wrong (code).

The [custom menu](dell-up2718q/custom-firmware.md) runs on one such monitor (seen). It was not installed with Dell's program:
the [flash tool](tools/flash-tool.md) talks to the flash chip. That is no promise for a monitor with newer firmware.

### HP U28 4K HDR

The start-up code calculates a SHA-256 hash of the firmware and checks it against an RSA signature. If that fails it tries a second
copy, and if that fails too it stops, without a message (code). So **custom firmware may well not be possible on this monitor**.

* No HP monitor was available, so none of this was seen on a real one. Whether every unit sold has the check switched on is not known.
* In the [emulator](tools/emulator.md) the check is skipped **in the emulator's own memory**, so that the rest of the program can be
  studied. That changes no file and is of no use on a real monitor: [Safety](safety.md#signatures).
* The [flash tool](tools/flash-tool.md#the-tool-refuses-my-monitor) refuses this monitor for good.

What is still worth doing with it is on [its page](monitors/hp-u28.md).

## Look at your own monitor

All of this only reads files.

1. **Look at the end of the file:**

    ```sh
    poetry run mstarfw check FILE
    ```

    Look for the line with `signature` in it. For the KTC M27P20P it says:

    ```text
    the file ends at the trailer CRC-32 and no signature-like string follows.
    Whether its updater verifies anything beyond the CRCs is [U]
    ```

    `[U]` means unknown. For the HP it names an RSA-2048 signature and says that the start-up code checks it. The tool knows the kinds
    of signature listed above; another kind may go unnoticed.

2. **Look at the update package.** Release notes, or a file with a name such as `.sig` beside the image, can tell you that there is a signature.
   They do not tell you who checks it.

3. **Read the start-up code.** Only this answers the question that matters. [Load the firmware into Ghidra](how/reading.md) and look for what
   happens between copying the main program to memory and jumping to it. A CRC is a short loop, often with a table of 256
   values. A signature check first calculates a hash such as SHA-256, whose fixed starting numbers are easy to search for, and
   then works on very large numbers. Finding such code does not prove that it is used: follow who calls it.

4. **Run it in the [emulator](tools/emulator.md).** If the maker's own file starts, change one harmless letter of the menu
   [in a copy](osd/changing.md) and start that. If only the changed one stops, something noticed. If both start, that is a good sign and
   not a proof: the emulator does not have all of the chip. With the HP this test says nothing, because the emulator skips its check.

**Do not find out by writing a changed file to the monitor.** If the answer is "it checks", the monitor may be dead.

## What to do with the answer

| You found | Then |
|---|---|
| The start-up code checks a signature | Do not write changed firmware. Reading, the emulator and [standard control messages](control-codes/index.md) remain. For custom firmware, choose another monitor |
| Only the update program checks one | The maker's program will not install a changed file. Whether the monitor would start it depends on the start-up code |
| Only checksums, as far as you can tell | It may be possible. Everything in [Safety](safety.md) and [Making flashing safe](recovery.md) still applies |
| You cannot tell | Treat it as a monitor that checks |

Some makers may add a check in a later version, so look at the version that is on your monitor.
