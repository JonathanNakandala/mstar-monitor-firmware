# Automation: `emu serve` and `emu test`

`emu serve` lets another program drive the emulator: one JSON request a line on standard input, one JSON answer a line on standard
output. `emu test` runs files of such requests with expected results.

```text
emu serve --scratch DIR [--cache-dir DIR]
emu test FILE... --scratch DIR [--cache-dir DIR] [--var NAME=VALUE]...
```

## A session

```text
$ emu serve --scratch .mstarfw/serve --cache-dir .emu-cache
> {"op":"load","id":1,"image":"dump.bin","cache":true}
> {"op":"event","id":2,"name":"source_plug_dp1"}
> {"op":"run","id":3,"ticks":10000}
> {"op":"key","id":4,"key":"ok","action":"tap"}
> {"op":"osd","id":5,"png":"frames/bar.png"}
> {"op":"run_until","id":6,"ticks":20000,"until":[{"kind":"ui","equals":"0x18"}]}
```

An answer is `{"schema": "emu.serve/2", "id": 1, "op": "load", "ok": true, "result": {...}}`, or `"ok": false` with an `error` that has a
`code` and a `message`. Numbers may be written as `"0x..."`. Unknown fields are errors. The same requests on the same image always
give the same answers.

| Error code | Meaning |
|---|---|
| `bad_request` | Malformed, unknown or out of range |
| `no_machine` | Nothing is loaded |
| `refused` | Not allowed, see [Limits on purpose](#limits-on-purpose) |
| `unsupported` | The board has no menu description |
| `emulator` | The machine stopped with an error |
| `halted` | The machine had stopped before; use `restore` or `load` |
| `guard` | A `write_mem` did not find the expected old bytes, so nothing was written |
| `io`, `internal` | A file or program error |

Many results contain a `record`: `tick`, `icount` (instructions), `key`, and the menu's `ui`, `menu`, `page` and `focus`.

## Requests

`info` lists them all.

| Request | Main fields | What it does |
|---|---|---|
| `load` | `image`, `board`, `cache`, `settings`, `eeprom`, `keep_eeprom`, `effects` | Starts a firmware. `"keep_eeprom":true` keeps the settings memory of the last one, as a restart does (Dell UP2718Q and Dough) |
| `run` | `ticks` or `instructions` | Lets it run |
| `run_until` | `until`, and `ticks` or `instructions` as a limit | Runs until something holds: `ui`, `focus`, `page`, `key`, `mem`, `pc` or `halt` |
| `key` | `key`, `action` (`tap`, `down`, `up`), `hold`, `gap` | Presses a button |
| `event`, `events` | `name`, or a `schedule` | Posts [events](events.md) |
| `source` | `file` | Attaches a [source file](source.md) |
| `state`, `mark`, `regs` | | Shows where it is, adds a marker, shows the processor's registers |
| `osd` | `png` | Digest and [picture](#pictures) of the menu |
| `mem`, `write_mem` | `address`, `length` or `hex` | Reads or changes memory, at most 1024 bytes. `expect_old` makes a change conditional |
| `flash` | `partition`, `offset`, `length` | Reads an unpacked menu partition |
| `eeprom` | `path` | Saves the emulated settings memory |
| `snapshot`, `restore` | `name` or `path` | Keeps the state, goes back to it |
| `break`, `watch`, `counter` | `action`, address | Stops or logs at code, memory accesses and calls |
| `trace`, `drain` | `capacity`, `max` | Sets up and empties the list of what happened |
| `ddc` | `message` or `payload` | Sends a [control message](ddc_scenarios.md) |
| `host_read`, `edid_change` | `port`, `preset` | Reads or changes the EDID |
| `trust`, `stack`, `dcache` | `action` | The [trust report](trust_report.md), [stack monitor](stack_monitor.md) and [cache checker](dcache.md) |
| `effects` | | Registers, settings and flash that were changed (needs `effects` at `load`) |
| `expect` | `kind` and a comparison | Checks a value; the answer has `pass` |
| `report`, `unload`, `shutdown` | | Writes a report as text, frees the machine, ends the server |

## Pictures

The reply to `osd` has these fields for the picture:

| Field | Meaning |
|---|---|
| `width`, `height` | The whole menu layer, 3840 x 2160 on a 4K monitor |
| `digest` | SHA-256 of all its pixels, the same for the same picture |
| `box` | `x`, `y`, `width` and `height` of the part that something is drawn on. `null` if nothing is |
| `png` | The file, or `null` if none was asked for. It holds the `box` only, or one empty pixel if nothing is drawn |
| `gradients` | Only if colour gradients were painted since the start: their `count`, and `approximate`, always `true` |

To line up two pictures, put each at the `x` and `y` of its `box`:

```text
"box":{"height":737,"width":1330,"x":2405,"y":1351}
```

## Test files

A test file has one JSON object a line: an optional header, requests, and expectations.

```json
{"scenario": "menu-opens", "description": "The menu opens on the second OK", "needs": ["dump.bin"]}
{"op": "load", "image": "dump.bin", "cache": true}
{"op": "event", "name": "source_plug_dp1"}
{"op": "run", "ticks": 10000}
{"op": "key", "key": "ok", "action": "tap"}
{"op": "key", "key": "ok", "action": "tap"}
{"expect": "ui", "equals": "0x18", "name": "main menu"}
{"expect": "no_halt"}
```

* A missing file under `needs` makes the test `skipped`.
* Expectations: `ui`, `focus`, `page`, `key`, `menu`, `icount`, `tick`, `record`, `memory`, `digest`, `no_halt`, `halted`, and `result` with a
  `path` into the last answer.
* Comparisons: `equals`, `not_equals`, `within`, `within_pct`, `at_most`, `at_least`.
* `"save": {"NAME": "record.icount"}` on a request keeps a value. Read it later with `equals_var`, `at_most_var` and so on.
* `"expect_error": CODE` says that a request must fail.
* `{NAME}` is replaced by `--var NAME=VALUE`, and `{SCRATCH}` by the scratch folder.

`emu test` prints a JSON report. Exit status: 0 when everything holds, 1 when an expectation does not, 2 when a file could not run.

`data/scenarios/` has many examples. Most need a dump of a Dell UP2718Q as `firmware-library/UP2718Q-full-1.bin`, and are skipped
without it.

## Limits on purpose

* There is no way to a real device, no network, and no access to other programs.
* Files are written only in the scratch folder. Pictures and states hold the maker's data, so the folder must be under `.mstarfw/` or
  a temporary folder.
* `mem` and `write_mem` reach memory only, not hardware registers or flash. `flash` opens menu partitions from a fixed list per board.
  Everything else is refused, because an unknown area may hold keys.
* After the first `write_mem`, the emulated DMA engine also reads the refused flash areas as zeros, because the written bytes
  may be a program.
* A control message that is not known to be a read needs `allow_writes`.
