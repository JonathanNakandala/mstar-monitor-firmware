# What works on which monitor

What the tools can do **with a firmware file**, and how far each monitor got. Neither table says that a monitor can be changed:
[only the Dell UP2718Q was ever written to](safety.md).

Every reading command also works on a file that is not listed: try it, and see [Start with your monitor](start-with-your-monitor.md).

## The firmware tool, by firmware

Each command was run on one file per monitor.

<!-- begin generated: firmware-tool -->

| Firmware | `check` | Unpack and rebuild | Menu text | `osd render` | Pictures | `tables` | `edid` | `fald info` | `ddc list` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Dell UP2718Q M2T102 | ok | Same file | own part | Yes | 197 | 79 of 88 | 34 | Yes | Yes |
| Dell UP3218K M2T204 | ok | Same file | own part | Yes | 256 | 29 of 88 | 16 | No | No |
| KTC M27P20P M2720 2.0.3A | ok | Same file | in the program, 41 texts | Yes | 22 | 68 of 90 | 42 | Yes | Yes |
| Cooler Master GP27U 1.45 | ok | Same file | in the program, 41 texts | Yes | 22 | 68 of 90 | 43 | Yes | Yes |
| LG 28MQ780 3.03 | ok | Same file | in the program, 33 texts | No | 366 | 72 of 88 | 12 | Yes | Yes |
| LG 27GP950 4.04 | ok | Same file | in the program, 33 texts | No | 289 | 72 of 88 | 17 | Yes | Yes |
| Samsung Odyssey G5 1012.1 | warnings | Same file | own part | Yes | 516 | 72 of 88 | 30 | Yes | No |
| Dough Spectrum One ES07D03 108 | ok | Same file | in the program, 393 texts | No | 22 | 66 of 90 | 36 | Yes | Yes |
| HP U28 1.0.4.0 | ok | Same file | not found | Yes | 0 | 65 of 88 | 22 | Yes | No |
| Dell S718QL | ok | Same file | in the program, 37 texts | No | 0 | 11 of 88 | 16 | No | No |
| Dell U2718Q M2B102 | ok | Same file | in the program, 412 texts | No | 0 | 17 of 88 | 15 | No | No |

<!-- end generated: firmware-tool -->

| Column | Meaning |
|---|---|
| `check` | Is the file whole. "Warnings" is still readable |
| Unpack and rebuild | `verify`: does putting the parts together again give the same file |
| Menu text | Where the menu's words are: in a part of their own (`strings`), or inside the program (`app-strings`). A few dozen texts are not a whole menu. The HP's texts are found by `osd render` only |
| `osd render` | Can the tool draw menu text with the file's own fonts |
| Pictures | How many PNG files `extract` wrote, one sheet of letters for each font included. The KTC, GP27U and Dough: 20 [samples the menu does not use](osd/pictures.md#where-pictures-are) and 2 fonts |
| `tables` | Gamma and other [picture tables](tools/picture-tables.md): found, of those looked for |
| `edid` | Descriptions for the computer (EDID) with a correct checksum. A program can hold more than the monitor uses |
| `fald info` | A structure with backlight zones was found |
| `ddc list` | The factory messages of this family are listed. The HP was left out of that work on purpose |

**"No" means the tool cannot do it, not that the monitor lacks it.** All commands: [mstarfw](reference/mstarfw.md).

## How far each monitor got

Made by hand from the pages of the [monitors](monitors/index.md) and from [what the emulator runs](tools/emulator-coverage.md#which-monitors).

| Monitor | Starts in the emulator | Menu drawn | Control messages answered there | Changes to a file | Written to a real monitor |
|---|---|---|---|---|---|
| Dell UP2718Q | Yes | Yes | [Yes](control-codes/monitors/dell-up2718q.md) | Yes | Yes, one unit |
| Dell UP3218K | Yes | Yes | [Yes](control-codes/monitors/dell-up3218k.md) | [Text, fonts, pictures](monitors/dell-up3218k.md#what-the-firmware-tool-does) | No |
| KTC M27P20P | Yes | Yes | [Yes](control-codes/monitors/ktc-m27p20p.md) | Menu text | No |
| Cooler Master GP27U | Yes | Yes | [Yes](control-codes/monitors/cooler-master-gp27u.md) | Menu text | No |
| Samsung Odyssey G5 | Yes | Some screens | [Partly](control-codes/monitors/samsung-odyssey-g5.md) | Menu text | No |
| Dough Spectrum One | Yes | Main menu, with a work-around | [Yes](control-codes/monitors/dough-spectrum-one.md) | No | No |
| LG 28MQ780 | Yes | No | [Only those between its two chips](control-codes/monitors/lg-28mq780.md) | No | No |
| LG 27GP950 | Yes | No | Only those between its two chips | No | No |
| HP U28 | Yes, with its signature check skipped in the emulator's memory | No | Not tried | No | No |
| Dell S718QL projector | Yes | No | Not tried | No | No |
| Dell U2718Q | [Only its start-up code and the beginning of the main program](examples/unknown-firmware.md), with a draft | No | Not tried | No | No |

"Changes to a file" is about a copy **for the emulator only**: except on the UP2718Q, nobody has tested a changed file on a monitor. "No" means that no
way was tried or that the tool cannot do it. Byte patches are refused on all but the UP2718Q, until somebody has reviewed which areas are safe to change:
[Adding a monitor](tools/add-monitor.md).

## Making the tables again

`scripts/gen_support_tables.py` holds the method. With your own files:

```sh
poetry run python scripts/gen_support_tables.py --firmware firmware-library --work out/support --check
```

It finds files by their SHA-256, compares what the tool does now with the first table, and says what differs. Without files it checks only
that the page matches the kept numbers.
