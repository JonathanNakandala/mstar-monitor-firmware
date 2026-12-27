# Menu pictures: `emu keys` and the renderer

`emu keys` presses the monitor's buttons from a script and can save a picture of the menu after each step.
[Seeing the menus](../../docs/osd/tools.md) shows how to start and says how true the pictures are.

## Scripts

```text
emu keys IMAGE --cache --script SCRIPT.keys
printf 'plug\nwait 9000\ntap ok\nstate\n' | emu keys IMAGE --cache
```

One command a line; `#` starts a comment.

| Command | What it does |
|---|---|
| `plug`, `unplug` | Connects or removes a 4K 60 Hz DisplayPort source |
| `wait N` | Lets N ticks pass (one tick is one millisecond of the monitor's time) |
| `tap KEY [HOLD [GAP]]` | Presses, waits HOLD ticks (300), releases, waits GAP ticks (3000) |
| `press KEY`, `release` | The two halves of a tap |
| `event NAME` | Any event of `emu board events BOARD` |
| `mark LABEL` | Names this moment in the log and in the picture files |
| `state` | Prints the menu's state |
| `quit` | Ends the script |

Keys are the board's own names: `menu`, `exit`, `button1` to `button3` and `power` on the Dell UP2718Q. `ok`, `up`, `down` and `back`
work there too. The KTC and GP27U have `raw_NN` keys. An unknown key ends the run and lists the right ones.

The output depends only on the script and the image, never on the speed of your computer. `--slice N` sets how often the state is
printed, `--lines commands` prints less, and `--pace N` slows the run to N ticks a second.

## Pictures and logs

| Option | What it does |
|---|---|
| `--osd-render DIR` | Writes `final.png` and `final.txt` (a rough text picture). `DIR` must be under `.mstarfw/`, because the pictures hold the maker's artwork |
| `--osd-frames` | Also one picture per marker |
| `--osd-crop X,Y,W,H` | Only this part. `2405,1351,1330,632` is the Dell's menu |
| `--osd-lang N` | The language of the text |
| `--osd-log FILE` | Saves every draw request as JSON (`emu.osd.log/1`). Text is left out unless you add `--osd-full` |
| `--osd-map FILE` | Uses another menu description |

`emu osd render IMAGE --log FULL.json --out DIR` draws a saved full log again.

## Three ways to a picture

| Way | For | How |
|---|---|---|
| Draw requests | Dell UP2718Q, UP3218K, Samsung G5 | Watches the firmware's draw routine and paints each request with the firmware's own icons and fonts |
| 2D engine model, `emu run --gfx-render DIR` | The same boards | Models the chip's drawing engine and its menu layers from power-on. Slower, needs no menu description, draws only the end state |
| Character cells | KTC M27P20P, GP27U, Dough | Draws from the firmware's writes to the scaler's character menu engine. `emu keys` does this by itself; `emu run --cell-render DIR` is the same from power-on |

`--gfx-render` and `--cell-render` cannot be used with `--cache`.

On the Dough the menu opened straight after power-on is unreadable, because the firmware loads the menu's layout only after it
has found a source. The live window presses the needed keys for you.

## The menu description

A **map** (`emu.osd.map/1`, in `crates/emu-osd/data/` and `data/osd/`) tells the renderer where a firmware's draw routine, window list and
menu state are, with the evidence for each address. `emu osd map BOARD` prints it. Addresses belong to one firmware: a map never
applies to another board.

A map also names the partitions with the icons and texts. Only partitions known to be menu data can be opened, from a fixed list
per board; all others are refused.

## What a picture does not show

The video behind the menu and how the menu blends with it, text smoothing as the chip does it, and anything a firmware does with the
2D engine besides its draw routine.

A colour gradient is drawn, but **approximate**: how the engine rounds, its dithering, and whether the colours start at the corner of
the rectangle or at a clipped edge are not known. Every report counts them: a line `gradients: N painted, approximate: ...` from
`emu osd` and `emu keys --osd-render`, `gradients: N drawn, approximate: ...` in `screen.txt`, `"gradients": {"count": N,
"approximate": true}` from `osd` in `emu serve`, and the status line of the window. Without a gradient none of these appear.
