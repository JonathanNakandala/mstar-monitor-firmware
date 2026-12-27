# How far to trust the emulator

Much on this site is marked "emulator". The [emulator](../tools/emulator.md) runs the real firmware, but the hardware around
it is a model, and many of the model's answers are guesses that were good enough to make the firmware go on. It was tested
as follows, all on the Dell UP2718Q unless it says otherwise.

| Part | How far to trust it |
|---|---|
| What an instruction does | Far: compared with the vendor's own simulator |
| What the firmware does with a button or a message | Far, where the hardware is not involved |
| What the hardware answers | Only as far as the firmware's reaction shows |
| Time in seconds | Little |
| The picture and the light | Not modelled ([one exception](../tools/backlight-simulator.md)) |

## The processor

| Test | Result |
|---|---|
| 20,000 random programs in the emulator and the vendor's simulator | All agree |
| 21,962 more, aimed at corner cases | All agree, except for a few special registers |
| 25 firmware images searched for instructions the emulator lacks | None found in code |

The simulator is the vendor's model, not the chip. Both could be wrong in the same way.

## Compared with the monitor

Replies and values recorded from the real monitor were compared with the emulator's.

| Result | Number |
|---|---|
| Same | 12 |
| Same form, but the content is the unit's own data | 6 |
| Different | 0 |
| Could not be compared (light, timing, standby, failed flashing) | 13 |

The list is short, and nearly all of it is replies to control messages. The figures were taken with a Python version of
the emulator; the Rust one was tested against it and gives the same results.

A changed start-up check, the loader and the [Custom menu](../dell-up2718q/custom-firmware.md) were tried in the emulator
first and then worked on the monitor. That is stronger evidence, still from one unit.

## Which guesses matter

A guess that nothing depends on is harmless, so the guesses were changed on purpose.

| Test | Result |
|---|---|
| 765 hardware registers, each made to answer wrongly during a start and a walk through nine menus | 720 made no difference, 45 did |
| 4,381 changed assumptions: registers, memory contents at power-on, timing, settings memory | An image with a wrong checksum **never** started, whatever was changed |
| The same, for waking from standby | Depends on the assumed timing, so emulator results about waking are weak |

This turns "can the emulator be trusted?" into a short list of registers worth checking on a monitor.

## How much was run

All tests together run 43 % of the main program's instructions and 58 % of its functions: 2,391 of 4,092 (security code not counted). Much
of the rest was never reached by any input tried, such as a large block of colour set-up code. When a patch changes code
that no test runs, the [patch tests](patch-testing.md) say so.

## A report for one patch

`emu run --trust LO:HI` (also in `emu test` and `emu serve`) watches a range of addresses, such as a patch, and says how far
the run can be trusted for it: whether the code ran at all, which branches were taken, and whether it used values that the
model assumed. A verdict of `not_executed` means the run says **nothing** about the patch. The format is in
`emulator-rs/docs/trust_report.md`.

## An example of a wrong number

With one fixed value for the time of a line, the emulated Display Info page says **83 Hz** for a 60 Hz signal. The firmware
does not take the rate from the signal's description: it calculates it from the measured time of one line. With the right
line time it says 60 Hz.

It is the typical failure: the code runs correctly on an invented input. A number in an emulated menu proves nothing until
you know where it comes from.
