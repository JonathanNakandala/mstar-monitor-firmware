# A brightness that is too high

> [!NOTE]
> **Emulator only.** Nothing here was on a monitor, and nothing here writes to one.

A computer that asks the Dell UP2718Q for a brightness of 256 gets 0, and for 300 it gets 44: the stock firmware looks only at the lower byte of the
number. These few lines of C look at both and ignore a brightness above 100. **[Find and fix a fault](../../docs/examples/find-and-fix.md)** goes through
it step by step.

| File | What it is |
|---|---|
| `brightness.c` | The repair |
| `patch.toml` | Where it goes, for the [patch kit](../../compiler/patchkit/README.md) |
| `check.py` | 116 messages for the patch kit's test, and what each should do |
| `compare.py` | Shows the fault, finds the code that uses the value, and compares stock with fixed |

You need the [emulator and the compiler](../../docs/setup.md), and Dell's [update file](../../docs/firmwares.md#getting-a-firmware-file) for the
UP2718Q, version M2T102, as `firmware-library/up2718q.dat`. The patch kit wants
[three more programs of the emulator](../../compiler/patchkit/README.md).

```sh
F=firmware-library/up2718q.dat
poetry run python examples/brightness-limit/compare.py $F               # the fault
poetry run python examples/brightness-limit/compare.py $F --watch 300   # which code uses the value
poetry run python -I compiler/patchkit/patch.py --setup                 # once
poetry run python -I compiler/patchkit/patch.py examples/brightness-limit/patch.toml
poetry run python examples/brightness-limit/compare.py $F --fixed       # stock and fixed, about a minute and a half
```

The last one ends with exit status 0 if a brightness above 100 is ignored and nothing else differs. The build is in
`.mstarfw/patchkit/out/example-brightness-limit/`. It holds parts of Dell's program: do not share it.

Contrast has the same fault and is not repaired here. The full repair is the recipe
[ddc_checks](../../firmware/recipes/ddc_checks/README.md).
