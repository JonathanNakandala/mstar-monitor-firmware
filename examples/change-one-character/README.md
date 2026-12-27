# Change one character

`plus.toml` turns the menu entry `Brightness/Contrast` into `Brightness+Contrast`. The patch holds the place and the old and new
byte, not the firmware. It is for the Dell UP2718Q's update file `M2T102` only and refuses any other.

```sh
F=firmware-library/up2718q.dat
P=examples/change-one-character/plus.toml
mkdir -p out
poetry run mstarfw patch check $P $F
poetry run mstarfw patch apply $P $F --to out/new.dat --acknowledge-signature
poetry run mstarfw strings get out/new.dat 3
```

The last command shows `en  literal  'Brightness+Contrast'`; the other languages stay as they were.

`check` and `apply` end with `preflight NO-GO` and exit code 1. That is expected: the file is good, but the USB flasher would
refuse it. [A first patch](../../docs/tools/first-patch.md) explains this and how the place was found.

Test it, then undo it:

```sh
emulator-rs/target/release/emu boot out/new.dat
poetry run mstarfw osd render out/new.dat --lang en --limit 6 --out-dir out/pictures
poetry run mstarfw patch revert $P out/new.dat --to out/back.dat --acknowledge-signature
```

The boot ends at `app entry`, the picture shows the changed row, and `out/back.dat` has the same SHA-256 as the file you
started with.
