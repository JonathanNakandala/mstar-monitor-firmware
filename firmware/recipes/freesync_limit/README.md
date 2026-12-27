# FreeSync limit

| | |
|---|---|
| What it changes | A FreeSync source is followed only from 49 to 62 Hz and within the speed of the panel link (576 MHz). Outside, it is treated as any other source: the panel runs at 60 Hz and frames are converted |
| Why | For a FreeSync source stock skips its own 58 to 62 Hz test and has no lowest rate. Above the link speed it asks for a clock that the link does not carry |
| How it was checked | Emulator only: `prove.py` runs Dell's routine over a list of sources, stock against patched |
| In the installed menu C4 | Yes: Fixes and options > Fix FreeSync 49-62 |

The monitor does not offer FreeSync by itself, so this matters only if you switch it on at the computer.

## What you lose

* Rates below 49 Hz, also fixed 24, 30 and 48 Hz.
* Rates above 62 Hz, such as 1080p75.
* Timings that need more than 576 MHz even near 60 Hz, such as 1080p60 with 1250 lines in all.

Whether the panel shows low rates properly with stock is unknown.

**The rate is tested when the mode is chosen.** A source that starts at 60 Hz and slows down later is still followed, so set the
range at the computer to 49 to 60 Hz too. DisplayPort clocks are not emulated.

## Try it

    poetry run python -I compiler/patchkit/patch.py firmware/recipes/freesync_limit/patch.toml
    poetry run python -I firmware/recipes/freesync_limit/prove.py .mstarfw/patchkit/out/freesync-limit
