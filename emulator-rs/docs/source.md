# Source files: what is plugged in

A source file describes the devices connected to the monitor and what they do over time. `emu source` checks it, and `emu run`
plays it. Nothing here touches a real device.

```json
{"schema": "emu.source/1", "board": "dell-up2718q",
 "devices": {"pc": {"kind": "pc", "link": "dp", "dp": {"rate": "hbr2", "lanes": 4}}},
 "ports": {"dp1": "pc"},
 "signals": {"uhd": {"timing": "cta:97", "format": "rgb", "depth": 8}},
 "timeline": [
  {"at": {"ticks": 0}, "do": "plug", "port": "dp1", "signal": "uhd"},
  {"at": {"ticks": 9000}, "do": "blank", "port": "dp1"},
  {"at": {"ticks": 9100}, "do": "plug", "port": "dp1", "signal": "uhd"},
  {"at": {"ticks": 40000}, "do": "unplug", "port": "dp1"}]}
```

| Command | What it does |
|---|---|
| `emu source list` | Shows the boards, their ports, the known timings and the made-up EDIDs |
| `emu source check FILE` | Checks the file against the board, and warns about settings that have no effect there |
| `emu source explain FILE` | Shows what each entry does |
| `emu source lower FILE` | Prints the register values it becomes (`--at N --port P` for one moment) |
| `emu source edid --preset NAME` | Describes one of the made-up EDIDs |
| `emu run IMAGE --ticks N --source FILE` | Runs the firmware with it |

## Signals

`timing` is a standard number (`cta:97` is 4K at 60 Hz, `dmt:0x52` is 1080p) or an object with `hactive`, `vactive`, `htotal`,
`vtotal` and `pixel_clock_khz`. Further fields are `format` (`rgb`, `ycbcr444`, `ycbcr422`, `ycbcr420`), `depth`, `colorimetry`, `range`,
`hdr` (`none`, `hdr10`, `hlg`, `dolby_vision_flag`), `vrr`, `audio` and `scrambling`. `protected` is only a label: nothing about copy
protection is modelled.

## What can happen

`plug`, `unplug`, `mode` (another signal), `blank` (signal lost, cable stays), `hotplug`, `edid_change`, `host_read` (read the EDID as
a computer would), `ddc` (a [control message](ddc_scenarios.md)), `usb`, `audio` and `vrr_rate`. An entry that does not fit the state of
the port is an error. A control message that is not known to be a read needs `"allow_writes": true` in the file; it still
only reaches the emulator.

## Ports

A file in `data/boards/` per board (`BOARD.source.json`) lists its ports: Dell UP2718Q, KTC M27P20P and Cooler Master GP27U. The
sources are turned into the register values that those firmwares check before they accept a signal. On the Dell, `dp0` is the
input the menu calls DP and `dp1` the one it calls mDP.

The information page of the Dell shows the size and refresh rate of the source, and an HDR10 source switches the menu to HDR.

## Limits

* The register values are the smallest set that the firmware accepts. A real receiver sets many more.
* A field that no code reads, such as 10-bit depth on the Dell's DisplayPort, gives a warning.
* The made-up EDIDs follow the public standards. They are not copies of any monitor's.
* On the KTC and GP27U a source plugged in after the "No signal" screen is not noticed: waking up is the standby processor's job,
  and it is not modelled there.
