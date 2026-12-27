# Events: pressing keys and plugging cables

A **board profile** names the events that can happen to its monitor, and says what each one changes: which register a pressed key
or a plugged source shows up in. A **schedule file** says when they happen. `emu board events BOARD` lists a board's events.

## A schedule

This plugs in a source, waits for the picture, and presses the menu key of the Dell UP2718Q:

```json
{ "schema": "emu.events/1", "board": "dell-up2718q", "events": [
  { "at": { "ticks": 0 },    "event": "source_plug_dp1" },
  { "at": { "ticks": 9000 }, "event": "key_press_menu" },
  { "at": { "ticks": 9500 }, "event": "key_release_all" } ] }
```

```text
emu run IMAGE --ticks 14000 --events menu.json
```

* `at` has `ticks` (milliseconds of the monitor's time) or `insns` (instructions), counted from the end of the start-up.
* The same schedule on the same image always gives the same result.
* A key must be held long enough to be seen: a few hundred ticks on the Dell, up to several thousand on the KTC and GP27U.
* On boards whose button meanings are unknown, the events are named by value, for example `key_press_raw_10`.
* To describe video sources with their size and rate, use a [source file](source.md) instead.

## In a board profile

```json
"events": { "status": "proposed", "events": {
  "key_press_menu": { "what": "Press the menu button.", "effects": [
    { "kind": "key", "op": "or", "value": "0x10", "reads": "the key scan at 0x..." } ] } } }
```

Every effect needs `reads`: which code of the firmware reads the value, and how you know. A profile that `extends` another does not
inherit its events, because their addresses belong to the other firmware. Only a file with the [same program](board_profiles.md) does.

| `kind` | Fields | Effect |
|---|---|---|
| `key` | `op` (`set`, `or`, `andnot`), `value` | Changes the byte the firmware reads as its buttons |
| `signal` | `action` (`attach`, `detach`), `set` | Adds or removes the register values of a plugged source |
| `write` | `address`, `value`, `width` (1, 2, 4), `order`, `mode` | `once`: one store. `level`: the register reads as this value until released. `bits`: the same for single bits |
| `write`, `mode` `sequence` | `address`, `width`, `values`, `after` | Each read gets the next value. `after` the last: `hold`, `cycle` or `release` |
| `release` | `address`, `width`, `mask` | Ends a `level`, `bits` or `sequence` |
| `irq` | `number`, `action` (`raise`, `lower`) | Raises or lowers an interrupt source |
| `ddc` | `payload`, `source`, and where the firmware receives it | A control message arrives and raises the receive interrupt |

A schedule entry may carry `payload` (another message, or another list of values) and `rows` (other register values for a `signal`).
Registers in the protected spans of `data/boards/refused_spans.json` are refused there.

An event can only supply values. Hardware that answers back, such as a bit that clears itself, needs a device model.

## From Rust

`Machine::attach_events`, `detach_events`, `post_event` (apply one now), `events_fired` and `events_pending`. A snapshot taken with a
schedule restores only with the same schedule attached; `restore_with_schedule` does both.

`Machine::enable_irq_controller` turns on a model of the interrupt controller. An `irq` event does so too. Without it only the timer
interrupt is delivered.
