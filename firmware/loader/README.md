# The start-up loader and the manager

> **As is, at your own risk.** A wrong loader can keep a monitor from starting, and getting it back may need a chip programmer.
> Both have been seen to work on one Dell UP2718Q. [Read this first](../../docs/safety.md).

Two small programs that start added code after Dell's program is up, and leave it out when it does not work.

* **The loader** sits in unused zeros of the start-up part of Dell's program (flash sector `0x30000`). It loads one module from
  `0x374000`.
* **The manager** is that module. It picks one of two copies of the menu, at `0xA10000` and `0xA20000`.

Neither ever erases or writes the flash. What is said below about faults was seen in the emulator, not by failing on purpose on a
monitor.

| File | What it is |
|---|---|
| `loader.s`, `loader_load.s`, `loader_record.s` | The loader |
| `manager.s`, `manager_safety.s` | The manager |
| `asm.py` | Assembles and links these files with this project's own tools |
| `build_loader.py`, `build_manager.py` | The builds. Both say whether the bytes are the known ones |
| `lint_module.py`, `module_lint.json`, `binlint.py` | The slot check: what the manager and the menu may do, checked on the finished bytes |
| `test_modules/`, `build_test_modules.py` | Small modules for the tests, most of them faulty on purpose |

## When the module runs

All of these must hold, in this order. Otherwise the monitor stays stock until the next start.

1. The memory limit and the one call that the loader redirects hold Dell's values.
2. The Exit button was not seen since the start.
3. 30 seconds have passed.
4. The module's header and its CRC-32 are good.
5. The record of tries grants one, and reads back after it was taken.

## The record of tries

Six bytes in the settings memory (EEPROM) at `0x1FF00`.

| Byte | Content |
|---|---|
| 0, 1 | `LS` |
| 2, 3 | The low half of the module's CRC-32 |
| 4 | Tries left, 0 to 3 |
| 5 | `0xFF` minus the tries left |

| Found | What happens |
|---|---|
| Blank (`FF FF` first) | Taken into use with 3 tries, one of them spent |
| Something else in the first two bytes | Not the loader's: nothing is written, the monitor stays stock |
| Another module's CRC | 3 new tries, one of them spent |
| This module, 1 to 3 tries, byte 5 fits | One try is spent |
| This module, no tries or byte 5 does not fit | Stock until another module is written |

The tries are filled up again when a call at least 60 seconds after loading returns `0x4F4B4159` ("OKAY"), and on the way into standby
when the last call did.

A power cut while the record is written can cost tries or the module. In the emulator it never gave more than three tries and never
overwrote somebody else's bytes. Whether anything in Dell's program uses these addresses is not known for certain; look at your own
[backup of the settings memory](../../docs/recovery.md) before a first write.

## What comes of each fault

"Dead" means that the main loop no longer comes round, and the mains plug has to be pulled.

| Fault in the module | What happens |
|---|---|
| Missing, erased, half written, one bit wrong | Stock, on the same start |
| The record cannot be read or written | Stock |
| It overwrites the loader's own state | Stock, on the same start |
| Bad memory access, wild jump, endless loop, moved stack | Dead three times, then stock |
| It crashes later, but within the 60 seconds | Dead three times, then stock |
| It runs but never says that it is well | Three starts, then stock |
| It crashes **after** it said that it was well | **Not caught: every start dies.** Holding Exit from power-on gives stock |

Not covered at all: a torn or wrong sector `0x30000`, and a fault in the loader's own first step. The monitor then does not start.

Holding Exit works only from the main loop on, since the standby processor publishes the buttons only then.

## The manager

It reads both headers, loads the good copy with the higher sequence number to `0x534000`, 1 KB on each pass of the main loop, checks its
CRC-32 and calls it on every pass after that.

* **Safe mode.** If the last start never reported well, the code is told so. If the other copy is good too, the first one is *set aside*:
  its CRC goes to the settings memory at `0x1FF10` (8 bytes), and the other copy runs. Writing the copy again with another sequence
  number brings it back.
* **No good copy** is not a fault of the manager: it says that it is well, and the monitor is stock.
* **Switching off by command.** `FE40` as the value of VCP code `EA` stops the calls until the next start. The hooks stay in memory, so
  each has to test that the byte at `0x532520` is 3.

Rules for code in a copy:

* At most 58,608 bytes of code and data, linked for `0x534000`, with the header of `fwtool/slot.py`.
* It is called with the number of calls so far, the flags (1 safe mode, 2 a copy is set aside, 4 that could not be noted) and the
  manager's version. It keeps `r1` and `r10` to `r22`.
* It answers "OKAY" from the first call on which it is sure of itself, and clears any memory that it uses beyond its own body.

Limits: a sleep or a pulled plug before the code has said that it is well looks like a failed start, so a good new copy can be set aside.
The record holds one copy, so a second bad one ends in stock.

## The slot check

`lint_module.py` runs `binlint` (`emulator-rs/crates/binlint`) on the finished bytes: only known instructions, calls and jumps only to
known places, writes only to the addresses named in `module_lint.json`, no change to the backlight drive, a bound for the stack.

The manager calls the code through a register, which a check of the manager alone cannot follow. `module_lint.json` declares that one
call. It is sound because `fwtool copy` runs the same check on every body that it packs, and has no option to skip it.

The check finds forbidden instructions and addresses. It does not find a wrong idea.

## Tests

```sh
poetry run pytest firmware/loader                             # the bytes and the slot check
poetry run python firmware/loader/build_test_modules.py       # once, for the emulator tests
poetry run python firmware/loader/build_manager.py
cd emulator-rs
cargo test --profile ci --locked -p emu-machine --test safe_loader_faults --test manager_ab_slots -- --include-ignored
```

The other files are `safe_loader_{record,gate,hook,sleep,wake}` and `manager_ab_{faults,high_read}`. All need your dump, and each
starts the whole firmware many times, so they take minutes.
