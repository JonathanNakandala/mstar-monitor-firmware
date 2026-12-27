# Faults during a write

What can go wrong while the flash of a monitor is written, and how the flash tool guards against it.

> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. It has been seen to work on one Dell UP2718Q; no other monitor was tried.
> [Read this first](../safety.md).

The test monitor was flashed **without a hardware programmer**. Below: what can go wrong while flash is written, and what
the project's [flash tool](../tools/flash-tool.md) does about it. **It is not a method to copy** and leaves
out what you would need to repeat it: [Making flashing safe](../recovery.md) describes the way with a net.

## The dangers

| Danger | What the tests show | What guards against it |
|---|---|---|
| Power fails while the main program is changed | Every half-way state fails the start-up check, in 672 of 672 states tried in the emulator. No order of writing avoids it | A short write; a battery backup |
| One byte of an address is damaged on the way to the chip | An erase or write could hit the boot code | After each erase and each sector, the tool reads the places a damaged address could have hit and repairs them while the power is still on |
| The connection breaks | The write can be continued, as long as the monitor stays on | A log of what was being written; 43,317 simulated faults |
| The monitor restarts during a write | Its own processors would run from flash that is being changed | The tool asks both processors whether they are stopped: no harmful write in 2,310 simulated runs |
| The monitor does not start afterwards | USB would probably not help: the monitor's own firmware switches the USB hub on (seen: it appears 13 s after power, after the logo) | A second route over the HDMI cable |
| The new code is faulty | | Each feature is loaded later by a [loader that can give up on it](../dell-up2718q/custom-firmware.md#how-it-is-built) |

Most of these tests used a simulated flash chip in which every step was made to fail in turn: lost replies, wrong bytes, a
cable pulled out, a monitor that restarts. They check the tool, not the monitor.

**A chip that is busy and a chip that is not listening look alike**: both answer with the same byte again and again.
When the tool switches a module off, it checks before and after that the chip is really answering.

## The second route

Whether the chip answers when its firmware is broken **is not known**. On the healthy monitor (seen):

* Over HDMI the chip answered in the first moments after power-on in 6 of 6 tries, and stayed stopped until released.
* The whole 16 MiB read over HDMI equalled the copy read over USB, though it
  [takes far longer](../architecture/transfers.md#measured-speeds-dell-up2718q).
* After a mains cut while an *unused* sector was being written over USB, the monitor still started, the HDMI route repaired
  the sector, and the whole chip was correct again.

## Order and time

The order with the smallest consequence first is: read everything twice, rehearse without writing, write an unused sector
and put it back, then the start-up check, the loader, and last the parts that nothing depends on at start-up. After every
write the whole chip is read back and compared.

What each kind of damage leaves running is on [After a bad write](../after-a-bad-write.md).

How long each step takes is under [Measured speeds](../architecture/transfers.md#measured-speeds-dell-up2718q). The parts
written one byte at a time are slow on purpose: a damaged long command would do more harm there.

All steps on the test monitor read back exactly, with no retry. One result from one monitor does not make the method safe.
