# Dell S718QL projector: black without a signal

[s718ql-firmware-patch](https://github.com/joshado/s718ql-firmware-patch) changes the firmware of the Dell S718QL, a laser projector with an MStar MST9U3 scaler chip, version **M0R005**. Six
processors work in it. Only one, the MStar scaler, concerns this site. The project also has notes on the others, and a way to
control the projector over the network. It names no licence, so nothing is copied from it here.

> For exactly that model and version, with no warranty. Not tried on a real one. [What the words mean](index.md#what-the-words-mean).

## What is wrong, and what they did

| Stock firmware | Their change | How far tested, by their own words |
|---|---|---|
| Without a signal the picture is **bright blue**, and white while it searches for one. Not pleasant from a projector in a dark room | Both are black, and Dell's logo on them is hidden | Yes. Eleven versions were written to the projector; the last one does what it should. One risk is named: the picture could stay black if the firmware ever did things in another order. It was not seen |
| A warning says "DO NOT unplg the power cord" | The same length of text: "NEVER unplug" | Yes |

At the end of the project's front page it still says that nothing was written to the projector. The newer pages, of 2026-10-12, say otherwise.

**Why blue?** Their explanation: a window of the picture can show video or one plain colour. When there is no signal, stock switches the
window back to video, and video without a signal is blue. The nine tries before that was found are listed with their results, which is
worth reading for anyone who looks for a colour in a firmware.

## In the emulator here

The file used here is the same as theirs (same SHA-256), so their addresses fit.

**The blue screen: reproduced as far as the chip's register, fixed version runs.** The emulator has no picture for this projector, so blue itself
cannot be seen. What can be seen:

| | Stock | Author's version | C version here |
|---|---|---|---|
| Without a signal, a while after the start | The "no signal" page comes up by itself, and the window is set to **video** | The window stays on its plain colour | - |
| Asked to show video on a "no signal" page | Video | Plain colour | Plain colour |
| Asked to show video on another page | Video | Video | Video |

For the author's version, their own build script was run on a copy. The result has the SHA-256 that they published.

```sh
poetry run python examples/other-peoples-fixes/check.py s718ql FILE
```

To watch the window's register during a start (bit `20` is "video" for the first window):

```sh
E=emulator-rs/target/release/emu
$E watch FILE --ticks 12000 --watch 0xa0205e64:w:log
```

The last value is `22` in stock and `00` in the author's version.

**The typing mistake:** the text is in the file used here, as they describe.

## In C

| Change | Possible? |
|---|---|
| Black without a signal | **Yes, done, with a small assembly part** |
| White while searching | One instruction. C is not needed |
| Logo, typing mistake | Data. C is not needed |

The project says that there is no C compiler for this processor. [There is one now](../tools/compiler.md).

```c
#define SCREEN (*(volatile uint8_t *)0x307b98) /* 4 and 11: the pages "no signal" */

void show_video(int windows, int on) {
    if (SCREEN == 4 || SCREEN == 11)
        on = 0;
    stock_show_video(windows, on);
}

void plain_colour(int windows, int colour) {
    (void)colour;
    stock_plain_colour(windows, 0); /* 3 bits red, 3 green, 2 blue: 0 is black */
}
```

Together they are 60 bytes. Every caller of the two stock functions should go through the new ones, so a jump stands at the beginning of each stock function. The
two instructions that it replaces run elsewhere, followed by a jump back: that is the assembly part.

The author's assembly passes the first two arguments as this project's compiler does, and ran on a real projector. That is why the compiler
[accepts this projector](../tools/compiler.md#boards-and-unconfirmed-instructions), as `dell-s718ql`.

**A limit:** which instructions this older chip (MST9U3) really has was not counted, so the emulator accepting them is weak evidence. The compiler
therefore needs the option `-maeon-allow-unconfirmed=T3`. `check.py` uses the careful list of `aeon-r2-generic` instead. Both give the same 60 bytes.

More about this projector: [Dell S718QL](../monitors/dell-s718ql.md).
