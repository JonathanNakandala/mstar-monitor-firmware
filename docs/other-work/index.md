# Other people's work

Other owners have changed the firmware of monitors with MStar scaler chips too: the Dough Spectrum One, LG 27GL850, Samsung Odyssey G5
and Dell S718QL projector. Several of the faults that their changes repair can be seen in the
[emulator](../tools/emulator.md).

> **For exactly the models and versions named, and with no warranty of any kind.** None of this was tried on a monitor here. "Tried on a
> real monitor" repeats what the author writes. Changed firmware can leave a monitor unusable, and the authors say so too:
> read their warnings, and [Safety](../safety.md).

## At a glance

| Monitor and project | What it changes | Tried on a real monitor, says the author | Seen in the emulator here | Possible in C |
|---|---|---|---|---|
| LG 27GL850-B: [27GL850](https://github.com/theli-ua/27GL850) | Answers a computer on every input, and lets it switch the input | Yes | **Reproduced**, fixed version runs. Messages on DisplayPort only. [Details](lg-27gl850.md) | Yes, done |
| Samsung LC34G55T: [monitor-firmware](https://github.com/franc1sc0sv/monitor-firmware) | Reports the input that is really shown. Later versions add a log, and access to memory and settings | Yes, one monitor | **Reproduced**, fixed version runs, on a neighbouring version. Log and access not run. [Details](samsung-lc34g55t.md) | Yes, done, with two instructions of assembly |
| Dough Spectrum One ES07D03: [dough_es07d03_firmware](https://github.com/niklas389/dough_es07d03_firmware) | About 60 patches: locked menu, black screen, slow input switching, standby, look of the menu | Some yes, some no: each is marked | **Several reproduced**, fixed versions run. Standby, panel and cable patches cannot be seen. [Details](dough-es07d03.md) | One done, many possible, standby ones not |
| Dell S718QL projector: [s718ql-firmware-patch](https://github.com/joshado/s718ql-firmware-patch) | Black instead of bright blue without a signal, a typing mistake | Yes, one projector | **Reproduced** as far as the chip's register, fixed version runs. [Details](dell-s718ql.md) | Yes, done, with a few instructions of assembly |
| Dough Spectrum One, several versions: [dough-monitor-firmware-archive](https://github.com/BruhChacho/dough-monitor-firmware-archive) | Keeps the maker's packages, and rebuilds part of one version from assembly | No: "hardware-untested" | No fault to show. The rebuilt parts equal the original. [Below](#a-firmware-rebuilt-from-assembly) | Yes for single routines |

These change no firmware file, but belong to the same work:

| Project | What it is | Run here |
|---|---|---|
| [dough-monitor-tools](https://github.com/niklas389/dough-monitor-tools) | Control and update tools for the Dough, over USB | No: it needs the monitor |
| [lg_display_manager](https://github.com/shinyquagsire23/lg_display_manager) | A Mac menu-bar program for the LG 28MQ780: split screen, swapped inputs and sound. It changes the running program in memory | No: it needs the monitor, and it is written for another version than the file read here |
| [Xiaomi Mi 34" repair](https://gist.github.com/supermar1010/3e81e3f23ce16c826e383edbf9442351) | Brings back a menu that was locked by a control message | No: there is no file for that monitor here |

Read on 2026-12-27, in the state of these dates: 27GL850 2026-12-12, monitor-firmware 2026-11-15, dough_es07d03_firmware 2026-12-02,
dough-monitor-firmware-archive 2026-11-23, s718ql-firmware-patch 2026-10-12, dough-monitor-tools 2026-09-04, lg_display_manager 2023-02-24. They may
have moved on.

## What the words mean

| Word | Meaning |
|---|---|
| Reproduced | The maker's firmware was run and the fault seen |
| Fixed version runs | The author's change was also run, and the difference seen |
| Only the code path could be run | The changed function was called by itself. What the monitor would show was not seen |
| Cannot be seen | The emulator lacks the part where it happens |

The emulator runs the main program. It has no panel, no backlight, no cables and no video receiver, and the
[standby processor](../standby/index.md) is not running beside the main program. A fault that lives there cannot show up.

## Try it with your own file

C written for this project for four of these faults, and a script that runs stock and changed firmware side by side, are in
`examples/other-peoples-fixes/`. You need the [emulator, the compiler](../setup.md) and the firmware file for that monitor. The change is
made in the emulator's memory: no firmware file is written, and nothing is sent to a monitor.

```sh
poetry run python examples/other-peoples-fixes/check.py samsung FILE
poetry run python examples/other-peoples-fixes/check.py lg FILE
poetry run python examples/other-peoples-fixes/check.py dough FILE --patches FOLDER
poetry run python examples/other-peoples-fixes/check.py s718ql FILE
```

## Can a fix be written in C?

| Kind of change | With [the compiler here](../tools/compiler.md) |
|---|---|
| A new function, called in place of an old one | **Yes.** Needs a free place in memory and the address of the call. Two of the four examples work this way |
| New code in the middle of a function | Yes, with a small assembly part: one instruction to call the new code, one to go on at the right place, sometimes a few that the call replaced |
| One number or one jump | C is not needed. A [byte patch](../tools/first-patch.md) of 1 to 4 bytes is simpler and safer |
| Code that switches interrupts off for a moment | A small assembly part: the compiler has no C word for it |
| Pictures and letters | They are data. The routine that draws them can be C |
| The standby processor | **No.** It is an 8051, which this compiler does not know. [SDCC](https://sdcc.sourceforge.net/) does |

Working in the emulator is not the same as working on a monitor. None of the C versions here has been on one.

## A firmware rebuilt from assembly

The archive turns part of the Dough ES07DC9 version 101 into text that can be edited: 924 routines, about 8 % of the program, and 25
tables. With its own assembler, on a copy, all of them came out the same bytes as the original. A whole firmware file was not
rebuilt.

It also has a shorter version of one small helper routine. Both were run for all 256 inputs: the results are the same. Its other
experiment, two wider picture windows, changes a table. Its author says that the effect is not verified, and it was not tested here.

A single routine can be replaced by C [in the same way as on the Dell](../examples/first-function.md#put-a-function-into-the-firmware).

**Why an archive is useful:** makers take downloads away. On 2026-12-27, Dough's website still opened, but its former
[download page](https://dough.tech/pages/downloads) was gone.

> The archive contains the maker's update packages. They belong to the maker, and the project's own licence leaves them out.
> The link is to the project for its work. This project has no part in the files.

## What was learned from them

* **How functions pass arguments on the LG 27GL850 and the Dell S718QL.** Their authors' code hands over the first arguments the way this project's compiler
  does, and it worked on the real ones. Until now nothing here showed that, and the [compiler](../tools/compiler.md#boards-and-unconfirmed-instructions) refused both.
* **Where the Dough keeps received messages.** Following the author's notes on the menu lock led to the place, so questions to
  the emulated Dough now get answers.
* **A message can lock a menu for good.** Dough: "power mode" (`D6`). Xiaomi: another case. One more reason
  [not to try messages out](../start-with-your-monitor.md#4-try-control-messages).
* **Monitors share faults.** The Samsung fault was found in 1006.0. It is in 1005.3 and 1012.1 as well, and the author of the LG change
  saw the same on the 27GL850.
* **Say what did not work.** The Dough and S718QL projects keep failed tries, with the reason. That saves the next person the same try.
* **What the S718QL file used here is.** It came without a version. It is the one from Dell's package M0R005.

Thank you to all of them for publishing their work. None of them is connected with this project.

Do you know of another one, for a monitor with an MStar chip? Open an issue with the link: the model, the firmware version and what was tried on
a real one help most. [References](../references.md) lists more people who work on monitors.
