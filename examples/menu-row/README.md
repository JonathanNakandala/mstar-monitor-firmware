# Add a menu row

Adds a row under **Reset Display** in the Dell UP2718Q's Display menu. It reads "Patch test: Off", and OK switches it to "On" and
back. The value is kept in memory and is lost at power-off. **Tried in the emulator only.**

| File | What it is |
|---|---|
| `row.c` | The row: under which list it goes, its text, and what OK does |
| `patch.toml` | The five functions of the firmware it hooks into, and the memory it may write |
| `check.py` | Inputs for those functions, and how to judge the results |

The drawing and key handling are in a helper, `compiler/patchkit/menu/osd_row.c`. Its README explains the hooks and the limits.

It needs the same as [replace-a-function](../replace-a-function/README.md):

```sh
poetry run python -I compiler/patchkit/patch.py --setup     # once
poetry run python -I compiler/patchkit/patch.py examples/menu-row/patch.toml
```

The report should end with `pass`. Here the pictures of the menu walk are **expected to differ**, because there is one more row, so
`patch.toml` says `walk = "differs"`. What must still hold (`check.py`):

* with any other row selected, the hooks behave as stock;
* OK on the new row changes its value, and nothing else changes it.

Read `walk`, `equal`, `marks` too: `true` means that the walk went through the same menus as on stock.

To make it do something, change `osd_row_select()` in `row.c`. Calling functions of the firmware works as in
`compiler/patchkit/examples/`.
