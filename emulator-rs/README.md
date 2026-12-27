# AEON monitor emulator

Runs the firmware of MStar monitor scalers on your computer. Nothing is ever sent to a real device.

```sh
cd emulator-rs
cargo build --release --locked
target/release/emu --help
```

* [Using the emulator](../docs/tools/emulator.md): what it can do, with examples.
* [What it emulates](../docs/tools/emulator-coverage.md) and [how far to trust it](../docs/how/emulator-trust.md).
* [How it is built](ARCHITECTURE.md), for reading or changing the code.

## Guides to single parts

| Guide | About |
|---|---|
| [bare_runner](docs/bare_runner.md), [abi_check](docs/abi_check.md) | Running and checking your own program |
| [events](docs/events.md), [source](docs/source.md), [settings_profiles](docs/settings_profiles.md) | Keys and cables, video sources, starting with chosen settings |
| [osd](docs/osd.md), [window](docs/window.md) | Menu pictures and the live window |
| [serve](docs/serve.md), [ddc_scenarios](docs/ddc_scenarios.md), [fuzz](docs/fuzz.md) | Automation, control messages, random testing |
| [trust_report](docs/trust_report.md), [stack_monitor](docs/stack_monitor.md), [dcache](docs/dcache.md), [watchdog](docs/watchdog.md) | Checks for a patch |
| [discover](docs/discover.md) | What a new firmware needs |
| [board_profiles](docs/board_profiles.md), [snapshot_cache](docs/snapshot_cache.md), [timer](docs/timer.md), [spi_flash_model](docs/spi_flash_model.md) | How single parts work |

Licensed under [MIT](../LICENSES/MIT.txt) or [Apache 2.0](../LICENSE), as you prefer. The instruction table comes from another project; if you
copy this folder, take its [notice](../THIRD_PARTY_NOTICES.md) and the licence files along.
