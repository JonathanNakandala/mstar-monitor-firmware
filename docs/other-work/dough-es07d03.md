# Dough Spectrum One ES07D03: a set of patches

[dough_es07d03_firmware](https://github.com/niklas389/dough_es07d03_firmware) patches the firmware of the 4K Dough (Eve) Spectrum One **ES07D03** (MStar MST9U4), version **Beta 03**,
the last one from the maker. It has about 60 patches with a state for each, long notes, and tools. Tools and patches have the licence
GPL-3.0, the notes CC BY-SA 4.0.

> For exactly that monitor and version, with no warranty. Not tried on a real one. [What the words mean](index.md#what-the-words-mean).

> [!WARNING]
> **Do not send the control message `D6` (power mode) to this monitor.** The author reports that it locks the menu, and that the lock stays
> after the monitor is unplugged.

"Checked by reading" below is what the author calls *analysis-verified*. Names are those of the patches.

## Faults that can be seen

| Stock firmware | Patch | Tested by the author | In the emulator here |
|---|---|---|---|
| Message `D6` sets a lock, and the buttons do nothing any more | `d6-standby-lock` | Checked by reading. Part of a build that worked on one monitor | **Reproduced**, fixed version runs. That the lock survives a power cut was not shown: the emulator keeps settings only for the Dell |
| A monitor that has the lock stays locked | `osd-lock-ignore` | Same | **Reproduced**, fixed version runs: the buttons work although the lock is set |
| Open the quick input menu, leave it with a button: the monitor still thinks that it is open. Later, when the signal is lost, the screen stays black and lit, and never goes to standby | `menu-flag-clear` | **Untested**, the author's own emulator only | **Reproduced**: the mark stays for as long as was waited, a minute. Fixed version runs. The black screen itself: only the code path could be run |
| It takes two rounds through all inputs until "No signal" | `scan-one-round` | **Untested**, the author's own emulator only | Only the code path could be run: "No signal" at the 9th decision in stock, at the 5th with the patch |
| It is slow to accept a signal, and to give up on an input | `port-accept`, `port-nosignal` | Yes | Only the code path could be run: accept after 1.6 s, now 0.6 s; give up after 8 and 10 s, now 2.5 s |
| Standby only 255 s after "No signal" | `standby-timeout` | Yes | Only the code path could be run: the countdown starts at 30 instead of 255 |
| Choosing the DisplayPort mode that is already set cuts all connections for a moment | `dpmode-same` | Yes | Only the code path could be run: stock applies the mode again, the patch does not. A new mode is still applied |

## Changes of the look

| Patch | What it does | Tested by the author | In the emulator here |
|---|---|---|---|
| `popup-flat`, `popup-round` | Messages such as "No signal" in one grey box with round corners | Yes | Runs, and the difference can be seen in the picture |
| `osd-aa-font` | Smoother letters | Version 3 yes, version 5 not yet | Version 5 runs, seen in the small message box. The menu page was not looked at |
| `lang-latin` | Leaves out Chinese and Japanese, whose letters the new font lacks | **Untested**, the author's own emulator only | Runs: a message that asks for one of them is ignored |
| `osd-transparency` | Finer steps for the menu's transparency | **Untested**, the author's own emulator only | Runs, but the setting was not tried |
| `menu-round`, `osd-build-mark` | Round corners for the menu, a mark in the version text | **Untested**, the first in the author's own emulator only | Not looked at |

## What the emulator here cannot show

| Patches | Tested by the author | Why not here |
|---|---|---|
| `switch-no-unplug`, `gate-all-dp`, `wake-no-replug`, `nosignal-once` | Yes; the newest `wake-no-replug` is untested | They change how the monitor talks to a second chip that receives the video. The emulator only stands in for it, and never says "ready" |
| `fe-failsafe`, `scan-active-first`, `pair-replay`, `hpd-skip-unused`, `wake-port-first`, `picture-watchdog` | **Untested** | Same |
| `pm51-hold-link` | Yes | It is code for the standby processor |
| `pm51-msg-retry`, `pm51-wake-window`, `pm51-input-filter` | **Untested** | Same |
| `pm51-powerup` | On hold, while a hang is being explained | Same |
| `standby-lhs`, `panel-prepower`, `bl-supply-off` | Yes, the last on two monitors | Panel and backlight supply: real voltages and times |
| `panel-t12` | Checked by reading. Part of a build that worked on one monitor | Same |
| `panel-seq`, `no-logo`, `audio-off` | Experimental | Panel, start-up and sound hardware |
| `standby-gate`, `eeprom-fast-read` | **Tested, they do not work.** Kept as a record | Not run |

Older patches that a newer one replaces, and those that only collect data, are left out. The author also describes a fault with no
fix: [bands in smooth colours](https://github.com/niklas389/dough_es07d03_firmware/blob/main/docs/standby-banding.md) after standby, seen once on one of two
monitors. The cause is not known. It cannot be seen here: there is no picture path.

## Repeat it

With your own copy of the firmware and of the author's `patches/` folder:

```sh
poetry run python examples/other-peoples-fixes/check.py dough FILE --patches FOLDER
```

It runs stock, the C version here and seven of the patches in the emulator. **Allow several minutes.** For each it prints whether the lock and the menu mark
are left behind, the times, and when "No signal" comes. Without `--patches` it runs stock and the C version here only. The other results on this page
came from single runs that are not in the script.

## In C

| Patches | Possible? |
|---|---|
| `menu-flag-clear` | **Yes, done** (below) |
| `d6-standby-lock`, `osd-lock-ignore`, `scan-one-round`, `port-accept`, `port-nosignal` | 3 to 8 bytes each. C is not needed |
| `dpmode-same`, `nosignal-once`, `lang-latin`, `pair-replay`, `fe-failsafe`, `picture-watchdog`, `scan-active-first` | Yes, probably: small functions called from one or a few places, some with a small assembly part. Not tried |
| `standby-lhs`, `gate-all-dp`, `panel-prepower`, `bl-supply-off`, `panel-t12` | The language is not the problem. They switch the panel's supplies, or standby: only a real monitor can show that they are right |
| `osd-aa-font`, `popup-round`, `menu-round` | The letters and corners are data, the drawing could be C |
| All with `pm51` in the name | **No.** The standby processor is an 8051 |

**Room:** the patches put their code in free places near the start of the program. They share these, so the C version here cannot go in together with every
patch: it uses the same place as the author's `menu-flag-clear`.

This project's version of `menu-flag-clear` has 51 bytes. It is called from the main loop, in place of a stock step that it then calls itself:

```c
#define MENU_STATE (*(volatile uint8_t *)0x457854) /* 6: no menu */
#define INPUT_MENU (*(volatile uint8_t *)0x453c72) /* bit 0: the input menu is open */

void stock_step(void); /* the call that was here before */

void main_loop_step(void) {
    if (MENU_STATE == 6 && (INPUT_MENU & 1))
        INPUT_MENU &= 0xfe;
    stock_step();
}
```

In the emulator it clears the mark as the author's does, and the menu still opens and closes. **One difference:** the author switches
interrupts off while the mark is changed, so that nothing can change its neighbours in between. The version here does not. It
changes one byte instead of four, which makes a clash less likely, not impossible. For a real monitor that part should be added.

More about this monitor: [Dough Spectrum One](../monitors/dough-spectrum-one.md).
