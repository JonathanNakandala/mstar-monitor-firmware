# Dimming speed and highlights

| | |
|---|---|
| What it changes | Two choices beside stock. **Fast**: zones rise and fall faster, and jump at a scene cut. **Boost**: Fast, and a zone with a small bright object aims higher |
| Why | With stock a zone needs many frames to reach its level, so highlights come up late and leave a trail |
| How it was checked | Emulator, against stock and against a separate model. **On the monitor: the Fast response was seen to work.** Highlights is emulator only |
| In the installed menu C4 | Yes: Backlight > Response and Highlights. Reference zoned and Pleasing use Fast by themselves |

Four calls in Dell's dimming code come here. With the choice unset each does what stock does. No register is written, and
the power limit and the highest drive are applied later, by Dell's code.

## Try it

    poetry run python -I firmware/recipes/dimming/build_dimming.py
    poetry run python firmware/recipes/dimming/evaluate.py .mstarfw/patchkit/out/dimming

The first ends with "incomplete" and exit code 3: it has no comparison of single functions. `evaluate.py` takes that place.

`build_dimming.py` runs the patch kit with the code at another place, so that it fits next to the DDC patches. `evaluate.py`
plays test scenes through the firmware and compares every frame with stock and with the model in `simulators/fald_sim`.

Do not combine it with `hdr_modes`, which changes the same call.
