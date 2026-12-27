# Start with your monitor

How to look at the firmware of your own monitor (Dell, Dough, LG, KTC, Samsung or any other make): find out whether it has an MStar
scaler chip, run it in the emulator, and see which steps carry over from the Dell UP2718Q.

Steps 1 to 4 need only a firmware **file** and cannot harm a monitor. A monitor but no file: [what you can find
out](#a-monitor-but-no-firmware-file). Neither of them: [what works without one](#without-a-monitor-or-a-firmware-file).

```mermaid
flowchart TD
    A["1. Identify the file"] --> B["2. Run it in<br/>the emulator"]
    B --> C["3. Find the menu"]
    B --> D["4. Try control<br/>messages"]
    C --> E["5. Add a feature"]
    D --> E
    E --> F["6. The real monitor"]
```

## 1. Identify the file

[Get the maker's update](firmwares.md#getting-a-firmware-file), unpack it and [put it in the right folder](firmware-files.md). Then:

```sh
poetry run mstarfw triage FILE
```

The last part of the output, **what to do next**, says what the file is and gives commands to copy, made for that file. For a
monitor nobody has added yet, in short:

```text
what to do next (installed with Poetry? put `poetry run` in front of mstarfw)
This is an MStar firmware image with the layout this tool reads, but no emulator profile matches it: a monitor new to the project.
  1. mstarfw board new unknown.bin --into my-board
       drafts a board description from the file, and lists what is still missing
  2. (cd emulator-rs && cargo build --release --locked -p emu-cli)
       builds the emulator, once. Needs Rust
  3. emulator-rs/target/release/emu discover unknown.bin --board my-board/unknown.json
       worth trying once `check` finds no failure: runs it with the draft and says what the hardware should answer. ...
```

If it says that the file names another maker's chip, the tools here will not read it
([every answer it can give](tools/inspecting.md#what-to-do-next-by-kind-of-file)). To read a file by hand, see
[The firmware file format](architecture/file-format.md). **The brand says little:** the Dough Spectrum One has an MStar chip, while the
Spectrum Black appears to have a Realtek one, and KTC and Cooler Master share nearly the same firmware.

To have all that the tool finds in one web page, run `mstarfw report FILE --out out/report.html`
([more](tools/inspecting.md#one-page-with-everything)).

| Your monitor | Where you start |
|---|---|
| In the [list of firmwares](firmwares.md) | Its emulator profile exists. [Its page](monitors/index.md) says how far it gets and what to do next |
| Not in the list, MStar image | [Adding a monitor](tools/add-monitor.md) makes a draft profile from the file. [One real file, step by step](examples/unknown-firmware.md) shows what to expect |

## 2. Run it in the emulator

```sh
emulator-rs/target/release/emu run FILE --ticks 2000
```

A known board is recognised by its contents. For a new one, most of the work is finding out what the hardware should answer;
`emu discover` proposes answers. Reaching the program's start is easy and proves little. **The goal is the main loop**, with a
timer running and buttons that do something.

## 3. Find the menu

The menu is the best way into a firmware: you know what is on the screen, so you can find the code that puts it there.

* `mstarfw where "Some menu word" FILE` finds the text, in many files. If it finds nothing, look through `mstarfw app-strings list FILE`.
* [Menu discovery](osd/tools.md#finding-the-menu-in-an-unknown-firmware) looks for the drawing routines.
* [Pictures and a live window](osd/tools.md) show the menu for five boards.

## 4. Try control messages

[DDC/CI](glossary.md) lets a computer read and change a monitor's settings over the video cable.

> [!WARNING]
> **Never send an unknown message to a real monitor to see what it does.**
>
> * On this chip family some vendor messages that programs call "get" **write**. On the Dell one digit is the difference.
> * Some factory messages erase or program flash (code, on the KTC and Cooler Master), and some can write any register.
> * A message with a wrong checksum was acted on by all five firmwares tested, so a damaged message counts too.
> * No reply does not mean that nothing happened.

Try it in the emulator, where a mistake costs nothing:

```sh
E=emulator-rs/target/release/emu
$E ddc FILE --get-vcp 0x10
```

On the Dell the answer is `88 02 00 10 00 00 64 00 4b 8b`: the highest value is `64` (100) and the value now is `4b` (75).
`examples/ask-brightness/` explains the rest. It also works for the KTC, GP27U, UP3218K, Samsung G5 and Dough: `emulator-rs/data/ddc/` says
where their firmware keeps received messages. The LG 28MQ780 has such a file too, but its reply is empty. For a new firmware you have to find that, write such a file and give it with `--ddc-map FILE`.

On the real monitor, start with reading **standard** codes such as `10` (brightness) with an ordinary tool like `ddcutil`. Before
sending any vendor code, find its handler in the firmware and read what it does. [What was found on the Dell](dell-up2718q/control.md).

## 5. Add a feature

Go from small to large, and stop where your need is met:

| Change | Works on other monitors? |
|---|---|
| Text and pictures of the menu | On some, in a file for the emulator: [Changing a menu](osd/changing.md), [which ones](support.md#how-far-each-monitor-got) |
| Single bytes, with a [patch file](tools/first-patch.md) | The format does. The tool refuses to change boards that nobody has reviewed yet |
| New C code, tested against stock | In the emulator, yes, by hand: [four small examples](other-work/index.md#try-it-with-your-own-file) run inside Samsung, LG 27GL850, Dough and S718QL firmware. The [patch kit](tools/compiler.md#writing-a-patch), which does it for you, is for the Dell only: a new board needs a list of its functions and a set of test runs |

Owners of a Dough, an LG, a Samsung and a Dell projector have changed theirs: [Other people's work](other-work/index.md).

From a fault to a tested repair, step by step on the Dell: [Find and fix a fault](examples/find-and-fix.md).

What a feature needs is described for the Dell: [patch recipes](dell-up2718q/patch-recipes.md),
[custom firmware](dell-up2718q/custom-firmware.md) and [HDR modes](dell-up2718q/hdr-modes.md). The chip is the same in most of
these monitors, so [the chip pages](chip/index.md) carry over better than addresses do.

## 6. The real monitor

> [!WARNING]
> **As is, at your own risk.** No monitor other than one Dell UP2718Q has been written to. Do not try it without a chip programmer that
> you have tested by reading the chip twice, and a copy of the original flash. [Safety](safety.md),
> [Making flashing safe](recovery.md).

The flash tool here refuses every other model, and its way in was not tried on them. It tells you what would have to be true first:
[The tool refuses my monitor](tools/flash-tool.md#the-tool-refuses-my-monitor). Some makers' updates are [signed](signatures.md) or go through a
second chip, as on the [LG](monitors/lg.md#chip-and-parts).

## A different panel or backlight

Some of this depends on the panel more than on the maker:

| Your screen | Carries over | Does not |
|---|---|---|
| More backlight zones | How the [dimming code](chip/backlight.md) works; `mstarfw fald info` reads your settings | The simulator's 24 by 16 grid |
| Higher refresh rate | The [sync modes](chip/low-latency.md#the-ten-sync-modes) and the delay test | The Dell's 60 Hz timing |
| Edge light, no zones | Colour, menus, messages | Everything about zones |
| OLED | The way of [measuring and correcting](dell-up2718q/calibration-story.md#if-you-want-to-do-this-on-another-monitor) | The backlight pages |

What nobody has tried yet, by kind of screen: [Open questions](open-questions.md).

**With a colorimeter** you can see how right the colours of any monitor are, without knowing its chip: [Measure any
monitor](tools/measure-your-monitor.md). Which other pictures work for yours: [Draw these for your monitor](tools/draw-for-your-monitor.md).

## A monitor, but no firmware file

> **Nothing in this section tells you the chip.** Only a firmware file does, or a look at the board inside the monitor. Opening one
> [has its own dangers](recovery.md#before-opening-the-monitor).

1. **Look the model up** in the [list of firmwares](firmwares.md). Use the exact model: the same name can hide different hardware.
2. **Look for an update file** on [the maker's support page](firmwares.md#the-makers-pages). If there is one, go on with
   [step 1](#1-identify-the-file). Some makers offer none.
3. **Save the EDID**, the monitor's description of itself: its name, its picture sizes and refresh rates, and what it says about HDR.
4. **Save the list of control codes** that the monitor says it supports.

**The EDID.** On Linux it is a file, one for each connector ([in the kernel's
source](https://sources.debian.org/src/linux/6.1.8-1/drivers/gpu/drm/drm_sysfs.c)). Put the name of yours in the second line:

```text
ls /sys/class/drm/*/edid
cat /sys/class/drm/card1-DP-1/edid > monitor-edid.bin
```

An empty file holds no EDID; most likely nothing is connected there. These two lines were not run for this page. Then, on any system:

```sh
poetry run mstarfw edid read monitor-edid.bin
```

The beginning, for an invented monitor:

```text
monitor-edid.bin: EDID 1.4 ABC 0x1234 EXAMPLE 27 (256 bytes)

Base block
field                   value
manufacturer / product  ABC 0x1234
week / year             5 / 2022
version                 1.4
model name              EXAMPLE 27
size cm                 0 x 0
input                   digital 10 bit DisplayPort
serial                  value (shape AAAAAA999999, value not shown)
```

> **An EDID can hold your monitor's serial number.** The tool does not show it, but it is still in the file. Do not publish the file.
> For other people, [make a copy without it](tools/inspecting.md#an-edid-you-can-share) with `--share`.

| System | Saving the EDID |
|---|---|
| Linux | As above |
| Windows | Microsoft describes [a system call that returns it](https://learn.microsoft.com/en-us/windows/win32/wmicoreprov/wmigetmonitorraweedidv1block-wmimonitordescriptormethods) in blocks of 128 bytes, with a C# example. Not tried here |
| Mac | Not checked |

**The control codes.** On Linux, `ddcutil` asks the monitor. This only reads, but asking for the list
[has upset one model](control-codes/adding-a-monitor.md#1-get-the-list). Save the answer, then let the
[message check](tools/ddc-check.md#with-a-monitor-and-ddcutil) read the file (that page has the command that builds it):

```text
ddcutil capabilities --verbose > monitor.txt
```

```sh
emulator-rs/target/release/ddc-validate ddcutil monitor.txt
```

It says whether the list is well formed. The list can be wrong, and it does not name the maker's own messages. **Do not send those, or codes you do not
know, to find out what they do:** [why](#4-try-control-messages). Look through `monitor.txt` before you give it to anybody.

What to do with the results: [add the monitor's codes](control-codes/adding-a-monitor.md).

## Without a monitor or a firmware file

| Try | You need | You get |
|---|---|---|
| [Backlight simulator](tools/backlight-simulator.md#without-any-firmware-file) | Rust | Pictures and a small film of how zones light a scene |
| A program on the emulated processor (below) | Rust | `Hello, world` from an AEON processor |
| [A C program of your own](examples/hello.md) on that processor | The compiler and the emulator | What it prints |
| [GCC's test programs](tools/compiler-tests.md) | The same, and a network once | How good the compiler is |
| [Compile C for the monitor](examples/first-function.md#compile-it) | The compiler, about half an hour to build | The monitor's machine code for your function |
| [Calibration against an invented monitor](tools/calibration-tools.md#trying-it-without-a-monitor) | A C compiler and [two Python packages](tools/calibration-tools.md#what-you-need) | A complete correction run |
| [Delay test](chip/low-latency.md#other-comparisons) | A Mac, a phone with slow motion, any monitor | How much later one screen shows a picture |

```sh
(cd emulator-rs && cargo build --release --locked -p emu-cli)
emulator-rs/target/release/emu bare emulator-rs/crates/emu-cli/tests/fixtures/bare/hello.bin
```

The end of the output:

```text
console (13 bytes): "Hello, world\n"
exit code 0
```

The source is `hello.s` in the same folder.

With a firmware **file** but no monitor you can do much more: the menus and buttons of [several
monitors](osd/emulation.md#which-menus-open) run on your computer. [Where to get a file](firmwares.md#getting-a-firmware-file).

## What was learned on the way

| Lesson | Why |
|---|---|
| **Compare two firmwares early** | 59 of 61 picture tables of the Dell and KTC are identical. What is shared is probably MStar's, what differs is the maker's |
| **Rebuild a file before changing it** | If unpacking and packing gives the same bytes, the format is understood. If not, any change is a gamble |
| **Change things in memory first** | What is held in memory is gone after a power cycle. The calibration and the colour table were tried that way before anything was stored |
| **Add, do not rewrite** | The [custom menu](dell-up2718q/custom-firmware.md) is loaded beside Dell's program, and a guard returns to stock behaviour when it fails |
| **Change one thing at a time** | The axes of the [colour table](dell-up2718q/colour-table.md) were found with test tables that each did one thing |
| **Compare with stock, not with expectations** | Stock firmware has [faults](dell-up2718q/stock-faults.md) of its own |
| **An emulator shows what the code does, not what the hardware does** | [How far to trust it](how/emulator-trust.md) |
| **Leave protected areas alone** | They hold copy-protection firmware and keys, and nothing here needed them |
