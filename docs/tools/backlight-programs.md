# Backlight programs: all options

The [backlight simulator](backlight-simulator.md) has four programs. A backlight **zone** is one
part of the backlight that has its own brightness. The **LEDs** are the lamps in it. An **update** is one step of the
dimming, assumed to be 1/60 of a second. **cd/m2** is the unit of brightness. A **code** is a pixel value from 0 (black)
to 255 (white).

| Program | What it is for | Needs a firmware file |
|---|---|---|
| [`fald-sim`](#fald-sim) | Simulate a built-in scene and write pictures, an animation and scores | No |
| [`fald_sim.picture`](#fald_simpicture) | The same for your own picture, and two settings side by side | No |
| [`vpanel`](#vpanel) | Let the Dell's own dimming code, in the emulator, drive a simulated screen | Yes: a full dump |
| [`vpanel-window`](#vpanel-window) | The same, live in a window | Yes: a full dump |

Everything they show is **simulated**. Nothing here talks to a monitor.

## fald-sim

```sh
(cd emulator-rs && cargo build --release --locked -p fald-sim)
emulator-rs/target/release/fald-sim list
emulator-rs/target/release/fald-sim run --scene still_subtitle --zones 32x18 --out out/subtitle
```

`list` prints the names of the built-in scenes. `run` needs `--scene` and `--out`. It writes `scene.gif` (the picture and,
beside it, the glow made visible), one `lum_*.png` and one `shadow_*.png` for each frame, `index.html` to step through
them, and `metrics.json` with the scores.

| Option | Default | What it does |
|---|---|---|
| `--scene NAME` | none | The built-in picture. See `list` |
| `--out DIR` | none | Folder for the results |
| `--profile ID` | `dell-up2718q` | Settings and zone grid of a monitor: `dell-up2718q` or `ktc-gp27u` |
| `--zones WxH` | the profile's | Another grid, zones across x down, up to 128x72. The light spread grows and shrinks with the zone |
| `--mode normal\|vivid` | `normal` | Picture mode |
| `--up N` | the profile's (Dell 246) | How much of the old zone level is kept at each update while it gets brighter, in 256ths, 0 to 255. Lower is faster |
| `--down N` | the profile's (Dell 246) | The same while it gets darker |
| `--blend N` | by mode (Dell: 0 normal, 8 vivid) | What a zone follows: 0 its average pixel, 8 its brightest, 1 to 7 in between |
| `--power-limit F` | the profile's (Dell about 0.31) | Most the whole backlight may give, as a share of all zones full: above 0, up to 1 (no limit) |
| `--sigma S` | 0.6 | How far the light of one zone spreads, in zone widths |
| `--sigma-px PX` | none | The same in screen pixels, on a 3840 x 2160 screen. Use one of the two |
| `--tail-weight W` | 0.15 | Share of the light in a second, wider spread, 0 to 1 |
| `--tail-sigma S` | 1.5 | Width of that wider spread, in zone widths |
| `--contrast C` | 1000 | Contrast of the LCD without dimming: white divided by black. At least 1 |
| `--gamma G` | 2.2 | How a pixel code maps to the light the LCD lets through |
| `--peak P` | 1200 | White with every zone full, cd/m2 |
| `--ambient A` | 0 | Room light reflected by the screen, cd/m2 |
| `--comp none\|zones\|model` | `none` | **Pixel compensation**: brighten pixels where the backlight is low. `zones` judges the backlight by each zone's own level, `model` by the light spread with the profile's optics |
| `--max-gain G` | no limit | With `--comp`: the most a pixel code is multiplied by. 1.5 means at most half as much again |
| `--latency N` | 1 | Updates between a picture and the LEDs that follow it |
| `--every N` | 0 | Write every Nth frame. 0 picks about 24 frames |

`--help` shows the list. The options from `--sigma` to `--ambient` describe the light, and all their values are assumed.

## fald_sim.picture

This is the Python program for your own pictures. [Set up](../setup.md) first and run it from the repository root.

```sh
PYTHONPATH=simulators poetry run python -m fald_sim.picture --image photo.jpg --zones 32x18 --peak 1000 --out out/photo
```

Give exactly one of `--image`, `--scene` and `--list-scenes`.

| Option | Default | What it does |
|---|---|---|
| `--image PATH` | none | A PNG or JPEG, or a folder or `name_*.png` of numbered pictures |
| `--scene NAME` | none | A built-in scene instead: `still_NAME` or `vid_NAME` |
| `--list-scenes` | | Print the scenes and stop |
| `--out DIR` | none | Folder for the results |
| `--transfer srgb\|pq` | `srgb` | `srgb`: an ordinary picture. `pq`: an HDR picture, as a 16-bit PNG |
| `--white N` | 203 | Brightness of white in an ordinary picture, cd/m2 |
| `--fit fit\|fill` | `fit` | Black bars around another shape, or crop it to fill the screen |
| `--ignore-profile` | off | Read the pixel values as they are, although the file says how to read them in a way the program does not handle |
| `--hold N` | 1 | For a sequence: updates each picture stays, 1 to 600 |
| `--profile ID` | `dell-up2718q` | `dell-up2718q` or `ktc-gp27u` |
| `--zones WxH` | the profile's | Zones across x down |
| `--mode normal\|vivid` | `normal` | Picture mode |
| `--up N`, `--down N` | the profile's | As for `fald-sim` |
| `--blend N` | by mode | 0 to 8, as for `fald-sim` |
| `--power-limit F` | the profile's | As for `fald-sim` |
| `--firmware FILE` | `private/aeon_main_app.bin` if it is there | The unpacked Dell application, for Dell's [curve tables](backlight-simulator.md#with-the-dells-curves). `none` for no curves |
| `--sigma S`, `--sigma-px PX` | 0.6 | Spread of one zone's light, in zone widths or screen pixels |
| `--tail-weight W`, `--tail-sigma S` | 0.15, 1.5 | The second, wider spread |
| `--peak N` | 1200 | White with every zone full, cd/m2 |
| `--contrast N` | 1000 | Contrast without dimming |
| `--compare KEY=VALUE[,..]` | none | A second setting beside the first. Keys: `profile`, `zones`, `mode`, `up`, `down`, `blend`, `power-limit`, `sigma`, `sigma-px`, `peak`, `contrast` |

## vpanel

`vpanel` runs the stock Dell firmware in the emulator, gives its dimming routine the zone values of a picture, and draws
what the LED levels it sends would look like. The dimming is the firmware's. The light is a model.

```sh
(cd emulator-rs && cargo build --release --locked -p vpanel)
emulator-rs/target/release/vpanel --mode vivid --out out/panel
```

It needs a full 16 MiB dump of your own Dell UP2718Q. Without `--dump` it takes `firmware-library/UP2718Q-full-1.bin`.
It writes `panel.gif`, `index.html` (a player), `last.png`, `metrics.csv` (numbers for every update) and `provenance.txt`
(what was real, modelled and assumed). `--out` is the only option that must be given.

| Option | Default | What it does |
|---|---|---|
| `--out DIR` | none | Folder for the results |
| `--dump FILE` | `firmware-library/UP2718Q-full-1.bin` | Your dump |
| `--pattern NAME` | `square` | A moving white square, or a built-in scene such as `vid_starfield`, `vid_subtitles`, `scn_stars` or `vid_blink` |
| `--png DIR` | none | Your own PNG frames, in name order, 60 a second |
| `--video FILE` | none | A video file. The free program `ffmpeg` must be installed. HDR video is not converted |
| `--size N` | 200 | Side of the square, screen pixels |
| `--speed N` | 16 | Speed of the square, pixels per update |
| `--level N` | 255 | Code of the square, 0 to 255 |
| `--background N` | 0 | Code of the background |
| `--mode normal\|vivid` | `normal` | Smart HDR mode |
| `--closed-loop [hdmi\|dp]` | off | The firmware runs its own main loop with a modelled HDR signal on that cable, and no function of it is called from outside. Given without a value: `hdmi` |
| `--patch FILE` | none | A [patch file](firmware-tool.md), shown beside stock. Changed in the emulator's memory only |
| `--stat max\|luma` | `max` | How a coloured pixel counts for its zone: the largest of red, green and blue, or its brightness (assumed) |
| `--latency N` | 1 | Updates between a picture and its backlight (assumed) |
| `--lead-in N` | 300 | Updates on the first picture before the output starts |
| `--frames N` | one pass of the source; 240 for the square | Updates to run. A video runs to its end |
| `--every N` | 2 | Keep every Nth update in the GIF and the player |
| `--png-frames` | off | Also write each kept update as a PNG |
| `--slow N` | 1 | Play the GIF and the player N times slower |
| `--white N` | the assumed peak | Brightness shown as white in the screen view, cd/m2 |
| `--full` | off | Views of 768 x 432 pixels instead of 384 x 216 |
| `--sigma`, `--tail-weight`, `--tail-sigma` | 0.6, 0.15, 1.5 | Spread of the light, as for `fald-sim` (assumed) |
| `--contrast`, `--gamma` | 1000, 2.2 | The LCD (assumed) |
| `--peak`, `--ambient` | 1200, 0 | White with every zone full, and reflected room light, cd/m2 (assumed) |

## vpanel-window

The same virtual panel, drawn live. It is built apart from the other programs, because it needs a library for windows.

```sh
(cd emulator-rs/emu-window-winit && cargo build --release --locked --bin vpanel-window)
emulator-rs/emu-window-winit/target/release/vpanel-window --dump YOUR_DUMP
```

The window is up to 1440 points wide and can be resized.

> [!NOTE]
> Its build and its `--help` were tried, but the window itself was not opened. The keys below are from its code.

| Key | Does |
|---|---|
| Space | Pause and go on |
| `.` | One update, while paused |
| Left, right arrow | Slower or faster square |
| Up, down arrow | Larger or smaller square |
| Esc or `q` | Quit |

It takes the options of `vpanel`, except `--out`, `--frames`, `--every`, `--png-frames` and `--slow`. It has two more:

| Option | Default | What it does |
|---|---|---|
| `--exit-after N` | none | Close after N redraws. For testing |
| `--time-limit S` | none; with `--exit-after`, 60 s plus a tenth of N | Give up after S seconds, with exit code 3 |
