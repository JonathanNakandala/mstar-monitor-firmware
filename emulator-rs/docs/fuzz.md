# The fuzzer: `emu-fuzz`

`emu-fuzz` presses keys, sends control messages, changes sources and posts board events, at random or guided by which code
runs, to find inputs that make a firmware (or your patch) fail. Everything stays inside the emulator. It makes no copy
protection and no mailbox input.

```text
emu-fuzz run    --mode guided|blind --image FILE --board ID --out DIR [--cache DIR] [--insns N] [--seconds N] [--seed N] [--stack]
emu-fuzz replay --image FILE --board ID --out DIR [--stack] CASE.jsonl...
emu-fuzz verify --image FILE --board ID --out DIR [--stack]
```

* `blind` runs sessions of 60 random actions, each from the started state.
* `guided` keeps an input, with the machine's state, when it reaches new code or a new menu state, and goes on from there.
* `verify` replays every kept path from a fresh start. Its result, `cov_replayed.txt`, is the coverage that does not rest on
  restored states.
* `--stack` adds the [stack monitor](stack_monitor.md).

| File in `DIR` | Content |
|---|---|
| `stats.json`, `curve.tsv` | Totals, and progress over time |
| `cov.txt` | The addresses of the code that ran |
| `corpus.jsonl` | The kept inputs |
| `findings/NN-kind.jsonl` and `.txt` | A failure as a test that `emu test` can replay, and its report |

A single request that takes more than 900 seconds ends the run and leaves `wall-timeout.json`.

Not finding anything does not show that there is nothing to find.
