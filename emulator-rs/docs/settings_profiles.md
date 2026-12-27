# Starting with chosen settings

`--settings FILE` starts the emulated Dell UP2718Q with saved settings of your choice, such as Smart HDR off. Other boards
are refused.

```text
emu run   IMAGE --settings emulator-rs/data/settings/dell-hdr-normal.json --ticks 30000
emu serve --scratch DIR --settings FILE
emu test  SCENARIO --scratch DIR --settings FILE
```

A `load` request of `emu serve` also takes `"settings"`, as a file name or as the document itself.

## The file

```json
{
  "schema": "emu.settings/1",
  "board": "dell-up2718q",
  "description": "optional",
  "settings": {"smart_hdr": "off", "preset": "standard", "brightness": 20, "uniformity": true}
}
```

| Name | Values |
|---|---|
| `smart_hdr` | `off`, `normal`, `vivid` |
| `preset` | `standard`, `comfortview`, `movie`, `game`, `color_temp`, `color_space`, `custom` |
| `brightness` | 0 to 100 |
| `uniformity` | `true`, `false` (applies to Standard, Custom and Color Temp only) |
| `factory_mode` | `true`, `false` |
| `layout` | `off`, `pip`, `pbp` |
| `main_input`, `sub_input` | `dp`, `mdp`, `hdmi1`, `hdmi2` |

What you leave out keeps the firmware's own first-start value. Unknown names and values are errors.

## How it works

The machine first starts with an empty settings memory, so the firmware writes its own defaults. The chosen settings are
changed in that memory, and the machine starts again on it. So a start takes about twice as long, never uses the
snapshot cache, and needs no copy of a real monitor's settings.

`data/scenarios/dell_settings_profiles.jsonl` checks that the firmware reacts to each setting.

## Limits

* The places in the settings memory are those of firmware 1.0. An image that moves them is not detected.
* Every input gets the same preset, brightness and uniformity. Contrast, colour temperature and language cannot be set.
* Choosing an input does not plug in a source, and the firmware may switch away from an input without one.
* This shows what the firmware does. It does not model the panel or its light.
