# osd_sim

Draws the Dell UP2718Q's menus from your own firmware file without running the firmware: press buttons, see every box, or try other
colours, places and words. How to use it, with examples: [docs/tools/menu-simulator.md](../../docs/tools/menu-simulator.md).

```sh
# from the repository root
PYTHONPATH=simulators poetry run python -m osd_sim press .mstarfw/menu-walk ok down down ok --image up2718q.dat
```

| File | What is in it |
|---|---|
| `tables.py` | The menu tables in the program: windows, places, styles, texts, pictures |
| `resources.py` | Texts, pictures and fonts, read with `mstarfw` |
| `canvas.py`, `paint.py`, `bars.py` | Drawing |
| `menu.py`, `boxes.py`, `pages.py`, `base.py` | The main menu, the shortcut boxes, the messages, and what the first two share |
| `rows.py`, `state.py` | What the tables do not say: which window lists the choices of a row, what is greyed when. Written by watching the firmware in the emulator |
| `view.py`, `placement.py`, `viewer.py` | From a menu to a picture, a whole screen, an HTML page |
| `edit.py` | Changes on a copy, and the patch file |
| `emulator_log.py` | A second renderer for the emulator's drawing log |
| `animate.py` | Makes the animation of a made-up menu on the tool's page. Needs no firmware |

Tests: `poetry run pytest simulators/osd_sim`. They use a made-up monitor (`tests/made_up.py`). Three more run if your own dump is at
`firmware-library/UP2718Q-full-1.bin`, and skip otherwise.
