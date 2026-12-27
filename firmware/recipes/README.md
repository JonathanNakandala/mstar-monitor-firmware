# Recipes: changes to Dell's firmware

> **As is, at your own risk.** Nothing here writes to a monitor, and nothing here is permission to do it. Writing firmware can leave a
> monitor dead: [read this first](../../docs/safety.md).

A recipe is one change to the program of the Dell UP2718Q, written down so that it can be built again and compared with stock.
For what each one does for you, see [Patch recipes](../../docs/dell-up2718q/patch-recipes.md).

| Folder | Change | In the installed menu C4 |
|---|---|---|
| [startup_check](startup_check/README.md) | A bad stored setting no longer stops the start | In flash, before the menu |
| [ddc_checks](ddc_checks/README.md) | Short and out-of-range control messages are ignored | Yes |
| [standby_race](standby_race/README.md) | The request to sleep is not lost | Yes |
| [freesync_limit](freesync_limit/README.md) | FreeSync only from 49 to 62 Hz | Yes |
| [overscan](overscan/README.md) | No trimmed edges on HDMI | Yes |
| [uniformity_in_hdr](uniformity_in_hdr/README.md) | Uniformity Compensation stays on in HDR | Yes |
| [hdr_rgb_range](hdr_rgb_range/README.md) | Limited-range RGB is expanded in HDR | Yes |
| [hdr_tone](hdr_tone/README.md) | Roll-off or clip in Vivid, HLG | Yes |
| [hlg_decode](hlg_decode/README.md) | HLG alone | Through `hdr_tone` |
| [hdr_modes](hdr_modes/README.md) | HDR modes with their own colour data | Yes, reworked |
| [dimming](dimming/README.md) | Faster zones, more light for small highlights | Yes |
| [pixel_compensation](pixel_compensation/README.md) | Brighter pixels over dimmed zones | Yes |
| [fade_speed](fade_speed/README.md) | Faster zones by two bytes. **The simplest one to start with** | No |
| [ddc_new_codes](ddc_new_codes/README.md) | Response Time and Smart HDR from the computer | No |
| [logo_guard](logo_guard/README.md) | A damaged logo does not hang the start | No |
| [sdr_dimming](sdr_dimming/README.md) | Local dimming in SDR | No |
| [led_steps](led_steps/README.md) | Finer backlight steps | No |
| [fixes](fixes/README.md) | The fixes together, as one change to the program | The menu has its own copy |

"In the menu" does not mean "seen to work". What was seen is in each README and in
[Patch recipes](../../docs/dell-up2718q/patch-recipes.md).

## What you need

* Dell's [update file](../../docs/firmwares.md#getting-a-firmware-file) for the UP2718Q, version M2T102, as `firmware-library/up2718q.dat`, or
  a full dump of your own monitor as `firmware-library/UP2718Q-full-1.bin` ([firmware files](../../docs/firmware-files.md)). Both give
  the same images here, and so the same results. Any other version is refused. If both are there, the dump is used.
* The emulator, built in `emulator-rs/`:
  `cargo build --release --locked -p emu-cli --bin emu --example recipe_probe --example deflate_opt`.
  For one built elsewhere, name its `emu` in `EMU_BIN`; the two examples must be beside it in `examples/`.
* For recipes with a `patch.toml`: the compiler and the [patch kit](../../compiler/patchkit/README.md).

Everything made from the firmware goes to `.mstarfw/`, which git ignores. The tools refuse to write it anywhere that git would take.
The security areas of the file are never read.

## Two checks

| Program | What it does | Time |
|---|---|---|
| `compare.py RECIPE.json` | Runs the recipe's own scenarios on stock and patched | Minutes |
| [`gate.py`](GATE.md) `PATCH.toml` or `RECIPE.json` | Those and many more, and looks at everything that is written | Minutes to hours |

    poetry run python -I firmware/recipes/compare.py firmware/recipes/fade_speed/recipe.json

Options of `compare.py`: `--only SCENARIO ...`, `--build-only`, `--setup` (copy the emulator again after a rebuild), and `--control`,
which runs stock against stock and must find nothing.

| Result | Exit | Meaning |
|---|---|---|
| `expected_difference` | 0 | Every expected difference is there, and no other |
| `no_difference` | 0 or 3 | Nothing differs; 3 if a difference was expected |
| `unexpected_difference` | 1 | Something else differs, or a value is wrong |
| `invalid_run` | 2 | No conclusion: stock itself did not reach what the recipe requires |
| `missing_expected_difference` | 4 | An expected difference is not there |

The full result is in `.mstarfw/recipes/<name>/report.json`. **A pass is about the emulator only.** It says nothing about picture or light.

The patched image cannot be flashed: its signature is wrong and the areas that are never read are blank.

## The format of recipe.json

```json
{
  "schema": "emu.recipe/1",
  "name": "short-name",
  "description": "what and why",
  "edits":  [{"offset": "0x1BA7A0", "old": "f6", "new": "c0", "why": "rise"}],
  "scenarios": [],
  "expect": {"differ": [], "may_differ": [], "require": []}
}
```

### Where the new bytes come from

These can be combined. Every change states the old bytes; if they are not there, nothing is built. Overlaps are refused.

| Field | Content |
|---|---|
| `edits` | `offset` in the unpacked program, or `addr`, its address when running (`offset + 0x203800`); `old`, `new` |
| `pokes_file` | The `pokes.json` that the patch kit writes. The usual way for compiled code |
| `patch_toml` | A patch file of `mstarfw`; only its changes to the program |
| `code` | A finished block of code: `blob`, `addr`, and `old` or `old_sha256` |
| `hooks` | `addr`, `old`, `new` |

### Scenarios

Each has a `name` and a `kind`. What is seen gets a key that starts with the name.

* `serve`: `file`, a session of `emu serve` ([scenarios](../../emulator-rs/data/scenarios)), or `requests`, the same written here. Seen: every
  `expect` line and the results of `state`, `osd`, `mem`, `ddc` and `host_read`.
* `probe`: `steps` for the program `recipe_probe`, below. A step with `"as": "x"` is seen as `<name>/x`.
* `python`: `module`, a file here with `run(open_probe, args)` that returns a dictionary.

| Step | Fields | What it does |
|---|---|---|
| `boot` | `settings` (a settings file) or `pc`, both optional | Starts the firmware. Always first |
| `run` | `ticks` | Lets it run |
| `event`, `source` | `name`, `file` | A cable, a signal |
| `call` | `addr`, `args` | Calls one function |
| `read`, `write` | `addr`, or `deref` and `offset`; `length`, or `hex`, `set_bits`, `clear_bits` | Memory only, not registers |
| `snapshot`, `restore` | `name` | |
| `watch_regs`, `regs_report` | `ranges` | Records register writes: how many, the last value, their order |

Ranges in the security areas are refused.

### Expectations

* `differ`: a list of `key` (with `*`), and optionally `stock` and `patched`. At least one matching key must differ, and each that
  differs must have these values. `field` looks at one member of a record.
* `may_differ`: keys that may differ. With `only` and `among`: only that member, and only among those values.
* `require`: values that the run must reach. **Without one, "no difference" can mean that the scenario never came near the change.**

Everything else must be equal.
