# SDR calibration of the Dell UP2718Q

> **As is, at your own risk.** `calibrate --save` and `restore` overwrite one calibration slot in the monitor's settings memory. The
> present version has only run against a simulated monitor.

Measures the monitor with a colorimeter and fills its own **CAL1** or **CAL2** preset. SDR only. No custom firmware is needed and the
flash is not touched. The guide, with every check explained: [SDR calibration](../../docs/tools/sdr-calibration.md).

```sh
export PYTHONPATH=calibration
poetry run python -m sdr simulate      # the whole procedure on a monitor that does not exist
poetry run python -m sdr --help
```

| File | What it does |
|---|---|
| `monitor.py` | The only code that sends anything. The list of allowed messages, and of those that look like reads and are not |
| `encode.py` | Number formats of the tables, the matrix and the levels |
| `slots.py` | Slot backups, EEPROM backups, what a stored record holds |
| `workflow.py` | Calibrate, save, restore |
| `targets.py`, `fit.py` | The wanted picture; from readings to tables |
| `checks.py`, `score.py` | Clipping, headroom and drift; the colours that check the result, and the limits |
| `meter.py` | Patches and readings: `patch.swift` with `spotread`, or `dispread` |
| `interpret.py`, `describe.py` | What a backup holds, in words, tables and curves |
| `sim.py` | A monitor and a meter that do not exist |

Shared with the rest of the project: the USB bridge and message envelope (`calibration/usb`), the patch window and meter
(`calibration/patches`), colour formulas (`calibration/liveloop/cie.py`), and from `fwtool` the model check, the EEPROM backup and the
private folder.

```sh
poetry run pytest calibration/sdr
```
