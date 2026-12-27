# Patch recipes

Small changes to the Dell UP2718Q's firmware, each written down so that it can be built again and compared with stock.

> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. It has been seen to work on one Dell UP2718Q; no other monitor was tried.
> [Read this first](../safety.md).

A **recipe** is one change to Dell's firmware, written down so that it can be built again and compared with stock. The
recipes are in `firmware/recipes/`, one folder each, with a README that says what it changes, why and how it was
checked. Most were tried only in the [emulator](../tools/emulator.md). The ones marked installed are part of version C4 of the [Custom menu](../chip/modes.md#custom-menu) that runs on the test monitor, which puts them in
place after start-up without changing Dell's program in flash.

"Installed" is not the same as seen to work. **Only the HDR modes, live calibration, the 3D tables, uniform dimming and
the Fast response have been checked on the monitor**, and the Signal and Status screens have been seen. The rest is
emulator evidence.

## Picture and light

| Change | Folder | What it does for you | State | Switch in the menu |
|---|---|---|---|---|
| [HDR modes](hdr-modes.md) | `hdr_modes` | Reference, Reference zoned and Pleasing choices | Installed, [calibrated and measured](calibration.md) | HDR |
| HDR tone | `hdr_tone` | Rolls off or clips highlights in Vivid | Installed, emulator only | HDR screen > Tone |
| [HLG](hlg.md) | `hlg_decode` | Reads broadcast HDR correctly | Installed, emulator only | HDR screen > HLG |
| [Uniformity in HDR](../chip/colour.md#uniformity-compensation) | `uniformity_in_hdr` | Keeps the screen evenness correction on in HDR | Installed, emulator only | Fixes and options > Uniformity in HDR |
| [Overscan off](overscan.md) | `overscan` | Some HDMI video formats are no longer trimmed at the edges | Installed, emulator only | Fixes and options > Overscan |
| [Pixel compensation](../chip/backlight.md#switched-off-by-dell) | `pixel_compensation` | Brightens pixels over dimmed zones | Installed, emulator only | Fixes and options > Pixel comp |
| Dimming speed and highlights | `dimming` | Zones change faster; small bright objects get more light | Installed. Fast response seen; highlights emulator only | Backlight > Response, Highlights |
| Fade speed (two bytes) | `fade_speed` | Zones reach their level in far fewer frames | Emulator only, as a change to the program file | No. The Response row is the menu's version |
| SDR dimming | `sdr_dimming` | Zones follow the picture in SDR too | Emulator only. Cannot be installed: it changes what the backlight is sent, which the safety check refuses | No |
| Finer backlight steps | `led_steps` | More brightness levels reach the backlight drivers | Emulator only, for the same reason | No |

## Fixes

The fixes are on after every start. They act only once the menu has loaded, 30 seconds or more after power-on. What each
fault looks like is under [stock faults](stock-faults.md).

| Change | Folder | What it does for you | State | Switch in the menu |
|---|---|---|---|---|
| Start-up settings check | `startup_check` | A bad stored picture setting no longer stops the monitor starting | Installed, in flash: the [flash tool](../tools/flash-tool.md#the-order-and-why) has it as `clamp_record_select` | No: it runs before the menu |
| Refuse bad control messages | `ddc_checks` | Short or out-of-range messages are ignored | Installed, emulator only | Fix DDC input |
| Keep CAL1 and CAL2 | `fixes` | A factory reset no longer erases them | Installed, emulator only | Fix factory reset |
| Standby race | `standby_race` | The request to sleep is not lost | Installed, emulator only | Fix standby |
| FreeSync limit | `freesync_limit` | A FreeSync source is followed only from 49 to 62 Hz | Installed, emulator only | Fix FreeSync 49-62 |
| Limited-range RGB in HDR | `hdr_rgb_range` | Expands limited range in HDR as SDR does | Installed. That stock is wrong here is **inferred** | No row |
| Boot logo guard | `logo_guard` | A damaged logo is skipped, so the monitor can start | Emulator only, not installed | No: it runs before the menu |

## Control from a computer

| Change | Folder | What it does for you | State |
|---|---|---|---|
| Response Time and Smart HDR codes | `ddc_new_codes` | Set them from the computer, which stock cannot fully do | Emulator only, not installed |

Some recipes also have their own message codes for testing. The installed menu's codes can only turn things off: see
[Control from a computer](control.md#with-the-custom-firmware).

## Trying a recipe

You need Dell's [update file](../firmwares.md#getting-a-firmware-file), version M2T102, as `firmware-library/up2718q.dat`, or a full dump of your
own monitor as `firmware-library/UP2718Q-full-1.bin`. Both give the same results. You also need the emulator with two more programs. The
simplest recipe changes two bytes and needs no compiler:

```sh
(cd emulator-rs && cargo build --release --locked -p emu-cli --bin emu --example recipe_probe --example deflate_opt)
poetry run python -I firmware/recipes/compare.py firmware/recipes/fade_speed/recipe.json
```

It runs stock and changed firmware side by side and lists every difference. The ones with new code are built by the
[patch kit](../tools/first-patch.md) and checked by the gate, which looks at much more: menus, pictures, control messages, every
register, and everything that would be saved. It fails if the changed code never ran. It needs the
[compiler](../setup.md#the-aeon-compiler), two more programs of the emulator, and the patch kit's own copies of them:

```sh
(cd emulator-rs && cargo build --release --locked -p emu-cli --example menu_walk --example function_trace)
poetry run python -I compiler/patchkit/patch.py --setup       # once
poetry run python -I firmware/recipes/gate.py firmware/recipes/overscan/patch.toml
```

`firmware/recipes/README.md` and `GATE.md` next to it describe both; [how good the check is](../how/patch-testing.md) has its own
page. Nothing in them writes to a monitor, and what they build cannot be flashed.

To try a small function without building a menu, there is an untested [developer mode](developer-mode.md).
