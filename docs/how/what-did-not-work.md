# What did not work

Wrong turns taken with the Dell UP2718Q, its firmware and the tools here: what was believed, what really happened, and what
to do instead. Most of them can happen again on any monitor with an MStar chip.

*Monitor*, *emulator* and *code* say how a mistake was found out. Where a cause is not proven, the text says so.

| You are about to | Read |
|---|---|
| Send messages to a monitor, or read its registers | [Talking to the monitor](#talking-to-the-monitor) |
| Measure with a colorimeter | [Measuring](#measuring) |
| Calibrate | [Calibration](#calibration) |
| Read or write flash | [Flash](#flash) |
| Read a firmware file | [Reading the firmware](#reading-the-firmware) |
| Test a patch, or build an emulator or compiler | [Emulator, tests and compiler](#emulator-tests-and-compiler) |

## Talking to the monitor

### A "get" that writes

One command in Dell's own software is called a "get", for the screen evenness setting. It was run as a harmless read. The
firmware treats that message as a write, so it very likely switched the setting on (code; the effect was not seen).
**The name of a command proves nothing.** Look up what the firmware does with the message, or try it in the emulator first:
[Why care is needed](../dell-up2718q/control.md#why-care-is-needed).

### One register read froze the monitor

Reading a register was thought to be safe. One read went to a wrong address, because a fixed offset had been added twice. The
picture stayed, but buttons and replies were dead until mains power was removed (monitor). Probably nothing answers at that
address and the processor waits for ever (inferred, supported by the emulator). Do not scan registers on a real monitor:
[Registers that are dangerous to read](../chip/registers.md#registers-that-are-dangerous-to-read).

### Asking a script for help ran it

Some early scripts did not know `--help`. They ignored it and did their work: messages went to the monitor, among them a reset
of the scaler. Nothing was stored. **A script that can reach a monitor should do nothing by default.** The tools here only print
their plan until `--write` or `--execute` is given: [Safety](../safety.md#your-monitor).

### A faster bus gave wrong replies

Control messages over USB were first sent at 400 kHz. About half of the 32-byte replies had one byte repeated (monitor).
Reading twice is not a full cure, as the same wrong reply can come twice. Dell's software uses 100 kHz for messages, and so
do the tools here now: 400 test replies at that speed were clean (monitor). Why the faster bus repeats bytes is inferred:
[The routes](../architecture/transfers.md#the-routes).

## Measuring

### The computer changed the light level

An HDR patch asked for at 100 cd/m2 arrived as about 200. This was first taken for a fixed factor of two. It is not fixed: it
follows the monitor's brightness slider in macOS (monitor; how macOS does it is inferred). Fix the slider, check it before every
run, and expect another source to differ: [macOS changes the light level](../tools/calibration-on-a-mac.md#macos-changes-the-light-level).

### A greyed-out setting still acted

The first HDR peak read 594 cd/m2 instead of 1,042. A Contrast of 50 was stored, and it still acts in HDR although the menu
greys it out (monitor). Changing contrast, gain or preset from the computer *during* HDR is no way out: it dims HDR to about 73 %
until Smart HDR is switched off and on. Set everything before turning HDR on:
[Things that catch people out](../dell-up2718q/index.md#things-that-catch-people-out).

### A reading without its patch size means little

With local dimming the same white reads 357 to 1,018 cd/m2, depending on how much of the screen it fills (monitor). Five runs
labelled with different sizes had to be thrown away, because the program ignored the size option and drew 10 % every time.
Write the size beside each reading, and look at the screen once to see that it is true. A calibration for one size does not fit
the others: [Reference zoned](../dell-up2718q/hdr-modes.md#reference-zoned).

### Measuring on after the monitor had restarted

The monitor lost power in the middle of a run and came back with stock HDR. The program went on, and every later reading was of
the wrong mode, because it only asked for the monitor's state between rounds. Now it asks every few patches and drops the
readings since the last good answer: [Arming and safety](../dell-up2718q/live-calibration.md#arming-and-safety).

### Test colours that were not new

A calibration was checked with colours called "unseen". They were already among the readings the model had been fitted to.
Taking them out changed little, but the choice of colours matters by itself: one table had a worst colour error of 7.7 on its own
patches and 10.8 on others (monitor). Draw new colours for every check, and compare two tables **on the same patches**.

## Calibration

The whole path, with scores, is in [How the calibration was reached](../dell-up2718q/calibration-story.md), including why a
matrix and curves were not enough. These are the mistakes behind it.

### Good scores hid faults that anyone could see

* **Black.** One computed 3D table scored well and read black at 5.4 cd/m2 instead of 0.37 (monitor). Others were built the same way
  and had the same fault. The test colours began at 0.3 cd/m2 and the score left out dark patches, so nothing held the table's lowest level in place. It now stays as
  Dell has it. Readings taken through such a table are doubtful too: a zoned table got better without them (not tested on its own).
* **Highlights.** Patches went up to 320 cd/m2. At 1,000, sky and skin turned white (monitor).

Read black by itself every time, test above the panel's peak and outside its colour range, and compare with the best
the panel can do: [Why it could not go further](../dell-up2718q/calibration-story.md#why-it-could-not-go-further).

### Guessing what the 3D table's axes are

The table was first assumed to hold red, green and blue. Test tables showed brightness and two colour differences. A test with
greys then seemed to put it on the PQ signal, before the tone curve. That was wrong as well: tables with narrow dips, read with
coloured patches, fit a place **after** the tone curve. Greys alone cannot settle it. Find out the axes with small test tables before
computing a big one: [Where the table sits](../dell-up2718q/colour-table.md#where-the-table-sits).

### Blaming the backlight for colours that do not add up

In HDR, red, green and blue one by one give much more light than white. The local dimming was the first suspect. With a steady
backlight the ratio was still about 1.6 (monitor), and drawing the patches another way did not remove it. The cause lies in
how the chip splits brightness and colour (inferred from a fit):
[What is known about it](../dell-up2718q/picture-pipelines.md#what-is-known-about-it).

### Ideas that did not help

| Idea | Result |
|---|---|
| Switch off Dell's six-colour stage alone | Colours added up slightly worse, 1.74 instead of 1.61 (monitor). The lower colour strength did the good |
| Switch off Dell's brightness curve as well | Worse (computed, not run) |
| Correct with curves first, then with the 3D table | Worst colour 12.3, and highlights lost their hue (monitor, one try) |
| More readings in each round | At most 0.1 better (simulated) |
| SDR: measure in Standard, load into a CAL slot | Wrong colours. Only Standard applies the white balance gains set at the factory (emulator; it explains the readings). [Measure in the slot you will load](../dell-up2718q/calibration.md#the-cal1-preset) |

### A simulator that shared the mistake

On the monitor, the three lightest grey codes read the same after an SDR calibration. Probably the tool's full scale was 0.4 %
too high (inferred). Its simulated monitor had been written with the same number, so every test passed. A simulator proves that
a program agrees with itself, no more. The correction has not been on the monitor:
[What has been tried](../tools/sdr-calibration.md#what-has-been-tried).

## Flash

### A late reply taken for the next one

One copy of the flash was wrong from a certain place on. When a piece was asked for again, the late answer to the first
request was probably taken for the answer to the next, so everything after it was shifted. A simulated USB bridge gives the same
damage; on the monitor the cause is inferred. Empty the queue before each request, check the length, read everything twice and
compare: [Where the time goes](../architecture/transfers.md#where-the-time-goes).

### Waiting, not writing, took the time

Writing one sector byte by byte took about 8 minutes. The flash chip was not slow: two thirds of the time was a fixed wait
around each reply. A shorter wait for the status reads brought it to about 2.5 minutes with the same commands (monitor).
**Time the steps before changing the method.** The video cable looked like a good second route for everything, but reading
the whole chip takes 70 minutes there and 9.4 over USB: [Measured speeds](../architecture/transfers.md#measured-speeds-dell-up2718q).

### Wrong ideas about the way back

* **USB as a rescue.** It was the working route, so it seemed to be the way back after a bad write as well. But the monitor's own
  firmware switches the USB hub on, about 13 seconds after power (monitor). A monitor that does not start probably never gets
  there. Whether the video cable would work then is not known: [After a bad write](../after-a-bad-write.md#can-it-still-be-programmed).
* **Pulling the mains plug as a restart.** Once, programming mode survived it. A video cable was still in and probably kept the chip
  powered. After a finished and verified write, take out every cable. After a *failed* write, leave the power on:
  [Taking the power away](../tools/flash-tool.md#taking-the-power-away).

Plan the way back **before** the first write.

### A small patch is not a small write

Changing a few bytes of the program sounds like writing one sector. But the program is stored compressed, and compressing it
again changed about 300 sectors, nearly all of it. An encoder that keeps the stock data around the change brought that down to 3 or 4
(emulator): [The compressor](reading.md#the-compressor).

## Reading the firmware

### A wrong load address that looked right

The program was first read at an address 14 KB too low. Much of it made sense, because calls between functions are relative.
But texts and tables pointed to the wrong places, and data was listed as functions. Conclusions drawn from
addresses had to be checked again. Test the address first; [one command does it](../tools/finding-code.md#start-with-the-summary).

### Trusting the disassembler

The public module for this processor read 34 of 110 tested instructions differently from the vendor's simulator. The result was
clean code that was wrong, and half of one dimming function was missing. Compare a disassembler with something independent,
and **read old conclusions again after a correction**:
[Check the disassembler](reading.md#check-the-disassembler-against-something-else).

### Guesses that turned into facts

A guess written down once is soon repeated as known. Three that were wrong:

| Believed | Really |
|---|---|
| A large block of data is a calibration database | It is the 24 pictures of the [start-up logo](../osd/changing.md#the-start-up-logo) (code) |
| Overdrive is done by the panel's electronics | The scaler does it, [from a table in the firmware](../chip/overdrive.md) (code) |
| Dell trims the edges of 1080p video | It trims interlaced video, and 480, 576 or 720 lines sent as YCbCr: [overscan](../dell-up2718q/overscan.md#which-signals-are-trimmed) (code, emulator) |

Mark every statement with how it is known. "Not found" is not "not there" either. To test a description, write the
function again from it and compare: [Rewriting it](reading.md#rewriting-it-to-test-the-notes).

### Memory that only looked free

A patch used a range of memory that nothing had touched in any test. It lies inside the heap, the memory the program hands out
as needed; the heap had just never grown that far (code). The patch now asks the program for its memory. Before using
a free-looking range, find out who owns it: [memory](../chip/memory.md).

## Emulator, tests and compiler

### A stand-in that answered too much

The KTC firmware seemed never to set up its measurement of the backlight zones. In fact it did. A stand-in for one missing part of
the chip also answered 0 for registers it knew nothing about, which hid what the firmware had written there. A stand-in should
answer **only what it was made for**. An invented input also gave a refresh rate of 83 Hz for a 60 Hz signal:
[An example of a wrong number](emulator-trust.md#an-example-of-a-wrong-number).

### A passed test that said nothing

* **The patch never ran.** A patch for finer backlight steps passed the walk through all menus. The walk was in SDR, without dimming,
  so the new code was not used once. With dimming, black zones no longer went fully off (emulator). First ask whether the changed
  code ran: [A report for one patch](emulator-trust.md#a-report-for-one-patch).
* **The test was lost.** Working patches were damaged in 134 ways to test the tests, and only 89 were caught. Among the causes: with
  empty settings memory a menu walk went off its path unnoticed. After repairs 103 were caught:
  [Breaking patches on purpose](patch-testing.md#breaking-patches-on-purpose).
* **One run was not enough.** The project's own loader could give up on a good copy of the code after a few sleeps at a bad moment. It
  happened 21 times in 200 random sleeps (emulator). After the correction 800 were clean:
  [Thousands of starts](patch-testing.md#thousands-of-starts).

### Approaches that were dropped

| Approach | Why it was dropped | Now |
|---|---|---|
| Emulator in Python | One start of the Dell took about 9 seconds. Beside the faster Rust version, every correction had to be made twice | [Rust only](../tools/emulator.md), under one second. Python was kept until both gave the same results |
| A compiler that gives exactly Dell's machine code | A newer GCC did not reproduce it, and used instructions never seen in the firmware | [LLVM with an AEON part](../tools/compiler.md), judged by [what its code does](patch-testing.md#the-compiler) |
