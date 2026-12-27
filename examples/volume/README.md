# A sound level that holds

> [!NOTE]
> **Emulator only.** This was never on a monitor, and it is not known whether the line-out follows this control at all. It is here to read
> and to run in the emulator, not to be put on a monitor.

The Dell UP2718Q has a line-out and no volume control. The chip has a level control for sound, but the firmware sets it to full (0 dB)
every time the sound starts. This example puts a few lines of C in front of that, and the level stays 20 dB down.

| File | What it is |
|---|---|
| `volume.c` | The change. **The level is chosen at the top**: `DOWN_DB`, 0 to 60 |
| `check.py` | Builds it, runs stock and changed firmware in the emulator, prints both |

You need the [emulator and the compiler](../../docs/setup.md), and FILE: Dell's [update file](../../docs/firmwares.md#getting-a-firmware-file)
for the UP2718Q, version M2T102. A full dump of your own monitor with that version works too, and gives the same table.

```sh
poetry run python examples/volume/check.py firmware-library/up2718q.dat     # about a minute
```

`--emu` and `--tools` say where the emulator and the compiler are, if not in the usual place, or
[two variables](../../docs/setup.md#tools-you-already-have) do. FILE is only read. The change is made in
the emulator's memory: no firmware file is written, and there is no patch file for the flash tool.

## What it prints

```text
                          level afterwards      loudest level set meanwhile
event                     stock      changed    stock      changed
Computer connected, 4K    0 dB       -20 dB     0 dB       -20 dB
Signal lost               silent     silent     silent     silent
Signal back               0 dB       -20 dB     0 dB       -20 dB
Change to 1080p           0 dB       -20 dB     0 dB       -20 dB
Input change to HDMI      0 dB       -20 dB     0 dB       -20 dB
Compressed while playing  0 dB       -20 dB     -          -
Cable unplugged           silent     silent     silent     silent
Compressed from start     silent     silent     silent     silent
Normal sound again        0 dB       -20 dB     0 dB       -20 dB
Power button: standby     silent     silent     silent     silent
Switched on again         0 dB       -20 dB     0 dB       -20 dB
```

The right half matters most: it is the loudest level that was set at any moment of the event, even for an instant. A level that is
right most of the time but full for a moment would be worse than none. Somebody who listens with speakers or headphones turned up for
the lower level would get the full one without warning: 20 dB is ten times the voltage. That can hurt ears and speakers.

## How it works

1. Four places in the firmware set the level. All four call one small routine at `0x20e2a1`, which jumps to the firmware's level function.
2. `check.py` compares a checksum of the program and the old bytes, puts the new code into unused space, and makes the small routine jump to it. Another version of the
   firmware is refused before anything is changed.
3. `sound_level()` takes the wanted level, goes down by the chosen amount, and calls the firmware's level function.
4. After a mute, the firmware brings back the level it noted last. That is the changed one, so it needs no second change.

The choice is stored with a mark and a check byte. If it is missing, damaged or above 60, the answer is 0 dB, as Dell ships it. So the
safe value here means "same as without the change", which is also the loudest one.

## What is not known

* Whether the line-out follows this control, or is fed by a separate part.
* Whether it clicks when the level is set.
* Whether the levels add up. The firmware has one main level and four pairs, and sets them all alike after a mute. If they work one after the
  other, 20 dB down could become 40.
* Whether a switch from normal to compressed sound while playing is muted. In the emulator neither version did anything then.

There is no menu row for it, and nothing is kept at power-off: for "Switched on again", the script puts the change into memory again.
What a real volume control would need is under [Open questions](../../docs/open-questions/picture.md#a-volume-control).
