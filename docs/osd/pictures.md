# Pictures and the start-up logo

How the monitors that [draw their menus](index.md) store icons and logos, how to take the pictures out and put changed ones back
into a **file**, and what is known about replacing the start-up logo.

> [!WARNING]
> **Changing the start-up logo was never tried on a monitor.** It works in the emulator. A damaged logo can stop the monitor from
> starting, and the project's flash tool refuses the change. [Read this first](../safety.md).

Pictures you take out are the maker's artwork: [do not share them](../safety.md#what-not-to-share).

## Where pictures are

| Monitor | Partition | Pictures | Pixel formats |
|---|---|---|---|
| Dell UP2718Q | `0810`, menu icons | 169 | ARGB1555 |
| Dell UP2718Q | `0880`, start-up logo | 24 | 10 ARGB1555, 14 ARGB8888 |
| LG 28MQ780 | `0819` | 346 | ARGB1555 |
| Dell UP3218K | `0881` | 24 | 10 ARGB1555, 14 ARGB8888. Read only: `mstarfw` does not change it |
| Samsung Odyssey G5 | `0816` | 452 | ARGB4444 and ARGB8888 |
| KTC M27P20P, Cooler Master GP27U, Dough Spectrum One | `0817` | 20 | ARGB1555. Looks like the chip maker's sample set; their menus use character cells instead. Read only |

Counted in the firmware files. Which of them a monitor really shows was only looked at on the Dell.

## The container

One [partition](../architecture/file-format.md#partition-numbers) holds all pictures, one after the other. It is compressed as a whole with DEFLATE; the pictures inside are not
compressed again. There is no palette, and no PNG or JPEG in it. (The [Dell S718QL](../monitors/dell-s718ql.md) does it differently: its pictures are JPEG.)

| Part | Size | Content |
|---|---|---|
| Header | 64 bytes | `MST` and a zero byte, header size, body size, type (1 for pictures) |
| Count | 2 bytes | Number of pictures |
| Sizes | 4 bytes each | Width and height, 2 bytes each |
| Formats | 1 byte each | See below |
| Pixels | | Row by row from the top left. Each picture is filled up with zeros to a multiple of 8 bytes |

Numbers in the header are **big endian**, pixels are **little endian**.

| Format byte | Name | Bytes per pixel | Colours | Transparency |
|---|---|---|---|---|
| 1 | ARGB1555 | 2 | 32 levels each of red, green and blue | On or off (top bit) |
| 2 | ARGB4444 | 2 | 16 levels each | 16 levels |
| 3 | I8 | 1 | 256 greys | None |
| 4 | ARGB8888 | 4 | 256 levels each; stored as B, G, R, A | 256 levels |

Format 3 is supported by the tools but was not seen in the picture partitions above. Fonts are not in this container: they have a format of their own with 1, 2 or
4 bits per pixel: [Fonts and characters](fonts.md).

The menu itself is drawn in 16-bit colour, so an ARGB8888 picture loses its finest shades on screen: up to 5 of 255 levels per
colour in the emulator.

## Take pictures out and put them back

`dump.bin` is your own copy of the firmware. Work under `.mstarfw/`, which git ignores.

```sh
poetry run mstarfw extract dump.bin --out .mstarfw/parts                            # every partition, and PNG files
poetry run mstarfw bitmaps list .mstarfw/parts/parts/0810.bin                       # number, size and format
poetry run mstarfw bitmaps export .mstarfw/parts/parts/0810.bin --out .mstarfw/icons
```

```text
169 bitmaps, align 8, 0 tail bytes
   0    20x20   ARGB1555       800 bytes
   1   156x54   ARGB1555     16848 bytes
```

Edit a PNG in that folder and **keep its size**. Then build a new container and a new image file:

```sh
poetry run mstarfw bitmaps import .mstarfw/parts/parts/0810.bin .mstarfw/icons --out .mstarfw/0810-new.bin
poetry run mstarfw replace dump.bin --part 0810 --content .mstarfw/0810-new.bin --out .mstarfw/new.bin \
  --acknowledge-possible-signature
```

* The last option is needed because Dell's image carries a signature. The tool does not renew it, so Dell's updater will refuse the new file. It is
  for the emulator and for study.
* Pictures you did not touch keep their exact bytes.
* ARGB1555 has no half-transparent pixels, so soft edges must be mixed with the menu's background colour beforehand.
* The new partition must fit its old place in compressed form. Flat colours pack well, photographs do not.
* `mstarfw bitmappack` does the same with all pictures on one sheet.

## The Dell's start-up logo

The logo is a short animation, not one picture.

| | |
|---|---|
| Pictures 0 to 9 | 443 x 443, ARGB1555 |
| Pictures 10 to 18 | 222 x 222, ARGB8888, drawn at double size |
| Pictures 19 to 23 | 443 x 443, ARGB8888 |
| Fade | In the colours of the pictures; transparency is not used |
| Timing | 51 steps of a tenth of a second: 24 pictures, then the last one stays. About 5 seconds in all |
| Place | The middle of the screen, set by the program |
| Size | 9.6 MB unpacked, 1,155,079 bytes packed. That fills its place completely |

The number of pictures, their sizes and the timing are fixed in Dell's program. Changing them means changing the program.

### Replacing it, in a file

`bootlogo` puts one picture (it makes the fade itself) or a folder of exactly 24 pictures into a copy of your image. If the result does not fit, it
reduces the colours step by step.

`bootlogo` is the program of the crate `boot-logo` (`emulator-rs/crates/boot-logo`). It works on files only. It is not a
command of `mstarfw` or `fwtool`. Build it, then run it from the repository root:

```sh
(cd emulator-rs && cargo build --release --locked -p boot-logo)
emulator-rs/target/release/bootlogo --help
```

All commands but `test-card` need a full 16 MiB dump of your own Dell, here `dump.bin`. `.mstarfw/` is a folder git
ignores:

```sh
cd emulator-rs
mkdir -p ../.mstarfw
cargo run --release --locked -p boot-logo -- info ../dump.bin
cargo run --release --locked -p boot-logo -- test-card ../.mstarfw/card.png
cargo run --release --locked -p boot-logo -- apply ../dump.bin ../.mstarfw/card.png ../.mstarfw/card.bin
cargo run --release --locked -p boot-logo -- animation ../.mstarfw/card.bin ../.mstarfw/anim
```

The last command starts the changed firmware in the emulator and saves the screen at every step (51 steps, `pass_00.png`
to `pass_50.png`):

![Six steps of a replaced start-up logo fading in: a test card of coloured squares with a white ring, from nearly black to full brightness](images/logo-test-card.png)

This is the project's own test card, drawn by Dell's unchanged program in the emulator. It takes 108 KB instead of 1,155 KB.

The file made this way is **for the emulator only**: its checksum and signature no longer match, and the tool says so.

| Command | What it does | Writes |
|---|---|---|
| `info IMAGE` | Lists the pictures, their sizes and the room left. Shows no picture | Nothing |
| `decode IMAGE FOLDER` | Saves the 24 pictures as PNG. **They are Dell's artwork: keep them to yourself** | `frame_00.png` to `frame_23.png` |
| `test-card FILE` | Draws the project's own test card, 443 x 443 | One PNG |
| `apply IMAGE PICTURE OUT` | Puts a PNG, or a folder of exactly 24 PNGs, into a copy of the dump | The changed copy |
| `animation IMAGE FOLDER` | Starts the file in the emulator and saves the middle of the screen at each of the 51 steps | `pass_*.png` |
| `show IMAGE FOLDER` | Starts the file in the emulator and saves each screen that differs from the one before | `screen_*.png` |

The output of `decode`, `apply`, `animation` and `show` must lie under a folder named `.mstarfw`, and must not exist yet.

| Option | Command | Default | What it does |
|---|---|---|---|
| `--manifest` | `apply` | off | Also write `OUT` with the ending `.manifest.json`: the changed bytes as a patch list |
| `--size N` | `animation` | 443 | Side of the middle square that is saved, screen pixels |
| `--from N` | `show` | 0 | Emulated instructions to run before the screen is first looked at |
| `--instructions N` | `show` | 260,000,000 | Emulated instructions to run in all |
| `--slice N` | `show` | 2,000,000 | Emulated instructions between two looks |

An **instruction** is one step of the emulated processor. With the stock dump and the defaults, `show` found one screen,
3840 x 2160, after about 246 million instructions. For the logo's steps use `animation`.

### Why it is not offered for a real monitor

* **A half-written logo can stop the monitor from starting.** With an erased or damaged part, unpacking fails, but Dell's program goes on
  and reads whatever is in memory. In the emulator some of these starts hang. A cable fault or power cut during the write is enough.
* **The start-up code does not notice**, because it checks the program and not the pictures.
* **Getting back is not proven**: nobody has shown that a monitor hung in this way still accepts a repair over a cable.
* **The flash tool refuses it**, also because the logo's checksum lies in a sector that it protects.

What would make it safer:

| Step | State |
|---|---|
| A guard that checks the logo first and starts without it if it is damaged | Built and run in the emulator, including damaged logos. **Not installed**; it is itself a change to Dell's program |
| Choosing the spare bytes so that the checksums stay as they were, and the protected sector is not touched | Idea, not built |
| A tried way to repair a monitor that does not start | Open: [Making flashing safe](../recovery.md) |

### Not known

* Whether the animation plays after every kind of start. In the emulator it plays on an ordinary start.
* How other monitors store their start-up logo. Only the Dell UP2718Q's was worked out.
* The small Dell logo in pop-up messages is a menu icon in `0810`, not this one.
