# Replace a function of the firmware

The Dell's firmware has a small function that finds the highest set bit of a number, one bit at a time. `floor_log2.c` does the same by
halves. `patch.toml` says what replaces what.

It needs:

* the [compiler](../../docs/setup.md#the-aeon-compiler);
* the emulator with three more programs, which `--setup` below asks for:
  `(cd emulator-rs && cargo build --release --locked -p emu-cli --bin emu --example menu_walk --example function_trace --example deflate_opt)`;
* Dell's [update file](../../docs/firmwares.md#getting-a-firmware-file) for the UP2718Q, version M2T102, as `firmware-library/up2718q.dat`, or a
  full dump of your own monitor as `firmware-library/UP2718Q-full-1.bin`. The program in both is the same, and so is the report. If both are
  there, the dump is used.

```sh
poetry run python -I compiler/patchkit/patch.py --setup     # once
poetry run python -I compiler/patchkit/patch.py examples/replace-a-function/patch.toml
```

It takes a minute or two and prints a report. The lines that matter:

| Report | Value | Meaning |
|---|---|---|
| `vectors` | `pass`, 102 inputs, 0 differing | Both versions gave the same result: for the nine inputs in `patch.toml` and for those tried by the tool |
| `instructions_stock`, `instructions_patched` | 7,268 and 4,692 | The new one needs fewer for these inputs |
| `walk` | `pass`, pictures equal | A walk through nine menus looks the same to the pixel |
| `patched_code_reached` | `true` | The walk really ran the new function (3 times) |
| `sectors_differ` | 4 | Flash blocks that would differ |
| `result` | `pass` | |

To see a failure, change `n += s` to `n += 1` and run it again: `vectors` says `FAIL` and lists the inputs whose result changed.

The result is in `.mstarfw/patchkit/out/example-replace-a-function/`. It holds Dell's program: do not share it. A pass is
[emulator evidence](../../docs/how/patch-testing.md) and does not make it safe to write to a monitor.
